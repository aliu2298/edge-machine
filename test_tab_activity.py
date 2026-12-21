#!/usr/bin/env python3
"""Offline checks (2026-11-05, Olu: "if nothing is running, archive it"): a sport tab with no active lane leaves the nav.

Active = not retired, not a baseline, with a bet or an open pick in its current record window. Checked at build time
(tab_activity.py writes data/tab_activity.json; site_chrome.nav reads it). A tab whose check fails stays. Nothing is
retired by the rule, and the tab returns on the first pick.
"""
import json
import os
import re
import sys
import tempfile

import site_chrome as C
import tab_activity as A

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("the row rule")
row = lambda **kw: dict(dict(v="promising", meta={}, a={"n": 0, "n_price": 0}, open=0), **kw)   # noqa: E731
check("a settled bet makes a lane active", A._row_active(row(a={"n": 3})), True)
check("an open pick makes it active", A._row_active(row(open=1)), True)
check("a registered lane with nothing on its current record is not", A._row_active(row()), False)
check("retired is not, whatever its record", A._row_active(row(v="retired", a={"n": 40})), False)
check("a baseline is not, whatever its record", A._row_active(row(meta={"kind": "Baseline"}, a={"n": 40})), False)

print("\nthe check")
real = A.check()
check("every sport tab is checked", sorted(real), sorted(A.TABS))
check("Cricket is archived: Polymarket (international) has no bet on its current record, the rest is retired",
      (real["cricket"]["archived"], real["cricket"]["active"]), (True, []))
check("Cricket's Polymarket row is NOT retired by the rule (its scope keeps logging)",
      "cricket" in __import__("sandbox_sources").SOURCES["polymarket"]["sports"], True)
check("Fights is archived: a baseline and a retired lane", (real["fights"]["archived"], real["fights"]["active"]), (True, []))
check("NFL is archived, taken out by hand (2026-11-11, Olu: END NFL): no active lane, dated from its retirement",
      (real["nfl"]["archived"], real["nfl"]["active"], real["nfl"]["since"]), (True, [], "2026-11-11"))
hf = A.archive_html({"tabs": {"nfl": {"archived": True, "since": "2026-11-11"}}})
check("its Archives entry keeps every NFL lane and both college football lanes with their final records",
      all(x in hf for x in ('id="archived-nfl"', "NFL team total · OVER 35-45c", "24–35", "+0.4%", "NFL team total · OVER main line +1",
                            "8–18", "−26.2%", "College football home underdog", "College football underdog", "./nfl.html",
                            "taken out of the top nav by hand")), True)
import site_chrome as _SC
_SC._ARCHIVED = None
check("NFL leaves the nav on every other page", "nfl" in [k for k, _l, _h in _SC.shown_pages("nba")], False)
check("no guarded phrase in the NFL entry", __import__("sandbox_audit").COPY_RE.search(hf), None)
for tab in ("nba", "soccer", "crypto", "commodities", "econ_daily", "finance_daily"):
    check(f"{tab} stays: it has an active lane", real[tab]["archived"], False)
# Culture closed down by hand 2026-11-28 (Olu): archived on every check, its lanes kept with their final records.
check("culture is archived by hand since 2026-11-28", (real["culture"]["archived"], A.RETIRED_TABS.get("culture")), (True, "2026-11-28"))
hc = A.archive_html({"tabs": {"culture": {"archived": True, "since": "2026-11-28"}}})
check("its Archives entry carries the close-down note and every Culture lane",
      all(x in hc for x in ('id="archived-culture"', "Archived 2026-11-28 (Olu: close down Culture)", "Trump mentions · 10c dip bid, hold",
                            "15c dip bid", "Rotten Tomatoes model", "Mentions · dump bid · paper watch",
                            "Attendance and performers · dump bid · paper watch", "./culture.html")), True)
check("no guarded phrase in the Culture entry", __import__("sandbox_audit").COPY_RE.search(hc), None)
_SC._ARCHIVED = None
# Tennis closed by hand 2026-11-28 (Olu): archived on every check, every lane kept with its final record.
check("tennis is archived by hand since 2026-11-28", (real["tennis"]["archived"], A.RETIRED_TABS.get("tennis")), (True, "2026-11-28"))
ht = A.archive_html({"tabs": {"tennis": {"archived": True, "since": "2026-11-28"}}})
check("its Archives entry carries the close note and the Challenger lane's three records, dated",
      all(x in ht for x in ('id="archived-tennis"', "Archived 2026-11-28 (Olu: close the tennis page until there is something worth testing)",
                            "Challenger underdog who has won here · paper, held", "10 of 36 won (held)", "+18.4%",
                            "Challenger 15-30c player · hold", "67 of 299 won (held)", "−8.9%",
                            "Challenger underdog who has won here · live", "1–5 (6 settled)", "−41.8%", "live 2026-11-24 to 2026-11-28",
                            "ATP total games · low over", "UTR daily shortlist", "./tennis.html")), True)
check("no guarded phrase in the Tennis entry", __import__("sandbox_audit").COPY_RE.search(ht), None)
_SC._ARCHIVED = None
check("Tennis leaves the nav on every other page", "tennis" in [k for k, _l, _h in _SC.shown_pages("nba")], False)
check("Culture leaves the nav on every other page", "culture" in [k for k, _l, _h in _SC.shown_pages("nba")], False)
saved = A.ADAPTERS["soccer"]
A.ADAPTERS["soccer"] = lambda d, st, now: 1 / 0
try:
    boom = A.check()["soccer"]
finally:
    A.ADAPTERS["soccer"] = saved
check("a tab whose check raises stays in the nav, with the error kept", (boom["archived"], bool(boom["error"])), (False, True))
prev = {"tabs": {"cricket": {"archived": True, "since": "2026-11-01"}}}
check("the first date a tab was archived is kept", A.check(previous=prev)["cricket"]["since"], "2026-11-01")

print("\nthe nav")
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "t.json")
    json.dump({"tabs": {"cricket": {"archived": True}, "fights": {"archived": True}, "nba": {"archived": False}}}, open(path, "w"))
    check("archived() reads the file", A.archived(path), {"cricket", "fights"})
    check("no file: nothing archived, every tab shows", A.archived(os.path.join(tmp, "none.json")), set())
saved_arch = C._ARCHIVED
try:
    C._ARCHIVED = frozenset({"cricket", "fights"})
    links = lambda key: re.findall(r"<a [^>]*>([^<]+)</a>", C.nav(key))   # noqa: E731
    check("an archived tab leaves the top nav", ("Cricket" in links("soccer"), "Fights" in links("soccer")), (False, False))
    check("the other market tabs stay in the menu", all(x in links("soccer") for x in ("NBA", "NFL", "Soccer", "Daily Markets")), True)
    check("its own page (still built, linked from Archives) keeps its link, current",
          bool(re.search(r'href="\./cricket\.html" aria-current="page">Cricket<', C.nav("cricket"))), True)
    C._ARCHIVED = frozenset()
    check("it comes back as soon as the check finds an active lane", "Cricket" in links("soccer"), True)
finally:
    C._ARCHIVED = saved_arch

print("\nthe Archives entry")
blob = {"tabs": {k: v for k, v in real.items()}}
h = A.archive_html(blob)
check("one entry per archived tab, under #archived-tabs", (h.startswith('<section id="archived-tabs">'),
      [x for x in re.findall(r'id="archived-([a-z_]+)"', h) if x != "tabs"]), (True, sorted(k for k, v in real.items() if v["archived"])))
c = h[h.find('id="archived-cricket"'):h.find("</details>", h.find('id="archived-cricket"'))]
check("Cricket's entry: its one line why, its retired lanes and the registered row, with records",
      ("Archived 2026-11-05" in c, "Oddspedia" in c, "Cricket consensus" in c, "no pick on its current record" in c,
       './cricket.html' in c), (True, True, True, True, True))
f = h[h.find('id="archived-fights"'):]
check("Fights' entry keeps the baseline and the retired UFC record", ("Boxing" in f and "baseline" in f, "UFC" in f and "retired" in f), (True, True))
check("no archived tab but NHL (taken out by hand): only its section", ('id="archived-nhl"' in A.archive_html({"tabs": {"nba": {"archived": False}}}),
      'id="archived-nba"' in A.archive_html({"tabs": {"nba": {"archived": False}}})), (True, False))
print("\nthe NHL tab, taken out by hand (2026-11-11, Olu: END NHL for now)")
saved = {k: A.ADAPTERS[k] for k in ("nhl",)}
A.ADAPTERS["nhl"] = lambda d, st, now: ["a lane"]           # even an adapter that says active
try:
    out = A.check()
    A.ADAPTERS["nhl"] = lambda d, st, now: 1 / 0             # or one that raises
    out2 = A.check()
finally:
    A.ADAPTERS.update(saved)
check("NHL is archived whatever its adapter says, dated from its retirement",
      (out["nhl"]["archived"], out["nhl"]["active"], out["nhl"]["since"], out2["nhl"]["archived"], out2["nhl"]["error"]),
      (True, [], "2026-11-11", True, None))
check("no tab is pinned any more", A.PINNED, {})
hn = A.archive_html({"tabs": {"nhl": {"archived": True, "since": "2026-11-11"}}})
check("its Archives entry keeps both retired lanes' final records, their baselines and the reason",
      all(x in hn for x in ('id="archived-nhl"', "6–1 (7 bets)", "−9.3%", "0–1 (1 bet)", "No edge in two full NHL studies",
                            "baseline", './nhl.html', "taken out of the top nav by hand")), True)
import site_chrome
site_chrome._ARCHIVED = None
check("NHL leaves the nav on every other page from the first build, but its own page still names it",
      ("nhl" in [k for k, _l, _h in site_chrome.shown_pages("nba")], "nhl" in [k for k, _l, _h in site_chrome.shown_pages("nhl")]),
      (False, True))
import sandbox_audit
check("no guarded phrase in the entries", (sandbox_audit.COPY_RE.search(h), sandbox_audit.COPY_RE.search(hn)), (None, None))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
