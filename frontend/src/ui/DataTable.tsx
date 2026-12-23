import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { api, type Filters } from "../api";
import { dayLabel, fmt } from "../fmt";
import { useApp } from "../state";

const LEVEL = ["", "low", "med", "high", "crit"];

/** Sortable, searchable table. Long tables are fetched page by page from the server. */
export default function DataTable({ v, page, filters, onPick, selected }: { v: any; page: string; filters: Filters; onPick?: (value: string) => void; selected?: string[] }) {
  const { lang, tx, t, name } = useApp();
  const size = v.page_size || 10;
  const [sort, setSort] = useState<{ key: string; dir: "asc" | "desc" } | null>(null);
  const [offset, setOffset] = useState(0);
  const [search, setSearch] = useState("");
  const [asked, setAsked] = useState(""); // what is sent to the server: the search text once the typing pauses
  useEffect(() => { const id = setTimeout(() => setAsked(search), search ? 180 : 0); return () => clearTimeout(id); }, [search]);
  const [all, setAll] = useState(false);
  const [remote, setRemote] = useState<{ rows: any[]; total: number } | null>(null);
  const paged = !!v.paged;
  const key = JSON.stringify(filters) + v.id;

  useEffect(() => { setOffset(0); }, [key, asked, sort?.key, sort?.dir]);
  useEffect(() => {
    if (!paged) return;
    if (!sort && !asked && offset === 0) { setRemote(null); return; }
    const ac = new AbortController();
    api(`/bi/${page}/table`, { visual: v.id, filters, offset, limit: size, sort: sort?.key, dir: sort?.dir, search: asked }, ac.signal).then(setRemote).catch(() => undefined);
    return () => ac.abort();
  }, [paged, key, offset, sort, asked, v.rows]); // eslint-disable-line

  const local = useMemo(() => {
    let rows: any[] = all && v.more_rows ? [...v.rows, ...v.more_rows] : v.rows;
    if (paged) return rows;
    const val = (r: any, k: string) => (r[k] && typeof r[k] === "object" ? r[k].en : r[k]);
    if (search) {
      const q = search.toLowerCase();
      rows = rows.filter((r) => v.columns.some((c: any) => c.fmt === "text" && String(tx(r[c.key]) ?? "").toLowerCase().includes(q)));
    }
    if (sort) {
      const withVal = rows.filter((r) => val(r, sort.key) != null), none = rows.filter((r) => val(r, sort.key) == null);
      withVal.sort((a, b) => (val(a, sort.key) > val(b, sort.key) ? 1 : val(a, sort.key) < val(b, sort.key) ? -1 : 0) * (sort.dir === "asc" ? 1 : -1));
      rows = [...withVal, ...none];
    }
    return rows;
  }, [v.rows, v.more_rows, all, sort, search, paged, lang]); // eslint-disable-line

  const total = paged ? remote?.total ?? v.total : local.length;
  const rows = paged ? remote?.rows ?? v.rows : local.slice(offset, offset + size);
  const pages = Math.max(1, Math.ceil(total / size));
  const pickKey = v.filter_key ? v.columns.find((c: any) => ["name", "product", "mode"].includes(c.key))?.key : null;
  const cell = (r: any, c: any) => {
    const x = r[c.key];
    if (c.fmt === "priority") return <span className={`prio prio-${LEVEL[r.level] || "low"}`}>{tx(x)}</span>;
    if (c.fmt === "date") return dayLabel(x, lang, true);
    if (c.fmt === "text") return typeof x === "string" ? name(x) : tx(x) || "—";
    return fmt(x, c.fmt, lang);
  };
  const tone = (r: any, c: any) => {
    if (v.tone_col === c.key && typeof r[c.key] === "number") return r[c.key] < 0 ? "neg" : "pos";
    if (v.warn_col === c.key && r[c.key] > v.warn_above) return "warn";
    return "";
  };

  return (
    <div className="tbl">
      {(paged || (v.rows.length + (v.more_rows?.length || 0)) > size) && (
        <div className="tbl-tools">
          <label className="tbl-search"><Search size={14} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("search")} aria-label={t("search")} /></label>
          {v.more_rows?.length > 0 && <button className="chip" onClick={() => setAll(!all)}>{all ? t("show_urgent") : `${t("show_all")} (${v.rows.length + v.more_rows.length})`}</button>}
        </div>
      )}
      {!(paged || (v.rows.length + (v.more_rows?.length || 0)) > size) && v.more_rows?.length > 0 && (
        <div className="tbl-tools"><span /><button className="chip" onClick={() => setAll(!all)}>{all ? t("show_urgent") : `${t("show_all")} (${v.rows.length + v.more_rows.length})`}</button></div>
      )}
      <div className="tbl-scroll">
        <table>
          <thead>
            <tr>{v.columns.map((c: any) => (
              <th key={c.key} className={c.align} aria-sort={sort?.key === c.key ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}>
                <button onClick={() => setSort(sort?.key === c.key ? (sort.dir === "desc" ? { key: c.key, dir: "asc" } : null) : { key: c.key, dir: c.fmt === "text" ? "asc" : "desc" })}>
                  {tx(c.name)}{sort?.key === c.key && (sort.dir === "asc" ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}
                </button>
              </th>))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r: any, i: number) => {
              const pk = pickKey ? r[pickKey] : null;
              return (
                <tr key={i} className={(pk && onPick ? "pick " : "") + (pk && selected?.includes(pk) ? "sel" : "")} onClick={pk && onPick ? () => onPick(pk) : undefined}>
                  {v.columns.map((c: any) => <td key={c.key} className={`${c.align} ${tone(r, c)} ${c.fmt === "text" && String(tx(r[c.key]) ?? "").length > 34 ? "wrap" : ""}`}>{cell(r, c)}</td>)}
                </tr>);
            })}
            {!rows.length && <tr><td colSpan={v.columns.length} className="empty-row">{t("no_data")}</td></tr>}
          </tbody>
        </table>
      </div>
      {total > size && (
        <div className="tbl-foot">
          <span>{total.toLocaleString(lang === "fr" ? "fr-FR" : "en-US")} {t("rows")}</span>
          <span className="pager">
            <button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - size))} aria-label="previous"><ChevronLeft size={15} /></button>
            {t("page")} {Math.floor(offset / size) + 1} {t("of")} {pages}
            <button disabled={offset + size >= total} onClick={() => setOffset(offset + size)} aria-label="next"><ChevronRight size={15} /></button>
          </span>
        </div>
      )}
    </div>
  );
}
