#!/usr/bin/env python3
"""The sport pages are scannable: numbers on load, words on request.

- No registration or definition text is visible on load. Every registered note,
  every parameter list, dated change log and recent-picks list sits inside a
  closed <details> (the rule's "Rule details" fold, or the closed Sandbox fold
  around it). Checked on the markup of all five template pages, built from a
  fixture and from the committed ledger.
- Outside a closed fold, nothing in the Rules section is a sentence: no text run
  there is longer than a short line (MAX_WORDS words).
- In Chromium at 1366x768, the lead heading is on the first screen on Soccer and
  Tennis (the cheap-side section where a page has one, 2026-10-27; else Events), as published and with every soccer rule promoted at once (the "Show N
  more" fold holds the rest); no definition is visible until a row is opened, and
  opening one shows it.
"""
import datetime
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import sandbox_build as B
import sandbox_sources as S
import sandbox_track as T
import sport_page as SP
import sport_tab

FAILS = []
ROOT = os.path.dirname(os.path.abspath(__file__))
NOW = datetime.datetime(2026, 10, 12, 16, 0, tzinfo=datetime.timezone.utc)
# A visible line in the Rules section may be at most this many words.
MAX_WORDS = 12
# What only a rule's words are drawn with.
WORD_CLASSES = {"sp-def", "sp-params", "sp-changes", "sp-details-body", "rule-picks", "sp-before-reset"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


def ok(cond, msg):
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        FAILS.append(msg)


class Runs(HTMLParser):
    """Every text run in <main>, with whether it sits inside a closed <details>,
    inside an element drawn only for a rule's words, and inside #rules."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []          # (tag, closed_details, words, rules, summary)
        self.runs = []

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        a = dict(attrs)
        top = self.stack[-1] if self.stack else ("", False, False, False, False)
        classes = set((a.get("class") or "").split())
        closed = top[1] or (tag == "details" and "open" not in a)
        words = top[2] or bool(classes & WORD_CLASSES)
        rules = top[3] or a.get("id") == "rules"
        summary = top[4] or tag == "summary"
        # A <summary> is drawn even when its <details> is closed.
        if tag == "summary" and top[1] is False and self.stack and self.stack[-1][0] == "details":
            closed = False
        self.stack.append((tag, closed, words, rules, summary))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        text = " ".join(data.split())
        if not text or not self.stack:
            return
        tag, closed, words, rules, _summary = self.stack[-1]
        if tag in ("script", "style"):
            return
        self.runs.append(dict(text=text, closed=closed, words=words, rules=rules))


def runs_of(html):
    main = html.split("<main", 1)[-1].split("</main>", 1)[0]
    parser = Runs()
    parser.feed("<main" + main)
    return parser.runs


def check(html, label, notes):
    """No rule's words on load; no sentence in the Rules section outside a closed fold."""
    runs = runs_of(html)
    shown_words = [r["text"][:70] for r in runs if r["words"] and not r["closed"]]
    ok(not shown_words, f"{label}: every definition, parameter list, change log and pick list is inside a closed fold"
       + (f" (shown: {shown_words[:2]})" if shown_words else ""))
    shown_notes = []
    for note in notes:
        probe = " ".join(note.split())[:60]
        if len(probe) < 30:
            continue
        for r in runs:
            if probe[:40] in r["text"] and not r["closed"]:
                shown_notes.append(probe[:40])
                break
    ok(not shown_notes, f"{label}: no registered note is visible on load"
       + (f" ({shown_notes[:2]})" if shown_notes else ""))
    ok(not any("REGISTERED" in r["text"] and not r["closed"] for r in runs),
       f"{label}: no 'PRE-REGISTERED' paragraph is visible on load")
    long_runs = [r["text"] for r in runs if r["rules"] and not r["closed"] and len(r["text"].split()) > MAX_WORDS]
    ok(not long_runs, f"{label}: nothing in the Rules section is longer than {MAX_WORDS} words outside a closed fold"
       + (f" ({long_runs[:1]})" if long_runs else ""))
    folds = re.findall(r'<details class="sp-rule[^"]*"[^>]*>', html)
    ok(folds and not any(" open" in f for f in folds), f"{label}: every rule's Rule details fold starts closed ({len(folds)})")
    ok("<details open" not in html.split('id="rules"', 1)[-1].split('id="events"', 1)[0],
       f"{label}: no fold in the Rules section starts open")


def notes_for(rows):
    return [str(r["meta"].get("note") or "") for r in rows] + [str(c) for r in rows for c in (r["meta"].get("changes") or [])]


print("the markup, from the committed ledger")
import soccer_build
import tennis_build
import cricket_build
import crypto_build
import commodities_build
from unittest.mock import patch
_fresh = patch("sport_tab.preflight_report",
               return_value=({}, '<div class="note sm">Kalshi checked 1.0h ago.</div>'))
_fresh.start()
d, st = T.load(), T.load_stages()
pages = {
    "soccer": (soccer_build.build(d, st, NOW), sport_tab.family_rows(d, st, "Soccer")),
    "tennis": (tennis_build.build(d, st, NOW), sport_tab.family_rows(d, st, "Tennis")),
    "cricket": (cricket_build.build(d, st, NOW), sport_tab.family_rows(d, st, "Cricket")),
    "crypto": (crypto_build.build(d, st, NOW), crypto_build.page_rows(d, st)),
    "commodities": (commodities_build.build(d, st, NOW), commodities_build.page_rows(d, st)),
}
for key, (html, rows) in pages.items():
    check(html, key, notes_for(rows))

print("\nevery soccer rule promoted at once")
promoted = {"pairs": dict((st.get("pairs") or {}),
                          **{f'{r["name"]}|{r["sport"]}': {"stage": "production", "by_hand": "2026-10-08",
                                                          "promoted_at": "2026-10-08T00:00:00+00:00"}
                             for r in pages["soccer"][1]})}
crowded = soccer_build.build(d, promoted, NOW, own_lanes=False)   # the tracker rows alone: the count below is theirs
crowded_rows = sport_tab.family_rows(d, promoted, "Soccer")
check(crowded, "soccer, all promoted", notes_for(crowded_rows))
# A control (soccer_index.CONTROLS) folds into the lane it judges and is never a row of its own, so it is
# not counted here; corners_fav_fade_all joined the rows when it logged its first pick (Dec 5).
import soccer_index
prod = [r for r in crowded_rows if r.get("prod") and r["name"] not in soccer_index.CONTROLS]
# 2026-11-28 (Olu): the Soccer page's Production list is one open ranked table holding every row (soccer_index).
fold_p = crowded.split('data-list="production"', 1)
ok(len(fold_p) == 2 and fold_p[1].split('<section id="events"', 1)[0].split('id="sandbox"', 1)[0].count('<details class="sp-rule') == len(prod),
   "the Production table has every Production row in it")
ok("more Production rules" not in crowded and f"· {len(prod)} rules ·" in crowded.split('id="production"', 1)[1][:400], "no Show N more; the table counts the rules")

print("\nthe words are still on the page, in their folds")
html, rows = pages["tennis"]
for r in rows:
    note = " ".join(str(r["meta"].get("note") or "").split())
    if note:
        ok(B.esc(note) in html, f"tennis {r['name']}|{r['sport']}: the full registration is in its fold, verbatim")
    if r["meta"].get("frozen"):
        ok(f'<span class="badge stage" title="Frozen {r["meta"]["frozen"]}">Frozen</span>' in html,
           f"tennis {r['name']}|{r['sport']}: Frozen is a small badge, the date in its tooltip")

print("\nin the browser at 1366x768")
from require_browser import require_browser
playwright = require_browser("test_sport_scannable.py")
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

        cases = [("soccer", pages["soccer"][0]), ("tennis", pages["tennis"][0]),
                 ("soccer, all promoted", crowded)]
        for path in ("soccer.html", "tennis.html"):
            published = Path(ROOT) / "public_site" / path
            if published.exists():
                cases.append((f"published {path}", published.read_text(encoding="utf-8")))
        for label, markup in cases:
            for scheme in ("light", "dark"):
                page = browser.new_page(viewport={"width": 1366, "height": 768}, color_scheme=scheme)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.route("http://fixture.local/**", serve(markup))
                page.goto("http://fixture.local/sport.html", wait_until="load")
                got = page.evaluate("""() => {
                    // 2026-10-27 (Olu): a page with a cheap-side section leads with it, so that is the
                    // heading that must be on the first screen; Events follows it.
                    // 2026-11-28 (Olu): Club 82 is the first block on the Soccer page, so its heading leads there.
                    // 2026-11-28 (Olu): the Soccer page is one ranked index, so the Rules heading leads it; the tennis page is closed, its Retired block leads.
                    const h = (document.querySelector('.sp-ranked') && document.querySelector('#rules h2') || document.querySelector('#club82 h2') || document.querySelector('#cheap-side h2') || document.querySelector('#events h2')
                               || document.querySelector('#retired h3')).getBoundingClientRect();
                    const words = [...document.querySelectorAll('.sp-def, .sp-params, .sp-changes, .sp-details-body, .rule-picks')]
                        .filter(e => e.checkVisibility()).length;
                    return { top: Math.round(h.top), bottom: Math.round(h.bottom), inner: innerHeight, words,
                             overflow: document.documentElement.scrollWidth > innerWidth };
                }""")
                ok(not errors, f"{label} ({scheme}): no page error")
                ok(got["bottom"] <= got["inner"],
                   f"{label} ({scheme}): the lead heading (the cheap-side section where there is one, else Events) "
                   f"is on the first screen (bottom {got['bottom']}px of {got['inner']})")
                ok(got["words"] == 0, f"{label} ({scheme}): no definition is visible on load ({got['words']})")
                ok(not got["overflow"], f"{label} ({scheme}): nothing scrolls sideways")
                if scheme == "light" and not label.startswith("published"):
                    # Tennis has no live rule row since 2026-11-02 (the UTR shortlist, its last, retired): every row
                    # sits in the collapsed Retired fold, so open that fold first and read a retired row's details.
                    row = page.locator("details.sp-rule > summary").first
                    if row.is_hidden():
                        page.locator("details.sp-retired > summary").first.click()
                        row = page.locator("details.sp-retired details.sp-rule > summary").first
                    row.click()
                    shown = page.evaluate("""() => [...document.querySelectorAll('details.sp-rule[open] .sp-def, details.sp-rule[open] .sp-params')]
                        .filter(e => e.checkVisibility()).length""")
                    ok(shown >= 1, f"{label}: opening a row's Rule details shows its definition")
                    ok(page.evaluate("document.documentElement.scrollWidth <= innerWidth"),
                       f"{label}: and still nothing scrolls sideways")
                page.close()
        browser.close()
_fresh.stop()

if FAILS:
    print(f"\nFAILED {len(FAILS)}")
    sys.exit(1)
print("\nPASSED")
