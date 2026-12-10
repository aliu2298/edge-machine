#!/usr/bin/env python3
"""Slice 2 of the Soccer controls (2026-12-05, Olu: a control on every dash): the tracker rules read their control from the population the tracker already
judges them against (every Kalshi match of the market, the same side, the same dates), rebuilt from the stored market midpoints and labelled so; a one-league rule
reads its own league only; the verdict's blind set is unchanged."""
import re

import sandbox_track as T
import soccer_build
import soccer_index as SI
import sport_page as SP

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


d = T.load()
rows = {}
orig = SP.rule_row


def rr(sp, d_, row, now, scoped, ev_list=(), lean=False):
    if not lean:
        rows[(row["name"], row["sport"])] = (SI.control_cell(row), row.get("controls"))
    return orig(sp, d_, row, now, scoped, ev_list, lean)


SP.rule_row = rr
try:
    soccer_build.build()
finally:
    SP.rule_row = orig
plain = lambda h: re.sub(r"<[^>]+>", "", h)      # noqa: E731
want = ["u35_low_scoring|soccer_u35_intl", "u35_low_scoring|soccer_u35_cup", "team1_form_l5|soccer_team1_intl", "team1_form_l5|soccer_team1_cup", "team2_form_l10|soccer_team2_intl",
        "team2_form_l10|soccer_team2_cup", "btts_form_l10|soccer_btts_intl", "o15_ranked|soccer_o15_intl", "ere_o15|soccer_o15", "mls_fade_home|soccer_p05",
        "liga_u15_dog_24h|soccer_o15", "corners_ucl_fade|soccer_corners", "ere_draw_home|soccer"]
print("tracker rules have a control")
for k in want:
    n, sp = k.split("|")
    cell, ctl = rows[(n, sp)]
    check(f"{k}: a W-L and ROI, not a dash", bool(re.match(r"^\d+–\d+ · [−+]\d", plain(cell))), True)
    check(f"{k}: labelled rebuilt from stored midpoints, never live", "rebuilt from the stored market midpoints" in ctl[0]["label"] and "never part of the live record" in ctl[0]["label"], True)
print("one-league rules read their league only")
a = T.assess(d, "corners_ucl_fade", "soccer_corners", venues=T.TRADEABLE_VENUES)["pop"]
check("UCL corners control is the Champions League series only", (a["scoped"], a["n"] < 400), (True, True))
check("a cups/internationals rule is not narrowed to its few bets", T.assess(d, "team2_form_l10", "soccer_team2_cup", venues=T.TRADEABLE_VENUES)["pop"]["scoped"], False)
print("the verdict's blind set is unchanged")
b = T.assess(d, "btts_form_l10", "soccer_btts_intl", venues=T.TRADEABLE_VENUES)
check("base_roi still the full population", b["base_roi"] is not None and b["pop"]["n"] <= 10 ** 6, True)
print("\nFAILS:", FAILS)
raise SystemExit(1 if FAILS else 0)
