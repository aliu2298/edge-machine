#!/usr/bin/env python3
"""Six rules moved to Production on 2026-10-08 as EARLY pairs, and the Early state itself.

Three things are held here. The six (source, sport) ids are listed by hand with that move
date, and each resolves from the display name it was asked for -- not the label, which an
open PR may change -- to one rule id. The feed can express every one of their picks the
way it expresses the current pairs: the over-1.5 Yes, the BTTS Yes, the over-3.5 Yes on
the league under domain, a basket of Kalshi legs, and a Kalshi daily-close ladder rung.
And the Early badge: "Early · N bets" on a Production pair moved on or after the state's
date with under EARLY_N settled since its move, on the Production pairs table, its sport
page's Rules table and the home rule cards, dropping on its own at EARLY_N and never on a
pair moved before that date. No network, nothing read from data/.
"""
import live_caps as _LC
_LC.load = lambda path=None: {}      # hermetic: the real follower caps raise commod_fav_band, which would restart these fixtures' record (test_fresh_record.py covers that)
import production_live as _PL
_PL.load = lambda path=None: None      # hermetic: these fixtures pin the paper record; the real live file is covered by test_live_since_production.py
import datetime
import html as html_mod
import re
import sys
from datetime import timedelta, timezone

import cricket_cards
import crypto_build
import production as PR
import sandbox_build as SB
import sandbox_sources as S
import sport_rows_testlib as _SRT_ERE
_ERE_CM = _SRT_ERE.running_again("ere_draw|soccer")
_ERE_CM.__enter__()
_LIGA_CM = _SRT_ERE.running_again("liga_btts_even|soccer_btts")      # retired 2026-12-04 (test_soccer_dec4_review.py)
_LIGA_CM.__enter__()        # retired 2026-11-12 (test_retired_2026_11_12.py): this script replays the lane from before
import sport_rows_testlib
# crypto_fav_band and crypto_fav_band_60 retired 2026-11-03. This file tests the rule's machinery on fixtures from
# before then, so both run again for this script only; test_retired_2026_11_03.py holds the retirement. The Turkey
# pair (retired 2026-11-04, test_retired_2026_11_04b.py) is replayed the same way for its 2026-10-11 listing.
_REPLAY = sport_rows_testlib.running_again(*S.CRYPTO_RETIRED_ON_2026_11_03,
                                           *S.TURKEY_RETIRED_ON_2026_11_04)   # kept: a dropped handle restores
_REPLAY.__enter__()
import sandbox_track as T
import shell_build
import soccer_cards
import tennis_cards

FAILS = []
# The fields the feed contract (test_polybot_contract.LEAD_KEYS) requires on every lead.
LEAD_KEYS_MIN = ("kickoff", "price_at_log", "pair", "status", "bet")


def _rt(lead):
    """(route.market, route.outcome_side), or None without a route."""
    r = lead.get("route")
    return (r.get("market"), r.get("outcome_side")) if isinstance(r, dict) else None


def ok(cond, why):
    print(f"  {'ok  ' if cond else 'FAIL'} {why}")
    if not cond:
        FAILS.append(why)


def eq(got, want, why):
    ok(got == want, why if got == want else f"{why} — got {got!r}, want {want!r}")


MOVE = "2026-10-08"
NOW = datetime.datetime(2026, 10, 8, 18, 30, tzinfo=timezone.utc)
BUILT = NOW.isoformat()
KO = (NOW + timedelta(hours=20)).isoformat()
SIX = {
    "crypto_fav_band|crypto_fav": "Crypto favourite band",
    "o15_form_l10|soccer_o15": "Over 1.5 form rule",
    "o15_ranked|soccer_o15": "Over 1.5, ranked: the day's top 2 mismatches under 0.80",
    "liga_btts_even|soccer_btts": "La Liga BTTS in balanced matches",
    "bund_o35|soccer_u35": "Bundesliga over 3.5, every match",
}
# o15_form_l10|soccer_o15 came OFF Production again on 2026-10-17 (record kept). The checks
# below replay the 2026-10-08 move, so they put its listing back for that replay only; the
# live list is restored after the clock section and checked without it.
# bund_o35|soccer_u35 came off on 2026-10-20 the same way, and so did the two Turkey pairs of
# 2026-10-11 (put back for their own replay below).
_LIVE_OV = dict(T.PAIR_OVERRIDES)
T.PAIR_OVERRIDES["o15_form_l10|soccer_o15"] = dict(moved_on=MOVE, production_at=None)
# o15_ranked|soccer_o15 (Clubs) came off on 2026-10-21 too (record kept); same replay.
T.PAIR_OVERRIDES["o15_ranked|soccer_o15"] = dict(moved_on=MOVE, production_at=None)
T.PAIR_OVERRIDES["bund_o35|soccer_u35"] = dict(moved_on=MOVE, production_at=None)
# Four soccer rules went back to the Sandbox on 2026-11-02 (record kept): put back, on their own listing dates, for
# the replays below. liga_btts_even was one of the six of 2026-10-08.
for _k, _d in (("liga_btts_even|soccer_btts", "2026-10-08"), ("o15_ranked|soccer_o15_intl", "2026-10-01"),
               ("ere_draw|soccer", "2026-10-11"), ("team2_form_l10|soccer_team2", "2026-10-16"),
               ("team2_ranked|soccer_team2", "2026-10-11"), ("ftts_no_70_80|soccer_ftts", "2026-10-16"),
               ("mls_fade_home|soccer_p05", "2026-10-16")):   # both back in the Sandbox 2026-11-25
    T.PAIR_OVERRIDES[_k] = dict(moved_on=_d, production_at=None)
# crypto_fav_band|crypto_fav came off on 2026-10-20 too, replaced by three crypto angle lanes.
T.PAIR_OVERRIDES["crypto_fav_band|crypto_fav"] = dict(moved_on=MOVE, production_at=None)
# o15_form_l10|soccer_o15, o15_ranked|soccer_o15 and bund_o35|soccer_u35 were RETIRED on
# 2026-10-24 (off the run; test_retired_2026_10_24 holds that). This file replays
# 2026-10-08 to 2026-10-20, when all three still ran, so their scopes are put back on the run
# for this script only.
# u35_low_scoring Clubs (soccer_u35) was retired 2026-10-31 and is put back the same way.
for _src, _sp in (("o15_form_l10", "soccer_o15"), ("o15_ranked", "soccer_o15"), ("bund_o35", "soccer_u35"),
                  ("u35_low_scoring", "soccer_u35")):
    if _sp not in S.SOURCES[_src]["sports"]:
        S.SOURCES[_src]["sports"] = list(S.SOURCES[_src]["sports"]) + [_sp]
    S.SOURCES[_src]["retired_sports"] = {k: v for k, v in S.SOURCES[_src]["retired_sports"].items() if k != _sp}

# ---------------------------------------------------------------------------
print("the six ids are in Production, moved by hand on the same day")
# ---------------------------------------------------------------------------
for key, name in SIX.items():
    ov = T.PAIR_OVERRIDES.get(key)
    eq((ov or {}).get("moved_on"), MOVE, f"{key} is listed with move date {MOVE}")
    ok(ov is not None and ov.get("production_at") is None,
       f"{key} is ready from the run that moves it, like the existing pairs")
    source, sport = key.split("|", 1)
    meta = S.SOURCES.get(source) or {}
    eq(str(meta.get("label", "")).split(" (")[0], name, f"{source} is the rule named {name!r}")
    # A scope retired since (o15_form_l10, o15_ranked and bund_o35 on 2026-10-24) is still registered.
    ok(sport in (meta.get("sports") or []) or sport in (meta.get("retired_sports") or {}),
       f"{sport} is a scope {source} is registered on")
    ok(meta.get("connected") and meta.get("kind") == "Rule", f"{source} is a connected rule")
# Each display name maps to ONE rule id. The ambiguous neighbours are named here so the
# listing cannot drift onto them.
ok("pm_combo2|tennis_pmcombo" not in T.PAIR_OVERRIDES
   and S.SOURCES["pm_combo2"]["label"].startswith("Tennis 2-leg combo on Polymarket US"),
   "the combo is the Kalshi basket, not the Polymarket US one")
ok("bund_o35_fav|soccer_u35" not in T.PAIR_OVERRIDES
   and "2.00-2.60" in S.SOURCES["bund_o35_fav"]["label"],
   "the Bundesliga rule is every match, not the favourite-priced variant")
for twin in ("o15_form_l10|soccer_o15_cup", "o15_form_l10|soccer_o15_intl",
             "o15_ranked|soccer_o15_cup"):
    ok(twin not in T.PAIR_OVERRIDES, f"{twin} is not listed: league scope only")
ok("o15_ranked|soccer_o15_intl" in T.PAIR_OVERRIDES
   and T.PAIR_OVERRIDES["o15_ranked|soccer_o15_intl"]["moved_on"] == "2026-10-01",
   "the ranked rule's internationals pair keeps its own earlier listing")
# The tennis rules are frozen from 2026-10-08. Promotion is a paper decision, not a
# parameter change: the band, the basket markup and the reset stamp read as they did.
eq((S.TENNIS_3H_BAND, S.COMBO_MARKUP[2], S.TENNIS_COMBO_BAND_SINCE),
   ((0.70, 0.85), 0.0084, "2026-10-04T06:46:57+00:00"),
   "promotion touches no tennis parameter")
ok("o15_form_l10|soccer_o15" not in _LIVE_OV and T.PAIR_REMOVALS["o15_form_l10|soccer_o15"]["keep_record"],
   "o15_form_l10|soccer_o15 is off the live list since 2026-10-17, keeping its record")
_OUT_1020 = ("corners_team_fade|soccer_corners", "turkey_o25_dog|soccer_o25", "turkey_btts_dog|soccer_btts", "bund_o35|soccer_u35")
eq([(k in _LIVE_OV, T.PAIR_REMOVALS[k]["removed_on"], T.PAIR_REMOVALS[k]["keep_record"]) for k in _OUT_1020],
   [(False, "2026-10-20", True)] * 4, "the four soccer lanes out on 2026-10-20 are off the live list, keeping their records")
ok("o15_ranked|soccer_o15" not in _LIVE_OV and T.PAIR_REMOVALS["o15_ranked|soccer_o15"]["keep_record"]
   and "o15_ranked|soccer_o15_intl" in _LIVE_OV and T.PAIR_REMOVALS["o15_ranked|soccer_o15_intl"]["removed_on"] == "2026-11-02"
   and _LIVE_OV["o15_ranked|soccer_o15_intl"]["moved_on"] == "2026-11-22",
   "o15_ranked Clubs is off the live list since 2026-10-21; its internationals twin left 2026-11-02 and was re-listed 2026-11-22 (Olu), its Nov 2 removal standing as the record it left on")
_OUT_1102 = ("ere_draw|soccer", "liga_btts_even|soccer_btts", "team2_form_l10|soccer_team2")
eq([(k in _LIVE_OV, T.PAIR_REMOVALS[k]["removed_on"], T.PAIR_REMOVALS[k]["keep_record"]) for k in _OUT_1102],
   [(False, "2026-11-02", True)] * 3, "the three soccer rules still out since 2026-11-02 are off the live list, keeping their records")
eq((len(_LIVE_OV), "corners_ucl_fade|soccer_corners" in _LIVE_OV, T.PAIR_REMOVALS["corners_ucl_fade|soccer_corners"]),
   (5, False, dict(removed_on="2026-11-28", keep_record=True)), "(the corners fade on the favourite side back to the Sandbox 2026-12-30 takes six to five; the fade of corners totals on the favourite side listed by hand 2026-12-20 takes five to six; the crypto favourite band No 70-80 back to the Sandbox 2026-12-03 takes six to five; MLS fade the home side back to the Sandbox 2026-11-28 takes eight to seven; the Champions League corners fade out again 2026-11-28 takes nine to eight (its removal is re-dated); team 2+ ranked (Clubs) and first to score NO 0.70-0.80 back to the Sandbox on 2026-11-25 take eleven to nine; the Internationals over 1.5 and the Eredivisie over 1.5 in on 2026-11-22 take ten to twelve, and the commodities favourite band pulled again the same day takes twelve to eleven; the commodities favourite band back in on 2026-11-12 takes nine to ten; the Champions League corners fade back in on 2026-11-08 takes eight to nine; the commodities favourite band back to the Sandbox the same day takes nine to eight; the under's Cups scope and team 2+ form's Internationals scope in on 2026-11-06 take seven to nine; four soccer rules back to the Sandbox on 2026-11-02 take eleven to seven; seven more lanes back to the Sandbox on 2026-10-27 take eighteen to eleven) five pairs before, eleven after the six, twelve with commodities, eighteen with the six of 2026-10-11, seventeen with team scores 1+ · Clubs out on 2026-10-14, nineteen with corners_under out and its three lanes in on 2026-10-15, twenty-four with the five of 2026-10-16, twenty-three with btts_form_l10_fade out on 2026-10-17, twenty-two with o15_form_l10|soccer_o15 out the same day, twenty-three with o25_congestion|soccer_o25 in on 2026-10-18, twenty-two with it out on 2026-10-19, eighteen with four soccer lanes out on 2026-10-20, twenty with crypto_fav_band out and three crypto angle lanes in the same day, nineteen with corners_ucl_fade out on 2026-10-21, keeping its record")

# The tracker moves them on its next run, and the Since-Production record starts there.
_stages = {"pairs": {}, "events": []}
_changes = T.evaluate_stages({"quotes": []}, _stages, now=NOW, verbose=False)
for key in SIX:
    pair = _stages["pairs"].get(key) or {}
    eq((pair.get("stage"), pair.get("by_hand"), pair.get("ready_at")),
       ("production", MOVE, BUILT), f"{key} moves on the run after the merge, ready at that run")
ok(all(c["pair"] in T.PAIR_OVERRIDES for c in _changes), "nothing moved that was not listed")


# ---------------------------------------------------------------------------
print("\nthe Early badge: text and threshold")
# ---------------------------------------------------------------------------
eq(PR.EARLY_N, 10, "the threshold is the same ten the ROI greys under")
eq(PR.EARLY_STATE_SINCE, MOVE, "the state exists from the day the six moved")
eq(PR.early_label(0), "Early · 0 bets", "nothing settled yet reads Early · 0 bets")
eq(PR.early_label(1), "Early · 1 bet", "one bet is singular")
eq(PR.early_label(9), "Early · 9 bets", "nine is still early")
eq(PR.early_label(10), None, "the badge drops at ten")
eq(PR.early_label(37), None, "and stays off")
eq(PR.early_label(None), "Early · 0 bets", "no count reads as none settled")
eq(PR.early_label("x"), None, "an unreadable count is no badge, not a crash")
_new = {"stage": "production", "by_hand": MOVE, "ready_at": BUILT}
_old = {"stage": "production", "by_hand": "2026-10-04", "ready_at": "2026-10-04T07:03:02+00:00"}
eq(PR.early_state(_new, 3), "Early · 3 bets", "a pair moved on the date with three settled is early")
eq(PR.early_state(_new, 10), None, "the same pair at ten is not")
eq(PR.early_state(_old, 3), None, "a pair moved BEFORE the date is never badged: existing pairs are unaffected")
eq(PR.early_state(dict(_new, stage="sandbox"), 0), None, "a Sandbox pair has no Early state")
eq(PR.early_state(None, 0), None, "no pair, no badge")
eq(PR.early_html("Early · 2 bets"), ' <span class="sig w early">Early · 2 bets</span>',
   "the badge is one chip beside the Production one")
eq(PR.early_html(None), "", "and nothing when there is no badge")


def _settled(i, key, won=True, days_after=0):
    source, sport = key.split("|", 1)
    start = NOW + timedelta(days=days_after, hours=i)
    return dict(id=f"{source}:{i}", source=source, sport=sport, market_id=f"M-{i}", bet=True,
                pick="a", price=0.6, price_a=0.6, price_b=0.42, price_draw=None,
                status="won" if won else "lost", result="a" if won else "b",
                pnl=round(100 * (1 / 0.6 - 1), 2) if won else -100.0, stake=100.0,
                venue="kalshi_binary", side_a="Yes", side_b="No", label=f"x {i}",
                start=start.isoformat(), logged=NOW.isoformat(), espn_home="A", espn_away="B",
                league="Bundesliga", start_source="espn")


KEY = "bund_o35|soccer_u35"
_ledger = {"quotes": [_settled(i, KEY, won=i % 3 != 0) for i in range(4)]}
eq(PR.early_badge(_ledger, KEY, _new), "Early · 4 bets", "early_badge counts the settled bets since the move")
_nine = {"quotes": [_settled(i, KEY) for i in range(9)]}
_ten = {"quotes": [_settled(i, KEY) for i in range(10)]}
eq(PR.early_badge(_nine, KEY, _new), "Early · 9 bets", "nine settled since the move is still badged")
eq(PR.early_badge(_ten, KEY, _new), None, "the tenth settled bet drops it, with no change anywhere else")
_before = {"quotes": [dict(_settled(i, KEY), start=(NOW - timedelta(days=2, hours=i)).isoformat())
                      for i in range(10)]}
eq(PR.early_badge(_before, KEY, _new), "Early · 0 bets",
   "bets on contests before the move are the Sandbox record, not the since-Production one")
eq(PR.early_badge(_ten, KEY, _old), None, "an older pair is not read at all")
eq(PR.early_badge(_ten, KEY, None), None, "no stage record, no badge")


# ---------------------------------------------------------------------------
print("\nthe feed expresses each of the six like the current pairs")
# ---------------------------------------------------------------------------
def _goals(source, sport, mid, **extra):
    q = dict(id=f"{source}:{mid}", source=source, sport=sport, market_id=mid, bet=True,
             pick="a", price=0.7, price_a=0.7, price_b=0.32, price_draw=None, status="open",
             result=None, pnl=0.0, stake=100.0, start=KO, logged=NOW.isoformat(),
             label="x", side_a="Yes", side_b="No", venue="kalshi_binary", league="Bundesliga",
             espn_home="SC Freiburg", espn_away="Schalke 04", start_source="espn", team=None)
    q.update(extra)
    return q


# Over 1.5, league scope: the Yes on KX<league>TOTAL-2, as the internationals pair publishes.
for source in ("o15_form_l10", "o15_ranked"):
    q = _goals(source, "soccer_o15", "KXSERIEATOTAL-26OCT11LECBFC-2", league="Serie A",
               espn_home="Lecce", espn_away="Bologna")
    ok(T.placeable(q) and PR.start_verified(q), f"{source}: a league over-1.5 Yes with an ESPN start reaches the feed")
    lead = PR.lead_from_quote(q, f"{source}|soccer_o15", BUILT)
    eq((lead["headline"], lead["bet"], _rt(lead)),
       ("Over 1.5 goals", {"kind": "total_gte", "n": 2}, ("KXSERIEATOTAL-26OCT11LECBFC-2", "yes")),
       f"{source}: the lead claims over 1.5 as a plain Yes, routed to the exact market (2026-10-12)")
    eq(lead["match"], "Lecce v Bologna", f"{source}: on its fixture")
    ok(not T.placeable(dict(q, sport="soccer_o15_cup", league="EFL Cup")), f"{source}: the cup twin still does not")

# BTTS: the Yes on KXLALIGABTTS-...-BTTS, league scope.
btts = _goals("liga_btts_even", "soccer_btts", "KXLALIGABTTS-26OCT10ALAATM-BTTS", league="La Liga",
              espn_home="Alavés", espn_away="Atlético Madrid", price=0.54)
eq(S.quote_league(btts), "La Liga", "a BTTS row maps to its league like a goals row")
ok(T.placeable(btts) and PR.start_verified(btts), "BTTS Yes in a mapped league with an ESPN start reaches the feed")
# Since 2026-10-16 (btts_form_l10_fade) the No is published too, as its own claim: btts_no.
ok(T.placeable(dict(btts, pick="b")) and T.feed_bet(dict(btts, pick="b")) == {"kind": "btts_no"},
   "its No is published as a different claim, btts_no")
ok(not T.placeable(dict(btts, league="Allsvenskan")), "nor an unmapped league")
ok(not T.placeable(dict(btts, espn_home=None)), "and it still needs its fixture")
lead = PR.lead_from_quote(btts, "liga_btts_even|soccer_btts", BUILT)
eq((lead["headline"], lead["bet"], _rt(lead), lead["league"]),
   ("Both teams to score", {"kind": "btts"}, ("KXLALIGABTTS-26OCT10ALAATM-BTTS", "yes"), "La Liga"),
   "the lead says both teams to score, a plain Yes on the exact market")
eq(lead["id"], "2026-10-09|Alavés|Atlético Madrid|Both teams to score · La Liga BTTS in balanced matches",
   "the lead id names the fixture, the claim and the rule's plain label")
eq(T.feed_pick("soccer_btts"), "a", "BTTS is a Yes kind")

# Bundesliga over 3.5: the YES on the same KX...TOTAL-4 contract the under rule backs the No on.
over = _goals("bund_o35", "soccer_u35", "KXBUNDESLIGATOTAL-26OCT11SCFSCH-4", price=0.39)
ok(T.placeable(over) and PR.start_verified(over), "the Bundesliga over-3.5 Yes reaches the feed")
lead = PR.lead_from_quote(over, KEY, BUILT)
eq((lead["headline"], lead["bet"], _rt(lead)),
   ("Over 3.5 goals", {"kind": "total_gte", "n": 4}, ("KXBUNDESLIGATOTAL-26OCT11SCFSCH-4", "yes")),
   "the lead claims over 3.5 as a plain Yes, routed to the exact market so no club name is matched")
under = dict(over, source="u35_low_scoring", pick="b")
ok(T.placeable(under), "the No on the same contract is the under, still expressible")
ulead = PR.lead_from_quote(under, "u35_low_scoring|soccer_u35", BUILT)
eq((ulead["headline"], ulead["bet"], ulead["route"]["outcome_side"]),
   ("Under 3.5 goals", {"kind": "total_lte", "n": 3}, "no"),
   "and it is published the way the internationals under is: named contract, No side")
eq(T.feed_bet(over), {"kind": "total_gte", "n": 4}, "feed_bet reads the over off the Yes pick")
eq(T.feed_bet(under), {"kind": "total_lte", "n": 3}, "and the under off the No")
eq(T.feed_bet(dict(over, pick="draw")), None, "a pick on no named side is nothing")
eq(T.feed_pick("soccer_u35"), "b", "the domain's NAMED bet is still the under")
eq(T.FEED_YES_TWIN, {"soccer_u35": {"kind": "total_gte", "n": 4}, "soccer_corners": {"kind": "corners_gte"}},
   "the Yes twins: the league under domain's over, and (2026-10-15) the corners rung's N-or-more")
eq(T.feed_bet(dict(sport="soccer_corners", pick="a")), {"kind": "corners_gte"}, "a corners Yes is corners_gte")
eq(T.feed_bet(dict(sport="soccer_corners", pick="b")), {"kind": "corners_lte"}, "and its No is still corners_lte")
eq(T.feed_bet(dict(over, sport="soccer_u35_intl")), None,
   "the internationals under domain has no over twin: no rule there backs the Yes")
ok(not T.placeable(dict(over, sport="soccer_u35_cup", league="DFB Pokal")), "the cup twin still does not")

# The tennis combo: a basket of Kalshi legs, published as a quote request, verified by its legs.
def _basket(start_source="tennisexplorer"):
    legs = [dict(market_id="KXATPMATCH-26OCT09SAKRUB", name="Andrey Rublev", pick="b", start=KO, venue="kalshi"),
            dict(market_id="KXATPMATCH-26OCT09ZHOMUS", name="Lorenzo Musetti", pick="b", start=KO, venue="kalshi")]
    return dict(id="tennis_combo2:combo2:2026-10-09:x", source="tennis_combo2", sport="tennis_combo",
                market_id="combo2:2026-10-09:x", label="2-leg tennis combo: Andrey Rublev + Lorenzo Musetti",
                side_a="All 2 win", side_b="Any one loses", pick="a", price=0.5954, venue="combo", bet=True,
                status="open", start=KO, logged=NOW.isoformat(), start_source=start_source, legs=legs)


basket = _basket()
ok(T.placeable(basket) and PR.start_verified(basket), "a 2-leg basket of Kalshi legs with verified starts reaches the feed")
_KX = {"collections": [dict(ticker="KXMVESPORTSMULTIGAMEEXTENDED-R", series="KXMVESPORTSMULTIGAMEEXTENDED",
                            exchange_index=1, events={"KXATPMATCH-26OCT09SAKRUB", "KXATPMATCH-26OCT09ZHOMUS"})],
       # The legs predate stored tickers, so their markets are read off the live event.
       "markets": {"KXATPMATCH-26OCT09SAKRUB": [dict(ticker="KXATPMATCH-26OCT09SAKRUB-SAK", yes_sub_title="Sakamoto"),
                                                dict(ticker="KXATPMATCH-26OCT09SAKRUB-RUB", yes_sub_title="Andrey Rublev")],
                   "KXATPMATCH-26OCT09ZHOMUS": [dict(ticker="KXATPMATCH-26OCT09ZHOMUS-ZHO", yes_sub_title="Zhou"),
                                                dict(ticker="KXATPMATCH-26OCT09ZHOMUS-MUS", yes_sub_title="Lorenzo Musetti")]}}
lead = PR.lead_from_quote(basket, "tennis_combo2|tennis_combo", BUILT, kalshi=_KX)
eq(lead["bet"], {"kind": "combo", "n": 2, "all_must_win": True}, "the lead is a combo claim")
eq([l["market"] for l in lead["route"]["legs"]], ["KXATPMATCH-26OCT09SAKRUB-RUB", "KXATPMATCH-26OCT09ZHOMUS-MUS"],
   "side b of each event is the second player's own market, mapped by kalshi_sides")
eq((lead["route"]["instrument"], lead["route"]["how"], lead["route"]["max_price"], len(lead["route"]["legs"])),
   ("combo", "request_quote", 0.5954, 2), "routed as a quote request with the legs and the price ceiling")
ok(not PR.start_verified(_basket(start_source=None)), "a basket whose legs carry no verified start is held back")
pm = dict(basket, source="pm_combo2", sport="tennis_pmcombo",
          legs=[dict(l, venue="polymarket_us") for l in basket["legs"]])
ok(not T.placeable(pm), "the Polymarket US basket is still refused: nothing can act on one")

# Crypto: one rung of a Kalshi daily-close ladder, the close read off the contract.
rung = dict(id="crypto_fav_band:KXBTCD-26OCT0817-T82749.99", source="crypto_fav_band", sport="crypto_fav",
            market_id="KXBTCD-26OCT0817-T82749.99", label="Bitcoin price on Oct 8, 2026?",
            side_a="$82,750 or above", side_b="No", pick="a", price=0.78, price_a=0.78, price_b=0.24,
            price_draw=None, venue="kalshi_binary", bet=True, status="open",
            start="2026-10-08T21:05:00+00:00", venue_start=None, start_source=None,
            logged="2026-10-08T17:49:59+00:00", date="2026-10-08")
eq(T.LADDER_SPORTS, ("crypto_fav", "commodities_fav", "econ_daily", "finance_daily"), "the ladder sports include the promoted economic daily band")
ok(T.placeable(rung), "a Kalshi ladder rung's Yes reaches the feed")
ok(PR.start_verified(rung), "its close is a term of the contract, so it needs no outside verification")
ok(not PR.start_verified(dict(rung, start="not a time")), "but a rung with no readable close is held back")
ok(T.placeable(dict(rung, pick="b")), "since 2026-10-20 the No of the rung reaches the feed too (the below and both-sides lanes)")
_no = PR.lead_from_quote(dict(rung, pick="b", price=0.74, source="crypto_fav_band_below"), "crypto_fav_band_below|crypto_fav", BUILT)
eq((_no["headline"], _no["bet"], _no["route"]["outcome_side"], _no["route"]["market"], _no["route"]["outcome"]),
   ("Below $82,750 at the close", {"kind": "ladder", "side": "no"}, "no", "KXBTCD-26OCT0817-T82749.99", "$82,750 or above"),
   "the No names the same contract, outcome_side no, and reads as the close landing below the rung")
ok(not T.placeable(dict(rung, venue="polymarket_us")), "and only Kalshi lists the ladder")
lead = PR.lead_from_quote(rung, "crypto_fav_band|crypto_fav", BUILT)
eq(lead["headline"], "$82,750 or above at the close", "the lead names the rung as the venue does")
eq(lead["match"], "Bitcoin price on Oct 8, 2026", "and the coin's close as the contest")
eq(lead["bet"], {"kind": "ladder", "side": "yes"}, "the claim is the Yes on a ladder rung")
eq({k: lead["route"].get(k) for k in ("venue", "market", "event", "outcome", "outcome_side", "price_at_log")},
   {"venue": "kalshi", "market": "KXBTCD-26OCT0817-T82749.99", "event": "KXBTCD-26OCT0817",
    "outcome": "$82,750 or above", "outcome_side": "yes", "price_at_log": lead["price_at_log"]},
   "routed to the exact contract and rung, its event and the Yes price at log")
eq((lead["kickoff"], lead["league"], lead["home"], lead["away"]),
   ("2026-10-08T21:05Z", "Crypto · Favourite band", None, None), "the kickoff is the close")
eq(lead["id"], "2026-10-08|KXBTCD-26OCT0817-T82749.99|$82,750 or above at the close · Crypto favourite band",
   "one lead per rung per close")
eq(lead["status"], "pending", "open until the close")

# The feed itself, on the daily-close schedule: logged 2.8h before the close, published that run,
# still pending at the next run, settled after the close.
stages = {"pairs": {"crypto_fav_band|crypto_fav": dict(_new)}}
at_log = datetime.datetime(2026, 10, 8, 18, 11, tzinfo=timezone.utc)
feed = PR.build_feed({"quotes": [rung]}, stages, now=at_log)
eq([l["status"] for l in feed["leads"].values()], ["pending"], "the rung is published on the run that logged it")
eq((feed["unlisted_skipped"], feed["unverified_kickoff_skipped"]), (0, 0), "nothing held back")
later = PR.build_feed({"quotes": [rung]}, stages, now=datetime.datetime(2026, 10, 8, 20, 11, tzinfo=timezone.utc))
eq(len(later["leads"]), 1, "still on the feed at the next run before the close")
won = dict(rung, status="won", result="a", pnl=28.21, settled="2026-10-08T21:30:00+00:00")
after = PR.build_feed({"quotes": [won]}, stages, now=datetime.datetime(2026, 10, 9, 2, 11, tzinfo=timezone.utc))
eq([l["status"] for l in after["leads"].values()], ["hit"], "and reads hit once the close settles it")
yesterday = dict(rung, market_id="KXBTCD-26OCT0717-T82749.99", id="crypto_fav_band:KXBTCD-26OCT0717-T82749.99",
                 start="2026-10-07T21:05:00+00:00", status="won", result="a", pnl=28.21)
eq(len(PR.build_feed({"quotes": [rung, yesterday]}, stages, now=at_log)["leads"]), 1,
   "a close before the move is the Sandbox record, not a lead")
eq(PR.pair_health("crypto_fav_band|crypto_fav", [rung], 1, feed["pairs"], now=at_log), ("ok", "publishing"),
   "the pair's light is green: nothing it logs is dropped")

# One lead for every one of the six, through the one feed builder, with the one stage file.
stages6 = {"pairs": {key: dict(_new) for key in SIX}}
ledger6 = {"quotes": [
    _goals("o15_form_l10", "soccer_o15", "KXSERIEATOTAL-26OCT11LECBFC-2", league="Serie A"),
    _goals("o15_ranked", "soccer_o15", "KXSERIEATOTAL-26OCT11LECBFC-2", league="Serie A"),
    btts, over, basket, rung,
]}
feed6 = PR.build_feed(ledger6, stages6, now=NOW)
eq(sorted(l["pair"] for l in feed6["leads"].values()), sorted(SIX), "each of the six publishes one lead")
eq((feed6["unlisted_skipped"], feed6["unverified_kickoff_skipped"]), (0, 0), "with nothing held back")
eq(set(feed6["pairs"]), set(SIX), "and the feed's pairs map names all six")


# ---------------------------------------------------------------------------
print("\nwhere the badge shows")
# ---------------------------------------------------------------------------
# The Production pairs table, built from a ledger with three settled since the move.
d3 = {"quotes": [_settled(i, KEY, won=i != 1) for i in range(3)]
      + [_settled(i, "u35_low_scoring|soccer_u35_intl", won=True) for i in range(3)]}
# The settled bets kicked off after the move but settle before the page clock.
page_now = NOW + timedelta(days=2)
st_page = {"pairs": {KEY: dict(_new), "u35_low_scoring|soccer_u35_intl": dict(_old)}}
html = PR.page(d3, st_page, {"leads": {}, "pairs": {}}, "", now=page_now)
row = html.split("<td><b>Bundesliga over 3.5, every match</b>", 1)[1].split("</tr>", 1)[0]
ok('<span class="sig w early">Early · 3 bets</span>' in row, "the Production pairs table badges the new pair")
ok('class="mut">' in row.split("too early", 1)[0] and "too early" in row,
   "its since-Production ROI stays grey and marked too early, as before")
old_row = html.split("<td><b>Under 3.5 low-scoring rule", 1)[1].split("</tr>", 1)[0]
ok("Early" not in old_row, "a pair moved before the state existed shows no badge on three settled")
ok("· 2 · 1 early" in html, "the Pairs fold counts how many are early")
ok(f"moved on or after {MOVE}" in html and "<b>Early</b>" in html, "and the table's note says what the badge means")
d10 = {"quotes": [_settled(i, KEY) for i in range(10)]}
html10 = PR.page(d10, {"pairs": {KEY: dict(_new)}}, {"leads": {}, "pairs": {}}, "", now=page_now)
ok("Early" not in html10.split("<section", 1)[1].split("</section>", 1)[0].split("<p class", 1)[0]
   and 'sig w early' not in html10, "at ten settled the badge is gone from the table")
ok("· 1 · 1 sport</span>" in html10 and "early" not in html10.split('id="pairs"', 1)[1].split("</summary>", 1)[0],
   "and the fold no longer counts an early pair")
_empty = PR.page({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, "", now=page_now)
ok('sig w early' not in _empty and "early</span>" not in _empty, "an empty Production has nothing to badge")

# The Sandbox row model: pair_list carries the badge text, so every sport page reads one value.
rows = SB.pair_list(d3, st_page)
by = {f"{r['name']}|{r['sport']}": r for r in rows}
eq(by[KEY].get("early"), "Early · 3 bets", "the pair row carries its Early text")
eq(by["u35_low_scoring|soccer_u35_intl"].get("early"), None, "an older pair's row carries none")
eq(SB.pair_list(d10, {"pairs": {KEY: dict(_new)}})[0].get("early"), None, "and at ten the row carries none")


def _row(key, early, **over):
    source, sport = key.split("|", 1)
    r = dict(name=source, sport=sport, meta=S.SOURCES[source],
             a=dict(n=3, won=2, expected=1.8, roi_fee=0.12, z=0.4, clv=None, clv_n=0, n_bets=3, unit=None,
                    roi=0.15, pnl=36.0),
             open=1, last="", fade={}, gone=None, prod=True, moved=MOVE, removed=None, v="early",
             since=None, early=early)
    r.update(over)
    return r


# Every sport page draws a Production rule through the one template (sport_page): a row
# in the Production list, its Early count a small badge beside the name. The row does
# not repeat "Production": the list it sits in says so, and data-stage carries it.
import sport_page as SP
import soccer_cards
import tennis_cards
import cricket_cards
import crypto_build
import commodities_build


def _badges(html):
    m = re.search(r'<span class="sp-badges">(.*?)</span><span class="sr-only">', html, re.S)
    return m.group(1) if m else ""


soc_spec = SP.spec(family="Soccer", key="soccer", rows=[], rule_name=soccer_cards._rule_name,
                   market=soccer_cards.market, recent=soccer_cards.recent_html)
soc = SP.rule_row(soc_spec, d3, _row(KEY, "Early · 3 bets"), NOW, False)
ok('<span class="sig w early">Early · 3 bets</span>' in _badges(soc) and 'data-stage="production"' in soc,
   "the soccer Production row badges its Early count beside the name")
ok("Early" not in SP.rule_row(soc_spec, d3, _row(KEY, None), NOW, False), "and not once the text is gone")
sand = SP.rule_row(soc_spec, d3, _row(KEY, "Early · 3 bets", prod=False), NOW, False)
ok("Early" not in sand and 'data-stage="sandbox"' in sand, "a Sandbox row never shows one, whatever it carries")
whole = SP.rules_html(soc_spec, d3, [_row(KEY, "Early · 3 bets")], NOW, [])
ok('<span class="sig w early">Early · 3 bets</span>' in whole and 'class="sp-rules-list sp-prod"' in whole,
   "through the whole Rules section, in the Production list")
ten_spec = SP.spec(family="Tennis", key="tennis", rows=[], rule_name=tennis_cards.rule_name, market=tennis_cards.market,
                   definition=tennis_cards.definition, recent=tennis_cards.recent_html)
ten = SP.rule_row(ten_spec, {"quotes": []}, _row("tennis_combo2|tennis_combo", "Early · 0 bets"), NOW, False)
ok('<span class="sig w early">Early · 0 bets</span>' in _badges(ten), "the tennis Production row badges its Early count")
ok("Early" not in SP.rule_row(ten_spec, {"quotes": []}, _row("tennis_combo2|tennis_combo", None), NOW, False),
   "and drops it with the text")
cri_spec = SP.spec(family="Cricket", key="cricket", rows=[], rule_name=cricket_cards.rule_name,
                   market=cricket_cards.market, recent=cricket_cards.recent_html)
cri = SP.rule_row(cri_spec, {"quotes": []}, _row("oddspedia|cricket", "Early · 2 bets"), NOW, False)
ok('<span class="sig w early">Early · 2 bets</span>' in _badges(cri), "the cricket row would badge an early pair the same way")
cry_spec = SP.spec(family="Crypto", key="crypto", rows=[], rule_name=crypto_build.rule_name, market=crypto_build.market,
                   definition=crypto_build.definition, recent=crypto_build.recent_html, unit=lambda r: "market-day")
cry = SP.rule_row(cry_spec, {"quotes": []}, _row("crypto_fav_band|crypto_fav", "Early · 0 bets",
                                                   a=dict(n=0, won=0, expected=0, roi_fee=None, n_bets=0, unit="market-day")), NOW, False)
ok('<span class="sig w early">Early · 0 bets</span>' in _badges(cry), "the crypto Production row badges its Early count")
ok("Early" not in SP.rule_row(cry_spec, {"quotes": []}, _row("crypto_fav_band|crypto_fav", None,
                                                             a=dict(n=0, won=0, expected=0, roi_fee=None, n_bets=0, unit="market-day")), NOW, False),
   "and not without the text")

# The home rule cards: the card carries the text and shell.js prints it as a pill.
board = shell_build._lane_board(d3, st_page, KEY, {})
eq(board.get("early"), "Early · 3 bets", "the home card board reads the same badge")
eq(shell_build._lane_board(d3, st_page, "u35_low_scoring|soccer_u35_intl", {}).get("early"), None,
   "and none for an older pair")
lane = {"source": "bund_o35", "sport_key": "soccer_u35", "lane": "Production", "price": 0.39,
        "status": "Open", "headline": "Over 3.5 goals", "venue": "kalshi_binary"}
card = shell_build._card(lane, board)
eq((card["pill"], card.get("early")), ("PRODUCTION", "Early · 3 bets"), "a Production card carries the badge")
ok("early" not in shell_build._card(dict(lane, lane="sandbox"), board), "a Sandbox card never does")
ok("early" not in shell_build._card(lane, dict(board, early=None)), "nor a Production card past ten")
js = open("public_site/shell.js", encoding="utf-8").read()
ok('if (card.early)' in js and 'early.className = "lane-pill early"' in js
   and "early.textContent = card.early" in js, "shell.js prints the badge as a pill beside PRODUCTION")
css = open("public_site/site.css", encoding="utf-8").read()
ok(".rule-mini .lane-pill.early" in css and ".sig.early" in css, "the pill and the chip are styled")

# ---------------------------------------------------------------------------
print("\nthe Sandbox record keeps its clock through the move")
# ---------------------------------------------------------------------------
# o15_form_l10|soccer_o15 came off Production on 2026-09-21 and its Sandbox clock
# restarted there: 4-0 on 4 since, 24-6 on 30 in all. The move must not change that
# record -- it changes where the picks publish, nothing beside them.
CLOCK = "2026-09-21T01:44:02+00:00"
O15 = "o15_form_l10|soccer_o15"


def _o15(i, when, won):
    q = _settled(i, O15, won=won)
    q.update(start=(when + timedelta(hours=i)).isoformat(), logged=when.isoformat(),
             market_id=f"KXMLSTOTAL-26SEP{10 + i}X-2", league="MLS")
    return q


before = datetime.datetime(2026, 9, 15, 12, tzinfo=timezone.utc)
after = datetime.datetime(2026, 9, 25, 12, tzinfo=timezone.utc)
d_o15 = {"quotes": [_o15(i, before, won=i % 5 != 0) for i in range(26)]
         + [_o15(100 + i, after, won=True) for i in range(4)]}
# The live stage row: a Sandbox clock and no demoted_at, because the 2026-09-21 removal
# was made by hand before by-hand removals were stamped. (A pair whose demotion IS
# stamped and is then re-listed has that demotion cancelled by evaluate_stages, and its
# whole record counts again, on purpose; that is a different row from this one.)
st_o15 = {"pairs": {O15: {"stage": "sandbox", "since": CLOCK}}, "events": []}
_grp, a_before, *_ = SB.pair_status(d_o15, st_o15, "o15_form_l10", "soccer_o15")
eq((a_before["n"], a_before["won"]), (4, 4), "before the move the Sandbox record counts from the clock")
T.evaluate_stages(d_o15, st_o15, now=NOW, verbose=False)
moved = st_o15["pairs"][O15]
eq((moved["stage"], moved.get("since"), moved.get("entry_since")), ("production", None, CLOCK),
   "the move carries the clock into entry_since")
eq(T.record_since(moved), CLOCK, "record_since reads it back")
eq(T.record_since({"stage": "sandbox", "since": CLOCK}), CLOCK, "and a Sandbox pair's own clock")
eq(T.record_since({"stage": "production"}), None, "a pair that never reset has no clock: its whole record")
eq(T.record_since(None), None, "no pair, no clock")
_grp, a_after, *_ = SB.pair_status(d_o15, st_o15, "o15_form_l10", "soccer_o15")
eq((a_after["n"], a_after["won"]), (4, 4), "after the move the Sandbox row still counts 4-0 on 4, not 24-6 on 30")
page_o15 = PR.page(d_o15, st_o15, {"leads": {}, "pairs": {}}, "", now=NOW + timedelta(days=1))
row_o15 = page_o15.split("<td><b>Over 1.5 form rule", 1)[1].split("</tr>", 1)[0]
ok('<td class="num">4<div class="sm mut">settled</div></td>' in row_o15,
   "and the Production pairs table's Sandbox Bets column says 4")
ok('<td class="num">30<div class="sm mut">settled</div></td>' not in row_o15, "never 30")
row_list = next(r for r in SB.pair_list(d_o15, st_o15) if r["name"] == "o15_form_l10" and r["sport"] == "soccer_o15")
eq(row_list["since"], CLOCK, "the row carries the clock for the league split and the pick lists")
# 2026-10-17: taken off again, it goes back to the Sandbox on that same clock, not a new one.
T.PAIR_OVERRIDES.clear()
T.PAIR_OVERRIDES.update(_LIVE_OV)
T.evaluate_stages(d_o15, st_o15, now=NOW + timedelta(days=9), verbose=False)
eq({k: st_o15["pairs"][O15].get(k) for k in ("stage", "since")}, dict(stage="sandbox", since=CLOCK),
   "removed 2026-10-17, it returns to the Sandbox on its 2026-09-21 clock (record kept)")

# ---------------------------------------------------------------------------
print("\ncommodities (2026-10-09): the same rung on Kalshi's daily commodity ladders")
# ---------------------------------------------------------------------------
CKEY = "commod_fav_band|commodities_fav"
CMOVE = "2026-10-09"
# Back in the Sandbox since 2026-11-08 (test_back_to_sandbox_2026_11_08.py): this block tests the lane's machinery on its 2026-10-09 move, so it is listed again for this script only.
ok(CKEY not in T.PAIR_OVERRIDES and T.PAIR_REMOVALS[CKEY]["removed_on"] == "2026-11-22", f"{CKEY} is off the live list: pulled and retired 2026-11-22 (Olu), after its 2026-11-12 return")
import sport_rows_testlib
_KEEP_CB = sport_rows_testlib.running_again(CKEY); _KEEP_CB.__enter__()   # retired 2026-11-22: this block tests the lane's 2026-10-09 move
T.PAIR_REMOVALS[CKEY] = dict(removed_on="2026-11-08", keep_record=True)   # this block replays the 2026-10-09 move: the removal is put back to the date that predates it, here only
T.PAIR_OVERRIDES[CKEY] = dict(moved_on=CMOVE, production_at=None)
eq((T.PAIR_OVERRIDES.get(CKEY) or {}).get("moved_on"), CMOVE, f"{CKEY} is listed with move date {CMOVE}")
ok(T.PAIR_OVERRIDES[CKEY].get("production_at") is None, "ready from the run that moves it")
eq(S.SOURCES["commod_fav_band"]["sports"], ["commodities_fav"], "one pair: the lane has one sport")
ok(not S.lane_paused("commod_fav_band", "commodities_fav") and not S.lane_removed("commod_fav_band", "commodities_fav")
   and "commod_fav_band" not in S.PAUSED_LANES, "the lane is not paused and not removed: it logs")
eq(T.LADDER_SPORTS, ("crypto_fav", "commodities_fav", "econ_daily", "finance_daily"), "it is a ladder sport beside crypto")
# No `since` on a lane that never reset, so the record is the whole record, and the
# Early badge counts from the move like the six before it.
_cst = {"pairs": {}, "events": []}
T.evaluate_stages({"quotes": []}, _cst, now=NOW, verbose=False)
_cp = _cst["pairs"][CKEY]
eq((_cp["stage"], _cp["by_hand"], _cp["ready_at"]), ("production", CMOVE, BUILT), "it moves on the run after the merge")
eq(PR.early_badge({"quotes": []}, CKEY, _cp), "Early · 0 bets", "and wears the Early badge with nothing settled since")

# The live crypto lead downstream already reads, copied from data/production_leads.json
# on 2026-10-09. A commodities lead must carry exactly these fields.
CRYPTO_LEAD = {
    "away": None, "bet": {"kind": "ladder", "side": "yes"}, "date": "2026-10-08",
    "edge_at_log": None, "first_seen": "2026-10-08", "headline": "$80,250 or above at the close",
    "home": None,
    "id": "2026-10-08|KXBTCD-26OCT0817-T80249.99|$80,250 or above at the close · Crypto favourite band",
    "kickoff": "2026-10-08T21:05Z", "lane": "production", "league": "Crypto · Favourite band",
    "match": "Bitcoin price on Oct 8, 2026", "pair": "crypto_fav_band|crypto_fav", "price_at_log": 0.76,
    "route": {"market": "KXBTCD-26OCT0817-T80249.99", "outcome": "$80,250 or above",
              "outcome_side": "yes", "venue": "kalshi", "event": "KXBTCD-26OCT0817",
              "price_at_log": 0.78, "claim": "$80,250 or above at the close"},
    "sandbox_quote": "crypto_fav_band:KXBTCD-26OCT0817-T80249.99", "source": "crypto_fav_band",
    "sport": "crypto_fav", "status": "hit",
}


def _crung(series, strike, close, price=0.78, logged=None, **over):
    """A commodities row as the ledger stores it (store_book: bid, ask, ask_size)."""
    token = close.strftime("%y%b%d").upper() + ("14" if series == "KXWTI" else "17")
    q = dict(id=f"commod_fav_band:{series}-{token}-T{strike}", source="commod_fav_band",
             sport="commodities_fav", market_id=f"{series}-{token}-T{strike}",
             label=f"Will the {series} close price be above {strike} on {close:%B %d, %Y}?",
             side_a=f"Above ${strike}", side_b="No", pick="a", price=price, price_a=price,
             price_b=round(1 - price, 2), price_draw=None, venue="kalshi_binary", bet=True,
             status="open", start=close.isoformat(), venue_start=None, start_source=None,
             logged=(logged or close - timedelta(hours=2, minutes=50)).isoformat(),
             date=close.strftime("%Y-%m-%d"), bid=round(price - 0.01, 2), ask=price, ask_size=200)
    q.update(over)
    return q


MON = datetime.datetime(2026, 10, 12, tzinfo=timezone.utc)
wti = _crung("KXWTI", "92.49", MON.replace(hour=18, minute=30))
gold = _crung("KXGOLDD", "4006", MON.replace(hour=21, minute=0))
for q, close in ((wti, "2026-10-12T18:30Z"), (gold, "2026-10-12T21:00Z")):
    ok(T.placeable(q) and PR.start_verified(q), f"{q['market_id']}: a commodity rung's Yes reaches the feed")
    lead = PR.lead_from_quote(q, CKEY, BUILT)
    eq(lead["kickoff"], close, f"{q['market_id']}: the kickoff is the market's own close, read from the row")
    eq({k: lead["route"].get(k) for k in ("venue", "market", "outcome", "outcome_side")},
       {"venue": "kalshi", "market": q["market_id"], "outcome": q["side_a"], "outcome_side": "yes"},
       f"{q['market_id']}: routed to the exact contract and rung, Yes side")
    eq(lead["bet"], {"kind": "ladder", "side": "yes"}, f"{q['market_id']}: the claim is a ladder Yes")
    eq(lead["price_at_log"], 0.78, f"{q['market_id']}: the price the rule paid")
    eq(set(lead), set(CRYPTO_LEAD) - {"last_seen", "last_seen_at"} | {"last_seen", "last_seen_at"},
       f"{q['market_id']}: the same fields as the crypto lead, plus the open lead's last-seen stamps")
    eq(set(lead["route"]), set(CRYPTO_LEAD["route"]), f"{q['market_id']}: the same route fields")
    eq((lead["home"], lead["away"], lead["league"], lead["lane"], lead["status"]),
       (None, None, "Commodities · Favourite band", "production", "pending"),
       f"{q['market_id']}: no sides, the lane's league, pending until the close")
eq(PR.lead_from_quote(wti, CKEY, BUILT)["match"], "WTI crude close on Oct 12, 2026", "the contest names the commodity and its close")
eq(PR.lead_from_quote(gold, CKEY, BUILT)["headline"], "Above $4006 at the close", "the headline is the rung as Kalshi names it")
eq(PR.lead_from_quote(gold, CKEY, BUILT)["id"],
   "2026-10-12|KXGOLDD-26OCT1217-T4006|Above $4006 at the close · Commodities favourite band",
   "one lead per rung per close")

# The calendar: a close on a day the series does not trade is never published.
fri = datetime.datetime(2026, 10, 9, tzinfo=timezone.utc)
fri_gold = _crung("KXGOLDD", "4006", fri.replace(hour=21))
fri_wti = _crung("KXWTI", "92.49", fri.replace(hour=18, minute=30))
ok(not S.ladder_close_trades(fri_gold) and not PR.start_verified(fri_gold),
   "a Friday 17:00 close for a Monday-to-Thursday series is held back")
ok(S.ladder_close_trades(fri_wti) and PR.start_verified(fri_wti), "WTI's Friday 14:30 close is published")
sat = _crung("KXWTI", "92.49", datetime.datetime(2026, 10, 10, 18, 30, tzinfo=timezone.utc))
ok(not PR.start_verified(sat), "a Saturday close is held back")
thanks = _crung("KXSILVERD", "58.75", datetime.datetime(2026, 11, 26, 22, 0, tzinfo=timezone.utc))
ok(not PR.start_verified(thanks), "a US exchange holiday is held back")
ok(S.ladder_close_trades(rung) and PR.start_verified(rung), "a crypto rung has no such calendar: every day closes")
ok(not S.ladder_close_trades(dict(fri_wti, start="not a time")), "an unreadable close is held back")
eq(S.commod_fav_weekdays("KXWTI"), (0, 1, 2, 3, 4), "WTI trades Monday to Friday")
for series in ("KXBRENTD", "KXGOLDD", "KXSILVERD", "KXCOPPERD", "KXNATGASD"):
    eq(S.commod_fav_weekdays(series), (0, 1, 2, 3), f"{series} trades Monday to Thursday")

# The feed, on the lane's own schedule: the WTI window run publishes WTI, the 17:00 run
# publishes the rest, each pending until its close and settled after it.
cst = {"pairs": {CKEY: {"stage": "production", "by_hand": CMOVE, "ready_at": "2026-10-09T14:00:00+00:00"}}}
at_wti = MON.replace(hour=15, minute=40)
feed_wti = PR.build_feed({"quotes": [wti]}, cst, now=at_wti)
eq([l["kickoff"] for l in feed_wti["leads"].values()], ["2026-10-12T18:30Z"], "the WTI window run publishes the WTI rung")
eq((feed_wti["unlisted_skipped"], feed_wti["unverified_kickoff_skipped"]), (0, 0), "nothing held back")
at_five = MON.replace(hour=18, minute=10)
silver = _crung("KXSILVERD", "58.75", MON.replace(hour=21), price=0.79)
feed_five = PR.build_feed({"quotes": [wti, gold, silver]}, cst, now=at_five, previous=feed_wti)
eq(sorted(l["kickoff"] for l in feed_five["leads"].values()), ["2026-10-12T18:30Z", "2026-10-12T21:00Z", "2026-10-12T21:00Z"],
   "the 17:00 run adds the rest; the WTI rung, past its close but open, stays until it settles")
won = dict(gold, status="won", result="a", pnl=28.21, settled="2026-10-12T21:30:00+00:00")
after = PR.build_feed({"quotes": [won]}, cst, now=MON.replace(hour=23))
eq([l["status"] for l in after["leads"].values()], ["hit"], "and reads hit once the close settles it")
feed_fri = PR.build_feed({"quotes": [fri_gold, fri_wti]}, cst, now=fri.replace(hour=15, minute=40))
eq([l["route"]["market"] for l in feed_fri["leads"].values()], [fri_wti["market_id"]],
   "on a Friday only the WTI rung is published; the 17:00 series do not trade")
eq(feed_fri["unverified_kickoff_skipped"], 1, "and the Friday gold rung is counted as held back")
eq(PR.pair_health(CKEY, [wti, gold], 2, feed_five["pairs"], now=at_five), ("ok", "publishing"), "the light is green")
eq(feed_five["pairs"][CKEY]["sandbox_n"], 0, "the feed's pairs map carries the since-move record (nothing settled yet)")

# One rung per commodity per close, whatever the ledger holds.
twin = _crung("KXGOLDD", "4001", MON.replace(hour=21), price=0.74, logged=MON.replace(hour=18, minute=30))
feed_twin = PR.build_feed({"quotes": [gold, twin]}, cst, now=at_five)
eq([l["route"]["market"] for l in feed_twin["leads"].values()], [gold["market_id"]],
   "two gold rungs on one close publish as one lead, the rung logged first")
feed_pair = PR.build_feed({"quotes": [gold, silver]}, cst, now=at_five)
eq(len(feed_pair["leads"]), 2, "two commodities on one close are two leads")
ok(S.SOURCES["commod_fav_band"].get("one_per_coin_close") is True
   and (S.COMMOD_FAV_MAX_SPREAD, S.COMMOD_FAV_MIN_ASK_SIZE, S.COMMOD_FAV_MIN_H, S.COMMOD_FAV_MAX_H) == (0.03, 25, 2.0, 3.5),
   "the Sandbox rule's own gates are unchanged: one per commodity per close, 3c, 25 contracts, 2-3.5h")

# The pages: the commodities Production row badges like the six.
crow = _row(CKEY, "Early · 0 bets", a=dict(n=1, won=1, expected=0.8, roi_fee=0.24, n_bets=3, unit="market-day"))
com_spec = SP.spec(family="Commodities", key="commodities", rows=[], rule_name=commodities_build.rule_name,
                   market=commodities_build.market, definition=commodities_build.definition,
                   recent=commodities_build.recent_html, unit=lambda r: "market-day")
chtml = SP.rule_row(com_spec, {"quotes": []}, crow, NOW, False)
ok('<span class="sig w early">Early · 0 bets</span>' in _badges(chtml) and 'data-stage="production"' in chtml,
   "the commodities Production row shows Early · 0 bets")
cpage = PR.page({"quotes": [dict(gold, status="won", result="a", pnl=28.21, settled="2026-10-12T21:30:00+00:00")]},
                {"pairs": {CKEY: dict(_cp)}}, {"leads": {}, "pairs": {}}, "", now=MON.replace(hour=23))
ok("Commodities favourite band" in cpage and 'sig w early">Early · 1 bet</span>' in cpage,
   "the Production pairs table names the pair with its Early count")

# ---------------------------------------------------------------------------
print("\nthe six of 2026-10-11: under 3.5 clubs, corners, the Eredivisie draw, Turkey BTTS and over 2.5, team 2+ clubs")
# ---------------------------------------------------------------------------
SIX2 = {
    "u35_low_scoring|soccer_u35": "Under 3.5 low-scoring rule",
    "ere_draw|soccer": "Eredivisie draw band",
    "turkey_btts_dog|soccer_btts": "Turkey BTTS in heavy mismatches",
    "team2_ranked|soccer_team2": "Favourite to score 2+, ranked by margin",
    "turkey_o25_dog|soccer_o25": "Turkey over 2.5 in heavy mismatches",
}
MOVE2 = "2026-10-11"
# The two Turkey pairs left Production on 2026-10-20 (record kept); their listing is replayed here.
# u35_low_scoring|soccer_u35 (Clubs) left on 2026-10-27 the same way.
# ere_draw|soccer (also one of the six of 2026-10-11) left on 2026-11-02 (record kept) and is replayed the same way.
# team2_ranked|soccer_team2 (also one of the six) left on 2026-11-25 (record kept): replayed the same way.
for _k in ("turkey_btts_dog|soccer_btts", "turkey_o25_dog|soccer_o25", "u35_low_scoring|soccer_u35", "ere_draw|soccer", "team2_ranked|soccer_team2"):
    T.PAIR_OVERRIDES[_k] = dict(moved_on=MOVE2, production_at=None)
# corners_under was the sixth: it left Production on 2026-10-15 (three corners lanes replaced it).
ok("corners_under|soccer_corners" not in T.PAIR_OVERRIDES, "corners_under, listed that day, is out since 2026-10-15")
for key, name in SIX2.items():
    ov = T.PAIR_OVERRIDES.get(key) or {}
    eq(ov.get("moved_on"), MOVE2, f"{key} is listed with move date {MOVE2}")
    ok(ov.get("production_at") is None, f"{key} is ready from the run that moves it")
    source, sport = key.split("|", 1)
    eq(str(S.SOURCES[source]["label"]).split(" (")[0], name, f"{source} is the rule named {name!r}")
    # A scope retired since (team2_ranked Clubs and ftts_no_70_80 on 2026-12-03) is still registered.
    ok(sport in S.SOURCES[source]["sports"] or sport in (S.SOURCES[source].get("retired_sports") or {}), f"{sport} is a scope {source} is registered on")
    ok(not S.lane_paused(source, sport) and not S.lane_removed(source, sport), f"{key} is not paused or removed")
eq(S.scoped_rule("u35_low_scoring", "soccer_u35"), "Under 3.5 low-scoring rule · Clubs", "the under-3.5 pair is the Clubs scope")
eq(S.scoped_rule("team2_ranked", "soccer_team2"), "Favourite to score 2+, ranked by margin · Clubs",
   "the team 2+ pair is the Clubs scope (its internationals twin was retired and faded)")
for twin in ("team2_ranked|soccer_team2_cup", "team2_ranked|soccer_team2_intl"):
    ok(twin not in T.PAIR_OVERRIDES, f"{twin} is not listed")
ok("u35_low_scoring|soccer_u35_cup" in T.PAIR_OVERRIDES, "u35_low_scoring|soccer_u35_cup is listed since 2026-11-06 (the under's Cups scope)")
_st2 = {"pairs": {}, "events": []}
T.evaluate_stages({"quotes": []}, _st2, now=NOW, verbose=False)
for key in SIX2:
    if key not in _st2["pairs"]:                  # a pair retired since (team2_ranked Clubs, ftts_no_70_80, 2026-12-03) is no longer staged
        ok(key.split("|")[1] in (S.SOURCES[key.split("|")[0]].get("retired_sports") or {}), f"{key} is retired, so the stage run no longer carries it")
        continue
    eq((_st2["pairs"][key]["stage"], _st2["pairs"][key]["by_hand"]), ("production", MOVE2), f"{key} moves on the next run")
T.PAIR_OVERRIDES.clear()
T.PAIR_OVERRIDES.update(_LIVE_OV)
T.evaluate_stages({"quotes": []}, _st2, now=NOW + timedelta(days=12), verbose=False)
eq([(_st2["pairs"][k]["stage"], _st2["pairs"][k]["since"]) for k in ("turkey_btts_dog|soccer_btts", "turkey_o25_dog|soccer_o25")],
   [("sandbox", None)] * 2, "taken off on 2026-10-20, both return to the Sandbox on their whole records")

print("\nthe feed expresses each of them")
# Under 3.5, clubs: the No on the league over-3.5 contract, as the internationals pair.
u35c = _goals("u35_low_scoring", "soccer_u35", "KXMLSTOTAL-26OCT14RSLSJ-4", pick="b", league="MLS",
              espn_home="Real Salt Lake", espn_away="San Jose Earthquakes", price=0.57)
ok(T.placeable(u35c) and PR.start_verified(u35c), "the league under-3.5 No reaches the feed")
_l = PR.lead_from_quote(u35c, "u35_low_scoring|soccer_u35", BUILT)
eq((_l["headline"], _l["bet"], _l["route"]["outcome_side"], _l["route"]["market"]),
   ("Under 3.5 goals", {"kind": "total_lte", "n": 3}, "no", "KXMLSTOTAL-26OCT14RSLSJ-4"),
   "named contract, No side, like the internationals under")

# Corners: the No on a total-corner or team-corner "N+" rung, the strike read off the ticker.
eq(T.corners_strike("KXEPLCORNERS-26OCT11CRYNFO-8"), 8, "a total-corners ticker ends in its rung")
eq(T.corners_strike("KXEPLTCORNERS-26OCT11CRYNFO-CRY5"), 5, "a team-corners ticker ends in the team code and its rung")
eq(T.corners_strike("KXLALIGATCORNERS-26OCT11SANVCF-SAN6"), 6, "another team rung")
eq(T.corners_strike("KXEPLCORNERS-26OCT11CRYNFO"), None, "no rung, no strike")
eq(T.corners_strike(None), None, "no ticker, no strike")
team_c = _goals("corners_under", "soccer_corners", "KXEPLTCORNERS-26OCT11CRYNFO-CRY5", pick="b", league="Premier League",
                espn_home="Crystal Palace", espn_away="Nottingham Forest", team="Crystal Palace", price=0.57)
total_c = _goals("corners_under", "soccer_corners", "KXEPLCORNERS-26OCT11CRYNFO-8", pick="b", league="Premier League",
                 espn_home="Crystal Palace", espn_away="Nottingham Forest", price=0.62)
ok(T.placeable(team_c) and PR.start_verified(team_c), "a team-corners No reaches the feed")
ok(T.placeable(total_c) and PR.start_verified(total_c), "a total-corners No reaches the feed")
ok(T.placeable(dict(team_c, pick="a")), "since 2026-10-15 the Yes (N+ corners) is publishable too: the corners fades")
ok(not T.placeable(dict(team_c, market_id="KXEPLTCORNERS-26OCT11CRYNFO")), "a rung the ticker does not name is not published")
ok(not T.placeable(dict(team_c, league="Allsvenskan")), "nor an unmapped league")
tl = PR.lead_from_quote(team_c, "corners_under|soccer_corners", BUILT)
eq(tl["bet"], {"kind": "corners_lte", "n": 4, "team": "Crystal Palace"}, "5+ team corners, No: Crystal Palace 4 corners or fewer")
eq(tl["headline"], "Under 5 corners · Crystal Palace", "the headline says under the rung, and whose")
eq(tl["route"], {"venue": "kalshi", "market": "KXEPLTCORNERS-26OCT11CRYNFO-CRY5",
                 "event": "KXEPLTCORNERS-26OCT11CRYNFO", "outcome_side": "no",
                 "price_at_log": tl["price_at_log"], "claim": "Under 5 corners · Crystal Palace"},
   "routed to the exact contract on the No side at the No's own price, as the under-3.5 leads are; "
   "no outcome wording, since this fixture never read Kalshi's")
tl2 = PR.lead_from_quote(dict(team_c, kalshi_title="Crystal Palace: 5+"), "corners_under|soccer_corners", BUILT)
eq((tl2["route"]["outcome"], tl2["route"]["outcome_side"]), ("Crystal Palace: 5+", "no"),
   "with Kalshi's own wording read, the route names it: the follower takes the No of 'Crystal Palace: 5+'")
ol = PR.lead_from_quote(total_c, "corners_under|soccer_corners", BUILT)
eq((ol["bet"], ol["headline"], ol["route"]["outcome_side"]), ({"kind": "corners_lte", "n": 7}, "Under 8 corners", "no"),
   "8+ match corners, No: 7 or fewer, no team")
eq(ol["match"], "Crystal Palace v Nottingham Forest", "on its fixture")
eq(T.feed_pick("soccer_corners"), "b", "corners is a No kind")

# The Eredivisie draw: Kalshi's Tie contract on the GAME event, as the feed has said since 2026-09-16.
draw = dict(id="ere_draw:KXEREDIVISIEGAME-26OCT11TELADO", source="ere_draw", sport="soccer",
            market_id="KXEREDIVISIEGAME-26OCT11TELADO", label="Telstar vs Den Haag", side_a="Telstar",
            side_b="Den Haag", pick="draw", price=0.25, price_a=0.5, price_b=0.25, price_draw=0.25,
            venue="kalshi", bet=True, status="open", start=KO, logged=NOW.isoformat(), start_source="espn")
ok(T.placeable(draw) and PR.start_verified(draw), "an Eredivisie draw on a Kalshi GAME market reaches the feed")
dl = PR.lead_from_quote(draw, "ere_draw|soccer", BUILT)
eq((dl["bet"], dl["headline"], dl["league"], dl["match"]), ({"kind": "match_result", "side": "draw"}, "Draw", "Eredivisie", "Telstar v Den Haag"),
   "the lead is a draw claim on the fixture")
ok(not T.placeable(dict(draw, venue="polymarket_us")), "only the Kalshi GAME market carries a Tie contract")

# Turkey: the Super Lig is a BTTS-board league the GAME map does not name.
ok("Turkish Super Lig" in S.feed_binary_leagues() and "Turkish Super Lig" not in S.KALSHI_GAME_LEAGUES.values(),
   "the feed's yes/no leagues are the GAME map's plus the BTTS board's")
tb = _goals("turkey_btts_dog", "soccer_btts", "KXSUPERLIGBTTS-26OCT09GALKAS-BTTS", league="Turkish Super Lig",
            espn_home="Galatasaray", espn_away="Kasimpasa", price=0.52)
eq(S.quote_league(tb), "Turkish Super Lig", "a Super Lig BTTS row maps to its league")
ok(T.placeable(tb) and PR.start_verified(tb), "Turkey BTTS Yes reaches the feed")
eq(PR.lead_from_quote(tb, "turkey_btts_dog|soccer_btts", BUILT)["headline"], "Both teams to score", "as a BTTS claim")
to = _goals("turkey_o25_dog", "soccer_o25", "KXSUPERLIGTOTAL-26OCT09GALKAS-3", league="Turkish Super Lig",
            espn_home="Galatasaray", espn_away="Kasimpasa", price=0.68)
ok(T.placeable(to) and PR.start_verified(to), "Turkey over 2.5 Yes reaches the feed")
_o = PR.lead_from_quote(to, "turkey_o25_dog|soccer_o25", BUILT)
eq((_o["headline"], _o["bet"], _rt(_o)),
   ("Over 2.5 goals", {"kind": "total_gte", "n": 3}, ("KXSUPERLIGTOTAL-26OCT09GALKAS-3", "yes")),
   "over 2.5 is a plain Yes, routed to the -3 contract itself")
# Since 2026-10-18 (o25_congestion|soccer_o25) the No is published too, as its own claim.
_on = PR.lead_from_quote(dict(to, pick="b"), "o25_congestion|soccer_o25", BUILT)
eq((T.placeable(dict(to, pick="b")), _on["headline"], _on["bet"], _rt(_on)),
   (True, "Under 2.5 goals", {"kind": "total_lte", "n": 2}, ("KXSUPERLIGTOTAL-26OCT09GALKAS-3", "no")),
   "its No is published as under 2.5, the No of the same -3 contract")
ok(not T.placeable(dict(to, sport="soccer_o25_cup")), "no cup twin reaches the feed")
ok(not T.placeable(dict(tb, league="Allsvenskan")), "a league on neither map is still refused")

# Team 2+, clubs: the Yes on the team-total contract, as the team 1+ pairs.
t2 = _goals("team2_ranked", "soccer_team2", "KXSERIEATEAMTOTAL-26OCT11LECBFC-BFC2", league="Serie A",
            espn_home="Lecce", espn_away="Bologna", team="Bologna", price=0.47)
ok(T.placeable(t2) and PR.start_verified(t2), "the team 2+ Yes reaches the feed")
eq(PR.lead_from_quote(t2, "team2_ranked|soccer_team2", BUILT)["bet"], {"kind": "team_gte", "n": 2, "team": "Bologna"},
   "as a team-goals claim")

# One feed, six pairs, one lead each, nothing held back.
st6 = {"pairs": {key: {"stage": "production", "by_hand": MOVE2, "ready_at": BUILT} for key in SIX2}}
feed6b = PR.build_feed({"quotes": [u35c, team_c, draw, tb, t2, to]}, st6, now=NOW)
eq(sorted(l["pair"] for l in feed6b["leads"].values()), sorted(SIX2), "each of the six publishes one lead")
eq((feed6b["unlisted_skipped"], feed6b["unverified_kickoff_skipped"]), (0, 0), "with nothing held back")
for l in feed6b["leads"].values():
    ok(set(LEAD_KEYS_MIN) <= set(l), f"{l['pair']}: the lead carries the feed's required fields")

# The Production pairs table names them with their scope and the Early badge.
page6 = PR.page({"quotes": []}, st6, {"leads": {}, "pairs": {}}, "", now=NOW + timedelta(hours=1))
for text in ("Under 3.5 low-scoring rule · Clubs", "Eredivisie draw band",
             "Turkey BTTS in heavy mismatches", "Favourite to score 2+, ranked by margin · Clubs",
             "Turkey over 2.5 in heavy mismatches"):
    ok(f"<b>{html_mod.escape(text)}</b> <span class=\"sig w early\">Early · 0 bets</span>" in page6,
       f"the Production table shows {text!r} with Early · 0 bets")

print(f"\n{len(FAILS)} FAILED" if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
