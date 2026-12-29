"""The 15-Minute market cuts (Olu, 2026-11-10, from the 17:09Z ledgers): frozen, fingerprinted, one cut time.

A market is cut from a lane only where its record there had a return after fees of 0 or less; a market with no bets
stays eligible. From CUT_AT the lane skips a cut market (no backfill); the cut market's final record (windows before
CUT_AT) goes to the Retired & removed archive; the kept markets' records continue, and the lane's totals are over them.
Comparison books (every bet, fixed after 2, the pooled controls) are unchanged and keep the full market set. A lane in
RETIRED stops entering at CUT_AT; its record lives only in the archive.

Frozen: a later cut is a new round, never an edit (CUTS_SHA256 is checked by the tests).
"""
import allowgate

CUT_AT = "2026-11-10T19:00:00+00:00"
DATA = "the 17:09Z ledgers"
CUTS = {
    "lossreader": ("KXBTC15M", "KXWTI15M"),
    "s3v2": ("KXGOLD15M", "KXETH15M", "KXBNB15M", "KX2YRRATE15M"),
    "flipf1v2": ("KXETH15M", "KXGOLD15M", "KXNEAR15M", "KXHYPE15M"),
    "flipf2v2": ("KXBTC15M", "KXHYPE15M", "KXPLATINUM15M"),
    "flipf3v2": ("KXEURUSD15M", "KXNATGAS15M"),
    "steadyfav_b": ("KXGOLD15M",),
    "swing15v2_s2": ("KXSOL15M", "KXWTI15M"),
}
RETIRED = ("flipf4v2", "steadyfav_a")
CUTS_SHA256 = "4d654a40e9f970d123b9883b23861e8f76db47cad8f3d0647585b159df6eb5a9"   # sha256 of fingerprint(), set at registration


# ROUND 2 (Olu, 2026-11-11): the section is narrowed to three rules (sw15keep.py A and C, the Lead Swap favourite).
# Every other live lane is retired at CUT2_AT, its whole record final in the archive. The Loss Reader runs on as a
# watch row to 30 bets. Frozen like round 1: ROUND2_SHA256 is checked by the tests.
CUT2_AT = "2026-11-11T22:00:00+00:00"
RETIRED2 = ("s3v2", "flipf1v2", "flipf2v2", "flipf3v2", "steadyfav_b", "swing15v2_s2", "leadswap_swing")
ROUND2_SHA256 = "89fe4ce425d0288c0bdfb3712593f0187ed174ede63ab48b38977cb5691ae67e"   # sha256 of fingerprint2(), set at registration


def fingerprint2():
    return allowgate.fingerprint(dict(cut_at=CUT2_AT, retired=list(RETIRED2)))


# ROUND 3 (Olu, 2026-11-12): the Loss Reader (sw15-lr1) is retired and the Lead Swap favourite moves to a new version (lsb-v2, three
# markets, a fresh record; leadswap_v2.py). Both happen at CUT3_AT, one instant on a window boundary: nothing enters after it in
# the Loss Reader or in lsb-v1, and lsb-v2's record starts at the first window opening at or after it. Frozen like the rounds above.
CUT3_AT = "2026-11-12T11:00:00+00:00"
RETIRED3 = ("lossreader",)
ROUND3_SHA256 = "b2ee61df23f3221886ddab892cb27102503815f08fb8473bcb126020f6be6d62"   # sha256 of fingerprint3(), set at registration


def fingerprint3():
    return allowgate.fingerprint(dict(cut_at=CUT3_AT, retired=list(RETIRED3), leadswap="lsb-v1 closes, lsb-v2 opens"))


# ROUND 4 (Olu, 2026-11-13: "retire A and B"): rule A (S&P 500 favourite, 5 minutes left, sw15-keep3) and rule B (the Lead Swap favourite v2,
# lsb-v2, and its control row) stop entering at CUT4_AT, one instant on a window boundary: no window opening at or after it is counted.
# Both final records go to the Retired block, rows kept. Rule C (S&P 500 underdog at 15c) and its 25c companion run on unchanged.
CUT4_AT = "2026-11-13T23:00:00+00:00"
RETIRED4 = ("sp500_fav5", "leadswap_v2", "leadswap_v2_ctrl")
ROUND4_SHA256 = "75c7ad5cc051dfa076b7875a1e18f4c9ac8f469292a7c2e358800d257efb655b"   # sha256 of fingerprint4(), set at registration


def fingerprint4():
    return allowgate.fingerprint(dict(cut_at=CUT4_AT, retired=list(RETIRED4)))


# ROUND 5 (Olu, 2026-11-13: "build C v2"): rule C version 1 (sp500_flip15, the S&P 500 underdog at 15c, and its 25c companion sp500_flip25) is
# replaced by C v2 (sw15c2.py, a fresh record). Both stop at CUT5_AT = C v2's first window: no window opening at or after it counts for them.
CUT5_AT = "2026-11-14T00:00:00+00:00"
RETIRED5 = ("sp500_flip15", "sp500_flip25")
ROUND5_SHA256 = "7659c03b7e7c0d13048f323291b2ae5b394fa7a6d66ed58f8eb90069d9961dd6"   # sha256 of fingerprint5(), set at registration


def fingerprint5():
    return allowgate.fingerprint(dict(cut_at=CUT5_AT, retired=list(RETIRED5)))


# ROUND 6 (Olu, 2026-11-17: "retire the 15c and 25c cells"): C v2's 15c and 25c rows (sw15c2.py) stop entering at CUT6_AT, one instant on a window boundary
# before the Wednesday cash open: no window opening at or after it counts for them. Their final records go to the Retired block, rows kept. The 10c row runs
# on as paper beside its live trial (the live executor). (Rules A and B and rule C version 1 were already retired in rounds 4 and 5, 2026-11-13.)
CUT6_AT = "2026-11-18T13:00:00+00:00"
RETIRED6 = ("sw15c2_15", "sw15c2_25")
ROUND6_SHA256 = "06e9f84986d015cb42361b8d9ebba2af75bfc25859caad1e70605829e0127cef"   # sha256 of fingerprint6(), set at registration


def fingerprint6():
    return allowgate.fingerprint(dict(cut_at=CUT6_AT, retired=list(RETIRED6)))


# ROUND 7 (2026-12-29, "retire all these"): C v2's 10c row (sw15c2.py), the S&P 500 opening sweep's paper lane, stops entering at CUT7_AT, after that day's cash close
# (no entry was open): negative after 67 paper bets. Its whole record stays. Its live run (Nov 18 – Dec 22) had already ended. No window opening at or after it counts.
CUT7_AT = "2026-12-29T22:00:00+00:00"
RETIRED7 = ("sw15c2_10",)
ROUND7_SHA256 = "55f23010adc1616b8c4d8264d89aa93325b56a7be80526176d9d30cb719ff436"   # sha256 of fingerprint7(), set at registration


def fingerprint7():
    return allowgate.fingerprint(dict(cut_at=CUT7_AT, retired=list(RETIRED7)))


def retire_at(lane):
    """The cut time a retired lane stops entering at (round 1 to 7), or None for a live lane."""
    return (CUT_AT if lane in RETIRED else CUT2_AT if lane in RETIRED2 else CUT3_AT if lane in RETIRED3
            else CUT4_AT if lane in RETIRED4 else CUT5_AT if lane in RETIRED5 else CUT6_AT if lane in RETIRED6
            else CUT7_AT if lane in RETIRED7 else None)


def fingerprint():
    return allowgate.fingerprint(dict(cut_at=CUT_AT, cuts={k: list(v) for k, v in CUTS.items()}, retired=list(RETIRED)))


def cut(lane):
    return CUTS.get(lane, ())


def is_cut(lane, market, open_ts):
    """True when `market` is cut from `lane` for a window opening at open_ts (at or after CUT_AT)."""
    import swing15 as W
    return market in CUTS.get(lane, ()) and open_ts >= W._ts(CUT_AT)
