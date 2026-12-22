"""
The trading rules. Every number that affects a decision lives here.

They are standard published settings, deliberately not tuned to the backtest.
Changing any of them changes RULES_ID, which is stamped on every plan, so an
audit can always tell which rules produced a decision.
"""

from __future__ import annotations

import hashlib
import json

STARTING_CASH = 10_000.0

# Each sleeve is its own mini-account, so we can see which idea works.
SLEEVES = {"core": 0.40, "rotation": 0.40, "stocks": 0.20}
SLEEVE_NAMES = {"core": "Core (S&P 500)", "rotation": "Rotation (ETFs)", "stocks": "Stock picks",
                "benchmark": "S&P 500 benchmark"}
BENCHMARK = "benchmark"          # same cash, all in SPY, same costs. Never counted in the fund.

MARKET = "SPY"
SAFE = "SHY"                     # short-term Treasury fund: where money hides

ROTATION_ETFS = {
    "SPY": "US large companies", "QQQ": "US tech-heavy", "IWM": "US small companies",
    "EFA": "Developed markets abroad", "EEM": "Emerging markets", "VNQ": "US real estate",
    "GLD": "Gold", "DBC": "Commodities", "TLT": "Long-term Treasuries",
    "IEF": "Medium-term Treasuries", "LQD": "Corporate bonds",
}
ROTATION_HOLD = 4
ROTATION_LOOKBACKS = (21, 63, 126, 252)      # 1, 3, 6 and 12 months, averaged
TREND_DAYS = 210                             # about 10 months

STOCKS_HOLD = 20
STOCKS_KEEP_RANK = 40                        # sell only after falling out of the top 40 (less churn)
STOCKS_LOOKBACK = 252                        # 12 months...
STOCKS_SKIP = 21                             # ...ignoring the latest month
STOCKS_MIN_PRICE = 5.0
STOCKS_MIN_DOLLAR_VOLUME = 5e6
STOCKS_MAX_DAILY_JUMP = 0.80                 # a bigger one-day move is probably bad data

RESIZE_BAND = 0.20                           # leave a holding alone unless it is 20% off its target size
IDLE_CASH = 0.01                             # single-holding sleeves reinvest cash above 1%
SLIPPAGE = {"etf": 0.0005, "stock": 0.0010}  # assumed cost of each trade
DELISTED_AFTER_DAYS = 10

# How we judge the experiment. Written down before it starts, so the goalposts can't move.
JUDGE_AFTER_DAYS = 365
JUDGE_RETURN_GAP = 2.0                       # may trail SPY by at most 2 points a year...
JUDGE_DRAWDOWN_RATIO = 0.75                  # ...if its worst drop is at most 75% of SPY's

HISTORY_DAYS = 420                           # calendar days of prices a decision needs


def rules_id() -> str:
    vals = {k: v for k, v in globals().items() if k.isupper() and k not in ("SLEEVE_NAMES",)}
    return hashlib.sha256(json.dumps(vals, sort_keys=True, default=list).encode()).hexdigest()[:10]


def etfs() -> list[str]:
    return sorted(set(ROTATION_ETFS) | {SAFE, MARKET})


def is_etf(t: str) -> bool:
    return t in ROTATION_ETFS or t in (SAFE, MARKET)


def slippage(t: str) -> float:
    return SLIPPAGE["etf" if is_etf(t) else "stock"]
