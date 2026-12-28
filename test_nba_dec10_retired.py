#!/usr/bin/env python3
"""2026-12-10 (Olu via the coordinator: "retire the ones with over 10 entries and are negative"): 2Q under · filtered, 2Q under · filtered ·
cushion and the 1H, 2Q and 4Q every-game fades retire with their final records. No new entries from Dec 10; the filtered fades keep a frozen
every-game fade as their comparison; the every-game baselines and 2Q under · filtered · value keep running. Offline."""
import sys

import nba_index as NI
import nba_qlines as Q
import nba_qlines_build as B2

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
check("2Q under filtered, cushion and value log Dec 9, not Dec 10", (n(u2), n(u2c), n(u2v)), (1, 1, 1))
check("the 2Q, 4Q, 1H every-game fades log Dec 9, not Dec 10; the 1Q fade and every control log both",
      [n(f) for f in fades] + [n(Q.fade_lane(Q.lane("1Q", "over", True)))] + [n(Q.lane(s, "over", True)) for s in ("2Q", "4Q", "1H")], [1, 1, 1, 2, 2, 2, 2])

print("\nthen eight more, retired early on review (under 10 settled, negative after fees)")
early = [Q.lane("3Q", "under"), u2v, Q.lane("2H", "over"), "qlines_2Q_under_cheap", Q.lane("1H", "under"), Q.lane_v2("3Q", "under", "cushion"),
         Q.fade_lane(Q.lane("4Q", "under")), Q.lane_v2("1H", "under", "cushion")]
rows.update({r["name"]: r for r in NI.cheap_rows(st)})
check("each is retired with the early-review reason and its settled count", [(rows[x]["v"], f"Retired 2026-12-10 at {Q.DEC10_EARLY_AT[x]} settled, negative "
      "after fees, retired early on review" in rows[x]["gone"]) for x in early], [("retired", True)] * 8)
check("the counts Olu saw", [Q.DEC10_EARLY_AT[x] for x in early], [9, 8, 8, 7, 7, 6, 6, 5])
check("names unchanged", [rows[x]["label"] for x in early], ["3Q under · filtered", "2Q under · filtered · value", "2H over · filtered",
      "2Q under · every game · under 80c", "1H under · filtered", "3Q under · filtered · cushion", "Fade · 4Q under · filtered", "1H under · filtered · cushion"])
b2 = dict(base, id="b2q", rule=Q.lane("2Q", "under", True), price=0.70)
check("the 2Q under 80c lane takes no row from Dec 10", (bool(Q.cheap_row(b2, "2026-12-09")), Q.cheap_row(b2, "2026-12-10")), (True, None))
st3 = {"rules": {k: {"picks": []} for k in Q.ALL_LANES + Q.V2_LANES + Q.FADE_LANES + Q.CHEAP_LANES}}
for night in ("2026-12-09", "2026-12-10"):
    Q._place(st3, dict(base, id=f"u4{night}", rule=Q.lane("4Q", "under"), section="4Q", night=night), night, [])
check("the 4Q under fade logs Dec 9, not Dec 10", len(st3["rules"][Q.fade_lane(Q.lane("4Q", "under"))]["picks"]), 1)

print("\nthen three more on 2026-12-11 (10+ settled, negative after fees)")
d11 = [Q.fade_lane(Q.lane("1H", "over")), Q.fade_lane(Q.lane_v2("1H", "over", "value")), Q.lane_v2("2H", "over", "cushion")]
check("retired with the dated reason, names unchanged", [(rows[x]["v"], rows[x]["label"], f"Retired 2026-12-11, decided at {Q.DEC11_DECIDED_AT[x]} settled"
      in rows[x]["gone"]) for x in d11], [("retired", "Fade · 1H over · filtered", True), ("retired", "Fade · 1H over · filtered · value", True),
      ("retired", "2H over · filtered · cushion", True)])
check("the two fades keep their every-game fade frozen at its Dec 10 retirement", [rows[x]["control"]["label"] for x in d11[:2]],
      ["every game fade · frozen at its 2026-12-10 retirement"] * 2)
check("2H over · filtered · value ran on until Dec 28 (Fade · 1H over · filtered · cushion ran on until its own Dec 18 retirement)",
      [rows[x]["v"] != "retired" for x in (Q.fade_lane(Q.lane_v2("1H", "over", "cushion")), Q.lane_v2("2H", "over", "value"))], [False, False])
st4 = {"rules": {k: {"picks": []} for k in Q.ALL_LANES + Q.V2_LANES + Q.FADE_LANES + Q.CHEAP_LANES}}
for night in ("2026-12-10", "2026-12-11"):
    Q._place(st4, dict(base, id=f"h{night}", rule=Q.lane("1H", "over"), section="1H", direction="over", night=night), night, [])
    Q._place(st4, dict(base, id=f"c{night}", rule=Q.lane_v2("2H", "over", "cushion"), section="2H", direction="over", night=night), night, [])
check("no new entries from Dec 11", (len(st4["rules"][d11[0]]["picks"]), len(st4["rules"][d11[2]]["picks"])), (1, 1))
check("the 2H over cushion control stops on Dec 11", all(p.get("night", "") < "2026-12-11" for p in
      __import__("nba_qlines_build").control_picks(st, "2H", "over", "cushion")), True)

print("\nthen the 1Q under 60c lane on 2026-12-12 (13 settled, negative after fees)")
cr = {r["name"]: r for r in NI.cheap_rows(st)}
c1 = cr["qlines_1Q_under_cheap"]
check("retired with the dated reason, name unchanged", (c1["v"], c1["label"], "Retired 2026-12-12, decided at 13 settled, negative after fees" in c1["gone"]),
      ("retired", "1Q under · every game · under 60c", True))
b1 = dict(base, id="b1q", rule=Q.lane("1Q", "under", True), section="1Q", price=0.50)
check("no row from Dec 12; the 1H under 60c lane still takes one", (bool(Q.cheap_row(b1, "2026-12-11")), Q.cheap_row(b1, "2026-12-12"),
      bool(Q.cheap_row(dict(b1, section="1H", rule=Q.lane("1H", "under", True)), "2026-12-12"))), (True, None, True))
check("its control stops on Dec 12; the 1H under 60c lane (retired Dec 18) and 1Q under · control",
      (c1["control"]["n"] == B2.live_stats([p for p in B2.live(B2._picks(st, Q.lane("1Q", "under", True))) if "2026-12-05" <= p.get("night", "") < "2026-12-12"])["n"],
       cr["qlines_1H_under_cheap"]["v"] != "retired", rows[Q.lane("1Q", "under", True)]["v"] != "retired"), (True, False, True))

print("\nwhat stays")
ctl = [Q.lane(s, d, True) for s in Q.SECTIONS for d in Q.DIRS if Q.lane(s, d, True) in rows]
check("the plain every-game baselines still run", [rows[x]["v"] != "retired" for x in ctl], [True] * len(ctl))
check("a filtered fade on a retired line keeps its comparison, marked frozen",
      rows[Q.fade_lane(Q.lane_v2("2Q", "over", "cushion"))]["control"]["label"], "every game fade · frozen at its 2026-12-10 retirement")
check("the retired 2Q under rules' control stops on Dec 10 too", all(p.get("night", "") < "2026-12-10" for p in
      __import__("nba_qlines_build").control_picks(st, "2Q", "under", "v1")), True)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
