import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, downloadFile, type Ward } from "../api";
import { formatIst } from "../clock";
import { notify, notifyError } from "../notify";
import { SHIFTS } from "../shifts";

type Scope = "patient" | "ward";
type Statement = { text: string; sources: number[] };
type Source = { n: number; kind: string; id: number; label: string };

type Listed = {
  id: number;
  scope: Scope;
  provider: "gemini" | "fallback";
  generated_at: string;
  data_as_of: string | null;
  generated_by: string | null;
  title: string;
  ward_id: number;
  ward_name: string | null;
  admission_id: number | null;
  shift_type: string;
  shift_date: string;
  question: string | null;
  flagged: boolean;
};

type Identity = {
  admission_id: number;
  bed: string;
  name: string;
  age: number;
  sex: string;
  risk: string | null;
  status: string;
};

type PatientFacts = Identity & {
  diagnosis: string;
  allergies: { kind: "allergy" | "nkda" | "not_recorded"; text: string };
  vitals: { label: string; value: string }[];
  vitals_source: string | null;
  vitals_recorded_at: string | null;
};

type WardFacts = {
  counts: { patients: number; critical: number; watch: number; open_escalations: number; submitted: number; total: number };
  rows: (Identity & { next_action: string })[];
};

type Report = Listed & {
  facts: PatientFacts | WardFacts;
  narrative: {
    answer: Statement | null;
    sections: (Statement & { title: string })[];
    concerns: (Statement & { admission_id: number })[];
    not_recorded: string[];
  };
  sources: Source[];
};

type Admission = { id: number; ward_id: number; bed_number: string; patient: { name: string; age: number; sex: string } | null };
type SummaryRequest = {
  scope: Scope;
  ward_id: number;
  admission_id?: number | null;
  shift_type?: string;
  shift_date?: string;
  question?: string | null;
};

const CHIPS: Record<Scope, string[]> = {
  patient: ["What changed since last shift?", "Pending tasks", "Allergies and medications", "Vitals trend"],
  ward: ["Who is critical?", "Pending tasks", "Open escalations", "Missing SBARs"],
};
const FILTERS = [
  { id: "", label: "All" },
  { id: "patient", label: "Patient" },
  { id: "ward", label: "Ward" },
  { id: "questions", label: "Questions" },
];
const NOTICE = "AI draft — verify against the chart before acting.";
const SOURCE_PAGE: Record<string, string> = { task: "/tasks", escalation: "/escalations", admission: "/patients" };

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const sexShort = (s: string) => (s === "male" ? "M" : s === "female" ? "F" : cap(s));
const stamp = (iso: string | null) => (iso ? formatIst(iso).replace(/:\d{2}$/, "") : "—");
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));
const reportName = (r: Listed) =>
  r.question ? `Question · ${r.question}` : `${r.scope === "ward" ? "Ward" : "Patient"} summary · ${r.title}`;

function createSummary(body: SummaryRequest) {
  return api.post<Report>("/assistant/summary", body);
}

export default function AiAssistant() {
  const [params] = useSearchParams();
  const reportId = Number(params.get("report") || 0);
  if (reportId) return <ReportView key={reportId} id={reportId} />;
  if (params.get("view") === "history") return <History />;
  return <Ask />;
}

function Head({ sub, chips }: { sub: string; chips?: string[] }) {
  return (
    <div className="topbar">
      <div>
        <h2>AI Assistant</h2>
        <p className="muted" style={{ margin: "4px 0 0" }}>
          {sub}
        </p>
      </div>
      <div className="chips">
        {chips?.filter(Boolean).map((c) => (
          <span className="chip" key={c}>
            {c}
          </span>
        ))}
      </div>
    </div>
  );
}

function Ask() {
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const scope: Scope = params.get("scope") === "ward" ? "ward" : "patient";
  const wanted = Number(params.get("admission") || 0);
  const [wards, setWards] = useState<Ward[] | null>(null);
  const [admissions, setAdmissions] = useState<Admission[]>([]);
  const [now, setNow] = useState<{ shift_type: string; shift_date: string } | null>(null);
  const [recent, setRecent] = useState<Listed[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const fail = (e: unknown) => setError(errorText(e));
    api.get<Ward[]>("/wards").then((w) => setWards(w.filter((x) => x.is_active))).catch(fail);
    api.get<Admission[]>("/admissions").then(setAdmissions).catch(fail);
    api.get<{ shift_type: string; shift_date: string }>("/meta/shift").then(setNow).catch(fail);
    api.get<Listed[]>("/assistant/reports?limit=5").then(setRecent).catch(fail);
  }, []);

  const wardId =
    Number(params.get("ward") || 0) || admissions.find((a) => a.id === wanted)?.ward_id || wards?.[0]?.id || 0;
  const ward = wards?.find((w) => w.id === wardId);
  const patients = admissions.filter((a) => a.ward_id === wardId);
  const admissionId = patients.some((a) => a.id === wanted) ? wanted : patients[0]?.id || 0;
  const shift = params.get("shift") || now?.shift_type || "";

  function setParam(changes: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next, { replace: true });
  }

  async function generate() {
    setBusy(true);
    setError("");
    try {
      const report = await createSummary({
        scope,
        ward_id: wardId,
        admission_id: scope === "patient" ? admissionId : null,
        shift_type: shift || undefined,
        question: question.trim() || null,
      });
      nav(`/ai?report=${report.id}`);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  const chips = [now && shift ? `${cap(shift)} shift · ${now.shift_date}` : "", ward?.name || ""];

  if (wards && wards.length === 0) {
    return (
      <>
        <Head sub="Get a summary of one patient or the whole ward" />
        <div className="card">No ward is assigned to you yet.</div>
      </>
    );
  }

  return (
    <>
      <Head sub="Get a summary of one patient or the whole ward" chips={chips} />
      <div className="card">
        <div className="stack">
          <div className="tabs" style={{ margin: 0 }}>
            {(["patient", "ward"] as const).map((s) => (
              <button
                key={s}
                className={"tab" + (s === scope ? " active" : "")}
                aria-pressed={s === scope}
                disabled={busy}
                onClick={() => {
                  setParam({ scope: s });
                  if (CHIPS[scope].includes(question)) setQuestion("");
                }}
              >
                {s === "patient" ? "One patient" : "Entire ward"}
              </button>
            ))}
          </div>
          <div className="row">
            <div className="field">
              <label htmlFor="ai-ward">Ward</label>
              <select
                id="ai-ward"
                value={wardId || ""}
                disabled={busy}
                onChange={(e) => setParam({ ward: e.target.value, admission: null })}
              >
                {wards?.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name}
                  </option>
                ))}
              </select>
            </div>
            {scope === "patient" ? (
              <div className="field">
                <label htmlFor="ai-patient">Patient</label>
                <select
                  id="ai-patient"
                  value={admissionId || ""}
                  disabled={busy}
                  onChange={(e) => setParam({ ward: String(wardId), admission: e.target.value })}
                >
                  {patients.length === 0 && <option value="">No active patients</option>}
                  {patients.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.bed_number} · {a.patient?.name} · {a.patient?.age} {sexShort(a.patient?.sex || "")}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <div className="field">
                <label htmlFor="ai-shift">Shift</label>
                <select id="ai-shift" value={shift} disabled={busy} onChange={(e) => setParam({ shift: e.target.value })}>
                  {SHIFTS.map((s) => (
                    <option key={s.id} value={s.id}>
                      {cap(s.id)}
                      {s.id === now?.shift_type ? " (current)" : ""}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
          <div className="field" style={{ margin: 0 }}>
            <label htmlFor="ai-question">Ask a question (optional)</label>
            <textarea
              id="ai-question"
              maxLength={500}
              value={question}
              disabled={busy}
              placeholder={
                scope === "ward" ? "e.g. Which patients need attention first, and why?" : "e.g. What changed since the last shift?"
              }
              onChange={(e) => setQuestion(e.target.value)}
            />
          </div>
          <div className="inline">
            {CHIPS[scope].map((c) => (
              <button key={c} className="chip" disabled={busy} onClick={() => setQuestion(c)}>
                {c}
              </button>
            ))}
          </div>
          {error && (
            <p className="error" role="alert" style={{ margin: 0 }}>
              {error}
            </p>
          )}
          <div>
            <button className="btn primary" disabled={busy || !wardId || (scope === "patient" && !admissionId)} onClick={() => void generate()}>
              {busy ? "Reading records…" : "Generate summary"}
            </button>
          </div>
        </div>
      </div>
      <div className="card" style={{ marginTop: 14 }}>
        <div className="inline" style={{ justifyContent: "space-between" }}>
          <h3>Recent summaries</h3>
          <Link to="/ai?view=history">View all</Link>
        </div>
        {recent.length === 0 && <p className="muted">No saved summaries yet.</p>}
        {recent.map((r) => (
          <p key={r.id} style={{ margin: "8px 0" }}>
            <Link to={`/ai?report=${r.id}`}>{reportName(r)}</Link>{" "}
            <span className="muted">
              · {cap(r.shift_type)} · {stamp(r.generated_at)} · {r.generated_by}
            </span>
          </p>
        ))}
      </div>
    </>
  );
}

function History() {
  const nav = useNavigate();
  const [filter, setFilter] = useState("");
  const [rows, setRows] = useState<Listed[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let stale = false;
    const query = filter === "questions" ? "&questions=true" : filter ? `&scope=${filter}` : "";
    api
      .get<Listed[]>(`/assistant/reports?limit=200${query}`)
      .then((r) => !stale && setRows(r))
      .catch((e) => !stale && setError(errorText(e)));
    return () => {
      stale = true;
    };
  }, [filter]);

  return (
    <>
      <Head sub="Saved summaries — who generated what, and when" />
      <div className="inline" style={{ marginBottom: 14, justifyContent: "space-between" }}>
        <div className="tabs" style={{ margin: 0 }}>
          {FILTERS.map((f) => (
            <button
              key={f.id}
              className={"tab" + (f.id === filter ? " active" : "")}
              aria-pressed={f.id === filter}
              onClick={() => setFilter(f.id)}
            >
              {f.label}
            </button>
          ))}
        </div>
        <Link to="/ai">New summary</Link>
      </div>
      {error && <p className="error">{error}</p>}
      {rows && rows.length === 0 && <div className="card">No saved summaries here yet.</div>}
      {rows && rows.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Report</th>
                <th>Shift · time</th>
                <th>Generated by</th>
                <th>Source</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    {reportName(r)}
                    {r.question && <div className="muted">{r.title}</div>}
                  </td>
                  <td>
                    {cap(r.shift_type)} {r.shift_date}
                    <div className="muted">{stamp(r.generated_at)}</div>
                  </td>
                  <td>{r.generated_by}</td>
                  <td>
                    <div className="inline">
                      <ProviderBadge provider={r.provider} />
                      {r.flagged && <span className="badge critical">Mistake reported</span>}
                    </div>
                  </td>
                  <td>
                    <button className="btn" onClick={() => nav(`/ai?report=${r.id}`)}>
                      Open
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function ProviderBadge({ provider }: { provider: Listed["provider"] }) {
  return provider === "gemini" ? (
    <span className="badge submitted">AI</span>
  ) : (
    <span className="badge returned">Basic (AI offline)</span>
  );
}

function Cites({ numbers, sources }: { numbers: number[]; sources: Source[] }) {
  return (
    <>
      {numbers.map((n) => {
        const s = sources.find((x) => x.n === n);
        if (!s) return null;
        return (
          <Link
            key={n}
            to={s.kind === "handover" ? `/handover/${s.id}` : SOURCE_PAGE[s.kind] || "/"}
            title={s.label}
            aria-label={`Source ${n}: ${s.label}`}
            onClick={(e) => e.stopPropagation()}
          >
            {" "}
            [{n}]
          </Link>
        );
      })}
    </>
  );
}

function RiskBadge({ risk }: { risk: string | null }) {
  return <span className={`badge ${risk || "missing"}`}>{risk || "Not recorded"}</span>;
}

function ReportView({ id }: { id: number }) {
  const nav = useNavigate();
  const [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const running = useRef(false);

  useEffect(() => {
    api.get<Report>(`/assistant/reports/${id}`).then(setReport).catch((e) => setError(errorText(e)));
  }, [id]);

  async function run(body: SummaryRequest) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    try {
      const next = await createSummary(body);
      nav(`/ai?report=${next.id}`);
    } catch (e) {
      notifyError("Could not generate the summary", errorText(e));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  if (error) {
    return (
      <>
        <Head sub="Saved summary" />
        <p className="error">{error}</p>
        <Link to="/ai">Back to AI Assistant</Link>
      </>
    );
  }
  if (!report) return <p className="muted">Loading summary…</p>;

  const { narrative, sources } = report;
  const shift = { ward_id: report.ward_id, shift_type: report.shift_type, shift_date: report.shift_date };

  return (
    <>
      <Head
        sub={report.scope === "ward" ? "Ward summary" : "Patient summary"}
        chips={[`${cap(report.shift_type)} shift · ${report.shift_date}`, report.ward_name || ""]}
      />
      <div className="demo" style={{ margin: "0 0 14px" }}>
        <strong>{NOTICE}</strong> Generated {stamp(report.generated_at)} IST by {report.generated_by}, from data recorded up to{" "}
        {stamp(report.data_as_of)}. Numbers in [ ] open the source record. <ProviderBadge provider={report.provider} />
      </div>
      {busy && (
        <p className="muted" role="status">
          Reading records…
        </p>
      )}
      {report.question && narrative.answer && (
        <div className="card" style={{ marginBottom: 14 }}>
          <h3>Answer</h3>
          <p className="muted" style={{ margin: "0 0 6px" }}>
            {report.question}
          </p>
          <p style={{ margin: 0, whiteSpace: "pre-line" }}>
            {narrative.answer.text}
            <Cites numbers={narrative.answer.sources} sources={sources} />
          </p>
        </div>
      )}
      {report.scope === "ward" ? (
        <WardResult
          report={report}
          facts={report.facts as WardFacts}
          onOpen={(admission_id) => void run({ scope: "patient", admission_id, ...shift })}
        />
      ) : (
        <PatientResult report={report} facts={report.facts as PatientFacts} />
      )}
      <Actions
        report={report}
        busy={busy}
        onFlagged={setReport}
        onRegenerate={() =>
          void run({ scope: report.scope, admission_id: report.admission_id, question: report.question, ...shift })
        }
      />
    </>
  );
}

function Vital({ value }: { value: string }) {
  const [, number, unit] = /^([\d./—-]+) (.+)$/.exec(value) || [];
  if (!number) return <>{value}</>;
  return (
    <>
      {number} <small className="muted">{unit}</small>
    </>
  );
}

function PatientResult({ report, facts }: { report: Report; facts: PatientFacts }) {
  const { narrative, sources } = report;
  const allergy = { allergy: "critical", nkda: "stable", not_recorded: "watch" }[facts.allergies.kind];
  return (
    <div className="card">
      <div className="topbar" style={{ marginBottom: 8 }}>
        <div>
          <h2 style={{ fontSize: 20 }}>
            {facts.bed} · {facts.name} · {facts.age} {sexShort(facts.sex)}
          </h2>
          <p className="muted" style={{ margin: 0 }}>
            {facts.diagnosis}
          </p>
        </div>
        <div className="chips">
          <RiskBadge risk={facts.risk} />
          <span className={`badge ${facts.status}`}>
            {facts.status === "missing" ? "No SBAR this shift" : `SBAR ${facts.status.replace("_", " ")}`}
          </span>
          <span className={`badge ${allergy}`}>{facts.allergies.text}</span>
        </div>
      </div>
      <div className="grid stats ai-vitals">
        {facts.vitals.map((v) => (
          <div className="card" key={v.label}>
            <h3>{v.label}</h3>
            <div className="stat">
              <Vital value={v.value} />
            </div>
          </div>
        ))}
      </div>
      <p className="muted" style={{ margin: "8px 0 14px", fontSize: 13 }}>
        {facts.vitals_source
          ? `Vitals from ${facts.vitals_source}${facts.vitals_recorded_at ? `, recorded ${stamp(facts.vitals_recorded_at)}` : ""}`
          : "No vitals recorded"}
      </p>
      {narrative.sections.map((s) => (
        <div key={s.title}>
          <h3>{s.title}</h3>
          <p style={{ margin: "0 0 14px" }}>
            {s.text}
            <Cites numbers={s.sources} sources={sources} />
          </p>
        </div>
      ))}
      <NotRecorded items={narrative.not_recorded} />
    </div>
  );
}

function WardResult({ report, facts, onOpen }: { report: Report; facts: WardFacts; onOpen: (admissionId: number) => void }) {
  const { narrative, sources } = report;
  const c = facts.counts;
  const tiles = [
    ["Patients", c.patients],
    ["Critical", c.critical],
    ["On watch", c.watch],
    ["Open escalations", c.open_escalations],
    ["SBARs submitted", `${c.submitted}/${c.total}`],
  ];
  const onKey = (e: KeyboardEvent, admissionId: number) => {
    if (e.key === "Enter" && e.target === e.currentTarget) onOpen(admissionId);
  };
  return (
    <>
      <div className="grid stats ai-counts" style={{ marginBottom: 14 }}>
        {tiles.map(([label, value]) => (
          <div className="card" key={label}>
            <h3>{label}</h3>
            <div className="stat">{value}</div>
          </div>
        ))}
      </div>
      {narrative.sections.map((s) => (
        <div className="card" key={s.title} style={{ marginBottom: 14 }}>
          <h3>{s.title}</h3>
          <p style={{ margin: 0 }}>
            {s.text}
            <Cites numbers={s.sources} sources={sources} />
          </p>
        </div>
      ))}
      {facts.rows.length > 0 && (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Bed</th>
                <th>Patient</th>
                <th>Risk</th>
                <th>Key concern</th>
                <th>Next action on record</th>
                <th>SBAR</th>
              </tr>
            </thead>
            <tbody>
              {facts.rows.map((r) => {
                const concern = narrative.concerns.find((x) => x.admission_id === r.admission_id);
                return (
                  <tr
                    key={r.admission_id}
                    className="clickable"
                    tabIndex={0}
                    aria-label={`Open summary for ${r.name}`}
                    onClick={() => onOpen(r.admission_id)}
                    onKeyDown={(e) => onKey(e, r.admission_id)}
                  >
                    <td style={{ whiteSpace: "nowrap" }}>{r.bed}</td>
                    <td>
                      <strong>{r.name}</strong>
                    </td>
                    <td>
                      <RiskBadge risk={r.risk} />
                    </td>
                    <td>
                      {concern?.text || "—"}
                      {concern && <Cites numbers={concern.sources} sources={sources} />}
                    </td>
                    <td>{r.next_action}</td>
                    <td>
                      <span className={`badge ${r.status}`}>{r.status.replace("_", " ")}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {narrative.not_recorded.length > 0 && (
        <div className="card" style={{ marginTop: 14 }}>
          <NotRecorded items={narrative.not_recorded} />
        </div>
      )}
    </>
  );
}

function NotRecorded({ items }: { items: string[] }) {
  return (
    <>
      <h3>Not recorded</h3>
      <p className="muted" style={{ margin: 0, whiteSpace: "pre-line" }}>
        {items.join("\n") || "No gaps found in the records used."}
      </p>
    </>
  );
}

function asText(r: Report): string {
  const cite = (s: Statement) => s.text + s.sources.map((n) => ` [${n}]`).join("");
  const lines = [
    `${r.scope === "ward" ? "Ward" : "Patient"} summary: ${r.title}`,
    `${r.ward_name}, ${r.shift_type} shift ${r.shift_date}`,
    NOTICE,
    `Generated ${stamp(r.generated_at)} IST by ${r.generated_by}, from data recorded up to ${stamp(r.data_as_of)}.`,
    r.provider === "gemini" ? "Source: AI" : "Source: Basic (AI offline)",
  ];
  if (r.question && r.narrative.answer) lines.push("", `Question: ${r.question}`, `Answer: ${cite(r.narrative.answer)}`);
  if (r.scope === "patient") {
    const f = r.facts as PatientFacts;
    lines.push(
      "",
      `Diagnosis: ${f.diagnosis}`,
      `Risk: ${f.risk || "not recorded"}. SBAR: ${f.status.replace("_", " ")}. ${f.allergies.text}`,
      f.vitals.map((v) => `${v.label} ${v.value}`).join(", ") + (f.vitals_source ? ` (${f.vitals_source})` : ""),
    );
  } else {
    const c = (r.facts as WardFacts).counts;
    lines.push(
      "",
      `Patients ${c.patients}, critical ${c.critical}, on watch ${c.watch}, open escalations ${c.open_escalations}, SBARs submitted ${c.submitted}/${c.total}`,
    );
  }
  for (const s of r.narrative.sections) lines.push("", s.title, cite(s));
  if (r.scope === "ward") {
    lines.push("");
    for (const row of (r.facts as WardFacts).rows) {
      const concern = r.narrative.concerns.find((x) => x.admission_id === row.admission_id);
      lines.push(
        `${row.bed} ${row.name} (${row.risk || "risk not recorded"}, SBAR ${row.status.replace("_", " ")}): ${concern ? cite(concern) : "—"} Next: ${row.next_action}`,
      );
    }
  }
  if (r.narrative.not_recorded.length) lines.push("", "Not recorded", ...r.narrative.not_recorded);
  lines.push("", "Sources", ...r.sources.map((s) => `[${s.n}] ${s.label}`));
  return lines.join("\n");
}

function Actions({
  report,
  busy,
  onRegenerate,
  onFlagged,
}: {
  report: Report;
  busy: boolean;
  onRegenerate: () => void;
  onFlagged: (r: Report) => void;
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [sending, setSending] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(asText(report));
      notify("Summary copied", NOTICE);
    } catch {
      notifyError("Could not copy", "Your browser blocked access to the clipboard.");
    }
  }

  async function flag() {
    setSending(true);
    try {
      onFlagged(await api.post<Report>(`/assistant/reports/${report.id}/flag`, { note: note.trim() }));
      setOpen(false);
      setNote("");
      notify("Mistake reported", "Your note was saved with this summary.");
    } catch (e) {
      notifyError("Could not report the mistake", errorText(e));
    } finally {
      setSending(false);
    }
  }

  return (
    <div style={{ marginTop: 14 }}>
      <div className="inline">
        <button
          className="btn primary"
          onClick={() =>
            downloadFile(`/assistant/reports/${report.id}/report.pdf`, `ai-summary-${report.id}.pdf`).catch((e) =>
              notifyError("Could not download the PDF", errorText(e)),
            )
          }
        >
          Download PDF
        </button>
        <button className="btn" onClick={() => void copy()}>
          Copy
        </button>
        <button className="btn" disabled={busy} onClick={onRegenerate}>
          {busy ? "Reading records…" : "Regenerate"}
        </button>
        <button className="btn ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
          Report a mistake
        </button>
        {report.flagged && <span className="badge critical">Mistake reported</span>}
        <Link to="/ai">New summary</Link>
      </div>
      {open && (
        <div className="card" style={{ marginTop: 12 }}>
          <div className="field">
            <label htmlFor="ai-flag">What is wrong?</label>
            <textarea id="ai-flag" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <button className="btn primary" disabled={!note.trim() || sending} onClick={() => void flag()}>
            Send report
          </button>
        </div>
      )}
    </div>
  );
}
