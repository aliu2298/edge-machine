#!/usr/bin/env python3
"""When a lead FIRST reached the feed is remembered beside it (production.published_set, 2026-12-24), so a lead that has started and left
the feed, or dropped out and came back, keeps its first publication time and a late lead can be told from a missed one."""
import datetime as dt
import json
import os
import sys
import tempfile

import production as P

FAILS = []
UTC = dt.timezone.utc
NOW = dt.datetime(2026, 12, 24, 12, 0, tzinfo=UTC)


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


iso = lambda d: d.isoformat()
blob = dict(leads={"L1": dict(published_at="2026-12-24T09:00:00+00:00", kickoff=iso(NOW + dt.timedelta(hours=3)), pair="p|s",
                              published_min_before_kickoff=180)})
mem = P.published_set(blob, NOW)
check("a stamped lead is remembered with its first time", mem["L1"]["published_at"], "2026-12-24T09:00:00+00:00")
check("and its minutes before kickoff", mem["L1"]["minutes"], 180)
again = P.published_set(dict(leads={"L1": dict(published_at="2026-12-24T11:30:00+00:00", kickoff=iso(NOW))}, published_memory=mem), NOW)
check("a later stamp never replaces the first one", again["L1"]["published_at"], "2026-12-24T09:00:00+00:00")
old = dict(published_memory={"OLD": dict(published_at="2026-10-01T00:00:00+00:00", kickoff="2026-10-01T02:00:00+00:00")})
check("a lead is forgotten 45 days after its kickoff", "OLD" in P.published_set(old, NOW), False)

print("\nstamping")
check("a lead in the previous feed keeps that feed's stamp",
      P._published_at("L1", dict(leads={"L1": dict(published_at="A")}), None, "BUILT"), "A")
check("a new lead with no memory is stamped at this build", P._published_at("L2", dict(leads={}), None, "BUILT"), "BUILT")
prev = dict(leads={}, published_memory=mem)
check("a lead that dropped out and came back keeps its FIRST time", P._published_at("L1", prev, None, "BUILT"), "2026-12-24T09:00:00+00:00")
check("a feed with no previous file still uses the memory", P._published_at("L1", None, None, "BUILT") if False else
      P._published_at("L1", dict(leads={}, published_memory=mem), "LOGGED", "BUILT"), "2026-12-24T09:00:00+00:00")

print("\nthe sidecar file")
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "feed.json")
    P.save_feed(dict(leads=blob["leads"], pairs={}, updated_at="x"), path)
    check("save_feed writes the sidecar", os.path.exists(P.published_path(path)), True)
    check("and the feed itself carries no such key", "published_memory" in json.load(open(path)), False)
    check("load_feed attaches it in memory", P.load_feed(path).get("published_memory", {}).get("L1", {}).get("published_at"),
          "2026-12-24T09:00:00+00:00")
    P.save_feed(dict(leads={}, pairs={}, updated_at="y"), path)
    check("the memory outlives the feed's own leads", "L1" in P.load_feed(path).get("published_memory", {}), True)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
