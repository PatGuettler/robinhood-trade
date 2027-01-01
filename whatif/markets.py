"""
Runs a fast copy of Autopilot through thousands of markets, to judge a change to its rules on more than the past it was designed on.

  old       real stretches of 1985 to 2006, before anything Autopilot was designed on
  mixed     real pieces of 1985 to now, 20 to 120 days each, in a new order
  invented  made from nothing: calm, panic, boom and sideways spells, surprise jumps, fat tails
  2027      a year from today with the events on 2027's calendar (EVENTS below)

The copy keeps idle money in T-bills, not in the strongest markets (docs/AUTOPILOT.md). It works with daily moves, not the real engine, and agrees with it closely on real history (the first table checks that).
Before 2011 the volatility fund, and always bitcoin and the stock breakouts, are modelled from how they moved with the market since. Bitcoin's past boom is not
assumed to repeat: each market draws its own trend from -40% to +60% a year.
"""

from __future__ import annotations

import pickle
from datetime import date
from multiprocessing import Pool
from types import SimpleNamespace

import numpy as np

from fund import backtest, data as prices_of
from fund import rules as R
from signals import rules as SR
from whatif.data import CACHE, _keep, history

WARM, DAYS = 200, 704                        # 200 days to fill the averages, then two years
NOW = dict(lev=3, trend=R.TREND_DAYS, buffer=R.TREND_BUFFER, calm=1.0, bitcoin=R.BITCOIN_DAYS, wobble=R.TURBO_WOBBLE, options=R.OPTION_SPEND, halve=None, all_bets=1.0)
TRY = {"As it is": {}, "Turbo always all in": dict(wobble=None), "Turbo sized at 15%": dict(wobble=.15), "Turbo sized at 25%": dict(wobble=.25), "2x fund, not 3x": dict(lev=2), "150-day trend": dict(trend=150),
       "250-day trend": dict(trend=250), "4% buffer": dict(buffer=.04), "Less calm allowed": dict(calm=.92), "35% in options": dict(options=.35), "Half size after a 15% fall": dict(halve=.15), "Every bet half size": dict(all_bets=.5)}

# ── The fast copy. Arrays are markets x days ──────────────────────────────────


def _normal(x):
    t = 1 / (1 + .2316419 * np.abs(x))
    p = .39894228 * np.exp(-x * x / 2) * t * (.31938153 + t * (-.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))))
    return np.where(x > 0, 1 - p, p)


def _call(spot, strike, years, vxn, rate):
    """(price, delta), the same formula as fund/options.py"""
    years = np.maximum(years, 1e-6)
    iv = np.maximum(vxn * (R.OPTION_IV - R.OPTION_SKEW * np.log(strike / spot) / np.maximum(vxn * np.sqrt(years), 1e-6)), .05)
    d = (np.log(spot / strike) + (rate + iv * iv / 2) * years) / (iv * np.sqrt(years))
    return np.maximum(spot * _normal(d) - strike * np.exp(-rate * years) * _normal(d - iv * np.sqrt(years)), np.maximum(spot - strike, 0)), _normal(d)


def _average(x, n):
    s, out = np.cumsum(np.c_[np.zeros(len(x)), x], 1), np.full_like(x, np.inf)
    out[:, n - 1:] = (s[:, n:] - s[:, :-n]) / n
    return out


TURBO, CALM, COIN, STOCKS, OPTION = range(5)


def autopilot(w: dict, warm: int = WARM, **change) -> np.ndarray:
    """The account's worth each day, from 1. Decides at the close, trades at the next open."""
    c = SimpleNamespace(**{**NOW, **change})
    n, days = w["Q"].shape
    q, b, rate = np.cumprod(1 + w["Q"], 1), np.cumprod(1 + w["B"], 1), w["rate"]
    q_open = np.c_[np.ones(n), q[:, :-1]] * (1 + w["Q_open"])
    trend, coin = q / _average(q, c.trend) - 1, b / _average(b, c.bitcoin) - 1
    swings = np.sqrt(np.maximum(_average(w["Q"] ** 2, R.WOBBLE_DAYS), 0) * 252)
    fee = np.array([R.SLIPPAGE["fund"]] * 3 + [R.SLIPPAGE["stock"], R.SLIPPAGE["option"]])
    stops = np.array([R.EXITS["turbo"][0], R.EXITS["volatility"][0], R.EXITS["bitcoin"][0], 9, R.EXITS["options"][0]])
    worth, size, aim, level = np.full((n, 5), .2), np.ones((n, 5)), np.ones((n, 5)), np.ones((n, 5))
    on, want, wait = (np.zeros((n, 5), bool) for _ in range(3))
    up, roll, cut = (np.zeros(n, bool) for _ in range(3))
    strike, left, paid, top = np.ones(n), np.zeros(n), np.ones(n), np.ones(n)
    total, always = np.ones((n, days - warm + 1)), np.arange(5) == STOCKS
    for t in range(warm, days):
        vxn, vxn0, r = w["vxn"][:, t] / 100, w["vxn"][:, t - 1] / 100, rate[:, t]
        o_open, o_close = _call(q_open[:, t], strike, left, vxn0, r)[0], _call(q[:, t], strike, left - 1.45 / 365, vxn, r)[0]
        night = np.stack([np.maximum(c.lev * w["Q_open"][:, t], -.99), w["S_open"][:, t], w["B_open"][:, t], np.zeros(n), o_open / paid - 1], 1) * on
        share = np.where(on, size, 0)
        worth *= 1 + share * night
        level *= 1 + night
        # the open: trade what was decided last night
        sell, buy, swap, had = on & ~want, want & ~on, roll & on[:, OPTION] & want[:, OPTION], on[:, OPTION].copy()
        resize = on & want & (np.abs(aim - size) > R.TURBO_STEP) & (np.arange(5) < STOCKS)
        cost = np.where(buy, aim, np.where(sell, size, np.where(resize, np.abs(aim - size), 0))) * fee
        cost[:, OPTION] += np.where(swap, 2 * fee[OPTION] * size[:, OPTION], 0)
        worth *= 1 - cost
        size = np.where(buy | resize, aim, size)
        new = buy[:, OPTION] | swap
        if new.any():                                                                # the strike whose delta is 0.80, by halving
            s = q_open[:, t]
            lo, hi = s * .5, s.copy()
            for _ in range(14):
                mid = (lo + hi) / 2
                deep = _call(s, mid, .27, vxn0, r)[1] > R.OPTION_DELTA
                lo, hi = np.where(deep, mid, lo), np.where(deep, hi, mid)
            strike, left = np.where(new, lo, strike), np.where(new, .27, left)
            o_open = np.where(new, _call(s, lo, .27, vxn0, r)[0], o_open)
            o_close = np.where(new, _call(q[:, t], strike, left - 1.45 / 365, vxn, r)[0], o_close)
            size[:, OPTION] = np.where(new, c.options * aim[:, OPTION], size[:, OPTION])
        fresh = buy.copy()
        fresh[:, OPTION] |= swap
        level, on = np.where(fresh, 1, level), want.copy()
        # the day, to the close
        turbo = (1 + np.maximum(c.lev * w["Q"][:, t] - ((c.lev - 1) * r + .0095) / 252, -.98)) / (1 + np.maximum(c.lev * w["Q_open"][:, t], -.97)) - 1
        day = np.stack([turbo, (1 + w["S"][:, t]) / (1 + w["S_open"][:, t]) - 1, (1 + w["B"][:, t]) / (1 + w["B_open"][:, t]) - 1, w["stocks"][:, t], o_close / np.maximum(o_open, 1e-9) - 1], 1)
        share = np.where(on, size, 0)
        worth *= 1 + np.where(on, share * day, 0) + np.where(always, .35, 1 - share) * ((r - .0014) / 252)[:, None]      # idle money earns T-bill interest
        level *= 1 + np.where(on, day, 0)
        grew = np.where(had & ~new, 1 + night[:, OPTION], 1) * (1 + day[:, OPTION])
        size[:, OPTION] = np.where(on[:, OPTION], np.clip(size[:, OPTION] * grew / np.maximum(1 + size[:, OPTION] * (grew - 1), .01), 0, 1), size[:, OPTION])
        left, paid = left - 1.45 / 365, np.maximum(o_close, 1e-9)
        total[:, t - warm + 1] = now = worth.sum(1)
        # decide
        up = trend[:, t] > np.where(up, -c.buffer, c.buffer)
        signal = np.stack([up, w["vix"][:, t] / w["vix3"][:, t] < c.calm, coin[:, t] > 0, np.ones(n, bool), up], 1)
        stopped = on & (level <= 1 - stops)
        wait = wait & signal | stopped & signal
        want = signal & ~wait & ~stopped
        want[:, STOCKS] = on[:, STOCKS] = True
        roll, aim = left * 365 <= R.OPTION_EXIT_DAYS, np.full((n, 5), float(c.all_bets))
        if c.wobble:
            aim[:, TURBO] *= np.minimum(1, c.wobble / np.maximum(swings[:, t], .01))
        if c.halve:
            top = np.maximum(top, now)
            cut = 1 - now / top > np.where(cut, .10, c.halve)
            top = np.where(cut, top * .9985, top)                                     # the old high fades, so it can come back
            aim *= np.where(cut, .5, 1)[:, None]
        if (t - warm) % 21 == 20:                                                    # once a month the five bets are evened out
            even = now[:, None] / 5
            off = np.abs(worth / even - 1).max(1) > R.REBALANCE_BAND
            size[:, OPTION] = np.where(on[:, OPTION] & off, np.clip(size[:, OPTION] * worth[:, OPTION] / even[:, 0], 0, 1), size[:, OPTION])
            worth = np.where(off[:, None], even - np.abs(even - worth) * np.where(on, size, 0) * fee * (np.arange(5) != OPTION), worth)
    return total


def score(total: np.ndarray) -> np.ndarray:
    """(yearly gain, worst fall) of each market, percent"""
    years = (total.shape[1] - 1) / 252
    return np.array([(total[:, -1] ** (1 / years) - 1) * 100, (total / np.maximum.accumulate(total, 1) - 1).min(1) * 100])


# ── Real history, and how the fear indexes, funds and bitcoin follow the market ────────────


def _past(fresh: bool) -> tuple:
    def make():
        px = {**history(fresh)[0], **prices_of.fetch({*R.core_symbols(), "BTC-USD"}, date(2006, 1, 1), prices_of.last_complete_day(prices_of.datetime.now(prices_of.ET)))}
        f = CACHE / "replay.pkl"
        f.write_bytes(pickle.dumps(px))
        fund, px, _, _ = backtest.replay(f)
        moved: dict = {}
        for j in fund.journal:
            if j["type"] == "MOVE" and j["sleeve"] == "breakouts":
                moved[j["day"]] = moved.get(j["day"], 0) + float(j["cash_delta"])
        eq = fund.equity
        stocks = {b["day"]: (b["breakouts"] - min(moved.get(b["day"], 0), 0)) / (a["breakouts"] + max(moved.get(b["day"], 0), 0)) - 1 for a, b in zip(eq, eq[1:])}
        old = prices_of.fetch(["^NDX", "^GSPC", "^VIX", "^IRX"], date(1985, 1, 1), px["SPY"].days[-1])
        return {k: px[k] for k in ("QQQ", "SPY", "SVXY", "IBIT", "^VIX", "^VIX3M", "^VXN", "^IRX")}, stocks, [(e["day"], e["total"]) for e in eq], old
    return _keep("markets.pkl", fresh, make)


def _moves(s, days):
    """(move from the last close to the open, move to the close)"""
    at = [s.at(d) for d in days]
    return (np.array([s.open[i] * s.adj[i] / s.close[i] / s.adj[i - 1] - 1 if i else 0 for i in at]), np.array([s.adj[i] / s.adj[i - 1] - 1 if i else 0 for i in at]))


def _fit(x, y):
    x = np.c_[np.ones(len(y)), x]
    b = np.linalg.lstsq(x, y, rcond=None)[0]
    return b, y - x @ b


def _smooth(x, half, first):
    a, out, s = 1 - .5 ** (1 / half), np.zeros_like(x), first
    for t in range(x.shape[-1]):
        s = s + a * (x[..., t] - s)
        out[..., t] = s
    return out


swing = lambda r, half: np.log(np.sqrt(_smooth(r ** 2, half, np.full(r.shape[:-1], .2 ** 2 / 252)) * 252) * 100)
week = lambda r: (lambda s: np.concatenate([s[..., :5], s[..., 5:] - s[..., :-5]], -1))(np.cumsum(r, -1))


class Markets:
    def __init__(self, fresh: bool = False):
        px, stocks, self.equity, old = _past(fresh)
        days = self.days = [d for d in px["QQQ"].days if d >= "2006-07-18" and px["SPY"].at(d) is not None]
        last = lambda s: np.array([s.close[s.upto(d) - 1] for d in days])
        r = self.real = {"rate": last(px["^IRX"]) / 100, "vix": last(px["^VIX"]), "vix3": last(px["^VIX3M"]), "vxn": last(px["^VXN"]), "stocks": np.array([stocks.get(d, 0) for d in days])}
        for k, t in (("Q", "QQQ"), ("S", "SVXY"), ("B", "IBIT"), ("M", "SPY")):
            r[k + "_open"], r[k] = _moves(px[t], days)
        v, v3, vx = np.log(r["vix"]), np.log(r["vix3"]), np.log(r["vxn"])
        self.f_vix, e = _fit(np.c_[swing(r["M"], 3), swing(r["M"], 20), week(r["M"])], v)
        self.stick, self.e_vix = np.corrcoef(e[1:], e[:-1])[0, 1], np.diff(e) - np.diff(e).mean()
        self.f_vix3, self.e_vix3 = _fit(np.c_[v, _smooth(v, 30, v[0])], v3)
        self.f_vxn, _ = _fit(np.c_[v, swing(r["Q"], 20)], vx)
        rise, i = np.diff(v, prepend=v[0]), days.index("2011-10-06")
        self.f_calm, self.e_calm = _fit(np.c_[rise, np.maximum(rise, 0) ** 2, np.r_[0, (v3 - v)[:-1]], r["M"]][i:], r["S"][i:])
        self.f_stocks, self.e_stocks = _fit(r["M"][(i := days.index("2007-06-05")):, None], r["stocks"][i:])
        self.f_coin, self.e_coin = _fit(r["Q"][(i := days.index("2014-09-18")):, None], r["B"][i:])
        ndx, spx = old["^NDX"], old["^GSPC"]
        od = [d for d in ndx.days if "1985-10-02" <= d < days[0] and spx.at(d)]
        o = {"rate": np.array([old["^IRX"].close[old["^IRX"].upto(d) - 1] / 100 for d in od]), "vix": np.array([old["^VIX"].close[old["^VIX"].upto(d) - 1] if d >= "1990-01-02" else np.nan for d in od])}
        for k, s in (("Q", ndx), ("M", spx)):
            gap, move = _moves(s, od)
            o[k], o[k + "_open"] = move, np.where(np.abs(gap) > np.abs(move) * 1.5 + .02, move * .4, gap)            # some old opens are wrong
        self.old, self.n_old = {k: np.r_[o[k], r[k]] for k in o}, len(od)
        guess = np.exp(swing(self.old["M"], 10)) * 1.15 + 3
        self.fear = np.where(np.isnan(self.old["vix"]), guess, self.old["vix"])

    @staticmethod
    def _pieces(g, e, n, days, long):
        i = g.integers(0, len(e) - long, (n, days // long + 1))
        return e[(i[..., None] + np.arange(long)).reshape(n, -1)[:, :days]]

    def finish(self, g, q, m, q_open, rate, vix=None) -> dict:
        """Adds what follows from the market: the fear indexes, the volatility fund, bitcoin and the stock breakouts. `vix`: real levels where known."""
        n, days = q.shape
        apply = lambda b, *x: b[0] + sum(k * v for k, v in zip(b[1:], x))
        noise, s, kick = np.zeros((n, days)), np.zeros(n), g.choice(self.e_vix, (n, days)) * .55
        for t in range(days):
            noise[:, t] = s = self.stick * s + kick[:, t]
        v = np.clip(apply(self.f_vix, swing(m, 3), swing(m, 20), week(m)) + noise, np.log(9), np.log(95))
        if vix is not None:
            v = np.where(np.isnan(vix), v, np.log(np.where(np.isnan(vix), 20, vix)))
        v3 = apply(self.f_vix3, v, _smooth(v, 30, v[:, 0])) + g.choice(self.e_vix3, (n, days)) * .5
        rise, gap = np.diff(v, axis=1, prepend=v[:, :1]), np.c_[np.zeros(n), (v3 - v)[:, :-1]]
        calm = np.clip(.10 / 252 + apply(self.f_calm, rise, np.maximum(rise, 0) ** 2, gap, m) + g.choice(self.e_calm, (n, days)), -.6, .3)      # .10: its real yearly average since 2006
        coin = np.clip(self.f_coin[1] * q + self._pieces(g, self.e_coin - self.e_coin.mean(), n, days, 30) + g.uniform(-.4, .6, (n, 1)) / 252, -.5, .5)
        return {"Q": q, "Q_open": q_open, "M": m, "rate": rate, "vix": np.exp(v), "vix3": np.exp(v3), "vxn": np.exp(apply(self.f_vxn, v, swing(q, 20))), "S": calm, "S_open": calm * .45,
                "B": coin, "B_open": coin * g.uniform(.2, .9, (n, days)), "stocks": np.clip(self.f_stocks[0] / 2 + self.f_stocks[1] * m + self._pieces(g, self.e_stocks, n, days, 15), -.2, .2)}

    def _from(self, g, i, rate=None):
        o = self.old
        return self.finish(g, o["Q"][i], o["M"][i], o["Q_open"][i], o["rate"][i] if rate is None else rate, o["vix"][i])

    def make_old(self, g, n):
        return self._from(g, g.integers(0, self.n_old - DAYS, n)[:, None] + np.arange(DAYS))

    def make_mixed(self, g, n):
        """Each piece starts at about the level of fear where the last one ended."""
        pick = np.zeros((n, DAYS), int)
        for k in range(n):
            t, fear = 0, None
            while t < DAYS:
                long = int(g.integers(20, 121))
                can = np.arange(1, len(self.fear) - long)
                if fear and (near := np.abs(np.log(self.fear[can - 1] / fear)) < .12).any():
                    can = can[near]
                a, m = int(g.choice(can)), min(long, DAYS - t)
                pick[k, t:t + m] = np.arange(a, a + m)
                t, fear = t + m, self.fear[a + m - 1]
        return self._from(g, pick, np.repeat(g.uniform(0, .06, (n, 1)), DAYS, 1))

    def make_invented(self, g, n):
        m = _walk(g, n, DAYS, g.uniform(.03, .31, n), g.uniform(.09, .19, n))
        q = np.clip(g.uniform(.9, 1.4, (n, 1)) * m + g.normal(0, 1, (n, DAYS)) * g.uniform(.003, .009, (n, 1)) + g.uniform(-.05, .06, (n, 1)) / 252, -.25, .2)
        return self.finish(g, q, m, _overnight(g, q), np.repeat(g.uniform(0, .07, (n, 1)), DAYS, 1))

    def make_2027(self, g, n, only=None):
        """`only`: the events to include in every market. None: each by its chance."""
        cal, d, h, r = [], self.days[-1], WARM, self.real
        while (d := SR.next_session(d).isoformat()) <= "2027-12-31":
            cal.append(d)
        days, ge = len(cal), np.random.default_rng(g.integers(1 << 40))                  # events draw their own luck, so the rest of each market stays the same
        kick = {k: np.zeros((n, days)) for k in "MQB"}
        for name, (chance, when, hits) in EVENTS.items():
            a, b = (next((i for i, x in enumerate(cal) if x >= y), days - 1) for y in when)
            for i in np.flatnonzero(ge.random(n) < chance if only is None else np.full(n, name in only)):
                start = int(ge.integers(a, b + 1))
                for what, low, high, over, back, slow in hits:
                    size, end = ge.uniform(*sorted((low, high))), min(days, start + over)
                    kick[what][i, start:end] += size / over
                    kick[what][i, end:end + slow] -= size * back / slow
        m = _walk(g, n, days, g.uniform(.06, .24, n), g.uniform(.10, .17, n), kick["M"])
        q = np.clip(1.2 * m + g.normal(0, .006, (n, days)) + kick["Q"], -.25, .2)
        before = lambda k: np.repeat(r[k][None, -h:], n, 0)
        w = self.finish(g, np.c_[before("Q"), q], np.c_[before("M"), m], np.c_[before("Q_open"), _overnight(g, q)], np.c_[before("rate"), np.full((n, days), r["rate"][-1])], np.c_[before("vix"), np.full((n, days), np.nan)])
        for k in ("S", "S_open", "B", "B_open", "vix3", "vxn"):
            w[k][:, :h] = before(k)
        w["B"][:, h:] += kick["B"]
        w["B_open"][:, h:] += kick["B"] * .45
        return w


def _overnight(g, x):
    return x * np.clip(g.normal(.45, .45, x.shape), -.5, 1.4)


def _walk(g, n, days, drift, vol, kick=None):
    """Daily moves that switch between normal, panic, boom and sideways spells. Falls make the next days wilder."""
    out, state, now, level, anchor = np.zeros((n, days)), np.zeros(n, int), vol.copy(), np.zeros(n), np.zeros(n)
    start, stop = np.cumsum(g.uniform([.001, .002, .002], [.004, .007, .007], (n, 3)), 1), 1 / g.uniform([30, 40, 60], [200, 200, 300], (n, 3))
    panic, boom, wilder, often, big = -g.uniform(.1, .7, n), g.uniform(.1, .5, n), g.uniform(1.3, 3, n), g.uniform(0, 3, n) / 252, g.uniform(.02, .08, n)
    for t in range(days):
        u, calm = g.random(n), state == 0
        state = np.where(calm, np.where(u < start[:, 0], 1, np.where(u < start[:, 1], 2, np.where(u < start[:, 2], 3, 0))), np.where(u < stop[np.arange(n), np.maximum(state - 1, 0)], 0, state))
        anchor = np.where(calm & (state == 3), level, anchor)
        now = now + .08 * (vol * np.where(state == 1, wilder, np.where(state == 2, 1.2, 1)) - now)
        pull = np.where(state == 1, panic, np.where(state == 2, boom, np.where(state == 3, -12 * (level - anchor), drift))) / 252
        x = pull + now / np.sqrt(252) * g.standard_t(4, n) / 1.414 + np.where(g.random(n) < often, -big * g.uniform(-.4, 1, n), 0) + (0 if kick is None else kick[:, t])
        out[:, t] = x = np.clip(x, -.2, .12)
        now = np.clip(now * (1 + np.where(x < 0, -2.5 * x, -x)), vol * .5, 1.2)
        level += x
    return out


# Name: (chance, (earliest, latest day it starts), [(M the market, Q extra for the Nasdaq, B bitcoin; smallest and biggest move, over how many days, share won back, in how many days)]).
# The dates are real (docs/WHATIF.md has the sources). The chances and sizes are guesses, sized from similar events.
EVENTS = {
    "Funding runs out March 19, shutdown": (.35, ("2027-03-15", "2027-03-19"), [("M", -.01, -.06, 10, .9, 20)]),
    "Shock result in France, April 11 or 25": (.30, ("2027-04-12", "2027-04-26"), [("M", -.01, -.06, 3, .8, 25)]),
    "Debt limit fight, August to November": (.50, ("2027-08-02", "2027-11-10"), [("M", -.04, -.17, 15, .75, 40)]),
    "Debt limit: a payment is missed": (.03, ("2027-09-01", "2027-11-19"), [("M", -.15, -.35, 12, .5, 50)]),
    "Fed raises rates again and again": (.45, ("2027-01-27", "2027-01-27"), [("M", -.02, -.15, 90, 0, 1), ("Q", 0, -.08, 90, 0, 1)]),
    "Fed stops or cuts": (.25, ("2027-03-17", "2027-03-17"), [("M", .02, .12, 60, 0, 1)]),
    "Tariffs repealed or struck down": (.25, ("2027-02-01", "2027-10-15"), [("M", .01, .08, 8, 0, 1)]),
    "New tariffs by the president": (.30, ("2027-01-11", "2027-10-15"), [("M", -.03, -.15, 6, .7, 40)]),
    "AI rules or a data center tax advance": (.25, ("2027-04-01", "2027-11-30"), [("Q", -.03, -.12, 15, .3, 40), ("M", 0, -.04, 15, 0, 1)]),
    "AI spending collapses": (.15, ("2027-01-15", "2027-08-20"), [("M", -.12, -.30, 70, 0, 1), ("Q", -.06, -.20, 70, 0, 1)]),
    "AI boom goes on": (.30, ("2027-01-04", "2027-06-25"), [("M", .05, .15, 100, 0, 1), ("Q", .04, .18, 100, 0, 1)]),
    "Crypto law goes against bitcoin": (.25, ("2027-01-15", "2027-11-15"), [("B", -.10, -.40, 10, 0, 1)]),
    "Crypto law helps bitcoin": (.20, ("2027-01-15", "2027-11-15"), [("B", .10, .40, 15, 0, 1)]),
    "Impeachment fight": (.30, ("2027-03-01", "2027-11-15"), [("M", 0, -.07, 20, .8, 30)]),
    "Higher company taxes look likely": (.10, ("2027-04-01", "2027-11-30"), [("M", -.02, -.08, 20, 0, 1)]),
    "War, pandemic or cyber attack": (.08, ("2027-01-08", "2027-11-15"), [("M", -.12, -.35, 15, .5, 60)]),
}

# ── Running it ────────────────────────────────────────────────────────────────

CTX: dict = {}


def _group(job):
    kind, seed, n, only = job
    g, mk = np.random.default_rng([seed, n]), CTX["markets"]
    w = mk.make_2027(g, n, only) if kind == "2027" else getattr(mk, f"make_{kind}")(g, n)
    hold = np.cumprod(1 + np.c_[np.zeros(n), w["M"][:, WARM:]], 1)
    return kind, only, {"S&P 500": score(hold), **{k: score(autopilot(w, **v)) for k, v in (TRY if only is None else {"As it is": {}}).items()}}


def run(times: int, seed: int, fresh: bool = False) -> list[tuple[str, list, list]]:
    """Tables: (title, head, rows)"""
    mk = CTX["markets"] = Markets(fresh)
    parts, tables = 4, []
    real = {k: v[None] for k, v in mk.real.items()}
    copy, e = score(autopilot(real, warm=mk.days.index(mk.equity[0][0]) + 1))[:, 0], np.array([x for _, x in mk.equity])[None] / mk.equity[0][1]
    tables.append(("Is the fast copy right? Real prices since June 2007, percent", ["", "A year", "Worst fall"], [["Fast copy", *copy], ["Real code", *score(e)[:, 0]]]))
    with Pool() as p:
        jobs = [(k, seed * 100 + i, times // parts, None) for k in ("old", "mixed", "invented", "2027") for i in range(parts)]
        got = p.map(_group, jobs, chunksize=1)
        alone = p.map(_group, [("2027", seed, times // parts, x) for x in ([], *([e] for e in EVENTS))], chunksize=1)
    for kind in ("old", "mixed", "invented", "2027"):
        x = [r for k, _, r in got if k == kind]
        res = {k: np.concatenate([r[k] for r in x], 1) for k in x[0]}
        now = res["As it is"]
        tables.append((f"{kind.capitalize()} markets, {now.shape[1]} of them, percent", ["Version", "Typical year", "Average growth", "Bad case (1 in 10)", "Typical worst fall", "Bad worst fall (1 in 10)", "Smaller fall than now in"],
                       [[k, np.median(a), (np.exp(np.log1p(np.maximum(a, -99) / 100).mean()) - 1) * 100, np.percentile(a, 10), np.median(b), np.percentile(b, 10), (b > now[1]).mean() * 100] for k, (a, b) in res.items()]))
    base = alone[0][2]
    diff = lambda r, k: np.median(r[k][0] - base[k][0])
    tables.append(("Each 2027 event alone, if it happens: change in the year's gain, points", ["Event", "S&P 500", "Autopilot", "Autopilot's worst fall"], [[o[0], diff(r, "S&P 500"), diff(r, "As it is"), np.median(r["As it is"][1])] for _, o, r in alone[1:]]))
    return tables
