export const NODE_LABELS: Record<string, string> = {
  situation_awareness: "Situation",
  capacity_forecast: "Forecast",
  patient_flow: "Bottlenecks",
  resource_matching: "Matching",
  transfer_coordination: "Transfer check",
  propose_actions: "Proposals",
  governance_audit: "Governance",
};

/** Animated step progress for the orchestrator graph. Completed steps fill in; the next step pulses. */
export default function Stepper({ order, completed, status }: { order: string[]; completed: string[]; status: string }) {
  const done = new Set(completed);
  const nextIndex = order.findIndex((n) => !done.has(n));
  const pct = Math.round((completed.length / order.length) * 100);
  return (
    <div className="stepper" role="list" aria-label="Workflow steps" data-testid="stepper">
      <div className="stepper-track" aria-hidden="true">
        <div className="stepper-fill" style={{ width: `${pct}%` }} />
      </div>
      <ol className="stepper-steps">
        {order.map((node, i) => {
          const isDone = done.has(node);
          const isNext = i === nextIndex && status === "RUNNING";
          return (
            <li
              key={node}
              role="listitem"
              className={`step ${isDone ? "step-done" : ""} ${isNext ? "step-active" : ""}`}
              data-node={node}
              data-done={isDone ? "true" : "false"}
            >
              <span className="step-index">{i + 1}</span>
              <span className="step-label">{NODE_LABELS[node] ?? node}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
