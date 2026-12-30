#!/usr/bin/env python3
"""Every cheap-side lane on its own page (2026-10-27, Olu: "Each strategy needs to be under its own
sport/event and arranged in the tab"): the chaos lanes on Tennis, NBA and NFL, the Sandbox's Chaos section
an index, every active lane visible without opening a fold, the nav listing every such page."""
import datetime as dt
import json
import os
import re
import sys

import chaos_build as CB
import chaos_lanes
import chaos_replay as C
import site_chrome as SC

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def folded(html, marker):
    """True when `marker` sits inside a <details> that is not open."""
    i = html.find(marker)
    if i < 0:
        return None
    opens = [m for m in re.finditer(r"<details([^>]*)>", html[:i])]
    depth = []
    for m in re.finditer(r"<details([^>]*)>|</details>", html[:i]):
        if m.group(0) == "</details>":
            depth and depth.pop()
        else:
            depth.append(" open" in (m.group(1) or ""))
    return any(not o for o in depth)


print("homes")
ids = [l["id"] for l in chaos_lanes.LANES]
check("every registered chaos lane has a home page", sorted(x for x in ids if x not in CB.HOME_OF), [])
check("the map", {p: list(v) for p, v in CB.HOMES.items()},
      {"tennis": ["challenger_won_here_hold", "challenger_cheap_hold_base", "challenger_cheap_split", "challenger_dog_tp30", "atp_coinflip_tp30"],
       "nba": ["nba_ml_dog_tp50", "nba_winmargin_live", "nba_winmargin_split", "nba_winmargin_split_insample", "nba_tt_cheap_tp30"],
       "nfl": ["cfb_home_dog_x4", "cfb_dog_tp50"]})
check("every home page is in the nav's Markets menu", all(p in SC.MARKET_GROUP for p in CB.HOMES), True)
check("and so are Culture, Daily Markets (Commodities' tab since 2026-11-08) and Fights",
      all(p in SC.MARKET_GROUP for p in ("culture", "daily_markets", "fights")), True)

print("\nthe sport pages")
import nfl_build
import tennis_build
import tab_activity
ARCHIVED = set(tab_activity.RETIRED_TABS)        # tabs archived by hand: their lanes leave the Sandbox index (tennis 2026-11-28)
pages = {"tennis": tennis_build.build(), "nfl": nfl_build.build()}
import nba_pace_build
if os.path.exists(nba_pace_build.SRC):
    pages["nba"] = nba_pace_build.build(json.load(open(nba_pace_build.SRC)))
for page, html in pages.items():
    first = re.search(r'<(?:section|details)[^>]*id="([^"]+)"', html[html.find("<main"):])
    if page not in ARCHIVED:                     # an archived tab's page (tennis 2026-11-28) keeps its records in whatever order it last had
        check(f"{page}: the cheap-side section is the first section of the page (the NBA page opens on its Rules index, 2026-11-28)",
              first and first.group(1), "rules" if (page == "nba" or not CB.has_live(page)) else "cheap-side")
    for lane in CB.HOMES[page]:
        L = next(x for x in chaos_lanes.LANES if x["id"] == lane)
        if L.get("retired"):
            if page == "nba":                    # 2026-12-04 (Olu: nothing hidden): the NBA Retired block is open, one row per lane
                _r = html[html.find('<section id="retired"'):html.find('<section id="qlines-teams"')]
                check(f"{page}: {lane} (retired) is a row of the open Retired block", f'<tr data-lane="{lane}"' in _r, True)
            else:
                check(f"{page}: {lane} (retired) is in the collapsed Retired block", folded(html, f'<li data-lane="{lane}"'), True)
        elif page == "tennis" and lane in (C.load().get("lanes") or {}):
            # 2026-11-11: the tennis page is one row per live lane (its baseline's result beside it); the rule, voids,
            # skips and trades sit in closed folds, and the baseline's own fold keeps its anchor.
            if L.get("baseline"):
                check(f"{page}: {lane} (baseline) is a closed fold with its anchor, not under Retired",
                      (folded(html, f'id="baseline-{lane}"'), f'<li data-lane="{lane}"' in html), (False, False))
            else:
                check(f"{page}: {lane} is one table row, its record visible without opening a fold",
                      (f'<tr data-lane="{lane}"' in html, folded(html, f'<tr data-lane="{lane}"')), (True, False))
        elif L.get("baseline") and lane in (C.load().get("lanes") or {}):
            check(f"{page}: {lane} (baseline) is its own open Baseline block, not under Retired",
                  (folded(html, f'id="baseline-{lane}" open>'), f'<li data-lane="{lane}"' in html), (False, False))
        elif L.get("insample") and page == "nba":
            # 2026-12-04 (task 13): the NBA retired rows show their facts only; the in-sample research folds left the page (the data stays).
            check(f"{page}: {lane} (in-sample) is not on the page any more", f'id="{L["id"].replace("_insample", "")}-insample"' in html, False)
        elif L.get("insample"):
            check(f"{page}: {lane} (in-sample) sits in its lane's in-sample fold", f'id="{L["id"].replace("_insample", "")}-insample"' in html or "nofade-insample" in html, True)
        elif page == "nba" and lane in (C.load().get("lanes") or {}):
            # 2026-11-05: an NBA lane is a Rules row, its record on the row itself (its words in the row's fold).
            check(f"{page}: {lane} is a Rules row, its record visible without opening a fold",
                  bool(re.search(rf'<details class="sp-rule[^"]*" id="[^"]+" data-source="{lane}"', html)), True)
        elif lane in (C.load().get("lanes") or {}):
            check(f"{page}: {lane}'s card is visible without opening a fold",
                  folded(html, f'<details class="section-disclosure" data-lane="{lane}" open>'), False)
check("nfl (2026-11-11, both college football lanes retired): no cheap-side section, no college football header, both in Retired",
      ('<section id="cheap-side">' in pages["nfl"], "<h3>College football</h3>" in pages["nfl"],
       pages["nfl"].find('<li data-lane="cfb_home_dog_x4"') > pages["nfl"].find('<section id="retired"') > 0), (False, False, True))

print("\nthe Sandbox index")
idx = CB.section()
check("an index: a row per lane, a link to each home, no lane cards", (
    all(f'data-lane="{x}"' in idx for x in ids if x in (C.load().get("lanes") or {}) and not
        next(l for l in chaos_lanes.LANES if l["id"] == x).get("baseline")),
    all(f'href="./{p}.html#cheap-side"' in idx or (p == "nba" and 'href="./nba.html#wm-yes"' in idx)
        or (not CB.has_live(p) and f'href="./{p}.html#retired"' in idx) for p in CB.HOMES),
    "Split v hold" in idx), (True, True, False))
check("challenger_dog_tp30 is marked retired there", "retired 2026-10-27" in idx, True)
check("the tennis lanes read retired 2026-11-28 there, linking to the Tennis page's Retired block", ("retired 2026-11-28" in idx, 'href="./tennis.html#retired"' in idx), (True, True))

print("\nthe retirement")
lane = next(x for x in chaos_lanes.LANES if x["id"] == "challenger_dog_tp30")
check("dated, with its record and reason", (lane["retired"]["on"], "45 settled, 13 won" in lane["retired"]["at"],
      "superseded by challenger_cheap_split" in lane["retired"]["reason"]), ("2026-10-27", True, True))
seen = []
fake_events = ["KXATPCHALLENGERMATCH-26OCT26AAABBB", "KXATPCHALLENGERMATCH-26OCT27CCCDDD"]
_le, _re = C.list_events, C.replay_event
C.list_events = lambda series, since, fetch, until=None: list(fake_events)
C.replay_event = lambda ln, series, event, fetch, now=None: (seen.append(event), ([], "not settled with a clean result"))[1]
try:
    st = C.empty()
    C.run(st, [lane], now=dt.datetime(2026, 10, 28, 10, tzinfo=C.UTC), fetch=None)
finally:
    C.list_events, C.replay_event = _le, _re
check("no event from its retirement night on is replayed; the night before still is", seen, ["KXATPCHALLENGERMATCH-26OCT26AAABBB"])
check("the ledger carries the retirement", st["lanes"]["challenger_dog_tp30"]["retired"]["on"], "2026-10-27")
tt = next(x for x in chaos_lanes.LANES if x["id"] == "nba_tt_cheap_tp30")
check("nba_tt_cheap_tp30 retired 2026-10-27 with its record", (tt["retired"]["on"], "145 settled, 26 won" in tt["retired"]["at"]),
      ("2026-10-27", True))
check("the NBA page lists nba_ml_dog_tp50 (retired 2026-11-01) and nba_tt_cheap_tp30 under Retired (open, 2026-12-04), no baseline block",
      ('<tr data-lane="nba_ml_dog_tp50"' in pages["nba"], '<tr data-lane="nba_tt_cheap_tp30"' in pages["nba"],
       'id="baseline-nba_ml_dog_tp50"' in pages["nba"]), (True, True, False))
rules = pages["nba"][pages["nba"].find('<section id="rules"'):pages["nba"].find('<section id="retired"')]
_ids = re.findall(r'<details class="sp-rule[^"]*" id="([^"]+)"(?![^>]*data-log=)', rules)      # not the point picks training log (2026-12-29): no rule
_ret = pages["nba"][pages["nba"].find('<section id="retired"'):pages["nba"].find('<section id="qlines-teams"')]
_cmp = ["wm-no-75-row", "wm-no-v5-row", "wm-yes-v3-paper-row", "wm-yes-v5-row"]
_old = ["wm-no", "wm-yes"]                     # the two Nov 8 rules, retired 2026-11-29
check("NBA: the Rules table lists no Production lane since 2026-11-28; since 2026-11-29 the two Nov 8 rules (#wm-yes, #wm-no) are in the Retired block, and its rows are the "
      "NBA margin YES 6-10 · Nov 29 rules paper lane (#wm-yes-610-row, 2026-11-28) and the NBA margin NO · first hour 85% · Nov 30 rules paper lane (#wm-no85-1h-row, 2026-11-29); the four paper comparison rows "
      "(version 3, 75%, version 5) are in the Retired block, each its own row (rows are ranked by sample size, so their order moves with the data)",
      (sorted(i for i in _ids if i not in _cmp), sorted(re.findall(r'<details class="sp-rule[^"]*" id="([^"]+)"', _ret)), [i for i in _ids if i in _cmp]), (sorted((["qlines-2h-prod"] if __import__("nba_qlines_production").PAIR in (__import__("nba_qlines_production").pairs() or {}) else [])
              + (["qlines-1h-prod"] if __import__("nba_qlines_1h_production").PAIR in (__import__("nba_qlines_1h_production").pairs() or {}) else [])
              ), sorted(_cmp + _old + ["wm-yes-610-row", "wm-no85-1h-row"]), []))     # 2026-12-18: the 85% NO lane retired     # 2026-12-03: YES 6-10 retired (a losing lane)       # 2026-12-01: + the 2H over Production row once listed

print("\nblind lanes demoted to baselines (2026-11-01, Olu: a lane needs a team or matchup filter)")
cfg = next(x for x in chaos_lanes.LANES if x["id"] == "cfb_dog_tp50")
check("cfb_dog_tp50: a baseline from 2026-11-01, retired 2026-11-11 with the lane it judged", (
    cfg["retired"]["on"], cfg["retired"]["at"], "baseline" in cfg), ("2026-11-11", "162 settled games; split +4.2%, hold -7.7%", False))
ml = next(x for x in chaos_lanes.LANES if x["id"] == "nba_ml_dog_tp50")
check("nba_ml_dog_tp50: retired 2026-11-01 as a blind baseline with no filtered lane to judge, its record at that date", (
    ml["retired"]["on"], ml["retired"]["at"], "fair in 3 periods" in ml["retired"]["reason"], "baseline" in ml),
    ("2026-11-01", "36 settled events, 10 won; split +2.4%, hold -20.7%", True, False))
stale = dict(lanes={"nba_ml_dog_tp50": dict(id="nba_ml_dog_tp50", baseline=dict(on="2026-11-01", at="x", reason="y"),
                                            replayed={}, trades=[], skipped={}, since="2026-10-25")})
check("a baseline mark left on the ledger from before its retirement is dropped, by the page and by the next replay",
      ("baseline" in CB.with_config(stale)["lanes"]["nba_ml_dog_tp50"],
       "baseline" in C.lane_state(stale, ml, dt.datetime(2026, 11, 2, tzinfo=C.UTC))), (False, False))
check("the win margin YES split is not demoted (its buckets came from tracker research)",
      next(x for x in chaos_lanes.LANES if x["id"] == "nba_winmargin_split").get("baseline"), None)
cfb = next(x for x in chaos_lanes.LANES if x["id"] == "challenger_cheap_hold_base")
seen_b = []
_le, _re = C.list_events, C.replay_event
C.list_events = lambda series, since, fetch, until=None: ["KXATPCHALLENGERMATCH-26NOV02AAABBB", "KXATPCHALLENGERMATCH-26NOV07CCCDDD"]
C.replay_event = lambda ln, series, event, fetch, now=None: (seen_b.append(event), ([], "not settled with a clean result"))[1]
try:
    st_b = C.empty()
    C.run(st_b, [cfb], now=dt.datetime(2026, 11, 8, 10, tzinfo=C.UTC), fetch=None)
finally:
    C.list_events, C.replay_event = _le, _re
check("a baseline keeps replaying every new night (a live baseline, unlike a retired lane)", seen_b,
      ["KXATPCHALLENGERMATCH-26NOV02AAABBB", "KXATPCHALLENGERMATCH-26NOV07CCCDDD"])
check("the ledger carries the baseline mark", st_b["lanes"]["challenger_cheap_hold_base"]["baseline"]["on"], "2026-11-02")
check("a baseline has no review status", CB.status_of(dict(baseline=cfb["baseline"]), 40), "baseline, not a lane")
check("the Challenger baseline has no index row and, retired with the tennis page 2026-11-28, no Baselines link",
      ('<tr data-lane="challenger_cheap_hold_base"' in idx, 'href="./tennis.html#baseline-challenger_cheap_hold_base"' in idx), (False, False))

print("\nCulture, Commodities and Fights: every active cheap-side lane visible")
import commodities_build
import culture_build
import fights_build
import fights_split
import mentions_split as MS
for name, html, cfgs in (("culture", culture_build.build(), culture_build.LIVE_CHEAP),   # the weekly and monthly mention lanes retired 2026-10-31: in a Retired fold
                         ("commodities", commodities_build.build(), MS.LIVE_COMMOD),   # WTI cheap YES retired 2026-11-04: in a Retired fold
                         ("fights", fights_build.build(), fights_split.LIVE)):     # the UFC lane retired 2026-11-03: in a Retired fold
    if name in ("commodities", "culture"):
        # 2026-11-11 (Olu: Culture the same way): each album lane is a row, closed on load, its card in the row's fold.
        # 2026-11-08 (Olu: Daily Markets, the Econ Daily design): each lane is a row of the Rules list, shown on load,
        # with its card in the row's fold.
        hidden = [c["lane"] for c in cfgs if folded(html, f'data-source="{c["lane"]}"') is not False
                  or f'id="{c["anchor"]}"' not in html]
        check(f"{name}: every lane is a row on the page and not folded", hidden, [])
        continue
    hidden = [c["lane"] for c in cfgs if folded(html, f'id="{c["anchor"]}"') is not False]
    check(f"{name}: every lane card on the page and not folded", hidden, [])
fights_html = fights_build.build()
check("fights: each live card says it is price band only (none since boxing became a baseline, 2026-11-04)",
      (fights_html.count("Price band only: becomes a baseline when a filtered fights lane exists."), len(fights_split.LIVE)), (0, 0))
check("fights: the boxing baseline is on the page, open, not folded, with no review status",
      ('id="baseline-boxing_cheap_dog" open' in fights_html, folded(fights_html, 'id="boxing-cheap-dog"'),
       "Baseline · Boxing cheap dog (blind, price band only)" in fights_html,
       "review at 10" in fights_html[fights_html.find('id="baseline-boxing_cheap_dog"'):fights_html.find('id="retired"')]),
      (True, False, True, False))
check("fights: the retired UFC lane sits in the collapsed Retired fold", folded(fights_html, 'id="ufc-dog"'), True)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
