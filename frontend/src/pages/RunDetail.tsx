import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api, tokenFor } from "../api";
import Problem from "../components/Problem";
import StateBadge from "../components/StateBadge";
import Stepper from "../components/Stepper";

const ORDER = [
  "situation_awareness", "capacity_forecast", "patient_flow", "resource_matching",
  "transfer_coordination", "propose_actions", "governance_audit",
];

interface Action { id: string; action_type: string; target: string; status: string; params: Record<string, unknown>; outcome: Record<string, unknown> | null }
interface Approval { id: string; action_id: string; status: string; required_role: string; expires_at: string }
interface Run {
  id: string; incident_id: string; status: string; completed_nodes: string[]; outputs: Record<string, any>;
  actions: Action[]; approvals: Approval[];
}

export default function RunDetail() {
  const { runId } = useParams();
  const [run, setRun] = useState<Run | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [token, setToken] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);

  const load = () => api<Run>(`/v1/coordination/runs/${runId}`).then(setRun).catch(setError);

  useEffect(() => {
    load();
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [runId]);

  const control = async (kind: "pause" | "resume" | "cancel") => {
    setBusy(kind);
    try {
      await api(`/v1/coordination/runs/${runId}/${kind}`, { method: "POST", body: JSON.stringify({ reason: `UI ${kind}` }) });
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const decide = async (ap: Approval, decision: "approve" | "reject", role: string) => {
    setBusy(ap.id);
    setError(null);
    try {
      const res = await api<{ approval_token: string | null }>("/v1/approvals", {
        method: "POST", token: await tokenFor(role as never),
        body: JSON.stringify({ approval_id: ap.id, decision, reason: "Reviewed in UI (synthetic data)" }),
      });
      if (res.approval_token) setToken((t) => ({ ...t, [ap.action_id]: res.approval_token! }));
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  const execute = async (action: Action) => {
    setBusy(action.id);
    setError(null);
    try {
      // The requester (ed_coordinator in this demo) executes an action it requested.
      await api(`/v1/actions/${action.id}/execute`, {
        method: "POST", token: await tokenFor("ed_coordinator"),
        idempotencyKey: `ui-exec-${action.id}-${Date.now()}`, body: JSON.stringify({ approval_token: token[action.id] }),
      });
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };

  if (!run) return <p className="loading" role="status">Loading run...</p>;
  const sit = run.outputs.situation_awareness;
  const fc = run.outputs.capacity_forecast;
  const flow = run.outputs.patient_flow;
  const match = run.outputs.resource_matching;
  const gov = run.outputs.governance_audit;

  return (
    <section>
      <h1>Coordination run</h1>
      <p className="muted">Run <code>{run.id}</code> · incident <code>{run.incident_id}</code> · <StateBadge state={run.status} /></p>
      <Problem error={error} />
      <div className="card">
        <h2>Workflow progress</h2>
        <Stepper order={ORDER} completed={run.completed_nodes} status={run.status} />
        <div className="form-row" style={{ marginTop: "0.6rem" }}>
          <button className="secondary" onClick={() => control("pause")} disabled={!!busy || !["RUNNING", "CREATED"].includes(run.status)}>Pause</button>
          <button className="secondary" onClick={() => control("resume")} disabled={!!busy || !["PAUSED", "TIMED_OUT"].includes(run.status)}>Resume</button>
          <button className="danger" onClick={() => control("cancel")} disabled={!!busy || ["COMPLETED", "CANCELLED", "FAILED"].includes(run.status)}>Cancel run</button>
        </div>
      </div>

      <div className="grid grid-2" style={{ marginTop: "1rem" }}>
        <div className="card" data-testid="agent-situation">
          <h2>Situation awareness</h2>
          {sit ? (<>
            <p>{sit.summary}</p>
            <div className="meter"><span style={{ width: `${Math.round(sit.confidence * 100)}%` }} /></div>
            <p className="muted">Confidence {Math.round(sit.confidence * 100)}% · evidence {sit.evidence.length} · stale {sit.stale_sources.join(", ") || "none"}</p>
            {sit.uncertainty.map((u: string) => <p key={u} className="problem" style={{ background: "#fffbeb", borderColor: "#fde68a", color: "#78350f" }}>{u}</p>)}
          </>) : <p className="muted">Pending.</p>}
        </div>
        <div className="card" data-testid="agent-forecast">
          <h2>Capacity forecast</h2>
          {fc ? (<>
            <p>Projected demand {fc.projected_demand_beds} beds (2h, {fc.scenario}) against {fc.available_beds} usable beds.</p>
            <p>Short by <strong>{fc.beds_short}</strong> beds · pressure index {fc.pressure_index}</p>
            <p className="muted">{fc.uncertainty.join(" ")}</p>
          </>) : <p className="muted">Pending.</p>}
        </div>
        <div className="card">
          <h2>Bottlenecks</h2>
          {flow ? (
            <ul>{flow.findings.map((f: any) => <li key={f.code}><strong>{f.code}</strong> ({f.severity}): {f.description}{f.depends_on?.length ? ` Depends on ${f.depends_on.join(", ")}.` : ""}</li>)}</ul>
          ) : <p className="muted">Pending.</p>}
        </div>
        <div className="card">
          <h2>Governance</h2>
          {gov ? (<>
            <p>Status: <strong>{gov.passed ? "all checks passed" : "review required"}</strong></p>
            <ul>{Object.entries(gov.checks).map(([k, v]) => <li key={k}>{v ? "pass" : "FAIL"} · {k.replace(/_/g, " ")}</li>)}</ul>
          </>) : <p className="muted">Pending.</p>}
          {match && <p className="muted">Infeasible: {match.infeasible.join("; ") || "none"}</p>}
        </div>
      </div>

      <div className="card" style={{ marginTop: "1rem" }} data-testid="approval-gate">
        <h2>Proposed actions and approval gate</h2>
        <p className="muted">Approval is bound to one action, one requester, a parameter hash and an expiry. Each token is single use. Transfers need a clinician approver.</p>
        <table aria-label="Proposed actions">
          <thead><tr><th>Action</th><th>Target</th><th>Depends on</th><th>Needs role</th><th>State</th><th>Decide</th></tr></thead>
          <tbody>
            {run.actions.map((a) => {
              const ap = run.approvals.find((x) => x.action_id === a.id);
              return (
                <tr key={a.id} data-testid="action-row">
                  <td>{a.action_type.replace(/_/g, " ")}</td>
                  <td>{a.target}</td>
                  <td className="muted">{((a.params._depends_on as string[]) ?? []).join(", ") || "-"}</td>
                  <td>{ap?.required_role.replace(/_/g, " ") ?? "-"}</td>
                  <td><StateBadge state={a.status} /></td>
                  <td>
                    {ap && a.status === "PROPOSED" && (<>
                      <button onClick={() => decide(ap, "approve", ap.required_role)} disabled={!!busy}>Approve as {ap.required_role.replace(/_/g, " ")}</button>{" "}
                      <button className="secondary" onClick={() => decide(ap, "reject", ap.required_role)} disabled={!!busy}>Reject</button>
                    </>)}
                    {a.status === "APPROVED" && token[a.id] && (<>
                      <div className="token-box" data-testid="approval-token">{token[a.id]}</div>
                      <button onClick={() => execute(a)} disabled={!!busy}>Execute as requester</button>
                    </>)}
                    {a.status === "APPROVED" && !token[a.id] && <span className="muted">Token was shown to the approver once.</span>}
                  </td>
                </tr>
              );
            })}
            {run.actions.length === 0 && <tr><td colSpan={6} className="muted">No actions proposed.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
