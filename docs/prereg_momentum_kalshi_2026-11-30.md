# Momentum 30-day · Kalshi 5 · Nov 30 rules: pre-registration (Nov 30 2026)

Lane id `momentum_k5`, version `momk5-v1`. Written and committed before the first check. The rule, the costs and the review
below are frozen; a change is a new version with a fresh record.

It is the 30-day rule of `docs/prereg_momentum_rotation_2026-11-28.md` (`momentum_rot.py`, `momrot-v1`) with exactly three
changes, by Olu's decision of Nov 30 2026:

| | `momentum_rot_30` (Dec 4 rules) | `momentum_k5` (Nov 30 rules) |
|---|---|---|
| Holdings | 3 | **5** |
| Universe | current S&P 500 members | current S&P 500 members **that have an active stock perp on Kalshi at the check** |
| Size | paper, equal-weight slots | paper twin as before; live slots of **$10** |

The two Dec 4 paper rules keep running unchanged, as comparisons.

## The rule

- **Universe:** the current S&P 500 members (`data/sp500.json` at each check) whose Kalshi stock perp is listed with status
  `active` and asset class `Equities` at the check (`GET /trade-api/v2/margin/markets`, public). `BRK.B` maps to Kalshi's
  `BRK-B`. The list read at each check is stored with the record. SPY is the benchmark and is never bought.
- **Eligible:** up over each of the last 756, 252, 126, 63, 21 and 5 trading days, from the STOCK's closes up to the check day
  only (adjusted daily bars, as in `momrot-v1`). A name without 756 closes is not eligible.
- **Check:** every Friday close; the Thursday close when the Friday is a market holiday (2026-12-25, 2027-01-01, 2027-03-26,
  2027-06-18, 2027-12-24). First check: **Friday 2026-12-04**. First trades at the Monday open, 2026-12-07.
- **Exit:** a holding whose 21-day return is 0 or below (or has no price) is sold at the next trading day's open.
- **Fill:** the empty slots take the eligible names, not already held, with the highest 63-day return (ties by symbol); cash
  if there are too few.

Every signal is read on the stock, never on the perp.

## Two records, shown in one lane row

**Paper twin (the rule with ideal fills).** The same replay as `momrot-v1`: the stock's next open, 10 bp a side, five
equal-weight slots, dividend-adjusted bars. It never skips a name. The verdict is read on this record.

**Live record (what was really bought).** The lane's own fills on Kalshi stock perps, after fees and funding payments, as a
percentage of the money put in. It differs from the twin by: the fill price against the stock's open, fees, funding, no
ordinary dividends on a perp, part-filled slots, and any name it had to skip. Live minus twin is the cost of trading it for
real. The page shows percentages only.

## Live execution (frozen with the rule)

- **Long only. No leverage.** A slot's whole cost is held as cash in the account; the lane never sells what it does not hold.
- **Size:** the largest count that costs at most $10 at the ask, in steps of the market's minimum quantity (one contract is
  0.02 of a share; a market takes either hundredths of a contract or whole contracts only). If the minimum does not fit in
  $10, the name is skipped, the skip is logged, and the next eligible name by 63-day return takes the slot.
- **Buy:** one limit order per slot per check, immediate-or-cancel, at the ask plus at most **0.5%**. From 9:31 ET on the
  trade day the lane reads the perp; it sends the order at the first read where the spread is at most 0.6% of the mid and
  the ask is within 1% of Kalshi's reference price for the stock. If no read passes by 9:35 ET, nothing is sent. No market
  orders. An unfilled or part-filled slot stays as it is until the next check.
- **Sell:** the same window and checks, a reduce-only limit at the bid minus at most 0.5%, for the lane's own quantity only.
  A sell that does not fill is tried again at the next trading day's open, until it does.
- **Total exposure:** at most $50 plus a 5% buffer.
- **Stops:** the follower's halt file, dry run and daily loss cap apply. The switch is off by default.

**Amendment 2026-12-19 (a missed table, execution only; in force from 2026-12-19, first possible use Mon 2026-12-21).** When the lane was live in its window on the trade date and never
had that check's table (the table it held was stale or missing), that check's buys run once, in the 9:31 to 9:35 ET window of
the next weekday, with every guard above unchanged. Never more than one day late; otherwise buys stay on the trade date only.
The paper twin still books the trade date's open, so a late buy shows as live minus twin. Cause: the Dec 11 check's table
reached the site after the Dec 14 window, and nothing was bought for that check. The rule, the universe, the record and the
version (`momk5-v1`) are unchanged.

The three order guards (0.5%, 0.6%, 1%) are execution settings, not selection. They were checked on Nov 30 2026, before
this document was merged, against one-minute snapshots of every stock perp on ten trading days (Nov 16 to Nov 27):

| Minute | Median spread | 90th percentile | Reads passing the guards |
|---|---|---|---|
| 9:30 | 0.32% | 3.06% | 73% |
| 9:31 to 9:35 | 0.07% to 0.09% | 0.23% to 1.00% | 87% to 97% |
| 9:36 to 9:40 | 0.06% to 0.08% | 0.15% to 0.48% | 90% to 98% |

98% of stock-days had a passing read between 9:31 and 9:35. The guards stand as written; a later change is a new version.

Costs read the same day, for reference: fees are 0.12% of the amount traded when taking and 0.02% when resting. Funding is
paid once a day at 4:00 pm ET; on eight stocks over 25 days, three payments in four were exactly zero and the average was
+0.002% a day paid by the long side.

## Other positions in the same account

The lane trades in the account's primary subaccount (number 0). Positions held in other subaccounts are separate
positions on the exchange and are never read, counted or traded by the lane. Within the primary subaccount:

- The lane keeps its own quantity for each perp. Its record counts only that quantity.
- A perp already held long may still be bought: the lane's quantity sits on top.
- A perp held short is skipped; the next eligible name takes the slot.
- A sell is never larger than the lane's own quantity, and never larger than the account's long position at that moment.
- If the account's position is not what it was at the lane's first buy plus the lane's own quantity, the name is flagged
  "position changed outside the lane". The lane carries on with its other names.
- The lane never closes, reduces or flips a position it did not open.

## Benchmarks

- **SPY:** bought at the first fill open with 10 bp and held.
- **Random shadow:** five slots, the same exit rule and the same eligible set, filling random eligible names. The draw is
  `random.Random("momk5-v1|<check date>")` over the sorted candidates.

## Review

At **10 closed trades or 12 months from 2026-12-04, whichever comes first**, on the paper twin: it passes only if its Sharpe
beats **both** SPY and its random shadow over the same days. The live record is read beside it for cost only. No other
metric, window or variant is read for the verdict.

## Replay reference (NOT part of the record)

Run on Nov 30 2026 on the research prices of the Nov 25 note (Yahoo adjusted, S&P members as they were each day), Friday
checks from January 2024 to 2026-11-24, 10 bp a side, five slots. The Kalshi list used is the one saved on Nov 6 2026 (84 S&P
names with prices; BRK-B missing).

| | A year | Max drawdown | Sharpe |
|---|---|---|---|
| Kalshi-only top 5 | +24.6% | -28% | 0.91 |
| Full S&P top 5 | +23.0% | -33% | 0.76 |
| SPY held | +16.9% | -19% | 1.05 |

- The Kalshi-only top 5 shares 1.4 of 5 names with the full-S&P top 5 on average. They are different books.
- The ranked rule beat 86% of 200 random books drawn from the same eligible names.
- By year the Kalshi-only rule made +14%, 0% and +66%.
- On the Nov 30 2026 list, 93 S&P names have an active stock perp. Six of them (whole-contract markets priced over $10 a
  contract) cannot fit a $10 slot and seven fit one contract only.

## Honest limits

- The earlier pre-registration said nothing goes live before its review. Olu chose to trade this version live at $10 a slot
  now, as a trial of execution. That is their decision; it is not a finding that the rule has an edge.
- The Nov 25 research rated the 30-day exit the weakest variant, and neither replay above beats SPY on Sharpe.
- The Kalshi list is the names Kalshi chose to list in November 2026. The replay figures carry that hindsight; the forward
  record does not.
- A perp pays no ordinary dividend, so the live record will trail the dividend-adjusted twin by about the dividend yield.
- Ten closed trades may be decided by one or two names.
