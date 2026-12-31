"""
  python -m signals run       update the signals, their record and the bot's trade log
  python -m signals movers    test every other market sign against history
  python -m signals notify    open a GitHub issue for each new alert (GitHub emails it to the owner)
  python -m signals daily     email the evening update: buys, exits, shmita and trends
  python -m signals intraday  email the new day-trade ideas and their exits (.github/workflows/buys.yml)
  python -m signals watch     the same, several times through the trading day
  python -m signals watchlist pick the stocks the day-trading experiment watches next
  python -m signals push      copy everything to Supabase (only works inside GitHub Actions)
  python -m signals replay    rebuild the trade log of the 2007-now backtest -> site/data/
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from fund import data
from fund import rules as FR
from fund.__main__ import load_plans
from paper.storage import LocalStorage
from signals import alerts, cloud, digest, market, message, movers, plain, shmita, study, trades, watchlist
from signals import rules as R

ALERT_COLS = ["id", "created_at", "based_on_close", "signal", "kind", "side", "event_date", "sp500", "headline"]
DAILY_COLS = ["day", "recorded_at", "sp500", "tbill_yield_pct", "trend_says", "trend_gap_pct", "trend_sells_below",
              "trend_buys_above", "calendar_says", "hebrew_year", "days_to_next_calendar_date", "bot_value", "bot_yardstick"]
MONTH_COLS = ["month", "day", "sp500", "stocks_growth_of_1", "tbills_growth_of_1", "trend_gap_pct", "trend_says",
              "calendar_says", "hebrew_year", "year_of_7", "shmita_year"]
ROUND_COLS = ["signal", "sold_on", "bought_back_on", "days_out", "stocks_did_pct", "tbills_did_pct",
              "points_gained_by_selling", "selling_helped", "when"]
WARN_AGAIN_DAYS = 60
STALE_ALERT_DAYS = 10                        # an older alert that never went out is no longer news


def build_view(m: market.Market, live_since: str) -> tuple[dict, list[dict]]:
    today = R.next_session(m.days[-1])
    sw, read, lines = R.switches(m), R.trend_readings(m)[-1], R.trend_lines(m)
    ev = R.next_calendar_event(today)
    year = R.next_shmita(today)
    d = lambda x: message.nice(x if isinstance(x, str) else x.isoformat())
    trend_state, cal_state = R.state_of(sw["trend"]), R.state_of(sw["calendar"])
    sh = shmita.view(m, today, trend_state)
    trend_next = (f"Sell if the S&P 500 ends the month below {lines['sell_below']:,.0f}" if trend_state == "stocks"
                  else f"Buy if the S&P 500 ends the month above {lines['buy_above']:,.0f}")
    cal_next = {"before": f"Warn if the S&P 500 closes below {sh['sell_below']:,.0f}",
                "watching": f"Sell if the S&P 500 closes below {sh['sell_below']:,.0f}",
                "out": f"Buy back if the S&P 500 closes above {sh['buy_above'] or 0:,.0f}"}[sh["phase"]]
    signals = {
        "trend": {"state": trend_state, "next": trend_next,
                  "decided_on": read["day"], "decided_gap_pct": round(read["gap"] * 100, 2), "now": lines,
                  **study.record(m, sw["trend"])},
        "calendar": {"state": cal_state, "next": cal_next, "event": ev,
                     "shmita_starts": R.rosh_hashanah(year).isoformat(),
                     "shmita_ends": R.rosh_hashanah(year + 1).isoformat(),
                     "hebrew_year": R.hebrew_year(today), "year_of_7": (R.hebrew_year(today) - 1) % 7 + 1,
                     **study.record(m, sw["calendar"])}}
    out = [n for n in R.NAMES if signals[n]["state"] == "cash"]
    headline = "both signals say stay in stocks" if not out else "both signals say cash" if len(out) == 2 else \
        f"{R.NAMES[out[0]]} says cash, the other says stocks"
    rounds = [{**r, "when": "live" if r["sold_on"] > live_since else "past data"}
              for n in R.NAMES for r in study.rounds(m, sw[n])]
    view = {"as_of": m.days[-1], "sp500": round(m.price[-1], 2),
            "sp500_day_pct": round((m.price[-1] / m.price[-2] - 1) * 100, 2), "sp500_month_pct": round((m.price[-1] / m.price[-22] - 1) * 100, 1), "tbill_yield_pct": m.bill_rate, "headline": headline,
            "signals": signals, "july": study.july_study(m, today),
            "shmita": sh}
    return view, sorted(rounds, key=lambda r: r["sold_on"], reverse=True)


def month_rows(m: market.Market) -> list[dict]:
    reads = {r["i"]: r for r in R.trend_readings(m)}
    sw = R.calendar_switches(m)
    out = []
    for i in R.month_ends(m):
        d, r = date.fromisoformat(m.days[i]), reads.get(i)
        y = R.hebrew_year(d)
        out.append({"month": m.days[i][:7], "day": m.days[i], "sp500": round(m.price[i], 2),
                    "stocks_growth_of_1": f"{m.stocks[i]:.5g}", "tbills_growth_of_1": f"{m.bills[i]:.5g}",
                    "trend_gap_pct": round(r["gap"] * 100, 2) if r else "", "trend_says": r["state"] if r else "",
                    "calendar_says": R.state_of([x for x in sw if x["i"] <= i + 1]), "hebrew_year": y, "year_of_7": (y - 1) % 7 + 1,
                    "shmita_year": "yes" if y % 7 == 0 else "no"})
    return out


def new_alerts(view: dict, old: list[dict], now: str) -> list[dict]:
    """Compares today's answers with the last ones announced. Safe after missed runs and repeat runs."""
    ids, out = {a["id"] for a in old}, []

    def add(aid, signal, kind, side="", event=""):
        if aid not in ids:
            out.append({"id": aid, "created_at": now, "based_on_close": view["as_of"], "signal": signal, "kind": kind,
                        "side": side, "event_date": event, "sp500": view["sp500"], "headline": view["headline"]})

    if not old:
        add(f"start-{view['as_of']}", "all", "START", view["signals"]["trend"]["state"] + "/" + view["signals"]["calendar"]["state"])
        return out
    first = dict(zip(R.NAMES, next(a for a in old if a["kind"] == "START")["side"].split("/")))
    for name in R.NAMES:
        s = view["signals"][name]
        sent = [a["side"] for a in old if a["signal"] == name and a["kind"] == "SIGNAL"]
        told = {"SELL": "cash", "BUY": "stocks"}[sent[-1]] if sent else first[name]
        if s["state"] != told:
            side = "SELL" if s["state"] == "cash" else "BUY"
            add(f"{name}-{side.lower()}-{view['as_of']}", name, "SIGNAL", side)
    ev = view["signals"]["calendar"]["event"]
    sh, warned = view["shmita"], [a["based_on_close"] for a in old if a["kind"] == "WARNING"]
    if sh["phase"] == "before" and sh["sign_on"] and (not warned or (date.fromisoformat(view["as_of"]) - date.fromisoformat(warned[-1])).days > WARN_AGAIN_DAYS):
        add(f"calendar-warning-{view['as_of']}", "calendar", "WARNING")
    due = [n for n in R.HEADS_UP_DAYS[ev["side"]] if ev["days"] <= n]
    if due:
        add(f"calendar-{ev['date']}-heads-up-{min(due)}", "calendar", "HEADS_UP", ev["side"], ev["date"])
    return out


def cmd_run(root: Path, fund_dir: Path, research_json: Path, clock=lambda: datetime.now(data.ET), load=market.load) -> int:
    store, now = LocalStorage(root), clock()
    stamp = now.isoformat(timespec="seconds")
    m = load(data.last_complete_day(now))
    daily = store.read_csv("daily.csv")
    view, rounds = build_view(m, daily[0]["day"] if daily else m.days[-1])
    old = store.read_csv("alerts.csv")
    alerts = new_alerts(view, old, stamp)

    fund = LocalStorage(fund_dir)
    card = fund.read_json("summary.json") or {}
    journal, bot = fund.read_csv("journal.csv"), []
    if journal:
        need = {r["ticker"] for r in journal if r["ticker"] and not FR.is_option(r["ticker"])} | set(FR.core_symbols())
        since = date.fromisoformat(journal[0]["day"]) - timedelta(days=FR.HISTORY_DAYS)
        px = data.fetch(need, since, m.days[-1], strict=True)
        last = fund.read_json("state.json")["last_day"]
        bot = trades.trade_rows(journal, px, load_plans(fund_dir), "live", last)
    store.write_csv("bot_trades.csv", bot, trades.COLS)

    t, c = view["signals"]["trend"], view["signals"]["calendar"]
    if not daily or daily[-1]["day"] < view["as_of"]:
        store.append_csv("daily.csv", [{
            "day": view["as_of"], "recorded_at": stamp, "sp500": view["sp500"], "tbill_yield_pct": view["tbill_yield_pct"],
            "trend_says": t["state"], "trend_gap_pct": t["now"]["gap_pct"], "trend_sells_below": t["now"]["sell_below"],
            "trend_buys_above": t["now"]["buy_above"], "calendar_says": c["state"], "hebrew_year": c["hebrew_year"],
            "days_to_next_calendar_date": c["event"]["days"], "bot_value": card.get("value", ""),
            "bot_yardstick": card.get("spy_value", "")}], DAILY_COLS)
    store.write_csv("months.csv", month_rows(m), MONTH_COLS)
    store.write_csv("signal_record.csv", rounds, ROUND_COLS)
    store.append_csv("alerts.csv", alerts, ALERT_COLS)
    report = json.loads(research_json.read_text()) if research_json.exists() else None
    readings = plain.readings(report)
    view["shmita"]["signs"] = shmita.signs(m, t["state"], readings)
    store.write_json("latest.json", {**view, "updated_at": stamp, "readings": readings,
                                     "readings_as_of": report["meta"]["as_of"] if report else None})
    print(json.dumps({"as_of": view["as_of"], "headline": view["headline"], "new_alerts": [a["id"] for a in alerts],
                      "bot_trades": len(bot)}, indent=2))
    return 0


def cmd_notify(root: Path, clock=lambda: datetime.now(data.ET)) -> int:
    """Safe to run any number of times: an alert that already has an issue is skipped."""
    store = LocalStorage(root)
    view = store.read_json("latest.json")
    oldest = (clock() - timedelta(days=STALE_ALERT_DAYS)).isoformat()
    todo = [a for a in store.read_csv("alerts.csv") if a["created_at"] >= oldest]
    if not todo:
        print("nothing to announce")
        return 0
    site = _site()
    return _announce([(a["id"], message.title(a), message.body(a, view, site)) for a in todo], "signal")


def _site() -> str:
    owner, name = os.environ.get("GITHUB_REPOSITORY", "owner/repo").split("/")
    return f"https://{owner.lower()}.github.io/{name}/"


def _sent(label: str) -> str:
    """The text of the latest emails of this kind. Only the bot's own count."""
    repo, token = os.environ.get("GITHUB_REPOSITORY", "owner/repo"), os.environ.get("GITHUB_TOKEN")
    if not token:
        return ""
    r = requests.get(f"https://api.github.com/repos/{repo}/issues", timeout=20, params={"labels": label, "state": "all", "per_page": 50},
                     headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    r.raise_for_status()
    return "".join(i["body"] or "" for i in r.json() if i["user"]["login"] == "github-actions[bot]")


def _announce(mail: list[tuple[str, str, str]], label: str) -> int:
    """(id, title, text): opens one issue each, which GitHub emails to the owner. An id that was sent before is skipped."""
    repo, token = os.environ.get("GITHUB_REPOSITORY", "owner/repo"), os.environ.get("GITHUB_TOKEN")
    owner = repo.split("/")[0]
    if not token:
        for _, title, text in mail:
            print(title + "\n\n" + text + "\n")
        return 0
    api, h = f"https://api.github.com/repos/{repo}/issues", {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    sent = _sent(label)
    for key, title, text in mail:
        marker = f"<!-- {key} -->"
        if marker in sent:
            continue
        r = requests.post(api, headers=h, timeout=20, json={
            "title": title, "labels": [label], "assignees": [owner],
            "body": f"{text}\n\ncc @{owner}\n{marker}"})
        r.raise_for_status()
        print("announced:", r.json()["html_url"])
    return 0


def cmd_daily(root: Path) -> int:
    """One email per trading day, however often this runs."""
    store = LocalStorage(root)
    view, engine = store.read_json("latest.json"), LocalStorage(root.parent / "engine").read_json("latest.json")
    try:
        day_trades = cloud.rows(f"day_trade_days?day=eq.{view['as_of']}")
    except Exception as e:  # noqa: BLE001: a missing extra must not stop the email
        day_trades = []
        print("no day trades in tonight's email:", e)
    try:
        crowd = cloud.rows("crowd_trades?order=bought_at&limit=1000")
    except Exception as e:  # noqa: BLE001: same
        crowd = []
        print("no crowd account in tonight's email:", e)
    equity = LocalStorage(root.parent / "fund").read_csv("equity.csv")
    title, text = digest.write(view, engine, store.read_json("movers.json"), _site(), day_trades, crowd, float(equity[-1]["total"]) if equity else None)
    return _announce([(f"daily-{view['as_of']}", title, text)], "daily")


def cmd_intraday(clock=lambda: datetime.now(data.ET), rows=cloud.rows) -> int:
    """During market hours: ideas not emailed yet, and how the emailed ones ended."""
    now, ask = clock(), lambda path: rows(path)
    day = now.date().isoformat()
    tick = next(iter(ask("market_ticks?order=at.desc&limit=1")), None)
    if not tick or tick["day"] != day or (now - datetime.fromisoformat(tick["at"])).total_seconds() > alerts.STALE_MINUTES * 60:
        print("the market is closed or the watcher is resting")
        return 0
    got = alerts.write(ask(f"day_trades?day=eq.{day}&strategy=neq.coin_flip&order=bought_at.desc"), tick, ask("day_trade_score"), now, _sent("buys"), _site())
    if not got:
        print("nothing new")
        return 0
    return _announce([(f"buys-{now:%Y-%m-%d-%H%M}", *got)], "buys")


def _in_charge() -> bool:
    """GitHub starts scheduled runs hours late or not at all, so several overlap. Only the oldest one sends."""
    me = os.environ.get("GITHUB_RUN_ID")
    if not me:
        return True
    r = requests.get(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/buys.yml/runs", params={"status": "in_progress", "per_page": 50},
                     headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}, timeout=30)
    r.raise_for_status()
    return min([int(me), *(x["id"] for x in r.json()["workflow_runs"])]) == int(me)


def cmd_watch(clock=lambda: datetime.now(data.ET), sleep=time.sleep, check=cmd_intraday, in_charge=_in_charge) -> int:
    """Stay on through the trading day and check at each time in alerts.TIMES. A failed check is tried again a minute later."""
    begin, done, failed = clock(), "", False
    if begin.weekday() > 4 or begin < begin.replace(hour=9, minute=30) - timedelta(hours=alerts.WAIT_HOURS):
        print("too early, a later run takes over")
        return 0
    while (now := clock()) - begin < timedelta(hours=alerts.STAY_HOURS) and f"{now:%H:%M}" < alerts.CLOSE and done != alerts.TIMES[-1]:
        due = max((t for t in alerts.TIMES if t <= f"{now:%H:%M}"), default="")
        if due != done:
            try:
                if in_charge():
                    failed = check() != 0
                    done = done if failed else due
            except requests.RequestException as e:
                failed = True
                print(f"{now:%H:%M} check failed, trying again: {type(e).__name__}")
        sleep(60)
    return int(failed)


def cmd_replay(out: Path, cache: Path | None) -> int:
    from fund.backtest import replay
    f, px, plans, _ = replay(cache)
    rows = trades.trade_rows(f.journal, px, plans, "replay", f.st["last_day"])
    gained = sum(r["profit_usd"] for r in rows)
    interest = trades.interest(f.journal, px, f.st["last_day"])
    if abs(gained + interest - (f.equity[-1]["total"] - FR.STARTING_CASH)) > 1 + 0.01 * len(rows):
        raise RuntimeError("the trade log does not add up to the account's profit")
    out.mkdir(parents=True, exist_ok=True)
    LocalStorage(out).write_csv("bot_trades_replay.csv", rows, trades.COLS)
    LocalStorage(out).write_json("bot_lessons.json", {
        "rules_id": FR.rules_id(), "start": f.equity[0]["day"], "end": f.equity[-1]["day"], "tbill_interest_usd": round(interest, 2), **trades.lessons(rows)})
    print(f"{len(rows)} trades, profit ${gained:,.0f} and ${interest:,.0f} of T-bill interest, matches the account")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m signals", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "movers", "notify", "daily", "intraday", "watch", "watchlist", "push", "replay"])
    ap.add_argument("--data-dir", default=os.environ.get("SIGNALS_DATA_DIR", ".paper-data/signals"))
    ap.add_argument("--fund-dir", default=os.environ.get("FUND_DATA_DIR", ".paper-data/fund"))
    ap.add_argument("--research", default=".paper-data/research/latest.json")
    ap.add_argument("--out", default="site/data", help="replay: where to write")
    ap.add_argument("--cache", help="replay: keep downloaded prices in this file")
    a = ap.parse_args()
    if a.command == "run":
        return cmd_run(Path(a.data_dir), Path(a.fund_dir), Path(a.research))
    if a.command == "watch":
        return cmd_watch()
    if a.command == "movers":
        m = market.load(data.last_complete_day(datetime.now(data.ET)))
        LocalStorage(Path(a.data_dir)).write_json("movers.json", movers.view(m, movers.load_series(), R.next_session(m.days[-1]), movers.load_world(m.days[-1])))
        return 0
    if a.command == "notify":
        return cmd_notify(Path(a.data_dir))
    if a.command == "daily":
        return cmd_daily(Path(a.data_dir))
    if a.command == "intraday":
        return cmd_intraday()
    if a.command == "watchlist":
        rows = watchlist.build(date.fromisoformat(data.last_complete_day(datetime.now(data.ET))))
        if len(rows) < 50:
            print(f"only {len(rows)} stocks had prices; keeping the old list")
            return 1
        LocalStorage(Path(a.data_dir)).write_csv("watchlist.csv", rows, watchlist.COLS)
        print(len(rows), "stocks picked")
        return 0
    if a.command == "push":
        return cloud.push(Path(a.data_dir), Path(a.fund_dir))
    return cmd_replay(Path(a.out), Path(a.cache) if a.cache else None)


if __name__ == "__main__":
    sys.exit(main())
