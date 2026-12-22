"""Adapters for the Sandbox Tracker: every prediction source, behind one interface.

The question this file exists to answer is "which prediction source is actually worth
following?", and that question is only answerable if three things are true of every
source: it must state a PROBABILITY (not a pick), on an event that RESOLVES, at a price
that was really available. A tipster page that says "Yankees look good" cannot be scored
against anything, so it is not a source here no matter how well known the site is.

That constraint is what picked the source list. Polymarket is the spine — it is the only
feed that covers all six sports, it carries a tradeable price, and it resolves itself, so
it doubles as the settlement oracle. Everything else is a challenger measured against
that price.

Sources deliberately left UNCONNECTED are still declared in SOURCES with connected=False.
A source that is silently missing looks identical to a source with no edge, and the whole
point of the board is to tell those two apart.
"""

import difflib
import json
import math
import concurrent.futures
import functools
import html
import http.client
import re

import fmt
import unicodedata
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# The six sports the board tracks. Key is internal; label is what the page prints.
SPORTS = {
    # Sports first, then the non-sport markets. The key is used throughout as the
    # domain id; "sport" in the code means "one of these", nothing narrower.
    "soccer":       "Soccer",
    "soccer_btts":  "Soccer · BTTS",
    "soccer_o05":   "Soccer · Over 0.5",
    "soccer_o15":   "Soccer · Over 1.5",
    "soccer_o25":   "Soccer · Over 2.5",
    "soccer_team1": "Soccer · Team 1+",
    "soccer_team2": "Soccer · Team 2+",
    "soccer_u35":   "Soccer · Under 3.5",
    "soccer_p05":   "Soccer · Team +0.5",
    "tennis":       "Tennis",
    "table_tennis": "Table Tennis",
    "boxing":       "Boxing",
    "mma":          "MMA",
    "nfl":          "NFL",
    "cricket":      "Cricket",
    "mlb":          "MLB",
    "nhl_rest":     "NHL · Rest",
    "nhl_pl":       "NHL · Puck line",
    "climate":      "Climate",
    "crypto":       "Crypto",
    "crypto_fav":   "Crypto · Favourite band",
    "commodities_fav": "Commodities · Favourite band",
    "economics":    "Economics",
    "commodities":  "Commodities",
    "finance":      "Finance",
    "politics":     "Politics",
    "elections":    "Elections",
}

# Corners (2026-09-19): one domain for Kalshi's total-corner and team-corner ladders. No cup or
# international twin — Kalshi lists corners only for league and Champions League matches.
SPORTS["soccer_corners"] = "Soccer · Corners"

GOALS_SPORTS_ALL = tuple(b + x for b in ("soccer_o15", "soccer_o25", "soccer_team1", "soccer_team2",
                                         "soccer_u35", "soccer_p05")
                         for x in ("", "_cup", "_intl"))

# Each soccer form market gets a Cups and an Internationals twin, listed right after it
# (see SCOPES). Labels read "Soccer · Over 1.5 · Cups" so the page files them under Soccer.
SPORTS = dict(
    [(k, v) for k, v in SPORTS.items() if not k.startswith("soccer_")] [:1]
    + [(k2, v2) for k, v in SPORTS.items() if k.startswith("soccer_") and k != "soccer_corners"
       for k2, v2 in ((k, v), (k + "_cup", v + " · Cups"), (k + "_intl", v + " · Internationals"))]
    + [("soccer_corners", SPORTS["soccer_corners"])]
    + [(k, v) for k, v in SPORTS.items() if not k.startswith("soccer_")][1:])

# Tennis combos (2026-09-21): baskets of the same legs the favourite-band rule takes, bought
# as ONE Kalshi combo contract instead of separately. Its own domain, so a basket can never
# mix into the single-leg tennis record and the two can be read side by side.
SPORTS["tennis_combo"] = "Tennis · Combos"
# The same construction on Polymarket US, which has its own combo builder. A separate domain
# so the two venues' baskets can never pool into one record: they are different contracts at
# different costs, and the whole point is to read them side by side.
SPORTS["tennis_pmcombo"] = "Tennis · PM Combos"
# First team to score (2026-10-14): Kalshi's three-leg FTTS events (home, away, No Goal). Its
# own domain, so these legs never pool with a goals market. Only the two TEAM legs are rows.
SPORTS["soccer_ftts"] = "Soccer · First to score"
SPORTS["soccer_team3"] = "Soccer · Team 3+"

# Polymarket tag slugs, verified live against gamma-api on 2026-09-09: every one of the
# six returns open, tradeable markets. table-tennis is the surprise — Polymarket carries
# a deep book of Ukrainian/WTT singles matches.
PM_TAGS = {
    "soccer": "soccer", "tennis": "tennis", "table_tennis": "table-tennis", "boxing": "boxing",
    "mma": "ufc",
    "nfl": "nfl", "cricket": "cricket", "mlb": "mlb",
}

# ESPN paths, site API (scoreboard) and core API (predictor/odds).
ESPN_PATHS = {
    "nfl": ("football/nfl", "football/leagues/nfl"),
    "mlb": ("baseball/mlb", "baseball/leagues/mlb"),
}

# Kalshi series tickers, verified returning open markets on 2026-09-09.
KALSHI_SERIES = {"nfl": "KXNFLGAME", "mlb": "KXMLBGAME", "tennis": "KXATPMATCH"}

# The closing words of every 2026-10-24 soccer retirement (Olu): a retired scope moves from
# `sports` to `retired_sports`, so the run never fetches it and it logs nothing new, while its
# ledger rows stay and its open bets go on settling. The Soccer page lists it as Retired.
RETIRED_TAIL = (" No new entries from 2026-10-24; its rows stay on file and its open bets "
                "still settle.")
RETIRED_ON_2026_10_24 = (
    "o15_cup_mismatch|soccer_o15_cup", "o15_ranked|soccer_o15_cup", "o15_ranked|soccer_o15",
    "ftts_no_60_70|soccer_ftts", "o25_congestion|soccer_o25", "o25_congestion|soccer_o25_cup",
    "o15_form_l10|soccer_o15", "o15_form_l10|soccer_o15_cup", "o15_form_l10|soccer_o15_intl",
    "btts_form_l10_fade|soccer_btts", "bund_o35|soccer_u35", "bund_o35_fav|soccer_u35",
    "corners_team_fade|soccer_corners",
)
# The tennis Sandbox lanes retired the same day (Olu). Kept then: the Kalshi 2-leg combo
# (tennis_combo2, paused), the UTR shortlist and tennis_totals.py's own lane. The 2-leg combo went
# on 2026-10-29 (TENNIS_RETIRED_ON_2026_10_29 below).
TENNIS_RETIRED_ON_2026_10_24 = (
    "tennis_fav_band_3h|tennis", "pm_combo2|tennis_pmcombo", "pm_combo3|tennis_pmcombo",
    "pm_combo4|tennis_pmcombo", "tennis_combo3|tennis_combo", "tennis_combo4|tennis_combo",
)
RETIRED_TAIL_2026_10_29 = (" No new entries from 2026-10-29; its rows stay on file and its open "
                           "bets still settle.")
TENNIS_RETIRED_ON_2026_10_29 = ("tennis_combo2|tennis_combo",)
# The two crypto both-sides lanes (Olu, 2026-10-31): pulled from Production 2026-10-27, retired here. They stop
# logging; their rows stay, their open bets still settle, and the Crypto page lists them in its Retired fold.
RETIRED_TAIL_2026_10_31 = (" No new entries from 2026-10-31; its rows stay on file and its open bets "
                           "still settle.")
CRYPTO_BOTH_RETIRED_WHY = {
    "crypto_eth_fav_both": ("Retired 2026-10-31 by Olu: pulled from Production 2026-10-27; the both-sides angle was found on its "
                            "own window and lost live (3-4, -36.2%)." + RETIRED_TAIL_2026_10_31),
    "crypto_sol_fav_both": ("Retired 2026-10-31 by Olu: pulled from Production 2026-10-27; 3-1, +4.1% over 4 market-days, too "
                            "small to read; retired with the ETH twin because the both-sides angle was found on its own window."
                            + RETIRED_TAIL_2026_10_31),
}

# ESPN FPI's NFL scope (Olu, 2026-11-02): out of Production since 2026-10-27, retired here. Its only live scope (MLB is a
# removed lane since 2026-10-04), so the source fetches nothing new; its rows stay and its open bets still settle.
RETIRED_TAIL_2026_11_02 = (" No new entries from 2026-11-02; its rows stay on file and its open bets "
                           "still settle.")
# The UTR daily shortlist (Olu, 2026-11-02): out of Production since 2026-10-27, retired here. Its only scope.
UTR_SHORTLIST_RETIRED_WHY = ("Retired 2026-11-02 by Olu: at the price — 20 won v 19.4 priced, +10 no result, −7.8% after fees "
                             "on 37; the shortlist did no better than the whole eligible pool (−7.5%)." + RETIRED_TAIL_2026_11_02)
RETIRED_TAIL_2026_12_03 = (" No new entries from 2026-12-03; its rows stay on file and its open bets "
                           "still settle.")
TEAM2_RANKED_CLUBS_RETIRED_WHY = ("Retired 2026-12-03: negative after more than 30 settled: 22\u201322, \u22127.8% after fees on 44." + RETIRED_TAIL_2026_12_03)
RETIRED_TAIL_2026_12_04 = (" No new entries from 2026-12-04; its rows stay on file and its open bets "
                           "still settle.")
TEAM2_RANKED_FADE_INTL_RETIRED_WHY = ("Retired 2026-12-04: negative after more than 10 settled: 6\u20136, \u221217.9% after fees on 12." + RETIRED_TAIL_2026_12_04)
LIGA_BTTS_EVEN_RETIRED_WHY = ("Retired 2026-12-04: negative after more than 10 settled: 5\u20137, \u221222.4% after fees on 12." + RETIRED_TAIL_2026_12_04)
RETIRED_TAIL_2026_12_10 = (" No new entries from 2026-12-10; its rows stay on file and its open bets "
                           "still settle into the final record.")
RETIRED_TAIL_2026_12_19 = (" No new entries from 2026-12-19; its rows stay on file and its open bets "
                           "still settle into the final record.")
ERE_DRAW_HOME_RETIRED_WHY = ("Retired 2026-12-19 (Olu): decided at 10 settled, negative after fees: 2\u20138, \u221220.9% after fees on 10 "
                             "(control, the draw on every three-way match: 13\u201335, +13.2%)." + RETIRED_TAIL_2026_12_19)
LIGA_U15_DOG_24H_RETIRED_WHY = ("Retired 2026-12-10 (Olu): retired early on review at 7 settled, negative after fees: 0\u20137, \u2212100% after fees on 7." + RETIRED_TAIL_2026_12_10)
TEAM1_CUP_RETIRED_WHY = ("Retired 2026-12-10 (Olu): retired early on review at 5 settled, negative after fees: 2\u20133, \u221254.2% after fees on 5." + RETIRED_TAIL_2026_12_10)
CORNERS_UCL_FADE_RETIRED_WHY = ("Retired 2026-12-10 (Olu): decided at 11 settled, negative after fees: 6\u20135, \u221218.4% after fees on 11." + RETIRED_TAIL_2026_12_10)
CORNERS_FAV_NO_RETIRED_WHY = ("Retired 2026-12-04: negative after more than 10 settled: 5\u20138, \u221243.0% after fees on 13 (the maker entry, its headline)." + RETIRED_TAIL_2026_12_04)
FTTS_NO_70_80_RETIRED_WHY = ("Retired 2026-12-03: negative after more than 30 settled: 31\u201311, \u22122.0% after fees on 42." + RETIRED_TAIL_2026_12_03)
ESPN_FPI_NFL_RETIRED_WHY = ("Retired 2026-11-02 by Olu: no edge at 35 settled — 14 won v 17.8 priced, −26.4% after fees."
                            + RETIRED_TAIL_2026_11_02)

# 2026-11-03 retirements (Olu, records review of the 2026-11-02 pages). None is in Production.
RETIRED_TAIL_2026_11_03 = (" No new entries from 2026-11-03; its rows stay on file and its open bets "
                           "still settle.")
CRYPTO_FAV_BAND_RETIRED_WHY = ("Retired 2026-11-03 by Olu: no edge at 23 market-days — 15–8, 15 won v 17.2 priced, "
                               "−7.8% after fees." + RETIRED_TAIL_2026_11_03)
# Every coin lane retired 2026-11-03 (the second batch added crypto_fav_band_below_60): the tests that drive the coin
# machinery re-enable them in-process (sport_rows_testlib.running_again).
CRYPTO_RETIRED_ON_2026_11_03 = ("crypto_fav_band|crypto_fav", "crypto_fav_band_60|crypto_fav", "crypto_fav_band_below_60|crypto_fav")
CRYPTO_FAV_BAND_60_RETIRED_WHY = ("Retired 2026-11-03 by Olu: no edge at 14 market-days — 8–6, 8 won v 8.9 priced, "
                                  "−10.7% after fees." + RETIRED_TAIL_2026_11_03)
# The second batch the same day (Olu): Oddspedia's cricket row with cricket consensus, which is built from it; team 2+
# form on Clubs (its Cups and Internationals scopes keep running); the MLS away fade; and crypto band 60, below. The
# Argentina & Brasileirao over 1.5 lane (sa_o15.RETIRED) and Double 7s (market_track) go the same day. None is in Production.
ODDSPEDIA_CRICKET_RETIRED_WHY = ("Retired 2026-11-03 by Olu: no edge at 10 settled — 6 won v 6.6 priced, −4.6% after fees, "
                                 "counted from its 2026-10-12 reset; cricket consensus, built from it, retires with it."
                                 + RETIRED_TAIL_2026_11_03)
CRICKET_CONSENSUS_RETIRED_WHY = ("Retired 2026-11-03 by Olu with Oddspedia's cricket row, one of its two inputs: it never "
                                 "fired — the two sources did not agree on a match after its 2026-10-12 reset, so it has no "
                                 "record." + RETIRED_TAIL_2026_11_03)
# The two cricket scopes retired together: the tests that drive the cricket machinery re-enable them in-process.
CRICKET_RETIRED_ON_2026_11_03 = ("oddspedia|cricket", "cricket_consensus|cricket")
TEAM2_FORM_CLUBS_RETIRED_WHY = ("Retired 2026-11-03 by Olu: no edge at 26 settled — 17 won v 17.3 priced, −4.9% after fees "
                                "(back in the Sandbox from Production 2026-11-02). The Cups and Internationals scopes, the "
                                "same rule, keep running." + RETIRED_TAIL_2026_11_03)
MLS_AWAY_FADE_RETIRED_WHY = ("Retired 2026-11-03 by Olu: no edge at 18 settled — 13 won v 14.2 priced, −9.9% after fees."
                             + RETIRED_TAIL_2026_11_03)
CRYPTO_FAV_BAND_BELOW_60_RETIRED_WHY = ("Retired 2026-11-03 by Olu: no edge at 14 market-days — 8–6, 8 won v 9.1 priced, "
                                        "−8.8% after fees. Crypto band, below (No 0.70-0.80) keeps running."
                                        + RETIRED_TAIL_2026_11_03)

# 2026-11-04 (Olu): the team +0.5 unbeaten rule's last live scope, Cups (Clubs and Internationals went on 2026-10-14),
# so every scope of it is retired. Not in Production. The congestion under 2.5 rule and the tennis favourite band
# within 3h, retired in the same request, were already retired on every scope (2026-10-11 and 2026-10-24).
RETIRED_TAIL_2026_11_04 = (" No new entries from 2026-11-04; its rows stay on file and its open bets "
                           "still settle.")
P05_UNBEATEN_CUPS_RETIRED_WHY = ("Retired 2026-11-04 by Olu with the rule's other scopes: no edge at 8 settled — 6 won v 5.7 "
                                 "priced, +3.6% after fees, z +0.23." + RETIRED_TAIL_2026_11_04)
# The second round the same day (Olu): the two Turkey heavy-mismatch lanes, siblings on the same fixtures (both back in
# the Sandbox from Production 2026-10-20). Neither has an open bet. WTI oil · cheap YES retires with them
# (mentions_split.WTI["retired"]). None is in Production.
TURKEY_O25_DOG_RETIRED_WHY = ("Retired 2026-11-04 by Olu: no edge at 8 settled — 4 won v 5.1 priced, −24.5% after fees. "
                              "Turkey BTTS in heavy mismatches, on the same fixtures, retires with it." + RETIRED_TAIL_2026_11_04)
TURKEY_BTTS_DOG_RETIRED_WHY = ("Retired 2026-11-04 by Olu: no edge at 8 settled — 3 won v 4.2 priced, −29.4% after fees. "
                               "Turkey over 2.5 in heavy mismatches, on the same fixtures, retires with it." + RETIRED_TAIL_2026_11_04)
# 2026-11-12 (Olu): the Eredivisie draw band, version 1 (ere_draw), retired and replaced by version 2 (ere_draw_home, Sandbox paper, its own record from
# 2026-11-12). Why: v1 placed its bets a median 4.5 days before kickoff, while its research was on prices at the close. Its final PAPER record, and
# its earlier LIVE run (in Production 2026-10-11 to 2026-11-02; first kickoff Oct 16, last Nov 1) as history. No new entries; rows stay, open bets settle.
RETIRED_TAIL_2026_11_12 = (" No new entries from 2026-11-12; its rows stay on file and its open bets still settle.")
ERE_DRAW_RETIRED_WHY = ("Retired 2026-11-12 by Olu, replaced by Eredivisie draw band v2 (ere_draw_home): v1 placed its bets a median 4.5 days "
                        "before kickoff, while its research was on prices at the close. Final paper record: 9 won v 6.9 priced on 29, "
                        "+22.6% after fees, z +0.91. Earlier live run (in Production 2026-10-11 to 2026-11-02, history): 4 won, 13 lost "
                        "on 17 settled, −4.3% after fees." + RETIRED_TAIL_2026_11_12)
# 2026-11-12 (Olu): La Liga under 1.5 in heavy mismatches, version 1 (liga_u15_dog), retired and replaced by version 2 (liga_u15_dog_24h, Sandbox paper,
# its own record from 2026-11-12). The selection is unchanged; v2 only bets inside 24 hours of kickoff. Why: v1 logged its bets a median 4 days
# before kickoff, where the under cost about 3c more than it did inside the last day. Never in Production. No new entries; rows stay.
LIGA_U15_DOG_RETIRED_WHY = ("Retired 2026-11-12 by Olu, replaced by La Liga under 1.5 in heavy mismatches v2 (liga_u15_dog_24h): the same "
                            "matches, bet inside 24 hours of kickoff. v1 placed its bets a median 4 days before kickoff, where the under "
                            "cost about 3c more than it did inside the last day. Final paper record: 3 won v 1.2 priced on 9, +112.2% "
                            "after fees. Never in Production." + RETIRED_TAIL_2026_11_12)
# 2026-11-16 (Olu): four Sandbox rules retired. No new entries; their rows stay on file and their open bets still settle.
RETIRED_TAIL_2026_11_16 = (" No new entries from 2026-11-16; its rows stay on file and its open bets still settle.")
U35_LOW_O15_RETIRED_WHY = "Retired Nov 16 by Olu: 23 settled, −6.6% after fees." + RETIRED_TAIL_2026_11_16
TEAM2_RANKED_CUP_RETIRED_WHY = ("Retired Nov 16 by Olu: Cups scope, 10 settled, −13.6% after fees. The Clubs scope is untouched." + RETIRED_TAIL_2026_11_16)
# Econ Daily near-certain 3h NO (Olu, 2026-11-06): paper since 2026-10-28, never traded live after that. No new entries from
# 2026-11-06 (daily_track.NC_RETIRED); its rows stay on file and its open bets still settle. The S&P near-certain NO stays.
ECON_NC_NO_RETIRED_WHY = ("Retired 2026-11-06 by Olu: no edge at 20 settled contracts on 16 market-days — 18 won v 18.1 priced, "
                          "−1.6% after fees. It was in Production 2026-10-20 to 2026-10-28, paper after that. No new entries from "
                          "2026-11-06; its rows stay on file and its open bets still settle.")
COMMOD_NC_NO_RETIRED_WHY = ("Retired 2026-11-08 by Olu: behind its prices at 13 market-days — 12–1, 12 won v 12.2 priced, "
                            "−2.6% after fees. Never in Production. No new entries from 2026-11-08; its rows stay on file and "
                            "its open bets still settle.")
CORNERS_TOTAL_UNDER_RETIRED_WHY = ("Retired 2026-11-22 by Olu: no edge at 30 settled matches — 11–19, 11 won v 11.4 priced, −15.7% after fees. It was in "
                                   "Production 2026-10-15 to 2026-10-27, paper after that. No new entries from 2026-11-22; its rows stay on file and its "
                                   "open bets still settle.")
COMMOD_FAV_BAND_RETIRED_WHY = ("Retired 2026-11-22 by Olu, and pulled from Production (a trial since 2026-11-12). Its fresh live record counted nothing: "
                               "in the 8 trading days from 2026-11-12 the follower placed no order, because every paper pick failed its own gates by the "
                               "time it read the book (the ask had left the 70-80c band at 81-84c, 85c with the fee, a 7c spread, 12 of 25 contracts, "
                               "the window shut, one no-fill). Its paper record: 65 won, 19 lost over 84 bets on 30 market-days; its October live run "
                               "stays on the page as history. No new entries from 2026-11-22; its rows stay on file and its open bets still settle.")
CRYPTO_FAV_BAND_V2_RETIRED_WHY = ("Retired 2026-11-22 by Olu: no edge at 10 market-days — 6–4, 6 won v 7.5 priced, −16.8% after fees. It is the rule retired "
                                  "2026-11-03 (15–8, −7.8%) run again, and the two Sandbox records together are 21–12 v about 24.7 priced. Never in "
                                  "Production. No new entries from 2026-11-22; its rows stay on file and its open bets still settle.")
COMMOD_NC_YES_RETIRED_WHY = ("Retired 2026-11-22 by Olu: behind its prices at 23 of 30 market-days — 20–3, −1.2% after fees. Never in "
                             "Production. No new entries from 2026-11-22; its rows stay on file and its open bets still settle.")
# Pinnacle's goal total v Kalshi's (Olu, 2026-11-20): pre-registered 2026-09-22, it never made a pick (0 of 30 on every scope), and the
# same test on the match winner found 0 of 57 quotes at 3pp. It was also the only thing still spending paced Odds API credit, and its
# "no paced credit left for this run" skips kept the Soccer card on Attention. No new entries, no paid call; its note and (empty) record stay.
PIN_TOTALS_RETIRED_WHY = ("Retired 2026-11-20 by Olu: no pick in 0 of 30 on every scope since it was pre-registered on 2026-09-22 (Clubs, Cups, "
                          "Internationals); the match-winner version found 0 of 57 quotes at 3pp. It makes no more paid Odds API calls. "
                          "No new entries from 2026-11-20; its rows stay on file and its open bets still settle.")
# The Turkey pair retired together: tests that replay them from before then re-enable them in-process.
TURKEY_RETIRED_ON_2026_11_04 = ("turkey_o25_dog|soccer_o25", "turkey_btts_dog|soccer_btts")

# The registry. `connected` is the honest bit: it says whether this run can actually
# reach the source, not whether the site exists.
SOURCES = {
    "polymarket_us": dict(
        label="Polymarket US", kind="Prediction market", connected=True,
        site="polymarket.us",
        sports=["tennis", "table_tennis", "boxing", "mma", "nfl", "cricket", "mlb"],
        note="The venue since 2026-09-13 — the regulated US exchange, open to US accounts. "
             "Its own midpoint is logged for the Brier column; it cannot beat its own price."),
    "polymarket": dict(
        label="Polymarket (international)", kind="Prediction market", connected=True,
        site="polymarket.com",
        # Listed explicitly. This was once "every domain except soccer", which silently
        # claimed climate, crypto and elections the moment those domains were added —
        # showing a source as covering markets it has never priced.
        sports=["table_tennis", "boxing", "nfl", "cricket", "mlb"],
        retired_sports={"tennis": "Eliminated 2026-09-21: fails in EVERY direction — backing its tennis picks lost 11.3% after fees on 15, and backing the other side lost 4.3%. It points neither way; it only pays the spread."},
        note="The venue until 2026-09-13, now a comparison source: its midpoint against the "
             "Polymarket US / Kalshi ask, backed at a 3pp disagreement like any exchange. "
             "Before the switch it was the benchmark and could not bet."),
    "kalshi": dict(
        label="Kalshi", kind="Prediction market", connected=True,
        site="kalshi.com", sports=["nfl", "tennis", "mlb"],
        note="A second regulated exchange. Where the two exchanges disagree, one of them "
             "is mispriced, and this is the lane that finds out which. MLB was retired "
             "2026-09-18 (1 won v 2.4 priced on 6 settled, z -1.23) and RE-OPENED "
             "2026-09-21 to measure its fade forward: backing the other side of its MLB "
             "picks ran +12.4% on 23 (z +0.85). Re-opened in the Sandbox only."),
    "espn_fpi": dict(
        label="ESPN FPI / Matchup Predictor", kind="Statistical model", connected=True,
        site="espn.com", sports=["mlb"],
        retired_sports={"nfl": ESPN_FPI_NFL_RETIRED_WHY},
        note="ESPN's own win probability (gameProjection). A pure model with no money "
             "behind it, which makes it the most likely of the four to be beatable."),
    "draftkings": dict(
        label="DraftKings (via ESPN)", kind="Sportsbook", connected=True,
        site="draftkings.com", sports=["nfl"],
        retired_sports={"mlb": "Eliminated 2026-09-21: fails in EVERY direction — backing its MLB picks lost 5.6% after fees on 7, and backing the other side lost 9.4%. A de-vigged book line is, by design, the market with its margin taken out — there is nothing left to disagree with."},
        note="Closing-ish moneyline, de-vigged to a fair probability. A sportsbook line "
             "is the hardest public number to beat, so this is the ceiling."),
    "covers": dict(
        label="Covers / OddsShark computer picks", kind="Tipster site", connected=False,
        retired="2026-10-01: MLB is eliminated. On the whole record, 105 settled, +0.7% "
                "gross, -1.8% after fees, fade -5.4%, behind the blind favourite at +0.7% "
                "v +3.4%. NFL is retired on its own record and is not eliminated: 35 settled, "
                "-13.0% after fees over a 17-day span, blind -11.0% v +5.6%, fade +11.0%, "
                "so the other side did not lose.",
        site="covers.com", sports=["nfl", "mlb"],
        note="A published computer pick per game, free and dated. It states a projected "
             "SCORE rather than a probability, so it is backed at the market price with "
             "no edge filter and gets no Brier column — a pick cannot be calibrated. MLB was "
             "retired 2026-09-18 (8 won v 9.4 priced on 16, z -0.73) and RE-OPENED 2026-09-21 "
             "to measure its fade forward (+8.0% on 24, z +0.49). That measurement is closed "
             "by the retirement above."),
    "cricket_consensus": dict(
        label="Cricket consensus (Oddspedia and Polymarket agree)", kind="Rule", connected=True,
        site="edge-machine", sports=[], retired_sports={"cricket": CRICKET_CONSENSUS_RETIRED_WHY},
        note="Pre-registered 2026-09-22, before it logged anything. Back a cricket match only "
             "where the two cricket sources with records — Oddspedia's community tips and "
             "Polymarket's international price — both back the same side, at the going price "
             "the moment they agree. Each source's side is its logged bet on that market, or this "
             "run's opinion read the way it would bet: Oddspedia's pick as it stands, Polymarket's "
             "price only where it clears the 3pp edge. Context, because it is thin: on the three "
             "matches both have bet so far they agreed twice and both won — but those two were "
             "the 0.07 and 0.11 longshots that make up nearly all of both records — and on the "
             "third they disagreed and Oddspedia was right. So this measures whether agreement "
             "is worth more than either source alone, from here on."),
    "oddspedia": dict(
        label="Oddspedia community tips", kind="Tipster site", connected=True,
        site="oddspedia.com", sports=[], retired_sports={"cricket": ODDSPEDIA_CRICKET_RETIRED_WHY},
        note="A public tipster community — named accounts with a visible record — "
             "reduced to a majority consensus per match, because its tipsters routinely "
             "take opposite sides of the same game. The only source found that tips the "
             "niche cricket Polymarket lists. Cloudflare-protected, so it comes through "
             "the headless browser. Tips carry no date, so each is resolved to the "
             "soonest fixture between those two sides."),
    "nws": dict(
        label="National Weather Service", kind="Forecaster", connected=False,
        retired="2026-10-01: eliminated. 77 city-days, -5.6% after fees, fade -1.2%, "
                "blind -1.5% v +3.1% backing the underdog. Behind the price under every "
                "CLIMATE_KEEP_RULE: first -27.8%, last -1.5%, best -21.0%.",
        site="weather.gov", sports=["climate"],
        note="The public forecast for each city, against Kalshi's temperature buckets for "
             "the same city and day. The one non-sport domain with a genuinely "
             "independent forecaster — and it settles overnight, so it reaches a readable "
             "sample in a week rather than months. Retired 2026-09-15 (12 won v 13.6 priced "
             "on 31, z -0.85: the forecast looked already priced in) and RE-OPENED 2026-09-21 "
             "to measure its fade forward: backing against its buckets ran +7.3% on 51 bets, "
             "35 independent outcomes, z +1.23 — the strongest fade among the retired pairs "
             "once its buckets are counted as the single draws they are."),
    "nws_fade": dict(
        label="National Weather Service, the other side", kind="Rule", connected=False,
        retired="2026-10-01: eliminated. 22 settled, -10.9% after fees, 15 won v 15.2 "
                "priced, and the fade loses on the current rule. Behind the price under "
                "every CLIMATE_KEEP_RULE: first -4.3%, last -9.4%, best -15.6%.",
        site="edge-machine", sports=["climate"],
        note="PAPER TEST, registered 2026-09-25, before it logged anything. Takes the other "
             "side of each pick the NWS lane would make, on the same market, at the same flat "
             "stake the tracker uses for every source. The follow lane is paused; this one is "
             "logged under its own source so the two records never pool. If the follow lane is "
             "turned back on, both may log the same city-day, and duplicate protection will "
             "not stop either one — it is per source. READ POINT: 100 settled independent "
             "outcomes, fixed now. One city-day is one outcome, because the buckets of a "
             "single ladder cannot all happen. Do not retune the side, the stake, or this "
             "number before that many independent outcomes have settled."),
    "btts_form_l10_fade": dict(
        label="BTTS form rule, faded · Clubs (back No)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_btts": "Retired 2026-10-24 by Olu: 12 won, 21 lost on 33 settled, -8.5% after "
                           "fees, z -0.11 -- the price, and no edge." + RETIRED_TAIL},
        note="REGISTERED 2026-10-11 by Olu, before it logged anything. The other side of "
             "btts_form_l10 on Clubs: the same matches (both teams saw both teams score in 7+ "
             "of their last 10 competitive games, ESPN results strictly before kickoff), "
             "backing NO at the Kalshi No ask instead of Yes. Why: the follow side went 11-10 "
             "on 21 settled at -20.7% after fees, and backing No on those same bets made +19.7% "
             "after fees per contract (+20.4% at $100 a bet), z +0.91. That record is the "
             "reason for looking and counts toward nothing here; this record starts empty. "
             "Nothing about the selection is retuned: only the side changes."),
    "team2_ranked_fade": dict(
        label="Favourite to score 2+, ranked, faded · Internationals (back under 2)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_team2_intl": TEAM2_RANKED_FADE_INTL_RETIRED_WHY},
        note="REGISTERED 2026-10-11 by Olu, before it logged anything. The other side of "
             "team2_ranked on Internationals: the same day's top 2 favourites by margin (5pp+, "
             "low blocks skipped), backing NO on 'favourite scores 2+' at the Kalshi No ask. "
             "Why: the follow side went 8-17 on 25 settled at -42.6% after fees, and backing "
             "No on those same bets made +19.0% after fees per contract (+20.3% at $100 a bet), "
             "z +1.30. That record is the reason for looking and counts toward nothing here; "
             "this record starts empty. Nothing about the selection is retuned: only the side "
             "changes."),
    "btts_market": dict(
        label="Kalshi BTTS price (every match)", kind="Baseline", connected=True,
        site="kalshi.com", sports=["soccer_btts", "soccer_btts_cup", "soccer_btts_intl"],
        note="The market's own midpoint on every Kalshi both-teams-to-score market the Sandbox "
             "lists. Never bets. It is the population a BTTS rule is judged against: what "
             "backing Yes on every match would have made over the same period."),
    "btts_form_l10": dict(
        label="BTTS form rule (both teams 7+ of last 10)", kind="Rule", connected=True,
        site="edge-machine", sports=["soccer_btts_intl"], baseline="population",
        retired_sports={
            "soccer_btts_cup": "Retired 2026-12-04 by Olu: dead. No bet since it was registered on 2026-09-16, so there is no record to read." + RETIRED_TAIL_2026_12_04,
            "soccer_btts": "Retired 2026-10-11 by Olu and FADED: 11 won, 10 lost on 21 settled, "
                           "-20.7% after fees, while the other side of the same bets made +19.7% "
                           "after fees per contract (+20.4% at $100 a bet). The Clubs scope now "
                           "runs as btts_form_l10_fade, backing No, on a fresh record."},
        note="Pre-registered 2026-09-13, with no fitted number. Back Yes at the Kalshi ask on "
             "every match where BOTH teams saw both teams score in at least 7 of their last 10 "
             "competitive games (ESPN results strictly before kickoff). Found in research: "
             "+10pp over the teams' own earlier rate on 77 matches, but inside one period, not "
             "significant across the rules tried, and on 14 priced matches the market already "
             "charged for it. The Sandbox decides."),
    "tennis_fav_band": dict(
        label="Tennis favourite-band rule (priced 0.77-0.81)", kind="Rule", connected=False,
        retired="2026-09-27: the narrowed band's out-of-sample test came back flat. 70 settled "
                "since the 2026-09-24 reset, 55 won against 55.0 priced — the price exactly, so "
                "the fees are the whole result. Backing the other side of those bets loses 23%, "
                "which is the shape of a lane carrying no information rather than one facing the "
                "wrong way. The wide-band record that preceded it was not evidence for this "
                "band: of the 575 bets ever struck, 87% of the excess wins came from three days "
                "in the first week (Sep 15/16/18 = +11.06 of +12.68), and 380 bets since Sep 19 "
                "returned +0.56%. A repeat-player cut was checked before retiring, because the "
                "same players kept reappearing and winning: a player's 2nd-or-later appearance "
                "returned +8.71% after fees on 105 bets, z +2.10 — but 83 of those 105 were "
                "struck in the OLD 0.75-0.90 band, only 22 in this one, and those 22 ran -2.61%. "
                "Part of that effect is also mechanical: winning a first bet doubles a player's "
                "chance of reappearing (22% against 8%), so pooling their first bet into the "
                "repeat group imports wins by construction. Not built, at 1.6 bets a day it "
                "would need a month to read. NOTE the legs live on: tennis_fav_band_3h and the "
                "six combo lanes cut baskets from this same band and are unaffected by this "
                "retirement.",
        site="edge-machine", sports=["tennis"], baseline="favourite_population",
        note="NARROWED AGAIN 2026-09-24 to 0.77-0.81, and the clock reset with it. The 0.75-0.77 slice was the whole problem: on 220 settled bets in the 0.75-0.80 band it returned -1.03% alone (74.7% hit against a 75.5c average ask), while 0.77-0.81 returned +9.83% (86.2%, z +2.36) and was the ONLY slice positive in both halves of the record (+11.8% then +7.8%); 0.75-0.77 went -8.3% then +7.0% and every band above 0.81 flipped sign. Weak part stated: that band was chosen after looking at five, and both halves are the same eleven days and largely the same tournaments, so it is a defensible narrowing rather than a proven one — hence the reset. Each quote now also carries its TOUR (S.tennis_tier), which is not a rule: the pre-registered question, fixed today and read in four weeks, is whether a favourite in a shallower field beats the same price in a deeper one. Today that is directionally right and unreadable — ITF men +4.30% on 185, WTA -3.87% on 55 — and contradicted by ATP at +23.99% on 27 bets with no losses, which is what luck looks like. EARLIER: NARROWED AND RESET 2026-09-23, counting from zero. Back the player the exchange "
             "prices between 0.75 and 0.80 (the ask), on every tennis match the Sandbox lists. "
             "It ran on 0.75-0.90 from 2026-09-14 and reached 377-69 over 446 settled, +2.63% "
             "after fees, z +1.68 — but the edge was not spread across that band. 0.75-0.80 "
             "returned +5.5% (149 won v 139.1 priced, z +1.75) on 181 bets; 0.80-0.90 returned "
             "+0.7% on the other 265, which is flat. That is the REVERSE of the "
             "favourite-longshot bias the rule was built on, which says the bias grows as the "
             "price shortens. Two things follow and both are unwelcome: the narrowing was found "
             "IN this record, so it is a fitted claim that none of those 446 bets can test, and "
             "the rule's stated mechanism did not survive its own data. So it left Production "
             "the same day and starts again at zero; the old record stays on file under "
             "Reference. The closing prices were the warning all along — -0.85c a bet over 437 "
             "closes, t −3.66, the market drifting away from its picks while the win record "
             "said otherwise. Judged against backing the favourite on every match over the same "
             "period, so it only counts if this band beats favourites in general."),
    "tennis_fav_band_3h": dict(
        label="Tennis favourite band, entered within 3 hours of the start", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis": "Retired 2026-10-24 by Olu: 72 won, 25 lost (+3 no result) on 97 settled "
                      "since its 2026-10-02 reset, -4.9% after fees, z -0.54 -- no edge. Paused "
                      "since 2026-10-14." + RETIRED_TAIL},
        note=(
             'PAPER TEST, registered 2026-09-25. Back the player priced 0.70-0.85, only when the entry '
             'is within 3 hours of the scheduled start. The tour has to be ATP, WTA Doubles, or UTR. '
             'The basket lanes cut the same 0.70-0.85 legs. The window stays 3 hours. Why the window: '
             'closing-line value on the band was about -1.2c on entries 3 or more hours before the '
             'start, and about -0.3c on entries inside 3 hours (in-band n=90, +11.8% after fees). '
             'TOURS, chosen 2026-10-02 by looking at the 648 distinct contests already logged (27 that '
             'the parent lane and this lane both bet, counted once). On the 18 days those contests '
             'cover, that was 36.0 contests a day, and the kept tours were 4.3. Kept: ATP, WTA '
             'Doubles, UTR, 78 contests, z +2.76 before fees. That z is a selected-group z. It is not '
             'a significance test and must not be quoted as one. 2026-10-02T05:00:00Z is the looked-at '
             'cutoff for those 648 contests, not the page record. Those 648 contests are the reason '
             'for looking, not evidence, and they count toward nothing here. No mechanism is claimed. '
             'ATP is the deepest field here and UTR the shallowest, with four flatter tours between '
             'them, and the idea that a deeper field prices better does not survive UTR. WTA Doubles '
             'rests on 9 contests, ROI +12.0% after fees: a direction, not a result, and the first of '
             'the three to be readable or to fail. A flat $100 stake on the opposite side at its own '
             'price, after fees, returned -60.6% on those 9, -24.1% on the whole band (z -2.88 on the '
             'fade prices before fees) and -68.7% on the kept set (z -3.06 on the fade prices before '
             'fees). The units of P/L beside each tour (ATP +6.35, UTR +2.45, WTA Doubles +0.96) and '
             'the z on the side that was backed are before fees: one contract, pay the price, receive '
             "1. A Polymarket US match filed under the atp league is ATP only when Kalshi's ATP series "
             'lists the same two players. A Challenger listing, or no listing, is not ATP. A Kalshi '
             'start is inside the 3-hour window only when Tennis Explorer has confirmed it; an '
             'estimate is unknown and is not a bet.'),
        changes=[
            (
                'BAND WIDENED 2026-10-04 from 0.77-0.81 to 0.70-0.85: the lane is tour-specific, the '
                "narrow band was cut on every tour's record, and on the kept tours it left about one "
                'contest a day. The page record restarts at 2026-10-02T16:34:37Z, the merge that put the '
                'narrowed selection on main. No kept-tour bet was logged between that restart and the '
                'widening, so the record from the restart is the wide band only and is not reset again. '
                'Two kept-tour bets logged after the rule was written and before that merge stay on file '
                'under the old rule and do not count in the record.')],
        frozen="2026-10-08"),
    "tennis_combo2": dict(
        label="Tennis 2-leg combo (favourite-band legs)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis_combo": "Retired 2026-10-29 by Olu: frozen at fair, won exactly what its prices implied "
                            "(10 won v 9.9 priced, +1.1% after fees, 17 settled of the 30 needed)."
                            + RETIRED_TAIL_2026_10_29},
        note=(
             "Cut each day's favourite-band legs, in start-time order, into consecutive baskets of 2 "
             'and buy each basket as ONE combo contract, which pays only if all 2 win. A combo '
             "multiplies a rule's edge rather than averaging it: at m = 1.042 over 238 settled "
             'single-leg bets, 2 legs would run at 8.5% over the price it pays — and at about the same '
             'multiple BELOW it if that edge is really zero, which is why this is in the Sandbox and '
             "not in Production. Kalshi's RFQ was measured first: on 20 real baskets it quoted a "
             'median 0.84% over the product of the legs, far inside the 8.5% the edge could absorb. '
             'The price here is that product plus the measured markup, not a live quote. Judged '
             'against the SAME legs bet singly — the only question a combo asks is whether bundling '
             'beats betting them one at a time, and that comparison is the single-leg tennis record '
             'sitting beside it. Each leg sits in one basket of each size and baskets share no match, '
             'so each is an independent result, judged per basket like the single-leg rule.'),
        changes=[
            (
                'WIDENED AND RESET 2026-10-04: legs are priced 0.70-0.85, the band tennis_fav_band_3h '
                'backs, and a basket logged before TENNIS_COMBO_BAND_SINCE counts toward nothing here and '
                'stays on file -- a basket of wide legs is a different contract.'),
            (
                'FROM 2026-10-02 a leg is kept only when its tour is ATP, WTA Doubles, or UTR, the same '
                'tours tennis_fav_band_3h keeps. A basket logged before 2026-10-02T05:00:00Z counts '
                'toward nothing here and stays on file.'),
            (
                'NARROWED AND RESET AGAIN 2026-09-24 with the single-leg rule it wraps: its legs are now '
                'priced 0.77-0.81 (0.75-0.80 from 2026-09-23, 0.75-0.90 before), so a basket struck '
                'before that date counts toward nothing here and stays on file under Reference — a basket '
                'of narrow legs is a different contract.'),
            (
                'Changed 2026-09-21 after two baskets: it first built ONE basket a day from the first '
                'legs and left ~55 of ~60 eligible legs unused, so it could not be read for a month.')],
        frozen="2026-10-08"),
    "tennis_combo3": dict(
        label="Tennis 3-leg combo (favourite-band legs)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis_combo": "Retired 2026-10-24 by Olu: no basket since its 2026-10-04 reset, and "
                            "paused since 2026-10-14. It never fired on the current record." + RETIRED_TAIL},
        note=(
             "Cut each day's favourite-band legs, in start-time order, into consecutive baskets of 3 "
             'and buy each basket as ONE combo contract, which pays only if all 3 win. A combo '
             "multiplies a rule's edge rather than averaging it: at m = 1.042 over 238 settled "
             'single-leg bets, 3 legs would run at 13.1% over the price it pays — and at about the '
             'same multiple BELOW it if that edge is really zero, which is why this is in the Sandbox '
             "and not in Production. Kalshi's RFQ was measured first: on 20 real baskets it quoted a "
             'median 1.06% over the product of the legs, far inside the 13.1% the edge could absorb. '
             'The price here is that product plus the measured markup, not a live quote. Judged '
             'against the SAME legs bet singly — the only question a combo asks is whether bundling '
             'beats betting them one at a time, and that comparison is the single-leg tennis record '
             'sitting beside it. Each leg sits in one basket of each size and baskets share no match, '
             'so each is an independent result, judged per basket like the single-leg rule.'),
        changes=[
            (
                'WIDENED AND RESET 2026-10-04: legs are priced 0.70-0.85, the band tennis_fav_band_3h '
                'backs, and a basket logged before TENNIS_COMBO_BAND_SINCE counts toward nothing here and '
                'stays on file -- a basket of wide legs is a different contract.'),
            (
                'FROM 2026-10-02 a leg is kept only when its tour is ATP, WTA Doubles, or UTR, the same '
                'tours tennis_fav_band_3h keeps. A basket logged before 2026-10-02T05:00:00Z counts '
                'toward nothing here and stays on file.'),
            (
                'NARROWED AND RESET AGAIN 2026-09-24 with the single-leg rule it wraps: its legs are now '
                'priced 0.77-0.81 (0.75-0.80 from 2026-09-23, 0.75-0.90 before), so a basket struck '
                'before that date counts toward nothing here and stays on file under Reference — a basket '
                'of narrow legs is a different contract.'),
            (
                'Changed 2026-09-21 after two baskets: it first built ONE basket a day from the first '
                'legs and left ~55 of ~60 eligible legs unused, so it could not be read for a month.')],
        frozen="2026-10-08"),
    "tennis_combo4": dict(
        label="Tennis 4-leg combo (favourite-band legs)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis_combo": "Retired 2026-10-24 by Olu: never built a basket, and paused since "
                            "2026-10-14." + RETIRED_TAIL},
        note=(
             "The same construction as the 2- and 3-leg rules at four legs: each day's favourite-band "
             'legs, in start-time order, cut into consecutive baskets of four, each bought as ONE '
             'combo contract that pays only if all four win. At m = 1.042 a leg, four legs would run '
             'at about 1.18 over the price — and about as far below it if that edge is really zero. '
             "Kalshi's RFQ was measured first: 12 real baskets, 12-18 market makers each, a median "
             '0.66% over the product of the legs. The price logged is that product plus the measured '
             'markup. Each leg sits in one 4-leg basket and baskets share no match, so each is an '
             'independent result, judged per basket.'),
        changes=[
            (
                'WIDENED AND RESET 2026-10-04: legs are priced 0.70-0.85, the band tennis_fav_band_3h '
                'backs, and a basket logged before TENNIS_COMBO_BAND_SINCE counts toward nothing here and '
                'stays on file -- a basket of wide legs is a different contract.'),
            (
                'FROM 2026-10-02 a leg is kept only when its tour is ATP, WTA Doubles, or UTR, the same '
                'tours tennis_fav_band_3h keeps. A basket logged before 2026-10-02T05:00:00Z counts '
                'toward nothing here and stays on file.'),
            (
                'NARROWED AND RESET AGAIN 2026-09-24 with the single-leg rule it wraps: its legs are now '
                'priced 0.77-0.81 (0.75-0.80 from 2026-09-23, 0.75-0.90 before), so a basket struck '
                'before that date counts toward nothing here and stays on file under Reference.')],
        frozen="2026-10-08"),
    "pm_combo2": dict(
        label="Tennis 2-leg combo on Polymarket US", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis_pmcombo": "Retired 2026-10-24 by Olu: 17 won, 15 lost (+4 no result) on 32 "
                              "settled baskets since its 2026-10-04 reset, -12.3% after fees, "
                              "z -0.81 -- no edge. Paused since 2026-10-14." + RETIRED_TAIL},
        note=(
             'PRE-REGISTERED 2026-09-24. The same basket the Kalshi combo rules build, cut from '
             'Polymarket US legs instead. Built because that is where the legs are: after the '
             '2026-09-23 band narrowing the tennis rule picked 15 of 15 on Polymarket US, and the '
             'Kalshi basket lane went to zero for want of in-band Kalshi legs. In the 0.75-0.80 band '
             'it was measured in (the legs follow the single-leg rule and moved to 0.77-0.81 on '
             '2026-09-24, so re-measure) Polymarket US supplied 14.6 in-band legs a day against '
             "Kalshi's 6.3, and returned +6.86% gross a leg (n=146) against Kalshi's +5.45% (n=58). "
             'NEITHER of those leg edges is significant (t +1.66 and +0.81), and a basket multiplies '
             'the error as surely as the edge: if the true edge is zero this does not return zero, it '
             'loses the wrapper and the fee every time. That is what this lane is for and why it '
             'starts here and not in Production. The price is the product of the legs plus '
             'PM_COMBO_MARKUP -- a MODEL, and a thin one: the 2-leg markup comes from a single '
             'pre-match quote read live on 2026-09-24 (2.69% over the product), against the 20 baskets '
             "behind Kalshi's. Re-measure it."),
        changes=[
            (
                'WIDENED AND RESET 2026-10-04: legs are priced 0.70-0.85, the band tennis_fav_band_3h '
                'backs, and a basket logged before TENNIS_COMBO_BAND_SINCE counts toward nothing here and '
                'stays on file -- a basket of wide legs is a different contract.'),
            (
                'FROM 2026-10-02 a leg is kept only when its tour is ATP, WTA Doubles, or UTR, the same '
                'tours tennis_fav_band_3h keeps. A basket logged before 2026-10-02T05:00:00Z counts '
                'toward nothing here and stays on file.')],
        frozen="2026-10-08"),
    "pm_combo3": dict(
        label="Tennis 3-leg combo on Polymarket US", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis_pmcombo": "Retired 2026-10-24 by Olu: never built a basket, and paused since "
                              "2026-10-14." + RETIRED_TAIL},
        note=(
             "PRE-REGISTERED 2026-09-24. Three legs of the same construction -- each day's in-band "
             'Polymarket US legs in start-time order, cut into consecutive baskets of three, each '
             'bought as ONE combo contract paying only if all three win. Its 3-leg markup is NOT '
             "measured: it is extrapolated from the single 2-leg reading on the shape Kalshi's own "
             'constants showed from two legs to three, so the price is the weakest part of this lane '
             'and the first thing to firm up. Judged against the same legs bet singly, which is the '
             'only question a basket asks.'),
        changes=[
            (
                'WIDENED AND RESET 2026-10-04: legs are priced 0.70-0.85, the band tennis_fav_band_3h '
                'backs, and a basket logged before TENNIS_COMBO_BAND_SINCE counts toward nothing here and '
                'stays on file -- a basket of wide legs is a different contract.'),
            (
                'FROM 2026-10-02 a leg is kept only when its tour is ATP, WTA Doubles, or UTR, the same '
                'tours tennis_fav_band_3h keeps. A basket logged before 2026-10-02T05:00:00Z counts '
                'toward nothing here and stays on file.')],
        frozen="2026-10-08"),
    "pm_combo4": dict(
        label="Tennis 4-leg combo on Polymarket US", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "tennis_pmcombo": "Retired 2026-10-24 by Olu: no basket since its 2026-10-03 reset "
                              "(4 before it, out of Production 2026-10-03), and paused since "
                              "2026-10-14." + RETIRED_TAIL},
        note=(
             'PRE-REGISTERED 2026-09-24. Four legs, same construction, same extrapolated and '
             'unmeasured markup as the 3-leg rule. Four legs compound both the edge and the error '
             'hardest, so this is the rung that answers soonest whether the leg edge is real -- in '
             'either direction.'),
        changes=[
            (
                'WIDENED 2026-10-04: new legs are priced 0.70-0.85, the band tennis_fav_band_3h backs. It '
                'has logged no basket since it left Production on 2026-10-03, so no record mixes the two '
                'bands.'),
            (
                'FROM 2026-10-02 a new basket keeps a leg only when its tour is ATP, WTA Doubles, or UTR, '
                'the same tours tennis_fav_band_3h keeps. The Production record already on file is the '
                'judged record.')],
        frozen="2026-10-08"),
    "tt_band_55_60": dict(
        label="Table tennis 0.55-0.60 band (confirmation test)", kind="Rule", connected=False, retired='2026-09-15: the confirmation test answered — on new matches 36 won v 36.3 priced (64 settled, z -0.08, -1.1%). The early spike was noise.',
        site="edge-machine", sports=["table_tennis"], baseline="favourite_population",
        note="Pre-registered 2026-09-14 as a CONFIRMATION test, not a finding. In the first 129 "
             "settled table tennis matches (Sep 13-14, nearly all Setka Cup) players priced "
             "0.55-0.60 won 78.8% against 57.2% priced (+34.5%, z +2.51 on 33) while the bands "
             "either side lost 15-25% — one spike among 11 bands, which chance produces about "
             "that often. Backed on every new match from here to see whether it holds; if it "
             "is noise it will sit at the price. Judged against backing every favourite."),
    "mma_fav_band": dict(
        label="MMA favourite-band rule (priced 0.75-0.90)", kind="Rule", connected=True,
        site="edge-machine", sports=["mma"], baseline="favourite_population",
        note="Pre-registered 2026-09-14: the tennis favourite-band rule applied unchanged to "
             "MMA — back the fighter the exchange prices between 0.75 and 0.90. Not fitted on "
             "MMA at all: the Sandbox had no settled, priced MMA fight when it was added, so "
             "this is a clean test of whether the favourite-longshot bias carries across sports. "
             "Judged against backing the favourite in every fight over the same period. MMA "
             "lists only a handful of fights a week, so it will take months to read."),
    "mlb_fade_streak": dict(
        label="MLB fade-the-streak rule (cold team v hot team, last 10)", kind="Rule",
        connected=True, site="edge-machine", sports=["mlb"],
        note="Pre-registered 2026-09-14. Back the team that won 3 or fewer of its last 10 games "
             "when it plays a team that won 7 or more of its last 10 (regular season, each with "
             "20+ games played, MLB Stats API results strictly before first pitch). Research on "
             "every 2025 and 2026 game at Kalshi's last price before first pitch: the hot team was "
             "priced ~57% and won 51-56%, so backing the cold team made +3.0% on 239 games in "
             "2025 and +4.6% on 149 in 2026 — found in one season, repeated in the next, but "
             "small (z +0.1 and +1.1). Judged against backing the favourite and the underdog on "
             "the same games. Retired 2026-09-18 (2 won v 2.8 priced on 7, z -0.64) and RE-OPENED "
             "2026-09-21 to measure its fade forward (+25.3% on 8, z +0.96). Note what that fade "
             "is: this rule already fades the hot team, so fading IT backs the hot team — which "
             "is close to backing the favourite, a blind rule it is judged against anyway."),
    "goals_market": dict(
        label="Kalshi goals price (every match)", kind="Baseline", connected=True,
        site="kalshi.com", sports=list(GOALS_SPORTS_ALL),
        note="The market's own midpoint on every Kalshi over-1.5 and team-total market the "
             "Sandbox lists. Never bets. The population each goals rule is judged against: "
             "backing Yes on every listed match of that market over the same period."),
    "o15_form_l10": dict(
        label="Over 1.5 form rule (both teams 9+ of last 10)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_o15": "Retired 2026-10-24 by Olu: 28 won, 6 lost on 34 settled since its "
                          "2026-09-21 reset, -5.7% after fees, z -0.68 -- an 82% hit rate bought at "
                          "an average 0.86 is a losing one." + RETIRED_TAIL,
            "soccer_o15_cup": "Retired 2026-10-24 by Olu with the Clubs scope. Paused before it "
                              "logged a bet, so it has no record.",
            "soccer_o15_intl": "Retired 2026-10-24 by Olu with the Clubs scope: 4 won, 3 lost on 7 "
                               "settled, -26.1% after fees; already paused, its last entry 2026-09-24."},
        note="Pre-registered 2026-09-14 from research fixed before it ran. Back over 1.5 at the "
             "Kalshi ask where BOTH teams' games went over 1.5 in at least 9 of their last 10 "
             "competitive games (10+ games each, ESPN results strictly before kickoff). "
             "Research: 92.9% on 84 matches against the teams' own earlier 81.4%. At real "
             "Kalshi prices in its first week, +2.0% on 20 — the market charges for most of it. "
             "The same rule selects the Leads board's over-1.5 cards since 2026-09-14."),
    "team2_ranked": dict(
        label="Favourite to score 2+, ranked by margin (top 2, 5pp+)", kind="Rule", connected=True,
        site="edge-machine", sports=[],
        retired_sports={
            "soccer_team2": TEAM2_RANKED_CLUBS_RETIRED_WHY,
            "soccer_team2_cup": TEAM2_RANKED_CUP_RETIRED_WHY,
            "soccer_team2_intl": "Retired 2026-10-11 by Olu and FADED: 8 won, 17 lost on 25 "
                                 "settled, -42.6% after fees, while the other side of the same "
                                 "bets made +19.0% after fees per contract (+20.3% at $100 a "
                                 "bet). The Internationals scope now runs as team2_ranked_fade, "
                                 "backing No, on a fresh record."},
        baseline="population",
        note="PRE-REGISTERED 2026-09-24, before it logged anything. This market has the widest "
             "rankable spread measured here: on 11,152 priced matches the favourite scores "
             "twice 40.3% of the time at a 0.30-0.40 win price and 80.0% at 0.80+, rising "
             "monotonically (+35.4pp end to end, z +20.1, against +12.7pp for over 1.5). AND "
             "RANKING ON THAT WOULD STILL LOSE, which is why it does not. Joining 92 real "
             "Kalshi asks to their own fixture's winner book: a 0.75+ favourite is asked 0.766 "
             "against a true 0.780, a 0.65-0.75 one is asked 0.709 against 0.653, and the mean "
             "margin across all 92 is -3.53pp — the vig, almost exactly. Taking the day's two "
             "biggest mismatches buys at a loss on average however well mismatch predicts. So "
             "it ranks on MARGIN: what the fixture's own winner price says the market is "
             "worth (TEAM2_RATE_BY_FAV, a coarse empirical lookup, not a goals forecast of "
             "ours — the market supplies the probability and only the mapping is ours) minus "
             "what it costs. The top of the board by margin is not the top by mismatch: the "
             "best of those 92 was Malta at a 0.41 favourite priced 0.30 (+16.3pp), which a "
             "mismatch ranker would never have looked at. It fires RARELY on purpose — 15.2% "
             "of the 92 cleared 5pp and 6.5% cleared 8pp, about 1.3 and 0.5 a day — because a "
             "rule firing twice a day here would be buying the -3.53pp average. The low-block "
             "exclusion carries over and fits tighter than it did for over 1.5: a favourite "
             "needs its opponent to concede TWICE. Judged against backing Yes on every listed "
             "score-2+ market."),
    "o15_ranked": dict(
        label="Over 1.5, ranked: the day's top 2 mismatches under 0.80", kind="Rule", connected=True,
        # Internationals only from 2026-10-24: that scope is in Production and is untouched.
        site="edge-machine", sports=["soccer_o15_intl"],
        retired_sports={
            "soccer_o15": "Retired 2026-10-24 by Olu, after leaving Production on 2026-10-21: 16 "
                          "won, 5 lost on 21 settled, -3.0% after fees, z -0.16 -- exactly the "
                          "price." + RETIRED_TAIL,
            "soccer_o15_cup": "Retired 2026-10-24 by Olu: 11 won, 6 lost on 17 settled, -18.2% "
                              "after fees, z -1.30." + RETIRED_TAIL},
        baseline="population",
        note="PRE-REGISTERED 2026-09-24, before it logged anything. Every other over-1.5 rule "
             "here is a THRESHOLD -- it takes every match clearing a bar and lands on their "
             "average, which on five seasons is 81.4% against an ask that has averaged 0.850 "
             "and demands 85%. That loses by construction, and o15_form_l10's live -10.4% on "
             "25 bets is what it looks like. This one RANKS: on 401 matchdays with a 20+ "
             "candidate pool (median 45 games), the whole field hit 77.0%, the top 10 80.8%, "
             "the top 2 82.7%, the top 1 84.5% -- ranking is worth ~7.5pp over taking the "
             "board. It ranks on MISMATCH, not on a good fixture: over 1.5 runs 73.7% where "
             "the favourite is 0.30-0.40 and 87.5% where it is 0.80+, monotonically, and "
             "matches with every price above 2.00 go over 4.67pp LESS often than ones with a "
             "clear favourite (z -5.79). The marquee tie is the worst candidate on the board. "
             "The signal is ALREADY PRICED -- against the market's own de-vigged fair the "
             "mismatch buckets sit at +0.81, -0.05, +1.13, +1.08 and -0.58pp, none at z 1.1 "
             "-- so the rule can only earn by paying less than a ranked candidate is worth, "
             "which is what the 0.80 ceiling is for. Backtested at 0.80 the top 2 return "
             "+3.3% and the top 1 +5.7%, against -2.7% and -0.5% at 0.85. Stated plainly: "
             "that backtest ranks on the same five seasons everything else here was fitted "
             "on, so it is a reason to run the rule, not a result. Judged against backing Yes "
             "on every listed over-1.5 market, which is the only question it asks."),
    "o15_cup_mismatch": dict(
        label="Cup mismatch over 1.5 rule (favourite 0.70+ to win)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_o15_cup": "Retired 2026-10-24 by Olu: 15 won, 9 lost on 24 settled, -27.7% "
                              "after fees, z -2.96 -- the mismatch tells the cup over price "
                              "nothing it does not already hold." + RETIRED_TAIL},
        note="Pre-registered 2026-09-21, before it logged anything. Back over 1.5 at the Kalshi "
             "ask in any cup tie the Sandbox lists where one side's own price to win outright is "
             "0.70 or more at the midpoint, read from the same tie's match-winner markets in the "
             "same run. The claim: a mismatch produces goals, and the market prices a cup tie's "
             "goals too much like a league match's. Where it came from matters, so it is stated: "
             "23 Taça de Portugal over-1.5 markets in one week went over 20 times against 18.1 "
             "priced (z +0.98), and that competition was the only place a cheap-over pattern "
             "survived — found by slicing a sample, which proves nothing. So it applies to every "
             "cup, not only Portugal's, with no cap on the over price. Judged against backing "
             "over 1.5 on every cup tie, so it only counts if the mismatch tells the market "
             "something its over price does not already hold."),
    "team1_form_l5": dict(
        label="Team scores 1+ form rule (5/5 scored, opponent 5/5 conceded)", kind="Rule",
        connected=True, site="edge-machine", sports=["soccer_team1_intl"], baseline="population",
        retired_sports={
            "soccer_team1_cup": TEAM1_CUP_RETIRED_WHY,
            "soccer_team1": "Retired 2026-10-14 by Olu, and out of Production: 21 won, 4 lost on 25 "
                            "settled, -1.5% after fees (-6.0% on 21 since it entered Production), "
                            "and the other side of the same bets lost too (-27.4% after fees per "
                            "contract). It points neither way."},
        note="Pre-registered 2026-09-14. Back a side to score at the Kalshi ask where it "
             "scored in each of its last 5 competitive games and its opponent conceded in each "
             "of theirs (10+ games each). Research: 91.9% on 99 team-games against 77.9% own "
             "earlier rate; 10 of 10 at real Kalshi prices (avg 0.84) in its first week. "
             "In Production since 2026-09-18, moved by hand."),
    "p05_unbeaten": dict(
        label="Team +0.5 unbeaten rule (unbeaten 8+/10, opponent won ≤3/10)", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_p05_cup": P05_UNBEATEN_CUPS_RETIRED_WHY,
            "soccer_p05": "Retired 2026-10-14 by Olu: 34 won, 11 lost, 1 no result on 46 settled, "
                          "-5.3% after fees, and the other side of the same bets lost too (-4.7% "
                          "after fees per contract, -20.5% at $100 a bet). It loses both ways.",
            "soccer_p05_intl": "Retired 2026-10-14 by Olu: 22 won, 4 lost on 26 settled, 0.0% after "
                               "fees, and the other side lost -29.0% after fees per contract. No "
                               "edge in either direction."},
        note="Pre-registered 2026-09-14. Back a team not to lose (+0.5: No on Kalshi's market for "
             "its opponent to win) where the team is unbeaten in 8+ of its last 10 games in this "
             "competition and the opponent won 3 or fewer of its last 10 there (HOF's windows, "
             "10+ games each, ESPN results before kickoff). Research: 82.5% on 97 against the "
             "teams' own earlier 70.6% (z +2.56); none of 1,000 shuffled worlds produced a spread "
             "rule this strong across the six tried; at Kalshi's price just before kickoff 54 of "
             "64 won at ~77% (+11.2% after fees). 37 of those 64 were MLS. Judged against backing "
             "No on every Kalshi win market over the same period."),
    "cmd_market": dict(
        label="Kalshi commodity price (every listed strike)", kind="Baseline", connected=True,
        site="kalshi.com", sports=["commodities"],
        note="The midpoint on every daily oil, metal, gas and gasoline strike this board "
             "lists, logged 6+ hours before it closes. Never a bet — it is the population "
             "the tail rule is measured against, and the answer to 'is this market simply "
             "efficient?' It was: backing whichever side the market favoured won 87.7% "
             "against an 87.5% price over 61 days."),
    "cmd_tail": dict(
        label="Commodity far-tail rule (priced 0.97-0.995)", kind="Rule", connected=False,
        retired="2026-09-21: replaced by the AAA gasoline no-change rule. It was ahead of the "
                "price (+1.9% after fees) but by design backed the near-certain side of every "
                "strike on every ladder: 200-360 bets a day, 442 across 3 market-days, each "
                "risking about 98c to make 2c. Chasing pennies at that volume is not a strategy "
                "worth reading, however long it runs.",
        site="edge-machine", sports=["commodities"], baseline="population",
        note="Pre-registered 2026-09-18. Back the near-certain side of a daily commodity "
             "strike — WTI, Brent, gold, silver, copper, natural gas or AAA retail gasoline — "
             "where it is priced 0.97-0.995 with a two-sided book. Research over 61 days: "
             "99.3% on 778 bets against a 98.3% price, +1.0% after fees; clustered by day and "
             "resampled, +0.3% to +1.5% with no losing world; steady in both halves and at "
             "every band from 0.95 up. The 0.90-0.97 band returned -1.3%, so this is the tail "
             "specifically, not 'back favourites'. It is SELLING TAIL RISK for a penny: five "
             "of 778 bets lost and each cost about sixty wins, in two months that held no "
             "commodity shock. Logged and measured in the Sandbox only."),
    "gas_nochange": dict(
        label="AAA gasoline no-change rule (one bet a day)", kind="Rule", connected=True,
        site="edge-machine", sports=["commodities"], baseline="population", one_per_day=True,
        note="Pre-registered 2026-09-21, before it logged anything. On Kalshi's national AAA "
             "gasoline ladder, project today's figure at yesterday's — no change — and back the "
             "one strike that projection beats by 5c after fees, at an ask of 0.25-0.80, in the "
             "last hours before the ladder closes. At most one bet a day. How it was found is "
             "stated because it decides how far to trust it: AAA gas trends (same direction as "
             "the day before on 78% of 68 days), so a rule betting the trend CONTINUES was "
             "pre-registered first, and it failed — -18.0% following on 39 bets, +2.4% fading: "
             "the market already prices the trend. This variant, projecting no change, ran "
             "+15.0% following and -21.3% fading on 34 (z +1.00), which would mean the market "
             "over-extrapolates the trend. It was found by trying a second version, so that is "
             "in-sample and proves nothing; the forward record decides whether to follow it, "
             "fade it, or neither. Replaces the far-tail rule."),
    "nhl_rest_edge": dict(
        label="NHL rest rule (rested home team v a visitor on a back-to-back)", kind="Rule",
        connected=True, site="edge-machine", sports=["nhl_rest"], baseline="favourite_population",
        note="Pre-registered 2026-09-17, before a game of the 2026-27 season was played, so the "
             "season is a clean out-of-sample test. Back the home team where it has had a day off "
             "or more and the visitor played the night before (the NHL's own schedule; no form is "
             "read). Research over 560 games of 2025-26, priced at Kalshi's last hourly candle "
             "before puck drop: 64.9% on 74 against a 58.3% price, +7.5% after fees, and steady "
             "across the season (+11.1%, -8.5%, +18.7% by period). 74 bets is a hint, not a "
             "result. The moneyline was efficiently priced every other way tried — favourites "
             "-5.2%, underdogs -3.3%, home -4.6%, the 0.60-0.75 band -10.1% — and backing teams "
             "on a 7+/10 win rate returned +0.4%, so this is the one angle that survived. Judged "
             "against backing the favourite on every listed game."),
    "nhl_dog_pl": dict(
        label="NHL underdog +1.5 (observation, not a candidate)", kind="Rule",
        connected=False,
        retired="2026-10-01: eliminated. 38 settled, -5.8% after fees, fade -12.6%, "
                "and the blind comparison has no comparable contests. Both directions lose.",
        site="edge-machine", sports=["nhl_pl"], baseline="population",
        note="Logged 2026-09-17 to settle one question, not because it is expected to pay. Backing "
             "the underdog +1.5 (No on the favourite winning by over 1.5) returned +15.7% across "
             "October and November 2025, when Kalshi's NHL spread market was weeks old, and then "
             "-3.7% in December and January and -6.8% from February as it converged: priced 37.6%, "
             "happened 38.9%. Either that softness comes back when the market relists each "
             "October, in which case it is a seasonal edge worth having, or it does not and the "
             "question is closed. Every listed game is backed, so nothing here is selected."),
    "o25_congestion": dict(
        label="Congestion under 2.5 rule (one side's 2nd game in 4 days)", kind="Rule",
        connected=True, site="edge-machine", sports=[],
        retired_sports={
            "soccer_o25": "Retired 2026-10-24 by Olu, after leaving Production on 2026-10-19: 21 "
                          "won, 39 lost on 60 settled, -13.6% after fees, z -0.44." + RETIRED_TAIL,
            "soccer_o25_cup": "Retired 2026-10-24 by Olu with the Clubs scope: 3 won, 6 lost on 9 "
                              "settled, -24.9% after fees, z -0.64." + RETIRED_TAIL,
            "soccer_o25_intl": "Retired 2026-10-11 by Olu: 7 won, 10 lost on 17 settled, -29.1% after "
                               "fees, and backing the other side of the same bets lost too (-1.9% "
                               "after fees per contract, -9.7% at $100 a bet). It loses both ways."},
        baseline="population",
        note="Pre-registered 2026-09-22, before it logged anything, with both thresholds taken "
             "from the study rather than chosen here. Back under 2.5 (No on Kalshi's Over 2.5) "
             "where one side is playing its second competitive match within four days and the "
             "other has had six days or more, read from ESPN kickoffs strictly before this one. "
             "The claim, from Stüttgen (Journal of Sports Economics, 2025) over five Bundesliga "
             "seasons: a congested side attacks less, and defends better at home — the "
             "defensive half replicated in Spain and England, the offensive half did not. Both "
             "point the same way on a total. Backtested AFTER registering, on five seasons of "
             "results (data/espn_seasons.json, scores only — no prices exist for these): on "
             "1,718 qualifying matches it went over 2.5 55.5% of the time against 57.3% from a "
             "goal model built on the clubs\u2019 own scoring and calibrated to be right on "
             "average — \u22121.9pp, z \u22121.63. The right direction, not significant, and "
             "fragile: neighbouring thresholds run from \u22123.6pp to +0.6pp, and the paper\u2019s "
             "per-side mechanism does not cleanly replicate once home advantage is allowed for. "
             "So this is a weak prior forward-tested, not a finding. Fixture calendars are public, "
             "so the price may hold it already. Judged against backing the under on every listed "
             "over-2.5 market, so it only counts if the rest gap tells the market something its "
             "own price does not."),
    "u35_low_scoring": dict(
        label="Under 3.5 low-scoring rule (both teams scored ≤1 in 7+/10)", kind="Rule",
        connected=True, site="edge-machine", sports=["soccer_u35_cup", "soccer_u35_intl"], baseline="population",
        retired_sports={
            "soccer_u35": "Retired 2026-10-31 by Olu: no edge at 36 settled — 25 won v 25.8 priced, −3.6% after "
                          "fees. No new entries from 2026-10-31; its rows stay on file and its open bets still "
                          "settle. The Cups and Internationals scopes and the over 1.5 lane that shares the "
                          "trigger (u35_low_o15) are untouched."},
        note="Pre-registered 2026-09-14. Back under 3.5 goals (No on Kalshi's Over 3.5) where BOTH "
             "teams scored 1 or fewer in at least 7 of their last 10 games in this competition "
             "(HOF's way of counting form; 10+ games each, ESPN results before kickoff). Research: "
             "80.5% on 41 matches against the teams' own earlier 61.7% (z +2.48); at Kalshi's under "
             "price just before kickoff 23 of 27 won at ~71% (+20.2% after fees). The same form "
             "counted across all competitions gave the same answer. Not significant across the 10 "
             "rules tried (13% of shuffled worlds), and all since mid-August — the Sandbox decides. "
             "Judged against backing the under on every Kalshi match."),
    "u35_low_o15": dict(
        label="Low-scoring picks → over 1.5 (clubs)", kind="Rule", connected=True,
        site="edge-machine", sports=[], retired_sports={"soccer_o15": U35_LOW_O15_RETIRED_WHY}, baseline="population",
        note="Pre-registered 2026-10-18 by Olu, before it logged anything. The SAME matches "
             "u35_low_scoring selects (both teams scored 1 or fewer in 7+ of their last 10 games in "
             "this competition, 10+ games each, ESPN results strictly before kickoff), backed the "
             "other way: YES on Kalshi's Over 1.5 at the Yes ask (the line read from the market's "
             "own wording), Yes book 5c wide or tighter. Club competitions only, Champions and "
             "Europa League included; national teams were priced right (Nations League 14/19, "
             "-0.9%). Why: those matches still reached 2+ goals 95 times in 117 (81%) at about "
             "72c, about +11% after fees, z about +2.3, across 21 leagues; the live lane's own "
             "club matches went 21/24 at 79c (+9.6%). It is POST-HOC, found after seeing the "
             "under-3.5 lane win 19 of 19, so that record counts toward nothing here: this record "
             "starts empty and is a forward test. Judged against backing the over on every "
             "Kalshi match."),
    "mls_away_band": dict(
        label="MLS away side priced 0.20-0.25", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="favourite_population",
        retired_sports={
            "soccer": "Retired 2026-10-16 by Olu and FADED: 1 won, 8 lost on 9 settled, -57.8% "
                      "after fees, while the other side of the same bets (home or draw, bought "
                      "as both legs) made +9.3% after fees per contract. It now runs as "
                      "mls_away_band_fade, the No on the away side's own win contract, on a "
                      "fresh record."},
        note="Pre-registered 2026-09-27. Back the AWAY side on a Kalshi MLS match when the "
             "board prices it at a de-vigged 0.20-0.25, with the ask at 0.26 or less and the "
             "board holding no more than 6%. Measured on the LAST THREE SEASONS (2024-2026) "
             "against the twelve European leagues in the same band over the same window, so a "
             "bias every league shares subtracts out: 306 matches, the away side won 27.1% "
             "against 22.5% implied — raw +4.7pp, Europe -1.9pp, league part +6.6pp at "
             "z +2.77, with +7.1pp on 2024-2025 and +5.1pp on the 74 held-out 2026 matches. "
             "It STRENGTHENS after subtraction because European away longshots in that band "
             "run -1.9pp, the ordinary favourite-longshot bias, while MLS runs the other way. "
             "WHY NOW: MLS home advantage has collapsed — home/draw/away was 49.3/25.2/25.5 "
             "over fourteen seasons and is 44.8/25.2/30.0 over the last three — so the old "
             "back-the-home edge is gone and this is its mirror. Break-even ask is 0.268 at "
             "the measured rate. ~3 bets a matchweek. 2026 is an in-progress season and is "
             "included in the measurement window; that is a known weakness of reading three "
             "seasons and is stated here rather than hidden. Judged against backing the "
             "favourite on every match."),
    "mls_away_band_fade": dict(
        label="MLS away side priced 0.20-0.25, faded (back home or draw)", kind="Rule", connected=True,
        site="edge-machine", sports=[], retired_sports={"soccer_p05": MLS_AWAY_FADE_RETIRED_WHY},
        baseline="population",
        note="REGISTERED 2026-10-16 by Olu, before it logged anything. The other side of "
             "mls_away_band: the same MLS matches (away side at a de-vigged 0.20-0.25 on the "
             "Kalshi board, its ask 0.26 or less, the board holding no more than 6%), backing NO "
             "on the away side's own win contract (home or draw) at the Kalshi No ask. Why: the "
             "follow side went 1-8 on 9 settled at -57.8% after fees, and the other side of those "
             "bets made +9.3% after fees per contract. That record is the reason for looking and "
             "counts toward nothing here; this record starts empty. Nothing about the selection "
             "is retuned: only the side changes."),
    "mls_fade_home": dict(
        label="MLS: fade the home side priced 0.40-0.45", kind="Rule", connected=True,
        site="edge-machine", sports=["soccer_p05"], baseline="population",
        note="Pre-registered 2026-09-27, the mirror of mls_away_band on DISJOINT fixtures — "
             "zero of the 306 away-band matches are also home-band matches, so these are two "
             "findings rather than one seen twice. Buy the NO on the home side's own +0.5 "
             "market — Kalshi lists no double-chance contract, and the No on 'home to win' IS "
             "away-or-draw — when the three-way board prices that home side at a de-vigged "
             "0.40-0.45, with the No ask at 0.66 or less and the board holding no more than "
             "6%. Measured on the LAST THREE SEASONS (2024-2026) against the twelve European "
             "leagues in the same band: 220 matches, the home side won just 32.3% against "
             "42.5% implied. Europe in the same band runs +0.4pp — correctly priced — so "
             "almost nothing subtracts away: league part -10.7pp at z -3.20, with -9.5pp on "
             "2024-2025 and -13.7pp on the 61 held-out 2026 matches. The No lands 67.7%, so "
             "break-even is an ask of 0.667. ~2.2 bets a matchweek. Weaknesses stated: 2026 "
             "is in progress and is inside the window, and this is a single band — the "
             "neighbouring ones (0.35-0.40 at -0.9pp, 0.45-0.50 at -2.2pp) are ordinary, so "
             "the effect is a spike rather than a gradient. THE DRAW IS DEAD in MLS and that "
             "question is closed: both populated draw bands read -0.4pp and -0.3pp with both "
             "sub-periods negative on 635 and 698 matches, so there is no ere_draw equivalent "
             "here. Judged against backing the same side on every match of this market."),
    "turkey_btts_dog": dict(
        label="Turkey BTTS in heavy mismatches (underdog 7.00+)", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_btts": TURKEY_BTTS_DOG_RETIRED_WHY},
        note="Pre-registered 2026-09-27 alongside turkey_o25_dog, on the SAME fixtures — "
             "same de-vigged underdog cut of 0.135, same join to the three-way board — but "
             "on BTTS instead of over 2.5, so the two records answer which line of the pair "
             "is worth trading. Back BTTS Yes with the ask at 0.65 or less and the board "
             "holding no more than 6%. BTTS is the stronger line by a wide margin: on the "
             "last three seasons it runs +14.7pp at z +3.51 against over 2.5's +7.4pp at "
             "z +1.87, and over thirteen seasons +10.8pp at z +4.59 — that thirteen-season "
             "cell was the ONLY one of 1,424 in the original study to clear the permutation "
             "bar of 4.16. Split two-seasons-in against 2025/26 held out it reads +9.5pp "
             "(z +1.96) then +29.2pp (z +3.56); the held-out figure rests on 37 matches that "
             "saw BTTS in 78.4% of them, which is a small sample and should be read as such. "
             "WHY IT WAS NOT BUILT FIRST, and what changed: BTTS had no real price to verify "
             "against, so its edge rested on a Poisson-implied benchmark. On 2026-09-26 three "
             "live Turkish mismatch boards were read directly — BTTS at 2.03, 1.80 and 2.16, "
             "a mean 0.504 implied against the model's 0.517. The benchmark was right to "
             "within 1.3 points, which removes the objection. At those prices and the band's "
             "66.4% the bet returns about +32.6% (+35%, +20%, +43% on the three), against "
             "+12.0% for over 2.5 on the same boards. COVERAGE, CORRECTED 2026-10-03. This "
             "note used to say KXSUPERLIGBTTS exists as a series but no market from it has "
             "ever been seen, and that if Kalshi lists none the empty record is itself the "
             "answer. Both halves were wrong, and the error flattered the lane. Kalshi has "
             "settled 54 KXSUPERLIGBTTS markets, the last closing 2026-09-20: the series was "
             "listed all along, and Turkey was missing from BTTS_LEAGUES until 2026-09-26 \u2014 "
             "six days AFTER that close \u2014 so the board never asked. The empty record is our "
             "omission, not Kalshi\u2019s absence, and it answers nothing. What is true today "
             "is narrower: Turkey has no open market of any shape, while Bundesliga, La Liga, "
             "Eredivisie and the Premier League all have next-matchday boards open. Until a "
             "Turkish board is both listed and requested, read this lane as UNANSWERED. "
             "~1.4 bets a matchweek. Judged against backing BTTS on every match of this "
             "market."),
    "turkey_o25_dog": dict(
        label="Turkey over 2.5 in heavy mismatches (underdog 7.00+)", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_o25": TURKEY_O25_DOG_RETIRED_WHY},
        note="Pre-registered 2026-09-26, before it logged anything. Back OVER 2.5 GOALS on a "
             "Kalshi Turkish Super Lig match when that fixture's own three-way board prices "
             "the underdog under a de-vigged 0.135 (bookmaker decimal 7.00+), with the ask at "
             "0.70 or less and the board holding no more than 6%. This is the strongest "
             "finding of a 1,424-cell study across twelve leagues AND the only one measured "
             "against REAL prices rather than a modelled benchmark: on 449 matches, "
             "2013/14-2025/26, over 2.5 landed 71.05% against the match's own closing "
             "over/under fair price of 63.03% — league part +6.9pp, z +3.03; train +6.1pp "
             "(z +2.05), HELD OUT +8.0pp (z +2.27). In money at prices that existed: +5.95% "
             "(+-3.26%) at the average closing price, +9.91% at the best. Turkey LEAGUE-WIDE "
             "is flat on every line (-0.7, -0.1, +0.4, +0.8pp), so this is the band, not the "
             "league. The same band fires on six lines at once — BTTS +10.3pp, dog-to-score "
             "+9.2pp, over 3.5 +5.9pp — which is one finding: Turkish heavy mismatches are "
             "far more open than the market prices them. ON SIGNIFICANCE, both ways: the BTTS "
             "version at z +4.40 is the only cell of 1,424 that clears the permutation bar of "
             "4.16, but BTTS has no real price so that figure is model-implied; the over-2.5 "
             "version has a real price and reaches z +3.03, which does NOT clear. The cell "
             "that clears is modelled, the cell that is verified does not clear. COVERAGE, "
             "CORRECTED 2026-10-03. This note used to say Kalshi publishes KXSUPERLIGTOTAL "
             "but has never listed a market we have seen, and that an empty record is itself "
             "the answer. Both halves were wrong. Kalshi has settled 384 KXSUPERLIGTOTAL "
             "markets and 162 KXSUPERLIGGAME boards, the last of each closing 2026-09-20; "
             "Turkey was missing from BTTS_LEAGUES until 2026-09-26, six days AFTER that "
             "close, so the board never asked. The empty record is our omission, not "
             "Kalshi\u2019s absence, and it answers nothing. What is true today is narrower: "
             "Turkey has no open market of any shape, while Bundesliga, La Liga, Eredivisie "
             "and the Premier League all have next-matchday boards open. Until a Turkish "
             "board is both listed and requested, read this lane as UNANSWERED. ~1 bet a "
             "matchweek, so the 30-bet floor is far off. Judged against backing the over on "
             "every match of this "
             "market. RE-MEASURED 2026-09-26 on the last three seasons, the window this "
             "project now uses. The effect is LARGER and the sample smaller: 143 matches, "
             "76.2% against a 66.6% market fair price — +7.4pp, ROI +6.76% at the average "
             "closing price and +10.10% at the best, against the +6.9pp and +5.95% above. "
             "Nothing is decaying; the realized rate barely moves across windows (0.710 over "
             "thirteen seasons, 0.762 over three, 0.764 in, 0.757 held out). But z falls to "
             "+1.87, BELOW the 2.0 the BUILD rule wants, with both sub-periods near 1.3 — at "
             "about 48 band matches a year three seasons cannot resolve a 7pp effect. Read "
             "the record against these numbers, not the thirteen-season ones. "
             "THE BAND'S BEST LINE IS NOT THE ONE THIS LANE TRADES. On the same 143 matches "
             "BTTS runs +14.7pp at z +3.51 and dog-to-score +13.4pp at z +3.23, against over "
             "2.5 at +7.4pp — BTTS is twice the size and the only line clearing z 2. It was "
             "not built because BTTS has no real price to verify against, which still holds; "
             "but if a BTTS price becomes checkable, that is the better lane and this one "
             "should be reconsidered. ALSO NEW: Turkey LEAGUE-WIDE has turned into a fade on "
             "the current window — the underdog scores LESS than priced across the league "
             "(dog-to-score-2+ -4.3pp at z -3.00, dog-to-score-1+ -3.3pp at z -2.23) while "
             "inside this mismatch band it scores far more. Not a contradiction, since the "
             "band is about 14% of matches, but it sharpens the claim: this is about heavy "
             "mismatches specifically, not Turkish football in general."),
    "liga_btts_even": dict(
        label="La Liga BTTS in balanced matches (favourite 1.60-2.00)", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_btts": LIGA_BTTS_EVEN_RETIRED_WHY},
        note="Pre-registered 2026-09-26, before it logged anything. Back BOTH TEAMS TO SCORE "
             "on a Kalshi La Liga match when that fixture's own three-way board prices the "
             "favourite at a de-vigged 0.470-0.590 — the span of bookmaker decimal 1.60-2.00 "
             "— with the ask at 0.54 or less and the board holding no more than 6%. Research "
             "on 4,940 La Liga matches, 2013/14-2025/26: both teams scored 55.3% against "
             "49.3% implied, league part +4.7pp at z +3.52 on 1,387 matches, train +3.4pp "
             "(z +1.97) and HELD OUT +6.7pp (z +3.15) — larger on the half it never saw. The "
             "favourite's own scoring in the same band is flat at +1.4pp, so the whole effect "
             "is the UNDERDOG getting on the scoresheet, and it shows identically on 'dog to "
             "score 1+' (+4.8pp, z +3.60) which is the same finding seen twice. Note La Liga "
             "is the UNDER league overall (2.64 goals v 2.73 across twelve, every goal line "
             "below its price), so this is a pocket that runs against its own league. WEAK "
             "PART: it does not clear the grid's own bar. Adding team-to-score and BTTS took "
             "the scan to 1,424 cells and a permutation over all 52,999 matches puts "
             "family-wise 5% at |z| >= 4.16; this is 3.52, and the largest cell anywhere is "
             "4.30 in Turkey. Break-even ask is 0.543 at the measured rate, so the 0.54 "
             "ceiling will bite often. ~2.8 bets a matchweek. Judged against backing BTTS on "
             "every match of this market. RE-MEASURED 2026-09-26 on the last three seasons, "
             "the window this project now uses, and it HOLDS: 352 matches, 56.2% against "
             "49.7% priced — +6.2pp at z +2.32, larger than the +4.7pp quoted above. The "
             "realized rate barely moves across windows (0.553 over thirteen seasons, 0.562 "
             "over three, 0.565 on the two in-seasons, 0.558 held out), which is the "
             "reassuring part; the held-out z of +0.60 is weak only because n falls to 113. "
             "League-wide support on the same three seasons, with nothing selected: BTTS "
             "+2.9pp (z +1.96) and favourite-to-score +3.1pp (z +2.60), both the same "
             "direction as this lane. Parameters unchanged, expectation revised upward."),
    "liga_u15_dog": dict(
        label="La Liga under 1.5 in heavy mismatches (underdog 7.00+)", kind="Rule",
        connected=True, site="edge-machine", sports=[], retired_sports={"soccer_o15": LIGA_U15_DOG_RETIRED_WHY},
        baseline="population",
        note="Pre-registered 2026-09-26, before it logged anything, and the mirror of "
             "liga_btts_even. Back UNDER 1.5 GOALS — the No side of Kalshi's over-1.5 — on a "
             "La Liga match whose own three-way board prices the underdog under a de-vigged "
             "0.135 (bookmaker decimal 7.00+), with the No ask at 0.20 or less and the board "
             "holding no more than 6%. Research on 4,940 matches, 2013/14-2025/26: over 1.5 "
             "landed 79.3% against 82.3% implied, league part -4.2pp at z -3.46 on 967 "
             "matches, train -2.8pp (z -1.90) and HELD OUT -7.4pp (z -3.24). Spain's big "
             "clubs shut minnows out more thoroughly than the price says, and the same band "
             "reads -3.9pp on over 2.5 and -3.4pp on the underdog scoring at all. This is the "
             "OPPOSITE of what the same band does in Turkey (+10.3pp on BTTS) and in "
             "Bundesliga, which is why it is a La Liga lane and not a mismatch lane. WEAK "
             "PARTS: it does not clear the grid's family-wise bar of |z| >= 4.16 (this is "
             "3.46); and the shape of the bet is unlike anything else here — a 20.7% strike "
             "at about five to one, so long losing runs are normal and at ~2 bets a matchweek "
             "the 30-bet floor is roughly fifteen weeks out. Break-even on the No side is "
             "0.204 at the measured rate. Judged against backing the under on every match of "
             "this market. RE-MEASURED 2026-09-26 on the last three seasons, and THE MOST "
             "RECENT SEASON CONTRADICTS THIS LANE. Over three seasons the band still reads "
             "-5.8pp (z -2.03), but split two-seasons-in against 2025/26 held out it goes "
             "-8.2pp (z -2.38) then +0.2pp (z +0.04): in 2025/26 these matches ran over 1.5 "
             "at 86.3% against 84.4% implied, which is the OPPOSITE of the thesis that heavy "
             "La Liga mismatches are quieter than priced. The whole short-window reading "
             "rests on 2023/24 and 2024/25. La Liga is also no longer the under league it was "
             "across thirteen seasons: on the recent window over 1.5 is +0.4pp, over 2.5 "
             "-0.7pp, over 3.5 -1.4pp, none of it significant. KEPT ANYWAY, deliberately and "
             "with the case against it stated here rather than discovered later. Unlike "
             "bund_o35_draw — retired the same day when four of its seven lines flipped sign "
             "out of sample — this lane had a strong thirteen-season record that was "
             "consistent across BOTH halves (-2.9pp then -7.7pp), and one held-out season of "
             "51 matches is thin evidence to overturn that. It costs nothing in the Sandbox "
             "and the forward record settles it. Read it against THIS paragraph, not the "
             "figures above: if the reversal is real, this lane should lose."),
    "liga_u15_dog_24h": dict(
        label="La Liga under 1.5 in heavy mismatches v2 (inside 24h)", kind="Rule",
        connected=True, site="edge-machine", sports=[], retired_sports={"soccer_o15": LIGA_U15_DOG_24H_RETIRED_WHY}, baseline="population",
        note="Pre-registered 2026-11-12 (docs/prereg_liga_u15_dog_v2_2026-11-12.md), a fresh record "
             "from that day; liga_u15_dog (v1) is retired and keeps its own record. The selection "
             "is v1's, unchanged: back UNDER 1.5 GOALS — the No side of Kalshi's over-1.5 — on a "
             "La Liga match whose own three-way board prices the underdog under a de-vigged 0.135, "
             "with the No ask at 0.20 or less and the board holding no more than 6%. The one "
             "change is WHEN: the bet is taken only when kickoff, as ESPN lists it, is 24 hours "
             "away or less. Why: v1 logged its bets a median 4 days before kickoff. On the same "
             "20 matches of Kalshi's own history the No ask was 15.4c four days out and 12.1c "
             "three hours out, about a quarter of the stake. Replayed on Kalshi's history the "
             "rule returned -24.8% on 18 bets at v1's entry time, +36.7% on 21 at 24 hours and "
             "+6.1% on 21 at 3 hours. Weak parts stated now: three or four wins in about twenty "
             "bets settle nothing, so the replay shows a better price, not an edge; v1's own case "
             "against itself still stands (2025/26 ran against the thesis); a win about one bet "
             "in five means long losing runs; and at about 2 bets a matchweek 30 bets is roughly "
             "fifteen weeks. Judged against backing the under on every match of this market. "
             "Review at 10 settled, read at 30."),
    "bund_o35": dict(
        label="Bundesliga over 3.5, every match", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_u35": "Retired 2026-10-24 by Olu, after leaving Production on 2026-10-20: 11 "
                          "won, 14 lost on 25 settled, -17.5% after fees, z -0.44." + RETIRED_TAIL},
        note="WINDOW, stated because it differs from the rest: this lane is specified on FOUR "
             "seasons (2022/23-2025/26), not the three every other league lane here uses. That "
             "is not an oversight and the two are not interchangeable — the finding IS the "
             "four-season window. The regime shift it rests on runs 2.88 to 3.13 to 3.19 goals "
             "across three eras, and the 540-cell correction it survives was computed over "
             "those 1,224 matches. Re-cutting it to three seasons would be a NEW test on a "
             "smaller sample, not a tidy-up, and it could fail. It has not been re-derived on "
             "three seasons; until it is, read this lane as a four-season claim. "
             "Pre-registered 2026-09-26, before it logged anything. Back OVER 3.5 GOALS on "
             "every Kalshi Bundesliga match, skipping only a board holding more than 6%. "
             "NOTHING is selected — no band, no form, no model — which is the whole point: "
             "this is the only finding in a 540-cell study that survives its own correction, "
             "and it survives because no cell was picked. Bundesliga 2022/23-2025/26, all "
             "1,224 matches: the league beat its own price on over 3.5 by +3.71pp while the "
             "other eleven leagues ran -0.67pp, a difference of +4.39pp at z +3.01. Counted "
             "as six implicit tests (three goal lines x two eras) that needs 2.64, and it "
             "clears. The same test on 2013/14-2017/18 gives -0.11pp, z -0.09 — so this has a "
             "date, not a story. Mechanism is market lag on a regime shift: Bundesliga goals "
             "went 2.88 to 3.13 to 3.19 across the three eras while the price's implied total "
             "went 2.91 to 3.10 and then stopped, and the other eleven leagues' gap never "
             "left +-1pp. WHY EVERYTHING ELSE WAS REJECTED: a permutation test reshuffling "
             "league labels 300 times over all 52,335 matches showed this grid makes a "
             "maximum |z| of 3.30 half the time from pure noise and needs 4.09 for "
             "family-wise 5%; the largest cell in the real data was 3.44, permutation "
             "p = 0.363. No absolute price ceiling, deliberately — the claim is relative "
             "(+4.4pp over whatever the market says for that match), and a ceiling at the "
             "long-run 37.5% base rate would reject every board Kalshi has quoted. Expect ~9 "
             "bets a matchweek. If the regime reverts, this lane loses and the Sandbox says "
             "so. Judged against backing the over on every match of this market."),
    "bund_o35_fav": dict(
        label="Bundesliga over 3.5, favourite priced 2.00-2.60", kind="Rule", connected=True,
        site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_u35": "Retired 2026-10-24 by Olu with bund_o35, the same bet: 1 won, 4 lost on "
                          "5 settled, -52.0% after fees, z -0.90." + RETIRED_TAIL},
        note="Pre-registered 2026-09-26 as the companion to bund_o35 and the REPLACEMENT for "
             "bund_o35_draw, retired the same day. Identical bet — over 3.5 on a Kalshi "
             "Bundesliga match, 6% hold cap — but only where that fixture's own three-way "
             "board prices the FAVOURITE at a de-vigged 0.363-0.481, the mechanical "
             "translation of bookmaker decimal 2.00-2.60, with the ask at 0.41 or less. "
             "Measured on the LAST THREE SEASONS (2023/24-2025/26), the window this project "
             "now uses: a permutation test shows a 3-season grid is no noisier than a "
             "13-season one (max |z| under a null 3.44 v 3.69, 95% bar 4.11 v 4.16) because "
             "z scales with root-n. On 402 matches over 3.5 landed 41.79% against 33.84% "
             "implied — league part +8.6pp at z +3.65 — and splitting two-seasons-in against "
             "2025/26 held out gives +8.0pp (z +2.72) then +9.9pp (z +2.48), stronger on the "
             "season it never saw. WHY IT REPLACED THE DRAW BAND: bund_o35_draw used draw "
             "3.60-4.00, which on three seasons is the single largest cell in the whole study "
             "(+13.0pp, z +4.41) and the least trustworthy — four of its seven lines FLIP "
             "SIGN in the held-out season (BTTS +13.6 to -1.7, over 1.5 +9.6 to -0.8, "
             "dog-to-score +9.5 to -2.2) and over 3.5 itself halves. That lane had logged no "
             "bets, so it was removed rather than paused. Break-even ask is 0.411 and these "
             "matches price near 0.34, so the ceiling is a rail. ~3.9 bets a matchweek. "
             "Judged against backing the over on every match of this market."),
    "ere_o15": dict(
        label="Eredivisie over 1.5, underdog priced 3.21-4.00", kind="Rule", connected=True,
        site="edge-machine", sports=["soccer_o15"], baseline="population",
        note="Pre-registered 2026-09-26, before it logged anything. Back OVER 1.5 GOALS on a "
             "Kalshi Eredivisie match when that fixture's own three-way board prices the "
             "underdog at a de-vigged 0.234-0.296 — the translation of bookmaker decimal odds "
             "3.21-4.00, a clear but not overwhelming favourite — and the over-1.5 ask is 0.81 "
             "or less. Nothing else selects it. Research on 3,904 Eredivisie matches with "
             "closing prices (2013/14-2025/26), measured against the over-1.5 probability "
             "implied by each match's own closing over-2.5 price and with the other eleven "
             "leagues' excess in the same band subtracted: all 13 seasons 82.4% against 78.4% "
             "implied, league part +4.0pp, z +3.13; train 13/14-20/21 +3.0pp (z +1.87); HELD "
             "OUT 21/22-25/26 +5.7pp (z +2.73), larger on the half the band never saw. "
             "Positive in all three disjoint eras and in ten of thirteen seasons. THE CASE "
             "AGAINST, stated now rather than later: it is a SPIKE and not a gradient — "
             "disjoint underdog bands read +0.7pp, +4.3pp, -0.1pp, -0.3pp, +1.3pp, and the "
             "correlation between any 1X2 price and the over-1.5 residual is 0.00 both here "
             "and in the other eleven leagues, so there is no mechanism behind it. 60 league x "
             "band cells were scanned and this ranks FIRST at z +3.27 against an expected max "
             "of ~2.86 under noise, while the same field throws off La Liga dog 7.00+ at "
             "z -3.44, a larger deviation nobody has a story for. Expect ~2 bets a matchweek "
             "and a 0.81 ceiling that BINDS often, since Kalshi quotes Eredivisie over-1.5 at "
             "0.84-0.93 on the mismatches it lists most. Judged against backing over 1.5 on "
             "every match of this market over the same period, so it only counts if THIS band "
             "beats overs in general. RE-MEASURED 2026-09-26 on the last three seasons, and "
             "it is WEAKER there — keep this lane's record against the short-window numbers, "
             "not the ones above. The effect is larger (+5.6pp against +4.1pp) but n falls to "
             "192, so z drops to +1.88, BELOW the 2.0 this project's BUILD rule requires, and "
             "both sub-periods are under 1.6 (+6.0pp then +4.8pp). At roughly 64 band matches "
             "a season, three years cannot resolve a 5pp effect. Two things still support "
             "running it: the direction never flips across any window, and Eredivisie "
             "LEAGUE-WIDE over 1.5 is +2.6pp at z +1.98 on the same three seasons with "
             "nothing selected, so the league does beat its over-1.5 price generally and this "
             "band is a concentration of something real. RETRACTED: the comment block above "
             "describes this band as a WIDER DISTRIBUTION — over 1.5 and over 3.5 both up "
             "with over 2.5 flat. On three seasons that does not hold. In the same band BTTS "
             "runs -3.5pp and dog-to-score -3.1pp, so fewer matches have both teams scoring, "
             "which is not a spread story. The selection is unchanged; the explanation for it "
             "is withdrawn until something replaces it."),
    "ftts_market": dict(
        label="Kalshi first-to-score price (every team leg)", kind="Baseline", connected=True,
        site="kalshi.com", sports=["soccer_ftts"],
        note="The market's own midpoint on every Kalshi first-team-to-score team leg the Sandbox "
             "lists. Never bets. The population the three first-to-score rules are judged against "
             "(backing the same side on every listed leg over the same period), and the kickoff "
             "list lane_windows.py reads to time the lineup-lag reads."),
    "ftts_lineup_lag": dict(
        label="First to score, lineup lag (model beats the ask by 3c, 15-60 min out)", kind="Rule",
        connected=True, site="edge-machine", sports=["soccer_ftts"], baseline="population",
        one_per_event=True,
        note="REGISTERED 2026-10-14 by Olu, before it logged anything. Back the YES on a team's "
             "Kalshi first-team-to-score leg when the entry is 15-60 minutes before kickoff (after "
             "the teams are named) and a fair price built from the same fixture's Kalshi "
             "match-winner asks beats that leg's ask plus the taker fee by 3c or more. Fair price: "
             "the three match-winner asks de-vigged, fitted to two independent Poisson goal rates, "
             "P(team first) = its rate over the sum, times one minus P(no goal). One leg per match, "
             "the larger edge. No Goal legs are never bought: the same fit overrates 0-0 (7.2% "
             "predicted v 6.3% on 17,182 ESPN matches). WHY: the FTTS book is made off the "
             "match-winner prices, so when team news moves the match-winner market first, the "
             "first-to-score legs can lag for minutes. Measured before registering, at kickoff "
             "-20 min on 314 settled Kalshi matches: the same fit matches the FTTS book's own "
             "accuracy (Brier 0.1721 v 0.1728) and a 3c edge ran +15.2% on 49 legs at z +0.37 -- "
             "noise, which is why this is a paper test. Read at 30 settled."),
    "ftts_no_70_80": dict(
        label="First to score, NO at 0.70-0.80, best 5 a day by model edge", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_ftts": FTTS_NO_70_80_RETIRED_WHY},
        one_per_event=True, day_cap=5,
        note="REGISTERED 2026-10-14 by Olu, before it logged anything. Buy the NO on a team's "
             "Kalshi first-team-to-score leg -- the team does NOT score first: the other side "
             "scores first or nobody scores -- when the NO ask is 0.70-0.80 inclusive. Ranked, "
             "not thresholded: each day, at the first read at or after 09:00 Central, every leg in "
             "band on a fixture kicking off that Central day at least an hour later is ranked by "
             "the fair NO price (one minus the match-winner fit's P(team first), as in "
             "ftts_lineup_lag) minus the NO ask and fee, and the best FIVE are taken, one leg per "
             "match. A later read adds only while fewer than five are logged that day. Measured "
             "before registering: buying the No on favourites at their price was flat on 314 "
             "settled Kalshi matches (-1.1%). Read at 30 settled."),
    "ftts_no_60_70": dict(
        label="First to score, NO at 0.60-0.70, best 5 a day by model edge", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_ftts": "Retired 2026-10-24 by Olu: 6 won, 4 lost on 10 settled, -9.1% after "
                           "fees, z -0.28. The 0.70-0.80 lane is untouched." + RETIRED_TAIL},
        one_per_event=True, day_cap=5,
        note="REGISTERED 2026-10-14 by Olu, before it logged anything. The same rule as "
             "ftts_no_70_80 with the NO ask at 0.60 up to but NOT including 0.70 (a 0.70 NO is the "
             "0.70-0.80 lane's), so the two bands never share a price: the team does not score "
             "first, best five a day by the match-winner fit's edge over the NO ask and fee, one "
             "leg per match, picked at the first read at or after 09:00 Central for that Central "
             "day's fixtures kicking off at least an hour later. Its own record: the two bands "
             "are judged apart. Read at 30 settled."),
    "ere_draw": dict(
        label="Eredivisie draw band (de-vigged 0.20-0.25)", kind="Rule", connected=True,
        site="edge-machine", sports=[], retired_sports={"soccer": ERE_DRAW_RETIRED_WHY}, baseline="draw_population",
        note="Pre-registered 2026-09-26, before it logged anything, with every number fixed "
             "in advance. Back the TIE on a Kalshi Eredivisie match when the board's own "
             "de-vigged draw probability — price_draw / (price_a + price_draw + price_b) — "
             "sits in 0.20-0.25 and the ask is 0.26 or less. Nothing else selects the match: "
             "no form, no model, no ranker. Research on 3,904 Eredivisie matches with closing "
             "prices (2013/14-2025/26): the band was chosen on the 2013/14-2020/21 half alone, "
             "the best of seven scanned there at +3.5pp over the price, then applied untouched "
             "to the 429 band matches of 2021/22-2025/26 — 28.0% drew against 22.8% priced, "
             "+5.2pp, z +2.39 — and it strengthens again on closing prices only (+5.9pp, "
             "z +3.19). The same band pooled over twelve leagues is EXACTLY fair (z -0.14, "
             "ROI +0.00%), so this is a Dutch-league claim and widening it needs that test "
             "re-run. Eredivisie over 1.5 inside the 3.21-4.00 underdog band is a SEPARATE "
             "and larger finding (+5.7pp held out, z +2.64) and is not part of this rule. "
             "Expect ~2-3 bets a matchweek, a 27-28% strike at ~0.23, twelve-bet "
             "losing runs, and 30 settled bets no sooner than mid-December. Weak parts stated "
             "now: the held-out ROI bootstrap is [-1.2%, +33.9%] and its lower bound touches "
             "zero; 1,114 band matches are thirteen seasons, not 1,114 independent draws, and "
             "four of those thirteen lost money; and Kalshi's Eredivisie book is thin, so if "
             "the ask sits above 0.26 the rule correctly stops firing and there is no lane. "
             "Judged against backing the draw on every three-way match the Sandbox lists over "
             "the same period, so it only counts if THIS band beats draws in general. "
             "RE-MEASURED 2026-09-26 on the last three seasons, which is the window this "
             "project now uses (a permutation test shows a 3-season grid is no noisier than a "
             "13-season one because z scales with root-n). The band is STRONGER on the "
             "current regime than the figures above: 280 matches, 29.6% drew against 22.7% "
             "priced — +6.9pp at z +2.75, worth +22.56% at the average closing price and "
             "+29.02% at the best, against the +4.1pp and +11.45% quoted from thirteen "
             "seasons. Split two-seasons-in against 2025/26 held out it reads +4.3pp then "
             "+10.8pp, so the held-out season is the strongest of all; nearly three in ten of "
             "these matches drew in 2025/26. The twelve-league pooled check is still flat on "
             "the short window (+0.6pp, z +0.76), so it remains an Eredivisie fact and not a "
             "draw fact. Parameters unchanged — only the expectation is revised upward."),
    "ere_draw_home": dict(
        label="Eredivisie draw band v2 (home favourite, inside 24h)", kind="Rule", connected=True,
        site="edge-machine", sports=[], retired_sports={"soccer": ERE_DRAW_HOME_RETIRED_WHY}, baseline="draw_population",
        note="Pre-registered 2026-11-12 (docs/prereg_ere_draw_v2_2026-11-12.md), a fresh record from "
             "that day; ere_draw (v1) keeps its own record and is this rule's comparison. Back the "
             "TIE on a Kalshi Eredivisie match on v1's own terms (de-vigged draw 0.20-0.25, ask 0.26 "
             "or less) only when the HOME side is the favourite (its ask is above the away side's) "
             "and kickoff is 24 hours away or less. Why the home favourite: on bookmaker closing "
             "prices the band's edge has sat with the home favourite in each of the last five "
             "seasons (2022/23 to 2026/27: +8.8pp over the price on 264 matches of 2021/22-2025/26 "
             "against -0.8pp on 168 with the away side favoured), and on Kalshi's own prices it held "
             "from one season to the next (2025/26: +15.8pp on 46; 2026/27, never looked at before "
             "the rule was written: +18.9pp on 31, against -12.5pp on 19 away favourites). Why "
             "inside 24h: the research is on prices at the close, and v1 logs its bets a median 4.5 "
             "days out, where the same band on Kalshi is flat (+0.7pp on 50). Weak parts stated "
             "now: in the eight seasons before 2021/22 the home favourite was no better than the "
             "away one (+1.5pp against +4.0pp), so this is a recent pattern, not a law; it is one "
             "of eight filters tried; and the Kalshi check is 77 bets. Judged against backing the "
             "draw on every three-way match the Sandbox lists, and read beside v1."),
    "team2_form_l10": dict(
        label="Team scores 2+ form rule (7+/10 scored 2+, opponent 7+/10 conceded 2+)",
        kind="Rule", connected=True, site="edge-machine", sports=["soccer_team2_cup", "soccer_team2_intl"],
        retired_sports={"soccer_team2": TEAM2_FORM_CLUBS_RETIRED_WHY},
        baseline="population",
        note="Pre-registered 2026-09-14. Back a side to score 2+ at the Kalshi ask where it "
             "scored 2+ in at least 7 of its last 10 competitive games and its opponent "
             "conceded 2+ in at least 7 of theirs. Research: 76.2% on only 21 team-games "
             "against a 45.3% own earlier rate. Measured in the Sandbox; not in Production."),
    "corners_market": dict(
        label="Kalshi corners price (every match)", kind="Baseline", connected=True,
        site="kalshi.com", sports=["soccer_corners"],
        note="The market's own midpoint on every Kalshi total-corner and team-corner rung the Sandbox "
             "lists. Never bets. The population the corners rule is judged against: backing No on "
             "every listed rung over the same period."),
    "corners_under": dict(
        label="Corners under form rule (model beats the No ask by 5c)", kind="Rule", connected=False,
        site="edge-machine", sports=["soccer_corners"], baseline="population",
        one_per_corners_fixture=True,
        retired="2026-10-15 by Olu, and out of Production: split into three lanes on fresh records "
                "(corners_total_under, corners_ucl_fade, corners_team_fade). Its last record, per "
                "match: total-corner unders 7-6 on 13 matches (+8.8% after fees, nested rungs "
                "averaged), team-corner unders 10-20 on 30 (-37.0%, z -1.98), while the YES on those "
                "same team rungs at its own ask made +24.4% (z +1.58). Kept here as the legacy "
                "corners record; none of it counts toward the new lanes.",
        note="Pre-registered 2026-09-19. Buy No on a Kalshi total-corner or team-corner rung (\"N+ "
             "corners\") when the form model's chance of UNDER beats the No ask by 5c or more after "
             "fees, within 4 hours of kickoff. Model: each side's corners = the average of its corners "
             "won over its last 10 and its opponent's corners conceded over their last 10 (5+ games "
             "each, ESPN results before kickoff), negative binomial (dispersion 1.28 match, 1.74 "
             "team). Research, 105 Premier League / La Liga / Champions League matches Aug 15 - Sep "
             "19 2026 at the last price before kickoff: backing Over lost at every line (-12.3% per "
             "match); this rule +9.7% on 60 matches (t 0.78), +29.6% at a 10c edge (29 matches, "
             "t 1.62). A lead, not proof. Judged PER MATCH: every rung it buys in one match is one "
             "result. Since 2026-10-14, at most one selection per match across total and team corners: "
             "highest model edge after fees, lower No ask then ticker on ties; first logged selection stays locked."),
    "corners_total_under": dict(
        label="Corners total under (No, one rung a match, 5 a day, no Champions League)", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_corners": CORNERS_TOTAL_UNDER_RETIRED_WHY},
        one_per_corners_fixture=True, day_cap=5,
        note="REGISTERED 2026-10-15 by Olu, before it logged anything; a fresh record split from "
             "corners_under. MATCH-TOTAL corner rungs only ('N+ corners'), every league the corners "
             "feed reads EXCEPT the Champions League, which has its own fade lane. Buy the NO when "
             "corners_under's form model (unchanged: each side's corners won over its last 10 v its "
             "opponent's conceded, negative binomial, dispersion 1.28) beats the No ask by 5c or more "
             "after fees, within 4 hours of kickoff. ONE rung per match: the largest edge, then the "
             "lower ask, then the ticker -- corners_under used to buy three to five nested rungs on "
             "one match, so one high-corner game lost them all. At most FIVE a day (the kickoff's "
             "date), the strongest edges first within a read. A match any corners lane has already "
             "bet is never entered again. Read at 30 settled."),
    "corners_ucl_fade": dict(
        label="Corners total fade, Champions League (Yes where the under model fires)", kind="Rule",
        connected=True, site="edge-machine", sports=[], retired_sports={"soccer_corners": CORNERS_UCL_FADE_RETIRED_WHY}, baseline="population",
        one_per_corners_fixture=True, day_cap=5,
        note="REGISTERED 2026-10-15 by Olu, before it logged anything. The REVERSE of "
             "corners_total_under, on Champions League matches only: on the same rung that lane's "
             "rule would select (match-total corners, model under-edge 5c+ after fees, within 4 hours, "
             "the strongest edge of the match), buy the YES at its own Yes ask. Why: on 2026-10-14 the "
             "under rule lost all four Champions League matches it bet, every one finishing with 7+ "
             "or 11+ corners. That is four matches, the reason for looking and not evidence; the "
             "model's own estimate is negative on every fade by construction, so this lane is judged "
             "on its record alone. One rung a match, five a day, and a match any corners lane has "
             "already bet is never entered again. Read at 30 settled."),
    "corners_fav_no": dict(
        label="Corners total · favourite-side NO (v2)", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={"soccer_corners": CORNERS_FAV_NO_RETIRED_WHY},
        one_per_corners_fixture=True, day_cap=5,
        note="REGISTERED 2026-11-06 by Olu, before it logged anything; corners_total_under stays unchanged as the "
             "control. MATCH-TOTAL corner rungs ('N+ corners') in every league the corners feed reads, the Champions "
             "League included. A match qualifies when its own Kalshi 1X2 board has a clear favourite: de-vigged "
             "favourite win probability 0.55 or more (no board: skipped, and the reason logged). The rung: "
             "the LOWEST match-total rung whose No ask is 0.60 or more (No book 5c wide or tighter), within 4 hours "
             "of kickoff; if that rung's No is above 0.95 the match is skipped; one rung a match, never a No under "
             "0.30. ENTRY IS A MAKER BID: a No bid rests at the No ask less 2c from selection until kickoff, and fills only on a trade print STRICTLY below it (queue-honest); maker fee, held to settlement "
             "(corners_fav_no.py). The Sandbox row is the same rung at the taker ask, the comparison. Five a day, and "
             "a match any corners lane has already bet is never entered again: it is read after corners_total_under "
             "and corners_ucl_fade, so they keep their matches. Review at 10 settled, decide at 30; a match is one "
             "outcome."),
    "corners_fav_fade": dict(
        label="Fade · corners total · favourite side", kind="Rule",
        connected=True, site="edge-machine", sports=["soccer_corners"], baseline="population",
        one_per_corners_fixture=True, day_cap=5,
        note="REGISTERED 2026-12-04 by Olu, before it logged anything, on a fresh record. The other side of the retired "
             "corners_fav_no (favourite-side No, v2): the SAME selection, nothing retuned. A match whose own Kalshi 1X2 "
             "board has a de-vigged favourite of 0.55 or more, within 4 hours of kickoff; the rung is the one that rule "
             "would have picked (the LOWEST match-total rung whose No ask is 0.60 or more, No book 5c or tighter, No "
             "ask 0.95 or less, never a No under 0.30). The bet is the YES on that rung at the real Yes ask, taker "
             "fee, held to Kalshi's own settlement. One entry a match, five a day, read where the retired rule was "
             "read (after corners_total_under and corners_ucl_fade, which keep their matches). LOOK-BACK, disclosed: "
             "the No side went 5-8 on 13 (-43.0% after fees), and two retired corners lanes also lost on the "
             "under/No side (Corners total under 11-19, Corners team fade 6-13). That is the reason for looking and "
             "counts toward nothing here; in-sample bets never count. The control is corners_fav_fade_all: the same "
             "rung rule and the same Yes ask with no favourite filter, every match. Read at 10 settled, decide at 30; "
             "a match is one outcome."),
    "corners_fav_fade_all": dict(
        label="Control · corners total · Yes on the same rung, every match (no favourite filter)", kind="Rule",
        connected=True, site="edge-machine", sports=["soccer_corners"], baseline="population",
        one_per_corners_fixture_own=True,
        note="REGISTERED 2026-12-04 by Olu with corners_fav_fade, as its control and nothing else. The same rung rule "
             "(the LOWEST match-total rung whose No ask is 0.60 or more, No book 5c or tighter, No ask 0.95 or less), "
             "the same Yes ask, taker fee, held to settlement, within 4 hours of kickoff, but on EVERY match with "
             "such a rung: no favourite filter, no board needed, no daily cap. One entry a match for itself (it does "
             "not yield to or take from any other corners lane). It answers one question: is the favourite filter "
             "worth anything, or is the Yes on this rung just the Yes on this rung."),
    "corners_team_fade": dict(
        label="Corners team fade (Yes on the team rung the under model picks)", kind="Rule",
        connected=True, site="edge-machine", sports=[], baseline="population",
        retired_sports={
            "soccer_corners": "Retired 2026-10-24 by Olu, after leaving Production on 2026-10-20: "
                              "6 won, 13 lost on 19 settled, -36.3% after fees, z -1.47."
                              + RETIRED_TAIL},
        one_per_corners_fixture=True, day_cap=5,
        note="REGISTERED 2026-10-15 by Olu, before it logged anything. TEAM corner rungs only "
             "('Team: N+'). Start from the selection corners_under's team-under signal would make -- "
             "model under-edge 5c+ after fees (dispersion 1.74), within 4 hours, the strongest edge "
             "of the match -- and buy that rung's YES at its own Yes ask instead. Why: corners_under's "
             "team unders went 10-20 on 30 matches (-37.0%, z -1.98), while the Yes on the same rungs "
             "at the real Yes ask and fee made +24.4% (z +1.58). That record is the reason for "
             "looking and counts toward nothing here. The model's estimate is negative on every fade "
             "by construction, so it is judged on its record alone. One rung a match, five a day; "
             "the match-total lanes are registered first, so when they pick a match in the same run "
             "they keep it, and a match any corners lane has already bet is never entered again. "
             "Read at 30 settled."),
    "crypto_fav_band": dict(
        label="Crypto favourite band (Yes 0.70-0.80, 3 hours to the close)", kind="Rule",
        connected=True, site="edge-machine", sports=[],
        retired_sports={"crypto_fav": CRYPTO_FAV_BAND_RETIRED_WHY},
        changes=[
            (
                'READS 2026-10-13: up to three reads per window, 30 minutes apart, asked for by the '
                'VPS from lane_windows.py; a later read is skipped once every series of that close '
                'has an entry, and the one-entry-per-series-per-close rule is unchanged. The 2-3.5h '
                'window is now measured to the contract CLOSE (close_time), as the Econ/Finance Daily '
                'lanes do, not to the 5-minute-later expiry; equal prices go to the lower ticker. The '
                'record is not reset: band, window, liquidity floor and selection are the same rule.'),
        ],
        baseline="favourite_population",
        # The population is the YES favourites of this sport only (2026-10-18): the No mirror,
        # crypto_fav_band_below, logs NO favourites into the same sport, and without this each
        # lane's blind rule would silently pool the other lane's contests.
        favourite_side="a",
        # One bet per series per close token (KXBTCD + 26OCT0617), across runs.
        # one_per_day is the wrong switch: it keys on the date alone and would
        # allow only one coin that day. publish() reads this flag.
        one_per_coin_close=True,
        note="PRE-REGISTERED 2026-10-05, before it logged anything, and registered "
             "expecting to find nothing. Back the YES on a Kalshi coin-directional rung "
             "priced 0.70-0.80 inclusive, entered 2-3.5 hours before the 17:00 ET "
             "(21:00Z) close, so the bet is held about three hours and settles the same "
             "afternoon. ONE bet per coin per close, the LOWEST-priced rung in band — a "
             "ladder offers several at once (BTC offered 0.73 and 0.80 on 2026-10-05, HYPE "
             "offered fourteen), so the choice is fixed in advance instead of after seeing "
             "results. One per coin because rungs are NESTED, not exclusive: '$84,750 or "
             "above' and '$84,500 or above' settle on one move, and counting both is the "
             "defect that once inflated the spot baseline to z +10.40 against a true "
             "+0.24. FIVE coins are live (BTC, ETH, SOL, XRP, HYPE); four more are listed "
             "with no open event. WHAT IT MUST BEAT: the effective price at mid-band is "
             "0.7632 after the taker fee, so the band has to beat its own price by about "
             "1.3pp just to break even, which is roughly the whole size of the "
             "favourite-longshot bias anywhere this Sandbox has measured it — and the one "
             "direct prior is against it, the spot baseline's own 0.70-0.80 cell running "
             "-1.9pp at z -0.17 on 10 bets over 8 days. AN OUTCOME IS A DAY, NOT A BET: "
             "across 90 days of daily closes the five coins' returns correlate +0.757 on "
             "average, agree in sign 77.8% of the time, and all five move together on "
             "54.4% of days, so a day holds 1.24 independent draws and not five. Judged "
             "against backing every in-band rung in the window, so the lane only counts "
             "if picking the lowest beats the band itself. Read at 30 independent "
             "outcomes, about six weeks. A rung also needs a two-sided quote, a spread of "
             "3c or less and 25 contracts on the ask: HYPE quoted one price on fourteen "
             "consecutive strikes, which is a stale book, not a signal."),
    "crypto_fav_band_v2": dict(
        label="Crypto favourite band v2 (Yes 0.70-0.80, 3 hours to the close)", kind="Rule",
        connected=True, site="edge-machine", sports=[],
        retired_sports={"crypto_fav": CRYPTO_FAV_BAND_V2_RETIRED_WHY},
        baseline="favourite_population", favourite_side="a", one_per_coin_close=True,
        note="PRE-REGISTERED 2026-11-12 (docs/prereg_crypto_fav_band_v2_2026-11-12.md), before it logged anything, on a FRESH record, Sandbox "
             "paper only. The same rule as crypto_fav_band, unchanged: back the YES on a Kalshi coin-directional rung priced 0.70-0.80 "
             "inclusive (a rung BELOW the coin's price), entered 2-3.5 hours before the 17:00 ET close, one bet per coin per close, the "
             "LOWEST-priced rung in band, the same five coins, the same liquidity floor. Why it is back: the Crypto lanes review of "
             "2026-11-12 replayed it on Kalshi's daily ladders since June 1 at +11.1% after fees on 134 bets (+11.1% on 63 in a window nobody "
             "had looked at, +13.5% on 59, then -0.7% on 12), the same as the live No lane, and crypto_fav_band was retired 2026-11-03 "
             "on a record read in its weakest stretch. A replay is a reason to test, not a result: this record starts at zero and is the "
             "only one that counts. crypto_fav_band's own record (retired 2026-11-03) stays as its own line. Read at 30 settled, decide at 100."),
    "crypto_fav_band_below": dict(
        label="Crypto favourite band, below (No 0.70-0.80 on the rung above the price, 3 hours to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=["crypto_fav"],
        baseline="favourite_population",
        # Judged against the NO favourites of this sport, never the YES lane's contests.
        favourite_side="b",
        # One bet per series per close token, the same gate crypto_fav_band uses.
        one_per_coin_close=True,
        note="PRE-REGISTERED 2026-10-18, before it logged anything: the mirror of "
             "crypto_fav_band, on a fresh record and in the Sandbox only until it was moved to Production 2026-10-20. Back the NO on a "
             "Kalshi coin-directional rung whose NO ask is 0.70-0.80 inclusive, which is a "
             "rung ABOVE the coin's price ('$X or above' priced 0.20-0.30), entered 2-3.5 "
             "hours before the 17:00 ET close, measured to the contract close. ONE bet per "
             "coin per close, the CHEAPEST in-band NO (the rung nearest the price), equal "
             "prices to the lower ticker. Every other term is crypto_fav_band's, copied, "
             "not retuned: the same five coins (BTC, ETH, SOL, XRP, HYPE), the same close, "
             "the same up to three reads per window, and the same liquidity floor measured "
             "on the NO side (a two-sided NO quote, a spread of 3c or less, 25 contracts "
             "at the NO ask). WHY: on 727 settled Kalshi daily ladders, 2026-08-11 to "
             "10-17, entered at close minus 3 hours with a spread of 5c or less and z "
             "clustered by day, the 70-80c crypto favourite won on BOTH sides. Above (YES, "
             "the existing lane): 58/69 at 74c, +11.0%, z +1.81. Below (this rule): 63/75 "
             "at 75c, +9.4%, z +1.65 -- BTC 33/39, ETH 9/9, HYPE 7/8, SOL 9/12, XRP 5/7. "
             "Choosing the side from the trend added nothing, so there is no trend filter. "
             "The two sides lose on opposite moves, so together they unwind the YES lane's "
             "long-only lean. Neither figure reached z +2, and the research window is the "
             "one these numbers came from, so this record starts at zero. WHAT IT MUST "
             "BEAT is the YES lane's figure, unchanged: at the taker fee the effective "
             "price at mid-band is 0.7632, about 1.3pp over the price. An outcome is a "
             "DAY across all coins, as for the YES lane. Judged against backing the NO "
             "favourite on every rung this sport logged, one quote per contest. Read at "
             "30 independent outcomes."),
    "crypto_fav_band_60": dict(
        label="Crypto favourite band 60 (Yes 0.60 to under 0.70, 3 hours to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=[],
        retired_sports={"crypto_fav": CRYPTO_FAV_BAND_60_RETIRED_WHY},
        baseline="favourite_population", favourite_side="a", one_per_coin_close=True,
        note="PRE-REGISTERED 2026-10-18, before it logged anything, on a fresh record and in "
             "the Sandbox only: crypto_fav_band one band lower. Back the YES on the CHEAPEST "
             "rung per coin whose YES ask is at least 0.60 and UNDER 0.70, so the band never "
             "shares a price with the 0.70-0.80 lanes: a 0.70 rung belongs to those only, "
             "and they keep both ends inclusive as registered. Every other term is "
             "crypto_fav_band's: the same five coins, the 17:00 ET close, 2-3.5 hours before "
             "it measured to the contract close, up to three reads per window, one entry per "
             "coin per close, equal prices to the lower ticker, and the liquidity floor on "
             "the YES side (spread 3c or less, 25 contracts at the ask). WHY: the same "
             "727-ladder study (Kalshi daily ladders 2026-08-11 to 10-17, entry at close "
             "minus 3 hours, spread 5c or less, z clustered by day): YES 0.60-0.70 won 37/49 "
             "at 65c, +13.5%, z +1.53; +9.6% in the research half and +19.1% in the holdout. "
             "For comparison YES 0.70-0.80 was 58/69, +11.0%. Below z +2, so it is read like "
             "the others: an outcome is a day across all coins, judged against the YES "
             "favourite on every rung this sport logged, read at 30 independent outcomes."),
    "crypto_fav_band_below_60": dict(
        label="Crypto favourite band 60, below (No 0.60 to under 0.70 on the rung above the price, 3 hours to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=[],
        retired_sports={"crypto_fav": CRYPTO_FAV_BAND_BELOW_60_RETIRED_WHY},
        baseline="favourite_population", favourite_side="b", one_per_coin_close=True,
        note="PRE-REGISTERED 2026-10-18, before it logged anything, on a fresh record and in "
             "the Sandbox only: crypto_fav_band_below one band lower. Back the NO on the "
             "CHEAPEST rung per coin whose NO ask is at least 0.60 and UNDER 0.70, a rung "
             "above the coin's price; the band never shares a price with the 0.70-0.80 "
             "lanes, so a 0.70 NO belongs to crypto_fav_band_below only. Every other term is "
             "crypto_fav_band's: the same five coins, the 17:00 ET close, 2-3.5 hours before "
             "it measured to the contract close, up to three reads per window, one entry per "
             "coin per close, equal prices to the lower ticker, and the liquidity floor on "
             "the NO side (spread 3c or less, 25 contracts at the NO ask, which is the size "
             "at the YES bid). WHY: the same 727-ladder study (Kalshi daily ladders "
             "2026-08-11 to 10-17, entry at close minus 3 hours, spread 5c or less, z "
             "clustered by day): NO 0.60-0.70 won 42/52 at 65c, +21.3%, z +2.50; +15.1% in "
             "the research half and +33.1% in the holdout -- the strongest of the four "
             "crypto bands. For comparison NO 0.70-0.80 was 63/76, +7.9% in that table. An "
             "outcome is a day across all coins, judged against the NO favourite on every "
             "rung this sport logged, read at 30 independent outcomes."),
    "crypto_eth_fav_both": dict(
        label="Crypto ETH favourite, both sides (Yes and No 0.60-0.80, 3 hours to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=[],
        retired_sports={"crypto_fav": CRYPTO_BOTH_RETIRED_WHY["crypto_eth_fav_both"]},
        baseline="favourite_population",
        # Both sides: one YES and one NO per close (one_per_coin_close_side), so the blind
        # population is the favourites on either side (no favourite_side).
        one_per_coin_close_side=True,
        coin_series=("KXETHD",),
        yields_to=("crypto_fav_band_below",),
        note="PRE-REGISTERED 2026-10-20, before it logged anything, on a fresh record, and "
             "moved straight into Production on Olu's decision. ETH only (KXETHD). Back "
             "the cheapest YES rung whose YES ask is 0.60-0.80 inclusive AND the cheapest NO rung "
             "whose NO ask is 0.60-0.80 inclusive, so up to TWO bets per close, one a side. Every "
             "other term is crypto_fav_band's, copied, not retuned: the 17:00 ET close, entered "
             "2-3.5 hours before it measured to the contract close, up to three reads per window, "
             "one entry per side per close, equal prices to the lower ticker, and the liquidity "
             "floor on the side bought (a two-sided quote, a spread of 3c or less, 25 contracts at "
             "the ask). ONE MARKET, ONE LANE: a NO rung crypto_fav_band_below (No 0.70-0.80, all "
             "coins) already holds is skipped, logged as held by that lane, and the next cheapest "
             "in-band NO is taken if there is one. ""WHY: on 335 settled Kalshi daily 17:00 ET coin ladders, 2026-08-11 to "
             "10-17, priced 3 hours before the close with a spread of 5c or less, after the 7% "
             "fee, z clustered by day: 28/30 (93%) at 69c, +31.9%, z +3.76; halves +44% and +23%; YES side z +2.54, NO side z +2.88. CAVEAT, said plainly: the backtest window is the "
             "one this angle was FOUND on, on one coin, so the figure is a description of that "
             "window and not a forecast; this record starts at zero and is what judges it. An "
             "outcome is a DAY, as for every crypto lane. Judged against backing the favourite "
             "on every rung this sport logged, one quote per contest. Read at 30 independent "
             "outcomes."),
    "crypto_sol_fav_both": dict(
        label="Crypto SOL favourite, both sides (Yes and No 0.60-0.80, 3 hours to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=[],
        retired_sports={"crypto_fav": CRYPTO_BOTH_RETIRED_WHY["crypto_sol_fav_both"]},
        baseline="favourite_population",
        # Both sides: one YES and one NO per close (one_per_coin_close_side), so the blind
        # population is the favourites on either side (no favourite_side).
        one_per_coin_close_side=True,
        coin_series=("KXSOLD",),
        yields_to=("crypto_fav_band_below",),
        note="PRE-REGISTERED 2026-10-20, before it logged anything, on a fresh record, and "
             "moved straight into Production on Olu's decision. SOL only (KXSOLD). Back "
             "the cheapest YES rung whose YES ask is 0.60-0.80 inclusive AND the cheapest NO rung "
             "whose NO ask is 0.60-0.80 inclusive, so up to TWO bets per close, one a side. Every "
             "other term is crypto_fav_band's, copied, not retuned: the 17:00 ET close, entered "
             "2-3.5 hours before it measured to the contract close, up to three reads per window, "
             "one entry per side per close, equal prices to the lower ticker, and the liquidity "
             "floor on the side bought (a two-sided quote, a spread of 3c or less, 25 contracts at "
             "the ask). ONE MARKET, ONE LANE: a NO rung crypto_fav_band_below (No 0.70-0.80, all "
             "coins) already holds is skipped, logged as held by that lane, and the next cheapest "
             "in-band NO is taken if there is one. ""WHY: on 335 settled Kalshi daily 17:00 ET coin ladders, 2026-08-11 to "
             "10-17, priced 3 hours before the close with a spread of 5c or less, after the 7% "
             "fee, z clustered by day: 32/38 (84%) at 72c, +15.5%, z +1.92; halves +11% and +25%. CAVEAT, said plainly: the backtest window is the "
             "one this angle was FOUND on, on one coin, so the figure is a description of that "
             "window and not a forecast; this record starts at zero and is what judges it. An "
             "outcome is a DAY, as for every crypto lane. Judged against backing the favourite "
             "on every rung this sport logged, one quote per contest. Read at 30 independent "
             "outcomes."),
    "commod_fav_band": dict(
        label="Commodities favourite band (Yes 0.70-0.80, 3 hours to the close)", kind="Rule",
        connected=True, site="edge-machine", sports=[],
        retired_sports={"commodities_fav": COMMOD_FAV_BAND_RETIRED_WHY},
        changes=[
            (
                'AMENDMENT 2026-10-24 (Olu): at most ONE entry per close across KXGOLDD and KXSILVERD '
                'combined, because gold and silver move together (+0.89, the same direction on 90% of '
                'days in the lane\'s own research) and on 2026-10-22 both lost the same day (silver '
                'above 54.75 at 71c, gold above 4033 at 78c). If both qualify the larger edge over its '
                'price is kept, equal edge the cheaper ask, still tied gold; this lane carries no model '
                'probability, so its edge is equal on every rung and in practice the cheaper ask is kept, '
                'then gold. An entry already logged at an earlier read of the same close wins. The one '
                'cut is logged as a non-bet row with the reason "gold/silver cap: <other> taken" so the '
                'record shows what the cap cut. Past rows are not rewritten; every other term, and the '
                'near-certain lanes, are unchanged.'),
            (
                'READS 2026-10-13: up to three reads per window, 30 minutes apart, asked for by the '
                'VPS from lane_windows.py; a later read is skipped once every series of that close '
                'has an entry, and the one-entry-per-series-per-close rule is unchanged. The 2-3.5h '
                'window is now measured to the contract CLOSE (close_time), as the Econ/Finance Daily '
                'lanes do, not to the 5-minute-later expiry; equal prices go to the lower ticker. The '
                'record is not reset: band, window, liquidity floor and selection are the same rule.'),
        ],
        baseline="favourite_population",
        # Scoped to its own side and band (2026-10-20, with commod_nc_yes/_no in the same
        # sport). A guard, not a change: every row this sport logged before that date is
        # this lane's own 0.70-0.80 Yes, so its blind rule reads exactly as it did.
        favourite_side="a", favourite_band=(0.70, 0.80),
        # One bet per series per close token (KXWTI + 26OCT0814), across runs, the
        # same gate crypto_fav_band uses. publish() reads this flag.
        one_per_coin_close=True,
        # AMENDED 2026-10-24: at most ONE entry per close across gold and silver combined
        # (COMMOD_CLOSE_CAPS; applied in publish()). Past rows are not rewritten.
        one_per_close_group=True,
        # Store the book the rung was taken at (bid, ask, ask size). The ledger has
        # never kept ask size, so the 25-contract floor could not be checked against
        # history; this lane's rows carry it so the first weeks answer that. Read by
        # publish(); no other lane sets it, so no other lane's rows change shape.
        store_book=True,
        note="PRE-REGISTERED 2026-10-08, before it logged anything, and registered "
             "expecting to find nothing: the crypto favourite-band question asked of "
             "Kalshi's daily commodity ladders. Back the YES on a daily 'above $X' rung "
             "priced 0.70-0.80 inclusive on WTI crude, Brent crude, gold, silver, copper "
             "or natural gas, entered 2-3.5 hours before that series' close, so the bet "
             "is held about three hours and settles the same afternoon. Every parameter "
             "is the crypto lane's, copied, not retuned: the band, the window, the lowest "
             "qualifying rung, one per commodity per close, a two-sided quote with a "
             "spread of 3c or less and 25 contracts on the ask, read at 30 independent "
             "outcomes. The ONE change a commodity fact forces is the close: WTI settles "
             "at 14:30 Eastern and the other five at 17:00 Eastern, so the scanner reads "
             "twice a day, once inside each window (10:00-11:30 Central for WTI, "
             "12:30-14:00 Central for the rest), each matched in Eastern so the November "
             "clock change moves it with the exchange. One per commodity because rungs "
             "are NESTED: '$82 or above' and '$81.50 or above' settle on one print, and "
             "counting both is one bet counted twice. A MARKET-DAY IS A TRADING DAY: these "
             "ladders exist only on days the exchanges trade, so a weekend or a US "
             "exchange holiday is no market-day at all, not a skipped entry, and a rung "
             "that is somehow listed on one is refused. In three weeks of ledger the "
             "17:00 group listed Monday to Thursday only while WTI listed Fridays too; if "
             "that holds, the 30-day read takes about seven weeks rather than six. AN "
             "OUTCOME IS A DAY, NOT A BET, and the pairs are stated: on the ledger's own "
             "graded rungs gold and silver moved together at +0.89 (sign agreement 90%), "
             "WTI and Brent at +0.84 (75%), and copper with the metals at +0.70 to +0.85, "
             "over 8-10 settled days each, so a day where both members of a pair fire "
             "is reported per commodity on the page and judged as one outcome in the "
             "record, as the Crypto method explains. Natural gas is closer to "
             "independent of the pairs and is clustered with the day all the same, "
             "which errs toward too little evidence rather than too much. Judged against "
             "backing every in-band rung in the window, so the lane only counts if "
             "picking the lowest beats the band itself. WHAT IT MUST BEAT is the crypto "
             "figure, unchanged: at the taker fee the effective price at mid-band is "
             "0.7632, so the band has to beat its own price by about 1.3pp to break "
             "even. The one prior is against it: the commodity price baseline found this "
             "board efficient where it is normally traded, 87.7% won against 87.5% "
             "priced over 61 days. SETTLEMENT, read live from Kalshi before the first "
             "log: WTI settles on ICE's daily settlement price of the front-month "
             "contract at 14:30 ET; Brent, gold, silver, copper and natural gas settle "
             "on Pyth's one-minute candle close at 17:00 ET. THE FRIDAY GAP IS KALSHI'S "
             "CALENDAR: since March 2026 the five 17:00 daily series have listed Monday "
             "to Thursday only (about 110 settled events each, none on a Friday); "
             "Friday's 17:00 close is a separate weekly series (KXGOLDW and kin, the "
             "same ladder shape) that is NOT part of this registration. The ask size at "
             "the in-band rungs inside the window was not measurable before the first "
             "read; this lane stores the bid, ask and ask size of every rung it takes, "
             "and commodities_ladders.md carries the pre-market snapshot and the open "
             "question."),
    "commod_nc_yes": dict(
        label="Commodities near-certain, Yes (Yes 0.90-0.98, the last hour to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=[],
        retired_sports={"commodities_fav": COMMOD_NC_YES_RETIRED_WHY},
        baseline="favourite_population",
        # Judged against the YES favourites this sport logged inside ITS band only, so the
        # 70-80c lane's contests and the No lane's never enter its blind rule.
        favourite_side="a", favourite_band=(0.90, 0.98),
        one_per_coin_close=True, store_book=True,
        note="PRE-REGISTERED 2026-10-20, before it logged anything, on a fresh record, in the "
             "Sandbox only and on paper only. Back the YES on a Kalshi daily commodity 'above "
             "$X' rung whose YES ask is 0.90-0.98 inclusive, entered 1 hour before that "
             "series' close: the window is 75 to 45 minutes before it, read up to three "
             "times inside it. ONE bet per commodity per close, the CHEAPEST in-band YES (the "
             "rung nearest the price), equal prices to the lower ticker. Every other term is "
             "commod_fav_band's, copied and not retuned: the six series (WTI, Brent, gold, "
             "silver, copper, natural gas), the closes (WTI 14:30 ET, the rest 17:00 ET), "
             "Eastern-time windows, trading days only, a two-sided quote with a spread of 3c "
             "or less and 25 contracts at the ask, settlement on Kalshi's own result, the 7% "
             "taker fee, and an outcome per market-day, clustered by day. ONE MARKET, ONE "
             "LANE across the commodity lanes, in the order commod_fav_band, commod_nc_yes, "
             "commod_nc_no. WHY: on 229 settled Kalshi daily commodity ladders, 47 trading "
             "days 2026-08-11 to 10-15, cheapest in-band contract per event, spread 5c or "
             "less, after the fee and z clustered by day, YES 0.90-0.98 at 1 hour before the "
             "close won 148/152, 97% at 94c, +3.5%, z +2.65, and held in both halves (split "
             "2026-09-14): +5% and +2%. The same band at 3 hours LOST (-1.8%), so the edge "
             "is only in the last hour. CAVEAT: a thin edge, about 3c per win, where one "
             "loss costs about 16 wins. The research window is the one the angle was found "
             "on, so the record starts from zero. Read at 30 independent market-days, "
             "judged against backing every in-band rung in the window (the blind baseline "
             "the other lanes use)."),
    "commod_nc_no": dict(
        label="Commodities near-certain, No (No 0.90-0.98, the last hour to the close)",
        kind="Rule", connected=True, site="edge-machine", sports=[],
        retired_sports={"commodities_fav": COMMOD_NC_NO_RETIRED_WHY},
        baseline="favourite_population",
        # Judged against the NO favourites this sport logged inside ITS band only.
        favourite_side="b", favourite_band=(0.90, 0.98),
        one_per_coin_close=True, store_book=True,
        note="PRE-REGISTERED 2026-10-20, before it logged anything, on a fresh record, in the "
             "Sandbox only and on paper only: commod_nc_yes on the NO side. Back the NO on a "
             "Kalshi daily commodity 'above $X' rung whose NO ask (1 - the Yes bid) is "
             "0.90-0.98 inclusive, entered 1 hour before that series' close: the window is "
             "75 to 45 minutes before it, read up to three times inside it. ONE bet per "
             "commodity per close, the CHEAPEST in-band NO (the rung nearest the price), "
             "equal prices to the lower ticker. Every other term is commod_fav_band's, "
             "copied and not retuned: the six series, the closes (WTI 14:30 ET, the rest "
             "17:00 ET), Eastern-time windows, trading days only, a two-sided NO quote with a "
             "spread of 3c or less and 25 contracts at the NO ask (the size at the Yes bid), "
             "settlement on Kalshi's own result, the 7% taker fee, and an outcome per "
             "market-day, clustered by day. ONE MARKET, ONE LANE across the commodity lanes, "
             "in the order commod_fav_band, commod_nc_yes, commod_nc_no; a rung cannot be "
             "90c+ on both sides, but the guard is applied anyway. WHY: on 229 settled Kalshi "
             "daily commodity ladders, 47 trading days 2026-08-11 to 10-15, cheapest in-band "
             "contract per event, spread 5c or less, after the fee and z clustered by day, NO "
             "0.90-0.98 at 1 hour before the close won 150/155, 97% at 94c, +2.7%, z +2.09, "
             "and held in both halves (split 2026-09-14): +2% and +3%. The same band at 3 "
             "hours LOST (-3.3%), so the edge is only in the last hour. CAVEAT: a thin edge, "
             "about 3c per win, where one loss costs about 16 wins. The research window is "
             "the one the angle was found on, so the record starts from zero. Read at 30 "
             "independent market-days, judged against backing every in-band rung in the "
             "window (the blind baseline the other lanes use)."),
    "spot": dict(
        label="Spot price (no-change baseline)", kind="Baseline", connected=False,
        retired="2026-10-05: ANSWERED, which is why it is retired rather than eliminated. "
                "It was built to decide whether connecting a crypto forecaster was worth "
                "it, and over 22 days (2026-09-12 to 10-04) it came back exactly flat: 26 "
                "market-days, 15 won v 14.44 priced, -0.91% (-3.62% after fees), z -0.07, "
                "against -1.30% for its blind rule. It beat the closing price on 50.0% of "
                "16 fresh closes — the definition of noise — and routed 0 of its bets, so "
                "it was never publishable. The answer is that Kalshi's coin buckets are "
                "efficiently priced, so nothing subtler is worth adding ON A FORECAST. "
                "There is no fade to keep open: a flat null hypothesis has no other side "
                "to take, which is the whole difference between this and an elimination. "
                "TWO THINGS ABOUT ITS RECORD, both stated rather than buried. Its series "
                "map was WRONG for its entire life — Kalshi had renamed the directional "
                "series and only KXSOLD and KXHYPED ever resolved — so 89 of 97 bets were "
                "SOL and 8 were XRP, and it never saw BTC or ETH at all. And `cap` kept "
                "ladders whole at 60, so exactly ONE crypto ladder entered the universe "
                "per run. Neither changes the verdict (both bugs are now fixed, and the "
                "surviving record is flat), but it was a Solana lane, not a crypto one. "
                "Its successor asks a DIFFERENT question and is not a retune of this one: "
                "crypto_fav_band tests whether the PRICE is biased in the 0.70-0.80 band "
                "over a three-hour hold, not whether a forecast beats it.",
        site="coingecko.com", sports=["crypto"],
        note="Today's price carried forward, backing whichever bucket it already sits in. "
             "Not really a forecast — the null hypothesis. A crypto source that cannot "
             "beat assuming nothing changes is not worth connecting. Of a day's rungs it "
             "took the one nearest a coin flip, which is also why it could never test the "
             "favourite band: by construction it refused to generate a sub-0.50 bet."),
    "sportsgambler": dict(
        label="SportsGambler", kind="Tipster site", connected=False, retired='2026-09-15: 20 won v 21.2 priced on 43 settled (z -0.36, -7.0%). Its match tips add nothing over the price.',
        site="sportsgambler.com", sports=["soccer"],
        note="A named analyst's Main Match Prediction per fixture across 14 leagues. Only "
             "its To Win and Draw calls are scored — about one tip in six; the rest are "
             "over/unders, Asian handicaps and BTTS, which settle a different question. "
             "Its tennis, table-tennis, cricket and boxing pages are not scored: they "
             "restate the bookmaker line as prose, so following them only measures the "
             "favourite."),
    "olbg": dict(
        label="OLBG community tips", kind="Tipster site", connected=True,
        site="olbg.com", sports=["boxing", "mma"],
        note="A tipster community whose members post a Win Fight tip per bout. Reduced to "
             "one call per fight: a fighter must be the most popular selection, with at "
             "least three tips and a strict majority of them. Its tipsters compete on "
             "profit and often pile onto the draw at long odds; a fight whose top tip is "
             "the draw is no call, because the venue fight markets are two-way. Boxing, "
             "UFC and other MMA share its one listing page. The only connected tipster "
             "for either."),
    "soccerpredictions": dict(
        label="SoccerPredictions.ai", kind="Tipster site", connected=True,
        site="soccerpredictions.ai", sports=["soccer"],
        note="One published tip per fixture. Only plain Home / Away / Draw calls are "
             "scored; combined tips such as 'Home & Over 2.5' are a different bet and are "
             "dropped rather than read as a result pick."),
    "tennisexplorer": dict(
        label="Tennis Explorer", kind="Tipster site", connected=False,
        site="tennisexplorer.com", sports=["tennis"],
        note="Parser written and kept, but the match page carries a price on only a "
             "handful of rows — most cells are empty. Connecting it would have produced "
             "an almost-always-zero column indistinguishable from a broken feed."),
    "pickwatch": dict(
        label="NFL Pickwatch (expert consensus)", kind="Tipster site", connected=False,
        site="nflpickwatch.com", sports=["nfl"],
        note="Expert consensus is rendered client-side and the useful views sit behind a "
             "paid trial, so there is nothing a plain fetch can read."),
    "forebet": dict(
        label="Forebet", kind="Tipster site", connected=False,
        site="forebet.com", sports=["nfl", "cricket", "tennis"],
        note="Cloudflare returns 403 to any non-browser request, including from GitHub's "
             "runners. Reachable only through a headless browser, which this pipeline "
             "deliberately does not run."),
    "scores24": dict(
        label="Scores24 (editorial tips)", kind="Tipster site", connected=True,
        site="scores24.live", sports=["soccer", "nfl"],
        retired_sports={
            "mlb": "2026-09-18: 12 won v 13.6 priced on 24 settled (z -0.68, -14.9% after fees). "
                   "Eliminated 2026-09-21: fails in EVERY direction — on 36 settled its picks lost 4.5% and backing the other side lost 2.8%.",
            "tennis": "Eliminated 2026-09-21: fails in EVERY direction — backing its tennis picks lost 4.7% after fees on 17, and backing the other side lost 2.9%."},
        note="Named human tipsters publishing a written call per match. Cloudflare 403s "
             "every plain request, so this is the one source fetched through a real "
             "headless browser. Only its MATCH-WINNER tips are scored — its totals and "
             "handicap tips settle on a different question than the market they would "
             "be booked against."),
    "pinnacle": dict(
        label="Pinnacle (via The Odds API)", kind="Sportsbook", connected=True,
        site="pinnacle.com", sports=["soccer", "boxing", "mma", "cricket", "tennis"],
        note="The sharpest book there is — it takes the largest limits and moves on sharp "
             "money rather than shading against the public — de-vigged to a fair "
             "probability and read through The Odds API (ODDS_API_KEY), and backed where it "
             "beats the venue's ask by 3pp. Planned after every other source: the month's "
             "paced credits go first to the sport keys with the most contests no tipster, "
             "model or book covers. Soccer is de-vigged three-way. Coverage is partial: "
             "boxing and MMA well, soccer by league, cricket on majors and internationals, "
             "tennis only at the big tournaments — not ITF or Challenger."),
    "pin_totals": dict(
        label="Pinnacle's goal total v Kalshi's", kind="Sportsbook", connected=True,
        site="pinnacle.com", sports=[],
        retired_sports={sp: PIN_TOTALS_RETIRED_WHY for sp in ("soccer_o25", "soccer_o25_cup", "soccer_o25_intl")},
        note="Pre-registered 2026-09-22, before it logged anything. No forecast and no form: "
             "Pinnacle's own over-2.5 price, de-vigged against its under, backed where it beats "
             "the Kalshi ask by 3pp — the standing edge every price source here is held to. "
             "Why: on 152 graded fixtures the book's de-vigged fair was accurate to within a "
             "point on four of five markets and our own model was worse on all five, so the "
             "remaining question is not who forecasts better but whether the young exchange "
             "and the sharp book ever disagree. The same test on the match winner already "
             "failed — 57 soccer quotes, not one reaching 3pp, which is why soccer is retired "
             "from paid match-winner calls — and totals are a different market with a "
             "different book. Only the 2.5 line, because it is the one both venues quote "
             "without paying for alternates. Lines over an hour old are dropped. A run buys "
             "at most one league key. While the match-winner lane is still logging, this lane "
             "takes at most half the run's paced credits, so that lane keeps its share. While "
             "the match-winner lane is fully paused, it spends nothing, and this lane may use "
             "the whole paced allowance. Either way the month's budget does not shorten."),
}

# 2026-11-02 (Olu: "move six soccer rules back to the Sandbox, research them later"): four of them were Stage
# pairs in Production; each is paper again on its whole record (sandbox_track.PAIR_REMOVALS). The note is
# the page's own statement of it, with the dates.
BACK_IN_SANDBOX = {
    "ere_draw": "Production 2026-10-11 to 2026-11-02, back in the Sandbox with its whole record (paper).",
    "liga_btts_even": "Production 2026-10-08 to 2026-11-02, back in the Sandbox with its whole record (paper).",
    "team2_form_l10": "Clubs scope: Production 2026-10-16 to 2026-11-02, back in the Sandbox with its whole record (paper).",
    "o15_ranked": "Internationals scope: Production 2026-10-01 to 2026-11-02, back in the Sandbox with its whole record (paper).",
}
for _name, _text in BACK_IN_SANDBOX.items():
    SOURCES[_name]["note"] = SOURCES[_name]["note"].replace("Measured in the Sandbox; not in Production.", "Measured in the Sandbox.") + " " + _text
# 2026-11-06 (Olu, knowing both are tiny samples): one scope of each rule is in Production by hand, at the default stake.
SOURCES["team2_form_l10"]["note"] += " Internationals scope: in Production 2026-11-06 to 2026-11-16 (Olu), back in the Sandbox with its whole record (paper); Cups stays in the Sandbox."
SOURCES["u35_low_scoring"]["note"] += " Cups scope: in Production from 2026-11-06 (Olu), as its Internationals scope has been since 2026-10-04; Clubs stays retired."


# ---------------------------------------------------------------------------
# Paused lanes (2026-09-25). Approved in full; paper only.
# ---------------------------------------------------------------------------
# A paused lane logs no NEW entry. Every row already in the ledger stays, with its
# result and its P/L, and any entry still open keeps settling on the usual grade.
# Nothing here deletes a source, an adapter, or a row.
#
# Re-enable a whole lane by deleting its line. Re-enable one sport of a partial
# pause by deleting that sport from its set. Re-enable NFL for sources that are
# not themselves paused by deleting "nfl" from PAUSED_SPORTS. Both gates apply:
# taking "nfl" out of PAUSED_SPORTS does not resume a source that is paused on
# its own, and taking a source off PAUSED_LANES does not resume NFL.
#
# tt_band_55_60, cmd_tail and sportsgambler were already retired (connected=False)
# before this list. They stay listed, so setting connected=True does not by itself
# resume them — delete the line as well. Their open rows still settle.
#
# Value None pauses every sport. {"keep": {...}} pauses every sport not named.
# {"sports": {...}} pauses only those sports.

SOURCES["tennis_utr_shortlist_v1"] = dict(
    label="UTR daily shortlist · up to 3 singles", kind="Rule", connected=True,
    site="edge-machine", sports=[], baseline="favourite_population",
    retired_sports={"tennis": UTR_SHORTLIST_RETIRED_WHY},
    note="UNPROVEN PAPER RULE v1, registered 2026-10-14. UTR singles on Polymarket US only, "
         "70 cents to below 75 cents, within 3 hours of the venue-confirmed start. A fresh "
         "open public order book (at most 5 minutes old), spread at most 3 cents, and enough "
         "top-level depth for the modeled $100 entry are mandatory; unknown depth is skipped. "
         "Rank simultaneously eligible candidates by lowest fee-adjusted cost (existing 6% "
         "paper fee model), then narrower spread, greater depth, earlier start and market ID. "
         "At most 3 picks per America/Chicago calendar day across all refreshes, no forced quota, "
         "one pick per match. Singles only. Eligible unselected candidates are retained as "
         "unstaked comparisons. Freeze these parameters for the next 50 settled selections; "
         "historical fitted results are not this rule's record. Listed in Production by owner "
         "request, which is not evidence of a proven edge or an order-placement instruction.")

# Collected independently by daily_track; the main venue sweep must not fetch it.
SPORTS["econ_daily"] = "Econ Daily"
EXTERNAL_COLLECTORS = {"econ_daily": "daily_track"}
SOURCES["econ_daily_fav_band"] = dict(
    label="Econ Daily favourite band", kind="Rule", connected=True,
    site="kalshi.com", sports=["econ_daily"], baseline="population",
    note="Owner-promoted 2026-10-14. The daily-v1 rule on supported daily economic "
         "above-threshold contracts: YES 70–80 cents, spread at most 3 cents, 25+ "
         "contracts at the ask, 2–3.5 hours before the verified contract close. "
         "One frozen entry per event. Paper performance is not an account fill record. "
         "Back to the Sandbox 2026-10-20 on its whole record (6-2, -0.3% after fees at the time), "
         "replaced in Production by the two near-certain lanes below.")
# Pre-registered 2026-10-20 (Olu), both in Production from that day on a fresh record. Collected
# by daily_track.nc_run, published by daily_production. AAA national gas and diesel only.
SOURCES["econ_nc_yes"] = dict(
    label="Near-certain · last hour · YES", kind="Rule", connected=True,
    site="kalshi.com", sports=["econ_daily"], baseline="population",
    note="Pre-registered 2026-10-20. YES on the cheapest KXAAAGASD / KXDIESELD rung whose YES "
         "ask is 90-98c inclusive, 75-45 minutes before the verified close; spread at most "
         "3c, 25+ contracts at the YES ask, one entry per event, ties to the lower ticker. "
         "Thin payoff: one loss costs about 16 wins.")
SOURCES["econ_nc_no"] = dict(
    label="Near-certain · 3h · NO", kind="Rule", connected=True,
    site="kalshi.com", sports=[], retired_sports={"econ_daily": ECON_NC_NO_RETIRED_WHY}, baseline="population",
    note="Pre-registered 2026-10-20. NO on the cheapest KXAAAGASD / KXDIESELD rung whose NO "
         "ask (1 - YES bid) is 85-95c inclusive, 3.5-2 hours before the verified close; "
         "spread at most 3c, 25+ contracts at the NO ask, one entry per event, ties to the "
         "lower ticker. Thin payoff: one loss costs about 10 wins.")

PAUSED_LANES = {
    # Owner stopped the previous tennis rules on 2026-10-14. Keep history and grading.
    "tennis_fav_band": None,
    "tennis_fav_band_3h": None,
    "tennis_combo2": None,
    "pm_combo2": None,
    # −6.7% after fees.
    "covers": None,
    # Kalshi, all of it MLB, −19.7% after fees.
    "kalshi": None,
    # Outside soccer is negative. Soccer (n=11, +6.2%) stays.
    "scores24": {"keep": frozenset({"soccer"})},
    # The whole comparison lane, MLB included.
    "polymarket": None,
    "draftkings": None,
    "mlb_fade_streak": None,
    # The follow direction. Weather is removed below; this line stays so the
    # pause list still names nws.
    "nws": None,
    # Already retired. Kept here so reconnecting it does not resume it.
    "tt_band_55_60": None,
    # MMA −11.9%. Boxing, and any other OLBG sport, stays.
    "olbg": {"sports": frozenset({"mma"})},
    # 1 of 6.
    "pinnacle": None,
    # Flat, with tail risk. Already retired; kept here so it cannot resume alone.
    "cmd_tail": None,
    "btts_form_l10": None,
    # Production is active: the club pair was returned by hand on 2026-10-08.
    # Its older source-wide pause must not suppress that Production rule.
    # Cup and international variants remain outside Production and paused.
    "o15_form_l10": {"keep": frozenset({"soccer_o15"})},
    # Already retired. Kept here so reconnecting it does not resume it.
    "sportsgambler": None,
    # 3- and 4-leg tennis baskets. The 2-leg lanes (tennis_combo2, pm_combo2) stay.
    "tennis_combo3": None,
    "tennis_combo4": None,
    "pm_combo3": None,
    "pm_combo4": None,
    "nhl_dog_pl": None,
    "gas_nochange": None,
    # espn_fpi NFL was paused here 2026-09-25 and resumed by the owner 2026-10-16: 4-4 on 8
    # since its 2026-09-21 reset (+28.5% after fees), 2 short of the 10-entry review.
}

# Every NFL entry, from any lane, including a source that is not listed above. Emptied
# 2026-10-16 so espn_fpi NFL can log again; the other NFL sources (polymarket, kalshi)
# stay paused on their own lines above.
PAUSED_SPORTS = frozenset()

# Weather, and the tip lanes taken off the board with it. Stored rows stay in the
# ledger files. No run logs a new bet on one of them, and no page renders one,
# including past rows, the eliminated list, and notes. Deleting a pause line
# above does not resume a removed lane. covers and nhl_dog_pl stay here: they
# are retired, and the pairs that lose both ways are eliminated, and a removed
# lane still never renders.
# A sport-scoped pair is removed only for that sport: ESPN FPI NFL stays, and so
# do Polymarket US tennis, MMA, cricket and boxing, and Kalshi outside MLB.
REMOVED_SOURCES = frozenset({
    "nws", "nws_fade",
    "cmd_tail", "gas_nochange", "draftkings", "scores24", "covers",
    "nhl_dog_pl", "tt_band_55_60", "tennis_fav_band", "pinnacle",
    "sportsgambler", "soccerpredictions",
    # 2026-10-04, removed by Olu. Off every page. olbg is boxing and MMA only,
    # and none of these four feeds a lane that stays.
    "olbg", "mma_fav_band", "mlb_fade_streak", "nhl_rest_edge",
})
REMOVED_SPORTS = frozenset({"climate"})
REMOVED_LANES = frozenset({
    ("espn_fpi", "mlb"),
    ("polymarket_us", "table_tennis"),
    ("polymarket_us", "mlb"),
    ("polymarket", "table_tennis"),
    ("polymarket", "mlb"),
    ("kalshi", "mlb"),
})
# Venue listings for a sport whose every pick lane is gone. Table tennis has
# no kept reader. MLB joined it on 2026-10-04: the fade-the-streak rule was
# the last source that read those prices. Kalshi, ESPN FPI, Polymarket and
# Polymarket US were already off MLB.
#
# `crypto` IS NOT HERE YET, deliberately. spot retired 2026-10-05 and was its only lane,
# so collect() now spends a Kalshi read a run on a domain nothing bets. Adding it stops
# that fetch -- but spot still had two open SOL bets closing 2026-10-05 17:00 ET when it
# was retired, and cutting a lane's venue read is how an open bet gets stranded. Add
# `crypto` here once those two have settled. `crypto_fav` is its own domain and unaffected.
REMOVED_VENUE_SPORTS = frozenset({"table_tennis", "mlb"})

_NOT_PAUSED = object()


def lane_removed(source, sport=None):
    """True when this lane is off the board. The stored row stays in the file."""
    if source in REMOVED_SOURCES or sport in REMOVED_SPORTS:
        return True
    return sport is not None and (source, sport) in REMOVED_LANES


def removed_row(q):
    """True for a stored row that pages, grading, and pricing leave alone.

    The row stays in the ledger. A kept lane's own baseline still reads it
    when that lane is assessed on the full ledger. Another source's stamp row
    reads it too, because that row is the full ledger minus only the source
    being judged. A blind baseline and every other cross-lane total read the
    filtered copy, so this row counts in none of those. Hiding the lane also
    stops a new bet.
    """
    return lane_removed(q.get("source"), q.get("sport"))


weather_row = removed_row


def _paused_ignoring_removal(source, sport):
    """Pause from PAUSED_LANES and PAUSED_SPORTS, ignoring lanes taken off the board."""
    if sport in PAUSED_SPORTS:
        return True
    spec = PAUSED_LANES.get(source, _NOT_PAUSED)
    if spec is _NOT_PAUSED:
        return False
    if spec is None:
        return True
    if "keep" in spec:
        return sport not in spec["keep"]
    return sport in (spec.get("sports") or ())


def _fully_paused_ignoring_removal(source):
    sports = (SOURCES.get(source) or {}).get("sports") or ()
    if not sports:
        return _paused_ignoring_removal(source, None)
    return all(_paused_ignoring_removal(source, sp) for sp in sports)


def lane_paused(source, sport):
    """True when (source, sport) must not log a new entry.

    Open bets on a paused lane still grade. Open bets on a removed lane do
    not: grade() skips a removed row. Re-enable a pause by editing
    PAUSED_LANES or PAUSED_SPORTS — see those. A removed lane is not a pause:
    deleting its line does not resume a fetch or a bet.
    """
    if lane_removed(source, sport):
        return True
    return _paused_ignoring_removal(source, sport)


def source_fully_paused(source):
    """True when no sport this source logs may take a new entry."""
    sports = (SOURCES.get(source) or {}).get("sports") or ()
    if not sports:
        return lane_paused(source, None)
    return all(lane_paused(source, sp) for sp in sports)


def fetch_skipped(source, sport):
    """True when this (source, sport) must not be fetched.

    A removed lane is never fetched. A source the pause list already silences on
    every sport it logs is not fetched either. Removal does not by itself skip a
    sport the pause list still allows: ESPN FPI NFL stays fetched while its MLB
    lane does not.
    """
    if lane_removed(source, sport):
        return True
    return _fully_paused_ignoring_removal(source)


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

# {source: "ok" | "down: reason"} for the current run, written by the adapters that fetch
# pages. It separates "the site could not be read" from "the site had nothing to say":
# Oddspedia's cricket page once carried exactly two tips, on opposite sides of the same
# match, so its consensus rightly made no call — and a count-based alarm reported the
# feed as broken while the page was loading fine.
FEED_STATUS = {}


def _mark(name, ok, why="unreachable"):
    """Record a source's health; one successful page anywhere makes the source "ok"."""
    if ok:
        FEED_STATUS[name] = "ok"
    elif FEED_STATUS.get(name) != "ok":
        FEED_STATUS[name] = f"down: {why}"


def _mark_urls(name, urls):
    import sandbox_browser as B
    states = [B.STATUS.get(u, "not fetched") for u in urls]
    bad = next((st for st in states if st != "ok"), "not fetched")
    _mark(name, any(st == "ok" for st in states), bad)


def _get(url, tries=3, timeout=20):
    """GET JSON, with a curl fallback.

    urllib is the repo convention and is what works inside GitHub Actions. It is NOT
    what works from this machine: the local sandbox's egress makes ESPN answer urllib
    with 403 while answering curl normally. Falling back rather than switching wholesale
    keeps CI on the path the rest of the repo already uses, and still lets the exact same
    script be run and debugged locally.
    """
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as f:
                return json.load(f)
        # OSError covers URLError, timeouts and a dropped connection; HTTPException covers
        # a truncated body; ValueError covers bad JSON. The narrower list this replaced
        # let http.client.RemoteDisconnected through, and one Polymarket hiccup crashed
        # an entire run — no grading, nothing saved.
        except (OSError, http.client.HTTPException, ValueError) as e:
            last = e
            time.sleep(1.2 * (i + 1))
    try:
        out = subprocess.run(
            ["curl", "-s", "--max-time", str(timeout), "-A", UA, url],
            capture_output=True, text=True, timeout=timeout + 10)
        if out.stdout:
            return json.loads(out.stdout)
    except Exception:
        pass
    raise RuntimeError(f"fetch failed [{type(last).__name__}: {last}] {url}")


# ---------------------------------------------------------------------------
# Name matching
# ---------------------------------------------------------------------------

# Words that carry no identity. "red"/"white" stay IN on purpose: dropping them collapses
# Red Sox and White Sox onto the same key, which is exactly the kind of silent mismatch
# that would book a pick against the wrong game.
STOP = {"the", "fc", "at", "vs", "v", "and", "de", "of", "wins", "win"}

# ---------------------------------------------------------------------------
# Team aliases
# ---------------------------------------------------------------------------

# The three feeds name the same team three different ways: Polymarket says "Giants",
# ESPN says "New York Giants", and Kalshi says "New York G". Token overlap alone scores
# that pair at ZERO, which is why the first live run matched 0 of 31 NFL games and looked
# exactly like a source with nothing to say. City alone is not enough either — Kalshi's
# truncated "Los Angeles R" / "Los Angeles C" are only told apart by the trailing letter,
# so the alias has to carry it.
NICKNAMES = {
    "nfl": {
        "cardinals": ["arizona"], "falcons": ["atlanta"], "ravens": ["baltimore"],
        "bills": ["buffalo"], "panthers": ["carolina"], "bears": ["chicago"],
        "bengals": ["cincinnati"], "browns": ["cleveland"], "cowboys": ["dallas"],
        "broncos": ["denver"], "lions": ["detroit"], "packers": ["green bay"],
        "texans": ["houston"], "colts": ["indianapolis"], "jaguars": ["jacksonville"],
        "chiefs": ["kansas city"], "raiders": ["las vegas"],
        "chargers": ["los angeles c"], "rams": ["los angeles r"],
        "dolphins": ["miami"], "vikings": ["minnesota"], "patriots": ["new england"],
        "saints": ["new orleans"], "giants": ["new york g"], "jets": ["new york j"],
        "eagles": ["philadelphia"], "steelers": ["pittsburgh"],
        "49ers": ["san francisco", "niners"], "seahawks": ["seattle"],
        "buccaneers": ["tampa bay", "bucs"], "titans": ["tennessee"],
        "commanders": ["washington"],
    },
    "mlb": {
        "diamondbacks": ["arizona", "dbacks"], "braves": ["atlanta"],
        "orioles": ["baltimore"], "red sox": ["boston"], "cubs": ["chicago c"],
        "white sox": ["chicago w"], "reds": ["cincinnati"], "guardians": ["cleveland"],
        "rockies": ["colorado"], "tigers": ["detroit"], "astros": ["houston"],
        "royals": ["kansas city"], "angels": ["los angeles a"],
        "dodgers": ["los angeles d"], "marlins": ["miami"], "brewers": ["milwaukee"],
        "twins": ["minnesota"], "mets": ["new york m"], "yankees": ["new york y"],
        "athletics": ["oakland", "sacramento", "a s", "as"], "phillies": ["philadelphia"],
        "pirates": ["pittsburgh"], "padres": ["san diego"], "giants": ["san francisco"],
        "mariners": ["seattle"], "cardinals": ["st louis", "saint louis"],
        "rays": ["tampa bay"], "rangers": ["texas"], "blue jays": ["toronto"],
        "nationals": ["washington"],
    },
}


def canon(name, sport):
    """Team name -> canonical nickname, or '' when the sport has no alias table.

    Individual sports (tennis, boxing, table tennis) get '' on purpose: player names
    already agree across feeds, and inventing aliases for them would only create
    false matches between players who share a surname.
    """
    table = NICKNAMES.get(sport)
    if not table:
        return ""
    n = re.sub(r"[^a-z0-9 ]", " ", _fold(name))
    n = " ".join(n.split())
    for nick, alts in table.items():
        if nick in n:
            return nick
        for a in alts:
            if n == a or n.startswith(a + " ") or n == a.replace(" ", ""):
                return nick
    return ""




def _fold(name):
    """Lowercase, accents stripped: "São Paulo" -> "sao paulo", "Köln" -> "koln".

    Without this the non-ASCII letter became a separator — "São" tokenized to a lone
    "s", which the length filter then threw away — so São Paulo could never match
    Sao Paulo, and every Brazilian, German and French club with an accent was at risk.
    """
    s = unicodedata.normalize("NFKD", str(name))
    return s.encode("ascii", "ignore").decode("ascii").lower()


_BRACKETED = re.compile(r"\([^)]*\)|\[[^\]]*\]")


def _name_text(name):
    """Fold a name and drop asides that are not part of it.

    "(b. 2000)" is a birth year Kalshi appends, not a different player.
    """
    return _BRACKETED.sub(" ", _fold(name))


def _joined(name):
    """A name with accents, asides, spaces and punctuation removed: "Alateng Heili" -> "alatengheili"."""
    return re.sub(r"[^a-z0-9]", "", _name_text(name))


@functools.lru_cache(maxsize=50000)
def tokens(name):
    """Lowercase alphanumeric tokens of a team or player name, minus filler.

    Cached, and frozen so a cached result can never be mutated by a caller. Matching is
    every quote against every fixture, and with soccer on Kalshi that is several
    hundred fixtures a run — recomputing each name thousands of times was the slow part.

    A hyphen, and the space it would otherwise become, is spelling, not a word break:
    "Eun-Hye" and "Eunhye" share a token. The split tokens stay too, so "Saint-Etienne"
    still matches "Saint Etienne" and "Yankees" still matches "New York Yankees".
    Bracketed asides are already gone, so "(b. 2000)" cannot keep two spellings apart.
    """
    text = _name_text(name)
    split = re.sub(r"[^a-z0-9 ]", " ", text)
    # Delete hyphens instead of turning them into spaces, so "Eun-Hye" is "eunhye"
    # and not "eun" + "hye". Spaces that separate given name from surname stay.
    joined = re.sub(r"[^a-z0-9 ]", " ", text.replace("-", ""))
    words = set(split.split()) | set(joined.split())
    return frozenset(w for w in words if w and w not in STOP and len(w) > 1)


def sim(a, b):
    """Overlap of two names, normalised by the SHORTER one.

    Normalising by the shorter side is what lets "Yankees" match "New York Yankees"
    (1.0) while keeping "Boston Red Sox" and "Chicago White Sox" apart (0.33).
    """
    ta, tb = tokens(a), tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


# ---------------------------------------------------------------------------
# Soccer names
# ---------------------------------------------------------------------------
#
# Soccer is where name matching is most dangerous, because the failure is not a missed
# match but a WRONG one. Clubs share cities (Manchester United / City, Inter / AC Milan,
# PSG / Paris FC, Hertha / Union Berlin), and the NFL/MLB approach — a substring check on
# a nickname — would book an AC Milan tip against Inter ("milan" is inside "inter
# milan"). Three rules replace it:
#
#   1. aliases are matched on WORD boundaries, longest first, so "Inter Milan" resolves
#      before "Milan" can and "internacional" never matches "inter";
#   2. two known clubs are decisive: same key 1.0, different keys 0;
#   3. unknown names only match when one is a SUBSET of the other ("Newcastle" in
#      "Newcastle United"). If each has a word the other lacks, they are two different
#      clubs — which is exactly the Manchester United / Manchester City case.
SOCCER_ALIASES = {
    # England
    "manchester united": ["manchester united", "man united", "man utd", "manchester utd", "man u"],
    "manchester city": ["manchester city", "man city"],
    "tottenham": ["tottenham hotspur", "tottenham", "spurs"],
    "wolverhampton": ["wolverhampton wanderers", "wolverhampton", "wolves"],
    "brighton": ["brighton and hove albion", "brighton hove albion", "brighton"],
    "west ham": ["west ham united", "west ham"],
    "newcastle": ["newcastle united", "newcastle"],
    "nottingham forest": ["nottingham forest", "nottm forest", "nott m forest"],
    "sheffield united": ["sheffield united", "sheffield utd", "sheff utd"],
    "sheffield wednesday": ["sheffield wednesday", "sheff wed"],
    "leeds": ["leeds united", "leeds"],
    "leicester": ["leicester city", "leicester"],
    "ipswich": ["ipswich town", "ipswich"],
    # Spain
    "athletic bilbao": ["athletic club", "athletic bilbao", "bilbao"],
    "atletico madrid": ["atletico madrid", "atl madrid", "atleti", "atletico"],
    "rayo vallecano": ["rayo vallecano", "vallecano", "rayo"],
    "racing santander": ["racing santander", "racing de santander", "santander"],
    "real sociedad": ["real sociedad", "sociedad"],
    "real betis": ["real betis", "betis"],
    "alaves": ["deportivo alaves", "alaves"],
    "celta vigo": ["celta vigo", "celta"],
    # Germany
    "bayern munich": ["bayern munich", "bayern munchen", "fc bayern", "bayern"],
    "rb leipzig": ["rb leipzig", "rasenballsport leipzig", "leipzig"],
    "eintracht frankfurt": ["eintracht frankfurt", "frankfurt"],
    "werder bremen": ["werder bremen", "bremen", "werder"],
    "monchengladbach": ["borussia monchengladbach", "monchengladbach", "mgladbach",
                        "m gladbach", "gladbach"],
    "koln": ["1 fc koln", "fc koln", "koln", "cologne"],
    "dortmund": ["borussia dortmund", "dortmund", "bvb"],
    "leverkusen": ["bayer leverkusen", "leverkusen"],
    "mainz": ["mainz 05", "fsv mainz", "mainz"],
    "hertha": ["hertha berlin", "hertha bsc", "hertha"],
    "union berlin": ["1 fc union berlin", "union berlin"],
    "hamburg": ["hamburger sv", "hamburg", "hsv"],
    "st pauli": ["fc st pauli", "st pauli", "sankt pauli"],
    "schalke": ["schalke 04", "schalke"],
    # Italy
    "inter": ["inter milan", "internazionale", "inter"],
    "milan": ["ac milan", "milan"],
    "roma": ["as roma", "roma"],
    "lazio": ["ss lazio", "lazio"],
    "napoli": ["ssc napoli", "napoli"],
    "parma": ["parma calcio", "parma"],
    "verona": ["hellas verona", "verona"],
    # France
    "psg": ["paris saint germain", "paris sg", "psg"],
    "paris fc": ["paris fc"],
    "rennes": ["stade rennais", "rennes"],
    "brest": ["stade brest 29", "stade brestois", "stade brest", "brest"],
    "strasbourg": ["strasbourg alsace", "rc strasbourg", "strasbourg"],
    "marseille": ["olympique de marseille", "olympique marseille", "marseille"],
    "lyon": ["olympique lyonnais", "olympique lyon", "lyon"],
    "saint etienne": ["saint etienne", "st etienne"],
    # Netherlands
    "psv": ["psv eindhoven", "psv", "eindhoven"],
    "twente": ["fc twente", "twente", "enschede"],
    "az": ["az alkmaar", "az"],
    "go ahead eagles": ["go ahead eagles", "ga eagles"],
    "nec": ["nec nijmegen", "nijmegen", "nec"],
    "fortuna sittard": ["fortuna sittard", "sittard"],
    "pec zwolle": ["pec zwolle", "zwolle"],
    "sparta rotterdam": ["sparta rotterdam", "sparta"],
    "ado den haag": ["ado den haag", "den haag"],
    # USA / MLS
    "la galaxy": ["los angeles galaxy", "la galaxy", "los angeles g", "galaxy"],
    "lafc": ["los angeles fc", "lafc", "los angeles f"],
    "inter miami": ["inter miami cf", "inter miami"],
    "new york city": ["new york city fc", "nycfc", "new york city"],
    "new york red bulls": ["new york red bulls", "ny red bulls", "red bulls", "red bull new york",
                           "new york rb"],
    # Kalshi BTTS event titles (2026-09-13): "DC United", "Ferencvarosi", "Lillestroem"
    "dc united": ["d c united", "dc united"],
    "ferencvaros": ["ferencvaros", "ferencvarosi"],
    "lillestrom": ["lillestrom", "lillestroem"],
    "st louis city": ["st louis city", "saint louis city", "st louis", "saint louis"],
    "real salt lake": ["real salt lake", "salt lake"],
    "cf montreal": ["cf montreal", "montreal"],
    "new england": ["new england revolution", "new england"],
    "chicago fire": ["chicago fire", "chicago"],
    "sporting kc": ["sporting kansas city", "sporting kc"],
    # Mexico
    "club america": ["club america", "america"],
    "pumas": ["pumas unam", "unam", "pumas"],
    "tijuana": ["tijuana de caliente", "club tijuana", "tijuana", "xolos"],
    "atletico san luis": ["atletico san luis", "san luis"],
    "guadalajara": ["chivas guadalajara", "guadalajara", "chivas"],
    "santos laguna": ["santos laguna"],
    # Brazil / South America
    "athletico paranaense": ["athletico paranaense", "atletico paranaense", "paranaense"],
    "atletico mineiro": ["atletico mineiro", "atletico mg"],
    "america mineiro": ["america mineiro", "america mg"],
    "vasco": ["vasco da gama", "vasco"],
    "santos": ["santos fc", "santos"],
    "independiente santa fe": ["independiente santa fe", "independ santa fe"],
}

# Words that name no club on their own. A bare "United" or "City" matching any club
# with that word would be the subset rule's one blind spot.
SOCCER_FILLER = {"fc", "cf", "afc", "sc", "ac", "club", "cd", "ud", "sd", "calcio", "sv",
                 "as", "ss", "ssc", "rc", "ogc", "de", "la", "le", "el", "the"}
SOCCER_GENERIC = {"united", "city", "town", "real", "athletic", "sporting", "rovers",
                  "wanderers", "county", "albion"}


def _phrase(name):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", _fold(name)).split())


_SOCCER_INDEX = sorted(((_phrase(v), key) for key, vs in SOCCER_ALIASES.items() for v in vs),
                       key=lambda kv: -len(kv[0]))


@functools.lru_cache(maxsize=50000)
def soccer_canon(name):
    """Known club -> canonical key, matched on word boundaries, longest alias first."""
    n = f" {_phrase(name)} "
    for variant, key in _SOCCER_INDEX:
        if f" {variant} " in n:
            return key
    return ""


def soccer_sim(a, b):
    """Two unknown club names: a match only when one is a subset of the other."""
    ta, tb = tokens(a) - SOCCER_FILLER, tokens(b) - SOCCER_FILLER
    if not ta or not tb:
        return 0.0
    if (ta - tb) and (tb - ta):
        return 0.0
    if min((ta, tb), key=len) <= SOCCER_GENERIC:
        return 0.0
    return 1.0


def _score(a, b, sport):
    """How strongly do these two names refer to the same competitor?

    A canonical-nickname hit is decisive (1.0); anything else falls back to token
    overlap. Two DIFFERENT known teams score 0 outright — without that, "Los Angeles
    Rams" and "Los Angeles Chargers" share a city and would otherwise score 0.67.
    """
    if sport == "soccer":
        ca, cb = soccer_canon(a), soccer_canon(b)
        if ca and cb:
            return 1.0 if ca == cb else 0.0
        return soccer_sim(a, b)
    ca, cb = canon(a, sport), canon(b, sport)
    if ca and cb:
        return 1.0 if ca == cb else 0.0
    s = sim(a, b)
    if s == 0 and sport in ("boxing", "mma"):
        # John Castaneda vs Alatengheili and vs Alateng Heili are one fighter.
        # A space is not a second name. Tennis and team sports do not use this.
        joined_a, joined_b = _joined(a), _joined(b)
        if joined_a and joined_b and joined_a == joined_b:
            return 1.0
        # Fighters' names are transliterated, and every feed does it differently: Kalshi
        # and Polymarket write "Mikaelian", OLBG "Mikaeljan", for the same Armenian
        # fighter. A long word spelled almost identically is the same name. Scored below
        # an exact hit, and pair_match still needs BOTH fighters to clear the floor, so a
        # near-miss on one side cannot drag a wrong bout along with it.
        if any(len(x) >= 5 and len(y) >= 5
               and difflib.SequenceMatcher(None, x, y).ratio() >= 0.85
               for x in tokens(a) for y in tokens(b)):
            return 0.75
    return s


def pair_match(a1, a2, b1, b2, sport=None, floor=0.5):
    """Match fixture (a1,a2) against fixture (b1,b2), either way round.

    Returns (score, flipped) or (0, False). Both sides must clear `floor` independently,
    so one strong match cannot drag a wrong opponent along with it. Orientation is not a
    detail: a flipped probability is the exact opposite prediction.
    """
    sa = min(_score(a1, b1, sport), _score(a2, b2, sport))
    sf = min(_score(a1, b2, sport), _score(a2, b1, sport))
    if sa >= floor and sa >= sf:
        return (_score(a1, b1, sport) + _score(a2, b2, sport)) / 2, False
    if sf >= floor:
        return (_score(a1, b2, sport) + _score(a2, b1, sport)) / 2, True
    return 0.0, False


def day(ts):
    """ISO-ish timestamp -> YYYY-MM-DD, or '' if unparseable."""
    if not ts:
        return ""
    s = str(ts).replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        return datetime.fromisoformat(s[:25]).astimezone(timezone.utc).strftime("%Y-%m-%d")
    except ValueError:
        return str(ts)[:10]


def american_to_prob(ml):
    """American moneyline -> implied probability (still carrying vig)."""
    try:
        ml = float(ml)
    except (TypeError, ValueError):
        return None
    if ml == 0:
        return None
    return (-ml) / ((-ml) + 100) if ml < 0 else 100 / (ml + 100)


def devig(p_a, p_b):
    """Strip the bookmaker's margin by normalising the two implied probabilities.

    Without this a book's pair sums to ~1.05 and every one of its quotes looks like an
    edge over a prediction-market price that sums to 1.00 — the book would top the
    leaderboard purely on its own vig.
    """
    if p_a is None or p_b is None:
        return None, None
    tot = p_a + p_b
    if tot <= 0:
        return None, None
    return p_a / tot, p_b / tot


# ---------------------------------------------------------------------------
# Polymarket — universe, prices, and settlement oracle
# ---------------------------------------------------------------------------

GAMMA = "https://gamma-api.polymarket.com"


def _pm_json(v, default):
    """gamma returns outcomes/prices as JSON-encoded STRINGS, not arrays."""
    if isinstance(v, list):
        return v
    try:
        return json.loads(v) if v else default
    except (json.JSONDecodeError, TypeError):
        return default


# Words that mark a market as a PROP rather than the head-to-head result. Props are the
# main way a universe like this quietly rots: "Reds vs. Dodgers" is the moneyline, but so
# is the label on "first inning run scored", and a source's win probability booked against
# an inning prop is scored on a question it never answered.
PROP_WORDS = ("o/u", "over", "under", "handicap", "spread", "total", "margin",
              "inning", "quarter", "half", "set", "first to", "correct score",
              "points", "runs", "goals", "aces", "winner", "series")


def _is_head_to_head(question, side_a, side_b):
    """True only for the market that pays out on the RESULT of the contest."""
    q = str(question).lower()
    # Word-boundary, not substring: a plain `"over" in q` also rejects Vancouver, Dover
    # and Hanover, silently deleting real matchups from the universe.
    if any(re.search(r"\b" + re.escape(w.strip()) + r"\b", q) for w in PROP_WORDS):
        return False
    if {str(side_a).strip().lower(), str(side_b).strip().lower()} & {"over", "under", "yes", "no"}:
        return False
    # Both competitors must actually be named in the question. This is what rejects
    # "Set Handicap: Samsonova (-1.5) vs Siegemund (+1.5)"-style relabelling.
    qt = tokens(q)
    return tokens(side_a) <= qt and tokens(side_b) <= qt


# Per sport, per run. The ledger is committed to git four times a day, so unbounded
# intake is a real cost: uncapped, tennis alone logs ~200 contests a day and the file
# reaches double-digit megabytes within months. Capping by VOLUME rather than by an
# arbitrary slice also improves the sample — a market with $12 of volume is a quoted
# price nobody has tested, and it is the deep books that make a source's error visible.
MAX_PER_SPORT = 40

# Fight nights. Neither venue publishes when a BOUT starts: Polymarket stamps every bout
# with the card's start and Kalshi's estimate is three hours before expected expiration,
# which on a card is hours before the later bouts. Both are safe — too early, never too
# late — but they closed Vanhouter v Akpejiori and Opetaia v Mikaelian to logging hours
# before either fought, with an OLBG consensus on each. Pinnacle prices each bout with its
# own commence time, so boxing and MMA rows are re-timed from it, minus a margin because a
# card runs ahead of schedule when the fights before it end early.
START_FROM_PINNACLE = ("boxing", "mma")
PINNACLE_START_MARGIN_MIN = 30
FIGHT_LOOKBACK_H = 12

# A Polymarket price is only a price when there is a book behind it. gamma's
# `outcomePrices` is a MIDPOINT, and a market that has just been listed shows a midpoint
# near 0.50 with nothing on either side of it. Measured 2026-09-12: boxing bouts logged at
# 0.51-0.515 were 0.88-0.90 hours later, once money arrived (Panin v Linger: $59 traded,
# $49 on the book), and against Pinnacle the logged prices were off by a mean of 20pp in
# boxing and 12pp in cricket — but under 2pp in tennis, where the books are real. The old
# check only caught an exact 0.50/0.50, so 0.51/0.49 sailed through and any source
# backing the favourite would have been paid at a price that never existed.
#
# So a row counts as priced only when the spread is tight AND there is money on the book,
# and a priced row is booked at the ASK — the price a follower would actually pay — not
# at the midpoint. The midpoint is kept, as `mid_a`, for Polymarket's own Brier score.
MAX_SPREAD = 0.05
MIN_LIQUIDITY = 100.0


def pm_book(m):
    """(tradeable, ask_a, ask_b, spread, liquidity) for one gamma market.

    ask_b is 1 - best bid on outcome A: buying B is selling A. Missing or one-sided books
    are never tradeable.
    """
    try:
        bid = float(m.get("bestBid")) if m.get("bestBid") is not None else None
        ask = float(m.get("bestAsk")) if m.get("bestAsk") is not None else None
        spread = float(m.get("spread")) if m.get("spread") is not None else None
    except (TypeError, ValueError):
        return False, None, None, None, 0.0
    try:
        liq = float(m.get("liquidityNum") or m.get("liquidity") or 0)
    except (TypeError, ValueError):
        liq = 0.0
    if bid is None or ask is None or not (0 < bid < ask < 1):
        return False, None, None, spread, liq
    if spread is None:
        spread = ask - bid
    ok = spread <= MAX_SPREAD + 1e-9 and liq >= MIN_LIQUIDITY
    return ok, round(ask, 4), round(1 - bid, 4), round(spread, 4), liq


def fetch_polymarket(sport, horizon_days=4, page=100, max_pages=8, cap=MAX_PER_SPORT,
                     stats=None):
    """Every PRE-MATCH head-to-head market for one sport, one row per contest.

    Three filters carry the integrity of the whole board:

    * paginated. gamma silently caps a page at 100 regardless of the limit asked for, so
      a single call made tennis, cricket and table tennis look EMPTY when each in fact
      has hundreds to thousands of live markets. That near-miss is why the page prints
      per-sport market counts: an empty sport must be visibly empty, not absent.
    * strictly future start. A market that is already in play prices the score, not the
      matchup, so a quote logged against it is not a prediction.
    * one row per contest, highest volume wins. A single game carries dozens of markets
      and only one of them is the moneyline.
    """
    tag = PM_TAGS[sport]
    events = []
    for off in range(0, page * max_pages, page):
        try:
            batch = _get(f"{GAMMA}/events?closed=false&limit={page}&offset={off}&tag_slug={tag}")
        except RuntimeError:
            break
        if not isinstance(batch, list) or not batch:
            break
        events += batch
        if len(batch) < page:
            break

    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=horizon_days)
    best = {}
    for ev in events:
        for m in ev.get("markets") or []:
            if m.get("closed") or not m.get("acceptingOrders"):
                continue
            outs = _pm_json(m.get("outcomes"), [])
            pxs = _pm_json(m.get("outcomePrices"), [])
            if len(outs) != 2 or len(pxs) != 2:
                continue
            if not _is_head_to_head(m.get("question") or ev.get("title"), outs[0], outs[1]):
                continue
            try:
                pa, pb = float(pxs[0]), float(pxs[1])
            except (TypeError, ValueError):
                continue
            if pa <= 0 or pb <= 0 or abs(pa + pb - 1) > 0.08:
                continue
            # Priced only with a real book behind it — see MAX_SPREAD. An untraded row
            # keeps its midpoints for display, but nothing is logged against it.
            tradeable, ask_a, ask_b, spread, liq = pm_book(m)
            untraded = not tradeable

            when = m.get("gameStartTime") or ev.get("startDate")
            try:
                wdt = datetime.fromisoformat(
                    str(when).replace("Z", "+00:00").replace(" ", "T", 1)[:25])
                if wdt.tzinfo is None:
                    wdt = wdt.replace(tzinfo=timezone.utc)
            except (ValueError, TypeError):
                continue
            # Fight markets list the CARD's start for every bout (a whole Zuffa card at
            # 21:00Z, a Noche UFC main event at 18:00Z that walked out hours later), so a
            # passed start there does not mean the bout has begun. Those rows are kept
            # while the market is open and re-timed from Pinnacle in apply_pinnacle_starts,
            # which drops any it cannot re-time.
            early = (now - timedelta(hours=FIGHT_LOOKBACK_H) if sport in START_FROM_PINNACLE
                     else now - timedelta(minutes=5))
            if not (early <= wdt <= horizon):
                continue

            vol = float(m.get("volumeNum") or 0)
            key = (frozenset({frozenset(tokens(outs[0])), frozenset(tokens(outs[1]))}),
                   wdt.strftime("%Y-%m-%d"))
            row = dict(
                sport=sport,
                market_id=str(m.get("id")),
                label=f"{outs[0]} vs {outs[1]}",
                side_a=str(outs[0]), side_b=str(outs[1]),
                price_a=ask_a if tradeable else pa, price_b=ask_b if tradeable else pb,
                mid_a=pa, spread=spread, liquidity=round(liq, 2),
                start=wdt.isoformat(), date=wdt.strftime("%Y-%m-%d"),
                volume=vol, untraded=untraded,
                url=f"https://polymarket.com/event/{ev.get('slug')}",
            )
            # A priced row always beats an unpriced one for the same contest, whatever
            # the volumes: the unpriced one cannot be logged at all.
            if (key not in best or (untraded, -vol) < (best[key]["untraded"],
                                                       -best[key]["volume"])):
                best[key] = row

    # Priced books first, deepest first, then cut — so the intake cap is never spent on
    # rows that cannot be logged. (Sorting on volume alone let a high-volume market with
    # a 30c spread take a slot from a tight one.)
    rows = sorted(best.values(), key=lambda r: (r["untraded"], -r["volume"], r["start"]))

    # Pre-cap totals, reported separately. The coverage panel exists to answer whether
    # Polymarket really carries these six sports, and answering that with a number the
    # intake cap had already truncated to 40 would be answering a different question.
    if stats is not None:
        stats["listed"] = len(rows)
        stats["priced"] = sum(1 for r in rows if not r["untraded"])

    return rows[:cap] if cap else rows


# ---------------------------------------------------------------------------
# Polymarket US — the venue (2026-09-13)
# ---------------------------------------------------------------------------
#
# Until 2026-09-13 every non-soccer contest was priced and settled on polymarket.com, the
# international exchange, closed to US accounts. A source promoted to Production on .com
# prices would have been judged on a book, a spread and a liquidity no US follower gets — so
# the venue is now Polymarket US (CFTC-
# regulated, USD), and .com stays only as a price-comparison source ("polymarket").
#
# Structure (gateway.polymarket.us, public): sport -> leagues -> events, each event carrying
# its markets. The contest's own market is a two-outcome "winner" market whose best bid and
# ask quote the FIRST outcome; buying the second outcome is selling the first, so its ask
# is 1 - bid — the same arithmetic as .com. Settlement (/v1/markets/{slug}/settlement) is 1
# when the first outcome won and 0 when it lost. Any other final price strictly between
# those, including exactly 0.5, pays that price: a walkover settles at the last fair price,
# which is a payout, not a refund. Only an explicit cancel is a void. See
# resolve_polymarket_us. An event whose `period` is anything but not-started is in play
# and never quoted.
PMUS = "https://gateway.polymarket.us"
PMUS_SPORT = {"tennis": ("Tennis", None), "table_tennis": ("Table Tennis", None),
              "boxing": ("Boxing", None), "mma": ("MMA", None),
              "cricket": ("Cricket", None), "nfl": ("Football", {"nfl"}),
              "mlb": ("Baseball", {"mlb"})}
PMUS_NOT_WINNER = ("first", "half", "set", "quarter", "period", "inning", "five", "round")
_pmus_leagues = None


def pmus_leagues(sport):
    """League slugs Polymarket US lists for one of our sports (one cached /v2/sports call)."""
    global _pmus_leagues
    if _pmus_leagues is None:
        try:
            _pmus_leagues = {s.get("name"): [l.get("slug") for l in s.get("leagues") or []]
                             for s in (_get(f"{PMUS}/v2/sports") or {}).get("sports") or []}
        except RuntimeError:
            _pmus_leagues = {}
    name, only = PMUS_SPORT.get(sport, (None, None))
    slugs = _pmus_leagues.get(name) or []
    return [s for s in slugs if not only or s in only]


def _pmus_amt(x):
    if isinstance(x, dict):
        x = x.get("value")
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pmus_book(m):
    """(tradeable, ask_a, ask_b, spread, mid_a) for one Polymarket US winner market."""
    bid, ask = _pmus_amt(m.get("bestBidQuote")), _pmus_amt(m.get("bestAskQuote"))
    if bid is None or ask is None or not (0 < bid < ask < 1):
        return False, None, None, None, None
    spread = round(ask - bid, 4)
    return (spread <= MAX_SPREAD + 1e-9, round(ask, 4), round(1 - bid, 4), spread,
            round((bid + ask) / 2, 4))


def pmus_sides(m):
    """(long outcome, short outcome) for one Polymarket US two-way market.

    The book (bestBid/bestAsk) and the settlement are both the LONG side's, and the long
    side is the one marketSides flags — NOT outcomes[0]. The two agree for tennis but not
    for NFL/MLB: "MIA Dolphins vs SF 49ers" lists outcomes ["49ers", "Dolphins"] while its
    0.10 book is the Dolphins'. Reading outcomes[0] logged the 49ers at the Dolphins' price
    and graded them on the Dolphins' result. outcomes order is the fallback only."""
    outs = [str(o) for o in _pm_json(m.get("outcomes"), [])]
    sides = m.get("marketSides") or []
    longs = [s for s in sides if s.get("long") is True]
    shorts = [s for s in sides if s.get("long") is False]
    if len(sides) == 2 and len(longs) == 1 and len(shorts) == 1:
        name = lambda s: str(s.get("description") or (s.get("team") or {}).get("alias") or "")
        ln, sn = name(longs[0]), name(shorts[0])
        if ln and sn and ln != sn:
            return ln, sn
    return (outs[0], outs[1]) if len(outs) == 2 else (None, None)


def fetch_polymarket_us(sport, horizon_days=4, cap=MAX_PER_SPORT, stats=None):
    """Every pre-match head-to-head contest Polymarket US lists for one sport, as universe rows."""
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=horizon_days)
    early = (now - timedelta(hours=FIGHT_LOOKBACK_H) if sport in START_FROM_PINNACLE
             else now - timedelta(minutes=5))
    rows, listed = [], 0
    for slug in pmus_leagues(sport):
        try:
            events = (_get(f"{PMUS}/v2/leagues/{slug}/events?limit=100", tries=2) or {}).get("events") or []
        except RuntimeError:
            continue
        for ev in events:
            if ev.get("closed") or (ev.get("period") not in (None, "", "NS")):
                continue                              # finished, or in play
            winners = [m for m in ev.get("markets") or []
                       if not m.get("closed")
                       and ("winner" in str(m.get("sportsMarketType")) or m.get("sportsMarketType") == "moneyline")
                       and not any(w in str(m.get("sportsMarketType")) for w in PMUS_NOT_WINNER)
                       and len(_pm_json(m.get("outcomes"), [])) == 2]
            if len(winners) != 1:
                continue                              # none, or ambiguous: no guess
            m = winners[0]
            outs = pmus_sides(m)
            when = m.get("gameStartTime") or ev.get("startTime") or ev.get("startDate")
            try:
                wdt = datetime.fromisoformat(str(when).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
            if not (early <= wdt <= horizon):
                continue
            listed += 1
            tradeable, ask_a, ask_b, spread, mid_a = pmus_book(m)
            row = dict(
                sport=sport, venue="polymarket_us", market_id=str(m.get("slug")),
                label=f"{outs[0]} vs {outs[1]}", side_a=str(outs[0]), side_b=str(outs[1]),
                price_a=ask_a if ask_a is not None else 0.5,
                price_b=ask_b if ask_b is not None else 0.5,
                mid_a=mid_a if mid_a is not None else 0.5, spread=spread, liquidity=None,
                start=wdt.isoformat(), date=wdt.strftime("%Y-%m-%d"), volume=0.0,
                untraded=not tradeable, url=f"https://polymarket.us/event/{ev.get('slug')}",
            )
            # The atp league is not the tour. Challenger matches are filed there.
            # apply_pm_atp_tours resolves them against Kalshi; until then the
            # row is not ATP.
            if sport == "tennis":
                row["pm_league"] = slug
            rows.append(row)
    rows.sort(key=lambda r: (r["untraded"], r["start"]))
    if stats is not None:
        stats["listed"] = listed
        stats["priced"] = sum(1 for r in rows if not r["untraded"])
    return rows[:cap] if cap else rows


def polymarket_us_cancelled(payload):
    """True when the settlement payload itself says the market was cancelled or voided.

    The body is ordinarily just {slug, settlement}. A cancel/void flag is honoured
    when one is present and true, and ignored when it is absent or false. A rules
    blurb that merely mentions the word is not a flag.
    """
    if not isinstance(payload, dict):
        return False
    for key, val in payload.items():
        norm = str(key).lower().replace("-", "").replace("_", "")
        if norm in ("cancelled", "canceled", "void", "voided",
                    "iscancelled", "iscanceled", "isvoid", "isvoided"):
            if val is True:
                return True
            if isinstance(val, str) and val.strip().lower() in (
                    "true", "yes", "1", "cancelled", "canceled", "void", "voided"):
                return True
        if norm in ("status", "state", "resolution", "settlementstatus", "marketstatus"):
            if isinstance(val, str) and any(w in val.lower() for w in ("cancel", "void")):
                return True
    settlement = payload.get("settlement")
    if isinstance(settlement, str) and settlement.strip().lower() in (
            "void", "cancelled", "canceled", "cancel"):
        return True
    return False


def classify_polymarket_us(payload):
    """('a' | 'b' | 'void' | 'price' | None, value) for one settlement payload.

    None means this body is not a settlement (missing, or not a number). 'price'
    is a numeric settlement strictly between the clean 0 and 1 bands, including
    exactly 0.5. That is the price the venue paid, not a winner and not a void.
    The resolver still withholds it until the market itself is final.
    """
    if not isinstance(payload, dict):
        return None, None
    if polymarket_us_cancelled(payload):
        return "void", None
    try:
        st = float(payload.get("settlement"))
    except (TypeError, ValueError):
        return None, None
    if st >= 0.99:
        return "a", st
    if st <= 0.01:
        return "b", st
    if 0.0 < st < 1.0:
        return "price", st
    return None, None


def polymarket_us_final(slug):
    """True only when the market payload says the market is closed and resolved.

    The settlement endpoint carries the number and no status. A price is paid only
    once this says the market is finished. A 404, a 429, or a market that is still
    open is not final.
    """
    try:
        body = _get(f"{PMUS}/v1/market/slug/{urllib.parse.quote(str(slug))}", tries=1)
    except RuntimeError:
        return False
    market = body.get("market") if isinstance(body, dict) else None
    if not isinstance(market, dict):
        return False
    return (market.get("closed") is True
            and str(market.get("status") or "") == "MARKET_STATUS_RESOLVED")


def pmus_paid(pick, settlement):
    """What one side was paid on a Polymarket US settlement.

    The venue's number is the long side. A yes/long buyer is paid that number.
    A no/short buyer is paid one minus it. A quote with no side keeps the long
    number so the row still records what the market paid.
    """
    st = float(settlement)
    if pick == "b":
        return 1.0 - st
    return st


def resolve_polymarket_us(slug):
    """'a' / 'b' / 'void' / ('price', settlement), or None while unsettled.

    A clean 0 or 1 is the winner. An explicit cancel is a void. Any other numeric
    settlement, including exactly 0.5, is ('price', settlement) — the price the
    venue paid — and only when the market is closed and MARKET_STATUS_RESOLVED.
    A 404, a 429, a non-numeric body, or a market that is not final is None.
    None is not a void and not a price. outcomePrices and the last trade are
    never used to invent a winner.
    """
    try:
        d = _get(f"{PMUS}/v1/markets/{urllib.parse.quote(str(slug))}/settlement", tries=1)
    except RuntimeError:
        return None                                   # 404, 429, or no body yet
    kind, val = classify_polymarket_us(d)
    if kind in ("a", "b", "void"):
        return kind
    if kind != "price" or val is None:
        return None
    if not polymarket_us_final(slug):
        return None
    return ("price", float(val))


def polymarket_com_probs(sport):
    """polymarket.com's midpoint on every contest it prices — a comparison source since the
    venue moved to Polymarket US. Quotes only priced books; matched onto the US universe."""
    out = []
    for r in fetch_polymarket(sport):
        if r["untraded"]:
            continue
        out.append(dict(a=r["side_a"], b=r["side_b"], prob_a=r.get("mid_a", r["price_a"]),
                        date=r["date"]))
    return out


def resolve_polymarket(market_id):
    """Settlement oracle: has this market resolved, and to which side?

    Returns 'a', 'b', 'void', or None if still open. Polymarket writes the resolution
    back into outcomePrices as a hard 1/0, which is why one feed can settle all six
    sports — ESPN has no boxing or table tennis at all.
    """
    try:
        m = _get(f"{GAMMA}/markets/{market_id}", tries=2)
    except RuntimeError:
        return None
    if not isinstance(m, dict) or not m.get("closed"):
        return None
    pxs = _pm_json(m.get("outcomePrices"), [])
    if len(pxs) != 2:
        return None
    try:
        pa, pb = float(pxs[0]), float(pxs[1])
    except (TypeError, ValueError):
        return None
    if pa >= 0.99 and pb <= 0.01:
        return "a"
    if pb >= 0.99 and pa <= 0.01:
        return "b"
    # Closed without a clean 1/0 — cancelled, or UMA still disputing it. Refund, never
    # guess: booking a coin-flip here would quietly invent P/L.
    return "void"


# ---------------------------------------------------------------------------
# Challenger sources
# ---------------------------------------------------------------------------

MONTHS = {m: i + 1 for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"])}


def kalshi_date(ticker, fallback=None):
    """Game date out of a Kalshi ticker: KXNFLGAME-26SEP21NYGLAR -> 2026-09-21.

    The ticker is the only trustworthy date on the record. `close_time` sits roughly two
    days AFTER kickoff (settlement window, not start), and using it shifted every NFL
    game a week forward — which killed all 31 matches against Polymarket while looking
    like Kalshi simply had no NFL book.
    """
    m = re.search(r"-(\d{2})([A-Z]{3})(\d{2})", str(ticker))
    if m:
        yy, mon, dd = m.groups()
        if mon in MONTHS:
            return f"20{yy}-{MONTHS[mon]:02d}-{int(dd):02d}"
    return day(fallback)


def fetch_kalshi(sport):
    """Kalshi's open markets for one sport, re-paired into two-sided contests.

    Kalshi lists one market PER SIDE ("New York G wins"), so the two legs of a game have
    to be rejoined through the event ticker before they mean anything. The book is also
    cursor-paginated: without following the cursor only the first page arrives, which is
    mostly NEXT week's games and misses the ones actually about to be played.
    """
    series = KALSHI_SERIES.get(sport)
    if not series:
        return []

    markets, cursor = [], ""
    for _ in range(10):
        url = ("https://api.elections.kalshi.com/trade-api/v2/markets"
               f"?limit=200&status=open&series_ticker={series}")
        if cursor:
            url += f"&cursor={cursor}"
        try:
            d = _get(url, tries=2)
        except RuntimeError:
            break
        batch = d.get("markets") or []
        markets += batch
        cursor = d.get("cursor") or ""
        if not cursor or not batch:
            break

    by_event = {}
    for m in markets:
        by_event.setdefault(m.get("event_ticker"), []).append(m)

    out = []
    for ticker, legs in by_event.items():
        if len(legs) != 2:
            continue
        a, b = legs

        def mid(m):
            """Mid of the book, in probability. Falls back to the last trade."""
            for lo, hi in (("yes_bid_dollars", "yes_ask_dollars"), ("yes_bid", "yes_ask")):
                try:
                    x, y = float(m.get(lo)), float(m.get(hi))
                    if x > 0 and y > 0:
                        v = (x + y) / 2
                        return v if v <= 1 else v / 100
                except (TypeError, ValueError):
                    continue
            for k in ("last_price_dollars", "last_price"):
                try:
                    v = float(m.get(k))
                    if v > 0:
                        return v if v <= 1 else v / 100
                except (TypeError, ValueError):
                    continue
            return None

        pa, pb = mid(a), mid(b)
        if pa is None and pb is None:
            continue
        if pa is None:
            pa = 1 - pb
        elif pb is None:
            pb = 1 - pa
        pa, pb = devig(pa, pb)
        if pa is None:
            continue
        out.append(dict(a=str(a.get("yes_sub_title") or a.get("title") or ""),
                        b=str(b.get("yes_sub_title") or b.get("title") or ""),
                        prob_a=pa, date=kalshi_date(ticker, a.get("close_time"))))
    return out


# site.api.espn.com has 403-ed every request since 2026-08-08 — this machine AND the
# GitHub runner, any user-agent. It is a server-side block, not a header problem, and
# streaks_fetch.py hit the same wall and moved to this host. site.web.api serves the
# identical payload. sports.core.api (predictor/odds) is unaffected.
ESPN_SITE = "https://site.web.api.espn.com"


def _espn_events(sport, days=4):
    """ESPN scoreboard events across a small date window."""
    site, _ = ESPN_PATHS[sport]
    seen, evs = set(), []
    base = datetime.now(timezone.utc)
    for i in range(days):
        d = (base + timedelta(days=i)).strftime("%Y%m%d")
        try:
            sb = _get(f"{ESPN_SITE}/apis/site/v2/sports/{site}/scoreboard?dates={d}",
                      tries=2)
        except RuntimeError as e:
            if not evs:
                print(f"  ! espn scoreboard {sport} {d}: {str(e)[:90]}")
            continue
        for ev in sb.get("events") or []:
            if ev.get("id") in seen:
                continue
            seen.add(ev.get("id"))
            evs.append(ev)
    return evs


def _espn_sides(ev):
    """(home_name, away_name, competition_id) for an ESPN event, or None."""
    comps = ev.get("competitions") or []
    if not comps:
        return None
    c = comps[0]
    home = away = None
    for t in c.get("competitors") or []:
        nm = (t.get("team") or {}).get("displayName")
        if t.get("homeAway") == "home":
            home = nm
        elif t.get("homeAway") == "away":
            away = nm
    if not home or not away:
        return None
    return home, away, c.get("id")


def fetch_espn_fpi(sport):
    """ESPN's own win probability (gameProjection) per upcoming game."""
    if sport not in ESPN_PATHS:
        return []
    _, core = ESPN_PATHS[sport]
    out, evs, failed = [], _espn_events(sport), 0
    for ev in evs:
        sides = _espn_sides(ev)
        if not sides:
            continue
        home, away, cid = sides
        try:
            p = _get(f"https://sports.core.api.espn.com/v2/sports/{core}"
                     f"/events/{ev['id']}/competitions/{cid}/predictor", tries=2, timeout=20)
        except RuntimeError as e:
            failed += 1
            if failed == 1:
                print(f"  ! espn_fpi/{sport} predictor unreachable: {str(e)[:90]}")
            continue
        stats = {s.get("name"): s.get("displayValue")
                 for s in (p.get("homeTeam") or {}).get("statistics") or []}
        try:
            proj = float(str(stats.get("gameProjection")).strip()) / 100.0
        except (TypeError, ValueError):
            continue
        if not 0 < proj < 1:
            continue
        out.append(dict(a=home, b=away, prob_a=proj, date=day(ev.get("date"))))
        time.sleep(0.12)
    if evs and not out:
        print(f"  ! espn_fpi/{sport}: {len(evs)} games seen, 0 predictions "
              f"({failed} predictor calls failed)")
    return out


def fetch_draftkings(sport):
    """DraftKings moneyline via ESPN's odds feed, de-vigged."""
    if sport not in ESPN_PATHS:
        return []
    _, core = ESPN_PATHS[sport]
    out, evs, failed = [], _espn_events(sport), 0
    for ev in evs:
        sides = _espn_sides(ev)
        if not sides:
            continue
        home, away, cid = sides
        try:
            o = _get(f"https://sports.core.api.espn.com/v2/sports/{core}"
                     f"/events/{ev['id']}/competitions/{cid}/odds", tries=2, timeout=20)
        except RuntimeError as e:
            failed += 1
            if failed == 1:
                print(f"  ! draftkings/{sport} odds unreachable: {str(e)[:90]}")
            continue
        items = o.get("items") or []
        if not items:
            continue
        it = items[0]
        ph = american_to_prob((it.get("homeTeamOdds") or {}).get("moneyLine"))
        pa = american_to_prob((it.get("awayTeamOdds") or {}).get("moneyLine"))
        ph, _pa = devig(ph, pa)
        if ph is None:
            continue
        out.append(dict(a=home, b=away, prob_a=ph, date=day(ev.get("date"))))
        time.sleep(0.12)
    if evs and not out:
        print(f"  ! draftkings/{sport}: {len(evs)} games seen, 0 lines "
              f"({failed} odds calls failed)")
    return out



# ---------------------------------------------------------------------------
# Tipster sites
# ---------------------------------------------------------------------------
#
# A tipster states a PICK, not a probability. That is scoreable — back the named side at
# the market price, flat stake, and the ROI is as real as anyone else's — but it costs
# two things, and the board says so rather than hiding it: a bare pick gets no Brier
# score (there is no number to be calibrated), and no edge filter (a pick carries no
# claim about how big the disagreement is), so every pick inside the price band is
# backed. That makes a tipster's turnover much higher than a model's, which is exactly
# how tipsters are actually followed.

def _get_html(url, tries=2, timeout=30):
    """GET a page as text. Same urllib-then-curl fallback as the JSON fetcher."""
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Language": "en-US,en;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=timeout) as f:
                return f.read().decode("utf-8", "replace")
        except Exception as e:
            last = e
            time.sleep(1.0 * (i + 1))
    try:
        out = subprocess.run(["curl", "-sL", "--max-time", str(timeout), "-A", UA, url],
                             capture_output=True, text=True, timeout=timeout + 10)
        if out.stdout:
            return out.stdout
    except Exception:
        pass
    raise RuntimeError(f"html fetch failed [{type(last).__name__}: {last}] {url}")


def _text(h):
    """HTML -> collapsed visible text."""
    h = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h)))


COVERS_URL = {"nfl": "https://www.covers.com/picks/nfl", "mlb": "https://www.covers.com/picks/mlb"}

# "Predicted Score  SF SF 21.62 @ 28.09 LA ... 49ers vs Rams ·"
# The projected scores come first with team ABBREVIATIONS, then the same matchup is
# repeated with full nicknames. Both are captured and the nicknames are what get matched:
# the abbreviations are ambiguous in exactly the place it matters (LA is both the Rams
# and the Chargers), and a mis-resolved abbreviation books a pick against another team's
# game rather than failing visibly.
COVERS_RE = re.compile(
    r"Predicted Score\s+\S+\s+\S+\s+(\d+\.\d+)\s*@?\s*\S*\s*(\d+\.\d+)\s+\S+"
    r".{0,140}?([A-Za-z0-9 .&'-]{3,28}?)\s+vs\s+([A-Za-z0-9 .&'-]{3,28}?)\s*[\u00b7]")


def fetch_covers(sport):
    """Covers / OddsShark computer picks — a projected score per game, turned into a pick."""
    url = COVERS_URL.get(sport)
    if not url:
        return []
    try:
        txt = _text(_get_html(url))
    except RuntimeError as e:
        print(f"  ! covers/{sport}: {str(e)[:80]}")
        _mark("covers", False, "picks page unreachable")
        return []

    _mark("covers", True)
    out = []
    for sa, sb, na, nb in COVERS_RE.findall(txt):
        try:
            sa, sb = float(sa), float(sb)
        except ValueError:
            continue
        if sa == sb:
            continue                      # a dead-level projection is not a pick
        a, b = na.strip(), nb.strip()
        # The nickname capture can pick up the trailing abbreviation of the block before
        # it ("LA 49ers"). canon() resolves that correctly, but trim it anyway so the
        # label the board prints is the team's actual name.
        a = re.sub(r"^[A-Z]{2,3}\s+(?=[A-Z0-9])", "", a)
        if len(a) < 2 or len(b) < 2:
            continue
        out.append(dict(a=a, b=b, pick="a" if sa > sb else "b", date=None,
                        detail=f"projected {sa:.1f}-{sb:.1f}"))
    return out


TENNIS_EXPLORER = "https://www.tennisexplorer.com/matches/"


def fetch_tennisexplorer(sport):
    """Tennis Explorer's per-match win probabilities.

    Its match table prints each player's forecast as a percentage pair. Anything that
    does not parse into a clean complementary pair is dropped rather than guessed.
    """
    if sport != "tennis":
        return []
    try:
        h = _get_html(TENNIS_EXPLORER)
    except RuntimeError as e:
        print(f"  ! tennisexplorer: {str(e)[:80]}")
        return []

    out = []
    # Rows pair up: the first row is player one, the row after it is the opponent.
    rows = re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", h)
    pending = None
    for r in rows:
        name = re.search(r'(?is)<td class="t-name"[^>]*>\s*(?:<a[^>]*>)?([^<]{3,40})', r)
        prob = re.search(r'(?is)<td class="[^"]*course[^"]*"[^>]*>\s*([\d.]+)\s*</td>', r)
        if not name:
            continue
        nm = name.group(1).strip()
        pr = None
        if prob:
            try:
                pr = float(prob.group(1))
            except ValueError:
                pr = None
        if pending is None:
            pending = (nm, pr)
            continue
        a, pa = pending
        pending = None
        if pa and pr and pa > 1 and pr > 1:
            # Two decimal odds -> de-vigged probabilities.
            ia, ib = 1.0 / pa, 1.0 / pr
            ia, ib = devig(ia, ib)
            if ia:
                out.append(dict(a=a, b=nm, prob_a=ia, date=None))
    return out




# ---------------------------------------------------------------------------
# Kalshi as a VENUE — soccer, and whatever Polymarket does not list
# ---------------------------------------------------------------------------
#
# Polymarket prices and settles six of the seven sports. Where it cannot, Kalshi does the
# same job: all of soccer (Polymarket lists one or two soccer MATCHES a day, in leagues no
# tipster covers, against hundreds of futures) and any individual fight, match or game
# Polymarket is missing. Kalshi lists one yes/no market per outcome — each team, plus a
# Tie in soccer — and finalizes exactly one of them "yes".
KALSHI_API = "https://api.elections.kalshi.com/trade-api/v2/markets"

KALSHI_VENUE_SERIES = {
    "soccer": [
        # top flights tipsters cover most
        "KXEPLGAME", "KXLALIGAGAME", "KXBUNDESLIGAGAME", "KXSERIEAGAME", "KXLIGUE1GAME",
        "KXEREDIVISIEGAME", "KXLIGAPORTUGALGAME", "KXSCOTTISHPREMGAME", "KXBELGIANPLGAME",
        "KXSUPERLIGGAME", "KXSWISSLEAGUEGAME", "KXSLGREECEGAME", "KXDENSUPERLIGAGAME",
        "KXALLSVENSKANGAME", "KXELITESERIENGAME", "KXCZEFLGAME", "KXSRBSLGAME",
        "KXSVNPLGAME", "KXISRPLGAME", "KXSAUDIPLGAME", "KXUAEPLGAME", "KXEGYPLGAME",
        # second tiers
        "KXEFLCHAMPIONSHIPGAME", "KXEFLL1GAME", "KXBUNDESLIGA2GAME", "KXLIGUE2GAME",
        "KXLALIGA2GAME", "KXCZEFNLGAME", "KXSVK2LGAME", "KXISRNLGAME",
        # Americas
        "KXMLSGAME", "KXUSLGAME", "KXCANPLGAME", "KXLIGAMXGAME", "KXLIGAEXPGAME",
        "KXBRASILEIROGAME", "KXBRASILEIROBGAME", "KXBRASILEIROCGAME", "KXCHLLDPGAME",
        "KXPERLIGA1GAME", "KXURYPDGAME", "KXECULPGAME", "KXAPFDDHGAME",
        # Asia
        "KXJLEAGUEGAME", "KXKLEAGUEGAME", "KXK2LEAGUEGAME", "KXCHNSLGAME", "KXCHNL1GAME",
        "KXTHAIL1GAME", "KXMYSLGAME", "KXIDNSLGAME", "KXVLEAGUE1GAME", "KXSGPPLGAME",
        # smaller leagues
        "KXLVAVIRGAME", "KXFROPLGAME",
        # continental and domestic cups
        "KXUCLGAME", "KXUELGAME", "KXCONMEBOLSUDGAME", "KXCONMEBOLLIBGAME",
        "KXCONCACAFCCUPGAME", "KXAFCCLGAME", "KXEFLCUPGAME", "KXFACUPGAME",
        "KXCOPADELREYGAME", "KXCOPADOBRASILGAME", "KXSCOCUPGAME", "KXSVKCUPGAME",
        "KXUSOPENCUPGAME",
    ],
    "tennis": ["KXATPMATCH", "KXATPCHALLENGERMATCH", "KXWTAMATCH"],
    "table_tennis": ["KXTABLETENNIS", "KXTTMATCH", "KXTTELITEGAME", "KXWTTMATCH"],
    "boxing": ["KXBOXING"],
    # UFC bouts, and other promotions' MMA bouts. Verified 2026-09-12: KXUFCFIGHT carries
    # one event per bout with a staggered expected expiration 20 minutes apart.
    "mma": ["KXUFCFIGHT", "KXMMAFIGHT"],
    "cricket": ["KXCPLMATCH", "KXT20MATCH", "KXCRICKETT20IMATCH", "KXCRICKETODIMATCH"],
    "nfl": ["KXNFLGAME"],
    "mlb": ["KXMLBGAME"],
}

# A tip is priced at the YES ASK — what backing it would actually cost — and only where
# the book is tight. Kalshi carries untouched books quoted 0.02 bid / 0.81 ask; a mid of
# 0.415 on one of those is a number nobody could trade at, and T20 cricket is full of
# them.
# De-duplicated on purpose. A series listed twice would load every event's markets twice,
# the event would then appear to have four teams, and it would be skipped without a word.
KALSHI_VENUE_SERIES = {k: list(dict.fromkeys(v)) for k, v in KALSHI_VENUE_SERIES.items()}

KALSHI_MAX_SPREAD = 0.10
KALSHI_FINAL = {"finalized", "settled", "determined"}

_kalshi_open_cache = {}
# Last successful non-empty open book, per series, for this run only. A later
# 429 or an empty body does not replace it. Tour confirmation may read it.
# The venue list may not: a failed fetch is not a set of markets to bet.
_kalshi_tour_good = {}
# series -> {"status": "ok"|"empty"|"failed", "http": int}. "ok" is a non-empty
# 200. "empty" and "failed" are not a listing of who plays.
_kalshi_open_fetch = {}
# Three tries, then stop. The sleeps between them stay under two seconds so a
# refused series cannot eat the tracker's run.
_KALSHI_OPEN_ATTEMPTS = 3
_KALSHI_OPEN_BACKOFF_S = (0.4, 0.8)
# One GET. Short on purpose: a silent Kalshi (the connection hangs instead of
# answering) used to wait out urllib and then curl, 30s each, three times,
# about three minutes a series. Curl is not tried after a timeout, so the
# wait is this times the attempts, plus the backoff.
_KALSHI_HTTP_TIMEOUT = 8
# fetch_kalshi_venue and fetch_kalshi_binary share one pool. Tennis has fewer
# series than this, so a full tennis outage costs one series, not three.
_KALSHI_OPEN_WORKERS = 6


def kalshi_silent_outage_seconds():
    """Worst-case seconds for one series when every attempt times out.

    Curl is not called after a timeout, so it is not in this number. Tennis
    fetches its series in one wave (`_KALSHI_OPEN_WORKERS`), so this is also
    the wall-clock for a full tennis outage.
    """
    pauses = _KALSHI_OPEN_BACKOFF_S[:max(0, _KALSHI_OPEN_ATTEMPTS - 1)]
    return _KALSHI_HTTP_TIMEOUT * _KALSHI_OPEN_ATTEMPTS + sum(pauses)


def _kalshi_timed_out(exc):
    """True when this transport error is a timeout, not a fast refusal."""
    seen = set()
    cur = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, TimeoutError):
            return True
        nxt = getattr(cur, "reason", None)
        if nxt is None or nxt is cur:
            nxt = getattr(cur, "__cause__", None)
        cur = nxt
    return False


def _kalshi_http(url, timeout=None):
    """(http_status, json object) for one Kalshi GET.

    Status 0 is a transport failure. A 429 body is not a market list: curl's
    fallback used to return that body with no status, and the caller read it
    as an empty book. A timeout does not fall through to curl. The second
    client would wait out the same silence.
    """
    if timeout is None:
        timeout = _KALSHI_HTTP_TIMEOUT
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as f:
            body = json.load(f)
            return getattr(f, "status", 200), body if isinstance(body, dict) else {}
    except urllib.error.HTTPError as e:
        raw = b""
        try:
            raw = e.read() or b""
        except Exception:
            raw = b""
        try:
            body = json.loads(raw.decode()) if raw else {}
        except (UnicodeError, ValueError):
            body = {}
        return e.code, body if isinstance(body, dict) else {}
    except (OSError, http.client.HTTPException, ValueError) as exc:
        if _kalshi_timed_out(exc):
            return 0, {}
    try:
        out = subprocess.run(
            ["curl", "-sS", "-w", "\n%{http_code}", "--max-time", str(timeout), "-A", UA, url],
            capture_output=True, text=True, timeout=timeout + 10)
        text = out.stdout or ""
        body, _, code_s = text.rpartition("\n")
        try:
            code = int(code_s.strip() or "0")
        except ValueError:
            code = 0
        try:
            payload = json.loads(body) if body.strip() else {}
        except ValueError:
            payload = {}
        return code, payload if isinstance(payload, dict) else {}
    except Exception:
        return 0, {}


def _kalshi_open_attempt(url):
    """One page, retried on 429, 5xx, and transport failure. Other 4xx are final."""
    http, payload = 0, {}
    for i in range(_KALSHI_OPEN_ATTEMPTS):
        http, payload = _kalshi_http(url, timeout=_KALSHI_HTTP_TIMEOUT)
        markets = payload.get("markets") if isinstance(payload, dict) else None
        if http == 200 and isinstance(markets, list):
            return http, payload
        if http == 200 or (http and http != 429 and http < 500):
            return http, payload
        if i + 1 >= _KALSHI_OPEN_ATTEMPTS:
            break
        time.sleep(_KALSHI_OPEN_BACKOFF_S[min(i, len(_KALSHI_OPEN_BACKOFF_S) - 1)])
    return http, payload


def _kalshi_fetch_open(series):
    """(markets or None, http, 'ok'|'empty'|'failed').

    'ok' is a non-empty book. 'empty' is HTTP 200 with no markets. A failure
    on the first page, including a 429 body, is 'failed' and returns no
    markets. A failure on a later page keeps the pages already read and is
    logged on its own line: dropping them hid every open market in the series.
    """
    out, cursor, last_http = [], "", 0
    for page in range(10):
        url = f"{KALSHI_API}?limit=200&status=open&series_ticker={series}"
        if cursor:
            url += f"&cursor={cursor}"
        http, payload = _kalshi_open_attempt(url)
        last_http = http
        markets = payload.get("markets") if isinstance(payload, dict) else None
        if http != 200 or not isinstance(markets, list):
            if out:
                print(f"  ! kalshi: {series} open markets page {page + 1} "
                      f"fetch failed: HTTP {http}; keeping {len(out)} "
                      f"markets from earlier pages")
                return out, last_http, "ok"
            return None, last_http, "failed"
        out.extend(markets)
        cursor = payload.get("cursor") or ""
        if not cursor or not markets:
            break
    if not out:
        return [], last_http, "empty"
    return out, last_http, "ok"


def _kalshi_open(series):
    """Open markets in one series for the venue list, cached per run.

    A failed or empty fetch is not cached as a good book and is not returned
    as markets. The last good book stays in `_kalshi_tour_good` for tour
    confirmation only.
    """
    state = _kalshi_open_fetch.get(series)
    if state is not None:
        if state.get("status") == "ok":
            return list(_kalshi_open_cache.get(series) or [])
        return []
    if series in _kalshi_open_cache:
        markets = list(_kalshi_open_cache.get(series) or [])
        if markets:
            _kalshi_tour_good[series] = markets
            _kalshi_open_fetch[series] = {"status": "ok", "http": 200}
        return markets
    markets, http, kind = _kalshi_fetch_open(series)
    if kind == "ok":
        _kalshi_open_cache[series] = markets
        _kalshi_tour_good[series] = list(markets)
        _kalshi_open_fetch[series] = {"status": "ok", "http": http}
        return list(markets)
    if kind == "empty":
        print(f"  kalshi: {series} open markets came back empty: HTTP {http}")
        _kalshi_open_fetch[series] = {"status": "empty", "http": http}
        _kalshi_open_cache[series] = []
        return []
    print(f"  kalshi: {series} open markets fetch failed: HTTP {http}")
    _kalshi_open_fetch[series] = {"status": "failed", "http": http}
    return []


def _atp_book_status():
    """'ok', 'empty', 'failed', or 'unfetched' for KXATPMATCH only.

    A 429 or an empty Challenger book is not an ATP failure. 'failed' and
    'empty' mean the ATP series itself was asked and did not return a book.
    A last good ATP book still counts as 'ok'.
    """
    if _kalshi_tour_good.get("KXATPMATCH"):
        return "ok"
    state = _kalshi_open_fetch.get("KXATPMATCH")
    if not state:
        return "unfetched"
    status = state.get("status")
    if status in ("ok", "empty", "failed"):
        return status
    return "failed"


def kalshi_tour_fetch():
    """The ATP book's status. See `_atp_book_status`.

    'failed' and 'empty' are not a listing. They do not mean the match is a
    Challenger, and they do not mean Kalshi has no such match. The Challenger
    series is not part of this answer.
    """
    return _atp_book_status()


def _pm_atp_skip_reason(row):
    """Why an atp-league row is not a bet, on its own line.

    A fetch failure is not 'not listed'. The series line already named the
    HTTP status. This line says which of the two it was.
    """
    status = _atp_book_status()
    if status == "failed":
        return "Kalshi ATP fetch failed, tour unknown"
    if status == "empty":
        return "Kalshi ATP book empty, tour unknown"
    return "not listed, tour unknown"


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _kalshi_code(m):
    return str(m.get("ticker", "")).rsplit("-", 1)[-1]


def _kalshi_is_tie(m):
    return (_kalshi_code(m).upper() == "TIE"
            or str(m.get("yes_sub_title", "")).strip().lower().endswith("tie"))


def _kalshi_name(m):
    # Some cup series prefix every outcome "Reg Time: " — the market settles on 90
    # minutes. The prefix is not part of the club's name.
    return str(m.get("yes_sub_title") or "").replace("Reg Time:", "").strip()


def kalshi_sides(event_ticker, markets):
    """{market code: 'a' | 'b' | 'draw'} for one Kalshi event.

    Side A is the home team: the team code the event suffix STARTS with once the date —
    and, for MLB and cricket, a four-digit start time — is stripped, so
    KXEPLGAME-26SEP06ARSCFC is Arsenal at home. Codes run two to six characters, so the
    suffix can never be split by length. Fetch and settlement both call this one
    function, which is what guarantees a bet placed on side A is settled against the
    same team it was placed on.
    """
    suffix = str(event_ticker).rsplit("-", 1)[-1]
    body = re.sub(r"^\d{2}[A-Z]{3}\d{2}(\d{4})?", "", suffix)
    out = {_kalshi_code(m): "draw" for m in markets if _kalshi_is_tie(m)}
    teams = [_kalshi_code(m) for m in markets if not _kalshi_is_tie(m)]
    if len(teams) != 2:
        return out
    home = [c for c in teams if body.startswith(c)]
    a = home[0] if len(home) == 1 else sorted(teams)[0]
    b = teams[1] if teams[0] == a else teams[0]
    out[a], out[b] = "a", "b"
    return out


def fetch_kalshi_venue(sport, horizon_days=4, cap=800, stats=None, now=None):
    """Kalshi contests for one sport, as universe rows with Kalshi as the venue.

    The cap is generous on purpose. A Kalshi-venue row adds nothing to the ledger by
    itself — no self-quote is logged against it — so a wide universe costs nothing but
    matching time, while a narrow one silently discards every tip on a fixture it cut.

    `now` is the horizon clock. The tracker leaves it unset; tests pass a fixed one.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    first = now.strftime("%Y-%m-%d")
    last = (now + timedelta(days=horizon_days)).strftime("%Y-%m-%d")
    # Fetched concurrently. Soccer alone is 69 series, and one after another they took
    # nearly five minutes of a run whose CPU time was under two seconds. Six workers stays
    # well inside Kalshi's public read limits.
    series_list = KALSHI_VENUE_SERIES.get(sport) or []
    with concurrent.futures.ThreadPoolExecutor(max_workers=_KALSHI_OPEN_WORKERS) as pool:
        fetched = dict(zip(series_list, pool.map(_kalshi_open, series_list)))
    events = {}
    for series in series_list:
        for m in fetched[series]:
            events.setdefault((series, m.get("event_ticker")), []).append(m)

    rows, listed = [], 0
    for (series, et), ms in events.items():
        date = kalshi_date(et)
        if not (first <= date <= last):
            continue
        sides = kalshi_sides(et, ms)
        by_side = {sides[_kalshi_code(m)]: m for m in ms if _kalshi_code(m) in sides}
        if "a" not in by_side or "b" not in by_side:
            continue
        three_way = sport == "soccer"
        if three_way and "draw" not in by_side:
            continue
        listed += 1

        # Kalshi publishes no kickoff. For every sport but cricket, expected expiration
        # sits two to three hours after the start, so three hours before it is a
        # deliberately EARLY estimate: logging stops before the real start, never after.
        # Cricket's expiration is the scheduled start PLUS four hours, so that same
        # subtraction lands an hour late. kalshi_listed_start uses the earlier of the
        # ticker's Eastern clock and expiration minus four hours, and never the 3h figure.
        try:
            end = datetime.fromisoformat(
                str(ms[0].get("expected_expiration_time")).replace("Z", "+00:00"))
        except (ValueError, TypeError):
            end = None
        start = kalshi_listed_start(sport, et, end)
        if start is None:
            continue
        # Fight cards: the 3h-early estimate lands hours before the later bouts, so a
        # passed estimate is kept while the market is open and re-timed from Pinnacle.
        early = (now - timedelta(hours=FIGHT_LOOKBACK_H) if sport in START_FROM_PINNACLE
                 else now - timedelta(minutes=5))
        if start < early:
            continue

        prices, tradeable = {}, {}
        for side, m in by_side.items():
            bid, ask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
            prices[side] = ask
            tradeable[side] = bool(bid is not None and ask is not None and bid > 0
                                   and ask < 1 and ask - bid <= KALSHI_MAX_SPREAD)
        if not prices.get("a") or not prices.get("b"):
            continue

        row = dict(
            sport=sport, venue="kalshi", market_id=et,
            label=f"{_kalshi_name(by_side['a'])} vs {_kalshi_name(by_side['b'])}",
            side_a=_kalshi_name(by_side["a"]), side_b=_kalshi_name(by_side["b"]),
            price_a=prices["a"], price_b=prices["b"],
            price_draw=prices.get("draw") if three_way else None,
            tradeable=tradeable, untraded=not any(tradeable.values()),
            start=start.isoformat(), date=date, volume=0.0,
            url=f"https://kalshi.com/markets/{series.lower()}",
            # Kalshi lists a market per side inside the event. The side's own ticker and
            # Kalshi's own name for it travel with the row, so a lead can name the exact
            # contract ("KXBUNDESLIGAGAME-26OCT11KOEBMG-KOE", "FC Köln") rather than leave
            # a follower to match "FC Cologne" against it.
            tickers={side: str(m["ticker"]) for side, m in by_side.items() if m.get("ticker")},
            titles={side: str(m.get("yes_sub_title") or "") for side, m in by_side.items()},
        )
        # Cricket rules restate the scheduled start. Kept only so the milestone check
        # can require that sentence to agree; apply_kalshi_cricket_starts strips it
        # before the row joins the universe, and quotes never copy it.
        if sport == "cricket":
            row["rules_texts"] = [str(m["rules_primary"]) for m in ms if m.get("rules_primary")]
        rows.append(row)

    rows.sort(key=lambda r: r["start"])
    if stats is not None:
        stats["listed"] = listed
        stats["priced"] = sum(1 for r in rows if not r["untraded"])
    return rows[:cap] if cap else rows


# Kalshi's public market `result` is yes, no, scalar, or empty. A cancel is not
# a scalar: the result is blank or an explicit void word, and the status is final.
_KALSHI_VOID_RESULTS = {"void", "voided", "cancelled", "canceled", "cancel"}


def kalshi_explicit_void(market):
    """True when this Kalshi market payload is a cancel or void, not a scalar.

    A status that says cancel or void is a cancel, including when the result
    field says yes or no. A finalized yes or no is not one: classify_kalshi_market
    returns that side before consulting expiration_value, and this function
    does not treat an expiration word as a void once the result is yes or no.
    "No Result (50/50)" is not a cancel word. Rules text is not read.
    """
    if not isinstance(market, dict):
        return False
    result = str(market.get("result") or "").strip().lower()
    status = str(market.get("status") or "").strip().lower()
    # A cancel status is a cancel even when it is not in the final set, and
    # even when result says yes or no. Checked first so that test is reachable.
    if any(w in status for w in ("cancel", "void")):
        return True
    if result in ("yes", "no"):
        return False
    if result in _KALSHI_VOID_RESULTS:
        return True
    exp = str(market.get("expiration_value") or "").strip().lower()
    return exp in _KALSHI_VOID_RESULTS


def kalshi_settlement_dollars(market):
    """YES/long settlement in dollars, or None when the payload has no usable number.

    The live field is `settlement_value_dollars`. An older body that only has
    `settlement_value` stores cents: 1 is one cent ($0.01) and 100 is $1.00.
    NaN, an infinity, or a blank is not a number and does not fall through to
    the other field.
    """
    if not isinstance(market, dict):
        return None

    def finite(x):
        v = _num(x)
        if v is None or not math.isfinite(v):
            return None
        return v

    if market.get("settlement_value_dollars") not in (None, ""):
        return finite(market.get("settlement_value_dollars"))
    if market.get("settlement_value") in (None, ""):
        return None
    raw = finite(market.get("settlement_value"))
    if raw is None:
        return None
    return raw / 100.0


def classify_kalshi_market(market):
    """'a', 'b', 'void', ('price', dollars), or None for one Kalshi market.

    None means the market is not final and not a cancel. A finalized yes or no
    is that side, including when expiration_value names a void. A scalar
    settlement uses the same bands as classify_polymarket_us: at or above 0.99
    is side A, at or below 0.01 is side B, and a number strictly between those
    bands, including exactly 0.5, is ('price', dollars). Anything outside 0..1,
    or a non-finite number, is void and pays nothing. An explicit cancel is
    void. The cancel-status check runs before the final-set gate, because a
    status such as "cancelled" is not in that set.
    """
    if not isinstance(market, dict):
        return None
    status = str(market.get("status") or "").strip().lower()
    result = str(market.get("result") or "").strip().lower()
    # A clean winner beats an expiration word. Checked first so "void" in
    # expiration_value cannot turn a finalized yes or no into a void.
    if status in KALSHI_FINAL and result == "yes":
        return "a"
    if status in KALSHI_FINAL and result == "no":
        return "b"
    # Reachable for a cancel status: those words are not in KALSHI_FINAL, so
    # returning None first used to skip this test entirely.
    if kalshi_explicit_void(market):
        return "void"
    if status not in KALSHI_FINAL:
        return None
    if result == "scalar":
        st = kalshi_settlement_dollars(market)
        if st is None or not math.isfinite(st) or st < 0.0 or st > 1.0:
            return "void"
        if 0.99 <= st <= 1.0:
            return "a"
        if 0.0 <= st <= 0.01:
            return "b"
        if 0.0 < st < 1.0:
            return ("price", float(st))
        return "void"
    return "void"


def resolve_kalshi(event_ticker):
    """Settlement oracle for a Kalshi event.

    'a', 'b', 'draw', 'void', ('price', side_a_settlement), or None if open.
    A three-way scalar also carries each side's own contract value as a third
    element, because the away side is not one minus the home side when a draw
    was paid too.

    The winning side is read through kalshi_sides — the same mapping used when the bet
    was placed — so side A can never quietly change meaning between placing and settling.
    A single finalized yes is that side. A scalar fair value on every market, strictly
    between the clean 0 and 1 bands, is a price: side A is the long side, and a two-way
    away side is paid one minus it. Anything else final (every side no, a blank result,
    an explicit cancel) stays a void.
    """
    try:
        ms = _get(f"{KALSHI_API}?event_ticker={event_ticker}&limit=20",
                  tries=2, timeout=30).get("markets") or []
    except RuntimeError:
        return None
    if not ms:
        return None
    sides = kalshi_sides(event_ticker, ms)
    yes = [m for m in ms if str(m.get("result")).lower() == "yes"]
    if yes:
        if any(str(m.get("status")).lower() not in KALSHI_FINAL for m in yes):
            return None
        if len(yes) != 1:
            return "void"
        return sides.get(_kalshi_code(yes[0])) or "void"
    if not all(str(m.get("status")).lower() in KALSHI_FINAL for m in ms):
        return None
    kinds = [(m, classify_kalshi_market(m)) for m in ms]
    if all(isinstance(kind, tuple) and kind[0] == "price" for _m, kind in kinds):
        priced = {}
        for m, kind in kinds:
            side = sides.get(_kalshi_code(m))
            if side is None:
                return "void"
            priced[side] = float(kind[1])
        if "a" not in priced or "b" not in priced:
            return "void"
        # Two complementary contracts are one long number. A draw, or two
        # sides that do not add to 1, keeps each contract's own value.
        if "draw" not in priced and abs(priced["a"] + priced["b"] - 1.0) <= 1e-4:
            return ("price", priced["a"])
        return ("price", priced["a"], priced)
    winners = [m for m, kind in kinds if kind == "a"]
    if len(winners) == 1 and all(kind in ("a", "b") for _m, kind in kinds):
        return sides.get(_kalshi_code(winners[0])) or "void"
    # Everything final and nothing resolved to one winner: cancelled or voided.
    return "void"


# ---------------------------------------------------------------------------
# Scores24 (behind Cloudflare — needs the headless browser)
# ---------------------------------------------------------------------------

# Every sport this board tracks gets a listing page requested, including the ones that
# turned out to be empty. Scores24 publishes editorial tips per sport, but which sports
# it bothers with moves with the calendar — boxing has nothing on an ordinary Tuesday and
# may well have tips on a fight week. Asking for all six costs one page load each and
# lets the coverage table report an honest zero instead of an omission.
# Verified live: Scores24's cricket, boxing and table-tennis listing pages contain only
# a generic cross-sport rail, no tips of their own. Requesting them cost a page load and
# a Cloudflare challenge each to learn nothing, so they are not requested. Their absence
# is recorded in this source's `sports` list rather than as a nightly empty fetch.
SCORES24_SLUG = {"soccer": "soccer", "tennis": "tennis",
                 "nfl": "american-football", "mlb": "baseball"}
SCORES24_URL = "https://scores24.live/en/predictions/{slug}"


_browser_cache = None


def _browser_pages():
    """Every browser-fetched page, in ONE session, once per process.

    Both Cloudflare-protected sources are scraped together. Two sessions meant two
    browser launches and two sets of challenges for the same wall clock budget, and this
    step is already the slowest thing in the run.
    """
    global _browser_cache
    if _browser_cache is not None:
        return _browser_cache
    import sandbox_browser as B
    # Oddspedia first, and paced. It tolerates roughly one page before it starts serving
    # the interstitial, so whichever of its pages goes last tends to be lost — and its
    # soccer tips are the ones worth protecting, since soccer is where tipsters actually
    # publish. Scores24 is far more tolerant and goes at the back of the queue.
    # A page whose lane is off the board is not requested. Oddspedia cricket used to
    # drag every Scores24 listing into the same session, so a removed source still loaded. A retired
    # scope (Oddspedia cricket, 2026-11-03) is off its live sports and is not requested either.
    jobs = []
    for sport, slug in ODDSPEDIA_SLUG.items():
        if not lane_removed("oddspedia", sport) and sport in SOURCES["oddspedia"]["sports"]:
            jobs.append((ODDSPEDIA_URL.format(slug=slug), B.TIPS_JS))
    for sport, slug in SCORES24_SLUG.items():
        if not lane_removed("scores24", sport):
            jobs.append((SCORES24_URL.format(slug=slug), B.ROW_JS))
    _browser_cache = B.fetch_rows(jobs, pace_ms=6000)
    return _browser_cache


_scores24_cache = None


def _scores24_all():
    """Scrape every sport's listing ONCE per process and cache the result.

    fetch_scores24 is called per sport, but launching a browser six times would pay the
    Cloudflare challenge six times over. One session, one pass, cached.
    """
    global _scores24_cache
    if _scores24_cache is not None:
        return _scores24_cache

    import sandbox_browser as B
    pages = _browser_pages()
    urls = {sport: SCORES24_URL.format(slug=slug) for sport, slug in SCORES24_SLUG.items()}
    _mark_urls("scores24", urls.values())
    _scores24_cache = {}
    for sport, url in urls.items():
        picks = []
        for row in pages.get(url) or []:
            got = B.parse_row(row, SCORES24_SLUG[sport])
            if got:
                picks.append(got)
        _scores24_cache[sport] = picks
    return _scores24_cache


def fetch_scores24(sport):
    """Scores24's published match-winner tips for one sport."""
    if sport not in SCORES24_SLUG:
        return []
    return _scores24_all().get(sport, [])



# ---------------------------------------------------------------------------
# Oddspedia community tips (behind Cloudflare — needs the headless browser)
# ---------------------------------------------------------------------------

# Oddspedia runs a public tipster community: named accounts with a visible tip count and
# running ROI, posting a selection per match. It is the one source found that covers the
# NICHE cricket Polymarket actually lists — European Cricket League sides like Dublin
# Guardians and Belfast Wolves, not just Test nations.
# Cricket only. Oddspedia's community covers the niche cricket nothing else touches, but
# its other sports were empty or duplicated a source already connected — and every extra
# page in one session makes the whole batch more likely to be challenged. Its table
# tennis page was checked repeatedly and carries no tips at all.
# Cricket only, and that is a hard limit rather than a preference: Oddspedia serves
# roughly ONE page per browser session before it starts returning the interstitial —
# reordering and pacing to 6s did not move it. Cricket is the page worth spending that
# single request on, because it is the only source found anywhere that tips the niche
# cricket Polymarket lists. Soccer tips come from Scores24 instead.
ODDSPEDIA_SLUG = {"cricket": "cricket"}
ODDSPEDIA_URL = "https://oddspedia.com/{slug}/tips"

_oddspedia_cache = None


def _oddspedia_all():
    """Scrape every sport's community tips ONCE per process, reduced to a consensus."""
    global _oddspedia_cache
    if _oddspedia_cache is not None:
        return _oddspedia_cache

    import sandbox_browser as B
    pages = _browser_pages()
    urls = {sp: ODDSPEDIA_URL.format(slug=slug) for sp, slug in ODDSPEDIA_SLUG.items()}
    _mark_urls("oddspedia", urls.values())
    _oddspedia_cache = {}
    for sport, url in urls.items():
        tips = [t for t in (B.parse_tip(r) for r in (pages.get(url) or [])) if t]
        _oddspedia_cache[sport] = consensus(tips)
    return _oddspedia_cache


def consensus(tips):
    """Reduce many individual tips to one call per contest.

    Community tipsters contradict each other constantly — on the live cricket page two
    of them had opposite sides of Belfast Wolves vs Amsterdam Flames. Logging both would
    let "Oddspedia" be simultaneously right and wrong about the same match and guarantee
    a ~0% ROI that measured nothing. So the community votes: the majority side is the
    call, and an even split is no call at all rather than a coin flip.
    """
    groups = {}
    for t in tips:
        key = frozenset({frozenset(tokens(t["a"])), frozenset(tokens(t["b"]))})
        g = groups.setdefault(key, dict(a=t["a"], b=t["b"], a_votes=0, b_votes=0,
                                        tipsters=[]))
        # Orient every tip to the FIRST spelling of the fixture seen, since a later
        # tipster may list the same match the other way round.
        flip = sim(t["a"], g["a"]) < sim(t["a"], g["b"])
        side = t["pick"]
        if flip:
            side = "b" if side == "a" else "a"
        g[f"{side}_votes"] += 1
        if t.get("tipster"):
            g["tipsters"].append(t["tipster"])

    out = []
    for g in groups.values():
        if g["a_votes"] == g["b_votes"]:
            continue
        pick = "a" if g["a_votes"] > g["b_votes"] else "b"
        n = g["a_votes"] + g["b_votes"]
        out.append(dict(a=g["a"], b=g["b"], pick=pick, date=None,
                        detail=f"{max(g['a_votes'], g['b_votes'])}/{n} tipsters"
                               + (f" ({', '.join(g['tipsters'][:3])})" if g["tipsters"] else "")))
    return out


def fetch_oddspedia(sport):
    """Oddspedia's community consensus for one sport."""
    if sport not in ODDSPEDIA_SLUG:
        return []
    return _oddspedia_all().get(sport, [])


# ---------------------------------------------------------------------------
# SportsGambler — football match predictions (plain HTTP)
# ---------------------------------------------------------------------------
#
# Every match page carries one "Main Match Prediction" from a named analyst. Only its
# To Win and Draw calls are scored. That is roughly one tip in six: the rest are
# over/unders, Asian handicaps and both-teams-to-score, which settle a different question
# than the result market they would be priced against.
#
# Football only. Its tennis, table-tennis, cricket and boxing pages were checked and are
# not tips at all — they restate the bookmaker line as prose ("odds of -192 that Jorgic
# lands victory"). Scoring those would only ever measure the favourite.
SPORTSGAMBLER = "https://www.sportsgambler.com"
# Only leagues Kalshi prices: a tip on a fixture with no price cannot be scored.
SPORTSGAMBLER_LEAGUES = [
    "premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1", "eredivisie",
    "primeira-liga", "scottish-premiership", "belgium-first-division-a", "super-lig",
    "swiss-super-league", "greece-super-league-1", "denmark-superliga", "allsvenskan",
    "eliteserien", "championship", "league-one", "2-bundesliga", "la-liga-2", "mls",
    "liga-mx", "brazil-serie-a", "brazil-serie-b", "peru-liga-1", "j1-league",
    "k-league-1", "chinese-super-league", "uefa-champions-league", "europa-league",
    "copa-sudamericana", "copa-libertadores", "afc-champions-league", "efl-cup",
    "fa-cup", "copa-del-rey", "copa-do-brasil",
]
SPORTSGAMBLER_MAX_PAGES = 50        # ~1 request a second; this is the slowest source
SG_MATCH_RE = re.compile(
    r'href="(?:https://www\.sportsgambler\.com)?'
    r'(/betting-tips/football/[a-z0-9\-]+-vs-[a-z0-9\-]+-(\d{4}-\d{2}-\d{2})/)"')

_sportsgambler_cache = None

# Set by the tracker before publishing: {sport: universe rows}. None when run standalone.
UNIVERSE = None
# Rows a lane examined on this run, keyed (source, sport). A lane calls
# begin_examined, then note_examined once per row that passed its series and
# venue check and has not yet reached its band. take_examined is how publish
# reads that count. A lane that never begins leaves no entry, and publish
# falls back to the pool it matched against.
_EXAMINED = {}


def begin_examined(name, sport):
    """Start this lane's offered-row count at zero for one sport."""
    _EXAMINED[(name, sport)] = 0


def note_examined(name, sport):
    """One row of the right series and venue, before this lane's band."""
    key = (name, sport)
    _EXAMINED[key] = _EXAMINED.get(key, 0) + 1


def take_examined(name, sport):
    """The count from the fetch that just ran, or None if that lane did not report one."""
    return _EXAMINED.pop((name, sport), None)


def reset_examined():
    """Drop counts left by an earlier fetch so the next publish starts clean."""
    _EXAMINED.clear()


SG_SLUG_RE = re.compile(r"/football/(.+?)-vs-(.+?)-prediction")


def sportsgambler_priced(links, rows):
    """Keep only match pages whose fixture a venue actually prices.

    Every SportsGambler tip costs a page load and a polite second, and most of its 36
    league pages list fixtures Kalshi does not carry. A tip on one of those can never be
    scored, so fetching it is pure waiting. The home and away teams are in the URL slug,
    which is enough to check against the universe before spending the request.

    rows=None means no universe is known (a standalone run) and nothing is filtered.
    """
    if rows is None:
        return links
    out = []
    for path, d in links:
        m = SG_SLUG_RE.search(path)
        if not m:
            continue
        home, away = m.group(1).replace("-", " "), m.group(2).replace("-", " ")
        for r in rows:
            try:
                gap = abs((datetime.strptime(r["date"], "%Y-%m-%d")
                           - datetime.strptime(d, "%Y-%m-%d")).days)
            except (ValueError, TypeError):
                continue
            if gap <= 1 and pair_match(r["side_a"], r["side_b"], home, away,
                                       sport="soccer")[0] > 0:
                out.append((path, d))
                break
    return out


def parse_sportsgambler(page):
    """A match page -> {a, b, pick, detail} from its MAIN prediction, or None."""
    head = re.search(r"<h2>\s*([^<]+?)\s+vs\s+([^<]+?)\s+Predictions\s*</h2>", page)
    tip = re.search(r'Main Match Prediction</span>.*?<h3 class="tip--card__title">(.*?)</h3>',
                    page, re.S)
    if not head or not tip:
        return None
    a = html.unescape(head.group(1)).strip()
    b = html.unescape(head.group(2)).strip()
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", tip.group(1))).split())

    if re.match(r"^Draw\s*@", text, re.I):
        return dict(a=a, b=b, pick="draw", detail=text)
    # "@" straight after "To Win" — so "Arsenal To Win & Over 2.5 @" is rejected too.
    m = re.match(r"^(.+?)\s+To Win\s*@", text, re.I)
    if not m:
        return None
    team = m.group(1).strip()
    sa, sb = _score(team, a, "soccer"), _score(team, b, "soccer")
    if max(sa, sb) < 0.5 or sa == sb:
        return None
    return dict(a=a, b=b, pick="a" if sa > sb else "b", detail=text)


def _sportsgambler_all():
    global _sportsgambler_cache
    if _sportsgambler_cache is not None:
        return _sportsgambler_cache
    now = datetime.now(timezone.utc)
    days = {(now + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(5)}

    links, seen, loaded = [], set(), 0
    for league in SPORTSGAMBLER_LEAGUES:
        try:
            index = _get_html(f"{SPORTSGAMBLER}/betting-tips/football/{league}-predictions/")
        except RuntimeError as e:
            print(f"  ! sportsgambler/{league}: {str(e)[:80]}")
            continue
        loaded += 1
        for path, d in SG_MATCH_RE.findall(index):
            if d in days and path not in seen:
                seen.add(path)
                links.append((path, d))
        time.sleep(0.6)

    _mark("sportsgambler", loaded > 0, "no league page loaded")
    rows = (UNIVERSE or {}).get("soccer") if UNIVERSE is not None else None
    priced = sportsgambler_priced(links, rows)
    todo = sorted(priced, key=lambda x: x[1])[:SPORTSGAMBLER_MAX_PAGES]
    print(f"  sportsgambler: {len(links)} fixtures in horizon, {len(priced)} priced, "
          f"fetching {len(todo)}")
    out = []
    for path, d in todo:
        try:
            page = _get_html(SPORTSGAMBLER + path)
        except RuntimeError:
            continue
        got = parse_sportsgambler(page)
        if got:
            got["date"] = d
            out.append(got)
        time.sleep(0.6)
    _sportsgambler_cache = out
    return out


def fetch_sportsgambler(sport):
    return _sportsgambler_all() if sport == "soccer" else []


# ---------------------------------------------------------------------------
# SoccerPredictions.ai (plain HTTP)
# ---------------------------------------------------------------------------
SOCCERPREDICTIONS_URLS = ["https://soccerpredictions.ai/soccer-predictions/",
                          "https://soccerpredictions.ai/"]
SP_LINK_RE = re.compile(
    r'<a href="(https://soccerpredictions\.ai/[^"]+-prediction-date-(\d{4}-\d{2}-\d{2}))"'
    r'[^>]*>(.*?)</a>', re.S)
# Only the plain result calls. "Home & Over 2.5" is a different, combined bet.
SP_PICK = {"home": "a", "away": "b", "draw": "draw"}

_soccerpredictions_cache = None


def parse_soccerpredictions(page):
    """Listing page -> [{a, b, pick, date, detail}] for plain Home / Away / Draw tips.

    Each row is parsed inside its own <a>…</a>, so a malformed row can never borrow the
    team names of the row after it.
    """
    out, seen = [], set()
    for url, d, inner in SP_LINK_RE.findall(page):
        names = re.findall(r'tipscell__text__name">([^<]+)<', inner)
        tip = re.search(r'tipscell--score"><div class="tipscell__text fw-500"><span>([^<]+)</span>',
                        inner)
        if len(names) != 2 or not tip or url in seen:
            continue
        pick = SP_PICK.get(" ".join(tip.group(1).split()).lower())
        if not pick:
            continue
        seen.add(url)
        out.append(dict(a=html.unescape(names[0]).strip(), b=html.unescape(names[1]).strip(),
                        pick=pick, date=d, detail=tip.group(1).strip()))
    return out


def fetch_soccerpredictions(sport):
    global _soccerpredictions_cache
    if sport != "soccer":
        return []
    if _soccerpredictions_cache is None:
        rows, seen, loaded = [], set(), 0
        for url in SOCCERPREDICTIONS_URLS:
            try:
                page = _get_html(url, timeout=25)
            except RuntimeError as e:
                print(f"  ! soccerpredictions: {str(e)[:80]}")
                continue
            loaded += 1
            for r in parse_soccerpredictions(page):
                key = (r["a"], r["b"], r["date"])
                if key not in seen:
                    seen.add(key)
                    rows.append(r)
        _mark("soccerpredictions", loaded > 0, "site unreachable")
        _soccerpredictions_cache = rows
    return _soccerpredictions_cache


# ---------------------------------------------------------------------------
# Non-sport markets: one row per yes/no contract
# ---------------------------------------------------------------------------
#
# A sports contest has two named sides. A Kalshi question does not — it is a single
# yes/no contract ("Will the maximum temperature be 77-78° on Sep 12?"), so each market
# becomes its own contest: side A is the outcome happening, side B is it not happening,
# each priced at its own ask.
#
# Series are chosen by Kalshi's own `frequency` field. Daily ones are what make this
# worth tracking: they settle overnight, so a forecaster reaches a readable sample in a
# week where the soccer tipsters need months. Politics and Elections are deliberately
# absent here — Kalshi lists 2,335 political series and 4 of them are daily; the rest
# are one-off questions resolving months out, and nothing would settle inside a horizon
# this board can measure.
# Kalshi city series -> the point the NWS forecast is taken from (the airport the market
# settles on, not the city centre: Kalshi settles NY on Central Park, LAX on the airport).
NWS_CITIES = {
    "KXHIGHNY": (40.7790, -73.9692), "KXHIGHCHI": (41.7860, -87.7524),
    "KXHIGHMIA": (25.7884, -80.3167), "KXHIGHAUS": (30.1830, -97.6800),
    "KXHIGHDEN": (39.8466, -104.6562), "KXHIGHLAX": (33.9382, -118.3866),
    "KXHIGHPHIL": (39.8683, -75.2311),
}

# Kalshi soccer GAME series -> the board's league name. A Production lead carries the board's
# league name, so a reader of the feed can find the same Kalshi market from it.
KALSHI_GAME_LEAGUES = {
    "KXEPLGAME": "Premier League", "KXLALIGAGAME": "La Liga", "KXSERIEAGAME": "Serie A",
    "KXBUNDESLIGAGAME": "Bundesliga", "KXLIGUE1GAME": "Ligue 1",
    "KXUCLGAME": "Champions League", "KXUELGAME": "Europa League", "KXMLSGAME": "MLS",
    "KXEREDIVISIEGAME": "Eredivisie", "KXLIGAPORTUGALGAME": "Primeira Liga",
    "KXSAUDIPLGAME": "Saudi Pro League", "KXSCOTTISHPREMGAME": "Scottish Premiership",
    "KXBRASILEIROGAME": "Brasileirão",
    # Internationals, named outright (2026-10-01). The goals rows carry these
    # league strings; the GAME tickers are the same competitions' match markets.
    "KXUEFANLGAME": "UEFA Nations League",
    "KXINTLFRIENDLYGAME": "International Friendly",
}


def quote_league(q):
    """The board league name for a Kalshi soccer quote, or None."""
    if q.get("venue") == "kalshi":
        return KALSHI_GAME_LEAGUES.get(str(q.get("market_id") or "").split("-")[0])
    # A BTTS row is tied to its ESPN fixture the same way a goals row is (fetch_kalshi_btts),
    # so it carries the same league name. Added 2026-10-08 with liga_btts_even|soccer_btts.
    # A corners row (fetch_kalshi_corners) is tied the same way; added 2026-10-11 with
    # corners_under|soccer_corners. The league may be any the goals and BTTS boards map
    # (BTTS_LEAGUES names the Turkish Super Lig, which the GAME map does not): every such
    # row was matched to an ESPN fixture before it was logged, which is what the feed
    # needs the league for.
    if q.get("venue") == "kalshi_binary" and q.get("sport") in GOALS_SPORTS + BTTS_SPORTS + ("soccer_corners", "soccer_ftts", "soccer_team3"):
        return q.get("league") if q.get("league") in feed_binary_leagues() else None
    return None


# The rest of Kalshi's soccer series, for naming a competition when the board has no league
# name for it — a tipster's lead can land on the Swiss Super League or the Scottish Cup, and
# filing those under "other" would hide a whole competition's record. The names are the
# venue's OWN series titles, read from its /series endpoint on 2026-09-22 rather than guessed
# from the ticker, so a competition is named the way the exchange names it. DISPLAY ONLY:
# unlike KALSHI_GAME_LEAGUES these never reach a Production lead.
SERIES_LEAGUES = {
    "KXEFLCHAMPIONSHIPGAME": "EFL Championship", "KXLALIGA2GAME": "LaLiga 2",
    "KXSWISSLEAGUEGAME": "Swiss Super League", "KXEFLL1GAME": "EFL League One",
    "KXBUNDESLIGA2GAME": "Bundesliga 2", "KXBELGIANPLGAME": "Belgian Pro League",
    "KXBRASILEIROBGAME": "Brasileiro Serie B", "KXSUPERLIGGAME": "Turkish Super Lig",
    "KXALLSVENSKANGAME": "Allsvenskan", "KXPERLIGA1GAME": "Peru Liga 1",
    "KXLIGAMXGAME": "Liga MX", "KXKLEAGUEGAME": "Korea K League",
    "KXK2LEAGUEGAME": "Korea K-League 2", "KXJLEAGUEGAME": "Japan J League",
    "KXELITESERIENGAME": "Eliteserien", "KXCONMEBOLLIBGAME": "CONMEBOL Libertadores",
    "KXSVK2LGAME": "Slovakian 2. Liga", "KXTHAIL1GAME": "Thai League 1",
    "KXSCOCUPGAME": "Scottish Cup", "KXECULPGAME": "Ecuador Liga Pro",
    "KXAFCCLGAME": "AFC Champions League", "KXEGYPLGAME": "Egyptian Premier League",
    "KXCONMEBOLSUDGAME": "CONMEBOL Sudamericana", "KXFROPLGAME": "Faroe Islands Premier League",
    "KXUELBTTS": "Europa League", "KXEFLCUPGAME": "EFL Cup",
}


def market_url(q):
    """Where to send a reader to see THIS contest — not the series it belongs to.

    Every Kalshi row has been logged with the SERIES page as its link
    (kalshi.com/markets/kxserieatotal), which opens on whatever event that series happens to
    list first. So a link on a Torino v Roma bet led to somebody else's match, and a reader
    checking the record against the venue was checking the wrong game.

    Kalshi routes an event by its ticker in the fragment and needs no slug, so the link is
    derived from the row's own market id rather than stored: the id IS the event ticker on a
    game market, and on a yes/no market the event is the id without its strike
    (KXEPLTOTAL-26SEP15GOALEA-2 -> KXEPLTOTAL-26SEP15GOALEA). Derived at render time on
    purpose — that repairs every row already in the ledger without rewriting one of them.
    """
    venue, mid = q.get("venue"), str(q.get("market_id") or "")
    if venue not in ("kalshi", "kalshi_binary") or "-" not in mid:
        return q.get("url") or ""
    event = mid.rsplit("-", 1)[0] if venue == "kalshi_binary" and mid.count("-") >= 2 else mid
    return f"https://kalshi.com/markets/{mid.split('-')[0].lower()}#{event.lower()}"


def display_league(q):
    """The competition a quote belongs to, for grouping a record by league — None if unknown.

    The board's own league name first, so a Kalshi row and an ESPN row for the same
    competition land in the same group and are not split into two.
    """
    return (q.get("league") or quote_league(q)
            or SERIES_LEAGUES.get(str(q.get("market_id") or "").split("-")[0]))


NWS_CITY_NAMES = {"KXHIGHNY": "New York", "KXHIGHCHI": "Chicago", "KXHIGHMIA": "Miami",
                  "KXHIGHAUS": "Austin", "KXHIGHDEN": "Denver", "KXHIGHLAX": "Los Angeles",
                  "KXHIGHPHIL": "Philadelphia"}


def display_label(q):
    """A quote's label, with the city added to a weather market's. Kalshi titles every city's
    bucket identically ("Will the maximum temperature be 80-81° on Sep 13?"), so New York and
    Los Angeles read as the same market. Applied at render, so old ledger rows get it too."""
    label = str(q.get("label") or "")
    city = NWS_CITY_NAMES.get(str(q.get("market_id") or "").split("-")[0])
    return f"{city}: {label}" if city and not label.startswith(city) else label


_OVER_UNDER = re.compile(r"\b(over|under)\b", re.IGNORECASE)


def position_label(q):
    """The contest with the side actually backed written into the market.

    ``display_label`` is the market as the venue titles it: "Genoa v Fiorentina:
    over 3.5 goals". A No on that market is the under, and a row that read
    "over 3.5 goals" beside Backing "No" looked like the opposite bet. A
    Yes/No market whose title names an over or an under flips that word when
    the No side is backed. Every other title is left as the venue wrote it;
    the Backing column still says which side. Contest names read "A vs B".
    """
    label = display_label(q)
    sides = {str(q.get("side_a") or "").strip().lower(), str(q.get("side_b") or "").strip().lower()}
    backed = str(q.get("side_b") if q.get("pick") == "b" else q.get("side_a") or "").strip().lower()
    if sides == {"yes", "no"} and backed == "no":
        head, sep, market = label.partition(": ")
        if sep and _OVER_UNDER.search(market):
            flip = {"over": "under", "under": "over", "Over": "Under", "Under": "Over"}
            market = _OVER_UNDER.sub(lambda m: flip.get(m.group(0), m.group(0)), market, count=1)
            label = f"{head}{sep}{market}"
    return fmt.contest(label)


def outcome_cluster(q):
    """Quotes that cannot all win together share a cluster. A Kalshi yes/no ladder (one
    series, one day) is a set of mutually exclusive buckets — at most one can land — so two
    bets on New York's high for Sep 13 are one draw of the weather, not two."""
    # A row day_units collapsed is one market-day outcome already: its own cluster, never cut
    # at a "-" (2026-10-23: two mentions weeks, MENTIONS_KXTRUMPSAY-26OCT19 and -26OCT26, were
    # cut to one key and read as one degenerate cluster).
    if q.get("rungs") is not None and q.get("id"):
        return q["id"]
    # A Trump-mentions word is its own question, not one bucket of an exclusive set.
    if q.get("sport") in EVENT_CLUSTERED and q.get("market_id"):
        return str(q["market_id"])
    # Not the soccer goals markets: both sides of a team total can land, and one over-1.5
    # market is the whole event. soccer_team3 (team 3+, st_t7's No) is one of them: its two teams'
    # No legs of one match (0.68 + 0.74) summed past 1 as one "exclusive" event and raised
    # DegenerateCluster in the Production record (2026-10-29).
    if q.get("venue") == "kalshi_binary" and q.get("market_id") and q.get("sport") not in GOALS_SPORTS + ("soccer_team3",):
        return str(q["market_id"]).rsplit("-", 1)[0]
    return q.get("id") or ("row", id(q))          # no id: every quote is its own outcome


# ELIMINATED (2026-09-21): pairs that fail in EVERY direction — their picks lose after fees
# AND backing the other side of the same bets loses too. That is the exact signature of a
# pair carrying no information: with no skill, both sides of a book lose, because the spread
# is paid whichever way you face. A retired pair still sits in its sport; an eliminated one is
# moved out of the sport sections entirely, into its own collapsed list at the bottom. Its
# bets stay on record and in the page's reconciliation — out of sight, never out of the count.
ELIMINATED = {
    ("scores24", "mlb"), ("scores24", "tennis"), ("polymarket", "tennis"), ("draftkings", "mlb"),
    # 2026-10-01. covers NFL is retired and is not in this set: its fade made money.
    # covers, nhl_dog_pl, nws, and nws_fade stay in REMOVED_SOURCES. The eliminated
    # list skips every removed source, so none of these four pairs is drawn.
    ("covers", "mlb"), ("nhl_dog_pl", "nhl_pl"),
    ("nws", "climate"), ("nws_fade", "climate"),
}


# Sports judged per MARKET-DAY rather than per bet. A commodity ladder's "above $X" rungs
# all land together, and the 22 state gas-price series move with one national price, so a
# day of gas bets is ONE result, not 222 (2026-09-19: the first gas day would otherwise have
# read "220-2, proven edge" off a single quiet night).
#
# CRYPTO joined on 2026-09-27, and it is the same market shape this comment already
# describes. A Kalshi coin ladder is a set of NESTED thresholds, not exclusive buckets:
# "$100 or above" and "$112 or above" both land on one SOL move. `spot` had eight rungs of
# KXSOLD-26SEP1817 on record, every one a winner, and read as eight independent wins. The
# effect was not merely to overcount n. outcome_cluster grouped those eight as MUTUALLY
# EXCLUSIVE, their prices summed to 4.68, P clamped to 1.0, and P(1-P) came out at exactly
# zero — so the day put its eight excess wins in the numerator and contributed NOTHING to
# the denominator. 15 of `spot`'s 17 clusters were degenerate that way and the published
# z read +10.40 where the honest figure on one-day-one-result is +0.24. Any nested ladder
# belongs here, and cluster_stats in sandbox_track now refuses to produce a z for a record
# that is mostly such clusters rather than quietly returning one.
DAY_CLUSTERED = ("commodities", "crypto", "crypto_fav", "commodities_fav", "soccer_corners")
# Judged PER WORD with the variance clustered by event (2026-10-23). A "What will Trump say" word
# is its own yes/no question: the words of one week are not nested rungs that land together and
# not exclusive buckets (he can say all of them, or none), so neither the market-day collapse
# nor the exclusive-bucket cluster describes them. Each word settles on its own wording, which is
# what is bet and what the record should count. What the words do share is one week of speeches,
# so their results correlate a little; sandbox_track.assess counts every word and takes the z on
# a variance clustered by event, never below the independent-bets variance (as nba_value does by
# game night). culture_mentions sat in DAY_CLUSTERED until 2026-10-23, keyed per event, and broke
# the build once a second week settled: both weeks' collapsed units carried a "-" in their ids,
# outcome_cluster cut it, and the two weeks (0.78 + 0.65) became one cluster summing past 1.
#
# nba_tt joined 2026-10-25 (the NBA team-total value lanes in Production). A team's total is its own
# question: both teams' overs of one game can land together, and so can a team's rungs, so a game's bets
# are not an exclusive set. outcome_cluster used to key a Kalshi yes/no ladder by its EVENT (the game), so
# the 1h lane's Brooklyn under 107.5 (0.47) and Cleveland under 123.5 (0.62) became one cluster summing
# past 1, DegenerateCluster was raised, and the Production feed failed every run from 03:00Z on Oct 25.
# Each bet is now its own outcome (a lane holds one rung per team-game, so that is one per team ladder)
# and the z's variance is clustered by game event, never below the independent-bets variance.
EVENT_CLUSTERED = ("culture_mentions", "nba_tt", "nba_wm")


def event_key(q):
    """The event a bet's contract belongs to: KXTRUMPSAY-26OCT19-CEAS -> KXTRUMPSAY-26OCT19."""
    return q.get("event") or str(q.get("market_id") or "").rsplit("-", 1)[0]


def market_day(q):
    """'KXAAAGASD|20260919' — every state's gas series on one day share a key."""
    series = str(q.get("market_id") or "").split("-")[0]
    if q.get("sport") == "crypto_fav":
        # EVERY COIN ON ONE DAY IS ONE OUTCOME, and that is measured rather than assumed.
        # Keying per series would be wrong here in the direction that makes a dead lane
        # look alive. On 90 days of CoinGecko daily closes for the five live series the
        # mean pairwise return correlation is +0.757, the mean sign agreement is 77.8%,
        # and on 54.4% of days ALL FIVE move the same way. With k=5 that is a variance
        # inflation of 4.03, so a day holds 1.24 independent draws, not 5, and a
        # per-series key would overstate z by 2.01x. A day of "or above" rungs wins or
        # loses together because the coins do, so the day is the unit.
        return f"CRYPTOFAV|{str(q.get('date') or '').replace('-', '')}"
    if q.get("sport") == "commodities_fav":
        # EVERY COMMODITY ON ONE TRADING DAY IS ONE OUTCOME, the Crypto rule applied to
        # the commodity ladders and measured the same way (see COMMOD_FAV_CORRELATION).
        # Gold and silver moved together at +0.89 and WTI and Brent at +0.84 over the
        # ledger's graded rungs, with copper riding the metals; a per-series key would
        # count those pairs twice in the direction that makes a dead lane look alive.
        return f"COMMODFAV|{str(q.get('date') or '').replace('-', '')}"
    if q.get("sport") == "soccer_corners":
        # Every total- and team-corner rung of one match is one result (per MATCH, not per day).
        code = (str(q.get("market_id") or "").split("-") + ["", ""])[1]
        return f"CORNERS|{code}"
    if q.get("sport") == "culture_mentions":
        # Every word of one "What will Trump say" event is one result (2026-10-20, with
        # mentions_rate in Production): the words share one week's speeches, are not exclusive
        # (he can say all of them), and the Oct 19 event's eight NOs priced to more than 1.
        return f"MENTIONS|{q.get('event') or str(q.get('market_id') or '').rsplit('-', 1)[0]}"
    fam = "KXAAAGASD" if series.startswith("KXAAAGASD") else series
    return f"{fam}|{str(q.get('date') or '').replace('-', '')}"


# Kalshi coin series -> CoinGecko id.
#
# CORRECTED 2026-10-05, and the correction is the explanation for the whole of `spot`'s
# history. Kalshi moved its crypto DIRECTIONAL markets from daily to HOURLY series and
# renamed most of them; this map was never updated. Checked against /series?category=Crypto
# and /events on 2026-10-05: BTCD, ETHD, KXLINKD and KXXLM have ZERO open events (the live
# tickers are KXBTCD, KXETHD, KXLINKD-as-dark, KXXLMD), and KXXRP is the RANGE series, not
# the directional one (KXXRPD). Of the nine names below only KXSOLD and KXHYPED ever
# resolved to anything, which is why 22 days of `spot` logged SOL and XRP and no other coin.
#
# `spot`'s population therefore WIDENS at this commit, from two coins to five. That is a
# real break in its record and is stated rather than hidden: a lane measured on SOL alone
# is not the lane measured on five coins. `spot` is flat either way (26 market-days, z
# -0.07) and is slated for retirement, so the fix is taken rather than deferred to protect
# a record that is already being retired.
COINS = {"KXBTCD": "bitcoin", "KXETHD": "ethereum", "KXSOLD": "solana",
         "KXXRPD": "ripple", "KXHYPED": "hyperliquid"}
# Listed in the catalogue, no open event on 2026-10-05. Held here rather than in COINS so
# that re-checking them is a one-line move and not a rediscovery. Merged into the
# series->coin lookup only, so a stored row on an old ticker still resolves its coin.
COINS_DARK = {"KXZECD": "zcash", "KXNEARD": "near", "KXXLMD": "stellar",
              "KXLINKD": "chainlink", "BTCD": "bitcoin", "ETHD": "ethereum",
              "KXXRP": "ripple", "KXXLM": "stellar", "KXNEAR": "near"}
COIN_OF_SERIES = dict(COINS_DARK, **COINS)

# Where a forecaster exists, the series are named explicitly rather than taken from the
# category. Selecting a whole category and then capping by soonest expiry starved the
# markets that can actually be scored: the climate cap filled with overnight-low markets
# and the crypto cap with Shiba Inu strikes, and both forecasters produced nothing. The
# tracked-only domains still take a category slice, since nothing prices them yet.
KALSHI_BINARY = {
    "climate":     dict(series=list(NWS_CITIES), lead_h=12, cap=80),
    "crypto":      dict(series=list(COINS), lead_h=2, cap=60),
    # The favourite-band lane's own domain (2026-10-05). It cannot share `crypto` above:
    # that cap is 60 and ladders are kept WHOLE, so with BTC alone listing 80 rungs the
    # first ladder exhausts the allowance and exactly ONE crypto ladder entered the
    # universe per run. `ladders_per_series` is how the commodity ladders fixed the same
    # bug. Four ladders per series because the band is read 2-3.5h before a 21:00Z close
    # and these series are now HOURLY: at 18:00Z the 19:00, 20:00 and 21:00 closes are all
    # nearer than the one this lane wants, so taking fewer would hide it. The lane then
    # keeps only the 21:00Z expiry itself.
    "crypto_fav":  dict(series=list(COINS), lead_h=2, cap=1200, ladders_per_series=4),
    # The commodity favourite-band lane's own domain (2026-10-08). Its own and not
    # `commodities` above: that domain reads 6h out for the price baseline and keeps one
    # ladder per series, so a 2-3.5h window would never see a row. Two ladders per
    # series because today's and tomorrow's daily ladder can both be open; the lane
    # keeps only the close inside its window. COMMOD_FAV_SERIES is defined further
    # down with the rule's constants; the names are repeated here so the universe is
    # built from the same six series the rule reads.
    # lead_h 0.5 since 2026-10-20 (was 2): the near-certain lanes (commod_nc_yes/_no) read
    # 75-45 minutes before the close, and a 2h lead dropped every rung they could take. Each
    # lane still keeps only the rungs inside its own window, so commod_fav_band's 2-3.5h
    # selection is unchanged; the one side effect is that its open bets' closing price is
    # now snapped up to 30 minutes before the close instead of 2 hours.
    "commodities_fav": dict(series=["KXWTI", "KXBRENTD", "KXGOLDD", "KXSILVERD",
                                    "KXCOPPERD", "KXNATGASD"],
                            lead_h=0.5, cap=1200, ladders_per_series=2),
    "economics":   dict(category="Economics",   freq=("daily",), lead_h=6, cap=30),
    # Seven commodity ladders a day (WTI, Brent, gold, silver, copper, natural gas, retail
    # gasoline), each 20-65 strikes: take the soonest ladder of each, not 80 of the first.
    # The 21 STATE gasoline series are dropped (2026-09-21). They move with the national
    # average, only the retired far-tail rule ever used them, and at ~17 strikes each they
    # filled the 400 cap before gold, silver, copper, natural gas or Brent could enter —
    # and could one day have pushed out the national ladder the gas rule depends on.
    "commodities": dict(category="Commodities", freq=("daily",), lead_h=6, cap=400,
                        ladders_per_series=1, drop_series=r"^KXAAAGASD[A-Z]{2}$"),
    "finance":     dict(category="Financials",  freq=("daily",), lead_h=6, cap=30),
}

_series_cache = {}


def kalshi_series(category, freqs):
    """Tickers in one Kalshi category at the given frequencies."""
    key = (category, freqs)
    if key in _series_cache:
        return _series_cache[key]
    try:
        ser = _get("https://api.elections.kalshi.com/trade-api/v2/series?category="
                   + urllib.parse.quote(category), tries=2, timeout=30).get("series") or []
    except RuntimeError:
        ser = []
    _series_cache[key] = [s["ticker"] for s in ser if str(s.get("frequency")) in freqs]
    return _series_cache[key]


def market_range(m):
    """(low, high) the market pays out on; None on either side means unbounded."""
    lo, hi = _num(m.get("floor_strike")), _num(m.get("cap_strike"))
    kind = str(m.get("strike_type"))
    if kind == "greater":
        return (lo, None)
    if kind == "less":
        return (None, hi)
    if kind == "between":
        return (lo, hi)
    return (None, None) if lo is None and hi is None else (lo, hi)


def in_range(value, m):
    """Would a reading of `value` settle this market YES?

    The boundaries are not uniform, and reading them wrongly is how a forecast silently
    matches nothing. Kalshi's own wording is the spec: a "between" market titled
    "77° to 78°" INCLUDES 77 and 78; a "greater" market with floor 82 is titled "83° or
    above", so 82 does not count; a "less" market with cap 75 is "74° or below", so 75
    does not count. Treating every floor as exclusive dropped New York, Chicago and LA
    on the days their forecast landed exactly on a bucket edge.
    """
    kind = str(m.get("strike_type"))
    lo, hi = _num(m.get("floor_strike")), _num(m.get("cap_strike"))
    if kind == "greater":
        return lo is not None and value > lo
    if kind == "less":
        return hi is not None and value < hi
    if kind == "between":
        return (lo is None or value >= lo) and (hi is None or value <= hi)
    return None


# The daily-close ladders (crypto, commodities, Economics and Financials dailies) trade up to their close. A row's
# `start` becomes the quote's start, and so a Production lead's date, kickoff and match name. Kalshi's
# expected_expiration_time is the close for the hourly-suffixed events (KXWTI-26NOV0314) but the NEXT MORNING for the
# older WTI event format with no hour (KXWTI-26NOV03: close 2026-11-03T19:30Z, expected_expiration 2026-11-04T15:00Z),
# which labelled a Nov 3 contract as a Nov 4 lead (2026-11-04) and merged it with that day's real lead on the
# Running list. These domains take the market's own close_time when it is earlier than the expected expiration by
# more than ten minutes; the coin ladders' five-minute gap (21:05Z against 21:00Z) is left as it was.
LADDER_START_AT_CLOSE = {"crypto", "crypto_fav", "commodities", "commodities_fav", "economics", "finance"}
CLOSE_TOLERANCE = timedelta(minutes=10)


def ladder_start(m, exp):
    """The start a daily-close ladder rung carries: its close_time if that is well before expected_expiration_time."""
    try:
        close = datetime.fromisoformat(str(m.get("close_time")).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return exp
    if close.tzinfo is None:
        close = close.replace(tzinfo=timezone.utc)
    return close if exp - close > CLOSE_TOLERANCE else exp


def fetch_kalshi_binary(domain, horizon_days=4, stats=None):
    """Every near-dated yes/no market in one domain, as universe rows.

    `lead_h` is an integrity rule, not tuning. A daily high-temperature market that
    expires in two hours has already effectively happened — the afternoon peak is in —
    and a forecast logged against it would be scored on something already known. Each
    domain therefore only accepts markets with real uncertainty still left in them.
    """
    cfg = KALSHI_BINARY.get(domain)
    if not cfg:
        return []
    now = datetime.now(timezone.utc)
    horizon = now + timedelta(days=horizon_days)
    earliest = now + timedelta(hours=cfg["lead_h"])
    series = cfg.get("series") or kalshi_series(cfg["category"], cfg["freq"])
    if cfg.get("drop_series"):
        series = [x for x in series if not re.match(cfg["drop_series"], x)]

    with concurrent.futures.ThreadPoolExecutor(max_workers=_KALSHI_OPEN_WORKERS) as pool:
        fetched = dict(zip(series, pool.map(_kalshi_open, series)))

    rows, listed = [], 0
    for s in series:
        for m in fetched.get(s) or []:
            try:
                exp = datetime.fromisoformat(
                    str(m.get("expected_expiration_time")).replace("Z", "+00:00"))
            except (ValueError, TypeError):
                continue
            if domain in LADDER_START_AT_CLOSE:
                exp = ladder_start(m, exp)
            if not (earliest <= exp <= horizon):
                continue
            listed += 1
            ya, yb = _num(m.get("yes_ask_dollars")), _num(m.get("yes_bid_dollars"))
            na, nb = _num(m.get("no_ask_dollars")), _num(m.get("no_bid_dollars"))
            if ya is None or na is None:
                continue
            tight = lambda bid, ask: bool(bid is not None and ask is not None and bid > 0
                                          and ask < 1 and ask - bid <= KALSHI_MAX_SPREAD)
            tradeable = {"a": tight(yb, ya), "b": tight(nb, na)}
            rows.append(dict(
                sport=domain, venue="kalshi_binary", market_id=m["ticker"],
                label=display_label(dict(label=str(m.get("title") or m["ticker"])[:90],
                                         market_id=m["ticker"])),
                side_a=str(m.get("yes_sub_title") or "Yes"), side_b="No",
                price_a=ya, price_b=na, price_draw=None,
                tradeable=tradeable, untraded=not any(tradeable.values()),
                start=exp.isoformat(), date=exp.strftime("%Y-%m-%d"), volume=0.0,
                series=s, market=m,
                url=f"https://kalshi.com/markets/{s.lower()}"))

    rows.sort(key=lambda r: r["start"])
    # Cap whole ladders, never part of one. A yes/no series is a set of mutually
    # exclusive buckets, and slicing it mid-ladder can remove exactly the bucket a
    # forecast lands in — which silently dropped four of the seven weather cities while
    # looking like the forecaster simply had no opinion.
    groups, order = {}, []
    for r in rows:
        key = (r["series"], r["date"])
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(r)
    # A flat cap taken in expiry order hands the whole allowance to whichever series closes
    # first: commodities has seven ladders a day, WTI closes at 18:30 and the rest at 21:00,
    # so an 80-market cap logged WTI and nothing else. `ladders_per_series` keeps the soonest
    # ladders of EACH series instead, so every commodity is actually measured.
    per_series = cfg.get("ladders_per_series")
    kept, taken = [], {}
    for key in order:
        if per_series is not None:
            if taken.get(key[0], 0) >= per_series:
                continue
            taken[key[0]] = taken.get(key[0], 0) + 1
        elif len(kept) >= cfg["cap"]:
            break
        kept += groups[key]
    if per_series is not None and cfg.get("cap"):
        kept = kept[:cfg["cap"]] if len(kept) > cfg["cap"] else kept

    if stats is not None:
        stats["listed"] = listed
        stats["priced"] = sum(1 for r in kept if not r["untraded"])
        stats["ladders"] = len(set((r["series"], r["date"]) for r in kept))
    return kept


# ---------------------------------------------------------------------------
# Soccer both-teams-to-score on Kalshi (2026-09-13)
# ---------------------------------------------------------------------------
BTTS_LEAGUES = {                 # Kalshi fragment -> board league name (ESPN form exists)
    "EPL": "Premier League", "LALIGA": "La Liga", "SERIEA": "Serie A",
    "BUNDESLIGA": "Bundesliga", "LIGUE1": "Ligue 1", "UCL": "Champions League",
    "UEL": "Europa League", "MLS": "MLS", "EREDIVISIE": "Eredivisie",
    "LIGAPORTUGAL": "Primeira Liga", "SAUDIPL": "Saudi Pro League",
    "SCOTTISHPREM": "Scottish Premiership",
    # SUPERLIG added 2026-09-26. Kalshi has published KXSUPERLIGTOTAL and KXSUPERLIGBTTS as
    # series all along — the API returns both — but this list is what asks for them, and
    # Turkey was never on it, so the tracker has only ever seen the 3-way board. Nothing
    # about Kalshi changed; we simply never requested the totals. ESPN covers tur.1, so the
    # fixture join the goals rows depend on already works. Whether Kalshi LISTS Turkish
    # totals week to week is still unknown: the Nations League series existed for months
    # without ever listing a goals market (see CUP_FRAGS below), and this may be the same.
    # Adding the fragment is how we find out, and it costs nothing if the answer is no.
    # ANSWERED 2026-10-03, and not the way that expected: Kalshi had already listed and
    # settled 384 KXSUPERLIGTOTAL and 54 KXSUPERLIGBTTS markets, the last closing
    # 2026-09-20 — six days BEFORE this fragment was added. Nothing Turkish has been open
    # since, while four other leagues have next-matchday boards up, so the open question is
    # now whether Kalshi RE-lists Turkey, not whether it ever did.
    "SUPERLIG": "Turkish Super Lig",
}
# CUPS and INTERNATIONALS (2026-09-19). The same six form rules, applied to cup ties and to
# national teams as SEPARATE Sandbox pairs — "soccer_o15_cup", "soccer_o15_intl" and so on —
# so their records never mix with the league rules', and nothing reaches Production unless it
# is moved there by hand. Kalshi series with goals markets, checked 2026-09-19 against what
# Kalshi has actually listed; Copa del Rey and Coupe de France are left out (Kalshi has listed
# almost no goals markets for either). The Nations League series exists but had never listed a
# goals market by that date: it is wired so the rules act the day Kalshi lists one.
CUP_FRAGS = {
    "UECL": "UEFA Conference League", "EFLCUP": "EFL Cup", "FACUP": "FA Cup",
    "DFBPOKAL": "DFB Pokal", "COPPAITALIA": "Coppa Italia", "TACAPORT": "Taça de Portugal",
    "KNVBCUP": "KNVB Cup", "SCOCUP": "Scottish Cup", "LEAGUESCUP": "Leagues Cup",
    "USOPENCUP": "US Open Cup", "CONMEBOLLIB": "Copa Libertadores",
    "CONMEBOLSUD": "Copa Sudamericana", "AFCCL": "AFC Champions League",
    # Added 2026-09-21 for the cup mismatch rule: the two cups built on top-flight clubs
    # visiting sides several divisions down. Both list over-1.5 and match-winner markets.
    "COPADELREY": "Copa del Rey", "COUPEDEFRANCE": "Coupe de France",
}
INTL_FRAGS = {"UEFANL": "UEFA Nations League", "INTLFRIENDLY": "International Friendly"}
SCOPES = (("", BTTS_LEAGUES, "league"), ("_cup", CUP_FRAGS, "cup"), ("_intl", INTL_FRAGS, "intl"))
SCOPE_LABEL = {"_cup": "Cups", "_intl": "Internationals"}
# The league pair's scope word, shown only beside a rule that also has a cup or an
# internationals twin: "Team scores 1+ form rule · Clubs". A rule with one scope keeps
# its plain name. Display only; ids, ledger keys and pair keys never carry it.
CLUB_SCOPE_LABEL = "Clubs"


def scope_of(sport):
    """'_cup' / '_intl' for a soccer form twin, '' for the league pair and everything else."""
    return next((x for x in SCOPE_LABEL if str(sport or "").endswith(x)), "")


def rule_scopes(source):
    """The scopes a source is registered on, live and retired. One entry means no twin."""
    meta = SOURCES.get(source) or {}
    sports = list(meta.get("sports") or []) + list((meta.get("retired_sports") or {}).keys())
    return {scope_of(s) for s in sports}


def scoped_rule(source, sport=None):
    """A rule's display name, carrying its scope whenever the name is shared across scopes.

    'Team scores 1+ form rule · Clubs' for the league pair of a rule that also has a
    cup or an internationals twin, '· Cups' and '· Internationals' for the twins, and
    the plain name for a rule registered on one scope only. Two Production rules used
    to print as one name, so a settled lead could not say which rule it came from.
    The registered label, the source id, the ledger and the pair keys are untouched:
    this is the name a page prints, nothing a join reads. An unknown source, or a
    call without the sport, is the plain name.
    """
    import lane_names
    unique = lane_names.display(source)              # one name per lane version, the same on every page (2026-11-29)
    if unique:
        return unique
    meta = SOURCES.get(source)
    if not meta:
        return OWN_LEDGER_LABELS.get(source, str(source or ""))
    name = str(meta.get("label") or source).split(" (")[0].strip()
    if sport is None or len(rule_scopes(source)) < 2:
        return name
    return f"{name} · {SCOPE_LABEL.get(scope_of(sport), CLUB_SCOPE_LABEL)}"
SCOPE_NOTE = {
    "_cup": ("CUPS PAIR — the same rule applied only to cup ties ({}). Form is every competitive "
             "game (league and cup, lower tiers included), 90-minute results only. A separate "
             "record from the league rule; not in Production."),
    "_intl": ("INTERNATIONALS PAIR — the same rule applied only to national teams ({}). Form is a "
              "national team's internationals over two years, friendlies included, 90-minute "
              "results only. A separate record from the league rule. Team scores 1+ and the "
              "over-1.5 top-2 mismatches are in Production; every other internationals pair is not."),
}
BTTS_SPORTS = ("soccer_btts", "soccer_btts_cup", "soccer_btts_intl")


# Leagues only an own-ledger Production rule publishes in (soccer_rules_production, 2026-10-21):
# Argentina's KXARGPREMDIVTOTAL rows carry ESPN's "Liga Profesional", tied to their ESPN fixture
# by sa_o15's exact matcher before they were logged.
# 2026-11-06, with u35_low_scoring|soccer_u35_cup: the Cups scope's competitions (CUP_FRAGS) too. Its first two bets were an EFL Cup and a DFB
# Pokal tie, which no feed league named, so a Cups lead would never have been published. Only a pair put in Production by hand publishes.
FEED_EXTRA_LEAGUES = {"Liga Profesional", "AFCON Qualifying"} | set(CUP_FRAGS.values())
# Display names for Production pairs that run on their own ledgers, not in SOURCES (Econ Daily,
# Trump mentions, the soccer label rules): a page or a lead names them by these.
OWN_LEDGER_LABELS = {
    "mentions_rate": "Trump mentions",
    "sr_a7": "UCL either team O+D− · over 3.5",
    "sr_a6": "EPL O−D− v an O+ opponent · under 2.5",
    "sr_d3": "O−D− v O+D− · both teams to score",
    "sa_o15_arg": "Argentina over 1.5",
    "nba_tt_value_24h": "NBA team total value · 24h before tip",
    "nba_tt_value_1h": "NBA team total value · 1h before tip",
    "st_t1": "O+D− v O+D− · team 2+ goals",
    "sr_c1": "MLS O+D− v O+D+ · over 3.5",
    "sr_c3": "Serie A O+D− v O+D+ · over 2.5",
    "sr_c4": "Serie A O−D− v O+D− · over 2.5",
    "sr_a2": "Bundesliga O+D− v O+D− · over 3.5",
    "sr_a3": "La Liga O−D− v O−D+ · under 3.5",
    "st_t5": "O+D− v O+D+ · team 2+ goals",
    "st_t4": "O+D− v O−D+ · team 2+ goals",
    "st_t7": "O+D+ v O+D+ · team 3+ goals · NO",
    "o35_cheap_no_wave": "Over 3.5 cheap NO (live)",
    "top5_goalless_dip_live": "Top-5 goalless dip (live)",
    "arg_goalless_dip_live": "Argentina goalless dip (live)",
    "challenger_won_here": "Challenger underdog who has won here (live)",
    "gas_week_cheap_no": "AAA gas weekly cheap NO (live)",
    "st_t1h": "T1 matches · home team 2+ goals",
    "afq_dog_score": "African qualifiers · underdog to score",
    "afq_btts": "African qualifiers · both teams to score",
    "st_t1m": "T1 matches · match over 3.5 goals",
    "nba_winmargin_live": "Win margin YES split (v2)",
    "nba_wm_nofade": "Win margin NO fade (v2)",
    "nba_winmargin_v3": "Win margin YES split (v3)",
    "nba_wm_nofade_v3": "Win margin NO fade (v3)",
    "nba_winmargin_v4": "Win margin YES split (v4)",
    "nba_wm_nofade_v4": "Win margin NO fade (v4)",
}
import nba_qlines_production as _NQP  # the lane id and name live there, once
OWN_LEDGER_LABELS[_NQP.LANE] = _NQP.NAME
import nba_qlines_1h_production as _N1H
OWN_LEDGER_LABELS[_N1H.LANE] = _N1H.NAME
import nba_qlines_2h_under_production as _N2U
OWN_LEDGER_LABELS[_N2U.LANE] = _N2U.NAME
import nba_qlines_2h_under_cushion_production as _N2UC
OWN_LEDGER_LABELS[_N2UC.LANE] = _N2UC.NAME
import nba_qlines_2h_under_value_production as _N2UV
OWN_LEDGER_LABELS[_N2UV.LANE] = _N2UV.NAME
import nba_qlines_2h_over_value_production as _N2OV
OWN_LEDGER_LABELS[_N2OV.LANE] = _N2OV.NAME
import nba_qlines_fade_4q_production as _NF4
OWN_LEDGER_LABELS[_NF4.LANE] = _NF4.NAME
import nba_qlines_fade_1q_value_production as _NF1
OWN_LEDGER_LABELS[_NF1.LANE] = _NF1.NAME
import nba_spotter_reb_production as _NSR
OWN_LEDGER_LABELS[_NSR.LANE] = _NSR.NAME
import btts_arg_production as _BAP
OWN_LEDGER_LABELS[_BAP.LANE] = _BAP.NAME
ID_LABELS = {_NQP.LANE: _NQP.ID_LABEL, _N1H.LANE: _N1H.ID_LABEL, _N2U.LANE: _N2U.ID_LABEL, _N2UC.LANE: _N2UC.ID_LABEL, _N2UV.LANE: _N2UV.ID_LABEL, _N2OV.LANE: _N2OV.ID_LABEL, _NF4.LANE: _NF4.ID_LABEL, _NF1.LANE: _NF1.ID_LABEL, _NSR.LANE: _NSR.ID_LABEL, _BAP.LANE: _BAP.ID_LABEL}     # the label inside a lead's id where it differs from the display name (the follower keys orders on the id)


# The sport word a Production pair on its own ledger shows where S.SPORTS has no domain for it.
OWN_LEDGER_SPORTS = {"nba_tt": "NBA team totals", "nba_wm": "NBA win margin", "nba_2h": "NBA 2nd half total", "nba_1h": "NBA 1st half total", "nba_2hu": "NBA 2nd half total", "nba_4qu": "NBA 4th quarter total", "nba_1qu": "NBA 1st quarter total", "nba_reb": "NBA player rebounds"}


def feed_binary_leagues():
    """The leagues a Kalshi yes/no row (goals, BTTS, corners) may name for the feed: the
    GAME map's and the BTTS board's, plus FEED_EXTRA_LEAGUES. Read at call time: both maps
    are defined below."""
    return set(KALSHI_GAME_LEAGUES.values()) | set(BTTS_LEAGUES.values()) | FEED_EXTRA_LEAGUES

BTTS_FORM_WINDOW = 10
BTTS_FORM_MIN = 7


def _espn_fixtures():
    try:
        import streaks_fetch
        return streaks_fetch.load_or_fetch()["fixtures"]
    except Exception:
        return []


def fetch_kalshi_btts(horizon_days=4, fixtures=None, now=None, stats=None, events_by_series=None, scope=""):
    """Kalshi soccer BTTS markets as yes/no universe rows, each tied to its ESPN fixture.

    A row is kept only when the Kalshi event (home first) matches an upcoming ESPN fixture
    within 3 days: that fixture gives the real kickoff (Kalshi publishes none) and the club
    names the form rule looks up. Side a = Yes, side b = No, each at its own ask, tradeable
    only while that side's book is tight. Settled by resolve_kalshi_market."""
    now = now or datetime.now(timezone.utc)
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    upcoming = []
    for f in fixtures:
        if f.get("played") or not f.get("kickoff"):
            continue
        try:
            ko = datetime.fromisoformat(str(f["kickoff"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now < ko <= now + timedelta(days=horizon_days):
            upcoming.append((ko, f))
    rows, listed = [], 0
    _sfx, frags, comp = next(x for x in SCOPES if x[0] == scope)
    upcoming = [(ko, f) for ko, f in upcoming if f.get("comp", "league") == comp]
    for frag, league in frags.items():
        series = f"KX{frag}BTTS"
        if events_by_series is not None:
            events = events_by_series.get(series, [])
        else:
            try:
                events = (_get(f"https://api.elections.kalshi.com/trade-api/v2/events?series_ticker={series}"
                               f"&status=open&limit=200&with_nested_markets=true", tries=2, timeout=30)
                          or {}).get("events") or []
            except RuntimeError:
                continue
        for ev in events:
            title = str(ev.get("title") or "").split(":")[0]
            parts = [p.strip() for p in title.replace(" vs. ", " vs ").split(" vs ")]
            m = next((x for x in ev.get("markets") or [] if str(x.get("ticker", "")).endswith("-BTTS")), None)
            if len(parts) != 2 or not m or str(m.get("status", "")).lower() not in ("active", "open"):
                continue
            listed += 1
            best = None
            for ko, f in upcoming:
                score, flip = pair_match(parts[0], parts[1], f["home"], f["away"], sport="soccer")
                if score > 0 and not flip and (best is None or score > best[0]):
                    best = (score, ko, f)
            if not best:
                continue
            _s, ko, f = best
            ya, yb, na, nb = (_num(m.get("yes_ask_dollars")), _num(m.get("yes_bid_dollars")),
                              _num(m.get("no_ask_dollars")), _num(m.get("no_bid_dollars")))
            if ya is None or na is None:
                continue
            tight = lambda bid, ask: bool(bid is not None and ask is not None and bid > 0
                                          and ask < 1 and ask - bid <= KALSHI_MAX_SPREAD)
            tradeable = {"a": tight(yb, ya), "b": tight(nb, na)}
            rows.append(dict(
                sport="soccer_btts" + scope, venue="kalshi_binary", market_id=m["ticker"], comp=comp,
                label=f"{f['home']} v {f['away']}: both teams to score",
                side_a="Yes", side_b="No", price_a=ya, price_b=na, price_draw=None,
                mid_a=round((ya + (yb if yb is not None else ya)) / 2, 4),
                tradeable=tradeable, untraded=not any(tradeable.values()),
                start=ko.isoformat(), date=ko.strftime("%Y-%m-%d"), volume=0.0,
                start_source="espn", league=league, espn_home=f["home"], espn_away=f["away"],
                url=f"https://kalshi.com/markets/{series.lower()}", **_kalshi_ids(m)))
    rows.sort(key=lambda r: r["start"])
    if stats is not None:
        stats["listed"] = listed
        stats["priced"] = sum(1 for r in rows if not r["untraded"])
    return rows


def btts_form(fixtures, team, before, window=BTTS_FORM_WINDOW):
    """(both-teams-scored count, games) over `team`'s last `window` competitive games that
    kicked off strictly before `before`. ESPN results only."""
    games = []
    for f in fixtures:
        if (not f.get("played") or f.get("home_goals") is None or not f.get("competitive", True)
                or team not in (f.get("home"), f.get("away")) or not f.get("kickoff")):
            continue
        try:
            ko = datetime.fromisoformat(str(f["kickoff"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if ko < before:
            games.append((ko, f["home_goals"] > 0 and f["away_goals"] > 0))
    games.sort()
    last = [b for _k, b in games[-window:]]
    return sum(last), len(last)


def fetch_btts_market(sport, universe=None):
    """The Kalshi BTTS midpoint on every listed match — never a bet (edge 0 by construction)."""
    rows = (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
    return [dict(market_id=r["market_id"], prob_a=r.get("mid_a", r["price_a"])) for r in rows]


def fetch_btts_form_l10(sport, universe=None, fixtures=None):
    """The pre-registered rule: back Yes where BOTH teams are 7+ of their last 10."""
    rows = (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    out = []
    for r in rows:
        try:
            ko = datetime.fromisoformat(str(r["start"]))
        except (KeyError, ValueError):
            continue
        hb, hn = btts_form(fixtures, r.get("espn_home"), ko)
        ab, an = btts_form(fixtures, r.get("espn_away"), ko)
        if hn >= BTTS_FORM_WINDOW and an >= BTTS_FORM_WINDOW and hb >= BTTS_FORM_MIN and ab >= BTTS_FORM_MIN:
            out.append(dict(market_id=r["market_id"], pick="a"))
    return out


# ---------------------------------------------------------------------------
# Soccer goals markets on Kalshi (2026-09-14): over 1.5, a side to score 1+, a side to score 2+
# ---------------------------------------------------------------------------
# Three domains, one per market, so each rule is judged against the population of ITS OWN
# market (backing Yes on every listed match) and never pooled with another line.
#   soccer_o15    KX{LEAGUE}TOTAL      "Over 1.5 goals scored"
#   soccer_team1  KX{LEAGUE}TEAMTOTAL  "{Team} over 0.5 goals"   (one row per side)
#   soccer_team2  KX{LEAGUE}TEAMTOTAL  "{Team} over 1.5 goals"
# Kalshi lists no team totals for the Eredivisie or Primeira Liga (checked 2026-09-14); those
# fixtures simply produce no team rows.
NHL_SPORTS = ("nhl_rest", "nhl_pl")
GOALS_BASE = ("soccer_o15", "soccer_o25", "soccer_team1", "soccer_team2", "soccer_u35", "soccer_p05")
GOALS_SPORTS = GOALS_BASE + tuple(b + x for x in ("_cup", "_intl") for b in GOALS_BASE)

# The three rules found in the ESPN research of 2026-09-13 (530 matches, cutoffs fixed before
# the run). Every count is over COMPETITIVE games that kicked off strictly before the match,
# and each team must have GOALS_MIN_GAMES of them. Nothing here is tuned after that run.
GOALS_MIN_GAMES = 10
O15_WINDOW, O15_MIN = 10, 9            # both teams' games went over 1.5 in 9+ of the last 10
TEAM1_WINDOW = 5                       # side scored in 5/5, opponent conceded in 5/5
TEAM2_WINDOW, TEAM2_MIN = 10, 7        # side scored 2+ in 7+/10, opponent conceded 2+ in 7+/10


def _upcoming_espn(fixtures, now, horizon_days):
    out = []
    for f in fixtures:
        if f.get("played") or not f.get("kickoff"):
            continue
        try:
            ko = datetime.fromisoformat(str(f["kickoff"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now < ko <= now + timedelta(days=horizon_days):
            out.append((ko, f))
    return out


def _kalshi_open_events(series, events_by_series=None):
    if events_by_series is not None:
        return events_by_series.get(series, [])
    try:
        return (_get(f"https://api.elections.kalshi.com/trade-api/v2/events?series_ticker={series}"
                     f"&status=open&limit=200&with_nested_markets=true", tries=2, timeout=30)
                or {}).get("events") or []
    except RuntimeError:
        return []


def _espn_fixture_for(ev, upcoming):
    """The upcoming ESPN fixture a Kalshi soccer event ("Home vs Away: ...") is about, or None."""
    title = str(ev.get("title") or "").split(":")[0]
    parts = [p.strip() for p in title.replace(" vs. ", " vs ").split(" vs ")]
    if len(parts) != 2:
        return None
    best = None
    for ko, f in upcoming:
        score, flip = pair_match(parts[0], parts[1], f["home"], f["away"], sport="soccer")
        if score > 0 and not flip and (best is None or score > best[0]):
            best = (score, ko, f)
    return best[1:] if best else None


def _kalshi_ids(m):
    """A yes/no market's own names, kept so a lead can name the contract exactly.

    `kalshi_title` is Kalshi's yes_sub_title ("Over 3.5 goals scored", "Bologna over 1.5
    goals", "Santander: 6+") and `event` its event ticker. The row's label is in ESPN's
    names, which are what the rules read; these are what the exchange reads.
    """
    out = {}
    if m.get("yes_sub_title"):
        out["kalshi_title"] = str(m["yes_sub_title"])
    if m.get("event_ticker"):
        out["event"] = str(m["event_ticker"])
    return out


def _yes_no_row(m, sport, label, ko, f, league, series, **extra):
    """One Kalshi yes/no market as a universe row (side a = Yes, side b = No), or None."""
    ya, yb, na, nb = (_num(m.get("yes_ask_dollars")), _num(m.get("yes_bid_dollars")),
                      _num(m.get("no_ask_dollars")), _num(m.get("no_bid_dollars")))
    if ya is None or na is None:
        return None
    tight = lambda bid, ask: bool(bid is not None and ask is not None and bid > 0
                                  and ask < 1 and ask - bid <= KALSHI_MAX_SPREAD)
    tradeable = {"a": tight(yb, ya), "b": tight(nb, na)}
    return dict(
        sport=sport, venue="kalshi_binary", market_id=m["ticker"], label=label,
        side_a="Yes", side_b="No", price_a=ya, price_b=na, price_draw=None,
        mid_a=round((ya + (yb if yb is not None else ya)) / 2, 4),
        tradeable=tradeable, untraded=not any(tradeable.values()),
        start=ko.isoformat(), date=ko.strftime("%Y-%m-%d"), volume=0.0,
        start_source="espn", league=league, espn_home=f["home"], espn_away=f["away"],
        url=f"https://kalshi.com/markets/{series.lower()}", **_kalshi_ids(m), **extra)


def fetch_kalshi_goals(horizon_days=4, fixtures=None, now=None, stats=None, events_by_series=None):
    """{sport: rows} for the three goals domains, each row tied to its ESPN fixture (the real
    kickoff and the club names the rules look up). Settled by resolve_kalshi_market."""
    now = now or datetime.now(timezone.utc)
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    upcoming = _upcoming_espn(fixtures, now, horizon_days)
    out = {s: [] for s in GOALS_SPORTS}
    listed = 0
    for sfx, frags, comp in SCOPES:
        # A league series is matched only to league fixtures, a cup series to cup ties, an
        # international one to internationals: two clubs can meet in the league and the cup
        # within days, and the market must land on the right match.
        up = [(ko, f) for ko, f in upcoming if f.get("comp", "league") == comp]
        for frag, league in frags.items():
            series = f"KX{frag}TOTAL"
            for ev in _kalshi_open_events(series, events_by_series):
                hit = _espn_fixture_for(ev, up)
                # soccer_u35 is the Over 3.5 market itself: side a = Yes (over), side b = No (under),
                # and soccer_o25 is the Over 2.5 market the same way. Kalshi lists 0.5 through 5.5 on
                # every TOTAL event; 2.5 is added (2026-09-22) because it is the line Pinnacle quotes
                # as its main total, so it is the only one the two venues can be compared on without
                # paying for alternate lines — and it is where a match is least decided in advance.
                for line, sport in (("over 1.5", "soccer_o15" + sfx), ("over 2.5", "soccer_o25" + sfx),
                                    ("over 3.5", "soccer_u35" + sfx)):
                    m = next((x for x in ev.get("markets") or []
                              if line in str(x.get("yes_sub_title") or "").lower()
                              and str(x.get("status", "")).lower() in ("active", "open")), None)
                    if not m:
                        continue
                    listed += 1
                    row = hit and _yes_no_row(m, sport, f"{hit[1]['home']} v {hit[1]['away']}: {line} goals",
                                              hit[0], hit[1], league, series, comp=comp)
                    if row:
                        out[sport].append(row)
            # soccer_p05: each side's win market on the GAME event. Side a = Yes (that side wins),
            # side b = No — the OTHER team does not lose, i.e. the other team +0.5. The row's
            # `team` is that other team (the +0.5 side), `opponent` the market's own side.
            series = f"KX{frag}GAME"
            for ev in _kalshi_open_events(series, events_by_series):
                hit = _espn_fixture_for(ev, up)
                for m in ev.get("markets") or []:
                    if _kalshi_is_tie(m) or str(m.get("status", "")).lower() not in ("active", "open"):
                        continue
                    listed += 1
                    if not hit:
                        continue
                    ko, f = hit
                    who = str(m.get("yes_sub_title") or "")
                    sh, sa = _score(who, f["home"], "soccer"), _score(who, f["away"], "soccer")
                    if max(sh, sa) < 0.5 or sh == sa:
                        continue
                    winner, other = (f["home"], f["away"]) if sh > sa else (f["away"], f["home"])
                    row = _yes_no_row(m, "soccer_p05" + sfx, f"{f['home']} v {f['away']}: {winner} to win (No = {other} +0.5)",
                                      ko, f, league, series, team=other, opponent=winner, comp=comp)
                    if row:
                        out["soccer_p05" + sfx].append(row)
            series = f"KX{frag}TEAMTOTAL"
            for ev in _kalshi_open_events(series, events_by_series):
                hit = _espn_fixture_for(ev, up)
                for m in ev.get("markets") or []:
                    sub = str(m.get("yes_sub_title") or "")
                    line = sub.lower().rsplit(" over ", 1)
                    if len(line) != 2 or str(m.get("status", "")).lower() not in ("active", "open"):
                        continue
                    sport = {"0.5 goals": "soccer_team1" + sfx, "1.5 goals": "soccer_team2" + sfx}.get(line[1].strip())
                    if not sport:
                        continue
                    listed += 1
                    if not hit:
                        continue
                    ko, f = hit
                    who = sub[:len(line[0])]
                    sh, sa = _score(who, f["home"], "soccer"), _score(who, f["away"], "soccer")
                    if max(sh, sa) < 0.5 or sh == sa:
                        continue                          # cannot tell which side the market is about
                    team, opp = (f["home"], f["away"]) if sh > sa else (f["away"], f["home"])
                    n = 1 if sport.startswith("soccer_team1") else 2
                    row = _yes_no_row(m, sport, f"{f['home']} v {f['away']}: {team} to score {n}+",
                                      ko, f, league, series, team=team, opponent=opp, comp=comp)
                    if row:
                        out[sport].append(row)
    for rows in out.values():
        rows.sort(key=lambda r: r["start"])
    if stats is not None:
        stats["listed"] = listed
        stats["priced"] = sum(1 for rows in out.values() for r in rows if not r["untraded"])
    return out


def team_form(fixtures, team, before, pred, window, league=None):
    """(games where pred(goals_for, goals_against) held, games) over `team`'s last `window`
    competitive games that kicked off strictly before `before`, plus the total available.
    `league`: count only games in that competition (HOF's way of counting form)."""
    games = []
    for f in fixtures:
        if (not f.get("played") or f.get("home_goals") is None or not f.get("competitive", True)
                or team not in (f.get("home"), f.get("away")) or not f.get("kickoff")
                or (league is not None and f.get("league") != league)):
            continue
        try:
            ko = datetime.fromisoformat(str(f["kickoff"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if ko < before:
            gf, ga = ((f["home_goals"], f["away_goals"]) if f["home"] == team
                      else (f["away_goals"], f["home_goals"]))
            games.append((ko, gf, ga))
    games.sort()
    last = games[-window:]
    return sum(1 for _k, gf, ga in last if pred(gf, ga)), len(last), len(games)


def _rule_rows(sport, universe):
    rows = (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
    for r in rows:
        try:
            yield r, datetime.fromisoformat(str(r["start"]))
        except (KeyError, ValueError):
            continue


FAV_BAND = (0.75, 0.90)
# Narrowed for TENNIS on 2026-09-23, and for tennis only. Over 446 settled bets the whole
# 0.75-0.90 band was +2.63% after fees at z +1.68, but split by price the edge was not spread
# across it: 0.75-0.80 ran +5.5% (149 won v 139.1 priced, z +1.75) on 181 bets, while
# 0.80-0.85 and 0.85-0.90 were +0.6% and +0.8% on 265 bets between them -- flat, and inside
# the noise. That is the opposite of the favourite-longshot story the rule was built on,
# which predicts the bias grows as the price shortens.
#
# The narrowing was found in that record, so it is NOT a result: it is a new claim, fitted to
# the data it came from, and the only way to learn anything from it is to start again. The
# pair is therefore taken out of Production and its clock reset, so nothing it did on the
# wide band counts toward the narrow one. MMA keeps the full band -- its record is four bets
# and there is nothing in it to narrow on.
# NARROWED AGAIN 2026-09-24, from 0.75-0.80. The 0.75-0.77 slice was the whole problem: on
# 220 settled bets in the old band it returned -1.03% on its own (74.7% hit against a 75.5c
# average ask) while 0.77-0.81 returned +9.83% (86.2%, z +2.36) and was the ONLY slice
# positive in both halves of the record -- +11.8% then +7.8%, where 0.75-0.77 went -8.3% then
# +7.0% and every band above 0.81 flipped sign.
#
# Said plainly, because it is the weak part: that band was chosen after looking at five of
# them, and the two "halves" are the same eleven days and largely the same tournaments. It is
# a defensible narrowing, not a proven one, which is why it resets the clock exactly as the
# last one did. A 0.77-0.81 record is not a 0.75-0.80 record and counting them together would
# hide both.
BAND_BY_SPORT = {"tennis": (0.77, 0.81)}

# ---- Phase 2: the tier travels with the row ------------------------------------------------
# Every tennis market id already says which tour it belongs to -- Polymarket US slugs read
# "aec-{tier}-{players}-{date}" and Kalshi's read "KX{TOUR}MATCH-..." -- but nothing carried
# it onto the quote, so the record could not be split by tour without re-parsing ids after the
# fact. Stamped here so it accumulates from today.
#
# The shallow-field hypothesis was the reason the tier was stamped, and it is not the
# rule. A favourite in a shallower field was supposed to beat the same price in a deeper
# one. That does not survive UTR, the shallowest field in the set, and TENNIS_FAV_KEEP
# does not claim it. The keep set is the tours chosen by looking at the record already
# on file; the note on tennis_fav_band_3h says the clock starts over because of that.
TENNIS_TIERS = {"atp": "ATP", "wta": "WTA", "atpch": "ATP Challenger", "atpcq": "ATP Ch. Qual",
                "itfme": "ITF Men", "itfwo": "ITF Women", "atpdb": "ATP Doubles",
                "wtadb": "WTA Doubles", "utr": "UTR"}
_KALSHI_TENNIS_TIER = (("KXATPCHALLENGERMATCH", "atpch"), ("KXATPMATCH", "atp"),
                       ("KXWTAMATCH", "wta"), ("KXITFMATCH", "itfme"))


def tennis_tier(market_id):
    """The tour a tennis market belongs to, read off its id, or None.

    Longest Kalshi prefix first: "KXATPCHALLENGERMATCH" also starts with neither "KXATPMATCH"
    nor "KXWTAMATCH", but an id scheme that gains a shorter overlapping prefix later would
    silently mis-tier every Challenger, so the order is fixed here rather than left to chance.
    """
    m = str(market_id or "")
    if m.startswith("aec-"):
        t = (m.split("-") + ["", ""])[1].lower()
        return t if t in TENNIS_TIERS else None
    for pre, tier in _KALSHI_TENNIS_TIER:
        if m.startswith(pre):
            return tier
    return None


# Favourite-band selection from 2026-10-02. Membership is the tier tennis_tier
# returns, never a prefix of the id: ATP does not keep ATP Doubles, the
# Challenger, or Challenger qualifying. The tours were chosen by looking at the
# record already on file. The tennis_fav_band_3h note says what that does and
# does not mean.
#
# TENNIS_FAV_KEEP_SINCE is the moment the filter REACHED MAIN, not the moment it
# was written. It was first set to 05:00, which was 11.5h too early: the commits
# were authored 05:31-07:14 but sat on a branch, and the narrowed selection only
# ran from the 16:34 merge. Two bets logged in that gap -- an ATP win at 12:05 and
# a UTR loss at 15:47 -- were on kept tours and so passed the tour filter, but the
# OLD unnarrowed rule had chosen them. They opened the fresh record at -35.9%
# before the new rule had placed anything of its own. A reset has to begin where
# the behaviour changed, or the first thing the new record shows is the old rule.
TENNIS_FAV_KEEP = frozenset({"atp", "wtadb", "utr"})
TENNIS_FAV_KEEP_SINCE = "2026-10-02T16:34:37+00:00"

# TWO INSTANTS, deliberately separate, because conflating them moved the evidence.
#   TENNIS_FAV_KEEP_SINCE     when the narrowed rule STARTED RUNNING (the merge).
#                             The lane's record restarts here.
#   TENNIS_FAV_EVIDENCE_BEFORE  the record that was LOOKED AT when the tours were
#                             chosen. A fixed historical fact: 648 contests, ATP
#                             +6.35, kept-set z +2.76, the figures the note quotes.
# They were one constant at first, so moving the reset forward silently dragged 14
# more contests into the "looked-at" record and every quoted figure drifted. The
# evidence cannot move when the reset is corrected; it is what was on the table.
TENNIS_FAV_EVIDENCE_BEFORE = "2026-10-02T05:00:00+00:00"


def tennis_fav_kept(market_id):
    """True only when tennis_tier(market_id) is a member of TENNIS_FAV_KEEP."""
    return tennis_tier(market_id) in TENNIS_FAV_KEEP


def _calendar_day(value):
    """YYYY-MM-DD as a date, or None when it cannot be read."""
    if value is None or value == "":
        return None
    text = str(value)[:10]
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None


def _tour_days_ok(left, right, slack=1):
    """True when both dates read and are at most `slack` days apart.

    The slack is the one the venue dedupe uses. A missing date is not a
    match: a shared given name must not confirm a tour across a gap.
    """
    a, b = _calendar_day(left), _calendar_day(right)
    if a is None or b is None:
        return False
    return abs((a - b).days) <= slack


def _listing_day(market_id, fallback=None):
    """The Kalshi ticker date, or the row's own date when the ticker has none."""
    listed = kalshi_date(market_id, fallback)
    return listed or None


def _kalshi_tour_listings(rows):
    """(tier, side_a, side_b, date) for Kalshi ATP and Challenger rows.

    The series is the tour. KXATPCHALLENGERMATCH is checked as its own prefix
    so it cannot be read as ATP. The date is the ticker date.
    """
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        mid = str(r.get("market_id") or "")
        if mid.startswith("KXATPCHALLENGERMATCH"):
            tier = "atpch"
        elif mid.startswith("KXATPMATCH"):
            tier = "atp"
        else:
            continue
        a, b = r.get("side_a"), r.get("side_b")
        if a and b:
            out.append((tier, a, b, _listing_day(mid, r.get("date") or r.get("start"))))
    return out


# Open markets in these two series are the tour book. Read from the cache
# fetch_kalshi_venue already filled. Do not call _kalshi_open here: that
# would be another request, and a 429 would then look like an empty tour.
_TOUR_SERIES = (("KXATPMATCH", "atp"), ("KXATPCHALLENGERMATCH", "atpch"))


def _open_tour_listings():
    """(tier, side_a, side_b, date) from the last good open ATP and Challenger book.

    The good book is the open markets from before the start-estimate filter.
    Kalshi's estimate runs early, so a market can leave the venue list while
    it is still the right tour. A failed or empty fetch is not a book. This
    only reads the per-run cache. It does not fetch.
    """
    out = []
    for series, tier in _TOUR_SERIES:
        markets = _kalshi_tour_good.get(series)
        if not markets:
            continue
        events = {}
        for m in markets:
            if not isinstance(m, dict) or not m.get("event_ticker"):
                continue
            events.setdefault(m.get("event_ticker"), []).append(m)
        for et, ms in events.items():
            sides = kalshi_sides(et, ms)
            by_side = {sides[_kalshi_code(m)]: m for m in ms if _kalshi_code(m) in sides}
            a, b = by_side.get("a"), by_side.get("b")
            if not a or not b:
                continue
            na, nb = _kalshi_name(a), _kalshi_name(b)
            if not na or not nb:
                continue
            out.append((tier, na, nb, _listing_day(et)))
    return out


# Particles and generational suffixes are not a surname. "de" is already in
# STOP; the rest are here so "del Potro" and "Farah Jr" still share a surname
# with the short form. A given name is not.
_SURNAME_PARTICLES = frozenset({
    "de", "del", "della", "di", "da", "dos", "das", "du",
    "van", "von", "der", "den", "la", "le", "st", "saint",
})
_SURNAME_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv"})


def _person_words(name):
    """Significant words of one player, in order. Particles and suffixes drop."""
    text = _name_text(name).replace("-", " ")
    words = []
    for w in re.sub(r"[^a-z0-9 ]", " ", text).split():
        if len(w) <= 1 or w in STOP or w in _SURNAME_PARTICLES or w in _SURNAME_SUFFIXES:
            continue
        words.append(w)
    return words


def _surnames(name):
    """Surname tokens: the last significant word, plus a hyphenated last word intact.

    "Auger-Aliassime" contributes both "aliassime" and "augeraliassime", so a
    feed that writes the hyphen as a space still shares the surname. An empty
    name has none, and no surname is not a match.
    """
    words = _person_words(name)
    if not words:
        return frozenset()
    out = {words[-1]}
    raw = _name_text(name).split()
    while raw and re.sub(r"[^a-z0-9]", "", raw[-1]) in _SURNAME_SUFFIXES:
        raw.pop()
    if raw:
        intact = re.sub(r"[^a-z0-9]", "", raw[-1].replace("-", ""))
        if len(intact) > 1:
            out.add(intact)
    return frozenset(out)


def _surname_match(left, right):
    """True when these two strings name one player at surname level.

    The surnames have to agree. A shared given name is not a match: "Alex
    Molcan" and "Alex de Minaur" share a token and are different players.
    Surname-first writing ("Fils Arthur") still matches, because each side's
    surname occurs in the other's words. A missing surname does not match.
    """
    sl, sr = _surnames(left), _surnames(right)
    if not sl or not sr:
        return False
    if sl & sr:
        return True
    wl, wr = set(_person_words(left)), set(_person_words(right))
    return bool(sl & wr) and bool(sr & wl)


def _tour_pair_match(a1, a2, b1, b2):
    """True when both players match, either order. One shared surname is not enough."""
    if _surname_match(a1, b1) and _surname_match(a2, b2):
        return True
    if _surname_match(a1, b2) and _surname_match(a2, b1):
        return True
    return False


def match_pm_atp_tour(side_a, side_b, listings, on=None):
    """'atp', 'atpch', or None for one Polymarket US atp-league match.

    None is unknown: no listing named both players on a date within a day,
    or ATP and Challenger both did. Unknown is not ATP. Both players have to
    match at surname level. One shared given name is not a listing. `on` is
    the Polymarket row's date. A listing with no date, or more than a day
    away, does not count.
    """
    hits = set()
    for item in listings or []:
        tier, a, b = item[0], item[1], item[2]
        listed = item[3] if len(item) > 3 else None
        if not _tour_days_ok(on, listed):
            continue
        if _tour_pair_match(side_a, side_b, a, b):
            hits.add(tier)
    if hits == {"atp"}:
        return "atp"
    if hits == {"atpch"}:
        return "atpch"
    return None


def _pm_match_day(row):
    """The date the cross-match compares. The row's date, else its start."""
    return row.get("date") or day(row.get("start"))


def apply_pm_atp_tours(rows, listings_rows):
    """Stamp `tour` on Polymarket US rows that came from the atp league.

    The league slug is not the tour: Challenger matches are filed there too.
    Listings are the Kalshi rows passed in, plus the last good open ATP and
    Challenger book in this run's cache. That book is what remains after the
    start-estimate filter has dropped a row, and it is used only to confirm
    a tour. A failed or empty series fetch is not a listing: it does not
    say Challenger, and it does not say the players are absent. With no good
    book the tour is unknown, and unknown is not ATP. A row already stamped,
    including 'unknown', is left as it is, so a later pass over a deduped
    universe cannot wipe a Kalshi cross-match.
    """
    # 'failed' or 'empty' means the ATP series itself was asked and did not
    # return a book. A Challenger 429 or an empty Challenger body is not that:
    # the ATP book still confirms the matches it names, and a match it does
    # not name stays unknown. A last good ATP book keeps the status at 'ok'.
    blocked = kalshi_tour_fetch() in ("failed", "empty")
    listings = [] if blocked else (
        _kalshi_tour_listings(listings_rows) + _open_tour_listings())
    for r in rows or []:
        if not isinstance(r, dict) or r.get("pm_league") != "atp":
            continue
        if r.get("tour") in TENNIS_TIERS or r.get("tour") == "unknown":
            continue
        if blocked:
            r["tour"] = "unknown"
            continue
        tour = match_pm_atp_tour(r.get("side_a"), r.get("side_b"), listings,
                                 on=_pm_match_day(r))
        r["tour"] = tour if tour else "unknown"


def tennis_row_kept(row):
    """True when this universe row is on a tour the favourite band keeps.

    A Polymarket US row from the atp league is kept only when the cross-match
    resolved it as ATP. Challenger and unknown are not kept. Every other id
    uses tennis_tier, so a Kalshi series and a WTA Doubles or UTR slug are
    unchanged.
    """
    if isinstance(row, dict) and row.get("pm_league") == "atp":
        return row.get("tour") in TENNIS_FAV_KEEP
    mid = row.get("market_id") if isinstance(row, dict) else row
    return tennis_fav_kept(mid)


def tennis_logged_tier(row, market_id):
    """The tour to stamp on a new quote.

    An atp-league Polymarket row keeps the resolved tour, or nothing when
    that tour is unknown. The slug is not stamped as ATP in that case.
    """
    if isinstance(row, dict) and row.get("pm_league") == "atp":
        tour = row.get("tour")
        return tour if tour in TENNIS_TIERS else None
    return tennis_tier(market_id)


# Lanes whose page record restarted at TENNIS_FAV_KEEP_SINCE. pm_combo4 is
# not in this set: it stays in Production, paused, on the record already on
# file, and that record is not rewritten here.
TENNIS_FAV_RESET = frozenset({
    "tennis_fav_band_3h",
    "tennis_combo2", "tennis_combo3", "tennis_combo4",
    "pm_combo2", "pm_combo3",
})


def tour_clock_since(since=None, source=None):
    """The tour clock when a lane's record restarted there, or None.

    A source in TENNIS_FAV_RESET is on that clock even when the caller has
    no stage row. Any other source is on it only when its own since is that
    instant. Waiting, If-faded, and the stamp share this so the three cannot
    drift apart.
    """
    if source in TENNIS_COMBO_RESET or since == TENNIS_COMBO_BAND_SINCE:
        return TENNIS_COMBO_BAND_SINCE
    if source in TENNIS_FAV_RESET:
        return TENNIS_FAV_KEEP_SINCE
    if since == TENNIS_FAV_KEEP_SINCE:
        return TENNIS_FAV_KEEP_SINCE
    return None


def _tour_outside_keep(market_id, tier=None):
    """True when this is a tennis tour the keep set refuses.

    An id that is not a tennis market is not a refused tour. The stage
    fixtures on tennis_fav_band_3h use plain ids, and those bets still count.
    """
    if tier:
        return tier not in TENNIS_FAV_KEEP
    mid = str(market_id or "")
    parsed = tennis_tier(mid)
    if parsed is not None:
        return parsed not in TENNIS_FAV_KEEP
    return mid.startswith("aec-") or mid.startswith("KX")


def _pm_atp_unconfirmed(market_id, venue, tour, logged):
    """A post-reset Polymarket atp slug that was not resolved as a kept tour.

    The slug is not confirmation. `tour` is, when it names a kept tour.
    A row logged before the reset clock keeps the slug reading, so the
    looked-at record does not move. The row itself is not deleted.
    """
    mid = str(market_id or "")
    if tennis_tier(mid) != "atp" or not mid.startswith("aec-"):
        return False
    if str(venue or "") != "polymarket_us":
        return False
    if str(logged or "") < TENNIS_FAV_KEEP_SINCE:
        return False
    return tour not in TENNIS_FAV_KEEP


def _tennis_leg_kept(leg, logged=None):
    if isinstance(leg, dict):
        if _pm_atp_unconfirmed(leg.get("market_id"), leg.get("venue"), leg.get("tour"), logged):
            return False
        tier = leg.get("tier")
        if not tier and leg.get("tour") in TENNIS_TIERS:
            tier = leg.get("tour")
        return not _tour_outside_keep(leg.get("market_id"), tier)
    return not _tour_outside_keep(leg)


def tennis_refused_row(q):
    """A reset-lane bet on a tour the keep set refuses.

    The row stays in the ledger. Pages, records, and verdicts leave it out.
    A basket is refused when any leg is. A post-reset Polymarket leg whose
    atp slug was not confirmed as ATP is refused the same way. pm_combo4 is
    not a reset lane, so its four baskets stay on the page and in its record.
    """
    if not isinstance(q, dict) or q.get("source") not in TENNIS_FAV_RESET:
        return False
    logged = q.get("logged")
    legs = q.get("legs") or []
    if legs:
        return any(not _tennis_leg_kept(leg, logged) for leg in legs)
    if _pm_atp_unconfirmed(q.get("market_id"), q.get("venue"), q.get("tour"), logged):
        return True
    return _tour_outside_keep(q.get("market_id"), q.get("tier"))


def fav_band(sport):
    """The favourite band this sport backs. See BAND_BY_SPORT."""
    return BAND_BY_SPORT.get(str(sport).split("_")[0], FAV_BAND)
TT_BAND = (0.55, 0.60)


def band_picks(sport, band, universe=None):
    """Back the side whose ask sits in `band` (lower bound inclusive, upper exclusive)."""
    out = []
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        for side in ("a", "b"):
            p = r.get(f"price_{side}")
            if p is not None and band[0] <= p < band[1] and r.get("price_draw") is None:
                out.append(dict(market_id=r["market_id"], pick=side))
                break
    return out


# ---- The BUILD rule ---------------------------------------------------------------------------------
# A league band is registered on a held-out split: two seasons in, the latest season held
# out. Each of those blocks is a sub-period. The price bar is BUILD_Z, the 2.0 the lane
# notes already use (ere_o15, turkey_o25_dog). What that rule did not have is a sample
# floor. A sub-period of 20 or 30 matches with a large edge was allowed to pass. A
# sub-period with fewer than BUILD_MIN_SUBPERIOD_MATCHES matches does not pass, whatever
# its z. The lanes already logged are not retired here; this is the gate for a pass.
BUILD_Z = 2.0
BUILD_MIN_SUBPERIOD_MATCHES = 60


def subperiod_passes(n, z):
    """True when one sub-period counts as a BUILD pass.

    `z` is signed in the claim's direction. The z bar and the match floor both have to hold.
    """
    return n >= BUILD_MIN_SUBPERIOD_MATCHES and z >= BUILD_Z


def build_passes(subperiods):
    """True when at least two sub-periods each pass.

    A single block is not a held-out split, however many matches it holds.
    One thin or weak block fails the band.
    """
    rows = list(subperiods)
    return len(rows) >= 2 and all(subperiod_passes(n, z) for n, z in rows)


# ---------------------------------------------------------------------------
# The Eredivisie draw band — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
# One league, one market, one price band, and nothing else. Kalshi lists an Eredivisie match
# as three Yes/No contracts; this backs the Tie when the board's own opinion of the draw,
# with Kalshi's margin removed, sits in ERE_DRAW_BAND.
#
# Why the band and not the whole league: measured on 3,904 Eredivisie matches with closing
# prices, 2013/14-2025/26 (football-data.co.uk). The band was chosen on the 2013/14-2020/21
# half ALONE — it was the best of seven overlapping bands scanned there, at +3.5pp over the
# de-vigged price — and then applied untouched to 2021/22-2025/26, which it had never seen:
# 429 matches, 28.0% drew against 22.8% priced, +5.2pp, z +2.39. It strengthened out of
# sample, and strengthened again when restricted to matches carrying a true closing price
# (+5.9pp, z +3.19). Overfitting decays under both of those; this did the opposite.
#
# Why Eredivisie and not soccer: the SAME band pooled over all twelve leagues in that data
# set is exactly fair — 22.8% drew against 22.9% priced, z -0.14, ROI +0.00%. This is a
# Dutch-league fact, not a draw fact, and the lane must never be widened without re-running
# that test. Turkey (-3.0pp) and Belgium (-4.0pp) sit at the other end and are NOT a rule:
# train sign predicted test sign in only 7 of 12 leagues, which is a coin flip.
#
# What is NOT in the rule, and deliberately: no form, no model, no ranker. The band was split
# four ways in the held-out half — closest half, widest half, cheapest draws, priciest draws —
# and every quarter returned +12% to +20%. The edge is the band itself, spread evenly, so any
# filter bolted on can only subtract. The other markets Kalshi lists for Eredivisie were swept
# on the same 3,904 matches against a benchmark corrected on the other eleven leagues and are
# flat: BTTS +0.1pp, Over 2.5 -0.1pp, Over 3.5 +0.8pp, team-to-score -0.2pp.
#
# Over 1.5 is the exception and the first reading of it here was WRONG. League-wide it looks
# spent (+1.9pp in 2013-2021, +0.5pp in 2021-2026), but that average hides its shape: inside
# the underdog band 3.21-4.00 it runs +3.7pp on the train half and +5.7pp on the held-out half
# (z +2.64), while the other eleven leagues sit at exactly zero in the same band. That is a
# separate and larger lane, not this one. Corrected 2026-09-26.
ERE_DRAW_SERIES = "KXEREDIVISIEGAME"
ERE_DRAW_BAND = (0.20, 0.25)
# Break-even, not a fitted number: at the band's measured 27% strike and Kalshi's
# 0.07*p*(1-p) fee, an ask of 0.266 returns exactly zero. This is the safety rail below it.
# A 0.25 de-vigged draw quotes near 0.255 on a normal 2% board, so it should rarely bind;
# when it does, the book is wide and the bet is not the one that was measured.
ERE_DRAW_MAX_ASK = 0.26


def devig_draw(r):
    """The draw's share of a three-way board with the venue's margin removed, or None."""
    pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
    if pa is None or pdr is None or pb is None:
        return None
    total = float(pa) + float(pdr) + float(pb)
    return (float(pdr) / total) if total > 0 else None


def ere_draw_picks(universe=None):
    """Back the Tie on every Kalshi Eredivisie match whose de-vigged draw sits in the band."""
    out = []
    begin_examined("ere_draw", "soccer")
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(ERE_DRAW_SERIES):
            continue
        note_examined("ere_draw", "soccer")
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("draw", True):
            continue
        p = devig_draw(r)
        if p is None or not (ERE_DRAW_BAND[0] <= p < ERE_DRAW_BAND[1]):
            continue
        if float(r["price_draw"]) > ERE_DRAW_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="draw"))
    return out


def fetch_ere_draw(sport, universe=None):
    """ERE_DRAW_BAND, Eredivisie only. Three-way soccer is the only domain that has a draw."""
    if sport != "soccer":
        return []
    return ere_draw_picks(universe)


# ---------------------------------------------------------------------------
# The Eredivisie draw band, version 2 — pre-registered 2026-11-12
# ---------------------------------------------------------------------------
# v1's band and ask cap, unchanged, plus two terms (docs/prereg_ere_draw_v2_2026-11-12.md):
#   the HOME side is the favourite (side a is the home side on a Kalshi three-way board, and its
#   ask is above the away side's), and
#   kickoff is ERE_DRAW_HOME_MAX_H hours away or less (the research prices are closing prices).
# A fresh record under its own key; ere_draw is untouched and is the comparison.
ERE_DRAW_HOME_MAX_H = 24.0


def ere_draw_home_picks(universe=None, now=None):
    """v1's Tie, kept only where the home side is the favourite and kickoff is inside the window."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    out = []
    begin_examined("ere_draw_home", "soccer")
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(ERE_DRAW_SERIES):
            continue
        note_examined("ere_draw_home", "soccer")
        if r.get("untraded") or not (r.get("tradeable") or {}).get("draw", True):
            continue
        p = devig_draw(r)
        if p is None or not (ERE_DRAW_BAND[0] <= p < ERE_DRAW_BAND[1]):
            continue
        if float(r["price_draw"]) > ERE_DRAW_MAX_ASK:
            continue
        if not float(r["price_a"]) > float(r["price_b"]):
            continue                                    # the away side is the favourite, or neither is
        try:
            start = datetime.fromisoformat(str(r.get("start")).replace("Z", "+00:00"))
        except ValueError:
            continue                                    # no kickoff on the row: the window cannot be checked
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        hours = (start - now).total_seconds() / 3600.0
        if not 0 < hours <= ERE_DRAW_HOME_MAX_H:
            continue
        out.append(dict(market_id=r["market_id"], pick="draw",
                        detail=f"home favourite {float(r['price_a']):.2f} v {float(r['price_b']):.2f}, {hours:.1f}h to kickoff"))
    return out


def fetch_ere_draw_home(sport, universe=None, now=None):
    """ere_draw's band with the home side favoured, inside 24h. Eredivisie only."""
    if sport != "soccer":
        return []
    return ere_draw_home_picks(universe, now)


# ---------------------------------------------------------------------------
# Eredivisie over 1.5, by the underdog's price — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
# The second Eredivisie lane, and a different market from ere_draw: back OVER 1.5 GOALS when
# the same fixture's three-way board prices the underdog inside ERE_O15_DOG_BAND. The band is
# the de-vig of bookmaker decimal odds 3.21-4.00 — a clear but not overwhelming favourite.
#
# Measured on 3,904 Eredivisie matches with closing prices, 2013/14-2025/26, against the
# over-1.5 probability implied by the same match's closing over-2.5 price, with the other
# eleven leagues' own excess in the same band SUBTRACTED so only the league-specific part
# is counted. All 13 seasons: 82.4% against 78.4% implied, league part +4.0pp, z +3.13.
# Train 13/14-20/21: +3.0pp (z +1.87). Held out 21/22-25/26: +5.7pp (z +2.73) — larger on
# the half the band never saw. Ten of thirteen seasons finished above implied, and the cell
# is positive in all three disjoint eras (+4.0pp, +2.3pp, +6.9pp).
#
# THE CASE AGAINST, recorded here so the record is judged against an honest prior. This is a
# SPIKE, not a gradient. Disjoint underdog bands across the same 13 seasons read +0.7pp,
# +4.3pp, -0.1pp, -0.3pp, +1.3pp — everything either side of it is flat, and the correlation
# between any 1X2 price and the over-1.5 residual is 0.00 in Eredivisie AND in the other
# eleven leagues. So there is no mechanism, only a bucket. Worse, 60 league x band cells were
# scanned and this one ranks FIRST at z +3.27 against an expected maximum of ~2.86 under pure
# noise — and the same field throws off La Liga's dog 7.00+ at z -3.44, a LARGER deviation in
# a direction nobody has a story for. A field that produces that can produce this. The lane
# exists because the Sandbox settles it forward on bets nobody has seen, which is the only
# thing that can separate the two, not because the backtest proved it.
#
# ere_draw's band was re-checked against this and they are different markets on mostly
# different fixtures; neither is a filter on the other, and both log independently.
ERE_O15_TOTAL = "KXEREDIVISIETOTAL"
ERE_O15_GAME = "KXEREDIVISIEGAME"
# De-vigged underdog win probability. This is the mechanical translation of the registered
# 3.21-4.00 decimal band at Eredivisie's measured 6.2% three-way hold, so it carries to a
# 2%-hold venue unchanged. A slightly different window (0.230-0.290) scores better on the
# same data (z +3.39 v +3.13); it was NOT taken, because choosing it after seeing that is
# refitting the band on the evidence meant to test it.
ERE_O15_DOG_BAND = (0.234, 0.296)
# Break-even, not fitted: at the band's measured 82.4% and Kalshi's 0.07*p*(1-p) fee, an ask
# of 0.816 returns exactly zero. Kalshi quoted Eredivisie over-1.5 at 0.84-0.93 on the big
# mismatches it lists most often, so this ceiling is expected to BIND often and that is the
# point — above it the bet being measured is not the bet being offered.
ERE_O15_MAX_ASK = 0.81


def _ere_code(market_id):
    """'KXEREDIVISIETOTAL-26SEP18GROZWO-2' -> '26SEP18GROZWO'; one fixture's markets share it."""
    return (str(market_id or "").split("-") + ["", ""])[1]


def ere_o15_dogs(universe=None):
    """{fixture code: de-vigged underdog win probability} off the Kalshi Eredivisie 3-way board."""
    out = {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(ERE_O15_GAME):
            continue
        pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
        if pa is None or pdr is None or pb is None:
            continue
        total = float(pa) + float(pdr) + float(pb)
        if total <= 0:
            continue
        out[_ere_code(r.get("market_id"))] = min(float(pa), float(pb)) / total
    return out


def ere_o15_picks(sport, universe=None):
    """Back over 1.5 on a Kalshi Eredivisie total when its own winner board prices the dog in band."""
    uni = universe if universe is not None else (UNIVERSE or {})
    dogs = ere_o15_dogs(uni)
    out = []
    begin_examined("ere_o15", sport)
    for r in uni.get(sport) or []:
        if r.get("venue") != "kalshi_binary":
            continue
        if not str(r.get("market_id") or "").startswith(ERE_O15_TOTAL):
            continue
        note_examined("ere_o15", sport)
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("a", True):
            continue
        p = dogs.get(_ere_code(r.get("market_id")))
        if p is None or not (ERE_O15_DOG_BAND[0] <= p < ERE_O15_DOG_BAND[1]):
            continue
        ask = r.get("price_a")
        if ask is None or float(ask) > ERE_O15_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="a"))
    return out


def fetch_ere_o15(sport, universe=None):
    """ERE_O15_DOG_BAND, Eredivisie league matches only. No cup or international twin exists."""
    if sport != "soccer_o15":
        return []
    return ere_o15_picks(sport, universe)


# ---------------------------------------------------------------------------
# Bundesliga over 3.5 — pre-registered 2026-09-26. Two lanes, wide and narrow.
# ---------------------------------------------------------------------------
# THE FINDING, and it is the only one in a 540-cell study that survives its own correction.
# Bundesliga scores more than its price says, on the over-3.5 line, and only recently:
#
#            2022/23-2025/26   n=1224   Bundesliga +3.71pp   other 11 leagues -0.67pp
#                                       difference +4.39pp,  z +3.01
#            2013/14-2017/18   n=1530   difference -0.11pp,  z -0.09
#
# No band was chosen for that test and no cell was picked — it is the whole league on one
# line. Count it as six implicit tests (three goal lines x two eras) and it needs z >= 2.64;
# it clears. Everything else in the study does not, and the reason is worth keeping: a
# permutation test that reshuffled league labels 300 times across all 52,335 matches found
# that this grid produces a maximum |z| of 3.30 HALF THE TIME from pure noise, and needs
# 4.09 for family-wise 5%. The largest cell anywhere in the real data was 3.44 — permutation
# p = 0.363. Backtest magnitude proves nothing here. What makes this one different is that it
# was not selected, and that the early era is flat, so it has a date rather than a story.
#
# The mechanism is market lag on a regime shift. Bundesliga goals went 2.88 -> 3.13 -> 3.19
# across the three eras while the price's implied total went 2.91 -> 3.10 -> 3.10 and stopped
# following. Over the same eras the other eleven leagues' gap never left +-1pp.
#
# RE-MEASURED ON THE LAST 3 SEASONS, 2026-09-26. A 13-season average blends a dead regime
# with the live one, and a permutation test says three seasons is no noisier than thirteen:
# the grid's max |z| under a null is 3.44 against 3.69, and its 95% bar 4.11 against 4.16,
# because z scales with root-n so the noise ceiling barely moves. On 2023/24-2025/26 alone
# the league-wide effect is LARGER than the 13-season figure — over 3.5 runs +4.9pp
# (z +3.06) against +2.2pp — and it is over 3.5 ALONE: over 1.5 +1.1pp, over 2.5 +1.5pp,
# BTTS +0.4pp, both team-to-score lines flat.
#
# TWO LANES, deliberately. bund_o35 takes every match — nothing selected, so nothing to
# discount. bund_o35_fav takes the band where the effect concentrates on the current regime.
# A match in the band is logged by BOTH, and that overlap is the comparison.
#
# WHAT REPLACED WHAT, because this corrects something built earlier the same day.
# bund_o35_draw took the draw band 3.60-4.00 on a 13-season reading. Re-measured on three
# seasons that band is the single largest cell in the whole study (+13.0pp, z +4.41) and
# also the least trustworthy: split two-seasons-in against 2025/26 held out, FOUR of its
# seven lines FLIP SIGN in the held-out season — BTTS +13.6 -> -1.7, over 1.5 +9.6 -> -0.8,
# dog-to-score +9.5 -> -2.2 — and over 3.5 itself halves, +16.2 -> +7.3. Its whole
# appearance rests on 2023/24 and 2024/25. It had logged no bets, so it was removed rather
# than paused. The favourite band 0.363-0.481 replaces it: +8.6pp over three seasons
# (z +3.65), +8.0pp on the two in-seasons and +9.9pp on the held-out one — stronger on the
# season it never saw, which is the opposite of what the draw band does.
BUND_O35_TOTAL = "KXBUNDESLIGATOTAL"
BUND_O35_GAME = "KXBUNDESLIGAGAME"
# De-vigged FAVOURITE probability — the mechanical translation of bookmaker decimal
# 2.00-2.60, whose matches span exactly 0.3629-0.4801. This REPLACED the draw band
# 3.60-4.00 on 2026-09-26; the comment above says why.
BUND_O35_FAV_BAND = (0.363, 0.481)
# Break-even, not fitted: at the band's measured 41.79% and Kalshi's 0.07*p*(1-p) fee an ask
# of 0.411 returns zero. These matches price near 0.34, so it is a rail, not a filter.
BUND_O35_FAV_MAX_ASK = 0.41
# NOT an absolute price ceiling, on purpose. This lane's claim is RELATIVE — +4.4pp over
# whatever the market says for that match — so a fixed ceiling would be measuring the wrong
# thing. At Kalshi's typical over-3.5 ask of 0.41 against a de-vigged 0.40 the bet returns
# about +6.5% net, while an absolute ceiling set at the long-run 37.5% base rate would have
# rejected every Bundesliga board Kalshi has actually quoted. The guard that belongs here is
# against a WIDE book, where the ask is not the price: skip anything holding more than this.
# Kalshi's over-3.5 markets have averaged +3.33%.
BUND_O35_MAX_HOLD = 0.06


def _bund_o35_rows(sport, universe, lane=None):
    """The Kalshi Bundesliga over-3.5 rows, gated on liquidity and book width."""
    if lane:
        begin_examined(lane, sport)
    out = []
    for r in (universe or {}).get(sport) or []:
        if r.get("venue") != "kalshi_binary":
            continue
        if not str(r.get("market_id") or "").startswith(BUND_O35_TOTAL):
            continue
        if lane:
            note_examined(lane, sport)
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("a", True):
            continue
        a, b = r.get("price_a"), r.get("price_b")
        # Rounded: prices arrive in whole cents, but 0.50 + 0.56 - 1.0 is 0.06000000000000005
        # in binary floating point, which rejected a board holding exactly the cap.
        if a is None or b is None or round(float(a) + float(b) - 1.0, 6) > BUND_O35_MAX_HOLD:
            continue
        out.append(r)
    return out


def bund_o35_favs(universe=None):
    """{fixture code: de-vigged FAVOURITE probability} off the Kalshi Bundesliga board."""
    out = {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(BUND_O35_GAME):
            continue
        pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
        if pa is None or pdr is None or pb is None:
            continue
        total = float(pa) + float(pdr) + float(pb)
        if total <= 0:
            continue
        out[_ere_code(r.get("market_id"))] = max(float(pa), float(pb)) / total
    return out


def fetch_bund_o35(sport, universe=None):
    """Back over 3.5 on every Kalshi Bundesliga match. Nothing is selected."""
    if sport != "soccer_u35":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    return [dict(market_id=r["market_id"], pick="a")
            for r in _bund_o35_rows(sport, uni, lane="bund_o35")]


# ---------------------------------------------------------------------------
# La Liga — pre-registered 2026-09-26. Two lanes pointing in OPPOSITE directions.
# ---------------------------------------------------------------------------
# La Liga is the under league of the twelve: 2.64 goals a game against an all-league 2.73,
# and every goal line sits below its price (-0.9pp, -1.1pp, -1.2pp on over 1.5/2.5/3.5).
# But the league splits in two, and the split is what makes it worth two lanes:
#
#   HEAVY MISMATCHES score LESS than priced. With the underdog under a de-vigged 0.135,
#   over 1.5 lands 79.3% against 82.3% implied - league part -4.2pp, z -3.46, and it
#   STRENGTHENS out of sample (train -2.8pp, held out -7.4pp). Spain's big clubs shut
#   minnows out more thoroughly than the market charges for.
#
#   BALANCED MATCHES produce MORE from the underdog than priced. With the favourite inside
#   a de-vigged 0.470-0.590, both teams score 55.3% against 49.3% implied - +4.7pp, z +3.52,
#   train +3.4pp and held out +6.7pp. The favourite's own scoring is flat (+1.4pp): the
#   whole effect is the weaker side getting on the scoresheet.
#
# NEITHER CLEARS THE GRID'S OWN BAR, and both notes say so. Adding team-to-score and BTTS
# took the scan to 1,424 cells; a permutation reshuffling league labels 200 times over all
# 52,999 matches puts the family-wise 5% threshold at |z| >= 4.16, and the largest cell
# anywhere in the real data is 4.30 (Turkey, not Spain). These two are 3.52 and 3.46. They
# are built on the same footing as the Eredivisie and Bundesliga lanes - they replicate
# across both halves - not because the backtest proved them.
#
# A note on the statistic, because it changed an answer here: z is computed against the
# IMPLIED rate, not the observed one. Using the observed rate degenerates on near-certain
# lines - a band where every favourite scored returned a z of 15,424 - and two of the top
# cells in the first pass were that artifact and nothing else.
LIGA_BTTS = "KXLALIGABTTS"
LIGA_TOTAL = "KXLALIGATOTAL"
LIGA_GAME = "KXLALIGAGAME"
# De-vigged FAVOURITE win probability. The mechanical span of bookmaker decimal 1.60-2.00
# in La Liga, which is exactly 0.4702-0.6002.
LIGA_BTTS_FAV_BAND = (0.470, 0.590)
# Break-even, not fitted: at the band's measured 55.3% BTTS rate and Kalshi's 0.07*p*(1-p)
# fee, an ask of 0.543 returns zero.
LIGA_BTTS_MAX_ASK = 0.54
# De-vigged UNDERDOG win probability. The span of decimal 7.00+ in La Liga tops out at
# 0.1371; 0.135 is the round number inside it.
LIGA_U15_DOG_MAX = 0.135
# Break-even on the NO side: under 1.5 landed 20.7% in this band, so 0.204 returns zero.
LIGA_U15_MAX_ASK = 0.20
# Both lanes skip a board holding more than this. Kalshi's soccer binaries average ~3.4%.
LIGA_MAX_HOLD = 0.06


def liga_fav_dog(universe=None):
    """{fixture code: (de-vigged favourite prob, de-vigged underdog prob)} off the La Liga board."""
    out = {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(LIGA_GAME):
            continue
        pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
        if pa is None or pdr is None or pb is None:
            continue
        total = float(pa) + float(pdr) + float(pb)
        if total <= 0:
            continue
        out[_ere_code(r.get("market_id"))] = (max(float(pa), float(pb)) / total,
                                              min(float(pa), float(pb)) / total)
    return out


def _liga_rows(sport, universe, series, side, lane=None):
    """La Liga rows on one Kalshi series, gated on liquidity and book width."""
    if lane:
        begin_examined(lane, sport)
    out = []
    for r in (universe or {}).get(sport) or []:
        if r.get("venue") != "kalshi_binary":
            continue
        if not str(r.get("market_id") or "").startswith(series):
            continue
        if lane:
            note_examined(lane, sport)
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get(side, True):
            continue
        a, b = r.get("price_a"), r.get("price_b")
        if a is None or b is None or round(float(a) + float(b) - 1.0, 6) > LIGA_MAX_HOLD:
            continue
        out.append(r)
    return out


# ---------------------------------------------------------------------------
# Turkey: over 2.5 in a heavy mismatch — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
# The strongest thing found in a 1,424-cell study across twelve leagues, and the only one
# measured end to end against REAL prices rather than a modelled benchmark.
#
# Turkish Super Lig, underdog under a de-vigged 0.135 (bookmaker decimal 7.00+), over 2.5
# goals, against the match's own closing over/under price:
#
#     ALL 13 seasons   n=449   realized 71.05%   market fair 63.03%   league part +6.9pp  z +3.03
#     TRAIN 13/14-20/21 n=267  realized 67.79%   fair 60.90%          league part +6.1pp  z +2.05
#     TEST  21/22-25/26 n=182  realized 75.82%   fair 66.15%          league part +8.0pp  z +2.27
#
# In money, at prices that actually existed: +5.95% (+-3.26%) at the average closing price,
# +9.91% (+-3.39%) at the best. Every other lane in this file is benchmarked against a
# Poisson fitted to a price; this one is the price.
#
# LEAGUE-WIDE TURKEY IS FLAT — over 1.5 -0.7pp, over 2.5 -0.1pp, over 3.5 +0.4pp, BTTS
# +0.8pp — so this is the band and not the league, which is the opposite of the Bundesliga
# lanes. The same band fires on six lines at once (BTTS +10.3pp, dog-to-score +9.2pp, over
# 3.5 +5.9pp, favourite-to-score +3.1pp), all with both halves positive: one finding, which
# is that Turkish heavy mismatches are far more open than the market prices them.
#
# ON SIGNIFICANCE, because it cuts both ways. The BTTS version of this cell (z +4.40) is the
# ONLY cell of 1,424 that clears the permutation bar of 4.16 — but BTTS has no real price
# here, so that number is model-implied. The over-2.5 version has a real price and reaches
# z +3.03, which does NOT clear the bar. The cell that clears is modelled; the cell that is
# verified does not clear. That is the honest state of it, and the Sandbox is what settles
# the difference.
TURKEY_TOTAL = "KXSUPERLIGTOTAL"
TURKEY_GAME = "KXSUPERLIGGAME"
# De-vigged underdog win probability. Decimal 7.00+ in Turkey spans up to 0.1341; 0.135 is
# the round number just above it, and the same cut the La Liga lane uses.
TURKEY_O25_DOG_MAX = 0.135
# Break-even, not fitted: at the band's measured 71.05% and Kalshi's 0.07*p*(1-p) fee an ask
# of 0.700 returns zero. It sits far above the 0.63 these matches usually price at, so it is
# a rail against a bad quote rather than a filter.
TURKEY_O25_MAX_ASK = 0.70
TURKEY_MAX_HOLD = 0.06


def turkey_o25_dogs(universe=None):
    """{fixture code: de-vigged underdog probability} off the Kalshi Turkish three-way board."""
    out = {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(TURKEY_GAME):
            continue
        pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
        if pa is None or pdr is None or pb is None:
            continue
        total = float(pa) + float(pdr) + float(pb)
        if total <= 0:
            continue
        out[_ere_code(r.get("market_id"))] = min(float(pa), float(pb)) / total
    return out


TURKEY_BTTS = "KXSUPERLIGBTTS"
# Break-even, not fitted: at the band's measured 66.43% BTTS and Kalshi's 0.07*p*(1-p) fee
# an ask of 0.654 returns zero. Three real Turkish mismatch boards read on 2026-09-26 asked
# a mean 0.504 implied (BTTS at 2.03, 1.80, 2.16), so this is a wide rail, not a filter.
TURKEY_BTTS_MAX_ASK = 0.65


# ---------------------------------------------------------------------------
# MLS, the 1X2 board — pre-registered 2026-09-27. Two lanes, disjoint fixtures.
# ---------------------------------------------------------------------------
# MLS's home advantage has collapsed, and the board has not fully followed. Over fourteen
# seasons the league ran home 49.3% / draw 25.2% / away 25.5%; over the last three it is
# 44.8% / 25.2% / 30.0%. The old edge — back the home side — is gone, and what is left is
# its mirror. Both cells below are measured against the TWELVE EUROPEAN LEAGUES in the same
# price band over the same three seasons, so a bias every league shares subtracts out.
#
#   HOME priced 0.40-0.45   n=220   won 32.3% against 42.5% implied
#                                   raw -10.3pp, Europe +0.4pp -> league part -10.7pp, z -3.20
#                                   in -9.5 (159) / held out -13.7 (61)
#   AWAY priced 0.20-0.25   n=306   won 27.1% against 22.5% implied
#                                   raw +4.7pp, Europe -1.9pp -> league part +6.6pp, z +2.77
#                                   in +7.1 (232) / held out +5.1 (74)
#
# The away cell STRENGTHENS after subtraction: European away longshots in that band run
# -1.9pp, the ordinary favourite-longshot bias, while MLS runs +4.7pp the other way.
#
# THE DRAW IS DEAD HERE and the question is closed. Both populated draw bands read -0.4pp
# and -0.3pp with both sub-periods negative, on 635 and 698 matches. There is no ere_draw
# equivalent in MLS, on the three-season window or the fourteen-season one.
#
# The two lanes select DISJOINT fixtures — zero of 306 away-band matches are also home-band
# matches — so they are two findings, not one seen twice, and neither can double-count.
MLS_GAME = "KXMLSGAME"
# De-vigged AWAY win probability. mls_away_band buys the away side inside this.
MLS_AWAY_BAND = (0.20, 0.25)
# Break-even, not fitted: at the band's measured 27.12% and Kalshi's 0.07*p*(1-p) fee an ask
# of 0.268 returns zero.
MLS_AWAY_MAX_ASK = 0.26
# De-vigged HOME win probability. mls_fade_home buys the NO on the home side's own +0.5
# market inside this — Kalshi has no double-chance contract, and the No on "home to win" IS
# away-or-draw.
MLS_FADE_HOME_BAND = (0.40, 0.45)
# Break-even on that No: the home side wins 32.27% here, so the No lands 67.73% and an ask
# of 0.667 returns zero.
MLS_FADE_HOME_MAX_ASK = 0.66
MLS_MAX_HOLD = 0.06


# ESPN display name -> Kalshi yes_sub_title, for all 30 current MLS clubs.
# The +0.5 row carries the ESPN name. The three-way board carries the Kalshi
# name. The lookup is exact: a name that is not a key does not match a longer
# one, and an unknown name matches nothing. Kalshi spellings are yes_sub_title
# on series KXMLSGAME. D.C. United, LA Galaxy, New England Revolution, Seattle
# Sounders FC, and Columbus are not ledger sides; their Kalshi spellings are
# the titles on the public markets API.
MLS_ESPN_TO_KALSHI = {
    "Atlanta United FC": "Atlanta",
    "Austin FC": "Austin",
    "Charlotte FC": "Charlotte",
    "Chicago Fire FC": "Chicago Fire",
    "FC Cincinnati": "Cincinnati",
    "Colorado Rapids": "Colorado",
    "Columbus Crew": "Columbus",
    "FC Dallas": "Dallas",
    "D.C. United": "DC United",
    "Houston Dynamo FC": "Houston",
    "Inter Miami CF": "Miami",
    "LA Galaxy": "Los Angeles G",
    "LAFC": "Los Angeles F",
    "Minnesota United FC": "Minnesota",
    "CF Montréal": "Montreal",
    "Nashville SC": "Nashville",
    "New England Revolution": "New England",
    "New York City FC": "New York City",
    "Red Bull New York": "New York RB",
    "Orlando City SC": "Orlando",
    "Philadelphia Union": "Philadelphia",
    "Portland Timbers": "Portland",
    "Real Salt Lake": "Salt Lake",
    "San Diego FC": "San Diego FC",
    "San Jose Earthquakes": "San Jose",
    "Seattle Sounders FC": "Seattle",
    "Sporting Kansas City": "Kansas City",
    "St. Louis CITY SC": "Saint Louis",
    "Toronto FC": "Toronto",
    "Vancouver Whitecaps": "Vancouver",
}
_MLS_KALSHI_NAMES = frozenset(MLS_ESPN_TO_KALSHI.values())


def mls_same_club(opponent, home):
    """Whether a +0.5 opponent is the three-way home club.

    `opponent` is the ESPN name on the goals row, `home` is Kalshi's side A.
    A stored ESPN name matches only its own Kalshi spelling. A stored Kalshi
    spelling matches only itself, so a row that already carries the board's
    name still joins. Anything else does not match.
    """
    if not opponent or not home:
        return False
    other, side = str(opponent), str(home)
    mapped = MLS_ESPN_TO_KALSHI.get(other)
    if mapped is not None:
        return mapped == side
    return other == side and other in _MLS_KALSHI_NAMES


def mls_board(universe=None):
    """{fixture code: (home name, de-vigged home prob, de-vigged away prob)} off the MLS board."""
    out = {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(MLS_GAME):
            continue
        pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
        if pa is None or pdr is None or pb is None:
            continue
        total = float(pa) + float(pdr) + float(pb)
        if total <= 0:
            continue
        out[_ere_code(r.get("market_id"))] = (r.get("side_a"), float(pa) / total, float(pb) / total)
    return out


def fetch_mls_away_band(sport, universe=None):
    """Back the AWAY side on an MLS match the board prices at a de-vigged 0.20-0.25."""
    if sport != "soccer":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    out = []
    begin_examined("mls_away_band", "soccer")
    for r in uni.get("soccer") or []:
        if r.get("venue") != "kalshi":
            continue
        if not str(r.get("market_id") or "").startswith(MLS_GAME):
            continue
        note_examined("mls_away_band", "soccer")
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("b", True):
            continue
        pa, pdr, pb = r.get("price_a"), r.get("price_draw"), r.get("price_b")
        if pa is None or pdr is None or pb is None:
            continue
        total = float(pa) + float(pdr) + float(pb)
        if total <= 0 or round(total - 1.0, 6) > MLS_MAX_HOLD:
            continue
        if not (MLS_AWAY_BAND[0] <= float(pb) / total < MLS_AWAY_BAND[1]):
            continue
        if float(pb) > MLS_AWAY_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="b"))
    return out


def fetch_mls_away_band_fade(sport, universe=None):
    """mls_away_band's matches on the other side: the NO on the AWAY side's own win contract.

    mls_away_band picks on the three-way `soccer` board, whose other side is two outcomes
    (home and draw). Kalshi lists each team's win as its own contract, and the soccer_p05
    domain carries them, so the fade is the No of the away side's contract: home or draw, in
    one order. The match is chosen exactly as mls_away_band chooses it, on the same board.
    Registered 2026-10-16.
    """
    if sport != "soccer_p05":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    picked = {_ere_code(p["market_id"]) for p in fetch_mls_away_band("soccer", uni)}
    # The away club by fixture code, as the three-way board names it (Kalshi's side B).
    away = {_ere_code(r.get("market_id")): r.get("side_b") for r in uni.get("soccer") or []
            if r.get("venue") == "kalshi" and str(r.get("market_id") or "").startswith(MLS_GAME)}
    out = []
    begin_examined("mls_away_band_fade", sport)
    for r in uni.get(sport) or []:
        if r.get("venue") != "kalshi_binary" or not str(r.get("market_id") or "").startswith(MLS_GAME):
            continue
        note_examined("mls_away_band_fade", sport)
        code = _ere_code(r.get("market_id"))
        if code not in picked or not away.get(code):
            continue
        if r.get("untraded") or not (r.get("tradeable") or {}).get("b", True):
            continue
        a, b = r.get("price_a"), r.get("price_b")
        if a is None or b is None or round(float(a) + float(b) - 1.0, 6) > MLS_MAX_HOLD:
            continue
        # The away side's own contract, identified POSITIVELY: its opponent (the side price_a
        # gives) is the away club. "Not the home club" would also take any row whose name the
        # join does not know, the home side's contract included.
        if not mls_same_club(r.get("opponent"), away[code]):
            continue
        out.append(dict(market_id=r["market_id"], pick="b"))
    return out


def fetch_mls_fade_home(sport, universe=None):
    """Buy the NO on the HOME side's own +0.5 market when the board prices it 0.40-0.45.

    On a +0.5 row `opponent` is the side whose win price_a gives, so the row to fade is the
    one whose opponent IS the home team from the three-way board. Those two strings
    are different vocabularies: the goals row carries the ESPN name and the board
    carries Kalshi's. mls_same_club joins them. The No there is away-or-draw, which
    is the bet — Kalshi lists no double-chance contract.
    """
    if sport != "soccer_p05":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    board = mls_board(uni)
    out = []
    begin_examined("mls_fade_home", sport)
    for r in uni.get(sport) or []:
        if r.get("venue") != "kalshi_binary":
            continue
        if not str(r.get("market_id") or "").startswith(MLS_GAME):
            continue
        note_examined("mls_fade_home", sport)
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("b", True):
            continue
        a, b = r.get("price_a"), r.get("price_b")
        if a is None or b is None or round(float(a) + float(b) - 1.0, 6) > MLS_MAX_HOLD:
            continue
        seen = board.get(_ere_code(r.get("market_id")))
        if not seen:
            continue
        home, ph, _pa = seen
        if not mls_same_club(r.get("opponent"), home):
            continue
        if not (MLS_FADE_HOME_BAND[0] <= ph < MLS_FADE_HOME_BAND[1]):
            continue
        if float(b) > MLS_FADE_HOME_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="b"))
    return out


def fetch_turkey_btts_dog(sport, universe=None):
    """Back BTTS Yes on a Turkish match the board prices as a heavy mismatch.

    The SAME fixtures turkey_o25_dog takes — identical cut, identical join — on a different
    market, so the two records answer which line of the pair is worth trading. See the
    comment above TURKEY_TOTAL for why BTTS is the stronger line and why it was not built
    first.
    """
    if sport != "soccer_btts":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    dogs = turkey_o25_dogs(uni)
    out = []
    begin_examined("turkey_btts_dog", sport)
    for r in uni.get(sport) or []:
        if r.get("venue") != "kalshi_binary":
            continue
        if not str(r.get("market_id") or "").startswith(TURKEY_BTTS):
            continue
        note_examined("turkey_btts_dog", sport)
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("a", True):
            continue
        a, b = r.get("price_a"), r.get("price_b")
        if a is None or b is None or round(float(a) + float(b) - 1.0, 6) > TURKEY_MAX_HOLD:
            continue
        p = dogs.get(_ere_code(r.get("market_id")))
        if p is None or p >= TURKEY_O25_DOG_MAX:
            continue
        if float(a) > TURKEY_BTTS_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="a"))
    return out


def fetch_turkey_o25_dog(sport, universe=None):
    """Back over 2.5 on a Turkish match the board prices as a heavy mismatch."""
    if sport != "soccer_o25":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    dogs = turkey_o25_dogs(uni)
    out = []
    begin_examined("turkey_o25_dog", sport)
    for r in uni.get(sport) or []:
        if r.get("venue") != "kalshi_binary":
            continue
        if not str(r.get("market_id") or "").startswith(TURKEY_TOTAL):
            continue
        note_examined("turkey_o25_dog", sport)
        # Default True, as every other reader of this field does.
        if r.get("untraded") or not (r.get("tradeable") or {}).get("a", True):
            continue
        a, b = r.get("price_a"), r.get("price_b")
        if a is None or b is None or round(float(a) + float(b) - 1.0, 6) > TURKEY_MAX_HOLD:
            continue
        p = dogs.get(_ere_code(r.get("market_id")))
        if p is None or p >= TURKEY_O25_DOG_MAX:
            continue
        if float(a) > TURKEY_O25_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="a"))
    return out


def fetch_liga_btts_even(sport, universe=None):
    """Back BTTS Yes in a La Liga match the board prices as roughly balanced."""
    if sport != "soccer_btts":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    board = liga_fav_dog(uni)
    out = []
    for r in _liga_rows(sport, uni, LIGA_BTTS, "a", lane="liga_btts_even"):
        pf = (board.get(_ere_code(r.get("market_id"))) or (None, None))[0]
        if pf is None or not (LIGA_BTTS_FAV_BAND[0] <= pf < LIGA_BTTS_FAV_BAND[1]):
            continue
        if float(r["price_a"]) > LIGA_BTTS_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="a"))
    return out


def _liga_u15_dog_rows(universe, lane):
    """[(row, de-vigged underdog)] for the over-1.5 rows the under-1.5 rule selects. One selection, both versions."""
    board = liga_fav_dog(universe)
    out = []
    for r in _liga_rows("soccer_o15", universe, LIGA_TOTAL, "b", lane=lane):
        pd_ = (board.get(_ere_code(r.get("market_id"))) or (None, None))[1]
        if pd_ is None or pd_ >= LIGA_U15_DOG_MAX:
            continue
        if float(r["price_b"]) > LIGA_U15_MAX_ASK:
            continue
        out.append((r, pd_))
    return out


def fetch_liga_u15_dog(sport, universe=None):
    """Back UNDER 1.5 (No on Kalshi's over 1.5) in a La Liga heavy mismatch.

    A 20% strike at about five to one. Expect long losing runs; at ~2 bets a matchweek the
    30-bet floor is roughly fifteen weeks away. Version 1: retired 2026-11-12, replaced by
    fetch_liga_u15_dog_24h, which is this selection inside 24 hours of kickoff.
    """
    if sport != "soccer_o15":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    return [dict(market_id=r["market_id"], pick="b") for r, _pd in _liga_u15_dog_rows(uni, "liga_u15_dog")]


# La Liga under 1.5 in heavy mismatches, version 2 — pre-registered 2026-11-12
# (docs/prereg_liga_u15_dog_v2_2026-11-12.md). v1's selection, untouched; the one change is that
# the bet is taken only when kickoff is LIGA_U15_DOG_24H_MAX_H hours away or less, and only on a
# kickoff ESPN lists (Kalshi's own start is an estimate and its ticker date can be a placeholder,
# so a rule about timing cannot run on it).
LIGA_U15_DOG_24H_MAX_H = 24.0


def fetch_liga_u15_dog_24h(sport, universe=None, now=None):
    """fetch_liga_u15_dog's selection, taken only inside 24 hours of an ESPN-listed kickoff."""
    if sport != "soccer_o15":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    out = []
    for r, pd_ in _liga_u15_dog_rows(uni, "liga_u15_dog_24h"):
        if r.get("start_source") != "espn":
            continue                                    # no kickoff from outside Kalshi: the window cannot be checked
        try:
            start = datetime.fromisoformat(str(r.get("start")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        hours = (start - now).total_seconds() / 3600.0
        if not 0 < hours <= LIGA_U15_DOG_24H_MAX_H:
            continue
        out.append(dict(market_id=r["market_id"], pick="b",
                        detail=f"underdog {pd_:.3f}, {hours:.1f}h to kickoff"))
    return out


def fetch_bund_o35_fav(sport, universe=None):
    """bund_o35's bet, only where the winner board prices the favourite in BUND_O35_FAV_BAND.

    bund_o35 is NOT filtered and keeps logging every Bundesliga match, so a fixture in the
    band is logged by both lanes under two sources and the two records can be read side by
    side. Duplicate protection is per source, so that overlap is intended, not a fault.
    """
    if sport != "soccer_u35":
        return []
    uni = universe if universe is not None else (UNIVERSE or {})
    favs = bund_o35_favs(uni)
    out = []
    for r in _bund_o35_rows(sport, uni, lane="bund_o35_fav"):
        p = favs.get(_ere_code(r.get("market_id")))
        if p is None or not (BUND_O35_FAV_BAND[0] <= p < BUND_O35_FAV_BAND[1]):
            continue
        if float(r["price_a"]) > BUND_O35_FAV_MAX_ASK:
            continue
        out.append(dict(market_id=r["market_id"], pick="a"))
    return out


# ---------------------------------------------------------------------------
# Tennis combos — pre-registered 2026-09-21
# ---------------------------------------------------------------------------
# A combo pays only if EVERY leg wins, so it multiplies the edge instead of averaging it:
# if a rule's hit rate beats the price it pays by a factor m, an n-leg basket beats its own
# price by m**n. The tennis favourite-band rule has run at m = 1.042 over 238 settled bets,
# which would be 1.085 at two legs and 1.131 at three. That cuts BOTH ways and is the whole
# point of sandboxing it: if m is really 1.0, the basket loses about three times as fast.
#
# The cost of the wrapper was measured before a line of this was written. On 2026-09-21,
# 20 baskets built from that day's real in-band legs were quoted by Kalshi's RFQ (7-14
# market makers answered each one): the quote sat a median 0.84% over the product of the
# legs at two legs and 1.06% at three. Those are COMBO_MARKUP below. The same baskets' own
# resting order books were far worse — 1 of 20 had any ask at all, at +7.4% and +9.8% — so
# a live version of this must request a quote and must never take the book.
#
# The price logged here is therefore the product of the legs' asks plus that measured
# markup: a modelled cost, not a live quote, because the RFQ needs credentials that must
# not reach a CI runner. It is re-measurable at any time by the same method, and if this
# lane earns its keep the upgrade is to price it on the VPS the way the trading lane runs.
COMBO_LEGS = (2, 3, 4)
# Measured, Kalshi RFQ: 2 and 3 legs on 2026-09-21 (20 baskets), 4 legs on 2026-09-22 (12
# baskets, 12-18 makers each). The 4-leg figure sitting below the 3-leg one is day-to-day
# noise across different legs, not a cheaper wrapper; each size uses its own measurement.
COMBO_MARKUP = {2: 0.0084, 3: 0.0106, 4: 0.0066}
# The Kalshi collection a basket is built in. Checked open on 2026-09-23, and it is the one
# the markup above was measured through. A basket is not a market you can hit: you name the
# legs to this collection and ASK for a quote. The same baskets' resting order books were
# 7.4% and 9.8% worse on the one occasion any of them had an ask at all, so a follower who
# takes the book instead of asking is not making this bet.
COMBO_COLLECTION = "KXMVECROSSCATEGORY-R"
# Which collection a lead names is READ from Kalshi each run, not this constant. Kalshi
# reshuffled its collections on 2026-10-11 (KXMVESPORTSMULTIGAMEEXTENDED-R opened that day,
# beside the cross-category pair), and a basket is quoted only through a collection that
# lists every one of its legs' events. The sports multi-game collection is the one a
# sports basket belongs in, so it is preferred; any other open collection that lists all
# the legs is the fallback; none at all and the lead carries no route.
COMBO_COLLECTION_PREFER = "KXMVESPORTSMULTIGAME"
KALSHI_COLLECTIONS_API = "https://api.elections.kalshi.com/trade-api/v2/multivariate_event_collections"
_combo_collections = None


def kalshi_combo_collections(refresh=False, getter=None):
    """[{ticker, series, exchange_index, events}] for Kalshi's open multivariate
    collections, read once per run. Fail-soft: an outage is [] and the basket leads
    simply carry no collection, which the feed reports as unroutable."""
    global _combo_collections
    if _combo_collections is not None and not refresh and getter is None:
        return _combo_collections
    get = getter or _get
    out, cursor = [], ""
    try:
        for _page in range(10):
            url = f"{KALSHI_COLLECTIONS_API}?status=open&limit=200" + (f"&cursor={cursor}" if cursor else "")
            body = get(url) or {}
            for c in body.get("multivariate_contracts") or body.get("collections") or []:
                events = {str(e) for e in (c.get("associated_event_tickers") or [])}
                events |= {str(e.get("ticker")) for e in (c.get("associated_events") or [])
                           if isinstance(e, dict) and e.get("ticker")}
                if c.get("collection_ticker"):
                    out.append(dict(ticker=str(c["collection_ticker"]),
                                    series=str(c.get("series_ticker") or ""),
                                    exchange_index=c.get("exchange_index"),
                                    events=events))
            cursor = body.get("cursor") or ""
            if not cursor:
                break
    except Exception as e:                       # fail soft, say so
        print(f"  ! kalshi collections: {type(e).__name__}: {str(e)[:70]}")
        out = []
    if getter is None:
        _combo_collections = out
    return out


def combo_collection(event_tickers, collections):
    """The collection a basket of these leg events is quoted through, or None.

    Only a collection that lists EVERY leg's event can quote the basket. Among those the
    sports multi-game collection wins; otherwise the first that lists them all."""
    need = {str(e) for e in event_tickers if e}
    if not need:
        return None
    fits = [c for c in (collections or []) if need <= set(c.get("events") or ())]
    fits.sort(key=lambda c: (not str(c.get("series") or c.get("ticker") or "").startswith(COMBO_COLLECTION_PREFER),
                             str(c.get("ticker"))))
    return fits[0] if fits else None


_event_markets = {}


def kalshi_event_markets(event_ticker, getter=None):
    """[{ticker, yes_sub_title}] for one Kalshi event, cached per run. Used only to name
    the exact contract on a lead whose quote was logged before the readers kept tickers.
    Fail-soft: an outage is [] and the lead keeps the event-level route."""
    key = str(event_ticker or "")
    if not key:
        return []
    if key in _event_markets and getter is None:
        return _event_markets[key]
    get = getter or _get
    try:
        body = get(f"{KALSHI_API}?event_ticker={key}&limit=50") or {}
        out = [dict(ticker=str(m.get("ticker")), yes_sub_title=str(m.get("yes_sub_title") or ""))
               for m in body.get("markets") or [] if m.get("ticker")]
    except Exception as e:
        print(f"  ! kalshi event {key}: {type(e).__name__}: {str(e)[:60]}")
        out = []
    if getter is None:
        _event_markets[key] = out
    return out


# ---------------------------------------------------------------------------
# Polymarket US combos — pre-registered 2026-09-24
# ---------------------------------------------------------------------------
# Kalshi is not the only venue with baskets. Polymarket US ships a "Build a Combo" builder
# covering ATP, WTA, ITF, Davis Cup, UTR and both doubles draws, priced by its own
# gateway.combos.v1.CombosService/ValidateCombo. That matters because the tennis rule picks
# almost entirely on Polymarket US -- every one of its 15 bets after the 2026-09-23 band
# narrowing -- while the Kalshi basket lane starved to zero for want of in-band Kalshi legs.
#
# Why this lane exists at all: the legs there are BOTH more plentiful and better. In the
# 0.75-0.80 band, Polymarket US supplied 14.6 in-band legs a day against Kalshi's 6.3, and
# returned +6.86% gross a leg (n=146) against Kalshi's +5.45% (n=58). A basket multiplies the
# leg edge, so that gap compounds -- and so does the error, which is the whole risk here and
# the reason this starts in the Sandbox rather than Production. NEITHER leg edge is
# significant (t +1.66 and +0.81). If the true edge is zero a basket does not return zero, it
# loses the full wrapper-and-fee drag every time.
#
# MEASURED ON TWO BASKETS, WHICH IS STILL THE WEAK POINT. Both read live on 2026-09-24:
#   NFL, pre-match, 2 legs: 1.43x + 1.17x, $25 -> $40.73 = 1.6292x  ->  +2.69% over the
#     product. Exact, because the venue shows per-leg multipliers for NFL.
#   Tennis, in-play, 2 legs: 72% + 66% -> 2.08x  ->  +1.17% central, but tennis rows show
#     only whole-number percentages, so rounding puts it anywhere in -0.3% to +2.7%.
# Kalshi's constants come from 20 RFQ baskets. Two is not 20, and the tennis one is the
# imprecise one, so this stays provisional. The constant keeps the DEARER of the two: pricing
# the basket as more expensive than it may be makes this lane's returns conservative, and
# under-claiming is the safe direction for a lane whose whole risk is over-claiming an edge.
# The three- and four-leg figures are EXTRAPOLATED from it on Kalshi's observed 2->3 shape
# (0.84% -> 1.06%, a factor of 1.26) and are not measurements at all.
#
# A WARNING FOR WHOEVER RE-MEASURES THIS. The payout is rendered by an animated digit reel.
# A value read while the button says "Updating" is a frame, not a price: 1.32x came up for
# BOTH a 3-leg tennis basket and a 2-leg NFL one that settled at 1.63x, and reading it as
# real produced an imaginary +38% markup and a tidy story about in-play margins to explain
# it. Take the number from the settled DOM text, never from a screenshot mid-animation.
#
# Priced as a model, not a live quote, for the same reason the Kalshi lane is: the real
# number lives behind the account's logged-in session on web.polymarket.us, and that must
# never reach a CI runner.
PM_COMBO_MARKUP = {2: 0.0269, 3: 0.0339, 4: 0.0427}
PM_COMBO_MEASURED = {2: True, 3: False, 4: False}


def pm_combo_legs_by_day(universe=None):
    """{date: [(row, side, price)]} — basket legs on POLYMARKET US, the mirror of
    combo_legs_by_day. Same band, same tours, same one-leg-per-match rule.

    An atp-league row is a leg only when Kalshi's ATP series names the same
    players. A Challenger cross-match, or no cross-match, is not a leg.
    """
    rows = (universe if universe is not None else (UNIVERSE or {})).get("tennis") or []
    apply_pm_atp_tours(rows, rows)
    lo, hi = TENNIS_3H_BAND
    by_day = {}
    for r in rows:
        if r.get("venue") != "polymarket_us":
            continue
        if r.get("untraded") or r.get("price_draw") is not None:
            continue
        if not tennis_row_kept(r):
            if r.get("pm_league") == "atp":
                for side in ("a", "b"):
                    p = r.get(f"price_{side}")
                    if p is not None and lo <= p < hi and (r.get("tradeable") or {}).get(side, True):
                        print(f"  pm_combo: skip {r.get('market_id')}: "
                              f"{_pm_atp_skip_reason(r)}")
                        break
            continue
        for side in ("a", "b"):
            p = r.get(f"price_{side}")
            if p is None or not (r.get("tradeable") or {}).get(side, True):
                continue
            if lo <= p < hi:
                by_day.setdefault(r.get("date"), []).append((r, side, float(p)))
                break
    return by_day


def combo_legs_by_day(universe=None, now=None):
    """{date: [(row, side, price)]} — the legs a basket may be cut from, KALSHI ONLY.

    Every leg must be a Kalshi market. A basket is not a market anyone can hit: you name its
    legs to COMBO_COLLECTION and ask for a quote, and that collection lives on Kalshi, so a
    Polymarket leg cannot go in one. `sandbox_track.placeable` enforces the same rule at the
    other end, and would reject any basket built from one.

    That used to happen BY ACCIDENT and it cost a day of Production. Polymarket rows carry no
    "tradeable" key at all (fetch_polymarket_us sets only `untraded`), and the price check
    below read a missing key as untradeable, so Polymarket legs were dropped silently -- every
    one of the first 115 legs ever used was a Kalshi leg and nothing said why. When the tennis
    band narrowed to 0.75-0.80 on 2026-09-23 the in-band Kalshi legs fell below two, the pool
    emptied, and the build printed a bare "0 baskets" while tennis_fav_band went on picking
    Polymarket legs happily. The venue rule is stated outright here, and the caller reports
    the leg count when it cannot fill a basket.

    The band is the tennis rule's own -- the legs ARE its picks -- so it moves with it. A
    basket of 0.75-0.80 legs is not the same contract as one of 0.75-0.90 legs, which is why
    narrowing the band resets these records too. From TENNIS_FAV_KEEP_SINCE a leg also has
    to be one of TENNIS_FAV_KEEP, the same tours tennis_fav_band_3h keeps.
    """
    rows = (universe if universe is not None else (UNIVERSE or {})).get("tennis") or []
    lo, hi = TENNIS_3H_BAND
    by_day = {}
    for r in rows:
        if r.get("venue") != "kalshi":
            continue
        if r.get("untraded") or r.get("price_draw") is not None:
            continue
        if not tennis_fav_kept(r.get("market_id")):
            continue
        # Live construction uses the same verified three-hour entry window as
        # the single-leg rule. Do this BEFORE pairing: an estimated start must
        # not strand a verified leg in a basket Production cannot publish.
        # Omitted now retains the pure historical reconstruction interface.
        if now is not None and tennis_start_window(r, now) != "in":
            continue
        for side in ("a", "b"):
            p = r.get(f"price_{side}")
            # Default True, as every other reader of this field does: a row that does not
            # say is tradeable. The venue check above is what keeps the pool honest.
            if p is None or not (r.get("tradeable") or {}).get(side, True):
                continue
            if lo <= p < hi:
                by_day.setdefault(r.get("date"), []).append((r, side, float(p)))
                break                      # one leg per match: the sides cannot both win
    return by_day


def tennis_combo_rows(universe=None, now=None, used=None):
    """Baskets of each day's favourite-band legs: every eligible leg, each in at most one
    basket of a given size.

    Built, never chosen: the day's eligible legs sort by start time (market id breaks a
    tie) and are cut into consecutive baskets of n, so there is no way to pick a nicer
    basket after the fact. Baskets share no match, which is what makes each one an
    independent result — judged per basket, the way the single-leg rule is judged per bet.

    `used` is {n: leg market ids already in a logged basket of that size}. The tracker runs
    every three hours and matches drop out of the universe as they start, so cutting the
    remaining legs afresh each run would put a leg into two baskets. Legs already used are
    skipped instead. A basket's id is derived from its legs, so it is the same basket
    whichever run builds it. (Until 2026-09-21 this built ONE basket a day per size, from
    the first n legs, and left ~55 of a typical day's ~60 eligible legs unused.)
    """
    return _basket_rows(combo_legs_by_day(universe, now=now), used, COMBO_MARKUP,
                        sport="tennis_combo", prefix="combo", url="https://kalshi.com/combos")


def pm_tennis_combo_rows(universe=None, now=None, used=None):
    """The same baskets, cut from POLYMARKET US legs and priced with PM_COMBO_MARKUP.

    Identical construction to tennis_combo_rows on purpose: same band, same start-time
    order, same consecutive cutting, so the two venues' records are comparable and any
    difference between them is the venues, not the rule. See PM_COMBO_MARKUP for what the
    price is and how weakly the markup is measured.
    """
    return _basket_rows(pm_combo_legs_by_day(universe), used, PM_COMBO_MARKUP,
                        sport="tennis_pmcombo", prefix="pmcombo",
                        url="https://polymarket.us")


def _basket_rows(by_day, used, markup, sport, prefix, url):
    """Cut day-grouped legs into consecutive baskets. Shared by both venues' lanes."""
    import hashlib
    used = used or {}
    out = []
    for day, group in sorted(by_day.items()):
        group.sort(key=lambda t: (str(t[0].get("start")), str(t[0]["market_id"])))
        for n in COMBO_LEGS:
            free = [t for t in group if t[0]["market_id"] not in (used.get(n) or ())]
            for i in range(0, len(free) - n + 1, n):
                pick = free[i:i + n]
                prod = 1.0
                for _r, _side, p in pick:
                    prod *= p
                price = round(prod * (1 + markup[n]), 4)
                names = " + ".join(str(r["side_a"] if sd == "a" else r["side_b"])[:22]
                                   for r, sd, _ in pick)
                key = hashlib.sha1("|".join(sorted(r["market_id"] for r, _, _ in pick))
                                   .encode()).hexdigest()[:10]
                out.append(dict(
                    sport=sport, venue="combo", market_id=f"{prefix}{n}:{day}:{key}",
                    label=f"{n}-leg tennis combo: {names}",
                    side_a=f"All {n} win", side_b="Any one loses",
                    price_a=price, price_b=round(1 - price, 4), mid_a=price,
                    spread=None, liquidity=None, volume=0.0, untraded=False,
                    tradeable={"a": True, "b": True},
                    start=min(str(r["start"]) for r, _, _ in pick),
                    # A basket is only as verified as its WORST leg: one leg whose start is
                    # an estimate makes the whole basket's start an estimate, because the
                    # basket cannot be bought after any leg has begun.
                    start_source=(None if any(not r.get("start_source") for r, _, _ in pick)
                                  else sorted({str(r["start_source"]) for r, _, _ in pick})[0]),
                    date=day, url=url,
                    # The leg's own NAME travels with it. A basket is bought by naming its
                    # legs to the venue, and "KXATPMATCH-26SEP24MARBOL yes" is not something
                    # a reader can check against the match they think they are backing.
                    legs=[_combo_leg(r, sd, p) for r, sd, p in pick],
                ))
    return out


def fetch_tennis_combo2(sport, universe=None):
    """Buy the day's two-leg basket."""
    return [dict(market_id=r["market_id"], pick="a")
            for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if str(r["market_id"]).startswith("combo2:")]


def fetch_tennis_combo3(sport, universe=None):
    """Buy the day's three-leg basket."""
    return [dict(market_id=r["market_id"], pick="a")
            for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if str(r["market_id"]).startswith("combo3:")]


def fetch_tennis_combo4(sport, universe=None):
    """Buy the day's four-leg baskets."""
    return [dict(market_id=r["market_id"], pick="a")
            for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if str(r["market_id"]).startswith("combo4:")]


def fetch_pm_combo2(sport, universe=None):
    """Buy the day's two-leg Polymarket US basket."""
    return [dict(market_id=r["market_id"], pick="a")
            for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if str(r["market_id"]).startswith("pmcombo2:")]


def fetch_pm_combo3(sport, universe=None):
    """Buy the day's three-leg Polymarket US basket."""
    return [dict(market_id=r["market_id"], pick="a")
            for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if str(r["market_id"]).startswith("pmcombo3:")]


def fetch_pm_combo4(sport, universe=None):
    """Buy the day's four-leg Polymarket US baskets."""
    return [dict(market_id=r["market_id"], pick="a")
            for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if str(r["market_id"]).startswith("pmcombo4:")]


def _resolve_leg(leg):
    """One combo leg's venue answer: a side, 'void', ('price', settlement), or None."""
    v = leg.get("venue")
    mid = leg.get("market_id")
    if v == "kalshi":
        return resolve_kalshi(mid)
    if v == "kalshi_binary":
        return resolve_kalshi_market(mid)
    if v == "polymarket_us":
        return resolve_polymarket_us(mid)
    return resolve_polymarket(mid)


def _price_result(res):
    """The long-side settlement inside a ('price', number, ...) answer, or None."""
    if isinstance(res, tuple) and len(res) >= 2 and res[0] == "price":
        try:
            return float(res[1])
        except (TypeError, ValueError):
            return None
    return None


def price_paid(pick, res):
    """What `pick` was paid on a ('price', settlement) answer.

    The Polymarket US number, and a Kalshi binary's settlement_value, is the
    long side. pmus_paid pays a yes/long buyer that number and a no/short buyer
    one minus it. A Kalshi event that is not one complement carries each side's
    own contract value; that side is the long buyer of its contract.
    """
    settlement = _price_result(res)
    if settlement is None:
        return None
    book = res[2] if isinstance(res, tuple) and len(res) >= 3 and isinstance(res[2], dict) else None
    if book is not None and pick in book:
        return pmus_paid("a", book[pick])
    return pmus_paid(pick, settlement)


def resolve_combo(legs):
    """'a' if every leg won, 'b' as soon as one has lost, 'void' if a leg was
    cancelled and none lost, ('price', product) when a leg paid a fair price,
    None while any leg is still open and none has lost.

    A loss is final. It settles the basket even when another leg is unresolved:
    a later cancel cannot refund a leg that already lost. The product is what the
    all-win side is paid — 1 for a won leg, the fair price for a price-settled leg.
    """
    if not legs:
        return None
    product = 1.0
    priced = False
    voided = False
    pending = False
    for leg in legs:
        res = _resolve_leg(leg)
        if _price_result(res) is not None:
            product *= price_paid(leg.get("pick"), res)
            priced = True
            continue
        if res is None:
            pending = True
            continue
        if res == "void":
            voided = True
            continue
        if res != leg.get("pick"):
            return "b"
    if pending:
        return None
    if voided:
        return "void"
    if priced:
        return ("price", product)
    return "a"


# ---------------------------------------------------------------------------
# Verified start times for tennis (2026-09-17)
# ---------------------------------------------------------------------------
# Kalshi's tennis markets carry no start. What they carry is an expected END
# (`occurrence_datetime` / expected_expiration_time), measured at +160 to +180 minutes after
# Polymarket's start on 7 matches listed by both venues. fetch_kalshi_venue turns that into a
# start by subtracting three hours — a deliberately early ESTIMATE, good to within minutes in
# practice, but an estimate, and a lead published on one could be a match already under way.
#
# Polymarket cannot supply the missing time either: a Kalshi row only survives the venue
# dedupe when Polymarket does NOT list that contest, so the rows that need a start are
# exactly the ones Polymarket has never heard of.
#
# Tennis Explorer publishes the schedule itself, in Prague time. Measured the same way — 15
# matches it shares with Polymarket — 13 landed within a minute of Polymarket's start once
# converted, and the two that did not were matches Polymarket had moved. That is the same
# job ESPN does for soccer kickoffs, so it is used the same way: a Kalshi tennis row is
# publishable only once this has confirmed when the match actually starts.
TENNIS_TZ = "Europe/Prague"
TENNIS_START_MAX_H = 4          # a start this far from Kalshi's estimate is a different match
_tennis_starts = None


def tennis_schedule_url(day=None):
    """Tennis Explorer's schedule page: today's at the bare URL, another Prague date by
    its year, month and day."""
    if day is None:
        return TENNIS_EXPLORER
    return f"{TENNIS_EXPLORER}?type=all&year={day.year}&month={day.month:02d}&day={day.day:02d}"


def parse_tennis_schedule(h, day):
    """[(player a, player b, start UTC)] from one schedule page for Prague date `day`."""
    from zoneinfo import ZoneInfo
    out, pending = [], None
    for r in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", h):
        if "t-name" not in r:
            continue
        nm = re.search(r'(?is)<td class="t-name"[^>]*>\s*(?:<a[^>]*>)?([^<]{3,40})', r)
        tm = re.search(r'(?is)<td[^>]*class="[^"]*time[^"]*"[^>]*>\s*([0-9]{1,2}:[0-9]{2})', r)
        if not nm:
            continue
        if tm:                                   # first row of the pair carries the time
            pending = (nm.group(1).strip(), tm.group(1))
        elif pending:
            a, t = pending
            pending = None
            hh, mm = (int(x) for x in t.split(":"))
            local = datetime(day.year, day.month, day.day, hh, mm, tzinfo=ZoneInfo(TENNIS_TZ))
            out.append((a, nm.group(1).strip(), local.astimezone(timezone.utc)))
    return out


def tennis_starts(refresh=False, getter=None, today=None):
    """[(player a, player b, start UTC)] from Tennis Explorer's schedule for today AND
    tomorrow (Prague dates). Cached per run.

    Tomorrow's page was added 2026-10-14. With today's alone, a Kalshi match could only be
    confirmed on its own Prague date, so a tennis basket logged the day before its legs
    sat unverified until the first run after Prague midnight -- and a late-evening match
    (Prague's next day starts at 22:00Z) could be confirmed only minutes before it began,
    too close to kickoff for a follower to act on. Tomorrow's page fails soft: without it
    the schedule is today's, exactly as before.
    """
    global _tennis_starts
    if _tennis_starts is not None and not refresh and getter is None:
        return _tennis_starts
    from zoneinfo import ZoneInfo
    get = getter or _get_html
    day = today or datetime.now(ZoneInfo(TENNIS_TZ)).date()
    try:
        h = get(tennis_schedule_url())
    except RuntimeError as e:
        print(f"  ! tennisexplorer schedule: {str(e)[:70]}")
        return []
    out = parse_tennis_schedule(h, day)
    nxt = day + timedelta(days=1)
    try:
        out += parse_tennis_schedule(get(tennis_schedule_url(nxt)), nxt)
    except RuntimeError as e:
        print(f"  ! tennisexplorer schedule for {nxt}: {str(e)[:60]}")
    if getter is None:
        _tennis_starts = out
    return out


def apply_tennis_starts(rows, schedule=None, now=None):
    """Give Kalshi tennis rows a real start time. -> (rows, stats).

    A row keeps Kalshi's estimate and stays unpublishable unless the schedule names the same
    two players and the start it gives sits BEFORE Kalshi's expected end and within
    TENNIS_START_MAX_H of it. A match that has already started is dropped, which is the whole
    point of doing this. Fail-soft: no schedule, no change.
    """
    now = now or datetime.now(timezone.utc)
    sched = tennis_starts() if schedule is None else schedule
    if not sched:
        return rows, dict(matched=0, dropped=0, feed=False)
    kept, matched, dropped = [], 0, 0
    for r in rows:
        if r.get("venue") != "kalshi":
            kept.append(r)
            continue
        try:
            est = datetime.fromisoformat(str(r["start"]))
        except (KeyError, TypeError, ValueError):
            kept.append(r)
            continue
        if est.tzinfo is None:
            est = est.replace(tzinfo=timezone.utc)
        best = None
        for a, b, ko in sched:
            score, flip = pair_match(r["side_a"], r["side_b"], a, b, sport="tennis")
            # Either side of the estimate: three-hours-before-the-expected-end lands a little
            # early as often as a little late, and a one-sided window threw away every match
            # whose real start was the later of the two.
            if score <= 0 or abs(est - ko) > timedelta(hours=TENNIS_START_MAX_H):
                continue
            if best is None or score > best[0]:
                best = (score, ko)
        if not best:
            kept.append(r)                        # unverified: logged, never published
            continue
        ko = best[1]
        if ko <= now:
            dropped += 1                          # under way already
            continue
        matched += 1
        kept.append(dict(r, start=ko.isoformat(), date=ko.strftime("%Y-%m-%d"),
                         start_source="tennisexplorer", venue_start=est.isoformat()))
    return kept, dict(matched=matched, dropped=dropped, feed=True)


def fetch_tennis_fav_band(sport, universe=None):
    """The sport's own favourite band: narrowed for tennis, the full band for MMA."""
    return band_picks(sport, fav_band(sport), universe)


# The comparison window for tennis_fav_band_3h. Fixed 2026-09-25 with the lane.
TENNIS_FAV_3H = timedelta(hours=3)

# The 3-hour lane's own price band, widened 2026-10-04 from the shared 0.77-0.81 to
# 0.70-0.85 (lower bound inclusive, upper exclusive, as band_picks reads every band).
# The lane is tour-specific, and the shared band was cut on every tour's record, so it
# is not this lane's evidence. On the kept tours 0.77-0.81 left about one contest a day
# before the window. The record is not reset again: nothing was logged between
# TENNIS_FAV_KEEP_SINCE and this change, so the record from that clock is this band only.
# BAND_BY_SPORT["tennis"] is unchanged: tennis_fav_band still cuts 0.77-0.81.
# The six basket lanes cut this band, not that one.
TENNIS_3H_BAND = (0.70, 0.85)

# The basket lanes cut their legs from TENNIS_3H_BAND too, from TENNIS_COMBO_BAND_SINCE.
# Unlike the 3-hour lane they DO reset: pm_combo2 logged a 0.77-0.81 basket after
# TENNIS_FAV_KEEP_SINCE, and a basket of wide legs is a different contract, so the five
# lanes on that clock restart here. pm_combo4 keeps its own clock (it left Production
# on 2026-10-03 and has logged nothing since). The tour filter still reads
# TENNIS_FAV_KEEP_SINCE; only the record restarts.
# The moment the wide-leg code reached main (9173481b). First set to 07:30, a guess at
# the deploy; the first run on the new code logged a wide-leg basket at 07:01 that the
# guess would have thrown away.
TENNIS_COMBO_BAND_SINCE = "2026-10-04T06:46:57+00:00"
TENNIS_COMBO_RESET = frozenset({
    "tennis_combo2", "tennis_combo3", "tennis_combo4", "pm_combo2", "pm_combo3",
})
# The five reset notes name this instant. Written with the constant's name so
# the clock stays defined once, next to the reset set; the page has to show
# the time, not the name. The dated change entries carry it too.
for _lane in TENNIS_COMBO_RESET:
    SOURCES[_lane]["note"] = SOURCES[_lane]["note"].replace(
        "TENNIS_COMBO_BAND_SINCE", TENNIS_COMBO_BAND_SINCE)
    SOURCES[_lane]["changes"] = [
        c.replace("TENNIS_COMBO_BAND_SINCE", TENNIS_COMBO_BAND_SINCE)
        for c in SOURCES[_lane].get("changes") or []]
del _lane

# ---------------------------------------------------------------------------
# CRICKET RESET (decided 2026-10-08, by Olu). Every cricket record restarts.
# ---------------------------------------------------------------------------
# The 47-row audit found two Polymarket US entries, Amsterdam Flames at 7c on
# Sep 16 and Belfast Wolves at 11c on Sep 19, whose prices were 48-64c by the
# start and which made up $2,138 of Oddspedia's $2,354 gross, on top of the
# earlier side-swap voids. The record could not be trusted, so it restarts, the
# way the tennis lanes did (TENNIS_COMBO_BAND_SINCE): every row stays on file,
# no settled row changes, the two longshots are not voided, and nothing logged
# before CRICKET_RESET_SINCE counts toward any cricket record, ROI, verdict,
# tile, Production record, home roll or landed tile. Oddspedia stays in
# Production on a record that starts here. The clock is fixed in code because the
# stage file is rewritten by every run: it is the first midnight UTC after this
# change was written (2026-10-11 23:4xZ), not the merge itself, which is not known
# when the code is. A cricket bet logged between the clock and the merge was logged
# under these same rules, unchanged here, so it counts on the new record.
CRICKET_RESET_DECIDED = "2026-10-08"
CRICKET_RESET_SINCE = "2026-10-12T00:00:00+00:00"
# (source, sport) -> the clock its record restarts from.
LANE_RESETS = {
    ("oddspedia", "cricket"): CRICKET_RESET_SINCE,
    ("polymarket", "cricket"): CRICKET_RESET_SINCE,
    ("cricket_consensus", "cricket"): CRICKET_RESET_SINCE,
}
CRICKET_RESET_WHY = (
    "the 47-row audit found two Polymarket US entries (Amsterdam Flames at 7c on Sep 16, "
    "Belfast Wolves at 11c on Sep 19) whose prices were 48-64c by the start and which made "
    "up $2,138 of Oddspedia's $2,354 gross, plus the earlier side-swap voids; the record "
    "could not be trusted, so it restarts. Every row stays on file, no settled row changes "
    "and nothing is voided.")
CRICKET_RESET_LINE = (
    f"RESET {CRICKET_RESET_DECIDED}: this rule's cricket record counts from "
    f"{CRICKET_RESET_SINCE}, and nothing logged before that instant counts toward its "
    f"record, ROI, verdict or Production record. Why: {CRICKET_RESET_WHY}")
for _src, _sport in LANE_RESETS:
    SOURCES[_src]["note"] = SOURCES[_src]["note"].rstrip() + " " + CRICKET_RESET_LINE
    SOURCES[_src]["changes"] = list(SOURCES[_src].get("changes") or []) + [CRICKET_RESET_LINE]
del _src, _sport


def lane_reset_since(source, sport):
    """The clock a lane's record restarts from (LANE_RESETS), or None."""
    return LANE_RESETS.get((source, sport))


def source_reset_since(source):
    """The one clock every sport of a source restarts from, or None.

    A source reset on every sport it covers is judged from that clock wherever
    it is judged as a source (its stamp row). A source reset on one sport of
    several keeps its other sports' bets, so it has no single clock here.
    """
    sports = (SOURCES.get(source) or {}).get("sports") or ()
    clocks = {LANE_RESETS.get((source, sp)) for sp in sports}
    if sports and len(clocks) == 1 and None not in clocks:
        return clocks.pop()
    return None

# FREEZE (2026-10-08). The seven live tennis rules are frozen: band, window, tours
# and construction stay as registered until the planned read. A change after this
# date retires the rule and starts a new one; test_tennis_freeze.py pins the
# constants and the registration text. Each frozen registration carries the line.
TENNIS_FROZEN = "2026-10-08"
TENNIS_FROZEN_LINE = (f"FROZEN {TENNIS_FROZEN}: no further changes to band, window, tours or "
                      "construction until the planned read; a change after this date "
                      "retires the rule and starts a new one.")
TENNIS_FROZEN_RULES = frozenset(
    name for name, meta in SOURCES.items() if meta.get("frozen") == TENNIS_FROZEN)
for _lane in TENNIS_FROZEN_RULES:
    SOURCES[_lane]["note"] = SOURCES[_lane]["note"].rstrip() + " " + TENNIS_FROZEN_LINE
del _lane


def rule_text(name):
    """A registration in full: the current definition, then its dated changes.

    The page prints the two apart (the definition first, the history folded);
    a check on the registration's wording reads them together here.
    """
    meta = SOURCES[name]
    parts = [str(meta.get("note") or "")] + [str(c) for c in (meta.get("changes") or [])]
    return " ".join(p.strip() for p in parts if p and p.strip())


def _combo_leg(row, side, price=None):
    """One basket leg. `tour` travels with it when the resolver stamped one.

    A basket is bought by naming each leg's MARKET to the collection, so the leg keeps
    the player's own Kalshi ticker (`market`, "KXATPMATCH-26OCT10CARAUG-AUG") beside
    the event (`market_id`, which settlement reads), the ask it was cut at (`ask`) and
    whether its start is verified (`start_source`).
    """
    leg = dict(market_id=row["market_id"], pick=side,
               venue=row.get("venue", "polymarket"),
               name=str(row["side_a"] if side == "a" else row["side_b"]),
               start=str(row["start"]))
    market = (row.get("tickers") or {}).get(side)
    if market:
        leg["market"] = str(market)
    if price is not None:
        leg["ask"] = round(float(price), 4)
    if row.get("start_source"):
        leg["start_source"] = str(row["start_source"])
    if row.get("tour") in TENNIS_TIERS or row.get("tour") == "unknown":
        leg["tour"] = row["tour"]
    return leg


def _tennis_start(row):
    """Aware UTC start, or None when the field cannot be read."""
    try:
        start = datetime.fromisoformat(str(row.get("start")))
    except (TypeError, ValueError, AttributeError):
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start


def tennis_start_verified(row):
    """True when this row's start is a real start, not Kalshi's estimate.

    Polymarket US publishes the match start. A Kalshi tennis row has one only
    after Tennis Explorer has confirmed it. Anything else is not verified.
    """
    if not isinstance(row, dict) or not row.get("start"):
        return False
    if row.get("venue") in ("polymarket_us", "polymarket"):
        return True
    return row.get("start_source") == "tennisexplorer"


def tennis_start_window(row, now):
    """'in', 'out', or 'unknown'.

    'in' is a verified start strictly after `now` and at most TENNIS_FAV_3H
    ahead. An unverified start is 'unknown', including when Kalshi's estimate
    sits inside that window. A missing or unreadable start is 'unknown'.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    if not tennis_start_verified(row):
        return "unknown"
    start = _tennis_start(row)
    if start is None:
        return "unknown"
    lead = start - now
    if timedelta(0) < lead <= TENNIS_FAV_3H:
        return "in"
    return "out"


def _estimate_in_window(row, now):
    """True when the stored clock sits inside the 3-hour window.

    This does not verify the clock. It only decides whether a skip is worth
    logging: an estimate hours away is not the mis-timed entry.
    """
    start = _tennis_start(row)
    if start is None:
        return False
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    lead = start - now
    return timedelta(0) < lead <= TENNIS_FAV_3H


def fetch_tennis_fav_band_3h(sport, universe=None, now=None):
    """TENNIS_3H_BAND, inside TENNIS_FAV_3H, on a tour in TENNIS_FAV_KEEP.

    The window is unchanged. A Kalshi start counts only when
    Tennis Explorer has confirmed it; otherwise the window is unknown and the
    bet is skipped. A Polymarket US atp-league row counts as ATP only when
    Kalshi's ATP series lists the same players. tennis_fav_band itself is
    not filtered.
    """
    if sport != "tennis":
        return []
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    uni = universe if universe is not None else (UNIVERSE or {})
    rows = list(uni.get(sport) or [])
    apply_pm_atp_tours(rows, rows)
    near = []
    for r in rows:
        window = tennis_start_window(r, now)
        if window == "unknown":
            if tennis_row_kept(r) and _estimate_in_window(r, now):
                print(f"  tennis_fav_band_3h: skip {r.get('market_id')}: "
                      f"unverified start, window unknown")
            continue
        if window != "in":
            continue
        if not tennis_row_kept(r):
            if r.get("pm_league") == "atp":
                print(f"  tennis_fav_band_3h: skip {r.get('market_id')}: "
                      f"{_pm_atp_skip_reason(r)}")
            continue
        near.append(r)
    return band_picks(sport, TENNIS_3H_BAND, {sport: near})


def fetch_tt_band(sport, universe=None):
    """TT_BAND, table tennis only — a confirmation test of one suspect band (see SOURCES)."""
    return band_picks(sport, TT_BAND, universe)


MLB_STREAK_WINDOW, MLB_HOT, MLB_COLD, MLB_MIN_GAMES = 10, 7, 3, 20
_MLB_GAMES = None


def mlb_games(season=None, refresh=False):
    """Completed regular-season games this season from the MLB Stats API, oldest first:
    [{"start", "home", "away", "home_runs", "away_runs"}]. Cached for the run."""
    global _MLB_GAMES
    if _MLB_GAMES is not None and not refresh:
        return _MLB_GAMES
    now = datetime.now(timezone.utc)
    season = season or now.year
    try:
        d = _get(f"https://statsapi.mlb.com/api/v1/schedule?sportId=1&gameType=R"
                 f"&startDate={season}-03-01&endDate={now.strftime('%Y-%m-%d')}", tries=2, timeout=60) or {}
    except RuntimeError:
        return []
    out = []
    for day in d.get("dates") or []:
        for g in day.get("games") or []:
            h, a = (g.get("teams") or {}).get("home") or {}, (g.get("teams") or {}).get("away") or {}
            if (g.get("status") or {}).get("codedGameState") != "F" or h.get("score") is None or a.get("score") is None:
                continue
            out.append(dict(start=g["gameDate"], home=h["team"]["name"], away=a["team"]["name"],
                            home_runs=h["score"], away_runs=a["score"]))
    out.sort(key=lambda g: g["start"])
    _MLB_GAMES = out
    return out


def mlb_form(games, team, before):
    """(wins in the last MLB_STREAK_WINDOW games, games played this season) for the MLB Stats API
    team best matching `team`, from games that started strictly before `before`."""
    names = {g["home"] for g in games} | {g["away"] for g in games}
    scored = sorted(((_score(team, n, "mlb"), n) for n in names), reverse=True)
    if not scored or scored[0][0] < 0.8 or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return None, 0
    name = scored[0][1]
    cut = before.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M")
    mine = [g for g in games if name in (g["home"], g["away"]) and g["start"][:16] < cut]
    wins = [(g["home_runs"] > g["away_runs"]) == (g["home"] == name) for g in mine]
    return sum(wins[-MLB_STREAK_WINDOW:]), len(mine)


def fetch_mlb_fade_streak(sport, universe=None, games=None):
    """Back the cold team (<= MLB_COLD of its last 10) against a hot one (>= MLB_HOT of 10)."""
    games = mlb_games() if games is None else games
    rows = list(_rule_rows(sport, universe))
    out = []
    for r, ko in rows:
        if ko.tzinfo is None:
            ko = ko.replace(tzinfo=timezone.utc)
        # Only each team's NEXT listed game. Form is read now, so a bet on game 2 or 3 of a series
        # would use form that game 1 is about to change — and repeat the same bet three times.
        # The later games are picked up by later runs, once the games before them are final.
        teams = (r["side_a"], r["side_b"])
        if any(o is not r and o2 < ko and any(_score(t, x, "mlb") >= 0.8 for t in teams for x in (o["side_a"], o["side_b"]))
               for o, o2 in ((o, o2 if o2.tzinfo else o2.replace(tzinfo=timezone.utc)) for o, o2 in rows)):
            continue
        wa, na = mlb_form(games, r["side_a"], ko)
        wb, nb = mlb_form(games, r["side_b"], ko)
        if wa is None or wb is None or min(na, nb) < MLB_MIN_GAMES:
            continue
        if wa <= MLB_COLD and wb >= MLB_HOT:
            out.append(dict(market_id=r["market_id"], pick="a"))
        elif wb <= MLB_COLD and wa >= MLB_HOT:
            out.append(dict(market_id=r["market_id"], pick="b"))
    return out


# ---------------------------------------------------------------------------
# NHL (registered 2026-09-17, before the 2026-27 season starts)
# ---------------------------------------------------------------------------
# Research: 560 games of the 2025-26 season, priced off Kalshi's last hourly candle before
# puck drop, scored after fees against blind baselines.
#   - The moneyline is efficiently priced in every slice (favourite -5.2%, underdog -3.3%,
#     home -4.6%, the 0.60-0.75 band -10.1%). Nothing to bet there.
#   - Form does not travel: backing a team on a 7+/10 win rate returned +0.4% against its
#     price, the same regression to the mean the soccer streak work found.
#   - Rest does. A rested home team against a visitor on the second night of a back-to-back
#     won 64.9% against a 58.3% price (n=74, +7.5%), and it did not decay across the season
#     (+11.1%, -8.5%, +18.7% by period). 74 bets is a hint, not a result, which is what the
#     Sandbox is for. Cutoffs below were fixed before this rule logged anything.
#   - The underdog +1.5 looked strong (+15.7% over October and November) and then died once
#     Kalshi's NHL spread market had traded for a few weeks: -3.7% in December and January,
#     -6.8% from February. That is an early-season pricing artifact, not an edge. It is
#     logged as an OBSERVATION only, to find out whether the softness returns when the
#     market relists each October.
NHL_API = "https://api-web.nhle.com/v1"
NHL_B2B_MAX_DAYS = 1.6           # the second night of a back-to-back
NHL_RESTED_MIN_DAYS = 1.9        # a day off or more
# Kalshi writes five clubs with shorter codes than the NHL does.
NHL_CODES = {"LAK": "LA", "NJD": "NJ", "TBL": "TB", "SJS": "SJ"}
# Preseason games are listed weeks early and quoted at 0.65 on BOTH sides. A pair of asks
# that sums to more than this is a placeholder, not a price, and is not logged.
NHL_MAX_OVERROUND = 1.15
_nhl_schedule = None


def _nhl_tight(m, side):
    """Is this side of a Kalshi market actually quoted (a real bid under a real ask)?"""
    ask = _num(m.get("yes_ask_dollars") if side == "a" else m.get("no_ask_dollars"))
    bid = _num(m.get("yes_bid_dollars") if side == "a" else m.get("no_bid_dollars"))
    return bool(bid is not None and ask is not None and bid > 0 and ask < 1
                and ask - bid <= KALSHI_MAX_SPREAD)


def nhl_schedule(now=None, refresh=False):
    """Every NHL game in the fortnight around today, oldest first, from the NHL's own API:
    [{"start", "home", "away", "state"}] with Kalshi's team codes. Cached for the run.

    Two weeks is the whole requirement: the rule needs yesterday's games (to know who is on
    a back-to-back) and the next few days (the games being priced)."""
    global _nhl_schedule
    if _nhl_schedule is not None and not refresh:
        return _nhl_schedule
    now = now or datetime.now(timezone.utc)
    out, seen = [], set()
    for back in (7, 0):
        day = (now - timedelta(days=back)).strftime("%Y-%m-%d")
        try:
            d = _get(f"{NHL_API}/schedule/{day}", tries=2, timeout=30) or {}
        except RuntimeError:
            continue
        for week in d.get("gameWeek") or []:
            for g in week.get("games") or []:
                if g.get("id") in seen:
                    continue
                seen.add(g.get("id"))
                code = lambda t: NHL_CODES.get(str(t.get("abbrev")), str(t.get("abbrev")))
                try:
                    start = datetime.fromisoformat(str(g["startTimeUTC"]).replace("Z", "+00:00"))
                except (KeyError, TypeError, ValueError):
                    continue
                out.append(dict(start=start, home=code(g.get("homeTeam") or {}),
                                away=code(g.get("awayTeam") or {}),
                                state=str(g.get("gameState") or "")))
    _nhl_schedule = sorted(out, key=lambda g: g["start"])
    return _nhl_schedule


def nhl_rest_days(games, team, before):
    """Days between `team`'s previous game and `before`, or None when the schedule does not
    reach back far enough to say (the first days of a season, or a missing feed)."""
    prev = [g["start"] for g in games
            if g["start"] < before and team in (g["home"], g["away"])]
    if not prev:
        return None
    return (before - max(prev)).total_seconds() / 86400


def fetch_nhl(horizon_days=4, now=None, stats=None, schedule=None):
    """{"nhl_rest": [moneyline rows], "nhl_pl": [puck-line rows]} from Kalshi's open NHL
    markets, each row tied to the NHL's own scheduled start.

    Side A of a moneyline row is whichever side kalshi_sides calls A — the same mapping
    settlement uses — so a bet cannot change meaning between being placed and being graded.
    The puck-line row is the FAVOURITE's "wins by over 1.5" market: Yes is the favourite
    covering, No is the underdog +1.5.
    """
    now = now or datetime.now(timezone.utc)
    horizon = now + timedelta(days=horizon_days)
    games = nhl_schedule(now) if schedule is None else schedule
    stats = stats if stats is not None else {}
    out = {"nhl_rest": [], "nhl_pl": []}

    def game_for(codes, est):
        """The NHL game a Kalshi event is about: same two clubs, starting within a day."""
        best = None
        for g in games:
            if {g["home"], g["away"]} != set(codes) or abs((g["start"] - est).days) > 1:
                continue
            if best is None or abs(g["start"] - est) < abs(best["start"] - est):
                best = g
        return best

    events = {}
    for m in _kalshi_open("KXNHLGAME") + _kalshi_open("KXNHLSPREAD"):
        events.setdefault(str(m.get("event_ticker") or ""), []).append(m)
    for et, ms in events.items():
        series = et.split("-")[0]
        est = kalshi_date(et)
        try:
            est = datetime.fromisoformat(f"{est}T00:00:00+00:00")
        except (TypeError, ValueError):
            continue
        stats["listed"] = stats.get("listed", 0) + 1
        if series == "KXNHLGAME":
            sides = kalshi_sides(et, ms)
            by_side = {sides.get(_kalshi_code(m)): m for m in ms if sides.get(_kalshi_code(m)) in ("a", "b")}
            if len(by_side) != 2:
                continue
            g = game_for([_kalshi_code(m) for m in by_side.values()], est)
            if not g or not (now < g["start"] <= horizon):
                continue
            pa, pb = _num(by_side["a"].get("yes_ask_dollars")), _num(by_side["b"].get("yes_ask_dollars"))
            if pa is None or pb is None or pa + pb > NHL_MAX_OVERROUND:
                continue          # preseason books quote both sides at 0.65: not a price
            code_of = {_kalshi_code(m): k for k, m in by_side.items()}
            home_side = code_of.get(g["home"])
            label = (f"{_kalshi_name(by_side['b' if home_side == 'a' else 'a'])} at "
                     f"{_kalshi_name(by_side[home_side])}") if home_side else \
                    f"{_kalshi_name(by_side['a'])} v {_kalshi_name(by_side['b'])}"
            out["nhl_rest"].append(dict(
                sport="nhl_rest", venue="kalshi", market_id=et, label=label,
                side_a=_kalshi_name(by_side["a"]), side_b=_kalshi_name(by_side["b"]),
                code_a=_kalshi_code(by_side["a"]), code_b=_kalshi_code(by_side["b"]),
                price_a=pa, price_b=pb, price_draw=None,
                tradeable={s: _nhl_tight(by_side[s], s) for s in ("a", "b")},
                untraded=not any(_nhl_tight(by_side[s], s) for s in ("a", "b")),
                start=g["start"].isoformat(), date=g["start"].strftime("%Y-%m-%d"),
                volume=0.0, nhl_home=g["home"], nhl_away=g["away"], start_source="nhl",
                url=f"https://kalshi.com/markets/{series.lower()}"))
        else:
            cover = [m for m in ms if "over 1.5" in str(m.get("yes_sub_title") or "")]
            if len(cover) != 2:
                continue
            g = game_for([re.sub(r"\d+$", "", _kalshi_code(m)) for m in cover], est)
            if not g or not (now < g["start"] <= horizon):
                continue
            priced = [(m, _num(m.get("yes_ask_dollars")), _num(m.get("no_ask_dollars"))) for m in cover]
            if any(p is None or n is None for _m, p, n in priced):
                continue
            m, ya, na = max(priced, key=lambda x: x[1])                   # the favourite's market
            if ya + na > NHL_MAX_OVERROUND:
                continue
            out["nhl_pl"].append(dict(
                sport="nhl_pl", venue="kalshi_binary", market_id=m["ticker"],
                label=str(m.get("yes_sub_title") or m["ticker"])[:90],
                side_a="Yes", side_b="No", price_a=ya, price_b=na, price_draw=None,
                tradeable={"a": _nhl_tight(m, "a"), "b": _nhl_tight(m, "b")},
                untraded=not (_nhl_tight(m, "a") or _nhl_tight(m, "b")),
                start=g["start"].isoformat(), date=g["start"].strftime("%Y-%m-%d"),
                volume=0.0, nhl_home=g["home"], nhl_away=g["away"], start_source="nhl",
                url=f"https://kalshi.com/markets/{series.lower()}"))
    return out


def fetch_nhl_rest_edge(sport, universe=None, schedule=None):
    """Back the HOME team where it has had a day off or more and the visitor played last
    night. Rest is known from the schedule days ahead; nothing here reads form."""
    games = nhl_schedule() if schedule is None else schedule
    out = []
    for r, ko in _rule_rows(sport, universe):
        if ko.tzinfo is None:
            ko = ko.replace(tzinfo=timezone.utc)
        home, away = r.get("nhl_home"), r.get("nhl_away")
        rest_h, rest_a = nhl_rest_days(games, home, ko), nhl_rest_days(games, away, ko)
        if rest_h is None or rest_a is None:
            continue
        if rest_h >= NHL_RESTED_MIN_DAYS and rest_a <= NHL_B2B_MAX_DAYS:
            pick = "a" if r.get("code_a") == home else "b" if r.get("code_b") == home else None
            if pick:
                out.append(dict(market_id=r["market_id"], pick=pick))
    return out


def fetch_nhl_dog_pl(sport, universe=None):
    """Back the underdog +1.5 (No on the favourite winning by over 1.5) on every listed game.
    An observation, not a candidate rule — see the note above."""
    return [dict(market_id=r["market_id"], pick="b") for r, _ko in _rule_rows(sport, universe)]


# ---------------------------------------------------------------------------
# Daily commodities (registered 2026-09-18)
# ---------------------------------------------------------------------------
# Kalshi lists a daily ladder of "Above $X" strikes on WTI, Brent, gold, silver, copper,
# natural gas and AAA retail gasoline. Research over 61 days (2026-07-13 to 09-17), pricing
# every sampled strike 6h before close — the lead this domain already logs at:
#   - The market is EFFICIENT where it is normally traded. Backing whichever side the market
#     favours won 87.7% against an 87.5% price: the spread and the fee, nothing else.
#   - The favourite-longshot bias is real in mid-price — 5c longshots landed 2-4% — but the
#     spread swallows it: the 0.90-0.97 band returned -1.3%.
#   - The FAR TAIL is the exception. Sides priced 0.97-0.995 won 99.3% against 98.3% priced
#     (+1.0% after fees), on 778 bets over 224 day-commodity clusters. Clustered by day and
#     resampled 4,000 times, the ROI interval was +0.3% to +1.5% and no resampled world lost
#     money. It held in both halves (+1.4%, +0.8%) and at every band from 0.95 up.
# Only 46% of sampled strikes had a two-sided book; an untraded strike quotes 0.99 against a
# 1c bid, and reading that as a price is what made natural gas look like a 30-point edge. The
# spread gate in fetch_kalshi_binary is therefore load-bearing here, not hygiene.
#
# WHAT THIS RULE IS: selling the far tail for a penny. Five of 778 bets lost, each costing
# ~60 wins, and two months contained no commodity shock. That is exactly the shape that looks
# good until it does not, which is why it is logged and measured rather than traded.
CMD_BAND = (0.97, 0.995)


# ---------------------------------------------------------------------------
# AAA gasoline no-change rule — pre-registered 2026-09-21
# ---------------------------------------------------------------------------
# Replaces the far-tail rule, which backed the near-certain side of every strike on every
# ladder: 200-360 bets a day for a penny each. This makes at most ONE bet a day, at prices
# where a win pays 25% or more.
#
# How it was found, stated in full because it decides how far to trust it. The national AAA
# average moves slowly and keeps moving the same way: over 68 days it went the same direction
# as the day before 78% of the time (z +4.5), the only one of seven daily commodities to do so.
# A rule was pre-registered to bet that the trend CONTINUES, and it failed its backtest:
# -18.0% following on 39 bets (-12.5% and -24.4% in the two halves), +2.4% fading. The market
# already prices the trend, and better — pump prices follow wholesale gasoline with a lag, and
# a model that only reads gas's own past cannot see that.
#
# This rule is the variant that projects NO change: tomorrow at yesterday's figure. It ran
# +15.0% following and -21.3% fading on 34 bets (z +1.00) — the two directions disagreeing
# cleanly, the shape a real signal has. The claim is that the market over-extrapolates the gas
# trend. But it was found by trying a second version after the first failed, so it is an
# in-sample result, not evidence. The forward record is the test.
#
# The rule is the backtested variant exactly: the projection is yesterday's figure; sigma is
# the residual sd of today's change on yesterday's, fitted on days strictly before; the
# chance of a strike is Phi((projection - strike) / sigma); the bet is the side beating its
# ask by 5c after the Kalshi fee, asks 0.25-0.80, on a two-sided book; one strike a day, the
# largest edge; and only in the last hours before the ladder closes, which is when the
# backtest priced it (02:00 UTC, the ladder closing 03:59) and when the book is deepest.
GAS_SERIES = "KXAAAGASD"          # the national average; the 21 state series move with it
GAS_EDGE = 0.05
GAS_BAND = (0.25, 0.80)
GAS_MIN_HIST = 14
GAS_WINDOW_H = 4
_gas_hist = None


def gas_history(refresh=False):
    """[(date, value)] of the national AAA average from Kalshi's settled daily ladders.

    Sorted by DATE. Sorted by event ticker it reads AUG before JUL, which is how the first
    backtest of this rule fitted itself on future days and printed a fake +33.6%.
    """
    global _gas_hist
    if _gas_hist is not None and not refresh:
        return _gas_hist
    out, cur = {}, None
    for _ in range(3):
        q = {"series_ticker": GAS_SERIES, "with_nested_markets": "true", "limit": 200}
        if cur:
            q["cursor"] = cur
        try:
            d = _get("https://api.elections.kalshi.com/trade-api/v2/events?" + urllib.parse.urlencode(q),
                     tries=2, timeout=30)
        except RuntimeError:
            break
        for e in (d or {}).get("events") or []:
            ms = e.get("markets") or []
            vals = {m.get("expiration_value") for m in ms if m.get("expiration_value") not in (None, "")}
            if ms and len(vals) == 1:
                try:
                    out[max(str(m.get("close_time") or "") for m in ms)[:10]] = float(vals.pop())
                except ValueError:
                    pass
        cur = (d or {}).get("cursor")
        if not cur:
            break
    _gas_hist = sorted(out.items())
    return _gas_hist


def _gas_sigma(vals):
    """Residual sd of today's change on yesterday's (slope through the origin), or None."""
    d = [vals[i] - vals[i - 1] for i in range(1, len(vals))]
    pairs = [(d[i - 1], d[i]) for i in range(1, len(d))]
    if len(pairs) < GAS_MIN_HIST:
        return None
    sxx = sum(a * a for a, _ in pairs)
    lam = sum(a * b for a, b in pairs) / sxx if sxx else 0.0
    res = [b - lam * a for a, b in pairs]
    return math.sqrt(sum(r * r for r in res) / (len(res) - 1))


def fetch_gas_nochange(sport, universe=None, history=None, now=None):
    """At most one bet a day on the national AAA ladder: the strike yesterday's figure misprices most."""
    now = now or datetime.now(timezone.utc)
    rows = [r for r in ((universe if universe is not None else (UNIVERSE or {})).get(sport) or [])
            if r.get("series") == GAS_SERIES and (r.get("market") or {}).get("strike_type") == "greater"]
    if not rows:
        return []
    hist = sorted(gas_history() if history is None else history)   # by date, whatever it arrived as
    by_day, out = {}, []
    for r in rows:
        by_day.setdefault(r["date"], []).append(r)
    for day, ladder in sorted(by_day.items()):
        try:
            close = datetime.fromisoformat(str(ladder[0]["market"]["close_time"]).replace("Z", "+00:00"))
            prev = (datetime.fromisoformat(day) - timedelta(days=1)).strftime("%Y-%m-%d")
        except (KeyError, ValueError, TypeError):
            continue
        if not (close - timedelta(hours=GAS_WINDOW_H) <= now < close):
            continue                            # only in the last hours before the ladder closes
        prior = [(dt, v) for dt, v in hist if dt < day]
        if not prior or prior[-1][0] != prev:
            continue                            # yesterday's figure is not out: never guess it
        sd = _gas_sigma([v for _dt, v in prior])
        if not sd:
            continue
        proj, best = prior[-1][1], None
        for r in ladder:
            try:
                p_yes = 0.5 * (1 + math.erf((proj - float(r["market"]["floor_strike"])) / sd / math.sqrt(2)))
            except (KeyError, TypeError, ValueError):
                continue
            for side, p_mod, ask in (("a", p_yes, r.get("price_a")), ("b", 1 - p_yes, r.get("price_b"))):
                if ask is None or not (r.get("tradeable") or {}).get(side):
                    continue
                if not GAS_BAND[0] <= ask <= GAS_BAND[1]:
                    continue
                edge = p_mod - ask - 0.07 * ask * (1 - ask)
                if edge >= GAS_EDGE and (best is None or edge > best[0]):
                    best = (edge, r["market_id"], side)
        if best:
            out.append(dict(market_id=best[1], pick=best[2]))
    return out


def fetch_cmd_tail(sport, universe=None):
    """Back the near-certain side of a daily commodity strike, priced in CMD_BAND."""
    lo, hi = CMD_BAND
    out = []
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        for side in ("a", "b"):
            p = r.get(f"price_{side}")
            if p is None or not (r.get("tradeable") or {}).get(side):
                continue
            if lo <= p <= hi:
                out.append(dict(market_id=r["market_id"], pick=side))
                break                      # one bet per strike: the two sides cannot both win
    return out


def fetch_cmd_market(sport, universe=None):
    """The Kalshi price on every listed daily commodity strike — never a bet, the population
    the tail rule is judged against."""
    rows = (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
    return [dict(market_id=r["market_id"], prob_a=r.get("mid_a", r["price_a"])) for r in rows]


def fetch_goals_market(sport, universe=None):
    """The Kalshi midpoint on every listed goals market — never a bet (edge 0 by construction)."""
    rows = (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
    return [dict(market_id=r["market_id"], prob_a=r.get("mid_a", r["price_a"])) for r in rows]


CORNER_FRAGS = {"EPL": "Premier League", "LALIGA": "La Liga", "SERIEA": "Serie A",
                "BUNDESLIGA": "Bundesliga", "LIGUE1": "Ligue 1", "MLS": "MLS",
                "UCL": "Champions League", "LIGAMX": "Liga MX"}
CORNERS_LEAD_H = 4              # the research priced the last book before kickoff
CORNERS_EDGE = 0.05             # pre-registered: model beats the No ask by 5c after fees
CORNERS_MIN_GAMES = 5
CORNERS_DISP = {"total": 1.28, "team": 1.74}     # variance / mean, ESPN 7,631 matches


def fetch_kalshi_corners(horizon_days=4, fixtures=None, now=None, stats=None, events_by_series=None):
    """Kalshi total-corner ("N+ corners") and team-corner ("Team: N+") rungs as yes/no rows, each
    tied to its ESPN league fixture. Side a = Yes (N or more), side b = No."""
    now = now or datetime.now(timezone.utc)
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    upcoming = [(ko, f) for ko, f in _upcoming_espn(fixtures, now, horizon_days)
                if f.get("comp", "league") == "league"]
    rows, listed = [], 0
    for frag, league in CORNER_FRAGS.items():
        for kind, series in (("total", f"KX{frag}CORNERS"), ("team", f"KX{frag}TCORNERS")):
            for ev in _kalshi_open_events(series, events_by_series):
                hit = _espn_fixture_for(ev, upcoming)
                for m in ev.get("markets") or []:
                    sub_ = str(m.get("yes_sub_title") or "")
                    mm = re.search(r"(\d+)\+", sub_)
                    if not mm or str(m.get("status", "")).lower() not in ("active", "open"):
                        continue
                    listed += 1
                    if not hit:
                        continue
                    ko, f = hit
                    n = int(mm.group(1))
                    extra = dict(corner_kind=kind, corner_n=n)
                    if kind == "team":
                        who = sub_.split(":")[0]
                        sh, sa = _score(who, f["home"], "soccer"), _score(who, f["away"], "soccer")
                        if max(sh, sa) < 0.5 or sh == sa:
                            continue
                        team, opp = (f["home"], f["away"]) if sh > sa else (f["away"], f["home"])
                        extra.update(team=team, opponent=opp)
                        label = f"{f['home']} v {f['away']}: {team} {n}+ corners"
                    else:
                        label = f"{f['home']} v {f['away']}: {n}+ corners"
                    row = _yes_no_row(m, "soccer_corners", label, ko, f, league, series, **extra)
                    if row:
                        rows.append(row)
    rows.sort(key=lambda r: r["start"])
    if stats is not None:
        stats["listed"] = listed
        stats["priced"] = sum(1 for r in rows if not r["untraded"])
    return rows


def corner_form(fixtures, team, before, window=10):
    """(avg corners won, avg corners conceded, games) over `team`'s last `window` competitive games
    with corners reported, strictly before `before`."""
    games = []
    for f in fixtures:
        if (not f.get("played") or f.get("home_corners") is None or f.get("away_corners") is None
                or not f.get("competitive", True) or team not in (f.get("home"), f.get("away"))
                or not f.get("kickoff")):
            continue
        try:
            ko = datetime.fromisoformat(str(f["kickoff"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if ko < before:
            won, conc = ((f["home_corners"], f["away_corners"]) if f["home"] == team
                         else (f["away_corners"], f["home_corners"]))
            games.append((ko, won, conc))
    games.sort()
    last = games[-window:]
    if not last:
        return None, None, 0
    return sum(g[1] for g in last) / len(last), sum(g[2] for g in last) / len(last), len(last)


def nb_at_least(n, mean, disp):
    """P(X >= n), negative binomial with this mean and variance = disp x mean (Poisson at disp 1)."""
    if mean <= 0:
        return 0.0 if n > 0 else 1.0
    if disp <= 1.0001:
        return 1 - sum(math.exp(-mean) * mean ** k / math.factorial(k) for k in range(n))
    p = 1 / disp
    r = mean * p / (1 - p)
    pmf = lambda k: math.exp(math.lgamma(k + r) - math.lgamma(k + 1) - math.lgamma(r)
                             + r * math.log(p) + k * math.log(1 - p))
    return 1 - sum(pmf(k) for k in range(n))


def corners_model(fixtures, r, ko):
    """The form model's P(N+ corners) for one corners row, or None without enough history."""
    def side(team, opp):
        w, _c, n1 = corner_form(fixtures, team, ko)
        _w, c, n2 = corner_form(fixtures, opp, ko)
        if n1 < CORNERS_MIN_GAMES or n2 < CORNERS_MIN_GAMES:
            return None
        return (w + c) / 2
    if r.get("corner_kind") == "team":
        lam = side(r.get("team"), r.get("opponent"))
    else:
        lh, la = side(r.get("espn_home"), r.get("espn_away")), side(r.get("espn_away"), r.get("espn_home"))
        lam = None if lh is None or la is None else lh + la
    if lam is None:
        return None
    return nb_at_least(int(r["corner_n"]), lam, CORNERS_DISP[r.get("corner_kind", "total")])


def corners_fixture_key(row):
    """One match across total/team corners series and every threshold.

    Kalshi's second ticker token identifies the dated fixture; the first token
    differs between CORNERS and TCORNERS, and the last is the threshold/team.
    ESPN names and UTC date are a fallback for rows without a Kalshi ticker.
    """
    route = row.get("route") or {}
    ticker = str(row.get("market_id") or route.get("market") or row.get("event") or "").upper()
    m = re.match(r"^KX[A-Z0-9]*CORNERS-([^-]+)(?:-|$)", ticker)
    if m:
        return "kalshi:" + m.group(1)
    home, away = row.get("espn_home") or row.get("home"), row.get("espn_away") or row.get("away")
    try:
        day = datetime.fromisoformat(str(row.get("start") or row.get("kickoff")).replace("Z", "+00:00")).astimezone(timezone.utc).date().isoformat()
    except (ValueError, TypeError, OverflowError):
        return None
    if home and away:
        return "fixture:" + day + "|" + "|".join(sorted(" ".join(str(t).casefold().split()) for t in (home, away)))
    return None


def fetch_corners_under(sport, universe=None, fixtures=None, now=None):
    """One selection per match: highest model edge after the No ask and fee.

    All total and team thresholds compete together. Ties use lower ask then
    ticker, independent of venue row order. The publisher locks the first entry.
    """
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    now = now or datetime.now(timezone.utc)
    candidates = {}
    for r, ko in _rule_rows(sport, universe):
        if not (now < ko <= now + timedelta(hours=CORNERS_LEAD_H)):
            continue
        if r.get("untraded") or not (r.get("tradeable") or {}).get("b"):
            continue
        key = corners_fixture_key(r)
        if key is None:
            continue
        p = corners_model(fixtures, r, ko)
        if p is None:
            continue
        no_ask = float(r["price_b"])
        # Match the publisher's betting price band before selecting a winner.
        if not 0.05 <= no_ask <= 0.95:
            continue
        fee = 0.07 * no_ask * (1 - no_ask)
        edge = (1 - p) - no_ask - fee
        if edge >= CORNERS_EDGE:
            rank = (-edge, no_ask, str(r["market_id"]))
            if key not in candidates or rank < candidates[key][0]:
                candidates[key] = (rank, dict(market_id=r["market_id"], pick="b"))
    return [entry[1] for _, entry in sorted(candidates.items())]


def corners_selections(sport, universe=None, fixtures=None, now=None, kind=None, ucl=None):
    """[(under_edge, row)] — the under model's choice for each match, strongest first.

    The same model, window and 5c bar as corners_under, restricted to one corner `kind`
    ("total" / "team") and, with `ucl`, to (True) or away from (False) the Champions League.
    One rung per match: the largest under edge, then the lower No ask, then the ticker.
    """
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    now = now or datetime.now(timezone.utc)
    best = {}
    for r, ko in _rule_rows(sport, universe):
        if kind and r.get("corner_kind", "total") != kind:
            continue
        if ucl is not None and (r.get("league") == "Champions League") != ucl:
            continue
        if not (now < ko <= now + timedelta(hours=CORNERS_LEAD_H)):
            continue
        key = corners_fixture_key(r)
        if key is None:
            continue
        p = corners_model(fixtures, r, ko)
        if p is None:
            continue
        no_ask = float(r["price_b"])
        edge = (1 - p) - no_ask - 0.07 * no_ask * (1 - no_ask)
        if edge < CORNERS_EDGE:
            continue
        rank = (-edge, no_ask, str(r["market_id"]))
        if key not in best or rank < best[key][0]:
            best[key] = (rank, edge, r)
    return [(e, r) for _rk, e, r in sorted(best.values(), key=lambda x: x[0])]


def _corner_pick(r, side):
    """A row the publisher can bet on `side`: a tradeable book and a price inside the band."""
    price = r.get("price_a") if side == "a" else r.get("price_b")
    return (not r.get("untraded") and (r.get("tradeable") or {}).get(side)
            and price is not None and 0.05 <= float(price) <= 0.95)


def fetch_corners_total_under(sport, universe=None, fixtures=None, now=None):
    """NO on the match-total rung the under model picks, outside the Champions League."""
    return [dict(market_id=r["market_id"], pick="b", detail=f"under edge {e:+.3f}")
            for e, r in corners_selections(sport, universe, fixtures, now, kind="total", ucl=False)
            if _corner_pick(r, "b")]


def fetch_corners_ucl_fade(sport, universe=None, fixtures=None, now=None):
    """YES on the Champions League match-total rung the under model picks."""
    return [dict(market_id=r["market_id"], pick="a", detail=f"fading an under edge of {e:+.3f}")
            for e, r in corners_selections(sport, universe, fixtures, now, kind="total", ucl=True)
            if _corner_pick(r, "a")]


def fetch_corners_team_fade(sport, universe=None, fixtures=None, now=None):
    """YES on the team rung the under model picks, any league."""
    return [dict(market_id=r["market_id"], pick="a", detail=f"fading an under edge of {e:+.3f}")
            for e, r in corners_selections(sport, universe, fixtures, now, kind="team")
            if _corner_pick(r, "a")]


# Corners total · favourite-side NO (v2), registered 2026-11-06 (Olu). Every number fixed before the first entry.
CFN_FAV_MIN = 0.55            # de-vigged favourite win probability on the match's own Kalshi 1X2 board
CFN_NO_MIN = 0.60             # the rung's No ask
CFN_NO_FLOOR = 0.30           # never a No under this
CFN_NO_MAX = 0.95             # the corners lanes' ceiling: a lowest qualifying rung above it skips the match
CFN_NO_SPREAD = 0.05          # the No book: ask - bid, with the No bid = 1 - the Yes ask
CFN_BID_UNDER = 0.02          # the maker bid rests this far under the No ask
# This run's skips, {fixture key: dict(label, start, league, reason)}; sandbox_track keeps them (lane_skips).
LANE_SKIPS = {}


def note_skip(name, key, **row):
    LANE_SKIPS.setdefault(name, {})[key] = row


def take_skips():
    out = {k: dict(v) for k, v in LANE_SKIPS.items()}
    LANE_SKIPS.clear()
    return out


def kalshi_1x2(universe, corner_row):
    """(home, draw, away) de-vigged from the match's own Kalshi GAME board, or None when there is none. The board is
    found by the corners ticker's own event code: KXEPLCORNERS-26NOV08ARSCHE -> KXEPLGAME-26NOV08ARSCHE."""
    m = re.match(r"^KX([A-Z0-9]+?)T?CORNERS-([^-]+)", str(corner_row.get("market_id") or "").upper())
    if not m:
        return None
    game = f"KX{m.group(1)}GAME-{m.group(2)}"
    rows = (universe if universe is not None else (UNIVERSE or {})).get("soccer") or []
    b = next((r for r in rows if r.get("venue") == "kalshi" and str(r.get("market_id")) == game), None)
    if not b or not all(b.get(k) for k in ("price_a", "price_b", "price_draw")):
        return None
    pa, pb, pd = float(b["price_a"]), float(b["price_b"]), float(b["price_draw"])
    tot = pa + pd + pb
    return (pa / tot, pd / tot, pb / tot)


def cfn_spread(r):
    """The No book's width: the No ask less the No bid (1 - the Yes ask)."""
    return round(float(r["price_b"]) + float(r["price_a"]) - 1, 4)


def cfn_rung(rows):
    """(the match's rung, or None, and why not). Locked 2026-11-06 (Olu, A): the LOWEST N whose No ask is 0.60 or more
    (with a No book 5c or tighter and a quote on both sides); if that rung's No is above 0.95, the corners lanes'
    ceiling, the match is skipped. The cheapest No at or above 60c."""
    ok = [r for r in rows if r.get("price_b") is not None and r.get("price_a") is not None and not r.get("untraded")
          and (r.get("tradeable") or {}).get("b") and float(r["price_b"]) >= CFN_NO_MIN - 1e-9
          and cfn_spread(r) <= CFN_NO_SPREAD + 1e-9]
    if not ok:
        return None, "no rung with a No ask of 0.60 or more and a No book 5c or tighter"
    r = min(ok, key=lambda r: (int(r["corner_n"]), str(r["market_id"])))
    if float(r["price_b"]) > CFN_NO_MAX + 1e-9:
        return None, f"the lowest 0.60+ rung ({r['corner_n']}+) has a No ask of {float(r['price_b']):.2f}, over 0.95"
    if float(r["price_b"]) < CFN_NO_FLOOR - 1e-9:
        return None, "a No under 0.30"
    return r, None


def fetch_corners_fav_no(sport, universe=None, now=None):
    """NO on one match-total rung of a match whose own 1X2 board has a 0.55+ favourite (see SOURCES). Retired 2026-12-04."""
    return _corners_fav_rung(sport, universe, now, "corners_fav_no", "b", need_fav=True)


def fetch_corners_fav_fade(sport, universe=None, now=None):
    """YES at the real Yes ask on the rung corners_fav_no would have picked (2026-12-04, Olu): the same selection, the other side."""
    return _corners_fav_rung(sport, universe, now, "corners_fav_fade", "a", need_fav=True)


def fetch_corners_fav_fade_all(sport, universe=None, now=None):
    """The fade's control: the same rung rule and the Yes ask, every match, no favourite filter."""
    return _corners_fav_rung(sport, universe, now, "corners_fav_fade_all", "a", need_fav=False)


def _corners_fav_rung(sport, universe, now, lane, pick, need_fav):
    now = now or datetime.now(timezone.utc)
    by_match = {}
    for r, ko in _rule_rows(sport, universe):
        if r.get("corner_kind", "total") != "total" or not (now < ko <= now + timedelta(hours=CORNERS_LEAD_H)):
            continue
        key = corners_fixture_key(r)
        if key:
            by_match.setdefault(key, []).append(r)
    out = []
    for key, rows in sorted(by_match.items()):
        r0 = rows[0]
        skip = lambda why: note_skip(lane, key, label=f'{r0.get("espn_home")} v {r0.get("espn_away")}',  # noqa: E731
                                     league=r0.get("league"), start=r0.get("start"), reason=why, at=now.isoformat())
        fav = None
        if need_fav:
            board = kalshi_1x2(universe, r0)
            if board is None:
                skip("no Kalshi 1X2 board for the match")
                continue
            fav = max(board[0], board[2])
            if fav < CFN_FAV_MIN - 1e-9:
                skip(f"no clear favourite: {fav:.2f} de-vigged, under {CFN_FAV_MIN:.2f}")
                continue
        r, why = cfn_rung(rows)
        if r is None:
            skip(why)
            continue
        side = "No" if pick == "b" else "Yes"
        out.append(dict(market_id=r["market_id"], pick=pick,
                        detail=(f"favourite {fav:.2f} · " if fav is not None else "") + f"{r['corner_n']}+ corners · {side} ask {float(r['price_' + pick]):.2f}"))
    return out


def fetch_corners_market(sport, universe=None):
    """The Kalshi midpoint on every listed corners rung — never a bet."""
    rows = (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
    return [dict(market_id=r["market_id"], prob_a=r.get("mid_a", r["price_a"])) for r in rows]


# ---------------------------------------------------------------------------
# Cup mismatch over 1.5 — pre-registered 2026-09-21
# ---------------------------------------------------------------------------
# A cup can pair a top-flight club with a side three divisions below it. The claim is that a
# mismatch produces goals and the market prices a cup tie's goals too much like a league
# match's. The mismatch is read from the tie's OWN match-winner markets, in the same run as
# the over-1.5 price, so nothing here is known only after kickoff and nothing is fitted.
#
# The threshold is set on the mechanism, before any result was looked at: the favourite's
# own win price at the midpoint, 0.70 or more. A draw takes a fifth to a quarter of a soccer
# match, so a side priced 0.70 outright leaves its opponent roughly 5-10%. There is no cap
# on the over-1.5 price. The idea came from Taça de Portugal overs priced 0.70-0.77, and
# capping to that band would fit the rule to the one sample it was found in.
CUP_MISMATCH_FAV = 0.70


def _fixture_code(r):
    """('Taça de Portugal', '26SEP19IMOTON'): one tie's markets share this across series."""
    return (r.get("league"), (str(r.get("market_id") or "").split("-") + ["", ""])[1])


def fetch_o15_cup_mismatch(sport, universe=None):
    """Back over 1.5 in a cup tie where one side is priced CUP_MISMATCH_FAV+ to win outright."""
    uni = universe if universe is not None else (UNIVERSE or {})
    # The tie's match-winner markets are the +0.5 domain's rows: "X to win", Yes = X wins.
    # Read only from a real book. An empty one (a 0.80 ask over no bid, as the Copa del Rey's
    # preliminary round sat five days out) has a midpoint that is pure placeholder, and one
    # of those reading 0.70+ beside a properly priced over would invent a mismatch.
    wins = {}
    for r in uni.get(sport.replace("soccer_o15", "soccer_p05")) or []:
        p = r.get("mid_a", r.get("price_a"))
        if p is not None and not r.get("untraded") and (r.get("tradeable") or {}).get("a", True):
            wins.setdefault(_fixture_code(r), []).append(float(p))
    return [dict(market_id=r["market_id"], pick="a") for r, _ko in _rule_rows(sport, universe)
            if max(wins.get(_fixture_code(r)) or [0.0]) >= CUP_MISMATCH_FAV]


# ---------------------------------------------------------------------------
# Over 1.5, RANKED — pre-registered 2026-09-24
# ---------------------------------------------------------------------------
# Every other over-1.5 rule here is a THRESHOLD: it takes every match clearing a bar and
# lands on their average. On five seasons that average is 81.4%, against a Kalshi ask that
# has averaged 0.850 and so demands 85% — losing by construction before any bad luck, which
# is what o15_form_l10's live -10.4% on 25 bets is.
#
# This one RANKS instead. On 401 matchdays with 20+ candidates (median pool 45 games, which
# is an ordinary international or midweek slate), taking every candidate hit 77.0%, the top
# 10 hit 80.8%, the top 2 hit 82.7% and the top 1 hit 84.5%. Ranking is worth about 7.5pp
# over taking the field, and no threshold rule can collect it.
#
# WHAT IT RANKS ON, AND WHY NOT THE OBVIOUS THING. Goals come from MISMATCHES, not from good
# matches. Over five seasons and 11,153 priced matches, over-1.5 runs 73.7% where the
# favourite is 0.30-0.40 to win and 87.5% where it is 0.80+, rising monotonically the whole
# way; matches with every price above 2.00 go over 1.5 4.67pp LESS often than matches with a
# clear favourite (z -5.79). A competitive marquee tie is the worst over-1.5 candidate on the
# board, not the best. So the rank is the favourite's own de-vigged win probability, read
# from the same fixture's match-winner markets in the same run -- the generalisation of
# o15_cup_mismatch from cups to everything.
#
# AND THE SIGNAL IS ALREADY PRICED, WHICH IS THE POINT OF THE CEILING. Against the market's
# own de-vigged fair, the mismatch buckets sit at +0.81, -0.05, +1.13, +1.08 and -0.58pp --
# nothing reaching z 1.1. Ranking on it beats the field but not the price, so this rule can
# only earn from paying LESS than the ranked candidate is worth. Hence O15_RANK_MAX_ASK: it
# fires on the top O15_RANK_TAKE of a day's board and only under the ceiling. Backtested at
# 0.80 the top 2 return +3.3% and the top 1 +5.7%, against -2.7% and -0.5% at 0.85.
#
# The ceiling leaves a real choice rather than starving the lane: of 191 Kalshi over-1.5 asks
# the Sandbox has logged (median 0.820), 43% sit at or under 0.80, so a 45-game slate still
# offers about 19 candidates to rank.
#
# Judged against the same population every goals rule is: backing Yes on every listed
# over-1.5 market. That is the only question it asks -- whether ranking and a ceiling beat
# taking the board.
O15_RANK_TAKE, O15_RANK_MAX_ASK, O15_RANK_MIN_POOL = 2, 0.80, 6
# A mismatch only makes goals if the underdog LEAKS them. Strong attack against a leaky
# defence scores freely; strong attack against a low block does not, and that fixture is the
# trap this rule would otherwise walk into, because it ranks HIGH on mismatch while being a
# poor over-1.5 bet. Pre-registered as one test on 2026-09-24, from the mechanism rather than
# by searching: within mismatches (fav 0.60+), an underdog that conceded 2+ in 7+ of its last
# 10 gives 83.15% over 1.5 against 80.56% for the rest (+2.59pp, z +1.31) -- nearly twice
# what the mirror-image SCORING form of the underdog was worth (+1.41pp, z +0.67).
#
# The rule takes the EXCLUSION, not the selection. The tempting cell is "conceded 2+ in 8-10
# of 10" at +5.91pp, but that is n=153 and one of four buckets I looked at. The exclusion
# below rests on n=616 and is a NEGATIVE signal, which is far harder to manufacture by
# searching because it is not selecting on the outcome you want: underdogs conceding 2+ in
# fewer than 4 of their last 10 went over 1.5 just 78.41%, -2.61pp on the mismatch baseline
# (z -1.65). Dropping them lifts the selection to 81.68%, worth about +0.8pp of ROI under
# the ceiling; taking the leaky cell instead would claim +2.7pp on a quarter of the evidence.
#
# The signal is PRICED (leaky v the market's own fair: +1.13pp, z +0.49), which does not
# matter here. This rule earns by buying a high-probability event under a ceiling, so
# anything that raises the true probability of what gets SELECTED converts into ROI whether
# the market knows it or not.
O15_RANK_MIN_LEAK = 4               # underdog must have conceded 2+ in 4+ of its last 10


def rank_o15_candidates(sport, universe=None):
    """[(fav_prob, underdog, row)] for one over-1.5 domain, best-ranked first.

    The rank is the favourite's de-vigged win probability on the same fixture, taken from the
    match-winner rows the +0.5 domain carries. A fixture with no readable winner book is not
    ranked at all rather than ranked at zero: an unpriced tie is unknown, not competitive.

    On a +0.5 row, `opponent` is the side whose win probability price_a gives ("Maldives to
    win (No = China +0.5)" carries team=China, opponent=Maldives), so the dearest row's
    `team` IS the underdog. Read it from there rather than re-deriving it from the label.
    """
    uni = universe if universe is not None else (UNIVERSE or {})
    wins = {}
    for r in uni.get(str(sport).replace("soccer_o15", "soccer_p05")) or []:
        p = r.get("mid_a", r.get("price_a"))
        if p is not None and not r.get("untraded") and (r.get("tradeable") or {}).get("a", True):
            wins.setdefault(_fixture_code(r), []).append((float(p), r.get("team")))
    out = []
    for r, _ko in _rule_rows(sport, universe):
        w = wins.get(_fixture_code(r))
        if not w:
            continue
        fav, dog = max(w, key=lambda t: t[0])
        out.append((fav, dog, r))
    out.sort(key=lambda t: (-t[0], str(t[2].get("market_id"))))
    return out


def underdog_leaks(dog, ko, fixtures):
    """Did the underdog concede 2+ in O15_RANK_MIN_LEAK+ of its last 10? See O15_RANK_MIN_LEAK.

    An underdog whose form cannot be read is KEPT, not dropped. This rule lives on
    international weeks, where a third of sides have not played ten competitive games in the
    cache at all; dropping every one of them would silently starve the lane rather than
    filter it. The cost is that the exclusion simply does not apply there, which is the
    honest failure — it never claims a fixture passed a test it could not run.
    """
    if not dog:
        return True
    n, _seen, total = team_form(fixtures, dog, ko, lambda gf, ga: ga >= 2, O15_WINDOW)
    if total < GOALS_MIN_GAMES:
        return True
    return n >= O15_RANK_MIN_LEAK


# ---------------------------------------------------------------------------
# A team to score 2+, ranked by MARGIN — pre-registered 2026-09-24
# ---------------------------------------------------------------------------
# The widest rankable spread of any market measured here: over 11,152 priced matches the
# favourite scores twice 40.3% of the time when it is a 0.30-0.40 shot and 80.0% when it is
# 0.80+, rising monotonically the whole way (+35.4pp end to end, z +20.1, against +12.7pp for
# over 1.5). That makes the winner market a strong INDEPENDENT ranker for this one.
#
# AND RANKING ON IT WOULD STILL LOSE, WHICH IS WHY THIS RANKS ON SOMETHING ELSE. Joining 92
# real Kalshi "favourite to score 2+" asks to their own fixture's winner book: a 0.75+
# favourite is asked 0.766 against a true 0.780, a 0.65-0.75 one is asked 0.709 against 0.653.
# Mean margin across all 92 is -3.53pp and the median -3.70pp -- the vig, almost exactly. Take
# the day's two biggest mismatches and you buy at a loss on average, however well the
# mismatch predicts.
#
# So the rank is the MARGIN: what the mismatch says the market is worth, minus what it costs.
# TEAM2_RATE_BY_FAV is that mapping, measured on the 11,152 matches and deliberately coarse --
# it is a lookup from the market's OWN winner price to an empirical rate, not a goals forecast
# of our own. That matters: this project's shrunk-Poisson model lost to the book on all five
# markets it was tried on, and the difference here is that nothing is being predicted. The
# market supplies the probability; only the mapping to "scores twice" is ours.
#
# The top of the board by margin is NOT the top by mismatch, which is the whole point: the
# best of the 92 was Malta at a 0.41 favourite priced 0.30 (+16.3pp), which a mismatch ranker
# would never have looked at, beside Lithuania at 0.76 priced 0.62 (+16.0pp).
#
# Expect it to fire rarely and that is deliberate: 15.2% of those 92 cleared 5pp of margin,
# 6.5% cleared 8pp -- about 1.3 and 0.5 a day at the board sizes we see. A rule that fires
# twice a day here would be buying the -3.53pp average.
# Monotonic by construction, because the mapping is only meaningful if it is. The measured
# 0.40-0.45 and 0.45-0.50 buckets came back at 0.449 (n=2,020) and 0.448 (n=1,704) -- the same
# number, and encoding that inversion would have said a STRONGER favourite scores twice less
# often. Merged into one 0.40-0.50 bucket at the pooled 0.449 rather than carried as signal.
TEAM2_RATE_BY_FAV = ((0.80, 0.800), (0.75, 0.765), (0.70, 0.698), (0.65, 0.677),
                     (0.60, 0.607), (0.55, 0.560), (0.50, 0.522), (0.40, 0.449),
                     (0.00, 0.403))
TEAM2_RANK_TAKE, TEAM2_RANK_MIN_MARGIN = 2, 0.05


def team2_expected_rate(fav_prob):
    """How often a favourite of this strength scores twice. See TEAM2_RATE_BY_FAV."""
    for lo, rate in TEAM2_RATE_BY_FAV:
        if fav_prob >= lo:
            return rate
    return TEAM2_RATE_BY_FAV[-1][1]


def rank_team2_candidates(sport, universe=None):
    """[(margin, fav_prob, underdog, row)] — the favourite's own score-2+ market, best margin
    first. Only the FAVOURITE's market is a candidate: the mapping is measured on favourites,
    and the underdog's own score-2+ rate is a different number entirely (it FALLS with
    mismatch, 70.3% to 50.9%, where the favourite's rises)."""
    uni = universe if universe is not None else (UNIVERSE or {})
    wins = {}
    for r in uni.get(str(sport).replace("soccer_team2", "soccer_p05")) or []:
        p = r.get("mid_a", r.get("price_a"))
        if p is not None and not r.get("untraded") and (r.get("tradeable") or {}).get("a", True):
            wins.setdefault(_fixture_code(r), []).append((float(p), r.get("team")))
    out = []
    for r, _ko in _rule_rows(sport, universe):
        w = wins.get(_fixture_code(r))
        ask = r.get("price_a")
        if not w or ask is None or r.get("untraded"):
            continue
        if not (r.get("tradeable") or {}).get("a", True):
            continue
        fav_prob, dog = max(w, key=lambda t: t[0])
        # On a +0.5 row `team` is the side being backed +0.5, i.e. the UNDERDOG of that pair.
        # This market names a team too; it is a candidate only when that team is the favourite.
        if not r.get("team") or r.get("team") == dog:
            continue
        out.append((team2_expected_rate(fav_prob) - float(ask), fav_prob, dog, r))
    out.sort(key=lambda t: (-t[0], str(t[3].get("market_id"))))
    return out


def fetch_team2_ranked(sport, universe=None, fixtures=None):
    """Back the favourite to score 2+ where the price is furthest below what its own winner
    price says it is worth, skipping low blocks."""
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    out = []
    for margin, _fav, dog, r in rank_team2_candidates(sport, universe):
        if margin < TEAM2_RANK_MIN_MARGIN:
            break                      # sorted, so nothing below here clears it either
        try:
            ko = datetime.fromisoformat(str(r["start"]))
        except (KeyError, ValueError):
            continue
        # A favourite needs its opponent to concede TWICE. The low-block exclusion is a
        # tighter fit here than it was for over 1.5, where one goal from either side did.
        if not underdog_leaks(dog, ko, fixtures):
            continue
        out.append(dict(market_id=r["market_id"], pick="a"))
        if len(out) >= TEAM2_RANK_TAKE:
            break
    return out


def _other_side(picks):
    """The same picks with the side flipped. Anything without a plain a/b side is dropped."""
    flip = {"a": "b", "b": "a"}
    return [dict(p, pick=flip[p["pick"]]) for p in picks if p.get("pick") in flip]


def fetch_team2_ranked_fade(sport, universe=None, fixtures=None):
    """team2_ranked's picks on the other side: No on 'favourite scores 2+'. Registered 2026-10-11."""
    return _other_side(fetch_team2_ranked(sport, universe, fixtures))


def fetch_btts_form_l10_fade(sport, universe=None, fixtures=None):
    """btts_form_l10's picks on the other side: BTTS No. Registered 2026-10-11."""
    return _other_side(fetch_btts_form_l10(sport, universe, fixtures))


def fetch_o15_ranked(sport, universe=None, fixtures=None):
    """Back over 1.5 on the day's top-ranked mismatches, under the ceiling, skipping low blocks.

    The ceiling and the exclusion are applied BEFORE the ranking, not after. Ranking first and
    then dropping what is too dear or too defensive would let a day's two best candidates fall
    away and leave the rule idle beside twenty it never considered.
    """
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    ranked = []
    for fav, dog, r in rank_o15_candidates(sport, universe):
        if r.get("price_a") is None or float(r["price_a"]) > O15_RANK_MAX_ASK:
            continue
        if r.get("untraded") or not (r.get("tradeable") or {}).get("a", True):
            continue
        try:
            ko = datetime.fromisoformat(str(r["start"]))
        except (KeyError, ValueError):
            continue
        if not underdog_leaks(dog, ko, fixtures):
            continue
        ranked.append((fav, r))
    if len(ranked) < O15_RANK_MIN_POOL:
        return []                      # no pool, no choice, no rule
    return [dict(market_id=r["market_id"], pick="a")
            for _f, r in ranked[:O15_RANK_TAKE]]


def fetch_o15_form_l10(sport, universe=None, fixtures=None):
    """Back over 1.5 where BOTH teams' games went over 1.5 in 9+ of their last 10."""
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    over = lambda gf, ga: gf + ga >= 2
    out = []
    for r, ko in _rule_rows(sport, universe):
        h, _hn, hall = team_form(fixtures, r.get("espn_home"), ko, over, O15_WINDOW)
        a, _an, aall = team_form(fixtures, r.get("espn_away"), ko, over, O15_WINDOW)
        if min(hall, aall) >= GOALS_MIN_GAMES and h >= O15_MIN and a >= O15_MIN:
            out.append(dict(market_id=r["market_id"], pick="a"))
    return out


def _team_rule(sport, universe, fixtures, n, window, need):
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    out = []
    for r, ko in _rule_rows(sport, universe):
        s, _sn, sall = team_form(fixtures, r.get("team"), ko, lambda gf, ga: gf >= n, window)
        c, _cn, call = team_form(fixtures, r.get("opponent"), ko, lambda gf, ga: ga >= n, window)
        if min(sall, call) >= GOALS_MIN_GAMES and s >= need and c >= need:
            out.append(dict(market_id=r["market_id"], pick="a"))
    return out


P05_WINDOW, P05_UNBEATEN_MIN, P05_OPP_WINS_MAX = 10, 8, 3


def _form_league(r):
    """The competition the +0.5 and under-3.5 rules count form in: the row's own league (HOF's
    way) — except for cup ties and internationals, where no team plays 10 games in one
    competition, so every competitive game counts (the cup and international pairs only)."""
    return None if r.get("comp") in ("cup", "intl") else r.get("league")


def fetch_p05_unbeaten(sport, universe=None, fixtures=None):
    """Back a team +0.5 (No on its opponent winning) where the team is unbeaten in 8+ of its last
    10 games in this competition and the opponent won 3 or fewer of its last 10 there."""
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    out = []
    for r, ko in _rule_rows(sport, universe):
        lg = _form_league(r)
        u, _un, uall = team_form(fixtures, r.get("team"), ko, lambda gf, ga: gf >= ga, P05_WINDOW, league=lg)
        w, _wn, wall = team_form(fixtures, r.get("opponent"), ko, lambda gf, ga: gf > ga, P05_WINDOW, league=lg)
        if min(uall, wall) >= P05_WINDOW and u >= P05_UNBEATEN_MIN and w <= P05_OPP_WINS_MAX:
            out.append(dict(market_id=r["market_id"], pick="b"))
    return out


# Fixture congestion (2026-09-22). Stüttgen, Journal of Sports Economics 2025: over five
# Bundesliga seasons a side playing its second competitive match within four days shows
# reduced offensive strength, and improved defensive strength at home; the defensive half
# replicated in Spain and England, the offensive half did not. Both signs push the same way
# on a match total — fewer goals — which makes it a rule that can be stated in one line and
# cannot be tuned after the fact.
#
# It is here because it is the only situational signal on goals with a peer-reviewed effect
# and NO published test against a price. Fixture calendars are public and the market has had
# them for as long as anyone; the honest prior is that this is already in the number and the
# rule returns the toll. That is worth finding out for the cost of counting days.
#
# Both thresholds are the paper's, not ours: "within four days" is its own definition, and the
# rested side must have had six or more so the two sides are actually in different states
# rather than a day apart. Cups and internationals count as competitive games, because a
# midweek cup tie is exactly the congestion the paper is about.
CONGEST_GAP_D = 4.0            # the congested side's previous match kicked off within this
CONGEST_REST_D = 6.0           # the opponent's previous match was at least this long ago


def days_rest(fixtures, team, before):
    """Days from `team`'s last completed competitive kickoff to `before`, or None if unknown.

    None matters: a side with no earlier match on file is not a rested side, it is a side we
    cannot see, and the rule must decline rather than guess.
    """
    last = None
    for f in fixtures:
        if (not f.get("played") or not f.get("competitive", True) or not f.get("kickoff")
                or team not in (f.get("home"), f.get("away"))):
            continue
        try:
            ko = datetime.fromisoformat(str(f["kickoff"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if ko < before and (last is None or ko > last):
            last = ko
    return None if last is None else (before - last).total_seconds() / 86400


def fetch_o25_congestion(sport, universe=None, fixtures=None):
    """Back UNDER 2.5 (No on Kalshi's Over 2.5) where one side is playing its second
    competitive match within four days and the other has had six days or more."""
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    out = []
    for r, ko in _rule_rows(sport, universe):
        h = days_rest(fixtures, r.get("espn_home"), ko)
        a = days_rest(fixtures, r.get("espn_away"), ko)
        if h is None or a is None:
            continue
        if ((h < CONGEST_GAP_D and a >= CONGEST_REST_D)
                or (a < CONGEST_GAP_D and h >= CONGEST_REST_D)):
            out.append(dict(market_id=r["market_id"], pick="b"))
    return out


U35_WINDOW, U35_MIN, U35_MAX_SCORED = 10, 7, 1


def u35_low_selected(r, ko, fixtures):
    """u35_low_scoring's trigger for one match row: BOTH teams scored 1 or fewer in 7+ of their
    last 10 games in this competition, each with 10+ such games (ESPN, strictly before `ko`).
    Shared by u35_low_scoring and u35_low_o15, so the two lanes select exactly the same matches."""
    low = lambda gf, ga: gf <= U35_MAX_SCORED
    lg = _form_league(r)
    h, _hn, hall = team_form(fixtures, r.get("espn_home"), ko, low, U35_WINDOW, league=lg)
    a, _an, aall = team_form(fixtures, r.get("espn_away"), ko, low, U35_WINDOW, league=lg)
    return min(hall, aall) >= U35_WINDOW and h >= U35_MIN and a >= U35_MIN


def fetch_u35_low_scoring(sport, universe=None, fixtures=None):
    """Back UNDER 3.5 (No on Kalshi's Over 3.5) where BOTH teams scored 1 or fewer in 7+ of their
    last 10 games in this competition, each with 10+ such games."""
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    return [dict(market_id=r["market_id"], pick="b")
            for r, ko in _rule_rows(sport, universe) if u35_low_selected(r, ko, fixtures)]


U35_O15_SPORTS = ("soccer_o15",)        # clubs only: national teams were priced right
U35_O15_MAX_SPREAD = 0.05


def fetch_u35_low_o15(sport, universe=None, fixtures=None):
    """Back OVER 1.5 (Yes on Kalshi's Over 1.5) on the matches u35_low_scoring selects, clubs only,
    at the Yes ask with the Yes book 5c wide or tighter."""
    if sport not in U35_O15_SPORTS:
        return []
    fixtures = _espn_fixtures() if fixtures is None else fixtures
    out = []
    for r, ko in _rule_rows(sport, universe):
        ask, mid = r.get("price_a"), r.get("mid_a")
        if not (r.get("tradeable") or {}).get("a") or ask is None or mid is None:
            continue
        if ask - (2 * mid - ask) > U35_O15_MAX_SPREAD + 1e-9:   # bid = 2 * mid - ask
            continue
        if u35_low_selected(r, ko, fixtures):
            out.append(dict(market_id=r["market_id"], pick="a"))
    return out


def fetch_team1_form_l5(sport, universe=None, fixtures=None):
    """Back a side to score where it scored in each of its last 5 and the opponent conceded in
    each of its last 5."""
    return _team_rule(sport, universe, fixtures, 1, TEAM1_WINDOW, TEAM1_WINDOW)


def fetch_team2_form_l10(sport, universe=None, fixtures=None):
    """Back a side to score 2+ where it scored 2+ in 7+ of its last 10 and the opponent
    conceded 2+ in 7+ of its last 10."""
    return _team_rule(sport, universe, fixtures, 2, TEAM2_WINDOW, TEAM2_MIN)


def resolve_kalshi_market(ticker):
    """Settle one yes/no market: 'a', 'b', 'void', ('price', settlement), or None.

    A clean yes or no is that side. A scalar settlement strictly between the
    clean 0 and 1 bands, including exactly 0.5, is the price the YES/long side
    was paid — the same rule as Polymarket US. A no/short buyer is later paid
    one minus that number. An explicit cancel, or a final market with no
    result, stays void. Not final is None.
    """
    try:
        d = _get(f"https://api.elections.kalshi.com/trade-api/v2/markets/{ticker}",
                 tries=2, timeout=20)
    except RuntimeError:
        return None
    m = d.get("market") if isinstance(d, dict) else None
    if not m:
        return None
    return classify_kalshi_market(m)


def venue_price(q, closing=False):
    """The price backing `q`'s side would cost right now on its own venue, or None.

    For the closing-price job: one targeted read per bet instead of a whole sport's
    universe. The same books and the same tradeability rules as the fetchers — the ask,
    and only while that side's book is tight — so a closing price is comparable with the
    price the bet was logged at. None when the market is closed, the book is untradeable,
    or the read fails; the last good snapshot then stands.

    `closing`: this read is a closing snapshot, not a price anyone would enter at, which
    changes one rule. An ENTRY is refused on a book with no bid — you could buy it and
    never sell it. A CLOSE is not a trade; it is the record of where the market ended, and
    a contract the market has written off to a cent has an ask and no bid almost by
    definition. Refusing those lost the whole weather lane: every one of the National
    Weather Service's 60 settled bets, including all 29 since the fade began, had no
    closing price on file for this reason and nothing else. Worse, it lost them
    ASYMMETRICALLY — a bid vanishes when a contract collapses, so the prices being
    discarded were the ones that had moved hardest AGAINST the pick, and the CLV that
    survived was flattered. The spread cap still applies, so a zero bid is only accepted
    where the ask is inside it: a written-off contract counts, an empty mid-range book
    still does not.
    """
    venue, pick = q.get("venue") or "polymarket", q.get("pick")
    if venue == "combo":
        # A basket has no book of its own: it is priced the way it was logged, as the
        # product of its legs' asks plus the measured wrapper markup. So its close is that
        # same sum taken again now — and a basket is only as priceable as its thinnest leg.
        legs = q.get("legs") or []
        markup = COMBO_MARKUP.get(len(legs))
        if markup is None or pick not in ("a", "b"):
            return None
        prod = 1.0
        for leg in legs:
            p = venue_price(dict(leg), closing=closing)
            if p is None:
                return None
            prod *= p
        price = min(0.9999, round(prod * (1 + markup), 4))
        return price if pick == "a" else round(1 - price, 4)
    try:
        if venue == "polymarket_us":
            d = (_get(f"{PMUS}/v1/markets/{urllib.parse.quote(str(q['market_id']))}/bbo", tries=2,
                      timeout=20) or {}).get("marketData") or {}
            bid, ask = _pmus_amt(d.get("bestBid")), _pmus_amt(d.get("bestAsk"))
            if bid is None or ask is None or not (0 < bid < ask < 1) or ask - bid > MAX_SPREAD + 1e-9:
                return None
            return round(ask, 4) if pick == "a" else round(1 - bid, 4) if pick == "b" else None
        if venue == "polymarket":
            m = _get(f"{GAMMA}/markets/{q['market_id']}", tries=2, timeout=20)
            if not isinstance(m, dict) or m.get("closed") or not m.get("acceptingOrders"):
                return None
            ok, ask_a, ask_b, _sp, _liq = pm_book(m)
            return (ask_a if pick == "a" else ask_b if pick == "b" else None) if ok else None
        if venue == "kalshi":
            et = q["market_id"]
            ms = (_get(f"{KALSHI_API}?event_ticker={et}", tries=2, timeout=20) or {}).get("markets") or []
            sides = kalshi_sides(et, ms)
            m = next((m for m in ms if sides.get(_kalshi_code(m)) == pick), None)
            if not m or str(m.get("status")).lower() not in ("open", "active"):
                return None
            bid, ask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
        elif venue == "kalshi_binary":
            m = (_get(f"{KALSHI_API}/{q['market_id']}", tries=2, timeout=20) or {}).get("market")
            if not m or str(m.get("status")).lower() not in ("open", "active"):
                return None
            side = "yes" if pick == "a" else "no"
            bid, ask = _num(m.get(f"{side}_bid_dollars")), _num(m.get(f"{side}_ask_dollars"))
        else:
            return None
    except (RuntimeError, KeyError, TypeError, AttributeError):
        return None
    if bid is None or ask is None or not (0 < ask < 1) or ask - bid > KALSHI_MAX_SPREAD:
        return None
    if bid <= 0 and not closing:
        return None                 # nothing to sell into: fine to record, not to enter on
    return round(ask, 4)


def closing_price(q):
    """venue_price for a closing snapshot. See the `closing` argument there."""
    return venue_price(q, closing=True)


# ---------------------------------------------------------------------------
# The National Weather Service — a real forecaster, on daily markets
# ---------------------------------------------------------------------------
#
# The one non-sport domain with a genuine independent forecaster. NWS publishes a daily
# high for each city; Kalshi prices mutually exclusive buckets for the same city and day.
# The forecast therefore picks exactly one bucket, at a real price, and it settles the
# next morning.
NWS_UA = "sandbox-tracker (github.com/aliu2298/edge-machine)"
_nws_cache = {}


def nws_highs(lat, lon):
    """{date: forecast high F} for one point, from the NWS daytime periods."""
    key = (round(lat, 3), round(lon, 3))
    if key in _nws_cache:
        return _nws_cache[key]
    out = {}
    try:
        point = _get(f"https://api.weather.gov/points/{lat},{lon}", tries=2, timeout=20)
        url = point["properties"]["forecast"]
        for per in _get(url, tries=2, timeout=20)["properties"]["periods"]:
            if per.get("isDaytime") and per.get("temperatureUnit") == "F":
                out[str(per["startTime"])[:10]] = float(per["temperature"])
    except (RuntimeError, KeyError, TypeError, ValueError) as e:
        print(f"  ! nws {lat},{lon}: {type(e).__name__}")
    _nws_cache[key] = out
    return out


def _most_uncertain(rows):
    """Of several markets a forecast settles YES, the one still genuinely in doubt.

    Ladder series carry a dozen strikes at once and a forecast settles most of them
    trivially — spot at $102 makes "$58 or above" a certainty priced at 1.00, which is
    both untradeable and says nothing. The market nearest a coin flip is the one the
    forecast is actually being tested on.
    """
    return min(rows, key=lambda r: (not (r.get("tradeable") or {}).get("a", True),
                                    abs((r.get("price_a") or 0.5) - 0.5)))


def _nws_forecast_picks(domain):
    """One pick per city per day: the bucket the NWS forecast lands in.

    The network read. publish() and nws_picks share one result per run, so this
    runs once even when both the follow lane and nws_fade want it.
    """
    if domain != "climate":
        return []
    groups = {}
    for r in (UNIVERSE or {}).get("climate") or []:
        series = r.get("series")
        if series not in NWS_CITIES:
            continue
        temp = nws_highs(*NWS_CITIES[series]).get(kalshi_date(r["market_id"]))
        if temp is None or not in_range(temp, r["market"]):
            continue
        # One pick per city per day: betting NO on the other seven buckets would be seven
        # near-certainties at prices the band rejects anyway.
        groups.setdefault((series, r["date"], round(temp)), []).append(r)
    return [dict(market_id=_most_uncertain(rs)["market_id"], pick="a",
                 detail=f"NWS forecast {t}F")
            for (_s, _d, t), rs in groups.items()]


# Picks for the publish in progress. Cleared by clear_nws_run at each end of publish.
_nws_run = {}


def clear_nws_run():
    """Forget the shared NWS picks. The next reader fetches again."""
    _nws_run.clear()


def nws_picks(domain):
    """Follow-lane picks for this run. Computed once; nws and nws_fade both read them."""
    if domain not in _nws_run:
        _nws_run[domain] = _nws_forecast_picks(domain)
    return _nws_run[domain]


def fetch_nws(domain):
    """The follow lane. A copy, so a later reader cannot change the shared picks."""
    return [dict(p) for p in nws_picks(domain)]


# Fixed 2026-09-25, before nws_fade logged an entry. One city-day is one outcome
# (outcome_cluster). Do not change this number, or the side fetch_nws_fade takes,
# before this many independent outcomes have settled.
NWS_FADE_READ_N = 100


def fetch_nws_fade(domain):
    """The other side of each pick fetch_nws would make. Same markets, same stake.

    Reads nws_picks, the same list the follow lane uses, so a run does not fetch
    the forecast twice. The side is the opposite of the follow lane and nothing
    else. Do not retune it before NWS_FADE_READ_N settled independent outcomes.
    """
    out = []
    for p in nws_picks(domain):
        side = p.get("pick")
        if side == "a":
            flip = "b"
        elif side == "b":
            flip = "a"
        else:
            continue
        out.append(dict(p, pick=flip, detail=f"other side of {p.get('detail') or 'NWS'}"))
    return out


# ---------------------------------------------------------------------------
# Spot price — the "nothing changes" baseline
# ---------------------------------------------------------------------------
#
# Not a forecast so much as the null hypothesis: today's price, carried forward. If a
# crypto market cannot be beaten by assuming no change, nothing subtler is worth adding.
_spot_cache = {}


def spot_price(coin):
    if coin in _spot_cache:
        return _spot_cache[coin]
    try:
        d = _get("https://api.coingecko.com/api/v3/simple/price?ids="
                 f"{coin}&vs_currencies=usd", tries=2, timeout=20)
        _spot_cache[coin] = float(d[coin]["usd"])
    except (RuntimeError, KeyError, TypeError, ValueError):
        _spot_cache[coin] = None
    return _spot_cache[coin]


# ---------------------------------------------------------------------------
# Crypto favourite band — registered 2026-10-05, before it logged anything
# ---------------------------------------------------------------------------
#
# Back the YES on a Kalshi coin-directional rung priced 0.70-0.80, entered 2-3.5 hours
# before the 17:00 ET (21:00Z) close, so the bet is held about three hours and settles the
# same afternoon. One bet per series per close, the LOWEST-priced rung in band.
#
# WHY THE LOWEST RUNG. A directional ladder offers several in-band rungs at once -- on
# 2026-10-05 BTC offered 0.73 and 0.80, HYPE offered fourteen -- and "the Yes priced
# 0.70-0.80" does not pick between them. Choosing after seeing results would be a free
# parameter, so it is fixed here: the lowest ask in band, which is the rung furthest from
# certainty and so the one with the most room for a favourite-longshot edge to exist.
#
# WHY ONE PER SERIES. "$84,750 or above" and "$84,500 or above" are NESTED, not exclusive:
# one move settles both. Taking two rungs of one coin is one bet counted twice, which is
# exactly the defect that inflated `spot` to z +10.40 against a true +0.24. One rung per
# series makes nesting impossible by construction rather than by a later guard.
#
# WHAT IT HAS TO BEAT. At Kalshi's taker fee the effective price at mid-band is 0.7632, so
# the band must beat its own price by about 1.3pp to break even -- roughly the entire size
# of the favourite-longshot bias wherever this Sandbox has measured it. The only direct
# prior is discouraging: `spot`'s own 0.70-0.80 cell ran 7 won v 7.19 priced over 10 bets
# on 8 days, -1.9pp at z -0.17. That cell was incidental rather than chosen and the
# three-hour hold is a different bet, which is why this is worth measuring -- but it is
# registered expecting nothing, not expecting a winner.
#
# Judged against backing every in-band rung in the window (favourite_population), so the
# lane only counts if picking the lowest beats the band itself. Read at 30 independent
# outcomes, and an outcome is a DAY across all coins (see market_day) -- about six weeks.
CRYPTO_FAV_BAND = (0.70, 0.80)          # BOTH ends inclusive, unlike band_picks
# The close is 17:00 EASTERN, and that must be matched in Eastern rather than in UTC.
# Written first as "hour == 21" from the observed 21:05Z expiry, which is correct only until
# 2026-11-01: after the DST change 17:00 ET is 22:00Z, and an hour-21 test would have
# refused every bet from that day on, silently and for ever. Nothing would have failed --
# the lane would simply have stopped logging, which is the worst shape a bug can take here.
CRYPTO_FAV_CLOSE_ET = 17                # the 17:00 ET daily close, verified 2026-10-05
CRYPTO_FAV_TZ = ZoneInfo("America/New_York")
CRYPTO_FAV_MIN_H = 2.0                  # no earlier than this before the close
CRYPTO_FAV_MAX_H = 3.5                  # and no later
# Liquidity floor. HYPE quoted the SAME 0.70 ask on fourteen consecutive strikes on
# 2026-10-05, which is a wide or stale book rather than fourteen prices. Without a floor
# that one coin would supply most of the lane's volume and the least of its information.
CRYPTO_FAV_MAX_SPREAD = 0.03
CRYPTO_FAV_MIN_ASK_SIZE = 25


def _crypto_fav_liquid(row):
    """Is this rung tight and deep enough to be a real price? (ok, why)."""
    if not (row.get("tradeable") or {}).get("a"):
        return False, "yes side not tradeable"
    m = row.get("market") or {}
    bid, ask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
    if bid is None or ask is None:
        return False, "no two-sided quote"
    # Tolerance, not decoration: Kalshi prices sit on a 1c grid and 0.75 - 0.72 is
    # 0.030000000000000027 in binary floating point, so a bare > rejected an exactly
    # 3c spread -- the boundary the floor is meant to ALLOW.
    if ask - bid > CRYPTO_FAV_MAX_SPREAD + 1e-9:
        return False, f"spread {ask - bid:.2f} over {CRYPTO_FAV_MAX_SPREAD:.2f}"
    size = _num(m.get("yes_ask_size_fp"))
    if size is None:
        size = _num(m.get("yes_ask_size"))
    if size is not None and size < CRYPTO_FAV_MIN_ASK_SIZE:
        return False, f"ask size {size:g} under {CRYPTO_FAV_MIN_ASK_SIZE}"
    return True, ""


def _ladder_close(r):
    """A ladder rung's trading CLOSE, from the market's own close_time.

    The row's `start` is Kalshi's expected_expiration_time, which for the coin ladders is
    21:05Z against a 21:00Z close. Measuring the 2-3.5h window to that put the crypto lane
    five minutes late of the rule it states ("before the 17:00 ET close") and of the
    commodity and Econ/Finance Daily lanes, which all read the close. Aligned 2026-10-13.
    Falls back to `start` only for a row that carries no market payload (a test fixture).
    """
    for v in ((r.get("market") or {}).get("close_time"), r.get("start")):
        try:
            x = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    return None


def fetch_crypto_fav_band(sport, universe=None, now=None):
    """The lowest in-band Yes per coin, 2-3.5h before the 21:00Z close."""
    if sport != "crypto_fav":
        return []
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    lo, hi = CRYPTO_FAV_BAND
    best, skipped = {}, {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        exp = _ladder_close(r)
        if exp is None:
            continue
        # The 17:00 ET close only. These series are hourly now, and an hourly rung is a
        # different contract with a different hold -- it is not this lane's bet. Compared
        # in Eastern, so the DST change moves the test with the exchange.
        if exp.astimezone(CRYPTO_FAV_TZ).hour != CRYPTO_FAV_CLOSE_ET:
            continue
        hours = (exp - now).total_seconds() / 3600.0
        if not (CRYPTO_FAV_MIN_H <= hours <= CRYPTO_FAV_MAX_H):
            continue
        price = r.get("price_a")
        if price is None or not (lo <= price <= hi) or r.get("price_draw") is not None:
            continue
        ok, why = _crypto_fav_liquid(r)
        if not ok:
            skipped.setdefault(r.get("series"), why)
            continue
        cur = best.get(r.get("series"))
        # Ties go to the lower ticker, as in the Econ/Finance Daily lanes, so the pick
        # never depends on the order the venue happened to list the rungs in.
        if cur is None or (price, r["market_id"]) < (cur["price_a"], cur["market_id"]):
            best[r.get("series")] = r
    for series, why in sorted(skipped.items()):
        if series not in best:
            print(f"  crypto_fav_band: skip {series}: {why}")
    return [dict(market_id=r["market_id"], pick="a",
                 detail=f"lowest in band {r['price_a']:.2f}, "
                        f"{(_ladder_close(r) - now).total_seconds() / 3600:.1f}h to close")
            for r in sorted(best.values(), key=lambda x: x["market_id"])]


# ---------------------------------------------------------------------------
# Crypto favourite band, below — pre-registered 2026-10-18
# ---------------------------------------------------------------------------
#
# The NO mirror of fetch_crypto_fav_band: back the NO priced 0.70-0.80 on the rung ABOVE
# the price, the cheapest in band per coin. Everything but the side is the YES lane's own
# constants, so the two can never drift apart. The liquidity floor reads the NO book: a
# NO ask is the YES bid's complement, and the size resting at the NO ask is the size at
# the YES bid (Kalshi lists no separate NO size), so a 25-contract NO is 25 at the YES bid.
def _crypto_fav_liquid_no(row):
    """Is this rung's NO side tight and deep enough to be a real price? (ok, why)."""
    if not (row.get("tradeable") or {}).get("b"):
        return False, "no side not tradeable"
    m = row.get("market") or {}
    bid, ask = _num(m.get("no_bid_dollars")), _num(m.get("no_ask_dollars"))
    if bid is None or ask is None:
        return False, "no two-sided no quote"
    if ask - bid > CRYPTO_FAV_MAX_SPREAD + 1e-9:
        return False, f"no spread {ask - bid:.2f} over {CRYPTO_FAV_MAX_SPREAD:.2f}"
    size = _num(m.get("no_ask_size_fp"))
    if size is None:
        size = _num(m.get("yes_bid_size_fp"))
    if size is None:
        size = _num(m.get("yes_bid_size"))
    if size is not None and size < CRYPTO_FAV_MIN_ASK_SIZE:
        return False, f"no ask size {size:g} under {CRYPTO_FAV_MIN_ASK_SIZE}"
    return True, ""


# The 0.60-0.70 band (2026-10-18) on both sides. HALF-OPEN, 0.60 <= p < 0.70, so the two
# bands never share a price: a 0.70 rung belongs to the 0.70-0.80 lanes only, which keep
# CRYPTO_FAV_BAND exactly as registered (both ends inclusive).
CRYPTO_FAV_BAND_60 = (0.60, 0.70)       # lower end inclusive, upper end EXCLUSIVE


def _crypto_band_picks(name, sport, universe, now, side, band, hi_inclusive):
    """The cheapest in-band `side` ("a" Yes, "b" No) per coin, 2-3.5h before the 17:00 ET close.

    crypto_fav_band's rule with the side and band as arguments: same close, window, one
    per series, ties to the lower ticker, and the liquidity floor read on the side bought."""
    if sport != "crypto_fav":
        return []
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    lo, hi = band
    key = f"price_{side}"
    liquid = _crypto_fav_liquid if side == "a" else _crypto_fav_liquid_no
    best, skipped = {}, {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        exp = _ladder_close(r)
        if exp is None or exp.astimezone(CRYPTO_FAV_TZ).hour != CRYPTO_FAV_CLOSE_ET:
            continue
        hours = (exp - now).total_seconds() / 3600.0
        if not (CRYPTO_FAV_MIN_H <= hours <= CRYPTO_FAV_MAX_H):
            continue
        price = r.get(key)
        if price is None or r.get("price_draw") is not None or not lo <= price:
            continue
        if not (price <= hi if hi_inclusive else price < hi - 1e-9):
            continue
        ok, why = liquid(r)
        if not ok:
            skipped.setdefault(r.get("series"), why)
            continue
        cur = best.get(r.get("series"))
        if cur is None or (price, r["market_id"]) < (cur[key], cur["market_id"]):
            best[r.get("series")] = r
    for series, why in sorted(skipped.items()):
        if series not in best:
            print(f"  {name}: skip {series}: {why}")
    word = "Yes" if side == "a" else "No"
    return [dict(market_id=r["market_id"], pick=side,
                 detail=f"cheapest {word} in band {r[key]:.2f}, "
                        f"{(_ladder_close(r) - now).total_seconds() / 3600:.1f}h to close")
            for r in sorted(best.values(), key=lambda x: x["market_id"])]


def fetch_crypto_fav_band_v2(sport, universe=None, now=None):
    """crypto_fav_band's rule, unchanged, on a fresh record (2026-11-12): the cheapest Yes priced 0.70-0.80 (both ends inclusive) per coin."""
    return _crypto_band_picks("crypto_fav_band_v2", sport, universe, now, "a", CRYPTO_FAV_BAND, True)


def fetch_crypto_fav_band_below(sport, universe=None, now=None):
    """The cheapest No priced 0.70-0.80 (both ends inclusive) per coin."""
    return _crypto_band_picks("crypto_fav_band_below", sport, universe, now, "b", CRYPTO_FAV_BAND, True)


def fetch_crypto_fav_band_60(sport, universe=None, now=None):
    """The cheapest Yes priced 0.60 to under 0.70 per coin."""
    return _crypto_band_picks("crypto_fav_band_60", sport, universe, now, "a", CRYPTO_FAV_BAND_60, False)


def fetch_crypto_fav_band_below_60(sport, universe=None, now=None):
    """The cheapest No priced 0.60 to under 0.70 per coin."""
    return _crypto_band_picks("crypto_fav_band_below_60", sport, universe, now, "b", CRYPTO_FAV_BAND_60, False)


# ---------------------------------------------------------------------------
# One coin's favourite on BOTH sides, 0.60-0.80 — pre-registered 2026-10-20
# ---------------------------------------------------------------------------
CRYPTO_BOTH_BAND = (0.60, 0.80)         # BOTH ends inclusive, on each side


def _crypto_both_picks(name, sport, universe, now, series):
    """The cheapest in-band YES and every in-band NO (cheapest first) of one coin, 2-3.5h
    before the 17:00 ET close. publish() takes the first YES and the first NO that no lane in
    the source's yields_to already holds (one_per_coin_close_side)."""
    if sport != "crypto_fav":
        return []
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    lo, hi = CRYPTO_BOTH_BAND
    yes, nos, skipped = None, [], {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        if r.get("series") not in series:
            continue
        exp = _ladder_close(r)
        if exp is None or exp.astimezone(CRYPTO_FAV_TZ).hour != CRYPTO_FAV_CLOSE_ET:
            continue
        hours = (exp - now).total_seconds() / 3600.0
        if not (CRYPTO_FAV_MIN_H <= hours <= CRYPTO_FAV_MAX_H) or r.get("price_draw") is not None:
            continue
        pa, pb = r.get("price_a"), r.get("price_b")
        if pa is not None and lo - 1e-9 <= pa <= hi + 1e-9:
            ok, why = _crypto_fav_liquid(r)
            if ok:
                if yes is None or (pa, r["market_id"]) < (yes["price_a"], yes["market_id"]):
                    yes = r
            else:
                skipped.setdefault(("Yes", r.get("series")), why)
        if pb is not None and lo - 1e-9 <= pb <= hi + 1e-9:
            ok, why = _crypto_fav_liquid_no(r)
            if ok:
                nos.append(r)
            else:
                skipped.setdefault(("No", r.get("series")), why)
    for (side, ser), why in sorted(skipped.items()):
        print(f"  {name}: skip {side} {ser}: {why}")
    hrs = lambda r: (_ladder_close(r) - now).total_seconds() / 3600
    out = []
    if yes is not None:
        out.append(dict(market_id=yes["market_id"], pick="a",
                        detail=f"cheapest Yes in band {yes['price_a']:.2f}, {hrs(yes):.1f}h to close"))
    for i, r in enumerate(sorted(nos, key=lambda x: (x["price_b"], x["market_id"]))):
        out.append(dict(market_id=r["market_id"], pick="b",
                        detail=(f"{'cheapest' if i == 0 else 'next cheapest'} No in band "
                                f"{r['price_b']:.2f}, {hrs(r):.1f}h to close")))
    return out


def fetch_crypto_eth_fav_both(sport, universe=None, now=None):
    """ETH: the cheapest Yes and the cheapest free No priced 0.60-0.80."""
    return _crypto_both_picks("crypto_eth_fav_both", sport, universe, now, ("KXETHD",))


def fetch_crypto_sol_fav_both(sport, universe=None, now=None):
    """SOL: the cheapest Yes and the cheapest free No priced 0.60-0.80."""
    return _crypto_both_picks("crypto_sol_fav_both", sport, universe, now, ("KXSOLD",))


# ---------------------------------------------------------------------------
# Commodities favourite band — pre-registered 2026-10-08
# ---------------------------------------------------------------------------
#
# The crypto favourite-band question (fetch_crypto_fav_band, above) asked of Kalshi's
# daily commodity ladders: WTI crude, Brent crude, gold, silver, copper and natural gas,
# each a nested "above $X" ladder that settles once per trading day. Every parameter is
# the crypto lane's, copied as a separate constant on purpose: the two lanes are judged
# apart, and a later retune of one must not silently retune the other. The one thing a
# commodity fact forces is the close. WTI settles at 14:30 Eastern and the other five
# at 17:00 Eastern, so the window is computed per series, and the scanner reads twice.
#
# A market-day is a TRADING day. The ladders exist only on days the exchanges trade,
# so a weekend or a US exchange holiday is no market-day at all (not a skipped entry),
# and a rung that is somehow listed on one is refused rather than taken. The calendar is
# the same set market_track.NYSE_HOLIDAYS keeps; a test holds the two equal.
#
# Co-movement, measured on the ledger's graded rungs before the first read (the
# settlement of a day's ladder lies between the highest rung that resolved Yes and the
# lowest that resolved No; day-over-day log returns, 8-10 days per pair):
#   gold/silver +0.89 (sign agreement 90%), WTI/Brent +0.84 (75%), gold/copper +0.70,
#   silver/copper +0.85; WTI against the metals -0.3 to -0.6; natural gas against
#   everything, n=5-7, unreadable. So a day is one outcome across all six (market_day),
#   which errs toward too little evidence where the pairs are not actually one.
COMMOD_FAV_SERIES = {"KXWTI": "WTI crude", "KXBRENTD": "Brent crude", "KXGOLDD": "Gold",
                     "KXSILVERD": "Silver", "KXCOPPERD": "Copper", "KXNATGASD": "Natural gas"}
COMMOD_FAV_SHORT = {"KXWTI": "WTI", "KXBRENTD": "Brent", "KXGOLDD": "Gold",
                    "KXSILVERD": "Silver", "KXCOPPERD": "Copper", "KXNATGASD": "Nat gas"}
COMMOD_FAV_CORRELATION = {("KXGOLDD", "KXSILVERD"): 0.89, ("KXWTI", "KXBRENTD"): 0.84,
                          ("KXGOLDD", "KXCOPPERD"): 0.70, ("KXSILVERD", "KXCOPPERD"): 0.85}
COMMOD_FAV_BAND = (0.70, 0.80)          # BOTH ends inclusive, as crypto
# Series that may not both be entered on one close (2026-10-24, commod_fav_band only). Listed in
# the order the tie is broken after price: gold first.
COMMOD_CLOSE_CAPS = (("KXGOLDD", "KXSILVERD"),)
COMMOD_FAV_TZ = ZoneInfo("America/New_York")
# Close hour in Eastern per series. WTI is the exception; everything else is 17:00.
# Matched in Eastern, not UTC, for the reason CRYPTO_FAV_CLOSE_ET gives.
COMMOD_FAV_CLOSE_ET = {"KXWTI": (14, 30)}
COMMOD_FAV_DEFAULT_CLOSE_ET = (17, 0)
COMMOD_FAV_MIN_H = 2.0
COMMOD_FAV_MAX_H = 3.5
COMMOD_FAV_MAX_SPREAD = 0.03
COMMOD_FAV_MIN_ASK_SIZE = 25
COMMOD_FAV_READ_DAYS = 30
# NYSE full-day closures, the same set market_track.NYSE_HOLIDAYS keeps. Extend before 2028.
COMMOD_FAV_HOLIDAYS = frozenset({
    "2025-01-01", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19",
    "2025-07-04", "2025-09-01", "2025-11-27", "2025-12-25",
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19",
    "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18",
    "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
})


def commod_fav_close_et(series):
    """(hour, minute) in Eastern at which this series' daily ladder settles."""
    return COMMOD_FAV_CLOSE_ET.get(series, COMMOD_FAV_DEFAULT_CLOSE_ET)


# WHICH WEEKDAYS EACH DAILY SERIES SETTLES ON (2026-10-09, with the move to Production).
# KXWTI lists Monday to Friday. The five 17:00 ET series list Monday to Thursday only:
# Friday's 17:00 close is their WEEKLY series (KXGOLDW and kin), a different ticker and
# not this lane's contract. The scanner and the Production feed read one calendar, so a
# rung on a day its series does not trade is neither logged nor published.
COMMOD_FAV_TRADING_WEEKDAYS = {"KXWTI": (0, 1, 2, 3, 4)}
COMMOD_FAV_DEFAULT_WEEKDAYS = (0, 1, 2, 3)


def commod_fav_weekdays(series):
    """The weekdays (Monday 0) this series' daily ladder settles on."""
    return COMMOD_FAV_TRADING_WEEKDAYS.get(series, COMMOD_FAV_DEFAULT_WEEKDAYS)


def commod_fav_trading_day(day, series=None):
    """Is this Eastern calendar day one the commodity ladders settle on?

    With a series, that series' own weekdays; without one, any weekday the lane
    trades at all (Monday to Friday). A US exchange holiday is no trading day for any.
    """
    weekdays = commod_fav_weekdays(series) if series else (0, 1, 2, 3, 4)
    return day.weekday() in weekdays and day.isoformat() not in COMMOD_FAV_HOLIDAYS


def ladder_close_trades(q):
    """Does this ladder rung settle on a day its series trades? True for every rung
    that is not a commodity. A commodity rung whose close falls on a weekend, a US
    exchange holiday, or a Friday for a Monday-to-Thursday series is refused: the
    daily series lists no such market, so the lead could only be a mistake."""
    if q.get("sport") != "commodities_fav":
        return True
    try:
        close = datetime.fromisoformat(str(q.get("start")).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    if close.tzinfo is None:
        close = close.replace(tzinfo=timezone.utc)
    series = str(q.get("market_id") or "").split("-")[0]
    return commod_fav_trading_day(close.astimezone(COMMOD_FAV_TZ).date(), series)


def commod_fav_windows(now):
    """The lane's entry windows around `now`, soonest first.

    One per distinct close time: [(label, series, window_start, window_end, close)],
    each in UTC. A window already closed today is rolled to the next trading day, so
    the first entry is always the next (or current) window and a page or a scheduler
    can read it without repeating the calendar.
    """
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    et = now.astimezone(COMMOD_FAV_TZ)
    groups = {}
    for series in COMMOD_FAV_SERIES:
        groups.setdefault(commod_fav_close_et(series), []).append(series)
    out = []
    for (hour, minute), series in sorted(groups.items()):
        day = et.date()
        for _ in range(10):
            close = et.replace(year=day.year, month=day.month, day=day.day, hour=hour,
                               minute=minute, second=0, microsecond=0)
            end = close - timedelta(hours=COMMOD_FAV_MIN_H)
            # The group shares one close and one calendar (its first series' weekdays).
            if commod_fav_trading_day(day, series[0]) and et <= end:
                break
            day += timedelta(days=1)
        start = close - timedelta(hours=COMMOD_FAV_MAX_H)
        label = f"{hour:02d}:{minute:02d} ET close"
        out.append((label, series, start.astimezone(timezone.utc),
                    end.astimezone(timezone.utc), close.astimezone(timezone.utc)))
    out.sort(key=lambda w: w[2])
    return out


def _commod_fav_liquid(row):
    """Is this rung tight and deep enough to be a real price? (ok, why)."""
    if not (row.get("tradeable") or {}).get("a"):
        return False, "yes side not tradeable"
    m = row.get("market") or {}
    bid, ask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
    if bid is None or ask is None:
        return False, "no two-sided quote"
    # 1e-9 tolerance: 0.75 - 0.72 is not 0.03 in binary floating point, and the
    # exactly-3c spread is the boundary the floor is meant to ALLOW.
    if ask - bid > COMMOD_FAV_MAX_SPREAD + 1e-9:
        return False, f"spread {ask - bid:.2f} over {COMMOD_FAV_MAX_SPREAD:.2f}"
    size = _num(m.get("yes_ask_size_fp"))
    if size is None:
        size = _num(m.get("yes_ask_size"))
    if size is not None and size < COMMOD_FAV_MIN_ASK_SIZE:
        return False, f"ask size {size:g} under {COMMOD_FAV_MIN_ASK_SIZE}"
    return True, ""


def fetch_commod_fav_band(sport, universe=None, now=None, quiet=False):
    """The lowest in-band Yes per commodity, 2-3.5h before that series' close."""
    if sport != "commodities_fav":
        return []
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    lo, hi = COMMOD_FAV_BAND
    best, skipped = {}, {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        series = r.get("series")
        # Its own domain's rows only: the price baseline's `commodities` rows are the
        # same ladders read 6h out, and a row under the wrong key is not this lane's.
        if series not in COMMOD_FAV_SERIES or r.get("sport") != sport:
            continue
        exp = _ladder_close(r)
        if exp is None:
            continue
        local = exp.astimezone(COMMOD_FAV_TZ)
        # This series' daily close only, matched in Eastern. Any other expiry on the
        # series is a different contract with a different hold.
        if (local.hour, local.minute) != commod_fav_close_et(series):
            continue
        # A trading day for THIS series only. A rung listed on a weekend, a holiday, or
        # a Friday for a Monday-to-Thursday series is refused.
        if not commod_fav_trading_day(local.date(), series):
            skipped.setdefault(series, f"{local.date()} is not a trading day for {series}")
            continue
        hours = (exp - now).total_seconds() / 3600.0
        if not (COMMOD_FAV_MIN_H <= hours <= COMMOD_FAV_MAX_H):
            continue
        price = r.get("price_a")
        if price is None or not (lo <= price <= hi) or r.get("price_draw") is not None:
            continue
        ok, why = _commod_fav_liquid(r)
        if not ok:
            skipped.setdefault(series, why)
            continue
        cur = best.get(series)
        if cur is None or (price, r["market_id"]) < (cur["price_a"], cur["market_id"]):
            best[series] = r
    for series, why in sorted(skipped.items()):
        if series not in best and not quiet:
            print(f"  commod_fav_band: skip {series}: {why}")
    return [dict(market_id=r["market_id"], pick="a",
                 detail=f"lowest in band {r['price_a']:.2f}, "
                        f"{(_ladder_close(r) - now).total_seconds() / 3600:.1f}h to close")
            for r in sorted(best.values(), key=lambda x: x["market_id"])]


# ---------------------------------------------------------------------------
# Commodities near-certain, last hour — pre-registered 2026-10-20
# ---------------------------------------------------------------------------
#
# Two Sandbox paper lanes beside commod_fav_band on the same six daily "above $X" ladders:
# commod_nc_yes backs the YES whose ask is 0.90-0.98 and commod_nc_no the NO whose ask
# (1 - the Yes bid) is 0.90-0.98, both ends inclusive, entered 75 to 45 minutes before that
# series' close. The cheapest in-band contract per commodity is taken (the rung nearest the
# price), equal prices to the lower ticker. Every other term is commod_fav_band's, held as
# separate constants for the reason the commodity lane gives for copying crypto's: a retune
# of one lane must never silently retune another. The series, closes, calendar, clustering
# and liquidity floor (two-sided, 3c or less, 25 at the ask of the side bought) are the same.
#
# ONE MARKET, ONE LANE across the commodity lanes, in the order commod_fav_band, then
# commod_nc_yes, then commod_nc_no. The bands and windows cannot meet (70-80c at 2-3.5h
# against 90-98c in the last hour, and a rung cannot be 90c+ on both sides at once), so
# the guard is expected never to bind; it is applied anyway, here for the same read and
# in publish() against every market already held (ONE_LANE_SPORTS in sandbox_track).
COMMOD_NC_BAND = (0.90, 0.98)           # BOTH ends inclusive
COMMOD_NC_FROM_MIN = 75                 # the window opens 75 minutes before the close
COMMOD_NC_TO_MIN = 45                   # and shuts 45 minutes before it
COMMOD_NC_MAX_SPREAD = 0.03
COMMOD_NC_MIN_ASK_SIZE = 25
COMMOD_NC_READ_DAYS = 30
COMMOD_NC_LANES = ("commod_nc_yes", "commod_nc_no")
# The order markets are claimed in when two commodity lanes could hold one rung.
COMMOD_LANE_PRIORITY = ("commod_fav_band", "commod_nc_yes", "commod_nc_no")


def commod_nc_windows(now):
    """The near-certain lanes' entry windows around `now`, soonest first.

    [(label, series, window_start, window_end, close)] in UTC, one per distinct close
    time, rolled to the next trading day once today's has shut (as commod_fav_windows)."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    et = now.astimezone(COMMOD_FAV_TZ)
    groups = {}
    for series in COMMOD_FAV_SERIES:
        groups.setdefault(commod_fav_close_et(series), []).append(series)
    out = []
    for (hour, minute), series in sorted(groups.items()):
        day = et.date()
        for _ in range(10):
            close = et.replace(year=day.year, month=day.month, day=day.day, hour=hour,
                               minute=minute, second=0, microsecond=0)
            end = close - timedelta(minutes=COMMOD_NC_TO_MIN)
            if commod_fav_trading_day(day, series[0]) and et <= end:
                break
            day += timedelta(days=1)
        start = close - timedelta(minutes=COMMOD_NC_FROM_MIN)
        label = f"{hour:02d}:{minute:02d} ET close"
        out.append((label, series, start.astimezone(timezone.utc),
                    end.astimezone(timezone.utc), close.astimezone(timezone.utc)))
    out.sort(key=lambda w: w[2])
    return out


def commod_side_book(row, side):
    """(bid, ask, ask size) of one side of a commodity rung, from the row's own market.

    The Yes side is the Yes book. The No side is Kalshi's No quote when the market carries
    one, else the Yes book's complement (No ask = 1 - Yes bid, No bid = 1 - Yes ask), and its
    size is the size resting at the Yes bid: Kalshi lists no separate No size."""
    m = row.get("market") or {}
    if side == "a":
        size = _num(m.get("yes_ask_size_fp"))
        if size is None:
            size = _num(m.get("yes_ask_size"))
        return _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars")), size
    ybid, yask = _num(m.get("yes_bid_dollars")), _num(m.get("yes_ask_dollars"))
    bid, ask = _num(m.get("no_bid_dollars")), _num(m.get("no_ask_dollars"))
    if ask is None and ybid is not None:
        ask = round(1 - ybid, 4)
    if bid is None and yask is not None:
        bid = round(1 - yask, 4)
    size = _num(m.get("no_ask_size_fp"))
    if size is None:
        size = _num(m.get("yes_bid_size_fp"))
    if size is None:
        size = _num(m.get("yes_bid_size"))
    return bid, ask, size


def _commod_nc_liquid(row, side):
    """Is this rung's `side` tight and deep enough to be a real price? (ok, why)."""
    word = "yes" if side == "a" else "no"
    if not (row.get("tradeable") or {}).get(side):
        return False, f"{word} side not tradeable"
    bid, ask, size = commod_side_book(row, side)
    if bid is None or ask is None:
        return False, f"no two-sided {word} quote"
    if ask - bid > COMMOD_NC_MAX_SPREAD + 1e-9:
        return False, f"{word} spread {ask - bid:.2f} over {COMMOD_NC_MAX_SPREAD:.2f}"
    if size is not None and size < COMMOD_NC_MIN_ASK_SIZE:
        return False, f"{word} ask size {size:g} under {COMMOD_NC_MIN_ASK_SIZE}"
    return True, ""


def _commod_nc_best(name, side, sport, universe, now, quiet=False):
    """{series: row}: the cheapest in-band `side` per commodity inside the last-hour window."""
    if sport != "commodities_fav":
        return {}
    lo, hi = COMMOD_NC_BAND
    key = f"price_{side}"
    best, skipped = {}, {}
    for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []:
        series = r.get("series")
        if series not in COMMOD_FAV_SERIES or r.get("sport") != sport:
            continue
        exp = _ladder_close(r)
        if exp is None:
            continue
        local = exp.astimezone(COMMOD_FAV_TZ)
        if (local.hour, local.minute) != commod_fav_close_et(series):
            continue
        if not commod_fav_trading_day(local.date(), series):
            skipped.setdefault(series, f"{local.date()} is not a trading day for {series}")
            continue
        minutes = (exp - now).total_seconds() / 60.0
        if not (COMMOD_NC_TO_MIN - 1e-9 <= minutes <= COMMOD_NC_FROM_MIN + 1e-9):
            continue
        price = r.get(key)
        if price is None or r.get("price_draw") is not None:
            continue
        # 1e-9 either side: both ends are inclusive, and 0.98 must not fall out to float error.
        if not (lo - 1e-9 <= price <= hi + 1e-9):
            continue
        ok, why = _commod_nc_liquid(r, side)
        if not ok:
            skipped.setdefault(series, why)
            continue
        cur = best.get(series)
        if cur is None or (price, r["market_id"]) < (cur[key], cur["market_id"]):
            best[series] = r
    if not quiet:
        for series, why in sorted(skipped.items()):
            if series not in best:
                print(f"  {name}: skip {series}: {why}")
    return best


def _commod_nc_picks(name, side, sport, universe, now):
    """The lane's picks, minus any market a higher-priority commodity lane takes this read."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    best = _commod_nc_best(name, side, sport, universe, now)
    taken = set()
    for other in COMMOD_LANE_PRIORITY[:COMMOD_LANE_PRIORITY.index(name)]:
        if other == "commod_fav_band":
            taken |= {p["market_id"] for p in fetch_commod_fav_band(sport, universe, now, quiet=True)}
        else:
            o_side = "a" if other == "commod_nc_yes" else "b"
            taken |= {r["market_id"] for r in
                      _commod_nc_best(other, o_side, sport, universe, now, quiet=True).values()}
    key = f"price_{side}"
    word = "Yes" if side == "a" else "No"
    return [dict(market_id=r["market_id"], pick=side,
                 detail=f"cheapest {word} in band {r[key]:.2f}, "
                        f"{(_ladder_close(r) - now).total_seconds() / 60:.0f}m to close")
            for r in sorted(best.values(), key=lambda x: x["market_id"])
            if r["market_id"] not in taken]


def fetch_commod_nc_yes(sport, universe=None, now=None):
    """The cheapest Yes priced 0.90-0.98 (both ends inclusive) per commodity, 75-45 min out."""
    return _commod_nc_picks("commod_nc_yes", "a", sport, universe, now)


def fetch_commod_nc_no(sport, universe=None, now=None):
    """The cheapest No priced 0.90-0.98 (both ends inclusive) per commodity, 75-45 min out."""
    return _commod_nc_picks("commod_nc_no", "b", sport, universe, now)


def fetch_spot(domain):
    """Back the bucket today's spot price already sits in."""
    if domain != "crypto":
        return []
    groups = {}
    for r in (UNIVERSE or {}).get("crypto") or []:
        coin = COIN_OF_SERIES.get(r.get("series"))
        price = spot_price(coin) if coin else None
        if price is None or not in_range(price, r["market"]):
            continue
        groups.setdefault((r["series"], r["date"], round(price, 2)), []).append(r)
    return [dict(market_id=_most_uncertain(rs)["market_id"], pick="a",
                 detail=f"spot ${p:,.2f}")
            for (_s, _d, p), rs in groups.items()]


# ---------------------------------------------------------------------------
# OLBG community tips — boxing (plain HTTP)
# ---------------------------------------------------------------------------
#
# OLBG runs a tipster community: named accounts post a tip per fight, and the boxing
# listing prints each fight's MOST POPULAR "Win Fight" selection with its share of the
# tips ("9/14 Win Tips"). One page covers every upcoming card, so a run costs one request;
# robots.txt allows it for any user agent.
#
# Three things about this community decide the rule, all seen on the live page on
# 2026-09-12:
#   * its tipsters compete on PROFIT, so the most popular selection is often the draw at
#     15/1 or 17/1 (10 of 14 tips on Magsayo v Cortes). The venue boxing markets are
#     two-way and cannot back a draw, so a fight whose top tip is the draw is no call —
#     reading its second choice would put words in the community's mouth.
#   * a thin fight carries one or two tips. One account is not a consensus.
#   * the page lists UFC and other MMA bouts under the same boxing path. They cannot match
#     a boxing contest in the venue universe, so they fall away at matching.
# So a fight is a call only when a FIGHTER is the most popular selection, with at least
# OLBG_MIN_TIPS tips and a strict majority of them. A plurality (10 of 25 on Garcia v Benn,
# the rest split between Benn and the draw) is not a majority and is no call.
# Boxing, UFC and other MMA share one listing (OLBG sport 16). The page cannot tell them
# apart, so both sports read the same calls and matching sorts a bout into its sport.
OLBG_URLS = {"boxing": "https://www.olbg.com/betting-tips/Boxing/16",
             "mma": "https://www.olbg.com/betting-tips/Boxing/16"}
OLBG_MIN_TIPS = 3
_olbg_cache = {}


def parse_olbg(page):
    """OLBG listing page -> [{a, b, pick, date, detail}] for clear fighter consensus only."""
    out = []
    for block in re.split(r'<div class="grd tip', page)[1:]:
        name = re.search(r'itemprop="name">([^<]+)<', block)
        when = re.search(r'itemprop="startDate" datetime="([^"]+)"', block)
        sel = re.search(r'<div class="rw sel">.*?<h4[^>]*>([^<]+)</h4>\s*.*?'
                        r'<p class="truncate text-sm">([^<]+)</p>', block, re.S)
        tips = re.search(r'>(\d+)/(\d+) Win Tips<', block)
        if not (name and when and sel and tips):
            continue
        sides = re.split(r"\s+v\s+", html.unescape(name.group(1)).strip(), maxsplit=1)
        if len(sides) != 2:
            continue
        a, b = (x.strip() for x in sides)
        choice, market = html.unescape(sel.group(1)).strip(), sel.group(2).strip()
        n, total = int(tips.group(1)), int(tips.group(2))
        if market.lower() != "win fight" or total < OLBG_MIN_TIPS or n * 2 <= total:
            continue
        if choice.lower() in ("draw", "draw or technical draw"):
            continue
        if choice == a or (choice != b and sim(choice, a) > sim(choice, b)):
            pick = "a"
        else:
            pick = "b"
        out.append(dict(a=a, b=b, pick=pick, date=day(when.group(1)),
                        detail=f"{choice} {n}/{total} tips"))
    return out


def fetch_olbg(sport):
    if sport not in OLBG_URLS:
        return []
    url = OLBG_URLS[sport]
    if url not in _olbg_cache:
        try:
            page = _get_html(url, timeout=25)
        except RuntimeError as e:
            print(f"  ! olbg/{sport}: {str(e)[:80]}")
            _mark("olbg", False, "page unreachable")
            _olbg_cache[url] = []
            return []
        # A Cloudflare interstitial answers 200 with no rows. Say so, rather than report
        # "no consensus" for a page that was never actually read.
        if 'class="grd tip' not in page:
            wall = re.search(r"(?i)just a moment|challenge-platform|cf-chl", page)
            _mark("olbg", False, "Cloudflare challenge" if wall else "no tip rows on the page")
            _olbg_cache[url] = []
            return []
        _mark("olbg", True)
        _olbg_cache[url] = parse_olbg(page)
    return _olbg_cache[url]


# ---------------------------------------------------------------------------
# Pinnacle, through The Odds API
# ---------------------------------------------------------------------------
#
# Pinnacle closed its own public API on 2025-07-23. The Odds API carries its lines under
# the bookmaker key "pinnacle" (EU region) behind a keyed, documented, paid-or-free-tier
# API, which is the legitimate route — the pinnacle.com site's own guest endpoint answers
# too, but it is undocumented and Pinnacle does not serve US customers, so it is not used.
#
# CREDITS. /v4/sports and /v4/sports/{key}/events are free; /odds costs one credit per
# market per region, and `bookmakers=pinnacle` counts as one region. The free tier is 500
# a month and this workflow runs four times a day, so every paid call is earned: a sport
# key is only priced when its free event list has a contest inside the horizon that the
# venue universe actually lists, at most ODDS_MAX_CALLS per run, and never once the
# account is down to ODDS_RESERVE credits.
#
# THE KEY never appears in a log line: it travels in the query string, so errors are
# reported by status code alone, never by URL.

ODDS_API = "https://api.the-odds-api.com/v4"
ODDS_GROUPS = {"boxing": "Boxing", "mma": "Mixed Martial Arts", "cricket": "Cricket",
               "tennis": "Tennis", "soccer": "Soccer"}
# Sports whose venue markets are three-way: Pinnacle's draw price stays IN the de-vig there,
# because the venue row prices the draw separately and "home" must mean home, not "not away".
ODDS_THREE_WAY = ("soccer",)
# Pinnacle lines older than this are not logged. The Odds API warns its bookmaker odds can
# lag the bookmaker's site; a venue that has already moved on news would otherwise look like
# an edge against a price Pinnacle itself has abandoned.
PINNACLE_MAX_AGE_MIN = 60
# Which kinds count as "someone already covers this contest". Prediction markets do not:
# Kalshi quoting a Polymarket contest is another price, not a forecast.
COVERING_KINDS = ("Tipster site", "Statistical model", "Sportsbook", "Forecaster", "Baseline")
ODDS_HORIZON_DAYS = 4          # the same horizon the venue universe is fetched over
ODDS_MAX_CALLS = 4             # hard ceiling per run, whatever the budget says
ODDS_RESERVE = 25              # never spend the last few credits
# The free tier is 500 credits a month and they reset on the 1st (the-odds-api.com FAQ).
# A flat per-run cap cannot make that last: it does not know how many days are left, and
# every manual dispatch spends like a scheduled run — the first evening spent 17 credits in
# five runs, four of them dispatched by hand. So each run is allowed its fair share of what
# remains: (remaining - reserve) / runs left until the reset, where runs left assumes the
# four scheduled runs a day PLUS ODDS_RUN_SLACK for manual ones, and the reset is taken a
# day late in case it lands on the 1st in a timezone behind UTC.
# 10 since 2026-10-05: nine cron slots (every 3h, plus the 18:11Z one) and one daily
# workflow_dispatch from this Mac's launchd timer for crypto_fav_band's window. This MUST be
# at least the number of runs a day or pacing divides the remaining credits by too few runs
# and overspends. It is deliberately the SCHEDULED count and not the observed one: GitHub
# actually delivers about 4.2 cron runs a day here, so the real figure is lower and erring
# high only underspends, which is the safe direction for a monthly credit budget.
# 11 since 2026-10-08: commod_fav_band's WTI window (10:00-11:30 Central) adds one more
# window request a day; its 17:00 ET group shares the crypto window's run.
ODDS_RUNS_PER_DAY = 11         # 9 cron slots + 2 window dispatches
# Where Pinnacle has nothing to add, stop paying for it. Fixed before it was applied: once a
# sport has PINNACLE_RETIRE_N Pinnacle quotes in the ledger and not one of them disagreed
# with the venue by the betting edge, that sport's venue already prices like Pinnacle and a
# paid call there buys a quote that can never be a bet. The first 35 soccer quotes against
# Kalshi had a largest gap of 1.3pp. Re-judged every run from the retained ledger, so a
# sport comes back if its old quotes age out. A key with no uncovered contest is never paid
# for either; credits not spent stay in the balance, and the pacing hands them to later runs.
PINNACLE_RETIRE_N = 30
ODDS_RUN_SLACK = 1.25
ODDS_USAGE = {}                # {"remaining", "used", "calls"} for this run, for the page
_odds_sports = None


def _odds_key():
    import os
    return os.environ.get("ODDS_API_KEY", "").strip()


def _odds_get(path, params):
    """GET one Odds API endpoint -> (json, headers). Raises RuntimeError without the URL."""
    key = _odds_key()
    q = urllib.parse.urlencode(dict(params, apiKey=key))
    req = urllib.request.Request(f"{ODDS_API}{path}?{q}", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=25) as f:
            return json.load(f), dict(f.headers)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} on {path}") from None
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise RuntimeError(f"{type(e).__name__} on {path}") from None


def odds_allowance(remaining, now=None):
    """Paid calls this run may make so `remaining` credits last until the monthly reset."""
    if remaining is None:
        return 1                                   # balance unknown: spend cautiously
    now = now or datetime.now(timezone.utc)
    nxt = (datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=timezone.utc)
           + timedelta(days=1))
    runs_left = max(1.0, (nxt - now).total_seconds() / 86400 * ODDS_RUNS_PER_DAY
                    * ODDS_RUN_SLACK)
    return max(0, min(ODDS_MAX_CALLS, int((remaining - ODDS_RESERVE) // runs_left)))


def _odds_note_usage(headers):
    for h, k in (("x-requests-remaining", "remaining"), ("x-requests-used", "used")):
        v = next((val for name, val in headers.items() if name.lower() == h), None)
        if v is not None:
            try:
                ODDS_USAGE[k] = int(float(v))
            except ValueError:
                pass


def pinnacle_line(event):
    """(prices {name: decimal}, last_update datetime|None) for Pinnacle's h2h, or (None, None)."""
    for bk in event.get("bookmakers") or []:
        if bk.get("key") != "pinnacle":
            continue
        for mk in bk.get("markets") or []:
            if mk.get("key") != "h2h":
                continue
            prices = {o.get("name"): o.get("price") for o in mk.get("outcomes") or []
                      if o.get("name")}
            stamp = mk.get("last_update") or bk.get("last_update")
            try:
                upd = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")) if stamp else None
            except ValueError:
                upd = None
            return prices, upd
    return None, None


def pinnacle_prob(event, side_a, three_way=False):
    """De-vigged Pinnacle probability that `side_a` wins, from one /odds event.

    Two-way (boxing, MMA, tennis, cricket): a draw outcome is dropped before normalising —
    the venue markets are two-way and a draw there resolves as neither side.
    Three-way (soccer): the draw stays in the normalisation, because the venue prices the
    draw separately and the home side's probability must not absorb it.
    Returns None when Pinnacle has no usable h2h line on the event.
    """
    prices, _upd = pinnacle_line(event)
    if not prices:
        return None
    try:
        inv = {n: 1 / float(p) for n, p in prices.items() if p}
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if side_a not in inv:
        return None
    if three_way:
        if len(inv) != 3 or not any(str(n).lower() == "draw" for n in inv):
            return None
        return inv[side_a] / sum(inv.values())
    two = {n: v for n, v in inv.items() if str(n).lower() != "draw"}
    others = [v for n, v in two.items() if n != side_a]
    if len(others) != 1:
        return None
    pa, _pb = devig(two[side_a], others[0])
    return pa


def plan_pinnacle(universe, covered=None, now=None, retired=None):
    """Pinnacle quotes for every sport it covers, spending credits where nothing else looks.

    One pass across ALL sports rather than one sport at a time, so the run's credit
    allowance goes to the sport keys with the most contests that no tipster, model or book
    has covered — not to whichever sport the loop happens to reach first. Event lists are
    free; each paid /odds call prices a whole key, and every contest it returns is quoted,
    covered or not, since that costs nothing more.

    `covered` is {sport: set(market_id)} of contests some covering source already has.
    `retired` is the set of sports no paid call goes to (see PINNACLE_RETIRE_N).
    Returns {sport: [quote]}.
    """
    now = now or datetime.now(timezone.utc)
    covered = covered or {}
    retired = set(retired or ())
    out = {sp: [] for sp in universe if sp in ODDS_GROUPS and sp not in retired}
    ODDS_USAGE["retired"] = sorted(sp for sp in universe if sp in ODDS_GROUPS and sp in retired)
    if not out:
        return out
    if not _odds_key():
        _mark("pinnacle", False, "no ODDS_API_KEY in the environment")
        return out
    _odds_keys(next(iter(out)))                 # free: loads the sport list and the balance
    # Checked before any event list is read: past this point a readable list marks the feed
    # "ok", and the page would then never say why no prices arrived.
    if ODDS_USAGE.get("remaining") is not None and ODDS_USAGE["remaining"] < ODDS_RESERVE:
        _mark("pinnacle", False, f"credit reserve reached ({ODDS_USAGE['remaining']} left)")
        return out
    window = dict(commenceTimeFrom=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  commenceTimeTo=(now + timedelta(days=ODDS_HORIZON_DAYS))
                  .strftime("%Y-%m-%dT%H:%M:%SZ"))

    # 1. Free: which keys carry contests the venue universe lists with a real price, and how
    #    many of those contests are uncovered.
    candidates = []
    for sport in out:
        rows = [r for r in (universe.get(sport) or []) if not r.get("untraded")]
        if not rows:
            continue
        cov = covered.get(sport) or set()
        for key in _odds_keys(sport):
            try:
                events, _h = _odds_get(f"/sports/{key}/events", window)
            except RuntimeError as e:
                _mark("pinnacle", False, str(e))
                continue
            _mark("pinnacle", True)
            listed = uncovered = 0
            for r in rows:
                if any(pair_match(r["side_a"], r["side_b"], ev.get("home_team", ""),
                                  ev.get("away_team", ""), sport=sport)[0] > 0
                       for ev in events):
                    listed += 1
                    uncovered += r.get("market_id") not in cov
            if uncovered:
                candidates.append((uncovered, listed, sport, key))

    # 2. Paid: most uncovered contests first, then most listed. Never past the run's share.
    candidates.sort(key=lambda c: (-c[0], -c[1]))
    if "allowance" not in ODDS_USAGE:
        ODDS_USAGE["allowance"] = odds_allowance(ODDS_USAGE.get("remaining"), now)
    ODDS_USAGE["planned"] = [dict(sport=sp, key=k, uncovered=u, listed=l)
                             for u, l, sp, k in candidates]
    for uncovered, listed, sport, key in candidates:
        if ODDS_USAGE.get("calls", 0) >= ODDS_USAGE["allowance"]:
            if ODDS_USAGE["allowance"] == 0:
                _mark("pinnacle", False, "credit budget paced out until the monthly reset")
            break
        if ODDS_USAGE.get("remaining") is not None and ODDS_USAGE["remaining"] < ODDS_RESERVE:
            break                               # reached mid-run, after a paid call
        try:
            odds, headers = _odds_get(f"/sports/{key}/odds",
                                      dict(window, bookmakers="pinnacle", markets="h2h",
                                           oddsFormat="decimal", dateFormat="iso"))
        except RuntimeError as e:
            _mark("pinnacle", False, str(e))
            continue
        ODDS_USAGE["calls"] = ODDS_USAGE.get("calls", 0) + 1
        ODDS_USAGE.setdefault("spent_on", []).append(dict(sport=sport, key=key,
                                                          uncovered=uncovered))
        _odds_note_usage(headers)
        for ev in odds:
            home, away = ev.get("home_team"), ev.get("away_team")
            _prices, upd = pinnacle_line(ev)
            if upd is not None and (now - upd).total_seconds() > PINNACLE_MAX_AGE_MIN * 60:
                ODDS_USAGE["stale"] = ODDS_USAGE.get("stale", 0) + 1
                continue
            p = pinnacle_prob(ev, home, three_way=sport in ODDS_THREE_WAY)
            if p is None or not home or not away:
                continue
            out[sport].append(dict(a=home, b=away, prob_a=p, date=day(ev.get("commence_time"))))
    return out


def fetch_pinnacle(sport):
    """One sport's Pinnacle quotes, for callers outside the planned publish pass."""
    return plan_pinnacle({sport: (UNIVERSE or {}).get(sport) or []}).get(sport, [])


# ---------------------------------------------------------------------------
# Pinnacle's goal total against Kalshi's (2026-09-22)
# ---------------------------------------------------------------------------
# The forecasting lane is finished: on 152 graded fixtures the book's de-vigged fair price
# was accurate to within a point on four of five markets, and our own model was worse than
# it on all five. What is NOT finished is the PRICE. Kalshi is a young exchange with a wide
# book; Pinnacle is the sharpest there is. Where the two disagree on the same line, one of
# them is wrong, and it costs nothing to find out which — no model, no forecast, no form.
#
# This is the same test the h2h lane already ran and LOST: 57 soccer match-winner quotes
# against Kalshi never once reached the 3pp edge, so soccer is retired from paid h2h calls.
# That result is about the match winner only. Totals are a different market with a different
# book, and the comparison has never been made, here or (as far as the literature goes)
# anywhere. If it comes back like the h2h one did, that is an answer too, and a cheap one.
#
# 2.5 ONLY, and that is not a preference. The Odds API returns one main total per bookmaker,
# and Pinnacle's is almost always 2.5; every other line would need the alternate-totals
# market, which costs another credit per call. So the two venues are compared where they
# already quote the same number — which is also the line where a match is least decided in
# advance, and therefore where a real disagreement has the most room to show.
PIN_TOTALS_POINT = 2.5
PIN_TOTALS_MAX_CALLS = 1       # one league key per run; the allowance split is below


def pinnacle_total_prob(event, point):
    """De-vigged Pinnacle probability that the match goes OVER `point`, or None.

    Only the exact line is read. A 2.5 quote is not evidence about a 2.75 market, and
    converting between them needs a goal model — which is the thing this lane exists to
    avoid relying on.
    """
    for bk in event.get("bookmakers") or []:
        if bk.get("key") != "pinnacle":
            continue
        for mk in bk.get("markets") or []:
            if mk.get("key") != "totals":
                continue
            over = under = None
            for o in mk.get("outcomes") or []:
                try:
                    if float(o.get("point")) != float(point):
                        continue
                except (TypeError, ValueError):
                    continue
                if str(o.get("name")).lower() == "over":
                    over = o.get("price")
                elif str(o.get("name")).lower() == "under":
                    under = o.get("price")
            if not over or not under:
                return None
            try:
                pa, _pb = devig(1 / float(over), 1 / float(under))
            except (TypeError, ValueError, ZeroDivisionError):
                return None
            return pa
    return None


def _pinnacle_totals_gap(event, point):
    """Why `event` has no de-viggable Pinnacle total at `point`, or None when it does.

    ("no_totals", []) when Pinnacle has no totals market, or a totals market that
    does not carry both sides of `point`. ("other_point", [points...]) when the
    main total is some other number. The points are listed in the order the
    response gives them, each once. Only the first totals market is read, which
    is the same market pinnacle_total_prob prices or refuses.
    """
    target = float(point)
    found = False
    points = []
    over = under = False
    for bk in event.get("bookmakers") or []:
        if bk.get("key") != "pinnacle":
            continue
        for mk in bk.get("markets") or []:
            if mk.get("key") != "totals":
                continue
            found = True
            for o in mk.get("outcomes") or []:
                try:
                    p = float(o.get("point"))
                except (TypeError, ValueError):
                    continue
                if p not in points:
                    points.append(p)
                if p != target:
                    continue
                name = str(o.get("name")).lower()
                if name == "over" and o.get("price"):
                    over = True
                elif name == "under" and o.get("price"):
                    under = True
            break
        if found:
            break
    if over and under:
        return None
    if found and points and all(p != target for p in points):
        return ("other_point", points)
    return ("no_totals", points if found else [])


def _pin_totals_note(entry, market_id, why, points=None):
    """Count one listed row on this totals_on entry that produced no quote."""
    entry["empty"][why] = entry["empty"].get(why, 0) + 1
    row = dict(market_id=market_id, empty=why)
    if why == "other_point":
        seen = entry["empty"].setdefault("points", [])
        listed = []
        for p in points or []:
            if p not in seen:
                seen.append(p)
            if p not in listed:
                listed.append(p)
        row["points"] = listed
    entry["rows"].append(row)


def plan_pinnacle_totals(universe, now=None):
    """Pinnacle's main goal total for the fixtures Kalshi lists an over-2.5 market on.

    At most PIN_TOTALS_MAX_CALLS. While the match-winner lane can still log, that
    is also at most half the run's paced allowance, so this lane cannot take the
    credit that lane was about to spend. Once that lane is fully paused it spends
    nothing, and this lane may use the whole allowance. The event list that picks
    WHICH key to buy is free and already cached by pinnacle_events().
    Returns {sport: [{market_id, prob_a}]}.

    Each paid key is recorded on ODDS_USAGE["totals_on"]. Every listed row that
    comes back empty says why: no_event, no_totals, other_point (with the points
    seen), or stale. A quarter line is not priced. It is counted.
    """
    now = now or datetime.now(timezone.utc)
    out = {}
    rows = [(sp, r) for sp in universe if sp.split("_cup")[0].split("_intl")[0] == "soccer_o25"
            for r in (universe.get(sp) or []) if not r.get("untraded") and r.get("espn_home")]
    if not rows:
        return out
    # This lane reports its own read. Before 2026-10-11 it reported none, so the
    # Sandbox feed check judged it on picks alone and printed "could not be read"
    # on a run that HAD read Pinnacle and found no 2.5 line on the one key it
    # bought (MLS: 14 of 16 events at 3.0-3.75, two with no totals). No line at
    # the point is an absence of opinion, not a dead feed.
    if not _odds_key():
        _mark("pin_totals", False, "no ODDS_API_KEY in the environment")
        return out
    events = pinnacle_events("soccer")               # free; also loads the credit balance
    if not events:
        _mark("pin_totals", False, "no Odds API soccer events")
        return out
    if ODDS_USAGE.get("remaining") is not None and ODDS_USAGE["remaining"] < ODDS_RESERVE:
        _mark("pinnacle", False, f"credit reserve reached ({ODDS_USAGE['remaining']} left)")
        _mark("pin_totals", False, f"credit reserve reached ({ODDS_USAGE['remaining']} left)")
        return out
    if "allowance" not in ODDS_USAGE:
        ODDS_USAGE["allowance"] = odds_allowance(ODDS_USAGE.get("remaining"), now)
    # At most one call. This lane is fetched with the other challengers, BEFORE the
    # match-winner pass plans its spending. While that lane can still log, this one
    # takes at most half the run's paced allowance, so it cannot spend the credit the
    # older lane was about to use. On a one-credit run that halving leaves this lane
    # nothing. Once the match-winner lane is fully paused it spends nothing, and the
    # saved half would sit unused until the allowance climbs back to 2, so this lane
    # may use the whole paced allowance. The one-call cap stays either way.
    if source_fully_paused("pinnacle"):
        share = ODDS_USAGE["allowance"]
    else:
        share = ODDS_USAGE["allowance"] // 2
    left = min(PIN_TOTALS_MAX_CALLS, share)
    if left <= 0:
        _mark("pin_totals", False, "no paced credit left for this run")
        return out

    # Which Odds API key covers most of the fixtures Kalshi has priced. One row is matched to
    # at most one event, so a key cannot be credited twice for the same fixture.
    hits = {}
    for sp, r in rows:
        best = None
        for ev in events:
            score, _flip = pair_match(r["espn_home"], r["espn_away"], ev["a"], ev["b"], sport="soccer")
            if score > 0 and (best is None or score > best[0]):
                best = (score, ev)
        if best:
            hits.setdefault(best[1]["key"], []).append((sp, r, best[1]))
    window = dict(commenceTimeFrom=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                  commenceTimeTo=(now + timedelta(days=ODDS_HORIZON_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    for key, want in sorted(hits.items(), key=lambda kv: -len(kv[1]))[:left]:
        try:
            odds, headers = _odds_get(f"/sports/{key}/odds",
                                      dict(window, bookmakers="pinnacle", markets="totals",
                                           oddsFormat="decimal", dateFormat="iso"))
        except RuntimeError as e:
            _mark("pinnacle", False, str(e))
            _mark("pin_totals", False, str(e))
            continue
        _mark("pin_totals", True)
        ODDS_USAGE["calls"] = ODDS_USAGE.get("calls", 0) + 1
        entry = dict(key=key, listed=len(want),
                     empty=dict(no_event=0, no_totals=0, other_point=0, stale=0, points=[]),
                     rows=[])
        ODDS_USAGE.setdefault("totals_on", []).append(entry)
        _odds_note_usage(headers)
        for sp, r, _ev in want:
            matched = None
            for e2 in odds:
                if pair_match(r["espn_home"], r["espn_away"], e2.get("home_team", ""),
                              e2.get("away_team", ""), sport="soccer")[0] <= 0:
                    continue
                matched = e2
                break
            if matched is None:
                _pin_totals_note(entry, r.get("market_id"), "no_event")
                continue
            # A line Pinnacle has already moved on is not a disagreement with Kalshi,
            # it is a stale number; the h2h lane drops those for the same reason.
            _p, upd = pinnacle_line(matched)
            stamp = next((m.get("last_update") for bk in matched.get("bookmakers") or []
                          if bk.get("key") == "pinnacle"
                          for m in bk.get("markets") or [] if m.get("key") == "totals"), None)
            try:
                upd = datetime.fromisoformat(str(stamp).replace("Z", "+00:00")) if stamp else upd
            except ValueError:
                pass
            if upd is not None and (now - upd).total_seconds() > PINNACLE_MAX_AGE_MIN * 60:
                ODDS_USAGE["stale"] = ODDS_USAGE.get("stale", 0) + 1
                _pin_totals_note(entry, r.get("market_id"), "stale")
                continue
            prob = pinnacle_total_prob(matched, PIN_TOTALS_POINT)
            if prob is not None:
                out.setdefault(sp, []).append(dict(market_id=r["market_id"], prob_a=prob))
                continue
            why, pts = _pinnacle_totals_gap(matched, PIN_TOTALS_POINT) or ("no_totals", [])
            _pin_totals_note(entry, r.get("market_id"), why, pts)
    return out


_pin_totals_cache = {}


def fetch_pin_totals(sport, universe=None):
    """Pinnacle's over-2.5 probability on every Kalshi over-2.5 market it also prices.

    Planned once per run across all three scopes, because one paid call covers a whole
    league key and the league's cup ties may sit in another domain.
    """
    uni = universe if universe is not None else (UNIVERSE or {})
    key = id(uni)
    if key not in _pin_totals_cache:
        _pin_totals_cache.clear()
        try:
            _pin_totals_cache[key] = plan_pinnacle_totals(uni)
        except Exception as e:                      # a dead feed must not stop the run
            print(f"  ! pinnacle totals plan failed: {type(e).__name__}: {str(e)[:70]}")
            _pin_totals_cache[key] = {}
    return _pin_totals_cache[key].get(sport, [])


def _odds_keys(sport):
    """Active, non-outright Odds API sport keys for one of our sports (free /sports)."""
    global _odds_sports
    if _odds_sports is None:
        try:
            _odds_sports, headers = _odds_get("/sports", {})
            _odds_note_usage(headers)
        except RuntimeError as e:
            _mark("pinnacle", False, str(e))
            _odds_sports = []
    return [s["key"] for s in _odds_sports
            if s.get("group") == ODDS_GROUPS.get(sport) and s.get("active")
            and not s.get("has_outrights")]


_pinnacle_event_cache = {}


def pinnacle_events(sport):
    """[{a, b, start}] for every event the Odds API lists in `sport`. Free: /events only.

    Cached per sport for the run, so re-timing the universe and pricing it share one call.
    """
    if sport in _pinnacle_event_cache:
        return _pinnacle_event_cache[sport]
    out = []
    if _odds_key() and sport in ODDS_GROUPS:
        now = datetime.now(timezone.utc)
        window = dict(commenceTimeFrom=(now - timedelta(hours=FIGHT_LOOKBACK_H))
                      .strftime("%Y-%m-%dT%H:%M:%SZ"),
                      commenceTimeTo=(now + timedelta(days=ODDS_HORIZON_DAYS))
                      .strftime("%Y-%m-%dT%H:%M:%SZ"))
        for key in _odds_keys(sport):
            try:
                events, _h = _odds_get(f"/sports/{key}/events", window)
            except RuntimeError as e:
                _mark("pinnacle", False, str(e))
                continue
            for ev in events:
                try:
                    st = datetime.fromisoformat(str(ev["commence_time"]).replace("Z", "+00:00"))
                except (KeyError, TypeError, ValueError):
                    continue
                out.append(dict(a=ev.get("home_team", ""), b=ev.get("away_team", ""),
                                start=st, key=key))
    _pinnacle_event_cache[sport] = out
    return out


def apply_pinnacle_starts(sport, rows, events=None, now=None):
    """Re-time fight rows from Pinnacle's per-bout commence time. Returns (rows, stats).

    A row matched to a Pinnacle event gets start = commence - PINNACLE_START_MARGIN_MIN
    and start_source "pinnacle". A row with no match keeps its venue start, and is dropped
    if that start has already passed — exactly the rule every other sport runs under, so
    an un-retimed bout can never be logged later than before.
    """
    now = now or datetime.now(timezone.utc)
    events = pinnacle_events(sport) if events is None else events
    kept, matched, shifts = [], 0, []
    for r in rows:
        best = None
        for ev in events:
            score, _flip = pair_match(r["side_a"], r["side_b"], ev["a"], ev["b"], sport=sport)
            if score > 0 and (best is None or score > best[0]):
                best = (score, ev)
        venue_start = datetime.fromisoformat(str(r["start"]))
        if venue_start.tzinfo is None:
            venue_start = venue_start.replace(tzinfo=timezone.utc)
        if best:
            st = best[1]["start"] - timedelta(minutes=PINNACLE_START_MARGIN_MIN)
            # Never trust a match that disagrees with the venue by more than a day: two
            # bouts between the same surnames on different cards is a wrong match.
            if abs((st - venue_start).total_seconds()) <= 24 * 3600:
                shifts.append((st - venue_start).total_seconds() / 60)
                r = dict(r, start=st.isoformat(), date=st.strftime("%Y-%m-%d"),
                         start_source="pinnacle", venue_start=venue_start.isoformat())
                matched += 1
                kept.append(r)
                continue
        if venue_start >= now - timedelta(minutes=5):
            kept.append(dict(r, start_source="venue"))
    return kept, dict(matched=matched, dropped=len(rows) - len(kept), shifts=shifts)


ESPN_MATCH_DAYS = 3


def apply_espn_starts(rows, fixtures=None, now=None):
    """Re-time Kalshi soccer rows from ESPN's kickoff. Returns (rows, stats).

    Kalshi publishes no kickoff: a soccer row's start is its expected expiration minus three
    hours, and its ticker date can be a placeholder — Torino v Roma was listed for Sep 13 at
    10:30 while ESPN had it on Sep 14 at 16:30. ESPN's fixture feed (the one the boards use)
    has the real kickoff, so a row matched to an ESPN fixture — same two clubs, home first,
    within ESPN_MATCH_DAYS — takes that kickoff (start_source "espn", the Kalshi estimate
    kept as venue_start). A row whose ESPN fixture has started or finished is dropped. An
    unmatched row keeps Kalshi's estimate under the usual rule. Fail-soft: no ESPN feed, no
    change.
    """
    now = now or datetime.now(timezone.utc)
    if fixtures is None:
        try:
            import streaks_fetch
            fixtures = streaks_fetch.load_or_fetch()["fixtures"]
        except Exception:
            return rows, dict(matched=0, dropped=0, shifts=[], feed=False)
    fx = []
    for f in fixtures:
        try:
            ko = datetime.fromisoformat(str(f.get("kickoff")).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        fx.append((ko, f))
    kept, matched, shifts = [], 0, []
    for r in rows:
        try:
            est = datetime.fromisoformat(str(r["start"]))
        except (KeyError, TypeError, ValueError):
            kept.append(r)
            continue
        if est.tzinfo is None:
            est = est.replace(tzinfo=timezone.utc)
        best, second = None, None
        for ko, f in fx:
            if abs((ko - est).total_seconds()) > ESPN_MATCH_DAYS * 86400:
                continue
            score, flip = pair_match(r["side_a"], r["side_b"], f["home"], f["away"], sport="soccer")
            if score <= 0 or flip:
                continue
            if best is None or score > best[0]:
                best, second = (score, ko, f), best
            elif second is None or score > second[0]:
                second = (score, ko, f)
        if best and not (second and abs(best[0] - second[0]) < 1e-9 and second[1] != best[1]):
            _score, ko, f = best
            if f.get("played") or ko <= now:
                continue                              # already under way or finished
            shifts.append((ko - est).total_seconds() / 60)
            matched += 1
            kept.append(dict(r, start=ko.isoformat(), date=ko.strftime("%Y-%m-%d"),
                             start_source="espn", venue_start=est.isoformat()))
            continue
        kept.append(r)
    return kept, dict(matched=matched, dropped=len(rows) - len(kept), shifts=shifts, feed=True)


# ---------------------------------------------------------------------------
# Verified start times for Kalshi cricket
# ---------------------------------------------------------------------------
# Cricket expected_expiration_time is the scheduled start PLUS four hours, so the
# three-hours-early estimate every other sport uses lands sixty minutes AFTER the
# start. Three public clocks name the real start, and on the open book they agree
# to the minute:
#   the event ticker's HHMM, which is America/New_York (26OCT010030 = 00:30 ET)
#   the rules sentence ("originally scheduled for Oct 1, 2026 at 12:30 AM EDT")
#   a cricket_match milestone's start_date, from the milestones endpoint
# A row is verified only when those still agree and the match is still pre-match.
# Anything short of that stays an estimate, and the feed goes on refusing the bet.
KALSHI_MILESTONES = "https://api.elections.kalshi.com/trade-api/v2/milestones"
_EASTERN = "America/New_York"
# The label has to be the abbreviation America/New_York is actually on at that
# wall-clock time. EST in September is not EDT, even when the arithmetic lands
# on the same UTC instant.
_EASTERN_OFFSETS = {"EDT": timedelta(hours=-4), "EST": timedelta(hours=-5)}
_RULES_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12,
}
# Longer than any live rules_primary (the open book on 2026-09-29 peaked at 234).
# Applied to the raw text, before NFKC or the Unicode category scan.
RULES_MAX_LEN = 600
# The whole sentence Kalshi publishes, and nothing else:
#   If <A or B> wins the <A> vs <B> men's|women's professional <competition>
#   cricket match originally scheduled for <Mon D, YYYY at H:MM AM|PM EDT|EST>,
#   then the market resolves to Yes.
# The winner has to be exactly A or exactly B, and A and B have to be different
# teams: equal as written, or equal case-insensitively after NFKC, is not a match.
# Names are split on spaces and checked token by token, so there is no nested
# quantifier to backtrack. Each word is normalised (lowercased, hyphens and
# apostrophes removed, parentheses and punctuation stripped) and refused when
# it starts with a reschedule stem, or when the whole word is a time, a zone,
# a spelled-out number, or a month. The word 'new' is a name (New Zealand,
# New South Wales, Newcastle). The phrases 'new time', 'new date' and
# 'new start' are refused. 're-scheduled' and "post'poned" therefore
# meet the stem 'resched' / 'postpon', and '(Delay)' meets 'delay'.
# Digits are allowed only as one of RULES_DIGIT_TOKENS. The open book on
# 2026-09-29 also uses a parenthetical country tag, "Warriors (SA)", and no
# '.' or '&', so those two stay refused. Stripping punctuation keeps the
# digits, so Twenty20 does not become the number word 'twenty'.
RULES_DIGIT_TOKENS = frozenset({
    "T10", "T10s", "T20", "T20s", "Pro20", "Pro40", "Twenty20",
})
# A normalised word is refused when it starts with one of these.
_RULES_STEMS = (
    "postpon", "resched", "delay", "defer", "revis", "chang", "shift",
    "amend", "moved", "relocat", "suspend", "abandon", "cancel", "resum", "updat",
)
# Whole words, after the same normalisation. Zones sit with them. Month names
# and the earlier exact denials (start, time, until, brought, forward, put,
# back, pushed) stay refused: dropping them would verify a sentence this check
# already turns down.
_RULES_WHOLE_WORDS = frozenset({
    "now", "later", "earlier", "tonight", "tomorrow", "today", "yesterday",
    "morning", "afternoon", "evening", "night", "noon", "midnight",
    "hour", "hours", "hrs", "oclock", "am", "pm",
    "until", "start", "time", "brought", "forward", "put", "back", "pushed",
}) | frozenset(_RULES_MONTHS)
# Two-word phrases. 'new' alone is a name; these are not.
_RULES_PHRASES = frozenset({
    ("new", "time"),
    ("new", "date"),
    ("new", "start"),
})
# Zone abbreviations a start is written in, plus the same kind of label.
# WEST is not listed: it is the word in West Indies, and a name stays a name.
_RULES_ZONES = frozenset({
    "edt", "est", "et", "pst", "pdt", "pt", "cst", "cdt", "ct", "mst", "mdt", "mt",
    "akst", "akdt", "hst", "hast", "hadt", "ast", "adt",
    "gmt", "utc", "bst", "wet", "cet", "cest", "eet", "eest",
    "ist", "pkt", "slst", "slt", "npt", "bdt",
    "aest", "aedt", "acst", "acdt", "awst", "nzst", "nzdt",
    "sast", "wat", "gst", "sgt", "hkt", "jst", "kst", "ict",
})
_RULES_NUMBER_WORDS = frozenset({
    "one", "two", "three", "four", "five", "six",
    "seven", "eight", "nine", "ten", "eleven", "twelve",
    "hundred", "thousand",
})
_RULES_CLOCK_TAILS = frozenset({
    "o'clock", "oclock", "am", "pm", "a.m.", "p.m.", "a.m", "p.m",
})
_RULES_PREFIX = "If "
_RULES_WINS = " wins the "
_RULES_VS = " vs "
_RULES_GENDERS = (" men's professional ", " women's professional ")
_RULES_SCHED = " cricket match originally scheduled for "
_RULES_TAIL = ", then the market resolves to Yes."
_TICKER_HHMM = re.compile(r"-(\d{2})([A-Z]{3})(\d{2})(\d{4})(?:[^0-9]|$)")
# Successes only. A failed fetch is not stored: caching [] would turn an outage
# into "this event has no milestone" for the rest of the run.
_kalshi_milestone_cache = {}


def kalshi_ticker_start(event_ticker):
    """Scheduled start encoded in a Kalshi ticker, as UTC, or None.

    The four digits after the date are HHMM in America/New_York. zoneinfo applies
    EDT or EST, including the 2026-11-01 fallback, so 00:30 ET is 04:30Z in October
    and 05:30Z in November. A ticker with no HHMM, or an impossible clock, is None.
    """
    m = _TICKER_HHMM.search(str(event_ticker))
    if not m or m.group(2) not in MONTHS:
        return None
    yy, mon, dd, hhmm = m.groups()
    hh, mm = int(hhmm[:2]), int(hhmm[2:])
    if hh > 23 or mm > 59:
        return None
    try:
        local = datetime(2000 + int(yy), MONTHS[mon], int(dd), hh, mm,
                         tzinfo=ZoneInfo(_EASTERN))
    except (ValueError, OverflowError):
        return None
    return local.astimezone(timezone.utc)


def _normalise_rules_text(text):
    """NFKC, then every whitespace run collapsed to one space.

    NBSP and newlines become an ordinary space. Hyphens and colons are left
    as they are: the template matches the sentence Kalshi publishes, and
    stripping characters would hide a date the template is supposed to reject.
    """
    s = unicodedata.normalize("NFKC", str(text or ""))
    return re.sub(r"\s+", " ", s).strip()


def _alpha_piece(piece):
    """Letters, with an apostrophe only between two letters."""
    if not piece or not piece.isascii() or not any(c.isalpha() for c in piece):
        return False
    for i, ch in enumerate(piece):
        if ch.isalpha():
            continue
        if (ch != "'" or i == 0 or i + 1 == len(piece)
                or not piece[i - 1].isalpha() or not piece[i + 1].isalpha()):
            return False
    return True


def _plain_name_token(tok):
    """A name word: letters and apostrophes, or those joined by a single hyphen."""
    parts = tok.split("-")
    return all(_alpha_piece(p) for p in parts)


def _paren_token(tok):
    """A parenthetical tag such as '(SA)'. Digits inside the parentheses are not a tag."""
    return len(tok) >= 3 and tok[0] == "(" and tok[-1] == ")" and _alpha_piece(tok[1:-1])


def _slot_core(tok):
    """The letters inside a parenthetical tag, or the word itself."""
    if len(tok) >= 2 and tok.startswith("(") and tok.endswith(")"):
        return tok[1:-1]
    return tok


def _normalise_slot_word(text):
    """Lowercase, hyphens and apostrophes removed, parentheses and punctuation stripped.

    Digits stay. 're-scheduled' is 'rescheduled', '(Delay)' is 'delay',
    'a.m.' is 'am', and 'Twenty20' stays 'twenty20'.
    """
    return "".join(ch for ch in str(text).lower() if ch.isalnum())


def _word_refused(word):
    """True when a normalised word is a stem, a whole time/zone/month word, or a number."""
    if not word:
        return False
    if any(word.startswith(stem) for stem in _RULES_STEMS):
        return True
    return word in _RULES_WHOLE_WORDS or word in _RULES_ZONES or word in _RULES_NUMBER_WORDS


def _token_denied(tok):
    """True when the word, or a hyphen/apostrophe piece of it, is refused.

    The joined form is what catches 're-scheduled' and "post'poned". The pieces
    are checked too, so 'brought-forward' is still 'brought' and 'forward'.
    """
    core = _slot_core(tok)
    if _word_refused(_normalise_slot_word(core)):
        return True
    pieces = [p for p in core.replace("'", "-").split("-") if p]
    return any(_word_refused(_normalise_slot_word(p)) for p in pieces)


def _token_clock(tok):
    """True when the normalised word is a time written out, AM/PM, or a time zone."""
    return _token_denied(tok)


def _spelled_clock(toks):
    """True when a number from one to twelve is followed by o'clock, AM, or PM."""
    flat = []
    for tok in toks:
        core = _slot_core(tok)
        flat.extend(p.lower() for p in core.split("-") if p)
    for left, right in zip(flat, flat[1:]):
        tail = right.replace("'", "").replace(".", "")
        if left in _RULES_NUMBER_WORDS and (right in _RULES_CLOCK_TAILS or tail in ("oclock", "am", "pm")):
            return True
    return False


def _slot_norm_words(toks):
    """Normalised words of a slot, hyphen pieces kept separate.

    'New Zealand' is 'new', 'zealand'. 'new-date' is 'new', 'date', so the
    phrase check sees the same pair a space would.
    """
    words = []
    for tok in toks:
        core = _slot_core(tok)
        pieces = [p for p in core.replace("'", "-").split("-") if p]
        if len(pieces) > 1:
            words.extend(_normalise_slot_word(p) for p in pieces)
        else:
            words.append(_normalise_slot_word(core))
    return [w for w in words if w]


def _phrase_refused(toks):
    """True when two neighbouring words are 'new time', 'new date', or 'new start'."""
    words = _slot_norm_words(toks)
    return any((left, right) in _RULES_PHRASES for left, right in zip(words, words[1:]))


def _slot_ok(slot):
    """True when every word is a name word, a '(Letters)' tag, or an approved digit token."""
    if not slot:
        return False
    toks = slot.split(" ")
    for tok in toks:
        if not tok:
            return False
        if _token_denied(tok) or _token_clock(tok):
            return False
        if tok in RULES_DIGIT_TOKENS or _paren_token(tok) or _plain_name_token(tok):
            continue
        return False
    if _spelled_clock(toks) or _phrase_refused(toks):
        return False
    return True


def _same_team(a, b):
    """True when the two sides are one team, as written or by case after NFKC."""
    if a == b:
        return True
    return (unicodedata.normalize("NFKC", a).casefold()
            == unicodedata.normalize("NFKC", b).casefold())


class _RulesClaim:
    """One parsed template. `instant` is the scheduled-for time in UTC."""

    def __init__(self, instant):
        self.instant = instant


def _scheduled_instant(when):
    """UTC instant for the scheduled-for slot, or None if the zone label is wrong.

    The slot is seven words, 'Oct 1, 2026 at 12:30 AM EDT'. EDT or EST has to be
    the abbreviation America/New_York is on at that wall time. 'Sep 30, 2026 at
    11:30 PM EST' is still EDT, so the label is refused even though a fixed
    UTC-5 offset would land on the milestone.
    """
    parts = when.split(" ")
    if len(parts) != 7:
        return None
    mon_s, day_s, year_s, at, hm, ap, label = parts
    offset = _EASTERN_OFFSETS.get(label)
    month = _RULES_MONTHS.get(mon_s.lower())
    if at != "at" or ap not in ("AM", "PM") or offset is None or month is None:
        return None
    if not day_s.endswith(",") or not day_s[:-1].isdigit() or not 1 <= len(day_s[:-1]) <= 2:
        return None
    if len(year_s) != 4 or not year_s.isdigit():
        return None
    if hm.count(":") != 1:
        return None
    hh_s, mm_s = hm.split(":")
    if not hh_s.isdigit() or not 1 <= len(hh_s) <= 2 or len(mm_s) != 2 or not mm_s.isdigit():
        return None
    hh, mm = int(hh_s), int(mm_s)
    if not (1 <= hh <= 12 and 0 <= mm <= 59):
        return None
    if ap == "AM":
        hh = 0 if hh == 12 else hh
    else:
        hh = hh if hh == 12 else hh + 12
    try:
        local = datetime(int(year_s), month, int(day_s[:-1]), hh, mm)
    except ValueError:
        return None
    zone = ZoneInfo(_EASTERN)
    try:
        aware = local.replace(tzinfo=zone)
    except (ValueError, OverflowError):
        return None
    utc = aware.astimezone(timezone.utc)
    back = utc.astimezone(zone)
    if (back.year, back.month, back.day, back.hour, back.minute) != (
            local.year, local.month, local.day, local.hour, local.minute):
        return None
    if aware.utcoffset() != offset or aware.tzname() != label:
        return None
    return utc.astimezone(timezone.utc)


def _parse_rules_claim(norm):
    """The template claim, or None. Splits on fixed phrases; it does not backtrack."""
    if not isinstance(norm, str) or not norm.startswith(_RULES_PREFIX) or not norm.endswith(_RULES_TAIL):
        return None
    body = norm[len(_RULES_PREFIX):-len(_RULES_TAIL)]
    win_at = body.find(_RULES_WINS)
    if win_at <= 0:
        return None
    winner = body[:win_at]
    rest = body[win_at + len(_RULES_WINS):]
    vs_at = rest.find(_RULES_VS)
    if vs_at <= 0:
        return None
    side_a = rest[:vs_at]
    rest = rest[vs_at + len(_RULES_VS):]
    gender_at = None
    gender_len = 0
    for phrase in _RULES_GENDERS:
        at = rest.find(phrase)
        if at > 0 and (gender_at is None or at < gender_at):
            gender_at, gender_len = at, len(phrase)
    if gender_at is None:
        return None
    side_b = rest[:gender_at]
    rest = rest[gender_at + gender_len:]
    sched_at = rest.find(_RULES_SCHED)
    if sched_at <= 0:
        return None
    competition = rest[:sched_at]
    when = rest[sched_at + len(_RULES_SCHED):]
    if winner not in (side_a, side_b):
        return None
    if _same_team(side_a, side_b):
        return None
    if not (_slot_ok(side_a) and _slot_ok(side_b) and _slot_ok(competition)):
        return None
    instant = _scheduled_instant(when)
    if instant is None:
        return None
    return _RulesClaim(instant)


class _RulesTemplate:
    """fullmatch stand-in. The match is the parsed claim, never a backtracking regex."""

    def fullmatch(self, text):
        return _parse_rules_claim(text)


_RULES_TEMPLATE_RE = _RulesTemplate()


def _rules_instant(m):
    """UTC instant of a parsed claim, or None."""
    if isinstance(m, _RulesClaim):
        return m.instant
    return None


def _rules_sentence(text, start):
    """True when this one sentence is the template for `start`.

    None means the sentence is empty and can be ignored. False refuses the row:
    a raw sentence longer than RULES_MAX_LEN (checked before NFKC or the
    category scan), a format character, anything outside printable ASCII,
    or text that is not the whole Kalshi template.
    """
    raw = str(text or "")
    if len(raw) > RULES_MAX_LEN:
        return False
    if any(unicodedata.category(ch) == "Cf" for ch in raw):
        return False
    norm = _normalise_rules_text(raw)
    if not norm:
        return None
    if len(norm) > RULES_MAX_LEN:
        return False
    if any(ord(ch) < 32 or ord(ch) > 126 for ch in norm):
        return False
    m = _RULES_TEMPLATE_RE.fullmatch(norm)
    if not m:
        return False
    instant = _rules_instant(m)
    if instant is None or instant != start:
        return False
    return True


def _rules_support_start(texts, start):
    """True when every rules sentence is the template and at least one is present.

    An empty sentence is ignored. Anything else — a second sentence, a
    reschedule phrase, or a clock the template does not spell — is a refusal.
    Only rules_primary is collected; rules_secondary is not read. No sentence
    at all is not agreement.
    """
    agreed = False
    for text in texts:
        verdict = _rules_sentence(text, start)
        if verdict is None:
            continue
        if verdict is not True:
            return False
        agreed = True
    return agreed


def kalshi_listed_start(sport, event_ticker, expected_end):
    """Unverified start stored for a Kalshi venue row.

    Every sport but cricket keeps expected expiration minus three hours. Cricket's
    expiration is four hours after the scheduled start, so that subtraction is an
    hour late. Cricket takes the earlier of the ticker's Eastern start and
    expiration minus four hours, and never the three-hour figure, so the logging
    cutoff cannot sit after the scheduled start.
    """
    if sport != "cricket":
        if expected_end is None:
            return None
        return expected_end - timedelta(hours=3)
    cands = []
    if expected_end is not None:
        end = expected_end
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        cands.append(end - timedelta(hours=4))
    ticker = kalshi_ticker_start(event_ticker)
    if ticker is not None:
        cands.append(ticker)
    return min(cands) if cands else None


def _aware_utc(value):
    """Parse `value` as timezone-aware UTC, or None.

    A naive timestamp, or one with a non-zero offset, is not UTC and is refused.
    Converting an offset into UTC would accept a clock we were told not to trust
    unless it was already stated in UTC.
    """
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None or dt.utcoffset() != timedelta(0):
        return None
    return dt.astimezone(timezone.utc)


# Exact strings seen on the open book, after the "(Bet Delay:N seconds)"
# annotation is removed. "Toss Delayed" and "Match Scheduled (Postponed)" are
# not in this set. A delay, postpone, abandon, or suspend word refuses too,
# so a future status that merely starts with one of these words does not pass.
_PREMATCH_STATUS = frozenset({
    "Match Scheduled",
    "Match Scheduled - Pre Match Service",
    "Toss Pending",
})
_BET_DELAY_RE = re.compile(r"\s*\(Bet Delay:\d+ seconds\)\s*$")
_STATUS_HOLD_RE = re.compile(r"delay|postpon|abandon|suspend", re.IGNORECASE)


def _cricket_status_key(status):
    s = _BET_DELAY_RE.sub("", str(status or "").strip())
    return re.sub(r"\s+", " ", s).strip()


def _cricket_prematch(status):
    """True only for a known pre-match status with no hold word in it.

    'Match Scheduled', 'Match Scheduled - Pre Match Service', and 'Toss Pending'
    count, including a trailing '(Bet Delay:N seconds)' annotation. 'Toss
    Delayed', 'Match Scheduled (Postponed)', and any other wording do not.
    """
    s = _cricket_status_key(status)
    if not s or _STATUS_HOLD_RE.search(s):
        return False
    return s in _PREMATCH_STATUS


def _cricket_match_for(event, items):
    """The one cricket_match milestone that names `event`, or None.

    Zero is a missing start. Two is an ambiguous one. A milestone counts only
    when its type is cricket_match and primary_event_tickers is a list that
    contains the event as an element. A string would match by substring, so a
    string is not a list of tickers and does not count.
    """
    found = []
    for it in items or []:
        if not isinstance(it, dict) or it.get("type") != "cricket_match":
            continue
        primary = it.get("primary_event_tickers")
        if not isinstance(primary, list):
            continue
        if any(item == event for item in primary):
            found.append(it)
    return found[0] if len(found) == 1 else None


def _cricket_status_drop(event, items):
    """True when the one milestone has a status and that status is not pre-match.

    Pre-match means it starts with 'Match Scheduled' or 'Toss', in any case.
    Every other label drops the row, including a start that is still in the
    future. No milestone, a missing status, or a blank status does not drop:
    that row stays unverified.
    """
    ms = _cricket_match_for(event, items)
    if ms is None:
        return False
    details = ms.get("details") if isinstance(ms.get("details"), dict) else None
    if not isinstance(details, dict) or "status" not in details:
        return False
    status = details.get("status")
    if status is None or not str(status).strip():
        return False
    return not _cricket_prematch(status)


# Stop asking after this many failures in a row. A dead milestones host must not
# turn into one slow retry per open event.
KALSHI_MILESTONE_MAX_FAILS = 3
KALSHI_MILESTONE_PAGES = 10


def _milestones_url(event_ticker, cursor=""):
    url = (f"{KALSHI_MILESTONES}?related_event_ticker="
           f"{urllib.parse.quote(str(event_ticker), safe='')}&limit=5")
    if cursor:
        url += "&cursor=" + urllib.parse.quote(str(cursor), safe="")
    return url


def fetch_kalshi_milestones(event_ticker):
    """(milestones, error) for one event. A failure is not cached.

    Pages follow `cursor` until it is empty, so a second cricket_match on page 2
    is visible and the event stays unverified. A page that fails, or a cursor
    that never ends, is an error and is not cached: a partial list would hide
    the extra milestone.

    venue_book.kalshi_series stores an empty set when its call fails, and the
    rest of that run then behaves as if Kalshi listed nothing. A milestones
    outage has to stay an outage: it is not stored, a later event still tries,
    and the caller prints the error.
    """
    if event_ticker in _kalshi_milestone_cache:
        return _kalshi_milestone_cache[event_ticker], None
    out, cursor = [], ""
    for _page in range(KALSHI_MILESTONE_PAGES):
        try:
            d = _get(_milestones_url(event_ticker, cursor), tries=2, timeout=20)
        except RuntimeError as e:
            return None, str(e)
        ms = d.get("milestones") if isinstance(d, dict) else None
        if not isinstance(ms, list):
            return None, "response has no milestones list"
        out.extend(ms)
        cursor = str(d.get("cursor") or "")
        if not cursor:
            break
    else:
        if cursor:
            return None, "milestones cursor not exhausted"
    _kalshi_milestone_cache[event_ticker] = out
    return out, None


def _cricket_rules(event, row, rules):
    """Rules sentences for one event: the argument, the row, or the open-market cache."""
    if rules is not None:
        raw = rules.get(event) if isinstance(rules, dict) else None
    elif row.get("rules_texts"):
        raw = row.get("rules_texts")
    else:
        raw = []
        for series in KALSHI_VENUE_SERIES.get("cricket") or []:
            for m in _kalshi_open_cache.get(series) or []:
                if m.get("event_ticker") == event and m.get("rules_primary"):
                    raw.append(m.get("rules_primary"))
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw]
    return [str(x) for x in raw if x]


def _verified_cricket_start(event, items, texts):
    """Milestone start if every cricket clock agrees and the match is pre-match, else None.

    The milestone instant must equal the ticker instant exactly, seconds included,
    so 04:30:59Z is not 04:30:00Z. Every rules sentence must be Kalshi's whole
    template for that instant, with the zone label America/New_York is actually
    on. No rules text is not enough. Any other sentence is a disagreement. The
    status, when present, has to be one of the known pre-match strings. A
    missing status is not.
    """
    ms = _cricket_match_for(event, items)
    if ms is None:
        return None
    start = _aware_utc(ms.get("start_date"))
    ticker = kalshi_ticker_start(event)
    if (start is None or ticker is None or start != ticker
            or start.second != 0 or start.microsecond != 0):
        return None
    if not _rules_support_start(texts, start):
        return None
    details = ms.get("details") if isinstance(ms.get("details"), dict) else {}
    if not _cricket_prematch(details.get("status")):
        return None
    return start


def _emit_cricket(row, **kw):
    out = dict(row, **kw)
    out.pop("rules_texts", None)
    return out


def apply_kalshi_cricket_starts(rows, milestones=None, rules=None, now=None):
    """Give Kalshi cricket rows a verified start when Kalshi's own clocks agree.

    Returns (rows, stats). start_source is "kalshi_milestone" only when all of
    these hold: exactly one cricket_match milestone whose primary_event_tickers
    is a list containing the event; its start_date parses as timezone-aware UTC
    and equals the ticker's HHMM read in America/New_York, seconds and all;
    every rules_primary sentence is Kalshi's template for that same instant.
    The winner is exactly one of the two sides around 'vs', the two sides are
    not the same team (as written, or case-insensitively after NFKC), and a
    digit is allowed only as one of RULES_DIGIT_TOKENS. A name word is
    normalised (lowercased, hyphens and apostrophes removed, parentheses and
    punctuation stripped) and refused when it starts with a reschedule stem
    (postpon, resched, delay, defer, revis, chang, shift, amend, moved,
    relocat, suspend, abandon, cancel, resum, updat), or when the whole word
    is a time word, AM/PM, a time zone, a month, or a spelled number from one
    to twelve, hundred, or thousand. The word 'new' is kept: New Zealand and
    New South Wales are names. The phrases 'new time', 'new date' and
    'new start' are refused. The 600
    character cap is the raw length of rules_primary, before NFKC or the
    Unicode category scan. rules_secondary is not
    collected. The EDT or EST label is the one America/New_York is on at that
    wall time. No rules text is not a verified start. A disagreement, a
    missing field, two milestones, or an HTTP error leaves start_source unset.

    A milestone whose status is present and is not an exact known pre-match
    string drops the row. Those strings are "Match Scheduled", "Match Scheduled
    - Pre Match Service", and "Toss Pending". A delay, postpone, abandon, or
    suspend word drops it too, as does every unknown label, even when the start
    is still in the future. A missing or blank status does not drop: the row
    stays unverified. A verified
    start that has passed is dropped too. Those are different decisions:
    stats["dropped"] counts both, stats["dropped_status"] is the status drop,
    and stats["dropped_started"] is the start that has passed. The log names
    them separately. The verified start is the milestone instant
    itself. Pinnacle subtracts PINNACLE_START_MARGIN_MIN because a fight card
    walks out early; a T20 does the opposite and begins late, and this instant
    is stored only once the clocks have already agreed. The row's previous
    start — the unverified estimate — is kept as venue_start.

    Fail-soft. A milestones outage is printed and does not cache an empty list,
    does not raise, and does not change rows that are not Kalshi cricket.
    stats["feed"] is False when every fetch failed. After
    KALSHI_MILESTONE_MAX_FAILS consecutive failures the rest of the events are
    not requested.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    feed = True
    if milestones is None:
        milestones = {}
        events, seen = [], set()
        for r in rows:
            et = r.get("market_id")
            if (r.get("venue") == "kalshi" and r.get("sport") == "cricket"
                    and et and et not in seen):
                seen.add(et)
                events.append(et)
        successes, fails = 0, 0
        for et in events:
            if fails >= KALSHI_MILESTONE_MAX_FAILS:
                print(f"  ! kalshi milestones: stopped after {fails} consecutive failures")
                break
            ms, err = fetch_kalshi_milestones(et)
            if err or ms is None:
                fails += 1
                print(f"  ! kalshi milestones {et}: {str(err or 'no milestones')[:80]}")
                continue
            fails = 0
            successes += 1
            milestones[et] = ms
        if events and successes == 0:
            feed = False
    kept, matched = [], 0
    dropped_status = dropped_started = 0
    for r in rows:
        if r.get("venue") != "kalshi" or r.get("sport") != "cricket":
            kept.append(r)
            continue
        et = r.get("market_id")
        if _cricket_status_drop(et, milestones.get(et)):
            dropped_status += 1
            continue
        try:
            est = datetime.fromisoformat(str(r.get("start")))
        except (TypeError, ValueError):
            kept.append(_emit_cricket(r))
            continue
        if est.tzinfo is None:
            est = est.replace(tzinfo=timezone.utc)
        verified = _verified_cricket_start(et, milestones.get(et), _cricket_rules(et, r, rules))
        if verified is None:
            kept.append(_emit_cricket(r))
            continue
        if verified <= now:
            dropped_started += 1
            continue
        matched += 1
        kept.append(_emit_cricket(
            r, start=verified.isoformat(), date=verified.strftime("%Y-%m-%d"),
            start_source="kalshi_milestone", venue_start=est.isoformat()))
    unverified = sum(1 for r in kept if r.get("venue") == "kalshi" and r.get("sport") == "cricket"
                     and r.get("start_source") != "kalshi_milestone")
    return kept, dict(matched=matched, dropped=dropped_status + dropped_started,
                      dropped_status=dropped_status, dropped_started=dropped_started,
                      unverified=unverified, feed=feed)


# A Kalshi MMA milestone is STRUCTURED where cricket's is prose, so this is shorter than
# apply_kalshi_cricket_starts and deliberately no looser. Surveyed across every live UFC
# event on 2026-10-03: exactly one "mma_match" milestone each, every one carrying a
# start_date, and details.status "not_started" on all of them. Anything outside that shape
# leaves the row unverified rather than guessing.
MMA_MILESTONE_TYPE = "mma_match"
# The only pre-match status Kalshi has been seen to publish for a fight. An exact match is
# required, as in cricket: an unknown label is not a green light, even when the start is
# still ahead. A missing or blank status does not drop the row, it just leaves it unverified.
MMA_OK_STATUS = ("not_started",)


def _verified_mma_start(event_ticker, milestones):
    """The instant a Kalshi MMA fight starts, or None when the milestone does not agree.

    None unless: exactly one mma_match milestone exists for the event, it names that event
    in primary_event_tickers, its start_date parses as a timezone-aware UTC instant, and
    details.status is exactly a member of MMA_OK_STATUS. Two milestones is ambiguity, not a
    tie to be broken.

    PINNACLE_START_MARGIN_MIN is subtracted for the reason the constant already exists: a
    fight card walks out EARLY. Cricket runs the other way and takes its milestone neat,
    because a T20 begins late. Taking the listed instant here would publish a fight that may
    already be under way, which is the failure the verified-start rule exists to prevent.
    """
    rows = [m for m in (milestones or []) if m.get("type") == MMA_MILESTONE_TYPE]
    if len(rows) != 1:
        return None
    m = rows[0]
    tickers = m.get("primary_event_tickers")
    if not isinstance(tickers, list) or event_ticker not in tickers:
        return None
    status = (m.get("details") or {}).get("status")
    if status is None or str(status).strip() == "" or status not in MMA_OK_STATUS:
        return None
    try:
        start = datetime.fromisoformat(str(m.get("start_date") or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return start.astimezone(timezone.utc) - timedelta(minutes=PINNACLE_START_MARGIN_MIN)


def apply_kalshi_mma_starts(rows, milestones=None, now=None):
    """Give Kalshi MMA rows a verified start when Kalshi's own milestone agrees.

    Returns (rows, stats), the same shape apply_kalshi_cricket_starts returns. A row keeps
    its unverified estimate as venue_start. A verified start already in the past is dropped,
    counted separately from a status drop, exactly as cricket counts them.

    Fail-soft: a milestones outage is printed, caches nothing, raises nothing, and leaves
    every row unverified rather than unpublishable-by-accident. Rows that are not Kalshi MMA
    are returned untouched.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    feed = True
    mine = lambda r: r.get("venue") == "kalshi" and r.get("sport") == "mma"
    if milestones is None:
        milestones = {}
        events, seen = [], set()
        for r in rows:
            et = r.get("market_id")
            if mine(r) and et and et not in seen:
                seen.add(et)
                events.append(et)
        successes, fails = 0, 0
        for et in events:
            if fails >= KALSHI_MILESTONE_MAX_FAILS:
                print(f"  ! kalshi mma milestones: stopped after {fails} consecutive failures")
                break
            ms, err = fetch_kalshi_milestones(et)
            if err or ms is None:
                fails += 1
                print(f"  ! kalshi mma milestones {et}: {str(err or 'no milestones')[:80]}")
                continue
            fails = 0
            successes += 1
            milestones[et] = ms
        if events and successes == 0:
            feed = False
    kept, matched, dropped_started = [], 0, 0
    for r in rows:
        if not mine(r):
            kept.append(r)
            continue
        et = r.get("market_id")
        verified = _verified_mma_start(et, milestones.get(et))
        if verified is None:
            kept.append(r)
            continue
        try:
            est = datetime.fromisoformat(str(r.get("start")))
        except (TypeError, ValueError):
            kept.append(r)
            continue
        if est.tzinfo is None:
            est = est.replace(tzinfo=timezone.utc)
        if verified <= now:
            dropped_started += 1
            continue
        matched += 1
        kept.append(dict(r, start=verified.isoformat(), date=verified.strftime("%Y-%m-%d"),
                         start_source="kalshi_milestone", venue_start=est.isoformat()))
    unverified = sum(1 for r in kept if mine(r) and r.get("start_source") != "kalshi_milestone")
    return kept, dict(matched=matched, dropped=dropped_started,
                      dropped_started=dropped_started, unverified=unverified, feed=feed)


# Pinnacle is not in here: it is planned across every sport after these have run, so its
# credits go to the contests none of them cover (plan_pinnacle, called from publish).
# ---------------------------------------------------------------------------
# First team to score (FTTS) — three lanes registered 2026-10-14
# ---------------------------------------------------------------------------
# Kalshi lists KX{LEAGUE}FTTS events with three legs (home, away, NONE = no goal) for the
# leagues the board already reads. Polymarket US lists no such market. The book is made off
# the match-winner prices, so the lanes compare each team leg with a fair price fitted to the
# SAME fixture's Kalshi match-winner asks (the `soccer` domain row), joined on the fixture code
# the two series share (KXEPLFTTS-26OCT11LFCMCI <-> KXEPLGAME-26OCT11LFCMCI). A fixture with
# no match-winner row has no kickoff and no model, and is not listed.
FTTS_FRAGS = tuple(dict.fromkeys(list(BTTS_LEAGUES) + ["UEFANL"]))
FTTS_TZ = ZoneInfo("America/Chicago")
FTTS_FEE = 0.07
FTTS_LAG_MIN, FTTS_LAG_MAX = 15, 60          # minutes before kickoff, lineup lag window
FTTS_LAG_EDGE = 0.03
FTTS_NO_FROM_CT = 9                          # the No lanes pick at the first read from 09:00 CT
FTTS_NO_MIN_LEAD_MIN = 60                    # ...over fixtures at least an hour away
FTTS_NO_PICKS = 5


def _pois_pc(lam, n=12):
    """[(P(k), P(<=k))] for k = 0..n-1."""
    p, c, out = math.exp(-lam), 0.0, []
    for k in range(n):
        if k:
            p *= lam / k
        c += p
        out.append((p, c))
    return out


def ftts_x12(lh, la):
    """(P home win, P draw, P away win) for independent Poisson goal rates."""
    h, a = _pois_pc(lh), _pois_pc(la)
    ph = sum(h[i][0] * a[i - 1][1] for i in range(1, len(h)))
    pa = sum(a[j][0] * h[j - 1][1] for j in range(1, len(a)))
    return ph, max(0.0, 1 - ph - pa), pa


def ftts_fit(ph, pd, pa):
    """Two Poisson rates whose 1X2 is closest to (ph, pd, pa): a coarse grid, then a fine one."""
    def err(lh, la):
        h, d_, a = ftts_x12(lh, la)
        return (h - ph) ** 2 + (d_ - pd) ** 2 + (a - pa) ** 2
    _, bh, ba = min((err(x / 5, y / 5), x / 5, y / 5) for x in range(1, 21) for y in range(1, 21))
    _, fh, fa = min((err(bh + i / 50, ba + j / 50), bh + i / 50, ba + j / 50)
                    for i in range(-10, 11) for j in range(-10, 11)
                    if bh + i / 50 > 0.02 and ba + j / 50 > 0.02)
    return fh, fa


def ftts_fair(game):
    """{'a': P(home first), 'b': P(away first), 'none': P(no goal)} from a match-winner row."""
    asks = [game.get("price_a"), game.get("price_draw"), game.get("price_b")]
    if any(x is None or not 0 < x < 1 for x in asks):
        return None
    tot = sum(asks)
    lh, la = ftts_fit(asks[0] / tot, asks[1] / tot, asks[2] / tot)
    p0 = math.exp(-(lh + la))
    return {"a": lh / (lh + la) * (1 - p0), "b": la / (lh + la) * (1 - p0), "none": p0}


def _ftts_fee(p):
    return FTTS_FEE * p * (1 - p)


def fetch_kalshi_ftts(universe, stats=None):
    """Team legs of every open Kalshi FTTS event whose fixture the `soccer` domain priced."""
    games = {}
    for g in (universe or {}).get("soccer") or []:
        mid = str(g.get("market_id") or "")
        if g.get("venue") == "kalshi" and "GAME-" in mid:
            games[mid.split("GAME-", 1)[1]] = g
    rows, listed = [], 0
    for frag in FTTS_FRAGS:
        series = f"KX{frag}FTTS"
        by_event = {}
        for m in _kalshi_open(series) or []:
            by_event.setdefault(m.get("event_ticker"), []).append(m)
        for event, ms in by_event.items():
            game = games.get(str(event).split("-", 1)[-1])
            if not game or len(ms) != 3:
                continue
            fair = ftts_fair(game)
            if not fair:
                continue
            tick = game.get("tickers") or {}
            side_of = {str(tick.get(k, "")).rsplit("-", 1)[-1]: k for k in ("a", "b")}
            try:
                ko = datetime.fromisoformat(str(game["start"]).replace("Z", "+00:00"))
            except (KeyError, ValueError):
                continue
            for m in ms:
                side = side_of.get(str(m.get("ticker", "")).rsplit("-", 1)[-1])
                if side is None:
                    continue                      # NONE, or a leg code no side carries
                listed += 1
                ya, yb = _num(m.get("yes_ask_dollars")), _num(m.get("yes_bid_dollars"))
                na, nb = _num(m.get("no_ask_dollars")), _num(m.get("no_bid_dollars"))
                if ya is None or na is None:
                    continue
                tight = lambda bid, ask: bool(bid is not None and ask is not None and bid > 0
                                              and ask < 1 and ask - bid <= KALSHI_MAX_SPREAD)
                tradeable = {"a": tight(yb, ya), "b": tight(nb, na)}
                team = game.get("side_a") if side == "a" else game.get("side_b")
                opp = game.get("side_b") if side == "a" else game.get("side_a")
                rows.append(dict(
                    sport="soccer_ftts", venue="kalshi_binary", market_id=m["ticker"],
                    label=f"{game.get('label')}: {team} to score first",
                    side_a="Yes", side_b="No", price_a=ya, price_b=na, price_draw=None,
                    tradeable=tradeable, untraded=not any(tradeable.values()),
                    start=ko.isoformat(), date=ko.astimezone(FTTS_TZ).date().isoformat(),
                    volume=0.0, series=series, event=event, team=team, opponent=opp,
                    league=game.get("league") or quote_league(game), market=m, fair_yes=round(fair[side], 4),
                    # The match-winner row's own fixture, so the Production feed can verify the
                    # kickoff (ESPN-timed there) and name the match (2026-10-16, ftts_no_70_80).
                    start_source=game.get("start_source"),
                    espn_home=game.get("espn_home") or game.get("side_a"),
                    espn_away=game.get("espn_away") or game.get("side_b"),
                    mid_a=round((ya + yb) / 2, 4) if yb is not None and yb > 0 else ya,
                    url=f"https://kalshi.com/markets/{series.lower()}"))
    if stats is not None:
        stats["listed"] = listed
    return rows


def _ftts_rows(sport, universe):
    if sport != "soccer_ftts":
        return []
    return [r for r in (universe if universe is not None else (UNIVERSE or {})).get(sport) or []
            if r.get("fair_yes") is not None]


def _ftts_best_per_event(cands):
    """{event: (edge, row)} keeping the larger edge, ties to the lower ticker."""
    best = {}
    for edge, r in sorted(cands, key=lambda x: (-x[0], x[1]["market_id"])):
        best.setdefault(r["event"], (edge, r))          # first seen = largest edge, lowest ticker
    return sorted(best.values(), key=lambda x: (-x[0], x[1]["market_id"]))


def fetch_ftts_lineup_lag(sport, universe=None, now=None):
    """YES on a team leg 15-60 min out where the match-winner fit beats ask + fee by 3c."""
    now = now or datetime.now(timezone.utc)
    cands = []
    for r in _ftts_rows(sport, universe):
        mins = (datetime.fromisoformat(r["start"]) - now).total_seconds() / 60
        if not (FTTS_LAG_MIN <= mins <= FTTS_LAG_MAX) or not (r.get("tradeable") or {}).get("a"):
            continue
        edge = r["fair_yes"] - (r["price_a"] + _ftts_fee(r["price_a"]))
        if edge >= FTTS_LAG_EDGE:
            cands.append((edge, r))
    return [dict(market_id=r["market_id"], pick="a",
                 detail=f"fit {r['fair_yes']:.3f} v ask {r['price_a']:.2f} ({e:+.3f})")
            for e, r in _ftts_best_per_event(cands)]


def ftts_no_band_picks(sport, band, universe=None, now=None, hi_open=False):
    """NO on a team leg with its NO ask in `band`, ranked by fit edge, the best FTTS_NO_PICKS.

    `hi_open` excludes the top of the band, so 0.60-0.70 and 0.70-0.80 never share a price:
    a NO at exactly 0.70 belongs to the 0.70-0.80 lane only.
    """
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(FTTS_TZ)
    if local.hour < FTTS_NO_FROM_CT:
        return []
    lo, hi = band
    cands = []
    for r in _ftts_rows(sport, universe):
        if r.get("date") != local.date().isoformat():
            continue
        mins = (datetime.fromisoformat(r["start"]) - now).total_seconds() / 60
        no = r["price_b"]
        if mins < FTTS_NO_MIN_LEAD_MIN or not (lo - 1e-9 <= no and (no < hi - 1e-9 if hi_open else no <= hi + 1e-9)):
            continue
        if not (r.get("tradeable") or {}).get("b"):
            continue
        cands.append(((1 - r["fair_yes"]) - (no + _ftts_fee(no)), r))
    ranked = _ftts_best_per_event(cands)[:FTTS_NO_PICKS]
    return [dict(market_id=r["market_id"], pick="b",
                 detail=f"rank {i + 1}: fit edge {e:+.3f}, NO ask {r['price_b']:.2f}")
            for i, (e, r) in enumerate(ranked)]


def fetch_ftts_market(sport, universe=None):
    """The Kalshi midpoint on every listed FTTS team leg — never a bet (edge 0 by construction)."""
    return [dict(market_id=r["market_id"], prob_a=r.get("mid_a", r["price_a"]))
            for r in _ftts_rows(sport, universe)]


def fetch_ftts_no_70_80(sport, universe=None, now=None):
    return ftts_no_band_picks(sport, (0.70, 0.80), universe, now)


def fetch_ftts_no_60_70(sport, universe=None, now=None):
    return ftts_no_band_picks(sport, (0.60, 0.70), universe, now, hi_open=True)


CHALLENGERS = {
    "polymarket": polymarket_com_probs,
    "btts_market": fetch_btts_market,
    "btts_form_l10": fetch_btts_form_l10,
    "goals_market": fetch_goals_market,
    "corners_market": fetch_corners_market,
    "corners_under": fetch_corners_under,
    # Order matters: in one run, a match taken by an earlier corners lane is locked for the
    # later ones (one_per_corners_fixture). The match-total lanes come before the team fade.
    "corners_total_under": fetch_corners_total_under,
    "corners_ucl_fade": fetch_corners_ucl_fade,
    # 2026-11-06: read after the two match-total lanes, so a match they take stays theirs (one_per_corners_fixture).
    "corners_fav_no": fetch_corners_fav_no,
    "corners_fav_fade": fetch_corners_fav_fade,
    "corners_fav_fade_all": fetch_corners_fav_fade_all,
    "corners_team_fade": fetch_corners_team_fade,
    "tennis_fav_band": fetch_tennis_fav_band,
    "tennis_utr_shortlist_v1": lambda sport: [],  # publish() ranks fresh books against the persistent daily quota
    "tennis_fav_band_3h": fetch_tennis_fav_band_3h,
    "tennis_combo2": fetch_tennis_combo2,
    "tennis_combo3": fetch_tennis_combo3,
    "tennis_combo4": fetch_tennis_combo4,
    "pm_combo2": fetch_pm_combo2,
    "pm_combo3": fetch_pm_combo3,
    "pm_combo4": fetch_pm_combo4,
    "mma_fav_band": fetch_tennis_fav_band,          # the same band, another sport
    "tt_band_55_60": fetch_tt_band,
    "mlb_fade_streak": fetch_mlb_fade_streak,
    "o15_form_l10": fetch_o15_form_l10,
    "o15_cup_mismatch": fetch_o15_cup_mismatch,
    "o15_ranked": fetch_o15_ranked,
    "team2_ranked": fetch_team2_ranked,
    "ftts_market": fetch_ftts_market,
    "ftts_lineup_lag": fetch_ftts_lineup_lag,
    "ftts_no_70_80": fetch_ftts_no_70_80,
    "ftts_no_60_70": fetch_ftts_no_60_70,
    "team2_ranked_fade": fetch_team2_ranked_fade,
    "btts_form_l10_fade": fetch_btts_form_l10_fade,
    "mls_away_band_fade": fetch_mls_away_band_fade,
    "crypto_fav_band": fetch_crypto_fav_band,
    "crypto_fav_band_v2": fetch_crypto_fav_band_v2,
    "crypto_fav_band_below": fetch_crypto_fav_band_below,
    "crypto_fav_band_60": fetch_crypto_fav_band_60,
    "crypto_fav_band_below_60": fetch_crypto_fav_band_below_60,
    "crypto_eth_fav_both": fetch_crypto_eth_fav_both,
    "crypto_sol_fav_both": fetch_crypto_sol_fav_both,
    "commod_fav_band": fetch_commod_fav_band,
    # After commod_fav_band, in COMMOD_LANE_PRIORITY order: publish() logs in this order,
    # so a market two commodity lanes could hold goes to the earlier one.
    "commod_nc_yes": fetch_commod_nc_yes,
    "commod_nc_no": fetch_commod_nc_no,
    "team1_form_l5": fetch_team1_form_l5,
    "team2_form_l10": fetch_team2_form_l10,
    "mls_away_band": fetch_mls_away_band,
    "mls_fade_home": fetch_mls_fade_home,
    "turkey_btts_dog": fetch_turkey_btts_dog,
    "turkey_o25_dog": fetch_turkey_o25_dog,
    "liga_btts_even": fetch_liga_btts_even,
    "liga_u15_dog": fetch_liga_u15_dog,
    "liga_u15_dog_24h": fetch_liga_u15_dog_24h,
    "bund_o35": fetch_bund_o35,
    "bund_o35_fav": fetch_bund_o35_fav,
    "ere_o15": fetch_ere_o15,
    "ere_draw": fetch_ere_draw,
    "ere_draw_home": fetch_ere_draw_home,
    "u35_low_scoring": fetch_u35_low_scoring,
    "u35_low_o15": fetch_u35_low_o15,
    "o25_congestion": fetch_o25_congestion,
    "pin_totals": fetch_pin_totals,
    "p05_unbeaten": fetch_p05_unbeaten,
    "cmd_tail": fetch_cmd_tail,
    "gas_nochange": fetch_gas_nochange,
    "cmd_market": fetch_cmd_market,
    "nhl_rest_edge": fetch_nhl_rest_edge,
    "nhl_dog_pl": fetch_nhl_dog_pl,
    "olbg": fetch_olbg,
    "kalshi": fetch_kalshi,
    "espn_fpi": fetch_espn_fpi,
    "draftkings": fetch_draftkings,
    "covers": fetch_covers,
    "scores24": fetch_scores24,
    "oddspedia": fetch_oddspedia,
    "sportsgambler": fetch_sportsgambler,
    "soccerpredictions": fetch_soccerpredictions,
    "nws": fetch_nws,
    "nws_fade": fetch_nws_fade,
    "spot": fetch_spot,
}# Retired sources (connected=False, with a `retired` reason) are dropped from the run: they log
# nothing new, while their open bets still settle and their record stays on the board.
CHALLENGERS = {k: v for k, v in CHALLENGERS.items() if SOURCES[k]["connected"]}

# 2026-11-08 (Olu): the commodities favourite band is back in the Sandbox on its whole record (paper, still collecting); its live fills stay on the Production page as history.
SOURCES["commod_fav_band"]["note"] += " Production 2026-10-09 to 2026-11-08, back in the Sandbox with its whole record (paper)."
