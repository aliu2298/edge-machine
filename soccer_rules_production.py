"""Publish four soccer label/league rules as Production pairs, from their own ledgers (2026-10-21).

Moved to Production by hand by Olu on 2026-10-21, on small samples, with live trial bets:
  A7   Champions League, either team O+D-      over 3.5 YES <=55c    4/7,   +$0.74 per $1
  A6   Premier League, O-D- team v O+ opponent  under 2.5 NO <=55c    2/2,   +$0.95
  D3   O-D- v O+D-, 14 BTTS leagues             BTTS YES 40-70c       11/15, +$2.01
  ARG  Argentina over 1.5, every league match   over 1.5 YES at ask   3/3,   +$0.97
       -- OUT of Production 2026-10-27 (live 8-6, -18.5%), back to the Sandbox with its record.
(Brasileirao, sa_o15's other row, stays in the Sandbox.)

These rules run on their own ledgers (data/soccer_rules_ledger.json, data/sa_o15_ledger.json), so
this is the Econ Daily / Trump mentions shape: a read-only adapter that turns their frozen entries
into Sandbox-style quotes ON THE EXISTING SOCCER CLAIMS -- over 3.5 is the Yes of the
KX<league>TOTAL over-3.5 contract (soccer_u35, total_gte 4), under 2.5 the No of the over-2.5
contract (soccer_o25, total_lte 2), BTTS the Yes of KX<league>BTTS (soccer_btts), over 1.5 the
Yes of the over-1.5 contract (soccer_o15, total_gte 2) -- so the follower buys them exactly as it
buys every other soccer lead. It writes data/soccer_rules_production_leads.json and never writes
either ledger. It runs inside soccer-rules.yml right after the rules' own read (90 to 20 minutes
before kickoff), so a lead is published while there is time to act on it.
"""
import datetime as dt
import os

import daily_track as D
import sa_o15 as SA
import soccer_rules as SR

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "soccer_rules_production_leads.json")
PROMOTED = "2026-10-21T23:00:00+00:00"
MOVED_ON = "2026-10-21"
HEALTHY_HOURS = 3
# rule key -> (Production source id, the soccer claim domain it publishes on, display name)
PAIRS = {
    "A6": ("sr_a6", "soccer_o25", "EPL O−D− v an O+ opponent · under 2.5"),
    # Moved by hand 2026-10-28 (Olu), on small samples, with live trial bets: MLS over 3.5 YES <=50c (2/2),
    # Serie A O+D− v O+D+ over 2.5 YES <=60c (2/2), Serie A O−D− v O+D− over 2.5 YES <=55c (3/4).
    "C3": ("sr_c3", "soccer_o25", "Serie A O+D− v O+D+ · over 2.5"),
    "C4": ("sr_c4", "soccer_o25", "Serie A O−D− v O+D− · over 2.5"),
    # Moved by hand 2026-11-06 (Olu), on small samples, at $1: Bundesliga O+D− v O+D− over 3.5 YES <=60c (2/3),
    # La Liga O−D− v O−D+ under 3.5 NO 70-85c (2/2). Both on the soccer_u35 claim: A2 the Yes of the -4
    # contract (like A7), A3 its No (total_lte 3).
    "A2": ("sr_a2", "soccer_u35", "Bundesliga O+D− v O+D− · over 3.5"),
    "A3": ("sr_a3", "soccer_u35", "La Liga O−D− v O−D+ · under 3.5"),
}
# C1 (sr_c1, MLS O+D− v O+D+ · over 3.5) was a pair from 2026-10-28 to 2026-11-02; it is back in the Sandbox
# as paper on its whole record (Olu: research it later), still logged by soccer_rules.py.
PULLED = {"C1": ("2026-10-28", "2026-11-02"), "A7": ("2026-10-21", "2026-11-25")}
# A7 (sr_a7, UCL either team O+D− · over 3.5) was a pair from 2026-10-21 to 2026-11-25 (Olu: back to the Sandbox, live 7-7, -40.0%); paper still logged by soccer_rules.py.
# D3 (sr_d3, O−D− v O+D− · both teams to score) was the third pair from 2026-10-21 to 2026-10-28; it
# is back in the Sandbox as paper on its whole record (Olu), still logged by soccer_rules.py.
LABELS = {src: name for src, _sport, name in PAIRS.values()}
# Leagues a rule logs in but does NOT publish to Production. 2026-10-22, as asked (Olu), before
# Europa League matchday 3: D3 replayed on 2026-27 UEL games (labels from each team's last 10
# competitive matches, against the UEL mean of 1.37 goals per team) went 3/10, -47% (league phase
# 2/5) -- in the UEL the O-D- side often fails to score -- and its research edge was La Liga, Serie
# A, Primeira and the UCL. soccer_rules.py still logs D3 there, so the UEL keeps being measured
# as Sandbox paper on the same ledger; it is simply never a Production lead.
NOT_PUBLISHED = {}


# C1, C3, C4, A2 and A3 entered on their own date; the rest on MOVED_ON.
PROMOTED_LATER = {"C1": ("2026-10-28", "2026-10-29T00:59:00+00:00"), "C3": ("2026-10-28", "2026-10-29T00:59:00+00:00"), "C4": ("2026-10-28", "2026-10-29T00:59:00+00:00"),
                  "A2": ("2026-11-06", "2026-11-06T15:00:00+00:00"), "A3": ("2026-11-06", "2026-11-06T15:00:00+00:00")}


def moved_on(rule):
    return PROMOTED_LATER.get(rule, (MOVED_ON, PROMOTED))[0]


def pairs():
    out = {}
    for rule, (src, sport, _n) in PAIRS.items():
        day, at = PROMOTED_LATER.get(rule, (MOVED_ON, PROMOTED))
        out[f"{src}|{sport}"] = dict(stage="production", ready_at=at, promoted_at=at, by_hand=day)
    return out


def _title(rule, line):
    """The contract's own Yes wording, which the follower matches exactly."""
    return "Both Teams To Score" if rule == "D3" else f"Over {line:g} goals scored"


def _quote(rule, r, league):
    src, sport, _n = PAIRS[rule]
    start, logged, price = D.instant(r.get("start")), D.instant(r.get("logged")), D.number(r.get("price"))
    home, _, away = str(r.get("match") or "").partition(" v ")
    if not start or not logged or price is None or not 0 < price < 1 or not (home and away):
        return None
    status = {"open": "open", "won": "won", "lost": "lost", "no_result": "settled"}.get(r.get("status"))
    if status is None:
        return None
    pick = "a" if r.get("side") == "yes" else "b"
    line = r.get("line")
    return dict(
        id=f"{src}:{r['ticker']}", source=src, sport=sport, venue="kalshi_binary", market_id=r["ticker"],
        event=r.get("event"), label=f"{home} v {away}", side_a="Yes", side_b="No",
        kalshi_title=_title(rule, line if line is not None else 0), league=league,
        espn_home=home, espn_away=away, date=start.date().isoformat(), start=start.isoformat(),
        logged=logged.isoformat(), price=price, price_a=price if pick == "a" else None,
        price_b=price if pick == "b" else None, price_draw=None, pick=pick, bet=True, stake=100.0,
        status=status, pnl=round(float(r.get("profit") or 0), 2) if status != "open" else 0.0,
        result=("price" if status == "settled" else "a" if (status == "won") == (pick == "a") else "b")
               if status != "open" else None,
        settle_px=r.get("payout"), settled=r.get("settled"), prob_a=None, edge=None, untraded=False,
        start_source="espn", url="", rule=rule)


def quotes(rules_state, sa_state):
    """The four rules' entries as Sandbox-style quotes. Read-only."""
    out = []
    for rule in PAIRS:
        for r in ((rules_state.get("rules") or {}).get(rule) or {}).get("picks") or []:
            if r.get("league") in NOT_PUBLISHED.get(rule, ()):
                continue
            q = _quote(rule, r, r.get("league"))
            if q:
                out.append(q)
    # Argentina over 1.5 (sa_o15's ARG row) left Production 2026-10-27, as asked (Olu): back to the
    # Sandbox, still collecting in data/sa_o15_ledger.json; nothing of it is published here any more.
    return out


def _healthy(state, now):
    stamp = D.instant(state.get("last_run"))
    return stamp is not None and not state.get("error") and dt.timedelta(0) <= now - stamp <= dt.timedelta(hours=HEALTHY_HOURS)


def feed(rules_state, sa_state, now=None, previous=None, heartbeat=False):
    """The feed. `heartbeat` (2026-10-30) stamps it with the clock instead of the collectors' last read, so
    the follower's 8h staleness guard stays met between match windows. Nothing stale can pass as fresh: the
    build runs at `now`, so an open lead whose kickoff has passed is dropped, and open leads are published
    only while the collector's last read is within HEALTHY_HOURS, as in every build."""
    import production as P
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = quotes(rules_state, sa_state)
    ok = {PAIRS[k][0]: _healthy(rules_state, now) for k in PAIRS}
    # A stale or failed read keeps the settled history but publishes no actionable entry.
    rows = [r for r in rows if r["status"] != "open" or ok.get(r["source"])]
    stamps = [D.instant(s.get("last_run")) for s in (rules_state, sa_state)]
    built = now if heartbeat else max([s for s in stamps if s] or [now])
    blob = P.build_feed({"quotes": rows}, {"pairs": pairs()}, now=built, previous=previous)
    blob["collector_healthy"] = ok
    blob["collector_error"] = rules_state.get("error") or sa_state.get("error")
    return blob


def page_inputs(d, st, blob, rules_state, sa_state, now=None):
    """Augment page inputs in memory; the original ledger, stage and feed objects are untouched."""
    current = feed(rules_state, sa_state, now=now)
    return (dict(d, quotes=list(d.get("quotes") or []) + quotes(rules_state, sa_state)),
            dict(st, pairs={**(st.get("pairs") or {}), **pairs()}),
            dict(blob, leads={**(blob.get("leads") or {}), **current["leads"]},
                 pairs={**(blob.get("pairs") or {}), **current["pairs"]}))


def load_states():
    return SR.load(), SA.load()


def main(argv=None):
    import sys
    import production as P
    beat = "--heartbeat" in (sys.argv[1:] if argv is None else argv)
    if beat and (P.feed_age_min(PATH) or 1e9) < P.HEARTBEAT_SKIP_MIN:
        return 0
    rules_state, sa_state = load_states()
    previous = P.load_feed(PATH)
    P.save_feed(feed(rules_state, sa_state, previous=previous, heartbeat=beat), PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
