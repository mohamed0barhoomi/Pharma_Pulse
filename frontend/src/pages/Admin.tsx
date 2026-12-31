import { BrainCircuit, DatabaseZap, RefreshCw, ShieldCheck, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { fmt, timeLabel } from "../fmt";
import { useApp } from "../state";

/** Business names of the data sources, shown instead of their technical names (the technical name stays as a tooltip). */
const SOURCES: Record<string, [string, string]> = {
  dw_sale_vente: ["Sales and stock", "Ventes et stock"], dw_payment: ["Payments", "Paiements"], sa_db_pharma: ["Daily operations", "Opérations quotidiennes"],
};
const SETS: Record<string, [string, string]> = {
  dim_payment: ["Payments", "Paiements"], dim_payment_mode: ["Payment methods", "Modes de paiement"], dim_transaction: ["Transactions", "Transactions"],
  fact_payments: ["Payment amounts", "Montants des paiements"], dim_company: ["Customers and suppliers", "Clients et fournisseurs"], dim_date: ["Calendar", "Calendrier"],
  dim_document: ["Sales documents", "Pièces de vente"], dim_product: ["Products", "Produits"], dim_stock: ["Stock movements", "Mouvements de stock"], dim_user: ["Staff", "Personnel"],
  fact_sales_stock: ["Sales lines", "Lignes de vente"], company_list: ["Customers and suppliers", "Clients et fournisseurs"], document: ["Invoices and documents", "Factures et pièces"],
  document_item: ["Invoice lines", "Lignes de facture"], payment: ["Payments", "Paiements"], produit: ["Products", "Produits"], stock: ["Stock movements", "Mouvements de stock"],
  transaction: ["Transactions", "Transactions"], transaction_payment: ["Payments by transaction", "Paiements par transaction"],
};
const plain = (map: Record<string, [string, string]>, name: string, lang: string) => { const w = map[String(name).split(".").pop()!.toLowerCase()]; return w ? w[lang === "fr" ? 1 : 0] : name; };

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
                <div><span>{t("data_source")}</span><b className={`state-${s.state}`}>{t(s.state)}</b></div>
                <div><span>{t("data_version")}</span><b>{s.version}</b></div>
                <div><span>{t("adm_every")}</span><b>{s.interval} s</b></div>
                <div><span>{t("last_check")}</span><b>{timeLabel(s.last_check, lang)}</b></div>
                <div><span>{t("last_change")}</span><b>{s.last_change ? timeLabel(s.last_change, lang) : "—"}</b></div>
                <div><span>{t("adm_method")}</span><b>{t("adm_method_auto")}</b></div>
              </div>
              <h4>{t("adm_changes")}</h4>
              {s.changes.length === 0 ? <p className="note">{t("adm_no_changes")}</p> : (
                <div className="tbl"><div className="tbl-scroll"><table><thead><tr><th className="left">{t("adm_when")}</th><th className="left">{t("adm_table")}</th><th className="left">{t("adm_pages")}</th><th className="right">{t("data_version")}</th></tr></thead>
                  <tbody>{s.changes.map((c: any, i: number) => <tr key={i}><td className="left">{timeLabel(c.at, lang)}</td><td className="left">{[...new Set(c.tables.map((x: string) => plain(SETS, x, lang)))].join(", ")}</td><td className="left">{c.pages.map(pageName).join(", ")}</td><td className="right">{c.version}</td></tr>)}</tbody></table></div></div>
              )}
            </>
          )}
        </section>
        <section className="card span-5">
          <header className="card-head"><h3><ShieldCheck size={17} /> {t("adm_security")}</h3></header>
          <ul className="checks"><li>{t("adm_sec_1")}</li><li>{t("adm_sec_2")}</li><li>{t("adm_sec_3")}</li></ul>
          <header className="card-head"><h3><Sparkles size={17} /> {t("adm_rafi")}</h3></header>
          {rafi && <div className="facts two"><div><span>Rafik</span><b className={rafi.configured ? "state-live" : "state-offline"}>{rafi.configured ? t("adm_ready") : t("adm_missing_key")}</b></div></div>}
        </section>
        <section className="card span-7">
          <header className="card-head"><h3>{t("adm_tables")} {s && `(${s.tables.length})`}</h3></header>
          {s && <div className="tbl"><div className="tbl-scroll tall"><table><thead><tr><th className="left">{t("adm_database")}</th><th className="left">{t("adm_table")}</th><th className="right">{t("adm_rows")}</th></tr></thead>
            <tbody>{s.tables.map((x: any) => <tr key={x.database + x.table}><td className="left" title={x.database}>{plain(SOURCES, x.database, lang)}</td><td className="left" title={x.table}>{plain(SETS, x.table, lang)}</td><td className="right">{fmt(x.rows, "int", lang)}</td></tr>)}</tbody></table></div></div>}
        </section>
        <section className="card span-5">
          <header className="card-head"><h3><BrainCircuit size={17} /> {t("adm_models")}</h3></header>
          <ul className="models">
            {models.filter((m) => m.status === "ready").map((m) => <li key={m.key}><b>{tx(m.title)}</b><span>{tx(m.use)}</span></li>)}
            <li className="muted"><b>{models.filter((m) => m.status !== "ready").length || 7}</b><span>{t("adm_reserved")}</span></li>
          </ul>
        </section>
      </div>
    </div>
  );
}
