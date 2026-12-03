#!/usr/bin/env python3
"""combo.html and daily_markets.html agree (2026-11-29): the same lane prints the same live and paper record on both, combo's scoreboard is ranked
the same way (best return first, a folded Too early divider), a line never reads '1 picks', and a Sandbox lane behind its own control is never green."""
import datetime as dt
import re
import sys

import combo_build as CB
import daily_markets_build as DM
import daily_scoreboard as SB

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


NOW = dt.datetime.now(dt.timezone.utc)
combo = CB.build(now=NOW)
daily = DM.build(NOW)
board = combo[combo.index('id="board"'):combo.index('id="lines"')]


def text(x):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip()


def combo_row(name):
    m = re.search(rf"<tr><td[^>]*><b>{re.escape(name)}</b></td>(.*?)</tr>", board, re.S)
    return text(m.group(1)) if m else ""


def daily_row(name):
    i = daily.index(f'title="{name}"')
    j = daily.index("</summary>", i)
    return text(daily[i:j])


print("the same lane, the same live and paper record on both pages")
for combo_name, daily_name in (("S&amp;P No single", "S&amp;P near-certain, No 90–98¢ 3h · from Nov 8"),):   # the crypto lane left Production 2026-12-03: its Combo row has no live record and no longer matches Daily Markets
    c, d = combo_row(combo_name), daily_row(daily_name)
    live_c, live_d = re.search(r"Live (\d+–\d+|0 settled)", c), re.search(r"Live (\d+–\d+|0 settled)", d)
    paper_c, paper_d = re.search(r"Paper (\d+–\d+)", c), re.search(r"Paper (\d+–\d+)", d)
    check(f"{combo_name}: live record", live_c and live_c.group(1), live_d and live_d.group(1))   # crypto: both None, back in the Sandbox 2026-12-03
    check(f"{combo_name}: paper record", paper_c and paper_c.group(1), paper_d and paper_d.group(1))
    rc, rd = re.findall(r"(?:Live|Paper) [▲▼]? ?([+−-]\d+\.\d)%", c), re.findall(r"(?:Live|Paper) [▲▼]? ?([+−-]\d+\.\d)%", d)
    check(f"{combo_name}: live and paper return", rc[:2], rd[:2])
    check(f"{combo_name}: each record has its dates", (" since " in " " + c, re.search(r"\d{1,2}–", c) is not None or "Live 0 settled" in c), (True, True))

print("\\nthe S&P lane is one count everywhere (11 market-days since it entered Production; 23 logged in all, the earlier ones marked)")
import daily_production as DP
check("combo counts from the Production date", len(CB.sp_rows()) <= len(CB.sp_all_rows()), True)
check("every counted pick is on or after the Production date", all(str(r["logged"])[:10] >= DP.FIN_PROMOTED[:10] for r in CB.sp_rows()), True)
check("the combo line's paper n is the Daily Markets paper n", (re.search(r"Paper (\d+) market-days", combo_row("S&amp;P No single")) or [None, None])[1],
      str(re.search(r"Paper (\d+)–(\d+)", daily_row("S&amp;P near-certain, No 90–98¢ 3h · from Nov 8")) and sum(int(x) for x in re.search(r"Paper (\d+)–(\d+)", daily_row("S&amp;P near-certain, No 90–98¢ 3h · from Nov 8")).groups())))

print("\\ncombo is ranked on every build, with a folded Too early divider")
lines = [dict(key="x", name="a", n=40, floor=30, won=30, lost=10, ret=0.02, singles=None, a=dict(n=40, z=0, roi_fee=0.02)),
         dict(key="x", name="b", n=40, floor=30, won=30, lost=10, ret=0.05, singles=None, a=dict(n=40, z=0, roi_fee=0.05)),
         dict(key="x", name="c", n=12, floor=30, won=6, lost=6, ret=0.05, singles=None, a=dict(n=12, z=0, roi_fee=0.05)),
         dict(key="x", name="d", n=3, floor=30, won=3, lost=0, ret=0.50, singles=None, a=dict(n=3, z=0, roi_fee=0.5)),
         dict(key="x", name="e", n=40, floor=30, won=10, lost=30, ret=-0.1, singles=None, a=dict(n=40, z=0, roi_fee=-0.1)),
         dict(key="x", name="f", n=50, floor=30, won=0, lost=0, ret=0.05, singles=None, a=dict(n=50, z=0, roi_fee=0.05), live=dict(n=4, roi=0.9, won=4, lost=0, first="2026-11-01", last="2026-11-02", since="2026-11-01"))]
check("best return first, ties to the larger count, under 10 below (a Production line ranks on its live count and return)", [x["name"] for x in CB.sort_lines(lines)], ["b", "c", "a", "e", "f", "d"])
check("a profitable line with under 10 settled does not outrank a readable one", [x["name"] for x in CB.sort_lines(lines)].index("d") > [x["name"] for x in CB.sort_lines(lines)].index("e"), True)
check("the Too early lines are one closed fold under the divider", ('<details class="fold" id="board-early"><summary>Too early (under 10 settled)' in board, " open" in board.split('id="board-early"')[1][:20]), (True, False))
main_part = board.split('id="board-early"')[0]
ns = [int(m) for m in re.findall(r"(?:Live )?(\\d+) of 30", main_part)]
check("every line above the divider has 10 or more settled", all(n >= 10 for n in ns), True)

print("\\n'1 picks' reads '1 pick'")
check("units are singular for one", (CB.unit_of(dict(key="hand", n=1)), CB.unit_of(dict(key="combo", n=1)), CB.unit_of(dict(key="sp", n=1, unit="market-days")), CB.unit_of(dict(key="hand", n=2))),
      ("picks"[:-1], "combo", "market-day", "picks"))
check("the page has no '1 picks'", re.search(r"\\b1 (picks|combos|market-days)\\b", combo) is None, True)

print("\\na Sandbox lane at or behind its own control is never green, and its verdict says so")
row = lambda roi, ctl: dict(retired=False, prod=False, n=50, roi=roi, controls_note=ctl, source="climate_c1v2", weeks=False, rec_text="1–1", roi_html='<span class="pos">x</span>',
                            read_at=100, unit="", won=1, lost=1, verdict="", vtext="", body="", why="", tone="", id="", sport="temps", control=ctl, badges=[], name="n")
check("+0.3% against a +1.1% control: behind its control", SB.verdict_of(row(0.3, "+1.1%"), None)[0], "Behind its control")
check("+2.2% against a +0.1% control: working", SB.verdict_of(row(2.2, "+0.1%"), None)[0], "Working")
cell = SB._rec_cells(row(0.3, "+1.1%"), None)[1]
check("its return is not green and names the control", ("pos" in cell, "behind control" in cell), (False, True))
cell2 = SB._rec_cells(row(2.2, "+0.1%"), None)[1]
check("a lane ahead of its control keeps its colour", "pos" in cell2, True)

print("\\npublic copy")
BAD = ("real" + " money", "the " + "bo" + "t")
check("none of the guarded phrases", [w for w in BAD if re.search(r"\\b" + w + r"\\b", text(combo).lower() + " " + text(daily).lower())], [])

print(f"\\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
