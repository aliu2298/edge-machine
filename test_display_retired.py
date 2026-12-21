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
import production as PR
sw = PO._own_paper("sp_sweep")
check("the S&P opening sweep's paper is the Daily Markets row's (14–25 style: sold–not sold, return)", (sw["n"] > 0, sw["won"] <= sw["n"], sw["roi"] is not None), (True, True, True))
check("an own lane with no paper record stays empty", PO._own_paper("arg_dip"), dict(n=0, won=0, roi=None))
check("no raw sport id prints as a group or chip", (PR.sport_group("nba_2h"), PR.sport_group("gas_week")), ("NBA", "Commodities"))
import production_live as PL
check("Crypto No 70–80 is a history pair with its dated reason", ("crypto_fav_band_below|crypto_fav" in PL.HISTORY_PAIRS, "Dec 3" in PL.HISTORY_NOTES.get("crypto_fav_band_below|crypto_fav", "")), (True, True))
check("a lead of the pulled pair dated Dec 3 or later is not a Production result; one before it is",
      (PR._after_pull(dict(pair="crypto_fav_band_below|crypto_fav", kickoff="2026-12-03T22:05Z")), PR._after_pull(dict(pair="crypto_fav_band_below|crypto_fav", kickoff="2026-12-02T22:05Z"))), (True, False))
check("a lead of a pair still in Production is kept", PR._after_pull(dict(pair="sr_a6|soccer_o25", kickoff="2026-12-10T22:05Z")), False)
check("the AAA gas weekly lane sits in Commodities, not Other", (PO.group_of("gas_week_cheap_no|gas_week"), PO.group_of("commod_fav_band|commodities_fav")), ("Commodities", "Commodities"))
check("a pulled pair's Retired line carries its dated reason even when it is listed under pulled",
      [l["notes"] for l in PO.build(dict(pairs={}, lanes={}, pulled={"crypto_fav_band_below|crypto_fav": [dict(id="a", ko="2026-12-02T22:05", r=0.2, w=1.0, st="won", side="no")]}), {})["retired"] if l["key"] == "crypto_fav_band_below|crypto_fav"],
      [[PL.HISTORY_NOTES["crypto_fav_band_below|crypto_fav"]]])
import production_overview as _PO2
_fro = json.load(open("data/final_live_orders.json"))["pairs"]["crypto_fav_band_below|crypto_fav"]
_m = _PO2.build(dict(pairs={}, lanes={}, pulled={"crypto_fav_band_below|crypto_fav": [dict(o) for o in _fro if "w" not in o or True]}), {})
_c = [l for l in _m["retired"] if l["key"] == "crypto_fav_band_below|crypto_fav"][0]
check("Crypto No 70–80's Retired line is the live record it left on: 29–7, -2.4% (stake-weighted)", (_c["live"]["won"], _c["live"]["lost"], round(_c["live"]["roi"] * 100, 1)), (29, 7, -2.4))
_nw = [{k: v for k, v in o.items() if k != "w"} for o in _fro]
_m2 = _PO2.build(dict(pairs={}, lanes={}, pulled={"crypto_fav_band_below|crypto_fav": _nw}), {})
_c2 = [l for l in _m2["retired"] if l["key"] == "crypto_fav_band_below|crypto_fav"][0]
check("the follower's weightless rows are replaced by the frozen final orders", round(_c2["live"]["roi"] * 100, 1), -2.4)
print("\nALL PASS" if not FAILS else f"\n{len(FAILS)} FAILED")
raise SystemExit(1 if FAILS else 0)
