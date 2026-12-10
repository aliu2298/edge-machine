#!/usr/bin/env python3
"""The Soccer review of 2026-12-03 (Olu: retire a rule that is over 30 settled and negative): five rules retired with their final records, Argentina BTTS
kept alone with a control on its own matches, the Rules header and the Retired section agree, and no running row reads "dates not recorded"."""
import html as H
import re
import sys

import soccer_build

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


page = soccer_build.build()
text = H.unescape(re.sub(r"<[^>]+>", " ", page))
lines = re.findall(r'<summary class="sp-line.*?</summary>', page, re.S)


def line_of(prefix):
    for ln in lines:
        t = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", ln))).strip()
        if t.lstrip("› ").startswith(prefix):
            return t
    return None


print("the five retired rules sit in the Retired section with their final records")
# Brazil and Argentina BTTS: 27–24 when retired; its open bets settled after (final 28–25, last match Dec 6).
for prefix, rec in (("Top-5 soccer · buy the goalless dip (over 1.5)", "37–32"), ("Brazil and Argentina · BTTS YES · every match", "28–25"),
                    ("Favourite to score 2+, ranked by margin", "22–22"), ("First to score, NO at 0.70-0.80", "31–11"), ("Brazil · BTTS YES · every match", "20–19")):
    t = line_of(prefix)
    check(f"{prefix}: Retired, {rec}", bool(t) and "Retired" in t and rec in t, True)

print("\nArgentina BTTS keeps running, alone, with a control on its own matches")
arg = line_of("Argentina · BTTS YES · every match")
check("Argentina BTTS is a Sandbox row, not Retired", bool(arg) and "Sandbox" in arg and "Retired" not in arg, True)
check("its control is the NO side on Argentina's matches", "BTTS NO on Argentina's matches" in text, True)
check("no pooled row is running", line_of("Brazil and Argentina · BTTS YES · every match · pooled"), None)

print("\nthe header and the Retired section agree")
head = int(re.search(r'<h2>Rules</h2><span class="sm mut">[^<]*· (\d+) retired', page).group(1))
fold = page[page.find('id="retired"'):]
listed = len(re.findall(r'<summary class="sp-line', fold))
check("the number in the Rules header is the number of rows the Retired section lists", head, listed)

print("\nno running row says its dates are not recorded")
running = [re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", ln))) for ln in lines if "Retired" not in ln[:900]]
check("every running row has a date range or says it has no settled bets", [r[:60] for r in running if "dates not recorded" in r], [])

import soccer_lanes as SL
check("the dates come from the lane's own ledger", SL.span_of(["2026-10-31", 1793457000, None, "bad"])[0].isoformat(), "2026-10-31")

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
