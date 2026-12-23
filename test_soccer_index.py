#!/usr/bin/env python3
"""Offline checks (2026-11-28, Olu): the Soccer page as one ranked index, and no money amount on a public page.

One open table a stage, ranked on every build (best return first, ties to the larger settled count, under 10 settled below a divider); a row reads
ONE basis so its badge, record and verdict cannot disagree; Club 82 is a ranked table inside the index; every lane version has one name; pick lists
inside a row are the latest 10; the page is light; no public page renders a dollar amount."""
import html as H
import re
import sys

import nba_pace_build
import soccer_build
import soccer_index as SI

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


MONEY = re.compile(r"\$\s?[-+−]?\d")


def cells(summary):
    return {H.unescape(k): H.unescape(re.sub(r"<[^>]+>", " ", v)).strip() for k, v in re.findall(r'data-l="([^"]+)">(.*?)</span>(?=<span class="sp-cell|</summary>)', summary, re.S)}


def table_rows(page, ident):
    """[(name, cells)] and the divider positions of one ranked table."""
    i = page.find(f'<details class="fold sp-sandbox sp-ranked" id="{ident}" open>')
    if i < 0:
        return None, None
    ends = [x for x in (page.find('<details class="fold sp-sandbox sp-ranked"', i + 10), page.find("</section>", i)) if x > 0]
    seg = page[i:min(ends)]
    out = []
    for m in re.finditer(r'<summary class="sp-line.*?</summary>|<div class="sp-divider" data-divider="([^"]+)"', seg, re.S):
        if m.group(1):
            out.append(("--divider--", m.group(1)))
        else:
            name = H.unescape(re.search(r'<b class="sp-name" title="([^"]*)"', m.group(0)).group(1))
            out.append((name, cells(m.group(0))))
    return out, seg


def pct(text):
    m = re.search(r"([+−-]\d+(?:\.\d+)?)%", text)
    return float(m.group(1).replace("−", "-")) if m else None


page = soccer_build.build()

# the top tile and the Rules list count the same running set (2026-12-01): retired rows out, Club 82 in
_tile = re.search(r'<div class="tile"><b>(\d+)</b><span>rules · (\d+) Production · (\d+) Sandbox(?: · (\d+) Club 82)?</span>', page)       # no Club 82 part while no Club 82 lane runs (Team 2+ retired 2026-12-10)
_head = re.search(r'<h2>Rules</h2><span class="sm mut">(\d+) Production · (\d+) Sandbox(?: · (\d+) Club 82)?', page)
check("the rules tile and the Rules header are there", bool(_tile and _head), True)
if _tile and _head:
    _n = lambda m, i: tuple(int(x or 0) for x in m.groups()[i:])      # noqa: E731
    check("tile Production/Sandbox/Club 82 equal the Rules list's", _n(_tile, 1), _n(_head, 0))
    check("tile total is the sum of the list's tables", int(_tile.group(1)), sum(_n(_head, 0)))

print("no money amount on a public page")
check("the Soccer page has no $ amount", MONEY.findall(page), [])
nba = nba_pace_build.build()
check("the NBA page has no $ amount", MONEY.findall(nba), [])
check("and no person is named on it", "Olu" in page, False)
check("a pick's result is a percentage of its stake", (SI.pct_of_stake(105.15), SI.pct_of_stake(-100)), ("+105.2%", "−100.0%"))

print("\none open ranked table a stage")
for ident in ("production", "sandbox"):
    check(f"{ident}: an open table", f'id="{ident}" open>' in page, True)
check("no empty Club 82 table while no Club 82 lane runs", 'id="club82"' in page, False)
check("the Retired fold stays folded", '<details class="fold sp-retired"><summary>' in page and 'id="retired" open' not in page, True)
check("the eight columns of the NBA index", re.findall(r'<span class="sp-cell[^"]*">([^<]*)</span>', re.search(r'sp-head-line.*?</div>', page, re.S).group(0)),
      ["Rule", "Market", "Stage", "Record", "ROI after fees", "v control", "Settled · read", "Verdict"])

print("\nranked on every build")
for ident in ("production", "sandbox"):
    rows, _seg = table_rows(page, ident)
    body = [r for r in rows if r[0] != "--divider--"]
    n_of = lambda c: int(re.match(r"(\d+)", c["Settled · read"]).group(1))                      # noqa: E731
    check(f"{ident}: {len(body)} rows, the Too early divider sits once, between the read rows and the early ones",
          [r[1] for r in rows if r[0] == "--divider--"] in (["too-early"], []), True)
    read = [r for r in body if n_of(r[1]) >= 10]
    early = [r for r in body if n_of(r[1]) < 10]
    check(f"{ident}: every row under 10 settled is below every row with 10 or more", [r for r in rows].index(next(r for r in rows if r[0] == "--divider--")) == len(read) if early else True, True)
    for label, group in (("read", read), ("early", early)):
        keys = [(pct(r[1]["ROI after fees"]) if pct(r[1]["ROI after fees"]) is not None else -1e9, n_of(r[1])) for r in group]
        # The page ranks on the exact return; two rows can show the same rounded figure (say +13.3%) with the smaller one first, because
        # it is ahead before rounding. So the shown return must never rise down the list, and the settled-count tie-break is not checked here.
        check(f"{ident}: the {label} rows are ranked, best return first (shown return never rises down the list)",
              all(a[0] >= b[0] for a, b in zip(keys, keys[1:])), True)

print("\none basis a row, no conflicting labels")
check("no 'Early · N bets' badge (it counted another basis than the row's record)", "Early ·" in page, False)
for ident in ("production", "sandbox"):
    rows, _seg = table_rows(page, ident)
    bad = []
    for name, c in rows:
        if name == "--divider--":
            continue
        n = int(re.match(r"(\d+)", c["Settled · read"]).group(1))
        v = c["Verdict"]
        if (n < 10 and not v.startswith(("Too early", "Control", "Retired"))) or (n >= 10 and v.startswith("Too early")):
            bad.append((name, n, v))
        m = re.match(r"Collecting (\d+)/30", v)
        if m and int(m.group(1)) != n:
            bad.append((name, n, v))
    check(f"{ident}: each verdict agrees with the settled count beside it", bad, [])
prod_rows, _s = table_rows(page, "production")
check("a Production row says which record it reads", all(c["Stage"] in ("Production · live", "Production · no live bet yet") or c["Stage"].startswith("Production · fresh live record from") for n_, c in prod_rows if n_ != "--divider--"), True)

print("\nClub 82 (Team 2+ retired 2026-12-10: no running lane, no table)")
check("no Club 82 block ahead of the tiles any more", '<section id="club82"' in page, False)

print("\na control is never its own row (2026-11-29)")
import lane_controls as LC
for ident in ("production", "sandbox"):
    rows_, _s = table_rows(page, ident)
    check(f"{ident}: no active ranked row's name or stage is a control, baseline or blind set",
          [(n, c["Stage"]) for n, c in rows_ if n != "--divider--" and LC.looks_like_control(n, c["Stage"])], [])
check("the words that mark a control", [LC.looks_like_control(t) for t in ("BTTS NO control · every match", "Baseline · Mid NO", "Blind baselines", "Sandbox · control", "Premier League · Under 2.5")], [True, True, True, True, False])
rows_, _s = table_rows(page, "production")          # in Production from 2026-12-22 (btts_arg_production), no live bet yet
btts = next(c for n, c in rows_ if n.startswith("Argentina · BTTS YES · every match"))
check("the Argentina row is Production with no live bet yet, on its paper record", btts["Stage"], "Production · no live bet yet")
check("a control shows inside the lane it judges, beside the filtered record", "·" in btts["v control"] and btts["v control"] != "—", True)
check("and in the lane's details", "(control):" in page[page.find('data-source="btts_sa_arg"'):page.find('data-source="btts_sa_arg"') + 6000], True)
fold_in, folded = LC.fold([dict(name="a", a=dict(n=4, won=2, roi_fee=0.1)), dict(name="c", a=dict(n=30, won=15, roi_fee=0.0))], {"c": dict(label="every match", parents=["a", "b"])})
check("fold removes the control row and hangs it on its parent", ([r["name"] for r in fold_in], fold_in[0]["controls"][0]["label"], len(folded)), (["a"], "every match", 1))

print("\na lane relaunched on a fresh live record (2026-11-30)")
from unittest.mock import patch
import production_overview as PO
fake = {"pairs": {"o15_ranked|soccer_o15_intl": {"orders": [
    dict(id="a", ko="2026-10-02T19:00", st="won", r=0.5, w=1.0), dict(id="b", ko="2026-10-03T19:00", st="won", r=0.4, w=1.0),
    dict(id="c", ko="2026-10-06T19:00", st="lost", r=-1.0, w=1.0)]}}, "lanes": {}}
row = dict(name="o15_ranked", sport="soccer_o15_intl", prod=True, a=dict(n=36, won=30, roi_fee=0.1, n_price=0), v="proven", meta={}, since=None,
           _live=PO.lane_live("o15_ranked|soccer_o15_intl", fake))
with patch("production_live.load", return_value=fake):
    shown = SI.display(row, "Over 1.5, ranked", {})
check("the live record is the fresh one: none yet is a 0, not the earlier run", (shown["a"]["n"], shown["v"], shown["read"].startswith("0 of 10")), (0, "early", True))
check("the stage and the span say when it starts", (shown["stage_text"], shown["span"]), ("Production · fresh live record from Nov 22", "from Nov 22"))
check("the earlier run is a labelled line inside the lane", ("earlier run (Oct 2 – Oct 6):" in shown["earlier_html"], "2–1" in shown["earlier_html"]), (True, True))
check("no Production row's stage is called 'paper only'", [c["Stage"] for n_, c in prod_rows if n_ != "--divider--" and "paper only" in c["Stage"].lower()], [])

print("\nthe Sandbox index reads a Production lane's live record, with its dated name")
import sandbox_build as SB
live_row = dict(name="crypto_fav_band_below", sport="crypto_fav", prod=True, meta=dict(label="Crypto favourite band, below"), a=dict(n=42, won=30, roi_fee=0.117), v="working")
fake2 = {"pairs": {"crypto_fav_band_below|crypto_fav": {"orders": [dict(id=str(i), ko=f"2026-10-{22 + i % 5}T19:00", st="won" if i % 3 else "lost", r=0.2 if i % 3 else -1.0, w=1.0) for i in range(12)]}}, "lanes": {}}
name_, roi_, n_, basis_ = SB.index_figure(live_row, fake2)
check("a Production lane with live bets reads live, its name dated by the day the live record starts", (name_, n_, basis_), ("Crypto favourite band, below · from Oct 22", 12, "live"))
check("a Sandbox lane reads its paper record", SB.index_figure(dict(live_row, prod=False), fake2), ("Crypto favourite band, below", 0.117, 42, "paper"))

print("\nnames and spans")
all_names = [H.unescape(x) for x in re.findall(r'<b class="sp-name" title="([^"]*)"', page)]
check("every lane version has one unique display name on the page", len(all_names) == len(set(all_names)), True)
check("a pooled row says it is pooled", all("pooled" in n.lower() for n, c in (prod_rows + table_rows(page, "sandbox")[0]) if n != "--divider--" and "pooled" in c["Settled · read"].lower()), True)
check("a record states its date span", sum("dates not recorded" in c["Settled · read"] for n, c in table_rows(page, "sandbox")[0] if n != "--divider--") < 30, True)
check("span text", (SI.span_text([]), SI.span_text([__import__("datetime").date(2026, 11, 3), __import__("datetime").date(2026, 11, 27)])), ("dates not recorded", "Nov 3 – Nov 27"))

print("\na light page")
check("pick lists inside a row are capped to the latest 10", SI.cap("<table><tr><th>a</th></tr>" + "<tr><td>x</td></tr>" * 25 + "</table>").count("<tr><td>x</td></tr>"), 10)
check("and say how many were left out", "Latest 10 of 25 shown." in SI.cap("<table><tr><th>a</th></tr>" + "<tr><td>x</td></tr>" * 25 + "</table>"), True)
check("a retired rule's picks are capped tighter", SI.cap("<ul class=\"rule-picks\">" + "<li class=\"rule-pick\">x</li>" * 12 + "</ul>", row={"gone": "x"}).count("<li"), 3)
size = len(page.encode())
check(f"the page weighs under 900 KB ({size // 1024} KB; it was 1.1 MB)", size < 900 * 1024, True)

if FAILS:
    print(f"\nFAILED {len(FAILS)}: {FAILS}")
    sys.exit(1)
print("\nPASSED")
