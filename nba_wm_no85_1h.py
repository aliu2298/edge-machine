"""NBA margin NO · first hour 85% · Nov 30 rules (2026-11-29, Olu via the coordinator: "yes send it to sandbox as paper"). Sandbox PAPER only:
no feed, no Production entry, no VPS or config change; the follower never reads it.

Pre-registered in docs/prereg_nba_wm_no85_1h_2026-11-29.md before its first slate (the night of 2026-11-30, ET). From the research at
~/edge-research/nba_wm_revival_2026-11-29 (the one WATCH row). No change to the rule after the first slate.

RULE
  entry   every KXNBAWINMARGIN bucket whose YES bid an hour before the scheduled tip is 5c or more with a bid-ask gap of 5c or less (the NO fade
          replay's entry read: pregame NO price P = 1 - YES bid, 10-95c, YES spread 5c or less, and its ask check). A resting post-only NO bid
          at 85% of P (rounded to the cent).
  window  the bid is live from the scheduled tip to tip + 60 minutes, then cancelled (clock time only).
  fills   on trade prints only, the NO fade replay's version 2 convention: a print strictly under the bid with 10+ contracts under it within an
          hour; a bid already crossed at the tip is no entry.
  exit    held to settlement. Equal stake per fill. At most two fills a game: the first two by fill time (ties by ticker).
It is a FILTER on nba_wm_nofade.py's replay (depth 0.85 is one of its DIPS; each fill carries its time), so there is no new engine and no new
ledger: the NO fade workflow already writes every fill this lane reads.

BLIND SET, beside it: the same 85% bid with no time limit, held, every fill (no cap), on the same games.
READ at 10 games with a fill, DECIDE at 30. STOP: at or under 0%, or behind the blind set, at 30 games with a fill; under 0.25 fills a game
once 30 games are read; a fill win rate under 76% at 50 fills.
"""
import collections
import datetime as dt
import math
import statistics

import nba_wm_nofade as N

LANE = "nba_wm_no85_1h"
SINCE = "2026-11-30"                       # the first slate after the merge (ET night)
_d = dt.date.fromisoformat(SINCE)
NAME = f"NBA margin NO · first hour 85% · {_d:%b} {_d.day} rules"
BLIND_NAME = f"NBA margin NO · 85% any time · {_d:%b} {_d.day} blind set"
PREREG = "docs/prereg_nba_wm_no85_1h_2026-11-29.md"
ANCHOR = "wm-no85-1h-row"
DEPTH = 0.85
KEY = N.vkey(DEPTH)
WINDOW_S = 3600
MAX_FILLS = 2
READ_N, DECIDE_N = 10, 30                   # games with a fill
MIN_FILLS_PER_GAME, FPG_AFTER_GAMES = 0.25, 30
MIN_WIN, WIN_AT_FILLS = 0.76, 50
EPS = 1e-9
# 2026-12-18 (Olu: "yes retire those eight"): retired at 15 games with a fill, below zero after fees, re-checked on Dec 18. No game from
# RETIRED_ON counts, for the lane or its blind set; the record is kept.
RETIRED_ON = "2026-12-18"
RETIRED_AT = 15
RETIRED_WHY = (f"Retired {RETIRED_ON}, decided at {RETIRED_AT} settled, negative after fees. Its record is kept; no new entries. "
               "Its blind set stops with it.")
RESEARCH = ("Research (not counted): first hour 85% held, before Nov 8 +13.8% on 97 games; held out Nov 8-27 +10.7% (z +1.9) on 63 games; "
            "clean Nov 19-27 +7.2% on 24 games. The 85% depth was picked after seeing Nov 8-18, and about 20 variants were read. WATCH.")


def entries(state):
    """The NO fade replay's games on this lane's fresh record (version 2 fill rules only)."""
    return [e for e in (state or {}).get("entries") or [] if SINCE <= e["night"] < RETIRED_ON and e.get("version") == N.VERSION]


def picks(e, first_hour=True, cap=MAX_FILLS):
    """[(row, fill)] of one game: the 85% fills that passed the ask check; with `first_hour`, filled within 60 minutes of the tip; the first
    `cap` by fill time (None: every fill)."""
    fs = [(f["fill_at"], r["id"], r, f) for r in e["buckets"] if r["ask"]["status"] == "verified" and (f := (r.get("fills") or {}).get(KEY))]
    if first_hour:
        fs = [x for x in fs if x[0] - e["tip"] <= WINDOW_S + EPS]
    fs.sort(key=lambda x: (x[0], x[1]))
    return [(r, f) for _t, _i, r, f in (fs[:cap] if cap else fs)]


def held(r, f):
    """Held to settlement: NO pays 1 when the bucket misses; the cost is the bid plus the maker fee."""
    return (1.0 if r["no_wins"] else 0.0) - f["cost"]


def fills(state, first_hour=True, cap=MAX_FILLS):
    """[dict(event, night, ret, ret_sold, won)] one per fill: ret is held to settlement, ret_sold the replay's sell back at the pregame price."""
    out = []
    for e in entries(state):
        for r, f in picks(e, first_hour, cap):
            out.append(dict(event=e["event"], night=e["night"], ret=held(r, f) / f["cost"], ret_sold=f["profit"] / f["cost"], won=bool(r["no_wins"])))
    return out


def stats(fs, games_read):
    """Equal stake per fill: return = the mean per-fill return after fees; z clustered by night (3+ nights); games = games with a fill."""
    if not fs:
        return dict(fills=0, games=0, won_games=0, roi=None, roi_sold=None, win=None, z=None, nights=0, games_read=games_read,
                    per_game=(0.0 if games_read else None))
    g = collections.defaultdict(float)
    for x in fs:
        g[x["event"]] += x["ret"]
    nm = collections.defaultdict(list)
    for x in fs:
        nm[x["night"]].append(x["ret"])
    means = [statistics.mean(v) for v in nm.values()]
    z = None
    if len(means) >= 3 and statistics.stdev(means) > 0:
        z = statistics.mean(means) / (statistics.stdev(means) / math.sqrt(len(means)))
    return dict(fills=len(fs), games=len(g), won_games=sum(1 for v in g.values() if v > 0), roi=statistics.mean(x["ret"] for x in fs),
                roi_sold=statistics.mean(x["ret_sold"] for x in fs), win=statistics.mean(1.0 if x["won"] else 0.0 for x in fs), z=z,
                nights=len(nm), games_read=games_read, per_game=len(fs) / games_read if games_read else None)


def summary(state=None):
    """(lane stats, blind stats, nights read) on the fresh record."""
    state = state if state is not None else N.load()
    es = entries(state)
    return stats(fills(state), len(es)), stats(fills(state, False, None), len(es)), sorted({e["night"] for e in es})


def span(nights):
    if not nights:
        return f"from {SINCE} · none read yet"
    return nights[0] if len(nights) == 1 else f"{nights[0]} to {nights[-1]}"


def record(s):
    """The record in the shape the NBA page reads: games with a fill, games won, the return after fees, z by night."""
    return dict(n=s["games"], won=s["won_games"], n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
                z_known=s["z"] is not None, unit="game")


def stop_text(a, b):
    """The pre-registered stop rules, in order; '' when none has fired."""
    if a["games"] >= DECIDE_N:
        if a["roi"] is None or a["roi"] <= 0:
            return f"stop: at or under 0% at {DECIDE_N} games with a fill"
        if b["roi"] is not None and a["roi"] < b["roi"]:
            return f"stop: behind the blind set at {DECIDE_N} games with a fill"
    if a["games_read"] >= FPG_AFTER_GAMES and (a["per_game"] or 0) < MIN_FILLS_PER_GAME:
        return f"stop: {a['per_game']:.2f} fills a game (under {MIN_FILLS_PER_GAME})"
    if a["fills"] >= WIN_AT_FILLS and (a["win"] or 0) < MIN_WIN:
        return f"stop: fills won {a['win'] * 100:.0f}% at {a['fills']} fills (under {MIN_WIN * 100:.0f}%)"
    return ""


def stage(a, b):
    s = stop_text(a, b)
    if s:
        return s
    if a["games"] >= DECIDE_N:
        return "decide"
    if a["games"] >= READ_N:
        return "read"
    return "early"


STOP_RULES = (f"Stop at {DECIDE_N} games with a fill if the return is at or under 0%, or behind the blind set; stop if fills run under "
              f"{MIN_FILLS_PER_GAME} a game once {FPG_AFTER_GAMES} games are read; stop if under {MIN_WIN * 100:.0f}% of fills win at {WIN_AT_FILLS} fills. "
              f"Review at {READ_N} games with a fill, decide at {DECIDE_N}.")
RULE_LINES = (
    "Entry: every win margin bucket whose YES bid an hour before the scheduled tip is 5c or more, with a bid-ask gap of 5c or less; "
    "rest a NO bid at 85% of the pregame NO price.",
    "Window: the bid is live from the scheduled tip to 60 minutes after it, then cancelled. Fills on trade prints only.",
    "Exit: held to settlement. Equal stake per fill, at most two fills a game. Sandbox, paper only.")


def _pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%".replace("-", "−")


def index_html(state=None):
    """The Sandbox page's index of this lane: ONE row, its blind set inside it (2026-11-29: a blind set is never its own row)."""
    if RETIRED_ON:                                           # 2026-12-18: retired; its row is in the NBA page's Retired block
        return ""
    a, b, nights = summary(state)
    body = (f'<tr data-lane="{LANE}"><td><b>{NAME}</b></td><td><a href="./nba.html#{ANCHOR}">NBA</a></td>'
            f'<td class="num">{a["won_games"]}/{a["games"]}</td><td class="num">{_pct(a["roi"])}</td><td>{span(nights)}</td>'
            f'<td class="num">{b["won_games"]}/{b["games"]} · {_pct(b["roi"])}</td>'
            f'<td>{stage(a, b)} · read at {READ_N}, decide at {DECIDE_N}</td></tr>')
    return ('<section id="wm-no85-1h-index"><h2>NBA margin NO · first hour 85%</h2><p class="shell-kicker">A resting NO bid at 85% of the pregame price, '
            f'live for the first hour after the tip, held · fresh from {SINCE} · beside it the same bid at any time (the blind set) · paper · not in Production</p>'
            '<div class="tbl"><table class="shadow-index"><tr><th>Lane</th><th>Page</th><th class="num">Won/games</th><th class="num">Return after fees</th>'
            '<th>Span</th><th class="num">Blind set: the same bid at any time</th><th>Status</th></tr>' + body + '</table></div></section>')
