#!/usr/bin/env python3
"""Render a systemd unit template for the machine that will run it (2026-12-24).

The unit files under deploy/ and scripts/ are templates. They carry __EDGE_HOME__ (the login home on the server) and __EDGE_USER__ (the
service user) instead of a real path or name, because the repository is public. Whoever installs a unit sets both in the environment:

    EDGE_HOME=/path/to/home EDGE_USER=name python3 render_unit.py deploy/spotlag-recorder.service [NAME=VALUE ...] > unit

A missing variable stops with a message that names it; an unfilled __X__ left in the output stops too, so a half-rendered unit is never
written. This only prints text: it installs nothing and touches no server. The units already installed are not changed by this file.
"""
import os
import re
import sys

REQUIRED = ("EDGE_HOME", "EDGE_USER")


def render(text, env=None, extra=None):
    env = os.environ if env is None else env
    missing = [k for k in REQUIRED if not (env.get(k) or "").strip()]
    if missing:
        raise SystemExit("render_unit: set " + " and ".join(missing) + " in the environment (the server home directory and the service user); "
                         "nothing was rendered.")
    values = {"EDGE_HOME": env["EDGE_HOME"].strip().rstrip("/"), "EDGE_USER": env["EDGE_USER"].strip(), **(extra or {})}
    out = text
    for k, v in values.items():
        out = out.replace(f"__{k}__", v)
    left = sorted(set(re.findall(r"__[A-Z][A-Z0-9_]*__", out)))
    if left:
        raise SystemExit("render_unit: no value for " + ", ".join(left) + " (pass NAME=VALUE after the file); nothing was rendered.")
    return out


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    extra = dict(a.split("=", 1) for a in argv[1:] if "=" in a)
    with open(argv[0]) as f:
        sys.stdout.write(render(f.read(), extra=extra))


if __name__ == "__main__":
    main(sys.argv[1:])
