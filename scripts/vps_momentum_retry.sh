#!/bin/bash
# vps_momentum_retry.sh — the safety net for the Momentum Kalshi 5 Friday table (2026-12-19).
#
# The weekday trading run (market_daily.sh, edge-market.timer, Mon-Fri 16:10 ET) writes data/momentum_k5_leads.json after each
# Friday check. On Fri 2026-12-11 that run published nothing, there is no weekend run, and the table for the Dec 14 open reached
# the site on Monday evening, after the 9:31 ET buy window. This script gives the table more chances: it is called every hour by
# the server status job (vps_bot_health.sh, edge-health.timer, hourly at :23, every day) inside the shared clone lock, right after
# that job's pull. `momentum_k5.py --retry` does nothing unless the newest check's table is missing from main between 17:00 ET
# on the check day and 9:00 ET on the trade date; then it runs the same replay as the weekday run, and this script commits the
# two momentum files only. The caller pushes. It never fails its caller: every path exits 0, and a missing table is reported
# red by the daily health check (reports/daily/README.md, "Momentum Friday table").
#
# No new timer, no crontab change, no order: the table is a paper feed. It reads the market-data key the weekday run reads
# (~/.alpaca-credentials, market_sources.py); without it momentum_k5.py prints that it has no keys and writes nothing.
set -uo pipefail
PY="${EDGE_CLOSES_PY:-/usr/bin/python3}"
stamp() { date -u +%Y-%m-%dT%H:%M:%SZ; }
FILES="data/momentum_k5_ledger.json data/momentum_k5_leads.json"

momentum_retry() {
  if ! git diff --cached --quiet -- $FILES || ! git diff --quiet -- $FILES; then
    echo "$(stamp) momentum retry: the momentum files already have local changes; leaving them"
    return 0
  fi
  "$PY" momentum_k5.py --retry || echo "$(stamp) momentum retry: the run failed; the next hour retries"
  local f
  for f in $FILES; do
    if [ -f "$f" ] && ! git diff --quiet -- "$f"; then
      if ! "$PY" -c 'import json,sys; json.load(open(sys.argv[1], encoding="utf-8"))' "$f"; then
        echo "$(stamp) momentum retry: ${f} is not valid JSON; restoring it"
        git checkout -q -- $FILES
        return 0
      fi
      git add -- "$f"
    fi
  done
  if git diff --cached --quiet -- $FILES; then
    return 0
  fi
  git commit -q -m "Momentum Friday table retry via vps ($(date -u +%Y-%m-%d\ %H:%MZ))" -- $FILES \
    || { echo "$(stamp) momentum retry: commit failed"; git reset -q -- $FILES; git checkout -q -- $FILES; return 0; }
  echo "$(stamp) momentum retry: committed the table"
  return 0
}

momentum_retry
exit 0
