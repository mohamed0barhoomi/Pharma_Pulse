// The page memory must never become a second source of truth. Run:  npm test   (from the frontend folder)
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

let version = 7;
const calls = [];
globalThis.window = { dispatchEvent() {}, requestIdleCallback: (fn) => setTimeout(fn, 0), cancelIdleCallback: clearTimeout };
globalThis.fetch = async (url, init) => {
  calls.push(url);
  const body = url.includes("/ml/models") ? [{ key: "m1", status: "ready" }] : { id: url.split("/").pop(), version, asked: JSON.parse(init.body).filters, n: calls.length };
  return { ok: true, status: 200, json: async () => body };
};
const data = await import("../src/data.ts");

beforeEach(() => { data.setTrusted(false); data.setTrusted(true); calls.length = 0; version = 7; data.sawVersion(7, true); });

test("a page is kept after it was fetched, per page and per filter set", async () => {
  assert.equal(data.peekPage("sales", {}), null);
  const first = await data.fetchPage("sales", {});
  assert.equal(data.peekPage("sales", {}), first);
  assert.equal(data.peekPage("sales", { famille: ["A"] }), null);
  assert.equal(data.peekPage("cash", {}), null);
});

test("several askers at the same moment make one request", async () => {
  const [a, b] = await Promise.all([data.fetchPage("cash", {}), data.fetchPage("cash", {})]);
  assert.equal(a, b);
  assert.equal(calls.length, 1);
});

test("every visit asks the server again; same data version keeps the same object, a new version replaces it", async () => {
  const first = await data.fetchPage("sales", {});
  const again = await data.fetchPage("sales", {});
  assert.equal(calls.length, 2);
  assert.equal(again, first);                 // nothing to redraw
  version = 8;
  const fresh = await data.fetchPage("sales", {});
  assert.notEqual(fresh, first);
  assert.equal(fresh.version, 8);
  assert.equal(data.peekPage("sales", {}), fresh);
});

test("a change in SQL Server forgets the pages it concerns, and only those", async () => {
  await data.fetchPage("sales", {});
  await data.fetchPage("sales", { famille: ["A"] });
  await data.fetchPage("cash", {});
  data.forgetPages(["sales", "overview"]);
  data.sawVersion(8, true);
  assert.equal(data.peekPage("sales", {}), null);
  assert.equal(data.peekPage("sales", { famille: ["A"] }), null);
  assert.notEqual(data.peekPage("cash", {}), null);
});

test("a data version nobody announced empties everything", async () => {
  await data.fetchPage("sales", {});
  await data.fetchModels("sales");
  data.sawVersion(7);
  assert.notEqual(data.peekPage("sales", {}), null);
  data.sawVersion(9);
  assert.equal(data.peekPage("sales", {}), null);
  assert.equal(data.peekModels("sales"), null);
});

test("while the live link is down nothing kept is shown, and nothing is fetched ahead", async () => {
  await data.fetchPage("sales", {});
  data.setTrusted(false);
  assert.equal(data.peekPage("sales", {}), null);
  calls.length = 0;
  data.prefetchPage("cash", {});
  assert.equal(calls.length, 0);
  data.setTrusted(true);
  assert.equal(data.peekPage("sales", {}), null);   // what was kept before the cut is gone for good
  data.prefetchPage("cash", {});
  assert.equal(calls.length, 2);                    // the page and its list of models
  data.prefetchPage("cash", {});
  assert.equal(calls.length, 2);                    // already on its way: not asked twice
});

test("the memory stays small", async () => {
  for (let i = 0; i < 60; i++) await data.fetchPage("sales", { n: i });
  assert.equal(data.peekPage("sales", { n: 0 }), null);
  assert.notEqual(data.peekPage("sales", { n: 59 }), null);
});
