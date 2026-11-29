# NBA margin YES 6-10 · Nov 29 rules — paper lane, pre-registered 2026-11-28

Status: SANDBOX PAPER ONLY. No order is placed, and the executor and the VPS are untouched. Frozen on 2026-11-28 (Olu's decision, via the
coordinator: "track the 6-10 only YES rule in sandbox"), before the first entry.
- Lane `nba_wm_yes_610`, version `wm-yes-610-nov29`, display name **NBA margin YES 6-10 · Nov 29 rules**.
- Module `nba_wm_yes610.py`, own ledger `data/nba_wm_yes610.json`.
- The same name is used on every page.

## Rule
The Nov 3 (version 3) YES split rule, restricted to the 6-10 bucket:
- **Market:** Kalshi `KXNBAWINMARGIN`, the 6-10 win margin bucket of either team. The 1-5, 11-20 and 21+ buckets are not entered.
- **Entry:** buy YES at the ask, an hour before the tip.
  - The ask must be 10-20c, with a spread of 5c or less.
  - The tracker's ask check must pass: 10+ contracts traded at or through the ask in the hour after the entry.
  - It is a taker buy, with the taker fee.
  - There is no matchup skip.
- **Exit:** half rests at 2x and half at 3x of the ask (cap 98c).
  - Each leg fills only on a print strictly through its target, from the tip on. Maker fee on a filled leg.
  - A leg that does not fill is held to settlement.
- **Engine:** the same fees and fill logic as the version 3 YES paper lane (`data/nba_wm_v3paper.json`). It is `nba_wm_v4.run` with this
  rule: the tracker's rows are the entries, with the bucket filter set to 6-10.

## Record
- Fresh from the 2026-11-29 (ET) slate. No backfill.
- Read at 10 settled entries, judge at 30. Olu decides.
- **Control:** the full version 3 YES paper rule (1-5 + 6-10 pooled) over the same nights. It is labelled as pooled on the page and is
  never the lane.
- Each record on the page shows its date span.

## Where the rule came from (hindsight, NOT counted)
This is a post-hoc split of the version 3 YES paper record, nights 2026-11-08 to 2026-11-27 (its last settled night at the split), by bucket, return on cost after fees:
- **6-10:** +5.3% on 130 entries.
- **1-5:** −12.6% on 136 entries.

The bucket was picked after seeing those results, so they are hindsight. They do not count toward this lane's record, and the fresh nights
from 2026-11-29 on are the only test.
