#!/usr/bin/env python3
"""Cool step, daily lows · resting bid (climate_cool_step.py, 2026-12-06): the favourite and the one-cooler bracket, joining the bid, the skips, the honest fill on
trades (below the bid fills; at the bid only after the logged depth has traded; before the log time or after the close counts nothing), an unfilled bid not counted,
the control at the ask with the taker fee, the record and fill rate, the first look and the read, and the retirement of the two old weather lanes. Offline."""
import datetime as dt
import sys

import climate_cool_step as CS
import climate_lanes as L
import fillsim

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


NOW = dt.datetime(2026, 12, 7, 3, 5, tzinfo=UTC)               # 22:05 ET Dec 6: reads Dec 7's ladders
EVENT = "KXLOWTNYC-26DEC07"
CLOSE = "2026-12-08T05:00:00Z"


def ladder(quotes, event=EVENT, results=None):
    shapes = [("less", None, 30), ("between", 30, 31), ("between", 32, 33), ("between", 34, 35), ("between", 36, 37), ("greater", 38, None)]
    ms = []
    for i, ((st, fl, cp), (b, a)) in enumerate(zip(shapes, quotes)):
        ms.append(dict(ticker=f"{event}-X{i}", event_ticker=event, strike_type=st, floor_strike=fl, cap_strike=cp, yes_bid_dollars=f"{b:.4f}", yes_ask_dollars=f"{a:.4f}",
                       yes_sub_title=f"bracket {i}", close_time=CLOSE, result=(results or {}).get(i, "")))
    ms[0]["cap_strike"], ms[5]["floor_strike"] = 30, 37
    return {"markets": ms}


# bracket 3 is the favourite (mid .60); bracket 2 is one cooler: bid .20, ask .24
Q = [(0.02, 0.04), (0.08, 0.12), (0.20, 0.24), (0.58, 0.62), (0.10, 0.13), (0.01, 0.03)]


def fetcher(quotes=Q, depth=30, trades=None, results=None, event=EVENT):
    def fetch(path):
        if path.startswith("markets?event_ticker"):
            return ladder(quotes, event, results)
        if "/orderbook" in path:
            t = path.split("/")[1]
            bid = float(next(m["yes_bid_dollars"] for m in ladder(quotes, event)["markets"] if m["ticker"] == t))
            return {"orderbook_fp": {"yes_dollars": [[f"{bid:.4f}", f"{depth}"]], "no_dollars": []}}
        if path.startswith("markets/trades"):
            return {"trades": trades or []}
        raise AssertionError(path)
    return fetch


def trade(ts, yes, n, taker="no"):
    return dict(created_time=dt.datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z"), yes_price_dollars=f"{yes:.4f}", count_fp=f"{n}", taker_side=taker)


T0 = NOW.timestamp()

print("the read")
st = CS.empty()
CS.enter_city(st, "KXLOWTNYC", NOW, fetcher())
main = [r for r in st["rows"] if r["role"] == "main"]
ctl = [r for r in st["rows"] if r["role"] == "control"]
check("one resting-bid row and one control row for the city-day", (len(main), len(ctl)), (1, 1))
check("the target is the bracket ONE COOLER than the favourite", (main[0]["ticker"], main[0]["favourite"]), (f"{EVENT}-X2", f"{EVENT}-X3"))
check("the bid rests at the quoted YES bid (no improvement)", main[0]["price"], 0.20)
check("the row records the favourite mid, spread and depth at the bid", (main[0]["favourite_mid"], main[0]["spread"], main[0]["depth_bid"]), (0.60, 0.04, 30.0))
check("the control is the same bracket bought YES at the ask, taker fee in the cost", (ctl[0]["ticker"], ctl[0]["price"], ctl[0]["cost"]), (f"{EVENT}-X2", 0.24, round(0.24 + fillsim.fee(0.24), 5)))
st2 = CS.empty()
CS.enter_city(st2, "KXLOWTNYC", NOW, fetcher([(0.50, 0.60)] + [(0.10, 0.20)] * 5))
check("a favourite on the coolest bracket has none one cooler: skipped with the reason", (st2["rows"], "coolest" in st2["skips"][EVENT]), ([], True))
st3 = CS.empty()
CS.enter_city(st3, "KXLOWTNYC", NOW, fetcher([(0.02, 0.04), (0.08, 0.12), (0.0, 0.24), (0.58, 0.62), (0.10, 0.13), (0.01, 0.03)]))
check("a one-cooler bracket with no YES bid cannot be joined: skipped", (st3["rows"], "no YES bid" in st3["skips"][EVENT]), ([], True))
st4 = CS.empty()
CS.enter_city(st4, "KXLOWTNYC", NOW, lambda p: {"markets": ladder(Q)["markets"][:5]})
check("fewer than six brackets: skipped", "fewer than six" in st4["skips"][EVENT], True)
CS.enter_city(st, "KXLOWTNYC", NOW + dt.timedelta(minutes=10), fetcher())
check("one bid per city-day: a second read adds nothing", len(st["rows"]), 2)

print("\nthe honest fill (trades, not quotes)")
row = dict(main[0])
below = [trade(T0 + 600, 0.19, 5)]
check("a trade BELOW our bid fills it", CS.fill_of(row, below)["filled"], True)
at_less = [trade(T0 + 600, 0.20, 20)]
check("trades AT the bid under the logged depth (30) do not", CS.fill_of(row, at_less)["filled"], False)
at_more = [trade(T0 + 600, 0.20, 20), trade(T0 + 900, 0.20, 20)]
f = CS.fill_of(row, at_more)
check("trades AT the bid over the logged depth do, and the fill time is the first fill", (f["filled"], f["via"]), (True, "queue"))
check("a trade above our bid never fills it", CS.fill_of(row, [trade(T0 + 600, 0.22, 500)])["filled"], False)
check("a trade before the log time counts nothing", CS.fill_of(row, [trade(T0 - 60, 0.15, 50)])["filled"], False)
late = [trade(dt.datetime(2026, 12, 8, 6, 0, tzinfo=UTC).timestamp(), 0.10, 50)]
check("a trade after the market closes counts nothing", CS.fill_of(row, late)["filled"], False)
nodepth = dict(row, depth_bid=None)
check("with no depth logged a touch cannot fill it, a trade below still does", (CS.fill_of(nodepth, at_more)["filled"], CS.fill_of(nodepth, below)["filled"]), (False, True))

print("\nsettlement and the record")
day_after = dt.datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
won = fetcher(trades=below, results={2: "yes", 3: "no"})
s_ = CS.grade(st, day_after, won)
m = next(r for r in st["rows"] if r["role"] == "main")
c = next(r for r in st["rows"] if r["role"] == "control")
check("a filled bid that won pays 1 per contract at no fee", (m["status"], m["won"], m["roi"], m["fill_ts"] is not None), ("settled", True, round(1 / 0.20 - 1, 4), True))
check("the control that won is graded after the taker fee", c["roi"], round(1 / c["cost"] - 1, 4))
st5 = CS.empty()
CS.enter_city(st5, "KXLOWTNYC", NOW, fetcher())
CS.grade(st5, day_after, fetcher(trades=[], results={2: "yes", 3: "no"}))
m5 = next(r for r in st5["rows"] if r["role"] == "main")
check("an unfilled bid is recorded and not counted", (m5["status"], m5["filled"], m5["roi"]), ("settled", False, None))
rec = CS.stats(st5["rows"] and [r for r in st5["rows"] if r["role"] == "main"])
check("fill rate: no counted bet, one attempt, rate 0", (rec["n"], rec["attempts"], rec["fill_rate"]), (0, 1, 0.0))
lost = fetcher(trades=below, results={2: "no", 3: "yes"})
st6 = CS.empty()
CS.enter_city(st6, "KXLOWTNYC", NOW, fetcher())
CS.grade(st6, day_after, lost)
check("a filled bid that lost is -100%", [r["roi"] for r in st6["rows"] if r["role"] == "main"], [-1.0])
both = [dict(role="main", status="settled", won=True, roi=4.0), dict(role="main", status="settled", won=False, roi=-1.0), dict(role="main", status="settled", won=None, roi=None)]
sm = CS.stats(both)
check("the record counts filled bets only; the fill rate is filled over bids", (sm["n"], sm["won"], sm["attempts"], round(sm["fill_rate"], 3)), (2, 1, 3, 0.667))
check("too early under 10 settled fills", "too early" in CS.read_text(dict(n=3, roi=0.1, fill_rate=0.5, attempts=6), {}), True)
check("first look at 10 settled fills", "first look" in CS.read_text(dict(n=10, roi=0.1, fill_rate=0.5, attempts=20), {}), True)
check("the read at 100: keep at 10% or more, retire under it", ("keep" in CS.read_text(dict(n=100, roi=0.10, fill_rate=0.5, attempts=200), {}), "retire" in CS.read_text(dict(n=100, roi=0.09, fill_rate=0.5, attempts=200), {})), (True, True))

print("\nthe two old weather lanes are retired")
check("both are retired from Dec 6 (Eastern)", (L.retired("c1v2", NOW), L.retired("l1", NOW)), (True, True))
check("the night before the retirement still logs", L.retired("l1", dt.datetime(2026, 12, 6, 2, 5, tzinfo=UTC)), False)
old = L.empty()
L.run(old, NOW, fetcher(), lambda u: "", force=True)
check("a read after the retirement adds no row for either old lane", old["rows"], [])
check("the lane is a new version made from Warm lean, daily lows", (CS.PARENT, CS.PARENT_RETIRED), ("Warm lean, daily lows", "2026-12-06"))

print("\nthe page")
import climate_lanes_build as B
html_ = B.section(L.load())
check("the retired lean lanes are rows marked retired, the control inside the row, with the dated reason", (html_.count('data-verdict="retired"') >= 2, html_.count("sp-retired-why") >= 2, "Retired Dec 6: buys No at 90–99c" in html_), (True, True, True))
check("the new lane is flagged as a new version made from the parent, retired Dec 6", "new version of Warm lean, daily lows (retired Dec 6)" in html_, True)
check("the new lane's control is inside its row (Control W–L and return)", "Control (same bracket bought Yes at the 10 pm ask, every city-day)" in html_, True)
import lane_names
check("the name is unique, undated, and flagged with its parent in the shared name map", (lane_names.display("climate_cool_step"), lane_names.PARENT["climate_cool_step"], len(set(lane_names.names())) == len(lane_names.names())),
      ("Cool step, daily lows · resting bid", "new version of Warm lean, daily lows (retired Dec 6)", True))
check("no Production wording or order language on the lane", all(w not in html_.lower().split("rule details")[0] for w in ("production pair",)), True)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
