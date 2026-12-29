#!/usr/bin/env python3
"""Before-kickoff dump bid · Club leagues retired by hand on 2026-12-29 (Olu): the row moves to Retired with its own final record and the reason
"negative after N: small wins, larger losses"; no game day after 2026-12-29 is added, the ledger stays; the national row and its record are untouched;
the paper-watches index says Retired. Paper only."""
import re
import sys

import ko_bid as K
import soccer_build
import watch_index as W

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


check("no club game day after 2026-12-29 is added; national unchanged", K.GROUP_LAST_DAY, {"national": "2026-12-03", "club": "2026-12-29"})
state = K.load()
h = K.records(state)["club"]["headline"]
t = re.sub(r"<[^>]+>", " ", soccer_build.build())
t = re.sub(r"\s+", " ", t)
m = re.search(r"Before-kickoff dump bid · Club leagues · paper watch · Match winner Retired 2026-12-29: negative after (\d+): small wins, larger losses \((\d+)–(\d+), ([−+]\d+\.\d)% after fees on (\d+)\)", t)
check("the Retired line carries the row's own final record (read from the ledger, not typed)", m is not None and (int(m.group(1)), int(m.group(2)), int(m.group(5))), (h["n"], h["won"], h["n"]))
check("the row sits in Retired, not the running table", re.search(r"Before-kickoff dump bid · Club leagues · paper watch Retired", t) is not None, True)
check("the national row is not retired by this change (it keeps its Dec 4 line)", "Retired 2026-12-04: negative after more than 10 settled: 9–5, −22.6% after fees on 14" in t, True)
st = {r["lane"]: r["status"] for r in W.rows()}
check("the paper-watches index says Retired for the club row, the national row keeps its status", (st["ko_bid_club"].startswith("Retired 2026-12-29"), st["ko_bid_national"].startswith("Retired")), (True, False))
print("\nFAILS:", FAILS)
sys.exit(1 if FAILS else 0)
