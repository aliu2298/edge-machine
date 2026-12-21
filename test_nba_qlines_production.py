#!/usr/bin/env python3
"""Offline checks for the NBA 2H over 100.5 control's Production feed (nba_qlines_production.py, 2026-11-30)."""
import datetime as dt
import re
import sys

import nba_qlines_production as NQ
import production as PR
import sandbox_audit
import sandbox_sources as S
import sandbox_track as T

FAILS = []
UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 30, 0, 45, tzinfo=UTC)
LIVE = "2026-11-30T00:00:00+00:00"


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(game, tip, rung, price, status="open", entered=None, **kw):
    code = game.replace(" ", "")
    return dict(id=f"{NQ.LANE}:KXNBA2HTOTAL-26NOV30{code}-{int(rung + 0.5)}", rule=NQ.LANE, game=game, game_id="401910099", section="2H",
                direction="over", side="yes", rung=rung, line=100.5, price=price, ask=price, bid=price - 0.04, start=tip,
                entered=entered or "2026-11-30T00:30:00+00:00", status=status,
                ticker=f"KXNBA2HTOTAL-26NOV30{code}-{int(rung + 0.5)}", **kw)


def state(picks, last="2026-11-30T00:40:00+00:00", error=None):
    return {"rules": {NQ.LANE: {"picks": list(picks)}}, "last_run": last, "last_live_read": last, "error": error}


ORIG = NQ.GO_LIVE
ORIG_ENDED = NQ.ENDED_ON
old = row("ORL DET", "2026-11-29T23:00:00+00:00", 101.5, 0.48, entered="2026-11-29T22:30:00+00:00", status="won", profit=0.4, ret=0.7, payout=1.0)
new = row("ATL NY", "2026-11-30T01:00:00+00:00", 100.5, 0.66)
st = state([old, new])

# Not listed: merging the module changes nothing.
check("GO_LIVE is the go-live minute (Olu, 2026-11-30; set to the switch-on day 2026-12-01)", ORIG, "2026-12-01T12:00:00+00:00")
NQ.GO_LIVE = None            # the unlisted state below is the behaviour before the constant is set
check("so nothing is listed", NQ.pairs(), {})
check("no quote is read", NQ.quotes(st), [])
b0 = NQ.feed(st, now=NOW)
check("the feed names no pair and no lead", (b0["pairs"], b0["leads"]), ({}, {}))
d0, s0, f0 = NQ.page_inputs({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, st, now=NOW)
check("the pages get nothing to add", (d0["quotes"], s0["pairs"], f0["leads"]), ([], {}, {}))
check("and the pairs tile adds no name", NQ.names(NOW), [])

# Listed: from GO_LIVE.
NQ.GO_LIVE = LIVE
NQ.ENDED_ON = ""            # the running behaviour; the ended one is checked at the end
try:
    check("listed once GO_LIVE is set", list(NQ.pairs()), [NQ.PAIR])
    check("the pair key is lane|nba_2h", NQ.PAIR, f"{NQ.LANE}|nba_2h")
    check("the name is Olu's, set in one place", (NQ.NAME, S.OWN_LEDGER_LABELS[NQ.LANE]), ("NBA 2H over · control",) * 2)
    check("the tile names it", NQ.names(NOW), [NQ.NAME])
    qs = NQ.quotes(st)
    check("the Production record starts fresh: the earlier row is history, not a quote", [q["label"] for q in qs], ["ATL NY"])
    check("the sport tag is the claim domain", T.NBA_2H_SPORTS, ("nba_2h",))
    check("the quote is a claim the tracker accepts", T.placeable(qs[0]), True)
    b = NQ.feed(st, now=NOW)
    leads = [l for l in b["leads"].values() if l["status"] == "pending"]
    check("one pending lead", len(leads), 1)
    lead = leads[0]
    check("it is the YES of that exact contract at the rung", (lead["bet"], lead["route"]["market"], lead["route"]["outcome_side"], lead["route"]["venue"]),
          ({"kind": "nba_2h", "n": 100.5}, "KXNBA2HTOTAL-26NOV30ATLNY-101", "yes", "kalshi"))
    check("pair, source, league and claim", (lead["pair"], lead["source"], lead["league"], lead["headline"]),
          (NQ.PAIR, NQ.LANE, "NBA", "2nd half over 100.5 points"))
    check("the follower's price is the ask read", lead["price_at_log"], 0.66)
    # The id is date|market|headline · label and the follower keys placed orders on it: the 2026-12-03 rename must not change it.
    check("the lead id still carries the frozen name it went live under", lead["id"].endswith("2nd half over 100.5 points · NBA 2H over 100.5 · every game · Nov 23 rules"), True)
    check("the display name is the new one and is not in the id", ("NBA 2H over · control" in lead["id"], NQ.NAME), (False, "NBA 2H over · control"))
    check("the frozen id label is the Dec 1 name", NQ.ID_LABEL, "NBA 2H over 100.5 · every game · Nov 23 rules")
    # An id already placed under the old name (data/nba_qlines_production_leads.json, Dec 2) is exactly what the feed rebuilds for the same game.
    old_id = "2026-11-30|" + lead["route"]["market"] + "|2nd half over 100.5 points · " + NQ.ID_LABEL
    check("a lead placed under the old name rebuilds to the same id, so it is never re-issued", lead["id"], old_id)
    # The rung, not the configured line, is what the follower confirms (a 101.5 rung is 101.5).
    r2 = row("MIN OKC", "2026-11-30T01:30:00+00:00", 101.5, 0.55)
    l2 = [l for l in NQ.feed(state([r2]), now=NOW)["leads"].values() if l["status"] == "pending"][0]
    check("a 101.5 rung says 101.5", (l2["bet"]["n"], l2["headline"]), (101.5, "2nd half over 101.5 points"))
    # The lane reads 15 to 40 minutes before the tip, so its pair has its own publication timing (production.TIMING_BY_PAIR).
    check("this pair's cutoff is 8 minutes, first publication 12", (PR.late_min(NQ.PAIR), PR.first_publish_min(NQ.PAIR)), (8, 12))
    check("every other pair keeps 30 and 45", (PR.late_min("x|y"), PR.first_publish_min("x|y")), (30, 45))
    n46 = dt.datetime(2026, 11, 30, 0, 46, tzinfo=UTC)
    on_time = row("CHI IND", "2026-11-30T01:01:00+00:00", 100.5, 0.7, entered="2026-11-30T00:46:00+00:00")
    got = [l for l in NQ.feed(state([on_time], last="2026-11-30T00:46:00+00:00"), now=n46)["leads"].values() if l["status"] == "pending"]
    check("a lead read 15 minutes before the tip is published, and not late", [(l["published_min_before_kickoff"], l["published_late"]) for l in got], [(15, False)])
    close = row("PHX LA", "2026-11-30T00:55:00+00:00", 100.5, 0.7, entered="2026-11-30T00:46:00+00:00")
    check("one first seen 9 minutes before the tip is withheld",
          [l for l in NQ.feed(state([close], last="2026-11-30T00:46:00+00:00"), now=n46)["leads"].values() if l["status"] == "pending"], [])
    # A row entered before GO_LIVE and still open is never actionable.
    early = row("DAL DEN", "2026-11-30T01:30:00+00:00", 100.5, 0.8, entered="2026-11-29T23:59:00+00:00")
    check("an open row from before GO_LIVE is not a lead", [l for l in NQ.feed(state([early]), now=NOW)["leads"].values() if l["status"] == "pending"], [])
    # Stale or failed read keeps settled history, publishes no open lead.
    stale = NQ.feed(state([new], last="2026-11-29T20:00:00+00:00"), now=NOW)
    check("a stale read publishes no pending lead", [l for l in stale["leads"].values() if l["status"] == "pending"], [])
    check("and says so", stale["collector_healthy"], False)
    check("an error does the same", NQ.feed(state([new], error="boom"), now=NOW)["collector_healthy"], False)
    d1, s1, f1 = NQ.page_inputs({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, st, now=NOW)
    check("the pages add the pair and its quote", (list(s1["pairs"]), len(d1["quotes"])), ([NQ.PAIR], 1))
    # A settled row after GO_LIVE counts, as profit on a 100 stake after fees.
    won = row("BOS WSH", "2026-11-30T00:30:00+00:00", 100.5, 0.6, entered="2026-11-30T00:05:00+00:00", status="won", profit=0.38, ret=0.66, payout=1.0, settled="2026-11-30T03:00:00+00:00")
    qw = NQ.quotes(state([won]))[0]
    check("a won row is a won quote with its return", (qw["status"], qw["pnl"], qw["result"]), ("won", 66.0, "a"))
    NQ.ENDED_ON = "2026-12-06"
    check("ENDED_ON set (Olu, 2026-12-06): no pair, no quote, no lead, no tile name", (NQ.pairs(NOW), NQ.quotes(state([won])), NQ.names(NOW), list(NQ.feed(state([won]), now=NOW)["leads"])), ({}, [], [], []))
finally:
    NQ.GO_LIVE = ORIG
    NQ.ENDED_ON = ORIG_ENDED
check("the shipped lane is ended on 2026-12-06", ORIG_ENDED, "2026-12-06")

# Public copy: no names, no dollar figures, nothing the audit guards.
text = NQ.NAME + " " + NQ.NOTE
check("public text carries no dollar figure", re.search(r"\$\d", text), None)
check("and passes the audit's guarded phrases", sandbox_audit.COPY_RE.search(text), None)
check("the page note is exactly his wording", NQ.NOTE, "Every game with a spread of 5c or less; no team filter")
check("and the name differs from the Sandbox 90% rule's", NQ.NAME != "2H over 100.5/101.5 · Nov 23 rules", True)
check("the committed ledger builds a feed", NQ.feed(NQ.load(), now=NOW)["pairs"] is not None, True)

# The heartbeat skip: a feed stamped lately is left alone unless the collector has read since (so a read at tip-30 is out before the cutoff).
stamped = {"updated_at": "2026-12-01T23:00:00+00:00"}
check("a stale-enough feed is restamped", NQ.skip_beat(25, {}, stamped), False)
check("a fresh feed with no newer read is left alone", NQ.skip_beat(5, {"last_live_read": "2026-12-01T22:50:00+00:00"}, stamped), True)
check("a fresh feed with a newer read is restamped", NQ.skip_beat(5, {"last_live_read": "2026-12-01T23:03:00+00:00"}, stamped), False)
check("a missing feed is never skipped", NQ.skip_beat(None, {}, {}), False)
import os
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".github", "workflows", "feeds-heartbeat.yml")) as fh:
    check("the heartbeat reruns after every NBA quarter lines run", '"NBA quarter lines (Sandbox paper)"' in fh.read(), True)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
