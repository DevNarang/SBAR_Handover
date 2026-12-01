import { useEffect, useState } from "react";
import { ADMIN_MANAGER_ROLES, ASSIGNABLE_ROLES, ROLE_LABEL, api, type User, type Ward } from "../api";
import { useAuth } from "../auth";
import PasswordField from "../PasswordField";
import { notify, notifyError } from "../notify";

export default function Admin() {
  const { user } = useAuth();
  const isHod = user?.role === "hod";
  const canManage = ADMIN_MANAGER_ROLES.includes(user?.role || "");
  const [users, setUsers] = useState<User[]>([]);
  const [wards, setWards] = useState<Ward[]>([]);
  const [wardName, setWardName] = useState("");
  const [dept, setDept] = useState(user?.department || "");
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState<User | null>(null);
  const [removeText, setRemoveText] = useState("");
  const [form, setForm] = useState({
    email: "",
    employee_id: "",
    full_name: "",
    password: "",
    role: "nursing_officer",
    department: "",
    ward_ids: [] as number[],
  });

  const load = async () => {
    setWards(await api.get("/wards"));
    if (!isHod) setUsers(await api.get("/users"));
  };
  useEffect(() => {
    void load();
  }, [isHod]);

  useEffect(() => {
    if (isHod && user?.department) setDept(user.department);
  }, [isHod, user?.department]);

  return (
    <>
      <div className="topbar">
        <h2>{isHod ? "Department wards" : "Hospital admin"}</h2>
      </div>
      <div className="grid cards">
        {canManage && (
          <form
            className="card"
            onSubmit={async (e) => {
              e.preventDefault();
              setError("");
              try {
                await api.post("/users", form);
                notify("User created", `${form.full_name} can sign in with the password you set.`);
                await load();
              } catch (err) {
                notifyError("Could not create user", err instanceof Error ? err.message : "Try again.");
              }
            }}
          >
            <h3>Create user</h3>
            {(["full_name", "email", "employee_id", "password"] as const).map((k) => (
              <div className="field" key={k}>
                <label>{k.replace("_", " ")}</label>
                {k === "password" ? (
                  <PasswordField value={form.password} onChange={(value) => setForm({ ...form, password: value })} required autoComplete="new-password" />
                ) : (
                  <input value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} required />
                )}
              </div>
            ))}
            <div className="field">
              <label>Role</label>
              <select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                {ASSIGNABLE_ROLES.map((k) => (
                  <option key={k} value={k}>
                    {ROLE_LABEL[k]}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label>Assigned wards (outgoing and incoming nurses must share a ward)</label>
              {wards.map((w) => (
                <label key={w.id} className="inline" style={{ marginTop: 6 }}>
                  <input
                    type="checkbox"
                    checked={form.ward_ids.includes(w.id)}
                    onChange={(e) => {
                      const next = e.target.checked
                        ? [...form.ward_ids, w.id]
                        : form.ward_ids.filter((id) => id !== w.id);
                      setForm({ ...form, ward_ids: next });
                    }}
                  />
                  {w.name}
                </label>
              ))}
            </div>
            <div className="field">
              <label>Department (HOD)</label>
              <input value={form.department} onChange={(e) => setForm({ ...form, department: e.target.value })} />
            </div>
            <button className="btn primary">Create</button>
          </form>
        )}
        <form
          className="card"
          onSubmit={async (e) => {
            e.preventDefault();
            setError("");
            try {
              await api.post("/wards", { name: wardName, department: dept });
              notify("Ward added", `${wardName} (${dept}) is ready for nurse sign-up and rostering.`);
              setWardName("");
              await load();
            } catch (err) {
              const text = err instanceof Error ? err.message : "Could not add ward";
              setError(text);
              notifyError("Could not add ward", text);
            }
          }}
        >
          <h3>Create ward</h3>
          <p className="muted">
            {isHod
              ? "Nurses in your department can pick this ward when they sign up. Then Super Admin approves them and you roster the shift."
              : "Department Admins and nurses use the department tag to find this ward."}
          </p>
          <div className="field">
            <label>Name</label>
            <input value={wardName} onChange={(e) => setWardName(e.target.value)} required />
          </div>
          <div className="field">
            <label>Department</label>
            <input value={dept} onChange={(e) => setDept(e.target.value)} disabled={isHod} required />
          </div>
          {error && <p className="error">{error}</p>}
          <button className="btn primary" disabled={isHod && !user?.department}>
            Add ward
          </button>
        </form>
      </div>
      <div className="table-wrap" style={{ marginTop: 18 }}>
        <table>
          <thead>
            <tr>
              {isHod ? (
                <>
                  <th>Ward</th>
                  <th>Department</th>
                  <th>Active</th>
                </>
              ) : (
                <>
                  <th>Name</th>
                  <th>Role</th>
                  <th>Email</th>
                  <th>Status</th>
                  {canManage && <th></th>}
                </>
              )}
            </tr>
          </thead>
          <tbody>
            {isHod
              ? wards.map((w) => (
                  <tr key={w.id}>
                    <td>{w.name}</td>
                    <td>{w.department || "—"}</td>
                    <td>{w.is_active ? "Yes" : "No"}</td>
                  </tr>
                ))
              : users.map((u) => {
                  const locked = u.role === "super_admin";
                  return (
                    <tr key={u.id}>
                      <td>{u.full_name}</td>
                      <td>
                        {canManage && !locked ? (
                          <select
                            value={u.role}
                            onChange={async (e) => {
                              try {
                                await api.patch(`/users/${u.id}`, { role: e.target.value });
                                notify("Role updated", `${u.full_name} is now ${ROLE_LABEL[e.target.value]}.`);
                                await load();
                              } catch (err) {
                                notifyError("Could not change role", err instanceof Error ? err.message : "Try again.");
                              }
                            }}
                          >
                            {ASSIGNABLE_ROLES.map((role) => (
                              <option key={role} value={role}>
                                {ROLE_LABEL[role]}
                              </option>
                            ))}
                          </select>
                        ) : (
                          ROLE_LABEL[u.role] || u.role
                        )}
                      </td>
                      <td>{u.email}</td>
                      <td>
                        {canManage && !locked ? (
                          <button
                            type="button"
                            className="btn"
                            onClick={async () => {
                              try {
                                await api.patch(`/users/${u.id}`, { is_active: !u.is_active });
                                notify(u.is_active ? "User deactivated" : "User activated", u.full_name);
                                await load();
                              } catch (err) {
                                notifyError("Could not update user", err instanceof Error ? err.message : "Try again.");
                              }
                            }}
                          >
                            {u.is_active ? "Deactive" : "Activate"}
                          </button>
                        ) : locked ? (
                          "Locked"
                        ) : u.is_active ? (
                          "Active"
                        ) : (
                          "Deactive"
                        )}
                      </td>
                      {canManage && (
                        <td>
                          {locked ? (
                            "Super Admin"
                          ) : (
                            <button type="button" className="btn" onClick={() => { setRemoving(u); setRemoveText(""); }}>
                              Remove User
                            </button>
                          )}
                        </td>
                      )}
                    </tr>
                  );
                })}
          </tbody>
        </table>
      </div>
      {removing && (
        <div className="modal-backdrop" role="dialog" aria-modal="true">
          <div className="card" style={{ maxWidth: 420, margin: "12vh auto" }}>
            <h3>Remove {removing.full_name}?</h3>
            <p className="muted">
              This permanently deletes the login. Past handovers stay, with the author shown as Removed user. Type <strong>Remove</strong> to confirm.
            </p>
            <div className="field">
              <label>Confirmation</label>
              <input value={removeText} onChange={(e) => setRemoveText(e.target.value)} placeholder="Remove" />
            </div>
            <div className="inline">
              <button
                type="button"
                className="btn primary"
                disabled={removeText !== "Remove"}
                onClick={async () => {
                  try {
                    await api.delete(`/users/${removing.id}?confirmation=Remove`);
                    notify("User removed", `${removing.full_name} can no longer sign in.`);
                    setRemoving(null);
                    await load();
                  } catch (err) {
                    notifyError("Could not remove user", err instanceof Error ? err.message : "Try again.");
                  }
                }}
              >
                Permanently delete
              </button>
              <button type="button" className="btn" onClick={() => setRemoving(null)}>
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
