#!/usr/bin/env python3
"""Offline checks (2026-11-30): the Safe Stakes ledger, its leads feed (the follower's shape), and its row on the Soccer page."""
import copy
import datetime as dt
import json
import sys

import safe_stakes as S
import safe_stakes_build as SB

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


RETIRED = S.RETIRED_ON
S.RETIRED_ON = None          # the mechanics below are checked as they were while the lane ran; the retirement itself is checked at the end
live = S.load()
# The live ledger grows as the scheduled track adds posts (2026-12-04), so no check pins its counts: the record checks read a frozen slice of it
# (the posts made before 2026-11-30, which never change) and the live file is checked for shape and against its own figures.
led = dict(live, posts=[p for p in live["posts"] if p["posted_utc"] < "2026-11-30"])
print("the ledger")
check("every post in the live ledger is valid, ids unique, in posting order", ([p["id"] for p in live["posts"] if S.problems(p)],
      len({p["id"] for p in live["posts"]}) == len(live["posts"]), [p["posted_utc"] for p in live["posts"]] == sorted(p["posted_utc"] for p in live["posts"])), ([], True, True))
check("the frozen slice (posts before Nov 30): 12 posts, 11 multis and the one single", (len(S.posts_of(led, "multi")), len(S.posts_of(led, "single"))), (11, 1))
st = S.stats(S.posts_of(led, "multi"))
check("the multis' record is 7-4 and about +28% flat at the quoted odds", (st["won"], st["n"], round(st["roi"] * 100, 1)), (7, 11, 27.9))
check("the single is tracked apart: 0-1", (lambda x: (x["won"], x["n"]))(S.stats(S.posts_of(led, "single"))), (0, 1))

print("\nthe feed")
now = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.timezone.utc)
check("no open multi, so no lead (a graded post is never a lead)", S.feed(led, now)["leads"], [])
post = dict(id="ss-test", type="multi", posted_utc="2026-11-30T13:10Z", first_kickoff_utc="2026-12-01T20:00Z", quoted_odds=2.0, legs=[
    dict(league="Champions League", home="Arsenal", away="Dortmund", kickoff="2026-12-01T20:00Z", kind="match_result", team="Arsenal", text="Arsenal win v Dortmund"),
    dict(league="Champions League", home="Real Madrid", away="PSV", kickoff="2026-12-01T20:00Z", kind="total_gte", n=3, text="Real Madrid v PSV over 2.5 goals")])
l2 = copy.deepcopy(led)
check("a valid post is added once", (S.add_post(l2, post), S.add_post(l2, post)), (True, False))
f = S.feed(l2, dt.datetime(2026, 11, 30, 14, 0, tzinfo=dt.timezone.utc))
check("it becomes the one lead, in the follower's shape", (f["lane"], [x["id"] for x in f["leads"]], sorted(f["leads"][0]), f["leads"][0]["legs"][1]["n"]),
      ("safe_stakes", ["ss-test"], sorted(["id", "type", "posted_utc", "first_kickoff_utc", "quoted_odds", "legs"]), 3))
check("updated_at is a UTC stamp", f["updated_at"], "2026-11-30T14:00:00Z")
check("a lead drops out at its first kickoff", S.feed(l2, dt.datetime(2026, 12, 1, 20, 0, tzinfo=dt.timezone.utc))["leads"], [])
late = dict(post, id="ss-late", posted_utc="2026-12-01T21:00Z")
l3 = copy.deepcopy(led); S.add_post(l3, late)
check("a post made after its first kickoff is never a lead", S.feed(l3, dt.datetime(2026, 11, 30, 14, 0, tzinfo=dt.timezone.utc))["leads"], [])
single = dict(post, id="ss-single", type="single", legs=post["legs"][:1])
l4 = copy.deepcopy(led); S.add_post(l4, single)
check("a single is never a lead (multis only)", S.feed(l4, dt.datetime(2026, 11, 30, 14, 0, tzinfo=dt.timezone.utc))["leads"], [])
l5 = copy.deepcopy(l2); S.grade(l5, "ss-test", "W")
check("a graded post leaves the feed and joins the record", (S.feed(l5, dt.datetime(2026, 11, 30, 14, 0, tzinfo=dt.timezone.utc))["leads"], S.stats(S.posts_of(l5, "multi"))["n"]),
      ([], len(S.posts_of(led, "multi")) + 1))

print("\nvalidation")
for label, bad in (("a team leg without a team", dict(post, legs=[dict(post["legs"][0], team=None), post["legs"][1]])),
                   ("a total without n", dict(post, legs=[post["legs"][0], dict(post["legs"][1], n=None)])),
                   ("an unknown kind", dict(post, legs=[post["legs"][0], dict(post["legs"][1], kind="corners")])),
                   ("a one-leg multi", dict(post, legs=post["legs"][:1])), ("odds of 1.0", dict(post, quoted_odds=1.0))):
    check(f"rejects {label}", bool(S.problems(bad)), True)
try:
    S.add_post(copy.deepcopy(led), dict(post, legs=[]))
    got = "accepted"
except ValueError:
    got = "refused"
check("add_post refuses a bad post", got, "refused")

print("\nthe committed feed file and the page row")
with open(S.FEED, encoding="utf-8") as fh:
    committed = json.load(fh)
check("the committed feed has the follower's top-level keys", sorted(committed), ["lane", "leads", "updated_at"])
row = SB.rows(led)[0]
check("one Soccer row, Sandbox paper, named with its start date", (row["name"], row["prod"], row["meta"]["label"]), ("safe_stakes_multis", False, "Safe Stakes · multis · from Nov 2"))
check("its record is the multis' record", (row["a"]["won"], row["a"]["n"], round(row["a"]["roi_fee"] * 100, 1)), (7, 11, 27.9))
lst, lrow = S.stats(S.posts_of(live, "multi")), SB.rows(live)[0]
check("on the live ledger the row reads the live multis' record", (lrow["a"]["won"], lrow["a"]["n"], round(lrow["a"]["roi_fee"], 6)),
      (lst["won"], lst["n"], round(lst["roi"], 6)))
import soccer_build
import re
page = soccer_build.build()
check("the Soccer page carries it, with no dollar amount and no Kalshi routing", ('data-source="safe_stakes_multis"' in page, "Kalshi" in SB.rows(led)[0]["own"]["details"].replace("never Kalshi", "")), (True, False))

print("\nretired 2026-12-29 (Olu): no new post, no lead, the open multis still settle")
S.RETIRED_ON = RETIRED
check("the lane is marked retired from 2026-12-29", RETIRED, "2026-12-29")
l6 = copy.deepcopy(led)
check("a new post is not listed (the same post that is added while the lane runs)", (S.add_post(l6, post), len(l6["posts"]) == len(led["posts"])), (False, True))
check("the feed publishes no pick, even with a valid open multi in the ledger", S.feed(l2, dt.datetime(2026, 11, 30, 14, 0, tzinfo=dt.timezone.utc))["leads"], [])
l7 = copy.deepcopy(l2)
check("an open multi already in the ledger still grades and counts", (S.grade(l7, "ss-test", "W"), S.stats(S.posts_of(l7, "multi"))["n"]), (True, len(S.posts_of(led, "multi")) + 1))
with open(S.FEED, encoding="utf-8") as fh:
    check("the committed feed file lists no lead", json.load(fh)["leads"], [])
import tempfile, subprocess
with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
    json.dump(dict(post, id="ss-new-after-retirement"), tf)
out = subprocess.run([sys.executable, "safe_stakes.py", "--add", tf.name], capture_output=True, text=True, cwd=".").stdout
check("safe_stakes.py --add says it was not added, and the ledger is unchanged", ("not added ss-new-after-retirement" in out, "ss-new-after-retirement" in open(S.LEDGER).read()), (True, False))
import production_overview as _PO
check("it is not on the Production approved list; the file records that the approval ended", (any(r["key"] == "safe_stakes_multis" for r in _PO.load_approved()),
      json.load(open("data/approved_lanes.json"))["ended"][0]["key"]), (False, "safe_stakes_multis"))
page = soccer_build.build()
t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
check("the Soccer page says Retired 2026-12-29, negative after the row's own count", re.search(r"Retired 2026-12-29:? (?:\(Olu\):? )?negative after (\d+) \((\d+)–(\d+), ", t) is not None, True)

if FAILS:
    print(f"\nFAILED {len(FAILS)}")
    sys.exit(1)
print("\nPASSED")
