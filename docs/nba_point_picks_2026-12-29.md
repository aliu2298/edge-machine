# NBA point picks: rules of the training log (locked Dec 29 2026)

A copy of the tracker's RULE.md, plus how the cloud run keeps to it. Paper only: no bets, no lane, no effect on any count or total.

Our pick = the 12-clue model, weights frozen from 2025-26 (model.json). Never refit during the test.
Locked once per game, before scheduled tip, never changed (first run that finds the game inside its window). A game already started is not picked.
Injuries: ESPN's list at lock time (Out / Doubtful = missing). Kalshi's line = the middle of the KXNBATOTAL ladder 10 min before tip, read afterwards.
Score: final total (overtime counts) minus pick; same for Kalshi's line. Average miss, bias, share within 5 / 10 / 15, who was closer.
Also logged: the 3 clues, and whether the total finished 210-250 (paper only).
Read at 50 games, decide at 200: our number is useful only if its average miss is below Kalshi's, or picks 4+ points away from the line are closer more than half the time.
Dec 29's nine picks are PRACTICE (6 were locked after tip) and are kept apart.

## The cloud run
- Code: `nba_point_picks.py`. The model part is track.py's own code. It gave the same unrounded pick and clues on all 329 past games with 10+ games a
  side, the same Kalshi line on a sample of 25, and the same six picks for Dec 30 when both ran together. `track_py_picks.json` holds track.py's own picks on
  those 329 games, and `test_nba_point_picks.py` checks them on every run.
- Lock: the first run inside the last 100 minutes before the tip (runs are asked for at about 90 and 75 minutes), never in the last 5.
- A game that tips off with no pick is recorded as missed. It is never picked afterwards.
- Carried over: the three picks locked Dec 29 at 8:13 PM CT.
