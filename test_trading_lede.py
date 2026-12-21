#!/usr/bin/env python3
"""The Trading page describes the rules it still shows.

Both crypto lanes are off the board. The lede and the meta description no
longer say the page is testing crypto rules. No live counts, no network,
and nothing is written.
"""
import datetime
import sys

import market_track as MT
import sandbox_build as SB

FAILS = []
NOW = datetime.datetime(2026, 10, 4, 12, tzinfo=datetime.timezone.utc)
OLD = "Stock and crypto rules under test"
# 2026-11-06: every stock and ETF rule is retired; the page leads with the running paper lanes and keeps the
# retired stock rules in one closed block at the bottom.
# 2026-11-11: the big-move rules and the gold and Nasdaq breakouts are retired too; the lede names what is left.
# 2026-11-28: the rebound rules retired Nov 22; momentum rotation starts at its first Friday close; the Invest gap log sits below.
LEDE = ("Paper lanes: earnings and news calls on Kalshi Invest stocks, and momentum rotation on S&amp;P 500 stocks from its first Friday close. "
        "Below them, the Kalshi Invest gap log (observation only). Paper only. Retired lanes and their records are at the bottom.")
META = "Paper trading lanes: earnings and news calls on Kalshi Invest stocks; retired lanes and stock rules kept at the bottom."
HEADING = "Stock and ETF rules, retired"


def ok(cond, why):
    print(f"  {'ok  ' if cond else 'FAIL'} {why}")
    if not cond:
        FAILS.append(why)


def main():
    print("\nthe trading lede and meta match the rules still on the page")
    html = SB.trading_page(NOW)
    ok(OLD not in html, "the old stock-and-crypto sentence is gone from the page and the meta")
    ok(f'<p class="lede">{LEDE}</p>' in html, "the lede names the running lanes")
    ok(f'<meta name="description" content="{META}">' in html,
       "the meta description names the running lanes")
    ok(f"<h3>{HEADING}</h3>" in html, "the retired block's table heading says the stock and ETF rules are retired")
    ok(all(MT.rule_removed(n) for n, r in MT.RULES.items() if r.get("lane") == "crypto"),
       "no crypto rule renders")
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'trading lede passed'}")
    for item in FAILS:
        print("  -", item)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
