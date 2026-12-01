from app.seed import DEMO_PASSWORD, SUPER_ADMIN_EMAIL


def login(client, email: str, password: str = DEMO_PASSWORD):
    return client.post("/auth/login", json={"identifier": email, "password": password})


def test_pending_admin_cannot_use_portal(client):
    r = client.post(
        "/auth/signup",
        json={
            "kind": "department_admin",
            "full_name": "Admin One",
            "employee_id": "DA-100",
            "email": "admin.one@example.com",
            "mobile": "9000000001",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
            "new_department": "Oncology",
            "designation": "Department Admin",
        },
    )
    assert r.status_code == 200, r.text
    pending = login(client, "admin.one@example.com")
    assert pending.status_code == 403
    assert pending.json()["detail"]["code"] == "pending"
    assert client.get("/wards").status_code in (401, 403)


def test_super_admin_approves_admin_and_nurse(client):
    sa = login(client, SUPER_ADMIN_EMAIL)
    if sa.status_code != 200:
        sa = login(client, "nursing.super@hospital.local")
    assert sa.status_code == 200, sa.text
    headers = {"Authorization": f"Bearer {sa.json()['access_token']}"}

    client.post("/wards", headers=headers, json={"name": "Oncology Ward 1", "department": "Oncology"})
    opts = client.get("/auth/signup-options").json()
    ward = next(w for w in opts["wards"] if w["name"] == "Oncology Ward 1")

    admin = client.post(
        "/auth/signup",
        json={
            "kind": "department_admin",
            "full_name": "Oncology Admin",
            "employee_id": "DA-200",
            "email": "onc.admin@example.com",
            "mobile": "9000000002",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
            "department": "Oncology",
            "designation": "Department Admin",
        },
    )
    assert admin.status_code == 200, admin.text
    aid = admin.json()["id"]

    queue = client.get("/approvals/admins?status=pending", headers=headers)
    assert queue.status_code == 200, queue.text
    assert any(item["id"] == aid for item in queue.json()["items"])

    assert client.post(f"/approvals/{aid}/approve", headers=headers).status_code == 200
    admin_login = login(client, "onc.admin@example.com")
    assert admin_login.status_code == 200, admin_login.text
    ah = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    nurse = client.post(
        "/auth/signup",
        json={
            "kind": "nurse",
            "full_name": "Nurse Two",
            "employee_id": "NO-200",
            "email": "onc.nurse@example.com",
            "mobile": "9000000003",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
            "department": "Oncology",
            "ward_id": ward["id"],
        },
    )
    assert nurse.status_code == 200, nurse.text
    nid = nurse.json()["id"]

    other = login(client, "hod.surgical@hospital.local")
    oh = {"Authorization": f"Bearer {other.json()['access_token']}"}
    forbidden = client.post(f"/approvals/{nid}/approve", headers=oh)
    assert forbidden.status_code == 403
    assert client.get("/approvals/nurses?status=pending", headers=ah).status_code == 403

    queue = client.get("/approvals/queue?status=pending", headers=headers)
    assert queue.status_code == 200, queue.text
    assert any(item["id"] == nid for item in queue.json()["items"])
    assert client.post(f"/approvals/{nid}/approve", headers=headers).status_code == 200
    nurse_login = login(client, "onc.nurse@example.com")
    assert nurse_login.status_code == 200, nurse_login.text
    nh = {"Authorization": f"Bearer {nurse_login.json()['access_token']}"}
    me = client.get("/auth/me", headers=nh).json()
    assert ward["id"] in me["ward_ids"]


def test_reject_shows_reason_on_login(client):
    sa = login(client, SUPER_ADMIN_EMAIL)
    if sa.status_code != 200:
        sa = login(client, "nursing.super@hospital.local")
    headers = {"Authorization": f"Bearer {sa.json()['access_token']}"}
    r = client.post(
        "/auth/signup",
        json={
            "kind": "department_admin",
            "full_name": "Reject Me",
            "employee_id": "DA-300",
            "email": "reject.me@example.com",
            "mobile": "9000000004",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
            "new_department": "Dental",
            "designation": "Department Admin",
        },
    )
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    denied = client.post(f"/approvals/{uid}/reject", headers=headers, json={"reason": "Incomplete documents"})
    assert denied.status_code == 200, denied.text
    again = login(client, "reject.me@example.com")
    assert again.status_code == 403
    assert again.json()["detail"]["code"] == "rejected"
    assert "Incomplete" in again.json()["detail"]["reason"]


def test_department_admin_creates_ward_only_in_own_department(client):
    hod = login(client, "hod.surgical@hospital.local")
    assert hod.status_code == 200, hod.text
    hh = {"Authorization": f"Bearer {hod.json()['access_token']}"}
    created = client.post(
        "/wards",
        headers=hh,
        json={"name": "Surgical HOD Unit 1", "department": "Medical"},
    )
    assert created.status_code == 200, created.text
    assert created.json()["department"] == "Surgical"
    assert created.json()["name"] == "Surgical HOD Unit 1"

    dup = client.post("/wards", headers=hh, json={"name": "Surgical HOD Unit 1", "department": "Surgical"})
    assert dup.status_code == 400

    officer = login(client, "nurse.s1@hospital.local")
    oh = {"Authorization": f"Bearer {officer.json()['access_token']}"}
    assert client.post("/wards", headers=oh, json={"name": "Officer Ward", "department": "Surgical"}).status_code == 403
    assert client.post("/users", headers=hh, json={
        "email": "sneaky@example.com",
        "employee_id": "SN1",
        "full_name": "Nope",
        "password": DEMO_PASSWORD,
        "role": "nursing_officer",
    }).status_code == 403


def test_reset_password_from_login_identifiers(client):
    r = client.post(
        "/auth/reset-password",
        json={
            "email": "nurse.s1@hospital.local",
            "employee_id": "NO01",
            "new_password": "NewPass123!",
            "confirm_password": "NewPass123!",
        },
    )
    assert r.status_code == 200, r.text
    old = login(client, "nurse.s1@hospital.local")
    assert old.status_code == 401
    fresh = client.post("/auth/login", json={"identifier": "nurse.s1@hospital.local", "password": "NewPass123!"})
    assert fresh.status_code == 200, fresh.text
    restore = client.post(
        "/auth/reset-password",
        json={
            "email": "nurse.s1@hospital.local",
            "employee_id": "NO01",
            "new_password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
        },
    )
    assert restore.status_code == 200, restore.text


def test_signup_senior_roles_wait_for_super_admin(client):
    ms = client.post(
        "/auth/signup",
        json={
            "kind": "medical_superintendent",
            "full_name": "MS Signup",
            "employee_id": "MS-900",
            "email": "ms.signup@example.com",
            "mobile": "9000000090",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
            "designation": "Medical Superintendent",
        },
    )
    assert ms.status_code == 200, ms.text
    assert ms.json()["queue"] == "super_admin"
    sv = client.post(
        "/auth/signup",
        json={
            "kind": "duty_doctor",
            "full_name": "Duty Doctor Signup",
            "employee_id": "DD-900",
            "email": "dd.signup@example.com",
            "mobile": "9000000091",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
            "department": "Surgical",
        },
    )
    assert sv.status_code == 200, sv.text
    blocked = client.post(
        "/auth/signup",
        json={
            "kind": "super_admin",
            "full_name": "Nope",
            "employee_id": "SA-900",
            "email": "sa.signup@example.com",
            "mobile": "9000000092",
            "password": DEMO_PASSWORD,
            "confirm_password": DEMO_PASSWORD,
        },
    )
    assert blocked.status_code == 400


def test_nurse_cannot_open_audit_reports_notifications(client):
    nurse = login(client, "nurse.s1@hospital.local")
    nh = {"Authorization": f"Bearer {nurse.json()['access_token']}"}
    assert client.get("/audit", headers=nh).status_code == 403
    assert client.get("/reports/compliance", headers=nh).status_code == 403
    assert client.get("/reports/ai", headers=nh).status_code == 403
    assert client.get("/notifications", headers=nh).status_code == 403


def test_remove_user_requires_confirmation_and_locks_super_admin(client):
    sa = login(client, "nursing.super@hospital.local")
    headers = {"Authorization": f"Bearer {sa.json()['access_token']}"}
    users = client.get("/users", headers=headers).json()
    super_id = next(u["id"] for u in users if u["role"] == "super_admin")
    assert client.delete(f"/users/{super_id}?confirmation=Remove", headers=headers).status_code == 403
    created = client.post(
        "/users",
        headers=headers,
        json={
            "email": "to.remove@example.com",
            "employee_id": "RM900",
            "full_name": "Soon Gone",
            "password": DEMO_PASSWORD,
            "role": "nursing_officer",
            "ward_ids": [],
        },
    )
    assert created.status_code == 200, created.text
    uid = created.json()["id"]
    assert client.delete(f"/users/{uid}", headers=headers).status_code == 400
    assert client.delete(f"/users/{uid}?confirmation=Remove", headers=headers).status_code == 200
    leftover = {u["id"] for u in client.get("/users", headers=headers).json()}
    assert uid not in leftover
    assert not any(u["employee_id"] == "REMOVED" for u in client.get("/users", headers=headers).json())
