import { useEffect, useState } from "react";
import { api } from "../api";

type WardRow = { name: string; completion_pct: number; signed_off: boolean; critical: number };
type AiStats = { generated: number; applied: number; corrected: number; override_rate: number; use_rate: number; assistant: { patient: number; ward: number; pdf: number; flagged: number } };

export default function Reports() {
  const [data, setData] = useState<{ wards: WardRow[]; shift_type: string; shift_date: string } | null>(null);
  const [ai, setAi] = useState<AiStats | null>(null);
  useEffect(() => {
    api.get<{ wards: WardRow[]; shift_type: string; shift_date: string }>("/reports/compliance").then(setData);
    api.get<AiStats>("/reports/ai").then(setAi);
  }, []);
  return (
    <>
      <div className="topbar">
        <div>
          <h2>Compliance</h2>
          <p className="muted">
            {data?.shift_type} · {data?.shift_date}
          </p>
        </div>
        <button className="btn" onClick={() => window.print()}>
          Print / PDF
        </button>
      </div>
      {ai && (
        <div className="grid stats" style={{ marginBottom: 18 }}>
          <div className="card">
            <h3>AI drafts generated</h3>
            <div className="stat">{ai.generated}</div>
          </div>
          <div className="card">
            <h3>Used as generated</h3>
            <div className="stat">{ai.applied}</div>
          </div>
          <div className="card">
            <h3>Corrected before use</h3>
            <div className="stat">{ai.corrected}</div>
          </div>
          <div className="card">
            <h3>Correction rate</h3>
            <div className="stat">{ai.override_rate}%</div>
            <p className="muted">Use rate {ai.use_rate}%</p>
          </div>
          <div className="card">
            <h3>AI Assistant summaries</h3>
            <div className="stat">{ai.assistant.patient + ai.assistant.ward}</div>
            <p className="muted">
              {ai.assistant.patient} patient · {ai.assistant.ward} ward · {ai.assistant.flagged} mistakes reported
            </p>
          </div>
        </div>
      )}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Ward</th>
              <th>Completion</th>
              <th>Critical</th>
              <th>Sign-off</th>
            </tr>
          </thead>
          <tbody>
            {data?.wards.map((w) => (
              <tr key={w.name}>
                <td>{w.name}</td>
                <td>{w.completion_pct}%</td>
                <td>{w.critical}</td>
                <td>{w.signed_off ? "Yes" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
