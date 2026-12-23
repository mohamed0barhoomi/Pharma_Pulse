// Short memory of what the server just answered, so that going back to a page (or opening one that was fetched ahead) is instant.
//
// It is never a second source of truth. Rules:
//   - every visit still asks the server again, and the fresh answer replaces what was kept;
//   - when SQL Server changes, the pages concerned are forgotten at once (the live link tells us which ones);
//   - when the live link is down, nothing kept is shown: the page waits for the server, exactly as before.
import { api, type Filters } from "./api";

const KEEP = 48; // answers kept at most (oldest forgotten first)
const pages = new Map<string, any>();
const flying = new Map<string, Promise<any>>();
const models = new Map<string, any[]>();
const modelsFlying = new Map<string, Promise<any[]>>();
let trusted = false; // true only while the live link with the server is open
let seen = -1; // data version the kept answers belong to

export const keyOf = (page: string, filters: Filters | undefined) => `${page}|${JSON.stringify(filters || {})}`;

/** What we already know for this page and these filters, or null. Never used while the live link is down. */
export function peekPage(page: string, filters: Filters | undefined): any | null {
  return trusted ? pages.get(keyOf(page, filters)) ?? null : null;
}

/** Ask the server (one request even if several parts of the screen ask together). Resolves with the fresh page. */
export function fetchPage(page: string, filters: Filters | undefined): Promise<any> {
  const k = keyOf(page, filters);
  let p = flying.get(k);
  if (!p) {
    p = api(`/bi/${page}`, { filters: filters || {} })
      .then((spec) => {
        const old = pages.get(k);
        // same data version and same filters = the same figures: keep the object we have, so nothing is redrawn for nothing
        const keep = old && old.version === spec.version ? old : spec;
        pages.delete(k);
        pages.set(k, keep);
        while (pages.size > KEEP) pages.delete(pages.keys().next().value as string);
        return keep;
      })
      .finally(() => flying.delete(k));
    flying.set(k, p);
  }
  return p;
}

/** Fetch ahead, quietly: used when the pointer reaches a menu entry and when the browser is idle. */
export function prefetchPage(page: string, filters: Filters | undefined) {
  if (!trusted || pages.has(keyOf(page, filters)) || flying.has(keyOf(page, filters))) return;
  fetchPage(page, filters).catch(() => undefined);
  fetchModels(page).catch(() => undefined);
}

export function peekModels(page: string): any[] | null {
  return trusted ? models.get(page) ?? null : null;
}

export function fetchModels(page: string): Promise<any[]> {
  let p = modelsFlying.get(page);
  if (!p) {
    p = api<any[]>(`/ml/models?page=${page}`)
      .then((list) => {
        const old = models.get(page);
        const keep = old && JSON.stringify(old) === JSON.stringify(list) ? old : list;
        models.set(page, keep);
        return keep;
      })
      .finally(() => modelsFlying.delete(page));
    modelsFlying.set(page, p);
  }
  return p;
}

/** SQL Server changed: forget the pages it concerns. */
export function forgetPages(ids: string[]) {
  const set = new Set(ids);
  for (const k of [...pages.keys()]) if (set.has(k.slice(0, k.indexOf("|")))) pages.delete(k);
}

export function forgetAll() {
  pages.clear();
  models.clear();
}

/** The live link opened or closed. Closed = we can no longer know that nothing changed, so nothing kept may be shown. */
export function setTrusted(open: boolean) {
  if (open === trusted) return;
  trusted = open;
  if (!open) forgetAll();
}

/** Every message of the live link carries the data version: a version we did not expect empties the memory.
 *  `announced` = the message itself said which pages changed (they were already forgotten one by one). */
export function sawVersion(version: number | null | undefined, announced = false) {
  if (version == null) return;
  if (!announced && seen !== -1 && version !== seen) forgetAll();
  seen = version;
}

/** Run when the browser has nothing more urgent to do. */
export function whenIdle(fn: () => void, wait = 1200): () => void {
  const w = window as any;
  if (w.requestIdleCallback) {
    const id = w.requestIdleCallback(fn, { timeout: wait });
    return () => w.cancelIdleCallback(id);
  }
  const id = setTimeout(fn, Math.min(wait, 300));
  return () => clearTimeout(id);
}
