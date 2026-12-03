"""Four S&P No 3h Sandbox PAPER lanes (2026-12-03), two price bands x control / filtered. Paper only: no Production pair, no feed, no live order, and
the live rule finance_spx_nc_no (finance_nc.py, No 90-98c) is not touched.

PRE-REGISTERED 2026-12-03, frozen before the first entry:
  Market  KXINXU, the H1600 (16:00 ET close) event only. Side NO.
  Read    once a day in the finance read window (2 to 3.5 hours before the close; minutes_to_close is recorded). One entry per lane per market-day.
  Rung    the rung whose NO ask (the quoted NO ask, else 1 - yes bid) is nearest 0.80 within 0.75-0.85 (80c lanes), nearest 0.60 within 0.55-0.65 (60c
          lanes); ties to the lower strike. Liquidity: a two-sided quote, a spread of 5c or less, 25+ contracts at the NO ask. No qualifying rung = no
          entry that day (the skip and its reason are logged).
  Filter  (filtered lanes only) "last 5 days down": the previous trading day's 16:00 ET S&P close is below the close five trading days before it,
          close[D-1] < close[D-6], from Kalshi's own H1600 settlement values (the settled event's expiration value). Both closes are recorded on every
          row. If either is missing there is no filtered entry, and the skip says why.
  Settle  held to Kalshi's settlement; taker fee 7% * p * (1 - p); counted per market-day. Fresh record from the first read after merge.
  Read at 30 market-days. Promotion test, fixed now: positive after fees AND not negative on up afternoons AND ahead of the live 90-98c rule's return
          over the same days; a filtered lane must also beat its control.
  Afternoon direction (the split in every row's details): down = the index settled below its level at the read, the level being the strike of the rung
          nearest a 50c NO ask at the read.
Public reads only; nothing is placed.
"""
import datetime as dt
import json
import os
import urllib.parse

import daily_track as D
import finance_nc as FN

REGISTERED = "2026-12-03"
SERIES = FN.SERIES
EVENT_CLOCK = FN.EVENT_CLOCK
MAX_SPREAD = 0.05
MIN_SIZE = 25
READ_AT = 30
EPS = 1e-9
LOOKBACK = 6                                   # close[D-1] against close[D-6]: the 6th settled H1600 event back
PATH = os.path.join(D.ROOT, "data", "finance_no_bands_ledger.json")
BANDS = {"80": dict(target=0.80, lo=0.75, hi=0.85), "60": dict(target=0.60, lo=0.55, hi=0.65)}
# lane id -> (band, filtered). The names are by role (no dates): Olu's naming preference for these four.
LANES = {
    "finance_no80_control": ("80", False), "finance_no80_filtered": ("80", True),
    "finance_no60_control": ("60", False), "finance_no60_filtered": ("60", True),
}
NAMES = {
    "finance_no80_control": "S&P No 3h · 80c · control", "finance_no80_filtered": "S&P No 3h · 80c · filtered",
    "finance_no60_control": "S&P No 3h · 60c · control", "finance_no60_filtered": "S&P No 3h · 60c · filtered",
}
CONTROL_OF = {"finance_no80_filtered": "finance_no80_control", "finance_no60_filtered": "finance_no60_control"}
NOTE = ("Pre-registered 2026-12-03, frozen before the first entry. KXINXU, the 16:00 ET close event only, side NO, one entry per lane per market-day, read in the "
        "finance window 2-3.5 hours before the close. The rung whose NO ask is nearest 0.80 (within 0.75-0.85) for the 80c lanes, nearest 0.60 (within 0.55-0.65) "
        "for the 60c lanes, ties to the lower strike; a two-sided quote, a spread of 5c or less, 25+ contracts at the NO ask; no qualifying rung is no entry, and the skip "
        "is logged. The filtered lanes enter only when the last 5 days were down: the previous trading day's close is below the close five trading days before it, from "
        "Kalshi's own settled values, both recorded. Held to settlement, taker fee 7% x p x (1 - p), counted per market-day, fresh record from the first read after merge. "
        "Read at 30 market-days. To be kept: positive after fees, not negative on up afternoons, ahead of the live 90-98c rule's return over the same days, and a filtered "
        "lane must also beat its control. Paper only: not in Production, no feed, no order.")


def empty():
    return dict(version="finance-no-bands-v1", registered=REGISTERED, lanes={k: dict(picks=[], skips=[]) for k in LANES}, reads=[], error=None)


def load(path=PATH):
    if os.path.exists(path):
        with open(path) as f:
            st = json.load(f)
        for k in LANES:
            st.setdefault("lanes", {}).setdefault(k, dict(picks=[], skips=[]))
        st.setdefault("reads", [])
        return st
    return empty()


def strike(m):
    v = m.get("floor_strike")
    return float(v) if v is not None else float(str(m.get("ticker")).rsplit("-T", 1)[-1])


def no_ask(m):
    """The quoted NO ask, else 1 - yes bid; None without a two-sided listing."""
    bid, ask = D.number(m.get("yes_bid_dollars")), D.number(m.get("yes_ask_dollars"))
    if bid is None or ask is None or bid <= 0 or ask >= 1:
        return None
    q = D.number(m.get("no_ask_dollars"))
    return round(q if q is not None and 0 < q < 1 else 1 - bid, 6)


def spread(m):
    return round(D.number(m.get("yes_ask_dollars")) - D.number(m.get("yes_bid_dollars")), 6)


def pick_rung(markets, band, fetch):
    """The qualifying rung nearest the band's target within the band, or (None, reason). Books are read nearest-first until one has the depth."""
    b = BANDS[band]
    cand = []
    for m in markets:
        a = no_ask(m)
        if a is None or not (b["lo"] - EPS <= a <= b["hi"] + EPS) or spread(m) > MAX_SPREAD + EPS:
            continue
        cand.append((abs(a - b["target"]), strike(m), m, a))
    if not cand:
        return None, "no rung with a two-sided NO ask in %.2f-%.2f and a spread of 5c or less" % (b["lo"], b["hi"])
    for _d, _s, m, a in sorted(cand, key=lambda x: (round(x[0], 6), x[1])):
        q = FN.no_quote(fetch("markets/" + urllib.parse.quote(m["ticker"], safe="") + "/orderbook?depth=1"))
        if q and q["size"] >= MIN_SIZE and q["ask"] - q["bid"] <= MAX_SPREAD + EPS:
            return dict(m=m, ask=a, bid=q["bid"], size=q["size"], yes_bid=q["yes_bid"]), None
    return None, "no rung with 25+ contracts at the NO ask"


def level_strike(markets):
    """The strike of the rung nearest a 50c NO ask at the read (the index level the afternoon direction is measured from)."""
    cand = [(abs(no_ask(m) - 0.5), strike(m)) for m in markets if no_ask(m) is not None]
    return min(cand)[1] if cand else None


def closes(fetch, now):
    """[(day, close)] newest first: Kalshi's own settled H1600 values, one per trading day."""
    since = int((now - dt.timedelta(days=24)).timestamp())
    ms = D.pages("markets?limit=1000&status=settled&series_ticker=%s&min_close_ts=%d" % (SERIES, since), "markets", fetch)
    ev = {}
    for m in ms:
        e = str(m.get("event_ticker", ""))
        v = D.number(m.get("expiration_value"))
        if e.endswith(EVENT_CLOCK) and v:
            ev[e] = (D.instant(m["close_time"]).astimezone(D.ET).date().isoformat(), v)
    return sorted(ev.values(), reverse=True)


def filter_state(series):
    """(passes, d1, d6, why): the filter from the settled closes, newest first."""
    if len(series) < LOOKBACK:
        return False, None, None, "fewer than %d settled closes (%d)" % (LOOKBACK, len(series))
    d1, d6 = series[0], series[LOOKBACK - 1]
    return d1[1] < d6[1], d1, d6, None


def run(state, fetch=D.get, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    stamp = now.isoformat()
    state["last_run"] = stamp
    errors = []
    try:
        listed = D.pages("markets?limit=1000&status=open&series_ticker=" + SERIES, "markets", fetch)
        scope = [m for m in listed if FN.in_scope(m, now) is None]
        for event in sorted({m["event_ticker"] for m in scope}):
            if any(r["event"] == event for r in state["reads"]):
                continue                                                  # one read per market-day: the first in the window
            ms = [m for m in scope if m["event_ticker"] == event]
            close = D.instant(ms[0]["close_time"])
            mtc = round((close - now).total_seconds() / 60, 1)
            day = close.astimezone(D.ET).date().isoformat()
            series = closes(fetch, now)
            passes, d1, d6, why = filter_state(series)
            lvl = level_strike(ms)
            state["reads"].append(dict(event=event, day=day, at=stamp, minutes_to_close=mtc, level=lvl, close_d1=d1, close_d6=d6, filter_down=(passes if why is None else None)))
            for lane, (band, filtered) in LANES.items():
                lane_state = state["lanes"][lane]
                rung, reason = pick_rung(ms, band, fetch)
                if rung is None:
                    lane_state["skips"].append(dict(day=day, event=event, at=stamp, why=reason))
                    continue
                if filtered and why is not None:
                    lane_state["skips"].append(dict(day=day, event=event, at=stamp, why="filter: " + why))
                    continue
                if filtered and not passes:
                    lane_state["skips"].append(dict(day=day, event=event, at=stamp, why="filter: the last 5 days were not down (close %s on %s v %s on %s)" % (d1[1], d1[0], d6[1], d6[0])))
                    continue
                m = rung["m"]
                lane_state["picks"].append(dict(
                    id=m["ticker"], event=event, day=day, lane=lane, series=SERIES, side="no", close=m["close_time"], price=rung["ask"], bid=rung["bid"],
                    yes_bid=rung["yes_bid"], size=rung["size"], strike=strike(m), logged=stamp, minutes_to_close=mtc, level=lvl,
                    close_d1=d1 and d1[1], close_d1_day=d1 and d1[0], close_d6=d6 and d6[1], close_d6_day=d6 and d6[0], status="open",
                    title="NO · " + str(m.get("yes_sub_title") or m.get("title"))))
    except Exception as e:                                                   # noqa: BLE001
        errors.append("KXINXU: incomplete scan: " + str(e))
    cache = {}
    for lane_state in state["lanes"].values():
        for row in lane_state["picks"]:
            if row["status"] != "open":
                continue
            try:
                if row["id"] not in cache:
                    cache[row["id"]] = fetch("markets/" + urllib.parse.quote(row["id"], safe="")).get("market", {})
                m = cache[row["id"]]
                if m.get("ticker") != row["id"]:
                    raise ValueError("Settlement ticker mismatch")
                yes = D.payout(m)
                if yes is None:
                    continue
                px = round(1 - yes, 6)
                fee = 0.07 * row["price"] * (1 - row["price"])
                exp = D.number(m.get("expiration_value"))
                lvl = row.get("level")
                row.update(payout=px, profit=round(100 * (px / (row["price"] + fee) - 1), 2),
                           status="won" if px == 1 else "lost" if px == 0 else "no_result", settled=stamp, expiration_value=exp,
                           afternoon=(None if exp is None or lvl is None else "down" if exp < lvl else "up"))
            except Exception as e:                                           # noqa: BLE001
                errors.append("Settlement retained: " + row["id"] + ": " + str(e))
    state["error"] = "; ".join(errors)[:1200] or None
    if not state["error"]:
        state["last_success"] = stamp
    return state


def record(rows):
    """Per market-day, as finance_nc.record: one entry a day, each settled pick one market-day."""
    return FN.record(rows)


def split(rows):
    """The record by afternoon direction: {'down': record, 'up': record, 'unknown': record}."""
    out = {}
    for k in ("down", "up", None):
        part = [r for r in rows if r["status"] != "open" and r.get("afternoon") == k]
        out[k or "unknown"] = record(part)
    return out


def main():
    state = run(load())
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(tmp, PATH)
    print("finance_no_bands", {k: len(v["picks"]) for k, v in state["lanes"].items()}, "error", state["error"])
    return int(bool(state["error"]))


if __name__ == "__main__":
    raise SystemExit(main())
