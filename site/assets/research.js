import { nav, readRepoFile, usd, pct, tone, esc, chartUrl, table, LOCAL_DATA } from "./core.js";

nav("research.html");
const $ = (id) => document.getElementById(id);
const SVGNS = "http://www.w3.org/2000/svg";

let REPORT = null;
let activeView = "all";
let upgScale = "log";
let oosAcctFilter = "all";
let globalMetric = "shmita";
let selectedGlobalCell = { marketId: "sp500", cycle: "2021-22" };

const simState = {
  startYear: 1928,
  taxable: false,
  useTbills: true,
  trimPct: 20,
  ex1931: false,
  ex2008: false,
  logScale: true,
};

// ── Formatting & Badges ─────────────────────────────────────────────────────

const kpi = (k, v, s, cls = "") =>
  `<div class="kpi"><div class="k">${esc(k)}</div><div class="v ${cls}">${v}</div><div class="s">${s}</div></div>`;

function shortUsd(v) {
  const a = Math.abs(v);
  const sign = v < 0 ? "−" : "";
  if (a >= 1e9) return `${sign}$${(a / 1e9).toFixed(2)}B`;
  if (a >= 1e6) return `${sign}$${(a / 1e6).toFixed(2)}M`;
  if (a >= 1e4) return `${sign}$${Math.round(a).toLocaleString("en-US")}`;
  return usd(v);
}

function regimeBadge(regime) {
  const map = {
    EXIT_LIQUIDITY_TRAP: ["red", "Exit-Liquidity Trap"],
    WILD_GOOSE_EXHAUSTED: ["red", "Wild Goose (Exhausted)"],
    WILD_GOOSE_ACCELERATING: ["amber", "Wild Goose (Accelerating)"],
    WILD_GOOSE_PANIC_EXHAUSTED: ["green", "Panic Dump (Exhausted)"],
    WILD_GOOSE_PANIC_FALLING: ["yellow", "Panic Dump (Falling)"],
    QUIET_PRO_REPOSITIONING: ["cyan", "Quiet Pro Accumulation"],
    CONFIRMED_MACRO_SHOCK: ["yellow", "Confirmed Macro Move"],
    NEUTRAL: ["gray", "Neutral / Balanced"],
  };
  const [cls, label] = map[regime] || ["gray", regime || "Neutral"];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

function actionBadge(action) {
  const map = {
    DE_RISK_TO_TBILLS: ["red", "De-risk → SGOV T-Bills"],
    FADE_MEAN_REVERT: ["amber", "Fade / Avoid Long"],
    WAIT_FOR_EXHAUSTION_DO_NOT_SHORT: ["yellow", "Wait (Do Not Short)"],
    BUY_PANIC_REVERSAL: ["green", "Buy Panic Reversal"],
    WAIT_FOR_STABILIZATION: ["yellow", "Wait for Stabilization"],
    FOLLOW_INSTITUTIONAL_TREND: ["green", "Follow Pro Trend"],
    SKIP_1ST_ORDER_TRADE_2ND_ORDER: ["cyan", "Inspect 2nd-Order"],
    HOLD_CORE_ALLOCATION: ["gray", "Hold Core Rule"],
  };
  const [cls, label] = map[action] || ["gray", action || "Hold"];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

// ── Reusable Pure-SVG Multi-Line Chart ──────────────────────────────────────

function multiLineChart(host, {
  labels,
  series,
  shmitaFlags = null,
  logScale = false,
  yFmt = (v) => v.toFixed(1),
  tipFmt = null,
  refLine = null,
  height = 248,
}) {
  host.innerHTML = "";
  const n = labels.length;
  if (n < 2 || !series.length) {
    host.innerHTML = `<p class="empty">Not enough data points to render chart.</p>`;
    return;
  }

  const W = host.clientWidth || 680;
  const H = height;
  const m = { l: 68, r: 16, t: 14, b: 28 };
  const plotW = W - m.l - m.r;
  const plotH = H - m.t - m.b;

  const rawVals = series.flatMap((s) => s.values).filter((v) => isFinite(v) && (!logScale || v > 0));
  if (refLine != null && (!logScale || refLine > 0)) rawVals.push(refLine);
  if (!rawVals.length) {
    host.innerHTML = `<p class="empty">No valid values for selected scale.</p>`;
    return;
  }

  const tx = (v) => (logScale ? Math.log10(Math.max(1e-6, v)) : v);
  const invTx = (lv) => (logScale ? 10 ** lv : lv);

  let lo = Math.min(...rawVals.map(tx));
  let hi = Math.max(...rawVals.map(tx));
  if (Math.abs(hi - lo) < 1e-9) { lo -= 0.5; hi += 0.5; }
  const pad = (hi - lo) * 0.07;
  lo -= pad;
  hi += pad;

  const X = (i) => m.l + (i / (n - 1)) * plotW;
  const Y = (v) => m.t + (1 - (tx(v) - lo) / (hi - lo)) * plotH;

  let ticks = [];
  if (logScale) {
    const pMin = Math.floor(lo + pad);
    const pMax = Math.ceil(hi - pad);
    for (let p = pMin; p <= pMax; p++) ticks.push(10 ** p);
    if (ticks.length < 3) {
      ticks = [0, 1, 2, 3].map((k) => invTx(lo + pad + ((hi - lo - 2 * pad) * k) / 3));
    }
  } else {
    ticks = [0, 1, 2, 3, 4].map((k) => lo + pad + ((hi - lo - 2 * pad) * k) / 4);
  }

  const legend = `<div class="legend-row">${series.map((s) =>
    `<span><span class="legend-swatch" style="background:${s.color};${s.dash ? "opacity:.75" : ""}"></span>${esc(s.label)}</span>`
  ).join("")}${shmitaFlags ? `<span><span class="legend-swatch" style="background:#f5c842;height:8px;opacity:.35"></span>Shmita Year</span>` : ""}</div>`;

  let g = "";
  // Shmita vertical bands
  if (shmitaFlags) {
    const stepW = plotW / Math.max(1, n - 1);
    shmitaFlags.forEach((flag, i) => {
      if (flag) {
        const bx = Math.max(m.l, X(i) - stepW / 2);
        const bw = Math.min(m.l + plotW - bx, stepW + 0.6);
        g += `<rect x="${bx.toFixed(1)}" y="${m.t}" width="${Math.max(1.5, bw).toFixed(1)}" height="${plotH}" fill="#f5c842" fill-opacity="0.11"/>`;
      }
    });
  }

  // Horizontal grid lines
  ticks.forEach((tv) => {
    const yy = Y(tv);
    if (yy >= m.t - 2 && yy <= H - m.b + 2) {
      g += `<line class="grid" x1="${m.l}" x2="${W - m.r}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}"/>`;
      g += `<text class="axis" x="${m.l - 8}" y="${(yy + 4).toFixed(1)}" text-anchor="end">${esc(yFmt(tv))}</text>`;
    }
  });

  if (refLine != null && (!logScale || refLine > 0)) {
    const ry = Y(refLine);
    if (ry >= m.t && ry <= H - m.b) {
      g += `<line class="baseline" x1="${m.l}" x2="${W - m.r}" y1="${ry.toFixed(1)}" y2="${ry.toFixed(1)}"/>`;
    }
  }

  // X-axis labels (~6 evenly spaced)
  const xCount = Math.min(6, n);
  for (let k = 0; k < xCount; k++) {
    const idx = Math.round((k * (n - 1)) / Math.max(1, xCount - 1));
    const anchor = k === 0 ? "start" : k === xCount - 1 ? "end" : "middle";
    g += `<text class="axis" x="${X(idx).toFixed(1)}" y="${H - 7}" text-anchor="${anchor}">${esc(String(labels[idx]))}</text>`;
  }

  // Series paths
  series.forEach((s) => {
    const d = s.values
      .map((v, i) => `${i ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`)
      .join("");
    const dash = s.dash ? `stroke-dasharray="${s.dash}"` : "";
    const width = s.width || 2;
    g += `<path fill="none" stroke="${s.color}" stroke-width="${width}" stroke-linejoin="round" ${dash} d="${d}"/>`;
  });

  g += `<line class="cross" y1="${m.t}" y2="${H - m.b}" visibility="hidden"/>`;
  g += `<rect class="hit" x="${m.l}" y="${m.t}" width="${plotW}" height="${plotH}"/>`;

  host.innerHTML = `${legend}<svg class="chart" viewBox="0 0 ${W} ${H}" role="img">${g}</svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg");
  const tip = host.querySelector(".chart-tip");
  const cross = host.querySelector(".cross");

  host.querySelector(".hit").addEventListener("pointermove", (e) => {
    const box = svg.getBoundingClientRect();
    const sx = (e.clientX - box.left) * (W / box.width);
    const i = Math.max(0, Math.min(n - 1, Math.round(((sx - m.l) / plotW) * (n - 1))));
    cross.setAttribute("x1", X(i));
    cross.setAttribute("x2", X(i));
    cross.setAttribute("visibility", "visible");

    if (tipFmt) {
      tip.innerHTML = tipFmt(i);
    } else {
      const shTag = shmitaFlags && shmitaFlags[i] ? ` <span class="badge yellow" style="padding:1px 6px">Shmita</span>` : "";
      tip.innerHTML = `<b>${esc(String(labels[i]))}</b>${shTag}<br>` +
        series.map((s) => `<span style="color:${s.color}">●</span> ${esc(s.label)}: <b>${esc(yFmt(s.values[i]))}</b>`).join("<br>");
    }
    tip.style.display = "block";
    tip.style.top = "28px";
    const px = (X(i) / W) * box.width;
    tip.style.left = `${Math.max(4, Math.min(px + 12, box.width - tip.offsetWidth - 6))}px`;
  });

  host.querySelector(".hit").addEventListener("pointerleave", () => {
    tip.style.display = "none";
    cross.setAttribute("visibility", "hidden");
  });
}

// ── Crowd vs. Pro Quadrant Scatter Plot ─────────────────────────────────────

function renderQuadrantScatter(host, items) {
  host.innerHTML = "";
  if (!items.length) {
    host.innerHTML = `<p class="empty">No fingerprinted tickers available.</p>`;
    return;
  }
  const W = host.clientWidth || 500;
  const H = 285;
  const m = { l: 48, r: 18, t: 18, b: 34 };
  const plotW = W - m.l - m.r;
  const plotH = H - m.t - m.b;
  const lim = 3.5;
  const clamp = (v) => Math.max(-lim, Math.min(lim, v));
  const X = (zr) => m.l + ((clamp(zr) + lim) / (2 * lim)) * plotW;
  const Y = (zp) => m.t + (1 - (clamp(zp) + lim) / (2 * lim)) * plotH;

  let g = "";
  // Subtle quadrant shading for trap zone (bottom-right: high retail, low pro) and quiet pro zone (top-left)
  g += `<rect x="${X(0)}" y="${Y(0)}" width="${X(lim) - X(0)}" height="${Y(-lim) - Y(0)}" fill="#ff4d4d" fill-opacity="0.06"/>`;
  g += `<rect x="${X(-lim)}" y="${Y(lim)}" width="${X(0) - X(-lim)}" height="${Y(0) - Y(lim)}" fill="#38bdf8" fill-opacity="0.06"/>`;

  [-3, -1.5, 0, 1.5, 3].forEach((v) => {
    g += `<line class="${v === 0 ? "zero" : "grid"}" x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    g += `<line class="${v === 0 ? "zero" : "grid"}" x1="${X(v)}" x2="${X(v)}" y1="${m.t}" y2="${H - m.b}"/>`;
    g += `<text class="axis" x="${m.l - 6}" y="${Y(v) + 4}" text-anchor="end">${v > 0 ? `+${v}` : v}</text>`;
    g += `<text class="axis" x="${X(v)}" y="${H - 16}" text-anchor="middle">${v > 0 ? `+${v}` : v}</text>`;
  });

  g += `<text class="axis" x="${m.l + plotW / 2}" y="${H - 2}" text-anchor="middle">Retail Crowd Flow Z-Score (Z_retail)</text>`;
  g += `<text class="axis" x="${m.l + 6}" y="${m.t + 13}" fill="#38bdf8">Quiet Pro Accumulation</text>`;
  g += `<text class="axis" x="${W - m.r - 6}" y="${m.t + 13}" text-anchor="end" fill="#00c896">Crowd + Pro Aligned</text>`;
  g += `<text class="axis" x="${W - m.r - 6}" y="${H - m.b - 6}" text-anchor="end" fill="#ff4d4d">Wild Goose / Exit Trap</text>`;

  const colorFor = (reg) => {
    if (reg === "EXIT_LIQUIDITY_TRAP" || reg === "WILD_GOOSE_EXHAUSTED") return "#ff4d4d";
    if (reg.startsWith("WILD_GOOSE")) return "#f59e0b";
    if (reg === "QUIET_PRO_REPOSITIONING") return "#38bdf8";
    if (reg === "CONFIRMED_MACRO_SHOCK") return "#00c896";
    return "#a8a8a8";
  };

  const placedBoxes = [];
  items.forEach((it, idx) => {
    const cx = X(it.z_retail);
    const cy = Y(it.z_pro);
    const r = Math.max(4.5, Math.min(11, 5 + Math.max(0, it.z_attn) * 1.8));
    const col = colorFor(it.regime);
    g += `<circle class="q-pt" data-i="${idx}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${col}" fill-opacity="0.82" stroke="#0d0d0d" stroke-width="1.2" style="cursor:pointer"/>`;
    if (Math.abs(it.divergence_D) >= 1.25 || ["QQQ", "TQQQ", "SVXY", "IBIT", "SPY", "HERZ", "SOXL"].includes(it.ticker)) {
      const lx = cx + r + 3;
      const ly = cy + 3;
      const bw = it.ticker.length * 6.5 + 4;
      const bh = 12;
      const collides = placedBoxes.some((b) => Math.abs(b.x - lx) < (b.w + bw) / 2 && Math.abs(b.y - ly) < bh);
      if (!collides && lx + bw < W - 4) {
        placedBoxes.push({ x: lx, y: ly, w: bw });
        g += `<text class="axis" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" style="fill:#e0e0e0;font-size:10.5px;pointer-events:none">${esc(it.ticker)}</text>`;
      }
    }
  });

  host.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Crowd vs Pro scatter plot">${g}</svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg");
  const tip = host.querySelector(".chart-tip");

  host.querySelectorAll(".q-pt").forEach((el) => {
    el.addEventListener("pointerenter", () => {
      const it = items[+el.dataset.i];
      const box = svg.getBoundingClientRect();
      tip.innerHTML = `<b>${esc(it.ticker)}</b> · <span class="muted">${esc(it.name)}</span><br>` +
        `Divergence D: <b>${it.divergence_D >= 0 ? "+" : ""}${it.divergence_D.toFixed(2)}</b><br>` +
        `Z_retail: <b>${it.z_retail >= 0 ? "+" : ""}${it.z_retail.toFixed(2)}</b> · Z_pro: <b>${it.z_pro >= 0 ? "+" : ""}${it.z_pro.toFixed(2)}</b> · Z_attn: <b>${it.z_attn.toFixed(2)}</b><br>` +
        `${esc(it.regime.replaceAll("_", " "))}`;
      tip.style.display = "block";
      const px = (+el.getAttribute("cx") / W) * box.width;
      const py = (+el.getAttribute("cy") / H) * box.height;
      tip.style.left = `${Math.max(4, Math.min(px + 10, box.width - tip.offsetWidth - 6))}px`;
      tip.style.top = `${Math.max(4, py - 58)}px`;
    });
    el.addEventListener("pointerleave", () => { tip.style.display = "none"; });
  });
}

// ── Independent Browser 99-Year Shmita Backtest Engine ──────────────────────

function simulate99YrJS({ startYear, endYear = 2026, trimPct, taxable, useTbills, ex1931, ex2008 }) {
  const sp = REPORT.shmita_explorer.sp500_annual_tr;
  const tb = REPORT.shmita_explorer.tbill_annual;
  const shmitaSet = new Set(REPORT.shmita_explorer.cycles_99yr.map((c) => c.year));
  const years = [];
  for (let y = startYear; y <= endYear; y++) {
    if (sp[String(y)] != null) years.push(y);
  }

  const INITIAL = 10000;
  let eqVal = INITIAL;
  let eqBasis = INITIAL;
  let cashVal = 0;
  let peak = INITIAL;
  let maxDD = 0;
  const trim = Math.max(0, Math.min(1, trimPct / 100));
  const curve = [];
  const dds = [];
  const flags = [];

  for (const yr of years) {
    const isSh = shmitaSet.has(yr) && !(yr === 1931 && ex1931) && !(yr === 2008 && ex2008);
    const wTgt = isSh ? 1 - trim : 1;
    const total = eqVal + cashVal;
    const trade = total * wTgt - eqVal;

    if (trade < -1e-6) {
      const sell = -trade;
      const frac = eqVal > 0 ? sell / eqVal : 0;
      const basisSold = eqBasis * frac;
      const gain = Math.max(0, sell - basisSold);
      const tax = taxable ? gain * 0.15 : 0;
      eqVal -= sell;
      eqBasis -= basisSold;
      cashVal += Math.max(0, sell - tax);
    } else if (trade > 1e-6) {
      const buy = Math.min(trade, cashVal);
      cashVal -= buy;
      eqVal += buy;
      eqBasis += buy;
    }

    eqVal *= 1 + Number(sp[String(yr)]);
    const rTb = useTbills ? Number(tb[String(yr)] || 0) : 0;
    cashVal *= 1 + (taxable ? rTb * (1 - 0.22) : rTb);

    const endTot = eqVal + cashVal;
    peak = Math.max(peak, endTot);
    const dd = (endTot / peak - 1) * 100;
    maxDD = Math.min(maxDD, dd);
    curve.push(endTot);
    dds.push(dd);
    flags.push(isSh);
  }

  const preLiq = eqVal + cashVal;
  const liqTax = taxable ? Math.max(0, eqVal - eqBasis) * 0.15 : 0;
  const postLiq = preLiq - liqTax;
  const nYrs = Math.max(1, years.length);
  const cagr = ((postLiq / INITIAL) ** (1 / nYrs) - 1) * 100;
  const calmar = maxDD < 0 ? cagr / Math.abs(maxDD) : 0;

  return { years, curve, dds, flags, postLiq, cagr, maxDD, calmar };
}

// ── Section Renderers ───────────────────────────────────────────────────────

function renderTopHeaderAndKpis() {
  const meta = REPORT.meta;
  const lat = REPORT.phase1_macro.latest;
  const gate = REPORT.phase1_macro.model_gate;
  const ov = REPORT.phase4_bot_overlay;
  const sh = lat.shmita;
  const topDiv = REPORT.phase2_crowd_pro.universe_fingerprints[0];

  $("meta-sub").textContent =
    `Data as of ${meta.as_of} · ${meta.sources_active.length} active feeds (Yahoo Finance, FRED, CFTC COT, Wikimedia, Crypto Perp)`;
  $("source-badge").innerHTML = meta.synthetic
    ? `<span class="badge yellow">Synthetic Offline Mode</span>`
    : `<span class="badge green">Live Public Feeds · ${esc(meta.as_of)}</span>`;

  const pPct = lat.p_defensive * 100;
  const pCls = pPct >= 65 ? "neg" : pPct >= 45 ? "" : "pos";

  $("top-kpis").innerHTML =
    kpi(
      "6M Defensive Risk",
      `${pPct.toFixed(1)}%`,
      `IRA eq ${lat.ira_equity_weight_pct}% · Taxable ${lat.taxable_equity_weight_pct}%`,
      pCls
    ) +
    kpi(
      "Shmita Cycle Clock",
      `Year ${sh.cycle_year} / 7`,
      `Hebrew ${sh.hebrew_year} (φ=${sh.shmita_phase.toFixed(2)}) · ${sh.days_until_next_shmita}d to Yr 7`,
      sh.is_shmita_year ? "neg" : "pos"
    ) +
    kpi(
      "3M T-Bill / SGOV",
      `${lat.tb3ms_pct.toFixed(2)}%`,
      `10Y−3M curve ${lat.term_spread_pct >= 0 ? "+" : ""}${lat.term_spread_pct.toFixed(2)}%`,
      "pos"
    ) +
    kpi(
      "Autopilot Idle Cash",
      usd(ov.idle_cash_usd),
      `+${usd(ov.projected_annual_sgov_yield_usd)}/yr if swept to SGOV`,
      ov.idle_cash_usd > 0 ? "" : "pos"
    ) +
    kpi(
      "Calendar Ablation Gate",
      gate.calendar_gate_passed ? "Passed" : "Base Only",
      `${esc(gate.algo)} · ${esc(gate.feature_set.replace("Model_", ""))}`,
      gate.calendar_gate_passed ? "pos" : ""
    ) +
    kpi(
      "Top Crowd Divergence",
      topDiv ? `${esc(topDiv.ticker)} (${topDiv.divergence_D >= 0 ? "+" : ""}${topDiv.divergence_D.toFixed(2)})` : "—",
      topDiv ? esc(topDiv.regime.replaceAll("_", " ")) : "No extreme outlier",
      topDiv && Math.abs(topDiv.divergence_D) >= 2 ? "neg" : ""
    );
}

function renderBotOverlay() {
  const ov = REPORT.phase4_bot_overlay;
  $("bot-sync-badge").textContent = ov.fund_connected
    ? `Synced w/ Autopilot (${ov.fund_as_of || "paper-data"})`
    : "Autopilot Default Snapshot";
  $("bot-idle-note").textContent =
    `Portfolio ${usd(ov.fund_value_usd)} · Idle cash ${usd(ov.idle_cash_usd)} → +${usd(ov.projected_annual_sgov_yield_usd)}/yr in SGOV (${ov.tbill_3m_yield_pct}% T-Bill)`;

  $("bot-sleeves-table").innerHTML = table(
    [
      { label: "Autopilot Sleeve", get: (r) => r.name },
      { label: "Holding Now", html: (r) => `<span class="ticker">${esc(r.holding)}</span>` },
      { label: "Idle Cash", num: 1, get: (r) => usd(r.cash_usd) },
      { label: "Signal Ticker", html: (r) => `<a class="ticker" href="${chartUrl(r.proxy_ticker)}" target="_blank" rel="noopener">${esc(r.proxy_ticker)}</a>` },
      { label: "Z_retail", num: 1, cls: (r) => tone(r.z_retail), get: (r) => (r.z_retail >= 0 ? "+" : "") + r.z_retail.toFixed(2) },
      { label: "Z_pro", num: 1, cls: (r) => tone(r.z_pro), get: (r) => (r.z_pro >= 0 ? "+" : "") + r.z_pro.toFixed(2) },
      { label: "Div D", num: 1, get: (r) => (r.divergence_D >= 0 ? "+" : "") + r.divergence_D.toFixed(2) },
      { label: "Crowd-Pro Regime", html: (r) => regimeBadge(r.regime) },
      { label: "Integration Action", cls: () => "wrap", get: (r) => r.suggestion },
    ],
    ov.live_sleeves
  );

  const sim = ov.backtest_upgrade_sim;
  if (sim && sim.available) {
    $("upg-note").textContent =
      `Replays Autopilot's monthly curve (${sim.start} to ${sim.end}) comparing 0% idle cash vs. sweeping idle cash into 3-month T-bills (SGOV) and scaling active beta down when out-of-sample p_defensive ≥ 0.50.`;
    multiLineChart($("upg-chart"), {
      labels: sim.series.map((r) => r.day.slice(0, 7)),
      logScale: upgScale === "log",
      yFmt: shortUsd,
      series: [
        { label: "Autopilot + SGOV + Macro Guard", color: "#00c896", width: 2.3, values: sim.series.map((r) => r.autopilot_macro_guard) },
        { label: "Autopilot + SGOV Cash Sweep", color: "#38bdf8", width: 1.9, values: sim.series.map((r) => r.autopilot_sgov) },
        { label: "Current Autopilot (0% Cash)", color: "#f5c842", dash: "4 3", width: 1.8, values: sim.series.map((r) => r.autopilot) },
        { label: "S&P 500 Yardstick", color: "#888888", dash: "5 4", width: 1.6, values: sim.series.map((r) => r.spy) },
      ],
    });
    $("upg-table").innerHTML = table(
      [
        { label: "Portfolio Variant (2007–2026)", get: (r) => r.variant },
        { label: "Ending Value ($100k start)", num: 1, get: (r) => shortUsd(r.ending_value) },
        { label: "Yearly Return (CAGR)", num: 1, cls: (r) => tone(r.cagr_pct), get: (r) => pct(r.cagr_pct) },
        { label: "Worst Drop", num: 1, cls: () => "neg", get: (r) => `${r.max_dd_pct.toFixed(1)}%` },
        { label: "Calmar Ratio", num: 1, get: (r) => r.calmar.toFixed(3) },
      ],
      sim.summary
    );
  }

  const tk = ov.advisory_ticket;
  $("ticket-model").textContent = `${tk.macro_model} · as of ${tk.as_of}`;
  const alloc = tk.core_allocation_ira_usd;
  const ordersHtml = tk.tactical_divergence_orders.length
    ? table(
        [
          { label: "Ticker", html: (r) => `<a class="ticker" href="${chartUrl(r.ticker)}" target="_blank" rel="noopener">${esc(r.ticker)}</a>` },
          { label: "Side", html: (r) => `<span class="badge ${r.side === "LONG" ? "green" : "amber"}">${esc(r.side)}</span>` },
          { label: "Notional", num: 1, get: (r) => usd(r.notional_usd) },
          { label: "Regime", html: (r) => regimeBadge(r.regime) },
          { label: "Div D", num: 1, get: (r) => (r.divergence_D >= 0 ? "+" : "") + r.divergence_D.toFixed(2) },
          { label: "1.5x ATR Stop", num: 1, get: (r) => `${r.hard_stop_pct.toFixed(2)}%` },
          { label: "Execution Rule", get: (r) => r.order_type },
        ],
        tk.tactical_divergence_orders
      )
    : `<p class="muted" style="margin:6px 0 0">No tactical divergence extremes triggered today — 100% of budget stays in core sleeves + SGOV cash tank.</p>`;

  $("ticket-box").innerHTML =
    `<div class="kpis" style="margin-bottom:12px">` +
    kpi("Core Active Sleeves (IRA)", usd(alloc.Equities_or_Active_Sleeves), `Target equity weight ${tk.ira_target_equity_pct}%`) +
    kpi("SGOV T-Bill Cash Tank", usd(alloc.SGOV_TBills_Cash_Tank), `Taxable 80/20 floor: ${tk.taxable_target_equity_pct}% equity`) +
    kpi("Execution Guardrails", "Regular Hours Limit", `10% deadband · After-hours market orders banned`) +
    `</div>` +
    ordersHtml;
}

function renderMacroSection() {
  const p1 = REPORT.phase1_macro;
  const lat = p1.latest;
  const sh = lat.shmita;
  const gate = p1.model_gate;

  $("shmita-status-badge").innerHTML = sh.is_shmita_year
    ? `<span class="badge yellow">In Shmita Year (Hebrew ${sh.hebrew_year})</span>`
    : `<span class="badge green">Cycle Year ${sh.cycle_year} of 7 · Pre-Shmita Expansion Window</span>`;
  $("shmita-next-note").textContent =
    `Next Shmita (Hebrew ${sh.next_shmita_hebrew_year}): ${sh.next_shmita_start} → ${sh.next_shmita_end} (${sh.days_until_next_shmita} days away)`;

  const segs = [1, 2, 3, 4, 5, 6, 7].map((yr) => {
    const pctFill = yr < sh.cycle_year ? 100 : yr === sh.cycle_year ? sh.year_progress_pct : 0;
    return `<div class="phase-seg" title="Cycle Year ${yr}${yr === 7 ? " (Shmita)" : ""}"><div class="phase-fill" style="width:${pctFill}%"></div></div>`;
  }).join("");
  $("shmita-clock").innerHTML =
    `<div class="phase-track">${segs}</div>` +
    `<div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--muted)">` +
    `<span>Yr 1 Post-Shmita</span><span>Yr 2</span><span>Yr 3</span><span>Yr 4</span>` +
    `<span style="color:var(--green);font-weight:600">Yr 5 Now (${sh.year_progress_pct}%)</span><span>Yr 6 Pre-Shmita</span><span style="color:var(--yellow)">Yr 7 Shmita (2028–29)</span>` +
    `</div>`;

  renderMacroHistoryChart();

  const maxW = Math.max(0.01, ...gate.feature_readings.map((f) => Math.abs(f.linear_weight)));
  $("macro-features-table").innerHTML = table(
    [
      { label: "Feature (+1M Macro Lag)", get: (r) => r.label },
      { label: "Live Reading", num: 1, get: (r) => r.display_value },
      {
        label: "Defensive Risk Weight",
        num: 1,
        html: (r) => {
          const w = r.linear_weight;
          const barW = Math.round((Math.abs(w) / maxW) * 52);
          const col = w >= 0 ? "var(--red)" : "var(--green)";
          return `<span class="weight-bar" style="width:${barW}px;background:${col}"></span><span>${w >= 0 ? "+" : ""}${w.toFixed(3)}</span>`;
        },
      },
    ],
    gate.feature_readings
  );

  $("cal-gate-badge").innerHTML = gate.calendar_gate_passed
    ? `<span class="badge green">Calendar Gate Passed (≥3/5 Folds)</span>`
    : `<span class="badge gray">Base Macro Promoted</span>`;

  $("ablation-table").innerHTML = table(
    [
      { label: "Model", get: (r) => r.algo },
      { label: "Feature Set", get: (r) => r.ablation.replace("Model_", "") },
      { label: "OOS Brier ↓", num: 1, get: (r) => r.pooled_brier.toFixed(4) },
      { label: "ROC-AUC ↑", num: 1, get: (r) => r.pooled_auc.toFixed(4) },
      {
        label: "Wins vs A&C",
        num: 1,
        html: (r) => r.b_wins_vs_a_and_c == null
          ? "—"
          : `<span class="badge ${r.pass_calendar_gate ? "green" : "gray"}">${r.b_wins_vs_a_and_c} / 5</span>`,
      },
    ],
    gate.ablation_summary
  );

  $("global-etf-table").innerHTML = table(
    [
      { label: "Market", html: (r) => `<b>${esc(r.market)}</b> <span class="muted">(${esc(r.ticker)})</span>` },
      { label: "B&H CAGR", num: 1, get: (r) => pct(r.bh_cagr_pct) },
      { label: "ML IRA CAGR", num: 1, cls: (r) => tone(r.dynamic_ira_cagr_pct), get: (r) => pct(r.dynamic_ira_cagr_pct) },
      { label: "B&H Max DD", num: 1, cls: () => "neg", get: (r) => `${r.bh_max_dd_pct.toFixed(1)}%` },
      { label: "ML Max DD", num: 1, cls: () => "neg", get: (r) => `${r.dynamic_ira_max_dd_pct.toFixed(1)}%` },
    ],
    p1.global_etfs
  );

  renderOosStrategyTable();
}

function renderMacroHistoryChart() {
  const hist = REPORT.phase1_macro.history_monthly;
  const key = $("macro-series-select").value;
  const cfgMap = {
    p_defensive: { label: "6M Defensive Prob", color: "#f5c842", ref: 0.65, fmt: (v) => `${(v * 100).toFixed(0)}%` },
    px_to_sma10_pct: { label: "S&P 500 vs 10M SMA", color: "#00c896", ref: 0, fmt: (v) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%` },
    term_spread: { label: "10Y − 3M Yield Spread", color: "#38bdf8", ref: 0, fmt: (v) => `${v >= 0 ? "+" : ""}${v.toFixed(2)}%` },
    credit_spread: { label: "Moody's Baa − 10Y Spread", color: "#f59e0b", ref: 2.5, fmt: (v) => `${v.toFixed(2)}%` },
    sahm_rule: { label: "Sahm Rule Indicator", color: "#ff4d4d", ref: 0.5, fmt: (v) => v.toFixed(2) },
    cpi_yoy_pct: { label: "CPI YoY Inflation", color: "#f59e0b", ref: 2.0, fmt: (v) => `${v.toFixed(1)}%` },
    tb3ms_pct: { label: "3-Month T-Bill Yield", color: "#00c896", ref: null, fmt: (v) => `${v.toFixed(2)}%` },
  };
  const c = cfgMap[key] || cfgMap.p_defensive;
  multiLineChart($("macro-history-chart"), {
    labels: hist.map((r) => r.ym),
    shmitaFlags: hist.map((r) => r.is_shmita === 1),
    refLine: c.ref,
    yFmt: c.fmt,
    series: [{ label: c.label, color: c.color, width: 2.1, values: hist.map((r) => Number(r[key])) }],
  });
}

function renderOosStrategyTable() {
  const rows = REPORT.phase1_macro.oos_strategies.filter(
    (r) => oosAcctFilter === "all" || r.account === oosAcctFilter
  );
  $("oos-strategy-table").innerHTML = table(
    [
      { label: "Account Type", get: (r) => r.account },
      { label: "Strategy (1990–2025 OOS, 1M Lag)", get: (r) => r.strategy },
      { label: "$10k Post-Tax End", num: 1, get: (r) => usd(r.final_post_liq) },
      { label: "CAGR", num: 1, cls: (r) => tone(r.cagr_pct), get: (r) => pct(r.cagr_pct) },
      { label: "Ann. Vol", num: 1, get: (r) => `${r.ann_vol_pct.toFixed(1)}%` },
      { label: "Max DD", num: 1, cls: () => "neg", get: (r) => `${r.max_dd_pct.toFixed(1)}%` },
      { label: "Sharpe", num: 1, get: (r) => r.sharpe.toFixed(2) },
      { label: "Calmar", num: 1, get: (r) => r.calmar.toFixed(3) },
      { label: "Turnover/Yr", num: 1, get: (r) => `${r.ann_turnover_pct.toFixed(1)}%` },
    ],
    rows
  );
}

function renderCrowdSection() {
  const p2 = REPORT.phase2_crowd_pro;
  renderQuadrantScatter($("quadrant-chart"), p2.universe_fingerprints);

  const sel = $("cot-market-select");
  if (!sel.options.length && p2.cftc_cot.length) {
    sel.innerHTML = p2.cftc_cot
      .map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`)
      .join("");
  }
  renderCotChart();

  const cr = p2.crypto_funding;
  $("crypto-perp-badge").innerHTML = cr && cr.source !== "unavailable"
    ? `<span class="badge cyan">${esc(cr.symbol)} Funding: ${cr.funding_rate_8h_bps >= 0 ? "+" : ""}${cr.funding_rate_8h_bps} bps/8h (${cr.annualized_funding_pct >= 0 ? "+" : ""}${cr.annualized_funding_pct}% ann · Z_retail=${cr.z_retail >= 0 ? "+" : ""}${cr.z_retail})</span>`
    : `<span class="badge gray">Crypto Perp Feed Offline</span>`;

  $("cot-table").innerHTML = table(
    [
      { label: "Futures Market (CFTC Socrata)", get: (r) => r.label },
      { label: "Friday Release", get: (r) => r.as_of_release },
      { label: "Open Interest", num: 1, get: (r) => r.open_interest.toLocaleString("en-US") },
      { label: "Small Retail Net (% OI)", num: 1, cls: (r) => tone(r.retail_net_pct), get: (r) => pct(r.retail_net_pct) },
      { label: "Large Spec Pro Net (% OI)", num: 1, cls: (r) => tone(r.spec_pro_net_pct), get: (r) => pct(r.spec_pro_net_pct) },
      { label: "Comm. Hedgers (% OI)", num: 1, cls: (r) => tone(r.comm_hedger_net_pct), get: (r) => pct(r.comm_hedger_net_pct) },
      { label: "20W Flow Z_retail", num: 1, cls: (r) => tone(r.z_retail), get: (r) => (r.z_retail >= 0 ? "+" : "") + r.z_retail.toFixed(2) },
      { label: "20W Flow Z_pro", num: 1, cls: (r) => tone(r.z_pro), get: (r) => (r.z_pro >= 0 ? "+" : "") + r.z_pro.toFixed(2) },
      { label: "Retail − Pro Z", num: 1, get: (r) => (r.divergence >= 0 ? "+" : "") + r.divergence.toFixed(2) },
    ],
    p2.cftc_cot,
    "No CFTC COT rows available."
  );

  const era = p2.retail_participation_history;
  multiLineChart($("retail-era-chart"), {
    labels: era.map((r) => r.year),
    yFmt: (v) => `${v.toFixed(0)}%`,
    series: [
      { label: "Off-Exchange Volume (TRF Wholesalers + Dark Pools)", color: "#f5c842", dash: "5 4", values: era.map((r) => r.off_exchange_pct) },
      { label: "After-Hours Retail Share (~48% Late Session)", color: "#f59e0b", width: 2.2, values: era.map((r) => r.after_hours_retail_pct) },
      { label: "All-Day U.S. Equity Retail Share (~20–22%)", color: "#00c896", width: 2.4, values: era.map((r) => r.all_day_retail_pct) },
    ],
    tipFmt: (i) => {
      const r = era[i];
      return `<b>${r.year}</b> · <span class="pos">${esc(r.milestone)}</span><br>` +
        `All-Day Retail Share: <b>${r.all_day_retail_pct}%</b><br>` +
        `After-Hours Retail Share: <b>${r.after_hours_retail_pct}%</b><br>` +
        `Total Off-Exchange (TRF + Dark Pools): <b>${r.off_exchange_pct}%</b><br>` +
        `Social Attention Velocity Index: <b>${r.social_velocity_idx}/100</b>`;
    },
  });
}

function renderCotChart() {
  const list = REPORT.phase2_crowd_pro.cftc_cot;
  const chosen = list.find((m) => m.id === $("cot-market-select").value) || list[0];
  if (!chosen || !chosen.history?.length) {
    $("cot-chart").innerHTML = `<p class="empty">No CFTC history loaded.</p>`;
    return;
  }
  multiLineChart($("cot-chart"), {
    labels: chosen.history.map((h) => h.date.slice(5)),
    refLine: 0,
    height: 245,
    yFmt: (v) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`,
    series: [
      { label: "Small Non-Reportable (Retail % OI)", color: "#f59e0b", width: 2.2, values: chosen.history.map((h) => h.retail_net_pct) },
      { label: "Large Speculators / Managed Money (% OI)", color: "#00c896", width: 2.2, values: chosen.history.map((h) => h.spec_pro_net_pct) },
    ],
  });
}

// ── Retail "Bad Data" vs. Broker / Professional Forensics ───────────────────

const FORENSIC_REGIMES = {
  BAD_DATA_RETAIL_TRAP: ["red", "Bad-data retail trap", "#ff4d4d", "Crowd is buying off hype (Reddit buzz, tips, stale headlines) with retail-style routing and timing, and no pro support. Don't chase; only fade once it breaks below its 5-day average price."],
  PRO_EXIT_LIQUIDITY: ["red", "Pros selling to the crowd", "#f87171", "Retail enthusiasm while price fades from the open and closes weak: professionals are using the crowd's buying to exit. Sell into strength, never chase."],
  RETAIL_PANIC_PRO_ABSORPTION: ["cyan", "Retail panic, pros buying", "#38bdf8", "Crowd mood is fearful but the closing auction is bid and price holds its average. Watch for a contrarian entry."],
  CONFIRMED_RISK_OFF: ["yellow", "Confirmed risk-off", "#f5c842", "Fear and weak pro flow agree. Stay in T-bills (SGOV) for this name."],
  QUIET_BROKER_ACCUMULATION: ["green", "Quiet broker accumulation", "#00c896", "Little chatter, exchange-traded volume, strong closes, sector agrees. This is what institutional buying looks like."],
  PRO_CONFIRMED_CATALYST: ["green", "Real catalyst (pros agree)", "#34d399", "The crowd is excited, but professionals are buying too. Valid move: use regular-hours limit orders only."],
  BALANCED_PARTICIPATION: ["gray", "Balanced", "#a8a8a8", "No clear edge between crowd and professionals. Follow the normal bot rules."],
};
const UNSCORED = ["gray", "Not checked that day"];
const FORENSIC_ACTIONS = {
  AVOID_LONG_FADE_ONLY_BELOW_5D_VWAP: "Avoid · fade only below 5-day avg",
  AVOID_OR_FADE_CONFIRMED: "Avoid · fade confirmed",
  SELL_INTO_STRENGTH_DO_NOT_CHASE: "Sell into strength",
  WATCH_CONTRARIAN_PRO_BID: "Watch contrarian buy",
  STAY_IN_SGOV_TBILLS: "Stay in T-bills",
  FOLLOW_INSTITUTIONAL_TREND: "Follow pro trend",
  VALID_CATALYST_REGULAR_HOURS_LIMIT: "Valid · limit orders",
  HOLD_CORE_RULES: "Normal rules",
};
const FORENSIC_GROUPS = {
  trap: ["BAD_DATA_RETAIL_TRAP", "PRO_EXIT_LIQUIDITY"],
  pro: ["QUIET_BROKER_ACCUMULATION", "PRO_CONFIRMED_CATALYST"],
  panic: ["RETAIL_PANIC_PRO_ABSORPTION", "CONFIRMED_RISK_OFF"],
};

function forensicBadge(regime) {
  const [cls, label] = FORENSIC_REGIMES[regime] || (regime === "UNSCORED" ? UNSCORED : ["gray", regime || "Balanced"]);
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

const num1 = (v, suffix = "") => (v == null || !isFinite(v) ? "—" : `${Number(v).toFixed(1)}${suffix}`);
const signed = (v) => (v == null || !isFinite(v) ? "—" : `${v >= 0 ? "+" : ""}${Number(v).toFixed(1)}%`);

function renderForensicsScatter(host, items) {
  host.innerHTML = "";
  if (!items.length) {
    host.innerHTML = `<p class="empty">No tickers audited yet.</p>`;
    return;
  }
  const W = host.clientWidth || 500;
  const H = 285;
  const m = { l: 44, r: 16, t: 16, b: 34 };
  const plotW = W - m.l - m.r;
  const plotH = H - m.t - m.b;
  const X = (v) => m.l + (Math.max(0, Math.min(100, v)) / 100) * plotW;
  const Y = (v) => m.t + 18 + (1 - Math.max(0, Math.min(100, v)) / 100) * (plotH - 22);

  let g = "";
  g += `<rect x="${X(50)}" y="${Y(50)}" width="${X(100) - X(50)}" height="${Y(0) - Y(50)}" fill="#ff4d4d" fill-opacity="0.07"/>`;
  g += `<rect x="${X(0)}" y="${Y(100)}" width="${X(50) - X(0)}" height="${Y(50) - Y(100)}" fill="#00c896" fill-opacity="0.06"/>`;
  [0, 25, 50, 75, 100].forEach((v) => {
    g += `<line class="${v === 50 ? "zero" : "grid"}" x1="${m.l}" x2="${W - m.r}" y1="${Y(v)}" y2="${Y(v)}"/>`;
    g += `<line class="${v === 50 ? "zero" : "grid"}" x1="${X(v)}" x2="${X(v)}" y1="${Y(100)}" y2="${Y(0)}"/>`;
    g += `<text class="axis" x="${m.l - 6}" y="${Y(v) + 4}" text-anchor="end">${v}</text>`;
    g += `<text class="axis" x="${X(v)}" y="${H - 16}" text-anchor="middle">${v}</text>`;
  });
  g += `<text class="axis" x="${m.l + plotW / 2}" y="${H - 2}" text-anchor="middle">Retail bad-data score →</text>`;
  g += `<text class="axis" x="${m.l + 6}" y="${m.t + 11}" fill="#00c896">Pros, little hype</text>`;
  g += `<text class="axis" x="${W - m.r - 6}" y="${m.t + 11}" text-anchor="end" fill="#34d399">Hype + pros agree</text>`;
  g += `<text class="axis" x="${W - m.r - 6}" y="${Y(0) - 5}" text-anchor="end" fill="#ff4d4d">Hype, no pros (trap)</text>`;

  const placed = [
    { x: m.l + 52, y: m.t + 11, w: 105 },
    { x: W - m.r - 55, y: m.t + 11, w: 110 },
    { x: W - m.r - 60, y: Y(0) - 5, w: 120 },
  ];
  items.forEach((it, idx) => {
    const cx = X(it.retail_bad_data_score);
    const cy = Y(it.pro_conviction_score);
    const buzz = Number(it.social?.reddit_buzz_x || 0);
    const r = Math.max(4.5, Math.min(12, 4.5 + Math.max(0, buzz - 1) * 1.6));
    const col = (FORENSIC_REGIMES[it.forensic_regime] || [])[2] || "#a8a8a8";
    g += `<circle class="f-pt" data-i="${idx}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${col}" fill-opacity="0.82" stroke="#0d0d0d" stroke-width="1.2" style="cursor:pointer"/>`;
    if (it.forensic_regime !== "BALANCED_PARTICIPATION") {
      const lx = cx + r + 3;
      const ly = cy + 3;
      const bw = it.ticker.length * 6.5 + 4;
      const hit = placed.some((b) => Math.abs(b.x - lx) < (b.w + bw) / 2 && Math.abs(b.y - ly) < 12);
      if (!hit && lx + bw < W - 4) {
        placed.push({ x: lx, y: ly, w: bw });
        g += `<text class="axis" x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" style="fill:#e0e0e0;font-size:10.5px;pointer-events:none">${esc(it.ticker)}</text>`;
      }
    }
  });

  host.innerHTML = `<svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Retail bad-data score versus professional conviction">${g}</svg><div class="chart-tip"></div>`;
  const svg = host.querySelector("svg");
  const tip = host.querySelector(".chart-tip");
  host.querySelectorAll(".f-pt").forEach((el) => {
    el.addEventListener("pointerenter", () => {
      const it = items[+el.dataset.i];
      const box = svg.getBoundingClientRect();
      tip.innerHTML = `<b>${esc(it.ticker)}</b> · <span class="muted">${esc(it.name || "")}</span><br>` +
        `Bad-data: <b>${num1(it.retail_bad_data_score)}</b> · Pro: <b>${num1(it.pro_conviction_score)}</b> (${esc(it.pro_direction)})<br>` +
        `Off-exchange: <b>${num1(it.finra_trf?.trf_off_exchange_pct, "%")}</b> · Open/close vol: <b>${num1(it.session_clock?.open_to_close_ratio, "x")}</b><br>` +
        forensicBadge(it.forensic_regime);
      tip.style.display = "block";
      const px = (+el.getAttribute("cx") / W) * box.width;
      const py = (+el.getAttribute("cy") / H) * box.height;
      tip.style.left = `${Math.max(4, Math.min(px + 10, box.width - tip.offsetWidth - 6))}px`;
      tip.style.top = `${Math.max(4, py - 70)}px`;
    });
    el.addEventListener("pointerleave", () => { tip.style.display = "none"; });
  });
}

function renderForensicsSection() {
  const fx = REPORT.retail_vs_pro_forensics;
  if (!fx) {
    $("forensics-kpis").innerHTML = "";
    $("forensics-table").innerHTML = `<p class="empty">Forensics haven't run yet. They appear after the next evening research run.</p>`;
    return;
  }
  const s = fx.summary || {};
  const tickers = fx.tickers || [];
  $("forensics-asof").textContent = fx.as_of ? `as of ${fx.as_of}` : "";
  const avgBad = tickers.length ? tickers.reduce((a, r) => a + r.retail_bad_data_score, 0) / tickers.length : 0;
  const settled = (v) => (v == null ? "waiting for results" : `${v >= 0 ? "+" : ""}${Number(v).toFixed(2)}% vs. SPY next day`);
  $("forensics-kpis").innerHTML = [
    kpi("Tickers checked", String(s.tickers_audited ?? tickers.length), "crowd favorites + core holdings"),
    kpi("Bad-data traps", String(s.bad_data_traps_flagged ?? 0), settled(s.settled_trap_calls_avg_vs_spy_1d), (s.bad_data_traps_flagged || 0) > 0 ? "neg" : ""),
    kpi("Pro-backed names", String(s.pro_backed_accumulations ?? 0), settled(s.settled_pro_calls_avg_vs_spy_1d), "pos"),
    kpi("Average bad-data score", avgBad.toFixed(1), "0 = pro-like, 100 = pure hype"),
    kpi("Crowd calls audited", String(s.crowd_calls_audited ?? 0), "from the Crowd watcher"),
  ].join("");

  renderForensicsScatter($("forensics-chart"), tickers);

  $("forensics-legend").innerHTML = Object.entries(FORENSIC_REGIMES)
    .map(([key, [, , , text]]) => {
      const n = tickers.filter((t) => t.forensic_regime === key).length;
      return `<p style="margin:0 0 10px">${forensicBadge(key)} <span class="muted">(${n})</span><br><span class="muted">${esc(text)}</span></p>`;
    })
    .join("");

  const filter = $("forensics-filter").value;
  const rows = tickers
    .filter((t) => filter === "all" || (FORENSIC_GROUPS[filter] || []).includes(t.forensic_regime))
    .slice()
    .sort((a, b) => (b.retail_bad_data_score - b.pro_conviction_score) - (a.retail_bad_data_score - a.pro_conviction_score));

  $("forensics-table").innerHTML = table(
    [
      { label: "Ticker", html: (r) => `<a class="ticker" href="${chartUrl(r.ticker)}" target="_blank" rel="noopener">${esc(r.ticker)}</a>` },
      { label: "Price", num: 1, get: (r) => (r.price == null ? "—" : usd(r.price)) },
      { label: "5d", num: 1, cls: (r) => tone(r.ret_5d_pct), get: (r) => signed(r.ret_5d_pct) },
      { label: "Bad-data", num: 1, cls: (r) => (r.retail_bad_data_score >= 52 ? "neg" : ""), get: (r) => num1(r.retail_bad_data_score) },
      { label: "Pro", num: 1, cls: (r) => (r.pro_conviction_score >= 55 ? "pos" : ""), get: (r) => num1(r.pro_conviction_score) },
      { label: "Pros are", get: (r) => r.pro_direction },
      { label: "Reddit buzz", num: 1, get: (r) => num1(r.social?.reddit_buzz_x, "x") },
      { label: "Off-exchange", num: 1, get: (r) => num1(r.finra_trf?.trf_off_exchange_pct, "%") },
      { label: "Short-exempt", num: 1, get: (r) => (r.finra_trf?.short_exempt_pct == null ? "—" : `${Number(r.finra_trf.short_exempt_pct).toFixed(2)}%`) },
      { label: "Open/close vol", num: 1, get: (r) => num1(r.session_clock?.open_to_close_ratio, "x") },
      { label: "Pattern", html: (r) => forensicBadge(r.forensic_regime) },
      { label: "Bot", get: (r) => FORENSIC_ACTIONS[r.bot_action] || r.bot_action },
      { label: "Why", get: (r) => (r.evidence || []).join(" · ") },
    ],
    rows,
    "No tickers match this filter."
  );

  const calls = fx.audited_crowd_calls || [];
  const beat = (v) => (v == null || !isFinite(v) ? "waiting" : `${v >= 0 ? "+" : ""}${Number(v).toFixed(1)}% vs. SPY`);
  $("forensics-calls").innerHTML = table(
    [
      { label: "Day", get: (r) => r.day },
      { label: "Ticker", get: (r) => r.ticker },
      { label: "Crowd said", get: (r) => `${r.crowd_direction || "?"} (${r.crowd_reason || "—"})` },
      { label: "Buzz", num: 1, get: (r) => num1(r.buzz_x, "x") },
      { label: "Price", num: 1, get: (r) => (r.call_price == null ? "—" : usd(r.call_price)) },
      { label: "Bad-data", num: 1, get: (r) => num1(r.retail_bad_data_score) },
      { label: "Pro", num: 1, get: (r) => num1(r.pro_conviction_score) },
      { label: "Off-exchange", num: 1, get: (r) => num1(r.trf_off_exchange_pct, "%") },
      { label: "Verdict", html: (r) => forensicBadge(r.forensic_regime) },
      { label: "Next day", num: 1, cls: (r) => tone(r.beat_spy_1d), get: (r) => beat(r.beat_spy_1d) },
      { label: "Next week", num: 1, cls: (r) => tone(r.beat_spy_5d), get: (r) => beat(r.beat_spy_5d) },
    ],
    calls,
    "No crowd calls logged yet."
  );
}

function renderEventsSection() {
  const scenarios = REPORT.phase3_event_shocks.scenarios;
  const sel = $("scenario-select");
  if (!sel.options.length) {
    sel.innerHTML = Object.values(scenarios)
      .map((s) => `<option value="${esc(s.id)}">${esc(s.title)}</option>`)
      .join("");
  }
  const sc = scenarios[sel.value] || Object.values(scenarios)[0];
  const q = ($("ticker-filter").value || "").trim().toLowerCase();

  $("scenario-headline").innerHTML =
    `<b>Scenario:</b> ${esc(sc.headline)} · <span class="muted">News feed: ${esc(sc.news_source)} (Z_news = ${sc.z_news >= 0 ? "+" : ""}${sc.z_news.toFixed(2)})</span>`;

  const filtered = sc.rows.filter(
    (r) =>
      !q ||
      r.ticker.toLowerCase().includes(q) ||
      r.name.toLowerCase().includes(q) ||
      r.bucket.toLowerCase().includes(q) ||
      r.regime.toLowerCase().includes(q)
  );

  $("scenario-table").innerHTML = table(
    [
      { label: "Ticker", html: (r) => `<a class="ticker" href="${chartUrl(r.ticker)}" target="_blank" rel="noopener">${esc(r.ticker)}</a> <span class="muted">${esc(r.name)}</span>` },
      { label: "Impact Layer", get: (r) => r.bucket.replaceAll("_", " ") },
      { label: "Close", num: 1, get: (r) => usd(r.close) },
      { label: "1D / 5D", num: 1, html: (r) => `<span class="${tone(r.ret_1d_pct)}">${pct(r.ret_1d_pct)}</span> / <span class="${tone(r.ret_5d_pct)}">${pct(r.ret_5d_pct)}</span>` },
      { label: "Wiki Z_attn", num: 1, get: (r) => `${r.z_attn >= 0 ? "+" : ""}${r.z_attn.toFixed(2)} (${r.wiki_views.toLocaleString()})` },
      { label: "Z_retail", num: 1, cls: (r) => tone(r.z_retail), get: (r) => (r.z_retail >= 0 ? "+" : "") + r.z_retail.toFixed(2) },
      { label: "Z_pro", num: 1, cls: (r) => tone(r.z_pro), get: (r) => (r.z_pro >= 0 ? "+" : "") + r.z_pro.toFixed(2) },
      { label: "Div D", num: 1, html: (r) => `<b>${r.divergence_D >= 0 ? "+" : ""}${r.divergence_D.toFixed(2)}</b>` },
      { label: "< 5d VWAP?", html: (r) => r.exhausted ? `<span class="badge yellow">Exhausted</span>` : `<span class="muted">Above</span>` },
      { label: "Regime", html: (r) => regimeBadge(r.regime) },
      { label: "Guardrailed Action", html: (r) => actionBadge(r.action) },
      { label: "1.5x ATR Stop", num: 1, get: (r) => `${r.stop_distance_pct.toFixed(2)}%` },
    ],
    filtered,
    "No tickers match your filter."
  );
}

function renderShmitaSection() {
  render99YrSimulator();
  renderGlobalHeatmap();
  renderShmitaAuditTables();
}

function render99YrSimulator() {
  // Independent browser self-check against Python reference runs
  const py = REPORT.shmita_explorer.python_verification;
  const chk1 = simulate99YrJS({ startYear: 1928, trimPct: 0, taxable: false, useTbills: true, ex1931: false, ex2008: false });
  const chk2 = simulate99YrJS({ startYear: 1928, trimPct: 100, taxable: false, useTbills: true, ex1931: false, ex2008: false });
  const chk3 = simulate99YrJS({ startYear: 1928, trimPct: 20, taxable: true, useTbills: true, ex1931: false, ex2008: false });
  const chk4 = simulate99YrJS({ startYear: 1928, trimPct: 100, taxable: false, useTbills: true, ex1931: true, ex2008: true });
  const ok =
    Math.abs(chk1.postLiq - py.bh_ira_1928_2026) < 1 &&
    Math.abs(chk2.postLiq - py.strict_tbill_ira_1928_2026) < 1 &&
    Math.abs(chk3.postLiq - py.tilt20_taxable_1928_2026) < 1 &&
    Math.abs(chk4.postLiq - py.strict_excl_1931_2008_ira) < 1;

  $("py-verify-badge").innerHTML = ok
    ? `<span class="badge green">✓ Browser &amp; Python math agree (1928–2026)</span>`
    : `<span class="badge red">Verification mismatch</span>`;

  const baseOpts = {
    startYear: simState.startYear,
    taxable: simState.taxable,
    useTbills: simState.useTbills,
    ex1931: simState.ex1931,
    ex2008: simState.ex2008,
  };
  const bh = simulate99YrJS({ ...baseOpts, trimPct: 0 });
  const strict = simulate99YrJS({ ...baseOpts, trimPct: 100 });
  const custom = simulate99YrJS({ ...baseOpts, trimPct: simState.trimPct });

  $("sim-kpis").innerHTML =
    kpi(
      "Buy & Hold S&P 500",
      shortUsd(bh.postLiq),
      `CAGR ${bh.cagr.toFixed(2)}% · Max DD ${bh.maxDD.toFixed(1)}% · Calmar ${bh.calmar.toFixed(3)}`
    ) +
    kpi(
      `Custom Tilt (${simState.trimPct}% Trim Yr 7)`,
      shortUsd(custom.postLiq),
      `CAGR ${custom.cagr.toFixed(2)}% · Max DD ${custom.maxDD.toFixed(1)}% · Calmar ${custom.calmar.toFixed(3)}`,
      custom.postLiq >= bh.postLiq ? "pos" : "neg"
    ) +
    kpi(
      "Strict 100% Shmita Exit",
      shortUsd(strict.postLiq),
      `CAGR ${strict.cagr.toFixed(2)}% · Max DD ${strict.maxDD.toFixed(1)}% · Calmar ${strict.calmar.toFixed(3)}`,
      strict.postLiq >= bh.postLiq ? "pos" : "neg"
    );

  multiLineChart($("sim-growth-chart"), {
    labels: bh.years,
    shmitaFlags: strict.flags,
    logScale: simState.logScale,
    yFmt: shortUsd,
    series: [
      { label: "Strict 100% Shmita Exit", color: "#00c896", width: 2.2, values: strict.curve },
      { label: `Custom ${simState.trimPct}% Shmita Trim`, color: "#38bdf8", width: 2.0, values: custom.curve },
      { label: "Buy & Hold S&P 500 ($10k start)", color: "#a8a8a8", dash: "5 4", width: 1.7, values: bh.curve },
    ],
  });

  multiLineChart($("sim-dd-chart"), {
    labels: bh.years,
    shmitaFlags: strict.flags,
    logScale: false,
    height: 195,
    refLine: 0,
    yFmt: (v) => `${v.toFixed(0)}%`,
    series: [
      { label: "Strict Shmita Drawdown", color: "#00c896", width: 2.0, values: strict.dds },
      { label: `Custom ${simState.trimPct}% Trim Drawdown`, color: "#38bdf8", width: 1.8, values: custom.dds },
      { label: "Buy & Hold Drawdown", color: "#ff4d4d", dash: "4 3", width: 1.6, values: bh.dds },
    ],
  });
}

function renderGlobalHeatmap() {
  const sh = REPORT.shmita_explorer;
  const cycles = sh.global_cycles;
  const markets = sh.global_9_markets;

  const cellStyle = (val) => {
    if (val == null) return "";
    if (val >= 0) {
      const a = Math.min(0.42, 0.08 + Math.abs(val) / 90);
      return `background:rgba(0,200,150,${a.toFixed(2)});color:#e6fff8`;
    }
    const a = Math.min(0.48, 0.08 + Math.abs(val) / 80);
    return `background:rgba(255,77,77,${a.toFixed(2)});color:#ffe8e8`;
  };

  let html = `<div class="table-wrap"><table class="stack"><thead><tr><th>Global Market</th><th>Class</th>` +
    cycles.map((c) => `<th class="num">${esc(c)}</th>`).join("") +
    `<th class="num">Avg</th></tr></thead><tbody>`;

  markets.forEach((m) => {
    const vals = [];
    const cells = cycles.map((c) => {
      const d = m.cycles[c];
      const v = d ? d[globalMetric] : null;
      if (v != null) vals.push(v);
      const isSel = selectedGlobalCell.marketId === m.id && selectedGlobalCell.cycle === c;
      if (v == null) return `<td class="num muted">—</td>`;
      return `<td data-label="${esc(c)}" class="hm-cell${isSel ? " sel" : ""}" data-mid="${esc(m.id)}" data-cyc="${esc(c)}" style="${cellStyle(v)}">${v > 0 ? "+" : ""}${v.toFixed(1)}%</td>`;
    }).join("");
    const avg = vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
    html += `<tr><td><b>${esc(m.name)}</b></td><td class="muted">${esc(m.asset_class)}</td>${cells}` +
      `<td class="num ${avg != null ? tone(avg) : "muted"}"><b>${avg != null ? `${avg > 0 ? "+" : ""}${avg.toFixed(1)}%` : "—"}</b></td></tr>`;
  });
  html += `</tbody></table></div>`;
  $("global-heatmap-table").innerHTML = html;

  const updateDetail = () => {
    const mk = markets.find((x) => x.id === selectedGlobalCell.marketId) || markets[0];
    const cd = mk?.cycles?.[selectedGlobalCell.cycle];
    if (mk && cd) {
      $("global-cell-detail").innerHTML =
        `<b>${esc(mk.name)} (${esc(selectedGlobalCell.cycle)}):</b> Year Before <b>${pct(cd.pre)}</b> · ` +
        `Shmita Year <b class="${tone(cd.shmita)}">${pct(cd.shmita)}</b> · Year After <b>${pct(cd.post)}</b> · ` +
        `Max Drawdown <b class="neg">${cd.dd.toFixed(1)}%</b> — <span class="pos">${esc(cd.driver)}</span>`;
    }
  };
  updateDetail();

  $("global-heatmap-table").querySelectorAll(".hm-cell").forEach((td) => {
    td.addEventListener("click", () => {
      selectedGlobalCell = { marketId: td.dataset.mid, cycle: td.dataset.cyc };
      renderGlobalHeatmap();
    });
  });
}

function renderShmitaAuditTables() {
  const sh = REPORT.shmita_explorer;
  const sp = sh.sp500_annual_tr;
  const tb = sh.tbill_annual;

  const auditRows = sh.cycles_99yr.map((c) => {
    const spR = Number(sp[String(c.year)] || 0) * 100;
    const tbR = Number(tb[String(c.year)] || 0) * 100;
    const edge = tbR - spR;
    return { ...c, spR, tbR, edge };
  });

  $("cycles-14-table").innerHTML = table(
    [
      { label: "Year", html: (r) => `<b>${r.year}</b> <span class="muted">(${r.heb})</span>` },
      { label: "S&P 500 TR", num: 1, cls: (r) => tone(r.spR), get: (r) => pct(r.spR) },
      { label: "3M T-Bill", num: 1, get: (r) => pct(r.tbR, false) },
      { label: "T-Bill Edge", num: 1, cls: (r) => tone(r.edge), get: (r) => pct(r.edge) },
      { label: "Macro Driver", cls: () => "wrap", get: (r) => r.context },
    ],
    auditRows
  );

  $("roadmap-table").innerHTML = table(
    [
      { label: "Cycle Yr", html: (r) => `<b>Year ${r.cycle_year}</b> (${r.heb})` },
      { label: "Rosh Hashanah Window", get: (r) => r.window },
      { label: "Hist. Avg", num: 1, cls: (r) => tone(r.hist_avg_pct), get: (r) => pct(r.hist_avg_pct) },
      {
        label: "Status",
        html: (r) => {
          const cls = r.status === "Current Window" ? "green" : r.status === "Next Shmita Year" ? "yellow" : "gray";
          return `<span class="badge ${cls}">${esc(r.status)}</span>`;
        },
      },
    ],
    sh.roadmap_2025_2030
  );

  $("rh-12-table").innerHTML = table(
    [
      { label: "RH Cycle", get: (r) => r.cycle },
      { label: "Pre-Yr", num: 1, cls: (r) => tone(r.pre_pct), get: (r) => pct(r.pre_pct) },
      { label: "Shmita", num: 1, cls: (r) => tone(r.shmita_pct), get: (r) => pct(r.shmita_pct) },
      { label: "Post-Yr", num: 1, cls: (r) => tone(r.post_pct), get: (r) => pct(r.post_pct) },
      { label: "Peak→Low DD", num: 1, cls: () => "neg", get: (r) => `${r.dd_pct.toFixed(1)}%` },
      { label: "Event", cls: () => "wrap", get: (r) => r.event },
    ],
    sh.rosh_hashanah_12_cycles
  );
}

// ── View Switching & Event Wiring ───────────────────────────────────────────

function applyViewFilter() {
  document.querySelectorAll("#view-tabs button").forEach((b) => {
    b.classList.toggle("on", b.dataset.view === activeView);
  });
  document.querySelectorAll(".section-block").forEach((sec) => {
    sec.hidden = activeView !== "all" && sec.dataset.sec !== activeView;
  });
  if (!REPORT) return;
  // Re-render visible SVG charts so clientWidth reflects unhidden containers
  if (activeView === "all" || activeView === "bot") renderBotOverlay();
  if (activeView === "all" || activeView === "macro") renderMacroHistoryChart();
  if (activeView === "all" || activeView === "crowd") renderCrowdSection();
  if (activeView === "all" || activeView === "shmita") render99YrSimulator();
  if (activeView === "all" || activeView === "forensics") renderForensicsSection();
}

function wireControls() {
  $("view-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-view]");
    if (!btn) return;
    activeView = btn.dataset.view;
    applyViewFilter();
  });

  $("upg-scale").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-scale]");
    if (!btn) return;
    upgScale = btn.dataset.scale;
    document.querySelectorAll("#upg-scale button").forEach((b) => b.classList.toggle("on", b === btn));
    renderBotOverlay();
  });

  $("macro-series-select").addEventListener("change", renderMacroHistoryChart);

  $("oos-acct-toggle").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-acct]");
    if (!btn) return;
    oosAcctFilter = btn.dataset.acct;
    document.querySelectorAll("#oos-acct-toggle button").forEach((b) => b.classList.toggle("on", b === btn));
    renderOosStrategyTable();
  });

  $("cot-market-select").addEventListener("change", renderCotChart);
  $("forensics-filter").addEventListener("change", renderForensicsSection);
  $("scenario-select").addEventListener("change", renderEventsSection);
  $("ticker-filter").addEventListener("input", renderEventsSection);

  $("sim-era").addEventListener("change", (e) => { simState.startYear = Number(e.target.value); render99YrSimulator(); });
  $("sim-tax").addEventListener("change", (e) => { simState.taxable = e.target.value === "taxable"; render99YrSimulator(); });
  $("sim-cash").addEventListener("change", (e) => { simState.useTbills = e.target.value === "tbills"; render99YrSimulator(); });
  $("sim-trim").addEventListener("input", (e) => {
    simState.trimPct = Number(e.target.value);
    $("sim-trim-val").textContent = `${simState.trimPct}%`;
    render99YrSimulator();
  });
  $("sim-ex1931").addEventListener("change", (e) => { simState.ex1931 = e.target.checked; render99YrSimulator(); });
  $("sim-ex2008").addEventListener("change", (e) => { simState.ex2008 = e.target.checked; render99YrSimulator(); });
  $("sim-log").addEventListener("change", (e) => { simState.logScale = e.target.checked; render99YrSimulator(); });

  $("global-metric-seg").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-m]");
    if (!btn) return;
    globalMetric = btn.dataset.m;
    document.querySelectorAll("#global-metric-seg button").forEach((b) => b.classList.toggle("on", b === btn));
    renderGlobalHeatmap();
  });

  let resizeTimer = null;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (REPORT) applyViewFilter(); }, 140);
  });
}

// ── Boot & Live paper-data Sync ─────────────────────────────────────────────

async function tryReadPaperData(path) {
  try {
    if (LOCAL_DATA) {
      const r = await fetch(LOCAL_DATA.replace(/\/?$/, "/") + path);
      return r.ok ? JSON.parse(await r.text()) : null;
    }
    const t = await readRepoFile(path, "paper-data");
    return t ? JSON.parse(t) : null;
  } catch {
    return null;
  }
}

async function boot() {
  wireControls();
  const [bundledResp, liveResearch, liveFundState, liveFundSummary] = await Promise.all([
    fetch("research.json", { cache: "no-store" }),
    tryReadPaperData("research/latest.json"),
    tryReadPaperData("fund/state.json"),
    tryReadPaperData("fund/summary.json"),
  ]);

  if (!bundledResp.ok && !liveResearch) {
    throw new Error("Could not load research.json or paper-data research/latest.json.");
  }
  const bundled = bundledResp.ok ? await bundledResp.json() : null;
  REPORT =
    liveResearch && (!bundled || liveResearch.meta?.as_of >= bundled.meta?.as_of)
      ? liveResearch
      : bundled;

  // Overlay freshest live Autopilot cash & sleeve holdings from paper-data if available
  if (liveFundState?.sleeves && REPORT?.phase4_bot_overlay) {
    const ov = REPORT.phase4_bot_overlay;
    let idle = 0;
    ov.live_sleeves.forEach((row) => {
      const sl = liveFundState.sleeves[row.sleeve];
      if (!sl) return;
      const held = Object.entries(sl.pos || {}).filter(([, q]) => Number(q) > 1e-6).map(([t]) => t);
      row.cash_usd = Number(sl.cash || 0);
      row.holding = held.length ? held.join(", ") : "Cash (0%)";
      if (!held.length && row.cash_usd > 100) idle += row.cash_usd;
    });
    ov.fund_connected = true;
    ov.fund_as_of = liveFundSummary?.as_of || liveFundState.last_day || ov.fund_as_of;
    if (liveFundSummary?.value != null) ov.fund_value_usd = Number(liveFundSummary.value);
    ov.idle_cash_usd = idle;
    ov.projected_annual_sgov_yield_usd = Math.round(idle * (ov.tbill_3m_yield_pct / 100) * 100) / 100;
  }

  renderTopHeaderAndKpis();
  renderBotOverlay();
  renderMacroSection();
  renderCrowdSection();
  renderForensicsSection();
  renderEventsSection();
  renderShmitaSection();
}

boot().catch((err) => {
  $("research-notice").innerHTML = `<div class="notice err"><b>Could not load research data:</b> ${esc(err.message)}</div>`;
});
