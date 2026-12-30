#!/usr/bin/env python3
"""Eredivisie draw band v2 (ere_draw_home) retired by hand on 2026-12-19 (Olu: 10+ settled, negative after fees): the row moves to Retired with the dated
reason, its record and its control; no new entries; the maker bid and every other lane are untouched. Paper and site only."""
import re

import sandbox_sources as S
import soccer_build

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


src = S.SOURCES["ere_draw_home"]
check("no scope fetches any more; the soccer scope is retired with the dated reason", (src["sports"], list(src["retired_sports"])), ([], ["soccer"]))
why = src["retired_sports"]["soccer"]
check("reason: dated, decided at 10 settled, record and control stated, no new entries", all(x in why for x in ("Retired 2026-12-19", "decided at 10 settled", "2–8", "13–35", "No new entries from 2026-12-19")), True)
page = soccer_build.build()
t = re.sub(r"<[^>]+>", " ", page)
check("Eredivisie draw \u00b7 maker bid still shows", "maker bid" in t, True)
m = re.search(r"(\d+) Production · (\d+) Sandbox · (\d+) retired", t)
check("header: Production + Sandbox lanes in total (31 after the dump bid and Safe Stakes retired 2026-12-29, 33 with the three BTTS league lanes, Retired 113 = 111 + the two; a move between the two does not change it), Retired one more than on 2026-12-18 (110 → 111)", (int(m.group(1)) + int(m.group(2)), m.group(3)), (31, "113"))
check("the row reads Retired, never a running Sandbox row", bool(re.search(r"Eredivisie draw band v2\s+Retired", t)) and not re.search(r"Eredivisie draw band v2\s+Sandbox", t), True)
print("\nFAILS:", FAILS)
raise SystemExit(1 if FAILS else 0)
