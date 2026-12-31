import { nav, num, usd, pct, tone, esc, shortTable, table } from "./core.js";
import { doc, rows } from "./db.js";

nav("crowd.html");
const $ = (id) => document.getElementById(id);
const MOOD = { up: ["green", "▲ Up"], down: ["red", "▼ Down"], split: ["yellow", "Split"], quiet: ["gray", "Unclear"] };
const REASON = { tip: "Tips", fear: "Fear", vibe: "Vibe" };
const STATUS = { testing: ["yellow", "Testing"], "worth a look": ["green", "✓ Passed"], "not working": ["red", "✗ Not working"], "not proven": ["gray", "Not proven"] };
const FORENSIC = {
  BAD_DATA_RETAIL_TRAP: ["red", "⚠ Bad-data trap"],
  PRO_EXIT_LIQUIDITY: ["amber", "⚠ Pros selling into crowd"],
  QUIET_BROKER_ACCUMULATION: ["cyan", "✓ Quiet broker buy"],
  PRO_CONFIRMED_CATALYST: ["green", "✓ Broker-backed"],
  RETAIL_PANIC_PRO_ABSORPTION: ["cyan", "Pro bid into fear"],
  CONFIRMED_RISK_OFF: ["red", "Both selling"],
  BALANCED_PARTICIPATION: ["gray", "Mixed flow"],
};

const badge = ([c, t]) => `<span class="badge ${c}">${t}</span>`;
const colored = (x) => `<span class="${tone(x)}">${pct(x)}</span>`;
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const stock = (r) => `<a class="ticker" href="https://stocktwits.com/symbol/${encodeURIComponent(r.ticker)}" target="_blank" rel="noopener noreferrer">${esc(r.ticker)}</a>`;
const sum = (list, k) => list.reduce((a, r) => a + (num(r[k]) || 0), 0);
const when = (iso) => new Date(iso).toLocaleString("en-US", { timeZone: "America/New_York", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

const moodOf = (bull, bear) => bull + bear < 8 ? "quiet" : bull / (bull + bear) >= 0.75 ? "up" : bull / (bull + bear) <= 0.45 ? "down" : "split";

const SAYS = { up: "up", down: "down", split: "split", quiet: "unclear" };
const wsbMood = (comments, score) => comments < 5 || score == null || Math.abs(score) < 0.05 ? null : score > 0 ? "up" : "down";      // as in the crowd function
const both = (st, rd) => !rd || st === "split" ? st : st === "quiet" ? rd : st === rd ? rd : "split";
const votes = (st, rd, comments) => `<div class="small muted">StockTwits: ${SAYS[st]}<br>Reddit: ${rd ? SAYS[rd] : num(comments) ? "unclear" : "no data"}</div>`;

// Tips, fear and vibes as three labelled bars, so it never relies on color alone.
const mix = (r) => num(r.messages) ? `<div class="mix">${Object.keys(REASON).map(k => { const p = Math.round(num(r[k]) / num(r.messages) * 100); return `<span>${REASON[k]}</span><i><b class="${k}" style="width:${p}%"></b></i><em>${p}%</em>`; }).join("")}</div>` : "—";

const ago = (iso) => { const m = Math.max(0, Math.round((Date.now() - new Date(iso)) / 6e4)); return m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} hr ago` : `${Math.round(m / 1440)} day${m < 2160 ? "" : "s"} ago`; };
const safe = (u) => /^https:\/\//.test(u) ? esc(u) : "#";
const TAG = { Bullish: ["green", "▲ Says up"], Bearish: ["red", "▼ Says down"] };

// What people wrote about one stock. Reddit does not let programs read its posts, so those open on Reddit.
function drawPosts(now, posts) {
  const t = $("post-stock").value, from = $("post-source").value, r = now.find(x => x.ticker === t), q = encodeURIComponent(t);
  if (!r) return;
  const list = posts.map(p => ({ ...p, text: p.text.replace(/@\w+/g, "").trim() })).filter(p => p.text.replace(/\$[A-Z.]+/g, "").trim().length >= 8 && p.ticker === t && (!from || p.source === from)).sort((a, b) => a.posted_at < b.posted_at ? 1 : -1);
  const go = (u, l) => `<a class="btn" href="${u}" target="_blank" rel="noopener noreferrer">${l}</a>`;
  $("reddit").innerHTML = `<p><b>Reddit: ${num(r.mentions) ? `${r.mentions} posts and comments` : "no posts counted"} in the last day.</b> ${Object.keys(r.reddit_groups || {}).length ? `${Object.entries(r.reddit_groups).sort((a, b) => b[1] - a[1]).map(([g, n]) => `${esc(g)}: ${num(n)}`).join(", ")}. ` : ""}${num(r.reddit_comments) ? `On WallStreetBets the mood is <b>${r.reddit_mood === "up" ? "hopeful" : r.reddit_mood === "down" ? "gloomy" : "unclear"}</b>, from ${r.reddit_comments} comments today. ` : ""}Reddit doesn't let other sites show its posts, so these open Reddit:</p>
    <div class="btn-row">${go(`https://www.reddit.com/r/wallstreetbets/search/?q=${q}&restrict_sr=1&sort=new`, "WallStreetBets")}${go(`https://www.reddit.com/r/stocks/search/?q=${q}&restrict_sr=1&sort=new`, "r/stocks")}${go(`https://www.reddit.com/search/?q=${q}%20stock&sort=new`, "All of Reddit")}</div>`;
  const item = (p) => `<a class="post" href="${safe(p.link)}" target="_blank" rel="noopener noreferrer"><div class="small muted">${esc(p.source === "News" ? p.tag || "News" : p.source)} · ${ago(p.posted_at)} ${TAG[p.tag] ? badge(TAG[p.tag]) : ""}${REASON[p.kind] ? ` ${badge(["gray", p.kind === "tip" ? "Tip" : REASON[p.kind]])}` : ""}</div><div>${esc(p.text)}</div></a>`;
  $("posts").innerHTML = list.length ? list.slice(0, 6).map(item).join("") + (list.length > 6 ? `<details class="rest"><summary class="muted">Show ${list.length - 6} more</summary>${list.slice(6).map(item).join("")}</details>` : "")
    : `<p class="empty">${posts.length ? "Nothing from here in the last check." : "Posts arrive with the next check."}</p>`;
}

// Every place the bot reads, what it is used for, and whether it answered lately.
const SOURCES = [["StockTwits", "Posts about each stock, many marked up or down by their writers", "Decides the mood"], ["Reddit mood", "How hopeful WallStreetBets comments sound, from Tradestie", "Decides the mood"],
  ["Reddit", "How often each stock is named in WallStreetBets, r/stocks, r/investing and more, from ApeWisdom"], ["TradingView", "Trade ideas its members publish"], ["Seeking Alpha", "Articles by its writers"], ["Yahoo", "The stocks people look up most"],
  ["4chan", "How often each stock is named, from ApeWisdom"], ["Bluesky", "Posts that name a stock"], ["Motley Fool", "Its public message board"], ["Hacker News", "Comments about stocks, mostly by tech workers"], ["Elite Trader", "A forum for people who trade for themselves"],
  ["Mastodon", "Posts that name a stock"], ["News", "Yahoo Finance headlines, only to read"]];
function drawSources(seen) {
  const by = new Map(seen.map(s => [s.source, s]));
  $("sources").innerHTML = shortTable([
    { label: "Place", cls: () => "wrap", html: ([k, what, job]) => `<b>${k === "Reddit mood" ? "Reddit's mood" : esc(k)}</b> ${job ? badge(["green", job]) : ""}<div class="small muted">${esc(what)}</div>` },
    { label: "Posts in a day", num: 1, html: ([k]) => by.get(k)?.posts != null ? num(by.get(k).posts).toLocaleString("en-US") : "—" },
    { label: "Last answer", num: 1, html: ([k]) => by.has(k) ? ago(by.get(k).last_ok) : "waiting" },
  ], SOURCES, 6);
}

// The pretend account that only follows the crowd.
function drawAccount(trades, days) {
  const open = trades.filter(t => t.status === "open"), done = trades.filter(t => t.status === "closed"), total = 100000 + sum(trades, "profit_usd"), won = done.filter(t => num(t.return_pct) > 0).length;
  const gain = total / 1000 - 100;
  $("account").innerHTML = `<div class="total">${usd(total)}</div><p><span class="${tone(gain)}">${pct(gain)}</span> since the trial began on Dec 22. <a href="bot.html">See how the five bots rank</a></p>` + (!trades.length ? `<p>It buys for the first time at the next check while the market is open.</p>` :
    `<p>Owns <b>${open.length}</b> of 10 at most${open.length ? `: ${open.map(t => `${esc(t.ticker)} (${colored(t.return_pct)})`).join(", ")}` : ""}. ${done.length ? `${done.length} sold, ${won} for a profit.` : "Nothing sold yet."}</p>`);
}

// Comments a day about one stock on WallStreetBets over the past year, colored by their mood.
const HUE = { up: "#3f8ae0", down: "#e0484d", flat: "#7d838c" }, FEEL = { up: "Hopeful", down: "Gloomy", flat: "Unclear" };
let asked = 0;
async function drawHistory(t) {
  const n = ++asked, day = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const from = Date.now() - 365 * 864e5, list = await rows("reddit_days", `ticker=eq.${encodeURIComponent(t)}&day=gte.${new Date(from).toISOString().slice(0, 10)}`, "day").catch(() => []);
  if (n !== asked) return;
  if (!list.length) { $("history").innerHTML = `<p class="empty">${esc(t)} was not among WallStreetBets' 50 most discussed stocks in the past year.</p>`; return; }
  const W = 720, H = 150, top = Math.max(...list.map(r => r.comments), 5), x = (d) => (new Date(d) - from) / (365 * 864e5) * (W - 6), mood = (r) => wsbMood(r.comments, r.score) || "flat", busy = list.reduce((a, r) => r.comments > a.comments ? r : a);
  const count = (m) => list.filter(r => mood(r) === m).length;
  $("history").innerHTML = `<p><b>${esc(t)}: on the list ${list.length} days in the past year.</b> Busiest: ${day(busy.day)}, with ${busy.comments} comments.</p>
    <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" class="hist" role="img" aria-label="Comments a day about ${esc(t)} on WallStreetBets"><line x1="0" x2="${W}" y1="${H - 1}" y2="${H - 1}" stroke="var(--border)"/>
    ${list.map(r => { const h = Math.max(2, r.comments / top * (H - 8)); return `<rect x="${x(r.day).toFixed(1)}" y="${(H - 1 - h).toFixed(1)}" width="2.4" height="${h.toFixed(1)}" rx="1" fill="${HUE[mood(r)]}"><title>${day(r.day)}: ${r.comments} comments, ${FEEL[mood(r)].toLowerCase()}</title></rect>`; }).join("")}</svg>
    <div class="hist-x small muted"><span>${day(new Date(from).toISOString().slice(0, 10))}</span><span>Today</span></div>
    <div class="hist-key small">${Object.keys(HUE).map(m => `<span><i style="background:${HUE[m]}"></i>${FEEL[m]}: ${count(m)} days</span>`).join("")}</div>
    <details class="rest"><summary>Show the latest days as a table</summary>${table([{ label: "Day", get: r => day(r.day) }, { label: "Comments", num: 1, get: r => r.comments }, { label: "Mood", get: r => FEEL[mood(r)] }], [...list].reverse().slice(0, 20))}</details>`;
}

let FMAP = new Map();
let CALLMAP = new Map();

function forensicCell(ticker) {
  const f = FMAP.get(ticker);
  if (!f) return `<span class="muted">—</span>`;
  const tag = FORENSIC[f.forensic_regime] || ["gray", "Mixed"];
  const trf = f.finra_trf?.trf_off_exchange_pct;
  const oc = f.session_clock?.open_to_close_ratio;
  return `${badge(tag)}<div class="small muted">Bad-data ${f.retail_bad_data_score.toFixed(0)} · Pro ${f.pro_conviction_score.toFixed(0)}${trf != null ? ` · ${trf.toFixed(0)}% off-exch` : ""}${oc != null ? ` · ${oc.toFixed(1)}x open/close` : ""}</div>`;
}

// Past calls show the verdict recorded on the evening of the call, never today's (no hindsight).
function callCell(c) {
  const a = CALLMAP.get(`${c.day}|${c.ticker}`);
  if (!a || a.forensic_regime === "UNSCORED") return `<span class="muted">not checked that day</span>`;
  const tag = FORENSIC[a.forensic_regime] || ["gray", "Mixed"];
  const sc = (v) => (v == null ? "—" : Number(v).toFixed(0));
  return `${badge(tag)}<div class="small muted">Bad-data ${sc(a.retail_bad_data_score)} · Pro ${sc(a.pro_conviction_score)}${a.trf_off_exchange_pct != null ? ` · ${Number(a.trf_off_exchange_pct).toFixed(0)}% off-exch` : ""}</div>`;
}

async function loadForensics() {
  const [cloudF, localR] = await Promise.all([
    doc("forensics").catch(() => null),
    fetch("research.json", { cache: "no-store" }).then(r => r.ok ? r.json() : null).catch(() => null),
  ]);
  const bundledF = localR?.retail_vs_pro_forensics || null;
  if (cloudF && (!bundledF || (cloudF.as_of || "") >= (bundledF.as_of || ""))) return cloudF;
  return bundledF;
}

function draw(now) {
  const v = $("show").value, by = (k) => [...now].sort((a, b) => (num(b[k]) || 0) - (num(a[k]) || 0));
  let list;
  if (v === "traps") {
    list = [...now]
      .filter(r => ["BAD_DATA_RETAIL_TRAP", "PRO_EXIT_LIQUIDITY"].includes(FMAP.get(r.ticker)?.forensic_regime))
      .sort((a, b) => (FMAP.get(b.ticker)?.retail_bad_data_score || 0) - (FMAP.get(a.ticker)?.retail_bad_data_score || 0));
  } else if (v === "pro") {
    list = [...now]
      .filter(r => ["QUIET_BROKER_ACCUMULATION", "PRO_CONFIRMED_CATALYST", "RETAIL_PANIC_PRO_ABSORPTION"].includes(FMAP.get(r.ticker)?.forensic_regime))
      .sort((a, b) => (FMAP.get(b.ticker)?.pro_conviction_score || 0) - (FMAP.get(a.ticker)?.pro_conviction_score || 0));
  } else {
    list = v === "buzz" || v === "mentions" ? by(v) : by("mentions").filter(r => v === "up" || v === "down" ? r.mood === v : r.reason === v);
  }
  $("stocks").innerHTML = shortTable([
    { label: "Stock", cls: () => "wrap", html: r => `${stock(r)}<div class="small muted">${r.mentions} posts${num(r.buzz) ? `, <span class="${num(r.buzz) >= 3 ? "pos" : ""}">${num(r.buzz).toFixed(1)}x usual</span>` : ""}${r.places?.length ? `<br>On ${r.places.map(esc).join(", ")}` : ""}</div><button class="link" data-posts="${esc(r.ticker)}">Read posts</button>` },
    { label: "People say", html: r => badge(MOOD[r.mood]) + votes(moodOf(num(r.bull) || 0, num(r.bear) || 0), r.reddit_mood, r.reddit_comments) },
    { label: "Based on", html: mix },
    { label: "Brokers vs. Crowd", cls: () => "wrap", html: r => forensicCell(r.ticker) },
    { label: "Price today", num: 1, html: r => colored(r.change_pct) },
  ], list, 8, "None matching this filter right now.");
}

function renderForensicsCard(forensics) {
  const host = $("forensics-highlights");
  if (!forensics?.tickers?.length) {
    host.innerHTML = `<p class="empty">Forensic broker comparison will appear after the next research scan.</p>`;
    return;
  }
  const interesting = forensics.tickers.filter(
    r => r.forensic_regime !== "BALANCED_PARTICIPATION" || r.social?.reddit_buzz_x >= 2.0
  );
  host.innerHTML = shortTable([
    { label: "Stock", html: r => `<b>${esc(r.ticker)}</b> <span class="muted">$${num(r.price).toFixed(2)}</span>` },
    { label: "Verdict", html: r => badge(FORENSIC[r.forensic_regime] || ["gray", r.forensic_regime]) },
    { label: "Bad-Data / Pro", num: 1, html: r => `<span class="${r.retail_bad_data_score >= 55 ? "neg" : ""}">${r.retail_bad_data_score.toFixed(0)}</span> / <span class="${r.pro_conviction_score >= 55 ? "pos" : ""}">${r.pro_conviction_score.toFixed(0)}</span>` },
    { label: "Off-Exch TRF", num: 1, get: r => `${r.finra_trf.trf_off_exchange_pct.toFixed(1)}% (${r.finra_trf.short_exempt_pct.toFixed(2)}% ex)` },
    { label: "Open / Close 30m", num: 1, get: r => `${r.session_clock.open_to_close_ratio.toFixed(2)}x` },
    { label: "Why (Microstructure Evidence)", cls: () => "wrap", html: r => esc((r.evidence || []).slice(0, 2).join(" · ") || "Balanced lit & off-exchange participation") },
  ], interesting.length ? interesting : forensics.tickers, 8);
}

async function main() {
  const [now, score, calls, forensics, posts, trades, account, seen] = await Promise.all([
    rows("crowd_now", "", "ticker"),
    rows("crowd_score", "", "topic,bucket.desc"),
    rows("crowd_calls", `day=gte.${new Date(Date.now() - 21 * 864e5).toISOString().slice(0, 10)}`, "day.desc,buzz.desc,ticker"),
    loadForensics(),
    rows("crowd_posts", "", "posted_at.desc").catch(() => []),
    rows("crowd_trades", "", "bought_at.desc,ticker").catch(() => []),
    rows("crowd_days", "", "day").catch(() => []),
    rows("crowd_listening", "", "source").catch(() => []),
  ]);
  if (forensics?.tickers) {
    FMAP = new Map(forensics.tickers.map(t => [t.ticker, t]));
    CALLMAP = new Map((forensics.audited_crowd_calls || []).map(a => [`${a.day}|${a.ticker}`, a]));
  }
  renderForensicsCard(forensics);
  drawAccount(trades, account);
  drawSources(seen);

  const passed = score.filter(s => s.status === "worth a look"), days = Math.max(0, ...score.map(s => s.days));
  $("verdict").innerHTML = passed.length ? `<div class="notice ok"><b>The crowd has passed the test on: ${passed.map(s => esc(s.bucket)).join(", ")}.</b> Worth a small try, not a promise.</div>`
    : `<div class="notice warn"><b>Don't buy because of this yet.</b> Day ${days} of 60 in finding out whether the crowd is ever right. People also hype stocks they want to sell to you.</div>`;
  if (!now.length) { $("stocks").innerHTML = `<p class="empty">The first check has not run yet.</p>`; return; }
  $("sub").textContent += ` Last: ${when(now[0].at)} New York.`;

  const trapCount = now.filter(r => ["BAD_DATA_RETAIL_TRAP", "PRO_EXIT_LIQUIDITY"].includes(FMAP.get(r.ticker)?.forensic_regime)).length;
  const bull = sum(now, "bull"), bear = sum(now, "bear"), top = [...now].sort((a, b) => (num(b.buzz) || 0) - (num(a.buzz) || 0))[0], loud = [...now].sort((a, b) => b.mentions - a.mentions)[0];
  $("kpis").innerHTML = kpi("Crowd mood", bull + bear ? `${Math.round(bull / (bull + bear) * 100)}% positive` : "—", "of tagged posts. This crowd is usually positive") +
    kpi("Biggest surge", top.ticker, `${num(top.buzz).toFixed(1)}x its usual talk`) +
    kpi("Most talked about", loud.ticker, `${loud.mentions} Reddit posts in a day`) +
    kpi("Bad-data traps now", String(trapCount), "crowd surges lacking broker/lit backing", trapCount > 0 ? "neg" : "");

  const groups = Object.values(now.reduce((a, r) => { (a[r.theme] ||= { theme: r.theme, list: [] }).list.push(r); return a; }, {})).map(g => {
    const t = Object.fromEntries(["mentions", "messages", "bull", "bear", "tip", "fear", "vibe"].map(k => [k, sum(g.list, k)]));
    const said = g.list.filter(r => num(r.reddit_comments)), comments = sum(said, "reddit_comments"), rd = wsbMood(comments, comments ? said.reduce((a, r) => a + num(r.reddit_score) * num(r.reddit_comments), 0) / comments : null), st = moodOf(t.bull, t.bear);
    return { ...g, ...t, comments, rd, st, mood: both(st, rd), change: sum(g.list, "change_pct") / g.list.length };
  }).filter(g => g.theme !== "Other").sort((a, b) => b.mentions - a.mentions || b.messages - a.messages);
  $("themes").innerHTML = shortTable([
    { label: "Group", cls: () => "wrap", html: g => `<b>${esc(g.theme)}</b><div class="small muted">${g.list.slice(0, 5).map(r => esc(r.ticker)).join(", ")}${g.list.length > 5 ? "…" : ""}<br>${g.mentions} posts</div>` },
    { label: "People say", html: g => badge(MOOD[g.mood]) + votes(g.st, g.rd, g.comments) },
    { label: "Based on", html: mix },
    { label: "Price today", num: 1, html: g => colored(g.change) },
  ], groups, 6);

  draw(now);
  $("show").addEventListener("change", () => draw(now));

  const order = [...now].sort((a, b) => b.mentions - a.mentions || (a.ticker < b.ticker ? -1 : 1));
  $("post-stock").innerHTML = order.map(r => `<option value="${esc(r.ticker)}">${esc(r.ticker)}${r.name ? `, ${esc(r.name)}` : ""}</option>`).join("");
  $("post-stock").value = order[0].ticker;
  for (const id of ["post-stock", "post-source"]) $(id).addEventListener("change", () => { drawPosts(now, posts); if (id === "post-stock") drawHistory($(id).value); });
  $("stocks").addEventListener("click", (e) => {
    const t = e.target.closest?.("[data-posts]")?.dataset.posts;
    if (!t) return;
    $("post-stock").value = t; $("post-source").value = "";
    drawPosts(now, posts);
    drawHistory(t);
    $("posts-card").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  drawPosts(now, posts);
  drawHistory(order[0].ticker);

  const names = { up: "Crowd said up", down: "Crowd said down", tip: "Mostly tips", fear: "Mostly fear", vibe: "Mostly a vibe", unclear: "No clear reason", both: "StockTwits and Reddit agreed", StockTwits: "StockTwits alone", Reddit: "Reddit alone" };
  $("score").innerHTML = table([
    { label: "", get: s => names[s.bucket] }, { label: "Verdict", html: s => badge(STATUS[s.status]) }, { label: "Evidence", get: s => `${s.days} of 60 days` }, { label: "Calls", num: 1, get: s => s.calls },
    { label: "Right", num: 1, get: s => `${Math.round(num(s.right_pct))}%` }, { label: "Next day vs S&P 500", num: 1, html: s => colored(s.beat_spy_1d) }, { label: "5 days vs S&P 500", num: 1, html: s => colored(s.beat_spy_5d) },
  ], score, "No results yet. The first ones come the evening after the first call.");
  $("calls").innerHTML = table([
    { label: "Day", get: c => new Date(c.day + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }) },
    { label: "Stock", html: stock },
    { label: "Crowd said", html: c => badge(MOOD[c.direction]) },
    { label: "Who said so", get: c => c.basis === "both" ? "Both" : c.basis || "StockTwits" },
    { label: "Mostly", get: c => REASON[c.reason] || "—" },
    { label: "Surge", num: 1, get: c => `${num(c.buzz).toFixed(1)}x` },
    { label: "Broker check", cls: () => "wrap", html: callCell },
    { label: "Next day vs S&P 500", num: 1, html: c => c.beat_spy_1d == null ? "waiting" : colored(c.beat_spy_1d) },
    { label: "5 days vs S&P 500", num: 1, html: c => c.beat_spy_5d == null ? "waiting" : colored(c.beat_spy_5d) },
  ], calls.slice(0, 40), "None yet. Calls are only made when a surge has a clear mood.");
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(e.message)}).</div>`; });
