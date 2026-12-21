#!/usr/bin/env python3
"""Club 90 over fades (2026-12-03, Olu: "setup the fade for the control and filtered version -- ensure the naming carries it --- retire the losing
negative lanes"). The 13 losing over rules log nothing from FADE_FROM; their selection feeds a fade lane (NO on the same contract at the NO ask);
the five every-game over controls keep logging and each feeds its own fade; 2H over (live in Production) and every under are untouched; the
4Q over Nov 25 lanes keep running. Names carry the fade and its start date; the in-sample figure is in the details only. Offline."""
import re
import sys

import nba_index as NI
import nba_qlines as Q
import nba_qlines_build as B
import nba_simple as S
import nba_wm_yes610 as Y

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("which rules retire and which are faded")
check("13 over rules retire: v1 1H/1Q/2Q/3Q/4Q and both Nov 25 kinds of 1H/1Q/2Q/3Q", sorted(Q.OVER_RETIRED), sorted(
    [Q.lane(s, "over") for s in ("1H", "1Q", "2Q", "3Q", "4Q")] + [Q.lane_v2(s, "over", k) for s in ("1H", "1Q", "2Q", "3Q") for k in ("cushion", "value")]))
check("kept: the 1Q under rule, the 2H over value lane (2H over filtered retired 2026-12-10, cushion 2026-12-11; the two 4Q over Nov 25 lanes 2026-12-18)",
      [x in Q.RETIRED for x in (Q.lane_v2("4Q", "over", "cushion"), Q.lane_v2("4Q", "over", "value"), Q.lane("1Q", "under"), Q.lane("1Q", "under"),
                                Q.lane_v2("2H", "over", "value"))], [True, True, False, False, False])
check("19 fades: the five every-game over controls (not 2H over, live in Production), the 13 retired over rules and (Dec 4) the 4Q under filtered rule",
      (len(Q.FADE_LANES), Q.fade_lane(Q.lane("2H", "over", True)) in Q.FADE_LANES, Q.FADE_FROM), (19, False, "2026-12-03"))

print("\nthe engine")
st = Q.empty()
row = dict(id="qlines_1H_over:T1", rule=Q.lane("1H", "over"), ticker="T1", bid=0.60, ask=0.62, no_ask=0.41, price=0.62, side="yes", status="open",
           section="1H", direction="over", rung=104.5, night="2026-12-03")
new = []
Q._place(st, dict(row), "2026-12-03", new)
check("a retired rule logs nothing from FADE_FROM; its fade takes NO at the quoted NO ask",
      (st["rules"][Q.lane("1H", "over")]["picks"], [(p["side"], p["price"], p["faded_from"]) for p in st["rules"][Q.fade_lane(Q.lane("1H", "over"))]["picks"]]),
      ([], [("no", 0.41, Q.lane("1H", "over"))]))
st2 = Q.empty()
Q._place(st2, dict(row, no_ask=None), "2026-12-02", [])
check("before FADE_FROM the rule logs as before and nothing is faded",
      (len(st2["rules"][Q.lane("1H", "over")]["picks"]), st2["rules"][Q.fade_lane(Q.lane("1H", "over"))]["picks"]), (1, []))
check("no NO ask quoted: 1 minus the YES bid", Q.fade_price(dict(bid=0.6, no_ask=None)), 0.4)
blind = dict(row, id="qlines_2Q_over_blind:T2", rule=Q.lane("2Q", "over", True), ticker="T2")
st3 = Q.empty()
Q._place(st3, blind, "2026-12-03", [])
check("an every-game control keeps its own row and feeds its fade", (len(st3["rules"][Q.lane("2Q", "over", True)]["picks"]),
      len(st3["rules"][Q.fade_lane(Q.lane("2Q", "over", True))]["picks"])), (1, 1))
st4 = Q.empty()
Q._place(st4, dict(blind, rule=Q.lane("2H", "over", True), id="qlines_2H_over_blind:T3"), "2026-12-03", [])
check("the 2H over every-game control (live in Production) is logged as before and never faded",
      (len(st4["rules"][Q.lane("2H", "over", True)]["picks"]), sum(len(v["picks"]) for k, v in st4["rules"].items() if k.startswith("qlines_fade_"))), (1, 0))
f = Q.settle_row(dict(st["rules"][Q.fade_lane(Q.lane("1H", "over"))]["picks"][0]), 0.0)
check("the fade wins when the over misses, after the taker fee", (f["status"], round(f["profit"], 4)), ("won", round(1 - Q.cost(0.41), 4)))

print("\nnames and rows")
names = [B.fade_name(Q.empty(), s) for s in Q.FADE_SOURCES]
check("unique, each says Fade and its role (Olu 2026-12-03: by role, no date)", (len(set(names)), all(n.startswith("Fade · ") and (n.endswith(" · control") or " · filtered" in n) for n in names)), (19, True))
check("the control's fade and a rule's fade name what they fade",
      (B.fade_name(Q.empty(), Q.lane("1H", "over", True)), B.fade_name(Q.empty(), Q.lane("1H", "over")), B.fade_name(Q.empty(), Q.lane_v2("3Q", "over", "value"))),
      ("Fade · 1H over · control", "Fade · 1H over · filtered", "Fade · 3Q over · filtered · value"))
past = [dict(status="lost", bid=0.6, night="2026-11-30"), dict(status="won", bid=0.6, night="2026-11-30"), dict(status="lost", bid=0.6, night="2026-12-03"),
        dict(status="lost", bid=0.6, night="2026-11-23", backfilled=True)]
ins = B.in_sample_fade(past)
check("in-sample: the rule's settled live picks before FADE_FROM, NO at 1 minus the bid", (ins["n"], ins["won"], round(ins["roi"], 4)),
      (2, 1, round((1 - 2 * Q.cost(0.4)) / (2 * Q.cost(0.4)), 4)))
fr = {r["name"]: r for r in NI.fade_rows(Q.load())}
check("each filtered fade carries the every-game fade of the same line as its control (frozen where that fade retired 2026-12-10); the every-game fades have none",
      (fr[Q.fade_lane(Q.lane("1Q", "over"))]["control"]["label"], fr[Q.fade_lane(Q.lane("1H", "over"))]["control"]["label"],
       fr[Q.fade_lane(Q.lane("1H", "over", True))]["control"]), ("every game fade", "every game fade · frozen at its 2026-12-10 retirement", None))
check("the market says plainly what is bought", fr[Q.fade_lane(Q.lane("2Q", "over"))]["market"], "NO on 2nd quarter over 50.5")
check("the in-sample figure is in the details, labelled, not the headline", all("In-sample (not the record)" in r["detail_html"] and r["since"] == ("2026-12-05" if r["name"] == Q.fade_lane(Q.lane("4Q", "under")) else "2026-12-03")
                                                                              for r in fr.values()), True)
rows = {r["name"]: r for r in NI.rows(Q.load())}
check("the retired rows are retired with their reason (the 4Q over Nov 25 lanes too, from 2026-12-18)",
      (rows[Q.lane("1H", "over")]["v"], bool(rows[Q.lane("1H", "over")]["gone"]), rows[Q.lane_v2("4Q", "over", "cushion")]["v"] == "retired"), ("retired", True, True))

print("\nthe 4Q under filtered rules (2026-12-04)")
U, UC, UV = Q.lane("4Q", "under"), Q.lane_v2("4Q", "under", "cushion"), Q.lane_v2("4Q", "under", "value")
check("all three retire on Dec 4; the 4Q under every-game control keeps running; only the v1 rule is faded",
      ({x: Q.RETIRED_ON[x] for x in (U, UC, UV)}, Q.lane("4Q", "under", True) in Q.RETIRED, [Q.fade_lane(x) in Q.FADE_LANES for x in (U, UC, UV)]),
      ({U: "2026-12-04", UC: "2026-12-04", UV: "2026-12-04"}, False, [True, False, False]))
urow = dict(row, id="qlines_4Q_under:T9", rule=U, ticker="T9", section="4Q", direction="under", side="no", bid=0.80, ask=0.83, price=0.2, rung=61.5)
for night, want in (("2026-12-03", (1, 0)), ("2026-12-04", (0, 0)), ("2026-12-05", (0, 1))):
    su = Q.empty()
    Q._place(su, dict(urow), night, [])
    check(f"{night}: the rule logs {want[0]}, its fade {want[1]}", (len(su["rules"][U]["picks"]), len(su["rules"][Q.fade_lane(U)]["picks"])), want)
fp = su["rules"][Q.fade_lane(U)]["picks"][0]
check("the fade buys YES on the same contract at the YES ask", (fp["side"], fp["price"], fp["ticker"], fp["faded_from"]), ("yes", 0.83, "T9", U))
check("the fade wins when the under misses (the total went over)", Q.settle_row(dict(fp), 1.0)["status"], "won")
sv = Q.empty()
Q._place(sv, dict(urow, rule=UC, id="nba_qlines_v2_4Q_under_cushion:T9"), "2026-12-05", [])
check("the retired cushion version logs nothing and has no fade of its own", sum(len(v["picks"]) for v in sv["rules"].values()), 0)
fu = fr[Q.fade_lane(U)]
check("one fade row, named by role, a fresh record from Dec 5, YES on the 4Q over contract, the every-game 4Q over as its control",
      (fu["label"], fu["since"], fu["market"].startswith("YES on 4th quarter over"), fu["control"]["label"]),
      ("Fade · 4Q under · filtered", "2026-12-05", True, "every game 4Q over"))
check("the in-sample games are in the details only, never the record", ("In-sample (not the record)" in fu["detail_html"], fu["a"]["n"] == B.live_stats(B._picks(Q.load(), Q.fade_lane(U)))["n"]), (True, True))
uin = B.in_sample_fade([dict(direction="under", status="lost", ask=0.2, bid=0.18, night="2026-12-01"), dict(direction="under", status="won", ask=0.2, bid=0.18, night="2026-12-02"),
                        dict(direction="under", status="lost", ask=0.2, bid=0.18, night="2026-12-05")], U)
check("in-sample for an under rule: YES at the ask, before Dec 5 only", (uin["n"], uin["won"]), (2, 1))
check("the three retired rows carry the Dec 4 reason", [(rows[x]["v"], "2026-12-04" in rows[x]["gone"]) for x in (U, UC, UV)], [("retired", True)] * 3)

print("\nYES 6-10 and the page words")
_y = Y.run(Y.load("/nonexistent"), {"rows": [dict(id="late", night="2026-12-03", bucket="6-10")]})
check("NBA margin YES 6-10 takes nothing from 2026-12-03; its rows before stay", (Y.RETIRED_ON, "late" in (_y.get("rows") or {}),
      all(r["night"] < Y.RETIRED_ON for r in Y.rows(Y.load()))), ("2026-12-03", False, True))
check("the paper columns say W–L and ROI; only the Production row says Live", (S.HEAD[1:3], "Live · Production" in S.cells(dict(name="x", a=dict(n=1, won=1, roi_fee=0.1), prod=True))),
      (("W–L", "ROI"), True))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
