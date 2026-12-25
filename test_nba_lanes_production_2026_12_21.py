#!/usr/bin/env python3
"""Offline checks for the NBA review of 2026-12-21 (Olu): five lanes to Production, each its own pair and feed, and the 1H under back to the Sandbox."""
import datetime as dt
import json
import os
import re
import sys

import nba_qlines_1h_production as N1H
import nba_qlines_2h_over_value_production as OV
import nba_qlines_2h_under_cushion_production as UC
import nba_qlines_2h_under_production as U
import nba_qlines_2h_under_value_production as UV
import nba_qlines_fade_1q_value_production as F1
import nba_qlines_fade_4q_production as F4
import nba_qlines_build as QB
import production as PR
import promotion_gate as PG
import sandbox_audit
import sandbox_sources as S
import sandbox_track as T

FAILS = []
NOW = dt.datetime(2026, 12, 22, 23, 45, tzinfo=dt.timezone.utc)
ROOT = os.path.dirname(os.path.abspath(__file__))
GATE = json.load(open(os.path.join(ROOT, "data", "promotion_gate.json")))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(m, prefix, side, rung, price, tip="2026-12-23T00:15:00+00:00", entered="2026-12-22T23:30:00+00:00", status="open", **kw):
    t = f"{prefix}26DEC21CHANYK-{int(rung + 0.5)}"
    return dict(id=f"{m.LANE}:{t}", rule=m.LANE, game="NY @ CHA", game_id="401909999", side=side, rung=rung, line=rung, price=price,
                start=tip, entered=entered, status=status, ticker=t, **kw)


def state(m, picks, last="2026-12-22T23:40:00+00:00"):
    return {"rules": {m.LANE: {"picks": list(picks)}}, "last_run": last, "last_live_read": last, "error": None}


# module, contract prefix, side, bet kind, headline, pair
CASES = ((OV, "KXNBA2HTOTAL-", "yes", "nba_2h", "2nd half over 100.5 points", "nba_qlines_v2_2H_over_value|nba_2h"),
         (UC, "KXNBA2HTOTAL-", "no", "nba_2h_under", "2nd half under 100.5 points", "nba_qlines_v2_2H_under_cushion|nba_2hu"),
         (UV, "KXNBA2HTOTAL-", "no", "nba_2h_under", "2nd half under 100.5 points", "nba_qlines_v2_2H_under_value|nba_2hu"),
         (F4, "KXNBA4QTOTAL-", "no", "nba_4q_under", "4th quarter under 100.5 points", "qlines_fade_qlines_4Q_over|nba_4qu"),
         (F1, "KXNBA1QTOTAL-", "no", "nba_1q_under", "1st quarter under 100.5 points", "qlines_fade_nba_qlines_v2_1Q_over_value|nba_1qu"))
check("six pairs, all different", len({m.PAIR for m, *_ in CASES} | {U.PAIR}), 6)
check("six id labels, all different, so the same contract is one order per lane", len({m.ID_LABEL for m, *_ in CASES} | {U.ID_LABEL}), 6)
for m, prefix, side, kind, headline, pair in CASES:
    print(m.NAME)
    _ended = m.ENDED_ON
    m.ENDED_ON = ""            # the running behaviour is checked here; the ended one for the 2H over value lane below
    new = row(m, prefix, side, 100.5, 0.6)
    old = row(m, prefix, side, 100.5, 0.6, tip="2026-12-20T00:00:00+00:00", entered="2026-12-19T23:30:00+00:00", status="won", ret=0.6, payout=1.0)
    # 2026-12-22: the switch went on at 22:51:40Z; a Dec 21 slate row, logged before anything could bet, is history too
    dec21 = row(m, prefix, side, 100.5, 0.6, tip="2026-12-22T00:15:00+00:00", entered="2026-12-21T23:30:00+00:00", status="won", ret=0.6, payout=1.0)
    check("name and record start: from Dec 22, the switch-on time; the id label stays Dec 21 rules",
          (m.NAME.endswith(" · from Dec 22"), m.GO_LIVE, m.ID_LABEL.endswith(" · Dec 21 rules")), (True, "2026-12-22T22:51:40+00:00", True))
    st = state(m, [old, dec21, new])
    check("pair, listed, tile name, one label", (m.PAIR, list(m.pairs()), m.names(NOW), S.OWN_LEDGER_LABELS[m.LANE]), (pair, [pair], [m.NAME], m.NAME))
    qs = m.quotes(st)
    check("fresh record: the row before GO_LIVE is history", len(qs), 1)
    check("the tracker accepts the quote", T.placeable(qs[0]), True)
    leads = [l for l in m.feed(st, now=NOW)["leads"].values() if l["status"] == "pending"]
    check("one pending lead", len(leads), 1)
    lead = leads[0]
    check("that exact contract, side, kind and rung", (lead["bet"], lead["route"]["market"], lead["route"]["outcome_side"], lead["league"], lead["headline"]),
          ({"kind": kind, "n": 100.5}, new["ticker"], side, "NBA", headline))
    check("id carries the frozen label", lead["id"].endswith(headline + " · " + m.ID_LABEL), True)
    check("timing 8 and 12", (PR.late_min(m.PAIR), PR.first_publish_min(m.PAIR)), (8, 12))
    check("the other side is not a quote", m.quotes(state(m, [dict(new, side="yes" if side == "no" else "no")])), [])
    check("a stale read publishes no open lead", [l for l in m.feed(state(m, [new], last="2026-12-22T12:00:00+00:00"), now=NOW)["leads"].values() if l["status"] == "pending"], [])
    m.ENDED_ON = _ended
    rec = GATE["lanes"][m.PAIR]
    check("gate: positive, evidence test waived by Olu", (rec["honest_positive"], rec["waiver"]["by"], rec["waiver"]["on"]), (True, "Olu", "2026-12-21"))
    text = m.NAME + " " + m.NOTE + " " + m.DISCLOSURE
    check("copy: no dollar figure, passes the audit guard", (re.search(r"\$\d", text), sandbox_audit.COPY_RE.search(text)), (None, None))
    check("disclosure names the review points", all(w in m.DISCLOSURE for w in ("10 settled", "30")), True)
    check("its feed file is on disk and known to the gate", os.path.basename(m.PATH) in PG.KNOWN_FEEDS and os.path.exists(m.PATH), True)
print("nba.html names each fade's Production lane exactly as the Production page does (2026-12-22)")
import nba_index as NI
import nba_qlines as NQ
_rows = {r["name"]: r for r in NI.fade_rows(NQ.load())}
for m in (F4, F1):
    check(f"the {m.LANE} paper row carries the Production name, dated", m.NAME in _rows.get(m.LANE, {}).get("detail_html", ""), True)
print("the 2H over value lane, pulled back to the Sandbox on Dec 25")
_new = row(OV, "KXNBA2HTOTAL-", "yes", 100.5, 0.6)
_st = state(OV, [_new])
check("ended 2026-12-25 (Olu): no pair, no quote, no lead, no tile name",
      (OV.ENDED_ON, OV.pairs(), OV.quotes(_st), OV.names(NOW), list(OV.feed(_st, now=NOW)["leads"])), ("2026-12-25", {}, [], [], []))
import production_live as PL
check("its live fills stay as a Retired line with the dated reason", (OV.PAIR in PL.HISTORY_PAIRS, "Dec 25" in PL.HISTORY_NOTES.get(OV.PAIR, "")), (True, True))
print("the gate and the 1H under")
check("gate holds for every listed lane, no unknown feed", (PG.unknown_feeds(), PG.verify(GATE, PG.production_lanes(), feeds=[])), ([], []))
check("1H under is back in the Sandbox: no pair, not called chosen for Production", (N1H.ENDED_ON, N1H.pairs(), ("1H", "under", "v1") in QB.PROD_CONTROL), ("2026-12-21", {}, False))
check("2H under · filtered stays listed", list(U.pairs()), [U.PAIR])
check("prereg doc exists", os.path.exists(os.path.join(ROOT, "docs", "prereg_nba_2h_lanes_production_2026-12-21.md")), True)
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
