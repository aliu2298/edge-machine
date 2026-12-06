# Cool step, daily lows · resting bid: pre-registration (2026-12-06)

Sandbox paper. No order is placed; public Kalshi reads only. A new version made from "Warm lean, daily lows" (climate_lanes `l1`), which is retired on 2026-12-06 together with "Cold lean, daily highs" (`c1v2`): both buy No at 90 to 99 cents and cannot reach the 10% bar (lanes +0.8% and +1.4%).

## Rule (frozen before the first entry)
- **Read:** 10:00 pm ET the day before, on each city's next-day LOW ladder with all six brackets quoted (the 21 daily-low cities of the weather study; the same window as climate_lanes.py).
- **Target:** the favourite is the highest mid; the target is the bracket ONE COOLER than the favourite. None when the favourite is the coolest bracket.
- **Bet:** rest a paper YES bid at the quoted YES bid (join the bid, no improvement). Hold to settlement. One bet per city-day. A bracket with no YES bid is skipped (nothing to join).
- **Fill (honest, trades not quotes):** the bid counts as filled only if, after the log time and before the market closes, a trade prints BELOW our price, or trades AT our price total more than the depth that was resting at that bid when logged. Unfilled bids are recorded and not counted. Fees per fillsim honest-v1: a resting fill pays no fee.
- **Control (inside the lane's row):** the same bracket bought YES at the 10 pm ask (taker, the fillsim taker fee), every city-day.
- **Recorded per row:** fill time, favourite mid, spread, depth at the bid; the fill rate is shown beside the record.
- **Bar and reads:** 10% or more return on filled bets. First look at 10 settled fills, main read at 100 settled fills. Fresh record from the first night; nothing is backfilled.

## Evidence (in-sample, NOT counted in the record)
411 settled low city-days, Nov 15 to Dec 4 2026: the one-cooler bracket won 115 and lost 296 (the one-warmer bracket only 64 and 263). Yes at the ask: -0.2%. Yes at the bid if every bid filled (the best case, not achievable): +43.9%. The lane exists to measure what real fills give.
