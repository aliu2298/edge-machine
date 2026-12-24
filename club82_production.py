"""Club 82 · Team 2+ · v2 value · Nov 25 rules, as a Production feed (2026-12-03). Approved by the owner on a 10-settled floor: a small trial stake.

The lane (docs/club_v2_2026-11-25.md, club82.py rule club82_v2_tt15_value): a team at 82%+ for "scored 2+" this season, the rung with the biggest hit
rate minus cost (5 points or more), bought YES at the ask 30-60 minutes before kickoff, spread 5c or less, held to settlement. Only the 1.5 rung
(the team 2+ claim, soccer_team2) is published: a v2 entry on another rung is not a lead, so the feed never names a bet the follower cannot place.

Read-only adapter, a sibling of soccer_team_rules_production: it turns the lane's frozen ledger rows into Sandbox-style quotes and writes
data/club82_production_leads.json with production.build_feed. It never writes the Club 82 ledger and the Sandbox record is untouched.

Two separate switches, on purpose:
  * the FEED publishes leads and its pair from now on, so the follower's engine side can read a real file; the follower's own switch
    (risk.club82_execution) is off, so no order is placed until the follower switch is turned on;
  * the PAGE lists the pair in Production only from GO_LIVE (empty = not listed; the lane shows under "Approved, going live" until then).
The Production record starts fresh at GO_LIVE.
"""
import datetime as dt
import os

import daily_track as D
import soccer_team_rules_production as TRP

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "club82_production_leads.json")
LEDGER = os.path.join(ROOT, "data", "club82_ledger.json")
LANE = "club82_v2_tt15_value"
SPORT = "soccer_team2"
PAIR = f"{LANE}|{SPORT}"
NAME = "Club 82 · Team 2+ · v2 value · Nov 25 rules"
NOTE = "A team at 82%+ for scoring 2+, the rung with the biggest edge over the price; small trial"
RUNG = 1.5
GO_LIVE = ""                       # the minute the follower trades it (ISO, UTC); empty = the page does not list the pair yet
FEED_FROM = "2026-12-03T00:00:00+00:00"   # the feed publishes rows logged from here; earlier rows are paper history
HEALTHY_HOURS = 3
BAND = (0.03, 0.97)


def pairs(now=None):
    """The PAGE's Production listing: the pair from GO_LIVE, nothing before it."""
    if not GO_LIVE:
        return {}
    return {PAIR: dict(stage="production", ready_at=GO_LIVE, promoted_at=GO_LIVE, by_hand=str(GO_LIVE)[:10])}


def _feed_pairs():
    """The pair as the FEED names it, once the promotion gate has cleared it (2026-12-23): no passing gate record, no pair, so no lead."""
    import promotion_gate as PG
    at = GO_LIVE or FEED_FROM
    return PG.only_cleared({PAIR: dict(stage="production", ready_at=at, promoted_at=at, by_hand=str(at)[:10])})


def _quote(r):
    start, logged, price = D.instant(r.get("start")), D.instant(r.get("logged")), D.number(r.get("price"))
    home, _, away = str(r.get("match") or "").partition(" v ")
    team, opp = r.get("team"), r.get("opponent")
    if (not start or not logged or price is None or not 0 < price < 1 or not (home and away and team and opp)
            or r.get("side") != "yes" or r.get("line") != RUNG or r.get("rung") not in (None, RUNG)):
        return None
    status = {"open": "open", "won": "won", "lost": "lost", "no_result": "settled"}.get(r.get("status"))
    if status is None:
        return None
    return dict(
        id=f"{LANE}:{r['ticker']}", source=LANE, sport=SPORT, venue="kalshi_binary", market_id=r["ticker"],
        event=r.get("event"), label=f"{home} v {away}: {team} to score 2+", side_a="Yes", side_b="No",
        kalshi_title=TRP.kalshi_title(r) or f"{team} over {RUNG:g} goals", league=r.get("league"), team=team, opponent=opp,
        espn_home=home, espn_away=away, date=start.date().isoformat(), start=start.isoformat(), logged=logged.isoformat(),
        price=price, price_a=price, price_b=None, price_draw=None, pick="a", bet=True, stake=100.0, status=status,
        pnl=round(float(r.get("profit") or 0), 2) if status != "open" else 0.0,
        result=("price" if status == "settled" else "a" if status == "won" else "b") if status != "open" else None,
        settle_px=r.get("payout"), settled=r.get("settled"), prob_a=None, edge=None, untraded=False,
        start_source="espn", url="")


def quotes(state, since=None):
    """The lane's rows as Sandbox-style quotes, logged at or after `since` (default the feed start). Read-only."""
    cut = D.instant(since or FEED_FROM)
    out = []
    for r in ((state.get("rules") or {}).get(LANE) or {}).get("picks") or []:
        q = _quote(r)
        if q and (cut is None or D.instant(q["logged"]) >= cut):
            out.append(q)
    return out


def _healthy(state, now):
    stamp = D.instant(state.get("last_run"))
    return stamp is not None and not state.get("error") and dt.timedelta(0) <= now - stamp <= dt.timedelta(hours=HEALTHY_HOURS)


def feed(state, now=None, previous=None, heartbeat=False):
    """The feed; `heartbeat` stamps it with the clock (see soccer_rules_production.feed for why that is safe)."""
    import production as P
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = quotes(state)
    healthy = _healthy(state, now)
    if not healthy:                       # a stale or failed read keeps settled history but publishes no actionable entry
        rows = [r for r in rows if r["status"] != "open"]
    built = now if heartbeat else (D.instant(state.get("last_run")) or now)
    blob = P.build_feed({"quotes": rows}, {"pairs": _feed_pairs()}, now=built, previous=previous)
    blob["lane"] = LANE
    blob["name"] = NAME
    blob["version"] = state.get("version")
    blob["collector_healthy"] = {LANE: healthy}
    blob["collector_error"] = state.get("error")
    blob["bands"] = {PAIR: list(BAND)}
    return blob


def page_inputs(d, st, blob, state, now=None):
    """Augment page inputs in memory; nothing to add until the pair is listed (GO_LIVE)."""
    if not pairs(now):
        return d, st, blob
    current = feed(state, now=now)
    since = GO_LIVE
    return (dict(d, quotes=list(d.get("quotes") or []) + quotes(state, since)),
            dict(st, pairs={**(st.get("pairs") or {}), **pairs(now)}),
            dict(blob, leads={**(blob.get("leads") or {}), **current["leads"]},
                 pairs={**(blob.get("pairs") or {}), **current["pairs"]}))


def load():
    import json
    try:
        with open(LEDGER) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def main(argv=None):
    import sys
    import production as P
    beat = "--heartbeat" in (sys.argv[1:] if argv is None else argv)
    if beat and (P.feed_age_min(PATH) or 1e9) < P.HEARTBEAT_SKIP_MIN:
        return 0
    state, previous = load(), P.load_feed(PATH)
    P.save_feed(feed(state, previous=previous, heartbeat=beat), PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
