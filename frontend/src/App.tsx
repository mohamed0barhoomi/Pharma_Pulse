import { Component, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { api } from "./api";
import { part } from "./part";
import { AppProvider } from "./state";
import Aurora from "./ui/Aurora";
import Login from "./ui/Login";
import Shell from "./ui/Shell";

// The heavy parts (charts, Rafik with his voice, the system page) are separate files. They start loading right away,
// side by side, but the first screen no longer waits for them to be read by the browser.
const biPage = part(() => import("./pages/BiPage"));
const rafi = part(() => import("./ui/Rafi"));
const BiPage = lazy(() => biPage);
const Rafi = lazy(() => rafi);
const Admin = lazy(() => part(() => import("./pages/Admin")));
const Waiting = () => (
  <div className="page"><div className="skeleton"><div className="sk sk-head" /><div className="sk-row">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="sk sk-kpi" />)}</div>
    <div className="sk-row">{[0, 1].map((i) => <div key={i} className="sk sk-chart" />)}</div></div></div>
);

const PAGES = ["sales", "payments", "suppliers", "pricing", "cash", "customers", "stock"];

/** Safety net: if one page fails to draw, the rest of the site stays up and the page can be reopened. */
class PageGuard extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (!this.state.failed) return this.props.children;
    const fr = document.documentElement.lang === "fr";
    return (
      <div className="page"><div className="state-card">
        <h3>{fr ? "Cette page n'a pas pu s'afficher." : "This page could not be displayed."}</h3>
        <button className="btn" onClick={() => this.setState({ failed: false })}>{fr ? "Réessayer" : "Try again"}</button>
      </div></div>
    );
  }
}
/** Rafik is a guest on every page: if he cannot be drawn, the dashboard itself must stay up. */
class Quiet extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? null : this.props.children; }
}

function Pages() {
  const loc = useLocation();
  const first = useRef(true);
  // a new page always starts at its top; and from the second page on, arrivals use the short version of the glass animation
  useLayoutEffect(() => {
    if (first.current) { first.current = false; return; }
    document.documentElement.dataset.nav = "1";
    window.scrollTo(0, 0);
  }, [loc.pathname]);
  return (
    <PageGuard key={loc.pathname}>
      <Suspense fallback={<Waiting />}>
        <Routes>
          <Route path="/" element={<BiPage page="overview" />} />
          {PAGES.map((p) => <Route key={p} path={`/${p}`} element={<BiPage page={p} />} />)}
          <Route path="/system" element={<Admin />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </PageGuard>
  );
}

export default function App() {
  const [auth, setAuth] = useState<any>(null);
  const check = () => api("/auth/state").then(setAuth).catch(() => setAuth({ signed_in: false, setup_needed: false, min_length: 8, down: true }));
  useEffect(() => {
    check();
    const out = () => check();
    window.addEventListener("pp:signed-out", out);
    return () => window.removeEventListener("pp:signed-out", out);
  }, []);
  if (!auth) return <><Aurora /><div className="boot"><span className="boot-ring"><img src="/logo.svg" width={56} height={56} alt="" /></span></div></>;
  if (!auth.signed_in) return <><Aurora /><Login setup={auth.setup_needed} minLength={auth.min_length} onDone={check} /></>;
  return (
    <AppProvider>
      <Aurora />
      <Shell>
        <Pages />
      </Shell>
      <Quiet><Suspense fallback={null}><Rafi /></Suspense></Quiet>
    </AppProvider>
  );
}
