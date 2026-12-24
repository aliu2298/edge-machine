#!/usr/bin/env python3
"""production.py — the Production stage: the pairs put here by hand, and their bets.

    Sandbox -> Production (by hand)

A (source, sport) pair is IN PRODUCTION because it was put there BY HAND: listed in
sandbox_track.PAIR_OVERRIDES, on the record the Sandbox measured. Nothing promotes itself
(2026-09-18). A pair leaves the same way, or on its own when it stops working — no new bet in
STALE_DAYS, behind the prices it paid, or beaten by a blind rule on the same contests.

data/production_leads.json is the machine-readable feed. It has the Leads ledger's shape —
{"leads": {id: lead}, "updated_at", "board_built_at"} — so anything that reads one reads both:

  * every bet a Production pair logs AFTER it entered Production, and only bets the feed can
    express as a standard claim (sandbox_track.placeable): a soccer result (home, away or draw)
    on a Kalshi GAME market, or Yes on a soccer goals market, in a mapped league
  * and only with a VERIFIED kickoff (start_source "espn"). Kalshi publishes no kickoff and
    its estimate has been a day off both ways; a kickoff listed too late would publish a
    match already in play as upcoming. Held back and counted.
  * bet {"kind": "match_result", "side": "home" | "away" | "draw"} (home = the Kalshi event's first
    side, sandbox_sources.kalshi_sides), or {"kind": "total_gte", "n": 2} /
    {"kind": "team_gte", "n": 1 | 2, "team": ...} / {"kind": "total_lte", "n": 3} /
    {"kind": "btts"} — the Leads board's own bet vocabulary; {"kind": "combo", ...} for a
    basket of Kalshi legs; and since 2026-10-08 {"kind": "ladder", "side": "yes"} for one
    rung of a Kalshi daily-close ladder, the contract and the rung named in the route (and
    since 2026-10-20 {"kind": "ladder", "side": "no"}, the No of that contract, outcome_side "no")
  * status pending / hit / miss / void / price from the Sandbox settlement.
    A price payout is the amount the venue paid. It is not a hit, a miss, or a void.
  * last_seen_at == board_built_at on every lead still open; a lead whose pair has left
    Production is dropped from the file, which reads as withdrawn

An empty feed is normal until the first pair arrives. This file only ever changes when the
tracker runs (every 3h).
"""
import datetime, html, json, os, re, sys

import fmt
import live_caps as LC
import production_live as PL
import production_overview as PO
import sandbox_sources as S
import sandbox_track as T
import site_chrome

ROOT = os.path.dirname(os.path.abspath(__file__))
FEED = os.path.join(ROOT, "data", "production_leads.json")
KEEP_SETTLED_DAYS = 7          # settled leads stay in the feed this long, so results can be joined
STATUS = {"open": "pending", "won": "hit", "lost": "miss", "void": "void", "settled": "price"}


def esc(x):
    return html.escape(str(x if x is not None else ""))


def production_pairs(st):
    """{"source|sport": pair} for every pair in Production and trading."""
    return {k: p for k, p in (st.get("pairs") or {}).items()
            if p.get("stage") == "production" and p.get("ready_at")}


def stake_note(key):
    """'stake raised Nov 6' under a pair whose stake the follower has raised, else ''. The date is the instant its export first saw the raise
    (raised_stakes, read from the follower), so a new raise shows itself. No amount: public copy."""
    import raised_stakes
    at = raised_stakes.since(key)
    if not at:
        return ""
    d = datetime.date.fromisoformat(str(at)[:10])
    t = raised_stakes.tier(key)
    return f'<div class="sm mut">stake raised {d:%b} {d.day}{f" · tier {t}" if t > 1 else ""}</div>'


def _overview_note(key, raised_at, v3_since, v4_since, older_keys):
    """The small note under a lane in its fold: a stake raise or a version change. Never a reset of the lane's record, and never an amount."""
    import raised_stakes
    day = lambda x: (lambda t: f"{t:%b} {t.day}")(datetime.date.fromisoformat(str(x)[:10]))
    bits = []
    at = raised_at or raised_stakes.since(key)
    if at:
        bits.append(f"Stake raised {day(at)}.")
    spec = PL.OWN_PAIRS.get(key)
    if spec and spec[1] == "v4" and v4_since:
        bits.append(f"Nov 8 rules from {day(v4_since)}.")
    elif spec and spec[1] == "v3" and v3_since:
        bits.append(f"Nov 3 rules from {day(v3_since)}" + (f" to {day(v4_since)}." if v4_since else "."))
    elif spec and spec[1] == "v2" and v3_since:
        bits.append(f"Nov 2 rules, until {day(v3_since)}.")
    return " ".join(bits)


def fresh_view(key, pair):
    """The pair as its Production record is counted since a stake raise (2026-11-06, Olu): the record restarts at the instant the follower's
    stake was raised, like a reset (`since`), so the since-Production record, the live fills, the Early count and the header lines all count
    from there. The pair itself, the feed and the Sandbox record are untouched. A pair not raised, or raised before it entered, is returned as is."""
    import raised_stakes
    at = raised_stakes.since(key)
    if not at or not pair:
        return pair
    start = entered_at(pair)
    if start and str(at) > str(start):
        return dict(pair, since=str(at))
    return pair


def entered_at(pair):
    """When the pair's Production record starts: its entry, or a reset made after it.

    A promotion strips `since`, so a Production pair carries one only when its
    record was reset while it sat in Production (sandbox_track.PAIR_RESETS). The
    reset restarts the Production record too: the feed, the since-Production
    column, the home roll and the Early badge all count from it.
    """
    entered = pair.get("ready_at") or pair.get("promoted_at")
    return reset_after_entry(pair) or entered


def reset_after_entry(pair):
    """The pair's reset clock when it is later than its Production entry, else None."""
    entered = pair.get("ready_at") or pair.get("promoted_at")
    since = pair.get("since")
    if entered and since and str(since) > str(entered):
        return str(since)
    return None


def route_label(pair):
    return f"moved by hand on {pair['by_hand']}" if pair.get("by_hand") else "moved by hand"


def _one_instant(value):
    """One timestamp as a UTC instant, or None when it cannot be parsed or converted.

    An out-of-range instant (year 1 at midnight UTC, converted into a zone
    behind UTC) raises OverflowError. A malformed string raises ValueError.
    Callers show a placeholder or skip the quote; they do not crash.
    """
    try:
        dt = datetime.datetime.fromisoformat(str(value))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _kickoff(q):
    """The EARLIEST credible UTC start for this bet, or None when none parses.

    A row can carry two times that do not agree. `start` is the one a source may have
    adjusted — Pinnacle re-times a fight from the card — and `venue_start` is the route
    venue's own time for this contest. On 2026-10-03 ten open bets disagreed, four of
    them with `start` LATER than the venue's: Pinnacle put a UFC bout at the card's
    23:30Z while Polymarket US listed that bout at 21:30Z, and a boxing row was three
    hours late. Publishing the later time is the dangerous direction, because a consumer
    measures its own cutoff backwards from this field: at 30 minutes before 23:30Z the
    feed still called that pick open for ninety minutes after the fight had begun, and
    Polymarket US keeps a fight market trading throughout. Only a price ceiling stood
    between the feed and a bet placed on a result already half known.

    So the feed takes the EARLIER of the two, always. Being early costs a bet that was
    never placed; being late buys into a contest whose outcome is partly settled, and
    that is not a risk a paper record can price. `start` alone is used when it is the
    only one that parses, which is the common case.
    """
    cands = [t for t in (_one_instant(q.get("start")), _one_instant(q.get("venue_start")))
             if t is not None]
    return min(cands) if cands else None


def start_verified(q):
    """Is this bet's start time a real start rather than an estimate?

    Kalshi publishes a DATE for a soccer fixture, not a kickoff, so soccer leads are held
    back until an ESPN fixture has confirmed the time — otherwise a bet could be published
    on a match already under way. Polymarket US publishes the match start itself, which is
    where the tennis lane's times come from.
    """
    if q.get("venue") == "combo":
        # A basket inherits the verification of its WORST leg -- the builder already reduced
        # them to one -- because it cannot be bought once any single leg has started.
        # kalshi_milestone is a cricket source. It counts on a basket only when every
        # leg that carries it is cricket. A tennis basket, or a basket with no such
        # leg, does not become verified by wearing that source.
        source = q.get("start_source")
        if source not in T.VERIFIED_STARTS:
            return False
        if source != "kalshi_milestone":
            return True
        carriers = [l for l in (q.get("legs") or [])
                    if isinstance(l, dict)
                    and l.get("start_source", "kalshi_milestone") == "kalshi_milestone"]
        return bool(carriers) and all(l.get("sport") == "cricket" for l in carriers)
    if q.get("sport") in T.NBA_TT_SPORTS + T.NBA_WM_SPORTS + T.NBA_2H_SPORTS + T.NBA_1H_SPORTS + T.NBA_2HU_SPORTS + T.NBA_4QU_SPORTS + T.NBA_1QU_SPORTS + T.NBA_REB_SPORTS:
        # An NBA tip is ESPN's own scheduled time (nba_value reads it from the scoreboard); a
        # row with no readable tip is held back like any other.
        return _kickoff(q) is not None and q.get("start_source") == "espn"
    if q.get("sport") in T.MENTION_SPORTS:
        # A mentions contract's "start" is its close, a term of the contract; it can only come
        # EARLIER (Kalshi closes it the moment the word is said), never later.
        return _kickoff(q) is not None
    if q.get("sport") in T.GASW_SPORTS:
        # The weekly gas lane's "start" is the end of its offer (entry + 6h), set by gas_week_production: verified whenever it parses.
        return _kickoff(q) is not None
    if q.get("sport") in T.LADDER_SPORTS:
        # A daily-close ladder has no kickoff to confirm: its "start" is the close the
        # contract is written on, published by Kalshi as a term of the contract (the
        # ticker names it, KXBTCD-26OCT0717 is the Oct 7 17:00 ET close). Verified
        # whenever it parses; a rung with no readable close is held back like any other.
        # A commodity rung must also close on a day its series trades (weekday, no US
        # exchange holiday, and not a Friday for the Monday-to-Thursday 17:00 series).
        return _kickoff(q) is not None and S.ladder_close_trades(q)
    if q.get("sport") in T.ROUTED_SPORTS:
        # Polymarket US publishes the contest's own start; a Kalshi row has one only once
        # something has confirmed it (the tennis schedule, an ESPN fixture, or, for
        # cricket, Kalshi's own milestone once it agrees with the ticker and the rules).
        # kalshi_milestone is a cricket source. On any other sport it is not a start.
        source = q.get("start_source")
        verified = (source in T.VERIFIED_STARTS
                    and (source != "kalshi_milestone" or q.get("sport") == "cricket"))
        return q.get("venue") == "polymarket_us" or verified
    return q.get("start_source") == "espn"


def ladder_contest(q):
    """The contest a ladder rung is a bet on, as the lead's match field.

    Crypto keeps the market's own title ("Bitcoin price on Oct 8, 2026"). A commodity
    market's title is a whole sentence, so its contest is the commodity and the close
    it settles on ("WTI crude close on Oct 8, 2026", "Gold close on Oct 8, 2026").
    """
    if q.get("sport") in ("econ_daily", "finance_daily"):
        return str(q.get("label") or "Economic daily close")
    series = str(q.get("market_id") or "").split("-")[0]
    name = S.COMMOD_FAV_SERIES.get(series) if q.get("sport") == "commodities_fav" else None
    if name:
        ko = _kickoff(q)
        if ko is not None:
            day = ko.astimezone(S.COMMOD_FAV_TZ)
            return f"{name} close on {fmt._MONTHS[day.month - 1]} {day.day}, {day.year}"
        return f"{name} close"
    return S.display_label(q).rstrip("?").strip() or str(q["market_id"])


# ------------------------------------------------------------------ routes
# Every Production lead names the exact contract it was priced on, so a follower buys
# that contract rather than finding one by matching team or player names across two
# sites (a follower missed Cologne v Gladbach on 2026-10-11 because the lead said
# "FC Cologne" and Kalshi says "FC Köln"). A Kalshi route is:
#   market        the market ticker itself ("KXBUNDESLIGAGAME-26OCT11KOEBMG-KOE"); the
#                 event ticker only when the market could not be named
#   event         the event ticker the market hangs off
#   outcome       KALSHI's own wording of that market's Yes (yes_sub_title: "FC Köln",
#                 "Tie", "Over 3.5 goals scored"), compared exactly by the follower;
#                 left out when the board never read it, never our own wording
#   outcome_side  "yes", or "no" for a claim that is the No of the named market
#   price_at_log  that side's ask when the bet was written down
#   claim         the lead's headline, in our words ("Under 3.5 goals")
# `kalshi` is the tracker's live lookups: {"markets": event -> [{ticker, yes_sub_title}],
# "collections": S.kalshi_combo_collections (called only when a basket needs it)}. Without it the routes use only what the
# quote stored, which is everything for a quote logged after 2026-10-12.


def _kalshi_markets(kalshi, event):
    fn = (kalshi or {}).get("markets")
    try:
        got = fn(event) if callable(fn) else (fn or {}).get(event)
    except Exception:
        got = None
    return [m for m in (got or []) if isinstance(m, dict) and m.get("ticker")]


def _side_market(event, side, kalshi):
    """(market ticker, yes_sub_title) for one side of a Kalshi event, read from the live
    event, or (None, None). The side is mapped with S.kalshi_sides, the same function the
    readers and settlement use, so 'a' is the same team here as it was when logged."""
    ms = _kalshi_markets(kalshi, event)
    if not ms:
        return None, None
    sides = S.kalshi_sides(event, ms)
    code = next((c for c, sd in sides.items() if sd == side), None)
    hit = next((m for m in ms if str(m["ticker"]).rsplit("-", 1)[-1] == code), None) if code else None
    return (str(hit["ticker"]), str(hit.get("yes_sub_title") or "")) if hit else (None, None)


def kalshi_route(q, headline, kalshi=None):
    """The route for one Kalshi contract. -> (route, None); never unroutable, since an
    event ticker with Kalshi's own outcome name is the fallback."""
    side = q.get("pick")
    price = q.get("price")
    if q.get("venue") == "kalshi_binary":
        market = str(q["market_id"])
        event = str(q.get("event") or market.rsplit("-", 1)[0])
        title = q.get("kalshi_title") or (q.get("side_a") if q.get("sport") in T.LADDER_SPORTS else None)
        if not title:
            title = next((m.get("yes_sub_title") for m in _kalshi_markets(kalshi, event)
                          if str(m["ticker"]) == market), None)
        outcome_side = "no" if side == "b" else "yes"
    else:
        event = str(q["market_id"])
        market = (q.get("tickers") or {}).get(side)
        title = (q.get("titles") or {}).get(side)
        if not market:
            market, title = _side_market(event, side, kalshi)
        if not title:
            # Kalshi's own side name as the reader kept it; the Tie contract is "Tie".
            title = "Tie" if side == "draw" else (q.get("side_a") if side == "a" else q.get("side_b"))
        market = market or event
        outcome_side = "yes"
    route = {"venue": "kalshi", "market": market, "event": event, "outcome_side": outcome_side,
             "price_at_log": round(float(price), 4) if price is not None else None,
             "claim": headline}
    if title:
        route["outcome"] = str(title)
    return route, None


def combo_route(q, kalshi=None):
    """The route for a Kalshi basket. -> (route, None) or (None, why it cannot be bought).

    A basket is no market to hit: the follower names each leg's market to the collection
    and ASKS for a quote (Kalshi's RFQ). So the route carries the collection read from
    Kalshi this run, every leg's own market and event ticker, the player, the Yes side (a
    leg backs its player to win), the ask the leg was cut at, and the modelled price --
    the product of the legs' asks times the measured markup -- as the most worth paying.
    """
    legs = []
    for leg in q.get("legs") or []:
        event = str(leg.get("market_id") or "")
        market = leg.get("market")
        if not market and event:
            market, _title = _side_market(event, leg.get("pick"), kalshi)
        legs.append({"market": market, "event": event, "player": leg.get("name"),
                     "outcome_side": "yes",
                     "ask_at_log": leg.get("ask"),
                     "starts": str(leg.get("start") or "")[:16]})
    if not legs:
        return None, "the basket has no legs"
    missing = [l["player"] for l in legs if not l["market"]]
    if missing:
        return None, "no Kalshi market named for " + ", ".join(str(m) for m in missing)
    colls = (kalshi or {}).get("collections")
    if callable(colls):
        # Read lazily: a run with no basket in its window asks Kalshi for nothing.
        try:
            colls = colls()
        except Exception:
            colls = []
    coll = S.combo_collection([l["event"] for l in legs], colls)
    if coll is None:
        return None, "no open Kalshi collection lists every leg"
    price = round(float(q["price"]), 4)
    return {"venue": "kalshi", "instrument": "combo", "how": "request_quote",
            "mve_collection_ticker": coll["ticker"], "collection": coll["ticker"],
            "exchange_index": coll.get("exchange_index"),
            "basket_id": q["market_id"], "modelled_price": price, "max_price": price,
            "markup": S.COMBO_MARKUP.get(len(legs)),
            "legs": legs}, None


def lead_from_quote(q, pair_key, built, kalshi=None):
    """One Sandbox bet as a feed lead."""
    ko = _kickoff(q)
    if ko is None:
        raise ValueError("kickoff is missing or out of range")
    label = (S.ID_LABELS.get(q["source"]) or S.SOURCES.get(q["source"], {}).get("label")
             or S.OWN_LEDGER_LABELS.get(q["source"]) or q["source"]).split(" (")[0]
    date = ko.date().isoformat()
    if q.get("venue") == "combo":
        legs = q.get("legs") or []
        home = away = None
        headline = f"{len(legs)}-leg combo: " + " + ".join(str(l.get("name"))[:18] for l in legs)
        bet = {"kind": "combo", "n": len(legs), "all_must_win": True}
    elif q["sport"] in T.FEED_BETS:
        # The claim follows the PICK, not the domain alone: on the league under-3.5
        # domain the No is the under and the Yes is the over (T.FEED_YES_TWIN).
        bet = T.feed_bet(q)
        if bet is None:
            raise ValueError("the feed names no claim for this side of the market")
        home, away = q["espn_home"], q["espn_away"]
        if bet["kind"] == "team_gte":
            bet["team"] = q["team"]
            headline = f"{q['team']} to score {bet['n']}+"
        elif bet["kind"] == "team_lte":
            # The No on the team's "over n + 0.5" contract: it scores n goals or fewer.
            bet["team"] = q["team"]
            headline = f"{q['team']} to score under {bet['n'] + 0.5:g}"
        elif bet["kind"] == "total_lte":
            # total_lte n means n goals or fewer, i.e. under (n + 0.5).
            headline = f"Under {bet['n'] + 0.5:g} goals"
        elif bet["kind"] == "btts":
            headline = "Both teams to score"
        elif bet["kind"] == "btts_no":
            headline = "Both teams to score: No"
        elif bet["kind"] == "win_no":
            # The rule backs one side +0.5; the contract it buys is the other side's win, on NO.
            bet["team"] = q["opponent"]
            headline = f"{q['team']} +0.5 ({q['opponent']} not to win)"
        elif bet["kind"] == "ftts_no":
            bet["team"] = q["team"]
            headline = f"{q['team']} not to score first"
        elif bet["kind"] == "corners_lte":
            # The No on an "N+" corners rung is N - 1 corners or fewer: under N.
            strike = T.corners_strike(q["market_id"])
            bet["n"] = strike - 1
            if q.get("team"):
                bet["team"] = q["team"]
                headline = f"Under {strike} corners · {q['team']}"
            else:
                headline = f"Under {strike} corners"
        elif bet["kind"] == "corners_gte":
            # The YES on an "N+" corners rung: N corners or more (the corners fades).
            strike = T.corners_strike(q["market_id"])
            bet["n"] = strike
            if q.get("team"):
                bet["team"] = q["team"]
                headline = f"{strike}+ corners · {q['team']}"
            else:
                headline = f"{strike}+ corners"
        else:
            headline = f"Over {bet['n'] - 0.5:g} goals"
    elif q["sport"] in T.NBA_TT_SPORTS:
        # One team's total on a Kalshi NBA game: YES that it scores OVER the line, or its NO (under).
        # The contest is the game; the claim names the team and the exact line.
        home = away = None
        contest = q.get("label") or q["market_id"]
        line = float(q["line"])
        team = str(q.get("team_name") or q.get("kalshi_title", "").split(" over ")[0])
        headline = f"{team} over {line:g} points" if q["pick"] == "a" else f"{team} under {line:g} points"
        bet = {"kind": "nba_tt" if q["pick"] == "a" else "nba_tt_no", "n": line, "team": team}
    elif q["sport"] in T.NBA_2H_SPORTS:
        # The 2nd-half total of a Kalshi NBA game (overtime counts): YES that it goes over the rung. The claim names the exact rung.
        home = away = None
        contest = q.get("label") or q["market_id"]
        line = float(q["line"])
        headline = f"2nd half over {line:g} points"
        bet = {"kind": "nba_2h", "n": line}
    elif q["sport"] in T.NBA_1H_SPORTS:
        # The 1st-half total of a Kalshi NBA game: the NO that it goes UNDER the rung. The claim names the exact rung.
        home = away = None
        contest = q.get("label") or q["market_id"]
        line = float(q["line"])
        headline = f"1st half under {line:g} points"
        bet = {"kind": "nba_1h_under", "n": line}
    elif q["sport"] in T.NBA_4QU_SPORTS + T.NBA_1QU_SPORTS:
        # A quarter total of a Kalshi NBA game (2026-12-21): the NO that it goes UNDER the rung.
        home = away = None
        contest = q.get("label") or q["market_id"]
        line = float(q["line"])
        _q = "4th" if q["sport"] in T.NBA_4QU_SPORTS else "1st"
        headline = f"{_q} quarter under {line:g} points"
        bet = {"kind": "nba_4q_under" if q["sport"] in T.NBA_4QU_SPORTS else "nba_1q_under", "n": line}
    elif q["sport"] in T.NBA_2HU_SPORTS:
        # The 2nd-half total of a Kalshi NBA game: the NO that it goes UNDER the rung (overtime counts).
        home = away = None
        contest = q.get("label") or q["market_id"]
        line = float(q["line"])
        headline = f"2nd half under {line:g} points"
        bet = {"kind": "nba_2h_under", "n": line}
    elif q["sport"] in T.NBA_REB_SPORTS:
        # A player's rebound rung on a Kalshi NBA game: the NO that he finishes under the rung. The claim names the player and the exact rung.
        home = away = None
        contest = q.get("label") or q["market_id"]
        line = float(q["line"])
        player = str(q.get("kalshi_title") or "").split(":")[0]
        headline = f"{player} under {line:g} rebounds"
        bet = {"kind": "nba_reb_no", "n": line, "player": player}
    elif q["sport"] in T.NBA_WM_SPORTS:
        # One win margin bucket of a Kalshi NBA game: YES that the team wins by the bucket, or its NO.
        home = away = None
        contest = q.get("label") or q["market_id"]
        title = str(q.get("kalshi_title") or q["market_id"])
        headline = title if q["pick"] == "a" else f"Not: {title}"
        bet = {"kind": "nba_wm" if q["pick"] == "a" else "nba_wm_no", "bucket": title}
    elif q["sport"] in T.MENTION_SPORTS:
        # One word on a "What will Trump say" contract: YES that he says it before the close,
        # NO that he does not. The contest is the event ("What will Trump say this week?").
        home = away = None
        contest = q.get("label") or q["market_id"]
        word = q.get("side_a") or q["market_id"]
        headline = f'Trump says "{word}"' if q["pick"] == "a" else f'Trump does not say "{word}"'
        bet = {"kind": "mention" if q["pick"] == "a" else "mention_no", "subject": word}
        # The model's P(said) at entry (2026-10-24): a follower refuses a mention_no whose YES mid
        # is over 0.50 while this is under 0.20 (the news guard, culture_track.NEWS_GUARD).
        if isinstance(q.get("p_said"), (int, float)):
            bet["p_said"] = round(float(q["p_said"]), 4)
    elif q["sport"] in T.GASW_SPORTS:
        # One rung of the weekly AAA gas ladder, the No of "Above X". `kickoff` is the end of the offer (entry + 6h): the follower
        # stops acting on a lead in its last 30 minutes, so a rung is bought in the hours after the rule's entry or not at all.
        home = away = None
        contest = q.get("label") or str(q["market_id"])
        headline = f"{q['side_a']}: No"
        bet = {"kind": "gasw_no"}
    elif q["sport"] in T.LADDER_SPORTS:
        # One rung of a daily-close ladder. No two sides to name: the contest is the
        # coin's close ("Bitcoin price on Oct 7, 2026") and the claim is the rung the
        # venue names ("$82,750 or above"), so the lead reads as the ticket would.
        home = away = None
        contest = ladder_contest(q)
        if q.get("pick") == "b":
            # The No of the rung: the close lands BELOW it. kalshi_route names the same contract
            # with outcome_side "no", at the No's own price.
            rung = str(q["side_a"])
            below = rung[:-len(" or above")] if rung.endswith(" or above") else None
            headline = f"Below {below} at the close" if below else f"Not {rung} at the close"
            bet = {"kind": "ladder", "side": "no"}
        else:
            headline = f"{q['side_a']} at the close"
            bet = {"kind": "ladder", "side": "yes"}
    elif True:
        home, away = q["side_a"], q["side_b"]
        side = {"a": "home", "b": "away", "draw": "draw"}[q["pick"]]
        bet = {"kind": "match_result", "side": side}
        headline = "Draw" if side == "draw" else f"{home if side == 'home' else away} to win"
    # A sport with no league table to look the fixture up in carries the venue's own market
    # instead, so a follower buys the contract this bet was priced on rather than one found
    # by matching two player names across two sites.
    route, unroutable = None, None
    if q.get("venue") == "combo":
        route, unroutable = combo_route(q, kalshi)
    elif q.get("venue") in ("kalshi", "kalshi_binary"):
        # Every Kalshi lead -- results, draws, goals, corners, BTTS, team totals, ladders,
        # tennis and cricket -- names its market. An under or a corners fade is the No of
        # the over contract Kalshi lists, at the No's own price.
        route, unroutable = kalshi_route(q, headline, kalshi)
    elif q["sport"] in T.ROUTED_SPORTS:
        # Polymarket lists ONE market with two outcomes, so the second player is the No
        # side of it.
        route = {"venue": q["venue"], "market": q["market_id"],
                 "outcome": home if q["pick"] == "a" else away,
                 "outcome_side": "yes" if q["pick"] == "a" else "no",
                 "price_at_log": round(float(q["price"]), 4) if q.get("price") is not None else None,
                 "claim": headline}
    else:
        unroutable = f"no route for a {q.get('venue')} bet"
    lead = {
        "id": (f"{date}|{q['market_id']}|{headline} · {label}" if home is None
               else f"{date}|{home}|{away}|{headline} · {label}"),
        "date": date, "kickoff": ko.strftime("%Y-%m-%dT%H:%MZ"),
        "league": ("Trump mentions" if q["sport"] in T.MENTION_SPORTS
                   else "NBA" if q["sport"] in T.NBA_TT_SPORTS + T.NBA_WM_SPORTS + T.NBA_2H_SPORTS + T.NBA_1H_SPORTS + T.NBA_2HU_SPORTS + T.NBA_4QU_SPORTS + T.NBA_1QU_SPORTS + T.NBA_REB_SPORTS
                   else S.quote_league(q) or (S.SPORTS.get(q["sport"])
                                              if q["sport"] in T.ROUTED_SPORTS + T.LADDER_SPORTS else None)),
        "match": (contest if q["sport"] in T.LADDER_SPORTS + T.MENTION_SPORTS + T.NBA_TT_SPORTS + T.NBA_WM_SPORTS + T.NBA_2H_SPORTS + T.NBA_1H_SPORTS + T.NBA_2HU_SPORTS + T.NBA_4QU_SPORTS + T.NBA_1QU_SPORTS + T.NBA_REB_SPORTS else headline) if home is None else f"{home} v {away}",
        "home": home, "away": away, "headline": headline,
        "bet": bet,
        "status": STATUS.get(q["status"], "void"),
        "first_seen": str(q["logged"])[:10],
        "source": q["source"], "sport": q["sport"], "pair": pair_key, "lane": "production",
        "sandbox_quote": q["id"], "price_at_log": q.get("price"), "edge_at_log": q.get("edge"),
    }
    # A model pair's claim is a PROBABILITY, and that is what a follower should judge today's
    # price against — not how far the price has drifted since the Sandbox wrote it down days
    # earlier. Two-way markets only: in a three-way one 1 - P(home) also holds the draw.
    if q.get("prob_a") is not None and q.get("edge") is not None and q.get("price_draw") is None:
        pa = float(q["prob_a"])
        lead["model_prob"] = round(pa if q["pick"] == "a" else 1.0 - pa, 4)
    if q["sport"] in T.GASW_SPORTS:
        lead["match"], lead["league"] = contest, "AAA gas weekly"
        if q.get("closes"):
            lead["closes"] = q["closes"]
    if route:
        lead["route"] = route
    if unroutable:
        lead["unroutable"] = unroutable
    if q.get("venue") == "combo":
        lead["basket_id"] = q["market_id"]
    if lead["status"] == "pending":
        lead["last_seen"] = built[:10]
        lead["last_seen_at"] = built
    return lead


def late_key(pair_key, market_id):
    return f"{pair_key}|{market_id}"


def late_set(blob):
    """{late_key: info} of every lead first published inside LATE_MIN of its kickoff: the leads in this feed plus the
    ones remembered in the feed's sidecar file (load_feed attaches it as blob['late_leads']). The feed itself
    carries no such key -- the follower reads that file and its shape is not changed -- and the sidecar outlives
    the feed's seven-day pruning, so a record does not move when a lead ages out."""
    out = dict((blob or {}).get("late_leads") or {})
    leads = (blob or {}).get("leads") or {}
    if isinstance(leads, list):                     # own-feed lanes (o35, NBA win margin) publish a list of leads
        leads = {l.get("id"): l for l in leads if isinstance(l, dict)}
    for lid, lead in leads.items():
        if not isinstance(lead, dict):
            continue
        mkt = (lead.get("route") or {}).get("market")
        if lead.get("published_late") and mkt and lead.get("pair"):
            out.setdefault(late_key(lead["pair"], mkt), {"id": lid, "kickoff": lead.get("kickoff"),
                                                         "minutes": lead.get("published_min_before_kickoff")})
    return out


def late_path(path=None):
    return (path or FEED)[:-5] + "_late.json"


def published_path(path=None):
    return (path or FEED)[:-5] + "_published.json"


PUBLISHED_KEEP_DAYS = 45                    # a lead's first-publication time is remembered this long after its kickoff


def published_set(blob, now=None):
    """{lead id: {published_at, kickoff, pair, minutes}} of every lead this feed has stamped, plus the ones remembered in the feed's
    `_published.json` sidecar (load_feed attaches it as blob['published_memory']). 2026-12-24: a lead leaves the feed once it has started
    and is pruned later, and a lead that vanished and came back was stamped with the later build time, so a late lead and a missed one
    could not be told apart. The sidecar keeps when each lead FIRST reached the feed, and the feed itself keeps its shape."""
    out = dict((blob or {}).get("published_memory") or {})
    leads = (blob or {}).get("leads") or {}
    if isinstance(leads, list):
        leads = {l.get("id"): l for l in leads if isinstance(l, dict)}
    for lid, lead in leads.items():
        if isinstance(lead, dict) and lid and lead.get("published_at") and lid not in out:
            out[lid] = {"published_at": lead["published_at"], "kickoff": lead.get("kickoff"), "pair": lead.get("pair"),
                        "minutes": lead.get("published_min_before_kickoff")}
    cut = (now or datetime.datetime.now(datetime.timezone.utc)) - datetime.timedelta(days=PUBLISHED_KEEP_DAYS)
    return {lid: m for lid, m in out.items() if (_one_instant(m.get("kickoff")) or cut) >= cut}


def _assess_since_kickoff(d, key, pair, late=None, until=None, tradeable=False):
    """US-exchange record for contests that kick off at or after this pair entered.

    The feed publishes a bet when `_kickoff(q).isoformat() >= entered_at(pair)`.
    `assess` windows on `logged`, so this copies the ledger and the archive,
    keeps only this pair's rows in that kickoff window, and calls `assess`
    with the log window open. A row with no readable kickoff is not in it.

    `tradeable` (2026-11-06, Olu): count only the legs the follower can take: ask at or under the pair's max ask (ask + fee inside its price
    cap) and inside its band, read from the follower itself (live_caps.py). The header tiles and the Production page's lines pass it; the feed's own
    record fields do not, so what is published is unchanged.

    `late` (2026-11-02): the feed's late_leads. A bet whose lead was first published inside LATE_MIN of its
    kickoff (the follower's own cutoff: feed.min_minutes_to_kickoff = 30 in the follower repo's config module, mirrored by LATE_MIN) could not be followed, so it stays
    out of this since-Production record. The full Sandbox record (assess over the whole ledger) is unchanged.
    """
    source, sport = key.split("|", 1)
    entered = entered_at(pair)

    def kept(rows):
        out = []
        for q in rows or ():
            if q.get("source") != source or q.get("sport") != sport:
                continue
            ko = _kickoff(q)
            if late and late_key(key, q.get("market_id")) in late:
                continue
            if tradeable and not LC.tradeable(key, q.get("price")):
                continue
            if ko is not None and entered is not None and ko.isoformat() >= entered and (until is None or ko.isoformat() < until):
                out.append(q)
        return out

    window = {"quotes": kept(d.get("quotes")), "_archive": kept(d.get("_archive"))}
    return T.assess(window, source, sport, since=None, venues=T.TRADEABLE_VENUES)


def _sandbox_record(d, key, since, late=None):
    # `since` is entered_at(pair). The record counts the contest, not the log.
    #
    # ONE PAIR'S RECORD MUST NOT TAKE THE FEED DOWN (2026-10-25). The record is a courtesy beside the
    # leads, and a follower reads the leads: when the NBA team-total pairs' record raised
    # DegenerateCluster the whole nba_value feed failed every run for hours while live orders
    # depended on it. The failure is named (a ::warning:: and a `record_error`), the pair's record
    # fields are None, and every other pair and every lead is published as before. The cause still
    # raises wherever it is tested (test_sandbox.py), so it stays visible.
    try:
        a = _assess_since_kickoff(d, key, {"ready_at": since}, **({"late": late} if late else {}))
    except Exception as exc:                                   # noqa: BLE001
        print(f"::warning title=Record unavailable::{key}: {type(exc).__name__}: {' '.join(str(exc).split())[:160]}",
              flush=True)
        return {"sandbox_n": None, "sandbox_roi": None, "sandbox_roi_fee": None, "sandbox_clv": None,
                "record_error": f"{type(exc).__name__}"}
    r = lambda x: round(x, 4) if isinstance(x, float) else x
    return {"sandbox_n": a["n"], "sandbox_roi": r(a["roi"]), "sandbox_roi_fee": r(a["roi_fee"]),
            "sandbox_clv": r(a["clv"])}


def prune_feed(path=None, st=None):
    """Strip every lead from a pair that is no longer in Production. Returns how many went.

    The feed is rebuilt from scratch on each tracker run, so it is correct three hours after
    a demotion. Three hours is too long: this file is the one thing here that reaches past a
    web page, and a follower reading it has no way to know a pair was taken off the list an
    hour ago. On 2026-09-23 the tennis band left Production and the feed went on naming 285
    of its open leads until the next run.

    Two holes, one fix. This runs BEFORE anything else in a tracker run, so a demotion
    committed since the last one takes effect immediately rather than at the end; and it runs
    again if build_feed throws, because the old file staying put is exactly the failure that
    would otherwise go unnoticed -- the run prints a warning and the stale feed keeps being
    served.

    It reads the file and the stage registry only. No ledger, no network, nothing that can
    fail in a way that leaves a demoted pair published.
    """
    path = path or FEED
    try:
        with open(path) as f:
            blob = json.load(f)
    except (OSError, ValueError):
        return 0
    live = set(production_pairs(st if st is not None else T.load_stages()))
    leads = blob.get("leads") or {}
    gone = [i for i, l in leads.items() if l.get("pair") not in live]
    stale_pairs = [k for k in (blob.get("pairs") or {}) if k not in live]
    if not gone and not stale_pairs:
        return 0
    for i in gone:
        del leads[i]
    for k in stale_pairs:
        del blob["pairs"][k]
    blob["pruned_at"] = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    save_feed(blob, path)
    return len(gone)


# A lead is only worth publishing if a follower has time to act on it. The follower
# skips anything inside LATE_MIN of kickoff, so a lead FIRST published that close is
# a lead nobody can follow: its timing remains on the lead. Unaddressed incidents
# are red on Production and an item on the Control Center. TARGET_MIN is what the feed aims
# for; a lead under it but over LATE_MIN is counted, not flagged.
LATE_MIN = 30
TARGET_MIN = 60
# Leave time for feed publication and the follower's ten-minute polling cycle.
FIRST_PUBLISH_MIN = LATE_MIN + 15
# A pair whose own rule reads the price 15 to 40 minutes before the tip (nba_qlines' 2H control) can never be 45 minutes ahead, so it has its own pair
# of numbers: (the follower's cutoff for that pair, the least time left at first publication). The follower repo carries the same cutoff per pair
# (min_minutes_by_pair). Every other pair keeps LATE_MIN and FIRST_PUBLISH_MIN.
import nba_qlines_production as _NQP
import nba_qlines_1h_production as _N1H
import nba_qlines_2h_under_production as _N2U
import nba_qlines_2h_under_cushion_production as _N2UC
import nba_qlines_2h_under_value_production as _N2UV
import nba_qlines_2h_over_value_production as _N2OV
import nba_qlines_fade_4q_production as _NF4
import nba_qlines_fade_1q_value_production as _NF1
import nba_spotter_reb_production as _NSR
import btts_arg_production as _BAP
TIMING_BY_PAIR = {_NQP.PAIR: (8, 12), _N1H.PAIR: (8, 12), _N2U.PAIR: (8, 12), _N2UC.PAIR: (8, 12), _N2UV.PAIR: (8, 12), _N2OV.PAIR: (8, 12), _NF4.PAIR: (8, 12), _NF1.PAIR: (8, 12), _NSR.PAIR: (8, 12), _BAP.PAIR: (8, 12)}      # the BTTS entry is made 20 to 90 minutes before kickoff: the usual 45-minute lead floor would drop most of them


def late_min(pair):
    return TIMING_BY_PAIR.get(pair, (LATE_MIN, FIRST_PUBLISH_MIN))[0]


def first_publish_min(pair):
    return TIMING_BY_PAIR.get(pair, (LATE_MIN, FIRST_PUBLISH_MIN))[1]
# First successful feed published with the preventative cutoff (PR #143).
LATE_PUBLICATION_RESOLVED_BEFORE = "2026-10-15T05:16:01+00:00"


def _published_at(lead_id, previous, logged, built):
    """When this lead first reached the feed.

    The previous feed's stamp when it has one. A lead the feed has published before (remembered in the `_published.json` sidecar) keeps that
    first time even if it dropped out of the feed and came back. A lead that was in the previous feed
    without a stamp (written before the stamp existed) takes its bet's logged time,
    which is when the run that published it began. A lead absent from a previous feed
    is new: this build. With no previous feed at all (a test, a first run) the logged
    time is the best evidence there is."""
    remembered = ((previous or {}).get("published_memory") or {}).get(lead_id) or {}
    if previous is not None:
        prev = (previous.get("leads") or {}).get(lead_id)
        if prev is None:
            return str(remembered["published_at"]) if remembered.get("published_at") else built
        if prev.get("published_at"):
            return str(prev["published_at"])
    if remembered.get("published_at"):
        return str(remembered["published_at"])
    return logged or built


def stamp_timing(leads, previous, logged_at, built):
    """Stamp published_at, published_min_before_kickoff and published_late on each lead.

    Only a lead first published while still pending is timed: one that reached the feed
    after its kickoff (a pair moved into Production with settled bets behind it) was
    never on offer, so it is neither early nor late."""
    for lid, lead in leads.items():
        at = _published_at(lid, previous, (logged_at.get(lid) or ("",))[0] or None, built)
        lead["published_at"] = at
        pub, ko = _one_instant(at), _one_instant(lead.get("kickoff"))
        if pub is None or ko is None or ko <= pub:
            lead["published_min_before_kickoff"] = None
            lead["published_late"] = False
            continue
        minutes = int((ko - pub).total_seconds() // 60)
        lead["published_min_before_kickoff"] = minutes
        lead["published_late"] = minutes < late_min(lead.get("pair"))


def late_issue_active(lead):
    """Pre-cutoff incidents were addressed by the publication guard; keep the audit.

    Unknown publication times and any recurrence after deployment still need attention.
    """
    if not lead.get("published_late"):
        return False
    at = _one_instant(lead.get("published_at"))
    resolved = _one_instant(LATE_PUBLICATION_RESOLVED_BEFORE)
    return at is None or at >= resolved


def pair_timing(leads, key):
    """{timed, under_target, late: [...]} for one pair's leads in the feed."""
    mine = [l for l in leads.values() if l.get("pair") == key
            and l.get("published_min_before_kickoff") is not None]
    late = sorted((l for l in mine if l.get("published_late")), key=lambda l: str(l.get("kickoff")))
    return {"timed": len(mine),
            "under_target": sum(1 for l in mine if l["published_min_before_kickoff"] < TARGET_MIN),
            "late": [{"id": l["id"], "match": l.get("match"), "headline": l.get("headline"),
                      "kickoff": l.get("kickoff"),
                      "minutes": l["published_min_before_kickoff"],
                      "addressed": not late_issue_active(l)} for l in late]}


def timing_problem(timing):
    """One sentence when a pair published a lead too close to kickoff to act on, else None."""
    late = [item for item in ((timing or {}).get("late") or []) if not item.get("addressed")]
    if not late:
        return None
    first = late[-1]
    more = f" (+{len(late) - 1} more)" if len(late) > 1 else ""
    return (f"published late — too close to kickoff to act on: {first['match']} · "
            f"{first['headline']}, {first['minutes']} min before kickoff{more}")


def withhold_new_late_leads(leads, previous, now):
    """Keep new, unworkable picks out of Production; retain their audit trail.

    Use this build's clock, never the paper log's clock: an old paper pick may
    only just have become routeable or entered Production. Existing published
    leads keep their identity and timing. A withheld pick cannot reappear as a
    settled Production lead on the next run.
    """
    previous = previous or {}
    cut = now - datetime.timedelta(days=KEEP_SETTLED_DAYS)
    held = {lid: item for lid, item in (previous.get("publication_withheld") or {}).items()
            if (_one_instant(item.get("kickoff")) or cut) >= cut}
    published = previous.get("leads") or {}
    for lid, lead in list(leads.items()):
        ko = _one_instant(lead.get("kickoff"))
        if lid not in published and lead.get("status") == "pending" and (
                ko is None or (ko - now).total_seconds() < first_publish_min(lead.get("pair")) * 60):
            held.setdefault(lid, {k: lead.get(k) for k in
                                  ("id", "pair", "match", "headline", "kickoff")})
            held[lid].setdefault("withheld_at", now.replace(microsecond=0).isoformat())
            held[lid]["reason"] = f"less than {first_publish_min(lead.get('pair'))} minutes left at first publication"
        if lid in held and lid not in published:
            del leads[lid]
    return held


def build_feed(d, st, now=None, kalshi=None, previous=None):
    """The Production feed as a dict. Pure: `d` is the Sandbox ledger, `st` the stage
    registry, `kalshi` the tracker's live Kalshi lookups (see kalshi_route), or None,
    `previous` the feed this one replaces (for each lead's first publication time)."""
    live_clock = now is None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    built = now.replace(microsecond=0).isoformat()
    # A removed lane never reaches the feed, even if a stage file still names it.
    # Hiding the page is not enough: this file is what a follower reads.
    pairs = {}
    for key, pair in production_pairs(st).items():
        source, _, sport = str(key).partition("|")
        if S.lane_removed(source, sport):
            continue
        pairs[key] = pair
    leads, skipped, unverified, logged_at = {}, 0, 0, {}
    routing = {key: dict(leads=0, routed=0, unrouted=0, unlisted=0, unverified=0, why=[])
               for key in pairs}
    for key, pair in pairs.items():
        source, sport = key.split("|", 1)
        for q in T.all_bets(d):
            if S.lane_removed(q.get("source"), q.get("sport")):
                continue
            # The pair key is the whole match. team1_form_l5|soccer_team1_intl is
            # its own pair; a _cup sport, or any other suffix, does not satisfy it.
            if q["source"] != source or q["sport"] != sport or not q.get("bet"):
                continue
            try:
                ko = _kickoff(q)
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
            if ko is None:
                continue
            # Published on the CONTEST, not on when the bet was written down. A pair moved
            # into Production has usually logged the next few days' fixtures already — under
            # a "logged since entry" rule those matches were never published at all, and the
            # lane sat silent for a day for no reason. What matters is that the pair was in
            # Production when the match was played.
            if ko.isoformat() < entered_at(pair):
                continue
            if q["status"] == "open" and ko <= now:
                continue                              # started: nothing left to act on
            if q["status"] != "open" and ko < now - datetime.timedelta(days=KEEP_SETTLED_DAYS):
                continue
            if not T.placeable(q):
                skipped += 1
                routing[key]["unlisted"] += 1
                continue
            if not start_verified(q):
                unverified += 1
                routing[key]["unverified"] += 1
                continue
            lead = lead_from_quote(q, key, built, kalshi=kalshi)
            leads[lead["id"]] = lead
            logged_at[lead["id"]] = (str(q.get("logged") or ""), float(q.get("price") or 1.0))
    _one_rung_per_close(leads, logged_at)
    corners_selections = _one_corners_per_match(leads, logged_at, previous)
    # Routing can fetch remote data. Check the clock after those lookups too.
    if live_clock:
        now = datetime.datetime.now(datetime.timezone.utc)
        built = now.replace(microsecond=0).isoformat()
        for lead in leads.values():
            if lead.get("status") == "pending":
                lead["last_seen_at"] = built
    publication_withheld = withhold_new_late_leads(leads, previous, now)
    late_leads = {}
    for lead in leads.values():
        r = routing.get(lead["pair"])
        if r is None:
            continue
        r["leads"] += 1
        if route_ok(lead.get("route")):
            r["routed"] += 1
        else:
            r["unrouted"] += 1
            why = lead.get("unroutable") or "no route"
            if why not in r["why"]:
                r["why"].append(why)
    for r in routing.values():
        r["problem"] = routing_problem(r)
    stamp_timing(leads, previous, logged_at, built)
    late_leads = late_set(dict(leads=leads, late_leads=(previous or {}).get("late_leads")))
    return {
        "updated_at": built, "board_built_at": built, "stage": "production",
        # The Sandbox's own record for each pair since it entered Production, counted on
        # kickoff — the same contest the leads use — at the logged price, so a follower's
        # real fills can be compared with it.
        "pairs": {k: dict({"ready_at": p.get("ready_at"), "promoted_at": p.get("promoted_at"),
                           "entered_at": entered_at(p), "route": route_label(p),
                           "by_hand": p.get("by_hand")},
                          **_sandbox_record(d, k, entered_at(p), late=late_leads),
                          routing=routing[k], timing=pair_timing(leads, k))
                  for k, p in pairs.items()},
        "leads": leads, "corners_selections": corners_selections,
        "publication_withheld": publication_withheld, "late_publication_skipped": len(publication_withheld),
        "first_publish_min": FIRST_PUBLISH_MIN, "unlisted_skipped": skipped, "unverified_kickoff_skipped": unverified,
    }


def route_ok(route):
    """Does this route name something a follower can act on? A single contract needs its
    venue and market; a basket needs its collection and every leg's market."""
    if not isinstance(route, dict) or not route.get("venue"):
        return False
    if route.get("instrument") == "combo":
        legs = route.get("legs") or []
        return bool(route.get("mve_collection_ticker") and legs
                    and all(isinstance(l, dict) and l.get("market") for l in legs))
    return bool(route.get("market"))


def routing_problem(r):
    """One sentence when a Production pair cannot be followed, else None.

    Two ways: leads were published without a route, or the pair bet since it entered
    Production and none of those bets could be published at all."""
    if r.get("unrouted"):
        return (f"{r['unrouted']} of {r['leads']} lead{'s' if r['leads'] != 1 else ''} "
                f"carry no tradeable route ({'; '.join(r.get('why') or ['no route'])})")
    held = int(r.get("unlisted") or 0) + int(r.get("unverified") or 0)
    if not r.get("leads") and held:
        parts = []
        if r.get("unverified"):
            parts.append(f"{r['unverified']} held for an unverified start")
        if r.get("unlisted"):
            parts.append(f"{r['unlisted']} not a market the feed can name")
        return (f"{held} bet{'s' if held != 1 else ''} in the window, none published: "
                + ", ".join(parts))
    return None


def _one_corners_per_match(leads, logged_at, previous=None):
    """Lock one upcoming total/team corners selection; retain settled history.

    Carry locks separately from the rolling leads: a temporarily missing lead
    must not let a later refresh substitute another threshold. Legacy duplicates
    choose the first published/logged id; historical settled rows stay untouched.
    """
    locks = dict((previous or {}).get("corners_selections") or {})
    groups = {}
    for lid, lead in {**((previous or {}).get("leads") or {}), **leads}.items():
        if not str((lead.get("bet") or {}).get("kind") or "").startswith("corners_"):
            continue
        key = S.corners_fixture_key(lead)
        if key:
            old = ((previous or {}).get("leads") or {}).get(lid)
            at = (old or {}).get("published_at") or lead.get("published_at") or (logged_at.get(lid) or ("",))[0]
            groups.setdefault(key, []).append((old is None, str(at), lid))
    for key, entries in groups.items():
        locks.setdefault(key, min(entries)[2])
    for lid, lead in list(leads.items()):
        if (not str((lead.get("bet") or {}).get("kind") or "").startswith("corners_")
                or lead.get("status") != "pending"):
            continue
        key = S.corners_fixture_key(lead)
        if key is None or locks.get(key) != lid:
            del leads[lid]
    return locks


def _one_rung_per_close(leads, logged_at):
    """Keep one ladder lead per pair, series and close: the rung the rule logged first.

    The Sandbox rule already takes one rung per coin or commodity per close
    (one_per_coin_close), so this is a guard, not a selection: should two rungs of one
    ladder ever reach the ledger for one close, the feed still names one bet, because
    the rungs are nested and two of them is one bet counted twice. The first logged
    wins, the lowest price on a tie, which is the rule's own choice. `logged_at` is
    {lead id: (logged stamp, price)} from the quotes the leads were built from.
    """
    seen = {}
    for lead_id, lead in list(leads.items()):
        if lead.get("sport") not in T.LADDER_SPORTS:
            continue
        series = str((lead.get("route") or {}).get("market") or lead_id).split("-")[0]
        key = (lead.get("pair"), series, lead.get("kickoff"))
        rank = logged_at.get(lead_id) or ("", float(lead.get("price_at_log") or 1.0))
        kept = seen.get(key)
        if kept is None:
            seen[key] = (rank, lead_id)
        elif rank < kept[0]:
            del leads[kept[1]]
            seen[key] = (rank, lead_id)
        else:
            del leads[lead_id]


def save_feed(blob, path=None):
    """Replace the published feed, or leave the previous file untouched.

    production_leads.json is what the site serves. A crash mid-write must not
    truncate it to empty for the next reader.
    """
    path = path or FEED
    T.atomic_write_json(path, blob, prefix=".feed-")
    late = late_set(dict(blob, late_leads=load_feed(path).get("late_leads")))
    if late:
        T.atomic_write_json(late_path(path), late, prefix=".late-")
    memory = published_set(dict(blob, published_memory=load_feed(path).get("published_memory")))
    if memory:
        T.atomic_write_json(published_path(path), memory, prefix=".published-")


def feed_age_min(path=None, now=None):
    """Minutes since the feed file's updated_at, or None when it is missing or unreadable."""
    try:
        at = datetime.datetime.fromisoformat(str(load_feed(path).get("updated_at")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return (now - at).total_seconds() / 60


HEARTBEAT_SKIP_MIN = 20          # a --heartbeat run leaves a feed restamped less than this long ago alone


def load_feed(path=None):
    try:
        with open(path or FEED) as f:
            blob = json.load(f)
    except (OSError, ValueError):
        return {"leads": {}, "pairs": {}}
    try:
        with open(late_path(path)) as f:
            late = json.load(f)
        if isinstance(late, dict) and late:
            blob["late_leads"] = late          # in memory only: save_feed never writes it into the feed
    except (OSError, ValueError):
        pass
    try:
        with open(published_path(path)) as f:
            memory = json.load(f)
        if isinstance(memory, dict) and memory:
            blob["published_memory"] = memory      # in memory only, like late_leads
    except (OSError, ValueError):
        pass
    return blob


def _day_label(day, today):
    """'Today · Oct 7', 'Tomorrow · Oct 8', or 'Oct 9' for a kickoff date.

    The same month-day form the rest of the site prints, with a word for
    today and tomorrow only.
    """
    delta = (day - today).days
    text = f"{fmt._MONTHS[day.month - 1]} {day.day}"
    if delta == 0:
        return f"Today · {text}"
    if delta == 1:
        return f"Tomorrow · {text}"
    return text


EARLY_N = 10      # under this many settled bets an ROI is shown grey and marked too early
# THE EARLY STATE (2026-10-08). A pair moved by hand on or after this date, with fewer than
# EARLY_N settled bets since its move, is badged "Early · N bets" wherever it is shown as
# a Production pair: the Production pairs table, its sport page's Rules table, and the
# home rule cards. The badge is a fact about the SAMPLE, not the rule -- six rules were
# moved that day on records of 0 to 10 bets, and a reader should see that before reading a
# ROI that the page already greys under EARLY_N. The badge drops on its own at EARLY_N.
# Pairs moved before this date are not badged: the state did not exist when they were
# listed, and four of the five would otherwise acquire one on the day it was introduced.
EARLY_STATE_SINCE = "2026-10-08"


def early_label(n):
    """'Early · 3 bets' for a since-Production settled count under EARLY_N, else None."""
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        return None
    if n >= EARLY_N:
        return None
    return f"Early · {n} bet{'' if n == 1 else 's'}"


def early_state(pair, n_since):
    """The Early badge text for a Production pair, or None.

    `pair` is the stage record (by_hand is the move date), `n_since` its settled bets
    since the move. A pair moved before EARLY_STATE_SINCE is never badged.
    """
    if not pair or pair.get("stage") != "production":
        return None
    moved = _early_from(pair)
    if not moved or moved < EARLY_STATE_SINCE:
        return None
    return early_label(n_since)


def _early_from(pair):
    """The date the Early count starts from: the by-hand move, or a reset after entry.

    A pair whose Production record was reset is early again from the reset: its
    since-Production count restarted, and the badge is a fact about that sample.
    """
    moved = str(pair.get("by_hand") or "")[:10]
    reset = str(reset_after_entry(pair) or "")[:10]
    return reset if reset > moved else moved


def early_badge(d, key, pair):
    """The Early badge for one Production pair, read off the ledger. None when not early.

    Settled bets are counted the way the Production page counts them: on contests that
    kicked off at or after the pair entered (the same window as its Since-Production
    record), wins and losses only.
    """
    if not pair or pair.get("stage") != "production":
        return None
    moved = _early_from(pair)
    if not moved or moved < EARLY_STATE_SINCE:
        return None            # before the record is read: an old pair costs nothing
    if entered_at(pair) is None:
        return early_label(0)
    return early_state(pair, _assess_since_kickoff(d, key, pair)["n"])


def early_html(text):
    """The badge as the pages print it, or an empty string."""
    return f' <span class="sig w early">{esc(text)}</span>' if text else ""


def _tone(x, n, digits=1):
    """Colour class for a percent, following the displayed digits.

    No sample, or a value that rounds to 0 at `digits`, is neutral. -0.04%
    shown as 0.0% is mut, not neg.
    """
    if not n or x is None:
        return "mut"
    return fmt.tone(x, spec=f".{digits}f", scale=100)


# Shown when a kickoff cannot be parsed or converted. The row stays on the page.
PLACEHOLDER_DATE = "—"


def _chicago_day(value):
    """America/Chicago calendar date, or None if the instant cannot be converted.

    fmt.chicago uses zoneinfo, so CDT and CST both apply. OverflowError is a
    real outcome for an out-of-range timestamp, not a bad string.
    """
    try:
        return fmt.chicago(value).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _ct_date(kickoff):
    """YYYY-MM-DD of the kickoff on the Chicago calendar."""
    day = _chicago_day(kickoff)
    return day.isoformat() if day is not None else PLACEHOLDER_DATE


def _ct_clock(kickoff):
    """The kickoff clock in CT."""
    try:
        return fmt.clock(kickoff)
    except (ValueError, TypeError, OverflowError, OSError):
        return PLACEHOLDER_DATE


def _ct_when(kickoff):
    try:
        return fmt.when(kickoff)
    except (ValueError, TypeError, OverflowError, OSError):
        return PLACEHOLDER_DATE


_BAD_KICKOFF = set()
_KICKOFF_UNKNOWN = "kickoff unknown"


def _clip_shown(value, limit=80):
    """A log-safe slice of a raw kickoff. Newlines would break a workflow command."""
    if not isinstance(value, str):
        value = repr(value)
    value = value.replace("\r", " ").replace("\n", " ")
    if len(value) <= limit:
        return value
    return value[:limit] + "…"


# A Production pair is GREEN or RED. Green means everything it has logged lately reached
# the feed and it is still publishing. Red means a fault, and a fault here is the dangerous
# kind: it is SILENT. A bet the feed cannot express is simply dropped -- no error, no row, no
# trace on the page -- which is how mma_fav_band ran for weeks with seven of twenty-one bets
# unreachable and cricket with nineteen of thirty, both unnoticed until someone went looking.
#
# Red fires on three faults, each of which would otherwise pass unseen:
#   dropped  a bet logged inside HEALTH_WINDOW_DAYS that placeable() refuses. The pair had an
#            opinion and nothing downstream could act on it.
#   dark     no leads in the feed AND nothing logged in the window. Not merely quiet: quiet
#            with nothing to show for it.
#   unwired  the pair is listed in Production but missing from the feed's own pairs map, so
#            the two halves disagree about what is live.
#   no route the feed's own routing count says the pair cannot be followed: a lead went out
#            with no market a follower can buy, or every bet in the window was held back
#            (routing_problem). Nothing in Production is observation only.
#   late     a lead was first published inside LATE_MIN of its kickoff (timing_problem):
#            the follower skips anything that close, so nobody could act on it.
# A pair that is merely WAITING -- publishing leads, declining on price, between fixtures --
# is green. A light that cries wolf is a light that gets ignored, so quiet alone is not a
# fault; the Since-Production cell already says how quiet.
HEALTH_WINDOW_DAYS = 7


def pair_health(key, bets, lead_count, feed_pairs, now=None, window_days=HEALTH_WINDOW_DAYS,
                routing=None, timing=None, own_feed=False):
    """(state, reason) for one Production pair: "ok" or "bad", and why.

    `bets` is every bet the pair has logged, `lead_count` how many leads it has in the feed,
    `feed_pairs` the feed's own pairs map. Pure: it takes what it needs rather than reading
    files, so the faults can be tested without a ledger.
    """
    now = now or datetime.datetime.now(datetime.timezone.utc)
    cut = (now - datetime.timedelta(days=window_days)).isoformat()
    if feed_pairs is not None and key not in feed_pairs:
        return "bad", "listed in Production but missing from the feed"
    recent = [q for q in bets if str(q.get("logged") or "") >= cut]
    # An own-state pair (the follower trades it from its own state and feed, production_live.OWN_PAIRS) is not judged by the standard claim feed (2026-11-28).
    dropped = [] if own_feed else [q for q in recent if not T.placeable(q)]
    if dropped:
        return "bad", (f"{len(dropped)} of {len(recent)} recent bets cannot be published "
                       f"— the feed drops them silently")
    problem = (routing or {}).get("problem") if isinstance(routing, dict) else None
    if problem:
        return "bad", f"not tradeable: {problem}"
    late = timing_problem(timing) if isinstance(timing, dict) else None
    if late:
        return "bad", late
    if not lead_count and not recent:
        if not T.inactivity_demotes(key.split("|", 1)[-1]):
            return "ok", "waiting for qualifying fixtures"
        return "bad", f"no leads and nothing logged in {window_days}d"
    return "ok", ("publishing" if lead_count else "nothing to publish yet")


def _days_since(when, now=None):
    """Whole days from `when` to now, or None when `when` is unreadable.

    Used only to say how long a Production pair has gone without logging a bet.
    """
    if not when:
        return None
    try:
        t = datetime.datetime.fromisoformat(str(when).replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=datetime.timezone.utc)
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return max(0, int((now - t).total_seconds() // 86400))


def _kickoff_known(lead):
    """True when the kickoff parses. A naive timestamp is UTC, via fmt.chicago."""
    raw = lead.get("kickoff")
    if not isinstance(raw, str) or not raw:
        return False
    try:
        fmt.chicago(raw)
    except (TypeError, ValueError, OverflowError, OSError):
        return False
    return True


def _kickoff_key(lead):
    """Order a lead by its kickoff text. Every unreadable kickoff sorts last.

    A readable kickoff is the raw string under a shared prefix, so a feed of
    real timestamps sorts exactly as it did when the key was the raw field.
    None, a missing key, and a garbage string share one key.
    """
    raw = lead.get("kickoff")
    if isinstance(raw, str) and _kickoff_known(lead):
        return (0, raw)
    return (1, "")


def _note_kickoff(lead):
    """Warn once when a lead's kickoff is missing or will not parse.

    The lead stays on the page, labeled kickoff unknown. It is not a lead
    still to come and it does not set the next-lead tile.
    """
    missing = "kickoff" not in lead
    raw = None if missing else lead.get("kickoff")
    if _kickoff_known(lead):
        return
    shown = "missing" if missing else ("None" if raw is None else _clip_shown(raw))
    token = (lead.get("id") or lead.get("match"), shown)
    if token in _BAD_KICKOFF:
        return
    _BAD_KICKOFF.add(token)
    print(f"::warning::lead {lead.get('match')!r} has unreadable kickoff ({shown}); "
          f"shown as kickoff unknown", file=sys.stderr)


def _pending_to_come(lead, now_str):
    """A pending lead still to show. An unreadable kickoff is not in the past."""
    if lead["status"] != "pending":
        return False
    if not _kickoff_known(lead):
        return True
    return lead.get("kickoff") >= now_str


def _rows_since(d, source, sport, since):
    """One pair's rows with a kickoff at or after `since`: its bets from the ledger AND the archive (2026-12-23: the tracker
    archives a bet after 45 days, and the note and the gap list must not lose it), then its price-only rows from the ledger."""
    out = []
    for q in T.bet_rows(d) + [q for q in d["quotes"] if not q.get("bet")]:
        if q.get("source") != source or q.get("sport") != sport:
            continue
        ko = _kickoff(q)
        if ko is not None and since is not None and ko.isoformat() >= since:
            out.append(q)
    return out


def _without_weather(d):
    """Page copy. Stored quotes stay in the ledger file."""
    if not d:
        return d
    out = dict(d)
    if d.get("quotes"):
        out["quotes"] = [q for q in d["quotes"] if not S.removed_row(q)]
    if d.get("_archive"):
        out["_archive"] = [q for q in d["_archive"] if not S.removed_row(q)]
    return out


def _weather_pair(key):
    source, _, sport = str(key).partition("|")
    return S.lane_removed(source, sport)


def _coming_up_count(n_leads, n_days):
    """'3 leads over 2 days', or a plain 'nothing scheduled' instead of '0 leads over 0 days'."""
    if not n_leads:
        return "nothing scheduled"
    return (f"{n_leads} lead{'s' if n_leads != 1 else ''} over "
            f"{n_days} day{'s' if n_days != 1 else ''}")


def _held_count(held):
    return "nothing held back" if not held else str(held)


def _held_note(held, blob):
    unlisted = blob.get("unlisted_skipped", 0)
    unverified = blob.get("unverified_kickoff_skipped", 0)
    late = blob.get("late_publication_skipped", 0)
    if not held:
        return ('<div class="note">Every bet these pairs logged was published. A bet is held '
                'back only when it cannot be expressed as a standard market, or when its '
                f'start time is not yet verified, or it first qualifies with fewer than {FIRST_PUBLISH_MIN} '
                'minutes remaining.</div>')
    return (f'<div class="note">{held} bet{"s" if held != 1 else ""} from these pairs '
            f'{"were" if held != 1 else "was"} not published: {unlisted} cannot be expressed '
            f'as a standard market, and {unverified} {"are" if unverified != 1 else "is"} '
            f'waiting for a verified start time; {late} first qualified too close to the start. '
            f'New leads need at least {FIRST_PUBLISH_MIN} minutes remaining. Previously published '
            f'leads keep their original timing.</div>')


# The sport sections of the pairs table, in this order; a sport the ledger adds
# later lands after these, alphabetically. A sport with no pair is not drawn.
# Sports with no registry label print a readable name, never the raw id (2026-12-06).
READABLE_SPORT = {"nba_2h": "NBA · 2H over", "nba_1h": "NBA · 1H under", "nba_2hu": "NBA · 2H under", "nba_4qu": "NBA · 4Q under", "nba_1qu": "NBA · 1Q under", "nba_reb": "NBA · Spotter · rebounds", "gas_week": "Commodities · AAA gas weekly"}
SPORT_ORDER = ("Soccer", "Cricket", "Tennis", "Crypto", "Commodities")
# Coming up shows leads inside this many hours by default; later days fold.
SOON_H = 24
# Recently settled shows this many days by default; older rows fold.
RECENT_DAYS = 7


def _after_pull(lead, today=None):
    """True for a lead of a pair that left Production, dated on or after the day it left (sandbox_track.PAIR_REMOVALS): the feed may still hold
    it, but no bet was placed, so it is not a Production result (2026-12-06). Leads from before the pull stay as the pair's Production history."""
    rm = T.PAIR_REMOVALS.get(lead.get("pair") or "")
    if not rm or lead.get("pair") in T.PAIR_OVERRIDES:
        return False
    cut = str(rm.get("removed_on") or "9999")
    if today and str(today)[:10] < cut:                  # a page built as of a day before the pull still lists the pair
        return False
    return str(lead.get("kickoff") or lead.get("date") or "")[:10] >= cut


def sport_group(sport):
    if sport == "econ_daily":
        return "Econ Daily"
    if sport == "finance_daily":
        return "Finance Daily"
    """The sport a pair belongs to, from its registered label: 'Soccer · Over 1.5' is
    Soccer, 'Commodities · Favourite band' is Commodities. A lane not in the registry
    is its own group under its key, so a new lane cannot fall out of the page."""
    label = str(S.SPORTS.get(sport) or READABLE_SPORT.get(sport, sport) or sport)
    return label.split(" · ")[0].strip() or str(sport)


def sport_key(group):
    """The data-sport token a chip and a row share: 'Polymarket US' -> 'polymarket-us'."""
    return re.sub(r"[^a-z0-9]+", "-", str(group).lower()).strip("-")


def ordered_groups(groups):
    """SPORT_ORDER first, then anything else by name."""
    rank = {name: i for i, name in enumerate(SPORT_ORDER)}
    return sorted(set(groups), key=lambda g: (rank.get(g, len(rank)), g))


def _group_record(lives):
    """One record across a sport's pairs since Production: wins, losses, no-results
    and the ROI after fees over every stake (flat stakes, so the n-weighted mean)."""
    n = sum(int(l.get("n") or 0) for l in lives)
    n_price = sum(int(l.get("n_price") or 0) for l in lives)
    won = sum(int(l.get("won") or 0) for l in lives)
    stakes = sum(int(l.get("n") or 0) + int(l.get("n_price") or 0) for l in lives)
    roi = (sum((l.get("roi_fee") or 0) * (int(l.get("n") or 0) + int(l.get("n_price") or 0))
               for l in lives) / stakes) if stakes else None
    return dict(n=n, won=won, n_price=n_price, roi_fee=roi, flat=sum(int(l.get("flat") or 0) for l in lives), wfl=any(l.get("wfl") for l in lives))


def sport_chips(groups):
    """All · the sports present, as the home page's filter pills. All starts pressed."""
    parts = ['<button type="button" data-sport="all" aria-pressed="true">All</button>']
    for g in ordered_groups(groups):
        parts.append(f'<button type="button" data-sport="{esc(sport_key(g))}" '
                     f'aria-pressed="false">{esc(g)}</button>')
    return ('<nav class="sports sport-filter prod-filter" aria-label="Sport filter" '
            'data-controls="coming-up recent">' + "".join(parts) + "</nav>")


def record_unavailable(pair_key, exc):
    """'record unavailable: ExceptionType: short reason' for one pair, and a GitHub
    ::warning:: naming it. A page builder calls this when one pair's record raised, so that
    pair's row says why and every other row still builds."""
    reason = " ".join(str(exc).split())
    if len(reason) > 160:
        reason = reason[:157] + "..."
    note = f"record unavailable: {type(exc).__name__}" + (f": {reason}" if reason else "")
    print(f"::warning title=Record unavailable::{pair_key}: {note}", flush=True)
    return note


def _feed_from(leads):
    """{pair: earliest kickoff the feed still holds}, so older paper bets are not blamed on the feed."""
    out = {}
    for l in leads:
        ko = l.get("kickoff")
        if l.get("pair") and ko and (l["pair"] not in out or str(ko) < out[l["pair"]]):
            out[l["pair"]] = str(ko)
    return out


def unavailable_row(key, label, sport_label, note):
    """The Production table row for a pair whose record could not be read."""
    return (f'<tr class="unavailable" data-pair="{esc(key)}"><td><b>{esc(label)}</b>'
            f'<div class="sm mut">{esc(sport_label)}</div></td>'
            f'<td colspan="8" class="neg">{esc(note)}</td></tr>')


def _bucket_priority_html(group, nba_wm):
    """The Bucket Priority note (nba_wm_bucket_priority) under the NBA win margin block, once version 4 is the record or a row has been ceded."""
    if not nba_wm or group != sport_group("nba_wm"):
        return ""
    v3, v4 = nba_wm.get("v3"), nba_wm.get("v4")
    if not ((v4 or {}).get("since") or (v3 or {}).get("ceded") or (v4 or {}).get("ceded") or (v3 or {}).get("kept") or (v4 or {}).get("kept")):
        return ""
    import nba_wm_bucket_priority
    return nba_wm_bucket_priority.note_html(v3, v4)


# 2026-11-29: ONE Production count for every page (Home tile, Production page, Sandbox tile). The Production page's overview is the
# source: lanes running (a live bet on record) + lanes waiting for a first bet. production.page() fills LAST_COUNT as it builds, and
# the build passes a copy to the Home and Sandbox pages it renders after it (count_tile(count=...)). A page built alone shows its own count.
LAST_COUNT = {}
LAST_LANES = {}                 # the same build's Production lanes, key -> dict(name, group, live record): the Sandbox index reads their LIVE numbers
COUNT_BASE = ("A Production lane is one rule placing live bets: a pair from the main feed (a rule on one sport) or a lane with its own feed. "
              "Running means it has a live bet on record; waiting means it is listed but has not bet yet.")
COUNT_NOTE = COUNT_BASE


def count_note(lanes=None):
    """The note under the Production count, built from the Production lanes this build lists (LAST_LANES), so it never names a lane that left
    (2026-12-23: it named the margin lanes after they were retired). With no lanes listed it is the generic sentence."""
    groups = []
    for lane in (LAST_LANES if lanes is None else lanes).values():
        g = str(lane.get("group") or "").strip()
        if g and g not in groups:
            groups.append(g)
    groups.sort()                       # the same words whatever order the build listed the lanes in
    return COUNT_BASE if not groups else f"{COUNT_BASE} In Production now: {', '.join(groups)}."


def count_of(overview):
    """dict(total, running, waiting) from PO.build()'s tiles."""
    t = (overview or {}).get("tiles") or {}
    running, waiting = int(t.get("n_running") or 0), int(t.get("n_waiting") or 0)
    return dict(total=running + waiting, running=running, waiting=waiting)


def count_label(c):
    """'14 running + 3 waiting for a first bet' (the waiting part only when there is one)."""
    return f'{c["running"]} running' + (f' + {c["waiting"]} waiting for a first bet' if c.get("waiting") else "")


def count_tile(fallback=None, count=None):
    """(value, sub-label) for an 'in Production' tile: `count` (the dict production_and_index() takes from the Production page it just built,
    passed explicitly so no page reads another build's state), else `fallback` with no sub-label."""
    if count:
        return count["total"], count_label(count)
    return fallback, None


def page(d, st, blob, style, now=None, daily=None, culture=None, soccer_rules=None, nba_value=None, soccer_team_rules=None, o35=None, nba_wm=None, top5_dip=None, arg_dip=None, challenger=None, gasweek=None, qlines=None):
    """public_site/production.html — shares the Sandbox stylesheet.

    Organised as the questions a visitor actually asks, in order: what is in Production and on
    what evidence, what is coming up and when, how the recent leads have landed, what was held
    back, and — folded away — how a pair gets here. Written for a public page: it describes
    published leads and the record behind them, never anything that acts on them.
    """
    now_dt = now or datetime.datetime.now(datetime.timezone.utc)
    today = _chicago_day(now_dt)
    if daily is not None:
        import daily_production
        d, st, blob = daily_production.page_inputs(d, st, blob, daily, now=now_dt)
    left_html = ""
    if culture is not None:
        # Trump mentions (mentions_rate), moved by hand 2026-10-20, publishes from the Culture
        # ledger through its own feed the same way (culture_production). Out of Production on
        # 2026-10-26: page_inputs adds nothing, and the Pairs section says when it left.
        import culture_production
        d, st, blob = culture_production.page_inputs(d, st, blob, culture, now=now_dt)
        if not culture_production.listed(now_dt):
            left_html = f'<p class="sm mut prod-left">{esc(culture_production.removed_note(culture))}</p>\n'

    if soccer_rules is not None:
        # The four soccer rules moved by hand 2026-10-21 (soccer_rules_production), from their
        # own ledgers: (soccer_rules_ledger, sa_o15_ledger).
        import soccer_rules_production
        d, st, blob = soccer_rules_production.page_inputs(d, st, blob, *soccer_rules, now=now_dt)
    if nba_value is not None:
        # The two NBA team-total value lanes moved by hand 2026-10-24 (nba_value_production), from
        # their own ledger (nba_value_ledger).
        import nba_value_production
        d, st, blob = nba_value_production.page_inputs(d, st, blob, nba_value, now=now_dt)
    if qlines is not None:
        # The NBA 2H over 100.5 control (nba_qlines_production), from the qlines ledger; nothing until its GO_LIVE.
        import nba_qlines_production
        d, st, blob = nba_qlines_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_1h_production
        d, st, blob = nba_qlines_1h_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_2h_under_production
        d, st, blob = nba_qlines_2h_under_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_2h_under_cushion_production
        d, st, blob = nba_qlines_2h_under_cushion_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_2h_under_value_production
        d, st, blob = nba_qlines_2h_under_value_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_2h_over_value_production
        d, st, blob = nba_qlines_2h_over_value_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_fade_4q_production
        d, st, blob = nba_qlines_fade_4q_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_qlines_fade_1q_value_production
        d, st, blob = nba_qlines_fade_1q_value_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import nba_spotter_reb_production
        d, st, blob = nba_spotter_reb_production.page_inputs(d, st, blob, qlines, now=now_dt)
        import btts_arg_production
        d, st, blob = btts_arg_production.page_inputs(d, st, blob, qlines, now=now_dt)
    if soccer_team_rules is not None:
        # Team-scoring rule T1, moved by hand 2026-10-24 (soccer_team_rules_production), from its
        # own ledger (data/soccer_team_rules_ledger.json).
        import soccer_team_rules_production
        d, st, blob = soccer_team_rules_production.page_inputs(d, st, blob, soccer_team_rules, now=now_dt)
    if nba_wm is not None:
        # The NBA win margin YES split and NO fade, live since 2026-11-03 (nba_wm_production): the paper lanes' version 2 is the record.
        import nba_wm_production
        d, st, blob = nba_wm_production.page_inputs(d, st, blob, nba_wm.get("chaos"), nba_wm.get("nofade"), now=now_dt, v3=nba_wm.get("v3"), v4=nba_wm.get("v4"))
    if o35 is not None:
        # Over 3.5 cheap NO, live since 2026-11-01 (o35_production): the Sandbox v3 ledger is its record,
        # data/production_o35_leads.json its upcoming list.
        import o35_production
        d, st, blob = o35_production.page_inputs(d, st, blob, o35, now=now_dt)
    if top5_dip is not None:
        # The top-5 goalless dip, live since 2026-11-05 (top5_dip_production): the paper record that follows the executor is its record.
        import top5_dip_production
        d, st, blob = top5_dip_production.page_inputs(d, st, blob, top5_dip, now=now_dt)
    if arg_dip is not None:
        # The Argentina goalless dip, live since 2026-11-08 (arg_dip_production): the paper record that follows the executor is its record.
        import arg_dip_production
        d, st, blob = arg_dip_production.page_inputs(d, st, blob, arg_dip, now=now_dt)
    if challenger is not None:
        # The Challenger underdog who has won here, live since 2026-11-20 (challenger_production): its own ledger is its paper record.
        import challenger_production
        d, st, blob = challenger_production.page_inputs(d, st, blob, challenger, now=now_dt)
    if gasweek is not None:
        # AAA gas weekly cheap NO, live since 2026-11-22 (gas_week_production): its own ledger is its paper record.
        import gas_week_production
        d, st, blob = gas_week_production.page_inputs(d, st, blob, gasweek, now=now_dt)
    # Headlines and the lead list use the page copy. The record on each card
    # is assessed on the unfiltered ledger, the same one the tracker reads,
    # so a hidden row cannot move a kept pair's numbers.
    raw = d
    d = _without_weather(d)
    pairs = {k: v for k, v in production_pairs(st).items() if not _weather_pair(k)}
    # The display name, with its scope where two Production rules share one name
    # ("Team scores 1+ form rule · Clubs" and "· Internationals"). The pair key and
    # the lead ids keep the plain label.
    name = lambda key: S.scoped_rule(*(key.split("|", 1) + [None])[:2]) if "|" in key else S.scoped_rule(key)
    # The market is worded for the side the pair backs (2026-11-06): soccer_u35 is the UNDER 3.5 market, so A7 and A2, which back its Yes (the
    # over), read "Over 3.5"; A6 backs the No of the over 2.5 market and reads "Under 2.5". The side is the pair's own, from its quotes.
    import sandbox_build as _B
    _sides = _B.pair_sides(d)
    _plain = lambda key: S.SPORTS.get(key.split("|")[1], "Econ Daily" if key.endswith("|econ_daily")
                                      else "Finance Daily" if key.endswith("|finance_daily")
                                      else S.OWN_LEDGER_SPORTS.get(key.split("|")[1], READABLE_SPORT.get(key.split("|")[1], key.split("|")[1])))
    sport_of = lambda key: (_B.side_words(key.split("|")[1], _sides.get(tuple(key.split("|", 1))), words=_plain(key))
                            if "|" in key and key.split("|")[1] in S.SPORTS else _plain(key))
    label = lambda key: f"{name(key)} · {sport_of(key)}"
    pct = lambda x: fmt.pct(x, digits=1, sign=True)
    tone = lambda x, n: _tone(x, n, digits=1)
    leads = [l for l in blob.get("leads", {}).values()
             if not S.removed_row(l) and not _weather_pair(l.get("pair") or "") and not _after_pull(l, now_dt.strftime('%Y-%m-%d'))]
    for lead in leads:
        _note_kickoff(lead)
    now_str = now_dt.strftime("%Y-%m-%dT%H:%MZ")
    pending = sorted((l for l in leads if _pending_to_come(l, now_str)), key=_kickoff_key)
    # Unreadable kickoffs sort last. They stay on the page and out of the
    # "still to come" count and the next-lead tile.
    upcoming = [l for l in pending if _kickoff_known(l)]
    unknown_up = [l for l in pending if not _kickoff_known(l)]
    landed = [l for l in leads if l["status"] in ("hit", "miss")]
    settled_known = sorted(
        (l for l in leads if l["status"] in ("hit", "miss", "price") and _kickoff_known(l)),
        key=lambda l: l["kickoff"], reverse=True)
    settled_unknown = [l for l in leads
                       if l["status"] in ("hit", "miss", "price") and not _kickoff_known(l)]

    # ---- the pairs, each with the evidence it was moved on and what it has done since ----
    live_blob = PL.load()
    # The S&P 500 opening sweep's live rows come from its own executor's public decisions (2026-11-29): an own-state lane like the dips.
    # Only into a live record that exists: a page built without one (a fixture) reads the ledger, and must keep doing so.
    _sw = PL.sp_sweep_rows() if live_blob else []
    if _sw and PL.SP_SWEEP_LANE not in (live_blob.get("lanes") or {}):
        live_blob = dict(live_blob, lanes=dict(live_blob.get("lanes") or {}, **{PL.SP_SWEEP_LANE: _sw}))
    # The pairs the follower runs from its own state files read their live trades (production_live.OWN_PAIRS); a pair that ended when its next
    # version started (NBA win margin version 2) is listed in an "Older versions" fold inside its sport's block, not as an active pair.
    v3_since = ((nba_wm or {}).get("v3") or {}).get("since")
    v4_since = ((nba_wm or {}).get("v4") or {}).get("since")
    older_keys = set()
    if nba_wm is not None:
        import nba_wm_production
        older_keys = nba_wm_production.older_pairs((nba_wm or {}).get("v3"), (nba_wm or {}).get("v4"))
    live_gap_rows, paper_bets, raised_rows, no_order_rows = [], {}, [], []
    overview_pairs = {}                  # the new top of the page (production_overview): each pair's name, paper record and notes
    own_items = {}
    cards = []
    n_early = 0
    # Each pair's row, its since-Production record and its leads to come, by sport.
    groups = {}
    for key, pair in sorted(pairs.items(), key=lambda kv: (sport_of(kv[0]), name(kv[0]))):
        source, sport = key.split("|", 1)
        try:
            raised_at = None
            pair_orig, pair = pair, fresh_view(key, pair)        # a raised stake starts a fresh record (the original window is kept for the fold)
            if pair is not pair_orig:
                raised_at = pair["since"]
            since = entered_at(pair)
            # The SAME window the Sandbox page reads (the pair's stage clock), so the two pages
            # never show two different records for one rule.
            whole = T.assess(raw, source, sport, since=T.record_since(pair_orig), venues=T.TRADEABLE_VENUES)
            live = _assess_since_kickoff(raw, key, pair, late=late_set(blob), tradeable=True)
            mine = [l for l in leads if l.get("pair") == key]
            to_come = sum(1 for l in mine if l in upcoming)
            clv = fmt.signed_cents(whole["clv"])
            # WHY the Since-Production record is empty, which "none yet" alone hid. Three pairs
            # read "— none yet" at once and they meant three different things: one had two bets
            # running and nothing settled, one had logged nothing in two days, and one cannot be
            # executed at all. A pair idling is a thing to act on; a pair waiting is not, and the
            # column has to tell them apart.
            # Same inclusive kickoff test as _assess_since_kickoff. Open and priced-out
            # rows never enter the settled record, and the note under it counts the contest.
            mine_since = _rows_since(raw, source, sport, since)
            open_since = sum(1 for q in mine_since if q.get("bet") and q.get("status") == "open")
            # PICKED BUT NOT BACKED is its own state, and the first version of this cell missed
            # it. team1_form_l5 on the internationals read "nothing in 2d" while it had picked
            # Spain to score at 0.99 and the Netherlands at 0.97 -- both refused by PRICE_CEIL,
            # which is the rule working, not idling. A lane declining on price has an opinion;
            # a lane seeing no board has none, and the column must not call them the same thing.
            priced_out = sum(1 for q in mine_since if not q.get("bet"))
            # REACHABLE: of this pair's bets, how many the feed could ever publish. A pair can be
            # promoted on a record only partly visible downstream -- cricket was moved on +142.8%
            # across 30 bets of which 11 were reachable, and those 11 return +270% while the other
            # 19 return +2.5%. Two lanes under one name. Nothing on this page said so, so it had
            # to be dug out. The gate still judges the whole record; this only shows the gap.
            # bet_rows, not all_bets. Two cases are counted once. An id in both the
            # live ledger and the archive, for example from a bad merge, keeps the
            # live row. An id repeated inside the archive, for example a doubled
            # archive file, keeps the first archive copy. save() writes the ledger
            # before the archive, so a crash between those writes leaves the row in
            # retired and not in the archive file. It does not leave a duplicate.
            # all_bets stays the raw list everywhere else (the feed, the day check,
            # the audit).
            all_bets = [q for q in T.bet_rows(raw)
                        if q.get("source") == source and q.get("sport") == sport and q.get("bet")]
            reach_n = len(all_bets) if key in PL.OWN_PAIRS else sum(1 for q in all_bets if T.placeable(q))     # an own-state pair reaches the follower by its own feed
            reach = (f"{reach_n} of {len(all_bets)}" if all_bets else "—")
            reach_tone = "" if not all_bets or reach_n == len(all_bets) else "neg"
            state, why = pair_health(key, all_bets, len(mine), (blob.get("pairs") or None),
                                     routing=((blob.get("pairs") or {}).get(key) or {}).get("routing"),
                                     timing=((blob.get("pairs") or {}).get(key) or {}).get("timing"), own_feed=key in PL.OWN_PAIRS)
            light = ("<b class=\"pos\">\u25cf</b>" if state == "ok" else "<b class=\"neg\">\u25cf</b>")
            idle_days = _days_since(since)
            if live["n"]:
                since_note = f"{live['n']} settled"
            elif open_since:
                since_note = f"{open_since} running"
            elif priced_out:
                since_note = f"{priced_out} priced out"
            elif idle_days is not None:
                since_note = f"nothing in {idle_days}d"
            else:
                since_note = "none yet"
            paper_bets[key] = [dict(id=q.get("id"), status=q.get("status"), price=q.get("price"), ko=(_kickoff(q).isoformat() if _kickoff(q) else None)) for q in mine_since if q.get("bet")]
            paper_since = live                       # the Sandbox grade of the same bets: it stays beside the live record in the gap list, not in Since Production
            own = PL.own_rows(live_blob, key, v3_since, v4_since)
            no_orders = False
            if own is not None:
                # Since Production is the follower's REAL record: each entry as a trade after fees (its sells plus the unsold remainder at
                # settlement), won = realised return above zero. The Sandbox record column beside it stays the paper one.
                summ = PL.own_summary(own, third="2.5x" if PL.OWN_PAIRS.get(key, (None, None))[1] == "v4" else "3x")
                live = PL.own_live(live, summ)
                live_rec, live_roi = "", ""
                own_items.setdefault(sport_group(sport), []).append((name(key) + (" (older version)" if key in older_keys else ""), summ))
                live_data = None
                since_note = f"{live['n']} settled" if live["n"] else (f"{summ['open']} running" if summ["open"] else since_note)
            elif key in PL.OWN_PAIRS:
                live_rec, live_roi, live_data = PL.cells(key, since, dict(roi=live["roi_fee"] if live["n"] else None), live_blob)     # an own-state pair whose lane is not in the file yet
            else:
                orders, block = PL.fill_window(live_blob, key, since)
                if orders is None:
                    live_rec, live_roi, live_data = "", "", None          # no live file yet: the paper record stays until one is published
                else:
                    # Since Production is the follower's own fills on this pair (2026-11-07): each order priced from the exchange's fills,
                    # counted from the pair's Production date or its stake raise. A pair with no order shows none, never the paper record.
                    rec = PL.record(orders)
                    live = PL.fill_live(live, rec)
                    live_rec, live_roi = PL.fill_fragment(rec), ""
                    live_data = dict(orders=orders, rec=rec, refused=(block or {}).get("refused") or {})
                    no_orders = not orders
                    since_note = f"{rec['won'] + rec['lost']} settled" if rec["won"] + rec["lost"] else ""
                    if no_orders:
                        no_order_rows.append((name(key), PL.no_orders_reason(key, live_data["refused"], len(mine))))
            early = early_state(pair, live["n"])
            overview_pairs[key] = dict(name=name(key), since=entered_at(pair_orig), market=sport_of(key), paper=whole, clv=(clv if whole.get("clv") is not None else None),
                                       rule=(S.SOURCES.get(source) or {}).get("note"), note=_overview_note(key, raised_at, v3_since, v4_since, older_keys))
            live_gap_rows.append((name(key) + (f" · since the raise on {datetime.date.fromisoformat(str(raised_at)[:10]):%b} {datetime.date.fromisoformat(str(raised_at)[:10]).day}" if raised_at else ""), key, paper_since["n"], paper_since["roi_fee"] if paper_since["n"] else None, live_data))
            if raised_at:
                old = _assess_since_kickoff(raw, key, pair_orig, late=late_set(blob), until=raised_at, tradeable=True)
                raised_rows.append((name(key), raised_at, old, PL.record(PL.window(((live_blob or {}).get("pairs") or {}).get(key, {}).get("orders") or [],
                                                                                   entered_at(pair_orig), raised_at))))
            card = f"""<tr>
<td><b>{esc(name(key))}</b>{early_html(early)}<div class="sm mut">{esc(sport_of(key))} · moved {esc(str(pair.get('by_hand') or since or '')[:10])}</div>{stake_note(key)}</td>
<td class="num">{whole['n']}<div class="sm mut">settled</div></td>
<td class="num"><span class="{tone(whole['roi_fee'], whole['n'])}">{pct(whole['roi_fee'])}</span><div class="sm mut">after fees</div></td>
<td class="num">{clv}<div class="sm mut">v the close</div></td>
<td class="num">{'<span class="mut">no live<br>orders<br>yet</span>' if no_orders else (PL.wfl(live) if live.get("wfl") else T.record_html(live))}{'' if no_orders else f'<div class="sm mut">{esc(since_note)}</div>'}{live_rec}</td>
<td class="num"><span class="{tone(live['roi_fee'], live['n'] >= EARLY_N)}">{pct(live['roi_fee'])}</span>{'<div class="sm mut">too early</div>' if 0 < live['n'] < EARLY_N else ''}{live_roi}</td>
<td class="num light">{light} <span class="sm mut">{esc(why)}</span></td>
<td class="num"><span class="{reach_tone}">{reach}</span><div class="sm mut">reachable</div></td>
<td class="num"><b>{to_come}</b></td></tr>"""
        except Exception as exc:  # one pair's record must not take the page down
            # The build keeps going with this pair's row saying why it has no numbers, and a
            # ::warning:: names it in the run. The cause still raises everywhere it is tested
            # (test_sandbox.py, SANDBOX_TEST_GROUP=live), so it stays visible.
            groups.setdefault(sport_group(sport), dict(rows=[], lives=[], to_come=0, early=0, older=[], wfl=False))["rows"].append(len(cards))
            cards.append(unavailable_row(key, name(key), sport_of(key), record_unavailable(key, exc)))
            continue
        group = groups.setdefault(sport_group(sport), dict(rows=[], lives=[], to_come=0, early=0, older=[], wfl=False))
        if key in older_keys:
            group.setdefault("older", []).append(len(cards))
            cards.append(card)
            continue
        if early:
            n_early += 1
        group["lives"].append(live)
        group["wfl"] = group.get("wfl", False) or bool(live.get("wfl"))
        group["to_come"] += to_come
        group["early"] += 1 if early else 0
        group["rows"].append(len(cards))
        cards.append(card)
    pairs_head = """<tr><th rowspan="2">Pair</th><th colspan="3" class="grp">Sandbox record (US exchanges)</th>
<th colspan="2" class="grp">Since Production</th><th rowspan="2" class="num">Live</th><th rowspan="2" class="num">Reaches<br>the feed</th><th rowspan="2" class="num">Leads<br>to come</th></tr>
<tr><th class="num">Bets</th><th class="num">ROI</th><th class="num">CLV</th><th class="num">Record</th><th class="num">ROI</th></tr>"""
    # One section per sport, in SPORT_ORDER, with the same columns in each. The
    # summary line is the sport's combined since-Production record, greyed under
    # EARLY_N settled bets the way a pair's own is, and its leads still to come.
    # A sport with leads to come starts open; the rest start folded.
    sections = []
    for g in ordered_groups(groups):
        grp = groups[g]
        rec = _group_record(grp["lives"])
        n_pairs = len(grp["rows"])
        bits = [f'{n_pairs} pair{"s" if n_pairs != 1 else ""}'
                + (f' ({grp["early"]} early)' if grp["early"] else "")]
        if rec["n"] or rec["n_price"]:
            bits.append(f'since Production {PL.wfl(dict(won=rec["won"], flat=rec["flat"], lost=rec["n"] - rec["won"] - rec["flat"])) if rec["wfl"] else T.record_text(rec)}')
            bits.append(f'<span class="{tone(rec["roi_fee"], rec["n"] >= EARLY_N)}">{pct(rec["roi_fee"])}</span>'
                        + (' <span class="sm">too early</span>' if rec["n"] < EARLY_N else ""))
        else:
            bits.append("nothing settled since Production")
        bits.append(f'{grp["to_come"]} lead{"s" if grp["to_come"] != 1 else ""} to come')
        rows = "".join(cards[i] for i in grp["rows"])
        older_html = ""
        if grp.get("older"):
            older_html = (f'<details class="fold"><summary>Older versions<span class="mut sm">· {("Nov 2 rules ended " + esc(v3_since) + ", Nov 3 rules ended " + esc(v4_since)) if v4_since else ("Nov 2 rules, ended " + esc(v3_since))}</span></summary>'
                     f'<div class="tbl"><table>{pairs_head}{"".join(cards[i] for i in grp["older"])}</table></div></details>')
        sections.append(
            f'<details class="fold sport-fold" data-sport="{esc(sport_key(g))}"'
            f'{" open" if grp["to_come"] else ""}>'
            f'<summary><h3>{esc(g)}</h3><span class="mut sm">· {" · ".join(bits)}</span></summary>'
            f'<div class="tbl"><table>{pairs_head}{rows}</table></div>'
            + PL.details_fold(own_items.get(g, [])) + _bucket_priority_html(g, nba_wm) + f'{older_html}</details>')
    pairs_html = ("".join(sections) + PL.gap_section(live_gap_rows, paper_bets, {l.get('sandbox_quote') for l in leads if l.get('sandbox_quote')},
                                                                  _feed_from(leads), horizon=(now_dt - datetime.timedelta(days=KEEP_SETTLED_DAYS)).isoformat()) + PL.no_orders_fold(no_order_rows) + PL.momentum_table(live_blob) + PL.lanes_table(live_blob) + PL.pulled_table(live_blob, name) + PL.raised_fold(raised_rows) +
                  ('<p class="sm mut">Since Production is the follower\'s own fills, priced from the exchange\'s fills and fees and counted from the pair\'s Production date (or its stake raise), return per unit staked after fees, '
                   f'read {esc((live_blob or {}).get("generated") or "not yet")}. Paper is the Sandbox grade of the same bets, kept in the Sandbox record.</p>' if live_blob else "") +
                  '<p class="sm mut">Reaches the feed counts the pair\'s bets the feed could publish. A tip is unreachable when no Kalshi or Polymarket US market was listed for it, or its Kalshi market had no verified start time, so it stays in the Sandbox record and the feed cannot carry it.</p>'
                  if cards else
                  '<div class="note">Nothing is in Production. A pair arrives here by hand, on the record '
                  'the Sandbox measured.</div>')

    # ---- what is coming up, a table per day ----
    lead_group = lambda l: sport_group(str(l.get("pair") or "").split("|")[-1])
    lead_attr = lambda l: f' data-sport="{esc(sport_key(lead_group(l)))}"'
    lead_head = ('<tr><th>Starts</th><th>Competition</th><th>Match</th><th>Lead</th><th>From</th>'
                 '<th class="num">Logged at</th></tr>')

    # The same lane name as its row on this page (2026-12-06): built here so "From" can read it.
    overview = PO.build(live_blob, overview_pairs, now_dt)
    row_name = {}
    for _l in overview["running"] + overview["waiting"]:
        row_name[_l["key"]] = PO.dated_name(_l)
    for _l in overview["retired"]:
        row_name.setdefault(_l["key"], PO.retired_name(_l))
    for _pk, _spec in PL.OWN_PAIRS.items():
        if _spec and _spec[0] in row_name:
            row_name.setdefault(_pk, row_name[_spec[0]])

    def lane_name(pair_key):
        return row_name.get(pair_key) or name(pair_key)

    def lead_row(l, when):
        return (f"""<tr{lead_attr(l)}><td class="mut">{esc(when)}</td><td>{esc(l.get('league') or sport_of(l['pair']))}</td>
<td>{esc(fmt.contest(l['match']))}</td><td><b>{esc(l['headline'])}</b>{' <span class="badge neg">too late for the follower</span>' if l.get('published_late') else ''}</td><td class="mut">{esc(lane_name(l['pair']))}</td>
<td class="num">{fmt.cents(l['price_at_log']) if l.get('price_at_log') else '—'}</td></tr>""")

    def day_fold(label, ls, opened):
        rows = "".join(lead_row(l, _ct_when(l.get("kickoff"))) for l in ls)
        return (f"""<details class="fold"{' open' if opened else ''}><summary>{esc(label)}
<span class="mut sm">· {len(ls)} lead{'s' if len(ls) != 1 else ''}</span></summary>
<div class="tbl"><table>{lead_head}{rows}</table></div></details>""")

    # The next SOON_H hours by day, open; every later day folded under one line.
    soon_cut = (now_dt + datetime.timedelta(hours=SOON_H)).strftime("%Y-%m-%dT%H:%MZ")
    by_day, later_by_day = {}, {}
    for l in upcoming:
        bucket = by_day if str(l.get("kickoff")) <= soon_cut else later_by_day
        # A bad kickoff still gets a row. Dropping it would hide the lead.
        bucket.setdefault(_chicago_day(l.get("kickoff")), []).append(l)
    known = sorted((day, ls) for day, ls in by_day.items() if day is not None)
    days_html = "".join(day_fold(PLACEHOLDER_DATE if day is None else _day_label(day, today), ls, True)
                        for day, ls in known + ([(None, by_day[None])] if by_day.get(None) else []))
    later = sorted((day, ls) for day, ls in later_by_day.items() if day is not None)
    if later_by_day.get(None):
        later.append((None, later_by_day[None]))
    if later:
        n_later = sum(len(ls) for _d, ls in later)
        inner = "".join(day_fold(PLACEHOLDER_DATE if day is None else _day_label(day, today), ls, False)
                        for day, ls in later)
        days_html += (f'<details class="fold later" id="coming-later"><summary>Later'
                      f'<span class="mut sm">· {n_later} lead{"s" if n_later != 1 else ""} over '
                      f'{len(later)} day{"s" if len(later) != 1 else ""}</span></summary>{inner}</details>')
    if unknown_up:
        rows = "".join(lead_row(l, _KICKOFF_UNKNOWN) for l in unknown_up)
        days_html += (f"""<details class="fold"><summary>{_KICKOFF_UNKNOWN}
<span class="mut sm">· {len(unknown_up)} lead{'s' if len(unknown_up) != 1 else ''}</span></summary>
<div class="tbl"><table>{lead_head}{rows}</table></div></details>""")
    upcoming_html = days_html or ('<div class="note">Nothing is scheduled. A lead appears here when a '
                                  'Production pair logs a bet on a contest with a verified start time.</div>')
    n_soon = sum(len(ls) for ls in by_day.values())

    # ---- how the recent ones landed ----
    # The 25 newest readable kickoffs, then every settled lead whose kickoff
    # cannot be read, so a missing kickoff cannot fall off the end of the list.
    def settled_row(l):
        return (f"""<tr{lead_attr(l)}><td class="mut">{esc(_ct_when(l.get('kickoff')) if _kickoff_known(l) else _KICKOFF_UNKNOWN)}</td><td>{esc(fmt.contest(l['match']))}</td>
<td>{esc(l['headline'])}{' <span class="badge neg">too late for the follower</span>' if l.get('published_late') else ''}</td><td class="mut">{esc(lane_name(l['pair']))}</td>
<td class="num"><span class="{'pos' if l['status'] == 'hit' else ('mut' if l['status'] == 'price' else 'neg')}">{'landed' if l['status'] == 'hit' else (T.NO_RESULT_LABEL if l['status'] == 'price' else 'missed')}</span></td></tr>""")

    settled_head = ('<tr><th>Kickoff</th><th>Match</th><th>Lead</th><th>From</th>'
                    '<th class="num">Result</th></tr>')
    # The last RECENT_DAYS days, then every settled lead whose kickoff cannot be
    # read, so a missing kickoff cannot fall off the end of the list. Older
    # settled leads fold under one line.
    recent_cut = (now_dt - datetime.timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%dT%H:%MZ")
    recent = [l for l in settled_known if str(l.get("kickoff")) >= recent_cut] + settled_unknown
    older = [l for l in settled_known if str(l.get("kickoff")) < recent_cut]
    rec_rows = "".join(settled_row(l) for l in recent)
    hits = sum(1 for l in landed if l["status"] == "hit")
    recent_html = (f"""<div class="tbl"><table>{settled_head}{rec_rows}</table></div>""" if rec_rows else
                   ('<div class="note">Nothing has settled since these pairs were moved.</div>' if not older else
                    f'<div class="note">Nothing settled in the last {RECENT_DAYS} days.</div>'))
    if older:
        recent_html += (f'<details class="fold later" id="recent-older"><summary>Older'
                        f'<span class="mut sm">· {len(older)} lead{"s" if len(older) != 1 else ""} before the last '
                        f'{RECENT_DAYS} days</span></summary>'
                        f'<div class="tbl"><table>{settled_head}{"".join(settled_row(l) for l in older)}</table></div></details>')
    chips = sport_chips([lead_group(l) for l in upcoming + unknown_up + settled_known + settled_unknown])

    nxt = _ct_when(upcoming[0].get("kickoff")) if upcoming else "None scheduled"
    held = (blob.get("unlisted_skipped", 0) + blob.get("unverified_kickoff_skipped", 0)
            + blob.get("late_publication_skipped", 0))
    # `style` used to be the Sandbox page's inline stylesheet. The shared site.css
    # replaced it. The argument stays so existing callers do not break.
    del style
    LAST_COUNT.clear()
    LAST_COUNT.update(count_of(overview))
    LAST_LANES.clear()
    LAST_LANES.update({l["key"]: dict(name=PO.dated_name(l), group=l["group"], live=l["live"]) for l in overview["running"] + overview["waiting"]})   # the name the Production page prints (2026-12-01)
    body = f"""<h1>Production</h1>
<p class="lede">Every lane that places live bets, with its record counted from its first live bet. Live is what was actually bet; Paper is the same rule graded without betting. Percentages are the return per unit staked, after fees.</p>

{PO.tiles_html(overview)}

<section id="lanes">
{PO.section_html(overview, now=now_dt)}
<p class="sm mut">A version change or a bigger stake is noted inside a lane, never a reset of its record. A flat result (exited within 2% of cost) is neither a win nor a loss.{f' Read {esc((live_blob or {}).get("generated") or "")}.' if live_blob else ""}</p>
</section>

<section id="pairs">
<details class="fold sec"><summary><h2>Full table</h2> <span class="mut sm">· {len(pairs)}{f' · {n_early} early' if n_early else ''} · {len(groups)} sport{'s' if len(groups) != 1 else ''}</span></summary>
<div class="tiles">
<div class="tile"><b>{len(pairs)}</b><span>pairs in Production (running + waiting for a first bet)</span></div>
<div class="tile"><b>{len(upcoming)}</b><span>leads still to come</span></div>
<div class="tile"><b>{hits}/{len(landed)}</b><span>recent leads landed</span></div>
<div class="tile"><b class="when">{esc(nxt)}</b><span>{'next lead (CT)' if upcoming else 'next lead · none logged yet'}</span></div>
</div>
<p class="sm mut" data-count-note="pairs">These {len(pairs)} are the pairs from the main feed. The lanes count above is {LAST_COUNT.get("total", len(pairs))} ({esc(count_label(LAST_COUNT) if LAST_COUNT else "")}): the pairs plus the lanes that run on their own feed, so the two numbers differ on purpose.</p>
<p class="sm mut">Records in this table count from each pair's Production date (or its stake raise); the lane groups above count every live bet from a lane's first, so the two totals differ on purpose.</p>
<p class="sm mut">By sport, each sport's combined record since Production on its line. Each pair's Sandbox record on the US exchanges — the same numbers the Sandbox page shows —
and its record since it entered Production. Under {EARLY_N} settled bets an ROI is grey: one win at 0.46 reads
+117%, and means nothing yet. A pair moved on or after {EARLY_STATE_SINCE} carries an <b>Early</b> badge with its
settled count until it reaches {EARLY_N}. CLV is the closing price minus the price at logging: positive means its
leads got dearer after they were published.</p>
{left_html}{pairs_html}</details>
</section>

{chips}

<section id="coming-up">
<details class="fold sec" open><summary><h2>Coming up</h2> <span class="mut sm">· {_coming_up_count(len(upcoming), len(by_day) + len(later_by_day))}{f' · {n_soon} in the next {SOON_H}h' if later_by_day else ''}</span></summary>
{upcoming_html}</details>
</section>

<section id="recent">
<details class="fold sec" open><summary><h2>Recently settled</h2> <span class="mut sm">· {hits} of {len(landed)} landed</span></summary>
{recent_html}</details>
</section>

<section id="held-back">
<details class="fold sec"><summary><h2>Held back</h2> <span class="mut sm">· {_held_count(held)}</span></summary>
{_held_note(held, blob)}</details>
</section>

<section id="how">
<details class="fold sec"><summary><h2>How a pair gets here</h2></summary>
<div class="note">Nothing promotes itself. Every source and rule starts in the <a href="./sandbox.html">Sandbox</a>,
logged before the start at the price available then and graded on the real result. A pair — one source in
one sport — is moved into Production by hand, on that record. It leaves the same way, or on its own when it
stops working: no live bet for {T.STALE_DAYS} days while its own rule had qualifying matches (a rule with no qualifying fixture is never idle), behind the prices it logged at, or beaten by a blind rule
on the same contests. Every lead a Production pair logs is published to
<code>data/production_leads.json</code>.</div></details>
</section>

<footer>Read-only static export · rebuilt by GitHub Actions · research, not betting advice.</footer>
"""
    return site_chrome.document(
        "Edge Machine · Production",
        "The pairs moved into Production by hand, and their published leads.",
        "production",
        (("lanes", "Lanes"), ("pairs", "Full table"), ("coming-up", "Coming up"), ("recent", "Recently settled"),
         ("held-back", "Held back"), ("how", "How a pair gets here")),
        site_chrome.stamp(now_dt),
        body,
    )


def main(argv=None):
    """`python3 production.py --prune-feed` — drop leads from pairs no longer in Production.

    For a demotion made by hand: the feed stops naming the pair straight away, without
    waiting for a tracker run. Prints what it dropped, and says so when there was nothing.
    """
    import sys
    argv = sys.argv[1:] if argv is None else argv
    if "--prune-feed" not in argv:
        print(__doc__.strip().splitlines()[0])
        print("usage: python3 production.py --prune-feed")
        return 2
    st = T.load_stages()
    live = sorted(production_pairs(st))
    n = prune_feed(st=st)
    print(f"in Production: {', '.join(live) if live else 'nothing'}")
    print(f"dropped {n} lead(s) from pairs no longer in Production"
          if n else "feed already names only Production pairs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
