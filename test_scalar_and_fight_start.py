#!/usr/bin/env python3
"""2026-12-23: two boxing entries sat open 12 days. stuck_picks did not read `fight_start`, and mentions_split.settled_payout read only yes and no,
while Kalshi finalized both markets as result 'scalar' with an official value (0.15 and 0.09)."""
import datetime as dt
import sys

import mentions_split as M
import stuck_picks as SP

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


NOW = dt.datetime(2026, 12, 23, 18, 0, tzinfo=dt.timezone.utc)
row = {"id": "KXBOXING-26DEC10PANTERFLORES-FLORES", "status": "open", "fight_start": "2026-12-11T03:30:00+00:00", "entry_at": "2026-12-11T02:36:00+00:00"}
print("the monitor reads fight_start")
check("an open fight entry 12 days past its start is stuck", [s[0] for s in SP.scan({"entries": [row]}, NOW, 12)[0]], [row["id"]])
check("... and is not counted as having no start", SP.scan({"entries": [row]}, NOW, 12)[1], 0)
check("a fight that has not started is not stuck", SP.scan({"entries": [dict(row, fight_start="2026-12-24T03:30:00+00:00")]}, NOW, 12)[0], [])

print("scalar settlement")
fin = dict(status="finalized", result="scalar")
check("a scalar in dollars pays the Yes side its value", M.settled_payout(dict(fin, settlement_value_dollars="0.1500"), "yes"), 0.15)
check("... and the No side the complement", M.settled_payout(dict(fin, settlement_value_dollars="0.0900"), "no"), 0.91)
check("a scalar in cents works too", M.settled_payout(dict(fin, settlement_value=15), "yes"), 0.15)
check("a scalar with no value stays open", M.settled_payout(dict(fin, settlement_value_dollars="", settlement_value=None), "yes"), None)
check("a value outside 0..1 stays open", M.settled_payout(dict(fin, settlement_value_dollars="1.5"), "yes"), None)
check("an unfinalized scalar stays open", M.settled_payout(dict(status="active", result="scalar", settlement_value_dollars="0.15"), "yes"), None)
check("yes and no are as before", (M.settled_payout(dict(status="finalized", result="yes"), "yes"), M.settled_payout(dict(status="settled", result="no"), "yes")), (1.0, 0.0))

print("a fight entry held to a scalar settlement is graded on the official value")
e = dict(id="X", price=0.13, legs=[dict(multiple=2.0, share=0.5, target=0.26), dict(multiple=3.0, share=0.5, target=0.39)], payout=None)
e["payout"] = M.settled_payout(dict(fin, settlement_value_dollars="0.1500"), "yes")
for leg in e["legs"]:
    leg["settled_px"] = e["payout"]
M.grade(e)
check("the entry settles with the official value as its held payout", (e["status"], e["payout"]), ("settled", 0.15))

print("the page label on an unfilled leg")
for px, want in ((0.15, "held, partial payout 15¢"), (0.09, "held, partial payout 9¢"), (0, "held, settled 0"), (1, "held, settled 1")):
    check(f"a payout of {px} reads {want!r}", M._settled_words(px), want)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
