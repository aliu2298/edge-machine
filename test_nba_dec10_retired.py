#!/usr/bin/env python3
"""2026-12-10 (Olu via the coordinator: "retire the ones with over 10 entries and are negative"): 2Q under · filtered, 2Q under · filtered ·
cushion and the 1H, 2Q and 4Q every-game fades retire with their final records. No new entries from Dec 10; the filtered fades keep a frozen
every-game fade as their comparison; the every-game baselines and 2Q under · filtered · value keep running. Offline."""
import sys

import nba_index as NI
import nba_qlines as Q

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


u2, u2c, u2v = Q.lane("2Q", "under"), Q.lane_v2("2Q", "under", "cushion"), Q.lane_v2("2Q", "under", "value")
fades = [Q.fade_lane(Q.lane(s, "over", True)) for s in ("2Q", "4Q", "1H")]
st = Q.load()
rows = {r["name"]: r for r in NI.rows(st) + NI.fade_rows(st) + NI.control_rows(st)}

print("the five retire")
check("each is a retired row with its dated reason", [(rows[x]["v"], "Retired 2026-12-10, decided at" in (rows[x]["gone"] or "")) for x in [u2, u2c] + fades],
      [("retired", True)] * 5)
check("decided at the settled count Olu saw", [Q.DEC10_DECIDED_AT[x] for x in [u2, u2c] + fades], [18, 15, 19, 15, 20])
check("names unchanged", [rows[x]["label"] for x in [u2, u2c] + fades],
      ["2Q under · filtered", "2Q under · filtered · cushion", "Fade · 2Q over · control", "Fade · 4Q over · control", "Fade · 1H over · control"])

print("\nno new entries from Dec 10")
g = dict(tip=None, home="AAA", away="BBB", id="g1")
st2 = Q.new_state() if hasattr(Q, "new_state") else {"rules": {k: {"picks": []} for k in Q.ALL_LANES + Q.V2_LANES + Q.FADE_LANES + Q.CHEAP_LANES}}
base = dict(ticker="T", section="2Q", direction="under", rung=50.5, bid=0.3, ask=0.32, price=0.7, no_ask=None, status="open", game="g1")
for night in ("2026-12-09", "2026-12-10"):
    for rule in (u2, u2c, u2v):
        Q._place(st2, dict(base, id=f"{rule}:{night}", rule=rule, night=night), night, [])
    for s in ("2Q", "4Q", "1H", "1Q"):
        blind = dict(base, id=f"b{s}{night}", rule=Q.lane(s, "over", True), section=s, direction="over", night=night)
        Q._place(st2, blind, night, [])
n = lambda k: len(st2["rules"][k]["picks"])                     # noqa: E731
check("2Q under filtered and cushion log Dec 9, not Dec 10; value logs both", (n(u2), n(u2c), n(u2v)), (1, 1, 2))
check("the 2Q, 4Q, 1H every-game fades log Dec 9, not Dec 10; the 1Q fade and every control log both",
      [n(f) for f in fades] + [n(Q.fade_lane(Q.lane("1Q", "over", True)))] + [n(Q.lane(s, "over", True)) for s in ("2Q", "4Q", "1H")], [1, 1, 1, 2, 2, 2, 2])

print("\nwhat stays")
check("the every-game baselines and 2Q under · filtered · value still run", [rows[x]["v"] != "retired" for x in
      [Q.lane(s, d, True) for s in Q.SECTIONS for d in Q.DIRS if Q.lane(s, d, True) in rows] + [u2v]], [True] * (len([1 for s in Q.SECTIONS for d in Q.DIRS if Q.lane(s, d, True) in rows]) + 1))
check("a filtered fade on a retired line keeps its comparison, marked frozen",
      rows[Q.fade_lane(Q.lane_v2("2Q", "over", "cushion"))]["control"]["label"], "every game fade · frozen at its 2026-12-10 retirement")
check("the retired 2Q under rules' control stops on Dec 10 too", all(p.get("night", "") < "2026-12-10" for p in
      __import__("nba_qlines_build").control_picks(st, "2Q", "under", "v1")), True)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
