import { CalendarDays, Check, ChevronDown, Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Filters } from "../api";
import { dayLabel } from "../fmt";
import { useApp } from "../state";

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const shift = (s: string, days: number) => { const [y, m, d] = s.split("-").map(Number); return iso(new Date(y, m - 1, d + days)); };

function Multi({ f, value, onChange }: { f: any; value: string[]; onChange: (v: string[]) => void }) {
  const { tx, t, name } = useApp();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);
  const opts: string[] = f.options.filter((o: string) => !q || name(o).toLowerCase().includes(q.toLowerCase())).slice(0, 150);
  return (
    <div className="flt" ref={box}>
      <button className={`flt-btn ${value.length ? "on" : ""}`} onClick={() => setOpen(!open)} aria-expanded={open}>
        {tx(f.label)}{value.length > 0 && <b>{value.length}</b>}<ChevronDown size={14} />
      </button>
      {open && (
        <div className="flt-pop">
          {f.options.length > 8 && <label className="flt-search"><Search size={14} /><input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} /></label>}
          <div className="flt-list">
            {opts.map((o) => {
              const on = value.includes(o);
              return (
                <button key={o} className={on ? "on" : ""} onClick={() => onChange(on ? value.filter((x) => x !== o) : [...value, o])} role="option" aria-selected={on}>
                  <span className="box">{on && <Check size={12} />}</span>{name(o)}
                </button>);
            })}
            {!opts.length && <p className="muted">{t("no_data")}</p>}
          </div>
          {value.length > 0 && <button className="flt-clear" onClick={() => onChange([])}>{t("clear")}</button>}
        </div>
      )}
    </div>
  );
}

export default function FilterBar({ spec, filters, onChange }: { spec: any; filters: Filters; onChange: (f: Filters) => void }) {
  const { lang, t, tx, name } = useApp();
  const max: string = spec.as_of, min: string = spec.period.min;
  const set = (patch: Filters) => {
    const n: Filters = { ...filters, ...patch };
    for (const k of Object.keys(n)) if (n[k] == null || n[k] === "" || (Array.isArray(n[k]) && !n[k].length)) delete n[k];
    onChange(n);
  };
  const presets: [string, string | null, string | null][] = [
    ["all_period", null, null], ["this_month", max.slice(0, 8) + "01", max], ["last_30", shift(max, -29), max], ["last_90", shift(max, -89), max]];
  const isPreset = (a: string | null, b: string | null) => (filters.from ?? null) === a && (filters.to ?? null) === b;
  const labels: Record<string, any> = Object.fromEntries(spec.filters.map((f: any) => [f.key, f.label]));
  const chips = Object.keys(filters).filter((k) => Array.isArray(filters[k]));
  return (
    <div className="filters">
      <div className="filters-row">
        <span className="period">
          <CalendarDays size={15} />
          {presets.map(([k, a, b]) => <button key={k} className={`seg ${isPreset(a, b) ? "on" : ""}`} onClick={() => set({ from: a, to: b })}>{t(k)}</button>)}
          <input type="date" value={filters.from || ""} min={min} max={filters.to || spec.period.max} onChange={(e) => set({ from: e.target.value })} aria-label={t("from")} />
          <span className="dash">→</span>
          <input type="date" value={filters.to || ""} min={filters.from || min} max={spec.period.max} onChange={(e) => set({ to: e.target.value })} aria-label={t("to")} />
        </span>
        {spec.filters.map((f: any) => <Multi key={f.key} f={f} value={filters[f.key] || []} onChange={(v) => set({ [f.key]: v })} />)}
        {Object.keys(filters).length > 0 && <button className="link" onClick={() => onChange({})}>{t("clear_all")}</button>}
      </div>
      {(chips.length > 0 || filters.from || filters.to) && (
        <div className="chips">
          {(filters.from || filters.to) && <span className="chip on">{dayLabel(filters.from || min, lang, true)} → {dayLabel(filters.to || max, lang, true)}<button onClick={() => set({ from: null, to: null })} aria-label={t("clear")}><X size={12} /></button></span>}
          {chips.flatMap((k) => filters[k].map((val: string) => (
            <span key={k + val} className="chip on"><i>{tx(labels[k]) || k}</i>{name(val)}<button onClick={() => set({ [k]: filters[k].filter((x: string) => x !== val) })} aria-label={t("clear")}><X size={12} /></button></span>)))}
        </div>
      )}
    </div>
  );
}
