# Pre-registration: five NBA lanes to Production, one back to the Sandbox (2026-12-21)

Olu's decisions in the NBA review of 2026-12-21, written before any live bet. Each lane is its own pair with its own feed and a fresh live record; the paper rows stay on the NBA page as the paper record. Olu was told the samples are tiny and answered that he is aware.

| Pair | Name | Paper at the move | Honest figure |
|---|---|---|---|
| `nba_qlines_v2_2H_over_value\|nba_2h` | 2H over · filtered · value | 23 won of 28, +8.8% | +10.6% on 28, 14 nights |
| `nba_qlines_v2_2H_under_value\|nba_2hu` | 2H under · filtered · value | 7 won of 7, +21.5% | +22.2% on 7 |
| `nba_qlines_v2_2H_under_cushion\|nba_2hu` | 2H under · filtered · cushion | 6 won of 6, +21.4% | +21.9% on 6 |
| `qlines_fade_qlines_4Q_over\|nba_4qu` | Fade · 4Q over · filtered | 3 won of 8, +24.8% | +48.7% on 8 |
| `qlines_fade_nba_qlines_v2_1Q_over_value\|nba_1qu` | Fade · 1Q over · filtered · value | 2 won of 7, +24.0% | +19.9% on 7 |

**Rules.** The paper rules, unchanged (docs/nba_qlines_2026-11-23.md and the Nov 25 and Dec 3 addenda): the ask read about 30 minutes before the tip, spread 5c or less, taker fee, held to settlement. The two fades buy the NO of the rung their over rule would buy.

**Stake.** The default small trial stake on every lane. No larger size without a new decision.

**Start.** Listed from 2026-12-21 12:00 UTC. The follower must be told to accept each pair, must learn the two new bet kinds (`nba_4q_under`, `nba_1q_under`), and its switch is Olu's own click, all through the server-side session. A lane is not betting until the follower health report lists its feed and the first order appears.

**Gate.** Every honest return is positive. Every lane fails the evidence test (30+ bets, 10+ outcomes, halves, score); Olu waived it for each on 2026-12-21 (records in `data/promotion_gate.json`). Nothing waives the positive return.

**Disclosure (also on the pages).**
- The 2H under cushion and value lanes are Charlotte games only, and they mostly buy the same contract as 2H under · filtered (6 of 6 and 5 of 7 paper bets). Three lanes on one contract is three times the stake on one result, not three results.
- The two fades buy cheap NOs: they lose more often than they win, and one bet either way changes the sign of the record.
- Books are thin; the paper price can be better than what fills.

**Read.** Each lane: live review at 10 settled live bets; decide at 30. Pull back to the Sandbox if the honest live figure is negative at 30, or on Olu's call earlier.

**Back to the Sandbox.** NBA 1H under · every game (`qlines_1H_under_blind|nba_1h`), in Production from Dec 13: the follower never read its feed, so it has no live bet; its paper record from Dec 13 was 37 won of 51, -3.2% after fees. Ended 2026-12-21; the every-game control keeps logging on paper.
