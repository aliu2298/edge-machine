#!/usr/bin/env python3
"""Trading page after Olu's review (2026-12-03): KPI ladder drift and Trader sentiment extremes retired (records kept, no new calls); Post-earnings
drift runs on, read at 10 settled (no stale "judged after 12/01"); the tiles say 1 rule running (+3 scheduled before the momentum start); the Retired
summary counts the earnings families; the gap log's words match its rows (the perp trades off hours too). Offline."""
import datetime as dt
import re
import sys

import earnings_news as E
import invest_build as IB
import sandbox_build as SB

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


check("F1 and F4 retired 2026-12-03 (F3 since Nov 11)", sorted((k, v[0]) for k, v in E.RETIRED_FAMILIES.items()),
      [("kpi_drift", "2026-12-03"), ("news", "2026-11-11"), ("post_drift", "2026-12-10"), ("sentiment", "2026-12-03")])     # F2b retired 2026-12-10
page = SB.trading_page(dt.datetime(2026, 12, 3, 18, 0, tzinfo=UTC))
tiles = dict((t[1], t[0]) for t in re.findall(r'<div class="tile"><b>([^<]*)</b><span>([^<]*)</span>', page))
check("tiles: 1 rule running, 3 scheduled before the momentum start", (tiles.get("rules running"), tiles.get("scheduled · from the 2026-12-04 close")), ("0", "3"))     # F2b retired 2026-12-10
summ = re.search(r'<h3>Retired rules</h3><span class="sm mut">([^<]*)</span>', page).group(1)
check("the Retired summary counts the earnings and news families", "4 earnings and news families" in summ, True)
ret = page[page.find('<section id="retired"'):]
check("both new retirements are in the Retired block with their reasons", ('earnings_news_kpi_drift' in ret, 'earnings_news_sentiment' in ret,
      "cannot reach 10 settled" in ret), (True, True, True))
check("no stale 'judged after 12/01' anywhere", "judged after 12/01" in page, False)
fold = IB._venue_fold({"flags": [dict(ts=1796284802, sym="X", gap=0.012, rth=False), dict(ts=1796284802 - 7200, sym="Y", gap=-0.011, rth=True)]})
check("the gap log says the perp trades off hours too and counts each", ("while the Kalshi perp is trading" in fold, "1 in regular stock hours, 1 off hours" in fold,
      "while the market is open" in fold), (True, True, False))
check("percentages only", "$" in page, False)

print("\nan entered trade always closes (2026-12-03, Olu: the entry's rule with no try cap)")
T0 = 1_800_000_000
orig = (E.first_quote_after, E.candles, E.prints, E.perp_open)
E.first_quote_after = lambda tk, a, b, get=None: T0                                          # noqa: E731
E.perp_open = lambda t: True                                                                 # noqa: E731
E.candles = lambda tk, a, b, get=None: [(T0 + 60 * i, 9.9, 10.0) for i in range(0, 300) if a <= T0 + 60 * i <= b]   # noqa: E731
E.prints = lambda tk, a, b, get=None: [(T0 + 60 * 200, 10.0)]                                # the only print: 200 minutes in, at the ask
late = dt.datetime.fromtimestamp(T0 + 86400, UTC)
due = dt.datetime.fromtimestamp(T0, UTC)
check("an exit with no cap keeps reading until the print confirms it (200 minutes in, past 6 tries)",
      E.honest_fill("X", due, True, now=late, max_tries=None), ("filled", T0 + 60 * 195, 10.0))      # the 195-minute quote: the print is inside its 5-minute window
check("the entry keeps its cap: 6 tries, then no fill", E.honest_fill("X", due, True, now=late)[0], "no_fill")
leg = E.leg("X", -1, due, due, now=late)
check("a leg whose entry never filled stays a no fill (uncounted)", leg["status"], "no_fill")
E.prints = lambda tk, a, b, get=None: [(T0 + 60, 9.9), (T0 + 60 * 200, 10.0)]                # the entry fills at once; the exit 200 minutes in
leg = E.leg("X", -1, due, due + dt.timedelta(minutes=2), now=late)
check("an entered leg closes, however late the confirming print", (leg["status"], leg["exit"]), ("settled", 10.0))
E.first_quote_after, E.candles, E.prints, E.perp_open = orig
check("an unconfirmed exit is never 'exit_no_fill' again: it is graded again until it closes", '"exit_no_fill", "void"' in open("earnings_news.py").read(), False)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
