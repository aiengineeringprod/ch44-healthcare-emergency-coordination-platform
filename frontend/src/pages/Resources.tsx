import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis, Legend } from "recharts";
import { api } from "../api";
import Problem from "../components/Problem";
import StateBadge from "../components/StateBadge";

interface Availability {
  beds_by_department: Record<string, Record<string, number>>;
  staff: { department_code: string; role: string; on_shift: number; required: number; shortfall: number }[];
  resources: { kind: string; code: string; status: string }[];
  diagnostic_queues: { modality: string; queue_length: number; avg_wait_minutes: number }[];
}

export default function Resources() {
  const [data, setData] = useState<Availability | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api<Availability>("/v1/resources/availability").then(setData).catch(setError);
  }, []);

  const chart = Object.entries(data?.beds_by_department ?? {}).map(([dept, statuses]) => ({ dept, ...statuses }));

  return (
    <section>
      <h1>Resources</h1>
      <p className="muted">Beds, staff on shift against minimums, transport and diagnostic queues.</p>
      <Problem error={error} />
      <div className="grid grid-2">
        <div className="card">
          <h2>Beds by department and status</h2>
          <div style={{ width: "100%", height: 260 }}>
            <ResponsiveContainer>
              <BarChart data={chart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="dept" />
                <YAxis allowDecimals={false} />
                <Legend />
                <Tooltip />
                <Bar dataKey="AVAILABLE" stackId="b" fill="#15803d" />
                <Bar dataKey="OCCUPIED" stackId="b" fill="#1d4ed8" />
                <Bar dataKey="CLEANING" stackId="b" fill="#b45309" />
                <Bar dataKey="BLOCKED" stackId="b" fill="#64748b" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card">
          <h2>Staff on shift</h2>
          <table aria-label="Staff on shift">
            <thead><tr><th>Dept</th><th>Role</th><th>On / required</th><th>Shortfall</th></tr></thead>
            <tbody>
              {(data?.staff ?? []).map((s) => (
                <tr key={`${s.department_code}-${s.role}`}>
                  <td>{s.department_code}</td><td>{s.role}</td>
                  <td>
                    {s.on_shift} / {s.required}
                    <div className="meter" aria-hidden="true"><span style={{ width: `${Math.min(100, (s.on_shift / s.required) * 100)}%` }} /></div>
                  </td>
                  <td>{s.shortfall > 0 ? <StateBadge state="FAILED" /> : <StateBadge state="SUCCEEDED" />}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h2>Transport and diagnostic slots</h2>
          <table aria-label="Resources">
            <thead><tr><th>Kind</th><th>Code</th><th>Status</th></tr></thead>
            <tbody>{(data?.resources ?? []).map((r) => <tr key={r.code}><td>{r.kind}</td><td>{r.code}</td><td>{r.status}</td></tr>)}</tbody>
          </table>
        </div>
        <div className="card">
          <h2>Diagnostic queues</h2>
          <table aria-label="Diagnostic queues">
            <thead><tr><th>Modality</th><th>Queued</th><th>Avg wait (min)</th></tr></thead>
            <tbody>
              {(data?.diagnostic_queues ?? []).map((q) => (
                <tr key={q.modality}><td>{q.modality}</td><td>{q.queue_length}</td><td>{q.avg_wait_minutes}{q.avg_wait_minutes >= 45 ? <span className="tag" style={{ marginLeft: 6 }}>delay</span> : null}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
