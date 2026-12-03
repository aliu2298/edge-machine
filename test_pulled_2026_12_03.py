#!/usr/bin/env python3
"""T1-H (home side scores 2+ when two attacking, tight sides meet) back to the Sandbox on 2026-12-03 (Olu): out of the team rules adapter's pairs, paper keeps logging."""
import soccer_team_rules as TR
import soccer_team_rules_production as TRP

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


check("T1-H is out of the adapter's pairs and the feed's pair block", ("T1H" in TRP.PAIRS, "st_t1h|soccer_team2" in TRP.pairs(), TRP.PAIRS), (False, False, {}))
check("the pull is dated", TRP.T1H_PULLED, ("2026-11-08", "2026-12-03"))
check("its paper rule is still logged", "T1H" in TR.SIBLINGS, True)
f = TRP.feed({"rules": {"T1H": {"picks": [dict(ticker="KXEPLTEAMTOTAL-26DEC05ABCDEF-ABC1", status="open")]}}, "last_run": "2026-12-03T12:00:00+00:00"}, now=__import__("datetime").datetime(2026, 12, 3, 12, 5, tzinfo=__import__("datetime").timezone.utc))
check("the feed lists no T1-H lead and no pair", (list(f["leads"]), list(f["pairs"])), ([], []))
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
raise SystemExit(1 if FAILS else 0)
