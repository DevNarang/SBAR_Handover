# Test cases — SBAR Nursing Handover

Hospital-wide shifts are **Morning 08:00–13:59**, **Afternoon 14:00–19:59**, **Evening 20:00–07:59**.  
Handover is **nurse-to-nurse**: the outgoing nurse completes SBAR; the incoming nurse receives the ward for that shift.

Use these cases for QA. Expected results are the pass criteria.

---

## 1. Authentication and roles

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| AUTH-01 | Valid login | Sign in as an approved Super Admin, Department Admin, or Nurse | Lands on dashboard for that role |
| AUTH-02 | Invalid password | Wrong password | Error; no session |
| AUTH-03 | Lockout | Fail login 5 times | Account locked ~15 minutes |
| AUTH-04 | Session | Idle past timeout | Must log in again |
| AUTH-05 | Officer scope | Sign in as a nurse assigned to one ward | Only that ward’s patients |
| AUTH-06 | Incoming officer | Sign in as the rostered incoming nurse | Same ward, can **receive** the outgoing shift |
| AUTH-07 | Department scope | Sign in as Department Admin | Wards and nurses in that department only |
| AUTH-08 | Super Admin | Sign in as Super Admin | All wards, admin, analytics, approvals |
| AUTH-09 | Inactive user | Deactivate user in Admin, login | Rejected |

---

## 2. Shift model (morning / afternoon / evening)

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| SH-01 | Current shift | Open app during 08:00–13:59 | Shift chip = Morning |
| SH-02 | Afternoon window | 14:00–19:59 | Shift = Afternoon |
| SH-03 | Evening window | 20:00–07:59 | Shift = Evening; date is the date the evening shift **started** |
| SH-04 | Shift tabs | Ward board → Morning / Afternoon / Evening | Board filters SBAR notes for that shift + date |
| SH-05 | Isolated notes | Complete a Morning SBAR; open Afternoon | Afternoon list is empty/missing until started |
| SH-06 | Evening dark mode | Theme Auto on Evening shift | Dark theme on |
| SH-07 | Handover chain | Morning → Afternoon → Evening → next Morning | Incoming nurse always receives the **shift that just ended** |

---

## 3. Nurse-to-nurse handover (core flow)

Use an approved outgoing nurse and a different rostered incoming nurse on the same ward.

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| HO-01 | Outgoing prepares | Anjali logs in, Morning board, Start/Open SBAR for every patient | Each patient has a handover for this shift |
| HO-02 | Outgoing submits | Submit all SBARs with required fields | Status = submitted (or accepted if already reviewed) |
| HO-03 | Incoming cannot receive early | Rohan opens same Morning board while any note is draft/missing | **I receive this shift** disabled; incomplete count > 0 |
| HO-04 | Incoming receives | All notes submitted; Rohan selects outgoing nurse Anjali → Receive | Record: Anjali → Rohan, timestamp, patient count |
| HO-05 | Cannot receive own shift | Anjali tries to receive a shift she authored | Error: incoming ≠ outgoing |
| HO-06 | Double receive | Rohan receives again | Blocked; already handed over |
| HO-07 | Wrong outgoing nurse | Pick a nurse who did not write this shift’s notes | Error |
| HO-08 | Unassigned incoming | Officer from another ward tries receive | 403 / no ward access |
| HO-09 | Supervisor proxy | Supervisor receives on behalf of incoming staff, still names outgoing nurse | Allowed; audit shows supervisor as incoming signatory |
| HO-10 | Board after receive | Refresh board | Shows “Anjali handed this morning shift to Rohan” |
| HO-11 | Next shift work | Rohan starts Afternoon SBARs as **outgoing** for the following handover | New records; Morning notes stay read-only after accept/sign-off |
| HO-12 | Critical blocker | Patient is critical and not accepted/reviewed | Receive blocked until supervisor/incoming review |

---

## 4. Patient and admission (manual v1)

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| PAT-01 | Register | Patients → name, age, sex, optional MRN | Patient appears |
| PAT-02 | Admit | Ward, bed, diagnosis, reason | Active on that ward board |
| PAT-03 | Duplicate MRN | Same MRN twice | Should be unique / rejected or warned |
| PAT-04 | Transfer | Transfer to another ward/bed | Old admission transferred; new active admission |
| PAT-05 | Discharge | Discharge | Drops off active board; no new handover required |
| PAT-06 | Visibility | Officer admits to a ward they do not cover | Forbidden |
| PAT-07 | Search | Type 2+ letters of a name, MRN or bed in the top-right box | Admitted patients in the user’s wards only, with ward, bed and SBAR status |
| PAT-08 | Search, no SBAR yet | Rostered nurse presses Enter on that patient, then **Start SBAR** | Enter creates nothing; only the button starts a draft |
| PAT-09 | Search, cannot write | Supervisor or HOD finds a patient without an SBAR | No Start button; the reason is shown |
| PAT-10 | Search privacy | Search a name, then read the server log | Name does not appear |

---

## 5. SBAR capture (parameters that must pass through)

Every submitted handover must persist and return:

**S:** name, age, sex, ward, bed, diagnosis, reason for admission, current situation, immediate concern  
**B:** medical history, surgical history, medications (name/dose/route/frequency), allergies or NKDA  
**A:** vitals (Temp in °F, BP, pulse, resp. rate, SpO₂, O₂ support), six system exams, significant findings, diagnostics  
**R:** immediate treatment, nursing care, team communication, expected discharge, follow-up, home care  

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| SBAR-01 | Save draft | Fill fields, leave page, reopen | Values unchanged |
| SBAR-02 | Structured rows | Add 2 meds + 1 allergy | Both round-trip |
| SBAR-03 | NKDA | Tick NKDA | Allergies not required |
| SBAR-04 | Submit incomplete | Submit empty draft | 400 listing missing fields |
| SBAR-05 | Submit complete | All required fields | Status submitted |
| SBAR-06 | Critical without concern | Critical flag on, empty immediate concern | Submit blocked |
| SBAR-07 | Vitals → watch | Temp 37.8 or SpO2 93 | Suggested risk = watch |
| SBAR-08 | Vitals → critical | SpO2 89 or SBP 70 | Suggested risk = critical |
| SBAR-09 | Override risk | Set critical + reason | Logged; badge updates |
| SBAR-10 | AI draft | AI draft (with Gemini key) | Inserts editable text; not auto-submitted |
| SBAR-11 | Voice | Voice into Situation | Transcript appended to that field |
| SBAR-12 | Edit after submit | Officer edits submitted note | Blocked until returned (officer) |
| SBAR-13 | Return | Supervisor returns with comment | Officer can edit and resubmit |

---

## 6. Review, tasks, escalation

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| REV-01 | Accept | Supervisor Accept | Status accepted |
| REV-02 | Return | Return + comment | Status returned; comment visible |
| ESC-01 | Flag | Escalate from SBAR | Appears on Escalations for that ward |
| ESC-02 | Resolve | Mark resolved | Leaves open queue |
| ESC-03 | Critical DKA/asthma | Open Lakshmi / Grace | Open critical escalation visible to supervisor+ |
| TSK-01 | Create / complete | Add task, mark done | Status done; overdue badge if past due |
| PRT-01 | Protocol | Officer opens SBAR | Sees ward protocol in Protocols |

---

## 7. Dashboards, reports, audit, admin

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| DASH-01 | Officer dashboard | Login officer | Own ward completion, tasks |
| DASH-02 | Super dashboard | Login superintendent | All four wards + compliance % |
| RPT-01 | Compliance | Reports | Completion, critical count, sign-off (received) per ward |
| AUD-01 | Audit | Login, submit, receive | login / update / submit / signoff rows |
| ADM-01 | Create user | Super creates officer + ward | New login works |
| ADM-02 | Create ward | Add ward + department tag | Appears for HOD filter |

---

## 8. Security and non-functionals

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| SEC-01 | Direct URL | Officer opens another ward’s handover ID | 403 |
| SEC-02 | Gemini key | Inspect browser network for AI | Key not in frontend |
| NFR-01 | Ward list | 15+ patients | Board loads < 2s locally |
| NFR-02 | Tablet | iPad / narrow window | 44px targets, usable board |
| OFF-01 | Offline | Disconnect network (v1) | App cannot save — **Phase 2**, not a v1 defect |

---

## 8a. AI Assistant

| ID | Flow | Steps | Expected |
|----|------|-------|----------|
| AIA-01 | Patient summary | Nurse → AI Assistant → One patient → Generate summary | AI-draft notice, vitals tiles, sections with [n] links, Not recorded |
| AIA-02 | Ward summary | Entire ward → Generate summary | Every active patient listed: critical, watch, not recorded, stable, then bed |
| AIA-03 | Missing SBAR | Ward with one patient without an SBAR | Row stays, status “missing”, “No SBAR this shift” |
| AIA-04 | Question | Tap a suggested question → Generate | Answer card above the summary |
| AIA-05 | Ward board | **AI ward summary** / **AI** on a row | Assistant opens with ward, shift or patient chosen |
| AIA-06 | Access | Nurse opens a summary or its PDF from another ward | 403 |
| AIA-07 | Access | HOD asks for a ward outside department and assignments | 403 |
| AIA-08 | AI off | `AI_EXTERNAL_ENABLED=false` | Basic (AI offline) badge; no request to Google |
| AIA-09 | Privacy | AI on, patient’s name typed in a note | Name, MRN, phone and email absent from the request |
| AIA-10 | Bad reply | Model returns invalid JSON or an unknown source | One retry, then Basic; unsupported statement removed |
| AIA-11 | History | View all → filter → Open | Stored summary with its original time |
| AIA-12 | PDF | Download PDF | Notice, who, when, data-as-of and sources shown |
| AIA-13 | Mistake | Report a mistake → note → Send | “Mistake reported” badge; audit entry |
| AIA-14 | Limit | 11th summary in 5 minutes | Plain message asking to wait |

---

## 9. Suggested demo script (happy path)

1. Log in as **Anjali** (outgoing, morning).  
2. Complete and submit every Surgical Ward 1 SBAR.  
3. Log out. Log in as **Rohan** (incoming).  
4. Select **Morning** on the ward board.  
5. Choose outgoing nurse Anjali → **I receive this shift**.  
6. Confirm the banner: Anjali handed morning to Rohan.  
7. Switch to **Afternoon** and start the next outgoing notes.

---

## Accounts

Sign up as Department Admin or Nurse, then wait for approval. Super Admin credentials are issued separately (not listed here). Create wards in Admin before nurses can join. Shift times use IST.
