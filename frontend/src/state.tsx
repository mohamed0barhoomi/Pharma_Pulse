import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, openStream, type Filters, type L, type Lang } from "./api";
import { forgetAll, forgetPages, prefetchPage, sawVersion, setTrusted, whenIdle } from "./data";
import { tr, ui } from "./i18n";

export type Sync = { state: string; version: number; lastCheck: number | null; lastChange: number | null; connected: boolean; error?: string | null };
type Toast = { id: number; title: string; text: string };
type Ask = { id: number; text: string; focus?: string | null } | null;

type Ctx = {
  lang: Lang; setLang: (l: Lang) => void; t: (key: string) => string; tx: (v: L | string | null | undefined) => string; name: (key: any) => string;
  meta: any; sync: Sync; tick: Record<string, number>;
  filters: Record<string, Filters>; setFilters: (page: string, f: Filters) => void;
  highlight: { visual: string; at: number } | null; setHighlight: (visual: string | null) => void;
  rafiOpen: boolean; setRafiOpen: (o: boolean) => void; ask: Ask; askRafi: (text: string, focus?: string | null) => void;
  openModel: { key: string; at: number } | null; setOpenModel: (key: string | null) => void;
  toasts: Toast[]; refreshMeta: () => void;
};

const C = createContext<Ctx>(null as any);
export const useApp = () => useContext(C);

export function AppProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem("pp_lang") === "fr" ? "fr" : "en"));
  const [meta, setMeta] = useState<any>(null);
  const [sync, setSync] = useState<Sync>({ state: "starting", version: 0, lastCheck: null, lastChange: null, connected: false });
  const [tick, setTick] = useState<Record<string, number>>({});
  const [filters, setAll] = useState<Record<string, Filters>>({});
  const [highlight, setHl] = useState<{ visual: string; at: number } | null>(null);
  const [rafiOpen, setRafiOpen] = useState(false);
  const [ask, setAsk] = useState<Ask>(null);
  const [openModel, setOm] = useState<{ key: string; at: number } | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const langRef = useRef(lang);
  langRef.current = lang;
  const filtersRef = useRef(filters);
  filtersRef.current = filters;
  const idle = useRef<() => void>(() => undefined);
  // fetch the other pages ahead, one at a time, only when the browser has nothing else to do
  const fetchAhead = useCallback((ids: string[]) => {
    idle.current();
    const todo = [...ids];
    const next = () => {
      const id = todo.shift();
      if (!id) return;
      prefetchPage(id, filtersRef.current[id]);
      idle.current = whenIdle(next, 900);
    };
    idle.current = whenIdle(next, 1500);
  }, []);
  const allPages = useRef<string[]>([]);

  const setLang = useCallback((l: Lang) => {
    localStorage.setItem("pp_lang", l);
    document.documentElement.lang = l;
    setLangState(l);
  }, []);
  const refreshMeta = useCallback(() => {
    api("/meta").then((m) => { allPages.current = (m.pages || []).map((p: any) => p.id); setMeta(m); fetchAhead(allPages.current); }).catch(() => undefined);
  }, [fetchAhead]);

  useEffect(() => {
    document.documentElement.lang = lang;
    refreshMeta();
    // one live connection for the whole site: SQL Server change -> affected pages reload their figures
    const close = openStream(
      (e) => {
        if (e.type === "data") {
          forgetPages(e.pages as string[]); // these pages have new figures: what was kept for them is thrown away now
          sawVersion(e.version, true);
          fetchAhead(e.pages as string[]);
          setSync((s) => ({ ...s, state: "live", version: e.version, lastChange: e.at, lastCheck: e.at }));
          setTick((t) => {
            const n = { ...t };
            for (const p of e.pages as string[]) n[p] = (n[p] || 0) + 1;
            n.admin = (n.admin || 0) + 1;
            return n;
          });
          const id = Date.now();
          const l = langRef.current;
          setToasts((ts) => [...ts.slice(-2), { id, title: ui(l, "updated_toast"), text: (e.tables as string[]).map((x) => x.split(".").pop()).join(", ") + " · " + ui(l, "updated_pages").toLowerCase() }]);
          setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== id)), 6000);
        } else if (e.type === "status" || e.type === "ping") {
          sawVersion(e.version);
          setSync((s) => {
            const back = s.state === "offline" && e.state === "live";
            if (back) forgetAll();
            if (back) setTick((t) => Object.fromEntries(Object.keys({ ...t, overview: 0, sales: 0, payments: 0, suppliers: 0, pricing: 0, cash: 0, customers: 0, admin: 0 }).map((k) => [k, (t[k] || 0) + 1])));
            return { ...s, state: e.state, version: e.version ?? s.version, lastCheck: e.last_check ?? s.lastCheck, lastChange: e.last_change ?? s.lastChange, error: e.error };
          });
        }
      },
      (open) => {
        setTrusted(open); // link down = nothing kept is shown any more; link back = pages are fetched ahead again
        if (open) fetchAhead(allPages.current);
        setSync((s) => ({ ...s, connected: open }));
      },
    );
    return () => { close(); idle.current(); setTrusted(false); };
  }, []); // eslint-disable-line

  const value = useMemo<Ctx>(() => ({
    lang, setLang, t: (k) => ui(lang, k), tx: (v) => tr(lang, v),
    name: (key) => { const l = meta?.labels?.[String(key)]; return l ? l[lang] : String(key ?? ""); },
    meta, sync, tick, filters,
    setFilters: (page, f) => setAll((a) => ({ ...a, [page]: f })),
    highlight, setHighlight: (v) => setHl(v ? { visual: v, at: Date.now() } : null),
    rafiOpen, setRafiOpen, ask, askRafi: (text, focus) => { setRafiOpen(true); setAsk({ id: Date.now(), text, focus }); },
    openModel, setOpenModel: (k) => setOm(k ? { key: k, at: Date.now() } : null),
    toasts, refreshMeta,
  }), [lang, meta, sync, tick, filters, highlight, rafiOpen, ask, openModel, toasts, setLang, refreshMeta]);

  return <C.Provider value={value}>{children}</C.Provider>;
}
