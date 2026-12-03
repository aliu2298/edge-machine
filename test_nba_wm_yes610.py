#!/usr/bin/env python3
"""NBA margin YES 6-10 · Nov 29 rules (nba_wm_yes610.py, 2026-11-28): the 6-10 filter on the version 3 engine, the fresh start, the pooled
control on the same nights, the NBA page row, the Sandbox index line and the pre-registration file."""
import datetime as dt
import os
import re
import sys

import index_line
import nba_page as NP
import nba_wm_v4 as V4
import nba_wm_yes610 as Y
import sandbox_audit

FAILS = []
NOW = dt.datetime(2026, 11, 30, 12, tzinfo=dt.timezone.utc)


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def tr(i, ev, b, night="2026-11-29", ask=0.15, spread=0.02, share=0.80, ask_ok=True, path=((60, 31, 5),), won=False):
    return dict(id=i, event=ev, night=night, tip=1, team="BOS", bucket=b, ask=ask, spread=spread, eligible=True, team_share=share,
                ask_ok=ask_ok, path=[list(p) for p in path], won=won)


print("the rule: the version 3 YES rule on the 6-10 bucket only")
rows = [tr("a", "E1", "1-5"), tr("b", "E1", "6-10"), tr("c", "E1", "11-20"), tr("d", "E1", "21+"), tr("e", "E2", "6-10", ask=0.22),
        tr("f", "E2", "6-10", spread=0.06), tr("g", "E3", "6-10", ask_ok=False), tr("h", "E4", "6-10", night="2026-11-28"),
        tr("i", "E5", "6-10", share=0.95, path=((60, 46, 5),), won=True)]
ok, skips = V4.candidates(rows, Y.SINCE, Y.RULE_610)
check("only 6-10 in band, 5c spread, verified ask, from the Nov 29 slate; no matchup skip", (sorted(r["id"] for r in ok), skips), (["b", "i"], {"g": "unverified ask"}))
ok3, _s = V4.candidates(rows, Y.SINCE, V4.RULE_V3)
check("the version 3 rule on the same rows also takes 1-5", sorted(r["id"] for r in ok3), ["a", "b", "i"])
check("same engine terms as the v3 paper lane: sells 2x / 3x, no favourite skip",
      (Y.RULE_610["sells"], Y.RULE_610["max_fav"], Y.RULE_610["buckets"]), (V4.RULE_V3["sells"], None, ("6-10",)))

s = Y.run(Y.load("/nonexistent"), dict(rows=rows), NOW)
b, i = s["rows"]["b"], s["rows"]["i"]
check("its own lane, version, ledger and fresh start", (b["lane"], b["version"], s["since"], Y.PATH.endswith("nba_wm_yes610.json")),
      ("nba_wm_yes_610", "wm-yes-610-nov29", "2026-11-29", True))
check("a 31c print fills the 2x leg (30c), not the 3x (45c)", (b["filled_2x"], b["filled_3x"]), (True, False))
check("a 46c print fills both legs", (i["filled_2x"], i["filled_3x"]), (True, True))
check("fees: cost is the ask plus the taker fee, as the v3 paper lane", b["cost"], V4.trade(None, 0.15, False, V4.RULE_V3["sells"])["cost"])
again = Y.run(s, dict(rows=rows), NOW)
check("a row is never rewritten", (len(again["rows"]), again["rows"]["b"]), (2, b))

print("\nthe control: the pooled version 3 rule on the same nights")
v3p = V4.run(V4.load("/nonexistent", V4.RULE_V3), dict(rows=rows + [tr("z", "E9", "1-5", night="2026-11-30")]), NOW, V4.RULE_V3)
rs, cs, a, c = Y.summary(s, v3p)
check("control rows are the v3 rows on the lane's nights only", sorted(r["key"] for r in cs), ["a", "b", "i"])
check("the span is the first to the last night", (Y.span(rs), Y.span([])), ("2026-11-29", "from 2026-11-29 · none settled yet"))
check("read at 10, judge at 30", [Y.stage(n) for n in (9, 10, 30)], ["early", "read", "judge"])

print("\nthe NBA page row and panel")
row = NP.yes610_rows(s, v3p)[0]
check("one paper row, the unique name, its anchor, its control", (row["name"], row["label"], row["prod"], row["anchor"], row["control"]["n"]),
      ("nba_wm_yes_610", "NBA margin YES 6-10 · Nov 29 rules", False, "wm-yes-610-row", 3))
check("the read cell shows the date span", row["read"].endswith("· 2026-11-29"), True)
p = NP.yes610_panel(s, v3p)
check("the panel names the pre-registration, the hindsight caveat and the pooled control",
      all(x in p for x in (Y.PREREG, "Hindsight, not counted", "pooled", "Against its control")), True)
check("no guarded phrase, no dollar amounts, no inline style", (sandbox_audit.COPY_RE.search(p), "$" in p, "style=" in p), (None, False, False))

print("\nthe Sandbox index")
h = Y.index_html(s, v3p)
li = index_line.one_line(h)
check("one line, ONE row: the pooled control sits inside the lane's row (2026-11-29), the NBA link", ('id="wm-yes-610-index"' in li, h.count("<tr data-lane="), "./nba.html#wm-yes-610-row" in li), (True, 1, True))
check("the pooled row is labelled pooled", "1-5 + 6-10 pooled" in h, True)
check("no guarded phrase", sandbox_audit.COPY_RE.search(h), None)
check("retired 2026-12-03: the Sandbox index no longer lists it (its row is in the NBA page's Retired block)", '("nba_wm_yes610", "index_html")' in open("sandbox_build.py").read(), False)
check("the hourly workflow runs it and saves its ledger", all(x in open(".github/workflows/nba-wm-nofade.yml").read()
                                                              for x in ("python3 nba_wm_yes610.py", "--add data/nba_wm_yes610.json", "test_nba_wm_yes610.py")), True)

print("\npre-registered before the first entry")
txt = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), Y.PREREG)).read()
check("it names the lane, the bucket, the start, the read and judge points, the control and the hindsight",
      all(x in txt for x in ("nba_wm_yes_610", "NBA margin YES 6-10 · Nov 29 rules", "6-10", "2026-11-29", "10 settled entries", "30",
                             "pooled", "+5.3% on 130", "−12.6% on 136", "NOT counted")), True)
check("Olu is not named on the page copy", bool(re.search(r"\bOlu\b", p + h)), False)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
