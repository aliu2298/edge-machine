#!/usr/bin/env python3
"""2026-12-28 (Olu: "yes, retire 2H over filtered value"): 2H over · filtered · value retires at 44 settled, behind its every-game control. Only that
lane: the every-game 2H over control and every other rule keep logging. Its paper record, control and final live record are kept. Offline."""
import sys

import nba_index as NI
import nba_qlines as Q
import nba_qlines_2h_over_value_production as OV
import nba_qlines_build as B
import nba_simple as NS
import production_live as PL

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


value, control = Q.lane_v2("2H", "over", "value"), Q.lane("2H", "over", True)
st = Q.load()
rows = {r["name"]: r for r in NI.rows(st)}
r = rows[value]
check("retired with its dated reason, name unchanged", (r["v"], r["label"], r["gone"]), ("retired", "2H over · filtered · value",
      "Retired 2026-12-28: worse than betting every game, negative after 44. Its record is kept; no new entries."))
check("final paper record 33–11, -1.9% after fees, nothing open", (r["a"]["won"], r["a"]["n"], round(r["a"]["roi_fee"] * 100, 1), r["open"]), (33, 44, -1.9, 0))
check("its control stops on Dec 28", (all(p["night"] < "2026-12-28" for p in B.control_picks(st, "2H", "over", "value")), r["control"]["won"], r["control"]["n"]), (True, 121, 149))
html = NS.retired_row_html(r)
check("the Retired row keeps the paper record, the control, the live record and the reason",
      [x in html for x in ("33–11", "121–28", "Final live record", "worse than betting every game, negative after 44")], [True] * 4)
_load, PL.load = PL.load, lambda *a: {"pulled": {OV.PAIR: [dict(st="lost", r=-1.0), dict(st="won", r=0.5), dict(st="open", r=None)]}}
check("the live record counts the settled live bets only", NI.final_live("2H", "over", "value"), "1–1 · −25.0% on 2 settled")
PL.load = _load
ctl = {x["name"]: x for x in NI.control_rows(st)}[control]
check("the every-game 2H over control is its own row and runs on", (ctl["label"], ctl["v"] != "retired", control in Q.RETIRED), ("2H over · control", True, False))
check("only this lane retired on Dec 28", [x for x, day in Q.LATE_ON.items() if day == "2026-12-28"], [value])

base = dict(ticker="T", section="2H", direction="over", rung=100.5, bid=0.7, ask=0.72, price=0.72, no_ask=None, status="open", game="g1")
st2 = {"rules": {k: {"picks": []} for k in Q.ALL_LANES + Q.V2_LANES + Q.FADE_LANES + Q.CHEAP_LANES}}
for night in ("2026-12-27", "2026-12-28", "2026-12-29"):
    for rule in (value, control):
        Q._place(st2, dict(base, id=f"{rule}:{night}", rule=rule, night=night), night, [])
check("the lane logs Dec 27 only, the control every night; no fade takes its picks", ([len(st2["rules"][x]["picks"]) for x in (value, control)], sum(len(x["picks"]) for x in st2["rules"].values())), ([1, 3], 4))
check("its Production pair stays off and its Retired line says the paper lane is retired", (OV.pairs(), "keeps running" in PL.HISTORY_NOTES[OV.PAIR], "retired on Dec 28" in PL.HISTORY_NOTES[OV.PAIR]), ({}, False, True))

print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall ok")
sys.exit(1 if FAILS else 0)
