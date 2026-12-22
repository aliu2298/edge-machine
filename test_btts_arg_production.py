#!/usr/bin/env python3
"""Offline checks for the Argentina BTTS YES Production feed (btts_arg_production.py, 2026-12-20)."""
import datetime as dt
import json
import os
import re
import sys

import btts_arg_production as N
import production as PR
import production_live as PL
import promotion_gate as PG
import sandbox_audit
import sandbox_sources as S
import sandbox_track as T

FAILS = []
NOW = dt.datetime(2026, 12, 22, 23, 45, tzinfo=dt.timezone.utc)
ROOT = os.path.dirname(os.path.abspath(__file__))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(match, start, price, status="open", logged="2026-12-22T23:10:00+00:00", ticker="KXARGPREMDIVBTTS-26DEC23CARCRIV-BTTS", league_key="ARG", **kw):
    return dict(ask=price, event=ticker.rsplit("-", 1)[0], id="YES:" + ticker, league="Liga Profesional", league_key=league_key, logged=logged,
                match=match, price=price, rule="YES", side="yes", start=start, status=status, ticker=ticker, **kw)


def state(picks, last="2026-12-22T23:15:00+00:00", error=None):
    return {"rules": {"YES": {"picks": list(picks)}}, "last_run": last, "error": error}


new = row("Rosario Central v River Plate", "2026-12-23T00:30:00+00:00", 0.47)
old = row("Boca Juniors v Racing Club", "2026-12-20T23:00:00+00:00", 0.5, logged="2026-12-20T22:00:00+00:00", status="won", payout=1.0, profit=100.0,
          ticker="KXARGPREMDIVBTTS-26DEC20BOCRAC-BTTS")
bra = row("Santos v Flamengo", "2026-12-23T00:30:00+00:00", 0.5, league_key="BRA", ticker="KXBRASILEIROBTTS-26DEC23SANFLA-BTTS")
st = state([old, new, bra])
check("own pair, soccer BTTS domain", (N.PAIR, T.FEED_BETS[N.SPORT]), ("btts_sa_arg|soccer_btts", {"kind": "btts"}))
check("name carries the go-live day, as the Production page dates its lanes", (N.NAME, S.OWN_LEDGER_LABELS[N.LANE]), ("Argentina · BTTS YES · every match · from Dec 22",) * 2)
check("listed, tile names it", (list(N.pairs()), N.names(NOW)), ([N.PAIR], [N.NAME]))
qs = N.quotes(st)
check("fresh record: the earlier row is history, Brazil is never listed", [q["label"] for q in qs], ["Rosario Central v River Plate"])
check("the tracker accepts the quote", T.placeable(qs[0]), True)
leads = [l for l in N.feed(st, now=NOW)["leads"].values() if l["status"] == "pending"]
check("one pending lead", len(leads), 1)
lead = leads[0]
check("YES on both teams to score, the exact contract", (lead["bet"]["kind"], lead["route"]["market"], lead["route"]["outcome_side"], lead["headline"]),
      ("btts", "KXARGPREMDIVBTTS-26DEC23CARCRIV-BTTS", "yes", "Both teams to score"))
check("id carries the frozen label", lead["id"].endswith(N.ID_LABEL), True)
check("timing 8 and 12", (PR.late_min(N.PAIR), PR.first_publish_min(N.PAIR)), (8, 12))
check("a NO-side row is not a quote", N.quotes(state([dict(new, side="no")])), [])
check("a stale read publishes no pending lead", [l for l in N.feed(state([new], last="2026-12-22T12:00:00+00:00"), now=NOW)["leads"].values() if l["status"] == "pending"], [])
ORIG = N.ENDED_ON
N.ENDED_ON = "2026-12-30"
check("pulled: no pair, no quote, no tile name", (N.pairs(NOW), N.quotes(st), N.names(NOW)), ({}, [], []))
N.ENDED_ON = ORIG
gate = json.load(open(os.path.join(ROOT, "data", "promotion_gate.json")))
rec = gate["lanes"][N.PAIR]
check("gate: positive, evidence waived by Olu", (rec["honest_positive"], rec["evidence"], rec["waiver"]["by"], rec["waiver"]["on"]), (True, False, "Olu", "2026-12-20"))
check("gate knows the feed", (N.PAIR in PG.production_lanes(), PG.unknown_feeds(), PG.verify(gate, PG.production_lanes(), feeds=[])), (True, [], []))
text = N.NAME + " " + N.NOTE + " " + N.DISCLOSURE + " " + PL.LISTING_NOTES[N.PAIR] + " " + PL.LISTING_NOTES["corners_fav_fade|soccer_corners"]
check("copy: no dollar figure, passes the audit guard", (re.search(r"\$\d", text), sandbox_audit.COPY_RE.search(text)), (None, None))
check("prereg doc exists", os.path.exists(os.path.join(ROOT, "docs", "prereg_btts_arg_production_2026-12-20.md")), True)
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
