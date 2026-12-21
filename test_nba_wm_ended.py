#!/usr/bin/env python3
"""The NBA win margin YES split and NO fade went back to the Sandbox on 2026-11-28 (Olu): no Production pair, the feeds name no match, the Rules rows are Sandbox rows,
the promotion gate no longer lists them, and the live fills stay on the Production page as history (production_live.ENDED_LANES)."""
import datetime as dt

import nba_page
import nba_wm_production as P
import production_live as PL
import promotion_gate

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


check("ended on 2026-11-28", P.ENDED_ON, "2026-11-28")
check("no Production pair, whatever the versions", (P.pairs(), P.pairs({"since": "2026-11-04"}, {"since": "2026-11-08"})), ({}, {}))
yes, no = P.feeds(dt.datetime(2026, 11, 29, tzinfo=dt.timezone.utc), fetch=lambda *a, **k: {})
check("both feeds are valid and name no match", (yes["leads"], no["leads"], bool(yes["updated_at"])), ([], [], True))
rows = nba_page.rows({"lanes": {}}, {"entries": []}, {}, None)
check("the two lanes' Rules rows are Sandbox rows with no pair", [(r["name"], r["prod"], r["pair"]) for r in rows[:2]],
      [("nba_winmargin_live", False, None), ("nba_wm_nofade", False, None)])
check("the promotion gate no longer lists them", [k for k in promotion_gate.production_lanes("2026-11-29") if k in ("nba_winmargin_live", "nba_wm_nofade")], [])
check("their live fills are marked back in the Sandbox", (PL.ENDED_LANES["nba_wm_yes"], PL.ENDED_LANES["nba_wm_nofade"]), ("Nov 28", "Nov 28"))
import json
import production_overview as PO
_blob = {"pairs": {"challenger_won_here|tennis": {"orders": [dict(id="x", st="lost", ret=-1.0, ko="2026-11-25T01:00", w=1)], "entered": 1}},
         "lanes": {"nba_wm_yes": [], "nba_wm_nofade": [], "arg_dip": [], "o35_cheap_no": [], "top5_dip": []}, "pulled": {}}
check("neither NBA lane is a running or waiting lane any more (no Production pair)", sorted(l["key"] for l in PO.build(_blob, {})["running"] + PO.build(_blob, {})["waiting"]), ["momentum_k5", "sp_sweep"])     # arg_dip is shown as Retired (2026-12-06); momentum_k5: own-state, switched on 2026-12-04
check("the Challenger pair's fills are a Retired line though its feed still names the pair", [r["key"] for r in PO.build(_blob, {})["retired"]], ["challenger_won_here|tennis"])
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
raise SystemExit(1 if FAILS else 0)
