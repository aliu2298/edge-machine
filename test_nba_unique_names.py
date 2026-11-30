#!/usr/bin/env python3
"""One name, one record on the NBA page (2026-11-29): a Club 90 row that pools in the backfilled first slate carries it in its name and states
its span; the live-only row of the same rule keeps the plain name. No two rows on nba.html share a display name with different records.
Rules are named by the day they started, not by a version number. Display only: no rule or record changes."""
import re
import sys

import nba_index as NI
import nba_layout as NL
import nba_pace_build
import nba_qlines as Q
import nba_qlines_build as B
import nba_wm_yes610 as Y610

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def text(x):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", x)).strip()


def named_records(h):
    """[(name, W–L)] for every row on the page that shows a name and a won–lost record: the index rows (sp-line summaries) and table rows."""
    out = []
    # A rule's own side-by-side table (its filtered record beside its control, 2026-11-29) names sub-rows, not lanes: left out.
    h = re.sub(r'<table class="qline-pair">.*?</table>', "", h, flags=re.S)
    for m in re.finditer(r'<summary class="sp-line[^"]*">(.*?)</summary>', h, re.S):
        name = re.search(r'<b class="sp-name"[^>]*>(.*?)</b>', m.group(1), re.S)
        rec = re.search(r'data-l="Record">\s*(\d+[–-]\d+)', m.group(1))
        if name and rec:
            out.append((text(name.group(1)), rec.group(1).replace("-", "–")))
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        cells = re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S)
        if len(cells) < 2 or "<b>" not in cells[0]:
            continue
        rec = next((re.match(r"^(\d+)[–-](\d+)$", text(c)) for c in cells[1:3] if re.match(r"^\d+[–-]\d+$", text(c))), None)
        if rec:
            out.append((text(cells[0]), f"{rec.group(1)}–{rec.group(2)}"))
    return out


# a ledger with one live and one backfilled control entry, one live v1 entry
P = lambda night, status, bf=False, rule="qlines_1Q_under_blind": dict(   # noqa: E731
    id=f"{rule}-{night}", night=night, status=status, price=0.5, fee_in=0.02, payout=1.0 if status == "won" else 0.0, profit=0.48 if status == "won" else -0.52,
    rule=rule, game="BOS @ NYK", section="1Q", direction="under", rung=59.5, line=59.5, start=f"{night}T23:00:00Z", **({"backfilled": True} if bf else {}))
state = {"rules": {"qlines_1Q_under_blind": {"picks": [P("2026-11-23", "won", True), P("2026-11-24", "lost")]},
                   "qlines_1Q_under": {"picks": [P("2026-11-24", "won", rule="qlines_1Q_under")]}}}

print("names")
check("the rules are dated, not numbered; the control is named for what it is", [l for _, l in B.KINDS],
      ["Nov 23 rules", "Nov 25 cushion rules", "Nov 25 value rules", "every game (control)"])
check("the start days are the ledger's: v1 on its registration, v2 on its pre-registration", (Q.REGISTERED, B.V2_RULES_DAY), ("2026-11-23", "2026-11-25"))
check("a pooled record names the backfill it pools in",
      (B.line_name(state, "1Q", "under", "control"), B.line_name(state, "1Q", "under", "control", pooled=True)),
      ("1Q under 59.5 · every game (control)", "1Q under 59.5 · every game (control) · incl. Nov 23 backfill"))
check("a rule with no backfilled entry keeps the plain name either way",
      B.line_name(state, "1Q", "under", "v1", pooled=True), "1Q under 59.5 · Nov 23 rules")
rows_ = NI.rows(state)
row = next(r for r in rows_ if r["name"] == "qlines_1Q_under")
check("no control is its own Rules row (2026-11-29): it sits inside the rule's row, live and with the backfill",
      (any(r["name"].endswith("_blind") for r in rows_), row["label"], row["a"]["n"], row["control"]["n"], row["read"]),
      (False, "1Q under 59.5 · Nov 23 rules", 1, 1, "1 of 10 · live 1–0 · incl. Nov 23 backfill 1–0"))
check("the live table names the rule the same way, its control beside it",
      [(it["name"], it["s"]["n"], it["c"]["n"]) for it in B.live_items(state)], [("1Q under 59.5 · Nov 23 rules", 1, 1)])
check("the margin rule sets are dated", (NL.WM_RULES[4], NL.WM_RULES[3], NL.WM_RULES[2], Y610.CONTROL_NAME),
      ("Nov 8 rules", "Nov 3 rules", "Nov 2 rules", "NBA margin YES · Nov 3 rules · 1-5 + 6-10 pooled (control)"))

print("\nthe built NBA page")
h = nba_pace_build.build()
pairs = named_records(h)
seen = {}
for n, r in pairs:
    seen.setdefault(n, set()).add(r)
clash = {n: sorted(r) for n, r in seen.items() if len(r) > 1}
check("rows that show a name and a record were found", len(pairs) > 20, True)
check("no two rows share a display name with different records", clash, {})
vis = re.sub(r"<!--.*?-->", "", h)
check("no Club 90 version numbers left in the copy", re.findall(r"· v[12]\b|\bv2 (?:cushion|value)\b", text(vis)), [])
check("no 'Version 2/3/4' headings left on the margin rows", re.findall(r"\bVersion [234]\b", text(vis)), [])
check("no name in the copy", bool(re.search(r"\bOlu\b", text(vis))), False)

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
