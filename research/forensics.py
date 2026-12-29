"""
5-Pillar Forensic Engine: Separating Non-Professional ("Bad-Data") Retail Flow
from Institutional Broker & Professional Desk Execution.

Hypothesis tested & measured:
  Average / non-professional traders disproportionately react to noisy, late,
  or unverified social/news catalysts (Reddit surges, StockTwits 'vibe'/'tip'
  echo chambers, recycled headlines), routing marketable orders off-exchange
  through retail wholesalers and crowding the opening 30 minutes / extended
  hours. Institutional brokers and professional desks execute across lit
  exchanges, midday VWAP schedules, and the 15:30-16:00 ET closing auction,
  respecting $5 / liquidity mandates and moving sector ETFs & futures together.

Five Measurable Pillars:
  1. Bad-Data Catalyst & Stale-News Score (ApeWisdom Reddit share-of-talk surge,
     StockTwits vibe/tip/fear skew, News/Wiki velocity, late run-up chase flag)
  2. FINRA RegSHO Off-Exchange Wholesaler Footprint (TRF share of total volume,
     dealer short-internalization ratio & 10d z-score, RegSHO short-exempt %)
  3. 5-Minute Intraday Session-Clock Split (Extended-hours %, Open-30m retail
     rush vs. Close-30m MOC institutional share, intraday VWAP hold vs. gap-fade)
  4. Institutional Mandate & Structural Trap Filter (<$5 penny exclusion, thin
     dollar volume, 3x daily-reset leveraged decay ETFs, ticker-confusion funds)
  5. Sector ETF & CFTC Institutional Futures Reality Check (isolated lone-ticker
     hype vs. coordinated sector & Large-Speculator institutional flow)
"""

from __future__ import annotations

import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import requests

from fund.data import ET
from research import feeds as F
from research.models import rolling_zscore

UA_WEB = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) TradeBot-Paper/1.0"}

LEVERAGED_RETAIL_ETFS = {
    "TQQQ", "SQQQ", "SOXL", "SOXS", "UPRO", "SPXU", "LABU", "LABD",
    "BOIL", "KOLD", "UVXY", "UVIX", "SVIX", "TSLL", "NVDL", "MSTU", "MSTX",
}
NAME_TRAP_TICKERS = {"HERZ", "CUBA"}

THEME_SECTOR_ETF: dict[str, str] = {
    "Whole market": "SPY",
    "AI and chips": "SMH",
    "Big tech": "XLK",
    "Crypto": "IBIT",
    "Quantum": "IWM",
    "Meme stocks": "IWM",
    "Space": "XLI",
    "Energy and metals": "XLE",
    "Banks and finance": "XLF",
    "Drugs and health": "XLV",
    "Software": "XLK",
    "Tech hardware": "SMH",
    "Shops and leisure": "XLY",
}

TICKER_SECTOR_OVERRIDE: dict[str, str] = {
    "GLD": "GLD", "SLV": "GLD", "GDX": "GLD",
    "USO": "XLE", "XLE": "XLE", "XOM": "XLE", "CVX": "XLE",
    "LMT": "XLI", "RTX": "XLI", "AAL": "XLI", "JETS": "XLI",
    "CCL": "XLY", "RCL": "XLY", "AMZN": "XLY", "GPRO": "IWM", "XRX": "IWM",
    "NVDA": "SMH", "MU": "SMH", "AMD": "SMH", "AVGO": "SMH", "TSM": "SMH", "SOXL": "SMH",
    "QQQ": "QQQ", "TQQQ": "QQQ", "SPY": "SPY", "SVXY": "SPY",
    "IBIT": "IBIT", "MSTR": "IBIT", "COIN": "IBIT",
    "TLT": "TLT", "SGOV": "SGOV", "HYG": "HYG", "XLU": "XLU",
    "EFA": "EFA", "EEM": "EEM", "ILF": "EEM", "PICK": "XLE", "UUP": "SPY",
}

TIP_RE = re.compile(
    r"\b(buy(ing)?|bought|add(ed|ing)|load(ed|ing)|accumulat\w+|calls?|price targets?|pt|targets?|entry|breakouts?|support|resistance|squeez\w+|undervalued|catalysts?|dd|earnings play|swing)\b",
    re.I,
)
FEAR_RE = re.compile(
    r"\b(crash\w*|dump\w*|tank(ed|ing|s)?|puts?|short(ed|ing)?(?! (squeez|interest|term))|scam|bag ?hold\w*|bags|overvalued|bubble|panic\w*|sell(ing)?|sold|bankrupt\w*|dilut\w*|rug ?pull\w*|recession|collaps\w*|bleed\w*|worthless|rip)\b",
    re.I,
)
VIBE_RE = re.compile(
    r"\b(moon\w*|rockets?|yolo|lfg|lets? go+|let's go+|diamond hands?|gut|feel(s|ing)?|vibes?|apes?|tendies|send it|lambo|printing|trust me|ez|easy money)\b|[\U0001F680\U0001F48E\U0001F315\U0001F525\U0001F911\U0001F98D]",
    re.I,
)
COMMON_WORDS = set(
    "A ALL AM AN ANY ARE AT BE BIG BY CAN CIA DD DO EU EV FOR FUN GO GOOD HAS HE ICE IT JUST LIFE LOVE MAGA MAN NEW NEXT NICE NOW OLD ON ONE OPEN OR OUT PLAY PM PUMP REAL RUN SAFE SEE SO TA TECH TELL TRUE TWO UK UP US USA VERY WELL WIN WORK YOU".split()
)


TRAP_REGIMES = ("BAD_DATA_RETAIL_TRAP", "PRO_EXIT_LIQUIDITY")
PRO_REGIMES = ("QUIET_BROKER_ACCUMULATION", "PRO_CONFIRMED_CATALYST")


def _num_or_none(v) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


# ── 1. Live Social Buzz & Crowd Calls (Supabase + ApeWisdom / StockTwits) ───

def fetch_live_social_and_calls(supabase_cfg_path: Path = Path("site/assets/supabase.json")) -> tuple[dict[str, dict], list[dict]]:
    """
    Reads live hourly Reddit + StockTwits data (`crowd_now` and `crowd_calls`)
    from the public read-only Supabase view, supplementing with direct ApeWisdom
    top-200 Reddit counts so non-crowd tickers also get exact Reddit buzz scores.
    """
    crowd_by_ticker: dict[str, dict] = {}
    calls: list[dict] = []

    if supabase_cfg_path.exists():
        try:
            cfg = json.loads(supabase_cfg_path.read_text())
            base = cfg["url"]
            hdr = {"apikey": cfg["publishable_key"]}
            r_now = requests.get(f"{base}/rest/v1/crowd_now?order=mentions.desc&limit=100", headers=hdr, timeout=10)
            if r_now.ok:
                for row in r_now.json():
                    t = str(row.get("ticker", "")).upper()
                    if t:
                        crowd_by_ticker[t] = row
            r_calls = requests.get(f"{base}/rest/v1/crowd_calls?order=day.desc,buzz.desc&limit=120", headers=hdr, timeout=10)
            if r_calls.ok:
                calls = r_calls.json()
        except Exception:  # noqa: BLE001
            pass

    # Direct ApeWisdom top-200 Reddit mentions so every tracked ticker gets Reddit share-of-talk
    reddit_rows: list[dict] = []
    for page in (1, 2):
        try:
            r = requests.get(f"https://apewisdom.io/api/v1.0/filter/all-stocks/page/{page}", headers=UA_WEB, timeout=10)
            if r.ok:
                for item in r.json().get("results") or []:
                    sym = str(item.get("ticker", "")).upper()
                    if re.fullmatch(r"[A-Z]{1,5}", sym) and sym not in COMMON_WORDS:
                        reddit_rows.append(
                            {
                                "ticker": sym,
                                "name": str(item.get("name") or "")[:60],
                                "mentions": int(item.get("mentions") or 0),
                                "before": int(item.get("mentions_24h_ago") or 0),
                            }
                        )
        except Exception:  # noqa: BLE001
            continue

    tot_now = sum(x["mentions"] for x in reddit_rows)
    tot_bef = sum(x["before"] for x in reddit_rows)
    for x in reddit_rows:
        t = x["ticker"]
        usual = (x["before"] / tot_bef * tot_now) if (tot_now > 0 and tot_bef > 0) else x["mentions"]
        buzz = round((x["mentions"] + 3.0) / (usual + 3.0), 2) if x["mentions"] > 0 else 0.0
        if t not in crowd_by_ticker:
            crowd_by_ticker[t] = {
                "ticker": t,
                "name": x["name"],
                "theme": "Other",
                "mentions": x["mentions"],
                "mentions_before": x["before"],
                "buzz": buzz,
                "messages": 0,
                "bull": 0,
                "bear": 0,
                "tip": 0,
                "fear": 0,
                "vibe": 0,
                "mood": "quiet",
                "reason": None,
            }
        elif not crowd_by_ticker[t].get("mentions") and x["mentions"]:
            crowd_by_ticker[t]["mentions"] = x["mentions"]
            crowd_by_ticker[t]["buzz"] = buzz

    return crowd_by_ticker, calls


def _fetch_stocktwits_mood_fallback(ticker: str) -> dict | None:
    """Fetches latest 30 StockTwits posts if ticker wasn't already in crowd_now."""
    try:
        r = requests.get(f"https://api.stocktwits.com/api/2/streams/symbol/{quote(ticker)}.json", headers=UA_WEB, timeout=8)
        if not r.ok:
            return None
        msgs = r.json().get("messages") or []
        m = {"messages": 0, "bull": 0, "bear": 0, "tip": 0, "fear": 0, "vibe": 0}
        now_ms = datetime.now().timestamp() * 1000.0
        for x in msgs:
            try:
                ts = datetime.fromisoformat(str(x.get("created_at", "")).replace("Z", "+00:00")).timestamp() * 1000.0
                if now_ms - ts > 48 * 3600e3:
                    continue
            except Exception:  # noqa: BLE001
                pass
            txt = re.sub(r"https?:\S+", "", str(x.get("body") or ""))
            tag = ((x.get("entities") or {}).get("sentiment") or {}).get("basic")
            m["messages"] += 1
            if tag == "Bullish":
                m["bull"] += 1
            elif tag == "Bearish":
                m["bear"] += 1
            if TIP_RE.search(txt):
                m["tip"] += 1
            if FEAR_RE.search(txt):
                m["fear"] += 1
            if VIBE_RE.search(txt):
                m["vibe"] += 1
        tags = m["bull"] + m["bear"]
        share = (m["bull"] / tags) if tags else 0.5
        mood = "quiet" if tags < 6 else ("up" if share >= 0.75 else ("down" if share <= 0.45 else "split"))
        top_kind = max(("tip", "fear", "vibe"), key=lambda k: m[k])
        return {**m, "mood": mood, "reason": top_kind if m[top_kind] >= 2 else None}
    except Exception:  # noqa: BLE001
        return None


# ── 2. FINRA RegSHO Daily Off-Exchange Wholesaler (TRF) Volume ──────────────

def fetch_finra_regsho_history(end_day: date, lookback_calendar_days: int = 18) -> dict[str, list[dict]]:
    """
    Downloads recent daily FINRA CNMS (Consolidated TRF off-exchange) RegSHO
    short-sale volume files (`CNMSshvolYYYYMMDD.txt`, ~530KB/day, no API key).
    Returns {ticker: [{day, short_vol, exempt_vol, trf_vol, short_ratio, exempt_ratio}]}.
    """
    cand_dates = [
        end_day - timedelta(days=k)
        for k in range(lookback_calendar_days, -1, -1)
        if (end_day - timedelta(days=k)).weekday() < 5
    ][-12:]

    def _one_day(d: date) -> tuple[str, str | None]:
        ymd = d.strftime("%Y%m%d")
        url = f"https://cdn.finra.org/equity/regsho/daily/CNMSshvol{ymd}.txt"
        try:
            r = requests.get(url, headers=UA_WEB, timeout=10)
            if r.status_code == 200 and "Symbol|ShortVolume" in r.text[:120]:
                return d.isoformat(), r.text
        except Exception:  # noqa: BLE001
            pass
        return d.isoformat(), None

    with ThreadPoolExecutor(max_workers=6) as ex:
        raw_days = [(d_iso, txt) for d_iso, txt in ex.map(_one_day, cand_dates) if txt]

    by_sym: dict[str, list[dict]] = {}
    for d_iso, txt in sorted(raw_days, key=lambda x: x[0]):
        for line in txt.splitlines()[1:]:
            parts = line.split("|")
            if len(parts) < 5:
                continue
            sym = parts[1].strip().upper()
            try:
                sh = float(parts[2])
                ex_v = float(parts[3])
                tot = float(parts[4])
            except ValueError:
                continue
            if tot <= 0:
                continue
            by_sym.setdefault(sym, []).append(
                {
                    "day": d_iso,
                    "short_vol": sh,
                    "exempt_vol": ex_v,
                    "trf_vol": tot,
                    "short_ratio": sh / tot,
                    "exempt_ratio": ex_v / tot,
                }
            )
    return by_sym


# ── 3. Yahoo 5-Minute Intraday Session-Clock Footprint (Pre/Open/Mid/Close/Post) ─

def fetch_intraday_session_clock(symbol: str) -> dict | None:
    """
    Decomposes 5 days of 5-minute bars (`includePrePost=true`) into:
      - Extended hours (04:00-09:30 & 16:00-20:00 ET): retail news/headline habitat (~48% retail)
      - Opening 30m (09:30-10:00 ET): retail emotional market-order rush
      - Midday (10:00-15:30 ET): institutional TWAP/VWAP execution
      - Closing 30m (15:30-16:00 ET): institutional MOC / closing-bell settlement
      - Latest session intraday dollar VWAP hold vs. morning gap-and-fade
    """
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol)}"
    try:
        r = requests.get(
            url,
            params={"interval": "5m", "range": "5d", "includePrePost": "true"},
            headers=UA_WEB,
            timeout=12,
        )
        if not r.ok:
            return None
        res = r.json()["chart"]["result"][0]
        ts_list = res.get("timestamp") or []
        q = (res.get("indicators") or {}).get("quote", [{}])[0]
        if len(ts_list) < 20:
            return None
    except Exception:  # noqa: BLE001
        return None

    ext_vol = open30_vol = mid_vol = close30_vol = reg_vol = 0.0
    by_day_reg: dict[str, list[tuple[int, float, float, float, float, float]]] = {}

    for i, ts in enumerate(ts_list):
        o, h, lo, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        v = float(q["volume"][i] or 0.0)
        if None in (o, h, lo, c) or c <= 0:
            continue
        dt_et = datetime.fromtimestamp(ts, ET)
        hm = dt_et.hour * 60 + dt_et.minute
        d_iso = dt_et.date().isoformat()
        if hm < 9 * 60 + 30 or hm >= 16 * 60:
            ext_vol += v
        else:
            reg_vol += v
            if hm < 10 * 60:
                open30_vol += v
            elif hm >= 15 * 60 + 30:
                close30_vol += v
            else:
                mid_vol += v
            by_day_reg.setdefault(d_iso, []).append((hm, float(o), float(h), float(lo), float(c), v))

    if reg_vol <= 0 or not by_day_reg:
        return None

    days_sorted = sorted(by_day_reg)
    latest_d = days_sorted[-1]
    prev_d = days_sorted[-2] if len(days_sorted) >= 2 else None
    prev_close = by_day_reg[prev_d][-1][4] if prev_d and by_day_reg[prev_d] else by_day_reg[latest_d][0][1]

    bars = by_day_reg[latest_d]
    reg_open = bars[0][1]
    reg_close = bars[-1][4]
    vwap_num = sum(((b[2] + b[3] + b[4]) / 3.0) * b[5] for b in bars)
    vwap_den = sum(b[5] for b in bars)
    intraday_vwap = (vwap_num / vwap_den) if vwap_den > 0 else reg_close

    open_bars = [b for b in bars if b[0] < 10 * 60] or [bars[0]]
    close_bars = [b for b in bars if b[0] >= 15 * 60 + 30] or [bars[-1]]
    open30_high = max(b[2] for b in open_bars)
    close30_start = close_bars[0][1]
    close30_ret_pct = (reg_close / close30_start - 1.0) * 100.0 if close30_start > 0 else 0.0
    overnight_gap_pct = (reg_open / prev_close - 1.0) * 100.0 if prev_close > 0 else 0.0
    morning_pop_pct = (open30_high / prev_close - 1.0) * 100.0 if prev_close > 0 else 0.0
    vwap_diff_pct = (reg_close / intraday_vwap - 1.0) * 100.0 if intraday_vwap > 0 else 0.0

    tot_all = ext_vol + reg_vol
    open_pct = (open30_vol / reg_vol) * 100.0
    close_pct = (close30_vol / reg_vol) * 100.0
    open_close_ratio = open_pct / max(1.0, close_pct)

    # Gap-and-fade: morning/overnight pop >= +0.8%, then fades below intraday VWAP & regular open
    gap_and_fade = bool(morning_pop_pct >= 0.80 and vwap_diff_pct <= -0.20 and reg_close < reg_open)
    # Institutional closing bid: solid final-30m share (>=11.5%), positive ramp into 4pm, holding >= VWAP
    closing_bell_bid = bool(close_pct >= 11.5 and close30_ret_pct >= 0.05 and vwap_diff_pct >= -0.05)

    return {
        "session_day": latest_d,
        "ext_hours_vol_pct": round((ext_vol / tot_all) * 100.0, 1),
        "open_30m_vol_pct": round(open_pct, 1),
        "midday_vol_pct": round((mid_vol / reg_vol) * 100.0, 1),
        "close_30m_vol_pct": round(close_pct, 1),
        "open_to_close_vol_ratio": round(open_close_ratio, 2),
        "intraday_vwap": round(intraday_vwap, 3),
        "vwap_diff_pct": round(vwap_diff_pct, 2),
        "morning_pop_pct": round(morning_pop_pct, 2),
        "close_30m_ret_pct": round(close30_ret_pct, 2),
        "gap_and_fade": gap_and_fade,
        "closing_bell_bid": closing_bell_bid,
    }


# ── 4. 5-Pillar Forensic Scoring & Classification ───────────────────────────

def score_ticker_forensics(
    ticker: str,
    name: str,
    theme: str,
    daily_ser: F.OHLCVSeries,
    sector_ser: F.OHLCVSeries | None,
    sector_etf: str,
    social: dict,
    finra_rows: list[dict],
    clock_5m: dict | None,
    wiki_z: float,
    news_z: float,
    sp500_cot_div: float,
) -> dict:
    """
    Combines all 5 pillars into:
      - retail_bad_data_score (0..100)
      - pro_conviction_score  (0..100)
      - forensic_regime & actionable bot_rule
      - plain-English evidence_bullets explaining the exact microstructure fingerprint
    """
    close_px = daily_ser.close[-1]
    prev_px = daily_ser.close[-2] if len(daily_ser.close) >= 2 else close_px
    ret_1d_pct = (close_px / prev_px - 1.0) * 100.0 if prev_px > 0 else 0.0
    ret_5d_pct = (close_px / daily_ser.close[-6] - 1.0) * 100.0 if len(daily_ser.close) >= 6 else ret_1d_pct
    pre_runup_4d_pct = (
        (daily_ser.close[-2] / daily_ser.close[-6] - 1.0) * 100.0
        if len(daily_ser.close) >= 6 and daily_ser.close[-6] > 0
        else 0.0
    )

    recent_dv = sorted(
        c * v for c, v in zip(daily_ser.close[-20:], daily_ser.volume[-20:])
    )
    median_dollar_vol = recent_dv[len(recent_dv) // 2] if recent_dv else 0.0

    # Daily Close Location Value (20d institutional closing conviction)
    clv_20: list[float] = []
    for h, lo, c in zip(daily_ser.high[-20:], daily_ser.low[-20:], daily_ser.close[-20:]):
        rng = h - lo
        clv_20.append((((c - lo) - (h - c)) / rng) if rng > 1e-9 else 0.0)
    avg_clv_5d = sum(clv_20[-5:]) / max(1, len(clv_20[-5:]))

    # 5-day rolling VWAP exhaustion check
    w5 = min(5, len(daily_ser.close))
    vw5_num = sum(
        ((daily_ser.high[-k] + daily_ser.low[-k] + daily_ser.close[-k]) / 3.0) * daily_ser.volume[-k]
        for k in range(1, w5 + 1)
    )
    vw5_den = sum(daily_ser.volume[-k] for k in range(1, w5 + 1))
    vwap_5d = (vw5_num / vw5_den) if vw5_den > 0 else close_px
    below_5d_vwap = close_px < vwap_5d

    # Sector ETF 5d comparison
    sec_ret_5d_pct = (
        (sector_ser.close[-1] / sector_ser.close[-6] - 1.0) * 100.0
        if sector_ser and len(sector_ser.close) >= 6 and sector_ser.close[-6] > 0
        else 0.0
    )
    idio_5d_pct = ret_5d_pct - sec_ret_5d_pct

    # Pillar 1: Social & News "Bad-Data" Catalyst Metrics
    mentions = int(social.get("mentions") or 0)
    buzz = float(social.get("buzz") or 0.0)
    msgs = int(social.get("messages") or 0)
    bull = int(social.get("bull") or 0)
    bear = int(social.get("bear") or 0)
    tip = int(social.get("tip") or 0)
    fear = int(social.get("fear") or 0)
    vibe = int(social.get("vibe") or 0)
    mood = str(social.get("mood") or "quiet")

    vibe_pct = (vibe / msgs * 100.0) if msgs > 0 else 0.0
    tip_pct = (tip / msgs * 100.0) if msgs > 0 else 0.0
    fear_pct = (fear / msgs * 100.0) if msgs > 0 else 0.0
    bull_tag_pct = (bull / (bull + bear) * 100.0) if (bull + bear) >= 4 else 50.0

    z_attn = round(0.6 * wiki_z + 0.4 * news_z, 2)
    stale_news_chase = bool((buzz >= 2.0 or z_attn >= 1.5) and pre_runup_4d_pct >= 6.0 and ret_1d_pct <= 0.0)
    echo_chamber = bool((bull + bear) >= 6 and (bull_tag_pct >= 80.0 or vibe_pct >= 15.0))
    mood_contradiction = bool(mood == "up" and fear > tip and fear >= 2)

    p1_social = (
        _clamp((buzz - 1.0) * 16.0, 0, 42)
        + _clamp(math.log1p(mentions) * 4.0, 0, 18)
        + _clamp(vibe_pct * 0.7 + tip_pct * 0.35, 0, 20)
        + _clamp(max(0.0, z_attn) * 6.0, 0, 15)
        + (12.0 if stale_news_chase else 0.0)
        + (8.0 if echo_chamber or mood_contradiction else 0.0)
    )
    p1_social = _clamp(p1_social)

    # Pillar 2: FINRA Off-Exchange Wholesaler TRF & RegSHO Short-Exempt
    trf_share_pct = 45.0
    short_ratio_pct = 45.0
    exempt_pct = 0.35
    z_finra_short = 0.0
    finra_day = ""
    if finra_rows:
        last_f = finra_rows[-1]
        finra_day = last_f["day"]
        short_ratio_pct = last_f["short_ratio"] * 100.0
        exempt_pct = last_f["exempt_ratio"] * 100.0
        if len(finra_rows) >= 5:
            z_finra_short = rolling_zscore([x["short_ratio"] for x in finra_rows], window=10, min_periods=4)[-1]
        # Match FINRA date to Yahoo daily volume for off-exchange TRF share
        vol_by_day = dict(zip(daily_ser.days, daily_ser.volume))
        cons_vol = vol_by_day.get(finra_day) or daily_ser.volume[-1]
        if cons_vol > 0:
            trf_share_pct = min(98.0, (last_f["trf_vol"] / cons_vol) * 100.0)

    p2_finra_retail = (
        _clamp((trf_share_pct - 42.0) * 1.8, 0, 40)
        + _clamp((short_ratio_pct - 45.0) * 1.6, 0, 28)
        + _clamp((exempt_pct - 0.8) * 6.0, 0, 25)
        + _clamp(max(0.0, z_finra_short) * 5.0, 0, 12)
    )
    p2_finra_retail = _clamp(p2_finra_retail)

    # Pillar 3: 5-Minute Session Clock (Morning/Extended Rush vs. Closing MOC)
    if clock_5m:
        ext_pct = clock_5m["ext_hours_vol_pct"]
        open_pct = clock_5m["open_30m_vol_pct"]
        close_pct = clock_5m["close_30m_vol_pct"]
        oc_ratio = clock_5m["open_to_close_vol_ratio"]
        vwap_diff = clock_5m["vwap_diff_pct"]
        gap_fade = clock_5m["gap_and_fade"]
        close_bid = clock_5m["closing_bell_bid"]
    else:
        ext_pct, open_pct, close_pct, oc_ratio = 1.5, 18.0, 13.0, 1.38
        vwap_diff = (close_px / vwap_5d - 1.0) * 100.0 if vwap_5d > 0 else 0.0
        gap_fade = bool(daily_ser.open[-1] > prev_px * 1.01 and close_px < daily_ser.open[-1])
        close_bid = bool(avg_clv_5d > 0.25 and not below_5d_vwap)

    p3_clock_retail = (
        _clamp((oc_ratio - 1.15) * 16.0, 0, 45)
        + _clamp((ext_pct - 3.0) * 2.2, 0, 22)
        + (22.0 if gap_fade else 0.0)
        + _clamp(-vwap_diff * 8.0, 0, 18)
    )
    p3_clock_retail = _clamp(p3_clock_retail)

    # Pillar 4: Institutional Mandate Exclusion (<$5, thin volume, 3x leveraged, name trap)
    is_penny = close_px < 5.0
    is_thin = median_dollar_vol < 15e6
    is_lev_etf = ticker in LEVERAGED_RETAIL_ETFS
    is_name_trap = ticker in NAME_TRAP_TICKERS

    p4_mandate_penalty = (
        (45.0 if is_penny else 0.0)
        + (25.0 if is_thin else 0.0)
        + (30.0 if is_lev_etf else 0.0)
        + (40.0 if is_name_trap else 0.0)
    )
    p4_mandate_penalty = _clamp(p4_mandate_penalty)

    # Pillar 5: Lone-Ticker Mirage vs. Sector & Futures Backing
    lone_mirage = bool(idio_5d_pct >= 5.0 and sec_ret_5d_pct <= 0.0 and buzz >= 1.8)
    sector_confirmed = bool(ret_5d_pct > 0.5 and sec_ret_5d_pct > 0.5 and abs(idio_5d_pct) < 8.0)

    # Composite Retail Bad-Data Score (0..100)
    retail_bad_data_score = round(
        _clamp(
            0.30 * p1_social
            + 0.26 * p2_finra_retail
            + 0.24 * p3_clock_retail
            + 0.20 * p4_mandate_penalty
            + (10.0 if lone_mirage else 0.0)
            + (4.0 if sp500_cot_div >= 4.0 and mood == "up" else 0.0)
        ),
        1,
    )

    # Composite Broker / Professional Conviction Score (0..100)
    lit_exchange_bonus = _clamp((58.0 - trf_share_pct) * 1.6, 0, 32)
    closing_moc_bonus = _clamp((close_pct - 8.0) * 2.4, 0, 26) + (12.0 if close_bid else 0.0)
    clv_vwap_bonus = _clamp((avg_clv_5d + 0.4) * 22.0, 0, 20) + (10.0 if vwap_diff >= 0 and not below_5d_vwap else 0.0)
    mandate_eligibility = 14.0 if (not is_penny and not is_thin and not is_lev_etf and not is_name_trap) else 0.0
    sector_bonus = 8.0 if sector_confirmed else 0.0
    dist_penalty = (
        (15.0 if gap_fade else 0.0)
        + (12.0 if exempt_pct >= 3.0 else 0.0)
        + (25.0 if is_lev_etf else 0.0)
        + (20.0 if is_penny else 0.0)
        + (14.0 if oc_ratio >= 2.5 else 0.0)
    )

    pro_conviction_score = round(
        _clamp(lit_exchange_bonus + closing_moc_bonus + clv_vwap_bonus + mandate_eligibility + sector_bonus - dist_penalty),
        1,
    )

    # Determine Institutional Direction (Buying vs. Distributing vs. Sidelines).
    # Note: 3x daily-reset leveraged ETFs see mechanical 4 PM authorized-participant swap hedges,
    # not institutional buy-and-hold accumulation.
    if gap_fade or (avg_clv_5d < -0.25 and below_5d_vwap):
        pro_direction = "distributing"
    elif (close_bid or avg_clv_5d > 0.15) and not below_5d_vwap and not is_penny and not is_lev_etf:
        pro_direction = "accumulating"
    else:
        pro_direction = "sidelines"

    loud_crowd = bool(buzz >= 2.0 or retail_bad_data_score >= 34.0)

    # 7-Regime Forensic Classification
    if retail_bad_data_score >= 52.0 and pro_conviction_score < 42.0:
        forensic_regime = "BAD_DATA_RETAIL_TRAP"
        bot_action = "AVOID_LONG_FADE_ONLY_BELOW_5D_VWAP" if not below_5d_vwap else "AVOID_OR_FADE_CONFIRMED"
    elif retail_bad_data_score >= 42.0 and pro_direction == "distributing":
        forensic_regime = "PRO_EXIT_LIQUIDITY"
        bot_action = "SELL_INTO_STRENGTH_DO_NOT_CHASE"
    elif mood == "down" or (mood != "up" and fear_pct >= 28.0):
        if pro_conviction_score >= 52.0 and pro_direction == "accumulating":
            forensic_regime = "RETAIL_PANIC_PRO_ABSORPTION"
            bot_action = "WATCH_CONTRARIAN_PRO_BID"
        else:
            forensic_regime = "CONFIRMED_RISK_OFF"
            bot_action = "STAY_IN_SGOV_TBILLS"
    elif pro_conviction_score >= 58.0 and not loud_crowd and pro_direction == "accumulating":
        forensic_regime = "QUIET_BROKER_ACCUMULATION"
        bot_action = "FOLLOW_INSTITUTIONAL_TREND"
    elif pro_conviction_score >= 55.0 and loud_crowd and pro_direction == "accumulating":
        forensic_regime = "PRO_CONFIRMED_CATALYST"
        bot_action = "VALID_CATALYST_REGULAR_HOURS_LIMIT"
    else:
        forensic_regime = "BALANCED_PARTICIPATION"
        bot_action = "HOLD_CORE_RULES"

    # Build sharp, plain-English forensic evidence bullets
    reasons: list[str] = []
    if buzz >= 2.0 or mentions >= 25:
        reasons.append(
            f"Reddit buzz {buzz:.1f}x usual ({mentions} posts); StockTwits mood '{mood}' "
            f"(tips {tip_pct:.0f}%, vibe {vibe_pct:.0f}%, fear {fear_pct:.0f}%)"
        )
    if stale_news_chase:
        reasons.append(f"Late stale-news chase: stock already ran {pre_runup_4d_pct:+.1f}% prior 4 days before stalling ({ret_1d_pct:+.2f}% today)")
    if mood_contradiction:
        reasons.append("Contradictory crowd signal: tagged bullish while post text is dominated by fear/bagholder keywords")
    if trf_share_pct >= 55.0 or short_ratio_pct >= 55.0 or exempt_pct >= 2.0:
        reasons.append(
            f"Heavy retail wholesaler routing: {trf_share_pct:.1f}% off-exchange TRF, "
            f"{short_ratio_pct:.1f}% dealer short internalization, {exempt_pct:.2f}% RegSHO short-exempt"
        )
    elif trf_share_pct <= 47.0:
        reasons.append(f"High lit-exchange institutional execution ({100.0 - trf_share_pct:.1f}% lit vs. {trf_share_pct:.1f}% off-exchange TRF)")

    if oc_ratio >= 2.2:
        reasons.append(f"Front-loaded retail clock: Open-30m volume ({open_pct:.1f}%) is {oc_ratio:.1f}x Close-30m MOC ({close_pct:.1f}%)")
    elif close_pct >= 13.0:
        reasons.append(f"Strong institutional closing auction: {close_pct:.1f}% of volume in final 30m (Open/Close ratio {oc_ratio:.2f}x)")

    if gap_fade:
        reasons.append(f"Intraday gap-and-fade: popped {float((clock_5m or {}).get('morning_pop_pct', 1.0)):+.1f}% early then faded {vwap_diff:+.2f}% below session VWAP")
    elif close_bid:
        reasons.append(f"Institutional closing bid: ramped into 4:00 PM bell and held {vwap_diff:+.2f}% vs. session VWAP")

    if is_penny:
        reasons.append(f"Sub-$5 share price (${close_px:.2f}) falls outside standard institutional fund & prime-broker mandates")
    elif is_lev_etf:
        reasons.append("3x daily-reset leveraged product heavily used by short-horizon retail traders")
    elif is_name_trap:
        reasons.append("Closed-end ticker-confusion vehicle prone to retail headline misattribution")

    if lone_mirage:
        reasons.append(f"Isolated ticker move ({ret_5d_pct:+.1f}% 5d) unconfirmed by sector ETF {sector_etf} ({sec_ret_5d_pct:+.1f}% 5d)")
    elif sector_confirmed:
        reasons.append(f"Confirmed by broad sector ETF {sector_etf} ({sec_ret_5d_pct:+.1f}% 5d)")

    return {
        "ticker": ticker,
        "name": name,
        "theme": theme,
        "sector_etf": sector_etf,
        "price": round(close_px, 2),
        "ret_1d_pct": round(ret_1d_pct, 2),
        "ret_5d_pct": round(ret_5d_pct, 2),
        "sector_ret_5d_pct": round(sec_ret_5d_pct, 2),
        "median_dollar_vol_m": round(median_dollar_vol / 1e6, 1),
        "retail_bad_data_score": retail_bad_data_score,
        "pro_conviction_score": pro_conviction_score,
        "participant_dominance": round(retail_bad_data_score - pro_conviction_score, 1),
        "pro_direction": pro_direction,
        "forensic_regime": forensic_regime,
        "bot_action": bot_action,
        "social": {
            "reddit_mentions": mentions,
            "reddit_buzz_x": round(buzz, 2),
            "stocktwits_msgs": msgs,
            "mood": mood,
            "bull_pct": round(bull_tag_pct, 1),
            "tip_pct": round(tip_pct, 1),
            "fear_pct": round(fear_pct, 1),
            "vibe_pct": round(vibe_pct, 1),
            "z_attn": z_attn,
            "stale_news_chase": stale_news_chase,
        },
        "finra_trf": {
            "as_of": finra_day,
            "trf_off_exchange_pct": round(trf_share_pct, 1),
            "lit_exchange_pct": round(100.0 - trf_share_pct, 1),
            "dealer_short_ratio_pct": round(short_ratio_pct, 1),
            "short_exempt_pct": round(exempt_pct, 2),
            "z_finra_short": round(z_finra_short, 2),
        },
        "session_clock": {
            "ext_hours_vol_pct": round(ext_pct, 1),
            "open_30m_vol_pct": round(open_pct, 1),
            "close_30m_vol_pct": round(close_pct, 1),
            "open_to_close_ratio": round(oc_ratio, 2),
            "vwap_diff_pct": round(vwap_diff, 2),
            "below_5d_vwap": below_5d_vwap,
            "gap_and_fade": gap_fade,
            "closing_bell_bid": close_bid,
        },
        "mandate_flags": {
            "sub_5_penny": is_penny,
            "thin_liquidity": is_thin,
            "leveraged_retail_etf": is_lev_etf,
            "name_confusion_trap": is_name_trap,
        },
        "evidence": reasons[:4],
    }


def build_forensics_report(
    end_dt: date,
    existing_ohlcv: dict[str, F.OHLCVSeries],
    universe_by_ticker: dict[str, dict],
    cftc_cot: list[dict],
    ticker_names: dict[str, str],
    synthetic: bool = False,
    frozen_calls: dict[tuple[str, str], dict] | None = None,
) -> dict:
    """
    Builds the complete Retail Bad-Data vs. Broker/Pro Forensic report across:
      - Today's live Reddit/StockTwits `crowd_now` surges and 3 PM `crowd_calls`
      - Autopilot sleeves, leveraged retail bellwethers, and sector benchmarks
    """
    sp_cot = next((c for c in cftc_cot if c["id"] == "sp500_fut"), None)
    sp_cot_div = float(sp_cot["divergence"]) if sp_cot else 0.0

    if synthetic:
        crowd_map = {
            "GPRO": {"ticker": "GPRO", "name": "GoPro Inc.", "theme": "Meme stocks", "mentions": 18, "buzz": 5.8,
                     "messages": 30, "bull": 14, "bear": 3, "tip": 4, "fear": 9, "vibe": 8, "mood": "up"},
            "SOXL": {"ticker": "SOXL", "name": "Direxion Semiconductor Bull 3x", "theme": "AI and chips", "mentions": 42, "buzz": 3.4,
                     "messages": 30, "bull": 20, "bear": 3, "tip": 7, "fear": 2, "vibe": 10, "mood": "up"},
            "NVDA": {"ticker": "NVDA", "name": "NVIDIA Corp.", "theme": "AI and chips", "mentions": 165, "buzz": 1.5,
                     "messages": 30, "bull": 14, "bear": 3, "tip": 6, "fear": 2, "vibe": 2, "mood": "up"},
            "LMT": {"ticker": "LMT", "name": "Lockheed Martin", "theme": "Other", "mentions": 4, "buzz": 0.7,
                    "messages": 10, "bull": 5, "bear": 4, "tip": 2, "fear": 1, "vibe": 0, "mood": "split"},
        }
        crowd_calls = [
            {"day": end_dt.isoformat(), "ticker": "GPRO", "direction": "up", "reason": "fear", "buzz": 5.8,
             "mentions": 18, "price": 0.91, "spy_price": 738.0, "beat_spy_1d": -3.4, "beat_spy_5d": -7.8},
            {"day": end_dt.isoformat(), "ticker": "NVDA", "direction": "up", "reason": "tip", "buzz": 3.1,
             "mentions": 165, "price": 142.0, "spy_price": 738.0, "beat_spy_1d": 1.4, "beat_spy_5d": 2.9},
        ]
        finra_hist: dict[str, list[dict]] = {
            "GPRO": [{"day": end_dt.isoformat(), "short_vol": 36e6, "exempt_vol": 5.3e6, "trf_vol": 60e6, "short_ratio": 0.603, "exempt_ratio": 0.087}],
            "SOXL": [{"day": end_dt.isoformat(), "short_vol": 18e6, "exempt_vol": 0.2e6, "trf_vol": 36e6, "short_ratio": 0.51, "exempt_ratio": 0.007}],
            "LMT": [{"day": end_dt.isoformat(), "short_vol": 0.4e6, "exempt_vol": 0.003e6, "trf_vol": 1.0e6, "short_ratio": 0.40, "exempt_ratio": 0.003}],
        }
        clock_map: dict[str, dict | None] = {
            "GPRO": {"session_day": end_dt.isoformat(), "ext_hours_vol_pct": 14.2, "open_30m_vol_pct": 31.0,
                     "midday_vol_pct": 60.5, "close_30m_vol_pct": 8.5, "open_to_close_vol_ratio": 3.65,
                     "intraday_vwap": 0.95, "vwap_diff_pct": -2.4, "morning_pop_pct": 4.2, "close_30m_ret_pct": -0.8,
                     "gap_and_fade": True, "closing_bell_bid": False},
            "LMT": {"session_day": end_dt.isoformat(), "ext_hours_vol_pct": 2.1, "open_30m_vol_pct": 13.5,
                    "midday_vol_pct": 69.0, "close_30m_vol_pct": 17.5, "open_to_close_vol_ratio": 0.77,
                    "intraday_vwap": 620.0, "vwap_diff_pct": 0.45, "morning_pop_pct": 0.6, "close_30m_ret_pct": 0.35,
                    "gap_and_fade": False, "closing_bell_bid": True},
        }
        ohlcv_all = dict(existing_ohlcv)
        if "GPRO" not in ohlcv_all and "SPY" in ohlcv_all:
            sp = ohlcv_all["SPY"]
            ohlcv_all["GPRO"] = F.OHLCVSeries(
                days=list(sp.days),
                open=[0.94 for _ in sp.days],
                high=[0.98 for _ in sp.days],
                low=[0.88 for _ in sp.days],
                close=[0.90 for _ in sp.days],
                adj=[0.90 for _ in sp.days],
                volume=[75_000_000.0 for _ in sp.days],
            )
    else:
        crowd_map, crowd_calls = fetch_live_social_and_calls()
        finra_hist = fetch_finra_regsho_history(end_dt)

        # Pick top social surges, all active crowd_calls tickers, plus core bot & benchmark tickers
        top_social = sorted(
            crowd_map.values(),
            key=lambda r: (float(r.get("buzz") or 0) >= 2.5, int(r.get("mentions") or 0)),
            reverse=True,
        )[:18]
        call_syms = {str(c.get("ticker", "")).upper() for c in crowd_calls[:25] if c.get("ticker")}
        core_syms = {"SPY", "QQQ", "TQQQ", "SOXL", "SVXY", "IBIT", "GLD", "NVDA", "AMZN", "LMT", "USO", "HERZ"}
        sector_etfs = set(THEME_SECTOR_ETF.values()) | set(TICKER_SECTOR_OVERRIDE.values())

        target_syms = sorted(({str(r["ticker"]).upper() for r in top_social} | call_syms | core_syms) - {""})
        need_daily = sorted((set(target_syms) | sector_etfs) - set(existing_ohlcv))
        ohlcv_all = dict(existing_ohlcv)
        if need_daily:
            ohlcv_all.update(F.fetch_yahoo_many(need_daily, end_dt - timedelta(days=90), end_dt.isoformat()))

        target_syms = [s for s in target_syms if s in ohlcv_all and len(ohlcv_all[s].days) >= 6]

        # Fill missing StockTwits mood for non-Supabase tickers & fetch 5-minute clocks concurrently
        missing_st = [s for s in target_syms if int((crowd_map.get(s) or {}).get("messages") or 0) == 0][:12]
        with ThreadPoolExecutor(max_workers=8) as ex:
            clocks = dict(ex.map(lambda s: (s, fetch_intraday_session_clock(s)), target_syms))
            st_extra = dict(ex.map(lambda s: (s, _fetch_stocktwits_mood_fallback(s)), missing_st))
        clock_map = clocks
        for s, st_m in st_extra.items():
            if st_m:
                crowd_map.setdefault(s, {"ticker": s, "name": ticker_names.get(s, s), "theme": "Other", "mentions": 0, "buzz": 0.0}).update(st_m)

    target_final = sorted(
        set(crowd_map) & set(ohlcv_all) | ({"SPY", "QQQ", "TQQQ", "SOXL", "SVXY", "IBIT", "NVDA", "LMT", "HERZ"} & set(ohlcv_all))
    )
    rows: list[dict] = []
    for sym in target_final:
        ser = ohlcv_all.get(sym)
        if not ser or len(ser.days) < 6:
            continue
        soc = crowd_map.get(sym) or {"ticker": sym, "name": ticker_names.get(sym, sym), "theme": "Other"}
        theme = str(soc.get("theme") or "Other")
        sec_etf = TICKER_SECTOR_OVERRIDE.get(sym) or THEME_SECTOR_ETF.get(theme, "SPY")
        sec_ser = ohlcv_all.get(sec_etf) or ohlcv_all.get("SPY")
        u_prev = universe_by_ticker.get(sym) or {}
        wk_z = float(u_prev.get("z_wiki") or 0.0)
        nw_z = float(u_prev.get("z_news") or 0.0)

        nm = str(soc.get("name") or ticker_names.get(sym) or sym)
        rows.append(
            score_ticker_forensics(
                ticker=sym,
                name=nm,
                theme=theme,
                daily_ser=ser,
                sector_ser=sec_ser,
                sector_etf=sec_etf,
                social=soc,
                finra_rows=finra_hist.get(sym) or [],
                clock_5m=clock_map.get(sym),
                wiki_z=wk_z,
                news_z=nw_z,
                sp500_cot_div=sp_cot_div,
            )
        )

    rows.sort(key=lambda r: (-r["retail_bad_data_score"], r["pro_conviction_score"]))
    by_sym = {r["ticker"]: r for r in rows}

    # Audit every recorded 3 PM crowd_call with its Retail Bad-Data vs. Broker verdict.
    # Point-in-time rule: a call is judged only with the verdict computed the evening it was made
    # (frozen in forensic_calls.csv). Older calls without a frozen verdict stay UNSCORED so that
    # today's microstructure never leaks into the scorecard of a past call.
    frozen = frozen_calls or {}
    today = end_dt.isoformat()
    audited_calls: list[dict] = []
    trap_1d: list[float] = []
    pro_1d: list[float] = []
    for c in crowd_calls[:40]:
        sym = str(c.get("ticker", "")).upper()
        day = str(c.get("day") or "")
        fz = frozen.get((day, sym))
        f_row = by_sym.get(sym) if day == today else None
        if fz:
            reg = str(fz.get("forensic_regime") or "UNSCORED")
            bad_sc = _num_or_none(fz.get("retail_bad_data_score"))
            pro_sc = _num_or_none(fz.get("pro_conviction_score"))
            action = str(fz.get("bot_action") or "HOLD_CORE_RULES")
            trf = _num_or_none(fz.get("trf_off_exchange_pct"))
            exempt = _num_or_none(fz.get("short_exempt_pct"))
            timing = "frozen_on_call_day"
        elif f_row:
            reg = f_row["forensic_regime"]
            bad_sc, pro_sc = f_row["retail_bad_data_score"], f_row["pro_conviction_score"]
            action = f_row["bot_action"]
            trf, exempt = f_row["finra_trf"]["trf_off_exchange_pct"], f_row["finra_trf"]["short_exempt_pct"]
            timing = "same_evening"
        else:
            reg, bad_sc, pro_sc, action, trf, exempt = "UNSCORED", None, None, "HOLD_CORE_RULES", None, None
            timing = "not_checked_on_call_day"
        b1 = _num_or_none(c.get("beat_spy_1d"))
        b5 = _num_or_none(c.get("beat_spy_5d"))
        if b1 is not None:
            if reg in TRAP_REGIMES:
                trap_1d.append(b1)
            elif reg in PRO_REGIMES:
                pro_1d.append(b1)
        audited_calls.append(
            {
                "day": day,
                "ticker": sym,
                "crowd_direction": c.get("direction"),
                "crowd_reason": c.get("reason"),
                "buzz_x": float(c.get("buzz") or 0.0),
                "mentions": int(c.get("mentions") or 0),
                "call_price": float(c.get("price") or 0.0),
                "retail_bad_data_score": bad_sc,
                "pro_conviction_score": pro_sc,
                "forensic_regime": reg,
                "bot_action": action,
                "trf_off_exchange_pct": trf,
                "short_exempt_pct": exempt,
                "verdict_timing": timing,
                "beat_spy_1d": b1,
                "beat_spy_5d": b5,
            }
        )

    traps = [r for r in rows if r["forensic_regime"] in TRAP_REGIMES]
    pro_picks = [r for r in rows if r["forensic_regime"] in PRO_REGIMES]

    return {
        "as_of": end_dt.isoformat(),
        "summary": {
            "tickers_audited": len(rows),
            "bad_data_traps_flagged": len(traps),
            "pro_backed_accumulations": len(pro_picks),
            "crowd_calls_audited": len(audited_calls),
            "settled_trap_calls_avg_vs_spy_1d": round(sum(trap_1d) / len(trap_1d), 2) if trap_1d else None,
            "settled_pro_calls_avg_vs_spy_1d": round(sum(pro_1d) / len(pro_1d), 2) if pro_1d else None,
            "settled_trap_calls": len(trap_1d),
            "settled_pro_calls": len(pro_1d),
            "sp500_cftc_retail_minus_pro_z": round(sp_cot_div, 2),
        },
        "audited_crowd_calls": audited_calls,
        "tickers": rows,
    }
