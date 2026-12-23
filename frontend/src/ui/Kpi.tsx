import { Info, Sparkles } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { fmt } from "../fmt";
import { useApp } from "../state";

const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

const ease = (t: number) => 1 - Math.pow(1 - t, 4); // the same curve as before
const ROLL_MS = 900;

/** Number that counts up on arrival and glides to its new value when SQL Server changes.
 *  The digits are written straight into the page. Before, every frame of the counting redrew the whole tile
 *  (6 to 8 tiles, 60 to 144 times a second) and needed an animation library for this alone. */
export function useCount(node: RefObject<HTMLElement | null>, value: number | null, text: (v: number) => string) {
  const from = useRef(0);
  const write = useRef(text);
  write.current = text;
  useLayoutEffect(() => {
    const el = node.current;
    if (!el || value == null || still()) { from.current = value ?? 0; return; }
    const a = from.current, b = value;
    from.current = value;
    if (a === b) return;
    const t0 = performance.now();
    let frame = 0;
    const set = (v: number, done: boolean) => {
      el.textContent = write.current(v);
      el.classList.toggle("rolling", !done && Math.abs(v - b) > Math.max(Math.abs(b) * 0.004, 1e-9));
    };
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / ROLL_MS);
      if (k >= 1) return set(b, true);
      set(a + (b - a) * ease(k), false);
      frame = requestAnimationFrame(step);
    };
    set(a, false); // set before the first paint: the tile opens on its starting figure
    frame = requestAnimationFrame(step);
    const safety = setTimeout(() => { cancelAnimationFrame(frame); set(b, true); }, 1400); // a hidden tab gets no frames
    return () => { cancelAnimationFrame(frame); clearTimeout(safety); el.classList.remove("rolling"); };
  }, [value]); // eslint-disable-line
}

function Spark({ data, tone }: { data: (number | null)[]; tone: string }) {
  const pts = data.map((v, i) => [i, v] as const).filter((p) => p[1] != null) as [number, number][];
  if (pts.length < 2) return null;
  const min = Math.min(...pts.map((p) => p[1])), max = Math.max(...pts.map((p) => p[1]));
  const x = (i: number) => (i / (data.length - 1)) * 100, y = (v: number) => 26 - ((v - min) / (max - min || 1)) * 22;
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
  return (
    <svg className={`spark spark-${tone}`} viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true">
      <path d={`${line} L100,30 L0,30 Z`} className="spark-fill" /><path d={line} className="spark-line" />
    </svg>
  );
}

export default function Kpi({ k, i = 0, big = false }: { k: any; i?: number; big?: boolean }) {
  const { lang, tx, t, askRafi } = useApp();
  const figure = useRef<HTMLDivElement>(null);
  useCount(figure, typeof k.value === "number" ? k.value : null, (v) => fmt(v, k.fmt, lang));
  const [flash, setFlash] = useState(false);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    setFlash(true);
    const id = setTimeout(() => setFlash(false), 1800);
    return () => clearTimeout(id);
  }, [k.value]);
  const label = tx(k.label);
  return (
    <div className={`kpi tone-${k.tone} ${big ? "kpi-big" : ""} ${flash ? "kpi-flash" : ""}`} style={{ ["--i" as any]: i }} data-kpi={k.id}>
      <div className="kpi-top">
        <span className="kpi-label">{label}</span>
        <span className="kpi-actions">
          {k.definition && (
            <span className="pop-wrap"><button className="icon-btn" aria-label={t("definition")}><Info size={14} /></button>
              <span className="pop" role="tooltip"><b>{t("definition")}</b>{tx(k.definition)}</span></span>
          )}
          <button className="icon-btn ask" aria-label={t("explain_kpi")} title={t("explain_kpi")}
            onClick={() => askRafi(lang === "fr" ? `Explique-moi le chiffre « ${label} » : que signifie-t-il et que dois-je faire ?` : `Explain the figure "${label}": what does it mean and what should I do?`)}>
            <Sparkles size={14} />
          </button>
        </span>
      </div>
      <div className="kpi-value" ref={figure}>{k.value == null ? "—" : fmt(k.value, k.fmt, lang)}</div>
      {k.note && <div className="kpi-note">{tx(k.note)}</div>}
      {k.spark && <Spark data={k.spark} tone={k.tone} />}
    </div>
  );
}
