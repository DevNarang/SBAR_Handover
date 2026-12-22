"""AI Assistant: read-only summaries of one patient or one ward. It never changes a clinical record."""

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session, joinedload

from app.ai_context import patient_bundle, patient_facts, ward_bundle, ward_facts
from app.ai_summary import summarize_patient, summarize_ward
from app.clock import now as ist_now
from app.database import get_db
from app.deps import assert_ward_access, current_shift, get_current_user, user_ward_ids, ward_filter, write_audit
from app.models import Admission, AdmissionStatus, AiReport, AiUsageLog, User, Ward
from app.pdf_reports import ai_report_pdf
from app.schemas import AssistantFlagIn, AssistantListItem, AssistantReport, AssistantScope, AssistantSummaryIn

router = APIRouter(prefix="/assistant", tags=["assistant"])

RATE_LIMIT = 10
RATE_WINDOW = timedelta(minutes=5)


def _log(db: Session, user: User, action: str, feature: str, report: AiReport, request: Request) -> None:
    db.add(AiUsageLog(user_id=user.id, feature=feature))
    write_audit(db, user, action, "ai_report", report.id, {"scope": report.scope, "ward_id": report.ward_id}, request)


def _title(r: AiReport) -> str:
    if r.scope == "ward":
        return r.ward.name if r.ward else "Ward"
    facts = r.result.get("facts") or {}
    return f"{facts.get('bed', '')} {facts.get('name', '')}".strip()


def _report(r: AiReport) -> dict:
    return {
        "id": r.id,
        "scope": r.scope,
        "provider": r.provider,
        "generated_at": r.created_at.isoformat(timespec="seconds"),
        "data_as_of": r.data_as_of.isoformat(timespec="seconds") if r.data_as_of else None,
        "generated_by": r.created_by.full_name if r.created_by else None,
        "title": _title(r),
        "ward_id": r.ward_id,
        "ward_name": r.ward.name if r.ward else None,
        "admission_id": r.admission_id,
        "shift_type": r.shift_type.value,
        "shift_date": str(r.shift_date),
        "question": r.question,
        "flagged": bool(r.flagged_note),
        "facts": r.result["facts"],
        "narrative": r.result["narrative"],
        "sources": r.sources,
    }


def _load(db: Session, user: User, report_id: int) -> AiReport:
    r = (
        db.query(AiReport)
        .options(joinedload(AiReport.ward), joinedload(AiReport.created_by))
        .filter(AiReport.id == report_id)
        .first()
    )
    if not r:
        raise HTTPException(404, "Summary not found")
    assert_ward_access(db, user, r.ward_id)
    return r


@router.post("/summary", response_model=AssistantReport)
def create_summary(
    body: AssistantSummaryIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    assert_ward_access(db, user, body.ward_id)
    ward = db.get(Ward, body.ward_id)
    admission = None
    if body.scope == "patient":
        if not body.admission_id:
            raise HTTPException(400, "Choose a patient")
        admission = (
            db.query(Admission)
            .options(joinedload(Admission.patient), joinedload(Admission.ward))
            .filter(Admission.id == body.admission_id)
            .first()
        )
        if admission:
            assert_ward_access(db, user, admission.ward_id)
        if not admission or admission.status != AdmissionStatus.active:
            raise HTTPException(404, "Active admission not found")
        if admission.ward_id != body.ward_id:
            raise HTTPException(400, "This patient is not in the chosen ward")

    recent = (
        db.query(AiReport)
        .filter(AiReport.created_by_id == user.id, AiReport.created_at > ist_now() - RATE_WINDOW)
        .count()
    )
    if recent >= RATE_LIMIT:
        raise HTTPException(429, "You have made 10 summaries in 5 minutes. Please wait a few minutes and try again.")

    st, sd = current_shift()
    shift_type, shift_date = body.shift_type or st, body.shift_date or sd
    if admission:
        bundle = patient_bundle(db, admission, shift_type, shift_date)
        facts = patient_facts(bundle)
        narrative, provider = summarize_patient(db, bundle, body.question)
    else:
        bundle = ward_bundle(db, ward, shift_type, shift_date)
        facts = ward_facts(bundle)
        narrative, provider = summarize_ward(db, bundle, body.question)

    report = AiReport(
        scope=body.scope,
        ward_id=ward.id,
        admission_id=admission.id if admission else None,
        shift_type=shift_type,
        shift_date=shift_date,
        question=body.question,
        result={"facts": facts, "narrative": narrative},
        sources=bundle.sources,
        provider=provider,
        data_as_of=bundle.data_as_of,
        created_by_id=user.id,
    )
    db.add(report)
    db.flush()
    _log(db, user, "generate", f"assistant_{body.scope}", report, request)
    return _report(_load(db, user, report.id))


@router.get("/reports", response_model=list[AssistantListItem])
def list_reports(
    scope: AssistantScope | None = None,
    questions: bool = False,
    ward_id: int | None = None,
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(AiReport).options(joinedload(AiReport.ward), joinedload(AiReport.created_by))
    if ward_id:
        assert_ward_access(db, user, ward_id)
        q = q.filter(AiReport.ward_id == ward_id)
    else:
        q = q.filter(ward_filter(AiReport.ward_id, user_ward_ids(db, user)))
    if scope:
        q = q.filter(AiReport.scope == scope)
    if questions:
        q = q.filter(AiReport.question.isnot(None))
    rows = q.order_by(AiReport.created_at.desc(), AiReport.id.desc()).limit(limit).all()
    return [_report(r) for r in rows]


@router.get("/reports/{report_id}", response_model=AssistantReport)
def get_report(report_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _report(_load(db, user, report_id))


@router.get("/reports/{report_id}/report.pdf")
def download_report(
    report_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    r = _load(db, user, report_id)
    payload = ai_report_pdf(_report(r))
    _log(db, user, "download", "assistant_pdf", r, request)
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ai-summary-{report_id}.pdf"'},
    )


@router.post("/reports/{report_id}/flag", response_model=AssistantReport)
def flag_report(
    report_id: int,
    body: AssistantFlagIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    r = _load(db, user, report_id)
    entry = f"{ist_now():%Y-%m-%d %H:%M} {user.full_name}: {body.note}"
    r.flagged_note = f"{r.flagged_note}\n{entry}" if r.flagged_note else entry
    _log(db, user, "flag", "assistant_flag", r, request)
    return _report(_load(db, user, report_id))
