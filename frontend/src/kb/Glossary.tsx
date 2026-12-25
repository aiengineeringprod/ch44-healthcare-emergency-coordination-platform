import { useMemo, useState } from "react";
import { GLOSSARY } from "./data";

export default function Glossary() {
  const [q, setQ] = useState("");
  const items = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return GLOSSARY.filter((t) => !needle || t.term.toLowerCase().includes(needle) || t.definition.toLowerCase().includes(needle))
      .sort((a, b) => a.term.localeCompare(b.term));
  }, [q]);
  return (
    <section>
      <h1>Term glossary</h1>
      <p className="muted">Domain and agentic terms used in this project, with plain definitions.</p>
      <label style={{ maxWidth: 420 }}>Search terms
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. approval, checkpoint" aria-label="Search glossary" />
      </label>
      <p className="muted" data-testid="glossary-count">{items.length} term(s)</p>
      <dl className="grid" style={{ gridTemplateColumns: "1fr" }}>
        {items.map((t) => (
          <div key={t.term} className="card">
            <dt><strong>{t.term}</strong> <span className="tag">{t.group}</span></dt>
            <dd style={{ margin: "0.3rem 0 0" }}>{t.definition}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
