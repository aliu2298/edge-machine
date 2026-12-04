#!/usr/bin/env python3
"""A settled live sweep bet never leaves the count silently (2026-12-03). The executor's decisions file is a rolling window; the live record reads the
append-only archive plus that file, so when the file drops its oldest rows the count stays."""
import datetime
import json
import os
import sys
import tempfile

import production_live as PL
import production_overview as PO
import sp_sweep_archive as A

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def dec(day, fill_side="yes", result="no", sold=0.0, sold_price=0.0):
    return dict(outcome="entered", fill_side=fill_side, qty=10.0, fill_price=0.10, sold=sold, sold_price=sold_price, result=result,
                open=f"2026-11-{day:02d}T15:00:00+00:00", ticker=f"KXINX15M-26NOV{day:02d}H1000-X")


d = tempfile.mkdtemp()
arch, src = os.path.join(d, "archive.json"), os.path.join(d, "decisions.json")
w = lambda p, x: open(p, "w").write(json.dumps(dict(decisions=x)))
first, second, third = dec(18), dec(19, result="yes"), dec(20)
w(src, {"a": first, "b": second})
A.main(src, arch)
w(src, {"b": second, "c": third})                    # the rolling file drops its oldest row ("a")
A.main(src, arch)
keys = json.load(open(arch))["decisions"]
check("the archive keeps the row the rolling file dropped", sorted(keys), ["a", "b", "c"])
rows = PL.sp_sweep_rows(src, arch)
check("the live count still has all three settled bets", len([r for r in rows if r["st"] in ("won", "lost", "flat")]), 3)
check("a Nov 18 loss that fell off the rolling file is still counted", sum(1 for r in rows if r["st"] == "lost" and r["ko"].startswith("2026-11-18")), 1)
alone = PL.sp_sweep_rows(src)                         # a file on its own (no archive) is what the page used to read
check("the rolling file alone would have lost it (the 2026-12-02 bug)", len([r for r in alone if r["st"] in ("won", "lost", "flat")]), 2)
try:
    A.merge({"a": first, "z": third}, {})
    check("merge never drops a key", True, True)
except RuntimeError:
    check("merge never drops a key", False, True)
check("a window's later copy replaces its earlier one (open, then settled)", A.merge({"a": dict(first, result=None)}, {"a": first})["a"]["result"], "no")


def settled_in(decisions, now, grace_h=6):
    """Keys whose window opened more than grace_h hours before now. The VPS writes the decisions file every 10 minutes and swing15.yml archives it
    hourly, so a window decided in the last hour is legitimately not in the archive yet (PR CI failed on every open PR on 2026-12-03 for that)."""
    cut = now - datetime.timedelta(hours=grace_h)
    out = set()
    for k, v in decisions.items():
        try:
            t = datetime.datetime.fromisoformat(str((v or {}).get("open")).replace("Z", "+00:00"))
        except ValueError:
            out.add(k)                                       # no readable time: hold it to the strict rule
            continue
        if t <= cut:
            out.add(k)
    return out


_now = datetime.datetime(2026, 12, 3, 20, 0, tzinfo=datetime.timezone.utc)
_d = {"old": dict(first, open="2026-12-03T10:00:00+00:00"), "new": dict(third, open="2026-12-03T19:45:00+00:00"), "bad": dict(first, open=None)}
check("a window decided in the last hour may still be waiting for the hourly archive", settled_in(_d, _now), {"old", "bad"})
check("the shipped archive holds every decision the committed file shows (older than the archive's hourly lag)",
      settled_in(A._load(PL.SP_SWEEP_PATH), datetime.datetime.now(datetime.timezone.utc)) <= set(A._load(PL.SP_SWEEP_ARCHIVE)), True)
real = PL.sp_sweep_rows()
t = PO.tally(real, True)
check("the shipped record counts the Nov 18 bets (first live row Nov 18)", real[0]["ko"][:10], "2026-11-18")
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
