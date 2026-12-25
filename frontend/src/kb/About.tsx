import { ABOUT } from "./data";

export default function About() {
  return (
    <section>
      <h1>About this Project</h1>
      <p>{ABOUT.purpose}</p>
      <div className="card">
        <h2>Chapter link</h2>
        <p>{ABOUT.chapter.book}, {ABOUT.chapter.chapter}: {ABOUT.chapter.title}. Source specification: <code>{ABOUT.chapter.prd}</code>.</p>
      </div>
      <div className="grid grid-2" style={{ marginTop: "1rem" }}>
        <div className="card"><h2>In scope</h2><ul>{ABOUT.scope.map((s) => <li key={s}>{s}</li>)}</ul></div>
        <div className="card"><h2>Non-goals and safety boundaries</h2><ul>{ABOUT.nonGoals.map((s) => <li key={s}>{s}</li>)}</ul></div>
      </div>
      <div className="card" style={{ marginTop: "1rem" }}>
        <h2>What is and is not production ready</h2>
        <table>
          <tbody>
            <tr><th>Implemented</th><td>{ABOUT.readiness.implemented}</td></tr>
            <tr><th>Tested</th><td>{ABOUT.readiness.tested}</td></tr>
            <tr><th>Not verified</th><td>{ABOUT.readiness.notVerified}</td></tr>
            <tr><th>Status</th><td><strong>{ABOUT.readiness.statement}</strong></td></tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}
