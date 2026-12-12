# Pre-registration: NBA 1H under · every game · from Dec 13 (Production, 2026-12-12)

Pair `qlines_1H_under_blind|nba_1h`, name **"NBA 1H under · every game · from Dec 13"**. Written and committed before the first live bet. Olu's decision, 2026-12-12: send the every-game 1H under to a Production build at the default small trial stake. This is a new Production pair, apart from the 2H over pair pulled on 2026-12-06 (`qlines_2H_over_blind|nba_2h`, still refused by name, Retired line unchanged).

**Rule (the paper lane `qlines_1H_under_blind`, unchanged).**
- **Games:** every NBA game. No team filter.
- **Bet:** the NO that the first half goes UNDER 119.5 points on Kalshi (`KXNBA1HTOTAL-…`). If 119.5 is not listed, the nearest harder rung 1 to 3 points away.
- **Entry:** the ask read about 30 minutes before the tip, taker fee, spread of 5c or less (the gate the paper lane already uses).
- **Exit:** held to settlement. No resting sell.
- **Stake:** the $1 trial, the default small stake. No larger size without a new decision after the review below.

**Start.** The feed is listed from the first slate on or after 2026-12-13 12:00 UTC (`GO_LIVE`). The follower switch is Olu's own click, set through the server-side session. The live record starts fresh at the first live bet; paper entries before it are history on the NBA page, never Production record.

**Gate (promotion_gate.py, honest-v1, buy and hold).** Honest return +14.8% on 106 bets over 17 nights; halves +18.3% and +10.1%; +12.1% without its best night; t 2.32. All five evidence checks true. 2 of the 108 paper entries are refused by trade prints. No waiver. Recorded in `data/promotion_gate.json`.

**Disclosure (also on the lane's page text).**
- Three weeks of paper data (Nov 23 to Dec 11).
- The weekly return has faded: +18%, +15%, then +9%.
- Thin books: in about half the games nothing traded between 30 minutes before the entry and the tip, so the paper ask can be better than what fills. This is why the stake stays small.
- The lane was chosen as the strongest every-game control in the Club 90 set, so some fall-back is expected.

**Read.** Live review at 10 settled live bets; decide at 30. Keep only if positive after fees on the follower's own fills. Pull back to the Sandbox if the honest live figure is negative at 30, or on Olu's call earlier.

**Not touched.** The 1Q under · control (t 1.29, did not pass) and every other lane stay as they are. The filtered 1H rows that use this lane as their control keep that comparison.
