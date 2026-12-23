import { Info, Lightbulb, Sparkles } from "lucide-react";
import { useEffect, useMemo, useRef } from "react";
import type { Filters } from "../api";
import { fmt } from "../fmt";
import { useApp } from "../state";
import { useTheme } from "../theme";
import { buildOption, defaultHeight, EChart, isEmpty } from "./Chart";
import DataTable from "./DataTable";

export default function Visual({ v, page, filters, raw, onSelect, i = 0 }: { v: any; page: string; filters: Filters; raw?: Filters; onSelect: (v: any, key: string) => void; i?: number }) {
  const { lang, tx, t, name, highlight, askRafi } = useApp();
  const ref = useRef<HTMLElement>(null);
  const lit = highlight?.visual === v.id;
  const selected: string[] | undefined = v.filter_key && v.filter_key !== "week" ? filters[v.filter_key] : undefined;
  const theme = useTheme();
  const option = useMemo(() => (v.type === "table" ? null : buildOption(v, { lang, tx, name, selected, week: raw?.week, theme })), [v, lang, selected, raw?.week, theme]); // eslint-disable-line
  useEffect(() => {
    if (lit) ref.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [lit, highlight?.at]);
  const title = tx(v.title);
  const click = (p: any) => {
    const key = v.type === "cartesian" ? v.x.values[p.dataIndex] : p.data?.key;
    if (key != null && (v.filter_key || v.x?.kind === "month")) onSelect(v, String(key));
  };
  const clickable = v.type !== "table" && (v.filter_key || v.x?.kind === "month");
  const hidden: any[] = v.type === "donut" || v.type === "treemap" ? v.items.filter((i: any) => i.value < 0) : [];
  return (
    <section ref={ref} className={`card visual span-${v.span || 6} ${lit ? "lit" : ""}`} style={{ ["--i" as any]: i }} data-visual={v.id} key={lit ? highlight!.at : 0}>
      <header className="card-head">
        <h3>{title}</h3>
        <span className="card-actions">
          {!v.pbi && <span className="badge">{t("extra_view")}</span>}
          {(v.definition || v.pbi) && (
            <span className="pop-wrap"><button className="icon-btn" aria-label={t("definition")}><Info size={15} /></button>
              <span className="pop pop-left" role="tooltip">
                {v.definition && <><b>{t("definition")}</b>{tx(v.definition)}</>}
                {v.pbi && <i>{t("same_as_pbi")} ({v.pbi})</i>}
                {clickable && <i>{t("click_to_filter")}</i>}
              </span></span>
          )}
          <button className="icon-btn ask" title={t("explain_chart")} aria-label={t("explain_chart")}
            onClick={() => askRafi(lang === "fr" ? `Explique-moi le graphique « ${title} » : que montre-t-il et que faut-il en retenir ?` : `Explain the chart "${title}": what does it show and what should I take from it?`, v.id)}>
            <Sparkles size={15} />
          </button>
        </span>
      </header>
      <div className="card-body">
        {isEmpty(v) ? <div className="empty">{t("no_data")}</div>
          : v.type === "table" ? <DataTable v={v} page={page} filters={filters} selected={selected} onPick={v.filter_key ? (k) => onSelect(v, k) : undefined} />
          : <EChart option={option} height={defaultHeight(v)} onClick={clickable ? click : undefined} />}
      </div>
      {(v.insight || v.note || hidden.length > 0) && (
        <footer className="card-foot">
          {v.insight && <p className="insight"><Lightbulb size={14} />{tx(v.insight)}</p>}
          {v.note && <p className="note">{tx(v.note)}</p>}
          {hidden.length > 0 && <p className="note">{lang === "fr" ? "Non dessiné (valeur négative, comptée dans le total) : " : "Not drawn (negative value, counted in the total): "}{hidden.map((i) => `${name(i.key)} ${fmt(i.value, v.fmt, lang)}`).join(" · ")}</p>}
        </footer>
      )}
    </section>
  );
}
