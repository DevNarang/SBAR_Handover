from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import (
    AccountStatus,
    User,
    Ward,
    UserWardAssignment,
    Protocol,
    Role,
    ShiftAssignment,
    PatientShiftAssignment,
    Handover,
    Escalation,
    Task,
    WardShiftSignoff,
    AuditLog,
    NotificationRead,
    AiUsageLog,
)
from app.schemas import UserCreate, UserUpdate, UserOut, WardIn, WardOut, ProtocolIn
from app.security import hash_password
from app.deps import (
    get_current_user,
    require_roles,
    write_audit,
    ADMINS,
    SUPERINTENDENTS,
    HOSPITAL_WIDE,
    ASSIGNABLE_ROLES,
    user_ward_ids,
    ward_filter,
)

router = APIRouter(tags=["admin"])


def _user_out(db: Session, user: User) -> UserOut:
    from app.deps import user_ward_ids

    out = UserOut.model_validate(user)
    out.ward_ids = [a.ward_id for a in user.ward_assignments] if user.ward_assignments else []
    if not out.ward_ids:
        out.ward_ids = user_ward_ids(db, user)
    return out


@router.get("/users", response_model=list[UserOut])
def list_users(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*HOSPITAL_WIDE)),
):
    users = (
        db.query(User)
        .options(joinedload(User.ward_assignments))
        .filter(User.employee_id != "REMOVED")
        .all()
    )
    return [_user_out(db, u) for u in users]


@router.post("/users", response_model=UserOut)
def create_user(
    body: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ADMINS)),
):
    if body.role not in ASSIGNABLE_ROLES:
        raise HTTPException(400, "That role cannot be assigned here")
    if db.query(User).filter((User.email == body.email) | (User.employee_id == body.employee_id)).first():
        raise HTTPException(400, "Email or employee ID already exists")
    u = User(
        email=body.email.lower(),
        employee_id=body.employee_id,
        full_name=body.full_name,
        password_hash=hash_password(body.password),
        role=body.role,
        department=body.department,
        mobile=body.mobile,
        designation=body.designation,
        is_active=body.is_active,
        account_status=AccountStatus.approved if body.is_active else AccountStatus.pending,
    )
    db.add(u)
    db.flush()
    for wid in body.ward_ids:
        db.add(UserWardAssignment(user_id=u.id, ward_id=wid))
    db.commit()
    db.refresh(u)
    write_audit(db, user, "create", "user", u.id, request=request)
    return _user_out(db, u)


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ADMINS)),
):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.role == Role.super_admin:
        raise HTTPException(403, "The Super Admin account is locked")
    data = body.model_dump(exclude_unset=True)
    if data.get("role") == Role.super_admin or data.get("role") not in (None, *ASSIGNABLE_ROLES):
        raise HTTPException(400, "That role cannot be assigned here")
    ward_ids = data.pop("ward_ids", None)
    password = data.pop("password", None)
    for k, v in data.items():
        setattr(u, k, v)
    if password:
        u.password_hash = hash_password(password)
    if ward_ids is not None:
        db.query(UserWardAssignment).filter(UserWardAssignment.user_id == u.id).delete()
        for wid in ward_ids:
            db.add(UserWardAssignment(user_id=u.id, ward_id=wid))
    db.commit()
    db.refresh(u)
    write_audit(db, user, "update", "user", u.id, request=request)
    return _user_out(db, u)


def _removed_placeholder(db: Session) -> User:
    row = db.query(User).filter(User.employee_id == "REMOVED").first()
    if row:
        return row
    row = User(
        email="removed@local",
        employee_id="REMOVED",
        full_name="Removed user",
        password_hash=hash_password("removed-account-locked"),
        role=Role.nursing_officer,
        account_status="removed",
        is_active=False,
    )
    db.add(row)
    db.flush()
    return row


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ADMINS)),
    confirmation: str = "",
):
    if (confirmation or "").strip() != "Remove":
        raise HTTPException(400, "Type Remove to permanently delete this user")
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found")
    if u.role == Role.super_admin or u.employee_id == "REMOVED":
        raise HTTPException(403, "The Super Admin account is locked")
    if u.id == user.id:
        raise HTTPException(400, "You cannot remove your own account")
    placeholder = _removed_placeholder(db)
    db.query(ShiftAssignment).filter(ShiftAssignment.nurse_id == u.id).update({ShiftAssignment.nurse_id: placeholder.id})
    db.query(ShiftAssignment).filter(ShiftAssignment.assigned_by_id == u.id).update({ShiftAssignment.assigned_by_id: placeholder.id})
    db.query(PatientShiftAssignment).filter(PatientShiftAssignment.nurse_id == u.id).update({PatientShiftAssignment.nurse_id: placeholder.id})
    db.query(PatientShiftAssignment).filter(PatientShiftAssignment.assigned_by_id == u.id).update({PatientShiftAssignment.assigned_by_id: placeholder.id})
    db.query(Handover).filter(Handover.author_id == u.id).update({Handover.author_id: placeholder.id})
    db.query(Handover).filter(Handover.reviewed_by_id == u.id).update({Handover.reviewed_by_id: placeholder.id})
    db.query(Escalation).filter(Escalation.raised_by_id == u.id).update({Escalation.raised_by_id: placeholder.id})
    db.query(Escalation).filter(Escalation.assigned_to_id == u.id).update({Escalation.assigned_to_id: placeholder.id})
    db.query(Task).filter(Task.created_by_id == u.id).update({Task.created_by_id: placeholder.id})
    db.query(Task).filter(Task.assignee_id == u.id).update({Task.assignee_id: placeholder.id})
    db.query(WardShiftSignoff).filter(WardShiftSignoff.signed_by_id == u.id).update({WardShiftSignoff.signed_by_id: placeholder.id})
    db.query(WardShiftSignoff).filter(WardShiftSignoff.outgoing_nurse_id == u.id).update({WardShiftSignoff.outgoing_nurse_id: placeholder.id})
    db.query(Protocol).filter(Protocol.created_by_id == u.id).update({Protocol.created_by_id: placeholder.id})
    db.query(AuditLog).filter(AuditLog.user_id == u.id).update({AuditLog.user_id: placeholder.id})
    db.query(AiUsageLog).filter(AiUsageLog.user_id == u.id).update({AiUsageLog.user_id: placeholder.id})
    db.query(NotificationRead).filter(NotificationRead.user_id == u.id).delete()
    db.query(UserWardAssignment).filter(UserWardAssignment.user_id == u.id).delete()
    db.delete(u)
    db.commit()
    write_audit(db, user, "delete", "user", user_id, request=request)
    return {"ok": True}


@router.get("/wards", response_model=list[WardOut])
def list_wards(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    ids = user_ward_ids(db, user)
    q = db.query(Ward)
    if user.role not in HOSPITAL_WIDE:
        q = q.filter(ward_filter(Ward.id, ids))
    return q.order_by(Ward.name).all()


@router.post("/wards", response_model=WardOut)
def create_ward(
    body: WardIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if user.role not in HOSPITAL_WIDE | {Role.hod}:
        raise HTTPException(403, "Insufficient permissions")
    data = body.model_dump()
    data["name"] = (data.get("name") or "").strip()
    if not data["name"]:
        raise HTTPException(400, "Ward name is required")
    if user.role == Role.hod:
        if not (user.department or "").strip():
            raise HTTPException(400, "Your account has no department")
        data["department"] = user.department.strip()
    elif data.get("department"):
        data["department"] = data["department"].strip() or None
    if db.query(Ward).filter(Ward.name == data["name"]).first():
        raise HTTPException(400, "A ward with this name already exists")
    w = Ward(**data)
    db.add(w)
    db.commit()
    db.refresh(w)
    write_audit(db, user, "create", "ward", w.id, request=request)
    return w


@router.patch("/wards/{ward_id}", response_model=WardOut)
def update_ward(
    ward_id: int,
    body: WardIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ADMINS)),
):
    w = db.get(Ward, ward_id)
    if not w:
        raise HTTPException(404, "Ward not found")
    for k, v in body.model_dump().items():
        setattr(w, k, v)
    db.commit()
    db.refresh(w)
    write_audit(db, user, "update", "ward", w.id, request=request)
    return w


@router.get("/protocols")
def list_protocols(
    ward_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    rows = db.query(Protocol).order_by(Protocol.created_at.desc()).all()
    if ward_id:
        rows = [p for p in rows if not p.ward_ids or ward_id in p.ward_ids]
    return [
        {
            "id": p.id,
            "title": p.title,
            "body": p.body,
            "ward_ids": p.ward_ids or [],
            "created_at": p.created_at,
        }
        for p in rows
    ]


@router.post("/protocols")
def create_protocol(
    body: ProtocolIn,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles(*ADMINS, Role.hod)),
):
    p = Protocol(
        title=body.title,
        body=body.body,
        ward_ids=body.ward_ids,
        created_by_id=user.id,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    write_audit(db, user, "create", "protocol", p.id, request=request)
    return {"id": p.id, "title": p.title, "body": p.body, "ward_ids": p.ward_ids}
