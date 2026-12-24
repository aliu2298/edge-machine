#!/usr/bin/env python3
"""Site-review fixes of 2026-12-23: home-page group names, the Production count note, dollar stakes on the Daily Markets page, the Archives sweep."""
import re
import sys

import daily_build
import production
import shell_build

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("the home page names its sport groups like every other page")
check("an NBA own-ledger key is NBA, never raw", [shell_build._sport_label(k) for k in ("nba_2h", "nba_2hu", "nba_1h", "nba_4qu", "nba_1qu", "nba_reb")], ["NBA"] * 6)
check("finance_daily is Markets", shell_build._sport_label("finance_daily"), "Markets")
check("a named sport is unchanged", shell_build._sport_label("soccer_btts"), "Soccer")
check("an unknown key with an underscore is title-cased; a plain unknown name stays as it is", (shell_build._sport_label("some_new_key"), shell_build._sport_label("curling"), shell_build._sport_label("NBA")), ("Some New Key", "curling", "NBA"))

print("what counts as in Production")
production.LAST_LANES.clear()
note = production.count_note()
check("it no longer names the lanes that left Production", [w for w in ("dips", "AAA gas", "S&P 500 opening sweep") if w in note], [])
production.LAST_LANES.update({"a|b": dict(group="NBA"), "c|d": dict(group="Soccer"), "e|f": dict(group="NBA")})
check("with lanes listed the note names exactly their groups, once each", production.count_note().endswith("In Production now: NBA, Soccer."), True)
check("and never the retired margin lanes", "margin" in production.count_note(), False)
production.LAST_LANES.clear()
check("and still says running v waiting", ("Running means" in note, "waiting means" in note), (True, True))

print("no dollar stake on the Daily Markets page")
text = daily_build.FIN_PROMOTION_NOTE + " " + open(daily_build.__file__).read().split("'Record', '", 1)[1].split("')]", 1)[0]
check("the S&P promotion note and its Record line carry no dollar figure", re.findall(r"\$\d", text), [])

print("no flat dollar stake in the page builders' public text")
import subprocess
hits = subprocess.run(["git", "grep", "-nE", r"flat \$(\{int\(T\.STAKE\)\}|100)|\$\{int\(T\.STAKE\)\} a bet|\$2,138", "--", "commodities_build.py", "crypto_build.py", "cricket_cards.py", "nfl_build.py", "sandbox_build.py"], capture_output=True, text=True).stdout
import sport_page
check("a registered note's flat dollar stake is dropped at render (the note itself is frozen by hash)", sport_page.public_copy("A flat $100 stake on the opposite side"), "A flat stake on the opposite side")
check("no 'flat $100' / '$N a bet' / Oddspedia dollar note in the builders", hits, "")

print("the Archives sweep keeps the Leaderboard")
src = open("sandbox_build.py").read()
check("the sweep's keep set names leaderboard.html", 'keep = {"index.html", "leaderboard.html"}' in src, True)

import owner_scrub
check("'$1 flat' on a page reads 'flat stake'", owner_scrub.scrub("logged it, $1 flat. The top 10"), "logged it, flat stake. The top 10")
check("'flat $100 stake' too", owner_scrub.scrub("A flat $100 stake on"), "A flat stake on")
print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
