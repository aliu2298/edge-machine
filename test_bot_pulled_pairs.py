"""No pair the follower refuses by name may sit in Production here (2026-11-30): a pulled pair is never running or waiting.

team2_form_l10|soccer_team2_intl was pulled on 2026-11-16 but its listing stayed in PAIR_OVERRIDES, so the tracker never demoted it and the
Production page listed it under "waiting for the first live bet" while the follower refused it by name.
"""
import sys

import bot_pulled_pairs as BP
import promotion_gate as G
import sandbox_track as T

FAILS = []


def ok(cond, why):
    print(("  ok   " if cond else "  FAIL ") + why)
    if not cond:
        FAILS.append(why)


def listed(key):
    """True when the code lists the pair in Production today: a listing not followed by a later removal (the relisting rule)."""
    o = T.PAIR_OVERRIDES.get(key)
    gone = T.PAIR_REMOVALS.get(key)
    return bool(o and o.get("moved_on") and not (gone and gone.get("removed_on", "") >= o["moved_on"]))


print("a pair the follower refuses by name is not listed in Production")
ok(len(set(BP.PULLED_PAIRS)) == len(BP.PULLED_PAIRS), "the mirror has no duplicate")
bad = [k for k in BP.PULLED_PAIRS if listed(k)]
ok(not bad, f"no follower-pulled pair is listed in Production (listed: {bad})")
# The tracker only demotes a pair that is NOT in PAIR_OVERRIDES (sandbox_track.evaluate_stages): a pulled pair with a leftover listing is never demoted.
left = [k for k in BP.PULLED_PAIRS if k in T.PAIR_OVERRIDES and k in T.PAIR_REMOVALS
        and T.PAIR_REMOVALS[k].get("removed_on", "") >= T.PAIR_OVERRIDES[k].get("moved_on", "")]
ok(not left, f"no follower-pulled pair keeps a stale listing beside its removal (stale: {left})")
lanes = G.production_lanes()
ok(not [k for k in BP.PULLED_PAIRS if k in lanes], "promotion_gate.production_lanes() names none of them")
ok("team2_form_l10|soccer_team2_intl" in BP.PULLED_PAIRS and "team2_form_l10|soccer_team2_intl" not in T.PAIR_OVERRIDES,
   "team 2+ form, Internationals: pulled and no longer listed")

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
