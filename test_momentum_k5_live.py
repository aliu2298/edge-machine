#!/usr/bin/env python3
"""Offline checks for the Kalshi 5 momentum lane's LIVE record: the export from the lane's state file (live_record_publish) and its row
on the Production page with the paper twin, SPY and the random shadow inside it (production_live.momentum_table). No network, no keys."""
import json
import os
import sys
import tempfile

import live_record_publish as P
import momentum_k5 as K
import production_live as PL

FAILS = []


def ok(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


STATE = {
    "holdings": {"KXWMTPERP": {"ticker": "KXWMTPERP", "symbol": "WMT", "qty": 3.76, "cost": 9.99, "fees": 0.012, "funding": -0.001,
                               "entry_at": "2026-12-07T14:32:10+00:00"}},
    "closed": [
        {"ticker": "KXPGPERP", "qty": 2.9, "cost": 10.0, "buy_fee": 0.012, "sell_fee": 0.013, "funding": -0.002, "proceeds": 10.6,
         "entry_at": "2026-12-07T14:32:12+00:00", "exit_at": "2026-12-14T14:32:00+00:00", "why": "exit"},
        {"ticker": "KXGILDPERP", "qty": 2.0, "cost": 7.1, "buy_fee": 0.009, "sell_fee": 0.008, "funding": 0.0, "proceeds": 6.5,
         "entry_at": "2026-12-07T14:32:14+00:00", "exit_at": "2026-12-14T14:32:05+00:00", "why": "exit"},
        {"ticker": "KXCOSTPERP", "qty": 0.45, "cost": 9.88, "buy_fee": 0.012, "sell_fee": 0.012, "funding": 0.0, "proceeds": 9.95,
         "entry_at": "2026-12-07T14:32:15+00:00", "exit_at": "2026-12-14T14:32:07+00:00", "why": "exit"},
        {"ticker": "KXMARPERP", "qty": 1.18, "cost": 9.96, "buy_fee": 0.012, "sell_fee": 0.0, "funding": 0.0, "proceeds": None,
         "entry_at": "2026-12-07T14:32:16+00:00", "why": "closed outside the lane"}],
    "orders": {"momentum_k5|buy|KXWMTPERP|2026-12-04": {"order_id": "0193a1b2-aaaa-bbbb-cccc-0123456789ab", "status": "done"}},
}

print("the export")
rows, stakes = P.momentum_rows(STATE)
by = {r["id"]: r for r in rows}
ok("momentum_k5" in P.LANES, "the lane is one of the exported own-state lanes")
ok(len(rows) == 5 and len(stakes) == 5, "one row per closed trade and per holding")
pg = by["KXPGPERP"]
ok(pg["st"] == "won" and abs(pg["r"] - round((10.6 - 0.013 - 0.002 - 10.012) / 10.012, 4)) < 1e-9, "a sale above cost: won, return after both fees and the funding paid")
ok(abs(pg["g"] - 0.06) < 1e-9, "its return before any fee is kept beside it")
ok(by["KXGILDPERP"]["st"] == "lost" and by["KXGILDPERP"]["r"] < -0.02, "a sale below cost: lost")
ok(by["KXCOSTPERP"]["st"] == "flat", "a sale within 2% of cost: flat")
ok(by["KXWMTPERP"]["st"] == "open" and by["KXWMTPERP"]["r"] is None, "a holding: open, no return yet")
ok(by["KXMARPERP"]["st"] == "unconfirmed" and by["KXMARPERP"]["r"] is None, "a trade closed outside the lane has no sale price: in no bucket")
ok(all(r["src"] == "fills" and r["at"] == "2026-12-07" and r["ko"] == "2026-12-07T14:32" for r in rows), "each row carries its source and the day it was bought")
ok(P.momentum_rows({}) == ([], []) and P.momentum_rows(None) == ([], []), "no state file: no rows")
d = tempfile.mkdtemp()
json.dump(STATE, open(os.path.join(d, "momentum_k5_state.json"), "w"))
lanes = P.lane_rows(d, fetch=lambda *a, **k: {}, cache_path=os.path.join(d, "cache.json"))
ok([r["id"] for r in lanes["momentum_k5"]] == sorted(by), "lane_rows reads the state file from the follower's folder")
ok(all(r["w"] and 0 < r["w"] < 3 for r in lanes["momentum_k5"]), "each row gets a stake weight")
try:
    P.check_lanes({"lanes": lanes})
    ok(True, "the rows pass the publisher's whitelist")
except P.Refused as exc:
    ok(False, f"the rows pass the publisher's whitelist ({exc})")
text = json.dumps(lanes["momentum_k5"])
ok("$" not in text and "0193a1b2" not in text and "qty" not in text and "cost" not in text, "no dollar figure, order id, quantity or cost leaves the server")
ok(set().union(*(set(r) for r in lanes["momentum_k5"])) <= P.LANE_FIELDS, "only whitelisted fields")
ok(lanes["o35_cheap_no"] == [] and lanes["arg_dip"] == [], "the other lanes are untouched")

print("the Production row")
blob = {"lanes": lanes}
twin = {"result": {"stats": {"lane": {"ret": 0.031}, "spy": {"ret": 0.012}, "random": {"ret": -0.004}}}}
html = PL.momentum_table(blob, twin=twin)
ok(K.NAME in html and PL.LANE_NAMES["momentum_k5"] == K.NAME, "the row is named as the rule is everywhere else")
ok("1–1–1" in html, "live record: one won, one flat, one lost (the open and the unconfirmed are in no bucket)")
ok(all(x in html for x in ("Paper twin", "SPY held", "Random shadow", "+3.1%", "+1.2%", "-0.4%")), "the twin, SPY and the random shadow sit inside the same row")
ok("Live since 2026-12-07" in html and "1 holding open" in html and "1 trade closed outside the lane" in html, "since when, what is open, and the trade closed outside it")
ok("$" not in html, "percentages only")
ok(PL.momentum_table({"lanes": {"momentum_k5": []}}) == "" and PL.momentum_table(None) == "", "no live trade yet: no row")
ok("—" in PL.momentum_table(blob, twin={}), "a twin that cannot be read leaves dashes, the live record still shows")
ok(K.NAME not in PL.lanes_table(blob), "it is not repeated in the fold of the other own-state lanes")
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "production.py")).read()
ok("PL.momentum_table(live_blob)" in src, "the Production page places the row")
import sandbox_audit as A                                                               # noqa: E402
ok(not A.COPY_RE.search(html) and not A.COPY_RE.search(open(PL.__file__).read()), "no guarded phrase in the row or its builder")

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
