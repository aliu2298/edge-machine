"""Cheap YES on the weekly Trump-mention market, with a split take-profit (2026-10-27, Olu).

A Sandbox PAPER lane, mentions_cheap_yes_split, on Kalshi's weekly "What will Trump say this week?"
event (series KXTRUMPSAY only; not the monthly, company or country series). Its own ledger,
data/mentions_split_ledger.json, read hourly by .github/workflows/culture.yml; shown on the Culture
page beside mentions_rate (culture_build). Fresh record from its first entry.

THE RULE, pre-registered before any entry:
  entry   when a word's market opens, the first quote with a spread of 5c or less inside 6h of the
          open (minute candles, the minute's closing yes_bid / yes_ask); if that quote's YES ask
          is 0.03-0.30, buy YES at that ask. No tight quote inside 6h, or an ask outside the band:
          the word is skipped for the week. One entry per word per week, every word in the event.
  exit    a split resting sell placed at entry: half the stake at 2x the entry price, half at 3x,
          each capped at 0.98 (below 0.99).
  fill    a leg fills only when a TRADE prints at or above its target: the hourly candle's
          price.high_dollars, in a candle that ends after the entry. Never the bid high: on thin
          books it misses fills and invents none.
  hold    a leg not filled is held to Kalshi's settlement (1 or 0).
  fees    taker 0.07 p(1-p) in, maker 0.0175 p(1-p) on a filled leg, nothing at settlement.
  size    the contracts traded from the open to the entry minute (minute candles' volume_fp), and,
          when the lane reads the entry live (within 2h), the YES contracts offered at or under the
          entry price on the book. Olu asked whether the thin opening books take real size.

Research basis (Olu, 60 settled weekly events, Dec 2025 - Oct 2026; held out on the 56 weeks before
Oct 5): cheap YES 3-15c split +65% (27/33 weeks up), 15-30c split +55% (41/53 weeks up); holding
cheap YES was up only 8/33 weeks. Caveat: fills are thin early in the week. Every record here is
paper. Review at 10 settled EVENTS, decide at 30 (2026-10-29, Olu: the rungs or words of one event
move together, so one Kalshi event is one independent outcome; a WTI day, a gas day or week, a
mention week, an album's ladder, a fight).

Each entry's ROI is per contract after fees; the lane ROI is the mean over entries (equal stake per
entry), beside the same entries held to settlement and with the 2x leg only, for comparison. The
event ROI beside it is the mean over settled events of each event's mean entry ROI.
"""
import datetime as dt
import html as _html
import json
import os
import re

import daily_track as D

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "mentions_split_ledger.json")
LANE = "mentions_cheap_yes_split"
LABEL = "Trump mentions · cheap YES split"
SERIES = "KXTRUMPSAY"
# Fresh record: weekly events opening from here on. KXTRUMPSAY-26NOV02 opened 2026-10-26 04:00Z and
# its opening candles were still served when the lane was built, so its week is the backfill.
START = "2026-10-26T04:00:00+00:00"
REGISTERED = "2026-10-27"
BAND = (0.03, 0.30)
MAX_SPREAD = 0.05
ENTRY_WINDOW_H = 6
LEGS = ((2.0, 0.5), (3.0, 0.5))          # (multiple of entry, share of stake)
CAP = 0.98
TAKER, MAKER = 0.07, 0.0175
LIVE_BOOK_H = 2                          # read the book for size only this soon after the entry
REVIEW_AT, DECIDE_AT = 10, 30
RULE = ("Weekly KXTRUMPSAY only. When a word's market opens, the first quote with a spread of 5c "
        "or less inside 6h of the open; if its YES ask is 0.03-0.30, buy YES at the ask. A split resting "
        "sell placed at entry: half at 2x, half at 3x the entry, each capped at 0.98. A leg fills only "
        "when a trade prints at or above its target (the candle's traded high, never the bid); an "
        "unfilled leg is held to settlement. Taker fee in, maker fee out. One entry per word per week.")

# The wide twin (2026-10-27, Olu, "option 2"): identical except the entry. The first minute quote
# inside 6h of the open whose spread is 10c or less AND whose YES ask is 0.03-0.30; YES bought at
# that ask, the price actually paid, with the legs at 2x and 3x of it. Each entry also records the
# last trade at or before that minute, so the page can show the cost of the spread (ask - last
# trade). Its own ledger and a fresh record from its first entry; the strict lane is unchanged.
WIDE_RULE = ("Weekly KXTRUMPSAY only. The first minute quote inside 6h of a word's open whose spread is "
             "10c or less and whose YES ask is 0.03-0.30: buy YES at that ask. A split resting sell placed "
             "at entry: half at 2x, half at 3x the ask paid, each capped at 0.98. A leg fills only when a "
             "trade prints at or above its target (the candle's traded high, never the bid); an unfilled "
             "leg is held to settlement. Taker fee in, maker fee out. One entry per word per week.")
STRICT = dict(lane=LANE, label="Weekly mentions · strict (5c)", path=PATH, spread=MAX_SPREAD, band_in_quote=False, rule=RULE,
              anchor="mentions-split", skip="no quote with a 5c spread inside 6h", last_trade=False)
WIDE = dict(lane="mentions_cheap_yes_split_wide", label="Weekly mentions · wide (10c)",
            path=os.path.join(ROOT, "data", "mentions_split_wide_ledger.json"), spread=0.10,
            band_in_quote=True, rule=WIDE_RULE, anchor="mentions-split-wide",
            skip="no quote with a 10c spread and a YES ask of 0.03-0.30 inside 6h", last_trade=True)
WEEK_NOTE = "the week of KXTRUMPSAY-26NOV02 (opened 2026-10-26 04:00Z) is replayed from its opening candles"
for _c in (STRICT, WIDE):
    _c.update(series=SERIES, start=START, registered=REGISTERED, backfill=WEEK_NOTE, compare_id="mentions-split-compare")

# The MONTHLY market (2026-10-27, Olu): both lanes, the same rules, on KXTRUMPSAYMONTH ("What will Trump
# say in <month>?"; the event closes at the start of the next month, so 26NOV01 is October). Separate
# lane ids, ledgers and fresh records; never KXTRUMPSAYCOMPANY. Research basis (Olu, 14 settled months,
# opening price = the first hour's traded close): cheap YES 3-15c split +116%, 8 of 9 months up;
# 15-30c split +52%, 6 of 9; 3-30c split positive in 10 of 11 months; cheap NO at 15-50c lost.
# KXTRUMPSAYMONTH-26NOV01 (October) opened 2026-10-01 14:00Z and its opening candles were still
# served when the lanes were built, so it is the backfill.
MONTH_SERIES = "KXTRUMPSAYMONTH"
MONTH_START = "2026-10-01T14:00:00+00:00"
MONTH_REGISTERED = "2026-10-27"
MONTH_NOTE = ("the month of KXTRUMPSAYMONTH-26NOV01 (October, opened 2026-10-01 14:00Z) is replayed from its "
              "opening candles")
_monthly = lambda r: r.replace("Weekly KXTRUMPSAY only.", "Monthly KXTRUMPSAYMONTH only.").replace(
    "per word per week", "per word per month")
MONTH = dict(STRICT, lane="mentions_month_split", label="Monthly mentions · strict (5c)",
             path=os.path.join(ROOT, "data", "mentions_month_split_ledger.json"), rule=_monthly(RULE),
             anchor="mentions-month-split", series=MONTH_SERIES, start=MONTH_START,
             registered=MONTH_REGISTERED, backfill=MONTH_NOTE, compare_id="mentions-month-split-compare")
MONTH_WIDE = dict(WIDE, lane="mentions_month_split_wide", label="Monthly mentions · wide (10c)",
                  path=os.path.join(ROOT, "data", "mentions_month_split_wide_ledger.json"), rule=_monthly(WIDE_RULE),
                  anchor="mentions-month-split-wide", series=MONTH_SERIES, start=MONTH_START,
                  registered=MONTH_REGISTERED, backfill=MONTH_NOTE, compare_id="mentions-month-split-compare")
# Album sales (2026-10-27, Olu): album_cheap_rungs on Kalshi's first-week album-equivalent-unit
# ladders, KXALBUMEQUIV ("Above 20K" ...). One entry per rung: the first minute quote inside 6h of
# the rung's open with a spread of 5c or less AND a YES ask of 0.03-0.15, YES bought at that ask.
# 0.15-0.30 is never entered (research: 0/20 won). Two variants on the SAME entries, side by side:
# HOLD to settlement (roi_held) and SPLIT (half at 2x, half at 3x, trade-print fills, else held;
# roi). Research basis (Olu, real asks, 45 settled events, 483 rungs): 3-15c strict 89 entries, 17
# won; hold +259%, split +55% (z 1.6; older / newer half +33% / +99%); 3-15c wide split +56%;
# 15-30c split -84%. Backfill: every event still open when the lane first ran, from its opening
# candles where they are served (backfill_open).
ALBUM_RULE = ("KXALBUMEQUIV only. For each rung, the first minute quote inside 6h of its open with a spread "
              "of 5c or less and a YES ask of 0.03-0.15: buy YES at that ask (never 0.15-0.30). One entry per "
              "rung. HOLD: held to settlement. SPLIT, on the same entries: half resting at 2x, half at 3x the "
              "ask paid, each capped at 0.98, filled only when a trade prints at or above it (the candle's "
              "traded high, never the bid), else held. Taker fee in, maker fee out.")
ALBUM = dict(WIDE, lane="album_cheap_rungs", label="Album · cheap YES",
             path=os.path.join(ROOT, "data", "album_cheap_rungs_ledger.json"), spread=0.05, band=(0.03, 0.15),
             band_in_quote=True, rule=ALBUM_RULE, anchor="album-cheap-rungs", series="KXALBUMEQUIV",
             start="2026-10-27T03:00:00+00:00", registered="2026-10-27", backfill_open=True, hold_variant=True,
             skip="no quote with a 5c spread and a YES ask of 0.03-0.15 inside 6h",
             backfill="every event still open when the lane first ran is replayed from its opening candles "
                      "where Kalshi still serves them", compare_id=None, unit="Event", item="Rung")
# Cheap NO on the same ladders (2026-10-27, Olu), album_cheap_no, a SEPARATE record: the first minute
# quote inside 6h of the rung's open with a spread of 10c or less (the wide rule) and a NO ask
# (1 - YES bid) of 0.03-0.15; NO bought at that ask (never 0.15-0.30, the band that lost). HOLD and
# SPLIT on the same entries; a NO leg fills when a trade prints at or above it on the NO side, i.e.
# the YES price.low_dollars at or under 1 - target. Research basis (Olu, real asks, 45 events): wide
# 3-15c 20 bets, 8 won, hold +318% (z 2.6), split +67% (z 2.8), halves +54% / +77%; strict 3-15c 42
# bets, 11 won, hold +209%. Album ladders tested too confident: both tails won more than priced.
ALBUM_NO_RULE = ("KXALBUMEQUIV only. For each rung, the first minute quote inside 6h of its open with a spread "
                 "of 10c or less and a NO ask (1 - the YES bid) of 0.03-0.15: buy NO at that ask (never "
                 "0.15-0.30). One entry per rung. HOLD: held to settlement. SPLIT, on the same entries: half "
                 "resting at 2x, half at 3x the NO ask paid, each capped at 0.98, filled only when a trade prints "
                 "at or above it on the NO side (the YES traded low at or under 1 - the target), else held. "
                 "Taker fee in, maker fee out.")
ALBUM_NO = dict(ALBUM, lane="album_cheap_no", label="Album · cheap NO",
                path=os.path.join(ROOT, "data", "album_cheap_no_ledger.json"), spread=0.10, side="no",
                rule=ALBUM_NO_RULE, anchor="album-cheap-no",
                skip="no quote with a 10c spread and a NO ask of 0.03-0.15 inside 6h")
# Retired by hand (2026-10-31, Olu): the weekly and monthly mention lanes. No new entry from the dated day on
# (Eastern); the rows stay and open entries still fill and settle. Set after every config is built, because ALBUM
# and ALBUM_NO are copies of WIDE and must not inherit it.
_MENTIONS_GONE = dict(on="2026-10-31", at="no valid entry since 2026-10-27",
                      reason="these markets open with thin, wide books, so almost no entry passes the spread rule "
                             "and the ask check (0 valid entries since 2026-10-27); retired 2026-10-31")
for _cfg in (STRICT, WIDE, MONTH, MONTH_WIDE):
    _cfg["retired"] = dict(_MENTIONS_GONE)
# Retired by hand (2026-11-11, Olu): both album lanes. The books are too thin to trade: most entries fail the ask check.
# Set here, after ALBUM_NO is built from ALBUM, so each carries its own record. No new entry from the dated day on
# (Eastern); the rows stay and open entries still fill and settle.
_ALBUM_WHY = "the order books are too thin to trade: most entries fail the ask check"
ALBUM["retired"] = dict(on="2026-11-11", at="81 entries, 11 passed the ask check; 0 settled events", reason=_ALBUM_WHY)
ALBUM_NO["retired"] = dict(on="2026-11-11", at="30 entries, 9 passed the ask check; 0–3 on 3 settled events, −100%",
                           reason=_ALBUM_WHY)
LANES = (STRICT, WIDE, MONTH, MONTH_WIDE, ALBUM, ALBUM_NO)


def retired(cfg, now):
    """True once the lane is retired as of `now` (its dated day, Eastern, or later)."""
    r = cfg.get("retired")
    return bool(r) and now.astimezone(D.ET).date().isoformat() >= r["on"]

# COMMODITIES (2026-10-27, Olu): the same cheap-side standard on two daily commodity ladders, shown
# on the Commodities page and read by daily-research.yml (`python3 mentions_split.py commodities`),
# which already reads the gas ladder hourly. Entry is replayed from minute candles, so no window
# stamp is needed: an hourly read finds the first in-band minute after the fact. Only the series'
# OPEN events are listed (open_only; KXWTI keeps a long monthly-style event too), plus any event a
# lane already holds until it settles; an event that opened more than 7 days before the lane first
# saw it is not backfilled (its opening minute candles are no longer served).
#   wti_cheap_yes   KXWTI: YES ask 0.15-0.30, spread 5c or less. Research (Olu, real asks, last 60
#                   events): 216 bets, 72 won; split +29% (z 1.8, halves +40 / +19), hold +36%.
#   gas_cheap_no    KXAAAGASD: NO ask (1 - YES bid) 0.15-0.30, spread 5c or less; a NO leg fills when
#                   the YES traded low is at or under 1 - target. Research: 118 bets, 29 won; split +30%
#                   (z 2.3, halves +27 / +32), hold -3%.
# Every 3-15c band lost, so neither lane enters under 0.15.
_COMMOD_RULE = ("{series} only. For each rung, the first minute quote inside 6h of its open with a spread of 5c or "
                "less and a {side} ask of 0.15-0.30{no_def}: buy {side} at that ask (never under 0.15: that band "
                "lost). HOLD: held to settlement. SPLIT, on the same entries: half resting at 2x, half at 3x of the "
                "ask paid, each capped at 0.98, filled only when a trade prints at or above it{no_fill}, else "
                "held. Taker fee in, maker fee out.")
# Built from WIDE WITHOUT its "retired" key: WIDE carries the 2026-10-31 mentions retirement (_MENTIONS_GONE, set
# above), and copying it froze WTI, gas daily and gas weekly on that day too, with no entry logged from 2026-10-31
# until this was found on 2026-11-04. GAS and GAS_WEEK copy WTI, so they are clean through it.
WTI = dict({k: v for k, v in WIDE.items() if k != "retired"}, lane="wti_cheap_yes", label="WTI oil · cheap YES (15-30c)",
           path=os.path.join(ROOT, "data", "wti_cheap_yes_ledger.json"), spread=0.05, band=(0.15, 0.30),
           band_in_quote=True, series="KXWTI", start="2026-10-27T04:00:00+00:00", registered="2026-10-27",
           backfill_open=True, open_only=True, backfill_days=7, anchor="wti-cheap-yes",
           rule=_COMMOD_RULE.format(series="KXWTI (WTI daily)", side="YES", no_def="", no_fill=""),
           skip="no quote with a 5c spread and a YES ask of 0.15-0.30 inside 6h",
           backfill="every event still open when the lane first ran (opened in the last 7 days) is replayed "
                    "from its opening candles", compare_id=None, unit="Event", item="Rung")
GAS = dict(WTI, lane="gas_cheap_no", label="AAA gas · cheap NO (15-30c)", side="no",
           path=os.path.join(ROOT, "data", "gas_cheap_no_ledger.json"), series="KXAAAGASD", anchor="gas-cheap-no",
           rule=_COMMOD_RULE.format(series="KXAAAGASD (AAA national gas daily)", side="NO",
                                    no_def=" (1 - the YES bid)", no_fill=" on the NO side (the YES traded low at "
                                                                          "or under 1 - the target)"),
           skip="no quote with a 5c spread and a NO ask of 0.15-0.30 inside 6h")
# gas_week_cheap_no (2026-10-27, Olu): the daily gas cheap-NO edge on the WEEKLY gas ladder,
# KXAAAGASW ("US gas prices this week"), wide rule: NO ask 0.15-0.30, spread 10c or less. Research
# (Olu, real asks, last 10 settled weeks): 33 entries, 11 won; split +60% (z 2.1, halves +98% / +43%),
# hold +40%; strict 5c split +55% (z 1.7). A small, slow lane: about 3 entries a week.
GAS_WEEK = dict(GAS, lane="gas_week_cheap_no", label="AAA gas weekly · cheap NO (15-30c, 10c spread)",
                path=os.path.join(ROOT, "data", "gas_week_cheap_no_ledger.json"), series="KXAAAGASW",
                spread=0.10, anchor="gas-week-cheap-no", fill_gap_s=60,    # sells only on prints 60s+ after entry

                rule=_COMMOD_RULE.format(series="KXAAAGASW (US gas prices, weekly)", side="NO",
                                         no_def=" (1 - the YES bid)",
                                         no_fill=" on the NO side (the YES traded low at or under 1 - the target)"
                                         ).replace("a spread of 5c or less", "a spread of 10c or less")
                     + " A small, slow lane: about 3 entries a week.",
                skip="no quote with a 10c spread and a NO ask of 0.15-0.30 inside 6h")
# Retired by hand (2026-11-04, Olu): WTI cheap YES. Set after GAS and GAS_WEEK are built, because both are copies of
# WTI and must not inherit it; the gas lanes keep running.
WTI["retired"] = dict(on="2026-11-04", at="13 entries on 4 settled events, 1 won; split −60.2%, hold −75.6%",
                      reason="no edge: the cheap WTI rungs lost both ways, split and held")
# Retired by hand (2026-11-11, Olu): gas DAILY cheap NO. Set here, after GAS_WEEK is built from GAS, so the weekly lane
# (still running) does not inherit it. Its fills are re-read with the 60-second rule too (fill_gap_s), so the final
# record is the honest one: the page had shown split +4.2% on the 19 settled bets.
GAS["fill_gap_s"] = 60
GAS["retired"] = dict(on="2026-11-11", at="19 bets on 13 settled events, 5 won; hold −8.7%, split −20.5%",
                      reason="No edge held or swung: 19 bets, hold −9%; losers fade to zero within hours, winners "
                             "climb steadily, so 2x/3x sells only cut winners",
                      note="The page had shown the split at +4.2%. That figure counted 2x/3x fills on the Nov 8 and "
                           "Nov 11 events from opening-minute prints at or before the entry minute; the price never "
                           "traded there again after the entry. Re-read so a sell counts only on a print at least 60 "
                           "seconds after the entry: 12 legs moved (4 to held, the rest later), split −20.5%")
# Hold to the end is the weekly lane's record (2026-11-11, Olu): entry band unchanged (NO ask 15-30c), judged by WEEKS
# (one Kalshi event = one week = one cluster), review at 8 settled weeks, decide at 10+. A fresh stage label from
# Nov 11; the entries since Oct 27 are kept. The 2x/3x split stays as a secondary line inside the fold.
GAS_WEEK.update(headline="hold", judge="weeks", review_weeks=8, decide_weeks=10, stage_from="2026-11-11",
                evidence=("Olu's replay of 10 settled weeks (Sep 7 to Nov 9), the same rule, held: 15-30c 51 bets, 17 won, "
                          "+31%; positive weeks Sep 28, Oct 5, Oct 19, Nov 2, Nov 9; negative Sep 7, 14, 21, Oct 12, "
                          "Oct 26. Below 15c not added: 1-5c 0/10 (−107%), 6-10c 3/37 (+6%), 11-14c 3/20 (+12%), "
                          "with every win in the falling-gas weeks."))
COMMOD_LANES = (WTI, GAS, GAS_WEEK)
LIVE_COMMOD = tuple(c for c in COMMOD_LANES if not c.get("retired"))
GONE_COMMOD = tuple(c for c in COMMOD_LANES if c.get("retired"))
GROUPS = {"culture": LANES, "commodities": COMMOD_LANES}


def fee(p, rate):
    return rate * p * (1 - p)


def _num(x):
    return D.number(x)


def _ts(raw):
    t = D.instant(raw)
    return int(t.timestamp()) if t else None


def _iso(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat()


def targets(price):
    """[(multiple, share, target)] for an entry price, each target capped at 0.98, in cents."""
    return [(m, w, round(min(price * m, CAP), 2)) for m, w in LEGS]


def entry_quote(candles, open_ts, cfg=STRICT, detail=False):
    """The first (minute) candle ending inside (open, open + 6h] whose closing quote has a spread of
    5c or less (the wide lane: 10c or less and a YES ask of 0.03-0.30) -> (end_ts, yes_bid, yes_ask,
    contracts traded from the open to then), or None. With detail, a 5th item: (the last trade at or
    before that minute, its candle's end) or (None, None)."""
    traded, last = 0.0, (None, None)
    for c in sorted(candles, key=lambda c: c.get("end_period_ts") or 0):
        end = c.get("end_period_ts")
        if not end or end <= open_ts:
            continue
        if end > open_ts + ENTRY_WINDOW_H * 3600:
            break
        traded += _num(c.get("volume_fp")) or 0.0
        no = cfg.get("side", "yes") == "no"
        px = _num((c.get("price") or {}).get("close_dollars"))
        if px is not None:
            last = (round(1 - px, 4) if no else px, end)
        bid = _num((c.get("yes_bid") or {}).get("close_dollars"))
        ask = _num((c.get("yes_ask") or {}).get("close_dollars"))
        if bid is None or ask is None or not 0 < ask <= 1 or ask - bid > cfg["spread"] + 1e-9:
            continue
        # A NO lane (album_cheap_no) buys the NO: its ask is 1 - the YES bid, its bid 1 - the YES ask.
        if no:
            bid, ask = round(1 - ask, 4), round(1 - bid, 4)
        band = cfg.get("band", BAND)
        if cfg["band_in_quote"] and not band[0] - 1e-9 <= ask <= band[1] + 1e-9:
            continue
        return (end, bid, ask, round(traded, 2)) + ((last,) if detail else ())
    return None


def fill_of(candles, entry_ts, target, side="yes", detail=False):
    """(end_ts, target) of the first candle after the entry whose traded high reaches the target. For
    a NO the traded NO high is 1 - the YES traded low: it fills when YES price.low <= 1 - target.
    With detail (the fights lanes, 2026-10-27) a 3rd item: the contracts traded in that candle."""
    for c in sorted(candles, key=lambda c: c.get("end_period_ts") or 0):
        end = c.get("end_period_ts")
        if not end or end <= entry_ts:
            continue
        if side == "no":
            lo = _num((c.get("price") or {}).get("low_dollars"))
            hi = None if lo is None else 1 - lo
        else:
            hi = _num((c.get("price") or {}).get("high_dollars"))
        if hi is not None and hi >= target - 1e-9:
            return (end, target, _num(c.get("volume_fp"))) if detail else (end, target)
    return None


# Late fills (2026-11-11, Olu): the hourly candle that holds the entry minute also holds the prints BEFORE it, so a leg
# could "fill" on an opening-minute print the price never came back to (gas daily, Nov 8 and Nov 11). A lane with
# fill_gap_s counts a sell only on a print at least that many seconds after the entry: the straddling hour is re-read
# in minute candles that start at or after entry + gap; later hours are read whole.
FILL_GAP_S = 60


def fill_late(hourly, entry_ts, target, side, minutes_of, gap=FILL_GAP_S):
    """(end_ts, target) of the first print at or through the target at least `gap` seconds after the entry, or None.
    minutes_of(lo, hi) -> that market's minute candles over (lo, hi]; called only for the hour that straddles."""
    earliest = entry_ts + gap
    for c in sorted(hourly, key=lambda c: c.get("end_period_ts") or 0):
        end = c.get("end_period_ts")
        if not end or end <= earliest:
            continue
        if end - 3600 < earliest:                         # this hour holds prints from before entry + gap
            if fill_of([c], 0, target, side) is None:
                continue
            lo = earliest - earliest % 60
            mins = [m for m in minutes_of(lo, end) if (m.get("end_period_ts") or 0) - 60 >= earliest]
            f = fill_of(mins, 0, target, side)
            if f:
                return f
            continue
        f = fill_of([c], 0, target, side)
        if f:
            return f
    return None


def recheck_fills(state, cfg, fetch, now_ts):
    """Re-read, once, every filled leg of a fill_gap_s lane whose fill hour straddles entry + gap (open AND settled
    entries): the leg keeps a fill only on a later print, else it is held to settlement. Returns legs changed."""
    gap, changed = cfg.get("fill_gap_s"), 0
    if not gap:
        return 0
    for e in state["entries"]:
        t0 = _ts(e["entry_at"])
        todo = [l for l in e["legs"] if l.get("filled_at") and not l.get("late_checked")
                and _ts(l["filled_at"]) - 3600 < t0 + gap]
        for l in e["legs"]:
            if l.get("filled_at") and l not in todo:
                l["late_checked"] = True
        if not todo:
            continue
        tick = e["event"]
        hi = min(now_ts, _ts(e["settled"]) if e.get("settled") else now_ts)
        hi -= hi % 60
        hourly = [c for c in candles(tick, t0 - t0 % 3600, hi, fetch, series=cfg["series"]).get(e["id"]) or []
                  if (c.get("end_period_ts") or 0) <= now_ts]
        mins = lambda lo, h: candles(tick, lo, min(h, now_ts - now_ts % 60), fetch, minutes=1,
                                     series=cfg["series"]).get(e["id"]) or []
        for l in todo:
            f = fill_late(hourly, t0, l["target"], e.get("side", "yes"), mins, gap)
            was = l["filled_at"]
            if f:
                l["filled_at"], l["fill_px"] = _iso(f[0]), f[1]
            else:
                l.pop("filled_at", None), l.pop("fill_px", None)
                if e.get("payout") is not None:
                    l["settled_px"] = e["payout"]
            l["late_checked"] = True
            if l.get("filled_at") != was:
                l["late_moved_from"] = was
                changed += 1
        grade(e)
    return changed


def book_size(book, price, side="yes"):
    """Contracts of `side` offered at or under `price`: the other side's bids at or over 1 - price."""
    levels = ((book or {}).get("orderbook_fp") or {}).get("yes_dollars" if side == "no" else "no_dollars") or []
    return round(sum(float(q) for p, q in levels if float(p) >= 1 - price - 1e-9), 2)


# ------------------------------------------------------------------ entry validity (2026-10-30)
# Olu, 2026-10-30 (option A, and the book recorded at entry). Album cheap YES showed 69 entries, nearly all
# at exactly 4c on every rung of a ladder at once, nothing traded to entry and no book read, legs "filling"
# at 8c / 12c: opening placeholder asks, not prices anyone could trade. An entry now COUNTS only when its
# ask is shown to have been there:
#   book   a live book read within LIVE_BOOK_H of the entry minute showing MIN_SIZE or more contracts
#          offered at or under the price paid (every new entry snapshots the book when the engine takes it), or
#   print  MIN_SIZE or more contracts traded at or through the price paid within PRINT_WINDOW_MIN minutes
#          after the entry (minute candles: the volume of each minute whose traded low reached the ask; for
#          a NO, whose YES traded high reached 1 - the ask). Candles carry no book size, so a replayed or
#          backfilled entry, read after the book has moved on, can be verified only this way;
#   and in both cases the ask is not under LAST_TRADE_FLOOR x the last trade before the entry.
# Anything else is "unverified ask": it stays on the ledger with its reason and leaves the record. An entry
# taken in the market's first FIRST_QUOTES_MIN minutes after listing is flagged (placeholder risk), never
# rejected for that alone. A lane's figure before the rule is kept once as "voided" (state["voided"]).
MIN_SIZE = 10
PRINT_WINDOW_MIN = 60
LAST_TRADE_FLOOR = 0.5
FIRST_QUOTES_MIN = 5
CHECK_GIVE_UP_D = 7          # minute candles are no longer served after about a week
CHECK_WINDOW_H = ENTRY_WINDOW_H


def book_snapshot(book, price, side, at):
    """The book as the engine saw it when it took the entry, from `side`'s point of view: best bid and ask
    with their sizes, depth on each side, and the contracts offered at or under `price` (the size an
    order at the price paid could have taken)."""
    ob = (book or {}).get("orderbook_fp") or {}
    own = ob.get("yes_dollars" if side == "yes" else "no_dollars") or []
    other = ob.get("no_dollars" if side == "yes" else "yes_dollars") or []
    bids = sorted(((float(p), float(q)) for p, q in own), reverse=True)
    asks = sorted((round(1 - float(p), 4), float(q)) for p, q in other)
    return dict(at=at, best_bid=bids[0][0] if bids else None, bid_size=bids[0][1] if bids else None,
                best_ask=asks[0][0] if asks else None, ask_size=asks[0][1] if asks else None,
                at_or_under=round(sum(q for a, q in asks if a <= price + 1e-9), 2),
                bid_depth=round(sum(q for _, q in bids), 2), ask_depth=round(sum(q for _, q in asks), 2),
                bid_levels=len(bids), ask_levels=len(asks))


def _book_evidence(e):
    """(contracts at or under the price paid, read live?) from the entry's book read, or (None, False)."""
    snap = e.get("book") or {}
    size = snap.get("at_or_under", e.get("book_size"))
    at = _ts(snap.get("at") or e.get("book_at"))
    t0 = _ts(e["entry_at"])
    live = size is not None and at is not None and t0 is not None and at - t0 <= LIVE_BOOK_H * 3600
    return size, live


def _through(c, price, side):
    p = c.get("price") or {}
    if side == "no":
        hi = _num(p.get("high_dollars"))
        return hi is not None and hi >= 1 - price - 1e-9
    lo = _num(p.get("low_dollars"))
    return lo is not None and lo <= price + 1e-9


def ask_check(e, cs, opened_ts, now_ts):
    """The entry's ask check from its market's minute candles `cs` (from before the entry to at least
    PRINT_WINDOW_MIN after it): dict(status verified | unverified | checking, how, reason, printed,
    last_trade, first_quotes, source live | replayed)."""
    side, px, t0 = e.get("side", "yes"), e["price"], _ts(e["entry_at"])
    cs = sorted(cs or [], key=lambda c: c.get("end_period_ts") or 0)
    last = e.get("last_trade")
    if last is None:
        before = [c for c in cs if (c.get("end_period_ts") or 0) <= t0
                  and _num((c.get("price") or {}).get("close_dollars")) is not None]
        if before:
            close = _num(before[-1]["price"]["close_dollars"])
            last = round(1 - close, 4) if side == "no" else close
    size, live = _book_evidence(e)
    out = dict(first_quotes=opened_ts is not None and t0 - opened_ts <= FIRST_QUOTES_MIN * 60, last_trade=last,
               source="live" if live else "replayed", book=size if live else None)
    if last is not None and px < LAST_TRADE_FLOOR * last - 1e-9:
        return dict(out, status="unverified", reason=f"ask {px:.2f} under half the last trade {last:.2f}")
    if live and size >= MIN_SIZE:
        return dict(out, status="verified", how="book")
    if now_ts < t0 + (PRINT_WINDOW_MIN + 1) * 60:
        return dict(out, status="checking")
    after = [c for c in cs if t0 < (c.get("end_period_ts") or 0) <= t0 + PRINT_WINDOW_MIN * 60]
    printed = round(sum(_num(c.get("volume_fp")) or 0 for c in after if _through(c, px, side)), 2)
    out["printed"] = printed
    if printed >= MIN_SIZE:
        return dict(out, status="verified", how="print")
    if not cs:
        if now_ts - t0 > CHECK_GIVE_UP_D * 86400:
            return dict(out, status="unverified", reason="its minute candles are no longer served")
        return dict(out, status="checking")
    return dict(out, status="unverified",
                reason=f"{printed:g} contracts traded at or through the ask within {PRINT_WINDOW_MIN} minutes (under {MIN_SIZE})")


def check_status(e):
    return (e.get("ask_check") or {}).get("status")


def check_asks(state, now, fetch, cfg):
    """Run the ask check on every entry not yet verified or rejected. The first time a lane runs it, its
    record until then is kept once as state["voided"] (shown only if an entry from before fails)."""
    now_ts = int(now.timestamp())
    if not state.get("ask_rule_since"):
        state["voided"] = dict(on=now.date().isoformat(), **{k: v for k, v in record(state["entries"]).items()
                                                            if k in ("entries", "settled_events", "roi", "roi_held")})
        state["ask_rule_since"] = now.isoformat()
    todo = [e for e in state["entries"] if check_status(e) in (None, "checking")]
    by = {}
    for e in todo:
        by.setdefault(e["event"], []).append(e)
    errs = []
    for tick, es in by.items():
        try:
            d = fetch(f"events/{tick}?with_nested_markets=true")
            mk = {m["ticker"]: m for m in (d.get("event") or {}).get("markets") or d.get("markets") or []}
        except Exception as x:                                  # noqa: BLE001
            errs.append(f"{tick}: {str(x)[:60]}")
            continue
        win = {}
        for e in es:
            t0 = _ts(e["entry_at"])
            o = _ts((mk.get(e["id"]) or {}).get("open_time"))
            lo = max(o or 0, t0 - CHECK_WINDOW_H * 3600)
            win[e["id"]] = (o, lo - lo % 60, min(now_ts, t0 + (PRINT_WINDOW_MIN + 1) * 60))
        # One request for the event when its entries sit inside one window (a ladder's rungs open together).
        a, b = min(w[1] for w in win.values()), max(w[2] for w in win.values())
        spans = [(a, b)] if b - a <= (CHECK_WINDOW_H + 2) * 3600 else sorted({(w[1], w[2]) for w in win.values()})
        got = {}
        for lo, hi in spans:
            try:
                for t, c in candles(tick, lo, hi - hi % 60, fetch, minutes=1, series=cfg["series"]).items():
                    got.setdefault(t, []).extend(x for x in c or [] if lo < (x.get("end_period_ts") or 0) <= hi)
            except Exception as x:                              # noqa: BLE001
                errs.append(f"{tick}: {str(x)[:60]}")
        if errs and errs[-1].startswith(tick):
            continue
        for e in es:
            e["ask_check"] = ask_check(e, got.get(e["id"]) or [], win[e["id"]][0], now_ts)
    return errs


def counted(state):
    """The entries the record counts: under the ask rule (from ask_rule_since), only verified ones."""
    es = state.get("entries") or []
    return [e for e in es if check_status(e) == "verified"] if state.get("ask_rule_since") else es


def settled_payout(m, side="yes"):
    """1 or 0 for `side` once Kalshi has settled the market, else None.

    Kalshi also finalizes a market as result 'scalar' with a fair price per Yes contract when no winner is declared the usual way
    (2026-12-23: KXBOXING-26DEC10PANTERFLORES-FLORES paid 0.15 and KXBOXING-26DEC12NIKITIGULEVS-GULEVS 0.09, both open for 12 days because
    only yes and no were read). That official value is the payout: `settlement_value_dollars` (or `settlement_value` in cents) for the
    Yes side, its complement for the No side. A scalar with no usable value in 0..1 stays open."""
    if m.get("status") not in ("finalized", "settled"):
        return None
    if m.get("result") in ("yes", "no"):
        return 1.0 if m["result"] == side else 0.0
    if m.get("result") == "scalar":
        try:
            raw = m.get("settlement_value_dollars")
            v = float(raw) if raw not in (None, "") else float(m["settlement_value"]) / 100.0
        except (KeyError, TypeError, ValueError):
            return None
        if not 0.0 <= v <= 1.0:
            return None
        return round(v if side == "yes" else 1.0 - v, 4)
    return None


def grade(e):
    """Fill in an entry's P/L once every leg is resolved (filled, or held to settlement). Per contract,
    after fees, ROI on the entry cost; beside it the same entry held to settlement and with the 2x
    leg only (the held figure once the market settles)."""
    cost = e["price"] + fee(e["price"], TAKER)
    proceeds = lambda leg: (leg["target"] - fee(leg["target"], MAKER) if leg.get("filled_at")
                            else leg.get("settled_px"))
    legs = e["legs"]
    if any(proceeds(l) is None for l in legs):
        e["status"] = "open"
        return e
    split = sum(l["share"] * proceeds(l) for l in legs) - cost
    e.update(status="settled" if e.get("payout") is not None else "filled",
             pnl=round(split, 4), roi=round(split / cost, 4), roi_2x=round((proceeds(legs[0]) - cost) / cost, 4))
    if e.get("payout") is not None:
        e["roi_held"] = round((e["payout"] - cost) / cost, 4)
    return e


def done(e):
    """Nothing left to happen to it: the market has settled (both legs filled still waits, for the
    held comparison)."""
    return e.get("payout") is not None


def load(path=None, cfg=STRICT):
    path = path or cfg["path"]
    try:
        with open(path) as f:
            s = json.load(f)
    except FileNotFoundError:
        s = {}
    s.setdefault("lane", cfg["lane"])
    s.setdefault("entries", [])
    s.setdefault("skips", {})
    s.setdefault("events", {})
    return s


def events(fetch, series=SERIES, open_only=False):
    return D.pages(f"events?series_ticker={series}{'&status=open' if open_only else ''}&with_nested_markets=true"
                   "&limit=200", "events", fetch)


def held_events(state, listed, fetch):
    """The events a lane holds an unsettled entry on that the open-events list no longer carries."""
    out = []
    for tick in sorted({e["event"] for e in state["entries"] if not done(e)} - set(listed)):
        d = fetch(f"events/{tick}?with_nested_markets=true")
        ev = dict(d.get("event") or {}, event_ticker=tick)
        ev["markets"] = (d.get("event") or {}).get("markets") or d.get("markets") or []
        out.append(ev)
    return out


def candles(event, start_ts, end_ts, fetch, minutes=60, series=SERIES):
    d = fetch(f"series/{series}/events/{event}/candlesticks?start_ts={start_ts}&end_ts={end_ts}"
              f"&period_interval={minutes}")
    return dict(zip(d.get("market_tickers") or [], d.get("market_candlesticks") or []))


def run(state, now=None, fetch=D.get, cfg=STRICT, ask_rule=True):
    """One read of the lane: new entries, fills, settlement, then the ask check (ask_rule; off only where a
    test exercises the entry and fill mechanics alone)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    now_ts = int(now.timestamp())
    start_ts = _ts(cfg["start"])
    obs = dict(at=now.isoformat(), events=0, entered=0, skipped=0, filled=0, waiting=0)
    have = {e["id"] for e in state["entries"]}
    evs = events(fetch, cfg["series"], cfg.get("open_only", False))
    if cfg.get("open_only"):
        evs = evs + held_events(state, [x.get("event_ticker") for x in evs], fetch)
    for ev in evs:
        tick = ev.get("event_ticker")
        ms = [m for m in ev.get("markets") or [] if _ts(m.get("open_time"))]
        if not ms:
            continue
        if min(_ts(m["open_time"]) for m in ms) < start_ts:
            # A lane that backfills OPEN events (album_cheap_rungs): an event that opened before the
            # lane's start is taken only if it still had an open market when the lane first saw it,
            # and then kept (state["events"]) until everything on it settles.
            if not (cfg.get("backfill_open") and (tick in state["events"]
                                                  or any(m.get("status") in ("active", "open") for m in ms))):
                continue
            # backfill_days: only events opened that recently (older opening candles are not served).
            if (tick not in state["events"] and cfg.get("backfill_days") is not None
                    and min(_ts(m["open_time"]) for m in ms) < now_ts - cfg["backfill_days"] * 86400):
                continue
        state["events"].setdefault(tick, now.isoformat())
        obs["events"] += 1
        lo = min(_ts(m["open_time"]) for m in ms)
        cs, entry_cs = None, None
        mine = [e for e in state["entries"] if e["event"] == tick]
        pending = [m for m in ms if m["ticker"] not in have and m["ticker"] not in state["skips"]
                   and now_ts >= _ts(m["open_time"]) + 3600]
        if retired(cfg, now):
            pending = []                       # retired: nothing new; fills, settlement and the ask check go on
        if pending:
            # Minute candles per opening time (a ladder can add rungs days after its first ones).
            entry_cs = {}
            for o_ in sorted({_ts(m["open_time"]) for m in pending}):
                hi = min(now_ts, o_ + ENTRY_WINDOW_H * 3600 + 60)
                got = candles(tick, o_, hi - hi % 60, fetch, minutes=1, series=cfg["series"])
                for m in pending:
                    if _ts(m["open_time"]) == o_:
                        entry_cs[m["ticker"]] = got.get(m["ticker"]) or []
        if pending or any(not done(e) for e in mine):
            cs = candles(tick, lo, now_ts - now_ts % 60, fetch, series=cfg["series"])
        by = {m["ticker"]: m for m in ms}
        for m in pending:
            o = _ts(m["open_time"])
            q = entry_quote(entry_cs.get(m["ticker"]) or [], o, cfg, detail=True)
            word = (m.get("custom_strike") or {}).get("Word") or m.get("yes_sub_title") or m["ticker"]
            if q is None:
                if now_ts >= o + ENTRY_WINDOW_H * 3600:
                    state["skips"][m["ticker"]] = dict(event=tick, word=word, reason=cfg["skip"])
                    obs["skipped"] += 1
                else:
                    obs["waiting"] += 1
                continue
            end, bid, ask, vol, (last_px, last_at) = q
            band = cfg.get("band", BAND)
            if not band[0] - 1e-9 <= ask <= band[1] + 1e-9:
                state["skips"][m["ticker"]] = dict(event=tick, word=word, reason=f"YES ask {ask:.2f} outside 0.03-0.30",
                                                   at=_iso(end))
                obs["skipped"] += 1
                continue
            e = dict(id=m["ticker"], event=tick, word=word, side=cfg.get("side", "yes"), entry_at=_iso(end), price=ask,
                     bid=bid, spread=round(ask - bid, 4), traded_to_entry=vol, logged=now.isoformat(),
                     legs=[dict(multiple=mult, share=w, target=t) for mult, w, t in targets(ask)], payout=None)
            if cfg["last_trade"]:
                e.update(last_trade=last_px, last_trade_at=_iso(last_at) if last_at else None,
                         spread_cost=round(ask - last_px, 4) if last_px is not None else None)
            if now_ts - end <= LIVE_BOOK_H * 3600:
                # The book as the engine takes the entry (2026-10-30): verifies the ask when it shows MIN_SIZE.
                try:
                    e["book"] = book_snapshot(fetch(f"markets/{m['ticker']}/orderbook"), ask, cfg.get("side", "yes"),
                                              now.isoformat())
                    e["book_size"], e["book_at"] = e["book"]["at_or_under"], now.isoformat()
                except Exception:                              # noqa: BLE001
                    e["book_size"] = None
            state["entries"].append(e)
            have.add(e["id"])
            mine.append(e)
            obs["entered"] += 1
        for e in mine:
            if done(e):
                continue
            c = [x for x in (cs or {}).get(e["id"]) or [] if (x.get("end_period_ts") or 0) <= now_ts]
            for leg in e["legs"]:
                if not leg.get("filled_at"):
                    if cfg.get("fill_gap_s"):
                        t0 = _ts(e["entry_at"])
                        f = fill_late(c, t0, leg["target"], e.get("side", "yes"),
                                      lambda lo, h, e=e: candles(tick, lo, min(h, now_ts - now_ts % 60), fetch, minutes=1,
                                                                 series=cfg["series"]).get(e["id"]) or [],
                                      cfg["fill_gap_s"])
                        leg["late_checked"] = True
                    else:
                        f = fill_of(c, _ts(e["entry_at"]), leg["target"], e.get("side", "yes"))
                    if f:
                        leg["filled_at"], leg["fill_px"] = _iso(f[0]), f[1]
                        obs["filled"] += 1
            pay = settled_payout(by.get(e["id"]) or {}, e.get("side", "yes"))
            if pay is not None:
                e["payout"] = pay
                e["settled"] = e.get("settled") or now.isoformat()
                for leg in e["legs"]:
                    if not leg.get("filled_at"):
                        leg["settled_px"] = pay
            grade(e)
    try:
        obs["fills_moved"] = recheck_fills(state, cfg, fetch, now_ts)
    except Exception as x:                                      # noqa: BLE001  (re-read next hour)
        obs["fills_moved"] = f"error: {str(x)[:80]}"
    errs = check_asks(state, now, fetch, cfg) if ask_rule else []
    obs.update(unverified=sum(check_status(e) == "unverified" for e in state["entries"]),
               checking=sum(check_status(e) == "checking" for e in state["entries"]))
    state["observations"] = obs
    state["last_success"] = now.isoformat()
    state["error"] = ("ask check: " + "; ".join(errs))[:300] if errs else None
    return state


# ------------------------------------------------------------------ the record
def by_event(entries):
    """{event ticker: [entries]}: the lane's independent outcomes (one Kalshi event each). An entry that
    names no event is its own outcome."""
    out = {}
    for e in entries:
        out.setdefault(e.get("event") or e.get("id"), []).append(e)
    return out


def settled_events(entries):
    """The events every one of whose entries has settled: the outcome unit the review rule counts."""
    return {k: v for k, v in by_event(entries).items() if all(done(e) for e in v)}


def record(entries):
    """The lane's record over entries whose split is resolved: n, legs filled at 2x / 3x, and the ROI
    after fees (mean over entries, equal stake) for the split, the same entries held, and 2x only.
    events / settled_events count Kalshi events (the independent outcomes); roi_event and
    roi_held_event are the mean over settled events of each event's mean entry ROI."""
    graded = [e for e in entries if e.get("roi") is not None]
    held = [e["roi_held"] for e in graded if e.get("roi_held") is not None]
    two = [e["roi_2x"] for e in graded if e.get("roi_2x") is not None]
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    done_evs = settled_events(entries).values()
    return dict(entries=len(entries), resolved=len(graded), won=sum(e.get("payout") == 1 for e in entries),
                settled=sum(e.get("payout") is not None for e in entries),
                events=len(by_event(entries)), settled_events=len(done_evs),
                roi_event=mean([mean([e["roi"] for e in v]) for v in done_evs]),
                roi_held_event=mean([mean([e["roi_held"] for e in v]) for v in done_evs]),
                filled_2x=sum(bool(e["legs"][0].get("filled_at")) for e in entries),
                filled_3x=sum(bool(e["legs"][1].get("filled_at")) for e in entries),
                roi=mean([e["roi"] for e in graded]), roi_held=mean(held), n_held=len(held),
                roi_2x=mean(two), n_2x=len(two))


def week_record(entries):
    """The hold record judged by WEEKS (settled events; the rungs of one week settle together, one cluster): weeks
    settled, weeks positive, profit per week (sum of the week's held P/L per contract, after fees), the mean of each
    week's mean held ROI, and t over weeks (that mean over its standard error; None under 3 weeks)."""
    evs = sorted(settled_events(entries).items())
    cost = lambda e: e["price"] + fee(e["price"], TAKER)
    prof = [round(sum(e["payout"] - cost(e) for e in v), 4) for _, v in evs]
    rois = [sum(e["roi_held"] for e in v) / len(v) for _, v in evs]
    n = len(evs)
    mean = sum(rois) / n if n else None
    t = None
    if n >= 3:
        sd = (sum((x - mean) ** 2 for x in rois) / (n - 1)) ** 0.5
        t = round(mean / (sd / n ** 0.5), 2) if sd > 0 else None
    return dict(weeks=n, positive=sum(p > 0 for p in prof), profit_per_week=(sum(prof) / n if n else None),
                roi_week=mean, t=t, by_week=[(k, p) for (k, _), p in zip(evs, prof)])


def week_line(cfg, entries):
    """One plain line: the weeks record and the stage."""
    w = week_record(entries)
    pw = "—" if w["profit_per_week"] is None else f'{w["profit_per_week"]:+.2f}'.replace("-", "\u2212")
    return (f'{w["weeks"]} settled week{"s" if w["weeks"] != 1 else ""}, {w["positive"]} positive · profit per week '
            f'{pw} per contract · mean week held {_pct(w["roi_week"])}' + (f' · t over weeks {w["t"]:+.2f}'.replace("-", "\u2212")
                                                                       if w["t"] is not None else "")
            + f' · review at {cfg["review_weeks"]} settled weeks, decide at {cfg["decide_weeks"]}+')


def weeks(entries):
    return [(k, record(v)) for k, v in sorted(by_event(entries).items(), reverse=True)]


def main(argv=None):
    import sys
    argv = sys.argv[1:] if argv is None else argv
    for cfg in GROUPS[argv[0] if argv else "culture"]:
        state = load(cfg=cfg)
        try:
            run(state, cfg=cfg)
        except Exception as e:                                 # noqa: BLE001
            state["error"] = (type(e).__name__ + ": " + str(e))[:300]
        os.makedirs(os.path.dirname(cfg["path"]), exist_ok=True)
        tmp = cfg["path"] + ".tmp"
        with open(tmp, "w") as f:
            json.dump(state, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, cfg["path"])
        o = state.get("observations") or {}
        print(cfg["lane"], "entries", len(state["entries"]), "skips", len(state["skips"]), "this run", o,
              "error", state.get("error"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ------------------------------------------------------------------ the Culture page card
def _pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%".replace("-", "−")


def _settled_words(px):
    """What an unfilled leg's settlement reads as. px is the official payout in dollars: 0 and 1 are a plain loss and win, anything between
    is a PARTIAL payout (Kalshi's scalar result), shown in cents so it never reads as a normal win or loss (2026-12-24)."""
    cents = round(float(px) * 100, 1)
    if 0 < cents < 100:
        return f"held, partial payout {cents:g}¢"
    return f"held, settled {float(px):.0f}"          # 0 or 1, as the page has always read it


def _headline(x, r):
    """A lane ROI shown as a headline: "pending" until the lane's first settled event (2026-10-30, Olu).
    Legs that fill before any event settles are not a record: on thin ladders they can be the split's
    maximum on every rung at once."""
    if r["entries"] and not r["settled_events"]:
        return "pending"
    return _pct(x)


def _px(x):
    return "—" if x is None else f"{x:.2f}".replace("-", "\u2212")


def compare(strict, wide, esc, anchor="mentions-split-compare", title="Strict v wide"):
    """Strict v wide, one line: entries, ROI after fees, average spread paid (ask - bid at entry)."""
    def part(name, st):
        es = counted(st)
        r = record(es)
        sp = [e["spread"] for e in es if e.get("spread") is not None]
        return (f"{name}: {r['entries']} entr{'y' if r['entries'] == 1 else 'ies'}, ROI after fees {_headline(r['roi'], r)} "
                f"({r['resolved']} resolved), average spread paid {_px(sum(sp) / len(sp)) if sp else '—'}")
    return (f'<p class="sm" id="{anchor}"><b>{esc(title)}</b> · {esc(part("strict (5c)", strict))} · '
            f'{esc(part("wide (10c)", wide))}.</p>')


def _pl(x):
    return "—" if x is None else f"{x:+.3f}".replace("-", "\u2212")


def section(state, esc, cfg=STRICT):
    """The lane's card on the Culture page: tiles, per-week rows and the trade list. The record counts only
    entries whose ask was verified (counted); every entry stays in the trade list with its ask check."""
    every = state.get("entries") or []
    es = counted(state)
    r = record(es)
    o = state.get("observations") or {}
    # One tile set for every cheap-side card (the Culture page redo, 2026-10-27).
    shown = (("entries", r["entries"]), ("settled entries", r["settled"]),
             ("settled events", f'{r["settled_events"]} of {r["events"]}'), ("won", r["won"]),
             ("ROI after fees · split", _headline(r["roi"], r)), ("ROI after fees · held", _headline(r["roi_held"], r)),
             ("split ROI per event", _headline(r["roi_event"], r)), ("legs filled 2x / 3x", f'{r["filled_2x"]} / {r["filled_3x"]}'))
    hold = cfg.get("headline") == "hold"
    if hold:                                                    # hold is the record; the split is a secondary line
        w = week_record(es)
        shown = (("ROI after fees · held (the record)", _headline(r["roi_held"], r)),
                 ("settled weeks", f'{w["weeks"]} of {r["events"]}'), ("weeks positive", w["positive"]),
                 ("profit per week", "—" if w["profit_per_week"] is None else f'{w["profit_per_week"]:+.2f}'),
                 ("entries", r["entries"]), ("won", r["won"]))
    tiles = "".join(f'<div class="tile"><b>{esc(str(v))}</b><span>{esc(k)}</span></div>' for k, v in shown)
    wk = "".join(f'<tr><td>{esc(k)}</td><td class="num">{w["entries"]}</td><td class="num">{w["filled_2x"]}</td>'
                 f'<td class="num">{w["filled_3x"]}</td><td class="num">{w["resolved"]}</td>'
                 f'<td class="num">{_headline(w["roi"], w)}</td><td class="num">{_headline(w["roi_held"], w)}</td>'
                 f'<td class="num">{_headline(w["roi_2x"], w)}</td></tr>' for k, w in weeks(es))
    leg = lambda l: (f'{l["target"]:.2f} filled {esc(l["filled_at"][:16].replace("T", " "))}Z'
                     + (f', {l["fill_volume"]:g} traded that minute' if l.get("fill_volume") is not None else "")
                     if l.get("filled_at")
                     else f'{l["target"]:.2f} {_settled_words(l["settled_px"])}' if l.get("settled_px") is not None
                     else f'{l["target"]:.2f} resting')
    size = lambda e: (f'{e["traded_to_entry"]:g} traded to entry' if e.get("traded_to_entry") is not None else "") + (
        f' · {e["book_size"]:g} on the book' if e.get("book_size") is not None else "")
    rule = bool(state.get("ask_rule_since"))
    trades = "".join(
        f'<tr><td>{esc(e["event"].rsplit("-", 1)[-1])}</td><td>{esc(e["word"])}</td>'
        f'<td>{esc(e["entry_at"][:16].replace("T", " "))}Z</td><td class="num">{e["price"]:.2f}</td>'
        + f'<td class="num">{_px(e.get("last_trade"))}</td><td class="num">{_px(e.get("spread_cost"))}</td>' +
        f'<td>{esc(size(e))}</td><td>{esc(leg(e["legs"][0]))}</td><td>{esc(leg(e["legs"][1]))}</td>'
        f'<td class="num">{_pl(e.get("pnl"))}</td>'
        f'<td class="num">{_pct(e.get("roi"))}</td>'
        + (f'<td>{esc(check_text(e))}</td>' if rule else '') + '</tr>'
        for e in sorted(every if rule else es, key=lambda e: e["entry_at"], reverse=True))
    skips = state.get("skips") or {}
    why = {}
    for v in skips.values():
        k = cfg["skip"] if v["reason"].startswith("no quote") else cfg.get("outside_text", "YES ask outside 0.03-0.30")
        why[k] = why.get(k, 0) + 1
    unit, item = cfg.get("unit", "Week"), cfg.get("item", "Word")
    head = (f'<thead><tr><th>{unit}</th><th class="num">Entries</th><th class="num">2x filled</th><th class="num">3x filled</th>'
            '<th class="num">Resolved</th><th class="num">ROI split</th><th class="num">Held</th><th class="num">2x only</th></tr></thead>')
    thead = (f'<thead><tr><th>{unit}</th><th>{item}</th><th>Entry (UTC)</th><th class="num">{cfg.get("side", "yes").upper()} ask paid</th>'
             + '<th class="num">Last trade</th><th class="num">Cost of the spread</th>'
             + '<th>Size</th><th>2x leg</th><th>3x leg</th><th class="num">P/L per contract</th><th class="num">ROI</th>'
             + ('<th>Ask check</th>' if rule else '') + '</tr></thead>')
    cols = 12 if rule else 11
    return (f'<section class="lane-card" id="{cfg["anchor"]}"><h3>{esc(cfg["label"])}</h3>'
            + (f'<p class="sm"><b>Sandbox · paper · baseline (blind, price band only) · not a lane, so no review '
               f'status</b> ({r["entries"]} entries, {r["resolved"]} resolved). Registered {cfg["registered"]}, a '
               f'baseline from {esc(cfg["baseline"]["on"])}; {cfg["backfill"]}.</p>' if cfg.get("baseline") else
               (f'<p class="sm"><b>Sandbox · paper · hold to the end · judged by weeks · stage from '
             f'{esc(cfg["stage_from"])}</b> ({esc(week_status(cfg, es))}; {r["entries"]} entries since '
             f'{esc(cfg["registered"])} kept). {esc(week_line(cfg, es))}.</p>' if hold else
               f'<p class="sm"><b>Sandbox · paper · fresh record from its first entry · review at {REVIEW_AT} settled events, '
               f'decide at {DECIDE_AT}</b> ({esc(status(r["settled_events"]))}; {r["entries"]} entries, {r["resolved"]} '
               f'resolved). Registered {cfg["registered"]}; {cfg["backfill"]}.</p>'))
            + f'<p class="sm">{esc(cfg["rule"])}</p>{voided_line(state, esc)}<div class="tiles">{tiles}</div>'
            + (f'<p class="sm mut">Secondary, not the record: the 2x/3x split {_headline(r["roi"], r)} '
               f'(legs filled {r["filled_2x"]} / {r["filled_3x"]}, sells only on prints 60s or more after the entry).</p>'
               f'<details class="fold"><summary>Why this lane, and why hold</summary><p class="sm">{esc(cfg["evidence"])} '
               f'The forward record so far covers {week_record(es)["weeks"]} settled weeks, so its ROI is not a verdict.'
               f'</p></details>' if hold else "")
            + '<p class="sm mut">ROI is per contract after fees, the mean over resolved entries (equal stake per entry). '
            'Held: the same entries to settlement. 2x only: the same entries with one sell at 2x. Each Kalshi event '
            f'is one outcome: its {esc(cfg.get("item", "Word").lower())}s move '
            'together, so the review rule counts settled events, and the split ROI per event is the mean over settled '
            'events of each event\'s mean.</p>'
            f'<div class="tbl"><table>{head}<tbody>{wk or "<tr><td colspan=8>No entry yet.</td></tr>"}</tbody></table></div>'
            f'<div class="tbl"><table>{thead}<tbody>{trades or f"<tr><td colspan={cols}>No entry yet.</td></tr>"}</tbody></table></div>'
            f'<p class="sm mut">{cfg.get("skipped_noun", "Words")} skipped: {len(skips)}'
            + (" (" + "; ".join(f"{k}: {v}" for k, v in sorted(why.items())) + ")" if why else "")
            + (f". {unverified_text(state)}" if rule else "")
            + (f'. Last read {esc(str(state.get("last_success"))[:16].replace("T", " "))}Z' if state.get("last_success") else ". Not read yet")
            + (f' · {esc(state["error"])}' if state.get("error") else "") + '.</p></section>')


def check_text(e):
    """The trade list's Ask check cell."""
    c = e.get("ask_check") or {}
    flag = " · first quotes after listing" if c.get("first_quotes") else ""
    if c.get("status") == "verified":
        how = (f"book, {c['book']:g} at or under the ask" if c.get("how") == "book"
               else f"print, {c.get('printed', 0):g} traded through the ask in {PRINT_WINDOW_MIN} min")
        return f"verified · {how}{flag}"
    if c.get("status") == "unverified":
        return f"unverified, not counted: {c.get('reason')}{flag}"
    return f"checking (the print window is {PRINT_WINDOW_MIN} min){flag}"


def _reason_kind(reason):
    r = reason or ""
    return ("ask under half the last trade" if "last trade" in r else
            f"under {MIN_SIZE} traded at or through the ask in {PRINT_WINDOW_MIN} min" if "traded" in r else
            "candles no longer served" if "served" in r else r)


def unverified_text(state):
    """Skipped: unverified ask, with counts by reason; entries still checking; first-quote flags."""
    es = state.get("entries") or []
    bad = [e for e in es if check_status(e) == "unverified"]
    why = {}
    for e in bad:
        k = _reason_kind(e["ask_check"].get("reason"))
        why[k] = why.get(k, 0) + 1
    checking = sum(check_status(e) in (None, "checking") for e in es)
    first = sum(bool((e.get("ask_check") or {}).get("first_quotes")) for e in es)
    return (f"Skipped: unverified ask: {len(bad)}"
            + (" (" + "; ".join(f"{k}: {v}" for k, v in sorted(why.items())) + ")" if why else "")
            + (f"; still checking: {checking}" if checking else "")
            + f". Taken on the first quotes after listing (flag only): {first}")


def voided_line(state, esc):
    """The lane's figure before the ask rule, once, labelled voided, when an entry from before failed it."""
    v, since = state.get("voided"), state.get("ask_rule_since")
    if not v or not since:
        return ""
    lost = sum(check_status(e) == "unverified" and str(e.get("logged") or "") < since for e in state.get("entries") or [])
    if not lost:
        return ""
    return (f'<p class="sm voided"><b>Voided {esc(v["on"])}:</b> the earlier figure ({v["entries"]} entries, split '
            f'{_pct(v["roi"])}, held {_pct(v["roi_held"])}, {v["settled_events"]} settled events) counted asks with '
            f'no evidence they could be traded. {lost} of those entries failed the ask check (under {MIN_SIZE} '
            f'contracts on the book or traded through the ask within {PRINT_WINDOW_MIN} minutes, or an ask under half '
            'the last trade) and left the record; the record restarts on the verified entries.</p>')


# ------------------------------------------------------------------ shared page parts (2026-10-27)
def status(events):
    """Where a lane stands against the review rule: review at 10 settled EVENTS, decide at 30. An event is
    one independent outcome (2026-10-29, Olu): count settled_events, never entries or rungs."""
    n = f"{events} settled event{'' if events == 1 else 's'}"
    if events >= DECIDE_AT:
        return f"{n} · decide now (30 reached)"
    if events >= REVIEW_AT:
        return f"{n} · review due (10 reached) · decide at 30"
    return f"{n} · review at 10, decide at 30"


def es_of(st):
    return counted(st)


def week_status(cfg, entries):
    """A weeks-judged lane's stage: early under review_weeks settled weeks, then review, decide at decide_weeks+."""
    n = week_record(entries)["weeks"]
    if n < cfg["review_weeks"]:
        return f'early · {n}/{cfg["review_weeks"]} settled weeks to review'
    return f'review · {n} settled weeks' if n < cfg["decide_weeks"] else f'decide · {n} settled weeks'


def lane_status(cfg, events):
    """status() for a lane; a BASELINE (cfg["baseline"], 2026-11-04: blind, price band only) has no review status."""
    return "baseline, not a lane" if cfg.get("baseline") else status(events)


def avg_spread(state):
    sp = [e["spread"] for e in counted(state) if e.get("spread") is not None]
    return sum(sp) / len(sp) if sp else None


def _sp(x):
    return _px(x) if x is not None else "—"


def summary(cfgs, states, esc, pairs=()):
    """The cheap-side summary table: one row per lane in `cfgs` (states keyed by lane id), then, for each
    (strict, wide, name) in `pairs`, the strict v wide average spread paid."""
    rows = []
    for cfg in cfgs:
        st = states[cfg["lane"]]
        r = record(counted(st))
        bad = sum(check_status(e) == "unverified" for e in st.get("entries") or [])
        rows.append(
            f'<tr><td><a href="#{esc(cfg["anchor"])}">{esc(cfg["label"])}</a></td>'
            f'<td class="num">{r["entries"]}</td><td class="num">{bad}</td><td class="num">{r["settled"]}</td>'
            f'<td class="num">{r["settled_events"]}</td><td class="num">{r["won"]}</td>'
            + (f'<td class="num mut">{_headline(r["roi"], r)}</td><td class="num"><b>{_headline(r["roi_held"], r)}</b></td>'
               if cfg.get("headline") == "hold" else
               f'<td class="num">{_headline(r["roi"], r)}</td><td class="num">{_headline(r["roi_held"], r)}</td>')
            + f'<td class="num">{r["filled_2x"]} / {r["filled_3x"]}</td><td class="num">{_sp(avg_spread(st))}</td>'
            f'<td>{esc(lane_status(cfg, r["settled_events"]) if cfg.get("judge") != "weeks" else week_status(cfg, es_of(st)))}</td></tr>')
    spread_line = "".join(
        f'{w}, strict v wide average spread paid {_sp(avg_spread(states[a["lane"]]))} v '
        f'{_sp(avg_spread(states[b["lane"]]))}. '
        for a, b, w in pairs)
    return ('<div class="tbl"><table class="culture-summary"><thead><tr><th>Lane</th><th class="num">Entries</th>'
            '<th class="num">Unverified asks</th><th class="num">Settled entries</th><th class="num">Settled events</th><th class="num">Won</th><th class="num">Split ROI</th><th class="num">Hold ROI</th>'
            '<th class="num">Legs filled 2x / 3x</th><th class="num">Avg spread paid</th><th>Status</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>'
            f'<p class="sm mut" id="spread-paid">{esc(spread_line)}ROI is after fees, the mean per entry (equal '
            'stake); split ROI counts entries whose two legs are resolved, hold ROI entries whose market has '
            'settled. A settled event is one Kalshi event whose entries have all settled: the rungs or words of '
            'one event move together, so it is one outcome, and the status counts settled events. Until a lane '
            'has a settled event its ROI reads pending: legs filled before anything settles are not a record. '
            f'Entries count only when the ask was there: {MIN_SIZE}+ contracts on the book at entry, or {MIN_SIZE}+ '
            f'traded at or through it within {PRINT_WINDOW_MIN} minutes, and never under half the last trade; '
            'the rest are unverified asks, kept on the ledger and left out of the record.</p>')


_esc = lambda x: _html.escape(str(x), quote=True)
_TABLE = re.compile(r"<table([^>]*)>(.*?)</table>", re.S)


def label_cells(page):
    """Name every body cell for its column (data-l), for the phone layout, which stacks each row into
    a card under 760px. sandbox_build.label_cells leaves tables that already have a <thead> alone,
    and every table here has one, so the Culture page labels its own (one header row, no colspans
    except a full-width "No entry yet." row, which is left as it is)."""
    def table(m):
        body = m.group(2)
        heads = [re.sub(r"<[^>]+>", "", x) for x in re.findall(r"<th[^>]*>(.*?)</th>", body.split("</thead>", 1)[0], re.S)]
        if "</thead>" not in body:
            return m.group(0)
        head, rest = body.split("</thead>", 1)

        def row(rm):
            cells = iter(heads)
            return re.sub(r"<td(?![^>]*colspan)([^>]*)>", lambda c: f'<td{c.group(1)} data-l="{_esc(next(cells, ""))}">',
                          rm.group(0))
        return f"<table{m.group(1)}>{head}</thead>" + re.sub(r"<tr>.*?</tr>", row, rest, flags=re.S) + "</table>"
    return _TABLE.sub(table, page)
