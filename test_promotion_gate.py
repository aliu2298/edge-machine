#!/usr/bin/env python3
"""The promotion gate, enforced (2026-11-12, Olu): no lane is in Production without a passing honest record.

This test is the gate. It runs on every pull request, offline. A promotion is a code change (PAIR_OVERRIDES, a feed module's
registry), so a pull request that promotes a lane fails here until data/promotion_gate.json holds that lane's passing record."""
import glob
import json
import os
import sys
import tempfile

import fillsim as F
import promotion_gate as PG

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def rec(roi=0.12, n=40, evidence=True, waiver=None, rules=F.VERSION):
    checks = {"30+ bets": evidence, "10+ outcomes": True, "both halves up": True, "up without its best outcome": True, "t of 2+": evidence}
    return dict(rules=rules, honest=dict(n=n, roi=roi, outcomes=12, t=2.4), honest_positive=bool(n and roi > 0), checks=checks,
                evidence=all(checks.values()), waiver=waiver)


print("THE GATE: every lane the code puts in Production has a passing record, or was live before the gate")
bad = PG.verify()
for key, why in bad:
    print(f"  REFUSED {key}: {why}")
check("no lane is in Production without its record", bad, [])
live = PG.production_lanes()
check("the code's Production list is read", len(live) >= 1, True)
check("no Production feed or module goes around the gate", PG.unknown_feeds(), [])

with tempfile.TemporaryDirectory() as tmp:
    os.mkdir(os.path.join(tmp, "data"))
    known = sorted(PG.KNOWN_FEEDS)[0][:-5]
    for name in (known + ".json", known + "_published.json", known + "_late.json", known + "_other.json", "new_production_leads.json", "new_production_leads_published.json"):
        open(os.path.join(tmp, "data", name), "w").close()
    check("a known feed's memory files are not feeds; anything else unknown is still refused", PG.unknown_feeds(tmp),
          sorted([known + "_other.json", "new_production_leads.json", "new_production_leads_published.json"]))

print("the rule")
check("no record: refused", PG.verdict(None)[0], False)
check("positive honest return and the evidence test: passes", PG.verdict(rec()), (True, []))
check("a negative honest return is refused", PG.verdict(rec(roi=-0.03))[0], False)
check("a zero honest return is refused", PG.verdict(rec(roi=0.0))[0], False)
check("no surviving entry is refused", PG.verdict(rec(n=0))[0], False)
check("positive but thin evidence is refused", PG.verdict(rec(evidence=False))[0], False)
waiver = dict(by="Olu", on="2026-11-20", why="small stake trial")
check("... unless Olu's waiver is on the record", PG.verdict(rec(evidence=False, waiver=waiver))[0], True)
check("... a waiver with no reason is not a waiver", PG.verdict(rec(evidence=False, waiver=dict(by="Olu", on="2026-11-20", why="")))[0], False)
check("NOTHING waives a return that is not positive", PG.verdict(rec(roi=-0.03, evidence=False, waiver=waiver))[0], False)
check("a record graded under another rule set is refused", PG.verdict(rec(rules="page"))[0], False)

print("a promotion without a record fails; with one it passes")
CB = "commod_fav_band|commodities_fav"            # promoted 2026-11-12 with its own record and waiver
TD = "top5_goalless_dip_live"                     # was back in Production 2026-11-12 with its own record and waiver; out again 2026-11-16
AF = ("afq_dog_score|soccer_team1_intl", "afq_btts|soccer_btts_intl",   # African qualifier legs, 2026-11-16, each with its own record and waiver
      "challenger_won_here|tennis",                                      # the Challenger underdog who has won here, 2026-11-20, record and waiver
      "o15_ranked|soccer_o15_intl", "ere_o15|soccer_o15",                # the Internationals over 1.5 and the Eredivisie over 1.5, 2026-11-22, each with its record and waiver
      "gas_week_cheap_no|gas_week",                                      # AAA gas weekly cheap NO, 2026-11-22, record and waiver
      "qlines_2H_over_blind|nba_2h", "qlines_1H_under_blind|nba_1h", "qlines_2H_under|nba_2hu", "nba_qlines_v2_2H_under_cushion|nba_2hu", "nba_qlines_v2_2H_under_value|nba_2hu", "nba_qlines_v2_2H_over_value|nba_2h", "qlines_fade_qlines_4Q_over|nba_4qu", "qlines_fade_nba_qlines_v2_1Q_over_value|nba_1qu", "spotter_fade_reb|nba_reb", "corners_fav_fade|soccer_corners", "btts_sa_arg|soccer_btts")                                     # the NBA 2H over control, 2026-11-30, record and waiver
blob = dict(lanes={CB: rec(), TD: rec(), **{k: rec() for k in AF}})
new = dict(live, **{"new_rule|soccer_o25": "a new lane"})
got = PG.verify(blob, new, feeds=[])
check("a newly promoted lane with no record is refused", [k for k, _w in got], ["new_rule|soccer_o25"])
check("... with a failing record too", [k for k, _w in PG.verify(dict(lanes={CB: rec(), TD: rec(), **{k: rec() for k in AF}, "new_rule|soccer_o25": rec(roi=-0.2)}), new, feeds=[])],
      ["new_rule|soccer_o25"])
check("... and passes with a passing one", PG.verify(dict(lanes={CB: rec(), TD: rec(), **{k: rec() for k in AF}, "new_rule|soccer_o25": rec()}), new, feeds=[]), [])
check("a grandfathered lane is not refused for its figure", PG.verify(dict(lanes={}), {k: live[k] for k in live if k in PG.GRANDFATHERED}, feeds=[]), [])
check("an unknown Production feed is refused", [k for k, _w in PG.verify(blob, {}, feeds=["production_new_leads.json"])], ["production_new_leads.json"])
check("a lane that has left Production needs nothing", PG.verify(blob, {}, feeds=[]), [])

print("the record")
blob = PG.load()
check("the record names its rule set", blob.get("rules"), F.VERSION)
missing = sorted(k for k in live if k not in blob["lanes"])
check("every lane now in Production has its honest figure on record", missing, [])
check("each record carries the honest figure, the page figure, the checks and the touch note",
      all({"honest", "page", "checks", "note_touch", "honest_positive", "waiver"} <= set(r) for r in blob["lanes"].values()), True)
check("the gate reads the strict figure, never the touch note", "note_touch" in PG.verdict.__code__.co_names + PG.verdict.__code__.co_consts, False)

print("corrected records (2026-12-23)")
fixed = {k: r for k, r in blob["lanes"].items() if r.get("corrected")}
check("the three internationals graded without archived bets are corrected",
      {"o15_ranked|soccer_o15_intl", "team1_form_l5|soccer_team1_intl", "u35_low_scoring|soccer_u35_intl"} <= set(fixed), True)
check("each keeps its reason and its earlier figures", all(r["corrected"].get("why") and {"honest", "page", "checks", "checked_at"} <= set(r["corrected"]["earlier"])
                                                           for r in fixed.values()), True)
with tempfile.TemporaryDirectory() as tmp:
    path, key = os.path.join(tmp, "gate.json"), "o15_ranked|soccer_o15_intl"
    with open(path, "w") as f:
        json.dump(dict(rules=F.VERSION, lanes={key: blob["lanes"][key]}), f)
    keep = PG.production_lanes, PG.grade
    PG.production_lanes, PG.grade = (lambda today=None: {}), (lambda k, tape, label=None, now=None: dict(rec(), page=dict(n=40, roi=0.12)))
    try:
        again = PG.check(tape=lambda tk: [], path=path, log=lambda *_: None)["lanes"][key]
    finally:
        PG.production_lanes, PG.grade = keep
check("a later re-grade keeps the correction note and the waiver", (again["corrected"], again["waiver"]) == (blob["lanes"][key]["corrected"], blob["lanes"][key]["waiver"]), True)

print("grading")
check("a tracker rule, a rule-ledger lane, a daily lane and an own-engine lane can all be graded",
      [PG.grader(k) is not None for k in ("team2_ranked|soccer_team2", "sr_a7|soccer_u35", "econ_nc_yes|econ_daily", "nba_wm_nofade")], [True] * 4)
check("a name nothing knows cannot", PG.grader("nothing_here"), None)
g = PG.grade("sr_c3|soccer_o25", lambda tk: [])
check("with no prints at all a logged quote still counts, unconfirmed", (g["honest"]["n"] > 0, g["honest"]["confirmed"]), (True, 0))
check("its figure after the exchange's fee is the gate's figure", g["honest_positive"], g["honest"]["roi"] > 0)

print("a feed names only the pairs the gate has cleared (2026-12-23)")
import datetime as dt
import africa_goals_production as AFP
import club82_production as C82
check("cleared: a passing record", PG.cleared("x|y", dict(lanes={"x|y": rec()})), True)
check("cleared: a failing record is not", PG.cleared("x|y", dict(lanes={"x|y": rec(roi=-0.2)})), False)
check("cleared: no record is not", PG.cleared("x|y", dict(lanes={})), False)
check("cleared: a grandfathered lane is", PG.cleared(sorted(PG.GRANDFATHERED)[0], dict(lanes={})), True)
check("only_cleared drops the pair with no record", sorted(PG.only_cleared({"a|b": 1, "c|d": 2}, dict(lanes={"a|b": rec()}))), ["a|b"])
real = PG.load()
check("Club 82 has no gate record, so its feed names no pair", (C82.PAIR in real["lanes"], C82._feed_pairs()), (False, {}))
check("Africa: the third leg has no record and is not named", "afq_u35_80|soccer_u35_intl" in AFP._feed_pairs(), False)
check("Africa: the two legs with a waiver record are still named", sorted(AFP._feed_pairs()), sorted(AF[:2]))
blob = C82.feed({"last_run": "2026-12-23T12:00:00+00:00", "rules": {C82.LANE: {"picks": []}}}, now=dt.datetime(2026, 12, 23, 12, 5, tzinfo=dt.timezone.utc))
check("the Club 82 feed publishes no Production pair", blob.get("pairs"), {})
for mod in (C82, AFP):
    check(f"{mod.__name__}: every pair its feed names is cleared by the record", [k for k in mod._feed_pairs() if not PG.cleared(k, real)], [])

print("pages do not read the gate record")
root = os.path.dirname(os.path.abspath(__file__))
readers = sorted(os.path.basename(p) for p in glob.glob(os.path.join(root, "*.py"))
                 if os.path.basename(p) != "promotion_gate.py" and not os.path.basename(p).startswith("test_")
                 and any(x in open(p).read() for x in ("import promotion_gate", "promotion_gate.json", "from promotion_gate")))
FEEDS_THAT_ASK = ["africa_goals_production.py", "club82_production.py"]    # feeds ask the gate before naming a pair; pages never do
check("no page builder or other module imports it (the two feeds that ask the gate excepted)", [r for r in readers if r not in FEEDS_THAT_ASK], [])

# each African qualifier leg is graded on its OWN picks (2026-12-23: afq_u35_80 was graded on the BTTS picks)
import africa_goals_production as _AFP
_seen = []
_orig = (_AFP.dog_picks, _AFP.btts_picks, _AFP.u35_picks)
_AFP.dog_picks, _AFP.btts_picks, _AFP.u35_picks = (lambda s: _seen.append("dog") or []), (lambda s: _seen.append("btts") or []), (lambda s: _seen.append("u35") or [])
try:
    for _key in ("afq_dog_score|soccer_team1_intl", "afq_btts|soccer_btts_intl", "afq_u35_80|soccer_u35_intl"):
        _seen.clear()
        PG.grader(_key)[0]({})
        _want = {"afq_dog_score": "dog", "afq_btts": "btts", "afq_u35_80": "u35"}[_key.split("|")[0]]
        check(f"{_key} is graded on the {_want} picks", _want in _seen, True)
finally:
    _AFP.dog_picks, _AFP.btts_picks, _AFP.u35_picks = _orig

print()
if FAILS:
    print(f"{len(FAILS)} FAILED: " + "; ".join(FAILS))
    sys.exit(1)
print("the promotion gate holds")
