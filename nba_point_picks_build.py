"""The NBA page's "NBA point picks" row (2026-12-29): a training log under the Rules table, in the table's own columns and details design.

Not a betting rule: its W–L, ROI and control cells are dashes and it is no part of nba_page's rows, so no count or total sees it."""
import datetime as dt
import html as _h
from zoneinfo import ZoneInfo

import nba_point_picks as N

CT = ZoneInfo("America/Chicago")
RECENT = 20


def esc(x):
    return _h.escape(str(x))


def _n(x, sign=False, d=1):
    return f"{x:{'+' if sign else ''}.{d}f}".replace("-", "−")


def _pc(x):
    return f"{x * 100:.0f}%"


def _day(d):
    return f"{dt.date.fromisoformat(d):%b %-d}"


def _time(hm):
    return dt.datetime.strptime(hm, "%H:%M").strftime("%-I:%M %p")


def _side(x):
    return f"{_n(x['avg'])} points (within 5: {_pc(x['within'][0])}, 10: {_pc(x['within'][1])}, 15: {_pc(x['within'][2])}; leans {_n(x['bias'], True)})" if x else "—"


def facts(st):
    s = N.summary(st["picks"])
    c, f = s["closer"], s["far"]
    teams = ", ".join(f"{z} {_n(a, d=0)} ({_n(b, True, 0)}, {n} games)" for z, a, b, n in s["teams"]) or "too early (5+ games a team)"
    first = min((r["date"] for r in st["picks"]), default=None)
    return [("What it is", "A training log, not a betting rule: our total points pick for each game against Kalshi's line. Nothing is bet."),
            ("Graded", f"{s['graded']} of {N.READ_AT} for the first read, {N.DECIDE_AT} for the decision · {s['open']} open"),
            ("Our average miss", _side(s["ours"])),
            ("Kalshi's average", _side(s["kalshi"])),
            ("Who was closer", f"us {c['us']}, Kalshi {c['kalshi']}, tie {c['tie']}" if s["compared"] else "—"),
            ("4+ points apart", f"us {f['us']}, Kalshi {f['kalshi']}, tie {f['tie']} ({f['n']} games)" if f["n"] else "no graded game yet"),
            ("3-clue games", f"{s['clue3'][0]} of {s['clue3'][1]} finished 210–250" if s["clue3"][1] else "no graded game yet"),
            ("Most misread", teams),
            ("Not locked", f"{len(st['missed'])} game{'s' if len(st['missed']) != 1 else ''} missed before the tip"),
            ("How it works", f"Locked once a game, in the last {N.LOCK_MIN} minutes before the tip, and never changed. The model is frozen from last season. Kalshi's line is read "
                             f"10 minutes before the tip. Useful only if our average miss is below Kalshi's, or we are closer more than half the time when 4+ points apart."
                             + (f" First picks {_day(first)}." if first else ""))]


def _table(cls, head, rows, empty):
    body = "".join("<tr>" + "".join(f'<td{" class=\"num\"" if i in num else ""}>{esc(c)}</td>' for i, c in enumerate(r)) + "</tr>" for r, num in rows)
    ths = "".join(f'<th{" class=\"num\"" if n else ""}>{esc(h)}</th>' for h, n in head)
    return f'<div class="tbl"><table class="{cls}"><thead><tr>{ths}</tr></thead><tbody>{body or f"<tr><td colspan=\"{len(head)}\" class=\"mut\">{esc(empty)}</td></tr>"}</tbody></table></div>'


def tables(st, now):
    today = now.astimezone(CT).strftime("%Y-%m-%d")
    key = lambda r: (r["date"], r["tip_ct"], r["away"])        # noqa: E731
    game = lambda r: f"{r['away']} at {r['home']}"             # noqa: E731
    locked = [((f"{_day(r['date'])}, {_time(r['tip_ct'])}", game(r), r["pick"], r["kalshi_now"] or "—", f"{r['clues']} of 3", _time(r["locked_ct"][-5:])), (2, 3, 4))
              for r in sorted(st["picks"], key=key) if not r["final"] or r["date"] == today]
    done = [(r, (f"{_day(r['date'])}", game(r), r["pick"], r["kalshi_line"] or "—", r["final"], _n(float(r["our_miss"]), True, 0),
                 _n(float(r["kalshi_miss"]), True) if r["kalshi_miss"] else "—", {"us": "us", "kalshi": "Kalshi", "tie": "tie"}.get(r["closer"], "—"))) for r in st["picks"] if r["final"]]
    done += [(m, (f"{_day(m['date'])}", game(m), "missed", "—", "—", "—", "—", "—")) for m in st["missed"]]
    done = [(c, (2, 3, 4, 5, 6)) for _r, c in sorted(done, key=lambda x: key(x[0]), reverse=True)[:RECENT]]
    return ('<h3 class="sm">Locked picks</h3>'
            + _table("nba-pp-locked", (("Tip", 0), ("Game", 0), ("Our pick", 1), ("Kalshi at lock", 1), ("Clues", 1), ("Locked", 0)), locked,
                     f"No open pick. Each game is locked in the last {N.LOCK_MIN} minutes before its tip.")
            + f'<h3 class="sm">Recent results</h3><p class="sm mut">Latest {RECENT}. A miss is the final total minus the pick or the line.</p>'
            + _table("nba-pp-results", (("Date", 0), ("Game", 0), ("Our pick", 1), ("Kalshi's line", 1), ("Final", 1), ("Our miss", 1), ("Kalshi's miss", 1), ("Closer", 0)), done,
                     "No graded pick yet."))


def block(now, st=None):
    st = st if st is not None else N.load_state()
    n = N.summary(st["picks"])["graded"]
    read = f"{n} / {N.READ_AT}" if n < N.READ_AT else f"{n} / {N.DECIDE_AT}" if n < N.DECIDE_AT else str(n)
    cell = lambda label, v: f'<span class="sp-cell num" data-l="{label}">{v}</span>'      # noqa: E731
    dl = "".join(f"<dt>{esc(k)}</dt><dd>{esc(v)}</dd>" for k, v in facts(st))
    return ('<div class="sp-line nba-group-line" data-group="Training log"><span class="sp-cell sp-c-name"><b>Training log</b>'
            '<span class="sm mut"> · not a rule, not counted</span></span></div>'
            f'<details class="sp-rule nba-simple" id="nba-point-picks" data-source="nba_point_picks" data-log="1" data-stage="sandbox"><summary class="sp-line is-simple">'
            f'<span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span><b class="sp-name" title="{N.NAME}">{N.NAME}</b>'
            '<span class="sp-badges"><span class="badge stage">training log</span></span><span class="sr-only"> · Details</span></span>'
            + cell("W–L", "—") + cell("ROI", "—") + cell("Control W–L", "—") + cell("Control ROI", "—") + cell("Settled", read)
            + f'</summary><div class="sp-details-body"><dl class="sp-params nba-facts">{dl}</dl>{tables(st, now)}</div></details>')
