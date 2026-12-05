#!/usr/bin/env python3
"""The NBA Games board (next 24h, results, team reference) and the Ladder tracker, retired 2026-12-04 (Olu, NBA review: both fed lanes
retired 2026-10-28 and the retired Safe Card; nothing running reads them). The page no longer draws either; the Retired block names them;
nba_pace.json is still written because its tip times time the Club 90 reads (lane_windows.own_schedules). Fixture clock, offline."""
import datetime
import re
import sys
from datetime import timedelta, timezone

import lane_windows as W
import nba_pace_build as N

FAILS = []
NOW = datetime.datetime(2026, 10, 6, 18, 0, tzinfo=timezone.utc)


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


game = {"id": "g1", "start": (NOW + timedelta(hours=5)).isoformat().replace("+00:00", "Z"), "away": "BKN", "home": "CHA",
        "roll_exp_q1": 56.2, "roll_exp_h1": 114.0, "roll_exp_ft": 221.5}
html = N.build({"window": 5, "games": [game], "seed": {"teams": {}}}, now=NOW)

print("the board is off the page")
check("no Games, Next 24h, Results, Team reference or Ladder section, and no game rows",
      [i for i in ("games", "matchups", "graded", "teams", "ladder", "obs-games", "obs-ladder", "accuracy") if f'id="{i}"' in html]
      + [c for c in ("nba-games", "nba-detail", "nba-upcoming", "nba-results", "nba-teams") if c in html], [])
check("the method no longer explains the board", "The board: 1Q, 1H and FT" in html, False)
check("no Observation section and no sub-nav link to it (the win margin tracker retired too, 2026-12-04)",
      ('id="observation"' in html, 'href="#observation"' in html, 'id="tracker"' in html), (False, False, False))
ret = html[html.find('<section id="retired"'):html.find('<section id="qlines-teams"')]
check("the Retired block names both, dated, with their data kept",
      all(x in ret for x in ('id="retired-boards"', "Ladder tracker", "<b>Games</b>", "2026-12-04", "data is kept")), True)
check("no dangling in-page link", [a for a in re.findall(r'href="#([a-z0-9-]+)"', html) if f'id="{a}"' not in html], [])

print("\nwhat keeps running")
check("the pace file's tips still time the Club 90 reads", len(W.nba_qlines_windows(NOW, [game])), 1)
wf = open(".github/workflows/nba-pace.yml").read()
check("the pace job still writes nba_pace.json on its cron", ("cron:" in wf, "python3 nba_pace.py --run" in wf), (True, True))
nv = open(".github/workflows/nba-value.yml").read()
wm = open(".github/workflows/nba-winmargin.yml").read()
check("the win margin tracker collects nothing: nba-winmargin.yml is manual only", ("cron:" in wm, "workflow_dispatch:" in wm), (False, True))
check("the ladder tracker collects nothing: nba-value.yml is manual only", ("cron:" in nv, "push:" in nv, "workflow_dispatch:" in nv), (False, False, True))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
