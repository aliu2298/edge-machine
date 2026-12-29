#!/usr/bin/env python3
"""Every live lane is on production.html (2026-11-29: the S&P 500 opening sweep ran live from Nov 18 and the page did not list it).

A live feed is an executor's public decisions or live-ledger snapshot in data/ (*_decisions.json, *_live.json). Each must be registered in
production_live.LIVE_FEEDS with its own-state lane(s), and each such lane must appear on the Production page by name: running, waiting for a
first bet, or as a Retired line. The sweep's live record is read from its decisions and counted in the one shared Production count."""
import glob
import os
import sys

import production_live as PL
import production_overview as PO

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


ROOT = os.path.dirname(os.path.abspath(__file__))
files = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "data", "*_decisions.json")) + glob.glob(os.path.join(ROOT, "data", "*_live.json")))
check("every live decisions / live-ledger file in data/ is registered with its lane(s)", [f for f in files if f not in PL.LIVE_FEEDS], [])

print("\nthe Production page lists every registered live lane")
import control_center
import production
import sandbox_track as T
from datetime import datetime, timezone
html = production.page(T.load(), T.load_stages(), production.load_feed(), "", now=datetime.now(timezone.utc),
                       **{k: v for k, v in control_center.inputs(runs=False).items()
                          if k in ("daily", "culture", "soccer_rules", "nba_value", "soccer_team_rules", "o35", "nba_wm", "top5_dip", "arg_dip",
                                   "challenger", "gasweek")})
import html as _h
text = _h.unescape(html)
for f, lanes in sorted(PL.LIVE_FEEDS.items()):
    for lane in lanes:
        check(f"{f}: {lane} ({PL.LANE_NAMES.get(lane, lane)}) is on production.html", PL.LANE_NAMES.get(lane, lane) in text, True)

print("\nthe S&P 500 opening sweep")
rows = PL.sp_sweep_rows()
check("its live rows are the executor's entered windows", len(rows) > 0, True)
check("it is a Retired own-state lane since Dec 22 (back in the Sandbox), not a running one",
      ("sp_sweep" in PO.OWN_RUNNING, "sp_sweep" in PO.OWN_RETIRED, PL.ENDED_LANES.get("sp_sweep")), (False, True, "Dec 22; paper lane retired Dec 29"))
t = PO.tally(rows, True)
check("its line on the page carries its live record", f'{t["won"]}–{t["lost"]}' in text, True)
fake = os.path.join(ROOT, "data", "_tmp_sweep_test.json")
import json
json.dump({"decisions": {
    "a": dict(lane="sp_sweep_10c", ticker="KXINX15M-26NOV181000-00", open="2026-11-18T14:45:00+00:00", outcome="entered", fill_side="no",
              fill_price=0.1, qty=10.0, sold=10.0, sold_price=0.3, result="yes"),
    "b": dict(lane="sp_sweep_10c", ticker="KXINX15M-26NOV181015-00", open="2026-11-18T15:00:00+00:00", outcome="entered", fill_side="yes",
              fill_price=0.1, qty=10.0, sold=0, result="no"),
    "c": dict(lane="sp_sweep_10c", ticker="KXINX15M-26NOV181030-00", open="2026-11-18T15:15:00+00:00", outcome="no_fill"),
    "d": dict(lane="sp_sweep_10c", ticker="KXINX15M-26NOV181045-00", open="2026-11-18T15:30:00+00:00", outcome="entered", fill_side="yes",
              fill_price=0.1, qty=10.0, sold=0)}}, open(fake, "w"))
try:
    got = PL.sp_sweep_rows(fake)
finally:
    os.remove(fake)
check("rows: sold at 3x is +200%, a settled loser -100%, a no-fill is no row, an unsettled window is open",
      [(r["st"], r["r"]) for r in got], [("won", 2.0), ("lost", -1.0), ("open", None)])

print("\nDaily Markets: one live row, the paper record beside it")
import swing15_build as S
cards, _note = S.c2_block(None)
row = next((c for c in cards if 'id="sw15-c2_10"' in c), "")
check("the 10c row is retired (2026-12-29), named from Nov 14, its live run kept inside it as history, no stop line",
      ('data-verdict="retired"' in row, "10c sell 3x · from Nov 14" in row, "Production · live" in row, "Live run, Nov 18 – Dec 22" in row, "Stop line" in row),
      (True, True, False, True, False))
check("no guarded phrase", __import__("sandbox_audit").COPY_RE.search(row + html), None)

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
