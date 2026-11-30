"""The pairs the follower refuses BY NAME (polymarket-bot `bot/engine.py` PULLED_PAIRS), mirrored here (2026-11-30).

A pair on this list can never place an order, so it must not sit in Production here, as running or as waiting for a first bet:
the Production page would promise a lane that cannot trade. test_bot_pulled_pairs.py checks the listings against this tuple.
The bot repo is the source: copy the tuple again whenever PULLED_PAIRS changes (the test names the pairs that disagree).
"""
PULLED_PAIRS = (
    "corners_total_under|soccer_corners",
    "sa_o15_arg|soccer_o15",
    "u35_low_scoring|soccer_u35",
    "oddspedia|cricket",
    "tennis_utr_shortlist_v1|tennis",
    "crypto_sol_fav_both|crypto_fav",
    "crypto_eth_fav_both|crypto_fav",
    "espn_fpi|nfl",
    "nba_tt_value_24h|nba_tt",
    "nba_tt_value_1h|nba_tt",
    "st_t1|soccer_team2",
    "sr_d3|soccer_btts",
    "econ_nc_no|econ_daily",
    "ere_draw|soccer",
    "team2_form_l10|soccer_team2",
    "liga_btts_even|soccer_btts",
    "sr_c1|soccer_u35",
    "st_t5|soccer_team2",
    "st_t4|soccer_team2",
    "st_t1m|soccer_u35",
    "team2_form_l10|soccer_team2_intl",
    "afq_dog_score|soccer_team1_intl",
    "afq_btts|soccer_btts_intl",
    "commod_fav_band|commodities_fav",
    "sr_a7|soccer_u35",
    "team2_ranked|soccer_team2",
    "ftts_no_70_80|soccer_ftts",
    "challenger_won_here|tennis",
    "corners_ucl_fade|soccer_corners",
    "st_t7|soccer_team3",
    "nba_winmargin_live|nba_wm",
    "nba_wm_nofade|nba_wm",
    "mls_fade_home|soccer_p05",
)
