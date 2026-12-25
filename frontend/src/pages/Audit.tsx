import { useEffect, useState } from "react";
import { api } from "../api";
import Problem from "../components/Problem";

interface AuditRow { seq: number; action: string; actor_role: string; resource_type: string; decision: string | null; outcome: string; created_at: string }

export default function Audit() {
  const [rows, setRows] = useState<AuditRow[]>([]);
  const [total, setTotal] = useState(0);
  const [chainValid, setChainValid] = useState<boolean | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<{ items: AuditRow[]; page: { total: number } }>("/v1/audit/events?limit=50")
      .then((r) => { setRows(r.items); setTotal(r.page.total); })
      .catch(setError);
    api<{ chain_valid: boolean }>("/v1/audit/export?format=json")
      .then((r) => setChainValid(r.chain_valid))
      .catch(() => setChainValid(null));
  }, []);

  return (
    <section>
      <h1>Audit</h1>
      <p className="muted">Hash-chained events: actor role, action, decision and outcome. Details are redacted before storage.</p>
      <Problem error={error} />
      <div className="grid grid-2">
        <div className="card kpi">
          <div className="value">{total}</div>
          <div className="label">Audit events for this tenant</div>
          <p>Chain verification: <strong data-testid="chain-valid">{chainValid === null ? "not available for this role" : chainValid ? "valid" : "BROKEN"}</strong></p>
        </div>
        <div className="card">
          <h2>Export</h2>
          <p className="muted">Governance auditors can export the full trail with its verification flag.</p>
          <div className="form-row">
            <a className="btn" href="/api/v1/audit/export?format=csv">Download CSV</a>
            <a className="btn secondary" href="/api/v1/audit/export?format=json">Download JSON</a>
          </div>
        </div>
      </div>
      <div className="card" style={{ marginTop: "1rem" }}>
        <table aria-label="Audit events">
          <thead><tr><th>#</th><th>Action</th><th>Actor role</th><th>Resource</th><th>Decision</th><th>Outcome</th><th>When</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.seq}>
                <td>{r.seq}</td><td>{r.action}</td><td>{r.actor_role}</td><td>{r.resource_type}</td>
                <td>{r.decision ?? "-"}</td><td>{r.outcome}</td><td className="muted">{new Date(r.created_at).toLocaleString()}</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={7} className="muted">No events yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
