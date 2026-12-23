import { useSyncExternalStore } from "react";
import { flushSync } from "react-dom";

export type Theme = "light" | "dark";
let theme: Theme = localStorage.getItem("pp_theme") === "dark" ? "dark" : "light";
const subs = new Set<() => void>();
document.documentElement.dataset.theme = theme;

function apply(next: Theme) {
  theme = next;
  document.documentElement.dataset.theme = next;
  localStorage.setItem("pp_theme", next);
  subs.forEach((f) => f());
}

export function useTheme(): Theme {
  return useSyncExternalStore((f) => { subs.add(f); return () => subs.delete(f); }, () => theme);
}

export const still = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/** Light <-> dark. The new theme spreads as a circle from the button that was pressed. */
export function toggleTheme(e?: { clientX: number; clientY: number }) {
  const next: Theme = theme === "light" ? "dark" : "light";
  const doc = document as any;
  if (!doc.startViewTransition || still()) return apply(next);
  const x = e?.clientX || window.innerWidth - 90, y = e?.clientY || 40;
  const r = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
  const root = document.documentElement;
  root.style.setProperty("--vt-x", `${x}px`);
  root.style.setProperty("--vt-y", `${y}px`);
  root.style.setProperty("--vt-r", `${r}px`);
  root.classList.add("theme-switch");
  const tr = doc.startViewTransition(async () => {
    flushSync(() => apply(next));
    await new Promise((res) => setTimeout(res, 70)); // let the charts repaint in the new colours
  });
  tr.finished.finally(() => root.classList.remove("theme-switch"));
}
