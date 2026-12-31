// Runs the real Shmita page code in each situation it can meet.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { run, site } from "./page_stub.mjs";

const saved = JSON.parse(await readFile(new URL("data/signals/latest.json", site)));

async function open(change, now, tick) {
  const view = structuredClone(saved);
  view.updated_at = now;
  change(view.shmita, view);
  const p = await run("shmita.js", now, async (url) => String(url).includes("latest.json") ? { ok: true, status: 200, text: async () => JSON.stringify(view), json: async () => view } : tick && String(url).includes("supabase.json") ? { ok: true, status: 200, json: async () => ({ url: "https://db", publishable_key: "k" }) } : tick && String(url).includes("market_ticks") ? { ok: true, status: 200, json: async () => [tick] } : { ok: false, status: 404, text: async () => "", json: async () => [] });
  p.done();
  const html = p.all();
  for (const [k, h] of Object.entries(html)) assert.doesNotMatch(h, /undefined|NaN|Invalid Date|Infinity|null/, k);
  for (const k of ["verdict", "kpis", "forecast", "growth", "cycles", "signs", "timeline", "when-chart", "works", "history", "so-far", "years", "avg-path"]) assert.ok(html[k], `${k} is empty`);
  return html;
}
const down = (s) => { s.price = 6600; s.high = 7600; s.avg = 7100; };

test("calm: keep stocks, and the window is shown", async () => {
  const h = await open((s) => { s.price = 7400; s.high = 7600; s.avg = 7100; }, "2026-12-29T15:00:00Z");
  assert.match(h.verdict, /No sell-off signal at the last close/);
  assert.match(h.forecast, /July 2028 to September 2030.*6 of 8.*2 of 5.*October 16, 1987/s);
  assert.match(h.forecast, /6,840/);                                // 10% under the high is lower than the average here
});
test("both signs on before sell season: a warning, not a sell", async () => {
  const h = await open(down, "2027-05-10T15:00:00Z");
  assert.match(h.verdict, /Warning: both sell signs have triggered. Not a sell yet/);
});
test("both signs on in sell season: sell", async () => {
  const h = await open((s, v) => { down(s); v.as_of = "2028-10-10"; v.updated_at = "2028-10-10T22:00:00Z"; s.phase = "out"; s.sold_on = "2028-10-11"; s.buy_above = 7920; }, "2028-10-11T02:00:00Z");
  assert.match(h.verdict, /Sell at the open on Oct 11, 2028: both sell signs had triggered at the close/);
});
test("one sign on, or close: getting close", async () => {
  assert.match((await open((s) => { s.price = 7000; s.high = 7600; s.avg = 7100; }, "2028-08-10T15:00:00Z")).verdict, /Getting close/);
});
test("already out: says when to buy back", async () => {
  const h = await open((s) => { down(s); s.phase = "out"; s.sold_on = "2026-12-20"; s.buy_above = 7000; }, "2028-12-10T15:00:00Z");
  assert.match(h.verdict, /T-bills or cash since Dec 20, 2026. Buy back after a close above 7,000/);
});
test("a dip during the day is only a preview, never a sell", async () => {
  const h = await open((s, v) => { v.as_of = "2028-10-10"; s.price = 7300; s.high = 7600; s.avg = 7100; s.phase = "watching"; }, "2028-10-11T15:00:00Z", { day: "2028-10-11", at: "2028-10-11T14:55:00Z", spy_change_pct: -9 });
  assert.match(h.verdict, /No sell-off signal at the last close.*Preview.*Both sell signs would trigger at this price\. Nothing changes until the market closes/s);
  assert.doesNotMatch(h.verdict, /Sell at the open/);
  assert.match(h.forecast, /closed at <b>7,300/);
});
test("the clock alone never starts sell season, and an old reading is never a decision", async () => {
  const h = await open((s, v) => { down(s); v.updated_at = "2028-06-20T22:00:00Z"; }, "2028-07-10T15:00:00Z");
  assert.match(h.verdict, /Don't buy or sell on it/);
  assert.doesNotMatch(h.verdict, /Sell at the open/);
});

test("every part the three scripts fill is on the page exactly once, and old links lead to it", async () => {
  const read = (f) => readFile(new URL(f, site), "utf8"), html = await read("shmita.html"), ids = [...html.matchAll(/\sid="([^"]+)"/g)].map(m => m[1]);
  assert.equal(new Set(ids).size, ids.length);
  for (const [file, prefix] of [["shmita.js", ""], ["signs.js", "other-"], ["signals.js", "alert-"]])
    for (const [, id] of (await read(`assets/${file}`)).matchAll(/\$\("([\w-]+)"\)/g)) assert.ok(ids.includes(prefix + id), `${file}: ${id}`);
  for (const t of ["now", "signs", "history", "odds", "alerts"]) assert.ok(ids.includes(`tab-${t}`) && ids.includes(`part-${t}`), t);
  assert.match(await read("signs.html"), /url=shmita\.html#signs/);
  assert.match(await read("signals.html"), /url=shmita\.html#alerts/);
});
