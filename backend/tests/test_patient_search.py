import pytest

from app.database import SessionLocal
from app.deps import current_shift
from app.models import Admission, Handover, Patient, ShiftAssignment

SUPER = "med.super@hospital.local"
NURSE = "nurse.s1@hospital.local"


def auth(client, email: str) -> dict:
    r = client.post("/auth/login", json={"identifier": email, "password": "ChangeMe123!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def search(client, headers, q, **body):
    r = client.post("/patients/search", json={"q": q, **body}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _admissions(client, headers):
    return client.get("/admissions", headers=headers).json()


def _notes():
    with SessionLocal() as db:
        return db.query(Handover).count()


@pytest.fixture
def no_sbar(client):
    """Arjun Desai (Surgical Ward 1) without an SBAR this shift."""
    st, sd = current_shift()
    with SessionLocal() as db:
        aid = db.query(Admission.id).join(Patient).filter(Patient.name == "Arjun Desai").scalar()
        this_shift = (Handover.admission_id == aid, Handover.shift_type == st, Handover.shift_date == sd)
        db.query(Handover).filter(*this_shift).delete()
        db.commit()
    return aid


def test_search_requires_login(client):
    assert client.post("/patients/search", json={"q": "ab"}).status_code == 401


def test_names_cannot_be_sent_in_the_url(client):
    # Web servers log the URL, so the old GET form must not come back.
    assert client.get("/patients/search?q=ab", headers=auth(client, SUPER)).status_code == 405


def test_short_query_returns_nothing(client):
    assert search(client, auth(client, SUPER), " a ")["results"] == []


def test_finds_by_name_mrn_and_bed_and_limits(client):
    h = auth(client, SUPER)
    a = next(x for x in _admissions(client, h) if x["patient"]["mrn"])
    for q in (a["patient"]["name"][:3].upper(), a["patient"]["mrn"], a["bed_number"]):
        r = search(client, h, q, limit=20)
        assert a["id"] in [x["admission_id"] for x in r["results"]], q
    r = search(client, h, "a" + a["patient"]["name"][-1:], limit=1)
    assert len(r["results"]) <= 1 <= max(r["total"], 1)


def test_wildcards_are_literal(client):
    h = auth(client, SUPER)
    assert search(client, h, "%%")["results"] == search(client, h, "__")["results"] == []


def test_nurse_never_sees_other_wards(client):
    nurse = auth(client, NURSE)
    mine = {a["id"] for a in _admissions(client, nurse)}
    other = next(a for a in _admissions(client, auth(client, SUPER)) if a["id"] not in mine)
    r = search(client, nurse, other["patient"]["name"])
    assert all(x["admission_id"] in mine for x in r["results"])


def test_searching_never_creates_an_sbar(client, no_sbar):
    before = _notes()
    hit = search(client, auth(client, NURSE), "Arjun Desai")["results"][0]
    assert (hit["handover_id"], hit["handover_status"], hit["start_blocked"]) == (None, None, None)
    assert _notes() == before


@pytest.mark.parametrize("email", [NURSE, SUPER, "supervisor.s1@hospital.local", "hod.surgical@hospital.local"])
def test_start_blocked_matches_what_starting_would_do(client, no_sbar, email):
    h = auth(client, email)
    hit = search(client, h, "Arjun Desai")["results"][0]
    r = client.post(f"/handovers/ensure?admission_id={no_sbar}", headers=h)
    if email == NURSE:
        assert hit["start_blocked"] is None and r.status_code == 200
    else:
        assert r.status_code == 403 and hit["start_blocked"] == r.json()["detail"]


def test_unrostered_shift_is_explained(client, no_sbar):
    st, sd = current_shift()
    with SessionLocal() as db:
        ward_id = db.get(Admission, no_sbar).ward_id
        roster = (ShiftAssignment.ward_id == ward_id, ShiftAssignment.shift_type == st, ShiftAssignment.shift_date == sd)
        nurses = [(r.nurse_id, r.assigned_by_id) for r in db.query(ShiftAssignment).filter(*roster)]
        db.query(ShiftAssignment).filter(*roster).delete()
        db.commit()
    try:
        hit = search(client, auth(client, NURSE), "Arjun Desai")["results"][0]
        assert "must assign" in hit["start_blocked"]
    finally:
        with SessionLocal() as db:
            for nurse_id, by in nurses:
                db.add(ShiftAssignment(ward_id=ward_id, shift_type=st, shift_date=sd, nurse_id=nurse_id, assigned_by_id=by))
            db.commit()
