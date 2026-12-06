#!/usr/bin/env python3
"""S&P 500 opening sweep · 20c bid, cancel at 60 s (2026-12-06). Sandbox PAPER only: no order, no change to the live sweep, the bot or the server.

A NEW VERSION of "S&P 500 opening sweep, 10c sell 3x" (sw15c2, live in Production from Nov 18).
PRE-REGISTERED 2026-12-06, before it logged anything:
  Rule     at each KXINX15M window open, a resting 20c bid on both sides; cancelled 60 seconds after the open; a fill is sold at 3x (60c),
           otherwise held to settlement. One window is one bet; a clock hour is one outcome for the score.
  Fills    honest, on trades: a fill counts only when a trade prints BELOW 20c inside the first 60 seconds (a touch at exactly 20c is not a fill);
           a sale counts only when a later trade prints at 60c or above (60 seconds or more after the fill, fillsim honest-v1's latency). The sale rests,
           so it pays no fee; the entry rests, so it pays no fee; settlement pays none: returns are after fees on both legs.
  Record   fresh from the first window on Mon Dec 7 (FROM). Nothing earlier counts. Read at 30 fills.
  Control  the parent's paper record (its 10c, 5-second cell, sw15c2) on the SAME windows, shown inside this lane's row.
  Lookback (minute bars, not counted): first-minute dips now stop at 16-30c instead of 10c. Trade-through, first minute only, sell 3x: Nov 18-Dec 4, 20c bid
           22 fills 13-9 +77% before fees (the 10c bid: 1 fill); Nov 11-17, 19 fills 10-9 +58%. Resting 3 minutes: 65 fills 27-38 +25%. Counting touches
           would lift the fills from 22 to 34, hence the trade-through rule.
Own ledger data/sw15c60_ledger.json, read hourly in swing15.yml.
"""
import dataclasses
import datetime as dt
import json
import os
import sys

import fdr_check as FD
import fillsim as F
import fillsim_tape as TP
import swing15 as W
import sw15c2 as C2

VERSION = "sw15-c60"
REGISTERED = "2026-12-06"
MARKET = C2.MARKET
FROM = "2026-12-07T00:00:00+00:00"            # the first window on Monday Dec 7
PATH = os.path.join(W.ROOT, "data", "sw15c60_ledger.json")
KEY = "sw15c60"
NAME = "S&P 500 opening sweep · 20c bid, cancel at 60 s"
PARENT = "S&P 500 opening sweep, 10c sell 3x"
LEVEL, MULT, CANCEL_S, SELL_UNTIL_S = 0.20, 3.0, 60, 840
READ_AT = 30                                  # fills
MAX_PER_RUN = 60
# A sale counts at 60c or above: a touch of the target fills the resting sell (queue ahead 0), while the BUY keeps honest-v1 (a touch of 20c never fills).
SELL_RULES = dataclasses.replace(F.HONEST, name="honest-v1+touch-sale", queue_ahead=0.0)


def empty():
    return dict(version=VERSION, registered=REGISTERED, since=FROM, windows={}, updated=None, errors=[])


def load(path=PATH):
    try:
        with open(path) as f:
            return dict(empty(), **json.load(f))
    except (OSError, ValueError):
        return empty()


def save(state, path=PATH):
    W._write(path, state)


def play(w, prints):
    """One window: None for no fill, else dict(side, fill_s, roi, sold (share of the contracts sold at 60c), qty)."""
    o = W._ts(w["open"])
    best = None
    for side in ("yes", "no"):
        e = F.resting_buy(prints, o, LEVEL, side, F.stake_qty(LEVEL), F.HONEST, cancel_ts=o + CANCEL_S, check_cross=True)
        if e["qty"] > 1e-9:
            ft = e["first_ts"]
            if best is None or ft < best[0]:
                best = (ft, side, e["qty"])
    if not best:
        return None
    ft, side, q = best
    target = min(0.99, round(LEVEL * MULT, 4))
    s = F.resting_sell(prints, ft, target, side, q, SELL_RULES, until_ts=o + SELL_UNTIL_S)
    sold = min(q, s["qty"]) if s.get("qty") else 0.0
    payout = 1.0 if w["result"] == side else 0.0
    roi = (sold * target + (q - sold) * payout) / (q * LEVEL) - 1.0
    return dict(side=side, fill_s=round(ft - o, 1), roi=round(roi, 4), sold=round(sold / q, 3), qty=q)


def process(state, win, tape=TP.settled_tape):
    prints = tape(win["ticker"])
    state["windows"][win["ticker"]] = dict(open=win["open"], day=win["day"], hour=win["open"][:13], result=win["result"], prints=len(prints), fill=play(win, prints))


def run(state, windows, now=None, tape=TP.settled_tape):
    now = now or dt.datetime.now(dt.timezone.utc)
    start = W._ts(FROM)
    todo = sorted((w for w in windows if w.get("series") == MARKET and w.get("result") in ("yes", "no") and W._ts(w["open"]) >= start
                   and w["ticker"] not in state["windows"]), key=lambda w: w["open"])
    done, errs = 0, []
    for w in todo[:MAX_PER_RUN]:
        try:
            process(state, w, tape)
            done += 1
        except Exception as exc:                                # noqa: BLE001  one window never stops the rest; it is read next hour
            errs.append(f'{w["ticker"]}: {str(exc)[:60]}')
    state["updated"] = now.isoformat(timespec="seconds")
    state["errors"] = errs[:10]
    return done


# ---------------------------------------------------------------- the record
def fills(state):
    """[(roi, hour, row)] for the windows where a bid filled, oldest first."""
    return [(v["fill"]["roi"], v["hour"], dict(v, ticker=tk, **v["fill"])) for tk, v in sorted(state["windows"].items(), key=lambda kv: kv[1]["open"]) if v.get("fill")]


def stat(rows):
    s = FD.lane_stats([(r[0], r[1]) for r in rows])
    n = len(rows)
    s["won"] = sum(1 for r in rows if r[0] > 0)
    s["sold"] = sum(1 for r in rows if r[2]["sold"] >= 1 - 1e-6)
    s["fill_s"] = sorted(r[2]["fill_s"] for r in rows)[n // 2] if n else None
    return s


def parent_rows(state, c2=None):
    """The parent's paper rows (sw15c2, its 10c 5-second cell) on the SAME windows as this lane has read."""
    c2 = c2 if c2 is not None else C2.load()
    mine = set(state["windows"])
    key = C2.cell_key("10", C2.HEADLINE)
    out = []
    for tk, v in sorted(c2["windows"].items(), key=lambda kv: kv[1]["open"]):
        if tk in mine and v["cells"].get(key):
            x = v["cells"][key]
            out.append((x["roi"], v["hour"], dict(v, ticker=tk, **x)))
    return out


def parent_stat(rows):
    s = FD.lane_stats([(r[0], r[1]) for r in rows])
    s["won"] = sum(1 for r in rows if r[0] > 0)
    return s


def record(state, c2=None):
    rows = fills(state)
    head = stat(rows)
    ctl = parent_stat(parent_rows(state, c2))
    windows = len(state["windows"])
    return dict(headline=head, control=ctl, windows=windows, fill_rate=(len(rows) / windows) if windows else None,
                read=read_text(len(rows), windows))


def read_text(n, windows):
    fr = f"; {n} fills on {windows} windows read" if windows else ""
    if n >= READ_AT:
        return f"read now: {n} fills" + fr
    return f"too early ({n} of {READ_AT} fills; read once at {READ_AT})" + fr


def main():
    now = dt.datetime.now(dt.timezone.utc)
    start = dt.datetime.fromisoformat(FROM).astimezone(W.ET).date()
    days = {(start + dt.timedelta(days=i)).isoformat() for i in range(max(0, (now.astimezone(W.ET).date() - start).days) + 2)}
    state = load()
    n = run(state, C2._windows(days), now)
    save(state)
    r = record(state)
    print(VERSION, "new", n, "fills", r["headline"]["n"], state.get("errors"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
