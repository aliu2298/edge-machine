#!/usr/bin/env python3
"""Offline checks for momentum_rot.py: eligibility over all six windows, exit-then-refill order, Monday-open fills, costs,
no look-ahead, the seeded random shadow, the Friday-holiday check day, the page and the copy guard. No network, no keys."""
import datetime as dt
import os
import re
import sys

import momentum_rot as M
import momentum_rot_build as B

FAILS = []


def ok(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def weekdays(start, n):
    d, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


# A synthetic market: 800 weekdays from 2024-01-01 (the first check, Friday 2026-12-04, is well past 756 days of history).
DATES = weekdays("2024-01-01", 800)
START = next(d for d in DATES if d >= "2026-12-04" and dt.date.fromisoformat(d).weekday() == 4)


def series(f, n=len(DATES)):
    return [f(i) for i in range(n)]


def grow(rate):
    return lambda i: 100.0 * (1 + rate) ** i


def make(symbols):
    close = {s: series(f) for s, f in symbols.items()}
    return M.Data(DATES, close, {s: [None if c is None else c * 1.0 for c in v] for s, v in close.items()})


i_start = DATES.index(START)
print("eligibility")
d = make({"UP": grow(0.0010), "FLAT": lambda i: 100.0, "SPY": grow(0.0004)})
ok(M.eligible(d, "UP", i_start), "a name up over every window is eligible")
ok(not M.eligible(d, "FLAT", i_start), "a flat name is not")
for n in M.WINDOWS:
    # a name that is up over every window except an n-day dip at the end
    def spike(i, n=n):                                   # one high close exactly n days back: only that window turns negative
        return 100.0 * 1.0010 ** i * (50.0 if i == i_start - n else 1.0)
    dd = make({"X": spike, "SPY": grow(0.0004)})
    ok(not M.eligible(dd, "X", i_start), f"a name down over the last {n} days only is not eligible")
    ok(all(M.ret_ok(dd, "X", i_start, w) for w in M.WINDOWS if w != n), f"  (and up over each of the other windows, n={n})")
ok(not M.eligible(make({"YOUNG": grow(0.001), "SPY": grow(0.0004)}), "YOUNG", 700), "under 756 closes of history is not eligible")
short = make({"A": lambda i: 100.0 * 1.001 ** i if i > 100 else None, "SPY": grow(0.0004)})
ok(not M.eligible(short, "A", 300), "a name with no close 756 days back is not eligible")

print("\ncheck days")
cd = M.check_days(DATES, START)
ok(cd[0] == START and all(dt.date.fromisoformat(x).weekday() == 4 for x in cd if x not in ("2026-12-24", "2026-12-31")), "Fridays from the first check")
hol = ["2026-12-23", "2026-12-24", "2026-12-28"]
ok(M.check_days(hol + ["2026-12-30"], "2026-12-01") == ["2026-12-24"], "a Friday holiday moves the check to the Thursday")

print("\nrules")
cfg = dict(exit_days=21, slots=2, label="t")
snap = lambda syms: {x: sorted(syms) for x in M.check_days(DATES, START)}
# A, B, C all eligible; ranks by 63-day return: C > B > A. Two slots -> C and B, at the Monday open.
d = make({"A": grow(0.0010), "B": grow(0.0020), "C": grow(0.0030), "SPY": grow(0.0004)})
r = M.replay(d, cfg, "v", snap({"A", "B", "C"}), START)
ok(sorted(h["sym"] for h in r["holdings"]) == ["B", "C"], "fills the best 63-day returns first")
nxt = DATES[i_start + 1]
ok(all(h["entry"] == nxt for h in r["holdings"]), "entries are at the next trading day's open (the Monday)")
ok(r["equity"][0][0] == START and r["equity"][0][1] == 1.0, "the record starts flat on the check day")
# costs: one slot is half the portfolio; shares = slot*(1-10bp)/open
h = r["holdings"][0]
ok(abs(r["equity"][1][1] - (0.5 * (1 - 0.001) * (d.C[h["sym"]][i_start + 1] / d.O[h["sym"]][i_start + 1]) + 0.5 * (1 - 0.001) *
      (d.C[[x["sym"] for x in r["holdings"] if x["sym"] != h["sym"]][0]][i_start + 1] / d.O[[x["sym"] for x in r["holdings"] if x["sym"] != h["sym"]][0]][i_start + 1]))) < 1e-9,
   "10 bp is charged on the buy side and equal-weight slots are used")
ok(r["trades"] == [], "no sale yet")

print("\nexit then refill")
# C collapses after the first fill; the next Friday it exits and its slot refills with the best remaining name (A).
j = i_start + 1


def crash(i):
    return 100.0 * 1.0030 ** i if i <= j + 2 else 100.0 * 1.0030 ** (j + 2) * 0.5
d2 = make({"A": grow(0.0010), "B": grow(0.0020), "C": crash, "SPY": grow(0.0004)})
r2 = M.replay(d2, cfg, "v", snap({"A", "B", "C"}), START)
ok([t["sym"] for t in r2["trades"]] == ["C"], "the name whose exit-window return is 0 or below is sold")
ok(sorted(h["sym"] for h in r2["holdings"]) == ["A", "B"], "and its slot is refilled with the best name not already held")
ok(r2["trades"][0]["exit"] == DATES[i_start + 6], "the sale is at the Monday open after the Friday check")
ok(r2["trades"][0]["ret"] < 0, "the closed trade's return is after costs")

print("\nno look-ahead")
cut = DATES[i_start + 1]
d3 = M.Data(DATES[:i_start + 1], {k: v[:i_start + 1] for k, v in d.C.items()}, {k: v[:i_start + 1] for k, v in d.O.items()})
r3 = M.replay(d3, cfg, "v", snap({"A", "B", "C"}), START)
ok(r3["pending"] == dict(sells=[], buys=["C", "B"]), "on the check day itself the orders wait for the next open")
ok(r3["holdings"] == [], "nothing is held before the open that fills it")
big = make({"A": grow(0.0010), "B": grow(0.0020), "C": lambda i: 100.0 * 1.0030 ** i if i <= i_start else 1.0, "SPY": grow(0.0004)})
rb = M.replay(big, cfg, "v", snap({"A", "B", "C"}), START)
ok("C" in [h["sym"] for h in rb["holdings"]] or any(t["sym"] == "C" for t in rb["trades"]), "the pick uses closes through the check day only")

print("\nrandom shadow")
a = M.replay(d, cfg, "momentum_rot_30", snap({"A", "B", "C"}), START, "random")
b = M.replay(d, cfg, "momentum_rot_30", snap({"A", "B", "C"}), START, "random")
ok([h["sym"] for h in a["holdings"]] == [h["sym"] for h in b["holdings"]], "the seeded random shadow reproduces")
ok(M.rng_for("v1", "2026-12-04").random() != M.rng_for("v2", "2026-12-04").random(), "the seed depends on the variant")
ok(len(a["holdings"]) == 2 and all(h["sym"] in "ABC" for h in a["holdings"]), "same slot count, eligible names only")

print("\nspy and stats")
sp = M.spy_book(d, START)
ok(sp[0] == (START, 1.0) and abs(sp[1][1] - (1 - 0.001) * d.C["SPY"][i_start + 1] / d.O["SPY"][i_start + 1]) < 1e-9, "SPY is bought at the first fill open with the same 10 bp")
st = M.stats([(f"d{i}", 1.0 + 0.001 * i) for i in range(30)])
ok(st["maxdd"] == 0.0 and st["sharpe"] is not None and st["days"] == 29, "stats: no drawdown on a rising line, Sharpe once 20 days")
ok(abs(M.stats([("a", 1.0), ("b", 0.9), ("c", 0.95)])["maxdd"] + 0.1) < 1e-12 and M.stats([("a", 1.0), ("b", 0.9)])["sharpe"] is None,
   "max drawdown, and no Sharpe under 20 days")
ok(M.verdict(dict(sharpe=1.0), dict(sharpe=0.5), dict(sharpe=0.4), 10, 3)["tone"] == "y", "10 closed trades: beats both on Sharpe = pass")
ok(M.verdict(dict(sharpe=1.0), dict(sharpe=1.5), dict(sharpe=0.4), 10, 3)["tone"] == "x", "a Sharpe under SPY's = no pass")
ok(not M.verdict(dict(sharpe=1.0), dict(sharpe=0.5), dict(sharpe=0.4), 9, 11)["due"], "9 trades and 11 months is not yet due")
ok(M.verdict(dict(sharpe=1.0), dict(sharpe=0.5), dict(sharpe=0.4), 2, 12)["due"], "12 months is due")

print("\nframing")
ok(M.START_CHECK == "2026-12-04" and dt.date.fromisoformat(M.START_CHECK).weekday() == 4, "the first check is a Friday, 2026-12-04")
ok(M.VARIANTS["momentum_rot_30"]["slots"] == 3 and M.VARIANTS["momentum_rot_30"]["exit_days"] == 21, "momentum_rot_30: N 21, 3 holdings")
ok(M.VARIANTS["momentum_rot_90"]["slots"] == 5 and M.VARIANTS["momentum_rot_90"]["exit_days"] == 63, "momentum_rot_90: N 63, 5 holdings")
ok(M.BPS == 10.0 and M.REVIEW_TRADES == 10 and M.REVIEW_MONTHS == 12, "10 bp a side; review at 10 closed trades or 12 months")
ok(os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "prereg_momentum_rotation_2026-11-28.md")), "the pre-registration is committed")

print("\npage")
empty = B.section({})
ok("2026-12-04" in empty and "Backtest reference, not part of the record" in empty and "22.5% a year" in empty, "before the start: the first check and the labelled backtest reference")
state = {"results": M.results(d, snap({"A", "B", "C"}), START), "last_bar": DATES[-1]}
html = B.section(state)
for v in M.VARIANTS:
    ok(v in html, f"a card for {v}")
ok(html.count("Backtest reference, not part of the record") == 2, "each card shows its labelled backtest reference")
ok("SPY, held" in html and "Random shadow" in html and "Max drawdown" in html and "Sharpe" in html, "equity, SPY, random shadow, drawdown and Sharpe are shown")
import sandbox_build as SB
lab = SB.label_cells(html)
cells = re.findall(r"<td[^>]*>", lab)
ok("<thead" not in html and cells and all('data-l="' in c for c in cells), "header rows in the plain table, so the shared pass labels every cell for the phone cards")
ok('data-l="Sharpe"' in lab and 'data-l="Max drawdown"' in lab and 'data-l="Return since"' in lab, "the stats and holdings cells are named for their columns")
ok("$" not in html.replace("&amp;", ""), "percentages only, no dollar amounts")
import sandbox_audit as A
ok(not A.COPY_RE.search(html) and not A.COPY_RE.search(open("momentum_rot.py").read()) and not A.COPY_RE.search(open("docs/prereg_momentum_rotation_2026-11-28.md").read()),
   "public copy passes the guard")
import momentum_k5 as K                                         # noqa: E402  the Kalshi 5 twin is the section's third rule
k5_closed = (K.load().get("result") or {}).get("closed", 0)
ok(B.counts(state) == (3, state["results"]["momentum_rot_30"]["closed"] + state["results"]["momentum_rot_90"]["closed"] + k5_closed),
   "the page counts three rules (the two Dec 4 rules and the Kalshi 5 twin) and their closed trades")

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
