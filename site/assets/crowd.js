import { nav, num, pct, tone, esc, table } from "./core.js";
import { rows } from "./db.js";

nav("crowd.html");
const $ = (id) => document.getElementById(id);
const MOOD = { up: ["green", "▲ Up"], down: ["red", "▼ Down"], split: ["yellow", "Split"], quiet: ["gray", "Not enough posts"] };
const REASON = { tip: "Tips", fear: "Fear", vibe: "Vibe" };
const STATUS = { testing: ["yellow", "Testing"], "worth a look": ["green", "✓ Passed"], "not working": ["red", "✗ Not working"], "not proven": ["gray", "Not proven"] };
const badge = ([c, t]) => `<span class="badge ${c}">${t}</span>`;
const colored = (x) => `<span class="${tone(x)}">${pct(x)}</span>`;
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const stock = (r) => `<a class="ticker" href="https://stocktwits.com/symbol/${encodeURIComponent(r.ticker)}" target="_blank" rel="noopener noreferrer">${esc(r.ticker)}</a>`;
const sum = (list, k) => list.reduce((a, r) => a + (num(r[k]) || 0), 0);
const when = (iso) => new Date(iso).toLocaleString("en-US", { timeZone: "America/New_York", weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

const moodOf = (bull, bear) => bull + bear < 8 ? "quiet" : bull / (bull + bear) >= 0.75 ? "up" : bull / (bull + bear) <= 0.45 ? "down" : "split";
const mostly = (r) => { const k = Object.keys(REASON).sort((a, b) => num(r[b]) - num(r[a]))[0]; return num(r[k]) >= 3 ? k : null; };

// Tips, fear and vibes as three labelled bars, so it never relies on color alone.
const mix = (r) => num(r.messages) ? `<div class="mix">${Object.keys(REASON).map(k => { const p = Math.round(num(r[k]) / num(r.messages) * 100); return `<span>${REASON[k]}</span><i><b class="${k}" style="width:${p}%"></b></i><em>${p}%</em>`; }).join("")}</div>` : "—";

function draw(now) {
  const v = $("show").value, by = (k) => [...now].sort((a, b) => (num(b[k]) || 0) - (num(a[k]) || 0));
  const list = v === "buzz" || v === "mentions" ? by(v) : by("mentions").filter(r => v === "up" || v === "down" ? r.mood === v : r.reason === v);
  $("stocks").innerHTML = table([
    { label: "Stock", html: r => `${stock(r)}<div class="muted cut">${esc(r.name)}</div>` },
    { label: "Crowd says", html: r => badge(MOOD[r.mood]) }, { label: "Reddit posts", num: 1, get: r => r.mentions }, { label: "Surge", num: 1, html: r => num(r.buzz) ? `<span class="${num(r.buzz) >= 3 ? "pos" : ""}">${num(r.buzz).toFixed(1)}x usual</span>` : "—" },
    { label: "Based on", html: mix }, { label: "Price today", num: 1, html: r => colored(r.change_pct) },
  ], list, "None right now.");
}

async function main() {
  const [now, score, calls] = await Promise.all([rows("crowd_now", "", "ticker"), rows("crowd_score", "", "topic,bucket.desc"), rows("crowd_calls", `day=gte.${new Date(Date.now() - 21 * 864e5).toISOString().slice(0, 10)}`, "day.desc,buzz.desc,ticker")]);
  const passed = score.filter(s => s.status === "worth a look"), days = Math.max(0, ...score.map(s => s.days));
  $("verdict").innerHTML = passed.length ? `<div class="notice ok"><b>The crowd has passed the test on: ${passed.map(s => esc(s.bucket)).join(", ")}.</b> Worth a small try, not a promise.</div>`
    : `<div class="notice warn"><b>Don't buy because of this yet.</b> Day ${days} of 60 in finding out whether the crowd is ever right. People also hype stocks they want to sell to you.</div>`;
  if (!now.length) { $("stocks").innerHTML = `<p class="empty">The first check has not run yet.</p>`; return; }
  $("sub").textContent += ` Last: ${when(now[0].at)} New York.`;

  const bull = sum(now, "bull"), bear = sum(now, "bear"), top = [...now].sort((a, b) => (num(b.buzz) || 0) - (num(a.buzz) || 0))[0], loud = [...now].sort((a, b) => b.mentions - a.mentions)[0];
  $("kpis").innerHTML = kpi("Crowd mood", bull + bear ? `${Math.round(bull / (bull + bear) * 100)}% positive` : "—", "of tagged posts. This crowd is usually positive") + kpi("Biggest surge", top.ticker, `${num(top.buzz).toFixed(1)}x its usual talk`) +
    kpi("Most talked about", loud.ticker, `${loud.mentions} Reddit posts in a day`) + kpi("Scared posts", `${Math.round(sum(now, "fear") / Math.max(1, sum(now, "messages")) * 100)}%`, "mention selling, crashes or losses");

  const groups = Object.values(now.reduce((a, r) => { (a[r.theme] ||= { theme: r.theme, list: [] }).list.push(r); return a; }, {})).map(g => {
    const t = Object.fromEntries(["mentions", "messages", "bull", "bear", "tip", "fear", "vibe"].map(k => [k, sum(g.list, k)]));
    return { ...g, ...t, mood: moodOf(t.bull, t.bear), change: sum(g.list, "change_pct") / g.list.length };
  }).filter(g => g.theme !== "Other").sort((a, b) => b.mentions - a.mentions || b.messages - a.messages);
  $("themes").innerHTML = table([
    { label: "Group", html: g => `<b>${esc(g.theme)}</b><div class="muted cut">${g.list.map(r => esc(r.ticker)).join(", ")}</div>` }, { label: "Crowd says", html: g => badge(MOOD[g.mood]) }, { label: "Reddit posts", num: 1, get: g => g.mentions },
    { label: "Based on", html: mix }, { label: "Average price today", num: 1, html: g => colored(g.change) }], groups);

  draw(now);
  $("show").addEventListener("change", () => draw(now));

  const names = { up: "Crowd said up", down: "Crowd said down", tip: "Mostly tips", fear: "Mostly fear", vibe: "Mostly a vibe", unclear: "No clear reason" };
  $("score").innerHTML = table([
    { label: "", get: s => names[s.bucket] }, { label: "Verdict", html: s => badge(STATUS[s.status]) }, { label: "Evidence", get: s => `${s.days} of 60 days` }, { label: "Calls", num: 1, get: s => s.calls },
    { label: "Right", num: 1, get: s => `${Math.round(num(s.right_pct))}%` }, { label: "Next day vs S&P 500", num: 1, html: s => colored(s.beat_spy_1d) }, { label: "5 days vs S&P 500", num: 1, html: s => colored(s.beat_spy_5d) },
  ], score, "No results yet. The first ones come the evening after the first call.");
  $("calls").innerHTML = table([
    { label: "Day", get: c => new Date(c.day + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric" }) }, { label: "Stock", html: stock }, { label: "Crowd said", html: c => badge(MOOD[c.direction]) }, { label: "Mostly", get: c => REASON[c.reason] || "—" },
    { label: "Surge", num: 1, get: c => `${num(c.buzz).toFixed(1)}x` }, { label: "Next day vs S&P 500", num: 1, html: c => c.beat_spy_1d == null ? "waiting" : colored(c.beat_spy_1d) }, { label: "5 days vs S&P 500", num: 1, html: c => c.beat_spy_5d == null ? "waiting" : colored(c.beat_spy_5d) },
  ], calls.slice(0, 40), "None yet. Calls are only made when a surge has a clear mood.");
}

main().catch(e => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(e.message)}).</div>`; });
