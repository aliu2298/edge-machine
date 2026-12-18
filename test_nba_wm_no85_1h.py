#!/usr/bin/env python3
"""NBA margin NO · first hour 85% · Nov 30 rules (2026-11-29): a filter on the NO fade replay at the 85% bid, fills within 60 minutes of the
tip, held, at most two a game (the first two by fill time); its blind set is every 85% fill at any time, held; stop rules on the page; paper
only (no feed reads it)."""
import glob
import os
import re
import sys

import nba_page as P
import nba_wm_no85_1h as M
import nba_wm_nofade as N

FAILS = []
TIP = 1_800_000_000


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def bucket(tid, fill_min, no_wins, limit=0.68, verified=True, sold=False):
    f = None if fill_min is None else dict(limit=limit, fill_at=TIP + fill_min * 60, cost=round(limit + N.fee(limit), 5),
                                           profit=round((0.8 - N.fee(0.8) if sold else (1.0 if no_wins else 0.0)) - limit - N.fee(limit), 5), sold_at=None)
    return dict(id=tid, P=0.8, no_wins=no_wins, ask=dict(status="verified" if verified else "unverified"), fills={M.KEY: f})


def game(ev, night, buckets, version=N.VERSION):
    return dict(event=ev, night=night, tip=TIP, version=version, buckets=buckets)


st = {"entries": [
    game("G1", "2026-11-30", [bucket("A", 10, True), bucket("B", 5, True), bucket("C", 50, False), bucket("D", 90, False)]),
    game("G2", "2026-11-30", [bucket("E", 61, True), bucket("F", 20, False, verified=False)]),
    game("G3", "2026-11-29", [bucket("H", 5, True)]),                       # before the first slate
    game("G4", "2026-12-01", [bucket("I", None, True)]),                    # read, no fill
]}

print("names and dates")
check("the name is dated by the first slate", (M.SINCE, M.NAME), ("2026-11-30", "NBA margin NO · first hour 85% · Nov 30 rules"))
check("the blind set has its own unique name", (M.BLIND_NAME != M.NAME, "blind set" in M.BLIND_NAME), (True, True))
check("depth 0.85 is one of the replay's bids (no new engine)", (M.DEPTH in N.DIPS, M.KEY), (True, "d85"))

print("\nthe filter")
g1 = [r["id"] for r, _f in M.picks(st["entries"][0])]
check("first hour only, the first two by fill time", g1, ["B", "A"])
check("the blind set takes every 85% fill at any time, no cap", [r["id"] for r, _f in M.picks(st["entries"][0], False, None)], ["B", "A", "C", "D"])
check("a fill after 60 minutes or an unverified ask is out", M.picks(st["entries"][1]), [])
check("the fresh record starts at the first slate", [e["event"] for e in M.entries(st)], ["G1", "G2", "G4"])
fs = M.fills(st)
cost = round(0.68 + N.fee(0.68), 5)
check("held to settlement: NO pays 1 when the bucket misses", [round(x["ret"], 6) for x in fs], [round((1 - cost) / cost, 6)] * 2)
a, b, nights = M.summary(st)
check("games with a fill, fills, fills a game over games read", (a["games"], a["fills"], a["games_read"], round(a["per_game"], 3)), (1, 2, 3, 0.667))
check("the blind set counts its fills on the same games", (b["games"], b["fills"]), (2, 5))
check("the span runs over the nights read", M.span(nights), "2026-11-30 to 2026-12-01")

print("\nstop rules")
base = dict(games=30, roi=0.05, fills=40, win=0.8, games_read=60, per_game=0.6)
check("running at 30 games above zero and above the blind set", M.stop_text(base, dict(roi=0.0)), "")
check("stop at or under 0% at 30 games", M.stop_text(dict(base, roi=0.0), dict(roi=-0.1)).startswith("stop: at or under 0%"), True)
check("stop behind the blind set at 30 games", M.stop_text(base, dict(roi=0.06)).startswith("stop: behind the blind set"), True)
check("stop under 0.25 fills a game once 30 games are read", M.stop_text(dict(base, games=5, per_game=0.2), dict(roi=None)).startswith("stop: 0.20 fills"), True)
check("no thin-fills stop before 30 games are read", M.stop_text(dict(base, games=5, games_read=20, per_game=0.1), dict(roi=None)), "")
check("stop under 76% won at 50 fills", M.stop_text(dict(base, games=20, fills=50, win=0.74), dict(roi=None)).startswith("stop: fills won 74%"), True)
check("stages: early, read at 10, decide at 30", (M.stage(dict(base, games=9), dict(roi=0.0)), M.stage(dict(base, games=10), dict(roi=0.0)),
                                                   M.stage(base, dict(roi=0.0))), ("early", "read", "decide"))

print("\nthe NBA page")
row = P.no85_rows(st)[0]
check("one paper row, not Production, named and anchored", (row["name"], row["prod"], row["label"], row["anchor"], row["stage_text"]),
      ("nba_wm_no85_1h", False, M.NAME, "wm-no85-1h-row", "Sandbox · paper"))
check("retired 2026-12-18 with its reason; the read cell states the span", (row["v"], row["gone"] == M.RETIRED_WHY, row["read"]),
      ("retired", True, "1 of 10 · 2026-11-30 to 2026-12-01"))
check("the blind set is the control cell", row["control"]["n"], 2)
panel = P.no85_panel(st)
check("the panel shows the rule, the stop rules, the research and the blind set", all(x in panel for x in ("85% of the pregame NO price", "Stop at 30 games",
      "+10.7% (z +1.9) on 63 games", M.BLIND_NAME, M.PREREG)), True)
check("percentages only, no name", ("$" in panel + M.index_html(st), bool(re.search(r"\bOlu\b", panel + M.index_html(st)))), (False, False))
check("retired 2026-12-18: no Sandbox index section (no empty table)", M.index_html(st), "")
check("the pre-registration doc exists", os.path.exists(M.PREREG), True)

print("\npaper only")
hits = [p for p in glob.glob("*.py") + glob.glob("data/*.json") + glob.glob(".github/workflows/*.yml")
        if not p.startswith(("test_", "nba_wm_no85_1h", "nba_page", "sandbox_build", "data/tab_activity.json"))   # tab_activity: the tracker's which-lanes-are-active snapshot, not a feed
        and M.LANE in open(p, encoding="utf-8", errors="ignore").read()]
check("no feed, Production file or workflow names the lane", hits, [])

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
