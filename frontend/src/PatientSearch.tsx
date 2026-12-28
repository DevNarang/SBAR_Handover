import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "./api";

type Hit = {
  admission_id: number;
  patient_id: number;
  name: string;
  age: number;
  sex: string;
  mrn: string | null;
  ward_id: number;
  ward_name: string;
  bed_number: string;
  risk_level: "stable" | "watch" | "critical" | null;
  handover_id: number | null;
  handover_status: string | null;
  start_blocked: string | null;
};
type SearchOut = { query: string; total: number; results: Hit[] };
type Phase = "idle" | "short" | "loading" | "done" | "error";

const RISK_LABEL = { critical: "Critical", watch: "Watch", stable: "Stable" } as const;
const STATUS_LABEL: Record<string, string> = {
  draft: "Draft",
  submitted: "Submitted",
  under_review: "Under review",
  accepted: "Accepted",
  returned: "Returned",
};

function Highlight({ text, term }: { text: string; term: string }) {
  const i = term ? text.toLowerCase().indexOf(term.toLowerCase()) : -1;
  if (i < 0) return <>{text}</>;
  return (
    <>
      {text.slice(0, i)}
      <mark>{text.slice(i, i + term.length)}</mark>
      {text.slice(i + term.length)}
    </>
  );
}

export default function PatientSearch() {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [data, setData] = useState<SearchOut | null>(null);
  const [sel, setSel] = useState(0);
  const [busy, setBusy] = useState(false);
  const [openError, setOpenError] = useState("");
  const inputRef = useRef<HTMLInputElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const reqId = useRef(0);
  const term = q.trim().replace(/\s+/g, " ");

  useEffect(() => {
    setOpenError("");
    if (term.length < 2) {
      reqId.current++;
      setPhase(term.length ? "short" : "idle");
      setData(null);
      return;
    }
    setPhase("loading");
    const id = ++reqId.current;
    const t = window.setTimeout(async () => {
      try {
        const res = await api.post<SearchOut>("/patients/search", { q: term, limit: 6 });
        if (id !== reqId.current) return;
        setData(res);
        setSel(0);
        setPhase("done");
      } catch {
        if (id === reqId.current) setPhase("error");
      }
    }, 250);
    return () => window.clearTimeout(t);
  }, [term]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const el = e.target as HTMLElement | null;
      const typing = el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
      if (e.key === "/" && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    }
    function onDown(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    window.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDown);
    };
  }, []);

  const close = useCallback(() => {
    setOpen(false);
    setQ("");
    setData(null);
    setPhase("idle");
  }, []);

  /** Enter or a click on a row. Never creates an SBAR: a missing one needs the Start SBAR button. */
  function openRow(h: Hit) {
    if (!h.handover_id) return;
    close();
    navigate(`/handover/${h.handover_id}`);
  }

  async function startSbar(h: Hit) {
    if (busy) return;
    setBusy(true);
    setOpenError("");
    try {
      const m = await api.get<{ shift_type: string; shift_date: string }>("/meta/shift");
      const ho = await api.post<{ id: number }>(
        `/handovers/ensure?admission_id=${h.admission_id}&shift_type=${m.shift_type}&shift_date=${m.shift_date}`,
      );
      close();
      navigate(`/handover/${ho.id}`);
    } catch (e) {
      setOpenError(e instanceof Error ? e.message : "Could not start the SBAR");
    } finally {
      setBusy(false);
    }
  }

  function openAi(h: Hit) {
    close();
    navigate(`/ai?admission=${h.admission_id}`);
  }

  function onEscape(e: React.KeyboardEvent) {
    if (e.key !== "Escape") return;
    if (open && term) close();
    else setOpen(false);
    (document.activeElement as HTMLElement | null)?.blur();
  }

  function onKeyDown(e: React.KeyboardEvent) {
    const n = data?.results.length ?? 0;
    if (e.key === "ArrowDown" && n) {
      e.preventDefault();
      setSel((s) => (s + 1) % n);
      setOpenError("");
    } else if (e.key === "ArrowUp" && n) {
      e.preventDefault();
      setSel((s) => (s - 1 + n) % n);
      setOpenError("");
    } else if (e.key === "Enter" && phase === "done" && data?.results[sel]) {
      e.preventDefault();
      openRow(data.results[sel]);
    }
  }

  const showPanel = open && phase !== "idle";
  const results = data?.results ?? [];
  const activeId = phase === "done" && results[sel] ? `ps-opt-${results[sel].admission_id}` : undefined;

  return (
    <div className="psearch" ref={boxRef} onKeyDown={onEscape}>
      <div className={"psearch-field" + (open ? " focus" : "")}>
        <svg viewBox="0 0 20 20" aria-hidden="true" className="psearch-icon">
          <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="1.8" />
          <path d="M13 13l4.5 4.5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
        <input
          ref={inputRef}
          type="search"
          role="combobox"
          aria-expanded={showPanel}
          aria-controls="ps-listbox"
          aria-activedescendant={activeId}
          aria-label="Search patient, MRN or bed"
          placeholder="Search patient, MRN or bed"
          autoComplete="off"
          value={q}
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
          }}
          onKeyDown={onKeyDown}
        />
        {!open && !q && <kbd className="psearch-key" aria-hidden="true">/</kbd>}
      </div>
      {showPanel && (
        <div className="psearch-panel" id="ps-listbox" role="listbox" aria-label="Patient search results">
          {phase === "short" && <p className="psearch-note">Type at least 2 characters.</p>}
          {phase === "loading" && (
            <div className="psearch-skel" aria-live="polite">
              <span /><span /><span />
              <p className="psearch-note">Searching…</p>
            </div>
          )}
          {phase === "error" && (
            <p className="psearch-note" role="alert">
              Search is unavailable right now. Try again, or use the Patients page.
            </p>
          )}
          {phase === "done" && results.length === 0 && (
            <p className="psearch-note" aria-live="polite">
              No admitted patient matches “{term}” in the wards you can see.
            </p>
          )}
          {phase === "done" && results.length > 0 && (
            <>
              <div className="psearch-head">
                <span>Admitted patients in wards you can see</span>
                <span>{data!.total} found</span>
              </div>
              {results.map((h, i) => (
                <div
                  key={h.admission_id}
                  id={`ps-opt-${h.admission_id}`}
                  role="option"
                  aria-selected={i === sel}
                  className={"psearch-row" + (i === sel ? " active" : "")}
                  onMouseEnter={() => {
                    if (i === sel) return;
                    setSel(i);
                    setOpenError("");
                  }}
                  onClick={() => openRow(h)}
                >
                  <div className="psearch-main">
                    <strong><Highlight text={h.name} term={term} /></strong>
                    <span>
                      {h.age}y · {h.sex}
                      {h.mrn && <> · <Highlight text={h.mrn} term={term} /></>}
                      {" · "}
                      {h.handover_status ? `Handover ${STATUS_LABEL[h.handover_status] ?? h.handover_status}` : "No handover this shift"}
                    </span>
                    <span>
                      {h.ward_name} · Bed <Highlight text={h.bed_number} term={term} />
                    </span>
                  </div>
                  {h.risk_level && <span className={"badge " + h.risk_level}>{RISK_LABEL[h.risk_level]}</span>}
                  {i === sel && (
                    <div className="psearch-actions">
                      {h.handover_id ? (
                        <button type="button" className="btn primary" onClick={(e) => { e.stopPropagation(); openRow(h); }}>
                          Open SBAR
                        </button>
                      ) : (
                        !h.start_blocked && (
                          <button type="button" className="btn primary" disabled={busy} onClick={(e) => { e.stopPropagation(); void startSbar(h); }}>
                            Start SBAR
                          </button>
                        )
                      )}
                      <button type="button" className="btn" onClick={(e) => { e.stopPropagation(); openAi(h); }}>
                        AI summary
                      </button>
                      {!h.handover_id && h.start_blocked && <span className="psearch-why">{h.start_blocked}</span>}
                      {openError && <span className="error" role="alert">{openError}</span>}
                    </div>
                  )}
                </div>
              ))}
              <div className="psearch-foot">
                <span>↑ ↓ move · Enter open SBAR · Tab for buttons · Esc close</span>
                <button
                  type="button"
                  className="psearch-link"
                  onClick={() => {
                    close();
                    navigate("/patients");
                  }}
                >
                  See all in Patients
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
