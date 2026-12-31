import { ArrowRight, PackageSearch, PhoneCall, Truck, Zap } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, type Filters } from "../api";
import { fetchPage, peekPage } from "../data";
import { dayLabel } from "../fmt";
import { part } from "../part";
import { useApp } from "../state";
import FilterBar from "../ui/Filters";
import Kpi from "../ui/Kpi";
import Ml from "../ui/Ml";
import Visual from "../ui/Visual";

const Molecule = lazy(() => part(() => import("../ui/Molecule")));
const ACT_ICON: Record<string, any> = { customers: PhoneCall, suppliers: Truck, stock: PackageSearch };

export default function BiPage({ page }: { page: string }) {
  const { lang, t, tx, filters: all, setFilters, tick, sync } = useApp();
  const nav = useNavigate();
  const filters = all[page] || {};
  // the figures are kept together with the page they belong to: a page never draws another page's figures
  // a page already fetched (seen before, or fetched ahead while idle) is drawn at once; the server is still asked again below
  const [got, setGot] = useState<{ page: string; spec: any } | null>(() => { const known = peekPage(page, all[page] || {}); return known ? { page, spec: known } : null; });
  const spec = got?.page === page ? got.spec : null;
  const [failed, setFailed] = useState<{ page: string; e: ApiError } | null>(null);
  const error = failed?.page === page ? failed.e : null;
  const [busy, setBusy] = useState(false);
  const key = JSON.stringify(filters);

  useEffect(() => {
    let live = true;
    const show = (s: any) => { setGot((g) => (g && g.page === page && g.spec === s ? g : { page, spec: s })); setFailed(null); };
    const known = peekPage(page, filters);
    if (known) show(known);
    setBusy(!known); // the loading bar only when there is really something to wait for
    fetchPage(page, filters)
      .then((s) => { if (live) show(s); })
      .catch((e) => { if (live) setFailed({ page, e }); })
      .finally(() => { if (live) setBusy(false); });
    return () => { live = false; };
  }, [page, key, tick[page]]); // eslint-disable-line

  // click on a chart = cross-filter the page (or drill into a month / pick a week)
  const onSelect = (v: any, k: string) => {
    if (v.type === "cartesian" && v.x.kind === "month") {
      const [y, m] = k.split("-").map(Number);
      const from = `${k}-01`, to = `${k}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`;
      const same = filters.from === from && filters.to === to;
      const n = { ...filters };
      if (same) { delete n.from; delete n.to; } else { n.from = from; n.to = to; }
      return setFilters(page, n);
    }
    const fk = v.filter_key;
    if (!fk) return;
    const n: Filters = { ...filters };
    if (fk === "week") { if (n.week === k) delete n.week; else n.week = k; return setFilters(page, n); }
    const cur: string[] = n[fk] || [];
    const next = cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k];
    if (next.length) n[fk] = next; else delete n[fk];
    setFilters(page, n);
  };

  if (!spec) {
    return (
      <div className="page">
        {error ? (
          <div className="state-card"><h3>{error.body?.code === "database_offline" || sync.state === "offline" ? t("db_offline") : t("error_load")}</h3>
            <button className="btn" onClick={() => setFilters(page, { ...filters })}>{t("retry")}</button></div>
        ) : (
          <div className="skeleton"><div className="sk sk-head" /><div className="sk-row">{[0, 1, 2, 3, 4, 5].map((i) => <div key={i} className="sk sk-kpi" />)}</div>
            <div className="sk-row">{[0, 1].map((i) => <div key={i} className="sk sk-chart" />)}</div></div>
        )}
      </div>
    );
  }
  const overview = page === "overview";
  return (
    <div className={`page ${busy ? "is-busy" : ""}`} data-page={page} data-version={spec.version}>
      <section className="story">
        <div className="story-mark"><Zap size={18} /></div>
        <div>
          <span className="eyebrow">{t("in_10s")} · {t("data_as_of").toLowerCase()} {dayLabel(spec.as_of, lang, true)}</span>
          <p>{tx(spec.headline)}</p>
        </div>
      </section>

      {overview && (
        <>
          <div className={`kpis kpis-${spec.pulse.length === 5 ? 5 : 4}`}>{spec.pulse.map((k: any, i: number) => <Kpi key={k.id} k={k} i={i} big />)}</div>
          <div className="grid">
            <section className="card span-5 act" style={{ ["--i" as any]: 1 }}>
              <header className="card-head"><h3>{t("act_today")}</h3></header>
              <div className="act-list">
                {spec.act.map((a: any) => {
                  const Icon = ACT_ICON[a.kind];
                  return (
                    <button key={a.kind} className={`act-item tone-${a.tone}`} onClick={() => nav(`/${a.target}`)}>
                      <span className="act-icon"><Icon size={18} /></span><span className="act-text">{tx(a.text)}</span><ArrowRight size={16} />
                    </button>);
                })}
              </div>
              <p className="note">{tx(spec.context)}</p>
            </section>
            <section className="card span-7 mol" style={{ ["--i" as any]: 2 }}>
              <header className="card-head"><div><h3>{t("molecule_title")}</h3><p className="sub">{t("molecule_sub")}</p></div></header>
              <Suspense fallback={<div className="mol-wait">{t("loading")}</div>}>
                <Molecule data={spec.molecule} onPick={(k) => { setFilters("sales", { famille: [k] }); nav("/sales"); }} />
              </Suspense>
            </section>
          </div>
        </>
      )}

      {!overview && <FilterBar spec={spec} filters={filters} onChange={(f) => setFilters(page, f)} />}
      {spec.kpis.length > 0 && <div className={`kpis kpis-${spec.kpis.length > 6 ? 8 : 6}`}>{spec.kpis.map((k: any, i: number) => <Kpi key={k.id} k={k} i={i} />)}</div>}
      <div className="grid">
        {spec.visuals.map((v: any, i: number) => <Visual key={v.id} v={v} page={page} filters={filters} raw={filters} onSelect={onSelect} i={i} />)}
      </div>
      <Ml page={page} />
    </div>
  );
}
