#!/usr/bin/env python3
"""One name map for production.html and soccer.html (2026-11-30): a soccer lane has the same plain-English name and the same 'from' date on both pages.
The date is the day the lane's paper record began (rule_names.start_day), the day the Soccer page's span starts on, never the first live bet."""
import html
import os
import re
import sys

import production_overview as PO
import rule_names as RN
import soccer_build as SB

FAILS = []
ROOT = os.path.dirname(os.path.abspath(__file__))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("one map, two callers")
for src, sport in (("sr_a6", "soccer_o25"), ("sr_a2", "soccer_u35"), ("sr_a3", "soccer_u35"), ("sr_c4", "soccer_o25"), ("sr_c3", "soccer_o25"), ("st_t1h", "soccer_team2")):
    row = dict(name=src, sport=sport)
    prod = PO.dated_name(dict(name="whatever it was called", key=f"{src}|{sport}", since="2026-01-01"))
    check(f"{src}: Production and Soccer print the same name and date", prod, RN.dated(SB.rule_name(row), src, sport))   # soccer_index.unique_names dates the index name this way
check("the plain name has no O+/D- codes", all(not re.search(r"[OD][+−-]", RN.plain_for(s) or "") for s in ("sr_a6", "sr_a2", "sr_a3", "sr_c4")), True)
check("the date is the first settled pick's start day, not the first live bet", RN.start_day("sr_a6", "soccer_o25"), "2026-10-18")
check("a name with a date is not dated twice", RN.dated("X · from Oct 18", "sr_a6", "soccer_o25"), "X · from Oct 18")
check("a lane with no record has no date, and the name stands", RN.dated("X", "no_such_source", None), "X")
check("the words for a pair test", RN.test_words(("pair", "O+D-", "O+D-")), "two attacking, tight sides meet")
check("the words for a mixed test", RN.test_words(("pair", "O-D-", "O+")), "a low-scoring, tight side meets an attacking one")

print("\\nthe built pages")
prod_path, soc_path = (os.path.join(ROOT, "public_site", f) for f in ("production.html", "soccer.html"))
if os.path.exists(prod_path) and os.path.exists(soc_path):
    text = lambda h: html.unescape(re.sub(r"<[^>]+>", "", h))
    p, s = open(prod_path, encoding="utf-8").read(), open(soc_path, encoding="utf-8").read()
    running = p.split("<h3>Retired lanes</h3>")[0]          # a retired lane need not be on the Soccer index
    lanes = {re.sub(r" · last bet [^·]*$", "", text(x)) for x in re.findall(r'<span class="ln">(.*?)</span>', running)}
    sn = {text(x) for x in re.findall(r'class="sp-name"[^>]*>(.*?)</b>', s)}
    dated = [n for n in lanes if " · from " in n and RN.plain_for("sr_a6") and re.search(r"when |form rule|low-scoring rule", n)]
    check("every dated soccer lane on Production is on Soccer under the same name", [n for n in dated if n not in sn], [])
    check("Production prints no code-style label names (O+D− v O+D+)", [n for n in lanes if re.search(r"\\bO[+−-]D[+−-]\\b", n)], [])
else:
    print("  (built pages not present: the page checks run after the pages are built)")

print(f"\\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
