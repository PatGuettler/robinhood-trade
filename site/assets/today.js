import { nav, num, pct, tone, esc, table, shortTable, chartUrl, usd } from "./core.js";
import { rows, doc } from "./db.js";

nav("index.html");
const $ = (id) => document.getElementById(id);
const IDEAS = { momentum: ["Chase strength", "Buys stocks up 1.5% or more on heavy trading"], rebound: ["Buy the rebound", "Buys stocks down 2% or more that start climbing back"],
  breakout: ["Morning breakout", "Buys when a stock passes its first half hour high"], last_half_hour: ["Last half hour", "Buys index funds at 3:30 PM if the first half hour was up"],
  coin_flip: ["Coin flip", "Buys at random. The yardstick"] };
const BADGE = { testing: ["yellow", "Testing"], "worth a look": ["green", "✓ Passed"], "not working": ["red", "✗ Not working"], "not proven": ["gray", "Not proven"], yardstick: ["gray", "Yardstick"] };
const badge = (s) => `<span class="badge ${BADGE[s][0]}">${BADGE[s][1]}</span>`;
const price = (x) => x == null ? "—" : usd(x);
const time = (iso) => iso ? new Date(iso).toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) : "—";
const date = (d) => new Date(d.slice(0, 10) + "T12:00").toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" });
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const action = (href, who, what, why, mark) => `<a class="action" href="${href}"><div class="who">${esc(who)}</div><div class="do">${esc(what)}</div>${mark}<div class="why">${esc(why)}</div></a>`;
const colored = (x) => `<span class="${tone(x)}">${pct(x)}</span>`;
const FRESH_MIN = 15;     // after this long the price has moved on, so don't copy the trade

function savings(v) {
  const { trend: t, calendar: c } = v.signals, out = [t, c].filter(s => s.state === "cash").length;
  return action("shmita.html#alerts", "Long-term money", ["Stay in stocks", "Signals disagree", "Move to T-bills or cash"][out],
    `Trend alarm: ${t.state}. Shmita plan: ${c.state}. You get an email if this changes.`,
    `<span class="badge ${["green", "yellow", "red"][out]}">${["Both say stocks", "One says cash", "Both say cash"][out]}</span>`);
}

function bot(e) {
  const s = e.swing;
  if (s) {
    const gain = (s.value / s.from - 1) * 100, buy = s.watch.filter(w => w.order), sell = s.holding.filter(h => h.selling);
    return action("bot.html", "The 10% plan", `Owns ${s.holding.length} stock${s.holding.length === 1 ? "" : "s"}, ${usd(s.value)}`,
      `${s.history.length ? `${gain >= 0 ? "Up" : "Down"} ${Math.abs(gain).toFixed(1)}% with pretend money.` : "Pretend money. The first buys are at the next open."} ${buy.length ? `Closest to a buy price: ${buy.slice(0, 3).map(w => w.ticker).join(", ")}. ` : ""}${sell.length ? `Cutting ${sell.map(h => h.ticker).join(", ")} at the next open. ` : ""}Tap for every buy and sell price.`,
      `<span class="badge ${buy.length || sell.length ? "yellow" : "green"}">${buy.length || sell.length ? "Orders" : "No orders"}</span>`);
  }
  const list = Object.values(e.picks), main = e.boost?.next, buying = (main ? 1 : 0) + list.reduce((a, p) => a + (p.changing ? p.rows.filter(r => r.new).length : 0), 0), selling = (main ? e.boost.holding.length : 0) + list.reduce((a, p) => a + p.exits.length, 0), own = list.reduce((a, p) => a + p.rows.filter(r => !r.new).length + p.exits.length, 0);
  const next = [buying ? `buys ${buying}` : "", selling ? `sells ${selling}` : ""].filter(Boolean).join(" and ");
  return action("bot.html", "What the bot owns", `3x fund test: ${e.boost ? e.boost.holding.map(h => h.name).join(", ") || `buying ${e.boost.next?.buy.name || "soon"}` : "S&P 500 fund"}`,
    `${e.boost ? `Goal: double in a year. ${usd(e.value)} of ${usd(e.boost.goal.target)}. ` : ""}Practice picks: owns ${own}. ${next ? `After the ${date(e.as_of)} close it decided: ${next} at the next open.` : "No orders waiting."} Tap for every stock, order and past trade.`, `<span class="badge ${next ? "yellow" : "green"}">${next ? "Orders" : "No orders"}</span>`);
}

function signsRow(v) {
  const on = v.signs.filter(s => s.verdict === "held up" && s.now), now = v.quarters.findIndex(q => q.now), q = v.quarters[(now + 1) % 16], buy = v.buys.find(b => b.active && b.luck_pct < 5);
  return action("shmita.html#signs", "Other market signs", on.length ? `Careful: ${on.map(s => s.name).join(", ")}` : buy ? "Good season for stocks" : "Nothing special",
    `${on.length ? "" : "None of the sell signs that held up is active. "}Next quarter has gone up ${q.up} of ${q.times} times in this part of the election cycle.`, `<span class="badge ${on.length ? "red" : "green"}">${on.length} of ${v.signs.filter(s => s.verdict === "held up").length} active</span>`);
}

function shmita(s) {
  const day = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const n = (x) => Math.round(x).toLocaleString("en-US"), peak = new Date(s.outlook.danger_from + "T12:00").toLocaleDateString("en-US", { month: "long", year: "numeric" });
  const [what, why, color, label] = { before: [s.sign_on ? "Warning signs triggered" : "Keep your stocks", `Checked every day. Both sell signs trigger below ${n(s.sell_below)}; the S&P 500 is at ${n(s.price)}. A crash is most likely from ${peak}, going by past cycles.`, s.sign_on ? "yellow" : "green", s.sign_on ? "Warning, not a sell" : "No sell-off signal"],
    watching: ["Keep, but watch", `Sell if the S&P 500 closes below ${n(s.sell_below)}. It is at ${n(s.price)}.`, "yellow", "Watching for signs"],
    out: ["Be in T-bills or cash", `Buy back if the S&P 500 closes above ${n(s.buy_above)}. It is at ${n(s.price)}.`, "red", "Sell signs triggered"] }[s.phase];
  return action("shmita.html", "Shmita", what, why, `<span class="badge ${color}">${label}</span>`);
}

function autopilot(card, state) {
  const held = Object.entries(state.sleeves).filter(([k]) => k !== "benchmark").flatMap(([, s]) => Object.keys(s.pos)), names = [...new Set(held.map(t => t === "BIL" ? "T-bills" : t))];
  const proven = card.verdict === "Working";
  return action("fund.html", "Autopilot bot", proven ? "Worth copying small" : "Watch, don't copy yet",
    `It holds ${names.length ? names.join(", ") : "only cash"}. ${card.explanation}`,
    `<span class="badge ${proven ? "green" : card.verdict === "Not working" ? "red" : "yellow"}">${esc(card.verdict)}</span>`);
}

function crowd(now, score) {
  const top = [...now].filter(r => num(r.buzz)).sort((a, b) => num(b.buzz) - num(a.buzz)).slice(0, 3).map(r => r.ticker);
  const passed = score.some(s => s.status === "worth a look"), days = Math.max(0, ...score.map(s => s.days));
  return action("crowd.html", "Boomers", passed ? "The crowd is worth a look" : "Just watch", `Sudden talk about ${top.join(", ") || "nothing special"} on Reddit. ${passed ? "" : `Day ${days} of 60 in testing whether the crowd is ever right.`}`,
    passed ? badge("worth a look") : badge("testing"));
}

function dayTrades(score) {
  const ideas = score.filter(s => s.strategy !== "coin_flip"), good = ideas.filter(s => s.status === "worth a look");
  const days = Math.max(0, ...ideas.map(s => s.days));
  if (good.length) return action("#buy-card", "Day trades", "Look below for buys", `${good.map(s => IDEAS[s.strategy][0]).join(" and ")} passed the test.`, badge("worth a look"));
  return days < 60
    ? action("#score", "Day trades", "Don't buy", `Collecting evidence: day ${days} of 60. No idea has proved itself yet.`, badge("testing"))
    : action("#score", "Day trades", "Don't buy", `No idea has passed after ${days} days.`, badge("not proven"));
}

function buys(score, trades, day) {
  const good = new Set(score.filter(s => s.status === "worth a look").map(s => s.strategy));
  $("buy-card").hidden = !good.size;
  if (!good.size) return;
  const now = trades.filter(t => t.day === day && t.status === "open" && good.has(t.strategy) && Date.now() - new Date(t.bought_at) < FRESH_MIN * 6e4);
  $("buy").innerHTML = table([
    { label: "Buy", html: t => `<a class="ticker" href="${chartUrl(t.ticker)}">${esc(t.ticker)}</a>` },
    { label: "Pay no more than", num: 1, get: t => price(num(t.buy_price) * 1.002) }, { label: "Sell if it reaches", num: 1, get: t => price(t.target_price) },
    { label: "Sell if it falls to", num: 1, get: t => price(t.stop_price) }, { label: "Otherwise sell by", get: () => "3:55 PM New York" }, { label: "Why", cls: () => "wrap", get: t => t.why_bought },
  ], now, "Nothing to buy this minute. Keep this page open; it checks again every minute.") +
    `<p class="muted">In your broker: buy with a limit order at the price above, then add the two sell prices as a "one cancels the other" order. Start small. Past results can stop working. Buys disappear after ${FRESH_MIN} minutes because the price has moved on.</p>`;
}

async function breakdown(all) {
  const name = $("idea").value, mine = all.filter(b => b.strategy === name), n = mine.filter(b => b.topic === "Time bought").reduce((a, b) => a + b.trades, 0);
  $("breakdown").innerHTML = (n < 100 ? `<p class="muted">Only ${n} finished trade${n === 1 ? "" : "s"} so far. Until there are hundreds, differences here are mostly luck.</p>` : "") + table([
    { label: "", cls: () => "wrap", html: b => `${esc(b.bucket.replace(/^\d\. /, ""))}<div class="small muted">${esc(b.topic)}</div>` }, { label: "Trades", num: 1, get: b => b.trades },
    { label: "Made money", num: 1, get: b => `${Math.round(num(b.win_pct))}%` }, { label: "Average trade", num: 1, html: b => colored(b.avg_pct) },
  ], mine, "No finished trades yet.");
}

async function main() {
  const [signals, card, state, score, ticks, latest, parts, talk, talkScore, brain, signsNow] = await Promise.all([doc("signals"), doc("fund_summary"), doc("fund_state"),
    rows("day_trade_score", "", "strategy"), rows("market_ticks", `at=gte.${new Date(Date.now() - 6 * 864e5).toISOString()}`, "at"),
    rows("day_trades", `day=gte.${new Date(Date.now() - 6 * 864e5).toISOString().slice(0, 10)}`, "bought_at.desc,strategy,ticker"), rows("day_trade_breakdown", "", "strategy,topic.desc,bucket"),
    rows("crowd_now", "", "ticker").catch(() => []), rows("crowd_score", "", "topic,bucket").catch(() => []), doc("engine").catch(() => null), doc("movers").catch(() => null)]);
  $("error").innerHTML = "";
  $("actions").innerHTML = (brain ? bot(brain) : "") + (signals ? savings(signals) : "") + (signals?.shmita ? shmita(signals.shmita) : "") + (signsNow ? signsRow(signsNow) : "") + (card && state ? autopilot(card, state) : "") + dayTrades(score) + (talk.length ? crowd(talk, talkScore) : "");

  const t = ticks.at(-1);
  if (t) {
    const old = (Date.now() - new Date(t.at)) / 6e4, live = old < 12, today = latest.filter(x => x.day === t.day);
    $("kpis").innerHTML = kpi("S&P 500 today", pct(t.spy_change_pct), `SPY ${price(t.spy)}`, tone(t.spy_change_pct)) +
      kpi("Stocks going up", `${Math.round(num(t.stocks_up_pct))}%`, `of the ${t.answered} being watched`) +
      kpi("Fear level (VIX)", num(t.vix) ? num(t.vix).toFixed(1) : "—", num(t.vix) < 15 ? "calm" : num(t.vix) < 25 ? "normal" : "high") +
      kpi("Watcher", live ? "On" : "Resting", `${live ? "checks every 5 minutes, last" : "last check"} ${live ? "" : date(t.day) + ", "}${time(t.at)} New York`);
    $("trades-day").textContent = `${date(t.day)}, New York time`;
    buys(score, latest, t.day);
    const more = $("trades").querySelector("details")?.open;            // keep it open when the page refreshes itself
    $("trades").innerHTML = shortTable([
      { label: "Stock", cls: () => "wrap", html: r => `<a class="ticker" href="${chartUrl(r.ticker)}">${esc(r.ticker)}</a><div class="small muted">${esc(IDEAS[r.strategy][0])}${r.strategy === "coin_flip" ? "" : `: ${esc(r.why_bought)}`}</div>` },
      { label: "Bought", num: 1, html: r => `${price(r.buy_price)}<div class="small muted">${time(r.bought_at)}</div>` },
      { label: "Sold", num: 1, html: r => r.status === "open" ? `${price(r.last_price)}<div class="small muted">holding</div>` : `${price(r.sell_price)}<div class="small muted">${r.why_sold === "End of day" ? time(r.sold_at) : esc(r.why_sold)}</div>` },
      { label: "Result", num: 1, html: r => colored(r.status === "open" ? (num(r.last_price) / num(r.buy_price) - 1) * 100 : r.return_pct) },
    ], today, 6, "None yet today.");
    if (more) $("trades").querySelector("details").open = true;
  } else {
    $("kpis").innerHTML = kpi("Watcher", "Starting", "first check at 9:35 AM New York on the next market day");
    $("trades").innerHTML = `<p class="empty">Nothing yet.</p>`;
  }

  const order = Object.keys(IDEAS), by = Object.fromEntries(score.map(s => [s.strategy, s]));
  $("score").innerHTML = table([
    { label: "Idea", cls: () => "wrap", html: s => `<b>${esc(IDEAS[s.strategy][0])}</b><div class="muted">${esc(IDEAS[s.strategy][1])}</div>` },
    { label: "Verdict", html: s => badge(s.status) },
    { label: "Evidence", html: s => `${s.days} of 60 days<div class="meter"><i style="width:${Math.min(100, s.days / 60 * 100)}%"></i></div>` },
    { label: "Trades", num: 1, get: s => s.trades }, { label: "Made money", num: 1, get: s => s.trades ? `${Math.round(s.wins / s.trades * 100)}%` : "—" },
    { label: "Average trade", num: 1, html: s => colored(s.avg_pct) }, { label: "vs S&P 500", num: 1, html: s => colored(s.avg_beat_spy) },
  ], order.map(k => by[k] || { strategy: k, status: k === "coin_flip" ? "yardstick" : "testing", days: 0, trades: 0 }));

  if (!$("idea").options.length) {
    $("idea").innerHTML = order.map(k => `<option value="${k}">${esc(IDEAS[k][0])}</option>`).join("");
    $("idea").addEventListener("change", () => breakdown(main.parts));
  }
  main.parts = parts;
  breakdown(parts);
}

const go = () => main().catch(e => { $("error").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(e.message)}). The other pages still work.</div>`; });
go();
setInterval(() => { if (!document.hidden) go(); }, 60000);
