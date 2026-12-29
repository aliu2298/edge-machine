#!/usr/bin/env python3
"""Offline checks for soccer_btts_lanes (2026-12-28): the three frozen setups, the trades and fees (BTTS YES sold +20c only when a trade prints
1c above, held, BTTS NO at 1 - the bid), the quote five minutes before kickoff, the favourite, the skips, the fresh record (no match before
REGISTERED), the control, the Soccer page rows, and that these lanes cannot reach any order feed or Production."""
import datetime as dt
import glob
import json
import os
import re
import sys

import soccer_btts_build as BB
import soccer_btts_lanes as B

FAILS = []
UTC = dt.timezone.utc
ROOT = os.path.dirname(os.path.abspath(__file__))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def iso(t):
    return dt.datetime.fromtimestamp(t, UTC).isoformat().replace("+00:00", "Z")


print("the three setups (frozen)")
g = lambda gf, ga, v, first=False, ts=0: dict(ts=ts, gf=gf, ga=ga, v=v, first=first)      # noqa: E731
mk = lambda **k: dict(dict(n=10, co10=0.5, ff10=0.3, sv=0.8, run_cs=0), **k)                    # noqa: E731
rec = lambda fav, h, a: dict(fav=fav, profs=dict(home=h, away=a))                         # noqa: E731
check("Serie A: the favourite's clean-sheet run of 2 qualifies, 1 does not, the weaker team's run is irrelevant",
      (B.setup_cs(rec("home", mk(run_cs=2), mk(run_cs=0))), B.setup_cs(rec("home", mk(run_cs=1), mk(run_cs=5))),
       B.setup_cs(rec("away", mk(run_cs=0), mk(run_cs=3)))), (True, False, True))
check("EPL: the weaker team strikes first in 50%+ AND the favourite conceded in 80%+ (both at the edge)",
      (B.setup_leaky(rec("home", mk(co10=0.8), mk(ff10=0.5))), B.setup_leaky(rec("home", mk(co10=0.7), mk(ff10=0.5))),
       B.setup_leaky(rec("home", mk(co10=0.8), mk(ff10=0.4))), B.setup_leaky(rec("away", mk(ff10=0.6), mk(co10=0.9)))),
      (True, False, False, True))
check("La Liga: the home team scored in 60% or fewer of its last 5 home matches AND the away team in 60% or fewer of its last 5 away",
      (B.setup_quiet(rec("home", mk(sv=0.6), mk(sv=0.2))), B.setup_quiet(rec("home", mk(sv=0.8), mk(sv=0.2))),
       B.setup_quiet(rec("home", mk(sv=0.2), mk(sv=0.8))), B.setup_quiet(rec("home", mk(sv=None), mk(sv=0.2)))), (True, False, False, False))
H = [g(1, 0, "h", ts=i * 1e5) for i in range(12)]
p = B.prof(H, 2e6, "h")
check("form: 12 earlier matches, last 10 counted, a 12-0 clean-sheet run, home scoring rate 1.0", (p["n"], p["run_cs"], p["sv"], p["co10"]), (10, 12, 1.0, 0.0))
check("form: a match inside two hours of kickoff does not count (5 earlier at 2h + 1s, only 4 at 2h - 1s), under 5 earlier matches is no form",
      (B.prof(H, 4e5 + 7201, "h")["n"], B.prof(H, 4e5 + 7199, "h"), B.prof(H[:4], 2e6, "h")), (5, None, None))

print("\ntrades and fees")
m = dict(result="yes", bid=0.50, ask=0.52, sold20=True)
a, pnl = B.trade(B.BY_LANE["btts_seriea_cs"], m)
t = round(0.52 + 0.20, 2)
check("YES sold: bought at the ask, sold 20c above, taker fee in, maker fee on the sale", (a, round(pnl, 6)), (0.52, round(t - 0.52 - B.fee(0.52) - B.fee(t, 0.0175), 6)))
a, pnl = B.trade(B.BY_LANE["btts_seriea_cs"], dict(m, sold20=False))
check("YES not sold: held, BTTS yes pays 1", round(pnl, 6), round(1 - 0.52 - B.fee(0.52), 6))
a, pnl = B.trade(B.BY_LANE["btts_laliga_quiet"], dict(m, result="no"))
check("La Liga YES is never sold, held to a loss", round(pnl, 6), round(-0.52 - B.fee(0.52), 6))
a, pnl = B.trade(B.BY_LANE["btts_epl_leaky"], dict(m, result="no", bid=0.50))
check("EPL NO: bought at 1 - the YES bid, wins on no", (round(a, 2), round(pnl, 6)), (0.50, round(1 - 0.50 - B.fee(0.50), 6)))

print("\none synthetic Serie A match, read after the fact")
KO = int(dt.datetime(2027, 1, 2, 19, 45, tzinfo=UTC).timestamp())
EV, SUF = "KXSERIEAGAME-27JAN02INTLEC", "27JAN02INTLEC"
BT = f"KXSERIEABTTS-{SUF}"
PRICE = {"win": {"INT": (0.62, 0.64), "LEC": (0.14, 0.16)}, "btts": (0.50, 0.53)}


def team(name, tid, ha, score):
    return dict(homeAway=ha, score=str(score), team=dict(displayName=name, shortDisplayName=name, id=tid))


def game(gid, ts, h, hid, a, aid, hs, as_, first):
    det = [dict(scoringPlay=True, team=dict(id=hid if first == "h" else aid))] if first else []
    return dict(id=gid, date=iso(ts), competitions=[dict(status=dict(type=dict(name="STATUS_FULL_TIME")), details=det,
                                                         competitors=[team(h, hid, "home", hs), team(a, aid, "away", as_)])])


DAY = 86400
games = [game("m0", KO, "Inter", "110", "Lecce", "119", 2, 1, "h")]
for i in range(8):             # Inter: eight earlier matches, clean sheets in the last two
    games.append(game(f"i{i}", KO - (i + 3) * 7 * DAY, "Inter", "110", f"X{i}", str(500 + i), 2, 0 if i < 2 else 1, "h"))
for i in range(8):
    games.append(game(f"l{i}", KO - (i + 3) * 7 * DAY - DAY, f"Y{i}", str(600 + i), "Lecce", "119", 1, 1, "a"))
BOARD = {"events": games}
hist = {lg: dict(through=None, games={}) for lg in B.ESPN}
for ev in games:
    x = B._game_of(ev)
    hist["SERIEA"]["games"][x["id"]] = x
M = lambda tk, name, res: dict(ticker=tk, yes_sub_title=name, result=res, status="finalized", close_time=iso(KO + 7200))   # noqa: E731
MARKETS = {EV: [M(f"{EV}-INT", "Inter", "yes"), M(f"{EV}-LEC", "Lecce", "no"), M(f"{EV}-TIE", "Tie", "no")], BT: [M(BT, "Both teams to score", "yes")]}
bt_bid = lambda t: (0.40, 0.43) if t > KO - 300 else PRICE["btts"]      # noqa: E731  (a later quote must not be used)
HIGH = {"v": 0.74}


def cand(tk, t):
    if tk == BT:
        b, a_ = bt_bid(t)
        hi = HIGH["v"] if t > KO + 600 else None
        return dict(end_period_ts=t, yes_bid=dict(close_dollars=str(b)), yes_ask=dict(close_dollars=str(a_)),
                    price=dict(high_dollars=str(hi) if hi else None, close_dollars=None), volume_fp="30")
    side = tk.rsplit("-", 1)[1]
    b, a_ = PRICE["win"][side] if side in PRICE["win"] else (0.2, 0.22)
    return dict(end_period_ts=t, yes_bid=dict(close_dollars=str(b)), yes_ask=dict(close_dollars=str(a_)), price=dict(), volume_fp="1")


def fetch(path, *a, **k):
    if path.startswith("events?"):
        return {"events": [{"event_ticker": EV}] if "KXSERIEAGAME" in path else [], "cursor": ""}
    if "markets?limit=200&event_ticker=" in path:
        ev = path.split("event_ticker=")[1].split("&")[0]
        return {"markets": [] if "historical" in path else MARKETS.get(ev, []), "cursor": ""}
    if "candlesticks" in path:
        ev = path.split("/events/")[1].split("/")[0]
        lo, hi = (int(path.split(k + "=")[1].split("&")[0]) for k in ("start_ts", "end_ts"))
        tick = [m["ticker"] for m in MARKETS[ev]]
        return {"market_tickers": tick, "market_candlesticks": [[cand(x, t) for t in range(lo - lo % 60 + 60, hi, 60)] for x in tick]}
    return {}


now = dt.datetime(2027, 1, 3, 12, tzinfo=UTC)
st = B.run(B.empty(), hist, now, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("the match is read once and logged without a skip (the two leagues with no history in this fixture are reported, not skipped)",
      ([x["event"] for x in st["matches"]], st["skips"], st["error"]), ([EV], {}, "EPL: no ESPN history; LALIGA: no ESPN history"))
r = st["matches"][0]
check("the quote is the last candle at or before kickoff - 5 min (the later cheaper quote is ignored)", (r["bid"], r["ask"]), (0.50, 0.53))
check("the favourite is the team with the higher win-market middle (Inter, home)", r["fav"], "home")
check("the sale at ask + 20c (73c) is filled: a print at 74c is 1c above it", (r["sold20"], r["result"]), (True, "yes"))
check("Inter's two clean sheets make it a setup entry; the control has none", (len(B.rows_for(st, "btts_seriea_cs")), len(B.rows_for(st, "btts_seriea_cs", control=True))), (1, 0))
check("the same match is a control row for the other Serie A-free lanes only by league (EPL and La Liga rows are empty)",
      (len(B.rows_for(st, "btts_epl_leaky")), len(B.rows_for(st, "btts_laliga_quiet"))), (0, 0))
HIGH["v"] = 0.73
st2 = B.run(B.empty(), hist, now, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("a print at 73c is not 1c above the 73c sale: held to settlement", st2["matches"][0]["sold20"], False)
st3 = B.run(B.empty(), hist, now, fetch=fetch, registered=KO + DAY, since="2027-01-01")
check("a match that kicked off before the lanes were registered is skipped, never logged", (st3["matches"], list(st3["skips"].values())),
      ([], ["kicked off before the lanes were registered"]))
_cand = cand
cand = lambda tk, t: dict(end_period_ts=t, yes_bid=dict(), yes_ask=dict(), price=dict(), volume_fp="0") if tk == BT else _cand(tk, t)      # noqa: E731
st6 = B.run(B.empty(), hist, now, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("no BTTS quote read yet (empty candles): not skipped for good, retried on the next run", (st6["matches"], st6["skips"]), ([], {}))
late = dt.datetime(2027, 1, 9, 12, tzinfo=UTC)
st7 = B.run(B.empty(), hist, late, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("still no quote once the match is stale (more than 3 days): skipped for good", (st7["matches"], list(st7["skips"].values())), ([], ["no quote"]))
cand = _cand
st8 = B.run(st6, hist, now, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("the retry reads it once the candles are there", [x["event"] for x in st8["matches"]], [EV])
PRICE["btts"] = (0.50, 0.57)
st4 = B.run(B.empty(), hist, now, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("a spread over 5c is a skip", (st4["matches"], list(st4["skips"].values())), ([], ["spread over 5c"]))
st5 = B.run(B.empty(), dict(hist, SERIEA=dict(through=None, games={})), now, fetch=fetch, registered=KO - DAY, since="2027-01-01")
check("no ESPN history read: nothing is skipped for good, the error is reported", (st5["matches"], st5["skips"], bool(st5["error"])), ([], {}, True))
PRICE["btts"] = (0.50, 0.53)
check("one read per match: a second run adds nothing", len(B.run(st, hist, now, fetch=fetch, registered=KO - DAY, since="2027-01-01")["matches"]), 1)

print("\nthe Soccer page rows")
rows = BB.rows(B.empty())
check("three rows, the spec's names, nothing settled", ([x["meta"]["label"] for x in rows], [x["a"]["n"] for x in rows]), ([c["label"] for c in B.LANES], [0, 0, 0]))
check("names are the spec's, exactly", [c["label"] for c in B.LANES], ["Serie A BTTS YES · favourite on clean sheets · sell +20c", "EPL BTTS NO · leaky favourite, weaker team strikes first", "La Liga BTTS YES · both quiet at this venue"])
check("not Production, no pair", [(x["prod"], x["pair"]) for x in rows], [(False, None)] * 3)
check("each row carries its control, reading 'from Dec 30' until it has settled entries", [x["controls"][0]["since"] for x in rows], ["2026-12-30"] * 3)
filled = BB.rows(st)[0]
check("with the synthetic match: one settled entry, its control empty", (filled["a"]["n"], filled["controls"][0]["a"]["n"]), (1, 0))

print("\nPaper only: these lanes cannot reach any order feed or Production")
ids = [c["lane"] for c in B.LANES]
text = lambda p: open(p, errors="ignore").read()        # noqa: E731
approved = text(os.path.join(ROOT, "data", "approved_lanes.json"))
check("no lane id is on the approved (Production) list", [i for i in ids if i in approved], [])
feeds = [p for p in glob.glob(os.path.join(ROOT, "data", "*.json")) if re.search(r"production|leads|feed|follower", os.path.basename(p))]
check("no lane id is in any Production / leads / feed data file", [os.path.basename(p) for p in feeds if any(i in text(p) for i in ids)], [])
import sandbox_sources as S
check("none is a tracker source, so none can be staged or promoted", [i for i in ids if i in S.SOURCES], [])
allowed = {"soccer_btts_lanes.py", "soccer_btts_build.py", "soccer_lanes.py", "test_soccer_btts_lanes.py", "test_soccer_btts_isolation.py"}
users = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "*.py")) if re.search(r"soccer_btts_(lanes|build)", text(p)))
check("only the page and its own module import them; no feed writer does", [u for u in users if u not in allowed and not u.startswith("test_soccer_btts") and not u.startswith("test_soccer_retire")], [])
wf = text(os.path.join(ROOT, ".github", "workflows", "soccer-btts.yml"))
check("the workflow writes only the two paper data files", sorted(set(re.findall(r"data/[a-z_]+\.json", wf))), ["data/soccer_btts_history.json", "data/soccer_btts_lanes_ledger.json"])

print("\nFAILS:", FAILS)
sys.exit(1 if FAILS else 0)
