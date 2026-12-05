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
check("one index (2026-12-04): the rules list, Retired open under it, the Club 90 summary, Observation (the win margin tracker only; the ladder tracker and the Games board retired 2026-12-04), method",
      ids, ["rules", "retired", "method", "qlines-teams"])
check("the jump pills: Rules, Retired, Method, Club 90 teams (the summary fold is gone, 2026-12-04)",
      re.findall(r'href="#([^"]+)"', re.findall(r'<nav class="toc".*?</nav>', page, re.S)[0]), ["rules", "retired", "method", "qlines-teams"])
_ref = page[page.find('<section id="qlines-teams"'):]
check("Club 90 team reference (2026-12-04): one fold under Method, labelled reference, the twelve All teams tables, who qualifies now; "
      "no summary fold, no duplicate rule table, no combined bets log",
      ("reference, not a record" in _ref, _ref.count("<b>All teams · "), _ref.count("Qualifying now"), page.find('<section id="method"') < page.find('<section id="qlines-teams"'),
       'id="qlines-summary"' in page, 'id="qlines-bets"' in page, "Club 90 · section × direction summary" in page), (True, 12, 6, True, False, False, False))
# 2026-11-30 (Olu: simple reads): three tiles with short labels; the live one is the retired win margin history until a lane is live.
# 2026-12-01: the 2H over line in every game is live from nba_qlines_production.GO_LIVE; once its pair is listed it takes the live tile.
import nba_qlines_production as QP
PROD_LIVE = QP.PAIR in (QP.pairs() or {})
check("three tiles: open bets, rules running, the live record (the 2H over line once it is listed, else the retired win margin history)",
      [re.sub(r"<[^>]+>", "", t) for t in re.findall(r'<div class="tile"><b[^>]*>.*?</b><span>(.*?)</span>', main)][:4],
      ["open bets", "rules running", "NBA 2H over · control · live" if PROD_LIVE else "win margin, retired · W–F–L"])
check("no filter chips: one table", ('data-filter="stage"' in main, 'data-filter="scope"' in main), (False, False))

print("\nthe Rules table")
r_prod = main[main.find('<section id="rules"'):main.find('<section id="retired"')]
ret_block = main[main.find('<section id="retired"'):main.find('<section id="method"')]
spot = lambda h, k: re.findall(r'data-source="(spotter_[a-z_]+)" data-sport="nba_spotter"', h)          # noqa: E731
check("the Spotter boards are rows (2026-12-04): hold and the two new lanes in Rules under Player props; spike and fade under Retired",
      (spot(r_prod, 0), sorted(spot(ret_block, 0)), 'data-group="Player props"' in r_prod, "<section id=\"spotter\"" in main),
      (["spotter_hold", "spotter_hold_threes", "spotter_fade_reb"], ["spotter_fade", "spotter_spike"], True, False))
r = r_prod + ret_block          # 2026-11-28: the version 3, 75% and version 5 paper rows moved from the Sandbox fold into the Retired block, records and details intact
rule_rows = re.findall(r'<details class="sp-rule[^"]*" id="([^"]+)" data-source="([^"]+)"[^>]*data-stage="(\w+)"', r)
check("the only Production row is the 2H over line in every game, once listed (the win margin lanes went back to the Sandbox 2026-11-28; their rows keep #wm-yes and #wm-no)",
      (sorted(x for x in rule_rows if x[2] == "production"), sorted(x[0] for x in rule_rows if x[0] in ("wm-yes", "wm-no"))),
      ([("qlines-2h-prod", "qlines_2H_over_blind", "production")] if PROD_LIVE else [], ["wm-no", "wm-yes"]))
check("the four paper comparison rows (version 3 YES, 75% NO bid, version 5 YES and NO) are in the Retired block, not the Rules section",
      (sorted((x[1], x[2]) for x in rule_rows if x[2] == "sandbox" and x[1] in ("nba_wm_nofade_75", "nba_wm_nofade_v5", "nba_wm_yes_v3", "nba_wm_yes_v5")), 'id="wm-comparisons"' in ret_block,
       any(x in r_prod for x in ("wm-yes-v3-paper-row", "wm-no-75-row", "wm-no-v5-row", "wm-yes-v5-row"))),
      ([("nba_wm_nofade_75", "sandbox"), ("nba_wm_nofade_v5", "sandbox"), ("nba_wm_yes_v3", "sandbox"), ("nba_wm_yes_v5", "sandbox")], False, False))
check("columns (2026-11-30, Olu: simple reads): rule, live W–L, live ROI, control W–L, control ROI, settled",
      [re.sub(r"<[^>]+>", "", c) for c in re.findall(r'<span class="sp-cell[^"]*">(.*?)</span>', r_prod[r_prod.find("sp-head-line"):r_prod.find("</div>", r_prod.find("sp-head-line"))])],
      ["Rule", "W–L", "ROI", "Control W–L", "Control ROI", "Settled"])
check("the Rules section is ONE open table, no fold: Club 90's 36 rules, the margin paper lanes, and the 2H over Production row on top once listed",
      ('data-list="rules"' in r_prod, r_prod[:r_prod.find('data-list="rules"')].count('<details'), len(re.findall(r'data-sport="nba_qlines"', r_prod)),
       f"{1 if PROD_LIVE else 0} in Production" in r_prod, len(re.findall(r'class="sp-rule nba-simple', r_prod)),
       re.search(r'class="sp-rule nba-simple[^"]*"(?: id="([^"]+)")?', r_prod).group(1) == "qlines-2h-prod", "Live · Production" in r_prod),
      # 2026-12-03: 13 losing over rules and YES 6-10 retired, 18 fades added: 23 kept Club 90 rules + 18 fades = 41 nba_qlines rows; + the 85% NO lane
      # 2026-12-04: the three 4Q under filtered rules retired, one fade added: 20 kept + 19 fades = 39; the twelve every-game controls are rows
      # too (the 2H over one is the Production row once listed): 50 or 51; + the 85% NO lane + three Spotter rows (hold, threes, fade rebounds)
      # + the two under-60c lanes (1H, 1Q) + the 2Q under 80c lane (task 12): 53 or 54 nba_qlines rows, 58 in all
      (True, 0, 53 if PROD_LIVE else 54, True, 58, PROD_LIVE, PROD_LIVE))
v3 = V3.load()
_v4p = V4P.load()
cur = _v4p if _v4p.get("since") else v3     # the record the page headlines: version 4 once it has a first night, else version 3
if cur.get("since"):
    yr = V3.yes_rows(cur)
    s = C.stats(yr)
    def _row(i):                       # one rule row, whatever order the rows are ranked in
        a = r.find(f'id="{i}"'); b = r.find('<details class="sp-rule', a + 1)
        return r[a:b if b > 0 else len(r)]
    yes = _row("wm-yes")
    check("YES: the version 3 record the card headlined (entries won, ROI, games for evidence)",
          (re.search(r'Entries won <b>([^<]*)</b>', yes).group(1), f'{s["won"]}/{s["n"]}',
           f'{len({x["event"] for x in yr})}/30' in yes), (f'{s["won"]}/{s["n"]}', f'{s["won"]}/{s["n"]}', True))
    g = V3.no_games(cur)
    no = _row("wm-no")
    check("NO fade: the version 3 games and ROI", (f'{C.stats(g)["n"]}/30' in no, L._pct(C.stats(g)["roi"]).replace("-", "−") in no
                                                     or L._pct(C.stats(g)["roi"]) in no), (True, True))
live = json.load(open("data/live_record.json")) if os.path.exists("data/live_record.json") else {}
yes_orders = (live.get("lanes") or {}).get("nba_wm_yes") or []
if yes_orders and all("src" in o for o in yes_orders):
    seg = r[r.find('id="wm-yes"'):r.find('<details class="sp-rule', r.find('id="wm-yes"') + 1)]
    check("YES live fills: the trades schema reads W–F–L, never 'exits pending'", ("exits pending" in seg, "legs 2x" in seg), (False, True))
elif yes_orders and not any(o["st"] == "sold" for o in yes_orders):
    check("YES live fills: held only, exits pending, until its sell fills are published",
          "exits pending" in r[r.find('id="wm-yes"'):r.find('id="wm-no"')], True)

print("\neach row's fold: the rule in two lines, the record, then collapsed sub-panels")
for anchor, want in (("wm-yes", ("Alternate exits", "Older versions", "In-sample research (not evidence)", "YES / NO overlap", "Last 30 trades")),
                     ("wm-no", ("Alternate exits", "Older versions", "In-sample research (not evidence)", "YES / NO overlap", "Last 30 trades"))):
    body = r[r.find(f'id="{anchor}"'):]
    nxt = body.find('<details class="sp-rule', 10)
    body = body[:nxt if nxt > 0 else len(body)]
    check(f"{anchor}: closed on load", re.search(rf'<details class="sp-rule[^"]*" id="{anchor}"[^>]*>', r).group(0).endswith(" open>"), False)
    check(f"{anchor}: two rule lines", body.count('class="sm sp-rule-line"'), 2)
    check(f"{anchor}: the sub-panels, in order", [t for t in re.findall(r"<summary><b>([^<]+)</b>", body) if t in want], list(want))
    check(f"{anchor}: no sub-panel starts open", [d for d in re.findall(r"<details[^>]*>", body)[1:] if " open" in d], [])
import nba_wm_nofade as N
nf = N.load()
latest = P.latest_read(C.load(), nf or {}, v3)
if P.stale_tag(nf.get("last_run"), latest):
    check("a table read well before the newest read on the page carries a stale tag with its read time",
          f'stale · last read {str(nf["last_run"])[:16].replace("T", " ")}Z' in r, True)
check("stale_tag: none inside the window, one past it",
      (P.stale_tag("2026-11-05T10:00:00+00:00", "2026-11-05T20:00:00+00:00"), bool(P.stale_tag("2026-11-04T22:15:00+00:00", "2026-11-05T23:52:00+00:00"))),
      ("", True))

print("\nresearch, games, retired, method")
check("no Observation section (2026-12-04): the win margin tracker, its comeback line, the ladder tracker and the Games board are retired, "
      "named in the Retired block with their data kept",
      ([x for x in ('id="observation"', 'id="tracker"', 'id="comeback-spread"', 'id="ladder"', 'id="games"', 'nba-observation') if x in page],
       all(x in ret_block for x in ('id="retired-boards"', "Ladder tracker", "<b>Games</b>", "Win margin tracker", "comeback underdog spread line",
                                    "2026-12-04", "data is kept"))), ([], True))
ret = main[main.find('<section id="retired"'):main.find('<section id="method"')]
ret = ret_block
check("Retired is open (2026-12-04), right under the Rules, its rule rows in the same columns and one row per earlier lane",
      ('<details class="section-disclosure nba-retired" open>' in ret, 'data-list="retired"' in ret,
       ret.count("<tr data-lane=") == len(NB._retired_items()), main.find('<section id="retired"') < main.find('<section id="method"')), (True, True, True, True))
check("the moneyline underdog's line is there with its record and reason",
      ('<tr data-lane="nba_ml_dog_tp50"' in ret, "36 settled events, 10 won" in ret, "fair in 3 periods" in ret), (True, True, True))
meth = main[main.find('<section id="method"'):]
check("the method fold holds How these lanes are read", ('id="how-read"' in meth, " open" in meth.split("<summary>")[0]), (True, False))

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
