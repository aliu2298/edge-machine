#!/usr/bin/env python3
"""render_unit.py: the unit templates carry placeholders, and a missing value stops with a clear message (2026-12-24)."""
import glob
import os
import sys

import render_unit as RU

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def stops(fn):
    try:
        fn()
    except SystemExit as e:
        return str(e)
    return None


env = {"EDGE_HOME": "/srv/edge/", "EDGE_USER": "svc"}
check("both placeholders are filled, a trailing slash is dropped", RU.render("User=__EDGE_USER__\nExecStart=__EDGE_HOME__/x", env), "User=svc\nExecStart=/srv/edge/x")
check("an extra NAME=VALUE is filled", RU.render("--until __UNTIL__", env, {"UNTIL": "2026-12-30"}), "--until 2026-12-30")
msg = stops(lambda: RU.render("x", {"EDGE_USER": "svc"}))
check("a missing EDGE_HOME stops and names it", bool(msg) and "EDGE_HOME" in msg and "EDGE_USER" not in msg.split("set ")[1].split(" in the")[0], True)
check("an empty value counts as missing", bool(stops(lambda: RU.render("x", {"EDGE_HOME": " ", "EDGE_USER": "svc"}))), True)
msg = stops(lambda: RU.render("--until __UNTIL__", env))
check("a placeholder left unfilled stops and names it", bool(msg) and "__UNTIL__" in msg, True)

here = os.path.dirname(os.path.abspath(__file__))
units = sorted(glob.glob(os.path.join(here, "deploy", "*.service")) + glob.glob(os.path.join(here, "scripts", "*.service")))
check("the unit templates are found", len(units) >= 3, True)
for path in units:
    text = open(path).read()
    check(f"{os.path.relpath(path, here)} uses the placeholders, no fixed home or user", "__EDGE_HOME__" in text and "/home/" not in text and "User=" + "bo" + "t" not in text, True)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED")
    sys.exit(1)
print("ALL PASS")
