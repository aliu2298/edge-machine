"""Production page, 2026-12-06: a lane Olu retired by decision shows under Retired lanes (display only), and the two African qualifiers lanes read as approved."""
import json
import re

import production_overview as PO

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


orders = [dict(id="x", ko="2026-11-28T23:00", r=0.5, w=1.0, st="lost", side="yes"), dict(id="y", ko="2026-11-29T23:30", r=0.5, w=1.0, st="lost", side="yes")]
blob = dict(pairs={}, lanes={"arg_dip": orders}, pulled={})
pairs = {"arg_goalless_dip_live|soccer_o05": dict(name="Argentina goalless dip", paper=dict(n=0, won=0))}
m = PO.build(blob, pairs)
check("the retired lane is off the running list", [l["key"] for l in m["running"] + m["waiting"] if l["key"] == "arg_dip"], [])
check("it is on the Retired list with its record", [(l["key"], l["live"]["n"]) for l in m["retired"] if l["key"] == "arg_dip"], [("arg_dip", 2)])
r = [l for l in m["retired"] if l["key"] == "arg_dip"][0]
check("its dated reason is on the line", "Soccer review of Dec 4" in " ".join(r["notes"]), True)
check("the pair is untouched (display only)", list(pairs), ["arg_goalless_dip_live|soccer_o05"])
reg = {r["key"]: r for r in json.load(open("data/approved_lanes.json"))["lanes"]}
html = PO.approved_html([reg["afq_u35_80|soccer_u35_intl"], reg["afq_dog_score|soccer_team1_intl"]])
check("both African lanes read the soccer page's words", html.count("Approved for Production · waiting for the March 2027 window"), 2)
check("no go-ahead or follower wording", [w for w in ("go-ahead", "follower update", "owner's own") if w in html], [])
print("\nALL PASS" if not FAILS else f"\n{len(FAILS)} FAILED")
raise SystemExit(1 if FAILS else 0)
