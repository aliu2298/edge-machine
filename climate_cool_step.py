#!/usr/bin/env python3
"""Cool step, daily lows · resting bid (2026-12-06). Sandbox PAPER only: no order is placed, public Kalshi reads only.

A NEW VERSION made from "Warm lean, daily lows" (climate_lanes l1, retired 2026-12-06), which bought No at 90-99c and cannot reach the 10% bar.

PRE-REGISTERED 2026-12-06, frozen before the first entry:
  Read    10:00 pm ET the day before, on each city's next-day LOW ladder with all six brackets quoted (the same window as climate_lanes.py).
          The favourite is the highest mid. The target is the bracket ONE COOLER than the favourite (none when the favourite is the coolest).
  Bet     rest a paper YES bid at the quoted YES bid: join the bid, no improvement. Hold to settlement. One bet per city-day.
  Fill    honest, on TRADES not quotes: the bid counts as filled only if, after the log time and before the market closes, a trade prints BELOW our
          price, or trades AT our price total more than the depth that was resting at that bid when logged (fillsim honest-v1 with the queue
          ahead set to that depth; a resting fill pays no fee). An unfilled bid is recorded and not counted.
  Control the same bracket bought YES at the 10 pm ask (taker, fillsim fee), every city-day. It sits inside the lane's row.
  Record  per row: fill time, favourite mid, spread, depth at the bid. Fill rate is reported next to the record.
  Read    the bar is 10%+ return on filled bets. First look at 10 settled fills, main read at 100 settled fills. Fresh record from the first night:
          no backfill. In-sample evidence (not counted): 411 settled low city-days Nov 15-Dec 4, the one-cooler bracket won 115-296 (the one-warmer
          bracket 64-263); Yes at the ask -0.2%; Yes at the bid if every bid filled (best case, not achievable) +43.9%. The lane measures what real
          fills give.
Own ledger data/climate_cool_step_ledger.json.
"""
import dataclasses
import datetime as dt
import json
import math
import os
import sys

import daily_track as D
import fillsim
import settle_only
import climate_lanes as CL

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "climate_cool_step_ledger.json")
VERSION = "cool-step-v1"
REGISTERED = "2026-12-06"
KEY = "climate_cool_step"
NAME = "Cool step, daily lows · resting bid"
PARENT = "Warm lean, daily lows"
PARENT_RETIRED = "2026-12-06"
FIRST_LOOK = 10                 # settled fills
READ_AT = 100                   # settled fills
BAR = 0.10
SERIES = CL.LOW_SERIES
UTC = dt.timezone.utc
NOTE = ("A new version made from \"Warm lean, daily lows\" (retired 2026-12-06: it bought No at 90-99c and could not reach the 10% bar). Pre-registered "
        "2026-12-06, frozen before the first entry. 10:00 pm ET the day before, on each city's next-day low ladder with all six brackets quoted: the favourite is "
        "the highest mid and the target is the bracket one cooler. Rest a paper Yes bid at the quoted Yes bid (join the bid, no improvement) and hold to settlement. "
        "Honest fills on trades, not quotes: filled only if, after the log time and before the market closes, a trade prints below our price, or trades at our price "
        "total more than the depth resting at that bid when logged; an unfilled bid is recorded and not counted. A resting fill pays no fee. The control is the same "
        "bracket bought Yes at the 10 pm ask (taker fee), every city-day. Recorded per row: fill time, favourite mid, spread, depth at the bid. Fill rate is reported "
        "beside the record. The bar is 10% or more on filled bets; first look at 10 settled fills, main read at 100. Fresh record from the first night, no backfill. "
        "Past data, not counted: 411 settled low city-days Nov 15 to Dec 4, the one-cooler bracket won 115 of 411 (the one-warmer bracket 64 of 327); Yes at the ask "
        "-0.2%; Yes at the bid if every bid filled, +43.9% (best case, not achievable).")


# ------------------------------------------------------------------ the ledger
def empty():
    return dict(version=VERSION, registered=REGISTERED, since=None, rows=[], skips={}, nights={}, last_run=None, error=None)


def load(path=PATH):
    try:
        with open(path) as f:
            s = json.load(f)
    except FileNotFoundError:
        return empty()
    for k, v in empty().items():
        s.setdefault(k, v)
    return s


def save(state, path=PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def rid(role, event):
    return f"{KEY}|{role}|{event}"


# ------------------------------------------------------------------ the read
def enter_city(state, series, now, fetch):
    """One city's read: a resting-bid row and its control row, or the reason there is none. A transient fetch failure raises (retried in the window)."""
    name, stn = SERIES[series]
    day = CL.target_day(now)
    event = CL.event_ticker(series, day)
    if event in state["skips"] or any(r["event"] == event for r in state["rows"]):
        return 0
    d = fetch(f"markets?event_ticker={event}&limit=20")
    markets = d.get("markets") if isinstance(d, dict) else None
    if not isinstance(markets, list):
        raise ValueError("no markets list")
    if not markets:
        state["skips"][event] = "no ladder listed"
        return 0
    q = CL.quotes_of(markets)
    if q is None:
        state["skips"][event] = "fewer than six brackets quoted"
        return 0
    fav_i = CL.favourite(q)
    i = fav_i - 1
    if i < 0:
        state["skips"][event] = "the favourite is the coolest bracket: none one cooler"
        return 0
    m, bid, ask = q[i]
    if bid <= 0:
        state["skips"][event] = "the one-cooler bracket has no YES bid to join"
        return 0
    try:
        book = fetch(f"markets/{m['ticker']}/orderbook")
    except Exception:                                           # noqa: BLE001  depth is a log; with none the fill rule cannot be met
        book = None
    depth = CL.best_bid_depth(book, bid)
    base = dict(series=series, city=name, station=stn, event=event, day=day.isoformat(), ticker=m["ticker"], bracket=m.get("yes_sub_title") or m["ticker"],
                close=m.get("close_time"), yes_bid=bid, yes_ask=ask, spread=round(ask - bid, 4), depth_bid=depth, favourite=q[fav_i][0]["ticker"],
                favourite_bracket=q[fav_i][0].get("yes_sub_title"), favourite_mid=round((q[fav_i][1] + q[fav_i][2]) / 2, 4),
                logged=now.astimezone(UTC).isoformat(), lag_min=CL.lag_min(now), status="open", version=VERSION)
    state["rows"].append(dict(base, id=rid("main", event), role="main", price=bid, qty=fillsim.stake_qty(bid)))
    if 0 < ask < 1:
        fee = fillsim.fee(ask)
        state["rows"].append(dict(base, id=rid("control", event), role="control", price=ask, fee=fee, cost=round(ask + fee, 5)))
    return 2


def run(state, now=None, fetch=D.get, force=False):
    """The 10 pm ET read for tomorrow's low ladders, then grade whatever has settled."""
    now = now or dt.datetime.now(UTC)
    errors = []
    if (force or CL.in_window(now)) and not settle_only.on():
        night = CL.target_day(now).isoformat()
        info = state["nights"].setdefault(night, dict(first_run=now.astimezone(UTC).isoformat(), lag_min=CL.lag_min(now), rows=0, errors=[]))
        if state["since"] is None:
            state["since"] = night
        for series in SERIES:
            try:
                info["rows"] += enter_city(state, series, now, fetch)
            except Exception as exc:                            # noqa: BLE001
                errors.append(f"{series}: {str(exc)[:70]}")
        info["errors"] = errors[:20]
    errors += grade(state, now, fetch)
    state["rows"].sort(key=lambda r: (r["day"], r["role"], r["series"]))
    state["last_run"] = now.astimezone(UTC).isoformat()
    state["error"] = "; ".join(errors)[:600] or None
    return state


# ------------------------------------------------------------------ the fill, then the result
def fill_of(row, trades):
    """The honest fill of a resting YES bid from the market's trades after the log time and before the close.
    -> dict(filled, fill_ts, via, qty): a trade BELOW the bid fills it; trades AT the bid fill it only after more than the logged depth has traded there."""
    prints = fillsim.prints_from_trades(trades)
    depth = row.get("depth_bid")
    rules = dataclasses.replace(fillsim.HONEST, queue_ahead=float(depth) if depth is not None else math.inf)
    placed = fillsim._ts(row["logged"])
    cancel = fillsim._ts(row["close"]) if row.get("close") else None
    res = fillsim.resting_buy(prints, placed, row["yes_bid"], "yes", float(row.get("qty") or 1.0), rules, cancel_ts=cancel,
                              quote=(row["yes_bid"], row["yes_ask"]), check_cross=True)
    filled = res["qty"] > 1e-9
    return dict(filled=filled, fill_ts=(dt.datetime.fromtimestamp(res["first_ts"], UTC).isoformat() if filled else None), via=res["via"],
                fill_qty=res["qty"], through_n=res["through_n"], queue_n=res["queue_n"])


def fetch_trades(fetch, ticker, since_ts, until_ts):
    path = f"markets/trades?ticker={ticker}&limit=1000&min_ts={int(since_ts)}&max_ts={int(until_ts) + 1}"
    return D.pages(path, "trades", fetch)


def grade(state, now, fetch):
    """Settle every open row whose event has a result for its bracket; a bid's fill is read from the trades once the market has closed."""
    errors, events = [], {}
    for r in state["rows"]:
        if r["status"] == "open" and r["day"] < now.astimezone(UTC).date().isoformat():
            events.setdefault(r["event"], []).append(r)
    for event, rows in sorted(events.items()):
        try:
            ms = fetch(f"markets?event_ticker={event}&limit=20")["markets"]
        except Exception as exc:                                # noqa: BLE001
            errors.append(f"grade {event}: {str(exc)[:60]}")
            continue
        res = {m["ticker"]: CL.venue_result(m) for m in ms}
        for r in rows:
            result = res.get(r["ticker"])
            if result not in ("yes", "no"):
                continue
            won = result == "yes"
            if r["role"] == "control":
                r.update(status="settled", won=won, roi=round((1.0 / r["cost"] - 1.0) if won else -1.0, 4), settled_logged=now.astimezone(UTC).isoformat())
                continue
            try:
                close_ts = fillsim._ts(r["close"]) if r.get("close") else now.timestamp()
                tr = fetch_trades(fetch, r["ticker"], fillsim._ts(r["logged"]), close_ts)
            except Exception as exc:                            # noqa: BLE001  retry next run: the fill cannot be read without the trades
                errors.append(f"trades {r['ticker']}: {str(exc)[:60]}")
                continue
            f = fill_of(r, tr)
            r.update(f, status="settled", won=won, settled_logged=now.astimezone(UTC).isoformat(),
                     roi=(round((1.0 / r["price"] - 1.0) if won else -1.0, 4) if f["filled"] else None))   # a resting fill pays no fee
    return errors


# ------------------------------------------------------------------ the record
def stats(rows):
    """Settled rows -> n (those counted), wins, mean return, t (a city-day is one outcome), plus attempts and the fill rate for the bids."""
    done = [r for r in rows if r["status"] == "settled"]
    counted = [r for r in done if r.get("roi") is not None]
    n = len(counted)
    out = dict(n=n, won=sum(1 for r in counted if r["won"]), roi=None, t=None, attempts=len(done), open=len(rows) - len(done),
               fill_rate=(n / len(done)) if done else None)
    if not n:
        return out
    xs = [r["roi"] for r in counted]
    mean = sum(xs) / n
    out["roi"] = mean
    if n >= 3:
        var = sum((x - mean) ** 2 for x in xs) / (n - 1)
        out["t"] = mean / math.sqrt(var / n) if var > 0 else None
    return out


def lane_record(state):
    rows = state["rows"]
    main, ctl = stats([r for r in rows if r["role"] == "main"]), stats([r for r in rows if r["role"] == "control"])
    return dict(lane=KEY, label=NAME, main=main, control=ctl, read_at=READ_AT, first_look=FIRST_LOOK, read=read_text(main, ctl),
                days=len({r["day"] for r in rows}))


def read_text(main, ctl):
    n = main["n"]
    fr = f"; fill rate {main['fill_rate'] * 100:.0f}% of {main['attempts']} bids" if main["fill_rate"] is not None else ""
    if n >= READ_AT:
        ok = main["roi"] is not None and main["roi"] >= BAR
        return ("read now: keep (10% or more on filled bets)" if ok else "read now: retire (under the 10% bar)") + fr
    if n >= FIRST_LOOK:
        return f"first look: {n} settled fills, read once at {READ_AT}" + fr
    return f"too early ({n} of {FIRST_LOOK} settled fills for the first look, read at {READ_AT})" + fr


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    state = load()
    before = json.dumps({k: v for k, v in state.items() if k not in ("last_run", "error")}, sort_keys=True)
    old = state.get("last_run")
    state = run(state, force="--force" in argv)
    if before == json.dumps({k: v for k, v in state.items() if k not in ("last_run", "error")}, sort_keys=True):
        state["last_run"] = old
    save(state)
    r = lane_record(state)
    print(f"{KEY}: {r['main']['n']} settled fills of {r['main']['attempts']} bids, control {r['control']['n']}; {r['read']}; error: {state['error']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
