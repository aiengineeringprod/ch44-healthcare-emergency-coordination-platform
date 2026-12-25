import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, newKey } from "../api";
import Problem from "../components/Problem";
import StateBadge from "../components/StateBadge";

interface RunRow { id: string; status: string; created_at: string; scenario: string | null; incident_id: string }

export default function Coordination() {
  const nav = useNavigate();
  const [runs, setRuns] = useState<RunRow[]>([]);
  const [title, setTitle] = useState("Surge coordination drill");
  const [scenario, setScenario] = useState("surge");
  const [withTransfer, setWithTransfer] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    api<{ items: RunRow[] }>("/v1/coordination/runs?limit=20").then((r) => setRuns(r.items)).catch(setError);

  useEffect(() => {
    load();
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = { incident_title: title, scenario };
      if (withTransfer) {
        body.transfer = {
          encounter_ref: "PT-SYN-0004", destination_facility_code: "RC-02",
          receiving_capability_confirmed: true, transport_booked: true, records_packet_ready: true,
        };
      }
      const created = await api<{ run_id: string }>("/v1/coordination/proposals", { method: "POST", body: JSON.stringify(body) });
      nav(`/coordination/runs/${created.run_id}`);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section>
      <h1>Coordination</h1>
      <p className="muted">Start a run. Agents propose; a human approves each consequential action.</p>
      <Problem error={error} />
      <form className="card form-row" onSubmit={submit} aria-label="Start coordination run">
        <label>Incident title
          <input value={title} onChange={(e) => setTitle(e.target.value)} minLength={3} maxLength={120} required aria-label="Incident title" />
        </label>
        <label>Scenario
          <select value={scenario} onChange={(e) => setScenario(e.target.value)} aria-label="Scenario">
            <option value="surge">Demand surge</option>
            <option value="baseline">Baseline</option>
          </select>
        </label>
        <label className="checkbox"><input type="checkbox" checked={withTransfer} onChange={(e) => setWithTransfer(e.target.checked)} /> Include transfer draft (PT-SYN-0004)</label>
        <button type="submit" disabled={busy} data-testid="start-run">{busy ? "Starting..." : "Start coordination run"}</button>
      </form>
      <div className="card" style={{ marginTop: "1rem" }}>
        <h2>Recent runs</h2>
        <table aria-label="Coordination runs">
          <thead><tr><th>Created</th><th>Scenario</th><th>Status</th><th /></tr></thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.id}>
                <td>{new Date(r.created_at).toLocaleString()}</td>
                <td>{r.scenario ?? "-"}</td>
                <td><StateBadge state={r.status} /></td>
                <td><a href={`/coordination/runs/${r.id}`} onClick={(e) => { e.preventDefault(); nav(`/coordination/runs/${r.id}`); }}>Open</a></td>
              </tr>
            ))}
            {runs.length === 0 && <tr><td colSpan={4} className="muted">No runs yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export { newKey };
