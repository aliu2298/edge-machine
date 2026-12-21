#!/usr/bin/env python3
"""Offline checks for the NBA 1H under every-game Production feed (nba_qlines_1h_production.py, 2026-12-12)."""
import datetime as dt
import json
import os
import re
import sys

import nba_page
import nba_qlines_1h_production as N1
import nba_qlines_production as N2
import production as PR
import promotion_gate as PG
import sandbox_audit
import sandbox_sources as S
import sandbox_track as T

FAILS = []
UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 13, 23, 45, tzinfo=UTC)
ROOT = os.path.dirname(os.path.abspath(__file__))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(game, tip, rung, price, status="open", entered="2026-12-13T23:30:00+00:00", **kw):
    code = game.replace(" ", "")
    t = f"KXNBA1HTOTAL-26DEC13{code}-{int(rung + 0.5)}"
    return dict(id=f"{N1.LANE}:{t}", rule=N1.LANE, game=game, game_id="401909999", section="1H", direction="under", side="no", rung=rung, line=119.5,
                price=price, no_ask=price, ask=1 - price + 0.01, bid=1 - price, start=tip, entered=entered, status=status, ticker=t, **kw)


def state(picks, last="2026-12-13T23:40:00+00:00", error=None):
    return {"rules": {N1.LANE: {"picks": list(picks)}}, "last_run": last, "last_live_read": last, "error": error}


new = row("ATL NY", "2026-12-14T00:15:00+00:00", 119.5, 0.83)
old = row("ORL DET", "2026-12-12T23:00:00+00:00", 119.5, 0.8, entered="2026-12-12T22:30:00+00:00", status="won", profit=0.17, ret=0.2, payout=1.0)
st = state([old, new])
SHIPPED_ENDED = N1.ENDED_ON
N1.ENDED_ON = ""                   # the running behaviour is checked first; the pulled one (Olu, 2026-12-21) is checked at the bottom

check("its own pair, apart from the pulled 2H pair", (N1.PAIR, N1.PAIR != N2.PAIR), ("qlines_1H_under_blind|nba_1h", True))
check("the 2H pair is still ended", N2.ENDED_ON, "2026-12-06")
check("the name is by role and carries the go-live day", N1.NAME, "NBA 1H under · every game · from Dec 13")
check("one name in the Sandbox labels", S.OWN_LEDGER_LABELS[N1.LANE], N1.NAME)
check("listed from the page", list(N1.pairs()), [N1.PAIR])
check("the tile names it", N1.names(NOW), [N1.NAME])
qs = N1.quotes(st)
check("the Production record starts fresh: the earlier row is history", [q["label"] for q in qs], ["ATL NY"])
check("the sport tag is the 1H claim domain", T.NBA_1H_SPORTS, ("nba_1h",))
check("the quote is one the tracker accepts", T.placeable(qs[0]), True)
b = N1.feed(st, now=NOW)
leads = [l for l in b["leads"].values() if l["status"] == "pending"]
check("one pending lead", len(leads), 1)
lead = leads[0]
check("it is the NO of that exact contract at the rung", (lead["bet"], lead["route"]["market"], lead["route"]["outcome_side"], lead["route"]["venue"]),
      ({"kind": "nba_1h_under", "n": 119.5}, "KXNBA1HTOTAL-26DEC13ATLNY-120", "no", "kalshi"))
check("pair, source, league and claim", (lead["pair"], lead["source"], lead["league"], lead["headline"]),
      (N1.PAIR, N1.LANE, "NBA", "1st half under 119.5 points"))
check("the follower's price is the NO ask read", lead["price_at_log"], 0.83)
check("the id carries the frozen label, not the display name", (lead["id"].endswith("1st half under 119.5 points · " + N1.ID_LABEL), N1.NAME in lead["id"]), (True, False))
check("the lane reads 30 minutes out, so it has the 8 and 12 minute timing", (PR.late_min(N1.PAIR), PR.first_publish_min(N1.PAIR)), (8, 12))
won = row("BOS WSH", "2026-12-13T23:30:00+00:00", 119.5, 0.8, entered="2026-12-13T23:00:00+00:00", status="won", profit=0.19, ret=0.24, payout=1.0,
          settled="2026-12-14T02:00:00+00:00")
qw = N1.quotes(state([won]))[0]
check("a won row is a won quote with its return", (qw["status"], qw["pnl"], qw["result"]), ("won", 24.0, "b"))
early = row("DAL DEN", "2026-12-13T12:30:00+00:00", 119.5, 0.8, entered="2026-12-13T11:59:00+00:00")
check("an open row from before GO_LIVE is not a lead", [l for l in N1.feed(state([early]), now=NOW)["leads"].values() if l["status"] == "pending"], [])
check("a stale read publishes no pending lead", [l for l in N1.feed(state([new], last="2026-12-13T20:00:00+00:00"), now=NOW)["leads"].values() if l["status"] == "pending"], [])
# a YES row can never become a lead
yes = dict(new, side="yes")
check("a YES-side row is not a quote", N1.quotes(state([yes])), [])

# The gate record is committed and says what the Coordinator's read-only run said.
rec = json.load(open(os.path.join(ROOT, "data", "promotion_gate.json")))["lanes"][N1.PAIR]
check("gate: honest return positive on 106 bets", (rec["honest_positive"], rec["honest"]["n"], round(rec["honest"]["roi"], 3)), (True, 106, 0.148))
check("gate: every evidence check holds, no waiver", (rec["evidence"], rec["waiver"]), (True, None))
check("the gate knows the feed and module", (N1.PAIR in PG.production_lanes(), PG.unknown_feeds()), (True, []))

# Pages: the NBA row, with the plain disclosure and no dollar figure.
import nba_qlines_build as _QB
_QB.PROD_CONTROL[("1H", "under", "v1")] = N1.NAME          # as it was while the lane was listed (it is dropped once ENDED_ON is set)
rows = nba_page.one_h_rows({}, NOW)
check("one Production row on the NBA page, waiting for its first live bet", (len(rows), rows[0]["label"], rows[0]["read"]), (1, N1.NAME, "waiting for the first live bet"))
check("its name is not the paper twin's", rows[0]["label"] != "1H under · control", True)
text = N1.NAME + " " + N1.NOTE + " " + rows[0]["detail_html"] + " " + rows[0]["read"] + " " + rows[0]["stage_text"]
for must in ("+18%, +15%", "+9%", "thin", "10 settled", "30"):
    check(f"disclosure says {must!r}", must.lower() in nba_page.ONE_H_DISCLOSURE.lower(), True)
check("public text carries no dollar figure", re.search(r"\$\d", text), None)
check("and passes the audit's guarded phrases", sandbox_audit.COPY_RE.search(text), None)
check("the prereg doc is dated today and exists", os.path.exists(os.path.join(ROOT, "docs", "prereg_nba_1h_under_production_2026-12-12.md")), True)

N1.ENDED_ON = SHIPPED_ENDED
_QB.PROD_CONTROL.pop(("1H", "under", "v1"), None)
check("and no Production row on the NBA page", nba_page.one_h_rows({}, NOW), [])
check("back to the Sandbox (Olu, 2026-12-21): no pair, no quote, no lead, no tile name",
      (N1.ENDED_ON, N1.pairs(NOW), N1.quotes(st), N1.names(NOW), list(N1.feed(st, now=NOW)["leads"])), ("2026-12-21", {}, [], [], []))
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
