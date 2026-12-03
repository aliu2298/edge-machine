#!/usr/bin/env python3
"""The NBA Rules section as ONE open table (2026-11-30, Olu: "very simple reads"): six columns (Rule | Live W–L | Live ROI | Control W–L |
Control ROI | Settled), 10+ settled first then the rest greyed, each by live ROI; everything else in the row's details; the 2H over line in
every game at the top with a "Live · Production" tag once nba_qlines_production lists its pair; three short tiles. Offline."""
import re
import sys

import nba_page as NP
import nba_qlines_production as QP
import nba_simple as S

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(name, n, won, roi, control=None, prod=False):
    return dict(name=name, sport="nba_qlines", label=name, a=dict(n=n, won=won, roi_fee=roi), control=control, prod=prod, v="early" if n < 10 else "promising",
                meta=dict(label=name, kind="Rule"), market="m", stage_text="Sandbox · paper", read=f"{n} settled")


print("columns and cells")
check("exactly six columns; the paper columns are W–L and ROI (2026-12-03: only the Production row says Live)", S.HEAD, ("Rule", "W–L", "ROI", "Control W–L", "Control ROI", "Settled"))
c = S.cells(row("1Q under 59.5 · Nov 23 rules", 7, 5, 0.12, dict(n=20, won=15, ret=0.04)))
txt = [re.sub(r"<[^>]+>", "", x) for x in re.findall(r'data-l="[^"]+">(.*?)</span>', c)]
check("live W–L, live ROI, control W–L, control ROI, settled against the next read", txt, ["5–2", "+12.0%", "15–5", "+4.0%", "7 / 10"])
check("a lane with no control shows a dash", [re.sub(r"<[^>]+>", "", x) for x in re.findall(r'data-l="Control[^"]*">(.*?)</span>', S.cells(row("x", 12, 6, 0.0)))], ["—", "—"])
check("settled reads n / 10, then n / 30, then n", (S.settled(3), S.settled(12), S.settled(31)), ("3 / 10", "12 / 30", "31"))
check("a rule under 10 settled is tagged too early", "too early" in c, True)

print("\norder")
rows = [row("a", 3, 3, 0.9), row("b", 12, 7, 0.05), row("c", 15, 8, 0.10), row("d", 0, 0, None), row("p", 2, 1, 0.3, prod=True)]
check("Production first; then 10+ settled by live ROI; then the rest by live ROI, no record last", [r["name"] for r in S.order(rows)], ["p", "c", "b", "a", "d"])
h = S.rules_html({"rule_name": lambda r: r["label"], "market": None, "definition": lambda d, r: "", "recent": None, "compact": False}, {}, rows, None)
check("one open table, no fold above it", (h.count('data-list="rules"'), h[:h.find('data-list="rules"')].count("<details")), (1, 0))
check("early rows are greyed in the same table", h.count('class="sp-rule nba-simple is-early"'), 2)
check("percentages only", "$" in h, False)

print("\nthe Production row (fixture: the pair listed)")
listing = {QP.PAIR: dict(stage="production")}
live = {"pairs": {QP.PAIR: {"orders": [dict(st="won", w=1.0, r=0.25), dict(st="lost", w=1.0, r=-1.0), dict(st="open")]}}}
pr = NP.prod_rows(live, listing=listing)
check("the 2H over line in every game, in Production, with the follower's live record and no control",
      [(r["label"], r["prod"], r["a"]["n"], r["a"]["won"], r["control"]) for r in pr], [("NBA 2H over · control", True, 2, 1, None)])
check("before it is listed there is no Production row", NP.prod_rows(live, listing={}), [])
top = S.order(pr + [r for r in rows if not r["prod"]])[0]
check("it sits at the top with a Live · Production tag", (top["label"], "Live · Production" in S.cells(top)), ("NBA 2H over · control", True))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
