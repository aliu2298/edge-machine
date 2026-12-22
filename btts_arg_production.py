"""Publish Argentina · BTTS YES · every match (btts_sa, the Argentina YES row) as a Production pair, from its own ledger.

Olu, 2026-12-20 (the evidence test waived by Olu in the Production Moves session). Pre-registration: docs/prereg_btts_arg_production_2026-12-20.md
(the paper lane's own: docs/prereg_btts_bra_arg_2026-11-16.md). Site side only: the follower must be told to accept the pair and its switch is
Olu's own click, both through the server-side session.

The lane: every Liga Profesional match, YES on both teams to score (Kalshi KXARGPREMDIVBTTS-...-BTTS) at the ask 20 to 90 minutes before kickoff,
spread 5c or less, held to settlement. The pooled Brazil and Argentina lane and its Brazil row are retired (Dec 3); this is the Argentina row only.

Shape: a read-only adapter on data/btts_sa_ledger.json (never written here), as nba_spotter_reb_production. The Production record starts fresh at GO_LIVE.
"""
import datetime as dt
import os

import daily_track as D

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "btts_arg_production_leads.json")
LEDGER = os.path.join(ROOT, "data", "btts_sa_ledger.json")
LANE = "btts_sa_arg"
SPORT = "soccer_btts"
PAIR = f"{LANE}|{SPORT}"
# The lead id is date|market|headline · label and the follower keys orders on it, so ID_LABEL is FROZEN at the name the lane goes live under.
NAME = "Argentina · BTTS YES · every match · from Dec 22"
ID_LABEL = "Argentina · BTTS YES · every match · Dec 22 rules"
REGISTERED = "2026-12-20"
GO_LIVE = "2026-12-22T22:51:40+00:00"        # the go-live minute (the follower's switch went on then, nothing could bet before); rows entered before it are history, not Production record
ENDED_ON = ""                                # set when the lane is pulled back to the Sandbox; empty = listed
HEALTHY_HOURS = 3
PAIRS = {LANE: NAME}
NOTE = "Every Argentine Primera match: YES on both teams to score at the ask 20 to 90 minutes before kickoff, spread 5c or less"
DISCLOSURE = ("Very thin evidence: 15 paper bets on 10 match days, +13% after fees, and the gain is one stretch: the first half of the record is "
              "+57% and the second half is -36%, and without its best match day the lane is slightly below zero. The same rule pooled with Brazil "
              "went 27-24 (-0.8%) and was retired, as was Brazil alone (20-19, -8%); the every-match NO control on Argentina is 7-8 (-17%). Small "
              "stake; review at 10 settled live bets, decision at 30.")


def live(now=None):
    t = D.instant(GO_LIVE) if GO_LIVE else None
    return t is not None and (now or dt.datetime.now(dt.timezone.utc)) >= t


def pairs(now=None):
    """The Production listing: the pair from GO_LIVE, nothing before it, nothing once ENDED_ON is set."""
    if not GO_LIVE or ENDED_ON:
        return {}
    return {PAIR: dict(stage="production", ready_at=GO_LIVE, promoted_at=GO_LIVE, by_hand=str(GO_LIVE)[:10])}


def names(now=None):
    return [NAME] if pairs(now) else []


def _picks(state):
    return [p for p in ((state.get("rules") or {}).get("YES") or {}).get("picks") or [] if p.get("league_key") == "ARG"]


def _quote(r):
    start, logged, price = D.instant(r.get("start")), D.instant(r.get("logged")), D.number(r.get("price"))
    home, _, away = str(r.get("match") or "").partition(" v ")
    ticker = str(r.get("ticker") or "")
    status = {"open": "open", "won": "won", "lost": "lost", "no_result": "settled"}.get(r.get("status"))
    if (not start or not logged or price is None or not 0 < price < 1 or not (home and away) or status is None
            or not ticker.startswith("KXARGPREMDIVBTTS-") or r.get("side") != "yes"):
        return None
    return dict(
        id=f"{LANE}:{ticker}", source=LANE, sport=SPORT, venue="kalshi_binary", market_id=ticker, event=r.get("event"),
        label=f"{home} v {away}", side_a="Yes", side_b="No", kalshi_title="Both teams to score", league=r.get("league"), team=None, opponent=None,
        espn_home=home, espn_away=away, date=start.date().isoformat(), start=start.isoformat(), logged=logged.isoformat(), price=price,
        price_a=price, price_b=None, price_draw=None, pick="a", bet=True, stake=100.0, status=status,
        pnl=round(float(r.get("profit") or 0), 2) if status != "open" else 0.0,
        result=("price" if status == "settled" else "a" if status == "won" else "b") if status != "open" else None,
        settle_px=r.get("payout"), settled=r.get("settled"), prob_a=None, edge=None, untraded=False, start_source="espn", url="", rule=LANE)


def quotes(state, now=None):
    """The lane's rows as Sandbox-style quotes, from GO_LIVE on only (the Production record starts fresh). Read-only."""
    cut = D.instant(GO_LIVE) if GO_LIVE else None
    if cut is None or ENDED_ON:
        return []
    out = []
    for r in _picks(state):
        q = _quote(r)
        if q and D.instant(q["logged"]) >= cut:
            out.append(q)
    return out


def _healthy(state, now):
    stamp = D.instant(state.get("last_run"))
    return stamp is not None and not state.get("error") and dt.timedelta(0) <= now - stamp <= dt.timedelta(hours=HEALTHY_HOURS)


def feed(state, now=None, previous=None, heartbeat=False):
    """The feed; `heartbeat` stamps it with the clock (see soccer_rules_production.feed for why that is safe)."""
    import production as P
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = quotes(state, now)
    healthy = _healthy(state, now)
    if not healthy:                       # a stale or failed read keeps settled history but publishes no actionable entry
        rows = [r for r in rows if r["status"] != "open"]
    built = now if heartbeat else (D.instant(state.get("last_run")) or now)
    blob = P.build_feed({"quotes": rows}, {"pairs": pairs(now)}, now=built, previous=previous)
    blob["collector_healthy"] = healthy
    blob["collector_error"] = state.get("error")
    return blob


def page_inputs(d, st, blob, state, now=None):
    """Augment page inputs in memory; the original ledger, stage and feed objects are untouched. Nothing to add before GO_LIVE."""
    if not pairs(now):
        return d, st, blob
    state = load()                      # the lane's own ledger, not the qlines one the caller passes (the call sits beside the qlines feeds)
    current = feed(state, now=now)
    return (dict(d, quotes=list(d.get("quotes") or []) + quotes(state, now)),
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


def skip_beat(age_min, state, previous):
    """A --heartbeat run leaves a feed restamped lately alone, EXCEPT when the collector has read since that stamp."""
    import production as P
    if (age_min if age_min is not None else 1e9) >= P.HEARTBEAT_SKIP_MIN:
        return False
    read = D.instant(state.get("last_run"))
    stamped = D.instant((previous or {}).get("updated_at"))
    return not (read and stamped and read > stamped)


def main(argv=None):
    import sys
    import production as P
    beat = "--heartbeat" in (sys.argv[1:] if argv is None else argv)
    state, previous = load(), P.load_feed(PATH)
    if beat and skip_beat(P.feed_age_min(PATH), state, previous):
        return 0
    P.save_feed(feed(state, previous=previous, heartbeat=beat), PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
