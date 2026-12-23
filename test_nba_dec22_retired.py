#!/usr/bin/env python3
"""2026-12-22 (Olu via the coordinator: "Retire 1Q over"): Fade · 1Q over · filtered retires at 10 settled, below zero after fees. Only that lane:
its value sister (in Production), its cushion sister and the every-game 1Q fade keep logging. Offline."""
import sys

import nba_index as NI
import nba_qlines as Q
import nba_qlines_fade_1q_value_production as V1

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


plain_src, value_src, cushion_src, blind = Q.lane("1Q", "over"), Q.lane_v2("1Q", "over", "value"), Q.lane_v2("1Q", "over", "cushion"), Q.lane("1Q", "over", True)
plain, value, cushion, every = [Q.fade_lane(x) for x in (plain_src, value_src, cushion_src, blind)]
st = Q.load()
rows = {r["name"]: r for r in NI.fade_rows(st)}
r = rows[plain]
check("retired with its dated reason, name unchanged", (r["v"], r["label"], r["gone"]), ("retired", "Fade · 1Q over · filtered",
      "Retired 2026-12-22, decided at 10 settled, negative after fees. Its record is kept; no new entries."))
check("final record 2 won of 10, -21.2% after fees, nothing open", (r["a"]["won"], r["a"]["n"], round(r["a"]["roi_fee"] * 100, 1), r["open"]), (2, 10, -21.2, 0))
import nba_qlines_build as B
_before = B.live_stats([p for p in B._picks(st, every) if p.get("night", "") < "2026-12-22"])
check("its control stops on Dec 22; the value sister's runs on", ((r["control"]["won"], r["control"]["n"]), rows[value]["control"]["n"]),
      ((_before["won"], _before["n"]), B.live_stats(B._picks(st, every))["n"]))
check("value, cushion and the every-game fade keep running", [rows[x]["v"] != "retired" for x in (value, cushion, every)], [True] * 3)

base = dict(ticker="T", section="1Q", direction="over", rung=57.5, bid=0.3, ask=0.32, price=0.32, no_ask=None, status="open", game="g1")
st2 = {"rules": {k: {"picks": []} for k in Q.ALL_LANES + Q.V2_LANES + Q.FADE_LANES + Q.CHEAP_LANES}}
for night in ("2026-12-21", "2026-12-22", "2026-12-23"):
    for rule in (plain_src, value_src, cushion_src, blind):
        Q._place(st2, dict(base, id=f"{rule}:{night}", rule=rule, night=night), night, [])
check("the plain fade logs Dec 21 only; the other three log every night", [len(st2["rules"][x]["picks"]) for x in (plain, value, cushion, every)], [1, 3, 3, 3])
check("the value lane's Production pair is still listed", (V1.LANE, list(V1.pairs())), (value, [V1.PAIR]))
check("its note keeps the sister's record and says it is retired", "Its sister lane on the plain rung is 2 won of 10, -21%, and was retired on Dec 22." in V1.DISCLOSURE, True)

print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall ok")
sys.exit(1 if FAILS else 0)
