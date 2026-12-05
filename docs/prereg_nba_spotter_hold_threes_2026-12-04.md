# Pre-registration: NBA Spotter · hold · threes · gap under 10 (2026-12-04)

Lane id `spotter_hold_threes`, blind control `spotter_hold_threes_blind`. Paper only. A new lane: the parent `spotter_hold` is unchanged
and runs on to its 200-pick read. Written and committed before the first pick.

**Unchanged from `spotter_hold`:** the frozen model (fitted once on Oct 20 to Nov 6 2026, no refit), the universe screens, the read time
(80 to 35 minutes before the tip), the injury Out list, and the honest fill and fee rules.

**The pick:**
- Made-threes rungs only (KXNBA3PT).
- The model's chance minus the ask is 5 points or more AND under 10 points.
- Ask 5c to 60c, spread 5c or less, as the parent.
- Ranked by that gap, largest first. Up to 8 a night, 4 a game, one rung a player a night. Picks are never replaced.
- Bought at the YES ask, held to settlement, taker fee.

**Blind control (inside the row):** for each pick, one random made-threes rung from the same game within 3c of the pick's ask, never the
pick's player, seeded by the pick (the parent's method, restricted to threes).

**Start:** the first board night after the merge, 2026-12-05 (ET). No backfill; nothing before it counts.

**Read:** at 10 settled; decide at 30. Keep only if the return after fees is above zero AND it beats its blind control by 2 or more points
a contract. t by night is reported.

**Disclosure: how the filter was chosen.** The filter was chosen by looking back at the parent's 110 graded picks (Nov 18 to Dec 3):
- By stat: threes 51 picks, +25.7%; rebounds 50 picks, +3.6%.
- By gap: a gap of 10+ points was 28 picks, 39% hit, −8.9%.
- The in-sample subset (threes, gap under 10) went 25–16, +37.4%, t 1.47 over 14 nights.

Those picks are the reason the lane exists. They do not count in its record. A pick may also appear on the parent board the same night;
that is expected.
