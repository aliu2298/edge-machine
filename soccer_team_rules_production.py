"""Publish soccer team-scoring rule T1 as a Production pair, from its own ledger (2026-10-24).

Moved to Production by hand by Olu on 2026-10-24, with live trial bets on Kalshi:
  T1   O+D− v O+D−, team 2+ goals, YES      Serie A, UCL, EPL, Bundesliga, Ligue 1
       Sandbox 11/18 settled, +22.3% after fees · research 38/56, +36%, z 3.17
The other seven team rules (T2-T8) stay Sandbox paper.

A sibling of soccer_rules_production (A7, A6, D3, Argentina), not an extension of it: T1 runs in
soccer-team-rules.yml on its own VPS-stamped window and its own ledger
(data/soccer_team_rules_ledger.json), so its feed is written in THAT workflow, straight after the
rules' own read, and two workflows never write one file. The shape is the same read-only adapter:
T1's frozen entries become Sandbox-style quotes ON THE EXISTING TEAM 2+ CLAIM -- the Yes of the
team's KX<league>TEAMTOTAL "over 1.5 goals" contract (soccer_team2, team_gte 2) -- so each lead
names the exact Kalshi contract, team and side, and the follower buys it as it buys every team 2+
lead. It writes data/soccer_team_rules_production_leads.json and never writes the ledger.

T1's price band is the rule's own: soccer_team_rules.PRICE_LO-PRICE_HI (3-97c) at the YES ask.
The follower re-checks that band on the live ask, and that the contract is open, before ordering.
"""
import datetime as dt
import os
import re

import daily_track as D
import soccer_rules_production as SRP
import soccer_team_rules as TR

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "soccer_team_rules_production_leads.json")
T1_MOVED_ON = "2026-10-24"           # T1's earlier stay in Production, to PULLED_ON
PROMOTED = "2026-10-29T00:59:00+00:00"
MOVED_ON = "2026-10-28"
HEALTHY_HOURS = SRP.HEALTHY_HOURS
# rule key -> (Production source id, the soccer claim domain it publishes on, display name)
# T1 (st_t1, O+D− v O+D− · team 2+ goals) was a pair from 2026-10-24 to 2026-10-28; it is back in the
# Sandbox as paper on its whole record (Olu), still logged by soccer_team_rules.py.
PULLED_ON = "2026-10-28"
# Moved by hand 2026-10-28 (Olu), on small samples, with live trial bets:
#   T5  MLS, Serie A, Ligue 1, UEL · O+D− v O+D+ · team 2+ goals YES      8/11, +25.8%
#   T7  MLS, La Liga, Bundesliga, EPL · O+D+ v O+D+ · team 3+ goals NO    4/4,  +35.7%
# T5 (st_t5, O+D− v O+D+ · team 2+ goals) was a pair from 2026-10-28 to 2026-11-02; it is back in the Sandbox
# as paper on its whole record (Olu: research it later), still logged by soccer_team_rules.py.
T5_PULLED = ("2026-10-28", "2026-11-02")
# T4 (O+D− v O−D+ · team 2+ goals YES · MLS, La Liga, EPL; Sandbox 8–3 on 11, +10.6%) moved by hand
# 2026-11-04 (Olu), live trial bets, only for fixtures after the promotion time.
# T4 went back to the Sandbox 2026-11-08 (Olu): paper 8-4, +1.4% on 12, the price the label rule is worth; still logged by soccer_team_rules.py.
T4_PULLED = ("2026-11-04", "2026-11-08")
# T1's two paper siblings moved to Production 2026-11-08 (Olu: "promote all four"), $1, on 1 settled bet each. They are read from the same ledger
# (their own rule keys T1H / T1M, soccer_team_rules.SIBLINGS) and published like any rule: T1-H is the Yes of the home team's over-1.5 contract
# (the team 2+ claim), T1-M the Yes of the match's over-3.5 contract (the league under-3.5 domain's YES twin, as A2 and A7 publish it).
SIBLING_MOVED_ON = "2026-11-08"
SIBLING_PROMOTED = "2026-11-08T12:00:00+00:00"
# T1-M went back to the Sandbox 2026-11-12 (Olu: "return Over 3.5 when two attacking, tight sides meet to sandbox"): live 0-2, -17.6% after fees, below the honest-fill gate;
# still logged by soccer_team_rules.py as paper on its whole record, its live bets stay on the Production page as history.
T1M_PULLED = ("2026-11-08", "2026-11-12")
# T1-H went back to the Sandbox 2026-12-03 (Olu: live 6-5, -15.7% after fees); still logged by soccer_team_rules.py as paper on its whole record, its live bets
# stay on the Production page as history, and the follower gets no new T1-H lead.
T1H_PULLED = ("2026-11-08", "2026-12-03")
SIBLING_PAIRS = {}
# T7 (st_t7, O+D+ v O+D+ · team 3+ goals · NO, MLS, La Liga, Bundesliga, EPL) went back to the Sandbox 2026-11-28 (Olu: live 5-1, -14.4% after fees; paper 13-2, +12.2%); still
# logged by soccer_team_rules.py as paper on its whole record, its live bets stay on the Production page as history.
T7_PULLED = ("2026-10-28", "2026-11-28")
PAIRS = {
    **SIBLING_PAIRS,
}
PROMOTED_AT = {**{k: SIBLING_PROMOTED for k in SIBLING_PAIRS}}
MOVED = {**{k: SIBLING_MOVED_ON for k in SIBLING_PAIRS}}
LABELS = {src: name for src, _sport, name in PAIRS.values()}
BAND = (TR.PRICE_LO, TR.PRICE_HI)
TITLE_RE = re.compile(r"^Will (.+?) score over (\d+(?:\.\d+)?) goals\??$", re.I)


def spec_of(rule):
    """The rule's terms (side, line, goals, leagues): a team rule's own, or a sibling's on its parent T1's leagues."""
    if rule in TR.RULES:
        return TR.RULES[rule]
    return dict(TR.SIBLINGS[rule], leagues=TR.RULES[TR.SIBLINGS[rule]["parent"]]["leagues"])


def pairs():
    return {f"{src}|{sport}": dict(stage="production", ready_at=PROMOTED_AT.get(rule, PROMOTED),
                                   promoted_at=PROMOTED_AT.get(rule, PROMOTED), by_hand=MOVED.get(rule, MOVED_ON))
            for rule, (src, sport, _n) in PAIRS.items()}


def kalshi_title(r):
    """The contract's own Yes wording ("Roma over 1.5 goals"), which the follower matches exactly.

    The ledger keeps Kalshi's yes_sub_title as `sub` (from 2026-10-24); older entries kept only the
    market title ("Will Roma score over 1.5 goals?"), whose words are the same."""
    if r.get("sub"):
        return str(r["sub"])
    hit = TITLE_RE.match(str(r.get("title") or "").strip())
    if hit:
        return f"{hit.group(1)} over {float(hit.group(2)):g} goals"
    return None


def _quote(rule, r):
    src, sport, _n = PAIRS[rule]
    start, logged, price = D.instant(r.get("start")), D.instant(r.get("logged")), D.number(r.get("price"))
    home, _, away = str(r.get("match") or "").partition(" v ")
    team, opp = r.get("team"), r.get("opponent")
    spec = spec_of(rule) if rule in TR.RULES or rule in TR.SIBLINGS else {}
    if rule == "T1M":                         # the match total over 3.5: no team, the Yes of the league's own over-3.5 contract
        return _match_quote(rule, r, src, sport, start, logged, price)
    if (not start or not logged or price is None or not 0 < price < 1 or not (home and away and team and opp)
            or r.get("side") != spec.get("side") or r.get("line") != spec.get("line")):
        return None
    status = {"open": "open", "won": "won", "lost": "lost", "no_result": "settled"}.get(r.get("status"))
    if status is None:
        return None
    # The Yes of "<team> over <line> goals" (a), or its No (b): T7 backs the team staying under 3.
    pick = "a" if spec["side"] == "yes" else "b"
    won_side = pick if status == "won" else ("b" if pick == "a" else "a")
    return dict(
        id=f"{src}:{r['ticker']}", source=src, sport=sport, venue="kalshi_binary", market_id=r["ticker"],
        event=r.get("event"), label=f"{home} v {away}: {team} to score {'under ' + str(spec['goals']) if pick == 'b' else str(spec['goals']) + '+'}",
        side_a="Yes", side_b="No",
        kalshi_title=kalshi_title(r), league=r.get("league"), team=team, opponent=opp,
        espn_home=home, espn_away=away, date=start.date().isoformat(), start=start.isoformat(),
        logged=logged.isoformat(), price=price, price_a=price if pick == "a" else None,
        price_b=price if pick == "b" else None, price_draw=None, pick=pick, bet=True,
        stake=100.0, status=status, pnl=round(float(r.get("profit") or 0), 2) if status != "open" else 0.0,
        result=("price" if status == "settled" else won_side) if status != "open" else None,
        settle_px=r.get("payout"), settled=r.get("settled"), prob_a=None, edge=None, untraded=False,
        start_source="espn", url="", rule=rule)


def _match_quote(rule, r, src, sport, start, logged, price):
    """T1-M's entry as a Sandbox-style quote: the Yes of the match's over 3.5 contract (kalshi title as A2 and A7 publish it)."""
    home, _, away = str(r.get("match") or "").partition(" v ")
    status = {"open": "open", "won": "won", "lost": "lost", "no_result": "settled"}.get(r.get("status"))
    if (not start or not logged or price is None or not 0 < price < 1 or not (home and away) or status is None
            or r.get("side") != "yes" or r.get("line") != 3.5):
        return None
    won_side = "a" if status == "won" else "b"
    return dict(
        id=f"{src}:{r['ticker']}", source=src, sport=sport, venue="kalshi_binary", market_id=r["ticker"],
        event=r.get("event"), label=f"{home} v {away}", side_a="Yes", side_b="No", kalshi_title="Over 3.5 goals scored",
        league=r.get("league"), espn_home=home, espn_away=away, date=start.date().isoformat(), start=start.isoformat(),
        logged=logged.isoformat(), price=price, price_a=price, price_b=None, price_draw=None, pick="a", bet=True,
        stake=100.0, status=status, pnl=round(float(r.get("profit") or 0), 2) if status != "open" else 0.0,
        result=("price" if status == "settled" else won_side) if status != "open" else None,
        settle_px=r.get("payout"), settled=r.get("settled"), prob_a=None, edge=None, untraded=False,
        start_source="espn", url="", rule=rule)


def quotes(state):
    """The listed rules' entries as Sandbox-style quotes. Read-only."""
    out = []
    for rule in PAIRS:
        if rule not in TR.RULES and rule not in TR.SIBLINGS:
            continue
        for r in ((state.get("rules") or {}).get(rule) or {}).get("picks") or []:
            if r.get("league") not in spec_of(rule)["leagues"]:
                continue
            q = _quote(rule, r)
            if q:
                out.append(q)
    return out


def feed(state, now=None, previous=None, heartbeat=False):
    """The feed; `heartbeat` stamps it with the clock (see soccer_rules_production.feed for why that is safe)."""
    import production as P
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = quotes(state)
    healthy = SRP._healthy(state, now)
    ok = {src: healthy for src, _s, _n in PAIRS.values()}
    # A stale or failed read keeps the settled history but publishes no actionable entry.
    rows = [r for r in rows if r["status"] != "open" or ok.get(r["source"])]
    built = now if heartbeat else (D.instant(state.get("last_run")) or now)
    blob = P.build_feed({"quotes": rows}, {"pairs": pairs()}, now=built, previous=previous)
    blob["collector_healthy"] = ok
    blob["collector_error"] = state.get("error")
    blob["bands"] = {f"{src}|{sport}": list(BAND) for src, sport, _n in PAIRS.values()}
    return blob


def page_inputs(d, st, blob, state, now=None):
    """Augment page inputs in memory; the original ledger, stage and feed objects are untouched.

    The African qualifier legs (africa_goals_production, 2026-11-16) ride on the same call: every page that reads the team rules reads them."""
    d, st, blob = _africa_inputs(d, st, blob, now)
    current = feed(state, now=now)
    return (dict(d, quotes=list(d.get("quotes") or []) + quotes(state)),
            dict(st, pairs={**(st.get("pairs") or {}), **pairs()}),
            dict(blob, leads={**(blob.get("leads") or {}), **current["leads"]},
                 pairs={**(blob.get("pairs") or {}), **current["pairs"]}))


def _africa_inputs(d, st, blob, now):
    try:
        import africa_goals as AG
        import africa_goals_production as AFP
        return AFP.page_inputs(d, st, blob, AG.load(), now=now)
    except Exception as exc:                                    # noqa: BLE001
        print(f"soccer_team_rules_production: the African qualifier legs failed: {type(exc).__name__}: {exc}")
        return d, st, blob


def main(argv=None):
    import sys
    import production as P
    beat = "--heartbeat" in (sys.argv[1:] if argv is None else argv)
    if beat and (P.feed_age_min(PATH) or 1e9) < P.HEARTBEAT_SKIP_MIN:
        return 0
    state = TR.load()
    previous = P.load_feed(PATH)
    P.save_feed(feed(state, previous=previous, heartbeat=beat), PATH)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
