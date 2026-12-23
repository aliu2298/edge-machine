#!/usr/bin/env python3
"""Offline checks for the Club 82 Team 2+ v2 value Production feed (club82_production.py, 2026-12-03)."""
import datetime as dt
import re
import sys

import club82_production as C
import fillsim as F
import promotion_gate as PG
import sandbox_audit

FAILS = []
UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 3, 14, 0, tzinfo=UTC)


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(status="open", logged="2026-12-03T13:15:00+00:00", line=1.5, side="yes", **kw):
    r = dict(ticker="KXEPLTEAMTOTAL-26DEC03ARSCHE-ARS2", event="KXEPLTEAMTOTAL-26DEC03ARSCHE", match="Arsenal v Chelsea", team="Arsenal", opponent="Chelsea",
             league="Premier League", line=line, rung=line, side=side, price=0.8, start="2026-12-03T15:00Z", logged=logged, status=status, sub="Arsenal over 1.5 goals")
    r.update(kw)
    if status in ("won", "lost"):
        r.update(profit=20.0 if status == "won" else -80.0, payout=1.0 if status == "won" else 0.0, settled="2026-12-03T17:00:00+00:00")
    return r


def state(picks, last="2026-12-03T13:16:00+00:00", error=None):
    return {"version": "club82-v1", "rules": {C.LANE: {"picks": picks}}, "last_run": last, "error": error}


check("the pair is team 2+ on the soccer_team2 claim", (C.PAIR, C.SPORT, C.RUNG), ("club82_v2_tt15_value|soccer_team2", "soccer_team2", 1.5))
check("the page lists nothing until GO_LIVE; the feed names no pair while the gate has no record (2026-12-23)", (C.pairs(), C._feed_pairs()), ({}, {}))
check("... and an entry then publishes no lead", C.feed(state([row()]), now=NOW)["leads"], {})
REAL_LOAD = PG.load
PG.load = lambda: {"lanes": {C.PAIR: dict(rules=F.VERSION, honest_positive=True, evidence=True)}}      # a passing gate record, for the rest of the file
check("with a passing record the feed names the pair", list(C._feed_pairs()), [C.PAIR])
f = C.feed(state([row()]), now=NOW)
leads = list(f["leads"].values())
check("an open entry from the feed start is one lead on the pair", (len(leads), leads[0]["pair"] if leads and "pair" in leads[0] else C.PAIR, f["lane"], f["version"]), (1, C.PAIR, C.LANE, "club82-v1"))
check("the feed carries the 3-97c band and the collector's health", (f["bands"], f["collector_healthy"]), ({C.PAIR: [0.03, 0.97]}, {C.LANE: True}))
check("a stale read publishes no open lead and says so", ([l for l in C.feed(state([row()], last="2026-12-03T05:00:00+00:00"), now=NOW)["leads"].values() if l["status"] == "pending"], C.feed(state([row()], last="2026-12-03T05:00:00+00:00"), now=NOW)["collector_healthy"]), ([], {C.LANE: False}))
check("an error does the same", C.feed(state([row()], error="boom"), now=NOW)["collector_healthy"], {C.LANE: False})
check("a row from before the feed start is history, not a lead", C.quotes(state([row(logged="2026-12-02T13:15:00+00:00")])), [])
check("a rung other than 1.5 is not published", C.quotes(state([row(line=2.5)])), [])
check("a no-side row is not published", C.quotes(state([row(side="no")])), [])
q = C.quotes(state([row("won")]))[0]
check("a won row is a won quote with its profit on 100", (q["status"], q["pnl"], q["result"], q["kalshi_title"]), ("won", 20.0, "a", "Arsenal over 1.5 goals"))
d, st, b = C.page_inputs({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, state([row()]), now=NOW)
check("the pages add nothing before GO_LIVE", (d, st, b), ({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}))
ORIG = C.GO_LIVE
try:
    C.GO_LIVE = "2026-12-03T00:00:00+00:00"
    check("once GO_LIVE is set the pair is a Production pair", list(C.pairs()), [C.PAIR])
    d, st, b = C.page_inputs({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, state([row()]), now=NOW)
    check("and the pages add it with its quote", (list(st["pairs"]), len(d["quotes"])), ([C.PAIR], 1))
finally:
    C.GO_LIVE = ORIG
text = C.NAME + " " + C.NOTE
check("public text has no dollar figure, no owner name and passes the guarded phrases", (re.search(r"\$\d", text), re.search(r"\b(Olu|Aliu)\b", text), sandbox_audit.COPY_RE.search(text)), (None, None, None))
PG.load = REAL_LOAD
check("the committed ledger builds a feed", C.feed(C.load(), now=NOW)["pairs"] is not None, True)
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
