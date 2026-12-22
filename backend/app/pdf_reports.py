from datetime import datetime
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import CondPageBreak, Flowable, Paragraph, SimpleDocTemplate, Table, TableStyle

from app.vitals import display_vitals

# Layout follows the hospital's "Nurse's Clinical Handover Sheet" (US Letter, points).
ASSETS = Path(__file__).resolve().parent / "assets"
LOGO = str(ASSETS / "aiims-bibinagar.png")

# Carlito is the open-licensed font with the same metrics as Calibri.
FONT = "Carlito"
BOLD = "Carlito-Bold"
pdfmetrics.registerFont(TTFont(FONT, str(ASSETS / "Carlito.ttf")))
pdfmetrics.registerFont(TTFont(BOLD, str(ASSETS / "Carlito-Bold.ttf")))
pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)

HOSPITAL = "ALL INDIA INSTITUTE OF MEDICAL SCIENCES, BIBINAGAR"
SHEET_TITLE = "Nurse’s Clinical Handover Sheet"

INK = colors.HexColor("#1f374e")
FOOTER = colors.HexColor("#8a97a6")
BANNER = colors.HexColor("#f79646")
BANNER_EDGE = colors.HexColor("#2d1502")
RULE = colors.HexColor("#5b7895")
SHIFT_FILL = colors.HexColor("#f4f7fa")
SHIFT_LINE = colors.HexColor("#d4dde5")
HEAD_FILL = colors.HexColor("#dce6f1")
HEAD_LINE = colors.HexColor("#aab7c4")
LABEL_FILL = colors.HexColor("#eef3f7")
DETAIL_LINE = colors.HexColor("#c4cfd9")

MARGIN_X = 46.8
MARGIN_TOP = 28
MARGIN_BOTTOM = 44

# Detail row padding: the sheet's own spacing first, then tighter if that keeps a patient on one page.
ROW_PADDING = 7.91
TIGHTER_ROW_PADDING = (6.5, 5, 4)

LABEL_WIDTH = 155.5
# Longer text continues in another row, because a row cannot cross a page.
MAX_ROW_LINES = 40
# Patient List cells are a summary; the full text is in the details below it.
SUMMARY_LENGTH = 160
WIDTH = letter[0] - 2 * MARGIN_X

SHIFT_WINDOWS = {
    "morning": "08:00–13:59",
    "afternoon": "14:00–19:59",
    "evening": "20:00–07:59",
}


def _styles():
    def style(name, size, leading, **kw):
        return ParagraphStyle(name, fontName=FONT, fontSize=size, leading=leading, textColor=INK, **kw)

    return {
        "body": style("HBody", 9, 11),
        "cell": style("HCell", 8, 10, alignment=TA_CENTER),
    }


class _Banner(Flowable):
    """Orange title box with the hospital logo."""

    def __init__(self, subtitle: str = SHEET_TITLE):
        super().__init__()
        self.subtitle = subtitle

    def wrap(self, avail_width, avail_height):
        self.width = avail_width
        return avail_width, 50

    def draw(self):
        c = self.canv
        c.setFillColor(BANNER)
        c.setStrokeColor(BANNER_EDGE)
        c.setLineWidth(1.6)
        c.roundRect(0, 0, self.width, 50, 8, stroke=1, fill=1)
        c.setFillColor(colors.white)
        c.rect(8, 8.1, 34, 33.9, stroke=0, fill=1)
        c.drawImage(LOGO, 8, 8.1, 34, 33.9, mask="auto")
        c.setFillColor(INK)
        c.setFont(BOLD, 12.5)
        c.drawCentredString(269.2, 28.9, HOSPITAL)
        c.setFont(BOLD, 15)
        c.drawCentredString(269.2, 10.9, self.subtitle)


class _Heading(Flowable):
    """Section title with a rule across the page."""

    def __init__(self, text: str, above: float = 18):
        super().__init__()
        self.text = text
        self.above = above

    def wrap(self, avail_width, avail_height):
        self.width = avail_width
        return avail_width, self.above + 12

    def draw(self):
        c = self.canv
        c.setFillColor(INK)
        c.setFont(BOLD, 10)
        text = self.text
        while len(text) > 1 and c.stringWidth(text, BOLD, 10) > self.width:
            text = text[:-2].rstrip() + "…"
        c.drawString(0, 16, text)
        c.setStrokeColor(RULE)
        c.setLineWidth(1.1)
        c.line(0, 12, self.width, 12)


def _heading(text: str, above: float = 18) -> list:
    # Never leave a heading alone at the foot of a page.
    return [CondPageBreak(above + 12 + 54), _Heading(text, above)]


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
    if not any(v not in (None, "") for k, v in (vitals or {}).items() if k != "recorded_at"):
        return "—"
    items = [f"{label}: {value}".replace(" ", "\u00a0") for label, value in display_vitals(vitals).items()]
    lines = [" | ".join(items[:3]), " | ".join(items[3:6]), items[6].replace("\u00a0", " ")]
    recorded = _when(vitals.get("recorded_at"))
    if recorded:
        lines[2] += f" | Recorded: {recorded}"
    return "\n".join(lines)


def _when(value) -> str:
    try:
        return datetime.fromisoformat(str(value)).strftime("%d %b %Y, %H:%M")
    except ValueError:
        return ""


def _table(data, widths, commands, **kw) -> Table:
    table = Table(data, colWidths=widths, **kw)
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), *commands]))
    return table


def _padding(x: float, y: float, first=(0, 0), last=(-1, -1)) -> list:
    return [
        ("LEFTPADDING", first, last, x),
        ("RIGHTPADDING", first, last, x),
        ("TOPPADDING", first, last, y),
        ("BOTTOMPADDING", first, last, y),
    ]


def _row_parts(value) -> list:
    lines = simpleSplit(str(value or ""), FONT, 9, WIDTH - LABEL_WIDTH - 12)
    if len(lines) <= MAX_ROW_LINES:
        return [value]
    return ["\n".join(lines[i : i + MAX_ROW_LINES]) for i in range(0, len(lines), MAX_ROW_LINES)]


def _summary(value) -> str:
    text = " ".join(str(value).split())
    return text if len(text) <= SUMMARY_LENGTH else text[:SUMMARY_LENGTH].rstrip() + "…"


def _kv_table(rows: list[tuple[str, str]], styles, padding: float = ROW_PADDING) -> Table:
    data = []
    for label, value in rows:
        for n, part in enumerate(_row_parts(value)):
            heading = f"{label} (continued)" if n else label
            data.append([Paragraph(f"<b>{_esc(heading)}</b>", styles["body"]), Paragraph(_esc(part), styles["body"])])
    return _table(
        data,
        [LABEL_WIDTH, WIDTH - LABEL_WIDTH],
        [
            *_padding(6, padding),
            ("GRID", (0, 0), (-1, -1), 0.45, DETAIL_LINE),
            ("BACKGROUND", (0, 0), (0, -1), LABEL_FILL),
        ],
    )


def _footer(text: str):
    def draw(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(FOOTER)
        canvas.setFont(FONT, 8)
        canvas.drawCentredString(letter[0] / 2, 26, text)
        canvas.restoreState()

    return draw


def _build(story_fn, title: str, subtitle: str = SHEET_TITLE, footer: str | None = None) -> bytes:
    return _render(story_fn, title, subtitle, footer)[0]


def _render(story_fn, title: str, subtitle: str = SHEET_TITLE, footer: str | None = None) -> tuple[bytes, int]:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        title=title,
        leftMargin=MARGIN_X - 6,  # the frame adds 6pt of padding on every side
        rightMargin=MARGIN_X - 6,
        topMargin=MARGIN_TOP - 6,
        bottomMargin=MARGIN_BOTTOM - 6,
    )
    story = [_Banner(subtitle)]
    page_footer = _footer(footer or subtitle)
    story_fn(story, _styles())
    doc.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    return buf.getvalue(), doc.page


def handover_pdf(h: dict, extras: dict) -> bytes:
    name = ((h.get("patient") or {}).get("name")) or "Patient"

    def render(padding: float) -> tuple[bytes, int]:
        def story_fn(story, styles):
            story.extend(_shift_block(h, extras, styles))
            story.extend(_heading("Patient List"))
            story.append(_patient_table([_patient_row(h, extras)], styles))
            story.extend(_heading("Clinical Handover Details"))
            story.append(_detail_table(h, extras, styles, padding))

        return _render(story_fn, f"SBAR handover — {name}")

    normal, pages = render(ROW_PADDING)
    if pages > 1:
        for padding in TIGHTER_ROW_PADDING:
            tighter, pages = render(padding)
            if pages == 1:
                return tighter
    return normal


def ward_handover_pdf(meta: dict, patients: list[dict]) -> bytes:
    def story_fn(story, styles):
        story.extend(_shift_block(meta, meta, styles))
        story.extend(_heading("Patient List"))
        story.append(_patient_table([_patient_row(p, p.get("extras") or {}) for p in patients], styles))
        for p in patients:
            who = ((p.get("patient") or {}).get("name")) or "Patient"
            story.extend(_heading(f"Clinical Handover Details — {who}"))
            story.append(_detail_table(p, p.get("extras") or {}, styles))

    return _build(story_fn, f"Ward SBAR — {meta.get('ward_name') or 'Ward'}")


def notifications_pdf(rows: list[dict]) -> bytes:
    def story_fn(story, styles):
        story.extend(_heading("Notification summary", above=26))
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
        story.extend(_heading("Tasks — quick guide", above=26))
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
    table = _table(
        data,
        [WIDTH / 2, WIDTH / 2],
        [
            *_padding(6, 4.5),
            ("GRID", (0, 0), (-1, -1), 0.6, SHIFT_LINE),
            ("BACKGROUND", (0, 0), (-1, -1), SHIFT_FILL),
        ],
    )
    return [*_heading("Shift Information", above=26), table]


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
        data.append([Paragraph(_esc(_summary(c)), styles["cell"]) for c in row])
    return _table(
        data,
        [80, 36.6, 54.9, 80, 91.5, 57.2, 118.2],
        [
            *_padding(3, 8),
            *_padding(3, 9, last=(-1, 0)),
            ("GRID", (0, 0), (-1, -1), 0.6, HEAD_LINE),
            ("BACKGROUND", (0, 0), (-1, 0), HEAD_FILL),
        ],
        repeatRows=1,
    )


def _detail_table(h: dict, extras: dict, styles, padding: float = ROW_PADDING) -> Table:
    admission = h.get("admission") or {}
    rows = [
        ("Status submitted", str(h.get("status") or "").replace("_", " ").capitalize()),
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
    return _kv_table([(f"{label}:", value) for label, value in rows], styles, padding)


AI_NOTICE = "AI draft — verify against the chart before acting."


def _cited(statement: dict) -> str:
    marks = "".join(f" [{n}]" for n in statement.get("sources") or [])
    return f"{statement['text']}{marks}"


def ai_report_pdf(report: dict) -> bytes:
    """One saved AI Assistant report. Shows what was stored; nothing is worked out again."""
    facts, narrative = report["facts"], report["narrative"]
    patient = report["scope"] == "patient"
    offline = report["provider"] == "fallback"

    def story_fn(story, styles):
        story.extend(_heading(AI_NOTICE, above=26))
        about = [
            ("Ward / shift", f"{report['ward_name']}, {report['shift_type']} shift {report['shift_date']}"),
            ("Generated", f"{_when(report['generated_at'])} IST by {report['generated_by']}"),
            ("Data as of", f"{_when(report['data_as_of'])} IST" if report["data_as_of"] else "—"),
            ("Source", "Basic (AI offline): recorded fields only" if offline else "AI, from the records listed below"),
        ]
        if report["question"]:
            about.append(("Question", report["question"]))
        if narrative["answer"]:
            about.append(("Answer", _cited(narrative["answer"])))
        story.append(_kv_table(about, styles, 5))

        if patient:
            who = f"{facts['bed']} · {facts['name']} · {facts['age']} / {facts['sex']}"
            story.extend(_heading(who))
            vitals = " | ".join(f"{v['label']}: {v['value']}".replace(" ", "\u00a0") for v in facts["vitals"])
            if facts["vitals_source"]:
                vitals += f"\nFrom {facts['vitals_source']}"
                if _when(facts["vitals_recorded_at"]):
                    vitals += f", recorded {_when(facts['vitals_recorded_at'])}"
            rows = [
                ("Diagnosis", facts["diagnosis"]),
                ("Risk / SBAR", f"{facts['risk'] or 'not recorded'} / {facts['status'].replace('_', ' ')}"),
                ("Allergies", facts["allergies"]["text"]),
                ("Vitals", vitals),
            ]
            story.append(_kv_table(rows + [(s["title"], _cited(s)) for s in narrative["sections"]], styles, 5))
        else:
            c = facts["counts"]
            story.extend(_heading("Ward overview"))
            rows = [
                ("Patients", f"{c['patients']} ({c['critical']} critical, {c['watch']} on watch)"),
                ("Open escalations", str(c["open_escalations"])),
                ("SBARs submitted", f"{c['submitted']}/{c['total']}"),
            ]
            story.append(_kv_table(rows + [("Overview", _cited(s)) for s in narrative["sections"]], styles, 5))
            if facts["rows"]:
                story.extend(_heading("Patients"))
                story.append(_ai_ward_table(facts["rows"], narrative["concerns"], styles))

        story.extend(_heading("Not recorded"))
        story.append(_kv_table([("Gaps in the records", "\n".join(narrative["not_recorded"]) or "None found")], styles, 5))
        if report["sources"]:
            # Short rows, and room for the first one, so the heading is never left alone on a page.
            story.append(CondPageBreak(170))
            story.extend(_heading("Sources"))
            lines = [f"[{s['n']}] {s['label']}" for s in report["sources"]]
            chunks = [lines[i : i + 8] for i in range(0, len(lines), 8)]
            rows = [("Records used", "\n".join(c)) for c in chunks]
            story.append(_kv_table(rows, styles, 5))

    subtitle = "AI Patient Summary" if patient else "AI Ward Summary"
    return _build(story_fn, f"{subtitle} — {report['title']}", subtitle, AI_NOTICE)


def _ai_ward_table(rows: list[dict], concerns: list[dict], styles) -> Table:
    concern = {c["admission_id"]: _cited(c) for c in concerns}
    data = [[Paragraph(f"<b>{h}</b>", styles["cell"]) for h in ("Bed", "Patient", "Risk", "Key concern", "Next action on record", "SBAR")]]
    for r in rows:
        cells = [
            r["bed"],
            r["name"],
            r["risk"] or "not recorded",
            concern.get(r["admission_id"], "—"),
            r["next_action"],
            r["status"].replace("_", " "),
        ]
        data.append([Paragraph(_esc(c), styles["cell"]) for c in cells])
    return _table(
        data,
        [42, 80, 48, 180, 112.4, 56],
        [
            *_padding(3, 5),
            ("GRID", (0, 0), (-1, -1), 0.6, HEAD_LINE),
            ("BACKGROUND", (0, 0), (-1, 0), HEAD_FILL),
        ],
        repeatRows=1,
    )
