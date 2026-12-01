from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

TEAL = colors.HexColor("#0f6b6b")
LINE = colors.HexColor("#d7e3e3")
MUTED = colors.HexColor("#5b6b6b")

SHIFT_WINDOWS = {
    "morning": "08:00–13:59",
    "afternoon": "14:00–19:59",
    "evening": "20:00–07:59",
}


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("HTitle", parent=base["Title"], fontSize=14, textColor=TEAL, leading=18, spaceAfter=2),
        "sub": ParagraphStyle("HSub", parent=base["Normal"], fontSize=10, textColor=MUTED, alignment=1, spaceAfter=10),
        "h": ParagraphStyle("HHead", parent=base["Heading2"], fontSize=11, textColor=TEAL, spaceBefore=8, spaceAfter=6),
        "body": ParagraphStyle("HBody", parent=base["BodyText"], fontSize=9, leading=12),
        "cell": ParagraphStyle("HCell", parent=base["BodyText"], fontSize=8, leading=10),
        "label": ParagraphStyle("HLabel", parent=base["BodyText"], fontSize=9, leading=12, textColor=MUTED),
    }


def _esc(value) -> str:
    text = "—" if value in (None, "") else str(value)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")


def _pairs(rows, a: str, b: str) -> str:
    if not rows:
        return "—"
    parts = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        parts.append(f"{row.get(a) or ''} {row.get(b) or ''}".strip())
    return "; ".join(p for p in parts if p) or "—"


def _meds(rows) -> str:
    if not rows:
        return "—"
    parts = []
    for row in rows:
        if isinstance(row, dict):
            parts.append(" ".join(str(row.get(k) or "") for k in ("name", "dose", "route", "frequency")).strip())
    return "; ".join(p for p in parts if p) or "—"


def _vitals(vitals: dict | None) -> str:
    if not vitals:
        return "—"
    return ", ".join(f"{k} {v}" for k, v in vitals.items())


def _kv_table(rows: list[tuple[str, str]], styles) -> Table:
    data = [[Paragraph(f"<b>{_esc(k)}</b>", styles["label"]), Paragraph(_esc(v), styles["body"])] for k, v in rows]
    table = Table(data, colWidths=[42 * mm, 138 * mm])
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("BOX", (0, 0), (-1, -1), 0.4, LINE),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, LINE),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f4fafa")),
            ]
        )
    )
    return table


def _build(story_fn, title: str) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=12 * mm)
    styles = _styles()
    story = [
        Paragraph("ALL INDIA INSTITUTE OF MEDICAL SCIENCES, BIBINAGAR", styles["title"]),
        Paragraph("Nurse’s Clinical Handover Sheet", styles["sub"]),
    ]
    story_fn(story, styles)
    doc.build(story)
    return buf.getvalue()


def handover_pdf(h: dict, extras: dict) -> bytes:
    def story_fn(story, styles):
        story.extend(_shift_block(h, extras, styles))
        story.append(Paragraph("Patient List", styles["h"]))
        story.append(_patient_table([_patient_row(h, extras)], styles))
        story.append(Paragraph("Clinical Handover Details", styles["h"]))
        story.append(_detail_table(h, extras, styles))

    name = ((h.get("patient") or {}).get("name")) or "Patient"
    return _build(story_fn, f"SBAR handover — {name}")


def ward_handover_pdf(meta: dict, patients: list[dict]) -> bytes:
    def story_fn(story, styles):
        story.extend(_shift_block(meta, meta, styles))
        story.append(Paragraph("Patient List", styles["h"]))
        story.append(_patient_table([_patient_row(p, p.get("extras") or {}) for p in patients], styles))
        for p in patients:
            who = ((p.get("patient") or {}).get("name")) or "Patient"
            story.append(Paragraph(f"Clinical Handover Details — {who}", styles["h"]))
            story.append(_detail_table(p, p.get("extras") or {}, styles))
            story.append(Spacer(1, 8))

    return _build(story_fn, f"Ward SBAR — {meta.get('ward_name') or 'Ward'}")


def notifications_pdf(rows: list[dict]) -> bytes:
    def story_fn(story, styles):
        lines = []
        if not rows:
            lines.append(("Summary", "No notifications in this filter."))
        for row in rows:
            state = "Read" if row.get("read") else "Unread"
            lines.append(
                (
                    row.get("title") or "Notice",
                    f"{row.get('created_at')} · {state} · {row.get('body')} (patient {row.get('patient_name') or '—'}, ward {row.get('ward_name') or '—'})",
                )
            )
        story.append(_kv_table(lines, styles))

    return _build(story_fn, "Notification summary")


def tasks_guide_pdf() -> bytes:
    steps = [
        ("Who it is for", "Nurses and supervisors use Tasks to track follow-up work for a patient during and after a shift."),
        ("What a task is", "A task is a named action tied to one admitted patient, with optional due time and priority. Overdue tasks stay visible until marked done."),
        ("1. Open Tasks", "From Wards & work, open Tasks. The list shows every task on wards you can access."),
        ("2. Add a task", "Type the action, then add it to a patient. From this page it attaches to the first listed patient. From the ward or Recommendation, create a patient-specific task."),
        ("3. Track it", "Change status to in progress or done. Overdue items show a critical badge. Completing the task removes it from the overdue count on the dashboard."),
        ("4. During handover", "Open tasks are included on the patient’s SBAR PDF so the incoming nurse sees what is still outstanding."),
    ]

    def story_fn(story, styles):
        story.append(Paragraph("Tasks — quick guide", styles["h"]))
        story.append(_kv_table(steps, styles))

    return _build(story_fn, "Tasks guide")


def _shift_block(h: dict, extras: dict, styles) -> list:
    admission = h.get("admission") or {}
    shift_type = str(h.get("shift_type") or extras.get("shift_type") or "")
    data = [
        [
            Paragraph(f"<b>Shift Date:</b> {_esc(h.get('shift_date') or extras.get('shift_date'))}", styles["body"]),
            Paragraph(f"<b>Shift Time:</b> {_esc(SHIFT_WINDOWS.get(shift_type, shift_type))}", styles["body"]),
        ],
        [
            Paragraph(f"<b>Ward/Unit:</b> {_esc(admission.get('ward_name') or extras.get('ward_name'))}", styles["body"]),
            Paragraph(f"<b>Written by:</b> {_esc(h.get('author_name') or extras.get('author_name'))}", styles["body"]),
        ],
        [
            Paragraph(f"<b>Received by:</b> {_esc(extras.get('received_by'))}", styles["body"]),
            Paragraph("", styles["body"]),
        ],
    ]
    table = Table(data, colWidths=[90 * mm, 90 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.8, TEAL),
                ("INNERGRID", (0, 0), (-1, -1), 0.3, LINE),
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4fafa")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return [Paragraph("Shift Information", styles["h"]), table]


def _patient_row(h: dict, extras: dict) -> list:
    patient = h.get("patient") or {}
    admission = h.get("admission") or {}
    mrn_bed = " / ".join(p for p in [str(patient.get("mrn") or "—"), str(admission.get("bed_number") or "")] if p)
    return [
        patient.get("name") or "—",
        str(patient.get("age") or "—"),
        mrn_bed,
        h.get("diagnosis") or admission.get("diagnosis") or "—",
        h.get("current_situation") or h.get("status") or "—",
        h.get("nursing_care") or h.get("immediate_treatment") or "—",
        extras.get("escalations") or ("Critical" if h.get("critical_flag") else "—"),
    ]


def _patient_table(rows: list[list], styles) -> Table:
    header = ["Patient Name", "Age", "MRN-Bed", "Diagnosis", "Clinical Status", "Plan", "Escalation Status"]
    data = [[Paragraph(f"<b>{c}</b>", styles["cell"]) for c in header]]
    for row in rows:
        data.append([Paragraph(_esc(c), styles["cell"]) for c in row])
    table = Table(data, colWidths=[28 * mm, 12 * mm, 24 * mm, 30 * mm, 32 * mm, 32 * mm, 22 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TEAL),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.3, LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 3),
                ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )
    return table


def _detail_table(h: dict, extras: dict, styles) -> Table:
    admission = h.get("admission") or {}
    rows = [
        ("Status submitted", h.get("status")),
        ("Diagnosis", h.get("diagnosis") or admission.get("diagnosis")),
        ("Reason for admission", h.get("reason_for_admission") or admission.get("diagnosis")),
        ("Situation", h.get("current_situation")),
        ("Immediate concern", h.get("immediate_concern") or "—"),
        ("Medical history", _pairs(h.get("medical_history"), "item", "notes")),
        ("Surgical history", _pairs(h.get("surgical_history"), "item", "notes")),
        ("Medications", _meds(h.get("medications"))),
        ("Allergies", "NKDA" if h.get("nkda") else _pairs(h.get("allergies"), "allergen", "reaction")),
        ("Vitals", _vitals(h.get("vitals"))),
        ("Significant findings", h.get("significant_findings")),
        ("Immediate treatment", h.get("immediate_treatment")),
        ("Nursing care", h.get("nursing_care")),
        ("Team communication", h.get("team_communication")),
        ("Follow up", h.get("follow_up") or "—"),
        ("Escalations", extras.get("escalations") or "None"),
        ("Tasks", extras.get("tasks") or "None"),
    ]
    return _kv_table(rows, styles)
