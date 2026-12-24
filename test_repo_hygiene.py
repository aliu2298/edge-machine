#!/usr/bin/env python3
"""A public repository holds no server login details (2026-12-24).

The repo is public. A ratchet over tracked files: server paths and SSH key material may not appear in any NEW file or more often
than they do now. The files listed in BASELINE are the existing ones (a test that checks the health reader refuses such text); each baseline count may only go down. Add nothing to BASELINE: use an environment variable.
This file's own patterns are built from pieces so it does not match itself."""
import re
import subprocess
import sys

PATTERNS = {
    "a server path": "/home/" + "bo" + "t\\b|/root/\\.ssh|/home/[a-z_]+/\\.ssh",
    "ssh key material": "BEGIN (OPENSSH|RSA|EC|DSA) PRIVATE " + "KEY|ssh-(rsa|ed25519) AA" + "AA|authorized" + "_keys",
    "a server login": r"\b[a-z_]+@\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}",
    # A live stake in dollars (2026-12-24): say "trial" or "raised" in a code file. Paper-method text ("per $1 staked", a modeled $100 entry,
    # "+20.4% at $100 a bet") is the baseline below, and may only go down. Tests, docs, data and the archived weeks are not counted.
    "a live stake in dollars": r"\$\d[\d,]*\s*(?:a bet|a pick|per bet|live\b|trial|slots?|stake)|(?:trial|live|slots?|stake)[^.\n<>]{0,20}\$\d",
}
STAKE_SCOPE = (".py", ".yml", ".service", ".sh", ".html")
BASELINE = {
    ("test_bot_health.py", "a server path"): 1,
    ("test_bot_health.py", "ssh key material"): 1,
    ("daily_track.py", "a live stake in dollars"): 1,
    ("fillsim_regrade.py", "a live stake in dollars"): 1,
    ("leaderboard.py", "a live stake in dollars"): 1,
    ("live_record_publish.py", "a live stake in dollars"): 1,
    ("production_live.py", "a live stake in dollars"): 1,
    ("sandbox_sources.py", "a live stake in dollars"): 6,
    ("soccer_lanes.py", "a live stake in dollars"): 1,
    ("soccer_p4_lanes.py", "a live stake in dollars"): 2,
    ("superpack.py", "a live stake in dollars"): 1,
    ("t1m_sell15.py", "a live stake in dollars"): 1,
}
SELF = "test_repo_hygiene.py"
FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


files = [f for f in subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
         if f and f != SELF and not f.endswith((".png", ".jpg", ".ico", ".gz", ".zip"))]
found = {}
for f in files:
    try:
        text = open(f, errors="replace").read()
    except OSError:
        continue
    for name, pat in PATTERNS.items():
        if name == "a live stake in dollars" and (not f.endswith(STAKE_SCOPE) or f.startswith(("test_", "public_site/archive/"))):
            continue
        n = len(re.findall(pat, text))
        if n:
            found[(f, name)] = n

print("the guard itself")
check("catches a server path", bool(re.search(PATTERNS["a server path"], "ExecStart=/home/" + "bo" + "t/run.sh")), True)
check("catches a server login", bool(re.search(PATTERNS["a server login"], "deploy@10.1.2.3")), True)
check("lets an ordinary path through", bool(re.search(PATTERNS["a server path"], "/usr/bin/python3")), False)

print("\ntracked files")
new = sorted(f"{f} ({name}, {n})" for (f, name), n in found.items() if (f, name) not in BASELINE)
check("no new file carries server login details", new, [])
more = sorted(f"{f} ({name}: {n} > {BASELINE[(f, name)]})" for (f, name), n in found.items() if (f, name) in BASELINE and n > BASELINE[(f, name)])
check("no existing file carries more than its baseline", more, [])
stale = sorted(f"{f} ({name})" for (f, name) in BASELINE if (f, name) not in found)
check("a cleaned file is removed from BASELINE", stale, [])

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
