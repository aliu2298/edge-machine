#!/usr/bin/env python3
"""Home's Soccer card and soccer.html say the same rule count (2026-12-01), and Production's pairs line says why it differs from the lanes count.

The card reads soccer_build.LAST_COUNT, the running set the Soccer page's tile and Rules list both use (retired out, Club 82 in)."""
import datetime
import re
import sys

import control_center as CC
import soccer_build

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


page = soccer_build.build()
tile = re.search(r'<div class="tile"><b>(\d+)</b><span>rules · (\d+) Production · (\d+) Sandbox · (\d+) Club 82</span>', page)
check("the Soccer page prints its rules tile", bool(tile), True)
now = datetime.datetime.now(datetime.timezone.utc)
card = CC._lane_area("soccer", "Soccer", [], [], {}, now)["coverage"]
check("Home's Soccer card reads the page's total and Production count", card, f"{tile.group(1)} rules · {tile.group(2)} in Production")
check("it is the count the page itself recorded", dict(soccer_build.LAST_COUNT)["total"], int(tile.group(1)))

soccer_build.LAST_COUNT.clear()
fallback = CC._lane_area("soccer", "Soccer", [], [], {}, now)["coverage"]
check("with no Soccer page built, the card says it counts main-feed rules", "main-feed rules" in fallback, True)

import production
src = open(production.__file__, encoding="utf-8").read()
check("Production's pairs table says its count is the main-feed pairs and why the lanes count differs", 'data-count-note="pairs"' in src and "differ on purpose" in src, True)

print("\nFAILED %d: %s" % (len(FAILS), FAILS) if FAILS else "\nPASSED")
sys.exit(1 if FAILS else 0)
