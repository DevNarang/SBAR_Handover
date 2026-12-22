"""Write sample handover PDFs from invented trial data, to compare with the reference sheet.

    cd backend && python scripts/sample_report.py [output-folder]

Nothing is read from or written to the database.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.pdf_reports import handover_pdf, ward_handover_pdf

HANDOVER = {
    "status": "submitted",
    "shift_type": "morning",
    "shift_date": "2026-12-22",
    "author_name": "Trial Nurse A",
    "patient": {"name": "Trial Patient One", "age": 58, "sex": "male", "mrn": "TRIAL-0001"},
    "admission": {"bed_number": "S1-04", "ward_name": "Surgical Ward 1", "diagnosis": "Acute cholecystitis"},
    "diagnosis": "Post-op laparoscopic cholecystectomy, day 1",
    "reason_for_admission": "Acute cholecystitis, admitted for laparoscopic cholecystectomy",
    "current_situation": "Pain 4/10, walking with support. Drain 40 ml this shift.",
    "immediate_concern": "Watch drain output and abdominal distension.",
    "critical_flag": False,
    "medical_history": [
        {"item": "Type 2 diabetes", "notes": "metformin held"},
        {"item": "Hypertension", "notes": "on amlodipine"},
    ],
    "surgical_history": [{"item": "Laparoscopic cholecystectomy", "notes": "yesterday, 4 ports"}],
    "medications": [
        {"name": "Paracetamol", "dose": "1 g", "route": "IV", "frequency": "Q6H"},
        {"name": "Enoxaparin", "dose": "40 mg", "route": "SC", "frequency": "OD"},
    ],
    "allergies": [{"allergen": "Penicillin", "reaction": "rash"}],
    "nkda": False,
    "vitals": {
        "temp": 37.4,  # °C in storage, 99.3 °F on the report
        "bp_systolic": 128,
        "bp_diastolic": 78,
        "pr": 92,
        "rr": 18,
        "spo2": 97,
        "o2_support": "Room air",
        "recorded_at": "2026-12-22T13:10:00",
    },
    "significant_findings": "Mild tenderness at port sites. Dressings dry.",
    "immediate_treatment": "Continue IV fluids until tolerating oral intake.",
    "nursing_care": "Vitals Q4H, drain chart, early walking.",
    "team_communication": "Surgical team reviewed at 11:00.",
    "follow_up": "Surgical OPD in 1 week",
}
EXTRAS = {
    "received_by": "Trial Nurse B",
    "escalations": None,
    "tasks": "Send morning CBC; Drain review at 18:00",
}
SECOND = {
    **HANDOVER,
    "patient": {"name": "Trial Patient Two", "age": 71, "sex": "female", "mrn": "TRIAL-0002"},
    "admission": {**HANDOVER["admission"], "bed_number": "S1-07"},
    "vitals": {**HANDOVER["vitals"], "temp": 38.6, "spo2": 93, "o2_support": "Nasal cannula 2 L/min"},
}


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "sample_reports")
    out.mkdir(parents=True, exist_ok=True)
    ward = {
        "shift_date": HANDOVER["shift_date"],
        "shift_type": HANDOVER["shift_type"],
        "ward_name": "Surgical Ward 1",
        "received_by": EXTRAS["received_by"],
    }
    reports = {
        "sample-patient-handover.pdf": handover_pdf(HANDOVER, EXTRAS),
        "sample-ward-handover.pdf": ward_handover_pdf(
            ward, [{**HANDOVER, "extras": EXTRAS}, {**SECOND, "extras": EXTRAS}]
        ),
    }
    for name, content in reports.items():
        (out / name).write_bytes(content)
        print((out / name).resolve())


if __name__ == "__main__":
    main()
