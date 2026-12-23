"""Two Production pairs started a fresh live record at a stake raise (2026-12-20): S&P near-certain No (Nov 22) and Econ near-certain Yes (Dec 21 01:00Z).
The record before the raise stays as dated history, nothing is lost from the all-lanes totals, and the Daily Markets row says Raised stake. No amount anywhere."""
import re
import sys

import production_live as PL
import production_overview as PO

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


SPX, ECON = "finance_spx_nc_no|finance_daily", "econ_nc_yes|econ_daily"
blob = PL.load()
check("both pairs are registered as raised-stake fresh records", (SPX in PO.RAISED_FRESH, ECON in PO.RAISED_FRESH, SPX in PO.FRESH, ECON in PO.FRESH), (True,) * 4)
check("S&P near-certain No's fresh record starts at its second raise (Dec 21 01:02Z); Econ's at Dec 21 01:00Z", (PO.FRESH[SPX][:16], PO.FRESH[ECON][:16]), ("2026-12-21T01:02", "2026-12-21T01:00"))
for k in (SPX, ECON):
    live, earlier = PO.lane_live(k, blob), PO.lane_earlier(k, blob)
    all_rows = list(((blob.get("pairs") or {}).get(k) or {}).get("orders") or [])
    settled = [o for o in all_rows if o.get("st") in PL.SETTLED]
    check(f"{k}: fresh record + earlier run = every settled order the follower placed", (live["n"] + (earlier[0]["n"] if earlier else 0)), len(settled))
    check(f"{k}: no order before the raise is in the fresh record", [o for o in PO.lane_rows(k, blob) if str(o.get("ko") or "") < PO.FRESH[k]], [])
runs = PO.lane_runs(SPX, blob)
check("S&P near-certain No has two earlier runs: trial 6–0, first raised stake 12–0 (Nov 24 – Dec 18)", [(r[0], r[1]["won"], r[1]["lost"]) for r in runs], [("trial stake", 6, 0), ("raised stake", 12, 0)])
check("Econ near-certain Yes has one: the trial run, 28–0", [(r[0], r[1]["won"], r[1]["lost"]) for r in PO.lane_runs(ECON, blob)], [("trial stake", 28, 0)])
check("S&P near-certain No: the two runs add up to its settled orders before the second raise", sum(r[1]["n"] for r in runs) + PO.lane_live(SPX, blob)["n"], 18)
import raised_stakes as RS
check("two distinct labels: tier 1 and tier 2, no amount", (RS.label(ECON), RS.label(SPX)), ("Raised stake", "Raised stake · tier 2"))

import daily_markets_build as D
import datetime as dt
html = D.build(dt.datetime(2026, 12, 21, 1, 10, tzinfo=dt.timezone.utc))
for src in ("econ_nc_yes", "finance_spx_nc_no"):
    i = html.index(f'data-source="{src}"')
    seg = html[i:i + 4000]
    check(f"{src}: the Daily Markets row says Raised stake and keeps the earlier run as history", (("Raised stake" in seg[:1500]), "sp-raised-history" in seg), (True, True))
check("no dollar amount in the history lines", re.search(r"\$\d", " ".join(re.findall(r'sp-raised-history">.*?</p>', html))), None)

print("\na stake raise restarts the live record, never the paper one (2026-12-23)")
import re as _re
for _src, _since in (("econ_nc_yes", "Oct 20"), ("finance_spx_nc_no", "Nov 8")):
    _seg = html[html.index(f'data-source="{_src}"'):][:2500]
    _m = _re.search(r"Paper (\d+)–(\d+)</small>", _seg)
    check(f'{_src}: the paper record keeps its full count and true start ("since {_since}"), not just the bets since the raise',
          (bool(_m) and int(_m.group(1)) + int(_m.group(2)) >= 20, f"since {_since}" in _seg), (True, True))

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
