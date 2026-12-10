#!/usr/bin/env python3
"""The NBA Rules list after 2026-12-04 (Olu: "I don't want anything hidden. I want to see everything on that list and with the proper naming."):
the twelve every-game controls are rows of their own, named by role; the two under-60c lanes (1H, 1Q) are new paper lanes on fresh records
from Dec 5 with the every-game lane as their control; the list reads market by market. Offline."""
import os
import sys

import nba_index as NI
import nba_qlines as Q
import nba_simple as S

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


st = Q.load()
print("the every-game controls")
cr = NI.control_rows(st)
check("twelve control rows, named by role, unique", (len(cr), len({r["label"] for r in cr}), sorted(r["label"] for r in cr)[:2]),
      (12, 12, ["1H over · control", "1H under · control"]))
check("a control row has no control of its own and reads its whole live record",
      ({r["control"] for r in cr}, all(r["a"]["n"] == NI.B.live_stats(NI.B.live(NI.B._picks(st, r["name"])))["n"] for r in cr)), ({None}, True))
check("the Production control can be left out (it is the Production row)", len(NI.control_rows(st, skip={Q.lane("2H", "over", True)})), 11)

print("\nthe under-60c lanes")
b = dict(id="qlines_1H_under_blind:T", rule=Q.lane("1H", "under", True), section="1H", direction="under", price=0.55, ticker="T", side="no", status="open")
check("an every-game 1H under row under 60c from Dec 5 is copied to the cheap lane; 60c, Dec 4 or another section is not",
      ((Q.cheap_row(b, "2026-12-05") or {}).get("rule"), Q.cheap_row(dict(b, price=0.60), "2026-12-05"), Q.cheap_row(b, "2026-12-04"),
       Q.cheap_row(dict(b, section="2H"), "2026-12-05"), Q.cheap_row(dict(b, direction="over"), "2026-12-05")),
      ("qlines_1H_under_cheap", None, None, None, None))
check("both lanes are in the state", all(k in Q.empty()["rules"] and k in st["rules"] for k in Q.CHEAP_LANES), True)
ch = {r["name"]: r for r in NI.cheap_rows(st)}
check("named by role, fresh from Dec 5, the every-game lane as the control, the look-back in the details only",
      ([ch[k]["label"] for k in Q.CHEAP_LANES], {r["since"] for r in ch.values()}, [r["control"]["label"] for r in ch.values()],
       all("Why it exists (in-sample, not its record)" in r["detail_html"] for r in ch.values())),
      (["1H under · every game · under 60c", "1Q under · every game · under 60c", "2Q under · every game · under 80c"], {"2026-12-05"},
       ["1H under · every game", "1Q under · every game", "2Q under · every game"], True))
check("pre-registered", (os.path.exists("docs/prereg_nba_qlines_under_cheap_2026-12-04.md"), os.path.exists("docs/prereg_nba_qlines_2q_under_cheap_2026-12-04.md")), (True, True))
b2 = dict(b, id="qlines_2Q_under_blind:T", rule=Q.lane("2Q", "under", True), section="2Q", price=0.75)
check("2Q under (task 12, 2026-12-04): its own 80c cap from Dec 5, line 63.5; 80c is out, 75c is in, and 75c stays out of the 60c lanes",
      ((Q.cheap_row(b2, "2026-12-05") or {}).get("rule"), Q.cheap_row(dict(b2, price=0.80), "2026-12-05"), Q.cheap_row(b2, "2026-12-04"),
       Q.cheap_row(dict(b, price=0.75), "2026-12-05"), Q.LINES["2Q"]["under"], "under 80c" in ch["qlines_2Q_under_cheap"]["market"],
       "21–3 at 73c" in ch["qlines_2Q_under_cheap"]["detail_html"] and "t +0.13" in ch["qlines_2Q_under_cheap"]["detail_html"]),
      ("qlines_2Q_under_cheap", None, None, None, 63.5, True, True))
check("the 2Q under filtered and cushion rules retired 2026-12-10 (10+ settled, negative); value keeps running",
      [Q.lane("2Q", "under") in Q.RETIRED] + [Q.lane_v2("2Q", "under", k) in Q.RETIRED for k in ("cushion", "value")], [True, True, False])

print("\nmarket by market")
rows = NI.rows(st) + NI.fade_rows(st) + cr + list(ch.values())
g = dict(S.grouped([r for r in rows if not r.get("gone")]))
check("the period groups in order, then win margin, then player props", list(S.GROUPS), ["1st quarter", "2nd quarter", "3rd quarter", "4th quarter",
                                                                                          "1st half", "2nd half", "Win margin", "Player props"])
check("1st half: unders (filtered, control, under 60c), then overs, then fades", [r["label"] for r in g["1st half"]],
      ["1H under · filtered", "1H under · filtered · cushion", "1H under · filtered · value", "1H under · control", "1H under · every game · under 60c",
       "1H over · control", "Fade · 1H over · filtered", "Fade · 1H over · filtered · cushion", "Fade · 1H over · filtered · value"])      # Fade · 1H over · control retired 2026-12-10
check("a Spotter board reads '110 / 200'; a retired row shows its count alone", (S.settled(110, 200), S.settled(7), S.settled(12)), ("110 / 200", "7 / 10", "12 / 30"))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
