import toolVersions from "../generated/toolVersions.json";

interface Tool { name: string; version: string; layer: string; role: string; why: string; source: string }

export default function Tools() {
  const tools = toolVersions.tools as Tool[];
  const layers = Array.from(new Set(tools.map((t) => t.layer)));
  return (
    <section>
      <h1>Tools & Frameworks</h1>
      <p className="muted">Every technology used. Versions are read from the lock files ({toolVersions.generatedFrom.join(", ")}).</p>
      {layers.map((layer) => (
        <div key={layer} className="card" style={{ marginBottom: "1rem" }}>
          <h2>{layer}</h2>
          <table aria-label={`${layer} tools`}>
            <thead><tr><th>Name</th><th>Version</th><th>Role</th><th>Why it is here</th></tr></thead>
            <tbody>
              {tools.filter((t) => t.layer === layer).map((t) => (
                <tr key={t.name}><td><strong>{t.name}</strong></td><td><code>{t.version}</code></td><td>{t.role}</td><td>{t.why}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}
