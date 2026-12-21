"""Publish the NBA 1st-half under-119.5 lane (nba_qlines, rule qlines_1H_under_blind) as a Production pair, from its own ledger.

Olu, 2026-12-12 (Coordinator relay): "send it for a production build at $1", after the honest-fill result (the honest-fill gate record). Pre-registration: docs/prereg_nba_1h_under_production_2026-12-12.md. The site side only: the follower must be told to
accept the pair and its switch is Olu's own click, both through the server-side session; until then the feed is a list the follower does not act on.

The lane: every game, buy the NO that the 1st half goes UNDER 119.5 points on Kalshi (or the nearest harder rung 1 to 3 points away when 119.5 is not
listed), from the ask read about 30 minutes before the tip, a spread of 5 cents or less, held to settlement. No team filter: the every-game
record, the twin of the 1st-half rows that use it as their control. It is its own pair and name, apart from the 2H over pair that was pulled
on 2026-12-06 (which stays refused by name and keeps its Retired line).

Shape: the same read-only adapter as nba_qlines_production. The lane's frozen ledger rows become Sandbox-style quotes, a feed is built with
production.build_feed and written to data/nba_qlines_1h_production_leads.json. It never writes the qlines ledger, and the Sandbox record on the
NBA page is untouched. Each lead names the exact Kalshi contract (KXNBA1HTOTAL-...), the NO, and the rung: bet {kind nba_1h_under, n: rung}.

The Production record starts fresh at GO_LIVE: rows entered before it are history on the lane (settled rows only, never an actionable lead).
"""
import datetime as dt
import os

import daily_track as D

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "nba_qlines_1h_production_leads.json")
LEDGER = os.path.join(ROOT, "data", "nba_qlines_ledger.json")
LANE = "qlines_1H_under_blind"
SPORT = "nba_1h"
PAIR = f"{LANE}|{SPORT}"
# One place to rename the lane or change what it is called: LANE (the ledger rule id), NAME (the display name) and NOTE (what the page says it is).
# Olu, 2026-12-12: the every-game 1st-half under goes to Production at the default small trial stake. It is a lane now, not a control: the name says
# what it does and when it starts. The lead id is date|market|headline · label and the follower keys orders on it, so ID_LABEL is FROZEN at the name
# the lane goes live under: renaming NAME must never change an id, or an order already placed would be issued again.
NAME = "NBA 1H under · every game · from Dec 13"
ID_LABEL = "NBA 1H under 119.5 · every game · Dec 13 rules"
REGISTERED = "2026-12-12"
GO_LIVE = "2026-12-13T12:00:00+00:00"        # the go-live minute: before the first slate of Dec 13; rows entered before it are history, not Production record
# Olu, 2026-12-21: back to the Sandbox. The follower never read this feed (no live bet), and the paper record from GO_LIVE was 37-14, -3.2% after fees.
# Once set the feed names no pair and no lead; the every-game control keeps logging on paper on the NBA page.
ENDED_ON = "2026-12-21"
HEALTHY_HOURS = 3
PAIRS = {LANE: NAME}
NOTE = "Every game with a spread of 5c or less; no team filter"
# Plain disclosure, on the NBA page and the Production page (percentages only). Pre-registered in docs/prereg_nba_1h_under_production_2026-12-12.md.
DISCLOSURE = ("Three weeks of paper data. The weekly return has faded: +18%, +15%, then +9%. Books are thin: in about half the games nothing traded "
              "between 30 minutes before the entry and the tip, so the price read can be better than what fills, and the stake stays small. "
              "Review at 10 settled live bets; decision at 30.")


def live(now=None):
    """True once GO_LIVE is set and has passed."""
    t = D.instant(GO_LIVE) if GO_LIVE else None
    return t is not None and (now or dt.datetime.now(dt.timezone.utc)) >= t


def pairs(now=None):
    """The Production listing: the pair from GO_LIVE, nothing before it, nothing once ENDED_ON is set."""
    if not GO_LIVE or ENDED_ON:
        return {}
    return {PAIR: dict(stage="production", ready_at=GO_LIVE, promoted_at=GO_LIVE, by_hand=str(GO_LIVE)[:10])}


def names(now=None):
    return [NAME] if pairs(now) else []


def _pnl(r, price):
    """Profit on a stake of 100 after fees: the ledger's own return on cost, else profit over the price paid."""
    ret = D.number(r.get("ret"))
    if ret is None:
        ret = float(r.get("profit") or 0) / price
    return round(ret * 100, 2)


def _quote(r):
    start, logged, price = D.instant(r.get("start")), D.instant(r.get("entered")), D.number(r.get("price"))
    rung = D.number(r.get("rung"))
    if (not start or not logged or price is None or not 0 < price < 1 or rung is None
            or not str(r.get("ticker") or "").startswith("KXNBA1HTOTAL-") or r.get("side") != "no"):
        return None
    status = {"open": "open", "won": "won", "lost": "lost", "no_result": "settled"}.get(r.get("status"))
    if status is None:
        return None
    return dict(
        id=r.get("id") or f"{LANE}:{r['ticker']}", source=LANE, sport=SPORT, venue="kalshi_binary",
        market_id=r["ticker"], event=r.get("game_id"), label=str(r.get("game") or r["ticker"]),
        side_a=f"1st half over {rung:g} points", side_b="No", kalshi_title=f"1st half over {rung:g} points",
        line=float(rung), date=start.date().isoformat(), start=start.isoformat(), logged=logged.isoformat(),
        price=price, price_a=None, price_b=price, price_draw=None, pick="b", bet=True, stake=100.0, status=status,
        pnl=_pnl(r, price) if status != "open" else 0.0,
        result=("price" if status == "settled" else "b" if status == "won" else "a") if status != "open" else None,
        settle_px=r.get("payout"), settled=r.get("settled"), prob_a=None, edge=None,
        untraded=False, start_source="espn", url="")


def quotes(state, now=None):
    """The lane's rows as Sandbox-style quotes, from GO_LIVE on only (the Production record starts fresh). Read-only."""
    cut = D.instant(GO_LIVE) if GO_LIVE else None
    if cut is None or ENDED_ON:
        return []
    out = []
    for r in ((state.get("rules") or {}).get(LANE) or {}).get("picks") or []:
        q = _quote(r)
        if q and D.instant(q["logged"]) >= cut:
            out.append(q)
    return out


def _healthy(state, now):
    stamp = D.instant(state.get("last_live_read") or state.get("last_run"))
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
    """A --heartbeat run leaves a feed restamped lately alone, EXCEPT when the collector has read since that stamp (2026-12-01).
    The read is one a game, 15-40 minutes before its tip, and the lead has to be out 12 minutes before it: waiting out the usual
    20 minutes after the last stamp could put the lead past that cutoff."""
    import production as P
    if (age_min if age_min is not None else 1e9) >= P.HEARTBEAT_SKIP_MIN:
        return False
    read = D.instant(state.get("last_live_read") or state.get("last_run"))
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
