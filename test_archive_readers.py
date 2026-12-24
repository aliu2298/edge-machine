"""A lane's record does not change when its bets are archived (2026-12-23).

The tracker moves a settled bet from data/sandbox_ledger.json to data/sandbox_archive after 45 days. A reader of the
ledger file alone then loses it: the retired corners NO lane went from 5-8 to 5-7, and the promotion gate graded
Production lanes on part of their bets. Here the REAL ledger is read twice, once with every settled bet in the ledger
and once with every one archived, and each reader must give the same answer. Offline.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

import corners_fav_no as C
import fdr_check as FD
import fillsim_regrade as G
import leaderboard as L
import o35_cheap_no as O
import production as PR
import sandbox_track as T

ROOT = os.path.dirname(os.path.abspath(__file__))
fails = 0


def check(name, got, want):
    global fails
    ok = got == want
    fails += not ok
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + ("" if ok else f" (got {str(got)[:200]}, want {str(want)[:200]})"))


full = T.load_with_archive()
bets = [q for q in full["quotes"] if q.get("bet")]
done = [q for q in bets if q.get("settled") and q.get("status") != "open" and q.get("id")]
moved = {q["id"] for q in done}
print("the shared loader")
raw = json.load(open(T.LEDGER))
check("every bet, live or archived, comes back once", sorted(q["id"] for q in bets if q.get("id")),
      sorted(q["id"] for q in T.bet_rows(T.load()) if q.get("id")))
check("no live row is dropped or reordered", [q.get("id") for q in full["quotes"][:len(raw["quotes"])]], [q.get("id") for q in raw["quotes"]])
check("there are settled bets to move", len(done) > 100, True)


def write(folder, quotes, archive):
    os.makedirs(os.path.join(folder, "sandbox_archive"))
    with open(os.path.join(folder, "sandbox_ledger.json"), "w") as f:
        json.dump(dict(raw, quotes=quotes), f)
    with open(os.path.join(folder, "sandbox_archive", "2026-01.json"), "w") as f:
        json.dump(archive, f)


def readings(folder):
    """What each reader outside the tracker says, on the ledger in `folder`."""
    was = T.LEDGER, T.ARCHIVE_DIR, L.DATA
    T.LEDGER, T.ARCHIVE_DIR, L.DATA = os.path.join(folder, "sandbox_ledger.json"), os.path.join(folder, "sandbox_archive"), folder
    try:
        d = T.load()
        book = L.load("sandbox_ledger.json")
        busy = {}
        for q in done:
            busy[(q["source"], q["sport"])] = busy.get((q["source"], q["sport"]), 0) + 1
        lanes = [("corners_fav_no", "soccer_corners")] + sorted(busy, key=lambda k: -busy[k])[:6]
        srt = lambda rows: sorted(json.dumps(r, sort_keys=True, default=str) for r in rows)
        return {
            "fdr_check.sandbox_records": {k: srt(v) for k, v in FD.sandbox_records().items()},
            "fillsim_regrade.tracker_bets (the promotion gate)": {k: srt(G.tracker_bets(*k)) for k in lanes},
            "leaderboard.collect_sandbox_bets": srt(L.collect_sandbox_bets(book, {})),
            "leaderboard.match_names": L.match_names(book),
            "o35_cheap_no.form_rule_events": O.form_rule_events(T.LEDGER),
            "corners_fav_no.records": C.records(d, C.load()),
            "production._rows_since (the since-Production note and gap list)": {
                k: srt(PR._rows_since(d, *k, "2026-10-01T00:00:00+00:00")) for k in lanes},
            "sandbox_track.assess": {k: (a["n"], a["won"]) for k in lanes for a in [T.assess(d, *k)]},
        }
    finally:
        T.LEDGER, T.ARCHIVE_DIR, L.DATA = was


print("\nevery reader, with the settled bets in the ledger and then archived")
with tempfile.TemporaryDirectory() as tmp:
    a, b = os.path.join(tmp, "live"), os.path.join(tmp, "archived")
    write(a, full["quotes"], [])
    write(b, [q for q in full["quotes"] if q.get("id") not in moved], done)
    before, after = readings(a), readings(b)
for name in before:
    check(f"{name}: the same", after[name] == before[name] and bool(before[name]), True)

print("\nSuperpack: past picks stand, with a dated note")
import leaderboard_build as LB
import superpack as SPK
check("the note is on its card", SPK.DATA_NOTE.split(",")[0] in LB.superpack_section(SPK.load()), True)

print("\nno new reader of the ledger file alone")
# Files that may name the ledger file: the tracker and the loader, and readers that only look at today's and tomorrow's rows.
ALLOWED = {"sandbox_track.py", "lane_windows.py", "leaderboard.py", "o35_cheap_no.py", "fillsim_paid.py"}
names = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True).stdout.split()
raw_read = re.compile(r"""sandbox_ledger(\.json)?["']""")
found = {n for n in names if "/" not in n and not n.startswith("test_") and raw_read.search(open(os.path.join(ROOT, n)).read())}
check("every file that names it is a known one (use sandbox_track.load_with_archive)", sorted(found - ALLOWED), [])

print("\nFAILED" if fails else "\nall passed")
sys.exit(1 if fails else 0)
