import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, downloadFile } from "../api";
import { nowIstIso } from "../clock";
import { notify, notifyError } from "../notify";
import { useAuth } from "../auth";

type Handover = Record<string, unknown> & {
  id: number;
  status: string;
  risk_level: string;
  suggested_risk: string;
  author_name?: string | null;
  can_edit?: boolean;
  lock_reason?: string | null;
  previous_handover_id?: number | null;
  previous_author_name?: string | null;
  previous_shift_type?: string | null;
  previous_shift_date?: string | null;
  patient?: { name: string; age: number; sex: string; mrn?: string };
  admission?: { bed_number: string; ward_name: string; diagnosis: string };
};

const SYSTEMS = [
  "respiratory",
  "cardiovascular",
  "neurological",
  "genitourinary",
  "musculoskeletal",
  "integumentary",
];

const TABS = ["S", "B", "A", "R"] as const;

type Vitals = {
  temp?: number | null; // °C; shown and typed in °F
  bp_systolic?: number | null;
  bp_diastolic?: number | null;
  pr?: number | null;
  rr?: number | null;
  spo2?: number | null;
  o2_support?: string | null;
  recorded_at?: string;
};

const VITALS = [
  ["bp_systolic", "BP Systolic (mmHg)"],
  ["bp_diastolic", "BP Diastolic (mmHg)"],
  ["pr", "Pulse Rate (beats/min)"],
  ["rr", "Resp. Rate (breaths/min)"],
] as const;

const O2_SUPPORT_OPTIONS = ["Room air"];

const TEMP_F_MIN = 77;
const TEMP_F_MAX = 113;
const cToF = (c: number) => Math.round((c * 1.8 + 32) * 10) / 10;
const fToC = (f: number) => Math.round(((f - 32) / 1.8) * 100) / 100;

export default function HandoverForm() {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const [h, setH] = useState<Handover | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("S");
  const [msg, setMsg] = useState("");
  const [voiceField, setVoiceField] = useState("current_situation");
  const [aiDraftOriginal, setAiDraftOriginal] = useState<{
    current_situation: string;
    significant_findings: string;
    immediate_treatment: string;
    nursing_care: string;
  } | null>(null);
  const [aiDraftFields, setAiDraftFields] = useState<{
    current_situation: string;
    significant_findings: string;
    immediate_treatment: string;
    nursing_care: string;
  } | null>(null);
  const recRef = useRef<MediaRecorder | null>(null);
  const hRef = useRef<Handover | null>(null);
  const saveSeq = useRef(0);
  hRef.current = h;

  useEffect(() => {
    api.get<Handover>(`/handovers/${id}`).then(setH).catch((e) => setMsg(String(e)));
  }, [id]);

  function patchLocal(patch: Record<string, unknown>) {
    setH((prev) => {
      if (!prev || prev.can_edit === false) return prev;
      const next = { ...prev, ...patch } as Handover;
      hRef.current = next;
      return next;
    });
  }

  async function save(patch: Record<string, unknown>) {
    const current = hRef.current;
    if (!current || current.can_edit === false) return;
    const next = { ...current, ...patch } as Handover;
    hRef.current = next;
    setH(next);
    const seq = ++saveSeq.current;
    let saved: Handover;
    try {
      saved = await api.patch<Handover>(`/handovers/${current.id}`, patch);
    } catch (e) {
      if (seq === saveSeq.current) notifyError("Could not save", String(e));
      return;
    }
    if (seq !== saveSeq.current) return;
    setH((prev) => {
      if (!prev) return saved;
      const merged = { ...saved } as Handover;
      for (const key of Object.keys(prev)) {
        if (JSON.stringify(prev[key]) !== JSON.stringify(next[key])) {
          (merged as Record<string, unknown>)[key] = prev[key];
        }
      }
      hRef.current = merged;
      return merged;
    });
  }

  function setField(key: string, value: unknown) {
    void save({ [key]: value });
  }

  async function submit() {
    setMsg("");
    try {
      const saved = await api.post<Handover>(`/handovers/${h!.id}/submit`);
      setH(saved);
      const name = saved.patient?.name || "patient";
      const bed = saved.admission?.bed_number ? ` · Bed ${saved.admission.bed_number}` : "";
      const text = `SBAR submitted for ${name}${bed}. The incoming nurse can view it but cannot change this note.`;
      setMsg(text);
      notify("SBAR submitted", text);
    } catch (e) {
      const text = String(e);
      setMsg(text);
      notifyError("Could not submit SBAR", text);
    }
  }

  async function review(action: "accept" | "return") {
    const saved = await api.post<Handover>(`/handovers/${h!.id}/review`, { action, comment: h?.review_comment });
    setH(saved);
    notify(action === "accept" ? "SBAR accepted" : "SBAR returned", saved.patient?.name || "Handover updated.");
  }

  async function aiDraft() {
    setMsg("Generating AI draft…");
    const r = await api.post<{ draft: string }>(`/ai/summary`, { handover_id: h!.id, payload: {} });
    try {
      const parsed = JSON.parse(r.draft.replace(/```json|```/g, "").trim());
      const fields = {
        current_situation: String(parsed.current_situation ?? ""),
        significant_findings: String(parsed.significant_findings ?? ""),
        immediate_treatment: String(parsed.immediate_treatment ?? ""),
        nursing_care: String(parsed.nursing_care ?? ""),
      };
      setAiDraftOriginal(fields);
      setAiDraftFields(fields);
      setMsg("Draft is in the panel. Insert it only if you choose Use this.");
      notify("AI draft ready", "Read and edit it, then use it or discard it.");
    } catch {
      const fields = {
        current_situation: r.draft,
        significant_findings: "",
        immediate_treatment: "",
        nursing_care: "",
      };
      setAiDraftOriginal(fields);
      setAiDraftFields(fields);
      setMsg("The model did not return structured fields. Edit the draft before using it.");
    }
  }

  async function recordVoice() {
    if (recRef.current) {
      recRef.current.stop();
      recRef.current = null;
      return;
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const rec = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    rec.ondataavailable = (e) => chunks.push(e.data);
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
      const fd = new FormData();
      fd.append("file", blob, "note.webm");
      const r = await api.post<{ text: string }>(`/ai/voice?handover_id=${h!.id}`, fd);
      const prev = String(h?.[voiceField] || "");
      await save({ [voiceField]: (prev ? prev + " " : "") + r.text });
      setMsg("Voice inserted into " + voiceField);
      notify("Voice added", `Inserted into ${voiceField.replaceAll("_", " ")}.`);
    };
    rec.start();
    recRef.current = rec;
    setMsg("Recording… tap Voice again to stop.");
  }

  if (!h) return <p className="muted">Loading SBAR…</p>;
  const readOnly = h.can_edit === false;
  const p = h.patient;
  const vitals = (h.vitals as Vitals) || {};
  const withVital = (patch: Vitals): Vitals => ({ ...vitals, ...patch, recorded_at: nowIstIso() });
  const exams = (h.system_exams as Record<string, { status: string; notes: string }>) || {};
  const reviewer = ["super_admin", "nursing_supervisor", "hod", "nursing_superintendent", "medical_superintendent"].includes(user?.role || "");

  return (
    <>
      <div className="topbar">
        <div>
          <h2>
            {p?.name} · Bed {h.admission?.bed_number}
          </h2>
          <p className="muted" style={{ margin: "4px 0 0" }}>
            {p?.age} / {p?.sex} · {h.admission?.ward_name} · {String(h.shift_type)} {String(h.shift_date)}
            {h.author_name ? ` · Written by ${h.author_name}` : ""}
          </p>
        </div>
        <div className="chips">
          <span className={`badge ${h.risk_level}`}>{String(h.risk_level)}</span>
          <span className={`badge ${h.status}`}>{String(h.status).replace("_", " ")}</span>
          <span className="chip">Suggested: {h.suggested_risk}</span>
          <button className="btn" onClick={() => downloadFile(`/handovers/${h.id}/report.pdf`, `sbar-${h.id}.pdf`)}>
            Download PDF
          </button>
          <button className="btn" onClick={() => nav("/ward")}>
            Back
          </button>
        </div>
      </div>

      {readOnly && (
        <p className="muted" style={{ marginBottom: 12 }}>
          {h.lock_reason || "This SBAR is read-only."} Open your assigned shift to carry these details into your own outgoing SBAR.
        </p>
      )}
      {!readOnly && h.previous_author_name && (
        <p className="notice ok" style={{ marginBottom: 12 }}>
          Details below were carried forward from {h.previous_author_name}'s {h.previous_shift_type} shift
          {h.previous_shift_date ? ` (${h.previous_shift_date})` : ""}. Edit anything that has changed, then submit as your outgoing SBAR.
        </p>
      )}

      {(!readOnly || reviewer) && (
      <div className="inline" style={{ marginBottom: 12 }}>
        <button className="btn primary" onClick={aiDraft}>
          AI draft
        </button>
        {!readOnly && (
        <>
        <select className="btn" value={voiceField} onChange={(e) => setVoiceField(e.target.value)}>
          <option value="current_situation">Voice → Situation</option>
          <option value="immediate_concern">Voice → Concern</option>
          <option value="significant_findings">Voice → Findings</option>
          <option value="nursing_care">Voice → Nursing care</option>
        </select>
        <button className="btn" onClick={recordVoice}>
          Voice
        </button>
        </>
        )}
      </div>
      )}
      {aiDraftFields && (
        <div className="card stack" style={{ marginBottom: 12 }}>
          <h3>AI draft</h3>
          <p className="muted">Edit this draft. It stays here until you insert it or discard it. Generate again replaces this panel only.</p>
          {([
            ["current_situation", "Situation"],
            ["significant_findings", "Findings"],
            ["immediate_treatment", "Treatment"],
            ["nursing_care", "Nursing care"],
          ] as const).map(([key, label]) => (
            <div className="field" key={key}>
              <label>{label}</label>
              <textarea
                value={aiDraftFields[key]}
                onChange={(e) => setAiDraftFields({ ...aiDraftFields, [key]: e.target.value })}
              />
            </div>
          ))}
          <div className="inline">
            {!readOnly && (
              <button
                className="btn primary"
                onClick={() => {
                  const corrected = JSON.stringify(aiDraftFields) !== JSON.stringify(aiDraftOriginal);
                  void api.post("/ai/apply", { handover_id: h.id, corrected }).catch(() => undefined);
                  void save(aiDraftFields);
                  setAiDraftFields(null);
                  setAiDraftOriginal(null);
                  notify("AI draft inserted", "The SBAR fields now include this draft.");
                }}
              >
                Use this
              </button>
            )}
            <button className="btn" onClick={() => { setAiDraftFields(null); setAiDraftOriginal(null); }}>
              Discard
            </button>
          </div>
        </div>
      )}
      {msg && (
        <p className={msg.toLowerCase().includes("error") || msg.includes("missing") ? "error" : msg.toLowerCase().includes("submitted") ? "notice ok" : "muted"}>
          {msg}
        </p>
      )}

      <div className="tabs">
        {TABS.map((t) => (
          <button key={t} className={"tab" + (tab === t ? " active" : "")} onClick={() => setTab(t)}>
            {t === "S" ? "Situation" : t === "B" ? "Background" : t === "A" ? "Assessment" : "Recommendation"}
          </button>
        ))}
      </div>

      <fieldset disabled={readOnly} style={{ border: 0, margin: 0, padding: 0, minInlineSize: "auto" }}>

      {tab === "S" && (
        <div className="card stack">
          <div className="row">
            <div className="field">
              <label>Diagnosis</label>
              <input value={String(h.diagnosis || "")} onChange={(e) => setH({ ...h, diagnosis: e.target.value })} onBlur={(e) => setField("diagnosis", e.target.value)} />
            </div>
            <div className="field">
              <label>Risk override</label>
              <select
                value={String(h.risk_level)}
                onChange={(e) => save({ risk_level: e.target.value, risk_override_reason: h.risk_override_reason || "Manual override" })}
              >
                <option value="stable">Stable</option>
                <option value="watch">Watch</option>
                <option value="critical">Critical</option>
              </select>
            </div>
          </div>
          <div className="field">
            <label>Reason for admission</label>
            <textarea value={String(h.reason_for_admission || "")} onBlur={(e) => setField("reason_for_admission", e.target.value)} onChange={(e) => setH({ ...h, reason_for_admission: e.target.value })} />
          </div>
          <div className="field">
            <label>Current situation</label>
            <textarea value={String(h.current_situation || "")} onBlur={(e) => setField("current_situation", e.target.value)} onChange={(e) => setH({ ...h, current_situation: e.target.value })} />
          </div>
          <label className="inline">
            <input type="checkbox" checked={Boolean(h.critical_flag)} onChange={(e) => save({ critical_flag: e.target.checked })} />
            Flag immediate concern as critical
          </label>
          <div className="field">
            <label>Immediate concern</label>
            <textarea value={String(h.immediate_concern || "")} onBlur={(e) => setField("immediate_concern", e.target.value)} onChange={(e) => setH({ ...h, immediate_concern: e.target.value })} />
          </div>
        </div>
      )}

      {tab === "B" && (
        <div className="card stack">
          <ListEditor
            label="Medical history"
            rows={(h.medical_history as { item: string; notes: string }[]) || []}
            onChange={(rows) => patchLocal({ medical_history: rows })}
            onCommit={(rows) => void save({ medical_history: rows })}
          />
          <ListEditor
            label="Surgical history"
            rows={(h.surgical_history as { item: string; notes: string }[]) || []}
            onChange={(rows) => patchLocal({ surgical_history: rows })}
            onCommit={(rows) => void save({ surgical_history: rows })}
          />
          <MedEditor
            rows={(h.medications as Record<string, string>[]) || []}
            onChange={(rows) => patchLocal({ medications: rows })}
            onCommit={(rows) => void save({ medications: rows })}
          />
          <label className="inline">
            <input type="checkbox" checked={Boolean(h.nkda)} onChange={(e) => save({ nkda: e.target.checked, allergies: e.target.checked ? [] : h.allergies })} />
            NKDA — no known drug allergies
          </label>
          {!h.nkda && (
            <AllergyEditor
              rows={(h.allergies as Record<string, string>[]) || []}
              onChange={(rows) => patchLocal({ allergies: rows })}
              onCommit={(rows) => void save({ allergies: rows })}
            />
          )}
        </div>
      )}

      {tab === "A" && (
        <div className="card stack">
          <div className="row">
            <TempField celsius={vitals.temp} onChange={(temp) => setH({ ...h, vitals: withVital({ temp }) })} onCommit={() => void save({ vitals })} />
            {VITALS.map(([k, label]) => (
              <div className="field" key={k}>
                <label>{label}</label>
                <input
                  type="number"
                  value={vitals[k] ?? ""}
                  onChange={(e) => setH({ ...h, vitals: withVital({ [k]: e.target.value === "" ? null : Number(e.target.value) }) })}
                  onBlur={() => save({ vitals })}
                />
              </div>
            ))}
            <div>
              <div className="field">
                <label>SpO₂ (%)</label>
                <input
                  type="number"
                  value={vitals.spo2 ?? ""}
                  onChange={(e) => setH({ ...h, vitals: withVital({ spo2: e.target.value === "" ? null : Number(e.target.value) }) })}
                  onBlur={() => save({ vitals })}
                />
              </div>
              <O2SupportField
                value={vitals.o2_support || ""}
                onChange={(o2_support) => patchLocal({ vitals: withVital({ o2_support }) })}
                onCommit={(o2_support) => void save({ vitals: withVital({ o2_support: o2_support.trim() || null }) })}
              />
            </div>
          </div>
          {SYSTEMS.map((sys) => {
            const ex = exams[sys] || { status: "normal", notes: "" };
            return (
              <div key={sys} className="row">
                <div className="field">
                  <label>{sys}</label>
                  <select
                    value={ex.status}
                    onChange={(e) => save({ system_exams: { ...exams, [sys]: { ...ex, status: e.target.value } } })}
                  >
                    <option value="normal">Normal</option>
                    <option value="abnormal">Abnormal</option>
                  </select>
                </div>
                <div className="field">
                  <label>Notes</label>
                  <input
                    value={ex.notes}
                    onChange={(e) => {
                      const next = { ...exams, [sys]: { ...ex, notes: e.target.value } };
                      setH({ ...h, system_exams: next });
                    }}
                    onBlur={() => save({ system_exams: exams })}
                  />
                </div>
              </div>
            );
          })}
          <div className="field">
            <label>Significant findings</label>
            <textarea value={String(h.significant_findings || "")} onChange={(e) => setH({ ...h, significant_findings: e.target.value })} onBlur={(e) => setField("significant_findings", e.target.value)} />
          </div>
        </div>
      )}

      {tab === "R" && (
        <div className="card stack">
          <div className="field">
            <label>Immediate treatment</label>
            <textarea value={String(h.immediate_treatment || "")} onChange={(e) => setH({ ...h, immediate_treatment: e.target.value })} onBlur={(e) => setField("immediate_treatment", e.target.value)} />
          </div>
          <div className="field">
            <label>Nursing care required</label>
            <textarea value={String(h.nursing_care || "")} onChange={(e) => setH({ ...h, nursing_care: e.target.value })} onBlur={(e) => setField("nursing_care", e.target.value)} />
          </div>
          <div className="field">
            <label>Team communication</label>
            <textarea value={String(h.team_communication || "")} onChange={(e) => setH({ ...h, team_communication: e.target.value })} onBlur={(e) => setField("team_communication", e.target.value)} />
          </div>
          <div className="row">
            <div className="field">
              <label>Expected discharge</label>
              <input type="date" value={String(h.expected_discharge_date || "")} onChange={(e) => save({ expected_discharge_date: e.target.value || null })} />
            </div>
            <div className="field">
              <label>Follow-up</label>
              <input value={String(h.follow_up || "")} onChange={(e) => setH({ ...h, follow_up: e.target.value })} onBlur={(e) => setField("follow_up", e.target.value)} />
            </div>
          </div>
          <div className="field">
            <label>Home care needs</label>
            <textarea value={String(h.home_care_needs || "")} onChange={(e) => setH({ ...h, home_care_needs: e.target.value })} onBlur={(e) => setField("home_care_needs", e.target.value)} />
          </div>
        </div>
      )}
      </fieldset>

      <div className="inline" style={{ marginTop: 16 }}>
        {!readOnly && h.status !== "accepted" && (
          <button className="btn primary" onClick={submit}>
            Submit handover
          </button>
        )}
        {reviewer && (h.status === "submitted" || h.status === "under_review") && (
          <>
            <button className="btn" onClick={() => review("accept")}>
              Accept
            </button>
            <button className="btn danger" onClick={() => review("return")}>
              Return
            </button>
          </>
        )}
        <EscalateButton handoverId={h.id} />
      </div>
    </>
  );
}

function EscalateButton({ handoverId }: { handoverId: number }) {
  const [open, setOpen] = useState(false);
  const [description, setDescription] = useState("");
  return (
    <>
      <button className="btn" onClick={() => setOpen(!open)}>
        Escalate
      </button>
      {open && (
        <div className="card" style={{ width: "100%" }}>
          <div className="field">
            <label>Escalation note</label>
            <textarea value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <button
            className="btn danger"
            onClick={async () => {
              await api.post("/escalations", { handover_id: handoverId, severity: "high", description });
              setOpen(false);
              notify("Escalation sent", "A supervisor can now review this from Escalations.");
            }}
          >
            Send to supervisor
          </button>
        </div>
      )}
    </>
  );
}

function TempField({
  celsius,
  onChange,
  onCommit,
}: {
  celsius?: number | null;
  onChange: (celsius: number | null) => void;
  onCommit: () => void;
}) {
  // Keep what is being typed, so converting units never rewrites it mid-entry.
  const [draft, setDraft] = useState<string | null>(null);
  const inRange = (f: number) => f >= TEMP_F_MIN && f <= TEMP_F_MAX;
  const [invalid, setInvalid] = useState(false);
  return (
    <div className="field">
      <label>Temp (°F)</label>
      <input
        type="number"
        step="0.1"
        value={draft ?? (celsius == null ? "" : cToF(celsius))}
        onChange={(e) => {
          const text = e.target.value;
          setDraft(text);
          setInvalid(false);
          onChange(text !== "" && inRange(Number(text)) ? fToC(Number(text)) : null);
        }}
        onBlur={() => {
          const bad = draft !== null && draft !== "" && !inRange(Number(draft));
          setInvalid(bad);
          if (!bad) setDraft(null);
          onCommit();
        }}
      />
      {invalid && (
        <span className="error">
          Not saved. Enter the temperature in °F, between {TEMP_F_MIN} and {TEMP_F_MAX}.
        </span>
      )}
    </div>
  );
}

function O2SupportField({
  value,
  onChange,
  onCommit,
}: {
  value: string;
  onChange: (value: string) => void;
  onCommit: (value: string) => void;
}) {
  const listed = O2_SUPPORT_OPTIONS.includes(value);
  const [other, setOther] = useState(value !== "" && !listed);
  return (
    <div className="field">
      <label>O₂ Support</label>
      <select
        value={other ? "other" : value}
        onChange={(e) => {
          const isOther = e.target.value === "other";
          setOther(isOther);
          onCommit(isOther ? "" : e.target.value);
        }}
      >
        <option value="">Select</option>
        {O2_SUPPORT_OPTIONS.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
        <option value="other">Other (specify)</option>
      </select>
      {other && (
        <input
          placeholder="Specify O₂ support"
          maxLength={120}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onBlur={(e) => onCommit(e.target.value)}
        />
      )}
    </div>
  );
}

function ListEditor({
  label,
  rows,
  onChange,
  onCommit,
}: {
  label: string;
  rows: { item: string; notes: string }[];
  onChange: (rows: { item: string; notes: string }[]) => void;
  onCommit: (rows: { item: string; notes: string }[]) => void;
}) {
  function withCell(i: number, key: "item" | "notes", value: string) {
    return rows.map((x, j) => (j === i ? { ...x, [key]: value } : x));
  }
  return (
    <div>
      <strong>{label}</strong>
      {rows.map((r, i) => (
        <div className="row" key={i} style={{ marginTop: 8 }}>
          <input
            value={r.item}
            placeholder="Item"
            onChange={(e) => onChange(withCell(i, "item", e.target.value))}
            onBlur={(e) => onCommit(withCell(i, "item", e.target.value))}
          />
          <input
            value={r.notes}
            placeholder="Notes"
            onChange={(e) => onChange(withCell(i, "notes", e.target.value))}
            onBlur={(e) => onCommit(withCell(i, "notes", e.target.value))}
          />
        </div>
      ))}
      <button className="btn" style={{ marginTop: 8 }} onClick={() => onCommit([...rows, { item: "", notes: "" }])}>
        Add
      </button>
    </div>
  );
}

function MedEditor({
  rows,
  onChange,
  onCommit,
}: {
  rows: Record<string, string>[];
  onChange: (r: Record<string, string>[]) => void;
  onCommit: (r: Record<string, string>[]) => void;
}) {
  function withCell(i: number, key: string, value: string) {
    return rows.map((x, j) => (j === i ? { ...x, [key]: value } : x));
  }
  return (
    <div>
      <strong>Current medications</strong>
      {rows.map((r, i) => (
        <div className="row" key={i} style={{ marginTop: 8, gridTemplateColumns: "2fr 1fr 1fr 1fr" }}>
          {["name", "dose", "route", "frequency"].map((k) => (
            <input
              key={k}
              placeholder={k}
              value={r[k] || ""}
              onChange={(e) => onChange(withCell(i, k, e.target.value))}
              onBlur={(e) => onCommit(withCell(i, k, e.target.value))}
            />
          ))}
        </div>
      ))}
      <button
        className="btn"
        style={{ marginTop: 8 }}
        onClick={() => onCommit([...rows, { name: "", dose: "", route: "", frequency: "", notes: "" }])}
      >
        Add medication
      </button>
    </div>
  );
}

function AllergyEditor({
  rows,
  onChange,
  onCommit,
}: {
  rows: Record<string, string>[];
  onChange: (r: Record<string, string>[]) => void;
  onCommit: (r: Record<string, string>[]) => void;
}) {
  function withCell(i: number, key: string, value: string) {
    return rows.map((x, j) => (j === i ? { ...x, [key]: value } : x));
  }
  return (
    <div>
      <strong>Allergies</strong>
      {rows.map((r, i) => (
        <div className="row" key={i} style={{ marginTop: 8 }}>
          <input
            placeholder="Allergen"
            value={r.allergen || ""}
            onChange={(e) => onChange(withCell(i, "allergen", e.target.value))}
            onBlur={(e) => onCommit(withCell(i, "allergen", e.target.value))}
          />
          <input
            placeholder="Reaction"
            value={r.reaction || ""}
            onChange={(e) => onChange(withCell(i, "reaction", e.target.value))}
            onBlur={(e) => onCommit(withCell(i, "reaction", e.target.value))}
          />
        </div>
      ))}
      <button
        className="btn"
        style={{ marginTop: 8 }}
        onClick={() => onCommit([...rows, { allergen: "", reaction: "", severity: "moderate" }])}
      >
        Add allergy
      </button>
    </div>
  );
}
