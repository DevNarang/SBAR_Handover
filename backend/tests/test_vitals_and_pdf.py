import re

import pytest

from app import ai
from app.models import RiskLevel
from app.pdf_reports import _row_parts, _vitals, handover_pdf, notifications_pdf, tasks_guide_pdf, ward_handover_pdf
from app.risk import suggest_risk
from app.vitals import c_to_f, check_vitals, display_vitals
from scripts.sample_report import EXTRAS, HANDOVER, SECOND
from tests.test_sbar_params import surgical1_and_roster

VITALS = HANDOVER["vitals"]


def pages(pdf: bytes) -> int:
    assert pdf.startswith(b"%PDF")
    return len(re.findall(rb"/Type /Page\b", pdf))


def test_vitals_labels_and_units():
    assert display_vitals(VITALS) == {
        "Temp": "99.3 °F",
        "BP Systolic": "128 mmHg",
        "BP Diastolic": "78 mmHg",
        "Pulse Rate": "92 beats/min",
        "Resp. Rate": "18 breaths/min",
        "SpO₂": "97 %",
        "O₂ Support": "Room air",
    }


def test_older_vitals_without_o2_support_still_print():
    old = {k: v for k, v in VITALS.items() if k not in ("o2_support", "recorded_at")}
    assert "O₂ Support: —" in _vitals(old)
    assert _vitals({}) == _vitals(None) == _vitals({"recorded_at": "2026-12-22T13:10:00"}) == "—"


@pytest.mark.parametrize("fahrenheit,risk", [
    (94.9, RiskLevel.critical), (95.0, RiskLevel.watch), (96.7, RiskLevel.watch), (96.8, RiskLevel.stable),
    (99.5, RiskLevel.stable), (99.6, RiskLevel.watch), (102.2, RiskLevel.watch), (102.3, RiskLevel.critical),
])
def test_fahrenheit_entry_keeps_the_risk_limits(fahrenheit, risk):
    stored = round((fahrenheit - 32) / 1.8, 2)  # what the form sends
    assert suggest_risk({"temp": stored}) is risk
    assert c_to_f(stored) == fahrenheit


def test_every_fahrenheit_reading_survives_the_round_trip():
    for tenths in range(770, 1131):
        f = tenths / 10
        assert c_to_f(round((f - 32) / 1.8, 2)) == f


@pytest.mark.parametrize("bad", [{"temp": 98.6}, {"temp": 2.8}, {"temp": "37"}, {"o2_support": 2}, {"o2_support": "x" * 121}])
def test_bad_vitals_are_rejected(bad):
    with pytest.raises(ValueError):
        check_vitals(bad)


def test_ai_reads_the_displayed_vitals(monkeypatch):
    draft, _ = ai.summarize_sbar({"diagnosis": 'Fever "?dengue"', "vitals": VITALS})
    assert "Temp 99.3 °F" in ai.json.loads(draft)["current_situation"]
    sent = []
    monkeypatch.setattr(ai, "gemini_enabled", lambda: True)
    monkeypatch.setattr(ai, "_gemini_generate", lambda parts: sent.append(parts[0]["text"]) or "{}")
    ai.summarize_sbar({"vitals": VITALS})
    assert ai.json.loads(sent[0].split("DATA:\n")[1])["vitals"]["Temp"] == "99.3 °F"


def test_reports_render():
    assert pages(handover_pdf(HANDOVER, EXTRAS)) == 1
    assert pages(handover_pdf({}, {})) == 1
    assert pages(ward_handover_pdf({}, [{**HANDOVER, "extras": EXTRAS}, {**SECOND, "extras": EXTRAS}])) == 2
    assert pages(ward_handover_pdf({}, [])) == 1
    assert pages(notifications_pdf([])) == 1
    assert pages(tasks_guide_pdf()) == 1


def test_long_notes_continue_in_new_rows_without_losing_text():
    words = [f"word{n}" for n in range(3000)]
    parts = _row_parts(" ".join(words))
    assert len(parts) > 1
    assert " ".join(parts).split() == words
    long = " ".join(words) + " <b> & \n" * 50
    blocks = 2 * len(_row_parts(long))  # each fills most of a page
    assert blocks <= pages(handover_pdf({**HANDOVER, "current_situation": long, "nursing_care": long}, EXTRAS)) <= blocks + 3


def test_o2_support_saves_carries_to_pdf_and_rejects_fahrenheit(client):
    headers, ward = surgical1_and_roster(client)
    admissions = [a for a in client.get("/admissions", headers=headers).json() if a["ward_id"] == ward["id"]]
    notes = [client.post(f"/handovers/ensure?admission_id={a['id']}", headers=headers).json() for a in admissions]
    h = next(n for n in notes if n["can_edit"])
    url = f"/handovers/{h['id']}"
    r = client.patch(url, headers=headers, json={"vitals": {**VITALS, "o2_support": " Room air "}})
    assert r.status_code == 200, r.text
    assert client.get(url, headers=headers).json()["vitals"]["o2_support"] == "Room air"
    assert client.patch(url, headers=headers, json={"vitals": {**VITALS, "temp": 98.6}}).status_code == 422
    assert client.get(url, headers=headers).json()["vitals"]["temp"] == 37.4
    pdf = client.get(f"{url}/report.pdf", headers=headers)
    assert pdf.status_code == 200
    assert pages(pdf.content) >= 1
