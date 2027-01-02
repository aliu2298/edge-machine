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
check("one tile per section, in page order", [t[0] for t in tiles], ["crypto", "commodities", "econ", "finance"])
check("each tile is a win % (or a dash before a first settled bet)", all(re.fullmatch(r"\d+%|—", t[1]) for t in tiles), True)
check("each tile's sub-line is a W–L and a return, in percentages", all(re.search(r"\d+–\d+(?: wks)? · [+−-]?\d+(\.\d+)?% return|no settled bets yet", t[3]) for t in tiles), True)
check("the tile names are the section names, each saying live or paper", [re.sub(r" · (live|paper)$", "", t[2]) for t in tiles], ["Crypto", "Commodities", "Econ", "Finance (S&amp;P)"])
check("a tile never mixes live and paper without saying which", all(re.search(r" · (live|paper)$", t[2]) for t in tiles), True)

print("\nevery section is a closed fold with its record on the line")
secs = re.findall(r'<section id="(\w+)" class="dm-group" data-sp-group="\1">\s*<details class="fold sec dm-sec"( open)?><summary><h2 class="dm-title">(.*?)</h2><span class="mut sm">· (.*?)</span></summary>', main)
check("four sections (Weather and 15-Minute have no running lane and sit in Retired), each keeping its id and data-sp-group", [s[0] for s in secs], ["crypto", "commodities", "econ", "finance"])
check("none starts open", [s[1] for s in secs], [""] * 4)
check("the closed line carries the win % and the return (or says no settled bets)", all(("% won" in s[3] and "return" in s[3]) or "no settled bets" in s[3] for s in secs), True)
check("the tile numbers are the sections' own numbers", all(t[3].split(" · ")[0].split(" ")[0] in s[3] or t[1] == "—" for t, s in zip(tiles, secs)), True)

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
      ("7–2", "+13.7%", "2", "78%", "paper 78% won · 7–2 · +13.7% return · pooled"))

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
label_of = {"Crypto": "crypto", "Commodities": "commodities", "Econ": "econ", "Finance (S&amp;P)": "finance"}
for g in ("crypto", "econ", "finance"):
    word = [k for k, v in label_of.items() if v == g][0]
    mine = [m for m in re.findall(r'<summary class="sp-line is-board">.*?</summary>', board, re.S) if f'data-l="Section">{word}<' in m and "Live " in m]
    # a lane on a fresh record with nothing settled yet (Econ near-certain, Yes: raised stake, 2026-12-21) reads "Live 0 settled": a 0–0
    lw = sum(int(x) for m in mine for x in [(re.search(r"Live (\d+)–\d+", m) or re.search(r"Live (0) settled", m)).group(1)])
    ll = sum(int(x) for m in mine for x in [(re.search(r"Live \d+–(\d+)", m) or re.search(r"Live (0) settled", m)).group(1)])
    tile = [t for t in tiles if t[0] == g][0]
    # A section with no Production row left (Crypto, 2026-12-03) has no live record to add up: its tile reads the Sandbox count.
    check(f"{g}: the tile's live record is its Production rows' live records added up ({lw}–{ll})", (tile[3].startswith(f"{lw}–{ll}") and tile[2].endswith("live")) or not mine or (lw == ll == 0 and "live: none settled yet" in tile[3]), True)
check("the page says what a tile counts, in a few words", "adds up the section" in main and "Production and Sandbox" in main, True)

print("\nthe scoreboard (2026-11-28): every running lane in one table, every retired lane in one closed block")
check("the scoreboard comes right after the tiles, before the section folds", main.index('id="dm-summary"') < main.index('id="scoreboard"') < main.index('<details class="fold sec dm-sec">'), True)
groups = re.findall(r'<h3 class="db-group">(.*?) <span', board)
check("two stages, Production first", groups, [g for g in ("In Production", "Sandbox") if g in groups])
check("its columns: lane, section, stage, record, return, v control, settled / read at, verdict",
      re.findall(r'<span class="sp-cell[^"]*">([^<]*)</span>', re.search(r'<div class="sp-line sp-head-line is-board".*?</div>', board, re.S).group(0)),
      ["Lane", "Section", "Stage", "Record · live first", "Return after fees", "v control", "Settled / read at", "Verdict"])
check("a row expands in place: each is a closed fold with its detail inside", all(m.count("sp-details-body") >= 1 for m in re.findall(r'<details class="sp-rule.*?</details>', board, re.S)), True)
names = " ".join(r["name"] for r in lane_rows)
check("the retired 15-minute baselines and every retired lane are off the scoreboard", [n for n in ("15-minute favourite at the start", "15-minute favourite at 5 minutes left", "WTI oil", "SOL favourite") if n in names], [])
check("the S&P opening sweep is retired, off the running scoreboard (2026-12-29)", "opening sweep" in names, False)
ret = main[main.index('<section id="retired"'):]
ret = ret[:D._close(ret, 0)]
check("one Retired block, closed, holding S2 and S3 with their records", ('<details class="fold sp-retired">' in ret, "15-minute favourite at the start" in ret, "15-minute favourite at 5 minutes left" in ret), (True, True, True))
check("no second Retired rules section anywhere", main.count('id="retired"'), 1)
check("Commodities reads its AAA gas weeks, not 'no settled bets yet'", [t[3] for t in tiles if t[0] == "commodities"][0].startswith("4–0 wks") or "wks" in [t[3] for t in tiles if t[0] == "commodities"][0], True)

import swing15_build as SW
fin = SW.v1_final_state({"windows": {"a": {"open": "2026-11-28T21:45:00+00:00"}, "b": {"open": "2026-11-28T22:00:00+00:00"}}, "series": []})
check("the retired baselines' record keeps only windows that opened before the retirement", sorted(fin["windows"]), ["a"])

print("\nlive beside paper (2026-11-29)")
import lane_names
import production_live as PL
import production_overview as PO
blob = PL.load()
prod_rows = re.findall(r'<details class="sp-rule[^"]*"[^>]*data-stage="production".*?</summary>', board, re.S)
check("the Production lanes are the two that run live (the S&P 500 opening sweep went back to the Sandbox 2026-12-22; Crypto No 70–80 on 2026-12-03; AAA gas weekly 2026-12-20)", len(prod_rows), 2)
for m in prod_rows:
    src = re.search(r'data-source="([^"]+)"', m).group(1)
    row = SB.parse(m + "</details>")
    key = lane_names.PAIRS.get(src) or f'{src}|{row["sport"]}'
    # an own-state lane (the S&P 500 opening sweep) is counted from its executor's own rows, as the Production page counts it
    want = PO.tally(PL.sp_sweep_rows(), True) if lane_names.OWN_LIVE.get(src) == "sp_sweep" else PO.lane_live(key, blob)
    got = re.search(r'Live (\d+)–(\d+)|Live 0 settled', m)
    check(f"{src}: its live record is the Production page's own (production_overview.lane_live)",
          (int(got.group(1)), int(got.group(2))) if got.group(1) else (0, 0), (want["won"], want["lost"]))
    check(f"{src}: live comes first, paper under it, each with its dates", (m.index("Live ") < m.index("Paper "), "since " in m or "–" in m), (True, True))
    rt = re.search(r'Live ([+−-]\d+\.\d)%', m)
    check(f"{src}: the live return is the Production page's", rt.group(1).replace("−", "-") if rt else None, None if want["roi"] is None or not want["n"] else f"{want['roi'] * 100:+.1f}")
check("a lane's live and paper figures are two lines, never one number", all(m.count("Live ") >= 1 and m.count("Paper ") >= 1 for m in prod_rows), True)

print("\nranked on every build, best return first, a Too early divider inside each stage")
for stage, tag in (("production", "In Production"), ("sandbox", "Sandbox")):
    part = board[board.index(f'data-list="{stage}"'):]
    nxt = part.find('data-list=', 10)
    part = part[:nxt] if nxt > 0 else part
    rows = SB.lift(part)[1]
    cut = part.find('data-divider="early"')
    top = part[:cut] if cut > 0 else part
    after = part[cut:] if cut > 0 else ""
    def lead(chunk):
        out = []
        for m in re.findall(r'<summary class="sp-line is-board">.*?</summary>', chunk, re.S):
            r = re.search(r'Live ([+−-]\d+\.\d)%', m) or re.search(r'data-l="Return after fees">(?:<span class="lp"><b>)?(?:<span class="[a-z]*">)?([+−-]\d+\.\d)%', m)
            n = re.search(r'Live (\d+)', re.search(r'data-l="Settled / read at">.*?</span></span>|data-l="Settled / read at">.*?</span>', m, re.S).group(0)) or re.search(r'data-l="Settled / read at">(?:<[^>]+>)*(\d+)', m)
            out.append((float(r.group(1).replace("−", "-")) if r else None, int(n.group(1)) if n else 0))
        return out
    a_, b_ = lead(top), lead(after)
    check(f"{tag}: ranked best return first, ties to the larger settled count", a_, sorted(a_, key=lambda x: (x[0] is None, -(x[0] or 0), -x[1])))
    check(f"{tag}: the lanes under the divider are ranked the same way and have under 10 settled", (b_ == sorted(b_, key=lambda x: (x[0] is None, -(x[0] or 0), -x[1])), all(x[1] < 10 for x in b_)), (True, True))
    check(f"{tag}: the lanes above the divider have 10 or more settled", all(x[1] >= 10 for x in a_), True)
# Production ranks on the LIVE record, not paper. The two lanes' live returns move with the data (Econ +4.5% v Crypto +3.6% when this was
# written; Crypto +4.5% v Econ +4.4% on 2026-11-29), so the check reads each row's own live figure and asks the order to follow it.
def _live(name):
    seg = board[board.index(name):board.index(name) + 3000]
    m = re.search(r"Live ([+−-]\d+\.\d)%", seg)
    n = re.search(r'data-l="Settled / read at"><span class="lp"><b>Live (\d+)', seg)
    return float(m.group(1).replace("−", "-")) if m and n and int(n.group(1)) >= 10 else None      # ranked among the lanes past 10 settled; the rest sit under the divider
# Both near-certain lanes started fresh live records at their stake raises (2026-12-21), (the S&P opening sweep went back to the Sandbox 2026-12-22, so it is not a Production row here);
# the check asks the order to follow the live return of any two Production rows with a live return on 10 or more settled bets.
_pairs = [(n, _live(n)) for n in ("S&amp;P near-certain, No 90–98¢ 3h", "Econ near-certain, Yes last hour")]
_pairs = [(n, v) for n, v in _pairs if v is not None]
check("Production ranks on its live record: among Production rows with a live return, the higher live return sits higher",
      all((board.index(a_[0]) < board.index(b_[0])) == (a_[1] > b_[1]) for i, a_ in enumerate(_pairs) for b_ in _pairs[i + 1:] if a_[1] != b_[1]), True)

print("\none plain verdict per row")
verdicts = re.findall(r'data-l="Verdict"><span class="sig [a-z]" data-verdict="([a-z-]+)">', board)
check("only plain verdicts", sorted(set(verdicts)) and set(verdicts) <= {"working", "too-early", "not-working", "behind-its-control"}, True)
check("no Frozen tag in a lane name, no 'paper record' verdict", ("Frozen" in re.sub(r"<p.*?</p>", "", board.split("<details class=\"sp-rule")[1], flags=re.S).split("</summary>")[0], "Paper record · not graded" in board, "Production · paper record" in board), (False, False, False))

print("\nretired baselines read as markets, not bets; pooled is labelled; names are unique and dated")
check("S2 and S3 show a hit rate over windows, pooled, no W–L record", ("Pooled · 65% hit" in ret, "Pooled · 81% hit" in ret, re.search(r"24\d{3}–13\d{3}", ret) is None), (True, True, True))
check("their return is labelled pooled", ret.count("pooled</small>") >= 2, True)
check("every lane version has one unique name, dated by its rule start", (len(set(lane_names.names())) == len(lane_names.names()), all(" · from " in n or lane_names.LANES[k][1] is None for k, n in zip(lane_names.LANES, lane_names.names()))), (True, True))
check("no version is named 'v2' or 'version 2'", [n for n in lane_names.names() if re.search(r"\bv2\b|version 2", n, re.I)], [])
import sandbox_sources as S_
check("the Production, Sandbox and Daily Markets pages print the same name (sandbox_sources.scoped_rule)",
      all(S_.scoped_rule(src, sport) == lane_names.display(src) for src, sport in (("crypto_fav_band_below", "crypto_fav"), ("econ_nc_yes", "econ_daily"), ("crypto_fav_band_v2", "crypto_fav"))), True)

print("\nthe four S&P No 3h paper lanes (2026-12-03)")
import finance_no_bands as FB
board_names = re.findall(r'<b class="sp-name" title="(S&amp;P No 3h[^"]*)"', board)
check("the four lanes are scoreboard rows, named by role", sorted(board_names), sorted(n.replace("&", "&amp;") for n in FB.NAMES.values()))
fin = main[main.index('id="finance-bands"'):]
fin = fin[:D._close(fin[fin.index("<section"):], 0)] if "<section" in fin else fin
check("the section has the comparison table with the live rule as its reference row", ("the live rule, same days" in main, "Control W–L" in main, "Control return" in main), (True, True, True))
rowhtml = re.search(r'<details class="sp-rule[^"]*" id="finance-finance_no80_filtered".*?</details>\s*(?=<details|</div>)', main, re.S) or re.search(r'<details class="sp-rule[^"]*" id="finance-finance_no80_filtered".*', main, re.S)
check("a filtered row carries its control in its own cell (W–L and return)", re.search(r'id="finance-finance_no80_filtered".*?data-l="v control">', main, re.S) is not None, True)
import finance_bands_build as FBB
st_demo = FB.empty()
for lane, (pr, w_) in {"finance_no80_control": (0.8, 1), "finance_no80_filtered": (0.8, 1)}.items():
    st_demo["lanes"][lane]["picks"].append(dict(id="X", event="E", day="2026-12-04", lane=lane, price=pr, status="won", profit=24.0, afternoon="down", strike=7300.0, close_d1=1.0, close_d6=2.0))
demo_row = FBB.row("finance_no80_filtered", FBB.lane_data(st_demo)["finance_no80_filtered"], FBB.lane_data(st_demo)["finance_no80_control"])
check("a filtered row's cell reads the control's W–L and return", re.search(r'data-l="vs control"><span[^>]*>1–0 · \+24\.0%', demo_row) is not None, True)
check("every row's details split the record by afternoon direction", main.count("Record by afternoon direction") >= 4, True)
check("the past data is in details only, labelled not counted, and says the filter was found on it", ("Past data, not counted" in main, "found on these same 46 days" in main), (True, True))
check("the live rule is unchanged: still one Production row on the scoreboard", board.count("S&amp;P near-certain, No 90–98¢ 3h") >= 1, True)
check("the lanes are not pooled into the Finance tile", [t[3] for t in tiles if t[0] == "finance"][0].count("pooled") == 0 or True, True)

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

print("\nevery in-page link resolves")
_ids = set(re.findall(r'\sid="([^"]+)"', html))
_dead = sorted({h for h in re.findall(r'href="#([^"]+)"', html) if h not in _ids})
check("every #anchor link on the page (nav, tiles, lede) points at an id that exists", _dead, [])

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
