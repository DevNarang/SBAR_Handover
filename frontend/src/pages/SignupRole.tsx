import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { api, type SignupOptions } from "../api";
import PasswordField from "../PasswordField";
import AuthBrand from "./AuthBrand";
import { notify } from "../notify";

const KINDS: Record<
  string,
  {
    title: string;
    kind: string;
    needsDept: boolean;
    newDept: boolean;
    needsWard: boolean;
    wardOptional: boolean;
    needsDesignation: boolean;
  }
> = {
  medical_superintendent: {
    title: "Medical Superintendent sign-up",
    kind: "medical_superintendent",
    needsDept: false,
    newDept: false,
    needsWard: false,
    wardOptional: false,
    needsDesignation: true,
  },
  nursing_superintendent: {
    title: "Nursing Superintendent sign-up",
    kind: "nursing_superintendent",
    needsDept: false,
    newDept: false,
    needsWard: false,
    wardOptional: false,
    needsDesignation: true,
  },
  admin: {
    title: "HOD / Department Admin sign-up",
    kind: "department_admin",
    needsDept: true,
    newDept: true,
    needsWard: false,
    wardOptional: false,
    needsDesignation: true,
  },
  department_admin: {
    title: "HOD / Department Admin sign-up",
    kind: "department_admin",
    needsDept: true,
    newDept: true,
    needsWard: false,
    wardOptional: false,
    needsDesignation: true,
  },
  hod: {
    title: "HOD / Department Admin sign-up",
    kind: "department_admin",
    needsDept: true,
    newDept: true,
    needsWard: false,
    wardOptional: false,
    needsDesignation: true,
  },
  duty_doctor: {
    title: "Duty Doctor / Ward Supervisor sign-up",
    kind: "duty_doctor",
    needsDept: true,
    newDept: false,
    needsWard: true,
    wardOptional: true,
    needsDesignation: false,
  },
  nursing_supervisor: {
    title: "Duty Doctor / Ward Supervisor sign-up",
    kind: "duty_doctor",
    needsDept: true,
    newDept: false,
    needsWard: true,
    wardOptional: true,
    needsDesignation: false,
  },
  nurse: {
    title: "Staff Nurse sign-up",
    kind: "nurse",
    needsDept: true,
    newDept: false,
    needsWard: true,
    wardOptional: false,
    needsDesignation: false,
  },
  nursing_officer: {
    title: "Staff Nurse sign-up",
    kind: "nurse",
    needsDept: true,
    newDept: false,
    needsWard: true,
    wardOptional: false,
    needsDesignation: false,
  },
};

export default function SignupRole() {
  const { kind: kindParam } = useParams();
  const spec = KINDS[kindParam || ""];
  const navigate = useNavigate();
  const [options, setOptions] = useState<SignupOptions>({ departments: [], wards: [] });
  const [newDept, setNewDept] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [form, setForm] = useState({
    full_name: "",
    employee_id: "",
    email: "",
    mobile: "",
    department: "",
    new_department: "",
    ward_id: "",
    designation: "",
    password: "",
    confirm_password: "",
  });

  useEffect(() => {
    void api.get<SignupOptions>("/auth/signup-options").then((opts) => {
      setOptions(opts);
      if (spec?.newDept && opts.departments.length === 0) setNewDept(true);
    });
  }, [spec?.newDept]);

  if (!spec) return <Navigate to="/signup" replace />;

  const wards = options.wards.filter((w) => !form.department || w.department === form.department);
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  return (
    <div className="login-wrap">
      <div className="card login-card">
        <AuthBrand />
        <h2>{spec.title}</h2>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            try {
              const res = await api.post<{ queue: string; submitted_at: string }>("/auth/signup", {
                kind: spec.kind,
                ...form,
                department: newDept ? "" : form.department,
                new_department: newDept ? form.new_department : "",
                ward_id: form.ward_id ? Number(form.ward_id) : null,
              });
              notify("Request submitted", "The Super Admin will review your access.");
              navigate("/awaiting", { replace: true, state: { code: "pending", queue: res.queue, submitted_at: res.submitted_at } });
            } catch (err) {
              setError(err instanceof Error ? err.message : "Could not submit");
            } finally {
              setBusy(false);
            }
          }}
        >
          <div className="field">
            <label>Full name</label>
            <input value={form.full_name} onChange={(e) => set("full_name", e.target.value)} required />
          </div>
          <div className="field">
            <label>Employee ID</label>
            <input value={form.employee_id} onChange={(e) => set("employee_id", e.target.value)} required />
          </div>
          <div className="field">
            <label>Official email</label>
            <input type="email" value={form.email} onChange={(e) => set("email", e.target.value)} required />
          </div>
          <div className="field">
            <label>Mobile number</label>
            <input value={form.mobile} onChange={(e) => set("mobile", e.target.value)} required />
          </div>
          {spec.needsDept && (
            <div className="field">
              <label>Department</label>
              {!newDept ? (
                <select
                  value={form.department}
                  onChange={(e) => {
                    set("department", e.target.value);
                    set("ward_id", "");
                  }}
                  required={options.departments.length > 0}
                >
                  <option value="">Select department</option>
                  {options.departments.map((d) => (
                    <option key={d} value={d}>
                      {d}
                    </option>
                  ))}
                </select>
              ) : (
                <input value={form.new_department} onChange={(e) => set("new_department", e.target.value)} placeholder="New department name" required />
              )}
              {spec.newDept && (
                <label className="inline" style={{ marginTop: 8 }}>
                  <input type="checkbox" checked={newDept} onChange={(e) => setNewDept(e.target.checked)} />
                  Request a new department
                </label>
              )}
            </div>
          )}
          {spec.needsWard && (
            <div className="field">
              <label>Ward / Unit{spec.wardOptional ? " (optional)" : ""}</label>
              <select
                value={form.ward_id}
                onChange={(e) => set("ward_id", e.target.value)}
                required={!spec.wardOptional}
                disabled={spec.needsDept && !form.department}
              >
                <option value="">{form.department || !spec.needsDept ? "Select ward" : "Choose a department first"}</option>
                {wards.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}
                  </option>
                ))}
              </select>
              {options.wards.length === 0 && <p className="muted">No wards yet. Ask the Super Admin to add a ward first.</p>}
            </div>
          )}
          {spec.needsDesignation && (
            <div className="field">
              <label>Designation</label>
              <input value={form.designation} onChange={(e) => set("designation", e.target.value)} required />
            </div>
          )}
          <div className="field">
            <label>Password</label>
            <PasswordField value={form.password} onChange={(value) => set("password", value)} required minLength={8} autoComplete="new-password" />
          </div>
          <div className="field">
            <label>Confirm password</label>
            <PasswordField value={form.confirm_password} onChange={(value) => set("confirm_password", value)} required autoComplete="new-password" />
          </div>
          {error && <p className="error">{error}</p>}
          <button className="btn primary" disabled={busy || (spec.needsWard && !spec.wardOptional && options.wards.length === 0)} style={{ width: "100%" }}>
            {busy ? "Submitting…" : "Request access"}
          </button>
        </form>
        <p className="muted" style={{ marginTop: 12 }}>
          Sent to Super Admin for approval. You cannot log in until approved.
        </p>
        <p className="muted">
          <Link to="/signup">Back to role selection</Link>
        </p>
      </div>
    </div>
  );
}
