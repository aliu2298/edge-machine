#!/usr/bin/env python3
"""Offline checks for the NBA Spotter · fade · rebounds Production feed (nba_spotter_reb_production.py, 2026-12-12)."""
import datetime as dt
import json
import os
import re
import sys

import nba_qlines_2h_under_production as N2U
import nba_spotter_reb_production as N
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


def row(player, tip, rung, price, status="open", entered="2026-12-13T23:10:00+00:00", **kw):
    t = f"KXNBAREB-26DEC13BOSDET-BOS{player.replace(' ', '').upper()}4-{int(rung)}"
    return dict(id=f"{N.LANE}:{t}", rule=N.LANE, game="BOS @ DET", game_id="401909452", player=player, stat="reb", rung=rung, side="no", price=price,
                start=tip, entered=entered, status=status, ticker=t, **kw)


def state(picks, last="2026-12-13T23:15:00+00:00", error=None):
    return {"rules": {N.LANE: {"picks": list(picks)}}, "last_run": last, "last_live_read": last, "error": error}


new = row("Mitchell Robinson", "2026-12-14T00:15:00+00:00", 6, 0.47)
old = row("Payton Pritchard", "2026-12-12T23:00:00+00:00", 5, 0.5, entered="2026-12-12T22:00:00+00:00", status="won", ret=0.5, payout=1.0)
st = state([old, new])
SHIPPED_ENDED = N.ENDED_ON
N.ENDED_ON = ""                    # the running behaviour is checked first; the pulled one (Olu, 2026-12-18) is checked below
check("own pair, apart from the others", (N.PAIR, N.PAIR != N2U.PAIR), ("spotter_fade_reb|nba_reb", True))
check("name is the paper lane's own plus the go-live day, as the Production page dates its lanes", (N.NAME, S.OWN_LEDGER_LABELS[N.LANE]), ("NBA Spotter · fade · rebounds · from Dec 13",) * 2)
check("listed, tile names it", (list(N.pairs()), N.names(NOW)), ([N.PAIR], [N.NAME]))
qs = N.quotes(st)
check("fresh record: the earlier row is history", [q["label"] for q in qs], ["BOS @ DET"])
check("the tracker accepts the quote", T.placeable(qs[0]), True)
leads = [l for l in N.feed(st, now=NOW)["leads"].values() if l["status"] == "pending"]
check("one pending lead", len(leads), 1)
lead = leads[0]
check("NO of that exact rebound contract at the rung", (lead["bet"]["kind"], lead["bet"]["n"], lead["route"]["market"].startswith("KXNBAREB-"), lead["route"]["outcome_side"]),
      ("nba_reb_no", 6.0, True, "no"))
check("claim names the player and rung", (lead["pair"], lead["league"], lead["headline"]), (N.PAIR, "NBA", "Mitchell Robinson under 6 rebounds"))
check("id carries the frozen label", lead["id"].endswith("Mitchell Robinson under 6 rebounds · " + N.ID_LABEL), True)
check("timing 8 and 12", (PR.late_min(N.PAIR), PR.first_publish_min(N.PAIR)), (8, 12))
check("a YES-side row is not a quote", N.quotes(state([dict(new, side="yes")])), [])
check("a stale read publishes no pending lead", [l for l in N.feed(state([new], last="2026-12-13T12:00:00+00:00"), now=NOW)["leads"].values() if l["status"] == "pending"], [])
N.ENDED_ON = "2026-12-18"
check("pulled (Olu, 2026-12-18): no pair, no quote, no lead, no tile name, nothing for the page inputs to add",
      (N.pairs(NOW), N.quotes(st), N.names(NOW), list(N.feed(st, now=NOW)["leads"]), N.page_inputs({}, {}, {}, st, now=NOW)), ({}, [], [], [], ({}, {}, {})))
check("the shipped lane is pulled on 2026-12-18", SHIPPED_ENDED, "2026-12-18")
N.ENDED_ON = SHIPPED_ENDED
gate = json.load(open(os.path.join(ROOT, "data", "promotion_gate.json")))
rec = gate["lanes"][N.PAIR]
check("gate: positive, evidence waived by Olu", (rec["honest_positive"], rec["evidence"], rec["waiver"]["by"], rec["waiver"]["on"]), (True, False, "Olu", "2026-12-12"))
check("gate record kept as history, marked withdrawn by Olu on 2026-12-18; no longer a Production lane",
      (rec["withdrawn"]["by"], rec["withdrawn"]["on"], rec["honest"]["n"], N.PAIR in PG.production_lanes(), PG.unknown_feeds(), PG.verify(gate, PG.production_lanes(), feeds=[])),
      ("Olu", "2026-12-18", 5, False, [], []))
import production_live as PL, production_overview as PO
check("Production page lists the pull with its date and reason, no live record", (PL.PULLED_UNPLACED[0][0], PL.PULLED_UNPLACED[0][1], "14–12, −7.3%" in PL.PULLED_UNPLACED[0][2], "Pulled before a first live bet" in PO.unplaced_html()), (N.NAME, "2026-12-18", True, True))
check("pull note passes the copy guard", sandbox_audit.COPY_RE.search(PL.PULLED_UNPLACED[0][2]) or re.search(r"\$\d", PL.PULLED_UNPLACED[0][2]), None)
text = N.NAME + " " + N.NOTE + " " + N.DISCLOSURE
check("copy: no dollar figure, passes the audit guard", (re.search(r"\$\d", text), sandbox_audit.COPY_RE.search(text)), (None, None))
for must in ("5 paper bets on 2 nights", "one outcome cluster", "2 of the 5 prices", "Dec 7 to Dec 12", "10 settled", "30"):
    check(f"disclosure says {must!r}", must.lower() in N.DISCLOSURE.lower(), True)
check("prereg doc exists", os.path.exists(os.path.join(ROOT, "docs", "prereg_nba_spotter_fade_reb_production_2026-12-12.md")), True)
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
