#!/usr/bin/env python3
"""The Sandbox's Index by sport (2026-11-29): one row per page with lanes (NBA, Daily Markets, Combo and Trading included), best and worst at 10+
settled, a Production lane read on its LIVE record, an archived tab left out."""
import re
import sys

import sandbox_build as B

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(name, sport, n, roi, prod=False, v="working"):
    return dict(name=name, sport=sport, prod=prod, v=v, a=dict(n=n, roi_fee=roi), meta=dict(label=name.replace("_", " ").title()))


rows = [row("crypto_below", "crypto_fav", 40, 0.113, prod=True), row("econ_x", "econ_daily", 12, -0.05),
        row("soc_a", "soccer_o25", 20, 0.10), row("soc_gone", "soccer_o25", 30, 0.5, v="retired"), row("crk", "cricket", 15, 0.2)]
prod = {"crypto_below|crypto_fav": dict(name="Crypto below", group="Crypto · Econ · S&P", live=dict(n=25, roi=0.036)),
        "sp_sweep": dict(name="S&P 500 opening sweep, 10c sell 3x · from Nov 18", group="Crypto · Econ · S&P", live=dict(n=23, roi=0.40))}
# A Production row reads its live record through index_figure (#581: production_overview.lane_live on the published live file); the fixture's
# Crypto below is not in that file, so its live record is given here, the way lane_live would return it.
_real_fig = B.index_figure
B.index_figure = lambda r, blob: ((r["meta"]["label"] + " · from Oct 22", 0.036, 25, "live") if r["prod"] else _real_fig(r, blob))
html = B.sport_index(rows, prod)
import html as _h
cells = {re.sub(r"<[^>]+>", "", r[0]): [_h.unescape(re.sub(r"<[^>]+>", "", c)) for c in r]
         for r in (re.findall(r"<td[^>]*>(.*?)</td>", tr) for tr in re.findall(r"<tr>(.*?)</tr>", html)) if r}
check("the four daily-market families are one Daily Markets row", ("Daily Markets" in cells, "Crypto" in cells, "Econ" in cells), (True, False, False))
check("NBA and Trading have rows read from their own engines", all(x in cells for x in ("NBA", "Trading")), True)
check("Combo has no row: it closed and was archived 2026-12-03, its one paper combo and its hand picks no longer count", "Combo" in cells, False)
dm = cells["Daily Markets"]
check("Daily Markets counts its Sandbox rows and its own-feed Production lane", (dm[1], dm[2]), ("3", "2"))
cb = next(e for e in B._index_entries(rows, prod)["Daily Markets"] if e["key"] == "crypto_below|crypto_fav")
check("a Production lane is read LIVE, not on paper (+3.6% on 25, not +11.3% on 40), under the Production page's name", (cb["n"], cb["roi"], cb["live"], cb["name"]),
      (25, 0.036, True, "Crypto below"))
B.index_figure = _real_fig
check("the best is the live S&P sweep", "S&P 500 opening sweep" in dm[3] and "live" in dm[3], True)
check("a retired lane is not counted", cells["Soccer"][1], "1")
check("an archived tab (Cricket) has no row", "Cricket" in cells, False)
check("each row links to its page", ('href="./daily_markets.html"' in html, 'href="./combo.html"' in html, 'href="./trading.html"' in html,
                                     'href="./nba.html"' in html), (True, False, True, True))
check("percentages only, no guarded phrase", ("$" in html, __import__("sandbox_audit").COPY_RE.search(html)), (False, None))
print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
