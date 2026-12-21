# NBA margin NO · first hour 85% · Nov 30 rules: pre-registration (Nov 29 2026)

Written BEFORE the first slate (the night of 2026-11-30, ET). Sandbox **PAPER** only. There is no feed, no Production entry and no VPS
or config change, so the follower never reads this lane. Lane id `nba_wm_no85_1h`; page anchor `nba.html#wm-no85-1h-row`. The rule
does not change after the first slate.

Source: the research at `~/edge-research/nba_wm_revival_2026-11-29/` (README, key_table.csv, a5_early.txt). Its verdict was that no
win margin rule clears the bar. This is its one **WATCH** row, run forward as paper.

## Rule
- **Market:** Kalshi NBA win margin buckets (KXNBAWINMARGIN), the same markets as the other win margin lanes.
- **Entry:** every bucket whose YES bid one hour before the scheduled tip is 5c or more, with a bid-ask gap of 5c or less.
  - These are the NO fade replay's own entry read and ask check. The pregame NO price is P = 1 − YES bid; P must be 10-95c and the YES spread 5c or less.
  - The ask check needs 10+ contracts traded at or through P within the hour after the read, and P not under half the last trade.
  - Rest a post-only NO bid at 85% of P, rounded to the cent.
- **Window:** the bid is live from the scheduled tip to 60 minutes after it, then cancelled. This is clock time only, with no read of the game state.
- **Fills:** on trade prints only, using the NO fade replay's version 2 convention.
  - A fill needs a print strictly under the bid, with 10+ contracts printing under it within an hour.
  - A bid that would already cross at the tip is no entry.
- **Exit:** held to settlement. NO pays 1 when the bucket misses. The maker fee is charged on the buy.
- **Size:** equal stake per fill. At most two fills a game: the first two by fill time, with ties broken by ticker.
- **Built as a filter** on `nba_wm_nofade.py`'s replay. Depth 0.85 is already one of its bids, and every fill carries its time, so there is no new engine and no new ledger.
- **Second column, not the rule:** the same fills sold back at the pregame price (the replay's strict sell).

## Blind set, shown beside it
The same 85% bid with no time limit, held to settlement, counting every fill (no cap), on the same games. The research measured it at −2.4% since Nov 8.

## Read and stop rules (shown on the page)
- **Review** at 10 games with a fill; **decide** at 30.
- **Stop** at 30 games with a fill if the return is at or below 0%, or below the blind set.
- **Stop** if fills fall under 0.25 a game, counted over the games read, once 30 games have been read.
- **Stop** if fewer than 76% of fills win at 50 fills. The break-even rate is about 75%.
- **Promote** only at z ≥ 2 (clustered by night) on the new games alone, and above the blind set.
- The return is the mean per-fill return after fees (equal stake). z is clustered by night once 3 nights exist. A game counts as won when the sum of its fills' returns is above zero.

## Research numbers (not counted)
- **Before Nov 8:** +13.8% on 97 games (z +5.4, 239 fills).
- **Held out, Nov 8-27:** +10.7% on 63 games, z +1.9 (96 fills).
- **Clean, Nov 19-27:** +7.2% on 24 games, z +0.8 (29 fills).
- **Blind set** (85%, any fill time, held), Nov 8-27: −2.4% (414 fills, 136 games).
- **The repo's NO fade ledger, replayed through this exact filter** (two-fill cap) on Nov 8-27:
  - +11.2% held, z +1.8, 47 games with a fill, 67 fills.
  - 82% of fills won, and there were about 0.47 fills per game read.
  - The any-time blind set was −1.0% on the same games.

## Caveats (disclosed)
- The 85% depth was picked after seeing Nov 8-18. About 20 rule variants were read on the day; one z near 2 among them is about what luck gives.
- Only Nov 19-27 is fully clean, and that slice is z +0.8 on 24 games.
- The return has been shrinking: +13.5%, +14.7%, +12.2%, +7.2% by period.
- Chances are drying up: 2.0 fills a game in late October, about 0.4 in the week before.
- The tip is the scheduled tip. Real tips run about 10 minutes later, so the 60-minute window ends late in the second quarter.
- Status: **WATCH**. This is a fresh forward record from 2026-11-30; nothing earlier counts.
