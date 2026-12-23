import { BarChart, HeatmapChart, LineChart, PieChart, SankeyChart, ScatterChart, TreemapChart } from "echarts/charts";
import { CalendarComponent, GraphicComponent, GridComponent, LegendComponent, TooltipComponent, VisualMapComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
import type { Lang } from "../api";
import { axisFmt, dayLabel, fmt, monthLabel } from "../fmt";
import { still, type Theme } from "../theme";

echarts.use([BarChart, LineChart, PieChart, TreemapChart, ScatterChart, HeatmapChart, SankeyChart, GridComponent, TooltipComponent, LegendComponent,
  CalendarComponent, VisualMapComponent, GraphicComponent, CanvasRenderer]);

export const PALETTE = ["#0E9F8E", "#3B6FD9", "#F2A93B", "#FF7A59", "#7C5CE0", "#2BB3D9", "#8BC34A", "#E05C97"];
const PALETTE_DARK = ["#2FD4BD", "#6C9BFF", "#FFC163", "#FF8F73", "#A58BFF", "#4CCBEE", "#A6D96A", "#F07FB0"]; // same hues, lifted for dark glass
const FONT = "'Manrope Variable', system-ui, sans-serif";
const GLASS_TIP = "border-radius:14px;-webkit-backdrop-filter:blur(16px) saturate(170%);backdrop-filter:blur(16px) saturate(170%);box-shadow:0 18px 40px -14px rgba(10,20,50,.5)";

/** Colours of a chart drawn on glass, for the light and the dark theme. */
function look(theme: Theme) {
  const dark = theme === "dark";
  const ink = dark ? "#EEF5F9" : "#0B1D2B", muted = dark ? "#8EA3B4" : "#5D7385";
  return {
    dark, ink, muted, pal: dark ? PALETTE_DARK : PALETTE, grid: dark ? "rgba(255,255,255,.09)" : "rgba(13,40,60,.09)",
    good: dark ? "#45DC9C" : "#1F9D6B", bad: dark ? "#FF7F97" : "#D64562", second: dark ? "#FFC163" : "#F2A93B",
    gap: dark ? "rgba(8,13,26,.75)" : "rgba(255,255,255,.8)", onFill: dark ? "#07111D" : "#fff", cell: dark ? "rgba(255,255,255,.05)" : "rgba(13,40,60,.05)",
    heat: dark ? ["#123039", "#0F6F68", "#19B39C", "#5FE6D0", "#C7FFF4"] : ["#D5F2EC", "#8FDCCD", "#19B39C", "#0B6E67", "#073F45"],
    band: dark ? "rgba(63,224,200,.08)" : "rgba(14,159,142,.08)",
    tip: { backgroundColor: dark ? "rgba(16,24,42,.74)" : "rgba(255,255,255,.74)", borderColor: dark ? "rgba(255,255,255,.14)" : "rgba(255,255,255,.95)", borderWidth: 1, padding: [10, 13],
      textStyle: { color: ink, fontSize: 12, fontFamily: FONT }, extraCssText: GLASS_TIP, transitionDuration: 0.25 },
  };
}
type Look = ReturnType<typeof look>;
const rgba = (hex: string, a: number) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
/** A bar is a little column of tinted glass: full colour at its tip, lighter at its base. */
const glass = (hex: string, H: boolean) => (/^#[0-9a-f]{6}$/i.test(hex) ? new echarts.graphic.LinearGradient(H ? 1 : 0, H ? 0 : 0, 0, H ? 0 : 1, [{ offset: 0, color: hex }, { offset: 1, color: rgba(hex, 0.5) }]) : hex);
const MOTION = { animationDuration: 950, animationEasing: "cubicOut", animationDurationUpdate: 650, animationEasingUpdate: "cubicInOut" } as const;

// ---- drawing charts without freezing the page
// A page has several charts. Creating them all in one go blocked the screen for a moment at every page change.
// Now each chart is created when it comes near the visible part of the page, and never two in the same frame.
const jobs: (() => void)[] = [];
let pumping = false;
const nextFrame = (fn: () => void) => {
  let done = false;
  const run = () => { if (!done) { done = true; fn(); } };
  requestAnimationFrame(run);
  setTimeout(run, 120); // a hidden tab gets no frames: do not wait for ever
};
const pump = () => {
  const job = jobs.shift();
  if (job) job();
  if (jobs.length) nextFrame(pump); else pumping = false;
};
const inTurn = (job: () => void) => {
  jobs.push(job);
  if (!pumping) { pumping = true; nextFrame(pump); }
  return () => { const i = jobs.indexOf(job); if (i >= 0) jobs.splice(i, 1); };
};
/** Calls `fn` once, the first time `node` is on screen or about to be (350 px ahead). */
const whenNear = (node: Element, fn: () => void) => {
  if (!("IntersectionObserver" in window)) { fn(); return () => undefined; }
  // already in view (the usual case for the first charts of a page): no need to wait for the browser to tell us
  const r = node.getBoundingClientRect();
  if (r.bottom > -350 && r.top < window.innerHeight + 350) { fn(); return () => undefined; }
  const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); fn(); } }, { rootMargin: "350px 0px" });
  io.observe(node);
  return () => io.disconnect();
};
const esc = (s: any) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] as string));

type Env = { lang: Lang; tx: (v: any) => string; name: (k: any) => string; selected?: string[]; week?: string | null; theme: Theme };

export function EChart({ option, height, onClick }: { option: any; height: number; onClick?: (p: any) => void }) {
  const el = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts | null>(null);
  const click = useRef(onClick);
  click.current = onClick;
  const latest = useRef(option);
  latest.current = option;
  // series keep their id, so when SQL Server or a filter changes the figures the marks glide to their new size
  const draw = (c: echarts.ECharts, o: any) => {
    // moving between pages: the same animation, a little shorter, so the page feels ready sooner
    const quick = document.documentElement.dataset.nav ? { animationDuration: 620 } : null;
    c.setOption(still() ? { ...o, animation: false } : quick ? { ...o, ...quick } : o, { replaceMerge: ["series", "xAxis", "yAxis", "grid", "legend", "graphic", "visualMap", "calendar"] });
  };
  useEffect(() => {
    const node = el.current!;
    let c: echarts.ECharts | null = null, ro: ResizeObserver | null = null, frame = 0, leave = () => undefined as void;
    const make = () => {
      if (!node.isConnected) return;
      c = echarts.init(node, undefined, { renderer: "canvas" });
      chart.current = c;
      c.on("click", (p) => click.current?.(p));
      draw(c, latest.current);
      // a chart that just left the page reports a size of 0: resizing it then makes the flow chart fail.
      // Several size changes in one frame (window being dragged, Rafik moving) end in a single redraw.
      ro = new ResizeObserver(() => {
        if (frame) return;
        frame = requestAnimationFrame(() => { frame = 0; if (c && node.isConnected && node.clientWidth > 0 && node.clientHeight > 0) c.resize(); });
      });
      ro.observe(node);
    };
    const stopWatching = whenNear(node, () => { leave = inTurn(make); });
    return () => { stopWatching(); leave(); cancelAnimationFrame(frame); ro?.disconnect(); c?.dispose(); chart.current = null; };
  }, []); // eslint-disable-line
  useEffect(() => {
    if (chart.current) draw(chart.current, option);
  }, [option]); // eslint-disable-line
  return <div ref={el} style={{ height, width: "100%" }} role="img" />;
}

const xLabel = (v: any, kind: string, env: Env) => (kind === "month" ? monthLabel(v, env.lang) : kind === "week" ? dayLabel(v, env.lang) : env.name(v));
const toneColor = (L: Look, t?: string) => (t === "good" ? L.good : t === "bad" ? L.bad : undefined);

function cartesian(v: any, env: Env) {
  const L = look(env.theme);
  const H = !!v.horizontal;
  const onlyLines = !H && v.series.every((s: any) => s.kind === "line");
  const keys: string[] = v.x.values;
  const cat = {
    type: "category", data: keys.map((k) => xLabel(k, v.x.kind, env)), inverse: H, axisTick: { show: false }, axisLine: { lineStyle: { color: L.grid } },
    axisLabel: { color: H ? L.ink : L.muted, fontSize: 11, fontFamily: FONT, ...(H ? { width: 170, overflow: "truncate" } : keys.length <= 12 ? { interval: 0 } : { hideOverlap: true }) },
  };
  const axes = [0, 1].filter((i) => v.series.some((s: any) => (s.axis || 0) === i)).map((i) => {
    const f = v.series.find((s: any) => (s.axis || 0) === i).fmt;
    return { type: "value", position: H ? (i ? "top" : "bottom") : i ? "right" : "left", splitLine: { show: i === 0, lineStyle: { color: L.grid, type: "dashed" } },
      axisLabel: { color: L.muted, fontSize: 11, fontFamily: FONT, formatter: (x: number) => axisFmt(x, f, env.lang) } };
  });
  const active = (k: string) => (v.x.kind === "week" ? !env.week || env.week === k : !env.selected?.length || env.selected.includes(k));
  const series = v.series.map((s: any, i: number) => {
    const line = s.kind === "line";
    const base = toneColor(L, s.tone) || (line && i ? L.second : L.pal[i % L.pal.length]);
    // the biggest bar of a simple ranking gets a soft glow: the eye goes to what matters first
    const nums = s.data.filter((d: any) => typeof d === "number") as number[];
    const top = !line && v.series.length === 1 && nums.length > 2 ? Math.max(...nums) : null;
    return {
      id: "s" + i, name: env.tx(s.name), type: line ? "line" : "bar", [H ? "xAxisIndex" : "yAxisIndex"]: axes.length > 1 ? s.axis || 0 : 0,
      data: s.data.map((d: any, j: number) => {
        const c = s.colors?.[j] || base;
        return { value: d, itemStyle: { color: line ? c : glass(c, H), opacity: line || active(keys[j]) ? 1 : 0.28, ...(top != null && d === top && top > 0 ? { shadowBlur: 16, shadowColor: rgba(base, 0.55) } : {}) } };
      }),
      barMaxWidth: 26, smooth: 0.3, symbol: "circle", symbolSize: H ? 11 : 7, connectNulls: false,
      lineStyle: { width: H ? 0 : 3, color: base, shadowBlur: H ? 0 : 12, shadowColor: rgba(base, 0.55), shadowOffsetY: 4 },
      areaStyle: line && onlyLines ? { color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: rgba(base, i ? 0.16 : 0.34) }, { offset: 1, color: rgba(base, 0) }]) } : undefined,
      itemStyle: { color: base, borderRadius: H ? [0, 7, 7, 0] : [7, 7, 0, 0] },
      emphasis: { focus: "none", itemStyle: { shadowBlur: 18, shadowColor: rgba(base, 0.7) } }, z: line ? 3 : 2, cursor: v.filter_key || v.x.kind === "month" ? "pointer" : "default",
      animationDelay: (j: number) => i * 90 + j * (keys.length > 40 ? 6 : 26), animationDelayUpdate: (j: number) => j * 6,
    };
  });
  return {
    textStyle: { fontFamily: FONT }, ...MOTION, color: L.pal,
    grid: { left: 6, right: axes.length > 1 && !H ? 6 : 16, top: v.series.length > 1 ? (H && axes.length > 1 ? 54 : 34) : 14, bottom: 4, containLabel: true },
    legend: v.series.length > 1 ? { top: 0, left: 0, itemWidth: 12, itemHeight: 8, icon: "roundRect", textStyle: { color: L.muted, fontSize: 11.5, fontFamily: FONT }, inactiveColor: L.grid } : undefined,
    tooltip: { ...L.tip, trigger: "axis", axisPointer: onlyLines ? { type: "line", lineStyle: { color: L.muted, type: "dashed", width: 1 } } : { type: "shadow", shadowStyle: { color: L.band } },
      formatter: (ps: any[]) => `<b>${esc(ps[0].axisValueLabel)}</b>` + ps.map((p) => `<br/>${p.marker} ${esc(p.seriesName)}: <b>${fmt(p.value, v.series[p.seriesIndex].fmt, env.lang)}</b>`).join("") },
    [H ? "yAxis" : "xAxis"]: cat, [H ? "xAxis" : "yAxis"]: axes, series,
  };
}

function donut(v: any, env: Env) {
  const items = v.items.filter((i: any) => i.value > 0);
  const total = v.items.reduce((a: number, i: any) => a + i.value, 0); // true total, negative items included
  const L = look(env.theme);
  return {
    textStyle: { fontFamily: FONT }, ...MOTION,
    tooltip: { ...L.tip, trigger: "item", formatter: (p: any) => `${p.marker} ${esc(p.name)}<br/><b>${fmt(p.value, v.fmt, env.lang)}</b> · ${fmt(p.value / total, "pct", env.lang)}` },
    legend: { bottom: 0, type: "scroll", itemWidth: 10, itemHeight: 10, icon: "circle", textStyle: { color: L.muted, fontSize: 11.5, fontFamily: FONT }, pageTextStyle: { color: L.muted }, pageIconColor: L.muted, pageIconInactiveColor: L.grid },
    graphic: [{ type: "text", left: "center", top: "34%", style: { text: fmt(total, v.fmt, env.lang), fontSize: 20, fontWeight: 700, fill: L.ink, fontFamily: "'Sora Variable', sans-serif" } },
      { type: "text", left: "center", top: "45%", style: { text: env.tx(v.name) || "", fontSize: 11, fill: L.muted, fontFamily: FONT } }],
    series: [{ id: "pie", type: "pie", radius: ["54%", "78%"], center: ["50%", "42%"], label: { show: false }, padAngle: 2, itemStyle: { borderRadius: 7 }, cursor: v.filter_key ? "pointer" : "default",
      animationType: "expansion", emphasis: { scale: true, scaleSize: 7, itemStyle: { shadowBlur: 22, shadowColor: L.dark ? "rgba(120,230,255,.35)" : "rgba(20,60,120,.35)" } },
      data: items.map((i: any, n: number) => ({ name: env.name(i.key), value: i.value, key: i.key, itemStyle: { color: L.pal[n % L.pal.length], opacity: !env.selected?.length || env.selected.includes(i.key) ? 1 : 0.3 } })) }],
  };
}

function treemap(v: any, env: Env) {
  const total = v.items.reduce((a: number, i: any) => a + i.value, 0);
  const L = look(env.theme);
  return {
    textStyle: { fontFamily: FONT }, ...MOTION,
    tooltip: { ...L.tip, formatter: (p: any) => `${esc(p.name)}<br/><b>${fmt(p.value, v.fmt, env.lang)}</b> · ${fmt(p.value / total, "pct", env.lang)}` },
    series: [{ id: "tree", type: "treemap", roam: false, nodeClick: false, breadcrumb: { show: false }, width: "100%", height: "100%", top: 0, left: 0, right: 0, bottom: 0,
      itemStyle: { borderColor: L.gap, borderWidth: 2, gapWidth: 3, borderRadius: 8 }, emphasis: { itemStyle: { shadowBlur: 20, shadowColor: "rgba(10,30,80,.45)" } },
      label: { color: L.onFill, fontSize: 12, fontWeight: 600, fontFamily: FONT, formatter: (p: any) => `${p.name}\n${fmt(p.value / total, "pct", env.lang)}` },
      data: v.items.map((i: any, n: number) => ({ name: env.name(i.key), value: i.value, key: i.key, itemStyle: { color: L.pal[n % L.pal.length], opacity: !env.selected?.length || env.selected.includes(i.key) ? 1 : 0.35 } })) }],
  };
}

function scatter(v: any, env: Env) {
  const L = look(env.theme);
  const pts = v.points.filter((p: any) => p.x != null && p.y != null && (!v.x.log || p.x > 0) && (!v.y.log || p.y > 0));
  const max = Math.max(1, ...pts.map((p: any) => Math.abs(p.size || 0)));
  const labelled = new Set([...pts].sort((a: any, b: any) => (b.size || 0) - (a.size || 0)).slice(0, 6).map((p: any) => p.key));
  const axis = (a: any) => ({ type: a.log ? "log" : "value", name: env.tx(a.name), nameLocation: "middle", nameGap: 30, nameTextStyle: { color: L.muted, fontSize: 11.5, fontFamily: FONT },
    axisLine: { lineStyle: { color: L.grid } }, splitLine: { lineStyle: { color: L.grid, type: "dashed" } }, axisLabel: { color: L.muted, fontSize: 11, formatter: (x: number) => axisFmt(x, a.fmt, env.lang) }, scale: true });
  return {
    textStyle: { fontFamily: FONT }, ...MOTION, grid: { left: 14, right: 24, top: 18, bottom: 34, containLabel: true },
    tooltip: { ...L.tip, formatter: (p: any) => `<b>${esc(p.data.name)}</b><br/>${esc(env.tx(v.x.name))}: <b>${fmt(p.data.value[0], v.x.fmt, env.lang)}</b><br/>${esc(env.tx(v.y.name))}: <b>${fmt(p.data.value[1], v.y.fmt, env.lang)}</b><br/>${esc(env.tx(v.size.name))}: <b>${fmt(p.data.value[2], v.size.fmt, env.lang)}</b>` },
    xAxis: axis(v.x), yAxis: { ...axis(v.y), nameGap: 46 },
    series: [{ id: "pts", type: "scatter", animationDelay: (j: number) => j * 14, emphasis: { scale: 1.15, itemStyle: { shadowBlur: 18, shadowColor: "rgba(20,60,120,.4)" } }, cursor: v.filter_key ? "pointer" : "default",
      data: pts.map((p: any, n: number) => ({ name: env.name(p.key), key: p.key, value: [p.x, p.y, p.size],
        symbolSize: 9 + 36 * Math.sqrt(Math.abs(p.size || 0) / max), itemStyle: { color: L.pal[n % L.pal.length], opacity: !env.selected?.length || env.selected.includes(p.key) ? 0.8 : 0.2, borderColor: L.gap, borderWidth: 1 },
        label: { show: labelled.has(p.key), formatter: () => env.name(p.key), position: "top", color: L.ink, fontSize: 11, fontFamily: FONT } })) }],
  };
}

function calendar(v: any, env: Env) {
  const max = Math.max(1, ...v.days.map((d: any) => d[1]));
  const fr = env.lang === "fr";
  const L = look(env.theme);
  return {
    textStyle: { fontFamily: FONT }, ...MOTION,
    tooltip: { ...L.tip, formatter: (p: any) => `${dayLabel(p.value[0], env.lang, true)}<br/><b>${fmt(p.value[1], v.fmt, env.lang)}</b>` },
    visualMap: { min: 0, max, show: false, inRange: { color: L.heat } },
    calendar: { range: v.range, top: 26, left: 34, right: 8, bottom: 4, cellSize: ["auto", "auto"], splitLine: { lineStyle: { color: L.gap, width: 2 } },
      itemStyle: { color: L.cell, borderColor: L.gap, borderWidth: 2 }, yearLabel: { show: false },
      dayLabel: { firstDay: 1, color: L.muted, fontSize: 10, nameMap: fr ? ["D", "L", "M", "M", "J", "V", "S"] : ["S", "M", "T", "W", "T", "F", "S"] },
      monthLabel: { color: L.muted, fontSize: 11, nameMap: fr ? ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."] : "EN" } },
    series: [{ id: "cal", type: "heatmap", coordinateSystem: "calendar", data: v.days, itemStyle: { borderRadius: 4 }, emphasis: { itemStyle: { shadowBlur: 12, shadowColor: "rgba(14,159,142,.7)" } } }],
  };
}

function sankey(v: any, env: Env) {
  const center = env.tx(v.center);
  const L = look(env.theme);
  const nodes = [...v.left.map((i: any, n: number) => ({ name: "in:" + i.key, label: env.name(i.key), itemStyle: { color: L.pal[n % L.pal.length] } })),
    { name: "c", label: center, itemStyle: { color: L.dark ? "#DDE8F0" : "#0B1D2B" } },
    ...v.right.map((i: any, n: number) => ({ name: "out:" + i.key, label: env.name(i.key), itemStyle: { color: ["#FF7A59", "#E05C97", "#F2A93B", "#7C5CE0", "#D64562", "#2BB3D9"][n % 6] } }))];
  const links = [...v.left.map((i: any) => ({ source: "in:" + i.key, target: "c", value: i.value })), ...v.right.map((i: any) => ({ source: "c", target: "out:" + i.key, value: i.value }))];
  return {
    textStyle: { fontFamily: FONT }, ...MOTION,
    tooltip: { ...L.tip, formatter: (p: any) => (p.dataType === "edge" ? `${esc(nodes.find((n) => n.name === p.data.source)!.label)} → ${esc(nodes.find((n) => n.name === p.data.target)!.label)}<br/><b>${fmt(p.data.value, v.fmt, env.lang)}</b>` : `<b>${esc(p.data.label)}</b><br/>${fmt(p.value, v.fmt, env.lang)}`) },
    series: [{ id: "flow", type: "sankey", left: 4, right: 96, top: 8, bottom: 8, nodeWidth: 14, nodeGap: 12, draggable: false, data: nodes, links, emphasis: { focus: "adjacency" },
      lineStyle: { color: "gradient", opacity: L.dark ? 0.42 : 0.34, curveness: 0.5 }, itemStyle: { borderRadius: 4 }, label: { color: L.ink, fontSize: 11.5, fontFamily: FONT, formatter: (p: any) => p.data.label } }],
  };
}

export function buildOption(v: any, env: Env): any {
  switch (v.type) {
    case "cartesian": return cartesian(v, env);
    case "donut": return donut(v, env);
    case "treemap": return treemap(v, env);
    case "scatter": return scatter(v, env);
    case "calendar": return calendar(v, env);
    case "sankey": return sankey(v, env);
    default: return {};
  }
}

export function isEmpty(v: any): boolean {
  if (v.type === "cartesian") return !v.x.values.length;
  if (v.type === "donut" || v.type === "treemap") return !v.items.some((i: any) => i.value > 0);
  if (v.type === "scatter") return !v.points.length;
  if (v.type === "calendar") return !v.days.length;
  if (v.type === "sankey") return !v.left.length && !v.right.length;
  if (v.type === "table") return !v.rows.length && !(v.more_rows || []).length;
  return false;
}

export function defaultHeight(v: any): number {
  if (v.height) return v.height;
  if (v.type === "cartesian" && v.horizontal) return Math.max(250, Math.min(420, 44 + v.x.values.length * 30));
  if (v.type === "calendar") return 230;
  return 290;
}
