#!/usr/bin/env python3
"""No public page renders a signed money amount (2026-11-28, Olu: public pages are percentages only).

Builds every page the tracker workflow writes (sandbox_build.main into a temp directory, archive weeks included) and fails on either form of a signed
dollar amount: "$+12.3" / "$-100" (sign after the $, ASCII or the Unicode minus) and "+$43" / "−$100" (sign before it). A price level such as
"Below $59,500 at the close" or "$104.49" has no sign and is fine."""
import glob
import os
import re
import sys
import tempfile

import sandbox_build as SB

FAILS = []
# trading.html's retired gold / Nasdaq / swing rows are being converted to bp and % in the Trading clean-up (another session's PR); drop this entry when it lands.
PENDING = {"trading.html"}
MONEY = re.compile(r"(?<![\w.])(?:[+\-−]\s?\$\s?\d|\$\s?[+\-−]\s?\d)")


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


print("the guard itself")
for text in ("won · $+118.70", "lost · $-100.00", "+$2,223 gross", "−$100", "-$43", "$−100", "Net · $+2.70"):
    check(f"catches {text!r}", bool(MONEY.search(text)), True)
for text in ("Below $59,500 at the close", "a price of $104.49", "+522.8% after fees", "−$", "5$ cheaper", "+6.7 bp"):
    check(f"lets {text!r} through", bool(MONEY.search(text)), False)

print("\nevery public page")
out = tempfile.mkdtemp(prefix="pages_")
os.makedirs(os.path.join(out, "archive"), exist_ok=True)
os.environ["EDGE_SKIP_RUNS"] = "1"
SB.OUT = os.path.join(out, "sandbox.html")
SB.main()
pages = sorted(glob.glob(os.path.join(out, "**", "*.html"), recursive=True))
check("the build wrote the pages", len(pages) >= 15, True)
for path in pages:
    with open(path, encoding="utf-8") as fh:
        found = MONEY.findall(fh.read())
    rel = os.path.relpath(path, out)
    if rel in PENDING:
        print(f"  note {rel}: {len(found)} signed amounts, pending the Trading clean-up")
        continue
    check(f"{rel}: no signed dollar amount", found[:3], [])

if FAILS:
    print(f"\nFAILED {len(FAILS)}")
    sys.exit(1)
print("\nPASSED")
