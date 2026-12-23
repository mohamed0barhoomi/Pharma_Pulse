import { useEffect, useRef } from "react";
import { still } from "../theme";

// fixed positions: the same calm picture on every visit
const DOTS = [[8, 18, 5, 0], [17, 72, 3, 4], [26, 38, 4, 9], [34, 86, 6, 2], [43, 12, 3, 7], [52, 58, 5, 11], [61, 28, 4, 5], [69, 80, 3, 1], [77, 46, 6, 8], [85, 16, 4, 3], [92, 66, 5, 10], [48, 92, 3, 6]];

/** The atmosphere behind the glass: slow colour clouds, a few drifting particles and a light parallax.
 *  It also feeds the glass "sheen" (the soft light that follows the pointer on a panel). */
export default function Aurora() {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (still()) return;
    let frame = 0, px = 0, py = 0, card: HTMLElement | null = null, cx = 0, cy = 0;
    const paint = () => {
      frame = 0;
      el.current?.style.setProperty("--px", px.toFixed(3));
      el.current?.style.setProperty("--py", py.toFixed(3));
      if (card) { card.style.setProperty("--mx", `${cx}px`); card.style.setProperty("--my", `${cy}px`); }
    };
    const move = (e: PointerEvent) => {
      px = e.clientX / window.innerWidth - 0.5;
      py = e.clientY / window.innerHeight - 0.5;
      card = (e.target as HTMLElement | null)?.closest?.(".card, .kpi, .act-item, .login-card, .story") as HTMLElement | null;
      if (card) { const r = card.getBoundingClientRect(); cx = e.clientX - r.left; cy = e.clientY - r.top; }
      if (!frame) frame = requestAnimationFrame(paint);
    };
    window.addEventListener("pointermove", move, { passive: true });

    // weak graphics card: keep the glass look but stop the moving background and the live blur on cards
    let n = 0, t0 = 0, probe = 0;
    const count = (t: number) => {
      if (!t0) t0 = t;
      n++;
      if (t - t0 < 2500) probe = requestAnimationFrame(count);
      else if (document.hasFocus() && n / ((t - t0) / 1000) < 28) document.documentElement.dataset.fx = "lite";
    };
    const start = setTimeout(() => { if (document.hasFocus()) probe = requestAnimationFrame(count); }, 2500);
    return () => { window.removeEventListener("pointermove", move); cancelAnimationFrame(frame); cancelAnimationFrame(probe); clearTimeout(start); };
  }, []);
  return (
    <div className="aurora" ref={el} aria-hidden="true">
      <div className="aurora-layer l1"><i className="blob b1" /><i className="blob b2" /></div>
      <div className="aurora-layer l2"><i className="blob b3" /><i className="blob b4" /></div>
      <div className="aurora-layer l3">
        {DOTS.map(([x, y, s, d], i) => <i key={i} className="mote" style={{ left: `${x}%`, top: `${y}%`, width: s * 2, height: s * 2, animationDelay: `-${d * 2}s` }} />)}
      </div>
      <div className="aurora-grain" />
    </div>
  );
}
