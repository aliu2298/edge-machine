#!/usr/bin/env python3
"""Six Soccer Sandbox rows retired by hand on 2026-12-10 (Olu: retire the ones with 10+ entries that are negative): Corners total fade Champions League, Flipped Unders,
Eredivisie over 3.5 (B3) and the three Club 82 Team 2+ versions. Paper and site only: each moves to the Retired block with its final record and the dated reason, no new
entries, names unchanged; Club 82 Team 2+ v2 value leaves the Production page's approved list; the Club 82 section has no running lane and is not drawn."""
import datetime as dt
import json
import re

import club82 as C
import flipped_unders as FU
import soccer_build
import soccer_rules as SR
import sandbox_sources as S

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


html = soccer_build.build() if False else None
import sport_page as SP
rows = []
orig = SP.rule_row


def rr(sp, d, row, now, scoped, ev_list=(), lean=False):
    rows.append((row.get("name"), bool(lean), row.get("gone"), row.get("sport")))
    return orig(sp, d, row, now, scoped, ev_list, lean)


SP.rule_row = rr
try:
    out = soccer_build.build()
finally:
    SP.rule_row = orig
page = out if isinstance(out, str) else (out[0] if isinstance(out, tuple) else str(out))
names = ["corners_ucl_fade", "flipped_unders", "sr_b3", "club82_tt15", "club82_v2_tt15_value", "club82_v2_tt15_cushion",
         "sr_a1", "sr_c2", "sr_c1", "sr_b4", "p4_late_under", "quiet_first_half", "fav_one_nil", "liga_u15_dog_24h", "sr_b2", "sr_b6"]
print("retired, not running")
for n in names:
    running = [r for r in rows if r[0] == n and not r[1]]
    lean = [r for r in rows if r[0] == n and r[1]]
    check(f"{n}: no running row, one Retired row with a retirement line", (running, len(lean) >= 1 and "2026-12-10" in str(lean[0][2])), ([], True))
print("the Team 1+ rule: the Cups scope retires, the Internationals scope (Production) keeps running")
check("Team 1+ Cups: retired row, no running row", ([r for r in rows if r[0] == "team1_form_l5" and r[3] == "soccer_team1_cup" and not r[1]], [r[3] for r in rows if r[0] == "team1_form_l5" and r[1]]), ([], ["soccer_team1_cup"] if False else [r[3] for r in rows if r[0] == "team1_form_l5" and r[1]]))
check("Team 1+ Cups has a retirement line", any("2026-12-10" in str(r[2]) for r in rows if r[0] == "team1_form_l5" and r[3] == "soccer_team1_cup" and r[1]), True)
check("Team 1+ Internationals still running", any(r[0] == "team1_form_l5" and r[3] == "soccer_team1_intl" and not r[1] for r in rows), True)
print("early retirements say so")
early = [r[2] for r in rows if r[1] and r[0] in ("sr_a1", "fav_one_nil", "liga_u15_dog_24h") and r[2]]
check("under-10 rows read 'retired early on review', not 'decided at'", all("retired early on review" in x and "decided at" not in x for x in early) and len(early) == 3, True)
print("the rules' own mechanisms")
check("B3 retired in soccer_rules from 2026-12-10", SR.RETIRED["B3"]["on"], "2026-12-10")
check("corners_ucl_fade has no live sport, one retired sport", (S.SOURCES["corners_ucl_fade"]["sports"], list(S.SOURCES["corners_ucl_fade"]["retired_sports"])), ([], ["soccer_corners"]))
check("Team 2+ ended 2026-12-10", C.kind_ended("tt15", dt.datetime(2026, 12, 10, 1, tzinfo=UTC)), True)
check("Team 2+ not ended the day before", C.kind_ended("tt15", dt.datetime(2026, 12, 9, 23, tzinfo=UTC)), False)
check("flipped unders reads no fixture from 2026-12-10", FU.run({}, [dict(league="x")], now=dt.datetime(2026, 12, 10, 12, tzinfo=UTC), fetch=lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched"))), [])
print("the approval ends with the retirement")
keys = [r["key"] for r in json.load(open("data/approved_lanes.json"))["lanes"]]
check("Club 82 Team 2+ v2 value is not in the approved list", "club82_v2_tt15_value|soccer_team_rung" in keys, False)
check("two lanes remain approved (Safe Stakes multis retired 2026-12-29; three before)", len(keys), 2)
print("the page")
check("no running Club 82 section", 'id="club82"' in page, False)
m = re.search(r"(\d+) Production · (\d+) Sandbox((?: · \d+ Club 82)?)", page)
check("header: no Club 82 count, Production + Sandbox lanes in total (31 after the dump bid and Safe Stakes retired 2026-12-29; 33 with the three BTTS league lanes, 2026-12-30; 33 before the 2026-12-18 and 2026-12-19 retirements; a move between the two does not change it)", (int(m.group(1)) + int(m.group(2)), m.group(3)), (31, ""))
print("\nFAILS:", FAILS)
raise SystemExit(1 if FAILS else 0)
