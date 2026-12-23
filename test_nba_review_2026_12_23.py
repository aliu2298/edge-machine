#!/usr/bin/env python3
"""The Dec 23 review fixes on the NBA side: the Production count and rows, a failed settlement read, the one-contract wording, the Spotter's blind
control. Offline."""
import copy
import datetime as dt
import re
import sys

import control_center as CC
import nba_page as NP
import nba_qlines as Q
import nba_qlines_2h_under_cushion_production as UC
import nba_qlines_2h_under_production as U
import nba_qlines_2h_under_value_production as UV
import nba_spotter as S
import production_live as PL
import production_overview as PO

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("1. the Production lanes on the NBA page")
mods = [__import__(m) for m in NP.OWN_ROW_PRODUCTION]
listed = {m.PAIR: m for m in mods if m.pairs()}
live = PL.load()
moved = []
_h, html, _r = NP.rules_section(moved_out=moved)
prod = {r["pair"]: r for r in NP.running_rows() if r.get("prod") and r.get("pair")}
check("running_rows returns each listed lane once, as Production, with its pair", sorted(prod), sorted(listed))
check("each under its Production name with its live record", [(r["label"], r["a"]["n"], r["a"]["won"], r["a"]["roi_fee"]) for _k, r in sorted(prod.items())],
      [(m.NAME, *(lambda x: (x["n"], x["won"], x["roi"]))(PO.lane_live(k, live))) for k, m in sorted(listed.items())])
n_prod = sum(1 for r in NP.running_rows() if r.get("prod"))
check("the header count is the same number", f"{n_prod} in Production" in html, True)
check("one row a lane: no listed lane is also a Sandbox row", [html.count(f'data-source="{m.LANE}"') for m in listed.values()], [1] * len(listed))
for m in listed.values():
    seg = html[html.find(f'data-source="{m.LANE}"'):]
    seg = seg[:seg.find('data-source="', 20)]
    check(f"{m.NAME}: tagged and staged Production, paper record kept", ('data-stage="production"' in seg[:200], "Live · Production" in seg,
          "Production · small trial stake" in seg, "Sandbox · paper" in seg, "<b>Paper record</b>" in seg, "Paper only" in seg, ">Live · W–L<" in seg),
          (True, True, True, False, True, False, False))
import sandbox_build as SB
as_built = {k: dict(name=m.NAME, group="NBA", live=PO.lane_live(k, live)) for k, m in listed.items()}
for what, lanes in (("with the Production page's lanes", as_built), ("without them", {})):
    es = SB._index_entries([], lanes).get("NBA") or []
    check(f"the Sandbox index gives the same rules and in-Production numbers, {what}", (len(es), sum(1 for e in es if e["prod"])), (len(NP.running_rows()), n_prod))
row = dict(name=U.LANE, sport="nba_qlines", meta=dict(label="x"), label="x", a=dict(n=1, won=1, roi_fee=0.1), prod=False, open=0)
ended, U.ENDED_ON = U.ENDED_ON, "2026-12-24"
check("a lane pulled back returns to its paper row", NP.production_rows([row], live)[0], row)
U.ENDED_ON = ended
check("a retired row is never shown as Production", NP.production_rows([dict(row, gone="Retired")], live)[0]["prod"], False)

print("2. one failed settlement read")
NOW = dt.datetime(2026, 12, 23, 6, 0, tzinfo=dt.timezone.utc)
pick = lambda i, start, **k: dict(id=f"{U.LANE}:KXNBA2HTOTAL-{i}", rule=U.LANE, section="2H", direction="under", night="2026-12-23", game="A @ B", game_id=i,      # noqa: E731
                                  start=start, ticker=f"KXNBA2HTOTAL-{i}", rung=115.5, side="no", bid=.4, ask=.42, price=.6, entered="2026-12-23T00:00:00+00:00",
                                  status="open", **k)
st = Q.empty()
st["rules"][U.LANE]["picks"] = [pick("BAD", "2026-12-23T00:30:00+00:00"), pick("GOOD", "2026-12-23T00:30:00+00:00"), pick("NEXT", "2026-12-23T06:30:00+00:00")]


def fetch(path):
    if "BAD" in path:
        raise OSError("HTTP Error 429")
    return {"market": dict(status="finalized", result="no")}


_games, _slate = Q.refresh_games, Q.slate
Q.refresh_games, Q.slate = lambda *a, **k: (0, []), lambda *a, **k: []
_new, errs = Q.run(st, {"games": []}, NOW, fetch=fetch)
check("the bad pick stays open, the other settles", [p["status"] for p in st["rules"][U.LANE]["picks"]], ["open", "won", "open"])
check("the ledger's error is clear, the failure kept with its first time", (st["error"], [(e["id"], e["since"]) for e in st["settle_errors"]], len(errs)),
      (None, [(f"{U.LANE}:KXNBA2HTOTAL-BAD", NOW.isoformat())], 1))
st["last_live_read"] = NOW.isoformat()
feeds = [m.feed(st, now=NOW) for m in mods if "qlines" in m.__name__]
check("every quarter lines feed stays healthy", [f["collector_healthy"] for f in feeds], [True] * len(feeds))
check("the upcoming pick is still published", "NEXT" in str(U.feed(st, now=NOW)["leads"]), True)
check("the health line is amber and says so", (Q.settle_status(st)[0], "1 pick could not be settled" in Q.settle_status(st)[1]), ("amber", True))
later = NOW + dt.timedelta(minutes=30)
Q.run(st, {"games": []}, later, fetch=fetch)
check("a repeat keeps the first time", st["settle_errors"][0]["since"], NOW.isoformat())
m = CC.model({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, NOW, qlines=st)
check("the Control Center raises it", [i["area"] for i in m["attention"] if i["kind"] == "settle"], ["nba"])
Q.run(st, {"games": []}, later, fetch=lambda p: {"market": dict(status="finalized", result="no")})
check("it clears once read", (st["settle_errors"], Q.settle_status(st)[0], st["rules"][U.LANE]["picks"][0]["status"]), ([], "green", "won"))
Q.slate = lambda *a, **k: (_ for _ in ()).throw(OSError("down"))
Q.run(st, {"games": []}, later, fetch=fetch)
check("a failed schedule read still marks the feeds unhealthy", (bool(st["error"]), U.feed(st, now=later)["collector_healthy"]), (True, False))
Q.refresh_games, Q.slate = _games, _slate

print("4. one contract, one lane")
for m in (UC, UV):
    check(f"{m.NAME}: skips a contract another lane holds, adds no stake", ("this lane skips it" in m.DISCLOSURE, bool(re.search(r"adds? stake", m.DISCLOSURE))), (True, False))

print("5. the Spotter's blind control counts a contract once")
state = S.load()
frozen = copy.deepcopy(state)
for b, bl in S.BLIND.items():
    raw, once = state["rules"][bl]["picks"], S.blind_picks(state, b)
    check(f"{b}: every contract once, none lost", (len(once), {p["id"] for p in once}), (len({p["id"] for p in raw}), {p["id"] for p in raw}))
    own = state["rules"][b]["picks"]
    check(f"{b}: the board's own picks never repeat", len({p["id"] for p in own}), len(own))
check("the ledger is not touched", state == frozen, True)

print("\nFAILED: " + ", ".join(FAILS) if FAILS else "\nall ok")
sys.exit(1 if FAILS else 0)
