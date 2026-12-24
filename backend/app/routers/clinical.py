from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, joinedload

from app.clock import now as ist_now
from app.database import get_db
from app.models import Patient, Admission, AdmissionStatus, Handover, User, Role
from app.schemas import PatientIn, PatientOut, AdmissionIn, AdmissionOut, TransferIn, PatientSearchHit, PatientSearchIn, PatientSearchOut
from app.deps import current_shift, get_current_user, assert_rostered_writer, assert_ward_access, write_audit, ADMINS, REVIEWERS, user_ward_ids, ward_filter
from app.events import record_event

router = APIRouter(tags=["clinical"])


@router.get("/patients", response_model=list[PatientOut])
def list_patients(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.query(Patient).order_by(Patient.name).all()


def _like_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _start_blocked(db: Session, user: User, a: Admission, shift_type, shift_date) -> str | None:
    """Why this user may not start the patient's SBAR, by the same rule that guards starting one."""
    try:
        assert_rostered_writer(db, user, a.ward_id, shift_type, shift_date, a.id)
    except HTTPException as e:
        return str(e.detail)
    return None


@router.post("/patients/search", response_model=PatientSearchOut)
def search_patients(
    body: PatientSearchIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Search currently admitted patients by name, MRN/UHID or bed.

    Only admissions in wards the caller can access are searched, so a miss never
    reveals patients elsewhere. It is a POST so that names stay out of the URL,
    which web servers log. It never changes a record.
    """
    term = " ".join(body.q.split())
    if len(term) < 2:
        return PatientSearchOut(query=term, total=0, results=[])
    allowed = user_ward_ids(db, user)
    pattern = f"%{_like_escape(term.lower())}%"
    base = (
        db.query(Admission)
        .join(Patient, Admission.patient_id == Patient.id)
        .filter(
            Admission.status == AdmissionStatus.active,
            ward_filter(Admission.ward_id, allowed),
            or_(
                func.lower(Patient.name).like(pattern, escape="\\"),
                func.lower(func.coalesce(Patient.mrn, "")).like(pattern, escape="\\"),
                func.lower(Admission.bed_number).like(pattern, escape="\\"),
            ),
        )
    )
    total = base.count()
    rows = (
        base.options(joinedload(Admission.patient), joinedload(Admission.ward))
        .order_by(Patient.name, Admission.bed_number)
        .limit(body.limit)
        .all()
    )
    shift_type, shift_date = current_shift()
    handovers = {}
    if rows:
        for h in (
            db.query(Handover)
            .filter(
                Handover.admission_id.in_([a.id for a in rows]),
                Handover.shift_type == shift_type,
                Handover.shift_date == shift_date,
            )
            .all()
        ):
            handovers[h.admission_id] = h
    results = []
    for a in rows:
        h = handovers.get(a.id)
        results.append(
            PatientSearchHit(
                admission_id=a.id,
                patient_id=a.patient_id,
                name=a.patient.name,
                age=a.patient.age,
                sex=a.patient.sex.value if hasattr(a.patient.sex, "value") else str(a.patient.sex),
                mrn=a.patient.mrn,
                ward_id=a.ward_id,
                ward_name=a.ward.name,
                bed_number=a.bed_number,
                risk_level=h.risk_level.value if h else None,
                handover_id=h.id if h else None,
                handover_status=h.status.value if h else None,
                start_blocked=None if h else _start_blocked(db, user, a, shift_type, shift_date),
            )
        )
    return PatientSearchOut(query=term, total=total, results=results)


@router.post("/patients", response_model=PatientOut)
def create_patient(
    body: PatientIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    data = body.model_dump()
    mrn = (data.get("mrn") or "").strip() or None
    data["mrn"] = mrn
    if mrn:
        taken = db.query(Patient).filter(func.lower(Patient.mrn) == mrn.lower()).first()
        if taken:
            raise HTTPException(400, "MRN / UHID already exists")
    p = Patient(**data)
    db.add(p)
    db.commit()
    db.refresh(p)
    write_audit(db, user, "create", "patient", p.id, request=request)
    return p


@router.get("/admissions", response_model=list[AdmissionOut])
def list_admissions(
    ward_id: int | None = None,
    status: AdmissionStatus | None = AdmissionStatus.active,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(Admission).options(joinedload(Admission.patient), joinedload(Admission.ward))
    allowed = user_ward_ids(db, user)
    q = q.filter(ward_filter(Admission.ward_id, allowed))
    if ward_id:
        assert_ward_access(db, user, ward_id)
        q = q.filter(Admission.ward_id == ward_id)
    if status:
        q = q.filter(Admission.status == status)
    return q.order_by(Admission.bed_number).all()


@router.post("/admissions", response_model=AdmissionOut)
def create_admission(
    body: AdmissionIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    assert_ward_access(db, user, body.ward_id)
    if not db.get(Patient, body.patient_id):
        raise HTTPException(404, "Patient not found")
    a = Admission(**body.model_dump())
    db.add(a)
    db.flush()
    patient = db.get(Patient, a.patient_id)
    record_event(
        db,
        kind="admission",
        title="New admission",
        body=f"{patient.name if patient else 'Patient'} admitted to bed {a.bed_number}",
        patient_id=a.patient_id,
        ward_id=a.ward_id,
        entity_key=f"admission:{a.id}",
    )
    db.commit()
    db.refresh(a)
    write_audit(db, user, "create", "admission", a.id, request=request)
    return (
        db.query(Admission)
        .options(joinedload(Admission.patient), joinedload(Admission.ward))
        .filter(Admission.id == a.id)
        .first()
    )


@router.post("/admissions/{admission_id}/transfer", response_model=AdmissionOut)
def transfer_admission(
    admission_id: int,
    body: TransferIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    a = db.get(Admission, admission_id)
    if not a or a.status != AdmissionStatus.active:
        raise HTTPException(404, "Active admission not found")
    assert_ward_access(db, user, a.ward_id)
    assert_ward_access(db, user, body.ward_id)
    a.status = AdmissionStatus.transferred
    a.discharged_at = ist_now()
    new_a = Admission(
        patient_id=a.patient_id,
        ward_id=body.ward_id,
        bed_number=body.bed_number,
        diagnosis=a.diagnosis,
        reason_for_admission=a.reason_for_admission,
        status=AdmissionStatus.active,
    )
    db.add(new_a)
    db.commit()
    write_audit(db, user, "transfer", "admission", a.id, {"to_ward": body.ward_id}, request)
    return (
        db.query(Admission)
        .options(joinedload(Admission.patient), joinedload(Admission.ward))
        .filter(Admission.id == new_a.id)
        .first()
    )


@router.post("/admissions/{admission_id}/discharge")
def discharge(
    admission_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.role not in REVIEWERS | ADMINS and user.role != Role.nursing_officer:
        raise HTTPException(403, "Cannot discharge")
    a = db.get(Admission, admission_id)
    if not a:
        raise HTTPException(404, "Admission not found")
    assert_ward_access(db, user, a.ward_id)
    a.status = AdmissionStatus.discharged
    a.discharged_at = ist_now()
    db.commit()
    write_audit(db, user, "discharge", "admission", a.id, request=request)
    return {"ok": True}
