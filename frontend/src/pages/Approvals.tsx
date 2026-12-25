import { useEffect, useState } from "react";
import { api } from "../api";
import Problem from "../components/Problem";
import StateBadge from "../components/StateBadge";

interface ApprovalRow { id: string; action_id: string; action_type: string; target: string; status: string; required_role: string; expires_at: string }

export default function Approvals() {
  const [rows, setRows] = useState<ApprovalRow[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [filter, setFilter] = useState("PENDING");

  useEffect(() => {
    const q = filter ? `&status=${filter}` : "";
    api<{ items: ApprovalRow[] }>(`/v1/approvals?limit=50${q}`).then((r) => setRows(r.items)).catch(setError);
  }, [filter]);

  return (
    <section>
      <h1>Approvals</h1>
      <p className="muted">Role-based decisions. Your demo role must match the required role. Requesters cannot approve their own actions.</p>
      <Problem error={error} />
      <div className="tabs" role="tablist" aria-label="Approval filter">
        {["PENDING", "APPROVED", "REJECTED", "CONSUMED", "EXPIRED", ""].map((s) => (
          <button key={s || "ALL"} role="tab" aria-selected={filter === s} className={`tab ${filter === s ? "active" : ""}`} onClick={() => setFilter(s)}>
            {s || "All"}
          </button>
        ))}
      </div>
      <div className="card">
        <table aria-label="Approvals table">
          <thead><tr><th>Action</th><th>Target</th><th>Required role</th><th>State</th><th>Expires</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.action_type.replace(/_/g, " ")}</td>
                <td>{r.target}</td>
                <td>{r.required_role.replace(/_/g, " ")}</td>
                <td><StateBadge state={r.status} /></td>
                <td className="muted">{new Date(r.expires_at).toLocaleTimeString()}</td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={5} className="muted">No approvals in this state.</td></tr>}
          </tbody>
        </table>
        <p className="muted">Decide approvals from a run's detail page, where the approval token is shown once.</p>
      </div>
    </section>
  );
}
