import { useEffect, useState } from "react";
import { ROLES } from "../api";

interface Op { method: string; path: string; summary: string; tags: string[]; codes: string[] }

const SCOPE_HINT = "Operations require a bearer token. Mutations need an Idempotency-Key where stated in the description.";

export default function ApiRef() {
  const [ops, setOps] = useState<Op[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState("");

  useEffect(() => {
    fetch("/openapi.json")
      .then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
      .then((spec) => {
        setVersion(spec.info?.version ?? "");
        const list: Op[] = [];
        for (const [path, methods] of Object.entries<Record<string, any>>(spec.paths)) {
          for (const [method, op] of Object.entries<Record<string, any>>(methods)) {
            list.push({ method: method.toUpperCase(), path, summary: op.summary ?? "", tags: op.tags ?? [], codes: Object.keys(op.responses ?? {}) });
          }
        }
        list.sort((a, b) => a.path.localeCompare(b.path) || a.method.localeCompare(b.method));
        setOps(list);
      })
      .catch((e) => setError(String(e)));
  }, []);

  return (
    <section>
      <h1>API Reference</h1>
      <p className="muted">Rendered from the live OpenAPI document (version {version || "..."}). Full interactive docs: <a href="/docs">Swagger UI</a>. Raw spec: <a href="/openapi.json">openapi.json</a>.</p>
      <div className="card"><p>{SCOPE_HINT} Demo roles: {ROLES.join(", ")}.</p>
        <pre className="code">{`TOKEN=$(curl -s -X POST localhost:3044/api/v1/auth/dev-token -H 'content-type: application/json' -d '{"role":"ed_coordinator"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')\ncurl -s localhost:3044/api/v1/operations/board -H "authorization: Bearer $TOKEN"`}</pre>
      </div>
      {error && <div className="problem" role="alert">Could not load the OpenAPI document: {error}</div>}
      <div className="card" style={{ marginTop: "1rem" }}>
        <table aria-label="API operations">
          <thead><tr><th>Method</th><th>Path</th><th>Summary</th><th>Tag</th><th>Responses</th></tr></thead>
          <tbody>
            {ops.map((o) => (
              <tr key={`${o.method} ${o.path}`} data-testid="api-op">
                <td><span className={`method m-${o.method.toLowerCase()}`}>{o.method}</span></td>
                <td><code>{o.path}</code></td>
                <td>{o.summary}</td>
                <td>{o.tags.map((t) => <span key={t} className="tag">{t}</span>)}</td>
                <td className="muted">{o.codes.join(" ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
