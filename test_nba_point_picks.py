#!/usr/bin/env python3
"""NBA point picks, the paper training log (2026-12-29): the cloud version gives track.py's own picks on every past game; a game is locked once, before its
tip and never after; a miss is recorded and never backfilled; the page row is no part of the lane counts. Offline."""
import collections
import copy
import datetime as dt
import hashlib
import json
import os
import re
import sys

import nba_point_picks as N
import nba_point_picks_build as B

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def no_net(*_a, **_k):
    raise RuntimeError("no network in this test")


N.get = no_net
G = N.load(N.GAMES, {})

print("the model is track.py's")
with open(N.MODEL, "rb") as f:
    check("frozen weights: the file has not changed", hashlib.sha256(f.read()).hexdigest(), "841c4d38155ce119c4168d45218525c5f0f515aa6fd8978c381eb8eecda911ac")
gold = N.load(os.path.join(N.DIR, "track_py_picks.json"), {})
H, LG, mine = collections.defaultdict(list), [], {}
for g in sorted(G.values(), key=lambda g: g["date"]):
    if g["id"] in gold:
        played = {x[1] for x in g["box"] if x[2] > 0}
        x, i = N.feats(H, LG, g["a"], g["h"], N.ts(g["date"]), lambda t, p: p not in played)
        mine[g["id"]] = [round(N.predict(x)), i["clues"]]
    N.push(H, LG, g)
check("the same pick and clues as track.py on its 329 past games", (len(gold), mine == gold), (329, True))
check("Kalshi's middle line: between the two rungs around 50c", N.ladder([(200.5, .9), (210.5, .75), (220.5, .55), (230.5, .35), (240.5, .15)])[0], 223.0)

print("\nlocking")
TIP = "2027-01-05T01:00Z"
tip = N.ts(TIP)
gm = lambda i, st="STATUS_SCHEDULED", date=TIP, a="BOS", h="CHI": dict(id=i, date=date, a=a, h=h, st=st, pa=0, ph=0, per=0)      # noqa: E731
ids = lambda now, have=(), board=None: [g["id"] for g in N.lockable(board or [gm("1")], set(have), now)]                          # noqa: E731
check("only inside the last 100 minutes, not in the last 5, never at or after the tip",
      [ids(tip - m * 60) for m in (101, 100, 75, 6, 5, 0, -1)], [[], ["1"], ["1"], ["1"], [], [], []])
check("a locked game is not read again; a started or postponed one is not picked",
      (ids(tip - 3600, have=["1"]), ids(tip - 3600, board=[gm("1", "STATUS_IN_PROGRESS"), gm("2", "STATUS_POSTPONED")])), ([], []))
N.out_list, N.kalshi = lambda: {"1"}, lambda g, T=None: (228.5, .7)
R = []
n = N.lock(R, G, [gm("1"), gm("2", a="LAL", h="NY")], clock=lambda: tip - 4500)
check("both games locked once, with the lock time and Kalshi's number", (n, [(r["id"], r["locked_ct"], r["kalshi_now"], r["final"]) for r in R]),
      (2, [(i, "2027-01-04 17:45", "228.5", "") for i in ("1", "2")]))
before = copy.deepcopy(R)
check("a second run adds and changes nothing", (N.lock(R, G, [gm("1"), gm("2")], clock=lambda: tip - 4000), R == before), (0, True))
clock = iter([tip - 600, tip + 5])
late = []
check("a read that ends after the tip locks nothing", (N.lock(late, G, [gm("1")], clock=lambda: next(clock)), late), (0, []))

print("\nmissed games")
st = {"cloud_from": "2027-01-04T00:00:00+00:00", "picks": [], "missed": []}
board = [gm("1", "STATUS_IN_PROGRESS"), gm("2", "STATUS_FINAL", "2027-01-03T01:00Z"), gm("3", "STATUS_POSTPONED"), gm("4")]
check("a started game with no pick is missed, once; one before the take-over, a postponed one and one not started are not",
      (N.note_missed(st, G, board, tip + 60), [m["id"] for m in st["missed"]], N.note_missed(st, G, board, tip + 60)), (1, ["1"], 0))
now = dt.datetime.fromtimestamp(tip + 60, N.CT)
check("a day that locked nothing is red; some missed is amber; none missed is green; two days on it no longer counts",
      [N.status_line(s, now + dt.timedelta(d)).split(" ")[1] for s, d in ((st, 0), (dict(st, picks=R[1:]), 0), (dict(st, picks=R, missed=[]), 0), (st, 2))], ["red", "amber", "green", "green"])

print("\ngrading")
G2 = {"1": dict(gm("1", "STATUS_FINAL"), pa=110, ph=115), "2": dict(gm("2", "STATUS_FINAL"), pa=130, ph=135)}
R[0].update(pick="220", clues="3")
R[1].update(pick="250", clues="1")
N.grade(R, G2, tip + 9000)
check("final minus the pick, final minus Kalshi's line, who was closer, 210-250",
      [(r["final"], r["our_miss"], r["kalshi_miss"], r["closer"], r["in_210_250"]) for r in R], [("225", "5", "-3.5", "kalshi", "yes"), ("265", "15", "36.5", "us", "no")])
done = copy.deepcopy(R)
G2["1"]["pa"] = 90
check("a graded pick is never changed", (N.grade(R, G2, tip + 9999), R == done), (0, True))
s = N.summary(R)
check("the record: average misses, closer, 4+ apart, 3 clues", (s["graded"], s["ours"]["avg"], s["kalshi"]["avg"], s["closer"], s["far"]["n"], s["clue3"]),
      (2, 10.0, 20.0, dict(us=1, kalshi=1, tie=0), 2, (1, 1)))
N.kalshi = no_net
R3 = [dict(done[0], final="", kalshi_line="")]
check("no Kalshi line yet: it waits and retries, then grades without one after four days",
      (N.grade(R3, G2, tip + 9000), R3[0]["final"], N.grade(R3, G2, tip + 5 * 86400), R3[0]["final"], R3[0]["closer"]), (0, "", 1, "205", "kalshi"))

print("\nthe record on file")
live = N.load_state()
P = live["picks"]
check("the three carried picks, as locked", [(r["away"], r["home"], r["pick"], r["locked_ct"], r["clues"]) for r in P[:3]],
      [("BKN", "POR", "223", "2026-12-29 20:13", "2"), ("PHI", "SAC", "225", "2026-12-29 20:13", "3"), ("HOU", "LAL", "227", "2026-12-29 20:13", "3")])
check("one pick a game, each locked before its tip, none both picked and missed",
      (len({r["id"] for r in P}) == len(P), [r["id"] for r in P if r["locked_ct"] >= f"{r['date']} {r['tip_ct']}"], {r["id"] for r in P} & {m["id"] for m in live["missed"]}), (True, [], set()))

print("\nthe page")
html = B.block(now, {"cloud_from": st["cloud_from"], "picks": done, "missed": st["missed"]})
text = re.sub(r"<[^>]+>", " ", html)
check("the row: its name, dashes for W–L, ROI and control, graded of 50", ("NBA point picks" in text, re.findall(r'data-l="[^"]+">([^<]*)<', html)), (True, ["—"] * 4 + ["2 / 50"]))
check("the figures, both misses and the missed game show", [x in text for x in ("10.0 points", "20.0 points", "us 1, Kalshi 1, tie 0", "1 of 1", "+15", "+36.5", "missed", "1 game")], [True] * 8)
check("public copy: no dollar sign", "$" in html, False)
import nba_pace_build as PB
page = PB.build(now=dt.datetime.now(dt.timezone.utc))
rules = page[page.find('<section id="rules"'):page.find('<section id="retired"')]
count = int(re.search(r"(\d+) rules · \d+ in Production", rules).group(1))
check("on the NBA page once, after the rules, and in no count: the header, the tile and the drawn rules agree without it",
      (page.count('data-source="nba_point_picks"'), rules.rfind("<details class=\"sp-rule") == rules.find('<details class="sp-rule nba-simple" id="nba-point-picks"'),
       len(re.findall(r'<details class="sp-rule', rules)) - 1 == count, f"<b>{count}</b><span>rules running</span>" in page), (1, True, True, True))
wf = open(os.path.join(N.ROOT, ".github", "workflows", "nba-point-picks.yml")).read()
check("the workflow: the pre-tip stamp, no secret but its own token, only its two files saved",
      ("data/nba_value_window/**" in wf, re.findall(r"secrets\.\w+", wf), re.findall(r"data/nba_point_picks/\S+", wf)),
      (True, [], ["data/nba_point_picks/picks.json", "data/nba_point_picks/games.json"]))

print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nALL PASS")
sys.exit(1 if FAILS else 0)
