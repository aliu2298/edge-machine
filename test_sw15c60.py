#!/usr/bin/env python3
"""S&P 500 opening sweep · 20c bid, cancel at 60 s (sw15c60.py, 2026-12-06): honest fills on trade prints (below 20c inside 60 s; a touch at 20c is not a fill), the sale at 60c
or above after the fill (a touch of 60c sells), held to settlement otherwise, the fresh record from Dec 7, the parent's paper record on the same windows as the control,
and the page row (parent flagged, control inside, percentages). Offline."""
import sys

import sw15c60 as S
import sw15c2 as C2
import swing15 as W

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


OPEN = "2026-12-07T14:30:00+00:00"
O = W._ts(OPEN)


def win(result="yes", opened=OPEN, tk="KXINX15M-26DEC070930-X"):
    return dict(open=opened, day="2026-12-07", ticker=tk, result=result, series="KXINX15M")


def pr(dt_s, yes, n=10.0, taker="no"):
    return (O + dt_s, yes, n, taker)


print("the fill: a trade BELOW 20c inside the first 60 seconds")
f = S.play(win(), [pr(10, 0.18)])
check("a YES print at 18c at 10 s fills the YES bid", (f["side"], f["fill_s"]), ("yes", 10.0))
check("a touch at exactly 20c is not a fill", S.play(win(), [pr(10, 0.20, 500)]), None)
check("a print below 20c after 60 s is not a fill (the bid is cancelled)", S.play(win(), [pr(61, 0.10)]), None)
check("a print at 59 s counts", S.play(win(), [pr(59, 0.10)]) is not None, True)
n = S.play(win("no"), [pr(12, 0.83)])
check("a NO bid fills when YES trades above 80c (NO below 20c)", (n["side"], n["fill_s"]), ("no", 12.0))
both = S.play(win(), [pr(20, 0.85), pr(5, 0.15)])
check("both sides filling: the earlier fill is the bet", both["side"], "yes")

print("\\nthe sale: a later trade at 60c or above")
sold = S.play(win("no"), [pr(10, 0.18), pr(200, 0.62)])
check("a trade at 62c, 60+ s after the fill, sells at 60c: +200% with no fee, though the market then settles No", (sold["sold"], sold["roi"]), (1.0, 2.0))
touch = S.play(win("no"), [pr(10, 0.18), pr(200, 0.60)])
check("a trade at exactly 60c sells it", touch["sold"], 1.0)
early = S.play(win("no"), [pr(10, 0.18), pr(30, 0.70)])
check("a trade at 70c only 20 s after the fill is inside the latency: not a sale, held and lost", (early["sold"], early["roi"]), (0.0, -1.0))
held = S.play(win("yes"), [pr(10, 0.18)])
check("no sale: held to settlement, a win pays 1 on 20c: +400%", (held["sold"], held["roi"]), (0.0, 4.0))
check("a loss held to settlement is -100%", S.play(win("no"), [pr(10, 0.18)])["roi"], -1.0)

print("\\nfresh from Dec 7, one read per window")
st = S.empty()
old = win(opened="2026-12-04T14:30:00+00:00", tk="OLD")
new = win(tk="NEW")
tape = lambda tk: [pr(10, 0.18)] if tk == "NEW" else [(W._ts("2026-12-04T14:30:00+00:00") + 10, 0.18, 10.0, "no")]
n_done = S.run(st, [old, new], tape=tape)
check("a window before Dec 7 is never read", (n_done, sorted(st["windows"])), (1, ["NEW"]))
S.run(st, [new], tape=tape)
check("a window is read once", len(st["windows"]), 1)

print("\\nthe control: the parent's paper record on the SAME windows")
c2 = C2.empty()
key = C2.cell_key("10", C2.HEADLINE)
c2["windows"]["NEW"] = dict(open=OPEN, day="2026-12-07", hour=OPEN[:13], result="yes", prints=1, sweep=False, cells={key: dict(side="yes", fill_s=5.0, roi=0.5, sold=True, qty=10, through=1.0)})
c2["windows"]["OTHER"] = dict(open=OPEN, day="2026-12-07", hour="2026-12-07T15", result="yes", prints=1, sweep=False, cells={key: dict(side="yes", fill_s=5.0, roi=-1.0, sold=False, qty=10, through=1.0)})
r = S.record(st, c2)
check("only windows this lane has read count for the parent", (r["control"]["n"], r["control"]["roi"]), (1, 0.5))
check("the lane's own record is its fills", (r["headline"]["n"], r["windows"]), (1, 1))
check("read once at 30 fills", ("too early" in S.record(S.empty(), c2)["read"], S.READ_AT), (True, 30))

print("\\nthe page")
import lane_names
import swing15_build as B
html = B.sweep60_row()
check("the row names the parent and carries the control inside it", ("new version of S&amp;P 500 opening sweep, 10c sell 3x" in html, 'data-l="vs control"' in html, "Control (the parent" in html), (True, True, True))
check("one unique role name, undated, with the parent flagged in the name map", (lane_names.display("sw15c60"), lane_names.PARENT["sw15c60"]),
      ("S&P 500 opening sweep · 20c bid, cancel at 60 s", "new version of S&P 500 opening sweep, 10c sell 3x"))
check("paper only: no Production stage", 'data-stage="sandbox"' in html and "Production" not in html.split("Rule details")[0], True)

print(f"\\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
