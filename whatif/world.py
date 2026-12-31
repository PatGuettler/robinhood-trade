"""
Builds invented prices. Every stock keeps its real history and its real link to the market; the days added after it follow the event.
A stock's own part of each day is copied from a real past day, the same day for all stocks, so stocks that move together keep doing so.
"""

from __future__ import annotations

from math import log

import numpy as np

from fund.data import Series
from signals import rules as R
from whatif.events import EVENTS, GROUPS

TIMES_3 = {"TQQQ": "QQQ", "UPRO": "SPY", "SOXL": "SMH"}          # funds that move 3 times as much each day
CALM = 0.0085                                                    # a normal day's move
START_WITHIN = (3, 16)                                           # the event begins this many trading days in


def sessions(after: str, until: str) -> list[str]:
    out = []
    while (d := R.next_session(after).isoformat()) <= until:
        out.append(after := d)
    return out


class World:
    def __init__(self, prices: dict[str, Series], sectors: dict[str, tuple[str, str]], until: str):
        self.px, self.spy = prices, prices["SPY"]
        self.old = self.spy.days
        self.cal = sessions(self.old[-1], until)
        self.names = sorted(t for t, s in prices.items() if t[0] != "^" and len(s.days) >= 60)
        self.at = {t: i for i, t in enumerate(self.names)}
        moves = np.array([self._moves(t) for t in self.names])
        market = moves[self.at["SPY"]] - moves[self.at["SPY"]].mean()
        own = moves - moves.mean(1, keepdims=True)
        self.beta = np.clip(own @ market / (market @ market), .1, 2.6)
        self.beta[self.at["SPY"]] = 1
        self.own = own - self.beta[:, None] * market                                     # what each stock did apart from the market
        self.size = np.abs(self.own).mean(1)[:, None] + 1e-9
        self.volume = np.array([np.mean(prices[t].volume[-60:]) for t in self.names])
        self.groups = {k: [i for t, i in self.at.items() if f(t, *sectors.get(t, ("", "")))] for k, f in GROUPS.items()}

    def _moves(self, t: str) -> list[float]:
        have = dict(zip(self.px[t].days, self.px[t].adj))
        return [log(have[b] / have[a]) if a in have and b in have else 0.0 for a, b in zip(self.old, self.old[1:])]

    def _market(self, w: dict, g, n: int, ev: int) -> np.ndarray:
        """The S&P 500's path as logs, from 0: through each level of the event, jumping around in between."""
        way = {0: 0.0, ev: 0.004, **{ev + k: log(v) for k, v in w["path"].items()}}
        way[n] = float(np.interp(n, sorted(way), [way[k] for k in sorted(way)]))
        ks = [k for k in sorted(way) if k <= n]
        jumpy = np.array([CALM * (1 if i < ev else w["vol"] * (1 if i < ev + 40 else .75)) for i in range(n)])
        walk = np.r_[0, np.cumsum(g.standard_t(5, n) * jumpy / 1.29)]
        x = np.arange(n + 1)
        return np.interp(x, ks, [way[k] for k in ks]) + walk - np.interp(x, ks, walk[ks])

    def future(self, event: str, seed: int) -> tuple[dict[str, Series], list[str], int]:
        """(every stock with the invented days added, those days, which of them the event begins on)"""
        w = EVENTS[event]
        g = np.random.default_rng([seed, sum(map(ord, event))])
        ev = int(g.integers(*START_WITHIN))
        days = self.cal[:ev] + self.cal[ev + w.get("shut", 0):]
        n, at = len(days), self.at
        after = np.arange(n) >= ev
        level = self._market(w, g, n, ev)
        own = self.own[:, g.integers(0, self.own.shape[1], n)] * np.where(after, 1 + (w["vol"] - 1) * .5, 1)
        own[at["SPY"]] = 0
        r = self.beta[:, None] * np.diff(level) + own
        for group, size, over in w.get("tilt", []):
            r[self.groups[group], ev:ev + over] += size / min(over, n - ev)
        bills = w.get("bills", 0)                                                        # a missed payment is made good 20 days later
        r[at["BIL"]] = .035 / 252
        r[at["BIL"], ev:ev + 5] += bills / 5
        r[at["BIL"], ev + 20:ev + 25] -= bills / 5
        r = np.maximum(r, -1.6)

        fear = self._fear(level, w["vol"], after)
        simple = np.exp(r) - 1
        for t, base in TIMES_3.items():
            r[at[t]] = np.log(np.maximum(1 + 3 * simple[at[base]] - .0003, .02))
        rise = np.exp(.75 * np.diff(np.log(np.r_[self.px["^VIX"].close[-1], fear]))) - 1  # near-term fear futures move less than the index
        r[at["SVXY"]] = np.log(np.maximum(1 - .5 * rise + .0008, .05))

        close = np.cumsum(r, 1)
        before = np.c_[np.zeros(len(r)), close[:, :-1]]
        opens = before + r * np.where(np.arange(n) == ev, .9, .45)                       # news breaks overnight
        reach = np.abs(g.normal(0, .35, (2, *r.shape))) * self.size * np.where(after, w["vol"], 1)
        high, low = np.maximum(opens, close) + reach[0], np.minimum(opens, close) - reach[1]
        if "flash" in w:
            low[:, ev] = np.minimum(low[:, ev], before[:, ev] + np.maximum(self.beta, .2) * log(1 - w["flash"]))
        volume = self.volume[:, None] * np.exp(g.normal(0, .3, r.shape)) * (1 + np.abs(r) / (2 * self.size))

        out = {}
        for t, i in at.items():
            s = self.px[t]
            more = lambda a, last=s.close[-1]: (last * np.exp(a[i])).tolist()
            out[t] = Series(s.days + days, s.open + more(opens), s.close + more(close), s.adj + more(close, s.adj[-1]), s.volume + volume[i].tolist(), {}, {}, s.high + more(high), s.low + more(low))
        for t, x in {"^VIX": fear, "^VIX3M": fear ** .7 * 25 ** .3, "^VXN": fear * 1.25, "^IRX": np.full(n, self.px["^IRX"].close[-1])}.items():
            s, x = self.px[t], x.tolist()
            out[t] = Series(s.days + days, s.open + x, s.close + x, s.adj + x, s.volume + [0.0] * n, {}, {}, s.high + x, s.low + x)
        return out, days, ev

    @staticmethod
    def _fear(level: np.ndarray, vol: float, after: np.ndarray) -> np.ndarray:
        """The VIX: higher the further stocks are off their high, and higher still when they fell fast. It fades slowly."""
        n = len(after)
        off = (np.maximum.accumulate(level) - level)[1:]
        fast = np.array([level[max(0, i - 4)] - level[i + 1] for i in range(n)])
        fear = np.clip(16 + 75 * off + 130 * np.maximum(fast, 0) + 4 * (vol - 1) * after, 11, 90)
        for i in range(1, n):
            fear[i] = max(fear[i], fear[i - 1] * .88)
        return fear
