#!/usr/bin/env python3
"""Club 90 ranked live tables (nba_qlines_build.live_tables, 2026-11-28): live entries only, ROI after fees ranking with ties to the larger settled count,
the "Too early (under 10 settled)" divider, unique line names used the same way on the NBA page's Rules rows, the "incl. backfill" labels, no amounts.
Since 2026-11-29 a rule and its control are ONE row: the control sits beside the rule, never on its own row."""
import re
import sys

import nba_index as NI
import nba_qlines as Q
import nba_qlines_build as B
import sandbox_audit

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def pick(rule, night, rung, won, price=0.80, backfilled=False, open_=False):
    p = dict(rule=rule, night=night, rung=rung, price=price, fee_in=0.01, status="open" if open_ else ("won" if won else "lost"),
             profit=None if open_ else ((1 - price - 0.01) if won else -(price + 0.01)), payout=None if open_ else (1.0 if won else 0.0), game="BOS @ NYK", section=rule.split("_")[-3] if rule.endswith("blind") else "1H", direction="over", line=rung, start=night + "T23:00:00+00:00", id=f"{rule}:{night}:{rung}:{won}:{open_}")
    if backfilled:
        p["backfilled"] = True
    return p


st = Q.empty()
R = st["rules"]
L = lambda sec, d: Q.lane(sec, d)                                        # noqa: E731
C = lambda sec, d: Q.lane(sec, d, True)                                  # noqa: E731
# rules (the 90% filter, the Nov 23 rules): one with 12 settled live (11-1) plus 5 backfilled losses that must stay out of the live record
R[L("1Q", "under")]["picks"] = ([pick(L("1Q", "under"), "2026-11-24", 59.5, True) for _ in range(11)] + [pick(L("1Q", "under"), "2026-11-25", 58.5, False)]
                                + [pick(L("1Q", "under"), "2026-11-23", 59.5, False, backfilled=True) for _ in range(5)])
# two rules with the same ROI (all won, same price): the larger settled count ranks first
R[L("2Q", "under")]["picks"] = [pick(L("2Q", "under"), "2026-11-24", 63.5, True) for _ in range(14)]
R[L("4Q", "under")]["picks"] = [pick(L("4Q", "under"), "2026-11-24", 62.5, True) for _ in range(10)]
# a rule under 10 settled with the best ROI: still below the divider
R[L("2H", "over")]["picks"] = [pick(L("2H", "over"), "2026-11-24", 100.5, True, price=0.5) for _ in range(5)] + [pick(L("2H", "over"), "2026-11-26", 100.5, False, open_=True)]
# the Nov 25 rules on 1H over, plus a backfill-only rule that has no live entry
R[L("1H", "over")]["picks"] = [pick(L("1H", "over"), "2026-11-25", 104.5, True), pick(L("1H", "over"), "2026-11-25", 105.5, False)]
R[Q.lane_v2("1H", "over", "cushion")]["picks"] = [pick(Q.lane_v2("1H", "over", "cushion"), "2026-11-27", 105.5, False)]
R[Q.lane_v2("1H", "over", "value")]["picks"] = [pick(Q.lane_v2("1H", "over", "value"), "2026-11-27", 104.5, True)]
R[L("3Q", "under")]["picks"] = [pick(L("3Q", "under"), "2026-11-23", 64.5, True, backfilled=True)]
# controls (every game): 1Q under with a backfilled night and live nights before and after Nov 25; 1H over the same
R[C("1Q", "under")]["picks"] = ([pick(C("1Q", "under"), "2026-11-23", 59.5, True, backfilled=True), pick(C("1Q", "under"), "2026-11-24", 59.5, False)]
                                + [pick(C("1Q", "under"), "2026-11-27", 59.5, True) for _ in range(3)])
R[C("1H", "over")]["picks"] = [pick(C("1H", "over"), "2026-11-24", 104.5, False), pick(C("1H", "over"), "2026-11-27", 104.5, True)]

print("live entries only")
s = B.live_stats(R[L("1Q", "under")]["picks"])
check("the 5 backfilled losses stay out: 11-1 on 12 settled, from the first live night", (s["won"], s["n"], s["since"], s["nights"]), (11, 12, "2026-11-24", 2))
check("ROI after fees is sum(profit) / sum(price + fee in)", round(s["roi"], 6), round((11 * 0.19 - 0.81) / (12 * 0.81), 6))
check("with the backfill: 11-6 on 17", (B.live_stats(R[L("1Q", "under")]["picks"], True)["won"], B.live_stats(R[L("1Q", "under")]["picks"], True)["n"]), (11, 17))
check("a rule with only backfilled entries has no row", any(it["rule"] == L("3Q", "under") for it in B.live_items(st)), False)
check("open entries are counted, not settled", (B.live_stats(R[L("2H", "over")]["picks"])["open"], B.live_stats(R[L("2H", "over")]["picks"])["n"]), (1, 5))

print("\none row per rule, its control inside it (2026-11-29)")
items = B.live_items(st)
check("no control is its own row", any(it["rule"].endswith("_blind") for it in items), False)
pr = B.pair(st, "1Q", "under", "v1")
check("the Nov 23 rule's control counts every live night; with the backfill, the backfilled night too",
      ((pr["control"]["won"], pr["control"]["n"]), (pr["control_all"]["won"], pr["control_all"]["n"]), pr["backfill"]), ((3, 4), (4, 5), True))
pv = B.pair(st, "1H", "over", "value")
check("a Nov 25 rule's control starts on Nov 25 (the same nights as the rule)", (pv["control"]["won"], pv["control"]["n"]), (1, 1))
check("the 2H over Nov 23 rule names its every-game record as chosen for Production (in Production only once the stages file says so)", [(it.get("prod"), it.get("prod_note") in ("in Production", "chosen for Production, not live yet")) for it in items if it["rule"] == L("2H", "over")],
      [(B.PROD_CONTROL[("2H", "over", "v1")], True)])

print("\nranking and the divider")
read, early = B.ranked(items)
check("10+ settled ranked by the rule's ROI, ties to the larger settled count; under 10 below", ([it["rule"] for it in read], [it["rule"] for it in early]),
      ([L("2Q", "under"), L("4Q", "under"), L("1Q", "under")], [L("2H", "over"), Q.lane_v2("1H", "over", "value"), L("1H", "over"), Q.lane_v2("1H", "over", "cushion")]))
h = B.live_table(st)
names = re.findall(r'<tr data-rule="[^"]+"><td><b>([^<]+)</b>', h)
div = h.find("Too early (under 10 settled)")
check("the divider sits between the read rows and the early rows", (div > h.find(names[2]), div < h.find(names[3])), (True, True))
check("both records head the table: with 90% filter and every game (control)", ("With 90% filter · W–L" in h, "Every game (control) · W–L" in h), (True, True))
check("a rule with no settled entry ranks last", B.ranked([dict(rule="a", name="a", s=dict(roi=None, n=0)), dict(rule="b", name="b", s=dict(roi=-1.0, n=1))])[1][-1]["rule"], "a")

print("\nnames")
check("the name says the line and its role, no date (2026-12-03); the rungs are in the details", (B.line_name(st, "1Q", "under", "v1"), B.rungs(st, "1Q", "under", "v1")),
      ("1Q under · filtered", "58.5/59.5"))
check("a rule with no entry is named the same way", B.line_name(st, "3Q", "over", "value"), "3Q over · filtered · value")
every = [B.line_name(st, sec, d, k) for sec in Q.SECTIONS for d in Q.DIRS for k in ("v1", "cushion", "value")]
check("names are unique across all 36 rules", len(set(every)), 36)
rows = NI.rows(st)
check("the NBA page's Rules rows: 36, no control row, the same plain names", (len(rows), any(r["name"].endswith("_blind") for r in rows),
      {r["name"]: r["label"] for r in rows}[L("1Q", "under")]), (36, False, "1Q under · filtered"))
lab = {r["name"]: r for r in rows}
check("the row's record is the rule's live record; the read cell keeps live and incl. backfill",
      ((lab[L("1Q", "under")]["a"]["won"], lab[L("1Q", "under")]["a"]["n"]), lab[L("1Q", "under")]["read"]),
      ((11, 12), "12 · read at 30 · live 11–1 · incl. Nov 23 backfill 11–6"))
check("the control sits in the row", (lab[L("1Q", "under")]["control"]["n"], NI.control_cell(lab[L("1Q", "under")]).startswith("every game: 3-1")), (4, True))
check("the details show both side by side", ("With 90% filter" in lab[L("1Q", "under")]["detail_html"], "Every game (control)" in lab[L("1Q", "under")]["detail_html"],
      "Incl. Nov 23 backfill" in lab[L("1Q", "under")]["detail_html"]), (True, True, True))

print("\nthe section")
sec = B.section(st, {"games": []})
check("the live table opens the Club 90 section, before the combined version lines",
      0 < sec.find('id="qlines-live"') < sec.find('class="sm club-version"'), True)
check("one table, no separate controls table", ("Club 90 rules, each beside its control" in sec, "Controls (every game" in sec), (True, False))
check("the combined lines are labelled incl. Nov 23 backfill", ("filtered · incl. Nov 23 backfill" in sec, "All sections (incl. Nov 23 backfill):" in sec), (True, True))
live_html = B.live_tables(st)
check("no dollar amounts, no profit column, no guarded phrase", ("$" in live_html, "Profit" in live_html, sandbox_audit.COPY_RE.search(live_html)), (False, False, None))
clean = Q.empty()
check("an empty ledger renders, with no backfill label", ("No live entry yet." in B.live_tables(clean), "backfill" in B.section(clean, {"games": []})), (True, False))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
