import type { Lang } from "./api";

const loc = (lang: Lang) => (lang === "fr" ? "fr-FR" : "en-US");
const nf = (lang: Lang, min: number, max = min) => new Intl.NumberFormat(loc(lang), { minimumFractionDigits: min, maximumFractionDigits: max });

export function compact(v: number, lang: Lang): string {
  const a = Math.abs(v);
  if (a >= 1e6) return nf(lang, 0, 2).format(v / 1e6) + " M";
  if (a >= 1e4) return nf(lang, 0, 0).format(v / 1e3) + (lang === "fr" ? " k" : "k");
  return nf(lang, 0, a < 10 && a % 1 ? 2 : 0).format(v);
}

/** One formatter for KPI cards, chart tooltips and tables. */
export function fmt(v: any, kind: string, lang: Lang): string {
  if (v === null || v === undefined || (typeof v === "number" && !isFinite(v))) return "—";
  if (typeof v !== "number") return String(v);
  const pc = lang === "fr" ? "\u00a0%" : "%";
  switch (kind) {
    case "money": return nf(lang, 0).format(v);
    case "money2": return nf(lang, 2).format(v);
    case "price": return nf(lang, 3).format(v);
    case "int": return nf(lang, 0).format(v);
    case "pct": return nf(lang, 1).format(v * 100) + pc;
    case "pct0": return nf(lang, 0).format(v * 100) + pc;
    case "pct_signed": return (v > 0 ? "+" : "") + nf(lang, 1).format(v * 100) + pc;
    case "pts": return (v > 0 ? "+" : "") + nf(lang, 2).format(v) + " pts";
    case "days": return nf(lang, 0).format(v) + (lang === "fr" ? " j" : " d");
    default: return nf(lang, 0, 2).format(v);
  }
}

export function axisFmt(v: number, kind: string, lang: Lang): string {
  if (kind.startsWith("pct")) return nf(lang, 0, 1).format(v * 100) + "%";
  if (kind === "price" || kind === "money2") return nf(lang, 0, 2).format(v);
  return compact(v, lang);
}

export function monthLabel(key: string, lang: Lang): string {
  const [y, m] = key.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString(loc(lang), { month: "short", year: "2-digit" });
}

export function dayLabel(iso: string | null | undefined, lang: Lang, long = false): string {
  if (!iso) return "—";
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(loc(lang), long ? { day: "numeric", month: "long", year: "numeric" } : { day: "numeric", month: "short" });
}

export function timeLabel(epoch: number | null | undefined, lang: Lang): string {
  if (!epoch) return "—";
  return new Date(epoch * 1000).toLocaleTimeString(loc(lang), { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}
