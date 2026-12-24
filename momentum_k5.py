#!/usr/bin/env python3
"""Momentum 30-day · Kalshi 5 · Nov 30 rules (momk5-v1): the PAPER TWIN and the Friday table. It places no order and holds no key
beyond the read-only market-data key the Trading lane already uses on the VPS.

PRE-REGISTERED 2026-11-30 (docs/prereg_momentum_kalshi_2026-11-30.md), before the first check. Frozen: a change is a new version
with a fresh record. It is momentum_rot_30 (momrot-v1) with three changes: 5 holdings, a universe of the S&P 500 members that have
an ACTIVE stock perp on Kalshi at the check, and small live slots. Everything else is momentum_rot's own code, called from here:
eligibility, the 21-day exit, the 63-day ranking, the Friday check, next-open fills at 10 bp, the SPY book and the stats.

  Universe  data/sp500.json members whose Kalshi stock perp is listed active (GET /trade-api/v2/margin/markets, public; BRK-B is
            Kalshi's KXBRKBPERP). The list read at each check is stored with the record the first time that check is seen.
  Twin      the rule with ideal fills: the stock's next open, 10 bp a side, five equal-weight slots, adjusted bars. It never skips
            a name. The verdict is read on this record.
  Random    five slots, the same exit rule and eligible set, random names: random.Random("momk5-v1|<check date>").
  Table     data/momentum_k5_leads.json, written after each check: one row for EVERY name in that check's universe (eligible, the
            63-day return, the exit flag), so whoever trades the rule can take the next name when one cannot be bought.

Run by market_daily.sh after momentum_rot.py. The record is a deterministic replay from START_CHECK on every run.
"""
import datetime as dt
import json
import os
import random
import sys
import urllib.request
from zoneinfo import ZoneInfo

import momentum_rot as R

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "momentum_k5_ledger.json")
FEED = os.path.join(ROOT, "data", "momentum_k5_leads.json")
LANE = "momentum_k5"
VERSION = "momk5-v1"
NAME = "Momentum 30-day · Kalshi 5 · Nov 30 rules"
REGISTERED = "2026-11-30"
START_CHECK = R.START_CHECK                       # 2026-12-04, the same first check as the Dec 4 rules
CFG = dict(exit_days=21, slots=5, label="21-day exit, 5 holdings, Kalshi stock perps only")
KALSHI_MARKETS = "https://external-api.kalshi.com/trade-api/v2/margin/markets"
ALIAS = {"BRKB": "BRK-B"}                         # Kalshi's ticker -> the symbol data/sp500.json writes
# NYSE full-day closures, for the trade date written on the table (the day after a check that the market is open).
HOLIDAYS = {"2026-12-25", "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05",
            "2027-09-06", "2027-11-25", "2027-12-24"}
# The Nov 30 2026 replay on the research prices, Jan 2024 to Nov 24 2026, 10 bp a side. NOT part of the record.
BACKTEST = dict(cagr=0.246, maxdd=-0.28, sharpe=0.91, holdings=5, spy_sharpe=1.05)


def kalshi_listed(get=None):
    """{symbol: Kalshi ticker} for every ACTIVE stock perp. Raises when the list cannot be read (the check then waits a run)."""
    if get is None:
        def get():
            req = urllib.request.Request(KALSHI_MARKETS, headers={"User-Agent": "edge-machine/1.0", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as f:
                return json.loads(f.read())
    d = get()
    out = {}
    for m in (d.get("markets") if isinstance(d, dict) else d) or []:
        t = str(m.get("ticker") or "")
        if m.get("asset_class") != "Equities" or m.get("status") != "active" or not (t.startswith("KX") and t.endswith("PERP")):
            continue
        sym = t[2:-4]
        out[ALIAS.get(sym, sym)] = t
    if not out:
        raise ValueError("Kalshi listed no active stock perp")
    return out


def rng(day):
    return random.Random(f"{VERSION}|{day}")


def next_trading_day(day, dates=()):
    """The first market day after `day`: the next bar when one exists, else the next weekday that is not a full-day holiday."""
    later = [d for d in dates if d > day]
    if later:
        return min(later)
    d = dt.date.fromisoformat(day)
    while True:
        d += dt.timedelta(days=1)
        if d.weekday() < 5 and d.isoformat() not in HOLIDAYS:
            return d.isoformat()


def table(data, day, members, tickers):
    """One row per name in the check's universe, from closes through `day` only."""
    i = data.idx[day]
    rows = []
    for sym in sorted(members):
        if sym == R.BENCH or sym not in tickers:
            continue
        r63, r21 = data.ret(sym, i, R.RANK_DAYS), data.ret(sym, i, CFG["exit_days"])
        ok = sym in data.C and R.eligible(data, sym, i)
        rows.append({"symbol": sym, "ticker": tickers[sym], "eligible": bool(ok), "r63": None if r63 is None else round(r63, 6),
                     "exit": not (r21 or 0) > 0})
    return rows


def feed_payload(data, day, members, tickers, now):
    return {"lane": LANE, "version": VERSION, "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "check": day,
            "trade_date": next_trading_day(day, data.dates), "names": table(data, day, members, tickers)}


def write_feed(payload, path=FEED):
    """Written when the check or its rows changed; an unchanged table keeps its first timestamp. -> True when written."""
    try:
        old = json.load(open(path))
    except (OSError, ValueError):
        old = None
    same = lambda p: {k: v for k, v in (p or {}).items() if k != "updated_at"}        # noqa: E731
    if old is not None and same(old) == same(payload):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(payload, f, indent=1, sort_keys=True)
    os.replace(tmp, path)
    return True


# THE FRIDAY TABLE ON TIME (2026-12-19). Fri 2026-12-11's run published nothing, so the table for the Dec 14 open reached the site
# only on Monday evening and the follower refused the Dec 4 table it still held as stale (over its 5-day limit). The weekday run
# (market_daily.sh, 16:10 ET) writes it; if a check's table is not on main by RETRY_FROM, the hourly server status job retries
# (scripts/vps_momentum_retry.sh) until the trade date's RETRY_UNTIL, and the daily health check reports it red after DUE_BY.
# None of this changes the rules, the table's format or the record: a retry is the same run as the weekday one.
ET = ZoneInfo("America/New_York")
RETRY_FROM = dt.time(17, 0)        # ET on the check day: past the 16:10 run and its pushes
DUE_BY = dt.time(18, 0)            # ET on the check day: the table should be on the site by now
RETRY_UNTIL = dt.time(9, 0)        # ET on the trade date: the follower reads the table from 9:31


def latest_check(now):
    """The newest check day (a Friday, or the Thursday before a Friday holiday) whose 16:00 ET close has passed at `now`, or None
    before START_CHECK. Calendar only: no bars are needed, so the health check and the retry can call it anywhere."""
    local = now.astimezone(ET)
    d = local.date()
    if local.time() < dt.time(16, 0):
        d -= dt.timedelta(days=1)
    while d.isoformat() >= START_CHECK:
        nxt = (d + dt.timedelta(days=1)).isoformat()
        if d.weekday() == 4 and d.isoformat() not in R.FRIDAY_HOLIDAYS or d.weekday() == 3 and nxt in R.FRIDAY_HOLIDAYS:
            return d.isoformat()
        d -= dt.timedelta(days=1)
    return None


def table_status(now, path=None):
    """Is the newest check's table published? -> dict(check, published, trade_date, missing, retry, level, line).
    `retry` is True from RETRY_FROM on the check day until RETRY_UNTIL on the trade date while the table is missing.
    `level` is red once DUE_BY has passed with the table missing, else green. `line` is the health report's detail."""
    try:
        feed = json.load(open(path or FEED))
    except (OSError, ValueError):
        feed = {}
    check = latest_check(now)
    published = feed.get("check") if isinstance(feed, dict) else None
    out = dict(check=check, published=published, trade_date=None, missing=False, retry=False, level="green")
    if check is None:
        out["line"] = f"waiting for the first check, Friday {START_CHECK}"
        return out
    trade = next_trading_day(check)
    out["trade_date"] = trade
    missing = (published or "") < check
    local = now.astimezone(ET).replace(tzinfo=None)
    day = dt.date.fromisoformat(check)
    start = dt.datetime.combine(day, RETRY_FROM)
    due = dt.datetime.combine(day, DUE_BY)
    stop = dt.datetime.combine(dt.date.fromisoformat(trade), RETRY_UNTIL)
    out.update(missing=missing, retry=missing and start <= local < stop, level="red" if missing and local >= due else "green")
    if not missing:
        out["line"] = f"the {check} table is on the site, for the {trade} open"
    elif local < due:
        out["line"] = f"the {check} table is due by {DUE_BY.strftime('%H:%M')} ET that day"
    else:
        out["line"] = (f"the {check} table is NOT on the site (it holds {published or 'none'}); the {trade} open needs it"
                       + ("; the hourly retry is on" if local < stop else ""))
    return out


def results(data, snapshots, start_check=START_CHECK):
    """The twin's record: the rule, its random shadow and SPY, with momentum_rot's own replay and stats."""
    last = data.dates[-1] if data.dates else None
    spy = R.spy_book(data, start_check)
    lane = R.replay(data, CFG, LANE, snapshots, start_check, "rank")
    rnd = R.replay(data, CFG, LANE, snapshots, start_check, "random", rng=rng)
    ls, rs, ss = R.stats(lane["equity"]), R.stats(rnd["equity"]), R.stats(spy)
    closed = len(lane["trades"])
    months = R.months_between(start_check, last) if last else 0
    return dict(label=CFG["label"], holdings=lane["holdings"], pending=lane["pending"], trades=lane["trades"],
                random_holdings=rnd["holdings"], random_trades=len(rnd["trades"]),
                equity=dict(lane=lane["equity"], random=rnd["equity"], spy=spy), stats=dict(lane=ls, random=rs, spy=ss),
                closed=closed, verdict=R.verdict(ls, ss, rs, closed, months))


def load(path=PATH):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"version": VERSION, "registered": REGISTERED, "start_check": START_CHECK, "snapshots": {}, "tickers": {}, "result": None, "runs": []}


def step(state, data, members, listed, now):
    """One run on bars already fetched: fix the universe of any new check day, replay, and return the table payload (or None).
    `listed` is a callable returning {symbol: ticker}; it is only called when a check day has no stored universe yet."""
    snaps, ticks = state.setdefault("snapshots", {}), state.setdefault("tickers", {})
    for d in R.check_days(data.dates, START_CHECK):
        if d in snaps:
            continue
        try:
            got = listed()
        except Exception as exc:                                  # noqa: BLE001  no list, no universe: this check waits a run
            state["note"] = f"Kalshi list unreadable for the {d} check ({type(exc).__name__}); it is read again on the next run"
            break
        ms = set(members)
        ticks[d] = {s: t for s, t in sorted(got.items()) if s in ms}
        snaps[d] = sorted(ticks[d])                 # a check day's universe is fixed the first time it is seen
        state.pop("note", None)
    state["result"] = results(data, snaps) if snaps else None
    done = [d for d in snaps if d in data.idx]
    if not done:
        return None
    day = max(done)
    return feed_payload(data, day, snaps[day], ticks[day], now)


def main(now=None):
    import market_sources as MS
    now = now or dt.datetime.now(dt.timezone.utc)
    state = load()
    state.update(version=VERSION, registered=REGISTERED, start_check=START_CHECK)
    run = dict(at=now.isoformat(timespec="seconds"))
    if now.date().isoformat() < START_CHECK:
        run["note"] = f"waiting for the first check, Friday {START_CHECK}"
        state["runs"] = (state.get("runs") or [])[-20:] + [run]
        R.save(state, PATH)
        print(run["note"])
        return 0
    if not MS.configured():
        print("no market data keys: nothing to do")
        return 0
    cur = MS.universe()
    start = (dt.date.fromisoformat(START_CHECK) - dt.timedelta(days=1180)).isoformat()
    end = (now - dt.timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    syms = set(cur) | {R.BENCH}
    for s in (state.get("snapshots") or {}).values():
        syms |= set(s)
    bars = R.fetch(sorted(syms), start, end)
    if not bars.get(R.BENCH):
        print("no bars for the benchmark: skipping this run")
        return 1
    data = R.from_bars(bars)
    payload = step(state, data, cur, kalshi_listed, now)
    wrote = bool(payload) and write_feed(payload)
    run.update(last_bar=data.dates[-1], symbols=len(bars), table=(payload or {}).get("check"), wrote_table=wrote)
    state["runs"] = (state.get("runs") or [])[-20:] + [run]
    state["last_bar"] = data.dates[-1]
    R.save(state, PATH)
    print(f"{VERSION}: replayed through {data.dates[-1]}; table {'written for ' + payload['check'] if wrote else 'unchanged'}")
    return 0


def cli(argv=None, now=None):
    """--status: print the table's health line, exit 0 (green) or 1 (red). --retry: run only when table_status says the newest
    check's table is missing inside the retry window (exit 0 and print why otherwise). No argument: the weekday run."""
    argv = sys.argv[1:] if argv is None else argv
    now = now or dt.datetime.now(dt.timezone.utc)
    if "--status" in argv:
        st = table_status(now)
        print(f"{st['level']} · Momentum Friday table · {st['line']}")
        return 1 if st["level"] == "red" else 0
    if "--retry" in argv:
        st = table_status(now)
        if not st["retry"]:
            print(f"no retry: {st['line']}")
            return 0
        print(f"retrying: {st['line']}")
        return main(now)
    return main(now)


if __name__ == "__main__":
    sys.exit(cli())
