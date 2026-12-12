#!/usr/bin/env python3
"""Offline checks for the NBA 2H under · filtered Production feed (nba_qlines_2h_under_production.py, 2026-12-12)."""
import datetime as dt
import json
import os
import re
import sys

import nba_qlines_1h_production as N1
import nba_qlines_2h_under_production as N
import nba_qlines_production as N2
import production as PR
import promotion_gate as PG
import sandbox_audit
import sandbox_sources as S
import sandbox_track as T

FAILS = []
NOW = dt.datetime(2026, 12, 13, 23, 45, tzinfo=dt.timezone.utc)
ROOT = os.path.dirname(os.path.abspath(__file__))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(game, tip, rung, price, status="open", entered="2026-12-13T23:30:00+00:00", **kw):
    code = game.replace(" ", "")
    t = f"KXNBA2HTOTAL-26DEC13{code}-{int(rung + 0.5)}"
    return dict(id=f"{N.LANE}:{t}", rule=N.LANE, game=game, game_id="401909999", section="2H", direction="under", side="no", rung=rung, line=115.5,
                price=price, no_ask=price, ask=1 - price + 0.01, bid=1 - price, start=tip, entered=entered, status=status, ticker=t, **kw)


def state(picks, last="2026-12-13T23:40:00+00:00", error=None):
    return {"rules": {N.LANE: {"picks": list(picks)}}, "last_run": last, "last_live_read": last, "error": error}


new = row("CHA NY", "2026-12-14T00:15:00+00:00", 115.5, 0.87)
old = row("CHA ORL", "2026-12-12T23:00:00+00:00", 115.5, 0.8, entered="2026-12-12T22:30:00+00:00", status="won", profit=0.17, ret=0.2, payout=1.0)
st = state([old, new])
check("own pair, apart from the 2H over and 1H under pairs", (N.PAIR, len({N.PAIR, N1.PAIR, N2.PAIR})), ("qlines_2H_under|nba_2hu", 3))
check("the 2H over pair is still ended", N2.ENDED_ON, "2026-12-06")
check("name is the Sandbox rule's own plus the go-live day, as the Production page dates its lanes", (N.NAME, S.OWN_LEDGER_LABELS[N.LANE]), ("2H under · filtered · from Dec 13",) * 2)
check("listed, tile names it", (list(N.pairs()), N.names(NOW)), ([N.PAIR], [N.NAME]))
qs = N.quotes(st)
check("fresh record: the earlier row is history", [q["label"] for q in qs], ["CHA NY"])
check("the tracker accepts the quote", T.placeable(qs[0]), True)
leads = [l for l in N.feed(st, now=NOW)["leads"].values() if l["status"] == "pending"]
check("one pending lead", len(leads), 1)
lead = leads[0]
check("NO of that exact 2H contract at the rung", (lead["bet"], lead["route"]["market"], lead["route"]["outcome_side"]),
      ({"kind": "nba_2h_under", "n": 115.5}, "KXNBA2HTOTAL-26DEC13CHANY-116", "no"))
check("pair, league, claim", (lead["pair"], lead["league"], lead["headline"]), (N.PAIR, "NBA", "2nd half under 115.5 points"))
check("id carries the frozen label", lead["id"].endswith("2nd half under 115.5 points · " + N.ID_LABEL), True)
check("timing 8 and 12", (PR.late_min(N.PAIR), PR.first_publish_min(N.PAIR)), (8, 12))
check("a YES-side row is not a quote", N.quotes(state([dict(new, side="yes")])), [])
rec = json.load(open(os.path.join(ROOT, "data", "promotion_gate.json")))["lanes"][N.PAIR]
check("gate: positive, evidence test waived by Olu", (rec["honest_positive"], rec["evidence"], rec["waiver"]["by"], rec["waiver"]["on"]), (True, False, "Olu", "2026-12-12"))
check("gate knows the feed", (N.PAIR in PG.production_lanes(), PG.unknown_feeds(), PG.verify(json.load(open(os.path.join(ROOT, "data", "promotion_gate.json"))), PG.production_lanes(), feeds=[])), (True, [], []))
text = N.NAME + " " + N.NOTE + " " + N.DISCLOSURE
check("copy: no dollar figure, passes the audit guard", (re.search(r"\$\d", text), sandbox_audit.COPY_RE.search(text)), (None, None))
for must in ("5 paper bets", "Charlotte", "none of the 5 asks", "10 settled", "30"):
    check(f"disclosure says {must!r}", must.lower() in N.DISCLOSURE.lower(), True)
check("prereg doc exists", os.path.exists(os.path.join(ROOT, "docs", "prereg_nba_2h_under_filtered_production_2026-12-12.md")), True)
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
