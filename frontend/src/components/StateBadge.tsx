const LABELS: Record<string, string> = {
  PROPOSED: "Proposed",
  APPROVED: "Approved",
  EXECUTING: "Executing",
  SUCCEEDED: "Succeeded",
  FAILED: "Failed",
  UNKNOWN_OUTCOME: "Unknown outcome",
  REJECTED: "Rejected",
  EXPIRED: "Expired",
  CANCELLED: "Cancelled",
  CONSUMED: "Consumed",
  PENDING: "Pending",
  AWAITING_APPROVAL: "Awaiting approval",
  COMPLETED: "Completed",
  RUNNING: "Running",
  PAUSED: "Paused",
  TIMED_OUT: "Timed out",
  CREATED: "Created",
};

export function stateLabel(state: string): string {
  return LABELS[state] ?? state.replace(/_/g, " ").toLowerCase();
}

export default function StateBadge({ state }: { state: string }) {
  const cls = `badge badge-${state.toLowerCase().replace(/_/g, "-")}`;
  return (
    <span className={cls} data-testid="state-badge" data-state={state} aria-label={`state ${stateLabel(state)}`}>
      <span className="badge-dot" aria-hidden="true" />
      {stateLabel(state)}
    </span>
  );
}
