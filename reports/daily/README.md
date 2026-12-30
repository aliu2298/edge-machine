# Daily health reports

The twice-daily cloud health check (7:30 AM and 7:30 PM Central) writes one file here per run and
emails the same text to Olu. The Sandbox page's "Daily health" card is built from the newest file.

## File name

`YYYY-MM-DD-am.md` for the morning run and `YYYY-MM-DD-pm.md` for the evening run, dated in Central time.
One file per run; a rerun of the same slot replaces its file.

## Format

```
All green
Checked 2026-10-31 07:30 CT
- green · Trading engine · running, LIVE, cycle 41210, last beat 40 s ago
- amber · Sandbox Tracker · last run 4.6 h ago (expected every 3 h)
- red · Chaos replay · failed on its last run
```

1. **Line 1, the verdict:** exactly `All green`, or `N red, N amber` (for example `1 red, 2 amber`, or
   `0 red, 1 amber`).
2. **Line 2:** `Checked YYYY-MM-DD HH:MM CT`.
3. **Every later line is one component:** `- <green|amber|red> · <component> · <detail>`, all lower case for
   the status and separated by ` · `. One line per component, reds first, then ambers, then greens.

Nothing else goes in the file. The card shows line 1, the time, and every red and amber line.

## Production feed builds

`data/feed_gap.json` (written by the Feeds heartbeat, status only) says whether the Production feed went more
than 2 hours without a build in the last 24. The health check reports it as `- green|amber · Production feed
builds · ...`: amber when its `status` is `amber`, with the gap in hours; a `checked` time over 6 hours old is
amber too (the heartbeat itself stopped).

## Momentum Friday table

The Momentum Kalshi 5 lane trades at the Monday open (9:31 ET) from `data/momentum_k5_leads.json`, the table written after
each Friday check. Every run of the health check runs `python3 momentum_k5.py --status` and copies its one printed line into the
report as it is: `- green|red · Momentum Friday table · ...`.

- **red** when the newest check's table is not on main by 18:00 ET on the check day (the weekday run writes it at about 16:15
  ET). The detail names the check, the table main still holds and the open that needs it. While it is red the server retries
  every hour until 9:00 ET on the trade date (`scripts/vps_momentum_retry.sh`), so a red Friday-evening or weekend line is
  "needs" only if it is still red on the next run. The health check never writes the table itself: it has no market-data key.
- **green** otherwise, including the hours between the close and 18:00 ET.

The line is status only: a date, never an amount or a name from the table.

## NBA quarter lines settlement

Every run of the health check runs `python3 nba_qlines.py --status` and copies its one printed line into the report as it is:
`- green|amber · NBA quarter lines settlement · ...`. Amber means a pick's settlement could not be read on the last pass. That pick
stays open and is retried on every pass; the other picks and the Production feeds carry on. It goes under "needs" only when the
same failure is still there on the next report.

## NBA point picks

Every run of the health check runs `python3 nba_point_picks.py --status` and copies its one printed line into the report as it is:
`- green|amber|red · NBA point picks · ...`. Red means the latest day with games locked no pick before a tip; amber means some games
were missed. The workflow itself also ends red on such a day, so the GitHub workflows line shows it too. A missed game stays missed:
never add a pick by hand.

## Server watch

`data/bot_health.json` carries a `security` block from a watch that runs on the server every 10 minutes. It compares the
login key, the scheduled jobs, the service files, the login users and the source of each login with an accepted baseline.
The health check reports it as one line, `- green|amber|red · Server watch · ...`:

- `status` `green`: green, "no change since the accepted baseline".
- `status` `red`: **red**, with the block's `reasons` as the detail (for example `login key changed; new login source`).
  It stays red until the change is reviewed and accepted on the server, so a red here is never "in progress elsewhere"
  and is never fixed by the health check: it goes under "needs" in the Fixes section.
- `status` `unknown` (`server watch not set up`): amber.

The block holds a status and a fixed set of reasons only. A report never adds an address, a file name or an account name
to this line; the detail stays on the server.

## What a report must never carry

edge-machine is a public repository. A report carries **status only**:

- **No money amounts.** No balances, P&L, fees, positions or loss figures, and no `$` anywhere. Say a
  balance is `OK` or `LOW` and P&L is `up`, `down` or `flat`, as `data/bot_health.json` does.
- **No secrets or identifiers.** No keys, tokens, account ids or order ids.

`test_bot_health.py` fails on any file here with a `$` amount or a key-like string, so a report that breaks
this rule turns the tests red until it is fixed.

## The engine's part: data/bot_health.json

edge-vps publishes `data/bot_health.json` every hour at :23 (`edge-health.timer`, `scripts/vps_bot_health.sh`,
`bot_health.py`). It holds status only:

- the engine's state, LIVE or dry, its cycle and last beat
- orders in the last 24 h by venue
- open errors (scope and short text, numbers removed), the count cleared since, and warning counts by type
- each feed's age and lead counts
- whether the daily loss cap is blocking orders (yes or no)
- each venue's balance as `OK` or `LOW`, from the engine's own day-start read. The threshold is set on the
  server only (`BOT_HEALTH_LOW_USD`, $50 by default) and is never published.
- the sign of today's and yesterday's P&L
- disk use, free memory, the newest backup's age, each scheduled job's last result, and `published_at`
- `security`: the server watch's status (`green`, `red` or `unknown`), its fixed reasons and the age of its last check

A `published_at` more than about 2 hours old means the publisher itself has stopped: report that as red.
