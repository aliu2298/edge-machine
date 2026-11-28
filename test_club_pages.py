#!/usr/bin/env python3
"""Offline checks for the page reorganisation of 2026-11-28: the index lines, the Sandbox index by sport, the Soccer page's three groups, Club 90 first on the NBA page and
the filled actuals on v1 rows."""
import re
import sys

import index_line as IL
import nba_qlines as Q
import sandbox_audit
import sandbox_build as SB

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("one summary line from an index table")
tbl = ('<section id="demo"><h2>Demo lanes</h2><div class="tbl"><table><tr><th>Lane</th><th>Page</th><th class="num">Return after fees</th></tr>'
       '<tr><td><b>Alpha</b></td><td><a href="./nba.html#a">NBA</a></td><td class="num">+12.0%</td></tr>'
       '<tr><td><b>Beta</b></td><td><a href="./nba.html#b">NBA</a></td><td class="num">−30.5%</td></tr>'
       '<tr><td><b>Gamma · IN-SAMPLE replay</b></td><td><a href="./soccer.html#g">Soccer</a></td><td class="num">+99.0%</td></tr></table></div></section>')
li = IL.one_line(tbl)
check("the id, the title, the lane count", ('<li id="demo"><b>Demo lanes</b> · 3 lanes' in li), True)
check("best and worst by the ROI column, an in-sample row never counts", ("best: Alpha +12.0%" in li, "worst: Beta −30.5%" in li, "99.0" in li), (True, True, False))
check("one link a sport page", (li.count('<a href="./nba.html#a">NBA</a>'), li.count("NBA</a>"), "./soccer.html#g" in li), (1, 1, True))
check("a table with no ROI column still gets the count and links", "best:" in IL.one_line(tbl.replace("Return after fees", "Entries")), False)

print("\nthe Sandbox page indexes")
html = SB.build()
check("the index by sport comes first (a table, one line a sport) and the full tables are folded", (html.find('id="index"') < html.find('id="running"'), 'class="sport-index"' in html,
      bool(re.search(r'<section id="by-sport">\s*<details class="sec">', html))), (True, True, True))
check("the paper lanes are one section of summary lines, no lane tables", ('<section id="paper-lanes">' in html, 'class="chaos-index"' in html, 'class="watch-index"' in html), (True, False, False))
check("each paper lane keeps its anchor (chaos, in-play, shadows-index, qlines-index, club82-index, paper-watches)", all(f'<li id="{x}">' in html for x in ("chaos", "in-play", "shadows-index", "qlines-index", "club82-index", "paper-watches")), True)
check("Running and Recently settled stay", ('<section id="running">' in html, '<section id="recently-settled">' in html), (True, True))
check("public copy passes the guard", sandbox_audit.COPY_RE.search(html), None)

print("\nthe Soccer page in three groups")
import soccer_build
sp_html = soccer_build.build()
rules = sp_html[sp_html.find('<section id="rules"'):sp_html.find('<section id="events"')]
retired = sp_html[sp_html.find('<section id="retired"'):sp_html.find('<section id="method"')]
check("Club 82 is the first block, ahead of the tiles", sp_html.find('<section id="club82"') < sp_html.find('<div class="tiles') if '<div class="tiles' in sp_html else True, True)
check("the Rules section is In Production, then the Sandbox rules being read, then Too early",
      [x for x in ("Production rules", "Sandbox rules being read", "Too early to read") if x in rules] and rules.find("Production rules") < rules.find("Sandbox rules being read") < rules.find("Too early to read"), True)
src = lambda h: re.findall(r'<details class="sp-rule[^"]*"[^>]*data-source="([^"]+)" data-sport="([^"]*)"', h)       # noqa: E731
r_rows, t_rows = src(rules), src(retired)
check("no lane is listed twice (Rules and Retired together)", len(r_rows + t_rows) == len(set(r_rows + t_rows)), True)
check("no retired lane is in the Rules section", 'data-verdict="retired"' not in rules, True)
read_html = rules[rules.find('id="sandbox"'):rules.find('id="too-early"')]
early_html = rules[rules.find('id="too-early"'):]
check("a lane with under 10 settled sits in Too early, one with 10 or more in the group being read", (
      all(int(n) >= 10 for n in re.findall(r'data-n="(\d+)"', read_html)) if 'data-n="' in read_html else True, "Too early to read" in rules), (True, True))

print("\nv1 rows get the actual and cleared by too")
st = Q.empty()
doc = {"games": [dict(id="9", t=0, day="2026-11-23", home="AAA", away="BBB", ls={"AAA": [30, 30, 30, 30], "BBB": [30, 30, 30, 30]})]}
row = dict(id="x", rule="qlines_3Q_over", section="3Q", direction="over", game_id="9", rung=53.5, status="won")
st["rules"]["qlines_3Q_over"]["picks"] = [row]
Q.fill_actuals(st, doc)
check("a settled v1 row: actual 60, cleared by +6.5", (row.get("actual"), row.get("cleared")), (60, 6.5))
und = dict(id="y", rule="qlines_3Q_under", section="3Q", direction="under", game_id="9", rung=64.5, status="won")
st["rules"]["qlines_3Q_under"]["picks"] = [und]
Q.fill_actuals(st, doc)
check("an under: cleared by = rung - actual", und["cleared"], 4.5)

print("\nthe NBA page as one index")
import datetime as dt
import json
import nba_index as NI
import nba_page as NP
import nba_pace_build as NPB
rows48 = NI.rows(Q.load())
check("48 Club 90 rows: 6 sections x over/under x (v1, v2 cushion, v2 value, control)", (len(rows48), len({r["name"] for r in rows48}), sorted({r["stage_text"] for r in rows48})),
      (48, 48, ["Sandbox · control", "Sandbox · paper"]))
check("read point: n of 10 below 10, then 'read at 30', then read", (NI.read_text(3), NI.read_text(12), NI.read_text(31)), ("3 of 10", "12 · read at 30", "31 · read"))
check("verdict vocabulary: early under 10, promising or behind 10+, working or no edge 30+", (NI.verdict(3, .5), NI.verdict(12, .1), NI.verdict(12, -.1), NI.verdict(31, .1), NI.verdict(31, -.1)),
      ("early", "promising", "behind", "working", "noedge"))
m = []
head, rules, all_rows = NP.rules_section(now=dt.datetime.now(dt.timezone.utc), moved_out=m)
check("every lane is a row of ONE table, in groups (Production list, Sandbox rules being read, Too early); the head is lane, market, stage, record, ROI, v control, read, verdict",
      ([re.sub(r"<[^>]+>", "", c) for c in re.findall(r'<span class="sp-cell[^"]*">(.*?)</span>', rules[rules.find("sp-head-line"):rules.find("</div>", rules.find("sp-head-line"))])],
       "Sandbox rules being read" in rules, "Too early to read" in rules),
      (["Production rule", "Market", "Stage", "Record", "ROI after fees", "v control", "Settled · read", "Verdict"], True, True))
check("the Club 90 rows' details carry the bets list (actual, cleared by)", ("Cleared by" in rules or "No live entries yet" in rules), True)
rows_ = [dict(name=NP.YES_ID, prod=True), dict(name=NP.NO_ID, prod=True), dict(name="other", prod=False)]
NP.apply_stages(rows_, {"pairs": {f"{NP.YES_ID}|nba_wm": {"stage": "sandbox"}, f"{NP.NO_ID}|nba_wm": {"stage": "production"}}})
check("the stage decides: a win margin lane pulled back to the Sandbox is no longer a Production row", [r["prod"] for r in rows_], [False, True, False])
page = NPB.build(json.load(open(NPB.SRC))) if __import__("os").path.exists(NPB.SRC) else ""
if page:
    main = page[page.find("<main"):]
    check("one index: Rules (the table), the Club 90 summary fold, one collapsed Observation group (spotter, tracker, ladder, games), Retired, Method; no stand-alone panels",
          re.findall(r'<section id="(rules|qlines|observation|retired|method|spotter|research)"', main)[:6], ["rules", "qlines", "observation", "spotter", "retired", "method"])
    obs = main[main.find('<section id="observation"'):main.find('<section id="retired"')]
    check("Observation is collapsed with one line each", (obs.count('class="section-disclosure"') >= 4, bool(re.search(r"<details[^>]*\bopen\b", obs))), (True, False))
    check("anchors links rely on stay: wm-yes, wm-no, qlines-1q, retired", all(f'id="{i}"' in page for i in ("wm-yes", "wm-no", "qlines-1q", "retired")), True)

print("\nALL PASS" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
