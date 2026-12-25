import { useEffect, useState } from "react";
import { Link, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { CHECK_ITEM, DOMAIN_NAV, KB_SECTION } from "./nav";
import { ROLES, Role, currentRole, loginAs } from "./api";
import Dashboard from "./pages/Dashboard";
import Coordination from "./pages/Coordination";
import RunDetail from "./pages/RunDetail";
import Approvals from "./pages/Approvals";
import Resources from "./pages/Resources";
import Transfers from "./pages/Transfers";
import Audit from "./pages/Audit";
import Ingestion from "./pages/Ingestion";
import Access from "./pages/Access";
import Glossary from "./kb/Glossary";
import About from "./kb/About";
import Tools from "./kb/Tools";
import Explain from "./kb/Explain";
import ApiRef from "./kb/ApiRef";
import Check from "./kb/Check";

export default function App() {
  const [role, setRole] = useState<Role>(currentRole());
  const [ready, setReady] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const location = useLocation();

  useEffect(() => {
    loginAs(role)
      .then(() => setLoginError(null))
      .catch(() => setLoginError("The API is not reachable. Check that the stack is running."))
      .finally(() => setReady(true));
    // Only on role change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [role]);

  const onRole = (next: Role) => {
    setReady(false);
    setRole(next);
  };

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">Skip to content</a>
      <aside className="sidebar" aria-label="Main navigation">
        <Link to="/" className="brand">
          <span className="brand-mark" aria-hidden="true">+</span>
          <span>
            <strong>Emergency Coordination</strong>
            <small>synthetic data · coordination only</small>
          </span>
        </Link>
        <nav>
          <div className="nav-title">{DOMAIN_NAV.title}</div>
          <ul className="nav-list">
            {DOMAIN_NAV.items.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} end={item.to === "/"} className="nav-link">{item.label}</NavLink>
              </li>
            ))}
          </ul>
          <div className="nav-title">{KB_SECTION.title}</div>
          <ul className="nav-list" data-testid="kb-menu">
            {KB_SECTION.items.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} className="nav-link">{item.label}</NavLink>
              </li>
            ))}
          </ul>
          <ul className="nav-list nav-last">
            <li>
              <NavLink to={CHECK_ITEM.to} className="nav-link" data-testid="check-last">{CHECK_ITEM.label}</NavLink>
            </li>
          </ul>
        </nav>
        <div className="sidebar-foot">
          <label>
            Demo role
            <select value={role} onChange={(e) => onRole(e.target.value as Role)} aria-label="Demo role">
              {ROLES.map((r) => (
                <option key={r} value={r}>{r.replace(/_/g, " ")}</option>
              ))}
            </select>
          </label>
          <p className="fine">Demo tokens come from a labelled dev issuer. Not for production.</p>
        </div>
      </aside>
      <main id="main" className="content" tabIndex={-1}>
        <div className="disclaimer" role="note">
          Operational coordination only. This platform does not diagnose, triage or recommend treatment.
          All patients, staff and facilities are synthetic.
        </div>
        {loginError && <div className="problem" role="alert">{loginError}</div>}
        {ready && (
          <Routes location={location} key={location.pathname}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/coordination" element={<Coordination />} />
            <Route path="/coordination/runs/:runId" element={<RunDetail />} />
            <Route path="/approvals" element={<Approvals />} />
            <Route path="/resources" element={<Resources />} />
            <Route path="/transfers" element={<Transfers />} />
            <Route path="/audit" element={<Audit />} />
            <Route path="/ingestion" element={<Ingestion />} />
            <Route path="/access" element={<Access />} />
            <Route path="/kb/glossary" element={<Glossary />} />
            <Route path="/kb/about" element={<About />} />
            <Route path="/kb/tools" element={<Tools />} />
            <Route path="/kb/explain" element={<Explain />} />
            <Route path="/kb/api" element={<ApiRef />} />
            <Route path="/kb/check" element={<Check />} />
          </Routes>
        )}
        {!ready && !loginError && <p className="loading" role="status">Signing in as {role.replace(/_/g, " ")}...</p>}
      </main>
    </div>
  );
}
