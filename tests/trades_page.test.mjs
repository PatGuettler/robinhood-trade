// The Trades page: every trade is there with its reasons, filters work, and the download is complete and safe to open.
import { test } from "node:test";
import assert from "node:assert/strict";
import { run } from "./page_stub.mjs";

const t = (id, k = {}) => ({ id, account: "stocks", strategy: "Best stocks", ticker: id, name: `${id} Inc`, kind: "stock", status: "closed", opened_on: "2026-12-29", opened_at: null, buy_price: 50, quantity: 10, amount_usd: 500, why_bought: "number 3 of 2,200",
  sells_when: "closes under $40", closed_on: "2027-01-05", closed_at: null, sell_price: 55, why_sold: "no longer near the top", last_price: 55, profit_usd: 50, return_pct: 10, sp500_same_time_pct: 1, beat_sp500_by: 9, best_pct: null, worst_pct: null, random: false, result: "good", ...k });
const ROWS = [t("WIN"), t("LOSE", { sell_price: 45, return_pct: -10, profit_usd: -50, result: "bad", why_sold: "fell 20% from its high" }), t("HELD", { status: "open", result: "open", closed_on: null, sell_price: null, why_sold: null, return_pct: 2, profit_usd: 10 }),
  t("SPY 2027-12-17 C755/C820", { account: "options", strategy: "Double it: S&P 500 options", kind: "option", status: "open", result: "open", closed_on: null, sell_price: null, why_sold: null, sells_when: "The money doubles", return_pct: -3, profit_usd: -300 }),
  t("DAYT", { account: "day", strategy: "rebound", opened_at: "2026-12-29T15:00:00Z", closed_at: "2026-12-29T16:00:00Z", why_bought: "=cmd()", why_sold: 'Stop loss, "hit"', return_pct: -1, profit_usd: -10, result: "bad" }),
  t("DICE", { account: "day", strategy: "coin_flip", random: true, why_bought: "Coin flip" })];

async function open(list) {
  const saved = [];
  globalThis.URL.createObjectURL = (b) => { saved.push(b); return "blob:x"; };
  globalThis.URL.revokeObjectURL = () => {};
  const p = await run("trades.js", "2027-01-06T15:00:00Z", async (url) => ({ ok: true, status: 200, json: async () => String(url).includes("supabase.json") ? { url: "https://db", publishable_key: "k" } : String(url).includes("offset=0") ? list : [] }));
  for (const [k, h] of Object.entries(p.all())) assert.doesNotMatch(h, /undefined|NaN|Invalid Date|Infinity|null/, k);
  return { ...p, saved, set: (id, v) => { p.nodes[id].value = v; (p.nodes[id].onchange || p.nodes[id].oninput)(); return p.html("list"); } };
}

test("shows what was bought, why, and how it ended", async () => {
  const p = await open(ROWS), all = p.html("list");
  assert.match(all, /WIN.*Made money.*\+10\.00%.*Bought.*Dec 29, 2026 at \$50\.00.*Number 3 of 2,200\..*Sold.*Jan 5, 2027 at \$55\.00\. No longer near the top\./s);
  assert.match(all, /HELD.*Open.*Sells when:.*Closes under \$40/s);
  assert.match(all, /DAYT.*10:00.AM.*Stop loss/s);
  assert.doesNotMatch(all, /DICE/);                                  // the yardstick only shows when asked for
  assert.match(p.html("verdict"), /5 trades so far, 2 still open/);
  assert.match(p.html("ideas"), /Buy the rebound.*Day trades/s);
  assert.match(p.set("result", "bad"), /LOSE.*DAYT/s);
  assert.doesNotMatch(p.html("list"), /WIN/);
  assert.match(p.set("find", "20% from"), /LOSE/);
  assert.doesNotMatch(p.html("list"), /DAYT/);
  p.set("find", ""); p.set("result", "all");
  assert.match(p.set("part", "random"), /DICE/);
  p.done();
});

test("the download has every trade and column, and text can't run as a formula", async () => {
  const p = await open(ROWS);
  p.nodes["csv-all"].onclick(); p.nodes["json-all"].onclick();
  const lines = (await p.saved[0].text()).split("\r\n");
  assert.equal(lines.length, 7);
  assert.equal(lines[0], [...Object.keys(ROWS[0]), "filled_in"].join(","));
  assert.ok(lines[5].includes(",'=cmd(),") && lines[5].includes('"Stop loss, ""hit"""') && lines[2].includes(",-50,-10,"));
  assert.deepEqual(JSON.parse(await p.saved[1].text()), ROWS.map(r => ({ ...r, filled_in: false })));
  p.done();
});

test("an empty list does not break the page", async () => { const p = await open([]); assert.match(p.html("verdict"), /No trades yet/); assert.match(p.html("list"), /No trades match/); p.done(); });
