#!/usr/bin/env python3
"""2026-12-18 (Olu via the coordinator: "yes retire those eight"): six NBA lanes at 10+ settled and below zero after fees retire with their final
records and a dated reason. No new entries from Dec 18; their controls stop that night; the every-game controls, 1H under · control, the
Production listings and NBA Spotter · hold keep running. Offline."""
import sys

import nba_index as NI
import nba_qlines as Q
import nba_spotter as S
import nba_wm_no85_1h as NO85

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


c1h, fcu = "qlines_1H_under_cheap", Q.fade_lane(Q.lane_v2("1H", "over", "cushion"))
v4v, v4c = Q.lane_v2("4Q", "over", "value"), Q.lane_v2("4Q", "over", "cushion")
four = [c1h, fcu, v4v, v4c]
st = Q.load()
rows = {r["name"]: r for r in NI.rows(st) + NI.fade_rows(st) + NI.control_rows(st) + NI.cheap_rows(st)}

print("the four Club 90 rows retire")
check("each is retired with its dated reason", [(rows[x]["v"], f"Retired 2026-12-18, decided at {Q.DEC18_DECIDED_AT[x]} settled, negative after fees. "
      "Its record is kept; no new entries." == rows[x]["gone"]) for x in four], [("retired", True)] * 4)
check("decided at the settled count Olu saw", [Q.DEC18_DECIDED_AT[x] for x in four], [10, 15, 16, 15])
check("names unchanged", [rows[x]["label"] for x in four],
      ["1H under · every game · under 60c", "Fade · 1H over · filtered · cushion", "4Q over · filtered · value", "4Q over · filtered · cushion"])
check("the every-game controls and 1H under · control keep running",
      [rows[Q.lane(s, d, True)]["v"] != "retired" for s, d in (("1H", "under"), ("4Q", "over"), ("1H", "over"))], [True, True, True])
check("Fade 1H over · filtered · value (retired Dec 11) keeps its own date", Q.LATE_ON[Q.fade_lane(Q.lane_v2("1H", "over", "value"))], "2026-12-11")

print("\nno new entries from Dec 18")
base = dict(ticker="T", section="4Q", direction="over", rung=50.5, bid=0.3, ask=0.32, price=0.7, no_ask=None, status="open", game="g1")
st2 = {"rules": {k: {"picks": []} for k in Q.ALL_LANES + Q.V2_LANES + Q.FADE_LANES + Q.CHEAP_LANES}}
for night in ("2026-12-17", "2026-12-18"):
    for rule in (v4v, v4c, Q.lane("4Q", "over", True)):
        Q._place(st2, dict(base, id=f"{rule}:{night}", rule=rule, night=night), night, [])
n = lambda k: len(st2["rules"][k]["picks"])                     # noqa: E731
check("4Q over value and cushion log Dec 17, not Dec 18; the 4Q over control logs both", (n(v4v), n(v4c), n(Q.lane("4Q", "over", True))), (1, 1, 2))
b1 = dict(base, id="b1h", rule=Q.lane("1H", "under", True), section="1H", direction="under", price=0.55)
check("the 1H under 60c lane takes no row from Dec 18", (bool(Q.cheap_row(b1, "2026-12-17")), Q.cheap_row(b1, "2026-12-18")), (True, None))
check("the retired filtered fade is skipped from Dec 18", (fcu in Q.FADE_RETIRED, Q.LATE_ON[fcu]), (True, "2026-12-18"))

print("\nNBA Spotter · hold · threes · gap under 10")
sp = S.load()
check("retired on Dec 18; fade rebounds keeps running (hold retired later, 2026-12-26)", (S.RETIRED.get("spotter_hold_threes"), S.running("spotter_hold"), S.running("spotter_fade_reb")),
      ("2026-12-18", False, True))
# The final count is not pinned: picks entered before the retirement went live (the Dec 18 slate, logged at 22:45Z) still settle into it.
check("its line carries the dated reason", S.retired_line(sp, "spotter_hold_threes").startswith(
      "Retired 2026-12-18, decided at 46 settled, negative after fees; its record is kept, no new entries. Final record "), True)
check("nothing is logged for it after the Dec 18 slate", max(p["night"] for p in sp["rules"]["spotter_hold_threes"]["picks"]) <= "2026-12-18", True)

print("\nNBA margin NO · first hour 85% · Nov 30 rules")
a, b, nights = NO85.summary()
check("its record stops before Dec 18, lane and blind set", all(x < "2026-12-18" for x in nights), True)
check("no Sandbox index section once retired", NO85.index_html(), "")
check("the reason names the blind set", NO85.RETIRED_WHY.startswith("Retired 2026-12-18, decided at 15 settled, negative after fees.") and "blind set" in NO85.RETIRED_WHY, True)

print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall ok")
sys.exit(1 if FAILS else 0)
