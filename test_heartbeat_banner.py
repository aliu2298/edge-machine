"""The Sandbox banner for a stalled feeds heartbeat (daily_health.heartbeat_banner, 2026-12-01)."""
import datetime as dt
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


NOW = dt.datetime(2026, 12, 1, 17, 0, tzinfo=dt.timezone.utc)


def banner(blob):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "feed_gap.json")
        if blob is not None:
            with open(p, "w") as f:
                f.write(blob if isinstance(blob, str) else json.dumps(blob))
        return DH.heartbeat_banner(p, now=NOW)


amber = banner({"heartbeat_last": "2026-12-01T12:42:00+00:00"})
check("stale now shows the banner", ("feed refresh overdue" in amber, 'id="heartbeat-gap"' in amber, "4 h ago" in amber), (True, True, True))
check("a past gap with a fresh restamp shows nothing", banner({"heartbeat_last": "2026-12-01T16:42:00+00:00", "heartbeat_worst_gap_hours": 4.2, "heartbeat_status": "green"}), "")
check("just under the limit shows nothing", banner({"heartbeat_last": "2026-12-01T15:35:00+00:00"}), "")
check("the banner judges age at build time, not the stored status", banner({"heartbeat_last": "2026-12-01T12:00:00+00:00", "heartbeat_status": "green"}) != "", True)
check("an older file without the field shows nothing", banner({"status": "amber", "gap_hours": 5}), "")
check("a missing file shows nothing", banner(None), "")
check("an unreadable file shows nothing", banner("{nope"), "")
check("a bad stamp shows nothing", banner({"heartbeat_last": "x"}), "")

import feed_gap as FG
H = lambda h, m=0: dt.datetime(2026, 12, 1, h, m, tzinfo=dt.timezone.utc)
past = [H(8, 40), H(10, 19), H(14, 32), H(16, 42)]
f = FG.heartbeat_fields(past, H(17))
check("feed_gap: a closed past gap is green now and kept as history", (f["heartbeat_status"], f["heartbeat_worst_gap_hours"] > 4, f["heartbeat_last"]), ("green", True, "2026-12-01T16:42:00+00:00"))
f = FG.heartbeat_fields([H(8, 40), H(10, 19)], H(14, 31))
check("feed_gap: stale now is amber", (f["heartbeat_status"], f["heartbeat_gap_hours"]), ("amber", 4.2))
check("feed_gap: no builds at all is amber", FG.heartbeat_fields([], H(14))["heartbeat_status"], "amber")
check("the wording passes the public-copy guards", sandbox_audit.COPY_RE.search(amber), None)
check("no owner name and no dollar figure", (re.search(r"\b(Olu|Aliu)\b", amber), re.search(r"\$\d", amber)), (None, None))
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
