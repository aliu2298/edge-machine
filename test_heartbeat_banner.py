"""The Sandbox banner for a stalled feeds heartbeat (daily_health.heartbeat_banner, 2026-12-01)."""
import json
import os
import re
import sys
import tempfile

import daily_health as DH
import sandbox_audit

FAILS = []


def check(label, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + label + ("" if ok else f"  got {got!r} want {want!r}"))
    if not ok:
        FAILS.append(label)


def banner(blob):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "feed_gap.json")
        if blob is not None:
            with open(p, "w") as f:
                f.write(blob if isinstance(blob, str) else json.dumps(blob))
        return DH.heartbeat_banner(p)


amber = banner({"status": "green", "heartbeat_status": "amber", "heartbeat_gap_hours": 4.2})
check("amber shows the banner", ("feed refresh overdue" in amber, 'id="heartbeat-gap"' in amber, "4 h ago" in amber), (True, True, True))
check("green shows nothing", banner({"heartbeat_status": "green", "heartbeat_gap_hours": 0.3}), "")
check("an older file without the field shows nothing", banner({"status": "amber", "gap_hours": 5}), "")
check("a missing file shows nothing", banner(None), "")
check("an unreadable file shows nothing", banner("{nope"), "")
check("a bad hours value shows nothing", banner({"heartbeat_status": "amber", "heartbeat_gap_hours": "x"}), "")
check("the wording passes the public-copy guards", sandbox_audit.COPY_RE.search(amber), None)
check("no owner name and no dollar figure", (re.search(r"\b(Olu|Aliu)\b", amber), re.search(r"\$\d", amber)), (None, None))
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
