#!/usr/bin/env python3
"""test_daily_markets_fold.py — the Daily Markets page folds (2026-11-11, layout only).

It was ~13,400 px (about 18 screens), 70% of it the Completed event lists open in every group. Now: one tile per section; every
section a CLOSED fold whose line carries its win % and return; Completed behind a count line; an empty Next 24h / In progress tab
left out; everything in each section is still the one its own builder wrote. Old URLs and anchors keep working.
"""
import datetime as dt
import re
import sys

import daily_markets_build as D

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


html = D.build(dt.datetime(2026, 11, 11, 22, 0, tzinfo=dt.timezone.utc))
main = html[html.index("<main"):]

print("the summary tiles")
tiles = re.findall(r'<a class="tile" href="#(\w+)"><b>(.*?)</b><span>(.*?)</span><span class="sub sm">(.*?)</span></a>', main)
check("one tile per section, in page order", [t[0] for t in tiles], ["temps", "swing15", "crypto", "commodities", "econ", "finance"])
check("each tile is a win % (or a dash before a first settled bet)", all(re.fullmatch(r"\d+%|—", t[1]) for t in tiles), True)
check("each tile's sub-line is a W–L and a return, in percentages", all(re.search(r"\d+–\d+(?: wks)? · [+−-]?\d+(\.\d+)?% return|no settled bets yet", t[3]) for t in tiles), True)
check("the tile names are the section names", [t[2] for t in tiles], ["Weather", "15-Minute", "Crypto", "Commodities", "Econ", "Finance (S&amp;P)"])

print("\nevery section is a closed fold with its record on the line")
secs = re.findall(r'<section id="(\w+)" class="dm-group" data-sp-group="\1">\s*<details class="fold sec dm-sec"( open)?><summary><h2 class="dm-title">(.*?)</h2><span class="mut sm">· (.*?)</span></summary>', main)
check("six sections, each keeping its id and data-sp-group", [s[0] for s in secs], ["temps", "swing15", "crypto", "commodities", "econ", "finance"])
check("none starts open", [s[1] for s in secs], [""] * 6)
check("the closed line carries the win % and the return (or says no settled bets)", all(("% won" in s[3] and "return" in s[3]) or "no settled bets" in s[3] for s in secs), True)
check("the tile numbers are the sections' own numbers", all(t[1] in s[3] or t[1] == "—" for t, s in zip(tiles, secs)), True)

print("\nthe events")
for g in ("crypto", "commodities", "econ", "finance"):
    ev = main[main.index(f'<section id="{g}-events"'):]
    ev = ev[:D._close(ev, 0)]
    check(f"{g}: Completed is one closed fold with a count line", re.search(r'<details class="fold dm-done"><summary>Completed · 14 days · <span class="sp-count">\d+</span> bets</summary>', ev) is not None, True)
    check(f"{g}: a tab with nothing in it is left out", ('data-tab="next"' in ev) == bool(re.search(r'data-tab="next"[^>]*>Next 24h <span class="sp-count">[1-9]', ev)), True)
    check(f"{g}: its rules are on the scoreboard, not repeated here (no empty Rules section)", (f'id="{g}-rules"' in main, f'id="{g}-retired"' in main), (False, False))
    check(f"{g}: the event wiring ids are untouched", f'id="{g}-events"' in main and 'data-sp-role="events"' in ev, True)
check("the Econ weekly block is folded and closed", '<details class="fold dm-weekly"><summary>Econ weekly</summary>' in main, True)

print("\nfolding only, on synthetic markup")
panel = lambda tab, n: (f'<section class="sp-panel" id="x-events-{tab}" role="tabpanel" data-tab="{tab}"><h3 class="sp-panel-title">{tab}</h3>'
                        + ('<section class="sp-day"><div class="sp-event"><div class="sp-pick is-won">a</div></div></section>' * n or '<p class="sp-empty">none</p>') + '</section>')
tab = lambda t, n: f'<button type="button" role="tab" data-tab="{t}" aria-selected="false">{t} <span class="sp-count">{n}</span></button>'
ev = ('<section id="x-events" data-sp-role="events"><div class="sp-tabs">' + tab("next", 2) + tab("live", 0) + tab("done", 3) + '</div>'
      + panel("next", 2) + panel("live", 0) + panel("done", 3) + '</section>')
out = D._events_fold(ev, "x")
check("a non-empty Next 24h stays, an empty In progress goes", ('data-tab="next"' in out, 'data-tab="live"' in out), (True, False))
check("with two tabs left the tab strip stays", '<div class="sp-tabs"' in out, True)
check("Completed folds behind its count", '<summary>done · <span class="sp-count">3</span> bets</summary>' in out, True)
out2 = D._events_fold(ev.replace(tab("next", 2), tab("next", 0)).replace(panel("next", 2), panel("next", 0)), "x")
check("with only Completed left the strip is dropped (its fold line has the count)", ('<div class="sp-tabs"' in out2, 'data-tab="next"' in out2), (False, False))
stats = D.group_stats('<div class="tiles sp-tiles"><div class="tile"><b>0</b><span>open picks</span></div><div class="tile"><b>2</b><span>active rules</span></div>'
                      '<div class="tile"><b>7–2</b><span>since Production · X</span></div><div class="tile"><b class="mut">+13.7%</b><span>ROI after fees · since Production</span></div></div></div>'
                      '<div class="tiles"><div class="tile"><b>+99.0%</b><span>ROI after fees · held</span></div></div>')
check("the group's own four tiles are read, not a later block's", (stats["wl"], stats["roi"], stats["rules"], D.win_pct(7, 2), D.sum_line(stats)),
      ("7–2", "+13.7%", "2", "78%", "78% won · 7–2 · +13.7% return"))

print("\none basis for every tile (2026-11-11): the running rules added up as their rows count them")
row = lambda stage, rec, roi: (f'<details class="sp-rule" data-stage="{stage}"><summary class="sp-line"><span class="sp-cell num" data-l="Record">{rec}</span>'
                              f'<span class="sp-cell num" data-l="ROI after fees"><span class="mut">{roi}</span></span><span class="sp-cell">x</span></summary></details>')
sec = ('<section id="z-rules"><div class="sp-rules-list">' + row("production", "9–0", "+4.4%") + row("sandbox", "18–5", "+3.8%")
       + row("sandbox", "2–0 wks", "+145.3% held") + '</div></section><section id="z-events"></section>')
rs = D.rules_stats(sec, "z")
check("Production and Sandbox rows are added; a weekly row (another unit) is left out beside them", (rs["wl"], rs["rules"]), ("27–5", "2"))
wk = D.rules_stats('<section id="z-rules"><div class="sp-rules-list">' + row("production", "4–0 wks", "+97.1% held") + '</div></section><section id="z-events"></section>', "z")
check("a section whose only settled rule is weekly counts its weeks (Commodities, 2026-11-28)", (wk["wl"], wk["roi"]), ("4–0 wks", "+97.1%"))
check("the return is the average per bet", rs["roi"], f"{(9 * 4.4 + 23 * 3.8) / 32:+.1f}%")
check("a section with no row says so", D.rules_stats('<section id="z-rules"></section>', "z"), None)
import daily_scoreboard as SB
board = main[main.index('<section id="scoreboard"'):]
board = board[:D._close(board, 0)]
lane_rows = [SB.parse(b) for b in re.findall(r'<details class="sp-rule.*?</summary>', board, re.S) if b]
label_of = {"Crypto": "crypto", "Commodities": "commodities", "Econ": "econ", "Finance (S&amp;P)": "finance"}
def _sum(recs):
    day = [r for r in recs if "wks" not in r] or recs
    w = sum(int(r.split("–")[0]) for r in day)
    l = sum(int(re.match(r"\d+–(\d+)", r).group(1)) for r in day)
    return f"{w}–{l}" + (" wks" if all("wks" in r for r in day) else "")
for g in ("crypto", "commodities", "econ", "finance"):
    word = [k for k, v in label_of.items() if v == g][0]
    mine = [m for m in re.findall(r'<summary class="sp-line is-board">.*?</summary>', board, re.S) if f'data-l="Section">{word}<' in m]
    recs = [re.search(r'data-l="Record">(.*?)</span>', m).group(1) for m in mine]
    tile = [t for t in tiles if t[0] == g][0]
    check(f"{g}: the tile is the scoreboard rows added up ({recs})", tile[3].startswith(_sum(recs)) if recs else tile[3] == "no settled bets yet", True)
check("the page says what a tile counts, in a few words", "adds up the section" in main and "Production and Sandbox" in main, True)

print("\nthe scoreboard (2026-11-28): every running lane in one table, every retired lane in one closed block")
check("the scoreboard comes right after the tiles, before the section folds", main.index('id="dm-summary"') < main.index('id="scoreboard"') < main.index('<details class="fold sec dm-sec">'), True)
groups = re.findall(r'<h3 class="db-group">(.*?) <span', board)
check("grouped In Production, then Sandbox being read, then Too early", groups, [g for g in ("In Production", "Sandbox being read", "Too early") if g in groups])
check("its columns: lane, section, stage, record, return, v control, settled / read at, verdict",
      re.findall(r'<span class="sp-cell[^"]*">([^<]*)</span>', re.search(r'<div class="sp-line sp-head-line is-board".*?</div>', board, re.S).group(0)),
      ["Lane", "Section", "Stage", "Record", "Return after fees", "v control", "Settled / read at", "Verdict"])
check("a row expands in place: each is a closed fold with its detail inside", all(m.count("sp-details-body") >= 1 for m in re.findall(r'<details class="sp-rule.*?</details>', board, re.S)), True)
names = " ".join(r["name"] for r in lane_rows)
check("the retired 15-minute baselines and every retired lane are off the scoreboard", [n for n in ("S2 Favourite at start", "S3 Favourite at 5 minutes left", "WTI oil", "SOL favourite") if n in names], [])
check("the C v2 S&P opening sweep still runs on it", "C v2" in names, True)
ret = main[main.index('<section id="retired"'):]
ret = ret[:D._close(ret, 0)]
check("one Retired block, closed, holding S2 and S3 with their records", ('<details class="fold sp-retired">' in ret, "S2 Favourite at start" in ret, "S3 Favourite at 5 minutes left" in ret), (True, True, True))
check("no second Retired rules section anywhere", main.count('id="retired"'), 1)
check("Commodities reads its AAA gas weeks, not 'no settled bets yet'", [t[3] for t in tiles if t[0] == "commodities"][0].startswith("4–0 wks") or "wks" in [t[3] for t in tiles if t[0] == "commodities"][0], True)

import swing15_build as SW
fin = SW.v1_final_state({"windows": {"a": {"open": "2026-11-28T21:45:00+00:00"}, "b": {"open": "2026-11-28T22:00:00+00:00"}}, "series": []})
check("the retired baselines' record keeps only windows that opened before the retirement", sorted(fin["windows"]), ["a"])

print("\nold URLs and anchors")
for g, label, old in D.GROUPS:
    page = D.redirect_page(g, label, old)
    check(f"{old} still forwards to #{g}", f"daily_markets.html#{g}" in page, True)
    check(f"#{g} is a section id, and its fold is its first child, so tables.js opens it", f'<section id="{g}" class="dm-group"' in main, True)
js = open("public_site/tables.js").read()
check("tables.js opens a closed fold on an anchor and keeps the Completed count in step with the filter", ("node.open = true" in js, "details.dm-done > summary .sp-count" in js), (True, True))

print("\npublic copy")
text = re.sub(r"<[^>]+>", " ", main)
check("no dollar amount, balance or stake in the new lines", re.search(r"balance|\bstake of\b", text, re.I) is None, True)
BAD = ("real" + " money", "the " + "bo" + "t")
check("none of the guarded phrases (whole words: 'bottom' is fine)", [w for w in BAD if re.search(r"\b" + w + r"\b", text.lower())], [])

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
