# Pre-registration: NBA Spotter · fade · minutes up (2026-12-25)

Lane id `spotter_fade_minup`, control `spotter_fade_minup_control`. Paper only. **A new version of the retired NBA Spotter · fade
(`spotter_fade`).** Written and committed before its first pick.

**Rule**
- Market: points+rebounds+assists only (KXNBAPRA). Buy NO at the real NO ask, hold to settlement, with the taker fee.
- The frozen Spotter model, unchanged, no refit. Its chance is 5 or more points below the YES ask.
- The fade board's screens: YES ask 5c to 60c, NO ask 90c or less, spread 5c or less, the injury report's Out list, one read per game
  80 to 35 minutes before the tip.
- **Filter:** the player's mean minutes over his last 5 games played, less his mean minutes over all his games this season (those 5
  included), is **more than 2.0**. Exactly 2.0 is out. Box scores from before tonight only. He needs at least 6 games.
- One rung a player a night, the one with the largest gap. No game cap and no night cap (the research averaged about 6 a night).

**Control (inside the row):** the same fade (same market, gap, screens, one rung a player, no caps) on every player whose minutes
difference is 2.0 or less. A player with fewer than 6 games has a difference of zero by arithmetic (5 or fewer) and falls here, as in the
research. This is the real comparison, not a random rung.

**Start:** the first board night after the merge, 2026-12-26 (ET). No backfill; nothing before it counts.

**Read:** check at 30 settled, decide at 100. Keep only if above zero after fees and 2+ points a contract over the control. "Over the
control" is the Spotter boards' existing measure: mean profit a contract, lane less control, on the nights both have settled picks,
averaged by night.

**Disclosure: not proven, and none of this counts in the lane's record.** The filter was chosen by looking back through dozens of slices.
Prices one hour before the tip, Nov 7 to 16 and Nov 17 to Dec 23:

| | Bets | Won–lost | After fees |
|---|---|---|---|
| Minutes up more than 2.0 | 215 | 132–83 | +8.5% (t 1.48 by night) |
| · Nov 7 to 16 | 32 | | +16.3% |
| · Nov 17 to Dec 23 | 183 | | +7.1% |
| Without the minutes jump (the control) | 689 | 386–303 | −0.2% |

- Not steady at nearby settings: a jump of 1+ gave +3.0%, 1.5+ gave +7.2%, 3+ gave +4.8%.
- One difference from live: the research took "out" as did not appear, not the injury report.

**Same day:** NBA Spotter · hold (`spotter_hold`) retires. It did not pass its 200-pick read. No new pick, nor its blind control's, from the
2026-12-26 board night; open picks still settle and the record stays.
