#!/usr/bin/env python3
"""The four S&P No 3h paper lanes (2026-12-03): rung choice, the 5-day filter from Kalshi's own settled closes, one entry a market-day, skips logged with why,
settlement, and the afternoon split. Offline: every read is a stub."""
import datetime as dt
import sys

import finance_no_bands as B

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


NOW = dt.datetime(2026, 12, 3, 18, 0, tzinfo=dt.timezone.utc)        # 13:00 ET, 3h before the 16:00 close
EVENT = "KXINXU-26DEC03H1600"


def market(strike, yes_bid, spread=0.01, event=EVENT, close="2026-12-03T21:00:00Z"):
    return dict(ticker=f'KXINXU-{event.split("-", 1)[1]}-T{strike}', event_ticker=event, status="active", market_type="binary", strike_type="greater_or_equal",
                title="S&P 500 above", yes_sub_title=f"{strike} or above", open_time="2026-12-03T10:00:00Z", close_time=close, floor_strike=strike,
                yes_bid_dollars=str(yes_bid), yes_ask_dollars=str(round(yes_bid + spread, 4)), no_ask_dollars=str(round(1 - yes_bid, 4)))


def book(yes_bid, size=40):
    return {"orderbook_fp": {"yes_dollars": [[str(yes_bid), str(size)]], "no_dollars": [[str(round(1 - yes_bid - 0.01, 4)), "40"]]}}


def settled(day, value, event_clock="H1600"):
    d = dt.date.fromisoformat(day)
    return dict(ticker=f"KXINXU-{d:%y}{d:%b}{d:%d}".upper().replace("DEC", "DEC") + f"{event_clock}-T1", event_ticker=f"KXINXU-{d:%y}{d:%b}{d:%d}{event_clock}".upper(),
                close_time=f"{day}T21:00:00Z", expiration_value=str(value), status="settled", result="no")


# trading days before Dec 3, newest first; the 6th back is the comparison close
DOWN = [("2026-12-02", 7400.0), ("2026-12-01", 7410.0), ("2026-11-30", 7420.0), ("2026-11-25", 7430.0), ("2026-11-24", 7440.0), ("2026-11-23", 7450.0)]   # D-1 < D-6
UP = [("2026-12-02", 7500.0), ("2026-12-01", 7410.0), ("2026-11-30", 7420.0), ("2026-11-25", 7430.0), ("2026-11-24", 7440.0), ("2026-11-23", 7450.0)]       # D-1 > D-6


def fetcher(markets, closes, books=None, results=None):
    books = books or {}
    results = results or {}

    def fetch(path):
        if path.startswith("markets?") and "status=settled" in path:
            return {"markets": [settled(d, v) for d, v in closes]}
        if path.startswith("markets?"):
            return {"markets": markets}
        if "/orderbook" in path:
            t = path.split("/")[1]
            m = next(x for x in markets if x["ticker"] == t)
            return books.get(t) or book(float(m["yes_bid_dollars"]))
        t = path.split("/")[-1]
        m = dict(next((x for x in markets if x["ticker"] == t), {"ticker": t}))
        if t in results:
            m.update(status="finalized", result=results[t][0], expiration_value=str(results[t][1]))
        return {"market": m}
    return fetch


# strikes ascending: yes bid falls as the strike rises, so the NO ask rises with the strike
MS = [market(7300, 0.12), market(7310, 0.18), market(7320, 0.22), market(7330, 0.25), market(7340, 0.38), market(7350, 0.41), market(7360, 0.5), market(7370, 0.8)]
# NO asks: .88 .82 .78 .75 .62 .59 .50 .20

print("rung choice")
st = B.run(B.empty(), fetcher(MS, DOWN), NOW)
rows = {k: v["picks"] for k, v in st["lanes"].items()}
check("the 80c control takes the NO ask nearest 0.80 (0.82 and 0.78 are 2c away: ties to the lower strike)", [p["strike"] for p in rows["finance_no80_control"]], [7310.0])
check("the 60c control takes the NO ask nearest 0.60 (0.62 is 2c, 0.59 is 1c)", [p["strike"] for p in rows["finance_no60_control"]], [7350.0])
check("the filtered lanes take the same rungs when the last 5 days were down", ([p["strike"] for p in rows["finance_no80_filtered"]], [p["strike"] for p in rows["finance_no60_filtered"]]), ([7310.0], [7350.0]))
check("a row records both closes, the minutes to the close and the level", (rows["finance_no80_filtered"][0]["close_d1"], rows["finance_no80_filtered"][0]["close_d6"], rows["finance_no80_filtered"][0]["minutes_to_close"], rows["finance_no80_filtered"][0]["level"]), (7400.0, 7450.0, 180.0, 7360.0))
check("the level is the strike of the rung nearest a 50c NO ask", B.level_strike(MS), 7360.0)

print("\\nthe filter")
st = B.run(B.empty(), fetcher(MS, UP), NOW)
check("when the last 5 days were up the filtered lanes do not enter and say why", ([len(st["lanes"][k]["picks"]) for k in ("finance_no80_filtered", "finance_no60_filtered")], "not down" in st["lanes"]["finance_no80_filtered"]["skips"][0]["why"]), ([0, 0], True))
check("the control lanes enter regardless of the filter", [len(st["lanes"][k]["picks"]) for k in ("finance_no80_control", "finance_no60_control")], [1, 1])
st = B.run(B.empty(), fetcher(MS, DOWN[:4]), NOW)
check("a missing close is no filtered entry and the skip says why", ([len(st["lanes"][k]["picks"]) for k in ("finance_no80_filtered", "finance_no60_filtered")], "fewer than 6 settled closes" in st["lanes"]["finance_no60_filtered"]["skips"][0]["why"]), ([0, 0], True))
check("the filter is close[D-1] < close[D-6], strictly", B.filter_state([("a", 100.0), ("b", 1), ("c", 1), ("d", 1), ("e", 1), ("f", 100.0)])[0], False)

print("\\nliquidity and the band")
thin = {MS[1]["ticker"]: book(0.18, size=10)}
st = B.run(B.empty(), fetcher(MS, DOWN, books=thin), NOW)
check("a rung under 25 contracts is skipped for the next nearest (0.78)", [p["strike"] for p in st["lanes"]["finance_no80_control"]["picks"]], [7320.0])
wide = [market(7310, 0.18, spread=0.06), market(7370, 0.8)]
st = B.run(B.empty(), fetcher(wide, DOWN), NOW)
check("a spread over 5c is no entry, with the reason logged", ([len(st["lanes"][k]["picks"]) for k in B.LANES], "spread of 5c or less" in st["lanes"]["finance_no80_control"]["skips"][0]["why"]), ([0, 0, 0, 0], True))
out = [market(7300, 0.12), market(7370, 0.8)]                                   # NO asks .88 and .20: nothing in 0.75-0.85 or 0.55-0.65
st = B.run(B.empty(), fetcher(out, DOWN), NOW)
check("no rung inside a band is no entry", [len(st["lanes"][k]["picks"]) for k in B.LANES], [0, 0, 0, 0])

print("\\none entry a lane a market-day")
st = B.run(B.empty(), fetcher(MS, DOWN), NOW)
st = B.run(st, fetcher(MS, DOWN), NOW + dt.timedelta(minutes=30))
check("a second read the same day adds nothing", [len(st["lanes"][k]["picks"]) for k in B.LANES], [1, 1, 1, 1])
check("one read is logged for the day", len(st["reads"]), 1)

print("\\nsettlement and the afternoon split")
t80, t60 = rows["finance_no80_control"][0]["id"], rows["finance_no60_control"][0]["id"]
res = {t80: ("no", 7355.0), t60: ("yes", 7371.0)}                                 # the 80c NO won on a down afternoon (7355 < level 7360); the 60c NO lost on an up one
st = B.run(st, fetcher(MS, DOWN, results=res), NOW + dt.timedelta(hours=5))
w = st["lanes"]["finance_no80_control"]["picks"][0]
l = st["lanes"]["finance_no60_control"]["picks"][0]
check("a NO that won pays 1 and a lost one 0, after the 7% fee", (w["status"], round(w["profit"], 2), l["status"], l["profit"]), ("won", round(100 * (1 / (0.82 + 0.07 * 0.82 * 0.18) - 1), 2), "lost", -100.0))
check("the afternoon is down when the index settled below its level at the read", (w["afternoon"], l["afternoon"]), ("down", "up"))
sp = B.split(st["lanes"]["finance_no80_control"]["picks"] + st["lanes"]["finance_no60_control"]["picks"])
check("the split by afternoon counts each side", (sp["down"]["n"], sp["down"]["won"], sp["up"]["n"], sp["up"]["won"]), (1, 1, 1, 0))
check("the record is per market-day", B.record(st["lanes"]["finance_no80_control"]["picks"])["unit"], "market-day")
check("no run touches the live lane's ledger", B.PATH.endswith("finance_no_bands_ledger.json") and "finance_nc_ledger" not in B.PATH, True)

print(f"\\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
