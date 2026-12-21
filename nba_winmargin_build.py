"""The NBA page's "Win margin tracker" section (nba_winmargin.py): observation only, no buying or selling rule.

Read from data/nba_winmargin_tracker.json. Header-row tables (no <thead>), so sandbox_build.label_cells names each
cell for the phone cards. Never breaks the page: nba_pace_build wraps the call.
"""
import datetime as dt
import html as _h
import os

import nba_winmargin as W

COLS = ("Contracts", "Avg ask", "Reached 2x", "3x", "5x", "Held 10+ min", "Min to 2x", "Min above 2x",
        "Contracts at 2x+", "Won minus ask")


def esc(x):
    return _h.escape(str(x))


def pct(v):
    return "—" if v is None else f"{v * 100:.0f}%"


def num(v, d=0):
    return "—" if v is None else f"{v:.{d}f}"


def cells(s):
    if not s.get("n"):
        return '<td class="num">0</td>' + '<td class="num">—</td>' * (len(COLS) - 1)
    return (f'<td class="num">{s["n"]}</td><td class="num">{s["ask"] * 100:.0f}c</td><td class="num">{pct(s["r2"])}</td>'
            f'<td class="num">{pct(s["r3"])}</td><td class="num">{pct(s["r5"])}</td><td class="num">{pct(s["held"])}</td>'
            f'<td class="num">{num(s["first"])}</td><td class="num">{num(s["above"])}</td><td class="num">{num(s["vol"])}</td>'
            f'<td class="num">{s["edge"] * 100:+.1f}pp</td>')


def table(first_col, groups, rows, key):
    body = ""
    for g in groups:
        sel = [r for r in rows if key(r) == g]
        body += f'<tr><td><b>{esc(g)}</b></td>{cells(W.summarize(sel))}</tr>'
    body += f'<tr><td><i>All eligible</i></td>{cells(W.summarize(rows))}</tr>'
    return (f'<div class="tbl"><table><tr><th>{esc(first_col)}</th>' + "".join(f'<th class="num">{esc(c)}</th>' for c in COLS)
            + f"</tr>{body}</table></div>")


def halves_table(rows):
    body = ""
    for b in ("1-5", "6-10"):
        old, new = W.halves([r for r in rows if r["bucket"] == b])
        for name, s in (("Older half", old), ("Newer half", new)):
            cs = cells(s) if s else f'<td colspan="{len(COLS)}" class="mut">needs 4 contracts</td>'
            body += f'<tr><td><b>{esc(b)}</b></td><td>{name}</td>{cs}</tr>'
    return ('<div class="tbl"><table><tr><th>Bucket</th><th>Half</th>' + "".join(f'<th class="num">{esc(c)}</th>' for c in COLS)
            + f"</tr>{body}</table></div>")


def spark(r):
    """Where the price went, in words (the NBA page allows no inline SVG or style): the peak multiple and its minute
    from the tip, and the minutes at 2x or more."""
    pts = [(t, c / 100 / r["ask"]) for t, c, _n in r.get("path") or [] if t >= 0]
    if not pts:
        return '<span class="mut">—</span>'
    t, m = max(pts, key=lambda x: x[1])
    return f'peak {m:.1f}x at minute {t / 60:.0f}'


def last_night(rows):
    nights = sorted({r["night"] for r in rows})
    if not nights:
        return "", None
    night = nights[-1]
    sel = sorted([r for r in rows if r["night"] == night], key=lambda r: (r["tip"], r["event"], -(r["m"]["peak"])))
    body = ""
    for r in sel:
        m = r["m"]
        body += (f'<tr><td>{esc(r["event"].split("-", 1)[1][7:])}</td><td><b>{esc(r["team"])} {esc(r["bucket"])}</b> · {esc(r["side"])}</td>'
                 f'<td class="num">{r["ask"] * 100:.0f}c</td><td class="num">{m["peak"]:.1f}x</td>'
                 f'<td class="num">{num(m["first2"])}</td><td class="num">{num(m["above2"])}</td>'
                 f'<td>{"won" if r["won"] else "lost"}</td><td>{spark(r)}</td></tr>')
    return ('<div class="tbl"><table><tr><th>Game (away home)</th><th>Contract</th><th class="num">Entry ask</th><th class="num">Peak</th>'
            '<th class="num">Min to 2x</th><th class="num">Min above 2x</th><th>Result</th><th>Price path</th></tr>'
            + body + "</table></div>"), night


def spread_block(state):
    """The comeback-underdog spread line, a titled sub-card: the by-game table visible, the rest in a fold."""
    rows = W.eligible(state.get("spread_rows") or [])
    teams = ", ".join(sorted(W.COMEBACK))
    head = f'<h3 id="comeback-spread">Comeback underdog spread line</h3><p class="shell-kicker">observation only · {len(rows)} rungs</p>'
    if not rows:
        return f'<div class="tracker-sub">{head}<p class="sm mut">No underdog spread rung has been recorded yet.</p></div>'
    key = lambda r: "Comeback team as underdog" if r["comeback"] else "Other underdogs"
    gl = ""
    for g in ("Comeback team as underdog", "Other underdogs"):
        n, hit = W.by_game([r for r in rows if key(r) == g])
        gl += f'<tr><td><b>{esc(g)}</b></td><td class="num">{n}</td><td class="num">{hit}</td><td class="num">{pct(hit / n) if n else "—"}</td></tr>'
    return (f'<div class="tracker-sub">{head}'
            '<p class="sm">A game counts once: did any of the underdog\'s eligible spread rungs reach 2x?</p>'
            '<div class="tbl"><table><tr><th>Underdog</th><th class="num">Games</th><th class="num">Any rung reached 2x</th><th class="num">Share</th></tr>'
            f'{gl}</table></div>'
            '<details class="section-disclosure"><summary><b>Rung detail and how it is read</b><span>per-rung reach rates</span></summary>'
            '<p class="sm">The underdog\'s Kalshi spread rungs ("wins by over N"), read like the buckets: the ask an hour before the tip, '
            '5-35c with a spread of 5c or less, then every trade print. Comeback teams won 40% or more of the 2025-26 games they trailed at '
            f'half-time: {esc(teams)}. Nine games prove nothing; this line grows the sample.</p>'
            f'{table("Underdog", ("Comeback team as underdog", "Other underdogs"), rows, key)}</details></div>')


def summary_line(state=None):
    """The tracker's headline numbers for a collapsed summary line."""
    if state is None:
        state = W.load() if os.path.exists(W.PATH) else W.load("/nonexistent")
    rows = W.eligible(state.get("rows") or [])
    spread = W.eligible(state.get("spread_rows") or [])
    if not rows:
        return "no games yet"
    return f'{len(rows)} contracts · {len(state.get("seen") or {})} games since {state.get("since")} · {len(spread)} underdog spread rungs'


def section(state=None):
    if state is None:
        state = W.load() if os.path.exists(W.PATH) else W.load("/nonexistent")
    rows = W.eligible(state.get("rows") or [])
    games = len(state.get("seen") or {})
    last = state.get("last_run")
    if not rows:
        body = (f'<p class="sm mut">No game has been recorded yet since {esc(state.get("since"))}. The first rows appear after the '
                'first games finish.</p>')
        summ = "no games yet"
    else:
        lt, night = last_night(rows)
        summ = f'{len(rows)} contracts · {games} games since {state.get("since")}'
        body = (f'<p class="sm"><b>By bucket</b> · the margin bucket of the team named</p>{table("Bucket", W.BUCKETS, rows, lambda r: r["bucket"])}'
                f'<p class="sm"><b>Older and newer halves</b> · buckets 1-5 and 6-10, split by tip time</p>{halves_table(rows)}'
                f'<details class="section-disclosure"><summary><b>By favourite or underdog</b><span>the bucket team\'s pregame win share (55% or more, under 45%)</span></summary>'
                f'{table("Team", ("favourite", "toss-up", "underdog"), rows, lambda r: r["role"])}</details>'
                f'<details class="section-disclosure"><summary><b>By entry price</b><span>5-10c, 10-20c, 20-35c</span></summary>'
                f'{table("Entry ask", ("5-10c", "10-20c", "20-35c"), rows, lambda r: r["band"])}</details>'
                f'<details class="section-disclosure"><summary><b>Last night\'s games</b><span>{esc(night)} · each contract entry to peak, time above 2x</span></summary>{lt}</details>')
    return f"""<section id="tracker">
<h2>Win margin tracker</h2>
<p class="shell-kicker">Observation only — no buying or selling rule · paper · no orders · since {esc(state.get("since"))} · {esc(summ)}</p>
<details class="section-disclosure"><summary><b>How the tracker is read</b><span>entries, reach, fair rates</span></summary>
<p class="sm">Every game's bucket contracts (both teams: 1-5, 6-10, 11-20, 21+) are read at the ask one hour before the tip, then followed through every trade print. Only contracts with an entry ask of 5-35c and a spread of 5c or less count. The tip is the Kalshi game market's time minus 3 hours.</p>
<p class="sm">Reached means a trade at or after the tip printed at 2, 3 or 5 times the entry ask (a target above 99c is left out of that rate). At fair prices a contract reaches 2x about {W.FAIR[2] * 100:.0f}% of the time, 3x {W.FAIR[3] * 100:.0f}% and 5x {W.FAIR[5] * 100:.0f}%. Held 10+ min is the share that stayed at 2x or more for ten minutes or longer. Min to 2x, Min above 2x and Contracts at 2x+ are medians over the contracts that reached 2x. Won minus ask is the share that settled yes less the average ask paid.</p></details>
{body}
{spread_block(state)}
<p class="sm mut">Last read {esc(last or 'not yet')}{(' · ' + esc(state['error'])) if state.get('error') else ''}.</p>
</section>"""


def place(html, state=None):
    """Put the section directly above Upcoming (so under the cheap-side card). Never breaks the page."""
    try:
        import sandbox_build
        sec = sandbox_build.label_cells(section(state))
        at = html.find('<section id="matchups"')
        if at < 0:
            at = html.find("<section id=", html.find("<main"))
        return html[:at] + sec + html[at:] if at >= 0 else html
    except Exception:                                           # noqa: BLE001
        return html
