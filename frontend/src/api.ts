// Everything the website knows comes from these calls. Nothing is stored in the browser except the language and the chat id.
export type L = { en: string; fr: string };
export type Lang = "en" | "fr";
export type Filters = Record<string, any>;

export class ApiError extends Error {
  status: number;
  body: any;
  constructor(status: number, body: any) {
    super(typeof body?.detail === "string" ? body.detail : `HTTP ${status}`);
    this.status = status;
    this.body = body;
  }
}

export async function api<T = any>(path: string, body?: any, signal?: AbortSignal): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
    signal,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("pp:signed-out"));
    throw new ApiError(res.status, data);
  }
  return data as T;
}

/** Live link with the server: one event each time SQL Server changes. */
export function openStream(onEvent: (e: any) => void, onState: (open: boolean) => void): () => void {
  const es = new EventSource("/api/stream");
  es.onopen = () => onState(true);
  es.onerror = () => onState(false); // the browser reconnects by itself
  es.onmessage = (m) => {
    try {
      onEvent(JSON.parse(m.data));
    } catch {
      /* ignore a malformed event */
    }
  };
  return () => es.close();
}

/** Rafik answers as a stream of events. */
export async function chatStream(body: any, onEvent: (e: any) => void, signal?: AbortSignal) {
  const res = await fetch("/api/rafi9/chat", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), credentials: "same-origin", signal,
  });
  if (!res.ok || !res.body) throw new ApiError(res.status, await res.json().catch(() => ({})));
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const line = buffer.slice(0, cut).trim();
      buffer = buffer.slice(cut + 2);
      if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)));
    }
  }
}
