#!/usr/bin/env python3
"""Every-match controls inside the running label rules (2026-12-05, Olu: a control on every Soccer row that shows a dash under "v control"):
one per league, line and side, the same market and side on every match in the same window and read, no label test, no price band, starting
the day it is registered (no stored quote exists for matches a rule did not fire on, so nothing is rebuilt); folded inside each rule row,
never a row of its own, never counted as a rule."""
import datetime as dt
import html as H
import re

import soccer_build
import soccer_rules as SR

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("the controls")
running = [k for k in SR.RULES if k not in SR.RETIRED and SR.RULES[k]["market"] == "total"]
judged = sorted({p for x in SR.FADES.values() for p in x.get("parents", ())})
check("every running total-goals label rule has a control (B5X judges A6)", sorted(running), judged)
check("one control per league, line and side", len(SR.XCTRL), len({(SR.RULES[k]["league"], SR.RULES[k]["line"], SR.RULES[k]["side"]) for k in running if k != "A6"}))
f = dict(league="MLS", home="A", away="B", kickoff="2026-12-06T00:00:00Z")
before, after = dt.datetime(2026, 12, 4, 20, tzinfo=UTC), dt.datetime(2026, 12, 5, 20, tzinfo=UTC)
check("no control entry before its start date; MLS control from Dec 5 (its YES control went with C1, retired 2026-12-10)", (SR.fade_rules(f, None, before), sorted(SR.fade_rules(f, None, after))), ([], ["X-MLS-3.5-no"]))
fb = dict(league="Bundesliga", home="A", away="B", kickoff="2026-12-06T00:00:00Z")
ev = dict(event_ticker="EV1", markets=[dict(ticker="T35", floor_strike=3.5, yes_bid_dollars="0.30", yes_ask_dollars="0.34", title="Over 3.5")])
orig = SR.market_at
SR.market_at = lambda ev_, line, market="total": ev["markets"][0]
try:
    picks = {p["rule"]: p for p in SR.fade_picks(f, None, ev, after, ["X-MLS-3.5-no"]) + SR.fade_picks(fb, None, ev, after, ["X-Bundesliga-3.5-yes"])}
finally:
    SR.market_at = orig
check("a YES control buys at the ask, a NO control at one minus the bid, no price band", (picks["X-Bundesliga-3.5-yes"]["price"], picks["X-MLS-3.5-no"]["price"]), (0.34, 0.70))
check("controls are not rules", [k for k in SR.XCTRL if k in SR.RULES], [])

print("the page")
page = soccer_build.build()
text = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", "|", page)))
cut = page.find("Retired rules</h3>")
srs = {}
for m in re.finditer(r'<details class="sp-rule[^>]*data-source="(sr_[a-z0-9]+)"[^>]*>\s*<summary class="sp-line.*?</summary>', page[:cut], re.S):
    cell = re.findall(r'data-l="v control"[^>]*>(.*?)</span>(?=<span class="sp-cell|</summary>)', m.group(0), re.S)
    srs[m.group(1)] = re.sub(r"<[^>]+>", "", cell[0]).strip() if cell else None
check("every running label rule row reads a control, none a dash", sorted(k for k, v in srs.items() if not v or v == "—"), [])
# A control reads its start date until it settles a pick, then its record (sr_a4 went 1-0 on Dec 5), so
# a live page must not be held to the date for ever: each reads 'from Dec 5' or a W-L record.
check("a new control reads 'from Dec 5' until it has a record",
      sorted(k for k, v in srs.items() if k != "sr_a6" and v != "from Dec 5" and not re.match(r"\d+–\d+", v or "")), [])
check("the controls are never rows of their own", [k for k in SR.XCTRL if f'data-source="{k}"' in page[:cut]], [])
_m = re.search(r"(\d+) Production · (\d+) Sandbox", text)
check("header counts unchanged in total: Production + Sandbox lanes, whichever side a lane sits on", _m is not None and int(_m.group(1)) + int(_m.group(2)), 31)      # 31 after the dump bid and Safe Stakes retired 2026-12-29 (33 with the three BTTS lanes)     # 20 after Eredivisie draw band v2 retired 2026-12-19 (21 after Late Over Calm and T7, 2026-12-18)

if FAILS:
    print(f"{len(FAILS)} FAILED")
    raise SystemExit(1)
print("all ok")
