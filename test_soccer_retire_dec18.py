#!/usr/bin/env python3
"""Late Over Calm and T7 retired by hand on 2026-12-18 (Olu: 10+ settled and negative after fees): each moves to the Retired block with its final record and the dated reason,
no new entries, names unchanged; T7's every-team control stops with it. Paper and site only."""
import datetime as dt
import re

import soccer_build
import soccer_lanes as SL
import soccer_p4_lanes as P4
import soccer_team_rules as TR
import sport_page as SP

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


rows = []
orig = SP.rule_row


def rr(sp, d, row, now, scoped, ev_list=(), lean=False):
    rows.append((row.get("name"), bool(lean), row.get("gone")))
    return orig(sp, d, row, now, scoped, ev_list, lean)


SP.rule_row = rr
try:
    soccer_build.build()
finally:
    SP.rule_row = orig
print("retired, not running")
for n in ("p4_late_over", "st_t7"):
    run = [r for r in rows if r[0] == n and not r[1]]
    ret = [r for r in rows if r[0] == n and r[1]]
    check(f"{n}: no running row, a Retired row dated 2026-12-18 with the final record", (run, bool(ret) and "2026-12-18" in str(ret[0][2]) and "negative after fees" in str(ret[0][2])), ([], True))
print("the mechanisms")
check("Late Over Calm's record ends with the last day read, 2026-12-17", (P4.LANE_LAST_DAY["p4_late_over"], P4.LANE_LAST_DAY["p4_late_over_all"]), ("2026-12-17", "2026-12-17"))
check("T7 retired from 2026-12-18 (Eastern), not the day before", (TR.retired("T7", dt.datetime(2026, 12, 18, 12, tzinfo=UTC)), TR.retired("T7", dt.datetime(2026, 12, 17, 12, tzinfo=UTC))), (True, False))
f = dict(league="MLS", home="A", away="B", kickoff="2026-12-19T00:00:00Z")
ev = dict(event_ticker="KXMLSTEAMTOTAL-26DEC19AB", markets=[dict(ticker="KXMLSTEAMTOTAL-26DEC19AB-A3", status="active", title="A: over 2.5 goals", yes_sub_title="A over 2.5 goals", yes_bid_dollars="0.30", yes_ask_dollars="0.34")])
check("T7's every-team control reads nothing once T7 is retired", TR.control_picks(f, ev, dt.datetime(2026, 12, 19, 12, tzinfo=UTC)), [])
print("the page")
page = soccer_build.build()
m = re.search(r"<h2>Rules</h2><span class=\"sm mut\">(\d+) Production · (\d+) Sandbox", page)
check("header: Production + Sandbox lanes in total (31 after the dump bid and Safe Stakes retired 2026-12-29, 33 with the three BTTS league lanes, 30 after Eredivisie draw band v2 on 2026-12-19; a move between the two does not change it)", int(m.group(1)) + int(m.group(2)), 31)
print("\nFAILS:", FAILS)
raise SystemExit(1 if FAILS else 0)
