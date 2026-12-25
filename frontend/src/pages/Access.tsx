import { FormEvent, useState } from "react";
import { api } from "../api";
import Problem from "../components/Problem";

export default function Access() {
  const [reason, setReason] = useState("Confirm encounter flow status during surge review");
  const [minutes, setMinutes] = useState(10);
  const [grant, setGrant] = useState<{ grant_id: string; expires_at: string } | null>(null);
  const [ref, setRef] = useState("PT-SYN-0001");
  const [view, setView] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<unknown>(null);

  const request = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      setGrant(await api("/v1/access/break-glass", { method: "POST", body: JSON.stringify({ reason, minutes }) }));
    } catch (err) {
      setError(err);
    }
  };

  const lookup = async () => {
    setError(null);
    try {
      setView(await api(`/v1/encounters/${ref}`));
    } catch (err) {
      setError(err);
    }
  };

  return (
    <section>
      <h1>Break-glass access</h1>
      <p className="muted">Encounter-level views need a recorded reason and a time limit. Every request and view is audited. A grant does not allow approvals or system writes.</p>
      <Problem error={error} />
      <form className="card form-row" onSubmit={request} aria-label="Break-glass request">
        <label style={{ flex: 1 }}>Reason (at least 20 characters)
          <input value={reason} onChange={(e) => setReason(e.target.value)} minLength={20} required style={{ width: "100%" }} />
        </label>
        <label>Minutes<input type="number" min={1} max={30} value={minutes} onChange={(e) => setMinutes(Number(e.target.value))} /></label>
        <button type="submit">Request access</button>
      </form>
      {grant && <p className="card" style={{ marginTop: "0.8rem" }}>Granted until {new Date(grant.expires_at).toLocaleTimeString()} (scope encounters:read).</p>}
      <div className="card form-row" style={{ marginTop: "0.8rem" }}>
        <label>Encounter ref<input value={ref} onChange={(e) => setRef(e.target.value)} /></label>
        <button onClick={lookup}>View minimum-necessary flow</button>
      </div>
      {view && <pre className="code" data-testid="encounter-view">{JSON.stringify(view, null, 2)}</pre>}
    </section>
  );
}
