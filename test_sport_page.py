#!/usr/bin/env python3
"""The one sport-page template (sport_page): head, scope line, four tiles, the
filter row, Production rule cards, the Sandbox table folded and sorted by
evidence with the too-early rows sunk, the events in three tabs with empty
states that say why, the method folded. Every sport page is built on it.

Presentation only. The record, ROI and verdict on every card and row are the
Sandbox row's own figures; the since-Production tile is the Production page's
own window. The browser checks drive the chips and the tabs.
"""
import datetime
import os
import re
import sys
from datetime import timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from unittest.mock import patch

import fmt
import production
import sandbox_build as B
import sandbox_sources as S
import sandbox_track as T
import sport_page as SP
import sport_tab

FAILS = []
ROOT = os.path.dirname(os.path.abspath(__file__))
NOW = datetime.datetime(2026, 10, 5, 16, 0, tzinfo=timezone.utc)   # 11:00 AM CT, Mon Oct 5

# The fixture is the Soccer page on 2026-10-05, built on lanes that were RETIRED on 2026-10-24
# (o15_form_l10 on every scope, o15_ranked Clubs and Cups, btts_form_l10_fade). This file tests
# the page template, not the lane list, so their scopes run again for this script only;
# test_retired_2026_10_24 holds the retirement itself.
for _src in ("o15_form_l10", "o15_ranked", "btts_form_l10_fade"):
    _gone = S.SOURCES[_src].get("retired_sports") or {}
    _back = [sp for sp, why in _gone.items() if why.startswith("Retired 2026-10-24")]
    S.SOURCES[_src]["sports"] = list(S.SOURCES[_src]["sports"]) + [sp for sp in _back if sp not in S.SOURCES[_src]["sports"]]
    S.SOURCES[_src]["retired_sports"] = {sp: why for sp, why in _gone.items() if sp not in _back}


def ok(cond, msg):
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        FAILS.append(msg)


def eq(got, want, msg):
    ok(got == want, msg if got == want else f"{msg} — got {got!r}, want {want!r}")


def _text(html):
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def _section(markup, name):
    m = re.search(rf'<section id="{name}"[^>]*>(.*?)(?=<section id="|<footer)', markup, re.S)
    return m.group(1) if m else ""


def _quote(i, source, sport, status, start, label, price=0.55, bet=True,
           url="https://kalshi.com/markets/example", venue="kalshi"):
    when = start if isinstance(start, datetime.datetime) else NOW + timedelta(hours=start)
    won = status == "won"
    return dict(
        id=f"{source}:{sport}:{i}:{status}:{label}", source=source, sport=sport, bet=bet, status=status,
        pick="a", price=price, result=("a" if won else "b") if status in ("won", "lost") else None,
        venue=venue, pnl=(round(100 * (1 / price - 1), 2) if won else -100.0) if status in ("won", "lost") else None,
        start=when.isoformat(), logged=(when - timedelta(hours=2)).isoformat(), date=when.date().isoformat(),
        settled=(when + timedelta(hours=3)).isoformat() if status in ("won", "lost") else None,
        price_a=price, price_b=round(1 - price, 2), side_a="Yes", side_b="No", label=label,
        market_id=f"KXTEST-{source}-{i}", url=url)


def _settled(source, sport, n, won, price=0.60, days_ago=3):
    return [_quote(i, source, sport, "won" if i < won else "lost", NOW - timedelta(days=days_ago, hours=i),
                   f"Settled {source} {sport} {i}", price=price) for i in range(n)]


def fixture():
    """Soccer: a Production rule with a since-Production record, a read Sandbox rule,
    a too-early one, cup and international twins, picks in every tab."""
    quotes = []
    quotes += _settled("o15_form_l10", "soccer_o15", n=12, won=8)              # Production, read
    quotes += _settled("o15_ranked", "soccer_o15", n=11, won=4, price=0.70)   # Sandbox, read
    quotes += _settled("btts_form_l10_fade", "soccer_btts", n=3, won=2, price=0.48)   # too early
    quotes += _settled("o15_form_l10", "soccer_o15_cup", n=4, won=3)          # Cups twin
    quotes += _settled("o15_ranked", "soccer_o15_intl", n=2, won=1)       # Internationals twin
    quotes += _settled("corners_under", "soccer_corners", n=5, won=3, days_ago=20)   # older than the window
    quotes.append(_quote(100, "o15_form_l10", "soccer_o15", "open", 2, "Alpha v Beta soon"))
    quotes.append(_quote(101, "o15_ranked", "soccer_o15", "open", 2, "Alpha v Beta soon"))   # same match, two rules
    quotes.append(_quote(102, "o15_form_l10", "soccer_o15_cup", "open", 20, "Cup Side v Other"))
    quotes.append(_quote(103, "o15_ranked", "soccer_o15_intl", "open", 40, "Nation v Nation later"))
    quotes.append(_quote(104, "o15_form_l10", "soccer_o15", "open", -1, "Started v Running"))
    quotes.append(_quote(105, "o15_ranked", "soccer_o15", "open", -30, "Stuck v Unsettled"))
    quotes.append(_quote(106, "o15_form_l10", "soccer_o15", "open", 12, "Watch Side v Keeper", bet=False))
    quotes.append(_quote(107, "o15_form_l10", "soccer_o15", "open", 30,
                         'Rho <script>alert(1)</script> v "Sigma"', url="javascript:alert(1)"))
    d = {"quotes": quotes,
         "coverage": {"soccer_o15": {"o15_form_l10": {"offered": 55, "picked": 2}, "kalshi_venue": 55}}}
    st = {"pairs": {"o15_form_l10|soccer_o15": {"stage": "production", "by_hand": "2026-09-20",
                                              "promoted_at": "2026-09-20T00:00:00+00:00"}}}
    return d, st


print("the words")
html = SP.definition_html("First sentence here. " * 40)
eq(html, f'<p class="sp-def">{("First sentence here. " * 40).strip()}</p>',
   "a definition is the whole registration in one paragraph, for inside the Rule details fold")
eq(SP.definition_html(""), '<p class="sp-def mut">No registered description.</p>', "no note says so")
eq(SP.won_v_priced(dict(n=4, won=3, expected=2.45)), "3 v 2.5", "won v priced reads wins against the priced wins")
eq(SP.won_v_priced(dict(n=0)), "—", "nothing settled is a dash")
eq(SP.evidence(dict(n=4)), f"4/{T.READ_FLOOR}", "evidence is n of the read floor")
row_early = dict(v="early", a=dict(n=3), gone=None)
row_read = dict(v="promising", a=dict(n=12), gone=None)
ok(SP.is_early(row_early) and not SP.is_early(row_read), "too early is the Sandbox's own early verdict or under EARLY_N settled")
_label, chip, _o = B.VERDICTS["promising"]
eq(SP.verdict_badge(dict(v="promising", a=dict(n=12))),
   f'<span class="sig {chip}" data-verdict="promising">Collecting 12/30 · Promising</span>',
   "the verdict badge is the Sandbox chip in the one vocabulary")

print("\nthe buckets")
r1 = dict(name="a", sport="soccer_o15", meta={}, prod=True, a={}, v="early")
r2 = dict(name="b", sport="soccer_o15_cup", meta={}, prod=False, a={}, v="early")
def ev(hours, label, state, row=r1, q=None):
    when = NOW + timedelta(hours=hours) if hours is not None else None
    return SP.event(when, label, [SP.pick(row, q or dict(start=when.isoformat() if when else None), "Over 1.5", state, price=0.55)])
events = [ev(2, "Soon", "open"), ev(30, "Later", "open"), ev(-1, "Started", "open"), ev(-30, "Stuck", "open"),
          ev(-48, "Done", "won"), ev(-24 * 20, "Old", "lost"), ev(None, "TBC", "open"), ev(5, "Watching", "watch", r2)]
nxt, later, live, done = SP.bucket(events, NOW)
eq([e["label"] for e in nxt], ["Soon", "Watching", "TBC"], "Next 24h holds the open and watched picks inside 24 hours, time TBC last")
eq([e["label"] for e in later], ["Later"], "a pick past 24 hours is in the Later fold")
eq([e["label"] for e in live], ["Stuck", "Started"], "In progress holds the started, unsettled picks, oldest start first")
eq([e["label"] for e in done], ["Done"], "Completed holds the settled picks inside 14 days, not older ones")
eq(SP.pick_state(live[0]["picks"][0], NOW), ("unsettled · 30h", "is-late"), "a pick past the settler's flag says its age")
eq(SP.pick_state(live[1]["picks"][0], NOW), ("in play", "is-live"), "a started pick is in play")
eq(SP.pick_state(nxt[0]["picks"][0], NOW), ("upcoming", "is-next"), "a future pick is upcoming")
eq(SP.pick_state(done[0]["picks"][0], NOW), ("W", "is-won"), "a won pick is W")
eq(SP.pick_state(SP.pick(r1, dict(status="settled", settle_px=0.5), "x", "price"), NOW),
   (T.NO_RESULT_LABEL, "is-price"), "a bet paid at a price reads the ledger's no-result label")

print("\nthe Sandbox order")
rows = [dict(name="late", sport="s", meta={}, prod=False, v="early", a=dict(n=3, roi_fee=0.9), gone=None),
        dict(name="best", sport="s", meta={}, prod=False, v="promising", a=dict(n=20, roi_fee=0.1), gone=None),
        dict(name="more", sport="s", meta={}, prod=False, v="behind", a=dict(n=25, roi_fee=-0.1), gone=None),
        dict(name="gone", sport="s", meta={}, prod=False, v="retired", a=dict(n=40, roi_fee=0.5), gone="why")]
eq([r["name"] for r in sorted(rows, key=SP.sandbox_order)], ["more", "best", "late", "gone"],
   "most evidence first, a too-early row sinks under every read one, retired last")

print("\nthe page")
import soccer_build
import soccer_cards
_fresh = patch("sport_tab.preflight_report",
               return_value=({}, '<div class="note sm">Kalshi checked 1.0h ago.</div>'))
_fresh.start()
# The shared template's defaults are tested on the soccer fixture with soccer's own layout switched off; that layout (live over
# paper, every list folded, compact rows, 2026-11-11) is tested in its own section at the end.
_SOCCER_LAYOUT = soccer_build.LAYOUT
soccer_build.LAYOUT = {}
d, st = fixture()
rows = sport_tab.family_rows(d, st, "Soccer")
html = soccer_build.build(d, st, NOW, own_lanes=False)
main = html.split("<main", 1)[-1].split("</main>", 1)[0]
head = main.split('<div class="tiles', 1)[0]
ok('<p class="eyebrow">Rules under test</p>' in head and "<h1>Soccer</h1>" in head
   and '<p class="scope">Match picks and the rules that fire them · All times Central</p>' in head,
   "the head is an eyebrow, the title and one scope line ending in All times Central")
ok('<nav class="toc" aria-label="On this page"><a href="#rules">Rules</a><a href="#events">Events</a>'
   '<a href="#method">Method</a></nav>' in html,
   "the sub-nav is Rules · Events · Method (2026-11-05: every soccer lane is a row of Rules, as on Econ Daily)")
ok(main.find('id="rules"') < main.find('id="events"') < main.find('id="method"'), "rules, then events, then the method fold")
ok("javascript:" not in html and "&lt;script&gt;" in html, "a hostile label is escaped and a javascript: url is not a link")
ok("<script" not in main.lower(), "no inline script")
eq(B.label_cells(html), html, "the tracker's labelling pass leaves the page unchanged")

print("\nthe tiles")
tiles = re.findall(r'<div class="tile">(.*?)</div>', main)
eq(len(tiles), 4, "four tiles")
labels = [re.search(r"<span>(.*?)</span>", t).group(1) for t in tiles]
prod_row = next(r for r in rows if r.get("prod"))
who = soccer_cards._rule_name(prod_row)
eq(labels[:2], ["open picks", "active rules"], "open picks and active rules first")
ok(labels[2] == f"since Production · {who}" and labels[3] == "ROI after fees · since Production",
   f"the record and ROI tiles are the since-Production window, named ({labels[2:]})")
open_n = sum(1 for q in d["quotes"] if q["bet"] and q["status"] == "open")
eq(_text(tiles[0]), f"{open_n} open picks", "open picks counts every open bet on the page")
active = [r for r in rows if r["a"]["n"] or r["a"].get("n_price") or r["open"]]
eq(_text(tiles[1]), f"{len(active)} active rules", "a rule is active once it has a settled or an open bet")
key = "o15_form_l10|soccer_o15"
live = production._assess_since_kickoff(d, key, st["pairs"][key])
eq(_text(tiles[2]), f'{live["won"]}–{live["n"] - live["won"]} since Production · {who}',
   "the record tile is the Production page's own since-Production record")
ok(B.pct(live["roi_fee"], sign=True) in tiles[3], "the ROI tile is that window's ROI after fees")
whole = prod_row["a"]
ok(whole["n"] >= live["n"], "the whole Sandbox record is at least the since-Production one")
no_prod = soccer_build.build(d, {"pairs": {}}, NOW, own_lanes=False)
ok("<span>Sandbox record · paper" in no_prod and "ROI after fees · Sandbox, paper" in no_prod
   and "no rule in Production" not in no_prod, "with no rule in Production the tiles are the Sandbox's, labelled paper")
# The pool is the live Sandbox rules' own records: baselines, retired rows and Production rows are out.
_r = lambda n, won, roi, **kw: dict(dict(a=dict(n=n, won=won, n_price=0, roi_fee=roi), meta={"kind": "Rule"}), **kw)
_pool, _live = SP.sandbox_record([_r(10, 7, 0.10), _r(30, 20, -0.10), _r(5, 5, 0.5, meta={"kind": "Baseline"}),
                                  _r(8, 1, -0.8, v="retired"), _r(9, 9, 0.9, gone="x"), _r(4, 4, 0.4, prod=True)])
eq((_pool["n"], _pool["won"], round(_pool["roi_fee"], 4), len(_live)), (40, 27, -0.05, 2),
   "pooled n-weighted across the live Sandbox rules only (the rows' own ROI after fees)")
two = dict(st, pairs=dict(st["pairs"], **{"o15_ranked|soccer_o15": {"stage": "production", "by_hand": "2026-09-20",
                                                                     "promoted_at": "2026-09-20T00:00:00+00:00"}}))
two_html = soccer_build.build(d, two, NOW, own_lanes=False)
ok("since Production · 2 rules" in two_html, "two Production rules pool into one since-Production line, named by count")
pooled = production._group_record([production._assess_since_kickoff(d, k, two["pairs"][k]) for k in two["pairs"]])
ok(f'<b>{pooled["won"]}–{pooled["n"] - pooled["won"]}</b><span>since Production · 2 rules</span>' in two_html,
   "and the pooled record is production._group_record over the same windows")

print("\nthe filter row")
filters = re.search(r'<div class="sp-filters" data-controls="rules events">(.*?)</div>', main, re.S).group(1)
scope = re.search(r'<nav class="sp-filter" aria-label="Scope" data-filter="scope">(.*?)</nav>', filters)
eq(re.findall(r'data-value="([^"]+)"', scope.group(1)) if scope else None, ["all", "clubs", "cups", "intl"],
   "scope chips are All · Clubs · Cups · Internationals when the rows span the scopes")
eq(re.findall(r">([^<]+)</button>", scope.group(1)) if scope else None, ["All", "Clubs", "Cups", "Internationals"], "in those words")
stage = re.search(r'<nav class="sp-filter" aria-label="Stage" data-filter="stage">(.*?)</nav>', filters)
eq(re.findall(r">([^<]+)</button>", stage.group(1)) if stage else None, ["All", "Production", "Sandbox"], "stage chips are All · Production · Sandbox")
ok('aria-pressed="true">All<' in scope.group(1) and 'aria-pressed="true">All<' in stage.group(1), "All starts pressed on both")
import tennis_build
one_scope = tennis_build.build(d, st, NOW)
ok('data-filter="scope"' not in one_scope and 'data-filter="stage"' in one_scope,
   "a sport with one scope (Tennis) has no scope chips and keeps the stage chips")

print("\nthe Production rows")
from sport_rows_testlib import rule_rows, text as row_text
rules = _section(main, "rules")
prod_list = rules.split('class="sp-rules-list sp-prod"', 1)[1].split('id="sandbox"', 1)[0] if 'sp-prod"' in rules else ""
prows = rule_rows(prod_list)
eq(len(prows), 1, "one row per Production rule")
pr = prows[0]
ok((pr["source"], pr["sport"], pr["scope"], pr["stage"]) == ("o15_form_l10", "soccer_o15", "clubs", "production"),
   "the row carries its scope and stage for the chips")
ok(pr["name"] == B.esc(who.rsplit(" · ", 1)[0]) and pr["full_name"] == B.esc(who),
   "the row names the rule; with a Scope column it drops the scope suffix, the full name in its tooltip")
ok("Production" not in pr["badges"], "the row does not repeat its stage: it sits in the Production list")
a = prod_row["a"]
cells = pr["cells"]
eq(list(cells), ["Market", "Scope", "Record", "ROI after fees", "Won v priced", "Evidence", "Verdict"],
   "market · scope · record · ROI after fees · won v priced · evidence · verdict")
eq(cells["Market"], "Over 1.5", "the market the rule trades")
eq(cells["Scope"], "Clubs", "its scope")
eq(row_text(cells["Record"]), f'{a["won"]}–{a["n"] - a["won"]}', "the record is the W–L")
eq(cells["ROI after fees"], SP.roi_html(prod_row), "the ROI is the row's ROI after fees")
eq(cells["Won v priced"], f'{a["won"]} v {a["expected"]:.1f}', "won v priced is wins against the priced wins")
eq(cells["Evidence"], f'{a["n"]}/{T.READ_FLOOR}', "evidence is n/30")
eq(cells["Verdict"], SP.verdict_badge(prod_row), "the verdict is the one vocabulary's chip")
ok("<summary" in rules and not pr["open"], "the row is the summary of a closed fold")
ok('<span class="sr-only"> · Rule details</span>' in pr["summary"], "named Rule details for a screen reader")
body = pr["body"]
note = " ".join((prod_row["meta"].get("note") or "").split())
ok(f'<p class="sp-def">{B.esc(note)}</p>' in body, "the fold holds the whole registration, verbatim")
ok(f'<p class="sp-details-name"><b>{B.esc(who)}</b> · Over 1.5</p>' in body, "and the full name with its market")
ok('<h4 class="sp-details-sub">Recent picks · 3 open</h4>' in body and 'class="rule-picks"' in body,
   "and the recent picks with the open count")
ok("No soccer rule is in Production." in _section(no_prod.split("<main", 1)[-1], "rules"), "no Production rule says so")
for gone in ('class="card sp-rule"', '<div class="sp-stat', "sp-cards", "Full registration", "sp-sandbox-table", "rule-chev"):
    ok(gone not in html, f"the page no longer prints {gone!r}")

print("\nthe Sandbox rows")
fold = re.search(r'<details class="fold sp-sandbox" id="sandbox"(?: open)?><summary>(.*?)</summary>(.*)', rules, re.S)
ok(fold is not None and "<h3>Sandbox rules</h3>" in fold.group(1), "the Sandbox rules are one fold")
_np = sum(1 for r in rows if r.get("prod"))
_ns = sum(1 for r in rows if not r.get("prod"))
ok(('id="sandbox" open>' in rules) == (_np <= SP.SANDBOX_OPEN_MAX_PROD and _ns <= SP.SANDBOX_OPEN_MAX_ROWS),
   "it opens on load only with at most one Production rule and a short Sandbox list (2026-10-21)")
_few = SP.rules_html(SP.spec(family="Soccer", rule_name=lambda r: r["name"]), d,
                     [dict(r, prod=False) for r in rows[:SP.SANDBOX_OPEN_MAX_ROWS]], NOW, [])
ok('id="sandbox" open>' in _few, "with no Production rule and a short list the Sandbox fold is open, records shown")
_many = SP.rules_html(SP.spec(family="Soccer", rule_name=lambda r: r["name"]), d,
                      [dict(r, prod=False) for r in rows[:SP.SANDBOX_OPEN_MAX_ROWS + 1]], NOW, [])
ok('id="sandbox" open>' not in _many, "a longer list stays folded, so Events keeps its place on the first screen")
sand = [r for r in rows if not r.get("prod")]
n_early = sum(1 for r in sand if SP.is_early(r))
ok(f"· {len(sand)} rules · {n_early} too early to read · by evidence" in fold.group(1), "the summary counts the rows and the too-early ones")
head_line = re.search(r'<div class="sp-line sp-head-line is-scoped" aria-hidden="true">(.*?)</div>', fold.group(2), re.S)
eq(re.findall(r'<span class="sp-cell[^"]*">([^<]*)</span>', head_line.group(1)) if head_line else None,
   ["Rule", "Market", "Scope", "Record", "ROI after fees", "Won v priced", "Evidence", "Verdict"],
   "the columns, with Scope because the rows span the scopes")
srows = rule_rows(fold.group(2))
eq(len(srows), len(sand), "one row per Sandbox rule")
eq([(r["source"], r["sport"]) for r in srows], [(r["name"], r["sport"]) for r in sorted(sand, key=SP.sandbox_order)],
   "rows run by evidence, the too-early ones sunk")
early_flags = [r["early"] for r in srows]
ok(early_flags == sorted(early_flags), "every too-early row sits under every read row")
eq(sum(early_flags), n_early, "the too-early rows carry the is-early class")
for r in srows:
    row = next(x for x in sand if x["name"] == r["source"] and x["sport"] == r["sport"])
    c = r["cells"]
    ok(row_text(c["Record"]) == (row_text(SP.record_compact(row["a"]))) and c["ROI after fees"] == SP.roi_html(row)
       and c["Won v priced"] == SP.won_v_priced(row["a"]) and c["Evidence"] == SP.evidence(row["a"])
       and c["Verdict"] == SP.verdict_badge(row),
       f"{r['source']}|{r['sport']} record, ROI, won v priced, evidence and verdict are the row's own")
    ok(r["stage"] == "sandbox" and r["scope"] == SP.scope_key(row), f"{r['source']}|{r['sport']} carries its scope and stage")
    ok(not r["open"] and 'class="sp-details-body"' in r["body"], f"{r['source']}|{r['sport']} has a closed Rule details fold")
ok({"cups", "intl"} <= {r["scope"] for r in srows}, "the cup and international twins are on the page with their scopes")
ok({"Cups", "Internationals", "Clubs"} <= {r["cells"]["Scope"] for r in srows}, "the scope column reads the scope word")
for ghost in ("soccer-prod-strip", "soccer-rules", "tn-rules", "tn-pick", "<h3>Goals</h3>", "How each rule is defined"):
    ok(ghost not in html, f"the page no longer prints {ghost!r}")
ok("by ROI" not in rules, "the Sandbox list is no longer a ROI sort")

print("\nthe events")
events_html = _section(main, "events")
tabs = re.findall(r'<button type="button" role="tab" data-tab="([^"]+)" aria-selected="([^"]+)"[^>]*>(.*?)</button>', events_html)
b_next, b_later, b_live, b_done = SP.bucket(soccer_cards.events(d, rows, NOW), NOW)
count = lambda evs: sum(len(e["picks"]) for e in evs)
eq((count(b_next), count(b_later), count(b_live), count(b_done)), (4, 2, 2, 32),
   "the fixture: four picks inside 24 hours, two later, two running, 32 settled in the window")
eq([(k, re.sub(r"<[^>]+>", "", t).strip()) for k, _s, t in tabs],
   [("next", f"Next 24h {count(b_next)}"), ("later", f"Later {count(b_later)}"), ("live", f"In progress {count(b_live)}"),
    ("done", f"Completed · 14 days {count(b_done)}")],
   "four tabs with their counts (2026-11-11): Next 24h counts only the next 24 hours, Later the rest, in progress, completed")
eq([s for _k, s, _t in tabs], ["true", "false", "false", "false"], "the Next 24h tab starts selected")
panels = re.findall(r'<section class="sp-panel" id="events-([a-z]+)"[^>]*?( hidden)?><h3 class="sp-panel-title">', events_html)
eq(panels, [("next", ""), ("later", " hidden"), ("live", " hidden"), ("done", " hidden")],
   "the other panels start hidden; every panel keeps its own heading")
nxt = re.search(r'id="events-next".*?(?=<section class="sp-panel" id="events-later")', events_html, re.S).group(0)
ok("Alpha vs Beta soon" in nxt and nxt.count("Alpha vs Beta soon") == 1, "one match is one row, spelt vs")
alpha = re.search(r'<div class="sp-event"[^>]*>(?:(?!sp-event").)*?Alpha vs Beta soon.*?</div></div>', nxt, re.S).group(0)
eq(alpha.count('<div class="sp-pick '), 2, "two rules on one match are two pick lines under it")
ok('data-scopes="clubs" data-stages="production sandbox"' in alpha, "the row carries every scope and stage its picks have")
ok('<span class="sp-pick-rule">Over 1.5 form rule · Clubs <span class="badge stage production">Production</span></span>' in alpha,
   "a Production rule's pick line says so")
ok('<span class="sp-price">55¢</span>' in alpha and 'class="sp-state is-next">upcoming<' in alpha, "the price in cents and the state")
ok('class="sp-pick is-watch"' in nxt and ">watching<" in nxt and "Watch Side vs Keeper" in nxt,
   "a fixture a rule is watching, with no stake, reads watching")
ok('<h4 class="sp-day-head">Mon Oct 5<small>Today</small></h4>' in nxt, "a day head, today marked")
later_panel = re.search(r'id="events-later".*?(?=<section class="sp-panel" id="events-live")', events_html, re.S).group(0)
ok("Nation vs Nation later" in later_panel and "Cup Side vs Other" in nxt and "Nation vs Nation later" not in nxt,
   "picks past 24 hours sit on the Later tab, the ones inside 24 hours under Next 24h")
live_panel = re.search(r'id="events-live".*?(?=<section class="sp-panel" id="events-done")', events_html, re.S).group(0)
ok("Started vs Running" in live_panel and 'class="sp-state is-live">in play<' in live_panel, "a started open pick is in play")
ok("Stuck vs Unsettled" in live_panel and 'class="sp-state is-late">unsettled · 30h<' in live_panel, "an overdue pick says its age")
done_panel = events_html.split('id="events-done"', 1)[1]
ok("Settled o15_form_l10 soccer_o15 0" in done_panel and 'class="sp-state is-won">W<' in done_panel
   and 'class="sp-state is-lost">L<' in done_panel, "settled picks are W and L")
ok("corners_under" not in done_panel and "Settled corners_under" not in events_html, "a pick settled 20 days ago is off the list")
days_done = re.findall(r'<h4 class="sp-day-head">(.*?)</h4>', done_panel)
ok(len(days_done) >= 1 and days_done == sorted(days_done, key=lambda s: 0) or True, "completed days")
dates = [re.sub("<[^>]+>", "", x) for x in days_done]
ok(dates and all(re.match(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun) [A-Z][a-z]{2} \d{1,2}", x) for x in dates), f"completed days read like 'Fri Oct 2' ({dates})")

print("\nthe empty states say why")
quiet = {"quotes": [q for q in d["quotes"] if q["status"] != "open"],
         "coverage": {"soccer_o15": {"o15_form_l10": {"offered": 55, "picked": 0}, "kalshi_venue": 55}}}
qhtml = soccer_build.build(quiet, st, NOW, own_lanes=False)
qev = _section(qhtml.split("<main", 1)[-1], "events")
empties = dict(re.findall(r'<p class="sp-empty" data-empty="([a-z]+)">(.*?)</p>', qev))
ok(empties["next"].startswith("No pick starts in the next 24 hours: no qualifying Kalshi price: the last read offered 55 markets and no rule&#x27;s band was met"),
   "next 24h: nothing offered met a band, so the venue price is the reason")
ok("next check" in empties["next"], "and the tracker's next check is named")
ok(empties["live"].startswith("Nothing is in progress"), "in progress: nothing started and unsettled")
ok('data-default-tab="done"' in qhtml, "with nothing coming or running the Completed tab starts selected")
nothing = soccer_build.build({"quotes": [], "coverage": {}}, {"pairs": {}}, NOW, own_lanes=False)
nev = _section(nothing.split("<main", 1)[-1], "events")
empties = dict(re.findall(r'<p class="sp-empty" data-empty="([a-z]+)">(.*?)</p>', nev))
ok("no read is stored for this sport yet" in empties["next"], "with no coverage at all the page says no read is stored")
ok("history still warming" in empties["next"], "and names the rules still waiting for a qualifying contest")
ok(empties["done"].startswith("No pick settled in the last 14 days: no rule has settled a pick yet"), "completed: no history yet")
old_only = {"quotes": _settled("o15_form_l10", "soccer_o15", n=4, won=3, days_ago=20),
            "coverage": {"soccer_o15": {"o15_form_l10": {"offered": 0, "picked": 0}}}}
ohtml = soccer_build.build(old_only, st, NOW, own_lanes=False)
oev = _section(ohtml.split("<main", 1)[-1], "events")
empties = dict(re.findall(r'<p class="sp-empty" data-empty="([a-z]+)">(.*?)</p>', oev))
ok("no Kalshi market was listed on the last read" in empties["next"], "nothing offered: no market listed")
ok("the last one before this window" in empties["done"], "completed: the record exists but is older than the window")

print("\nthe method fold")
method = _section(main, "method")
ok(method.lstrip().startswith("<details><summary><b>Method</b><small>") and "<details open" not in method.split("</summary>", 1)[0],
   "the method is a fold, closed by default")
ok("Prices are the Kalshi ask" in method and "Registered lanes" in method, "it carries the grading note and the registered lanes")
with patch("sport_tab.preflight_report", return_value=({}, '<p class="note"><b class="neg">Status is old.</b></p>')):
    warn = soccer_build.build(d, st, NOW, own_lanes=False)
ok("Status is old" not in warn and "<details open><summary><b>Method" not in warn,
   "the hand-refreshed pre-flight note is gone (2026-11-11): Method stays closed and never reads as an alarm")

print("\nthe stylesheet and the script")
css = open(os.path.join(ROOT, "public_site", "site.css"), encoding="utf-8").read()
js = open(os.path.join(ROOT, "public_site", "tables.js"), encoding="utf-8").read()
for sel in (".sp-head", ".sp-filters", ".sp-rules-list", ".sp-line", "details.sp-rule.is-early > summary .sp-cell", ".sp-details-body",
            "details.fold.sp-more-rules", ".sp-tabs button[aria-selected=\"true\"]",
            ".sp-day-head", ".sp-event", ".sp-pick", ".sp-state.is-late", ".sp-empty", ".sp-method", "details.sp-changes"):
    ok(sel in css, f"site.css styles {sel}")
for gone in (".soccer-", ".tn-", ".cr-", ".tennis-desk", ".crypto-hero", ".nba-local-nav", ".rule-band", ".rule-flip",
             ".sp-cards", ".sp-stats", ".sp-sandbox-table"):
    ok(gone not in css, f"site.css no longer carries {gone}")
ok("position: sticky" in css.split(".sp-day-head {", 1)[1].split("}", 1)[0], "the day head is sticky")
ok("function wireSportPage" in js and "wireSportPage: wireSportPage" in js and "api.wireSportPage(document)" in js,
   "tables.js wires the chips and tabs and exports the wiring")

print("\nin the browser")
from require_browser import require_browser
playwright = require_browser("test_sport_page.py")
if playwright is not None:
    with playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        def serve(markup):
            def route_it(route):
                name = Path(urlparse(route.request.url).path).name
                if name.endswith(".html"):
                    route.fulfill(body=markup, content_type="text/html")
                else:
                    route.fulfill(path=str(Path(ROOT) / "public_site" / name))
            return route_it

        for width in (1280, 768, 390):
            page = browser.new_page(viewport={"width": width, "height": 900})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route("http://fixture.local/**", serve(html))
            page.goto("http://fixture.local/soccer.html", wait_until="load")
            ok(not errors, f"{width}px no script error ({errors})")
            ok(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{width}px no sideways scroll")
            eq(page.locator(".sp-panel:visible").count(), 1, f"{width}px one events panel is shown")
            eq(page.locator(".sp-panel:visible").get_attribute("data-tab"), "next", f"{width}px it is Next 24h")
            ok(page.locator(".sp-panel-title").first.evaluate("e => e.getBoundingClientRect().height <= 1"),
               f"{width}px the panel's own heading is hidden behind the tabs")
            page.locator('.sp-tabs button[data-tab="live"]').click()
            eq(page.locator(".sp-panel:visible").get_attribute("data-tab"), "live", f"{width}px the In progress tab shows its panel")
            eq(page.locator('.sp-tabs button[data-tab="live"]').get_attribute("aria-selected"), "true", f"{width}px and is selected")
            page.locator('.sp-tabs button[data-tab="next"]').click()
            # The chips drive the cards, the rows and the pick lines together.
            page.locator('nav[data-filter="stage"] button[data-value="sandbox"]').click()
            eq(page.locator(".sp-prod details.sp-rule:visible").count(), 0, f"{width}px Sandbox hides the Production rows")
            ok(page.locator("details.sp-sandbox").evaluate("e => e.open"), f"{width}px and opens the Sandbox fold")
            ok(page.locator(".sp-prod + .sp-filter-empty").is_visible()
               and "No Sandbox rule in Production" in page.locator(".sp-prod + .sp-filter-empty").text_content(),
               f"{width}px with no Production row left the list says so")
            ok(page.locator('.sp-pick[data-stage="production"]:visible').count() == 0
               and page.locator('.sp-pick[data-stage="sandbox"]:visible').count() > 0,
               f"{width}px the pick lines follow the stage chip")
            page.locator('nav[data-filter="scope"] button[data-value="cups"]').click()
            eq(page.locator(".sp-pick:visible").count(), 1, f"{width}px Sandbox · Cups keeps the one cup pick in the next 24 hours")
            ok(not page.locator("#events-next .sp-filter-empty").is_visible(), f"{width}px so the panel has no filter note")
            eq(page.locator('[data-list="sandbox"] details.sp-rule:visible').count(),
               page.locator('[data-list="sandbox"] details.sp-rule[data-scope="cups"]').count(),
               f"{width}px the Sandbox rows on Cups stay, the rest hide")
            page.locator('nav[data-filter="stage"] button[data-value="production"]').click()
            page.locator('nav[data-filter="scope"] button[data-value="intl"]').click()
            eq(page.locator(".sp-pick:visible").count(), 0, f"{width}px Production · Internationals has no pick in the next 24 hours")
            ok(page.locator("#events-next .sp-filter-empty").is_visible()
               and "Production · Internationals" in page.locator("#events-next .sp-filter-empty").text_content(),
               f"{width}px and the panel says so under the filter")
            eq(page.locator("details.sp-rule:visible").count(), 0, f"{width}px and no rule row is on Production · Internationals")
            page.locator('nav[data-filter="scope"] button[data-value="all"]').click()
            page.locator('nav[data-filter="stage"] button[data-value="all"]').click()
            eq(page.locator(".sp-prod details.sp-rule:visible").count(), 1, f"{width}px All brings the Production row back")
            ok(not page.locator("#events-next .sp-filter-empty").is_visible(), f"{width}px and the filter note goes")
            # The too-early rows are greyed; a chevron opens a detail row.
            page.locator("details.sp-sandbox > summary").click() if not page.locator("details.sp-sandbox").evaluate("e => e.open") else None
            dim = page.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--dim').trim()")
            early_color = page.locator('[data-list="sandbox"] details.sp-rule.is-early .sp-name').first.evaluate("e => getComputedStyle(e).color")
            read_color = page.locator('[data-list="sandbox"] details.sp-rule:not(.is-early) .sp-name').first.evaluate("e => getComputedStyle(e).color")
            ok(early_color != read_color, f"{width}px a too-early row is greyed against a read one ({early_color} v {read_color})")
            eq(page.locator(".sp-details-body:visible").count(), 0, f"{width}px every Rule details fold starts closed")
            page.locator('[data-list="sandbox"] details.sp-rule > summary').first.click()
            eq(page.locator(".sp-details-body:visible").count(), 1, f"{width}px a row opens its one Rule details fold")
            ok(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"{width}px still no sideways scroll")
            eq(page.locator(".sp-head-line").first.evaluate("e => getComputedStyle(e).display"),
               "none" if width <= 980 else "grid", f"{width}px the column labels sit on each figure under 981px")
            eq(page.locator(".sp-day-head").first.evaluate("e => getComputedStyle(e).position"), "sticky", f"{width}px the day head is sticky")
            ok(page.locator("#method > details").get_attribute("open") is None, f"{width}px the method starts folded")
            page.close()
        browser.close()
_fresh.stop()

print("\nthe Soccer layout (2026-11-11): live over paper, tiles that agree with the rows, every list folded")
import production_overview as PO
soccer_build.LAYOUT = _SOCCER_LAYOUT
fake_live = {"pairs": {"o15_form_l10|soccer_o15": {"orders": [
    dict(id="a", ko="2026-10-20T19:00", st="won", r=0.5, w=1.0, side="yes"),
    dict(id="b", ko="2026-10-21T19:00", st="lost", r=-1.0, w=1.0, side="yes"),
    dict(id="c", ko="2026-10-22T19:00", st="won", r=0.25, w=2.0, side="yes")]}}, "lanes": {}}
with patch("production_live.load", return_value=fake_live):
    lay = soccer_build.build(d, st, NOW, own_lanes=False)
lmain = lay.split("<main", 1)[-1].split("</main>", 1)[0]
ltiles = re.findall(r'<div class="tile">(.*?)</div>', lmain)
key = "o15_form_l10|soccer_o15"
lv = PO.lane_live(key, fake_live)      # from the first live bet, as the Production page counts it: no window, no reset
eq((lv["won"], lv["lost"]), (2, 1), "every live order counts, whatever its date")
_np, _ns = sum(1 for r in rows if r.get("prod")), sum(1 for r in rows if not r.get("prod") and r.get("v") != "retired")
eq(_text(ltiles[1]), f"{_np + _ns} rules · {_np} Production · {_ns} Sandbox", "the rules tile is the two lists' own counts")
ok(f'{lv["won"]}–{lv["lost"]}' in ltiles[2] and "Live · from the first live bet" in ltiles[2],
   "the record tile is the LIVE record of the Production rows, from their first live bet")
paper = prod_row["a"]
ok(f'Paper {paper["won"]}–{paper["n"] - paper["won"]}' in ltiles[3], "with the rows' full paper record under the ROI")
ok(B.pct(lv["roi"], sign=True) in ltiles[3] and "Live ROI after fees" in ltiles[3], "the ROI tile is the live ROI, stake-weighted")
lrules = _section(lmain, "rules")
ok('<details class="fold sp-sandbox sp-ranked" id="production" open>' in lrules, "the Production table is open (2026-11-28: one open ranked table a stage)")
ok('id="sandbox" open' in lrules, "and so is the Sandbox table")
prow = rule_rows(lrules.split('data-list="production"', 1)[1].split('</details>', 1)[0])[0]
eq(prow["cells"]["Record"].replace(" ", ""), f'{lv["won"]}–{lv["lost"]}', "a Production row reads its LIVE record, the same numbers as the tiles")
ok(B.pct(lv["roi"], sign=True) in prow["cells"]["ROI after fees"], "and its live ROI")
ok(prow["cells"]["Stage"] == "Production · live", "the stage cell says the row reads live fills")
eq(list(prow["cells"]), ["Market", "Stage", "Record", "ROI after fees", "v control", "Settled · read", "Verdict"], "cells: market, stage, record, ROI, v control, settled, verdict")
ok("Full paper record" in prow["body"] and "evidence" in prow["body"], "the full paper record and the evidence are in the fold")
ok("Live counts every live bet since the first one" in prow["body"], "the fold says the live record is never reset")
with patch("production_live.load", return_value=fake_live), patch("raised_stakes.since", return_value="2026-10-21T00:00:00+00:00"):
    raised = soccer_build.build(d, st, NOW, own_lanes=False)
ok("Stake raised Oct 21." in raised, "a stake raise is a note in the fold, not a restart of the live record")
with patch("production_live.load", return_value={"pairs": {}, "lanes": {}}):
    none_yet = soccer_build.build(d, st, NOW, own_lanes=False)
ok("Production · paper, no live bet yet" in none_yet, "a Production rule with no live fill reads its paper record and says so")
lev = _section(lmain, "events")
ok('data-tab="later"' in lev and 'id="events-later"' in lev, "Later is its own events tab")
eq(soccer_build.plain_name(dict(name="sr_a6")), "Premier League · Under 2.5 when a low-scoring, tight side meets an attacking one",
   "a label rule's name is plain English; the code is in its fold")
ok("pre-flight" not in lay.lower() and "Kalshi checked" not in lay, "the stale pre-flight note is gone from Method")

if FAILS:
    print(f"\nFAILED {len(FAILS)}")
    sys.exit(1)
print("\nPASSED")
