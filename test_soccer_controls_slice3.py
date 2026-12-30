#!/usr/bin/env python3
"""Soccer controls, slice 3 (2026-12-10, Olu: a control on every dash). Late Over Calm, Eredivisie draw maker and the Argentina goalless dip show the control
their own module already kept (baseline / taker on every match / held to settlement); T7 gets an every-team control that starts on 2026-12-11."""
import datetime as dt
import re

import soccer_build
import soccer_index as SI
import soccer_team_rules as TR
import sport_page as SP

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


cells = {}
orig = SP.rule_row


def rr(sp, d, row, now, scoped, ev_list=(), lean=False):
    if not lean:
        cells[row["name"]] = (re.sub(r"<[^>]+>", "", SI.control_cell(row)), row.get("controls"))
    return orig(sp, d, row, now, scoped, ev_list, lean)


SP.rule_row = rr
try:
    soccer_build.build()
finally:
    SP.rule_row = orig
print("rows that kept their own control")
for n in ("ere_draw_maker", "arg_goalless_dip"):      # Late Over Calm retired 2026-12-18
    check(f"{n}: a record in the control cell, not a dash", bool(re.match(r"^\d+–\d+ · [−+]\d", cells[n][0])), True)
print("T7's every-team control")
check("st_t7 is retired 2026-12-18: no running row (test_soccer_retire_dec18.py)", "st_t7" in cells, False)
f = dict(league="MLS", home="A", away="B", kickoff="2026-12-12T00:00:00Z")
ev = dict(event_ticker="KXMLSTEAMTOTAL-26DEC12AB", markets=[dict(ticker="KXMLSTEAMTOTAL-26DEC12AB-A3", status="active", title="A: over 2.5 goals", yes_sub_title="A over 2.5 goals", yes_bid_dollars="0.30", yes_ask_dollars="0.34", no_bid_dollars="0.66", no_ask_dollars="0.70"),
                                                           dict(ticker="KXMLSTEAMTOTAL-26DEC12AB-B3", status="active", title="B: over 2.5 goals", yes_sub_title="B over 2.5 goals", yes_bid_dollars="0.20", yes_ask_dollars="0.24", no_bid_dollars="0.76", no_ask_dollars="0.80")])
before, after = dt.datetime(2026, 12, 10, 20, tzinfo=UTC), dt.datetime(2026, 12, 11, 20, tzinfo=UTC)
check("no control entry before Dec 11", TR.control_picks(f, ev, before), [])
got = TR.control_picks(f, ev, after)
check("both teams, the NO at one minus the bid, no label test", sorted((p["team_side"], p["price"], p["side"], p["rule"]) for p in got), [("away", 0.8, "no", "X-T7"), ("home", 0.7, "no", "X-T7")])
f2 = dict(f, league="Serie A")
check("a league T7 does not cover is not read", TR.control_picks(f2, ev, after), [])
check("the control is not a rule", ("X-T7" in TR.RULES, "X-T7" in TR.LANES), (False, False))
print("header counts unchanged")
check("Production + Sandbox lanes in total (a move between the two does not change it)", soccer_build.LAST_COUNT["production"] + soccer_build.LAST_COUNT["sandbox"], 31)      # 31 after the 2026-12-29 retirements (33 with the BTTS lanes)      # 21 after the 2026-12-18 retirements
print("\nFAILS:", FAILS)
raise SystemExit(1 if FAILS else 0)
