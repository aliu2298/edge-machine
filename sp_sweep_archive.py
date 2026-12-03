#!/usr/bin/env python3
"""The S&P opening sweep's live decisions, kept for good (2026-12-03).

The executor's file data/sp_sweep_decisions.json is a ROLLING window (about 213 windows, roughly eight days): its oldest rows fall off as new ones
arrive, and the Production live record read it directly, so a settled live bet left the count silently (a Nov 18 loss on Dec 2: 13-20 became 13-19).
This archive is append-only: every decision the executor's file has ever shown, keyed by its window, the newer copy of a key replacing the older
one (a window settles after it is entered) and no key ever removed. The live record reads the union (production_live.sp_sweep_decisions), never
the rolling file alone. Run hourly with the 15-minute tracker (swing15.yml). Percentages only on the pages; nothing here touches the executor.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "data", "sp_sweep_decisions.json")
ARCHIVE = os.path.join(ROOT, "data", "sp_sweep_archive.json")


def _load(path):
    try:
        with open(path) as f:
            return (json.load(f) or {}).get("decisions") or {}
    except (OSError, ValueError):
        return {}


def merge(archive, current):
    """The archive plus the current file's decisions. A key is never removed; a key in both takes the current copy. Raises if a key would be lost."""
    out = dict(archive)
    out.update(current)
    lost = [k for k in archive if k not in out]
    if lost:
        raise RuntimeError(f"archive would lose {len(lost)} decision(s): {lost[:3]}")
    return out


def main(src=SRC, archive=ARCHIVE):
    old = _load(archive)
    new = merge(old, _load(src))
    if new != old:
        tmp = archive + ".tmp"
        with open(tmp, "w") as f:
            json.dump(dict(decisions=new), f, sort_keys=True, separators=(",", ":"))
        os.replace(tmp, archive)
    print(f"sp_sweep archive: {len(old)} -> {len(new)} decisions")
    return 0


if __name__ == "__main__":
    sys.exit(main())
