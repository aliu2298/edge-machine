#!/usr/bin/env python3
"""Momentum rotation (momrot-v1): a forward PAPER tracker on the current S&P 500. It places no order and holds no key
beyond the read-only market-data key the Trading lane already uses on the VPS.

PRE-REGISTERED 2026-11-28 (docs/prereg_momentum_rotation_2026-11-28.md), before the first check. Frozen: a change is a
new version with a fresh record. Research: the 2026-11-25 note (momentum_rotation_2026-11), whose backtest reference is
shown beside the record and is NOT part of it.

Rule, both variants:
  Universe  the current S&P 500 members (data/sp500.json at the time of each check, stored with the record), plain shares,
            Alpaca daily bars, adjusted for splits and dividends. SPY is the benchmark and is never bought.
  Eligible  return > 0 over 756, 252, 126, 63, 21 AND 5 trading days, from closes up to the check day. A name without
            756 closes of history is not eligible.
  Check     every Friday close (the Thursday close when the Friday is a market holiday). First check: START_CHECK.
            For each holding, EXIT if its N-day return is <= 0 (or has no price). Then fill the empty slots with the
            eligible names that have the highest RANK_DAYS return and are not already held (cash if too few).
  Fills     at the NEXT trading day's open (the Monday), 10 bp a side, equal-weight slots: one slot is the portfolio's
            value at that open divided by the slot count.
Variants  momentum_rot_30: exit window N = 21 trading days, 3 holdings. momentum_rot_90: N = 63, 5 holdings.
          Fills rank by the 63-day return in both (as in the research; for the 90-day variant that is its own N).
Benchmarks  SPY bought at the first fill open (10 bp) and held; a seeded RANDOM shadow with the same slot count, the same
            exit rule and the same eligible set, filling random eligible names (random.Random seeded by variant and
            check date, so a replay gives the same book).
Review    at 10 closed trades or 12 months from START_CHECK, whichever comes first. It passes only if it beats BOTH SPY and
          its random shadow on Sharpe; otherwise it stays paper or retires. Live only with Olu's OK.

The record is a deterministic REPLAY: every run refetches the adjusted bars and replays the whole record from
START_CHECK, so a later dividend adjustment cannot drift an old entry. Only the universe snapshots (and the seed rule)
are stored in the ledger to make the replay reproducible. Run by market_daily.sh after the US close; a late bar only
means the record catches up on the next run.
"""
import datetime as dt
import json
import math
import os
import random
import sys
import time
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "momentum_rot_ledger.json")
VERSION = "momrot-v1"
REGISTERED = "2026-11-28"
START_CHECK = "2026-12-04"          # the first Friday after the merge; fills the Monday open, 2026-12-07
WINDOWS = (756, 252, 126, 63, 21, 5)
RANK_DAYS = 63
BPS = 10.0
REVIEW_TRADES = 10
REVIEW_MONTHS = 12
MIN_SHARPE_DAYS = 20
NODATA_DAYS = 5                     # a holding with no close for this many trading days is sold at its last close
VARIANTS = {
    "momentum_rot_30": dict(exit_days=21, slots=3, label="30-day exit, 3 holdings"),
    "momentum_rot_90": dict(exit_days=63, slots=5, label="90-day exit, 5 holdings"),
}
# The research note's backtest, 10 bp a side, point-in-time S&P 500 membership 2016 to 2026-11-24. NOT part of the record.
BACKTEST = {
    "momentum_rot_30": dict(cagr=0.067, maxdd=-0.51, sharpe=0.37, holdings=3),
    "momentum_rot_90": dict(cagr=0.225, maxdd=-0.44, sharpe=0.82, holdings=5),
}
# NYSE full-day closures that fall on a Friday (the check moves to the Thursday).
FRIDAY_HOLIDAYS = {"2026-12-25", "2027-01-01", "2027-03-26", "2027-06-18", "2027-12-24"}
BENCH = "SPY"


# ---------------------------------------------------------------- data
class Data:
    """Aligned daily bars: dates (ISO, oldest first), close[sym] and open[sym] lists with None where a name has no bar."""

    def __init__(self, dates, close, open_):
        self.dates = list(dates)
        self.idx = {d: i for i, d in enumerate(self.dates)}
        self.C = close
        self.O = open_

    def ret(self, sym, i, n):
        c = self.C.get(sym)
        if c is None or i - n < 0:
            return None
        a, b = c[i - n], c[i]
        if a is None or b is None or a <= 0:
            return None
        return b / a - 1.0


def from_bars(bars):
    """Data from {symbol: [bar, ...]} (Alpaca daily bars: t, o, c)."""
    dates = sorted({b["t"][:10] for rows in bars.values() for b in rows})
    pos = {d: i for i, d in enumerate(dates)}
    close, open_ = {}, {}
    for sym, rows in bars.items():
        c, o = [None] * len(dates), [None] * len(dates)
        for b in rows:
            i = pos[b["t"][:10]]
            c[i] = float(b["c"]) if b.get("c") else None
            o[i] = float(b["o"]) if b.get("o") else None
        close[sym], open_[sym] = c, o
    return Data(dates, close, open_)


def fetch(symbols, start, end, feed="sip"):
    """Daily bars, adjusted for splits and dividends, from Alpaca (market_sources' keys and request helper)."""
    import market_sources as MS
    if not MS.configured():
        return {}
    out = {}
    syms = sorted(set(symbols))
    back = {s.replace("-", "."): s for s in syms}           # Alpaca writes share classes with a dot (BRK.B); the list with a dash
    wire = sorted(back)
    for k in range(0, len(wire), 100):
        page = None
        while True:
            q = {"symbols": ",".join(wire[k:k + 100]), "timeframe": "1Day", "start": start, "end": end,
                 "limit": 10000, "feed": feed, "adjustment": "all"}
            if page:
                q["page_token"] = page
            d = MS._get(f"{MS.DATA_HOST}/v2/stocks/bars?{urllib.parse.urlencode(q)}")
            for sym, rows in (d.get("bars") or {}).items():
                out.setdefault(back.get(sym, sym), []).extend(rows)
            page = d.get("next_page_token")
            if not page:
                break
        time.sleep(0.2)
    for sym in out:
        out[sym].sort(key=lambda b: b["t"])
    return out


# ---------------------------------------------------------------- rule
def check_days(dates, start_check):
    """The check days in `dates` from start_check: each Friday, or the Thursday before a Friday market holiday."""
    out = []
    for d in dates:
        if d < start_check:
            continue
        day = dt.date.fromisoformat(d)
        if day.weekday() == 4 or (day.weekday() == 3 and (day + dt.timedelta(days=1)).isoformat() in FRIDAY_HOLIDAYS):
            out.append(d)
    return out


def eligible(data, sym, i):
    """Return > 0 over every window, from closes through day i; False when any window lacks data."""
    for n in WINDOWS:
        r = data.ret(sym, i, n)
        if r is None or not r > 0:
            return False
    return True


def ret_ok(data, sym, i, n):
    r = data.ret(sym, i, n)
    return r is not None and r > 0


def candidates(data, i, members, held):
    """Eligible members not held, best RANK_DAYS return first (ties by symbol)."""
    out = []
    for sym in members:
        if sym == BENCH or sym in held or sym not in data.C:
            continue
        if eligible(data, sym, i):
            out.append((-data.ret(sym, i, RANK_DAYS), sym))
    out.sort()
    return [s for _, s in out]


def rng_for(variant, day):
    return random.Random(f"{VERSION}|{variant}|{day}")


def _orders(data, i, cfg, variant, day, hold, snapshots, mode, rng=None):
    """The check-day orders for the next open: (sells, buys), from closes through day i only. `rng` (day -> random.Random) is
    for a sibling rule with its own seed (momentum_k5.py); left out, the seed is this version's, as registered."""
    sells = [s for s in hold if not (data.ret(s, i, cfg["exit_days"]) or 0) > 0]
    kept = len(hold) - len(sells)
    cand = candidates(data, i, snapshots.get(day) or [], set(hold))
    slots = cfg["slots"] - kept
    if slots <= 0:
        return sells, []
    if mode == "random":
        cand = sorted(cand)
        return sells, (rng(day) if rng else rng_for(variant, day)).sample(cand, min(slots, len(cand)))
    return sells, cand[:slots]


def replay(data, cfg, variant, snapshots, start_check=START_CHECK, mode="rank", bps=BPS, rng=None):
    """Replay one book. mode "rank" is the rule; "random" fills random eligible names. Returns a dict:
    equity [(date, value)], holdings, trades (closed), pending (orders for the next open, or None)."""
    checks = set(check_days(data.dates, start_check))
    if not checks:
        return dict(equity=[], holdings=[], trades=[], pending=None, started=None)
    first = data.idx[min(checks)]
    cash, hold, pending, trades, equity = 1.0, {}, None, [], []   # hold: sym -> [shares, entry day, entry px, dollars in]
    last_close, miss = {}, {}
    cost = bps / 1e4

    def close_out(sym, day, px, why=None):
        nonlocal cash
        sh, ed, ep, amt = hold.pop(sym)
        proceeds = sh * px * (1 - cost)
        cash += proceeds
        t = dict(sym=sym, entry=ed, exit=day, entry_px=round(ep, 4), exit_px=round(px, 4), ret=proceeds / amt - 1.0)
        if why:
            t["why"] = why
        trades.append(t)

    for i in range(first, len(data.dates)):
        day = data.dates[i]
        # 1) orders from the previous check day, at today's open
        if pending is not None:
            sells, wants = pending
            pending = None
            for sym in sells:
                if sym in hold:
                    close_out(sym, day, data.O[sym][i] or last_close[sym])
            val = cash + sum(sh * (data.O[s][i] or last_close.get(s, ep)) for s, (sh, ed, ep, amt) in hold.items())
            slot = val / cfg["slots"]
            for sym in wants[:cfg["slots"] - len(hold)]:
                px = data.O[sym][i]
                amt = min(slot, cash)
                if not px or amt <= 1e-9:
                    continue
                hold[sym] = [amt * (1 - cost) / px, day, px, amt]
                cash -= amt
                last_close.setdefault(sym, px)
        # 2) names with no bar for a week are sold at their last close
        for sym in list(hold):
            c = data.C[sym][i] if sym in data.C else None
            if c is None:
                miss[sym] = miss.get(sym, 0) + 1
                if miss[sym] >= NODATA_DAYS:
                    close_out(sym, day, last_close.get(sym, hold[sym][2]), "no data")
            else:
                miss[sym] = 0
                last_close[sym] = c
        # 3) mark to market at the close
        equity.append((day, cash + sum(sh * last_close.get(s, ep) for s, (sh, ed, ep, amt) in hold.items())))
        # 4) a check day: the orders for the next open (kept as pending when this is the newest bar)
        if day in checks:
            sells, buys = _orders(data, i, cfg, variant, day, hold, snapshots, mode, rng)
            pending = (sells, buys) if (sells or buys) else None
    held = []
    for s, (sh, ed, ep, amt) in hold.items():
        px = last_close.get(s, ep)
        held.append(dict(sym=s, entry=ed, entry_px=round(ep, 4), last=round(px, 4), ret=px / ep - 1.0))
    pend = dict(sells=list(pending[0]), buys=list(pending[1])) if pending else None
    return dict(equity=equity, holdings=held, trades=trades, pending=pend, started=min(checks))


def spy_book(data, start_check=START_CHECK, bps=BPS):
    """SPY bought at the first fill open (one side of cost) and held."""
    checks = check_days(data.dates, start_check)
    if not checks or BENCH not in data.C:
        return []
    first = data.idx[checks[0]]
    cost = bps / 1e4
    out, sh = [], None
    for i in range(first, len(data.dates)):
        day = data.dates[i]
        if sh is None and i > first and data.O[BENCH][i]:
            sh = (1 - cost) / data.O[BENCH][i]
        c = data.C[BENCH][i]
        out.append((day, 1.0 if sh is None else sh * (c if c else data.C[BENCH][i - 1])))
    return out


def stats(equity):
    """Return, max drawdown, Sharpe (daily, annualised) and n days from [(date, value)]."""
    if len(equity) < 2:
        return dict(ret=None, maxdd=None, sharpe=None, days=len(equity))
    vals = [v for _, v in equity]
    peak, dd = vals[0], 0.0
    for v in vals:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1.0)
    r = [vals[k] / vals[k - 1] - 1.0 for k in range(1, len(vals))]
    sh = None
    if len(r) >= MIN_SHARPE_DAYS:
        m = sum(r) / len(r)
        sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1))
        sh = (m / sd) * math.sqrt(252) if sd > 0 else None
    return dict(ret=vals[-1] / vals[0] - 1.0, maxdd=dd, sharpe=sh, days=len(r))


def verdict(lane, spy, rnd, closed, months):
    """Review read: collecting until 10 closed trades or 12 months; then pass only if Sharpe beats both."""
    due = closed >= REVIEW_TRADES or months >= REVIEW_MONTHS
    if not due:
        return dict(due=False, text=f"collecting {closed}/{REVIEW_TRADES} closed trades", tone="n")
    a, b, c = lane.get("sharpe"), spy.get("sharpe"), rnd.get("sharpe")
    if a is None or b is None or c is None:
        return dict(due=True, text="review due, Sharpe not yet readable", tone="w")
    ok = a > b and a > c
    return dict(due=True, text="beats SPY and its random shadow on Sharpe" if ok else "does not beat both on Sharpe",
                tone="y" if ok else "x")


# ---------------------------------------------------------------- ledger
def load(path=PATH):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"version": VERSION, "registered": REGISTERED, "start_check": START_CHECK, "snapshots": {}, "results": {}, "runs": []}


def save(state, path=PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def months_between(a, b):
    da, db = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
    return (db.year - da.year) * 12 + (db.month - da.month) - (1 if db.day < da.day else 0)


def results(data, snapshots, start_check=START_CHECK):
    """The full record from bars and universe snapshots: per variant lane / random / spy books and stats."""
    last = data.dates[-1] if data.dates else None
    spy = spy_book(data, start_check)
    sstats = stats(spy)
    out = {}
    for v, cfg in VARIANTS.items():
        lane = replay(data, cfg, v, snapshots, start_check, "rank")
        rnd = replay(data, cfg, v, snapshots, start_check, "random")
        ls, rs = stats(lane["equity"]), stats(rnd["equity"])
        closed = len(lane["trades"])
        months = months_between(start_check, last) if last else 0
        out[v] = dict(label=cfg["label"], holdings=lane["holdings"], pending=lane["pending"], trades=lane["trades"],
                      random_holdings=rnd["holdings"], random_trades=len(rnd["trades"]),
                      equity=dict(lane=lane["equity"], random=rnd["equity"], spy=spy),
                      stats=dict(lane=ls, random=rs, spy=sstats), closed=closed,
                      verdict=verdict(ls, sstats, rs, closed, months))
    return out


def main(now=None):
    import market_sources as MS
    now = now or dt.datetime.now(dt.timezone.utc)
    state = load()
    state.update(version=VERSION, registered=REGISTERED, start_check=START_CHECK)
    today = now.date().isoformat()
    run = dict(at=now.isoformat(timespec="seconds"))
    if today < START_CHECK:
        run["note"] = f"waiting for the first check, Friday {START_CHECK}"
        state["runs"] = (state.get("runs") or [])[-20:] + [run]
        save(state)
        print(run["note"])
        return 0
    if not MS.configured():
        print("no market data keys: nothing to do")
        return 0
    cur = MS.universe()
    snaps = state.setdefault("snapshots", {})
    start = (dt.date.fromisoformat(START_CHECK) - dt.timedelta(days=1180)).isoformat()
    end = (now - dt.timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    syms = set(cur) | {BENCH}
    for s in snaps.values():
        syms |= set(s)
    bars = fetch(sorted(syms), start, end)
    if not bars.get(BENCH):
        print("no bars for the benchmark: skipping this run")
        return 1
    data = from_bars(bars)
    for d in check_days(data.dates, START_CHECK):
        snaps.setdefault(d, sorted(cur))            # a check day's universe is fixed the first time it is seen
    # a check day not in the data yet (today is a check day, the bar is late) gets no snapshot until its bar exists
    state["results"] = results(data, snaps)
    run.update(last_bar=data.dates[-1], symbols=len(bars))
    state["runs"] = (state.get("runs") or [])[-20:] + [run]
    state["last_bar"] = data.dates[-1]
    save(state)
    print(f"{VERSION}: replayed through {data.dates[-1]}, {len(bars)} symbols")
    return 0


if __name__ == "__main__":
    sys.exit(main())
