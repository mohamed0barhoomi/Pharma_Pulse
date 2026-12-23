import { BrainCircuit, DatabaseZap, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { fmt, timeLabel } from "../fmt";
import { useApp } from "../state";

/** One place to check that the platform is healthy: live link, watched tables, models, assistant, security. */
export default function Admin() {
  const { lang, t, tx, tick, sync } = useApp();
  const [s, setS] = useState<any>(null);
  const [models, setModels] = useState<any[]>([]);
  const [rafi, setRafi] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api("/sync/status").then(setS).catch(() => undefined);
  useEffect(() => { load(); }, [tick.admin, sync.state]);
  useEffect(() => {
    api("/ml/models").then(setModels).catch(() => undefined);
    api("/rafi9/status").then(setRafi).catch(() => undefined);
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);
  const check = () => { setBusy(true); api("/sync/check", {}).then(load).finally(() => setBusy(false)); };
  const pageName = (p: string) => p;
  return (
    <div className="page" data-page="system">
      <div className="grid">
        <section className="card span-7">
          <header className="card-head"><h3><DatabaseZap size={17} /> {t("adm_sync")}</h3>
            <button className="btn" onClick={check} disabled={busy}><RefreshCw size={14} className={busy ? "spin" : ""} /> {t("adm_check")}</button></header>
          {s && (
            <>
              <div className="facts">
                <div><span>SQL Server</span><b className={`state-${s.state}`}>{t(s.state)}</b></div>
                <div><span>{t("data_version")}</span><b>{s.version}</b></div>
                <div><span>{t("adm_every")}</span><b>{s.interval} s</b></div>
                <div><span>{t("last_check")}</span><b>{timeLabel(s.last_check, lang)}</b></div>
                <div><span>{t("last_change")}</span><b>{s.last_change ? timeLabel(s.last_change, lang) : "—"}</b></div>
                <div><span>{t("adm_method")}</span><b>{s.method}</b></div>
              </div>
              <h4>{t("adm_changes")}</h4>
              {s.changes.length === 0 ? <p className="note">{t("adm_no_changes")}</p> : (
                <div className="tbl"><div className="tbl-scroll"><table><thead><tr><th className="left">{t("adm_when")}</th><th className="left">{t("adm_table")}</th><th className="left">{t("adm_pages")}</th><th className="right">{t("data_version")}</th></tr></thead>
                  <tbody>{s.changes.map((c: any, i: number) => <tr key={i}><td className="left">{timeLabel(c.at, lang)}</td><td className="left">{c.tables.join(", ")}</td><td className="left">{c.pages.map(pageName).join(", ")}</td><td className="right">{c.version}</td></tr>)}</tbody></table></div></div>
              )}
            </>
          )}
        </section>
        <section className="card span-5">
          <header className="card-head"><h3><ShieldCheck size={17} /> {t("adm_security")}</h3></header>
          <ul className="checks"><li>{t("adm_sec_1")}</li><li>{t("adm_sec_2")}</li><li>{t("adm_sec_3")}</li></ul>
          <header className="card-head"><h3><Sparkles size={17} /> {t("adm_rafi")}</h3></header>
          {rafi && <div className="facts two"><div><span>{rafi.model}</span><b className={rafi.configured ? "state-live" : "state-offline"}>{rafi.configured ? t("adm_ready") : t("adm_missing_key")}</b></div></div>}
        </section>
        <section className="card span-7">
          <header className="card-head"><h3>{t("adm_tables")} {s && `(${s.tables.length})`}</h3></header>
          {s && <div className="tbl"><div className="tbl-scroll tall"><table><thead><tr><th className="left">{t("adm_database")}</th><th className="left">{t("adm_table")}</th><th className="right">{t("adm_rows")}</th></tr></thead>
            <tbody>{s.tables.map((x: any) => <tr key={x.database + x.table}><td className="left">{x.database}</td><td className="left">{x.table}</td><td className="right">{fmt(x.rows, "int", lang)}</td></tr>)}</tbody></table></div></div>}
        </section>
        <section className="card span-5">
          <header className="card-head"><h3><BrainCircuit size={17} /> {t("adm_models")}</h3></header>
          <ul className="models">
            {models.filter((m) => m.status === "ready").map((m) => <li key={m.key}><b>{tx(m.title)}</b><span>{m.algorithm} · {m.notebook} · {m.page}</span></li>)}
            <li className="muted"><b>{models.filter((m) => m.status !== "ready").length || 7}</b><span>{t("adm_reserved")}</span></li>
          </ul>
        </section>
      </div>
    </div>
  );
}
