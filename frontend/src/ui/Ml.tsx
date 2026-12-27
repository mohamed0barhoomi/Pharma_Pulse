import { AlertTriangle, BrainCircuit, CheckCircle2, ChevronRight, CircleDashed, Database, Equal, Lightbulb, PencilLine, Play, Search, Sparkles, TrendingDown, TrendingUp, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { fetchModels, peekModels } from "../data";
import { dayLabel, fmt } from "../fmt";
import { useApp } from "../state";

function Picker({ model, page, parent, onPick, title }: { model: string; page: string; parent?: string; onPick: (item: any) => void; title: string }) {
  const { lang, t, tx, name, tick } = useApp();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<any>(null);
  useEffect(() => {
    const ac = new AbortController();
    const id = setTimeout(() => api(`/ml/${model}/records`, { search: q, parent: parent || "", limit: 40 }, ac.signal).then(setRes).catch(() => undefined), q ? 220 : 0);
    return () => { clearTimeout(id); ac.abort(); };
  }, [model, parent, q, tick[page]]);
  return (
    <div className="ml-pick">
      <h5>{title}</h5>
      <label className="tbl-search"><Search size={14} /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} /></label>
      <div className="ml-items">
        {res?.items.map((it: any) => (
          <button key={it.id} onClick={() => onPick(it)}>
            <span>{typeof it.label === "string" ? name(it.label) : tx(it.label)}</span>
            <em>
              {it.meta.note && <>{tx(it.meta.note)}{(it.meta.amount != null || it.meta.price != null || it.meta.date) && " · "}</>}
              {it.meta.lines != null && `${it.meta.lines} ${t("ml_lines")}${it.meta.sub || it.meta.amount != null ? " · " : ""}`}
              {it.meta.date && `${dayLabel(it.meta.date, lang, true)} · `}
              {it.meta.sub && <>{name(it.meta.sub)}{it.meta.price != null && " · "}</>}
              {it.meta.price != null ? fmt(it.meta.price, "price", lang) : it.meta.amount != null ? fmt(it.meta.amount, "money", lang) : null}
              {it.meta.paid != null && <i className={it.meta.paid ? "ok" : "no"}>{it.meta.paid ? t("ml_paid") : t("ml_unpaid")}</i>}
            </em>
            <ChevronRight size={15} />
          </button>
        ))}
        {res && !res.items.length && <p className="muted">{t("no_data")}</p>}
        {!res && <p className="muted">{t("loading")}</p>}
      </div>
    </div>
  );
}

function Result({ m, r }: { m: any; r: any }) {
  const { lang, t, tx } = useApp();
  const terms = 30;
  return (
    <div className="ml-result">
      <span className="eyebrow"><CheckCircle2 size={13} /> {t("ml_real")} · {r.algorithm}</span>
      {r.view === "price" ? (
        <>
          <div className="ml-big">{fmt(r.prediction, "price", lang)} <small>{tx(m.unit)} · {t("ml_advised")}</small></div>
          {r.details.decision && <span className={`ml-verdict ${r.details.decision === "Garder" ? "keep" : r.details.decision === "Augmenter" ? "up" : "down"}`}>
            {r.details.decision === "Garder" ? <Equal size={15} /> : r.details.decision === "Augmenter" ? <TrendingUp size={15} /> : <TrendingDown size={15} />}
            {tx(r.details.decision_label)}{r.details.gap_pct != null && <b>{r.details.gap_pct > 0 ? "+" : ""}{fmt(r.details.gap_pct / 100, "pct", lang)}</b>}</span>}
          <div className="ml-feats">
            <div className="feat"><span>{t("ml_model_estimate")}</span><b>{fmt(r.details.model_estimate, "price", lang)}</b></div>
            <div className="feat"><span>{t("ml_current_price")}</span><b>{r.details.current_price == null ? "—" : fmt(r.details.current_price, "price", lang)}</b></div>
            <div className="feat"><span>{t("ml_floor")}</span><b>{fmt(r.details.floor, "price", lang)}</b></div>
            <div className="feat"><span>{t("ml_elasticity")}</span><b>{tx(r.details.elasticity)}</b></div>
          </div>
        </>
      ) : r.view === "segment" ? (
        <>
          <div className="ml-big">{r.prediction}<small>{t("ml_gross_margin")} {fmt(r.details.gross_margin, "price", lang)} · {fmt(r.details.margin_rate, "pct", lang)}</small></div>
          <div className="bars">
            <h6>{t("ml_group_avg")}</h6>
            {r.details.groups.map((g: any) => (
              <div key={g.cluster} className={`bar-row ${g.current ? "here" : "dim"}`}><span>{lang === "fr" ? g.label : g.label_en}</span>
                <div className={`bar ${g.current ? "" : "alt"}`}><i style={{ width: `${Math.max(2, (g.mean_margin / Math.max(...r.details.groups.map((x: any) => x.mean_margin))) * 100)}%` }} /></div><b>{fmt(g.mean_margin, "money2", lang)}</b></div>))}
          </div>
        </>
      ) : r.view === "amount" ? (
        <div className="ml-big">{fmt(r.prediction, "price", lang)} <small>{tx(m.unit)}</small></div>
      ) : r.view === "group" ? (
        <>
          <div className="ml-big group">{lang === "fr" ? r.prediction : r.details.label_en}</div>
          <div className="bars wide">
            <h6>{t("ml_group_amount")}</h6>
            {r.details.groups.map((g: any) => (
              <div key={g.cluster} className={`bar-row ${g.current ? "here" : "dim"}`}><span title={lang === "fr" ? g.label : g.label_en}>{lang === "fr" ? g.label : g.label_en}</span>
                <div className={`bar ${g.current ? "" : "alt"}`}><i style={{ width: `${Math.max(2, (g.mean_amount / Math.max(...r.details.groups.map((x: any) => x.mean_amount))) * 100)}%` }} /></div>
                <b>{fmt(g.mean_amount, "money2", lang)} · {fmt(g.size, "int", lang)}</b></div>))}
          </div>
        </>
      ) : r.view === "late" ? (
        <>
          <div className="ml-big">{tx(r.prediction_label)}<small>{fmt(r.details.late_probability, "pct0", lang)} {t("ml_risk")}</small></div>
          <span className={`ml-verdict ${r.details.late ? "down" : "keep"}`}>{r.details.late ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />}{tx(r.details.level_label)}</span>
          <div className="ml-feats">
            <div className="feat"><span>{t("ml_days_late")}</span><b>{fmt(r.details.days_late, "money2", lang).replace(/([.,]\d)\d$/, "$1")} {t("ml_days")}</b></div>
            <div className="feat"><span>{t("ml_delay_size")}</span><b title={tx(r.details.level_label)}>{tx(r.details.level_label)}</b></div>
          </div>
          <div className="bars wide">
            {r.probabilities.map((p: any) => (
              <div key={p.label} className="bar-row"><span title={lang === "en" ? p.label_en : p.label}>{lang === "en" ? p.label_en : p.label}</span><div className="bar"><i style={{ width: `${Math.max(1, p.p * 100)}%` }} /></div><b>{fmt(p.p, "pct", lang)}</b></div>))}
          </div>
        </>
      ) : r.task === "classification" ? (
        <>
          <div className="ml-big">{r.prediction_label ? tx(r.prediction_label) : r.prediction}<small>{!r.prediction_label && r.details?.class_en && lang === "en" ? `${r.details.class_en} · ` : ""}{fmt(r.confidence, "pct0", lang)} {t("ml_confidence")}</small></div>
          <div className="bars">
            {r.probabilities.slice(0, 5).map((p: any) => (
              <div key={p.label} className="bar-row"><span>{lang === "en" && p.label_en ? p.label_en : p.label}</span><div className="bar"><i style={{ width: `${Math.max(1, p.p * 100)}%` }} /></div><b>{fmt(p.p, "pct", lang)}</b></div>))}
          </div>
        </>
      ) : (
        <>
          <div className="ml-big">{fmt(r.prediction, "money2", lang).replace(/([.,]\d)\d$/, "$1")} <small>{tx(m.unit)}</small></div>
          <div className="gauge" aria-hidden="true">
            <div className="gauge-track"><i className={r.prediction > terms ? "late" : ""} style={{ width: `${Math.min(100, Math.max(2, (r.prediction / 90) * 100))}%` }} /><span className="gauge-mark" style={{ left: `${(terms / 90) * 100}%` }} /></div>
            <div className="gauge-labels"><span>0</span><span style={{ left: `${(terms / 90) * 100}%` }}>{t("ml_terms")}</span><span>90+</span></div>
          </div>
          {r.context?.actual_days != null && <p className="fact"><Database size={13} /> {t("ml_actual")} <b>{fmt(r.context.actual_days, "money2", lang).replace(/([.,]\d)\d$/, "$1")} {tx(m.unit)}</b></p>}
        </>
      )}
      {r.fact && <p className="fact act sql"><Database size={13} /> <span>{tx(r.fact)}</span></p>}
      {r.action && <p className="fact act"><Lightbulb size={13} /> <span>{t("ml_action")} : <b>{tx(r.action)}</b></span></p>}
      <p className="ml-explain">{tx(r.explanation)}</p>
      {r.notes?.map((n: any, i: number) => <p key={i} className="warn"><AlertTriangle size={13} /> {tx(n)}</p>)}
      {r.warnings?.map((w: any) => <p key={w.feature} className="warn"><AlertTriangle size={13} /> {t("ml_warning")} : {w.feature} = “{w.value}”</p>)}
      {r.drivers && (
        <div className="drivers"><h6>{t("ml_drivers")}</h6>
          {r.drivers.map((d: any) => <div key={d.feature} className="bar-row"><span>{tx(d.label)}</span><div className="bar alt"><i style={{ width: `${d.weight * 100}%` }} /></div><b>{fmt(d.weight, "pct0", lang)}</b></div>)}
        </div>
      )}
    </div>
  );
}

function Runner({ m }: { m: any }) {
  const { lang, t, tx, name, tick } = useApp();
  const [supplier, setSupplier] = useState<any>(null);
  // a simulator has no record to choose: the invoice is described by hand, nothing is read from SQL Server
  const sim = m.record === "simulation";
  const [rec, setRec] = useState<any>(sim ? { id: "new", label: "" } : null);
  const [feats, setFeats] = useState<any>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  const twoStep = m.record === "purchase_line" || m.pick?.length === 2;
  const lab = (x: any) => (typeof x === "string" ? name(x) : tx(x));

  // inputs are read from SQL Server, and read again whenever SQL Server changes
  useEffect(() => {
    if (!rec) return;
    const ac = new AbortController();
    api(`/ml/${m.key}/features`, { record: rec.id }, ac.signal).then((f) => { setFeats(f); setError(null); }).catch((e) => { if (!ac.signal.aborted) setError(e.body?.detail || { en: e.message, fr: e.message }); });
    return () => ac.abort();
  }, [rec, m.key, tick[m.page]]);

  const reset = (keepSupplier = false) => { setRec(null); setFeats(null); setValues({}); setResult(null); setError(null); if (!keepSupplier) setSupplier(null); };
  const run = () => {
    setBusy(true); setError(null);
    api(`/ml/${m.key}/predict`, { record: rec.id, values }).then(setResult).catch((e) => setError(e.body?.detail || { en: e.message, fr: e.message })).finally(() => setBusy(false));
  };
  if (!rec) {
    if (twoStep && !supplier) return <Picker model={m.key} page={m.page} onPick={setSupplier} title={m.pick ? tx(m.pick[0]) : t("ml_pick_supplier")} />;
    return (
      <>
        {twoStep && <button className="crumb" onClick={() => setSupplier(null)}><X size={12} /> {lab(supplier.label)}</button>}
        <Picker model={m.key} page={m.page} parent={twoStep ? supplier.id : undefined} onPick={setRec}
          title={m.pick ? tx(m.pick[m.pick.length - 1]) : twoStep ? t("ml_pick_line") : m.record === "supplier_invoice" ? t("ml_pick_invoice") : t("ml_pick_product")} />
      </>
    );
  }
  // "missing": must be typed. "editable": read from SQL Server, can be corrected. "optional": may stay empty.
  const typed = (f: any) => f.source === "missing" || f.editable || f.optional;
  const missing: any[] = feats?.features.filter(typed) || [];
  const fromSql: any[] = feats?.features.filter((f: any) => !typed(f)) || [];
  // a long share such as 0.98076923… is shown shortened; if it is left as it is, the server still uses the exact SQL Server value
  const shown = (f: any) => values[f.name] ?? (f.editable && f.value != null ? String(typeof f.value === "number" ? +f.value.toFixed(4) : f.value) : "");
  const ready = feats && missing.every((f) => f.optional || shown(f) !== "");
  const show = (f: any) => (f.value == null ? "—" : typeof f.value === "number" ? fmt(f.value, Number.isInteger(f.value) ? "int" : "price", lang).replace(/([.,]\d*?)0+$/, "$1").replace(/[.,]$/, "") : String(f.value));
  return (
    <div className="ml-run">
      {!sim && <button className="crumb" onClick={() => reset(twoStep)}><X size={12} /> {twoStep && m.pick ? `${lab(supplier.label)} · ` : ""}{lab(rec.label)} · {t("ml_change").toLowerCase()}</button>}
      {!feats && !error && <p className="muted">{t("loading")}</p>}
      {feats && (
        <div className="ml-cols">
          <div>
            {sim && <p className="hint sim"><PencilLine size={12} /> {t("ml_sim_note")} <button className="chip" onClick={() => { setValues(Object.fromEntries(missing.map((f) => [f.name, values[f.name] || String(f.suggestion?.value ?? "")]))); setResult(null); }}>{t("ml_fill_usual")}</button></p>}
            <h5>{t("ml_inputs")} <small>{!sim && <>{feats.features.filter((f: any) => f.source === "sql").length} × {t("ml_from_sql")}</>}{missing.some((f) => f.source === "missing") && `${sim ? "" : " · "}${missing.filter((f) => f.source === "missing").length} × ${t("ml_to_fill").toLowerCase()}`}</small></h5>
            <div className={sim ? "ml-form" : "ml-stack"}>
            {missing.map((f) => (
              <div key={f.name} className={`ml-need ${f.source === "missing" ? "" : "soft"}`}>
                <label htmlFor={`${m.key}-${f.name}`}>{f.editable ? <Database size={13} /> : <PencilLine size={13} />} {tx(f.label)}</label>
                <div className="ml-need-row">
                  {f.choices ? (
                    <select id={`${m.key}-${f.name}`} value={shown(f)} onChange={(e) => { setValues({ ...values, [f.name]: e.target.value }); setResult(null); }}>
                      <option value="">—</option>
                      {f.choices.map((c: any) => <option key={c.value} value={c.value}>{tx(c.label)}</option>)}
                    </select>
                  ) : <input id={`${m.key}-${f.name}`} type={f.type === "date" ? "date" : f.type === "datetime" ? "datetime-local" : f.type === "text" ? "text" : "number"} step="any"
                    value={shown(f)} placeholder={f.optional ? t("ml_optional") : undefined} onChange={(e) => { setValues({ ...values, [f.name]: e.target.value }); setResult(null); }} />}
                  {f.suggestion && !sim && <button className="chip" onClick={() => { setValues({ ...values, [f.name]: String(f.suggestion.value) }); setResult(null); }}>{t("ml_use_suggestion")} {f.suggestion.value}</button>}
                </div>
                {!sim && <p className="hint">{f.note && tx(f.note)}{f.suggestion && ` (${tx(f.suggestion.from)})`}</p>}
              </div>
            ))}
            </div>
            <div className="ml-feats">
              {(all ? fromSql : fromSql.slice(0, 8)).map((f) => <div key={f.name} className="feat"><span>{tx(f.label)}</span><b title={String(f.value)}>{show(f)}</b></div>)}
            </div>
            {fromSql.filter((f) => f.source === "rule").map((f) => <p key={f.name} className="hint"><AlertTriangle size={12} /> {tx(f.label)} : {tx(f.note)}</p>)}
            {fromSql.length > 8 && <button className="link" onClick={() => setAll(!all)}>{all ? t("ml_fewer") : `${t("ml_all_inputs")} (${fromSql.length})`}</button>}
            <button className="btn primary" disabled={!ready || busy} onClick={run}><Play size={15} /> {busy ? t("ml_running") : t("ml_run")}</button>
          </div>
          <div>
            {result ? <Result m={m} r={result} /> : <div className="ml-wait"><BrainCircuit size={26} /><p>{tx(m.use)}</p></div>}
          </div>
        </div>
      )}
      {error && <p className="warn"><AlertTriangle size={13} /> {tx(error)}</p>}
    </div>
  );
}

function ModelCard({ m }: { m: any }) {
  const { lang, t, tx, openModel, askRafi } = useApp();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (openModel?.key === m.key) { setOpen(true); setTimeout(() => ref.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 150); }
  }, [openModel, m.key]);
  return (
    <section ref={ref} className={`card ml-card span-${open ? 12 : 6} ${open ? "open" : ""}`} data-model={m.key}>
      <header className="card-head">
        <div><span className="eyebrow violet"><BrainCircuit size={13} /> {m.task === "classification" ? "Classification" : m.task === "clustering" ? (lang === "fr" ? "Segmentation" : "Clustering") : lang === "fr" ? "Régression" : "Regression"} · {m.algorithm}</span><h3>{tx(m.title)}</h3></div>
        <span className="card-actions">
          <button className="icon-btn ask" title={t("ask_rafi")} aria-label={t("ask_rafi")}
            onClick={() => askRafi(lang === "fr" ? `Explique-moi le modèle « ${tx(m.title)} » : à quoi sert-il et est-il fiable ?` : `Explain the model "${tx(m.title)}": what is it for and how reliable is it?`)}><Sparkles size={15} /></button>
        </span>
      </header>
      {/* The card speaks to the person who decides: what the model does, and a button to try it.
          Its scores (accuracy, F1, R2...) and its technical limits are not shown here on purpose (owner's request, 23 December 2026).
          They are still sent by the server (m.metrics, m.caution): Rafik uses them to answer "how reliable is it?", and the README lists them. */}
      <p className="ml-sum">{tx(m.summary)}</p>
      {open ? <Runner m={m} /> : null}
      <button className={`btn ${open ? "" : "primary"}`} onClick={() => setOpen(!open)}>{open ? t("ml_close") : <><Play size={15} /> {t(m.record === "simulation" ? "ml_simulate" : "ml_open")}</>}</button>
    </section>
  );
}

/** The models that belong to this page, plus the places kept for models not delivered yet. */
export default function Ml({ page }: { page: string }) {
  const { t } = useApp();
  // the list of a page's models does not depend on the figures: what is known is shown at once, then confirmed with the server
  const [models, setModels] = useState<any[] | null>(() => peekModels(page));
  useEffect(() => {
    let live = true;
    setModels(peekModels(page));
    fetchModels(page).then((list) => { if (live) setModels(list); }).catch(() => { if (live) setModels((m) => m || []); });
    return () => { live = false; };
  }, [page]);
  if (!models?.length) return null;
  return (
    <section className="ml">
      <div className="ml-head"><span className="ml-mark"><BrainCircuit size={18} /></span><div><h2>{t("ml_title")}</h2><p>{t(models.some((m) => m.status === "ready" && m.record !== "simulation") || !models.some((m) => m.status === "ready") ? "ml_sub" : "ml_sub_sim")}</p></div></div>
      <div className="grid">
        {models.map((m) => m.status === "ready" ? <ModelCard key={m.key} m={m} /> : (
          <section key={m.key} className="card ml-reserved span-6">
            <CircleDashed size={22} /><div><h3>{t("ml_reserved")}</h3><p>{t("ml_reserved_text")}</p></div>
          </section>))}
      </div>
    </section>
  );
}
