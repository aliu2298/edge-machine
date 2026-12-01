"""The public pages never name the owner (2026-12-01): the scrub, the guard, the approved-lanes data, and the built pages."""
import glob
import json
import os
import sys

import owner_scrub as O
import production_overview as PO

ROOT = os.path.dirname(os.path.abspath(__file__))
fails = []


def check(label, ok):
    print(("ok   " if ok else "FAIL ") + label)
    if not ok:
        fails.append(label)


CASES = {
    "Retired 2026-10-24 by Olu: x": "Retired 2026-10-24: x",
    "Retired 2026-11-12 by Olu, replaced by v2": "Retired 2026-11-12, replaced by v2",
    "Retired 2026-11-03 by Olu with Oddspedia": "Retired 2026-11-03 with Oddspedia",
    "in Production from 2026-11-06 (Olu), as its": "in Production from 2026-11-06, as its",
    "Archived 2026-11-28 (Olu: close down Culture)": "Archived 2026-11-28 (close down Culture)",
    "worth testing (Olu, 2026-11-28). Its": "worth testing (2026-11-28). Its",
    "Olu reviews at 10+": "the owner reviews at 10+",
    "Olu&#x27;s typed yes": "the owner’s typed yes",
}
for src, want in CASES.items():
    got = O.scrub(src)
    check(f"scrub {src!r} -> {want!r}", got == want and not O.GUARD_RE.search(got))
check("a page without the name is untouched", O.scrub("<p>Solution, volume, olive</p>") == "<p>Solution, volume, olive</p>")

rows = PO.load_approved()
check("approved lanes are read", len(rows) >= 3)
for r in rows:
    check(f"approved row {r['key']} does not name the owner", not O.GUARD_RE.search(json.dumps(r)))
check("the Momentum row's waiting-on is the agreed text", any(r["key"] == "momentum_k5" and r["waiting_on"] ==
      "owner review of the follower lane, a deploy with the switch off, the first table after the Fri Dec 4 close, and a final go-ahead." for r in rows))
check("the Safe Stakes row's waiting-on is the agreed text", any(r["key"] == "safe_stakes_multis" and r["waiting_on"] ==
      "owner review, a first real quote request, and a final go-ahead." for r in rows))

html = PO.approved_html(rows)
check("the Approved section renders and does not name the owner", "Approved" in html and not O.GUARD_RE.search(html))

import tempfile
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "archive"))
    open(os.path.join(d, "a.html"), "w").write("<p>Retired 2026-11-01 by Olu: no edge</p>")
    open(os.path.join(d, "archive", "b.html"), "w").write("<p>fine</p>")
    check("scrub_site fixes one page of two", O.scrub_site(d) == 1)
    check("and the page is clean after", not O.GUARD_RE.search(open(os.path.join(d, "a.html")).read()))

import sandbox_audit as A
rep = A.Report()
A.check_copy(rep)
check("the audit's copy check passes on this checkout", not [m for c, m in rep.errors if c == "copy"])

pages = sorted(glob.glob(os.path.join(ROOT, "public_site", "**", "*.html"), recursive=True))
bad = [os.path.relpath(p, ROOT) for p in pages if O.GUARD_RE.search(open(p, errors="replace").read())]
check(f"no built page names the owner ({len(pages)} pages{', still: ' + ', '.join(bad) if bad else ''})", not bad)

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
