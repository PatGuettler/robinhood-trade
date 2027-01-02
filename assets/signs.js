import { pct, tone, esc, table, shortTable } from "./core.js";
import { doc } from "./db.js";

// Part of the Shmita page: its ids start with "other-"
const $ = (id) => document.getElementById(`other-${id}`);
const day = (d) => new Date(d + "T12:00").toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
const kpi = (k, v, s, cls = "") => `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${esc(v)}</div><div class="s">${esc(s)}</div></div>`;
const times = (x) => `<span class="${x > 1 ? "pos" : x < 1 ? "neg" : ""}">${x.toFixed(x < 10 ? 2 : 1)}x</span>`;
const YEARS = ["Year 1: after the election", "Year 2: midterms", "Year 3: before the election", "Year 4: election year"];

const EXTRA = ["Dow theory", "Fear curve upside down", "Fear level over 30", "Small companies lagging", "Chip stocks falling", "Copper against gold", "Most world markets falling", "Banks lagging", "Strong dollar", "Banks tightening loans", "Stocks very expensive (CAPE over 30)", "Business loans shrinking", "Owning stocks only at the turn of the month",
  "The shmita plan's signs used only: in midterm years, when stocks are expensive, after 5 calm years, after stocks doubled in 5 years, after interest rates turn upside down, after Fed raises, after an oil jump, at very low or rising unemployment, after high inflation"];

function signCols() {
  return [{ label: "Sign", cls: () => "wrap", html: r => `<b>${esc(r.name)}</b><div class="small muted">${esc(r.what)}${r.next?.on ? `. ${r.next.watch ? "Next watch" : "Next"}: ${day(r.next.date)}` : ""}</div>` },
    { label: "Now", html: r => `<span class="badge ${r.now ? r.verdict === "held up" ? "red" : "yellow" : "gray"}">${r.now ? "Active" : "Not active"}</span>` },
    { label: "Helped", num: 1, get: r => `${r.helped} of ${r.times}` }, { label: "Money", num: 1, html: r => times(r.money) }];
}

function cycle(v) {
  const q = v.quarters, now = q.findIndex(x => x.now), next = q[(now + 1) % 16], host = $("cycle"), W = host.clientWidth || 600, H = 220, l = 34, r = 6, t = 14, b = 40, bw = (W - l - r) / 16, top = 8;
  const Y = (x) => t + (1 - x / top) * (H - t - b);
  $("cycle-note").innerHTML = `We are in year ${q[now].year} of 4. <b>The next quarter has gone up ${next.up} of ${next.times} times, by ${next.avg_pct}% on average.</b> The best stretch is usually from the midterm autumn to the next summer. The weakest is the midterm summer before it.`;
  let g = [0, 2, 4, 6, 8].map(x => `<line class="grid" x1="${l}" x2="${W - r}" y1="${Y(x)}" y2="${Y(x)}"/><text class="axis" x="${l - 5}" y="${Y(x) + 4}" text-anchor="end">${x}%</text>`).join("");
  q.forEach((x, i) => {
    const h = Math.max(1, Math.abs(Y(0) - Y(x.avg_pct)));
    g += `<rect x="${l + i * bw + 1}" width="${bw - 2}" y="${x.avg_pct >= 0 ? Y(x.avg_pct) : Y(0)}" height="${h}" rx="2" style="fill:var(${i === now ? "--green" : "--muted"})"/>`;
    if (i % 4 === 0) g += `<text class="axis" x="${l + (i + 2) * bw}" y="${H - 20}" text-anchor="middle">Year ${i / 4 + 1}</text><text class="axis" x="${l + (i + 2) * bw}" y="${H - 6}" text-anchor="middle">${["new term", "midterms", "pre-election", "election"][i / 4]}</text>`;
  });
  host.innerHTML = `<div class="legend-row"><span class="pos">■ Now</span></div><svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Average gain by quarter of a presidential term. The same numbers are in the table below">${g}<rect class="hit" x="${l}" y="${t}" width="${W - l - r}" height="${H - t - b}"/></svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg"), tip = host.querySelector(".chart-tip"), hit = host.querySelector(".hit");
  hit.addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect(), px = (e.clientX - box.left) * W / box.width, x = q[Math.max(0, Math.min(15, Math.floor((px - l) / bw)))];
    tip.innerHTML = `Year ${x.year}, quarter ${x.quarter}<br><b>${pct(x.avg_pct)}</b>, up ${x.up} of ${x.times}`;
    tip.style.display = "block"; tip.style.top = "30px"; tip.style.left = `${Math.max(0, Math.min(px / W * box.width + 12, box.width - tip.offsetWidth - 4))}px`;
  });
  hit.addEventListener("pointerleave", () => { tip.style.display = "none"; });
  $("cycle-table").innerHTML = `<details><summary class="muted">Show as a table</summary>${table([{ label: "When", cls: () => "wrap", get: x => `${YEARS[x.year - 1]}, quarter ${x.quarter}` }, { label: "Average", num: 1, html: x => `<span class="${tone(x.avg_pct)}">${pct(x.avg_pct)}</span>` }, { label: "Went up", num: 1, get: x => `${x.up} of ${x.times}` }], q)}</details>`;
}

async function main() {
  const v = await doc("movers");
  if (!v) { $("verdict").innerHTML = `<div class="notice warn"><b>The first check runs this evening.</b> Come back after 6:30 PM New York time.</div>`; return; }
  const held = v.signs.filter(s => s.verdict === "held up"), on = held.filter(s => s.now), rest = v.signs.filter(s => s.verdict !== "held up");
  const next = held.filter(s => s.next?.on && !s.next.watch).sort((a, b) => a.next.date < b.next.date ? -1 : 1)[0], buy = v.buys.find(b => b.active && b.luck_pct < 5), any = v.buys[0];
  $("sub").textContent = `${v.tested} well-known signs, each tested the same way as the shmita. Prices through ${day(v.as_of)}.`;
  $("verdict").innerHTML = `<div class="notice ${on.length ? "warn" : "ok"}"><b>${on.length ? `Careful: ${on.map(s => esc(s.name)).join(", ")} ${on.length > 1 ? "are" : "is"} active.` : "None of the sell signs that held up is active."}</b>` +
    (buy ? ` One buy sign is: stocks rose in the 12 months after ${buy.up} of ${buy.times} ${esc(buy.name.toLowerCase())}s, by ${buy.avg_pct}% on average. This one began ${day(buy.last)}.` : "") + `</div>`;
  const q = v.quarters[(v.quarters.findIndex(x => x.now) + 1) % 16];
  $("kpis").innerHTML = kpi("Held up", `${held.length} of ${v.tested}`, "about 1 would by luck") + kpi("Active now", `${on.length} of ${held.length}`, "sell signs that held up", on.length ? "neg" : "pos") +
    kpi("Next quarter", `${q.up} of ${q.times}`, "times it went up, at this point of the election cycle") + kpi("Next sell date", next ? day(next.next.date) : "—", next ? next.name : "");
  $("held").innerHTML = table(signCols(), held);
  $("failed").innerHTML = shortTable(signCols(), rest, 8);
  cycle(v);
  const w = Object.keys(v.compare[0]).filter(k => k !== "name"), mix = v.compare[1], last = w.at(-1);
  $("compare").innerHTML = table([{ label: "Since", get: y => y }, ...v.compare.map(c => ({ label: c.name, num: 1, html: y => times(c[y]) }))], w);
  $("compare-note").innerHTML = mix[last] < v.compare[0][last] ? `<b>The mix did better over the long run, but not since ${last}.</b> So it is being tested with pretend money on the <a href="engine.html">Engine</a> page, and does not change what the bot does.` :
    `It is being tested with pretend money on the <a href="engine.html">Engine</a> page before it can change what the bot does.`;
  $("buys").innerHTML = table([{ label: "Sign", cls: () => "wrap", html: r => `<b>${esc(r.name)}</b><div class="small muted">${esc(r.what)}${r.active ? `. Began ${day(r.last)}, ${r.so_far_pct > 0 ? "+" : ""}${r.so_far_pct}% so far` : ""}</div>` },
    { label: "Went up", num: 1, get: r => r.times > 999 ? `${Math.round(r.up / r.times * 100)}%` : `${r.up} of ${r.times}` }, { label: "Average", num: 1, html: r => `<span class="${tone(r.avg_pct)}">${r.avg_pct > 0 ? "+" : ""}${r.avg_pct}%</span>` }, { label: "Worst", num: 1, html: r => `<span class="${tone(r.worst_pct)}">${r.worst_pct}%</span>` }], v.buys);
  $("trust").innerHTML = `The rules are the usual textbook ones, but testing ${v.tested} of them means one or so can look good by luck. We also tried a bot that, each year from 1960, used every sign that had worked so far. <b>It made about a quarter less than staying in.</b> Signs that worked before often stopped. That is why only the shmita plan steers the bot, and the rest must prove themselves live. In December 2026 we also tried 23 more, listed below. None held up. Before taxes, which matter more the more often you sell.`;
  $("extra").innerHTML = `<details><summary class="muted">The 23 extra ones</summary><ul>${EXTRA.map(x => `<li>${esc(x)}</li>`).join("")}</ul></details>`;
}

main().catch(x => { $("verdict").innerHTML = `<div class="notice err">Live data could not be loaded (${esc(x.message)}).</div>`; });
