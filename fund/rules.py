"""
The trading rules. Every number that affects a decision lives here.

Changing any of them changes RULES_ID, which is stamped on every plan, so an
audit can always tell which rules produced a decision.
"""

from __future__ import annotations

import hashlib
import json

STARTING_CASH = 100_000.0        # pretend. One options contract can cost $10,000, so $10k is too small.

# Five separate mini-accounts of equal size, rebalanced monthly.
SLEEVES = {"turbo": 0.20, "volatility": 0.20, "bitcoin": 0.20, "breakouts": 0.20, "options": 0.20}
SLEEVE_NAMES = {"turbo": "Turbo Nasdaq", "volatility": "Short volatility", "bitcoin": "Bitcoin trend",
                "breakouts": "Stock breakouts", "options": "Options", "benchmark": "S&P 500 yardstick"}
BENCHMARK = "benchmark"          # the score to beat: same cash held in SPY. The bot itself never trades SPY.
MARKET = "SPY"

# Sleeves that are either all in one fund or all in cash.
SWITCHES = {"turbo": "TQQQ", "volatility": "SVXY", "bitcoin": "IBIT"}
FUND_NAMES = {"TQQQ": "3x daily Nasdaq-100 fund", "SVXY": "Fund that is short market volatility",
              "IBIT": "Bitcoin fund", "SPY": "S&P 500 fund", "BIL": "T-bill fund",
              "IWM": "Small US companies fund", "EFA": "Europe and Japan fund", "EEM": "Emerging markets fund", "GLD": "Gold fund",
              "IEF": "10-year US bond fund", "TLT": "20-year US bond fund", "DBC": "Oil, metals and crops fund"}
TREND_FUND, TREND_DAYS = "QQQ", 200          # turbo and options: Nasdaq-100 above its 200-day average...
TREND_BUFFER = 0.02                          # ...by 2% to switch on, and 2% below it to switch off, so small wiggles cause no trades
TURBO_WOBBLE, WOBBLE_DAYS = 0.20, 20         # turbo: all in while the Nasdaq-100 swings at up to a 20% yearly pace, less the more it swings
TURBO_STEP = 0.15                            # change the size only when it is off by this much of the sleeve
VIX, VIX3M = "^VIX", "^VIX3M"                # volatility: short it only while the market is calm (1M < 3M)
BITCOIN_DAYS = 50

BREAKOUT_GAP = 0.05                          # opened 5%+ above yesterday's close...
BREAKOUT_GAIN = 0.04                         # ...and still closed up 4%+...
BREAKOUT_VOLUME = 3.0                        # ...on 3x normal volume (usually earnings or big news)
BREAKOUT_HOLD_DAYS = 20
BREAKOUT_SLOTS = 10
BREAKOUT_MIN_PRICE = 5.0
BREAKOUT_MIN_DOLLAR_VOLUME = 20e6

OPTION_DELTA = 0.80                          # deep in-the-money call: moves about 80% as much as the fund
OPTION_MIN_DAYS = 75                         # first monthly expiry at least this far away
OPTION_EXIT_DAYS = 30                        # sell with this long left, before time decay speeds up
OPTION_SPEND = 0.50                          # share of the sleeve to spend...
OPTION_MAX_SPEND = 0.80                      # ...or up to this much if that is what one contract costs
OPTION_STRIKE_STEP = 5.0
OPTION_IV, OPTION_SKEW = 0.93, 0.09          # turns the Nasdaq volatility index into a price per strike
VXN, RATE = "^VXN", "^IRX"

# {sleeve: (stop loss, take profit)}, from the first price paid. None: no profit target, because selling trend winners early cost a lot in tests.
# After a stop, a sleeve that follows a signal waits until that signal has switched off once.
EXITS = {"turbo": (0.25, None), "volatility": (0.20, None), "bitcoin": (0.20, None), "breakouts": (0.25, 0.25), "options": (0.70, None)}

REBALANCE_BAND = 0.10                        # move money between sleeves only if one is 10%+ off
IDLE_CASH = 0.02
# Money a sleeve is not using goes to the strongest of these very different markets, if they are rising. Checked at the first close of each week.
REST_FUNDS = ("SPY", "IWM", "EFA", "EEM", "GLD", "IEF", "TLT", "DBC")
REST_TOP = 3                                 # a third in each...
REST_LOOKS = (63, 126, 252)                  # ...ranked by the average gain over 3, 6 and 12 months, and only above their 200-day average
PARK = "BIL"                                 # T-bills hold the rest, so it earns interest
PARKED = (PARK, *REST_FUNDS)
SLIPPAGE = {"fund": 0.0005, "stock": 0.0010, "option": 0.03}   # cost of each trade
DELISTED_AFTER_DAYS = 10
JUDGE_AFTER_DAYS = 365
HISTORY_DAYS = 420                           # calendar days of prices a decision needs


def rules_id() -> str:
    vals = {k: v for k, v in globals().items() if k.isupper() and k not in ("SLEEVE_NAMES", "FUND_NAMES")}
    return hashlib.sha256(json.dumps(vals, sort_keys=True).encode()).hexdigest()[:10]


def core_symbols() -> list[str]:
    return sorted({MARKET, TREND_FUND, VIX, VIX3M, VXN, RATE, *PARKED, *SWITCHES.values()})


def is_option(t: str) -> bool:
    return " " in t


def slippage(t: str) -> float:
    return SLIPPAGE["option" if is_option(t) else "fund" if t in FUND_NAMES else "stock"]
