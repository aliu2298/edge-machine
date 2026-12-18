#!/usr/bin/env python3
"""The two Nov 8 win margin rules retired (2026-11-29): both rows move to the NBA page's Retired block with their records and a dated reason;
their replay (nba_wm_v4prod) takes no decision from the night of 2026-11-29 on; the ledgers and the lanes that read other replays keep running."""
import re
import sys

import nba_page as P
import nba_pace_build
import nba_wm_v3 as V3
import nba_wm_v4prod as V4P

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("the replay stops")
check("retired from the night of 2026-11-29", V4P.RETIRED_ON, "2026-11-29")
# 2026-11-29T01:00Z is the night of Nov 28 (ET); 2026-11-30T01:00Z the night of Nov 29.
check("a Nov 28 night decision is still replayed; a Nov 29 one is not; other versions never",
      (V4P.take(dict(bot_version="wm-yes-v4", tip="2026-11-29T01:00:00Z")), V4P.take(dict(bot_version="wm-nofade-v4", tip="2026-11-30T01:00:00Z")),
       V4P.take(dict(bot_version="wm-yes-v3", tip="2026-11-20T01:00:00Z"))), (True, False, False))
st = V4P.load()
check("the ledger and its rows stay", (len(V4P.yes_rows(st)) > 0, len(V4P.no_games(st)) > 0), (True, True))
check("no replayed row is from the retirement night on", [r["night"] for r in st["rows"].values() if r["night"] >= V4P.RETIRED_ON], [])
check("the replay engine is the version 3 one, untouched", V4P.CFG["take"] is V4P.take and V3.CFG["take"] is not V4P.take, True)

print("\nthe NBA page")
h = nba_pace_build.build()
rules = h[h.find('<section id="rules"'):h.find('<section id="retired"')]        # 2026-12-04: Retired sits right under the Rules
ret = h[h.find('<section id="retired"'):h.find('<section id="qlines-teams"')]
for anchor, name in (("wm-yes", "NBA margin YES · Nov 8 rules"), ("wm-no", "NBA margin NO · Nov 8 rules")):
    m = re.search(rf'<details class="sp-rule[^"]*" id="{anchor}".*?</summary>', ret, re.S)
    check(f"{name}: in the Retired block, not in Rules, with its record", (f'id="{anchor}"' in rules, bool(m) and name in m.group(0),
          bool(m) and bool(re.search(r'data-l="W–L">\d+–\d+', m.group(0)))), (False, True, True))     # the Rules columns (2026-12-04)
check("the YES live record is labelled won–flat–lost (22 flat exits within 2%)", "YES 147–22–192 (won–flat–lost) +3.4%" in P.RETIRE_REASON, True)
check("the dated reason shows on both", ret.count("Retired 2026-11-29: the in-game price spike") >= 2 and P.RETIRE_REASON.startswith("Retired 2026-11-29: "), True)
check("the lanes that read other replays sit in the Retired block (YES 6-10 retired 2026-12-03, NO first hour 85% 2026-12-18)", ('id="wm-no85-1h-row"' in ret, 'id="wm-yes-610-row"' in ret), (True, True))
tiles = h[h.find('class="tiles sp-tiles"'):h.find('class="tiles sp-tiles"') + 1500]
import nba_qlines_production as _QP
_live = _QP.PAIR in (_QP.pairs() or {})                   # 2026-12-01: the 2H over line in every game takes the live tile once listed
check("the live tile is the retired win margin history while no NBA lane is live, the 2H over line once it is; no since-Production tile",
      ("win margin, retired · W–F–L" in tiles, "NBA 2H over · control · live" in tiles, "since Production" in tiles), (not _live, _live, False))
import nba_qlines_build as QB
check("the 2H over control takes the live tile only once nba_qlines_production lists its pair (never data/stages.json)",
      (QB.prod_pair("2H", "over", "v1", listing={}), QB.prod_pair("2H", "over", "v1", listing={"qlines_2H_over_blind|nba_2h": {"stage": "production"}}),
       QB.prod_note("2H", "over", "v1", listing={})), (None, "qlines_2H_over_blind|nba_2h", "chosen for Production, not live yet"))
check("no name in the copy", bool(re.search(r"\bOlu\b", re.sub(r"<!--.*?-->", "", h))), False)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
