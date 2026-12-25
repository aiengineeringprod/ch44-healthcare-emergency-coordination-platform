import { FormEvent, useEffect, useState } from "react";
import { api, newKey } from "../api";
import Problem from "../components/Problem";
import StateBadge from "../components/StateBadge";

interface Draft { id: string; encounter_ref: string; destination_facility_code: string; status: string; completeness: number }

export default function Transfers() {
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [ref, setRef] = useState("PT-SYN-0004");
  const [facility, setFacility] = useState("RC-02");
  const [capability, setCapability] = useState(true);
  const [transport, setTransport] = useState(false);
  const [packet, setPacket] = useState(true);
  const [result, setResult] = useState<{ completeness: number; checklist: { missing: string[] } } | null>(null);

  const load = () => api<{ items: Draft[] }>("/v1/transfers/drafts").then((r) => setDrafts(r.items)).catch(setError);
  useEffect(() => {
    load();
  }, []);

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const body = { encounter_ref: ref, destination_facility_code: facility, receiving_capability_confirmed: capability, transport_booked: transport, records_packet_ready: packet };
      const res = await api<{ completeness: number; checklist: { missing: string[] } }>("/v1/transfers/drafts", {
        method: "POST", body: JSON.stringify(body), idempotencyKey: newKey("draft"),
      });
      setResult(res);
      await load();
    } catch (err) {
      setError(err);
    }
  };

  const pct = Math.round((result?.completeness ?? 0) * 100);
  return (
    <section>
      <h1>Transfers</h1>
      <p className="muted">Draft the operational checklist. Submission happens only after approval by a clinician approver. The approver's decision is not made here.</p>
      <Problem error={error} />
      <form className="card form-row" onSubmit={create} aria-label="Create transfer draft">
        <label>Encounter ref<input value={ref} onChange={(e) => setRef(e.target.value)} pattern="PT-SYN-\d{4,}" required /></label>
        <label>Destination code<input value={facility} onChange={(e) => setFacility(e.target.value)} required minLength={2} /></label>
        <label className="checkbox"><input type="checkbox" checked={capability} onChange={(e) => setCapability(e.target.checked)} /> Receiving capability confirmed</label>
        <label className="checkbox"><input type="checkbox" checked={transport} onChange={(e) => setTransport(e.target.checked)} /> Transport booked</label>
        <label className="checkbox"><input type="checkbox" checked={packet} onChange={(e) => setPacket(e.target.checked)} /> Minimum-necessary packet ready</label>
        <button type="submit">Create draft</button>
      </form>
      {result && (
        <div className="card" style={{ marginTop: "1rem" }}>
          <h2>Checklist completeness {pct}%</h2>
          <div className="meter"><span style={{ width: `${pct}%` }} /></div>
          <p className="muted">Missing: {result.checklist.missing.join("; ") || "none"}</p>
        </div>
      )}
      <div className="card" style={{ marginTop: "1rem" }}>
        <h2>Drafts</h2>
        <table aria-label="Transfer drafts">
          <thead><tr><th>Encounter</th><th>Destination</th><th>Completeness</th><th>Status</th></tr></thead>
          <tbody>
            {drafts.map((d) => (
              <tr key={d.id}><td>{d.encounter_ref}</td><td>{d.destination_facility_code}</td><td>{Math.round(d.completeness * 100)}%</td>
                <td><StateBadge state={d.status === "READY_FOR_APPROVAL" ? "PROPOSED" : "PENDING"} /> <span className="muted">{d.status.replace(/_/g, " ").toLowerCase()}</span></td></tr>
            ))}
            {drafts.length === 0 && <tr><td colSpan={4} className="muted">No drafts yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
