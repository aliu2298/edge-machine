#!/usr/bin/env python3
"""Club 90 ranked live tables (nba_qlines_build.live_tables, 2026-11-28): live entries only, ROI after fees ranking with ties to the larger settled count,
the "Too early (under 10 settled)" divider, unique line names used the same way on the NBA page's Rules rows, the "incl. backfill" labels, no amounts."""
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
# a control with 12 settled live: 11 won, 1 lost; plus 5 backfilled losses that must stay out
R[Q.lane("1Q", "under", True)]["picks"] = ([pick(Q.lane("1Q", "under", True), "2026-11-24", 59.5, True) for _ in range(11)]
                                          + [pick(Q.lane("1Q", "under", True), "2026-11-25", 58.5, False)]
                                          + [pick(Q.lane("1Q", "under", True), "2026-11-23", 59.5, False, backfilled=True) for _ in range(5)])
# two controls with the same ROI (all won, same price): the larger settled count ranks first
R[Q.lane("2Q", "under", True)]["picks"] = [pick(Q.lane("2Q", "under", True), "2026-11-24", 63.5, True) for _ in range(14)]
R[Q.lane("4Q", "under", True)]["picks"] = [pick(Q.lane("4Q", "under", True), "2026-11-24", 62.5, True) for _ in range(10)]
# a control under 10 settled, with the best ROI: still below the divider
R[Q.lane("2H", "over", True)]["picks"] = [pick(Q.lane("2H", "over", True), "2026-11-24", 100.5, True, price=0.5) for _ in range(5)] + \
                                         [pick(Q.lane("2H", "over", True), "2026-11-26", 100.5, False, open_=True)]
# picks: v1 and both v2 kinds on the same section and direction, plus a backfill-only rule that has no live entry
R[Q.lane("1H", "over")]["picks"] = [pick(Q.lane("1H", "over"), "2026-11-25", 104.5, True), pick(Q.lane("1H", "over"), "2026-11-25", 105.5, False)]
R[Q.lane_v2("1H", "over", "cushion")]["picks"] = [pick(Q.lane_v2("1H", "over", "cushion"), "2026-11-27", 105.5, False)]
R[Q.lane_v2("1H", "over", "value")]["picks"] = [pick(Q.lane_v2("1H", "over", "value"), "2026-11-27", 104.5, True)]
R[Q.lane("3Q", "under")]["picks"] = [pick(Q.lane("3Q", "under"), "2026-11-23", 64.5, True, backfilled=True)]

print("live entries only")
s = B.live_stats(R[Q.lane("1Q", "under", True)]["picks"])
check("the 5 backfilled losses stay out: 11-1 on 12 settled, from the first live night", (s["won"], s["n"], s["since"], s["nights"]), (11, 12, "2026-11-24", 2))
check("ROI after fees is sum(profit) / sum(price + fee in)", round(s["roi"], 6), round((11 * 0.19 - 0.81) / (12 * 0.81), 6))
check("a rule with only backfilled entries has no row", any(it["rule"] == Q.lane("3Q", "under") for it in B.live_items(st)), False)
check("open entries are counted, not settled", (B.live_stats(R[Q.lane("2H", "over", True)]["picks"])["open"], B.live_stats(R[Q.lane("2H", "over", True)]["picks"])["n"]), (1, 5))

print("\nranking and the divider")
read, early = B.ranked(B.live_items(st, True))
check("10+ settled ranked by ROI, ties to the larger settled count; under 10 below", ([it["rule"] for it in read], [it["rule"] for it in early]),
      ([Q.lane("2Q", "under", True), Q.lane("4Q", "under", True), Q.lane("1Q", "under", True)], [Q.lane("2H", "over", True)]))
h = B.live_table(st, True)
names = re.findall(r'<tr data-rule="[^"]+"><td><b>([^<]+)</b>', h)
div = h.find("Too early (under 10 settled)")
check("the divider sits between the read rows and the early rows", (div > h.find(names[2]), div < h.find(names[3])), (True, True))
pr, pe = B.ranked(B.live_items(st))
check("the picks table holds v1 and v2 only, none read yet, ranked best first",
      [it["rule"] for it in pe], [Q.lane_v2("1H", "over", "value"), Q.lane("1H", "over"), Q.lane_v2("1H", "over", "cushion")])
check("a rule with no settled entry ranks last", B.ranked([dict(rule="a", name="a", s=dict(roi=None, n=0)), dict(rule="b", name="b", s=dict(roi=-1.0, n=1))])[1][-1]["rule"], "a")

print("\nnames")
check("the name shows every rung it covers and its dated rules", (B.line_name(st, "1Q", "under", "control"), B.line_name(st, "1H", "over", "v1")),
      ("1Q under 58.5/59.5 · control", "1H over 104.5/105.5 · Nov 23 rules"))
check("a rule with no entry is named by its configured line", B.line_name(st, "3Q", "over", "value"), "3Q over 53.5 · Nov 25 value rules")
every = [B.line_name(st, sec, d, k) for sec in Q.SECTIONS for d in Q.DIRS for k, _l in B.KINDS]
check("names are unique across all 48 rules", len(set(every)), 48)
rows = NI.rows(st)
check("the NBA page's Rules rows (the whole record) name the backfill they pool in (2026-11-29)", {r["name"]: r["label"] for r in rows}[Q.lane("1Q", "under", True)], "1Q under 58.5/59.5 · control · incl. Nov 23 backfill")
lab = {r["name"]: (r["label"], r["read"]) for r in rows}
check("a Rules row whose record includes backfill says so in its name and states its span; a live-only one does not",
      (lab[Q.lane("1Q", "under", True)][0].endswith("incl. Nov 23 backfill"), " to " in lab[Q.lane("1Q", "under", True)][1],
       "backfill" in lab[Q.lane("2Q", "under", True)][0]), (True, True, False))

print("\nthe section")
sec = B.section(st, {"games": []})
check("the live tables open the Club 90 section, before the combined version lines",
      0 < sec.find('id="qlines-live"') < sec.find('class="sm club-version"'), True)
check("both titles", ("Club 90 picks" in sec, "Controls (every game&#x27;s line)" in sec or "Controls (every game's line)" in sec), (True, True))
check("the combined lines are labelled incl. Nov 23 backfill", ("Nov 23 rules · incl. Nov 23 backfill" in sec, "All sections (incl. Nov 23 backfill):" in sec), (True, True))
live_html = B.live_tables(st)
check("no dollar amounts, no profit column, no guarded phrase", ("$" in live_html, "Profit" in live_html, sandbox_audit.COPY_RE.search(live_html)), (False, False, None))
clean = Q.empty()
check("an empty ledger renders, with no backfill label", ("No live entry yet." in B.live_tables(clean), "backfill" in B.section(clean, {"games": []})), (True, False))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
