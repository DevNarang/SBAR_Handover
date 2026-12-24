from datetime import datetime, date, time
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models import (
    Role,
    ShiftType,
    AdmissionStatus,
    HandoverStatus,
    RiskLevel,
    EscalationStatus,
    EscalationSeverity,
    TaskStatus,
    Sex,
)
from app.vitals import check_vitals


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    identifier: str
    password: str


class UserOut(BaseModel):
    id: int
    email: str
    employee_id: str
    full_name: str
    role: Role
    department: str | None
    mobile: str | None = None
    designation: str | None = None
    account_status: str = "approved"
    rejection_reason: str | None = None
    requested_ward_id: int | None = None
    is_active: bool
    ward_ids: list[int] = []
    ward_names: list[str] = []

    class Config:
        from_attributes = True


class SignupRequest(BaseModel):
    kind: str  # department_admin | nurse
    full_name: str
    employee_id: str
    email: str
    mobile: str
    password: str
    confirm_password: str
    department: str | None = None
    new_department: str | None = None
    designation: str | None = None
    ward_id: int | None = None


class RejectRequest(BaseModel):
    reason: str = Field(min_length=3)


class UserCreate(BaseModel):
    email: EmailStr
    employee_id: str
    full_name: str
    password: str
    role: Role
    department: str | None = None
    ward_ids: list[int] = []
    is_active: bool = True
    mobile: str | None = None
    designation: str | None = None


class UserUpdate(BaseModel):
    full_name: str | None = None
    role: Role | None = None
    department: str | None = None
    ward_ids: list[int] | None = None
    is_active: bool | None = None
    password: str | None = None


class WardIn(BaseModel):
    name: str
    department: str | None = None
    is_active: bool = True


class WardOut(BaseModel):
    id: int
    name: str
    department: str | None
    is_active: bool

    class Config:
        from_attributes = True


class PatientIn(BaseModel):
    name: str
    age: int
    sex: Sex
    mrn: str | None = None


class PatientOut(BaseModel):
    id: int
    name: str
    age: int
    sex: Sex
    mrn: str | None
    created_at: datetime

    class Config:
        from_attributes = True


class AdmissionIn(BaseModel):
    patient_id: int
    ward_id: int
    bed_number: str
    diagnosis: str
    reason_for_admission: str


class AdmissionOut(BaseModel):
    id: int
    patient_id: int
    ward_id: int
    bed_number: str
    diagnosis: str
    reason_for_admission: str
    status: AdmissionStatus
    admitted_at: datetime
    discharged_at: datetime | None
    patient: PatientOut | None = None
    ward: WardOut | None = None

    class Config:
        from_attributes = True


class TransferIn(BaseModel):
    ward_id: int
    bed_number: str


class VitalsIn(BaseModel):
    temp: float | None = None
    bp_systolic: int | None = None
    bp_diastolic: int | None = None
    pr: int | None = None
    rr: int | None = None
    spo2: int | None = None
    o2_support: str | None = None
    recorded_at: str | None = None


class SystemExamIn(BaseModel):
    status: str = "normal"
    notes: str = ""


class HandoverUpdate(BaseModel):
    diagnosis: str | None = None
    reason_for_admission: str | None = None
    current_situation: str | None = None
    immediate_concern: str | None = None
    critical_flag: bool | None = None
    medical_history: list[Any] | None = None
    surgical_history: list[Any] | None = None
    medications: list[Any] | None = None
    allergies: list[Any] | None = None
    nkda: bool | None = None
    vitals: dict | None = None
    system_exams: dict | None = None
    significant_findings: str | None = None
    diagnostics: list[Any] | None = None
    immediate_treatment: str | None = None
    nursing_care: str | None = None
    team_communication: str | None = None
    expected_discharge_date: date | None = None
    follow_up: str | None = None
    home_care_needs: str | None = None
    risk_level: RiskLevel | None = None
    risk_override_reason: str | None = None

    @field_validator("vitals")
    @classmethod
    def _vitals_ok(cls, value: dict | None) -> dict | None:
        return check_vitals(value)


class ReviewIn(BaseModel):
    action: str  # accept | return
    comment: str | None = None


class ShiftAssignmentIn(BaseModel):
    ward_id: int
    shift_type: ShiftType
    shift_date: date
    nurse_id: int


class ShiftAssignmentOut(BaseModel):
    id: int
    ward_id: int
    shift_type: ShiftType
    shift_date: date
    nurse_id: int
    nurse_name: str | None = None
    assigned_by_id: int
    assigned_by_name: str | None = None

    class Config:
        from_attributes = True


class SignoffIn(BaseModel):
    ward_id: int
    shift_type: ShiftType
    shift_date: date
    outgoing_nurse_id: int
    notes: str | None = None


class EscalationIn(BaseModel):
    handover_id: int
    severity: EscalationSeverity
    description: str


class EscalationUpdate(BaseModel):
    status: EscalationStatus | None = None
    assigned_to_id: int | None = None
    resolution_notes: str | None = None
    escalate_up: bool = False


class TaskIn(BaseModel):
    admission_id: int
    assignee_id: int | None = None
    title: str
    due_at: datetime | None = None
    priority: str = "medium"


class TaskUpdate(BaseModel):
    status: TaskStatus | None = None
    assignee_id: int | None = None
    title: str | None = None


class ProtocolIn(BaseModel):
    title: str
    body: str
    ward_ids: list[int] = []


class AiSummaryIn(BaseModel):
    handover_id: int | None = None
    payload: dict = Field(default_factory=dict)


class AiApplyIn(BaseModel):
    handover_id: int
    corrected: bool = False


AssistantScope = Literal["patient", "ward"]


class AssistantSummaryIn(BaseModel):
    scope: AssistantScope
    ward_id: int
    admission_id: int | None = None
    shift_type: ShiftType | None = None
    shift_date: date | None = None
    question: str | None = Field(default=None, max_length=500)

    @field_validator("question")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class AssistantFlagIn(BaseModel):
    note: str = Field(max_length=1000)

    @field_validator("note")
    @classmethod
    def _note_needed(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Describe the mistake")
        return value.strip()


class AssistantStatement(BaseModel):
    text: str
    sources: list[int] = []


class AssistantSection(AssistantStatement):
    title: str


class AssistantConcern(AssistantStatement):
    admission_id: int


class AssistantNarrative(BaseModel):
    answer: AssistantStatement | None = None
    sections: list[AssistantSection] = []
    concerns: list[AssistantConcern] = []
    not_recorded: list[str] = []


class AssistantSource(BaseModel):
    n: int
    kind: str
    id: int
    label: str


class AssistantListItem(BaseModel):
    id: int
    scope: AssistantScope
    provider: Literal["gemini", "fallback"]
    generated_at: str
    data_as_of: str | None
    generated_by: str | None
    title: str
    ward_id: int
    ward_name: str | None
    admission_id: int | None
    shift_type: ShiftType
    shift_date: str
    question: str | None
    flagged: bool


class AssistantReport(AssistantListItem):
    facts: dict
    narrative: AssistantNarrative
    sources: list[AssistantSource]


class PatientSearchIn(BaseModel):
    q: str = Field(default="", max_length=80)
    limit: int = Field(default=6, ge=1, le=20)


class PatientSearchHit(BaseModel):
    admission_id: int
    patient_id: int
    name: str
    age: int
    sex: str
    mrn: str | None
    ward_id: int
    ward_name: str
    bed_number: str
    risk_level: str | None = None
    handover_id: int | None = None
    handover_status: str | None = None
    start_blocked: str | None = None  # why this user cannot start a missing SBAR


class PatientSearchOut(BaseModel):
    query: str
    total: int
    results: list[PatientSearchHit]
