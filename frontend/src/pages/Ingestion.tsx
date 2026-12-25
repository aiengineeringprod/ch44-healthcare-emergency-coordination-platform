import { FormEvent, useEffect, useState } from "react";
import { api } from "../api";
import Problem from "../components/Problem";
import StateBadge from "../components/StateBadge";

interface IngestRun { id: string; status: string; documents: number; chunks: number; suspicious_chunks: number; started_at: string }
interface Hit { source: string; chunk_index: number; distance: number; suspicious: boolean; untrusted_content: string }

export default function Ingestion() {
  const [runs, setRuns] = useState<IngestRun[]>([]);
  const [q, setQ] = useState("transfer checklist transport booked");
  const [hits, setHits] = useState<Hit[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const load = () => api<{ items: IngestRun[] }>("/v1/ingestion/runs").then((r) => setRuns(r.items)).catch(setError);
  useEffect(() => {
    load();
  }, []);

  const ingest = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("/v1/ingestion/runs", { method: "POST", body: JSON.stringify({ source_set: "synthetic-docs" }) });
      await load();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const search = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      const res = await api<{ results: Hit[] }>(`/v1/knowledge/search?q=${encodeURIComponent(q)}&k=3`);
      setHits(res.results);
    } catch (err) {
      setError(err);
    }
  };

  return (
    <section>
      <h1>Ingestion and knowledge</h1>
      <p className="muted">Load → chunk → embed → pgvector. Retrieved text is untrusted data, shown inside delimiters, and never authorises an action.</p>
      <Problem error={error} />
      <div className="grid grid-2">
        <div className="card">
          <h2>Pipeline runs</h2>
          <button onClick={ingest} disabled={busy}>{busy ? "Ingesting..." : "Run synthetic-docs ingestion"}</button>
          <table aria-label="Ingestion runs" style={{ marginTop: "0.6rem" }}>
            <thead><tr><th>Status</th><th>Docs</th><th>Chunks</th><th>Flagged</th></tr></thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}><td><StateBadge state={r.status === "SUCCEEDED" ? "SUCCEEDED" : "FAILED"} /></td><td>{r.documents}</td><td>{r.chunks}</td><td>{r.suspicious_chunks}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <h2>Semantic search (pgvector)</h2>
          <form onSubmit={search} className="form-row">
            <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search query" style={{ flex: 1 }} />
            <button type="submit">Search</button>
          </form>
          {hits.map((h) => (
            <div key={`${h.source}-${h.chunk_index}`} className="card" style={{ marginTop: "0.6rem", padding: "0.6rem" }}>
              <strong>{h.source}</strong> <span className="muted">distance {h.distance}</span>
              {h.suspicious && <span className="tag" style={{ background: "#fee2e2", color: "#991b1b", marginLeft: 6 }}>flagged: instruction-like text</span>}
              <pre className="code">{h.untrusted_content}</pre>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
