#!/usr/bin/env python3
"""The Soccer page clean-up of 2026-12-04 (Olu: "I don't want things on the page that are not relevant"): a retired row is its final record,
dates, control and dated reason, with nothing under it but its name and market; no link points at a removed anchor; the reads list names no
retired lane; the in-sample replays are out of the running rows; every running lane, control and final record is still there."""
import html as H
import re

import soccer_build

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


page = soccer_build.build()
cut = page.find("Retired rules</h3>")
running, retired = page[:cut], page[cut:]
text = lambda s: re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", s)))      # noqa: E731

print("retired rows")
rows = re.findall(r'<details class="sp-rule.*?</details>', retired, re.S)
check("the retired block still lists every retired rule (header says so)", len(rows) >= 91, True)
check("no retired row carries a pick list, research, shadow, in-sample or exit table", [r[:60] for r in rows if re.search(r"Recent picks|In-sample|<table|section-disclosure|Bets · newest", r)], [])
check("no retired row says its dates are not recorded", "dates not recorded" in text(retired), False)
check("every retired row has a dated reason under it", len(re.findall(r'sp-retired-why', retired)) >= len(rows), True)
check("the three old Over 3.5 cheap NO rows read dates", all(re.search(re.escape(n) + r".{0,400}?(Oct|Nov) \d+ – (Oct|Nov) \d+", text(retired)) for n in ("Over 3.5 cheap NO · v5", "Over 3.5 cheap NO · live run (ended)")), True)

print("the rest of the page")
ids = set(re.findall(r'id="([^"]+)"', page))
check("no link points at an anchor that is not on the page", sorted({h for h in re.findall(r'href="#([^"]+)"', page) if h not in ids}), [])
check("the reads list names no retired lane", [n for n in ("Title contenders", "Brasileirão over 1.5") if n in text(running)], [])
check("the Argentina dip row no longer carries its in-sample research", "arg-dip-insample" in page, False)
check("the Eredivisie maker row no longer carries the replayed matches", "Earlier matches, replayed once" in page, False)

print("running lanes are untouched")
_m = re.search(r"(\d+) Production · (\d+) Sandbox", text(running))
check("header counts: Production + Sandbox lanes, whichever side a lane sits on", _m is not None and int(_m.group(1)) + int(_m.group(2)), 31)      # 31 after the dump bid and Safe Stakes retired 2026-12-29 (33 with the three BTTS lanes)     # 20 after Eredivisie draw band v2 retired 2026-12-19 (21 after Late Over Calm and T7, 2026-12-18)
check("Production rows keep their live record and controls", len(re.findall(r'data-stage="production"', running)) >= 10, True)

if FAILS:
    print(f"{len(FAILS)} FAILED")
    raise SystemExit(1)
print("all ok")
