# Momentum rotation: pre-registration (Nov 28 2026)

Two paper rules on the current S&P 500. They place nothing. Written and committed before the first check; the rule, the costs
and the review below are frozen, and a change is a new version with a fresh record. Code: `momentum_rot.py`
(`momrot-v1`), page: the Trading page's Momentum rotation section.

## Where it comes from

The research note of Nov 25 2026 (`~/edge-research/momentum_rotation_2026-11/`). Its verdict was that no variant beat SPY on risk
after costs with the index as it was each day, that the lead came from a few 2025-26 names, and that the 30-day version was the
weakest everywhere. Olu asked for a forward paper test of the 30-day and the 90-day versions anyway. Nothing here changes the
note's verdict; this is the out-of-sample read it called for.

## The rule (both variants)

- **Universe:** the current S&P 500 members (`data/sp500.json` as it stands at each Friday close, stored with the record),
  plain shares, Alpaca daily bars adjusted for splits and dividends. SPY is the benchmark and is never bought.
- **Eligible:** up over each of the last 756, 252, 126, 63, 21 and 5 trading days, from closes up to the check day only.
  A name without 756 closes of history is not eligible.
- **Check:** every Friday close; the Thursday close when the Friday is a market holiday (2026-12-25, 2027-01-01, 2027-03-26,
  2027-06-18, 2027-12-24). First check: **Friday 2026-12-04**. The first fills are at the Monday open, 2026-12-07.
- **Exit:** a holding whose N-day return is 0 or below (or has no price) is sold at the next open.
- **Fill:** the empty slots take the eligible names, not already held, with the highest 63-day return (ties by symbol); cash if
  there are too few. Fills are at the next trading day's open.
- **Costs and size:** 10 bp a side. Equal-weight slots: a slot is the portfolio's value at that open divided by the slot count.
  Cash earns nothing. A holding with no bar for five trading days is sold at its last close.

| Variant | Exit window N | Holdings |
|---|---|---|
| `momentum_rot_30` | 21 trading days | 3 |
| `momentum_rot_90` | 63 trading days | 5 |

Ranking uses the 63-day return in both, as in the research engine; for the 90-day variant that is its own N. (The request said
"highest N-day return"; the 30-day backtest figures quoted below were produced ranking by 63 days, so the paper rule matches
them.)

## Benchmarks

- **SPY:** bought at the first fill open with the same 10 bp and held.
- **Random shadow:** the same slot count, the same exit rule and the same eligible set, filling random eligible names. The draw is
  `random.Random("momrot-v1|<variant>|<check date>")` over the sorted candidates, so a replay gives the same book.

## The record

A deterministic replay: each run refetches adjusted bars and replays everything from the first check, so a later dividend
adjustment cannot drift an old entry. Only the universe snapshots are stored. Metrics: return after costs, maximum drawdown, and
Sharpe (daily returns, annualised by the square root of 252; shown once there are 20 days). A closed trade is a sale.

## Backtest reference (NOT part of the record)

Research note, point-in-time S&P 500, 2016 to 2026-11-24, Friday check, next-open fills, 10 bp a side:

| Variant | A year | Max drawdown | Sharpe |
|---|---|---|---|
| 30-day, 3 holdings | 6.7% | -51% | 0.37 |
| 90-day, 5 holdings | 22.5% | -44% | 0.82 |
| SPY held | 14.2% | -34% | 0.84 |

The page shows these beside the record, labelled as not part of it. A replay of this code on the research's data and
membership gave 7.7% / -51% / 0.40 and 22.9% / -44% / 0.82 for the same two rules, within about a point of those figures (the
research also blanks recycled tickers, which this code does not need for a forward record).

## Review

At **10 closed trades or 12 months from 2026-12-04, whichever comes first**. The rule passes only if its Sharpe beats **both** SPY
and its random shadow over the same days; otherwise it stays paper or retires. Nothing goes live without Olu's OK. No other
metric, window or variant is read for the verdict.

## Honest limits

- One year of a momentum rule is mostly a read on the market regime. A pass would still need a longer record before any live use.
- The research found the lead came from a handful of trades, so ten closed trades may be decided by one or two names.
- The universe is today's members, so the record carries no survivor bias going forward, but the backtest reference does not
  compare like for like with a record that holds members only from the day it starts.
