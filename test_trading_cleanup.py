#!/usr/bin/env python3
"""The Trading page clean-up (2026-11-28): running rules first, the Invest gap log below them, tiles that split running from scheduled,
no dollar amounts, a sub-nav without the retired breakouts, one plain dated name per rule with the code in its details, and rows ranked
best first with a "Too early" divider. Display only: no rule or record changes."""
import datetime as dt
import re
import sys

import earnings_news as E
import earnings_news_build as EB
import momentum_rot_build as MB
import sandbox_audit
import sandbox_build as SB

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


before = SB.trading_page(dt.datetime(2026, 11, 29, 4, tzinfo=UTC))
after = SB.trading_page(dt.datetime(2026, 12, 4, 22, tzinfo=UTC))

print("order and sub-nav")
ids = [m for m in re.findall(r'<section id="([^"]+)"', before)]
check("earnings and news, then momentum, then the Invest gap log, then the retired block", ids[:4], ["earnings-news", "momentum-rot", "invest", "retired"])
nav = re.findall(r'href="#([a-z-]+)"', before[:before.find("<h1>")])
check("the sub-nav names the running sections, the gap log and Retired; no retired breakout links",
      ("gold-orb" in nav, "nasdaq-orb" in nav, all(x in nav for x in ("earnings-news", "momentum-rot", "invest", "retired"))), (False, False, True))

print("\nintro and tiles")
lede = re.search(r'<p class="lede">(.*?)</p>', before).group(1)
check("the intro no longer promises a rebound rule and names momentum and the gap log",
      ("rebound" in lede, "momentum rotation" in lede, "gap log" in lede), (False, True, True))
tiles = lambda h: dict((t[1], t[0]) for t in re.findall(r'<div class="tile"><b>([^<]*)</b><span>([^<]*)</span>', h))     # noqa: E731
tb, ta = tiles(before), tiles(after)
check("before the Dec 4 close: the three momentum rules (two Dec 4 rules and the Kalshi 5 twin) are scheduled, not running",
      (tb.get("scheduled · from the 2026-12-04 close"), int(tb["rules running"])), ("3", EB.section_and_counts()[1]))
check("from the Dec 4 close they count as running and nothing is scheduled", (ta.get("scheduled"), int(ta["rules running"])),
      ("0", EB.section_and_counts()[1] + 3))
check("the start is the first Friday's close, ET", (MB.started(dt.datetime(2026, 12, 4, 20, 59, tzinfo=UTC)), MB.started(dt.datetime(2026, 12, 4, 21, 0, tzinfo=UTC))), (False, True))

print("\nno amounts")
check("no dollar sign anywhere on the Trading page (the retired gold rows show bp, the stock rules a percent per trade)", ("$" in before, "$" in after), (False, False))
check("no guarded phrase and no name in the copy", (sandbox_audit.COPY_RE.search(before), bool(re.search(r"\bOlu\b", re.sub(r"<!--.*?-->", "", before)))), (None, False))

print("\nnames, spans and ranking")
names = list(EB.NAMES.values()) + list(MB.NAMES.values())
check("one plain name per rule, unique, dated", (len(set(names)) == len(names), all(re.search(r"· (Nov|Dec) \d+ rules$", n) for n in names if not n.startswith("Comparison"))), (True, True))
check("the momentum names", (MB.NAMES["momentum_rot_30"], MB.NAMES["momentum_rot_90"]), ("Momentum 30-day · Dec 4 rules", "Momentum 90-day · Dec 4 rules"))
check("the names render; the old codes are not the row names", all(n in before for n in (EB.NAMES["post_drift"], MB.NAMES["momentum_rot_30"])) and
      "F2b · Post-earnings drift</b>" not in before, True)
_F2B = E.RETIRED_FAMILIES.pop("post_drift")                    # the running-family render, as it was until F2b retired 2026-12-10
h = EB.section_and_counts()[0]
E.RETIRED_FAMILIES["post_drift"] = _F2B
check("the family code stays in the details", ("F2b · Post-earnings drift · post_drift" in h, "rule id momentum_rot_30" in before.lower()), (True, True))     # "Rule id" once the record has results (Dec 4 close)
check("each record carries its date span", ("Span" in h, EB.span([]), EB.span([dict(logged_at="2026-11-13T20:00:00Z"), dict(logged_at="2026-11-25T20:00:00Z")])),
      (True, "no calls yet", "Nov 13 to Nov 25"))
summ = {"a": dict(avg_net=0.05, settled=12), "b": dict(avg_net=0.09, settled=11), "c": dict(avg_net=0.30, settled=3), "d": dict(avg_net=None, settled=0),
        "e": dict(avg_net=0.05, settled=20)}
check("ranked best first, ties to the larger settled count; under 10 below the divider", EB.ranked(list(summ), summ), (["b", "e", "a"], ["c", "d"]))
res = {v: dict(stats=dict(lane=dict(ret=r)), closed=c) for v, r, c in (("momentum_rot_30", 0.02, 3), ("momentum_rot_90", 0.10, 4))}
check("momentum ranks the same way (both under 10 closed trades)", MB.ranked(res), ([], ["momentum_rot_90", "momentum_rot_30"]))
check("the divider shows when a rule is under 10 settled", "Too early (under 10 settled)" in h, True)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
