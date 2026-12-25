/** Inline SVG infographic of the coordination flow. Animated dashes show movement; reduced motion stops them. */
export default function FlowDiagram() {
  const nodes = [
    { x: 40, label: "Operational event", sub: "ADT · roster · RIS" },
    { x: 230, label: "Situation", sub: "freshness & conflicts" },
    { x: 420, label: "Forecast & flow", sub: "bottlenecks, pressure" },
    { x: 610, label: "Matching", sub: "hard constraints" },
    { x: 800, label: "Human approval", sub: "role-bound, single use" },
    { x: 990, label: "Sandbox board", sub: "reconciled, audited" },
  ];
  return (
    <svg className="flow-diagram" viewBox="0 0 1040 150" role="img" aria-label="Coordination flow from event to sandbox board">
      <defs>
        <linearGradient id="flowGrad" x1="0" x2="1">
          <stop offset="0%" stopColor="#0f766e" />
          <stop offset="100%" stopColor="#1d4ed8" />
        </linearGradient>
      </defs>
      {nodes.slice(0, -1).map((n, i) => (
        <line key={`l${i}`} x1={n.x + 120} y1={62} x2={nodes[i + 1].x} y2={62} className="flow-link" />
      ))}
      {nodes.map((n, i) => (
        <g key={n.label} className="flow-node" style={{ animationDelay: `${i * 120}ms` }}>
          <rect x={n.x} y={30} width={120} height={64} rx={12} className={i === 4 ? "flow-box flow-box-gate" : "flow-box"} />
          <text x={n.x + 60} y={56} textAnchor="middle" className="flow-title">{n.label}</text>
          <text x={n.x + 60} y={76} textAnchor="middle" className="flow-sub">{n.sub}</text>
        </g>
      ))}
      <text x={520} y={122} textAnchor="middle" className="flow-note">
        Agents propose. Only an authorised human approval can lead to execution. No clinical decisions are made here.
      </text>
    </svg>
  );
}
