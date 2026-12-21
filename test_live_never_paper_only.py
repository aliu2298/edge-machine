#!/usr/bin/env python3
"""A Soccer rule the follower has live orders for never reads as paper only (2026-12-03).

Every pair in data/live_record.json with live orders is either a Production row (which reads its live record) or a Sandbox row showing its closed live record
beside the paper one ("live <day>, ended": the W–L and the return)."""
import sys

import production_live as PL
import production_overview as PO
import soccer_build
import soccer_index as SI

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


blob = PL.load() or {}
live_pairs = {k for k, v in (blob.get("pairs") or {}).items() if (v or {}).get("orders") and not PL.OWN_PAIRS.get(k)}
seen = {}
orig = SI.display


def spy(row, name, spans):
    r = orig(row, name, spans)
    key = row.get("pair") or f'{row["name"]}|{row["sport"]}'
    if key in live_pairs:
        seen[key] = (bool(row.get("prod")), r.get("live_closed"), r.get("stage_text"), bool(row.get("gone") or row.get("v") == "retired"))
    return r


SI.display = spy
soccer_build.SI.display = spy
soccer_build.build()
SI.display = orig

check("the live record has Soccer pairs to check", any(k.split("|")[1].startswith("soccer") for k in seen), True)
for key, (prod, closed, stage, gone) in sorted(seen.items()):
    if gone:
        continue
    check(f"{key}: Production, or a closed live record beside the paper one", prod or bool(closed and "ended" in closed and "–" in closed), True)
    check(f"{key}: not labelled paper only", prod or "live" in (stage or "") or "Approved for Production" in (stage or ""), True)

rec = PO.lane_closed("afq_dog_score|soccer_team1_intl", blob)
check("a pulled pair's closed record counts every settled live order", bool(rec) and rec[0]["won"] + rec[0]["lost"] == rec[0]["n"], True)
check("a pair with no live orders has none", PO.lane_closed("no_such_pair|soccer", blob), None)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
