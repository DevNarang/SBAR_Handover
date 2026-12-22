"""Records behind an AI Assistant summary.

Everything counted, sorted or shown as a fact is computed here, never by the model.
This is also where identifying details are removed before anything leaves the server.
"""

import re
from datetime import date, datetime

from sqlalchemy.orm import Session, joinedload

from app.models import (
    Admission,
    AdmissionStatus,
    Escalation,
    EscalationStatus,
    Handover,
    HandoverStatus,
    Patient,
    RiskLevel,
    ShiftType,
    Task,
    TaskStatus,
    User,
    Ward,
)
from app.vitals import display_vitals

SHIFT_ORDER = {ShiftType.morning: 0, ShiftType.afternoon: 1, ShiftType.evening: 2}
RISK_ORDER = {RiskLevel.critical.value: 0, RiskLevel.watch.value: 1, None: 2, RiskLevel.stable.value: 3}
PRIORITY_ORDER = {"critical": 0, "urgent": 0, "high": 1, "medium": 2, "low": 3}
EARLIER_HANDOVERS = 2
NO_SBAR = "No SBAR this shift"


def shift_label(shift_type: str, shift_date: str) -> str:
    return f"{shift_type.capitalize()} SBAR {shift_date}"


def _bed_key(bed: str) -> list:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"(\d+)", bed or "") if p]


def _iso(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") if value else None


class Bundle:
    """Numbered source records for one patient, or for every active patient in a ward."""

    def __init__(self, scope: str, ward: Ward, shift_type: ShiftType, shift_date: date):
        self.scope = scope
        self.ward = ward
        self.shift_type = shift_type
        self.shift_date = shift_date
        self.records: list[dict] = []
        self.patients: list[dict] = []
        self.stamps: list[datetime] = []

    def add(self, admission_id: int, kind: str, id: int, label: str, data: dict, stamp: datetime | None, **extra) -> dict:
        if self.scope == "ward" and kind != "admission":
            label = f"{self.records[-1]['bed']} · {label}"
        bed = data["bed"] if kind == "admission" else self.records[-1]["bed"]
        record = {
            "n": len(self.records) + 1,
            "admission_id": admission_id,
            "kind": kind,
            "id": id,
            "label": label,
            "bed": bed,
            **extra,
            "data": data,
        }
        self.records.append(record)
        if stamp:
            self.stamps.append(stamp)
        return record

    @property
    def data_as_of(self) -> datetime | None:
        return max(self.stamps, default=None)

    @property
    def sources(self) -> list[dict]:
        return [{"n": r["n"], "kind": r["kind"], "id": r["id"], "label": r["label"]} for r in self.records]


def _handover_data(h: Handover) -> dict:
    return {
        "diagnosis": h.diagnosis,
        "reason_for_admission": h.reason_for_admission,
        "current_situation": h.current_situation,
        "immediate_concern": h.immediate_concern,
        "critical_flag": h.critical_flag,
        "medical_history": h.medical_history or [],
        "surgical_history": h.surgical_history or [],
        "medications": h.medications or [],
        "allergies": h.allergies or [],
        "nkda": h.nkda,
        "vitals": display_vitals(h.vitals),
        "vitals_recorded_at": (h.vitals or {}).get("recorded_at"),
        "system_exams": h.system_exams or {},
        "significant_findings": h.significant_findings,
        "diagnostics": h.diagnostics or [],
        "immediate_treatment": h.immediate_treatment,
        "nursing_care": h.nursing_care,
        "team_communication": h.team_communication,
        "expected_discharge_date": str(h.expected_discharge_date) if h.expected_discharge_date else None,
        "follow_up": h.follow_up,
        "home_care_needs": h.home_care_needs,
        "risk_level": h.risk_level.value,
        "risk_override_reason": h.risk_override_reason,
    }


def _add_patient(bundle: Bundle, a: Admission, handovers: list[Handover], tasks: list[Task], escalations: list[Escalation]) -> None:
    p = a.patient
    rec = {
        "admission": bundle.add(
            a.id,
            "admission",
            a.id,
            f"Admission, bed {a.bed_number}",
            {
                "bed": a.bed_number,
                "age": p.age,
                "sex": p.sex.value,
                "diagnosis": a.diagnosis,
                "reason_for_admission": a.reason_for_admission,
                "admitted_on": str(a.admitted_at.date()) if a.admitted_at else None,
            },
            a.admitted_at,
        ),
        "handovers": [
            bundle.add(
                a.id,
                "handover",
                h.id,
                f"{shift_label(h.shift_type.value, str(h.shift_date))} ({h.status.value.replace('_', ' ')})",
                _handover_data(h),
                h.updated_at,
                shift=h.shift_type.value,
                date=str(h.shift_date),
                status=h.status.value,
                author_role=h.author.role.value if h.author else None,
            )
            for h in handovers
        ],
        "tasks": [
            bundle.add(
                a.id,
                "task",
                t.id,
                f"Task: {t.title} ({t.priority})",
                {"title": t.title, "priority": t.priority, "due_at": _iso(t.due_at)},
                t.created_at,
                status=t.status.value,
            )
            for t in tasks
        ],
        "escalations": [
            bundle.add(
                a.id,
                "escalation",
                e.id,
                f"{e.severity.value.capitalize()} escalation ({e.status.value.replace('_', ' ')})",
                {"severity": e.severity.value, "description": e.description, "raised_at": _iso(e.created_at)},
                e.created_at,
                status=e.status.value,
            )
            for e in escalations
        ],
    }
    current = rec["handovers"][0] if rec["handovers"] else None
    if current and (current["shift"], current["date"]) != (bundle.shift_type.value, str(bundle.shift_date)):
        current = None
    bundle.patients.append({**rec, "row": a, "current": current, "latest": rec["handovers"][0] if rec["handovers"] else None})


def _task_key(t: Task):
    return PRIORITY_ORDER.get((t.priority or "").lower(), 4), t.due_at or datetime.max, t.id


def _build(db: Session, bundle: Bundle, admissions: list[Admission], earlier: int) -> Bundle:
    ids = [a.id for a in admissions] or [0]
    q = db.query(Handover).options(joinedload(Handover.author)).filter(Handover.admission_id.in_(ids))
    if earlier:
        q = q.filter(Handover.shift_date <= bundle.shift_date)
    else:
        q = q.filter(Handover.shift_date == bundle.shift_date, Handover.shift_type == bundle.shift_type)
    chosen = (bundle.shift_date, SHIFT_ORDER[bundle.shift_type])
    by_admission: dict[int, list[Handover]] = {}
    past: dict[int, int] = {}
    for h in sorted(q.all(), key=lambda h: (h.shift_date, SHIFT_ORDER[h.shift_type]), reverse=True):
        when = (h.shift_date, SHIFT_ORDER[h.shift_type])
        if when > chosen:
            continue
        if when < chosen:
            past[h.admission_id] = past.get(h.admission_id, 0) + 1
            if past[h.admission_id] > earlier:
                continue
        by_admission.setdefault(h.admission_id, []).append(h)
    tasks: dict[int, list[Task]] = {}
    for t in sorted(db.query(Task).filter(Task.admission_id.in_(ids), Task.status != TaskStatus.done).all(), key=_task_key):
        tasks.setdefault(t.admission_id, []).append(t)
    escalations: dict[int, list[Escalation]] = {}
    rows = (
        db.query(Escalation)
        .options(joinedload(Escalation.handover))
        .join(Handover)
        .filter(Handover.admission_id.in_(ids), Escalation.status != EscalationStatus.resolved)
        .order_by(Escalation.created_at.desc(), Escalation.id.desc())
        .all()
    )
    for e in rows:
        escalations.setdefault(e.handover.admission_id, []).append(e)
    for a in admissions:
        _add_patient(bundle, a, by_admission.get(a.id, []), tasks.get(a.id, []), escalations.get(a.id, []))
    return bundle


def patient_bundle(db: Session, a: Admission, shift_type: ShiftType, shift_date: date) -> Bundle:
    return _build(db, Bundle("patient", a.ward, shift_type, shift_date), [a], EARLIER_HANDOVERS)


def ward_bundle(db: Session, ward: Ward, shift_type: ShiftType, shift_date: date) -> Bundle:
    admissions = (
        db.query(Admission)
        .options(joinedload(Admission.patient), joinedload(Admission.ward))
        .filter(Admission.ward_id == ward.id, Admission.status == AdmissionStatus.active)
        .all()
    )
    bundle = _build(db, Bundle("ward", ward, shift_type, shift_date), admissions, 0)
    bundle.patients.sort(key=lambda p: (RISK_ORDER[_risk(p)], _bed_key(p["row"].bed_number)))
    return bundle


# --- Facts -----------------------------------------------------------------


def _risk(p: dict) -> str | None:
    return p["current"]["data"]["risk_level"] if p["current"] else None


def _status(p: dict) -> str:
    return p["current"]["status"] if p["current"] else "missing"


def allergy_text(rows: list) -> str:
    parts = []
    for r in rows or []:
        if isinstance(r, dict) and (r.get("allergen") or "").strip():
            reaction = (r.get("reaction") or "").strip()
            parts.append(r["allergen"].strip() + (f" ({reaction})" if reaction else ""))
    return ", ".join(parts)


def _allergies(p: dict) -> dict:
    for h in p["handovers"]:
        d = h["data"]
        text = allergy_text(d["allergies"])
        if not text and not d["nkda"]:
            continue
        origin = "" if h is p["current"] else f", from {shift_label(h['shift'], h['date'])}"
        return {"kind": "allergy", "text": f"Allergy: {text}{origin}"} if text else {"kind": "nkda", "text": f"NKDA{origin}"}
    return {"kind": "not_recorded", "text": "Allergies not recorded"}


def _identity(p: dict) -> dict:
    a = p["row"]
    return {
        "admission_id": a.id,
        "bed": a.bed_number,
        "name": a.patient.name,
        "age": a.patient.age,
        "sex": a.patient.sex.value,
        "risk": _risk(p),
        "status": _status(p),
        "handover_id": p["current"]["id"] if p["current"] else None,
    }


def patient_facts(bundle: Bundle) -> dict:
    p = bundle.patients[0]
    latest = p["latest"]
    d = latest["data"] if latest else {}
    v = d.get("vitals") or display_vitals(None)
    recorded = any(value != "—" for value in v.values())
    bp = "—" if v["BP Systolic"] == v["BP Diastolic"] == "—" else f"{v['BP Systolic'].split()[0]}/{v['BP Diastolic'].split()[0]} mmHg"
    return {
        **_identity(p),
        "diagnosis": d.get("diagnosis") or p["row"].diagnosis,
        "reason_for_admission": d.get("reason_for_admission") or p["row"].reason_for_admission,
        "admitted_on": p["admission"]["data"]["admitted_on"],
        "allergies": _allergies(p),
        "vitals": [
            {"label": "Temp", "value": v["Temp"]},
            {"label": "BP", "value": bp},
            {"label": "Pulse", "value": v["Pulse Rate"]},
            {"label": "Resp", "value": v["Resp. Rate"]},
            {"label": "SpO₂", "value": v["SpO₂"]},
            {"label": "O₂ Support", "value": v["O₂ Support"]},
        ],
        "vitals_source": latest["label"] if latest and recorded else None,
        "vitals_recorded_at": d.get("vitals_recorded_at") if recorded else None,
        "open_tasks": len(p["tasks"]),
        "open_escalations": len(p["escalations"]),
    }


def clip(text: str | None, length: int = 180) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= length else text[:length].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _next_action(p: dict) -> str:
    if p["tasks"]:
        t = p["tasks"][0]["data"]
        return f"{clip(t['title'])} ({t['priority']})"
    if not p["current"]:
        return NO_SBAR
    if p["current"]["status"] == HandoverStatus.draft.value:
        return "SBAR still draft"
    d = p["current"]["data"]
    return clip(d["nursing_care"] or d["follow_up"]) or "Not recorded"


def ward_facts(bundle: Bundle) -> dict:
    risks = [_risk(p) for p in bundle.patients]
    statuses = [_status(p) for p in bundle.patients]
    return {
        "counts": {
            "patients": len(bundle.patients),
            "critical": risks.count("critical"),
            "watch": risks.count("watch"),
            "open_escalations": sum(len(p["escalations"]) for p in bundle.patients),
            "submitted": sum(s not in ("missing", HandoverStatus.draft.value) for s in statuses),
            "total": len(bundle.patients),
        },
        "rows": [{**_identity(p), "next_action": _next_action(p)} for p in bundle.patients],
    }


# --- Privacy ---------------------------------------------------------------

_TITLES = {"dr", "mr", "mrs", "ms", "miss", "smt", "shri", "sri", "sister", "brother", "staff", "nurse", "matron", "prof", "sr", "jr", "baby"}
# Job words in staff account names; removing these would strip ordinary clinical text.
_JOB_WORDS = {"admin", "doctor", "department", "head", "hospital", "medical", "nursing", "officer", "super", "superintendent", "supervisor", "surgical", "test", "user", "ward"}
_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*", re.I), "[email]"),
    (re.compile(r"\b(?:UHID|MRN|MRD)(?:\s*(?:no|number))?[\s.:#-]*(?=[\w/-]*\d)[\w/-]+", re.I), "[id]"),
    (re.compile(r"(?<!\d)\d{4}[ -]\d{4}[ -]\d{4}(?!\d)"), "[id]"),
    (re.compile(r"(?<![\w.])(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)"), "[phone]"),
    (re.compile(r"(?<![\w.])(?:\+?91[\s-]?|0)?[6-9]\d{2}[\s-]\d{3}[\s-]\d{4}(?!\d)"), "[phone]"),
    (re.compile(r"(?<![\w.])\(?0\d{2,4}\)?[\s-]?\d{6,8}(?!\d)"), "[phone]"),
    (re.compile(r"(?<![\w.])\+?\d{10,14}(?!\d)"), "[phone]"),
]


def _name_regex(words: str) -> str:
    return r"(?<!\w)" + r"[\s.]+".join(re.escape(w) for w in words.split()) + r"(?!\w)"


def _name_parts(name: str) -> list[str]:
    words = [w.strip(".,()") for w in name.split()]
    return [w for w in words if len(w) >= 3 and w.lower() not in _TITLES | _JOB_WORDS]


class Scrubber:
    """Swaps patient names for P01, P02… and removes other identifiers. `restore` puts names back."""

    def __init__(self, db: Session, bundle: Bundle):
        self.names: dict[str, str] = {}
        self.labels: dict[int, str] = {}
        full: dict[str, str] = {}
        parts: dict[str, str] = {}
        ids: set[str] = set()
        self._own: dict[int, dict[str, str]] = {}

        ward_patients = {p["row"].patient_id for p in bundle.patients}
        nearby = {
            pid
            for (pid,) in db.query(Admission.patient_id).filter(
                Admission.ward_id == bundle.ward.id, Admission.status == AdmissionStatus.active
            )
        }
        for number, p in enumerate(bundle.patients, 1):
            a = p["row"]
            label = f"P{number:02d}"
            self.labels[a.id] = label
            self.names[label] = a.patient.name
            key = " ".join(a.patient.name.lower().split())
            full[key] = "[name]" if key in full else label
            own = self._own[a.id] = {key: label}
            for part in _name_parts(a.patient.name):
                own[part.lower()] = label
                parts[part.lower()] = label if part.lower() not in parts else "[name]"
        for pid, name, mrn in db.query(Patient.id, Patient.name, Patient.mrn):
            if mrn and (len(mrn) >= 5 or not mrn.isdigit()):
                ids.add(mrn.lower())
            if pid not in ward_patients:
                full.setdefault(" ".join(name.lower().split()), "[another patient]")
                if pid in nearby:
                    for part in _name_parts(name):
                        parts.setdefault(part.lower(), "[another patient]")
        for u in db.query(User.full_name, User.employee_id):
            full.setdefault(" ".join(u.full_name.lower().split()), "[staff]")
            plain = " ".join(w for w in u.full_name.split() if w.strip(".").lower() not in _TITLES)
            full.setdefault(plain.lower(), "[staff]")
            for part in _name_parts(u.full_name):
                parts.setdefault(part.lower(), "[staff]")
            if u.employee_id and len(u.employee_id) >= 4:
                ids.add(u.employee_id.lower())

        self._swap = {**parts, **full}
        self._names_re = self._compile(self._swap)
        self._ids_re = self._compile(ids)

    @staticmethod
    def _compile(words) -> re.Pattern | None:
        words = sorted((w for w in words if w), key=len, reverse=True)
        return re.compile("|".join(_name_regex(w) for w in words), re.I) if words else None

    def text(self, value: str, admission_id: int | None = None) -> str:
        own = self._own.get(admission_id, {})

        def swap(m: re.Match) -> str:
            key = re.sub(r"[\s.]+", " ", m.group(0).lower()).strip()
            return own.get(key) or self._swap.get(key) or self._swap.get(m.group(0).lower(), "[name]")

        # "P98" in a note is a pulse, not patient label P98.
        value = re.sub(r"\bP(\d{2,})\b", r"P \1", value)
        for pattern, label in _PATTERNS:
            value = pattern.sub(label, value)
        if self._ids_re:
            value = self._ids_re.sub("[id]", value)
        return self._names_re.sub(swap, value) if self._names_re else value

    def scrub(self, value, admission_id: int | None = None):
        if isinstance(value, str):
            return self.text(value, admission_id)
        if isinstance(value, dict):
            return {k: self.scrub(v, admission_id) for k, v in value.items()}
        if isinstance(value, list):
            return [self.scrub(v, admission_id) for v in value]
        return value

    def restore(self, text: str) -> str:
        return re.sub(r"\bP\d{2,}\b", lambda m: self.names.get(m.group(0), m.group(0)), text)


def model_records(bundle: Bundle, scrubber: Scrubber) -> dict:
    """What the model may see: numbered records with identifying details removed."""
    records = []
    for r in bundle.records:
        data = {k: v for k, v in r["data"].items() if v not in (None, "", [], {})}
        records.append(
            {
                "source": r["n"],
                "admission_id": r["admission_id"],
                "patient": scrubber.labels[r["admission_id"]],
                "kind": r["kind"],
                **{k: r[k] for k in ("shift", "date", "status", "author_role") if r.get(k)},
                "data": scrubber.scrub(data, r["admission_id"]),
            }
        )
    return {
        "scope": bundle.scope,
        "shift": bundle.shift_type.value,
        "date": str(bundle.shift_date),
        "patients_without_sbar_this_shift": [scrubber.labels[p["row"].id] for p in bundle.patients if not p["current"]],
        "records": records,
    }
