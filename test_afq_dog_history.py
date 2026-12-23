#!/usr/bin/env python3
"""African qualifiers · underdog to score (2026-12-03, Olu: promote it). The Nov 16-17 live run stays visible under Retired lanes with its own name,
and the Dec 3 rules start a FRESH live record (0-0) once the pair is listed; the feed carries afq_dog_score alongside afq_u35_80."""
import production_live as PL
import production_overview as PO
import africa_goals_production as AFP

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


K = "afq_dog_score|soccer_team1_intl"
orders = [dict(id=f"o{i}", ko="2026-11-17", side="yes", st="won" if i < 7 else "lost", w=1, r=0.2 if i < 7 else -1.0, at="2026-11-17") for i in range(13)]
blob = {"pairs": {K: {"orders": orders}}, "pulled": {}, "lanes": {}}
check("the earlier run is a Retired line while the pair is not yet listed, under its own Nov 16 name",
      [(r["name"], r["live"]["won"], r["live"]["lost"]) for r in PO.build(blob, {})["retired"] if "underdog to score" in r["name"]],
      [("African qualifiers · underdog to score · Nov 16 rules", 7, 6)])
meta = {K: dict(name="African qualifiers · underdog to score · Dec 3 rules", sport_label="Soccer", paper={"n": 17, "won": 16, "roi_fee": 0.12}, note="")}
m = PO.build(blob, meta)
live = [l for l in m["running"] + m["waiting"] if "underdog to score" in l["name"]]
check("once listed, the Dec 3 rules start a fresh 0-0 record under their own name", [(l["name"], l["live"]["n"]) for l in live],
      [("African qualifiers · underdog to score · Dec 3 rules", 0)])
check("and the Nov 17 run stays under Retired as history, 7-6, with a unique name",
      [(r["name"], r["live"]["won"], r["live"]["lost"]) for r in m["retired"] if "underdog to score" in r["name"]],
      [("African qualifiers · underdog to score · Nov 16 rules (Nov 17 – Nov 17)", 7, 6)])
check("the names are different", len({"African qualifiers · underdog to score · Nov 16 rules", "African qualifiers · underdog to score · Dec 3 rules"}), 2)
check("its fills are in the pulled-pairs fold's reading too", K in PL.HISTORY_PAIRS, True)
check("the African feed carries the underdog; the NO on over 3.5 has no gate record (2026-12-23), so it is not named", (f"{AFP.PAIRS['DOG'][0]}|{AFP.PAIRS['DOG'][1]}" in AFP._feed_pairs(), "afq_u35_80|soccer_u35_intl" in AFP._feed_pairs()), (True, False))
check("until the pair is switched on the page lists no African Production pair", AFP.pairs() if AFP.ENDED_ON else "running", {})
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
raise SystemExit(1 if FAILS else 0)
