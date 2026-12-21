#!/usr/bin/env python3
"""Three more lanes back to the Sandbox on 2026-11-28 (Olu): the tennis Challenger underdog who has won here, the Champions League corners total fade, and the
O+D+ v O+D+ team 3+ goals NO (T7). Paper keeps running; the Production list and pairs no longer name them; a stale stage file still reads them as Sandbox."""
import json
import os
import tempfile

import challenger_production as CHP
import production as P
import sandbox_track as T
import soccer_team_rules_production as TRP

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


K = "corners_ucl_fade|soccer_corners"
check("the corners fade is off the live list; its removal is dated 2026-11-28 and keeps the record", (K in T.PAIR_OVERRIDES, T.PAIR_REMOVALS[K]), (False, dict(removed_on="2026-11-28", keep_record=True)))
check("T7 is out of the team rules adapter's pairs and listed as pulled", ("T7" in TRP.PAIRS, TRP.T7_PULLED, "st_t7|soccer_team3" in TRP.pairs()), (False, ("2026-10-28", "2026-11-28"), False))
check("the Challenger lane has no Production pair (its feed is still written, to grade what is held)", (CHP.ENDED_ON, CHP.pairs(), CHP.PAIR in CHP._feed_pairs()), ("2026-11-28", {}, True))
st_in = {"pairs": {"x": 1}}
check("its page inputs leave the stage and feed alone", CHP.page_inputs({"quotes": []}, st_in, {"leads": {}, "pairs": {}}, {"quotes": {}})[1], st_in)
stale = {"pairs": {K: dict(stage="production", promoted_at="2026-11-08T00:00:00+00:00", entry_since="2026-11-08T00:00:00+00:00", by_hand="2026-11-08")}, "events": []}
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "stages.json")
    json.dump(stale, open(path, "w"))
    st = T.load_stages(path)
    check("read with a stale stage file, the corners fade is a Sandbox pair on the removal day, record kept",
          (st["pairs"][K]["stage"], st["pairs"][K]["demoted_at"][:10], K in P.production_pairs(st)), ("sandbox", "2026-11-28", False))
M = "mls_fade_home|soccer_p05"
check("MLS fade the home side went back 2026-11-28: off the live list, removal dated then, record kept", (M in T.PAIR_OVERRIDES, T.PAIR_REMOVALS[M]), (False, dict(removed_on="2026-11-28", keep_record=True)))
stale_m = {"pairs": {M: dict(stage="production", promoted_at="2026-10-16T00:00:00+00:00", entry_since="2026-10-16T00:00:00+00:00", by_hand="2026-10-16")}, "events": []}
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "stages.json")
    json.dump(stale_m, open(path, "w"))
    st = T.load_stages(path)
    check("read with a stale stage file, the MLS fade is a Sandbox pair on the removal day", (st["pairs"][M]["stage"], st["pairs"][M]["demoted_at"][:10], M in P.production_pairs(st)), ("sandbox", "2026-11-28", False))
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
raise SystemExit(1 if FAILS else 0)
