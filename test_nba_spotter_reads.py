#!/usr/bin/env python3
"""2026-12-12: the NBA Spotter's pre-game read is started by the data/nba_value_window stamp (nba-spotter.yml). Retiring the value lanes on
Dec 4 stopped that stamp and the Spotter read no game Dec 7-12. The stamp now comes from the NBA pace file's tips. Plumbing only: the frozen
model, screens and rules are untouched; the missed nights are not backfilled, and the page says so. Offline, fixture clock."""
import datetime as dt
import sys

import lane_windows as W
import nba_spotter as S
import nba_spotter_build as SB

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


TIP = dt.datetime(2026, 12, 12, 22, 0, tzinfo=UTC)
pace = [dict(id="g1", start="2026-12-12T22:00:00Z"), dict(id="g2", start="2026-12-13T00:30:00Z"), dict(id="g3", start="2026-12-12T20:00:00Z", completed=True)]

print("the stamp is asked again, from the pace file")
tips = W.nba_tips(TIP - dt.timedelta(minutes=90), pace)
check("the pace file's unplayed tips", tips, [TIP, dt.datetime(2026, 12, 13, 0, 30, tzinfo=UTC)])
asked = {}
for m in range(0, 31, 15):
    now = TIP - dt.timedelta(minutes=90) + dt.timedelta(minutes=m)
    for p, txt in W.stamp_lines(now, nba_value=tips).items():
        asked.setdefault(p, set()).add(txt.split(" read ")[-1].split()[0] if " read " in txt else txt)
check("the Spotter's stamp is written at K-90 and K-75", sorted(asked.get("data/nba_value_window/request.txt", ())), ["1", "2"])
check("the Spotter workflow listens to that stamp", "data/nba_value_window/**" in open(".github/workflows/nba-spotter.yml").read(), True)

print("\nthe read itself is unchanged")
games = [dict(id="g1", tip=TIP)]
check("a run started by the K-75 stamp (landing at K-72) finds the game due; one at K-90 does not",
      (len(S.due(games, TIP - dt.timedelta(minutes=72), {})), len(S.due(games, TIP - dt.timedelta(minutes=88), {}))), (1, 0))
check("the read window is the registered one", S.WINDOW_MIN, (35, 80))

print("\nthe page says the gap")
rows = {r["name"]: r for r in SB.rule_rows()}
running = [b for b in S.BOARDS if S.running(b) and b != S.MINUP]            # the minutes-up lane starts Dec 26, after the gap
check("each running board says Dec 7-12 were not read, in its read cell and its details",
      [("not read Dec 7–12" in rows[b]["read"], "Not read Dec 7 to Dec 12 2026" in rows[b]["detail_html"]) for b in running], [(True, True)] * len(running))
check("a retired board carries no gap note", [("not read" in rows[b]["read"]) for b in S.BOARDS if not S.running(b)], [False] * sum(1 for b in S.BOARDS if not S.running(b)))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
