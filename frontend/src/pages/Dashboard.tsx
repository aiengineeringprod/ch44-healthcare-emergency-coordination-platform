import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import Counter from "../components/Counter";
import FlowDiagram from "../components/FlowDiagram";
import Problem from "../components/Problem";

interface Board {
  bed_status_counts: Record<string, number>;
  encounter_flow_counts: Record<string, number>;
  events_total: number;
}
interface Situation {
  summary: string;
  confidence: number;
  uncertainty: string[];
  stale_sources: string[];
  conflicts: string[];
  beds_conflicting: string[];
}
interface Forecast {
  projected_demand_beds: number;
  available_beds: number;
  beds_short: number;
  pressure_index: number;
  arrival_rate_per_hour: number;
  uncertainty: string[];
}

export default function Dashboard() {
  const [board, setBoard] = useState<Board | null>(null);
  const [situation, setSituation] = useState<Situation | null>(null);
  const [forecast, setForecast] = useState<Forecast | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let alive = true;
    Promise.all([
      api<Board>("/v1/operations/board"),
      api<Situation>("/v1/operations/situation"),
      api<Forecast>("/v1/capacity/forecasts?scenario=surge", { method: "POST" }),
    ])
      .then(([b, s, f]) => {
        if (!alive) return;
        setBoard(b);
        setSituation(s);
        setForecast(f);
      })
      .catch((e) => alive && setError(e));
    return () => {
      alive = false;
    };
  }, []);

  const chartData = Object.entries(board?.bed_status_counts ?? {}).map(([name, value]) => ({ name, value }));
  const waiting = board?.encounter_flow_counts?.WAITING_BED ?? 0;

  return (
    <section aria-labelledby="dash-title">
      <h1 id="dash-title">Operational dashboard</h1>
      <p className="muted">Live synthetic board. Figures are operational counts, not clinical measures.</p>
      <Problem error={error} />
      <FlowDiagram />
      <div className="grid grid-4" style={{ marginTop: "1rem" }}>
        <div className="card kpi"><div className="value"><Counter value={board?.bed_status_counts?.AVAILABLE ?? 0} /></div><div className="label">Beds available</div></div>
        <div className="card kpi"><div className="value"><Counter value={board?.bed_status_counts?.CLEANING ?? 0} /></div><div className="label">Beds in cleaning</div></div>
        <div className="card kpi"><div className="value"><Counter value={waiting} /></div><div className="label">Encounters waiting for a bed</div></div>
        <div className="card kpi"><div className="value"><Counter value={Math.round((forecast?.pressure_index ?? 0) * 100)} />%</div><div className="label">Forecast demand pressure (2h, surge)</div></div>
      </div>
      <div className="grid grid-2" style={{ marginTop: "1rem" }}>
        <div className="card">
          <h2>Bed status by feed-reconciled count</h2>
          <div style={{ width: "100%", height: 230 }}>
            <ResponsiveContainer>
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="name" />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="value" fill="#0f766e" radius={[6, 6, 0, 0]} isAnimationActive />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card">
          <h2>Situation summary</h2>
          <p data-testid="situation-summary">{situation?.summary ?? "Loading situation..."}</p>
          <div className="muted">Confidence {Math.round((situation?.confidence ?? 0) * 100)}%</div>
          <div className="meter" aria-label="confidence"><span style={{ width: `${Math.round((situation?.confidence ?? 0) * 100)}%` }} /></div>
          {(situation?.uncertainty ?? []).map((u) => (
            <p key={u} className="problem" style={{ background: "#fffbeb", borderColor: "#fde68a", color: "#78350f" }}>{u}</p>
          ))}
          {forecast && (
            <p className="muted">
              Arrivals {forecast.arrival_rate_per_hour}/h · projected demand {forecast.projected_demand_beds} beds vs {forecast.available_beds} usable · short by {forecast.beds_short}
            </p>
          )}
        </div>
      </div>
    </section>
  );
}
