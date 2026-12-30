#!/usr/bin/env python3
"""The NBA page in the Econ Daily layout (2026-11-05, Olu; it replaced the 2026-10-31 glance + lane cards):
tiles, the stage filter, Rules (one row per lane: the win margin YES split and NO fade), an empty Sandbox fold, Research
(observation only), Games, Retired, the method. Presentation only: the rows read the version 3 record the cards
headlined, and the Chaos index rows read the same."""
import json
import os
import re
import sys

import chaos_build as CB
import chaos_replay as C
import nba_layout as L
import nba_pace_build as NB
import nba_page as P
import nba_wm_nofade_build as NFB
import nba_wm_v3 as V3
import nba_wm_v4prod as V4P
import sandbox_audit

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


if not os.path.exists(NB.SRC):
    print("no pace data; layout checks skipped")
    sys.exit(0)
page = NB.build(json.load(open(NB.SRC)))
main = page[page.find("<main"):]
ids = re.findall(r'<section id="([^"]+)"', main)
print("order")
# 2026-12-04 (Olu: "I don't want anything hidden"): the Rules list, then Retired open directly under it, then the Club 90 summary (it repeats the
# rows), then Observation (only what has no rule), then the method. The Spotter boards are Rules rows; no Spotter section.
check("one index (2026-12-04): the rules list, Retired open under it, the Club 90 team reference; no summary fold, Observation or Method",
      ids, ["rules", "retired", "qlines-teams"])
check("the jump pills: Rules, Retired, Club 90 teams (2026-12-04)",
      re.findall(r'href="#([^"]+)"', re.findall(r'<nav class="toc".*?</nav>', page, re.S)[0]), ["rules", "retired", "qlines-teams"])
_ref = page[page.find('<section id="qlines-teams"'):]
check("Club 90 team reference (2026-12-04): the last fold, labelled reference, only the five lines no running rule row shows (the fades' lines), "
      "who qualifies now on each; no summary fold, no duplicate rule table, no combined bets log",
      ("reference, not a record" in _ref, _ref.count("<b>All teams · "), _ref.count("qualifying now:"), page.find('<section id="retired"') < page.find('<section id="qlines-teams"'),
       'id="qlines-summary"' in page, 'id="qlines-bets"' in page, "Club 90 · section × direction summary" in page), (True, 5, 5, True, False, False, False))
# 2026-11-30 (Olu: simple reads): three tiles with short labels; the live one is the retired win margin history until a lane is live.
# 2026-12-01: the 2H over line in every game is live from nba_qlines_production.GO_LIVE; once its pair is listed it takes the live tile.
import nba_qlines_production as QP
PROD_LIVE = QP.PAIR in (QP.pairs() or {})
import nba_qlines_1h_production as Q1H
PROD_1H = Q1H.PAIR in (Q1H.pairs() or {})         # 2026-12-12: the 1H under every game is the Production row; its paper twin stays a Sandbox row
PROD_ANY = PROD_LIVE or PROD_1H
import nba_page as _NP
OWN_LISTED = sum(1 for _m in map(__import__, _NP.OWN_ROW_PRODUCTION) if _m.pairs())      # 2026-12-23: the lanes whose own row is the Production row
N_PROD = OWN_LISTED + (1 if PROD_ANY else 0)
check("three tiles: open bets, rules running, the live record (the 2H over line once it is listed, else the retired win margin history)",
      [re.sub(r"<[^>]+>", "", t) for t in re.findall(r'<div class="tile"><b[^>]*>.*?</b><span>(.*?)</span>', main)][:4],
      ["open bets", "rules running", "NBA 2H over · control · live" if PROD_LIVE else "win margin, retired · W–F–L"])
check("no filter chips: one table", ('data-filter="stage"' in main, 'data-filter="scope"' in main), (False, False))

print("\nthe Rules table")
r_prod = main[main.find('<section id="rules"'):main.find('<section id="retired"')]
ret_block = main[main.find('<section id="retired"'):main.find('<section id="qlines-teams"')]
spot = lambda h, k: re.findall(r'data-source="(spotter_[a-z_]+)" data-sport="nba_spotter"', h)          # noqa: E731
check("the Spotter boards are rows (2026-12-04): fade rebounds in Rules under Player props; spike, fade, threes, hold (2026-12-25) and fade minutes up (2026-12-29) under Retired",
      (spot(r_prod, 0), sorted(spot(ret_block, 0)), 'data-group="Player props"' in r_prod, "<section id=\"spotter\"" in main),
      (["spotter_fade_reb"], ["spotter_fade", "spotter_fade_minup", "spotter_hold", "spotter_hold_threes", "spotter_spike"], True, False))
r = r_prod + ret_block          # 2026-11-28: the version 3, 75% and version 5 paper rows moved from the Sandbox fold into the Retired block, records and details intact
rule_rows = re.findall(r'<details class="sp-rule[^"]*" id="([^"]+)" data-source="([^"]+)"[^>]*data-stage="(\w+)"', r)
check("the only Production row is the 2H over line in every game, once listed (the win margin lanes went back to the Sandbox 2026-11-28; their rows keep #wm-yes and #wm-no)",
      (sorted(x for x in rule_rows if x[2] == "production"), sorted(x[0] for x in rule_rows if x[0] in ("wm-yes", "wm-no"))),
      ([("qlines-2h-prod", "qlines_2H_over_blind", "production")] if PROD_LIVE else [("qlines-1h-prod", "qlines_1H_under_blind", "production")] if PROD_1H else [], ["wm-no", "wm-yes"]))
check("the four paper comparison rows (version 3 YES, 75% NO bid, version 5 YES and NO) are in the Retired block, not the Rules section",
      (sorted((x[1], x[2]) for x in rule_rows if x[2] == "sandbox" and x[1] in ("nba_wm_nofade_75", "nba_wm_nofade_v5", "nba_wm_yes_v3", "nba_wm_yes_v5")), 'id="wm-comparisons"' in ret_block,
       any(x in r_prod for x in ("wm-yes-v3-paper-row", "wm-no-75-row", "wm-no-v5-row", "wm-yes-v5-row"))),
      ([("nba_wm_nofade_75", "sandbox"), ("nba_wm_nofade_v5", "sandbox"), ("nba_wm_yes_v3", "sandbox"), ("nba_wm_yes_v5", "sandbox")], False, False))
check("columns (2026-11-30, Olu: simple reads): rule, live W–L, live ROI, control W–L, control ROI, settled",
      [re.sub(r"<[^>]+>", "", c) for c in re.findall(r'<span class="sp-cell[^"]*">(.*?)</span>', r_prod[r_prod.find("sp-head-line"):r_prod.find("</div>", r_prod.find("sp-head-line"))])],
      ["Rule", "W–L", "ROI", "Control W–L", "Control ROI", "Settled"])
check("the Rules section is ONE open table, no fold: Club 90's 36 rules, the margin paper lanes, and the 2H over Production row on top once listed",
      ('data-list="rules"' in r_prod, r_prod[:r_prod.find('data-list="rules"')].count('<details'), len(re.findall(r'data-sport="nba_qlines"', r_prod)),
       f"{N_PROD} in Production" in r_prod, len(re.findall(r'class="sp-rule nba-simple(?![^>]*data-log=)', r_prod)),      # not the point picks training log (2026-12-29)
       re.search(r'class="sp-rule nba-simple[^"]*"(?: id="([^"]+)")?', r_prod).group(1) == ("qlines-2h-prod" if PROD_LIVE else "qlines-1h-prod"), 'class="badge stage">Live · Production' in r_prod),
      # 2026-12-03: 13 losing over rules and YES 6-10 retired, 18 fades added: 23 kept Club 90 rules + 18 fades = 41 nba_qlines rows; + the 85% NO lane
      # 2026-12-04: the three 4Q under filtered rules retired, one fade added: 20 kept + 19 fades = 39; the twelve every-game controls are rows
      # too (the 2H over one is the Production row once listed): 50 or 51; + the 85% NO lane + three Spotter rows (hold, threes, fade rebounds)
      # + the two under-60c lanes (1H, 1Q) + the 2Q under 80c lane (task 12): 53 or 54 nba_qlines rows, 58 in all
      # 2026-12-10: 2Q under filtered + cushion and the 1H, 2Q, 4Q every-game fades retired (10+ settled, negative): 48 or 49, 53 in all
      # then eight more below zero after fees, retired early on review (3Q under, 2Q under value, 2H over, 2Q under 80c, 1H under,
      # 3Q under cushion, Fade · 4Q under, 1H under cushion): 40 or 41, 45 in all
      # 2026-12-11: Fade · 1H over · filtered and · value, 2H over · filtered · cushion (10+ settled, negative): 37 or 38, 42 in all
      # 2026-12-12: 1Q under · every game · under 60c (13 settled, negative): 36 or 37, 41 in all
      # 2026-12-18: 1H under 60c, Fade · 1H over · filtered · cushion, 4Q over value and cushion, Spotter threes, the 85% NO lane: 32 or 33, 35 in all
      # 2026-12-22: Fade · 1Q over · filtered (10 settled, negative): 31 or 32, 34 in all
      # 2026-12-28: 2H over · filtered · value (44 settled, behind its every-game control): 30 or 31, 33 in all
      # 2026-12-29: Spotter · fade · minutes up (15 settled, about break-even): 32 in all
      (True, 0, 30 if PROD_LIVE else 31, True, 32 + (1 if PROD_1H and not PROD_LIVE else 0), PROD_ANY, N_PROD > 0))
v3 = V3.load()
_v4p = V4P.load()
cur = _v4p if _v4p.get("since") else v3     # the record the page headlines: version 4 once it has a first night, else version 3
# 2026-12-04 (task 13, Olu: "I don't want things on the page that are not relevant"): a retired row shows its facts only: the record cells,
# market, dates, final record, control and the reason. No alternate exits, older versions, in-sample research, overlap or trade lists.
for _a in ("wm-yes", "wm-no"):
    _seg = r[r.find(f'id="{_a}"'):r.find('<details class="sp-rule', r.find(f'id="{_a}"') + 1)]
    check(f"{_a}: a retired row with its record cells and reason, no sub-folds",
          (bool(re.search(r'data-l="W–L">\d+–\d+', _seg)), "Why retired" in _seg, "Retired 2026-11-29" in _seg, _seg.count("<details"), "Alternate exits" in _seg,
           "Older versions" in _seg, "Last 30 trades" in _seg), (True, True, True, 0, False, False, False))
import nba_wm_nofade as N
nf = N.load()
latest = P.latest_read(C.load(), nf or {}, v3)
# The stale tag lived on the retired win margin rows' sub-folds, which left the page on 2026-12-04 (lean retired rows): none is drawn now.
check("no stale-tagged fold is left on the page (the retired rows carry no sub-folds since 2026-12-04)", "stale · last read" in r, False)
check("stale_tag: none inside the window, one past it",
      (P.stale_tag("2026-11-05T10:00:00+00:00", "2026-11-05T20:00:00+00:00"), bool(P.stale_tag("2026-11-04T22:15:00+00:00", "2026-11-05T23:52:00+00:00"))),
      ("", True))

print("\nresearch, games, retired, method")
check("no Observation section (2026-12-04): the win margin tracker, its comeback line, the ladder tracker and the Games board are retired, "
      "named in the Retired block with their data kept",
      ([x for x in ('id="observation"', 'id="tracker"', 'id="comeback-spread"', 'id="ladder"', 'id="games"', 'nba-observation') if x in page],
       all(x in ret_block for x in ('id="retired-boards"', "Ladder tracker", "<b>Games</b>", "Win margin tracker", "comeback underdog spread line",
                                    "2026-12-04", "data is kept"))), ([], True))
ret = main[main.find('<section id="retired"'):main.find('<section id="qlines-teams"')]
ret = ret_block
check("Retired is open (2026-12-04), right under the Rules, its rule rows in the same columns and one row per earlier lane",
      ('<details class="section-disclosure nba-retired" open>' in ret, 'data-list="retired"' in ret,
       ret.count("<tr data-lane=") == len(NB._retired_items()), main.find('<section id="retired"') < main.find('<section id="qlines-teams"')), (True, True, True, True))
check("the moneyline underdog's line is there with its record and reason",
      ('<tr data-lane="nba_ml_dog_tp50"' in ret, "36 settled events, 10 won" in ret, "fair in 3 periods" in ret), (True, True, True))
meth = main[main.find('<section id="qlines-teams"'):]
check("no Method section (2026-12-04, Olu: remove it): no method fold, no nav link; the three plain lines sit at the top of Rules",
      ('id="method"' in page, 'href="#method"' in page, 'id="how-read"' in page, "Read at 10 settled, decide at 30" in r and "about 30 minutes before the tip" in r),
      (False, False, False, True))

print("\nthe Chaos index reads the record the NBA page headlines")
idx = CB.index(list(CB.with_config(C.load()).get("lanes", {}).values()))
cells = lambda lane: [re.sub(r"<[^>]+>", "", c) for c in re.findall(r"<td[^>]*>(.*?)</td>", re.search(rf'<tr data-lane="{lane}">(.*?)</tr>', idx, re.S).group(1))]  # noqa: E731
check("every index row has the header's 8 cells", {len(cells(x)) for x in ("nba_winmargin_live", "nba_wm_nofade")}, {8})
if cur.get("since"):
    g = V3.no_games(cur)
    fills = [x for x in cur["rows"].values() if x["lane"] == V3.NO_LANE and not x.get("no_entry") and "profit" in x]
    check("NO fade: v3 entries, games, entries won, ROI",
          cells("nba_wm_nofade")[2:6], [str(len(fills)), str(C.stats(g)["n"]), str(sum(1 for x in fills if x["profit"] > 0)), NFB.pct(C.stats(g)["roi"])])
    yr = V3.yes_rows(cur)
    check("YES split: v3 entries, games, won, ROI",
          cells("nba_winmargin_live")[2:6], [str(len(yr)), str(len({x["event"] for x in yr})), str(C.stats(yr)["won"]), CB._pct(C.stats(yr)["roi"], sign=True)])
check("the index links land on the new rows", (CB.home_href("nba_winmargin_live"), CB.home_href("nba_ml_dog_tp50"), './nba.html#wm-no' in NFB.index_row()),
      ("./nba.html#wm-yes", "./nba.html#retired", True))

print("\nstyle rules")
check("no inline style or SVG in the lanes (the NBA page forbids both)", ("style=" in r, "<svg" in r), (False, False))
check("public copy passes the guard", sandbox_audit.COPY_RE.search(r + ret_block + meth), None)

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
