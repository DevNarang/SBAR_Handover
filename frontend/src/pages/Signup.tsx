import { Link, useNavigate } from "react-router-dom";
import AuthBrand from "./AuthBrand";

const ROLES = [
  {
    kind: "medical_superintendent",
    title: "Medical Superintendent",
    blurb: "Hospital-wide clinical oversight. Super Admin approves this account.",
  },
  {
    kind: "nursing_superintendent",
    title: "Nursing Superintendent",
    blurb: "Hospital-wide nursing oversight. Super Admin approves this account.",
  },
  {
    kind: "department_admin",
    title: "HOD / Department Admin",
    blurb: "Manages one department and its wards.",
  },
  {
    kind: "duty_doctor",
    title: "Duty Doctor / Ward Supervisor",
    blurb: "Supervises a ward shift and reviews handovers.",
  },
  {
    kind: "nurse",
    title: "Staff Nurse",
    blurb: "Writes and receives SBAR handovers on an assigned ward.",
  },
];

export default function Signup() {
  const navigate = useNavigate();
  return (
    <div className="login-wrap">
      <div className="card login-card">
        <AuthBrand />
        <h2>Create your account</h2>
        <p className="muted">Choose the role you will use. Super Admin will approve every request.</p>
        <div className="role-choice">
          {ROLES.map((role) => (
            <button key={role.kind} type="button" className="role-card" onClick={() => navigate(`/signup/${role.kind}`)}>
              <strong>{role.title}</strong>
              <span>{role.blurb}</span>
            </button>
          ))}
        </div>
        <p className="muted" style={{ marginTop: 16 }}>
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </div>
    </div>
  );
}
