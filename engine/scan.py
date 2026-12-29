"""Ranks every US-listed stock, and funds covering the world's markets, with prices up to one day."""

from __future__ import annotations

import re
from statistics import median, pstdev

import requests

from fund.data import UA, Series

LISTINGS = "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqtraded.txt"
FUNDS = {
    "QQQ": "Nasdaq 100", "IWM": "Small US companies", "MDY": "Mid-size US companies", "VGK": "Europe", "EWU": "United Kingdom", "EWG": "Germany",
    "EWQ": "France", "EWI": "Italy", "EWP": "Spain", "EWL": "Switzerland", "EWN": "Netherlands", "EWD": "Sweden", "EWJ": "Japan", "EWC": "Canada",
    "EWA": "Australia", "EWH": "Hong Kong", "EWS": "Singapore", "EWY": "South Korea", "EWT": "Taiwan", "EWZ": "Brazil", "EWW": "Mexico",
    "EZA": "South Africa", "TUR": "Turkey", "THD": "Thailand", "EIDO": "Indonesia", "EPI": "India", "FXI": "China", "ILF": "Latin America",
    "XLK": "Technology", "XLF": "Banks and finance", "XLE": "Oil and gas companies", "XLV": "Health", "XLI": "Industry", "XLP": "Everyday goods",
    "XLY": "Shopping and leisure", "XLU": "Power and water", "XLB": "Materials", "XLC": "Media and phones", "SMH": "Computer chips", "XBI": "Biotech",
    "ITB": "Home builders", "KRE": "Small banks", "GDX": "Gold miners", "XME": "Metals and mining", "TAN": "Solar", "VNQ": "Real estate",
    "TLT": "Long US bonds", "IEF": "Medium US bonds", "LQD": "Company bonds", "HYG": "Risky company bonds", "EMB": "Emerging market bonds",
    "TIP": "Inflation-protected bonds", "GLD": "Gold", "SLV": "Silver", "USO": "Oil", "UNG": "Natural gas", "DBA": "Farm goods", "CPER": "Copper",
    "UUP": "US dollar", "FXE": "Euro", "FXY": "Japanese yen", "IBIT": "Bitcoin", "ETHA": "Ethereum"}
NOT_SHARES = re.compile(r"warrant|right|unit|preferred|depositary shares.*(preferred|interest)|notes|debenture|% ", re.I)
MIN_PRICE, MIN_DOLLARS_A_DAY = 5.0, 10e6
PINNED = 0.25                                # a usual daily move under this (percent) means a buyout price holds it in place


def listed_stocks() -> dict[str, str]:
    """{ticker: company} for every ordinary share traded on a US exchange, foreign companies included."""
    r = requests.get(LISTINGS, headers=UA, timeout=30)
    r.raise_for_status()
    out = {}
    for line in r.text.splitlines()[1:]:
        c = line.split("|")
        if len(c) > 7 and c[5] == "N" and c[7] == "N" and re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", c[1]) and not NOT_SHARES.search(c[2]):
            out[c[1].replace(".", "-")] = re.split(r" - | Common | Class [A-Z]\b| Ordinary | American Dep", c[2])[0].strip()[:50]
    if len(out) < 3000:
        raise RuntimeError(f"only {len(out)} listed stocks found")
    return out


def measure(s: Series, day: str) -> dict | None:
    """None if it is too new, too small or did not trade on `day`."""
    i = s.at(day)
    if i is None or i < 252:
        return None
    dollars = median(c * v for c, v in zip(s.close[i - 62:i + 1], s.volume[i - 62:i + 1]))
    if s.close[i] < MIN_PRICE or dollars < MIN_DOLLARS_A_DAY:
        return None
    a = s.adj
    pinned = median(abs(a[k] / a[k - 1] - 1) for k in range(i - 20, i + 1)) * 100 < PINNED
    avg200 = sum(a[i - 199:i + 1]) / 200
    return {"price": s.close[i], "year_pct": (a[i - 21] / a[i - 252] - 1) * 100, "above_avg_pct": (a[i] / avg200 - 1) * 100,
            "pinned": pinned,
            "avg_price": s.close[i] * avg200 / a[i], "swing_pct": pstdev(a[k] / a[k - 1] - 1 for k in range(i - 62, i + 1)) * 100}


def month_gain(s: Series, day: str) -> float | None:
    i = s.at(day)
    return None if i is None or i < 21 else (s.adj[i] / s.adj[i - 21] - 1) * 100


def rank(prices: dict[str, Series], day: str, stocks: bool = False) -> list[dict]:
    """
    Best first. Rank by the past year's gain (leaving out the last month), plus half a rank for being calm.
    Stocks held in place by a buyout offer are left out: there is little left to gain.
    Only things above their own 200-day average can be bought.
    """
    rows = [{"ticker": t, **m} for t, s in prices.items() if (m := measure(s, day)) and not (stocks and m["pinned"])]
    n = max(1, len(rows) - 1)
    place = lambda key, sign: {r["ticker"]: k / n for k, r in enumerate(sorted(rows, key=lambda r: sign * r[key]))}
    gain, calm = place("year_pct", 1), place("swing_pct", -1)
    for r in rows:
        r["score"] = round((gain[r["ticker"]] + calm[r["ticker"]] / 2) / 1.5 * 100, 1)
    rows.sort(key=lambda r: (-r["score"], r["ticker"]))
    return [{**r, "rank": k + 1, "ok": r["above_avg_pct"] > 0} for k, r in enumerate(rows)]
