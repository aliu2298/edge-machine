#!/usr/bin/env python3
"""'Fade · corners total · favourite side' went back to the Sandbox on 2026-12-30 (Olu: "Okay take it off"): off the live list, removal dated and the record kept,
its live run (Dec 26 - Dec 30, 0-6) a Retired line on the Production page, the Soccer row a Sandbox row with the paper record and its control inside, no new lead,
and the control corners_fav_fade_all unchanged. No server change here: the follower's own switch is set by the session that owns it."""
import json
import os
import re
import tempfile

import production as P
import production_live as PL
import production_overview as PO
import sandbox_track as T
import soccer_build as SB

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


K = "corners_fav_fade|soccer_corners"
check("off the live list; removal dated 2026-12-30, whole record kept", (K in T.PAIR_OVERRIDES, T.PAIR_REMOVALS[K]), (False, dict(removed_on="2026-12-30", keep_record=True)))
stale = {"pairs": {K: dict(stage="production", promoted_at="2026-12-22T23:35:15+00:00", entry_since="2026-12-22T23:35:15+00:00", by_hand="2026-12-22")}, "events": []}
with tempfile.TemporaryDirectory() as tmp:
    path = os.path.join(tmp, "stages.json")
    json.dump(stale, open(path, "w"))
    st = T.load_stages(path)
    check("read with a stale stage file it is a Sandbox pair from 2026-12-30, not a Production pair",
          (st["pairs"][K]["stage"], st["pairs"][K]["demoted_at"][:10], K in P.production_pairs(st)), ("sandbox", "2026-12-30", False))
check("a lead logged on or after the pull is not a Production lead; one from before stays", (P._after_pull(dict(pair=K, kickoff="2026-12-30T19:30Z")),
      P._after_pull(dict(pair=K, kickoff="2026-12-29T19:30Z"))), (True, False))
check("the control is untouched: not removed, not an override", ("corners_fav_fade_all|soccer_corners" in T.PAIR_REMOVALS, "corners_fav_fade_all|soccer_corners" in T.PAIR_OVERRIDES), (False, False))

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "live_record.json"), encoding="utf-8") as fh:
    blob = json.load(fh)
o = PO.build(blob, {})
check("no longer a running or waiting lane", K in [r["key"] for r in o["running"] + o["waiting"]], False)
ret = [r for r in o["retired"] if r["key"] == K]
check("its live run is one Retired line: Fade · corners total · favourite side, 0-6, -100%", (len(ret), ret and ret[0]["name"], ret and (ret[0]["live"]["won"], ret[0]["live"]["lost"], ret[0]["live"]["roi"])),
      (1, "Fade · corners total · favourite side", (0, 6, -1.0)))
check("the line says it was pulled on Dec 30 and the paper lane runs on", bool(ret) and "Pulled from Production on Dec 30" in " ".join(ret[0]["notes"]) and "runs on paper" in " ".join(ret[0]["notes"]), True)

page = SB.build()
text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page))
i = text.find("Fade · corners total · favourite side · from Dec 5")
seg = text[i:i + 700]
check("the Soccer row is a Sandbox paper row with its record, the live run kept, the control inside", ("Sandbox · paper" in seg, "11–15" in seg, "live run (Dec 26 – Dec 30, ended): 0–6, −100.0%" in seg,
      "(control): 29–48" in seg), (True, True, True, True))
m = re.search(r"(\d+) Production · (\d+) Sandbox", text)
check("header counts: the lane moved from Production to Sandbox, the total did not change", (int(m.group(1)), int(m.group(2)), SB.LAST_COUNT["total"]), (int(m.group(1)), int(m.group(2)), int(m.group(1)) + int(m.group(2))))
print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
raise SystemExit(1 if FAILS else 0)
