// Runs the real Shmita page code against a stand-in page, in each situation it can meet.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile, mkdtemp, cp, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const site = new URL("../site/", import.meta.url);
const saved = JSON.parse(await readFile(new URL("data/signals/latest.json", site)));
const RealDate = Date;

async function open(change, now) {
  const view = structuredClone(saved);
  change(view.shmita, view);
  const nodes = {};
  const make = () => ({ innerHTML: "", textContent: "", hidden: false, value: "1959", clientWidth: 390, offsetWidth: 90, style: {}, dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
    addEventListener() {}, setAttribute() {}, append() {}, appendChild() {}, querySelector: make, querySelectorAll: () => [], getBoundingClientRect: () => ({ left: 0, width: 390 }) });
  globalThis.document = { hidden: false, documentElement: make(), body: make(), getElementById: (id) => (nodes[id] ??= make()), querySelector: make, querySelectorAll: () => [], createElement: make, addEventListener() {} };
  globalThis.window = globalThis;
  globalThis.location = { hostname: "localhost", search: "", href: "http://localhost/", pathname: "/shmita.html" };
  globalThis.matchMedia = () => ({ matches: false, addEventListener() {} });
  globalThis.localStorage = { getItem: () => null, setItem() {} };
  globalThis.setInterval = () => 0;
  globalThis.fetch = async (url) => String(url).includes("latest.json") ? { ok: true, status: 200, text: async () => JSON.stringify(view), json: async () => view } : { ok: false, status: 404, text: async () => "", json: async () => [] };
  globalThis.Date = class extends RealDate { constructor(...a) { a.length ? super(...a) : super(now); } static now() { return new RealDate(now).getTime(); } };
  const dir = await mkdtemp(join(tmpdir(), "page-"));              // a fresh copy, so the page code runs again
  await cp(new URL("assets/", site), dir, { recursive: true });
  await writeFile(join(dir, "package.json"), '{"type":"module"}');
  await import(pathToFileURL(join(dir, "shmita.js")));
  await new Promise(r => setTimeout(r, 60));
  globalThis.Date = RealDate;
  const html = Object.fromEntries(Object.entries(nodes).map(([k, n]) => [k, n.innerHTML]));
  for (const [k, h] of Object.entries(html)) assert.doesNotMatch(h, /undefined|NaN|Invalid Date|Infinity|null/, k);
  for (const k of ["verdict", "kpis", "forecast", "growth", "cycles", "signs", "timeline", "when-chart", "works", "history", "so-far", "years", "avg-path"]) assert.ok(html[k], `${k} is empty`);
  return html;
}
const down = (s) => { s.price = 6600; s.high = 7600; s.avg = 7100; };

test("calm: keep stocks, and the window is shown", async () => {
  const h = await open((s) => { s.price = 7400; s.high = 7600; s.avg = 7100; }, "2026-12-29T15:00:00Z");
  assert.match(h.verdict, /No sell-off signal/);
  assert.match(h.forecast, /July 2028 to April 2029.*5 of 7.*0 of 6/s);
  assert.match(h.forecast, /6,840/);                                // 10% under the high is lower than the average here
});
test("both signs on before sell season: a warning, not a sell", async () => {
  const h = await open(down, "2027-05-10T15:00:00Z");
  assert.match(h.verdict, /Warning: both sell signs are on. Not a sell yet/);
});
test("both signs on in sell season: sell", async () => {
  const h = await open((s) => { down(s); s.phase = "watching"; }, "2028-10-10T15:00:00Z");
  assert.match(h.verdict, /Sell: both sell signs are on/);
});
test("one sign on, or close: getting close", async () => {
  assert.match((await open((s) => { s.price = 7000; s.high = 7600; s.avg = 7100; }, "2028-08-10T15:00:00Z")).verdict, /Getting close/);
});
test("already out: says when to buy back", async () => {
  const h = await open((s) => { down(s); s.phase = "out"; s.sold_on = "2028-10-12"; s.buy_above = 7000; }, "2028-12-10T15:00:00Z");
  assert.match(h.verdict, /T-bills or cash since Oct 12, 2028. Buy back above 7,000/);
});
test("window passed: later signs are called weaker", async () => {
  const h = await open((s) => { s.phase = "watching"; }, "2029-09-01T15:00:00Z");
  assert.match(h.forecast, /That stretch is over/);
});
