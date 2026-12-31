import { Activity, ChevronRight, CreditCard, DatabaseZap, LogOut, Moon, Package, Settings2, Sparkles, Sun, Tag, TrendingUp, Truck, Users, Wallet } from "lucide-react";
import RafikMark from "./RafikMark";
import type { ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../api";
import { prefetchPage } from "../data";
import { timeLabel } from "../fmt";
import { useApp } from "../state";
import { toggleTheme, useTheme } from "../theme";

const ICONS: Record<string, any> = { activity: Activity, "trending-up": TrendingUp, "credit-card": CreditCard, truck: Truck, tag: Tag, wallet: Wallet, users: Users, package: Package };

export function Logo({ size = 34 }: { size?: number }) {
  return <img src="/logo.svg" width={size} height={size} alt="" />;
}

function SyncPill() {
  const { sync, t, lang } = useApp();
  const state = !sync.connected ? "reconnecting" : sync.state === "live" ? "live" : sync.state === "offline" ? "offline" : "starting";
  return (
    <span className={`sync sync-${state} pop-wrap`} tabIndex={0} data-sync={state} data-version={sync.version}>
      <i className="dot" /><DatabaseZap size={14} /><b>{t(state)}</b><span className="sync-sql">{t("data_source")}</span>
      <span className="pop pop-left" role="tooltip">
        <b>{t(state)}</b>{state === "live" ? t("sync_tip_live") : sync.error ? t("db_offline") : ""}
        <i>{t("last_check")} : {timeLabel(sync.lastCheck, lang)}</i>
        <i>{t("last_change")} : {sync.lastChange ? timeLabel(sync.lastChange, lang) : t("none_yet")}</i>
        <i>{t("data_version")} : {sync.version}</i>
      </span>
    </span>
  );
}

/** Heartbeat of the link with SQL Server (real state, real data version). */
function PulseCard() {
  const { sync, t, lang } = useApp();
  const cls = !sync.connected || sync.state === "starting" ? "wait" : sync.state === "live" ? "ok" : "ko";
  return (
    <div className="pulse-card">
      <header><span><Activity size={14} /> {t("data_source")}</span><b className={cls}>{t(!sync.connected ? "reconnecting" : sync.state === "live" ? "live" : sync.state === "offline" ? "offline" : "starting")}</b></header>
      <svg className={`ecg ${cls}`} viewBox="0 0 200 22" preserveAspectRatio="none" aria-hidden="true"><path className="trace" d="M0,12 H52 l5,-3 5,3 h10 l4,7 6,-18 6,16 4,-5 h16 l6,-4 6,4 H200" /><path d="M0,12 H52 l5,-3 5,3 h10 l4,7 6,-18 6,16 4,-5 h16 l6,-4 6,4 H200" pathLength={200} /></svg>
      <small>{t("data_version")} {sync.version} · {t("last_check").toLowerCase()} {timeLabel(sync.lastCheck, lang)}</small>
    </div>
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const { meta, lang, setLang, t, tx, toasts, setRafiOpen, rafiOpen, filters } = useApp();
  const theme = useTheme();
  const loc = useLocation();
  const id = loc.pathname === "/" ? "overview" : loc.pathname.slice(1);
  const current = meta?.pages?.find((p: any) => p.id === id);
  const out = () => api("/auth/logout", {}).finally(() => window.dispatchEvent(new Event("pp:signed-out")));
  return (
    <div className="shell">
      <nav className="side" aria-label="main">
        <div className="brand"><Logo /><div><b>PharmaPulse</b><small>{t("brand_tag")}</small></div></div>
        <span className="side-label">{t("nav_business")}</span>
        {meta?.pages?.map((p: any) => {
          const Icon = ICONS[p.icon] || Activity;
          return <NavLink key={p.id} to={p.id === "overview" ? "/" : `/${p.id}`} className={({ isActive }) => (isActive ? "on" : "")} title={tx(p.about)}
            onPointerEnter={() => prefetchPage(p.id, filters[p.id])} onFocus={() => prefetchPage(p.id, filters[p.id])}><Icon size={18} /><span>{tx(p.title)}</span></NavLink>;
        })}
        <span className="side-label">{t("nav_system")}</span>
        <NavLink to="/system" className={({ isActive }) => (isActive ? "on" : "")}><Settings2 size={18} /><span>{t("admin")}</span></NavLink>
        <div className="side-foot">
          <PulseCard />
          <div className="side-row">
            <div className="lang" role="group" aria-label={t("language")}>
              <button className={lang === "en" ? "on" : ""} onClick={() => setLang("en")}>EN</button>
              <button className={lang === "fr" ? "on" : ""} onClick={() => setLang("fr")}>FR</button>
            </div>
            <button className="side-out" onClick={out} title={t("sign_out")}><LogOut size={16} /><span>{t("sign_out")}</span></button>
          </div>
        </div>
      </nav>
      <div className="main">
        <header className="top">
          <div className="top-title" key={id}>
            <span className="crumb-line">PharmaPulse <ChevronRight size={12} /> <b>{current ? t("nav_business") : t("nav_system")}</b></span>
            <h1>{current ? tx(current.title) : t("admin")}</h1>{current && <p>{tx(current.about)}</p>}
          </div>
          <div className="top-right">
            <SyncPill />
            <button className="round-btn" onClick={(e) => toggleTheme(e)} data-theme-toggle aria-label={t(theme === "dark" ? "theme_light" : "theme_dark")} title={t(theme === "dark" ? "theme_light" : "theme_dark")}>
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <button className="btn rafi-open" onClick={() => setRafiOpen(!rafiOpen)}><RafikMark size={24} /> Rafik</button>
          </div>
        </header>
        {children}
      </div>
      <div className="toasts" aria-live="polite">{toasts.map((x) => <div key={x.id} className="toast"><DatabaseZap size={16} /><div><b>{x.title}</b><span>{x.text}</span></div></div>)}</div>
    </div>
  );
}
