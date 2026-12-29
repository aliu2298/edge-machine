#!/usr/bin/env python3
"""test_production_overview.py — the top of the Production page (2026-11-11): live records from each lane's first live bet, percentages only.

The old table restarted a lane's record at every version change and every stake raise, and a retired lane took its losses off the page.
Here: a lane's live record is every settled live bet it ever placed; a raise or a version change is a note in its fold; a lane with no
settled bet waits in its own group; retired lanes keep their final record; and no dollar amount, balance or stake size is printed.
"""
import re
import sys

import production_overview as PO

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def order(st, r, w=1.0, ko="2026-11-03T20:00"):
    return dict(id="x", ko=ko, r=r, w=w, st=st, side="yes")


blob = dict(
    generated="2026-11-11T22:00Z",
    pairs={
        "sr_a1|soccer_u35": dict(orders=[order("won", 0.5), order("lost", -1.0), order("won", 0.5, ko="2026-11-09T20:00"), order("open", None)]),
        "mls_x|soccer_p05": dict(orders=[order("won", 0.3, w=2.0)]),
        "waiting_pair|soccer_o25": dict(orders=[order("open", None)]),
        "crypto_a|crypto_fav": dict(orders=[order("won", 0.1)]),
    },
    pulled={"old_rule|soccer_btts": [order("lost", -1.0), order("lost", -1.0), order("won", 1.0)]},
    lanes={"nba_wm_yes": [dict(order("won", 0.4, ko="2026-11-03T01:00"), id="KXNBAWINMARGIN-26NOV02AAABBB-AAA1TO5", g=0.4, src="fills"),
                          dict(order("lost", -1.0, ko="2026-11-09T01:00"), id="KXNBAWINMARGIN-26NOV08AAABBB-AAA1TO5", g=-1.0, src="fills"),
                          dict(order("flat", 0.0, ko="2026-11-09T02:00"), id="KXNBAWINMARGIN-26NOV08CCCDDD-CCC1TO5", g=0.0, src="fills")],
           "nba_wm_nofade": [], "arg_dip": [], "o35_cheap_no": [dict(order("lost", -1.0), src="fills", g=-1.0)], "top5_dip": []},
)
pairs = {
    "sr_a1|soccer_u35": dict(name="Rule A1", market="Under 3.5", paper=dict(n=10, won=6, roi_fee=0.2), note="Stake raised Nov 6.", clv=None, rule="Backs X when Y. More text."),
    "mls_x|soccer_p05": dict(name="MLS fade", market="Team +0.5", paper=dict(n=3, won=2, roi_fee=0.1), note="", clv=None, rule=""),
    "waiting_pair|soccer_o25": dict(name="Waiting rule", market="Over 2.5", paper=dict(n=2, won=1, roi_fee=0.0), note="", clv=None, rule=""),
    "crypto_a|crypto_fav": dict(name="Crypto lane", market="Favourite band", paper=dict(n=1, won=1, roi_fee=0.1), note="", clv=None, rule=""),
    "nba_winmargin_v4|nba_wm": dict(name="NBA win margin YES v4", market="NBA", paper=dict(n=4, won=3, roi_fee=0.3), note="Version 4 from Nov 8.", clv=None, rule=""),
    "nba_winmargin_live|nba_wm": dict(name="NBA win margin YES v2", market="NBA", paper=dict(n=5, won=2, roi_fee=0.0), note="First version, until Nov 4.", clv=None, rule=""),
}
m = PO.build(blob, pairs)
by = {l["key"]: l for l in m["running"] + m["waiting"]}

print("records count from the first live bet")
a = by["sr_a1|soccer_u35"]["live"]
check("a pair's live record is every settled order (2 won, 1 lost; the open one waits)", (a["won"], a["lost"], a["open"]), (2, 1, 1))
check("its return is stake-weighted over the settled orders", round(a["roi"], 4), round((0.5 - 1.0 + 0.5) / 3, 4))
check("a weight of 2 counts twice", round(by["mls_x|soccer_p05"]["live"]["roi"], 4), 0.3)
n = by["nba_wm_yes"]
check("the NBA lane is ONE lane across versions, and its live record is all its trades (flat counted apart)",
      (n["live"]["won"], n["live"]["lost"], n["live"]["flat"]), (1, 1, 1))
check("a version change and a raise are notes in the fold, not a reset", ("Version 4 from Nov 8." in n["notes"], "First version, until Nov 4." in n["notes"],
      "Stake raised Nov 6." in by["sr_a1|soccer_u35"]["notes"]), (True, True, True))
check("its paper record adds the versions' Sandbox records", (n["paper"]["n"], n["paper"]["won"]), (9, 5))
check("live since the first trade, last bet the latest", (n["since"][:10], n["last"][:10]), ("2026-11-03", "2026-11-09"))

print("\ngroups and tiles")
check("a lane with no settled bet waits (open only, and no rows at all); the NO fade (back in the Sandbox 2026-11-28, no pair here) is no longer a waiting lane", sorted(l["key"] for l in m["waiting"]), ["momentum_k5", "waiting_pair|soccer_o25"])     # arg_dip is shown as Retired (DISPLAY_RETIRED, 2026-12-06); momentum_k5 switched on 2026-12-04, no trade yet
check("running lanes are the ones with a settled live bet", sorted(l["key"] for l in m["running"]),
      ["crypto_a|crypto_fav", "mls_x|soccer_p05", "nba_wm_yes", "sr_a1|soccer_u35"])
check("retired = the pulled lane + the retired own-state lane, with their final records",
      sorted((r["name"], r["live"]["won"], r["live"]["lost"]) for r in m["retired"]),
      sorted([(PO.PL.LANE_NAMES["o35_cheap_no"], 0, 1), (PO.plain(PO._pulled_name("old_rule|soccer_btts")), 1, 2)]))
t = m["tiles"]
check("the three tiles add up: running + retired = everything", (t["running"]["won"] + t["retired"]["won"], t["running"]["lost"] + t["retired"]["lost"]),
      (t["everything"]["won"], t["everything"]["lost"]))
check("everything's return is stake-weighted over both", round(t["everything"]["roi"], 4),
      round((t["running"]["num"] + t["retired"]["num"]) / (t["running"]["den"] + t["retired"]["den"]), 4))
check("groups: NBA, Soccer, Crypto · Econ · S&P", [PO.group_of(k) for k in ("nba_winmargin_v4|nba_wm", "sr_a1|soccer_u35", "crypto_a|crypto_fav", "econ_nc_yes|econ_daily", "finance_spx_nc_no|finance_daily")],
      ["NBA", "Soccer", "Crypto · Econ · S&P", "Crypto · Econ · S&P", "Crypto · Econ · S&P"])

print("\nthe html")
h = PO.tiles_html(m) + PO.section_html(m)
text = re.sub(r"<[^>]+>", " ", h)
check("three tiles", h.count('<div class="tile">'), 3)
check("the pulled-before-a-first-bet fold (2026-12-18) sits after the groups, apart from the counts, with the dated reason",
      (h.count('id="pulled-unplaced"'), "Pulled Dec 18" in text, "no live record" in text, h.rfind('id="pulled-unplaced"') > h.rfind("Retired lanes")), (1, True, True, True))
check("every group folds and so does every lane", (h.count('<details class="fold lanes"'), h.count('<details class="lane">') >= 8), (5, True))
check("waiting and retired groups are closed by default", ("Retired lanes" in h and '<details class="fold lanes"><summary><h3>Retired lanes' in h,
      '<details class="fold lanes"><summary><h3>Waiting for the first live bet' in h), (True, True))
check("no dollar amount, balance or stake size", ("$" in text, re.search(r"\bstake of\b|\bbalance\b", text, re.I) is not None), (False, False))
BAD = ("real" + " money", "the " + "bo" + "t", " pa" + "irs", "leads to" + " come", "reach" + "able")      # built in pieces: the copy audit scans this file too
check("none of the retired jargon or guarded phrases in the lanes copy", [w for w in BAD if w in text.lower()], [])
check("a raise reads as a date, never an amount", "Stake raised Nov 6." in text, True)

print("\nthe 2026-11-28 page fixes")
import datetime as _dt
_now = _dt.datetime(2026, 11, 28, 12, tzinfo=_dt.timezone.utc)
_h = PO.section_html(m, now=_now)
check("each group has a 'Too early' divider for lanes under 10 live bets, below the lanes with 10 or more", "Too early (under 10 live bets)" in _h, True)
_soc = _h[_h.find("<h3>Soccer</h3>"):]
_soc = _soc[:_soc.find("</details></details>")] if "</details></details>" in _soc else _soc
check("no lane with fewer than 10 settled bets sits above the divider (the fixture's lanes are all under 10)", _soc[:_soc.find("Too early")].count('<details class="lane">'), 0)
check("a running lane carries a 'last bet N days ago' tag", "last bet " in _h and "d ago" in _h, True)
check("a running lane's name is dated", " · from Nov " in _h, True)
check("the group head says it is the live record", "live record" in _h, True)
check("the tile says how many lanes are running and how many wait for a first bet", "running" in PO.tiles_html(m) and "waiting for a first bet" in PO.tiles_html(m), True)
import production as _P
check("an own-state pair is not judged by the standard claim feed (the Argentina dip's false 'cannot be published')",
      _P.pair_health("arg_goalless_dip_live|soccer_o05", [dict(logged="2026-11-27T10:00:00+00:00", sport="soccer_o05")], 0, {"arg_goalless_dip_live|soccer_o05": {}},
                     now=_dt.datetime(2026, 11, 28, tzinfo=_dt.timezone.utc), own_feed=True)[0], "ok")
check("while a standard pair with an unplaceable recent bet is still flagged",
      _P.pair_health("x|soccer_o05", [dict(logged="2026-11-27T10:00:00+00:00", sport="soccer_o05")], 0, {"x|soccer_o05": {}},
                     now=_dt.datetime(2026, 11, 28, tzinfo=_dt.timezone.utc))[0], "bad")

print("\nthe 2026-11-29 page fixes")
_today = "2026-11-30"
_rows = [dict(ko="2026-11-20T15:00", at="2026-11-20"), dict(ko="2026-12-01T19:30", at="2026-11-30", st="open")]
check("'last bet' is the day the order was placed, not a future kickoff", PO._span(_rows, today=_today)[1], "2026-11-30")
check("a row with no placed day and a future kickoff is never a 'last bet'", PO._span([dict(ko="2026-12-01T19:30")], today=_today)[1], None)
check("a past kickoff still counts when no placed day is recorded", PO._span([dict(ko="2026-11-20T15:00")], today=_today)[1], "2026-11-20T15:00")
check("the first kickoff is unchanged", PO._span(_rows, today=_today)[0], "2026-11-20T15:00")
check("a lane with no live bet yet is dated by the day it entered Production",
      PO.dated_name(dict(name="Team scores 2+ form rule", since=None, listed="2026-11-14T06:00:00+00:00")), "Team scores 2+ form rule · from Nov 14")
check("a lane with live bets is dated by its first bet", PO.dated_name(dict(name="X", since="2026-11-21T12:00", listed="2026-11-14T06:00:00+00:00")), "X · from Nov 21")
check("a waiting lane's name is dated by the day it entered Production (the Internationals lanes had none)",
      "Team scores 2+ form rule · from Nov 14" in PO._waiting_lane(dict(name="Team scores 2+ form rule", since=None, listed="2026-11-14T06:00:00+00:00",
                                                                         live=dict(open=0), paper={}, notes=[], rule="")), True)
import sandbox_sources as _S
check("the crypto No 70-80 rule says it moved to Production", "moved to Production 2026-10-20" in _S.SOURCES["crypto_fav_band_below"]["note"].split(". ")[0], True)

print("\nApproved, going live (2026-11-30)")
_reg = [dict(key="a|x", name="Lane A", venue="Kalshi", stake="small", waiting_on="the switch", record="3-0, +20.0% after fees"),
        dict(key="b|y", name="Lane B", venue="Polymarket US", stake="small", waiting_on="Olu's review")]
_empty = dict(running=[], waiting=[], retired=[], tiles=dict())
check("a registry lane that is not in the live list shows in the section", [r["key"] for r in PO.approved_rows(_empty, _reg)], ["a|x", "b|y"])
check("a lane running now leaves the section", [r["key"] for r in PO.approved_rows(dict(_empty, running=[dict(key="a|x")]), _reg)], ["b|y"])
check("a lane waiting for its first bet leaves it too", [r["key"] for r in PO.approved_rows(dict(_empty, waiting=[dict(key="b|y")]), _reg)], ["a|x"])
check("a lane in both lists is never shown twice", PO.approved_rows(dict(_empty, running=[dict(key="a|x")], waiting=[dict(key="b|y")]), _reg), [])
_h2 = PO.section_html(dict(_empty), approved=_reg)
check("the section is first and names each approved lane with venue, what it waits on and the record",
      ("Approved, going live" in _h2 and "Lane A" in _h2 and "Polymarket US" in _h2 and "Waiting on: the switch" in _h2 and "3-0, +20.0% after fees" in _h2), True)
check("it counts the lanes apart from running and waiting", "2 lanes approved, not betting yet (not counted as running or waiting for a first bet)" in _h2, True)
check("no section when nothing is approved", "Approved, going live" in PO.section_html(dict(_empty), approved=[]), False)
_h3 = PO.section_html(dict(_empty, running=[dict(key="a|x", name="Lane A", group="Soccer", rows=[], live=dict(n=0, open=0, flat=0, won=0, lost=0, roi=None), paper=None,
                                                     since=None, last=None, notes=[], rule="", market="", own=False, clv=None)]), approved=_reg)
check("a lane in the live list is absent from the approved section", 'data-key="a|x"' in _h3, False)
import tempfile, json as _json, os as _os
_f = _os.path.join(tempfile.mkdtemp(), "approved.json")
open(_f, "w").write(_json.dumps({"lanes": _reg + [dict(name="no key")]}))
check("the registry loads from a file; a row with no key is ignored", [r["key"] for r in PO.load_approved(_f)], ["a|x", "b|y"])
check("a missing file is an empty registry", PO.load_approved(_os.path.join(_os.path.dirname(_f), "nope.json")), [])
_real = PO.load_approved()
check("the shipped registry carries the two approved lanes (Dec 29: Safe Stakes multis retired, its approval ended; Dec 10: Club 82 Team 2+ v2 value retired, its approval ended; the NBA 2H over control left on Dec 6, back in the Sandbox; Dec 3: two African qualifier rules and Club 82; Dec 4: Momentum Kalshi 5 went live and left it), each with the fields the row needs",
      ([r["key"] for r in _real], all(r.get("venue") and r.get("waiting_on") for r in _real)),
      (["afq_u35_80|soccer_u35_intl", "afq_dog_score|soccer_team1_intl"], True))      # Safe Stakes multis left it 2026-12-29 (retired; see data/approved_lanes.json "ended")

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
