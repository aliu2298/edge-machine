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
tile = re.search(r'<div class="tile"><b>(\d+)</b><span>rules · (\d+) Production · (\d+) Sandbox(?: · (\d+) Club 82)?</span>', page)
check("the Soccer page prints its rules tile", bool(tile), True)
now = datetime.datetime.now(datetime.timezone.utc)
card = CC._lane_area("soccer", "Soccer", [], [], {}, now)["coverage"]
check("Home's Soccer card reads the page's total and Production count", card, f"{tile.group(1)} rules · {tile.group(2)} in Production")
check("it is the count the page itself recorded", dict(soccer_build.LAST_COUNT)["total"], int(tile.group(1)))

soccer_build.LAST_COUNT.clear()
fallback = CC._lane_area("soccer", "Soccer", [], [], {}, now)["coverage"]
check("with no Soccer page built, the card says it counts main-feed rules", "main-feed rules" in fallback, True)

import production
import sandbox_build as SB
import html as H
d, st = SB.T.load(), SB.T.load_stages()
_, home = SB.production_and_index(now, d, st, production.load_feed(), extra=CC.inputs(runs=False))
note = re.search(r'<p class="sm mut cc-prod-note">(.*?)</p>', home, re.S)
text = H.unescape(re.sub(r"<[^>]+>", "", note.group(1))) if note else ""
check("Home's Production note is printed", bool(note), True)
shown = {l["name"] for l in production.LAST_LANES.values()}
mid = text.split("lists the sports pairs; ", 1)[-1].split(" are also in Production", 1)[0].split(" is also in Production", 1)[0]
named = [x for x in shown if x in mid]
check("every own-feed lane Home names is a name production.html prints", sum(len(x) for x in named) >= len(mid.replace(" and ", "")) - 2 * len(named), True)
check("no old shorthand in Home's note", any(w in text for w in ("O−D−", "O+D−", "O+D+", "O−D+", "Near-certain ·", "· 3h and")), False)

src = open(production.__file__, encoding="utf-8").read()
check("Production's pairs table says its count is the main-feed pairs and why the lanes count differs", 'data-count-note="pairs"' in src and "differ on purpose" in src, True)

print("\nFAILED %d: %s" % (len(FAILS), FAILS) if FAILS else "\nPASSED")
sys.exit(1 if FAILS else 0)
