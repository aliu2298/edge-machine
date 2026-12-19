#!/usr/bin/env python3
"""The missed-Friday case for the Momentum Kalshi 5 table (2026-12-19). On Fri 2026-12-11 the weekday run published nothing, the
site still held the Dec 4 table on Monday morning, and the follower refused it as stale. Checks, offline (no network, no keys):
which check is due when, the health line and its red time, the retry window (Friday 17:00 ET to the trade date's 9:00 ET), that
`--retry` runs nothing outside it, and that scripts/vps_momentum_retry.sh commits the two momentum files only, and only then."""
import datetime as dt
import json
import os
import subprocess
import sys
import tempfile

import momentum_k5 as K

ROOT = os.path.dirname(os.path.abspath(__file__))
FAILS = []


def ok(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def utc(s):
    return dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc)


def feed(tmp, check):
    path = os.path.join(tmp, f"leads-{check}.json")
    with open(path, "w") as f:
        json.dump({"lane": K.LANE, "version": K.VERSION, "check": check, "updated_at": "x", "names": []}, f)
    return path


print("the check that is due")
ok(K.latest_check(utc("2026-12-11T20:30")) == "2026-12-04", "Fri Dec 11 15:30 ET, before the close: still the Dec 4 check")
ok(K.latest_check(utc("2026-12-11T21:05")) == "2026-12-11", "Fri Dec 11 16:05 ET, after the close: the Dec 11 check")
ok(K.latest_check(utc("2026-12-13T18:00")) == "2026-12-11", "Sunday: the Friday before")
ok(K.latest_check(utc("2026-12-14T14:00")) == "2026-12-11", "Monday morning: the Friday before")
ok(K.latest_check(utc("2026-12-24T22:00")) == "2026-12-24", "the Thursday before the Christmas Friday is the check")
ok(K.latest_check(utc("2026-12-26T12:00")) == "2026-12-24", "and the holiday Friday is not")
ok(K.latest_check(utc("2026-12-03T12:00")) is None, "nothing before the first check")
ok(K.latest_check(utc("2026-12-04T22:00")) == K.START_CHECK, "the first check itself")

with tempfile.TemporaryDirectory() as tmp:
    old = feed(tmp, "2026-12-04")                                      # what the site held all weekend
    print("the Dec 11 weekend, replayed against the table the site held")
    s = K.table_status(utc("2026-12-11T21:30"), old)                   # 16:30 ET: the weekday run should be pushing now
    ok(s["missing"] and not s["retry"] and s["level"] == "green", "16:30 ET: missing, not yet retried, not yet red")
    s = K.table_status(utc("2026-12-11T22:23"), old)                   # 17:23 ET: the first hourly retry
    ok(s["retry"] and s["level"] == "green", "17:23 ET: the hourly retry is on")
    s = K.table_status(utc("2026-12-11T23:30"), old)                   # 18:30 ET: past the due time
    ok(s["retry"] and s["level"] == "red", "18:30 ET: red, and the retry still on")
    ok("2026-12-11" in s["line"] and "2026-12-04" in s["line"] and "2026-12-14" in s["line"],
       "the red line names the check, the stale table and the open that needs it")
    ok("$" not in s["line"], "the line carries no amount")
    s = K.table_status(utc("2026-12-12T02:30"), old)                   # the 8:30 PM CT health check
    ok(s["level"] == "red", "the Friday 8:30 PM CT health check reports it red")
    s = K.table_status(utc("2026-12-13T15:23"), old)
    ok(s["retry"] and s["level"] == "red", "Sunday: still retried, still red")
    s = K.table_status(utc("2026-12-14T13:55"), old)                   # 8:55 ET Monday
    ok(s["retry"], "Monday 8:55 ET: the last retries")
    s = K.table_status(utc("2026-12-14T14:05"), old)                   # 9:05 ET Monday
    ok(not s["retry"] and s["level"] == "red", "Monday 9:05 ET: no more retries, still red")

    print("a table that is on time")
    new = feed(tmp, "2026-12-11")
    s = K.table_status(utc("2026-12-12T02:30"), new)
    ok(not s["missing"] and not s["retry"] and s["level"] == "green", "the Dec 11 table published: green, no retry")
    s = K.table_status(utc("2026-12-12T02:30"), os.path.join(tmp, "none.json"))
    ok(s["missing"] and s["level"] == "red", "no table file at all: red")

    print("the command line")
    calls = []
    real_main, real_feed = K.main, K.FEED
    K.main = lambda now=None: calls.append(now) or 0
    try:
        K.FEED = new
        ok(K.cli(["--retry"], utc("2026-12-12T02:30")) == 0 and calls == [], "--retry with the table on the site runs nothing")
        K.FEED = old
        ok(K.cli(["--retry"], utc("2026-12-11T20:30")) == 0 and calls == [], "--retry before the close runs nothing")
        ok(K.cli(["--retry"], utc("2026-12-14T15:00")) == 0 and calls == [], "--retry after the trade date's 9:00 ET runs nothing")
        ok(K.cli(["--retry"], utc("2026-12-12T15:23")) == 0 and len(calls) == 1, "--retry on the Saturday of a missed Friday runs the replay")
        ok(K.cli(["--status"], utc("2026-12-12T02:30")) == 1, "--status exits 1 when red")
        K.FEED = new
        ok(K.cli(["--status"], utc("2026-12-12T02:30")) == 0, "--status exits 0 when green")
    finally:
        K.main, K.FEED = real_main, real_feed


print("scripts/vps_momentum_retry.sh in a scratch clone")
STUB = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
data = Path(__file__).resolve().parent / "data"
if os.environ.get("STUB_DUE") != "1":
    print("no retry: the table is on the site")
    sys.exit(0)
(data / "momentum_k5_leads.json").write_text(json.dumps({"check": "2026-12-11"}), encoding="utf-8")
(data / "momentum_k5_ledger.json").write_text(json.dumps({"runs": [1]}), encoding="utf-8")
(data / "other.json").write_text("{}", encoding="utf-8")
'''


def sh(repo, *args, env=None):
    return subprocess.run(list(args), cwd=repo, capture_output=True, text=True, env=env)


with tempfile.TemporaryDirectory() as repo:
    os.makedirs(os.path.join(repo, "data"))
    os.makedirs(os.path.join(repo, "scripts"))
    with open(os.path.join(ROOT, "scripts", "vps_momentum_retry.sh")) as f:
        script = f.read()
    with open(os.path.join(repo, "scripts", "vps_momentum_retry.sh"), "w") as f:
        f.write(script)
    with open(os.path.join(repo, "momentum_k5.py"), "w") as f:
        f.write(STUB)
    for name, body in (("momentum_k5_leads.json", '{"check": "2026-12-04"}'), ("momentum_k5_ledger.json", "{}"), ("other.json", "[]")):
        with open(os.path.join(repo, "data", name), "w") as f:
            f.write(body)
    sh(repo, "git", "init", "-q", "-b", "main")
    for k, v in (("user.email", "t@example.com"), ("user.name", "t"), ("commit.gpgsign", "false")):
        sh(repo, "git", "config", k, v)
    sh(repo, "git", "add", "-A")
    sh(repo, "git", "commit", "-q", "-m", "base")
    base = sh(repo, "git", "rev-parse", "HEAD").stdout.strip()
    env = dict(os.environ, EDGE_CLOSES_PY=sys.executable)

    p = sh(repo, "bash", "scripts/vps_momentum_retry.sh", env=env)
    ok(p.returncode == 0 and sh(repo, "git", "rev-parse", "HEAD").stdout.strip() == base, "not due: exit 0, no commit")

    p = sh(repo, "bash", "scripts/vps_momentum_retry.sh", env=dict(env, STUB_DUE="1"))
    head = sh(repo, "git", "rev-parse", "HEAD").stdout.strip()
    names = sh(repo, "git", "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").stdout.split()
    msg = sh(repo, "git", "log", "-1", "--format=%s").stdout
    ok(p.returncode == 0 and head != base, "due: exit 0 and one commit")
    ok(sorted(names) == ["data/momentum_k5_leads.json", "data/momentum_k5_ledger.json"], f"the commit holds the two momentum files only ({names})")
    ok(msg.startswith("Momentum Friday table retry via vps"), "under the name the status job's conflict guard looks for")
    ok("data/other.json" in sh(repo, "git", "status", "--porcelain").stdout, "any other file it touched is left uncommitted")

with open(os.path.join(ROOT, "scripts", "vps_bot_health.sh")) as f:
    health = f.read()
ok("scripts/vps_momentum_retry.sh" in health and health.index("vps_momentum_retry.sh") < health.index("git push -q origin HEAD:main"),
   "the hourly status job calls the retry before its push")
ok('"^Momentum Friday table retry"' in health and "git rebase --abort" in health, "a conflicting retry commit is dropped, not left mid-rebase")
with open(os.path.join(ROOT, "reports", "daily", "README.md")) as f:
    ok("python3 momentum_k5.py --status" in f.read(), "the daily health check's spec runs the status line")

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
