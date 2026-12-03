"""NBA margin YES 6-10 · Nov 29 rules: a Sandbox PAPER lane (2026-11-28, Olu: "track the 6-10 only YES rule in sandbox").

Pre-registered in docs/prereg_nba_wm_yes_610_2026-11-29.md before the first entry. The version 3 YES split rule (the 10-20c ask an hour
before the tip, spread 5c or less, the tracker's ask check, half at 2x and half at 3x on prints strictly through the target from the tip,
the rest held) restricted to the 6-10 bucket. It is nba_wm_v4.run with RULE_610, the same engine, fees and fills as the version 3 YES paper
lane (data/nba_wm_v3paper.json).

Hindsight, NOT counted: on the version 3 paper nights 2026-11-08 to 2026-11-27, 6-10 was +5.3% on 130 entries and 1-5 −12.6% on 136.
Fresh record from SINCE; read at 10 settled entries, judge at 30. The control is the full version 3 YES paper rule (1-5 + 6-10, pooled)
over the same nights. Own ledger data/nba_wm_yes610.json. Paper only: nothing here places an order.
"""
import json
import os

import chaos_replay as C
import nba_winmargin as W
import nba_wm_v4 as V4

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "nba_wm_yes610.json")
PREREG = "docs/prereg_nba_wm_yes_610_2026-11-29.md"
LANE = "nba_wm_yes_610"
VERSION = "wm-yes-610-nov29"
NAME = "NBA margin YES 6-10 · Nov 29 rules"
CONTROL_NAME = "NBA margin YES · Nov 3 rules · 1-5 + 6-10 pooled (control)"
REGISTERED = "2026-11-28"
SINCE = "2026-11-29"                       # the Nov 29 (ET) slate
RETIRED_ON = "2026-12-03"                  # 2026-12-03 (Olu: retire the losing lanes): no night from then is taken; the final record stays
READ_N, JUDGE_N = 10, 30
HINDSIGHT = ("Hindsight, not counted: the Nov 3 rules' paper nights 2026-11-08 to 2026-11-27 split by bucket, 6-10 +5.3% on 130 entries, "
             "1-5 −12.6% on 136. The bucket was picked after seeing them.")
RULE_610 = dict(V4.RULE_V3, lane=LANE, version=VERSION, path=PATH, since=SINCE, buckets=("6-10",))


def load(path=None):
    return V4.load(path, RULE_610)


def run(state, tracker, now=None):
    """Retired 2026-12-03: only tracker rows from nights before RETIRED_ON are replayed, so nothing new is taken; the rows already on the ledger stay."""
    rows = [r for r in (tracker or {}).get("rows") or [] if str(r.get("night", "")) < RETIRED_ON]
    return V4.run(state, dict(tracker or {}, rows=rows), now, RULE_610)


def retired_reason(rs):
    s = C.stats(rs)
    return f"Retired {RETIRED_ON}: a losing lane, {s['won']}–{s['n'] - s['won']} on its fresh record ({_pct(s['roi'])} after fees); final record kept."


def rows(state):
    """The lane's settled entries (every tracker row is a settled game)."""
    return [r for r in V4.yes_rows(state or {"rows": {}}) if SINCE <= r["night"] < RETIRED_ON]


def control_rows(v3p, nights):
    """The version 3 YES paper rows (1-5 and 6-10 pooled) on `nights`: the control over the same nights."""
    return [r for r in V4.yes_rows(v3p or {"rows": {}}) if r["night"] in nights]


def span(rs):
    """The record's date span: "from SINCE (none settled yet)" or "first night to last night"."""
    nights = sorted({r["night"] for r in rs})
    if not nights:
        return f"from {SINCE} · none settled yet"
    return nights[0] if len(nights) == 1 else f"{nights[0]} to {nights[-1]}"


def record(rs):
    """The record in the shape the page reads (per entry): n, won, ROI after fees, z by night."""
    s = C.stats(rs)
    return dict(n=s["n"], won=s["won"], n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
                z_known=s["z"] is not None, unit="entry")


def stage(n):
    if n >= JUDGE_N:
        return "judge"
    if n >= READ_N:
        return "read"
    return "early"


def summary(state, v3p):
    """(lane rows, control rows, lane stats, control stats) on the same nights."""
    rs = rows(state)
    cs = control_rows(v3p, {r["night"] for r in rs})
    return rs, cs, C.stats(rs), C.stats(cs)


def _pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%".replace("-", "−")


def index_html(state=None, v3p=None):
    """The Sandbox page's index of this lane: one row for the lane and one for its pooled control, linking to the row on the NBA page."""
    state = state if state is not None else load()
    v3p = v3p if v3p is not None else V4.load(None, V4.RULE_V3)
    rs, cs, a, c = summary(state, v3p)
    body = (f'<tr data-lane="{LANE}"><td><b>{NAME}</b></td><td><a href="./nba.html#wm-yes-610-row">NBA</a></td>'
            f'<td class="num">{a["won"]}/{a["n"]}</td><td class="num">{_pct(a["roi"])}</td><td>{span(rs)}</td>'
            f'<td class="num">{c["won"]}/{c["n"]} · {_pct(c["roi"])}</td>'
            f'<td>{stage(a["n"])} · read at {READ_N}, judge at {JUDGE_N}</td></tr>')
    # The control sits inside the lane's row (2026-11-29, Olu: a control is never its own row).
    return ('<section id="wm-yes-610-index"><h2>NBA margin YES 6-10</h2><p class="shell-kicker">The Nov 3 YES split on the 6-10 bucket only, '
            f'fresh from {SINCE} · its control is the full Nov 3 rule (1-5 + 6-10, pooled) on the same nights · paper · not in Production</p>'
            '<div class="tbl"><table class="shadow-index"><tr><th>Lane</th><th>Page</th><th class="num">Won/entries</th><th class="num">Return after fees</th>'
            '<th>Span</th><th class="num">Control: 1-5 + 6-10 pooled, same nights</th><th>Status</th></tr>' + body + '</table></div></section>')


def main(argv=None):
    st = load()
    try:
        with open(W.PATH) as f:
            tracker = json.load(f)
        run(st, tracker)
        st["error"] = None
    except Exception as e:                                       # noqa: BLE001
        st["error"] = (type(e).__name__ + ": " + str(e))[:300]
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, PATH)
    print("nba_wm_yes610", LANE, "rows", len(st["rows"]), "since", st["since"], st.get("observations"), "error", st.get("error"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
