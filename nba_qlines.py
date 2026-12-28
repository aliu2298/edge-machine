#!/usr/bin/env python3
"""NBA quarter lines: Sandbox PAPER lane (Olu via the coordinator, 2026-11-23). Pre-registration: docs/nba_qlines_2026-11-23.md.

Six sections (1Q 2Q 3Q 4Q 1H 2H), each with an OVER line and an UNDER line on Kalshi's game-total series. A TRACKER rebuilds each team's season hit rate
at every line from ESPN's period scores, only from games already played. A GATE, checked at the entry read: a team qualifies on a line when its hit rate on
games before tonight is 90% or better over 10+ games; either team qualifying makes the game ONE entry. The entry is the Kalshi ask 15-40 minutes before
the tip (over = YES ask, under = NO at 1 - YES bid), spread 5c or less, taker fee, held to settlement. Each lane has a BLIND control: the same line in every
game that night with the same rung rule. Nothing is placed anywhere.
"""
import collections
import datetime as dt
import json
import math
import os
import sys
import urllib.parse
from zoneinfo import ZoneInfo

import daily_track as D
import fillsim as F
import nba_spotter as S
import settle_only

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, "data", "nba_qlines")
GAMES_PATH = os.path.join(DATA, "games.json")
PATH = os.path.join(ROOT, "data", "nba_qlines_ledger.json")
VERSION = "nba-qlines-v1"
REGISTERED = "2026-11-23"
ET = ZoneInfo("America/New_York")
SEASON_START = "2026-10-20"

# The lines are config: a change is a new registration (the rows keep the line they were entered at).
LINES = {
    "1Q": dict(series="KXNBA1QTOTAL", periods=(1,), over=51.5, under=59.5),
    "2Q": dict(series="KXNBA2QTOTAL", periods=(2,), over=50.5, under=63.5),
    "3Q": dict(series="KXNBA3QTOTAL", periods=(3,), over=53.5, under=64.5),
    "4Q": dict(series="KXNBA4QTOTAL", periods=(4,), over=48.5, under=62.5),
    "1H": dict(series="KXNBA1HTOTAL", periods=(1, 2), over=104.5, under=119.5),
    "2H": dict(series="KXNBA2HTOTAL", periods=(3, 4), over=100.5, under=115.5, ot=True),   # Kalshi's 2H total counts overtime (checked on settled games)
}
SECTIONS = tuple(LINES)
DIRS = ("over", "under")
THRESHOLD = 0.90          # hit rate to qualify
MIN_GAMES = 10            # games played before the rate counts
MAX_SPREAD = 0.05
WINDOW_MIN = (15, 40)     # minutes before tip: the read target is about 30
OFFSETS = (0, 1, 2, 3)    # points from the configured line, in the HARDER direction only
REVIEW_AT = (10, 30)
EPS = 1e-9
MAX_PER_RUN = 60
NAMES = {"1Q": "1st quarter", "2Q": "2nd quarter", "3Q": "3rd quarter", "4Q": "4th quarter", "1H": "1st half", "2H": "2nd half"}


def lane(sec, d, blind=False):
    return f"qlines_{sec}_{d}" + ("_blind" if blind else "")


ALL_LANES = tuple(lane(s, d, b) for s in SECTIONS for d in DIRS for b in (False, True))

# ---- v2 (2026-11-25, pre-registration docs/club_v2_2026-11-25.md): the same gate and read as v1, but the rung is chosen by how much the team clears the line by.
#   v2_cushion  the hardest listed, quotable rung at or past the v1 line that a qualifying team still clears at the club rate (THRESHOLD) over V2_MIN_GAMES+ games.
#   v2_value    among the rungs a qualifying team clears at the club rate (V2_MIN_GAMES+ games), the one with the biggest (hit rate - cost), only if V2_VALUE_MIN+.
# v1 keeps running unchanged; its blind control is also v2's control. Rule ids nba_qlines_v2_<section>_<direction>_<cushion|value>.
V2_KINDS = ("cushion", "value")
V2_MIN_GAMES = 10
V2_VALUE_MIN = 0.05
V2_LANES = tuple(f"nba_qlines_v2_{s}_{d}_{k}" for s in SECTIONS for d in DIRS for k in V2_KINDS)


def lane_v2(sec, d, kind):
    return f"nba_qlines_v2_{sec}_{d}_{kind}"


# ---- retirements and fades (2026-12-03, Olu: "setup the fade for the control and filtered version -- ensure the naming carries it --- retire the
# losing negative lanes"). Paper only. The retired over rules log no entry of their own from FADE_FROM; each keeps computing its selection so its
# fade has picks. A fade is NO on the exact contract the over rule (or its every-game control) would have bought, at the NO ask (1 minus the YES
# bid where no NO ask is quoted), in the same read window and under the same 5c spread gate, held to settlement, taker fee. Fresh record from
# FADE_FROM (the first live-read night); nothing before it counts. The live 2H over every-game pair (qlines_2H_over_blind) is untouched.
FADE_FROM = "2026-12-03"
OVER_RETIRED = {lane("1H", "over"), lane("1Q", "over"), lane("2Q", "over"), lane("3Q", "over"), lane("4Q", "over")} | {
    lane_v2(s, "over", k) for s in ("1H", "1Q", "2Q", "3Q") for k in V2_KINDS}
RETIRED_WHY = ("Retired 2026-12-03: a losing over rule whose every-game control also loses; its picks are now faded "
               "(NO on the same contract) on a fresh record.")
# 2026-12-04 (Olu via the coordinator): the three 4Q under filtered rules retire with their final records. The filter picks worse than every game
# and misses the 90% hit bar. They log no entry from UNDER4Q_RETIRED_ON; open picks still settle. The 4Q under every-game control keeps running.
# ONE fade of their games (cushion and value pick the same games): YES on the contract the 4Q under rule would have bought NO on, at the YES ask,
# same window and 5c spread gate, held to settlement, taker fee. Fresh record from UNDER4Q_FADE_FROM (pre-registered in
# docs/prereg_nba_4q_under_fade_2026-12-04.md); its 16 earlier games are in-sample and never count. Its control is the every-game 4Q over.
UNDER4Q_RETIRED_ON = "2026-12-04"
UNDER4Q_FADE_FROM = "2026-12-05"
UNDER4Q_RETIRED = {lane("4Q", "under"), lane_v2("4Q", "under", "cushion"), lane_v2("4Q", "under", "value")}
UNDER4Q_RETIRED_WHY = ("Retired 2026-12-04: the 90% filter picks worse than every game (the every-game control is about break-even) and misses "
                       "the 90% hit bar. Its games are now faded (YES on the same contract) on a fresh record.")
# 2026-12-10 (Olu via the coordinator: "retire the ones with over 10 entries and are negative"): two 2Q under filtered rules and three every-game
# fades, each 10+ settled and below zero after fees when re-checked on Dec 10. Then (Olu, same day: "Proceed to retire") eight more below zero
# after fees under 10 settled, retired early on review. None logs an entry from DEC10_RETIRED_ON; open picks still settle. The plain every-game
# controls keep running.
DEC10_RETIRED_ON = "2026-12-10"
DEC10_DECIDED_AT = {lane("2Q", "under"): 18, lane_v2("2Q", "under", "cushion"): 15, f"qlines_fade_{lane('2Q', 'over', True)}": 19,
                    f"qlines_fade_{lane('4Q', 'over', True)}": 15, f"qlines_fade_{lane('1H', 'over', True)}": 20}     # settled when decided
DEC10_EARLY_AT = {lane("3Q", "under"): 9, lane_v2("2Q", "under", "value"): 8, lane("2H", "over"): 8, "qlines_2Q_under_cheap": 7,
                  lane("1H", "under"): 7, lane_v2("3Q", "under", "cushion"): 6, f"qlines_fade_{lane('4Q', 'under')}": 6,
                  lane_v2("1H", "under", "cushion"): 5}                                                               # retired early on review
DEC10_AT = {**DEC10_DECIDED_AT, **DEC10_EARLY_AT}
# 2026-12-11 (Olu, Dec 10 late: "yes retire those three"): three more at 10+ settled and below zero after fees. No entry from DEC11_RETIRED_ON.
DEC11_RETIRED_ON = "2026-12-11"
DEC11_DECIDED_AT = {f"qlines_fade_{lane('1H', 'over')}": 11, f"qlines_fade_{lane_v2('1H', 'over', 'value')}": 10,
                    lane_v2("2H", "over", "cushion"): 11}                                                           # settled when decided
# 2026-12-12 (Olu: "yes retire it"): the 1Q under 60c lane at 13 settled, below zero after fees. No entry from DEC12_RETIRED_ON.
DEC12_RETIRED_ON = "2026-12-12"
DEC12_DECIDED_AT = {"qlines_1Q_under_cheap": 13}
# 2026-12-18 (Olu: "yes retire those eight"): four more at 10+ settled and below zero after fees, re-checked on Dec 18. No entry from
# DEC18_RETIRED_ON. The every-game controls keep running.
DEC18_RETIRED_ON = "2026-12-18"
DEC18_DECIDED_AT = {"qlines_1H_under_cheap": 10, f"qlines_fade_{lane_v2('1H', 'over', 'cushion')}": 15, lane_v2("4Q", "over", "value"): 16,
                    lane_v2("4Q", "over", "cushion"): 15}                                                           # settled when decided
# 2026-12-22 (Olu via the coordinator: "Retire 1Q over"): the plain 1Q over fade at 10 settled and below zero after fees. No entry from
# DEC22_RETIRED_ON. Its value and cushion sisters (their own source rules, their own rows) and the every-game 1Q fade keep running.
DEC22_RETIRED_ON = "2026-12-22"
DEC22_DECIDED_AT = {f"qlines_fade_{lane('1Q', 'over')}": 10}                                                    # settled when decided
# 2026-12-28 (Olu: "yes, retire 2H over filtered value"): the 2H over value rule, already off Production since Dec 25, at 44 settled. No entry from
# DEC28_RETIRED_ON. The every-game 2H over control is its own row and keeps running.
DEC28_RETIRED_ON = "2026-12-28"
DEC28_DECIDED_AT = {lane_v2("2H", "over", "value"): 44}                                                          # settled when decided
LATE_WHY = {lane_v2("2H", "over", "value"): "worse than betting every game, negative after 44"}                  # its own reason, in place of the usual line
LATE_DECIDED = {**{x: DEC11_RETIRED_ON for x in DEC11_DECIDED_AT}, **{x: DEC12_RETIRED_ON for x in DEC12_DECIDED_AT},
                **{x: DEC18_RETIRED_ON for x in DEC18_DECIDED_AT}, **{x: DEC22_RETIRED_ON for x in DEC22_DECIDED_AT},
                **{x: DEC28_RETIRED_ON for x in DEC28_DECIDED_AT}}
LATE_DECIDED_AT = {**DEC11_DECIDED_AT, **DEC12_DECIDED_AT, **DEC18_DECIDED_AT, **DEC22_DECIDED_AT, **DEC28_DECIDED_AT}
LATE_ON = {**{x: DEC10_RETIRED_ON for x in DEC10_AT}, **LATE_DECIDED}    # lane -> first night with no entry
DEC10_RULES = {x for x in LATE_ON if x in ALL_LANES or x in V2_LANES}          # the filtered rules among the Dec 10 and Dec 11 retirements
FADE_RETIRED = {x for x in LATE_ON if x.startswith("qlines_fade_")}
UNDER2Q_RETIRED = DEC10_RULES                                                       # (name kept from the first five)


def dec10_why(ln):
    if ln in LATE_WHY:
        return f"Retired {LATE_ON[ln]}: {LATE_WHY[ln]}. Its record is kept; no new entries."
    if ln in LATE_DECIDED:
        return f"Retired {LATE_DECIDED[ln]}, decided at {LATE_DECIDED_AT[ln]} settled, negative after fees. Its record is kept; no new entries."
    if ln in DEC10_EARLY_AT:
        return f"Retired 2026-12-10 at {DEC10_EARLY_AT[ln]} settled, negative after fees, retired early on review. Its record is kept; no new entries."
    return f"Retired 2026-12-10, decided at {DEC10_DECIDED_AT[ln]} settled, negative after fees. Its record is kept; no new entries."


RETIRED = OVER_RETIRED | UNDER4Q_RETIRED | DEC10_RULES
RETIRED_ON = {**{x: FADE_FROM for x in OVER_RETIRED}, **{x: UNDER4Q_RETIRED_ON for x in UNDER4Q_RETIRED},
              **LATE_ON}
FADE_CONTROL_SECTIONS = ("1H", "1Q", "2Q", "3Q", "4Q")          # the every-game over controls that are faded (2H over is live in Production: not faded)


def retired_why(ln):
    """The retired reason of a lane, or None while it runs."""
    if ln in LATE_ON:
        return dec10_why(ln)
    return UNDER4Q_RETIRED_WHY if ln in UNDER4Q_RETIRED else RETIRED_WHY if ln in OVER_RETIRED else None


def fade_lane(src):
    """The fade lane of a source lane: the every-game control (qlines_<sec>_over_blind) or a retired filtered rule."""
    return f"qlines_fade_{src}"


UNDER4Q_FADE_SOURCE = lane("4Q", "under")
FADE_SOURCES = tuple(lane(s, "over", True) for s in FADE_CONTROL_SECTIONS) + tuple(sorted(OVER_RETIRED)) + (UNDER4Q_FADE_SOURCE,)
FADE_LANES = tuple(fade_lane(x) for x in FADE_SOURCES)


def fade_from(src):
    """The first night a fade's record counts."""
    return UNDER4Q_FADE_FROM if src == UNDER4Q_FADE_SOURCE else FADE_FROM


# 2026-12-04 (Olu: "yes send it"): two new paper lanes on the every-game 1H and 1Q under controls, entered only when the under's entry price (the NO
# price paid, 1 minus the YES bid) is below CHEAP_MAX. Same game, rung, read window, spread gate and fee as the control; held to settlement. Fresh
# records from CHEAP_FROM, no backfill. Pre-registration: docs/prereg_nba_qlines_under_cheap_2026-12-04.md. Control: the matching every-game lane.
CHEAP_FROM = "2026-12-05"
CHEAP_MAX = 0.60
CHEAP = {("1H", "under"): "qlines_1H_under_cheap", ("1Q", "under"): "qlines_1Q_under_cheap", ("2Q", "under"): "qlines_2Q_under_cheap"}
CHEAP_LANES = tuple(CHEAP.values())
# 2026-12-04 (Olu, NBA review, task 12): the 2Q under every game below 80c, built the same way, its own cap and start night.
# Pre-registration: docs/prereg_nba_qlines_2q_under_cheap_2026-12-04.md.
CHEAP_CAP = {"qlines_1H_under_cheap": CHEAP_MAX, "qlines_1Q_under_cheap": CHEAP_MAX, "qlines_2Q_under_cheap": 0.80}
CHEAP_START = {"qlines_1H_under_cheap": CHEAP_FROM, "qlines_1Q_under_cheap": CHEAP_FROM, "qlines_2Q_under_cheap": "2026-12-05"}


def cheap_row(blind, night):
    """The cheap lane's copy of an every-game control row, or None (another section, before the lane's start night, or the price at its cap or more)."""
    ln = CHEAP.get((blind["section"], blind["direction"]))
    if not ln or night < CHEAP_START[ln] or blind["price"] >= CHEAP_CAP[ln] - 1e-9:
        return None
    if ln in LATE_ON and night >= LATE_ON[ln]:            # 2026-12-10: the 2Q under 80c lane retired early on review
        return None
    return dict(blind, id=f"{ln}:{blind['ticker']}", rule=ln, status="open", matches=blind["id"])


def fee(p):
    return F.fee(p)


def cost(p):
    return p + fee(p)


def lane_label(sec, d, blind=False):
    return f"{NAMES[sec]} {d} {LINES[sec][d]}" + (" · blind control" if blind else "")


# ---------------------------------------------------------------- state
def empty():
    return {"version": VERSION, "registered": REGISTERED, "rules": {k: {"picks": []} for k in ALL_LANES + V2_LANES + FADE_LANES + CHEAP_LANES}, "looks": {}, "runs": [], "schedule": [],
            "last_run": None, "error": None}


def load(path=PATH):
    if os.path.exists(path):
        with open(path) as f:
            st = json.load(f)
        for k in ALL_LANES + V2_LANES + FADE_LANES + CHEAP_LANES:
            st.setdefault("rules", {}).setdefault(k, {"picks": []})
        return st
    return empty()


def save(state, path=PATH):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def load_games(path=GAMES_PATH):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"games": []}


def save_games(doc, path=GAMES_PATH):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(doc, f, separators=(",", ":"))
    os.replace(tmp, path)


def night_of(tip):
    return tip.astimezone(ET).date().isoformat()


# ---------------------------------------------------------------- the pulls (ESPN period scores)
def game_from_event(e):
    """One finished regular-season game from the scoreboard: {id, t, day, home, away, ls: {team: [period points]}} or None."""
    c = e["competitions"][0]
    if e.get("season", {}).get("type") != 2 or c["status"]["type"]["name"] != "STATUS_FINAL":
        return None
    ls, home, away = {}, None, None
    for t in c["competitors"]:
        ab = t["team"]["abbreviation"]
        pts = [int(float(x.get("value", 0))) for x in sorted(t.get("linescores") or [], key=lambda x: x.get("period", 0))]
        ls[ab] = pts
        if t["homeAway"] == "home":
            home = ab
        else:
            away = ab
    if not home or not away or any(len(v) < 4 for v in ls.values()):
        return None
    tip = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
    return dict(id=str(e["id"]), t=tip.timestamp(), day=night_of(tip), home=home, away=away, ls=ls)


def refresh_games(doc, now, get=S.espn_get, limit=MAX_PER_RUN):
    """Add every finished game from the day before the last stored day to today (ET). Returns (new, errors)."""
    have = {g["id"] for g in doc["games"]}
    last_day = max((g["day"] for g in doc["games"]), default=SEASON_START)
    d = dt.date.fromisoformat(last_day) - dt.timedelta(days=1)
    today = now.astimezone(ET).date()
    new, errs = 0, []
    while d <= today:
        try:
            evs = get(S.ESPN_SB % d.strftime("%Y%m%d")).get("events", [])
        except Exception as e:                                       # noqa: BLE001
            errs.append(f"scoreboard {d}: {str(e)[:60]}")
            d += dt.timedelta(days=1)
            continue
        for e in evs:
            try:
                g = game_from_event(e)
            except Exception as ex:                                  # noqa: BLE001
                errs.append(f"event {e.get('id')}: {str(ex)[:60]}")
                continue
            if g and g["id"] not in have:
                doc["games"].append(g)
                have.add(g["id"])
                new += 1
        d += dt.timedelta(days=1)
    doc["games"].sort(key=lambda g: (g["t"], g["id"]))
    return new, errs


# ---------------------------------------------------------------- the tracker
def total(game, periods, ot=False):
    """The game's combined points over the given regulation periods (1-4), plus every overtime period when ot; None if a period is missing."""
    s = 0
    for ab in (game["home"], game["away"]):
        v = game["ls"].get(ab) or []
        if len(v) < max(periods):
            return None
        s += sum(v[p - 1] for p in periods) + (sum(v[4:]) if ot else 0)
    return s


def hit(game, sec, d):
    """True/False: did the game land on the over (above) or under (below) side of the configured line; None if unscorable."""
    cfg = LINES[sec]
    t = total(game, cfg["periods"], cfg.get("ot", False))
    if t is None:
        return None
    return t > cfg[d] if d == "over" else t < cfg[d]


def team_rows(games, sec, d, before=None, threshold=THRESHOLD, min_games=MIN_GAMES):
    """{team: dict(hits, n, rate, qualifies, since)} from the games played (before the night `before`, an ISO date, when given).
    `since` is the night a team's current qualifying run began: the first night after the game that put it over the bar."""
    played = collections.defaultdict(list)
    for g in sorted(games, key=lambda g: (g["t"], g["id"])):
        if before is not None and g["day"] >= before:
            continue
        h = hit(g, sec, d)
        if h is None:
            continue
        for ab in (g["home"], g["away"]):
            played[ab].append((g["day"], h))
    out = {}
    for team, seq in played.items():
        hits = n = 0
        since, ok_prev = None, False
        for i, (day, h) in enumerate(seq):
            n += 1
            hits += 1 if h else 0
            ok = n >= min_games and hits / n >= threshold - EPS
            if ok and not ok_prev:
                since = day                      # qualified after this game; eligible from the next night
            if not ok:
                since = None
            ok_prev = ok
        out[team] = dict(hits=hits, n=n, rate=hits / n if n else None, qualifies=ok_prev, since=since if ok_prev else None)
    return out


# ---------------------------------------------------------------- Kalshi markets
def event_teams(m):
    suf = m["event_ticker"].split("-")[1][7:]
    return S.K2E.get(suf[:3], suf[:3]), S.K2E.get(suf[3:], suf[3:])      # (away, home)


def kalshi_markets(day_tags, fetch=D.get):
    """{section: [market]}: open markets of each section's series for events dated in day_tags (e.g. '26NOV23')."""
    out = {}
    for sec, cfg in LINES.items():
        v, cur = [], None
        for _ in range(4):
            r = fetch(f"markets?series_ticker={cfg['series']}&status=open&limit=1000" + (f"&cursor={urllib.parse.quote(cur, safe='')}" if cur else ""))
            v += r.get("markets") or []
            cur = r.get("cursor")
            if not cur or not r.get("markets"):
                break
        out[sec] = [m for m in v if m["event_ticker"].split("-")[1][:7] in day_tags]
    return out


def pick_rung(markets, g, sec, d):
    """The rung for one game, section and direction: (row or None, why). The configured line if listed, else the nearest listed rung 1-3 points away in the
    HARDER direction only (higher for an over, lower for an under). The nearest listed rung is used; a bad quote on it is no entry."""
    mine = [m for m in markets.get(sec, []) if event_teams(m) == (g["away"], g["home"]) and m.get("floor_strike") is not None]
    if not mine:
        return None, "no market"
    L = LINES[sec][d]
    sign = 1 if d == "over" else -1
    by = {round(float(m["floor_strike"]), 2): m for m in mine}
    for off in OFFSETS:
        m = by.get(round(L + sign * off, 2))
        if m is None:
            continue
        bid, ask = D.number(m.get("yes_bid_dollars")), D.number(m.get("yes_ask_dollars"))
        if bid is None or ask is None or not 0 < ask < 1 or not 0 <= bid <= ask:
            return None, "no quote"
        if ask - bid > MAX_SPREAD + EPS:
            return None, "wide"
        price = ask if d == "over" else round(1 - bid, 4)
        if not 0 < price < 1:
            return None, "no quote"
        return dict(ticker=m["ticker"], rung=float(m["floor_strike"]), offset=off, bid=bid, ask=ask, price=price, side="yes" if d == "over" else "no",
                    no_ask=D.number(m.get("no_ask_dollars"))), None
    return None, "no rung within 3 points"


# ---------------------------------------------------------------- entries
def due(games, now, looks):
    if settle_only.on():
        return []
    lo, hi = WINDOW_MIN
    return [g for g in games if g["id"] not in looks and lo <= (g["tip"] - now).total_seconds() / 60 <= hi]


def _row(sec, d, blind, g, night, rung, now, extra):
    ln = lane(sec, d, blind)
    return dict(id=f"{ln}:{rung['ticker']}", rule=ln, section=sec, direction=d, night=night, game=f"{g['away']} @ {g['home']}", game_id=g["id"],
                start=g["tip"].isoformat(), ticker=rung["ticker"], line=LINES[sec][d], rung=rung["rung"], offset=rung["offset"], side=rung["side"],
                bid=rung["bid"], ask=rung["ask"], price=rung["price"], no_ask=rung.get("no_ask"), entered=now.isoformat(),
                lead_min=round((g["tip"] - now).total_seconds() / 60, 1), status="open", **extra)


def fade_price(rung):
    """The NO ask on the over contract: quoted NO ask, else 1 minus the YES bid. None when it is not a price."""
    na = rung.get("no_ask")
    px = na if na is not None and 0 < na < 1 else round(1 - rung["bid"], 4)
    return px if 0 < px < 1 else None


def fade_row(src_row, night):
    """The fade of one row (a control's, or a retired rule's selection) on the same contract: NO at the NO ask for an over row, YES at the YES ask
    for an under row. None before the fade's start night or without a price."""
    src = src_row["rule"]
    if src not in FADE_SOURCES or night < fade_from(src):
        return None
    if src_row.get("direction") == "under":
        side, px = "yes", src_row.get("ask")
        if px is None or not 0 < px < 1:
            return None
    else:
        side, px = "no", fade_price(src_row)
        if px is None:
            return None
    fl = fade_lane(src)
    return dict(src_row, id=f"{fl}:{src_row['ticker']}", rule=fl, side=side, price=px, faded_from=src, status="open")


def _place(state, row, night, new):
    """Log a row: a retired rule logs nothing from its retire night, its fade (if it has one) takes the row instead; a faded control logs its own
    row and its fade's."""
    src = row["rule"]
    retired = src in RETIRED and night >= RETIRED_ON[src]
    if not retired:
        state["rules"][src]["picks"].append(row)
        new.append(row["id"])
    if (retired or src.endswith("_blind")) and src in FADE_SOURCES:
        f = fade_row(row, night)
        if f and not (f["rule"] in FADE_RETIRED and night >= LATE_ON[f["rule"]]):    # 2026-12-10 / 12-11: retired fades log nothing
            state["rules"][f["rule"]]["picks"].append(f)
            new.append(f["id"])


def look_many(state, games_doc, due_games, markets, now, tag=None):
    """Enter the lane and blind rows of every game read in this run. Returns the new row ids. `tag` (the one-off Nov 23 backfill's
    backfilled / source fields) is merged into every row and look this call writes."""
    tag = tag or {}
    new = []
    for g in due_games:
        night = night_of(g["tip"])
        skips = collections.Counter()
        entered = collections.Counter()
        seen = 0
        for sec in SECTIONS:
            for d in DIRS:
                rung, why = pick_rung(markets, g, sec, d)
                if rung is None:
                    skips[f"{sec} {d}: {why}"] += 1
                    continue
                seen += 1
                rows = team_rows(games_doc["games"], sec, d, before=night)
                qual = [t for t in (g["home"], g["away"]) if (rows.get(t) or {}).get("qualifies")]
                info = {t: f"{rows[t]['hits']}/{rows[t]['n']}" for t in (g["home"], g["away"]) if t in rows}
                blind = _row(sec, d, True, g, night, rung, now, dict(teams=info, **tag))
                _place(state, blind, night, new)
                entered[f"{sec} {d} blind"] += 1
                ch = cheap_row(blind, night)
                if ch:
                    state["rules"][ch["rule"]]["picks"].append(ch)
                    new.append(ch["id"])
                    entered[f"{sec} {d} cheap"] += 1
                if qual:
                    pk = _row(sec, d, False, g, night, rung, now, dict(qualifying=qual, teams=info, matches=blind["id"], **tag))
                    _place(state, pk, night, new)
                    entered[f"{sec} {d}"] += 1
        new += v2_entries(state, games_doc, g, night, markets, now, tag)
        if seen or now >= g["tip"] - dt.timedelta(minutes=WINDOW_MIN[0] + 1):
            state["looks"][g["id"]] = dict(at=now.isoformat(), game=f"{g['away']} @ {g['home']}", night=night, priced=seen, skipped=dict(skips),
                                           entered=dict(entered), lead_min=round((g["tip"] - now).total_seconds() / 60, 1), **tag)
    return new


# ---------------------------------------------------------------- v2 entries
def team_totals(games, sec, before):
    """{team: [combined totals]} of the games played before the night `before` (ISO date)."""
    cfg = LINES[sec]
    out = collections.defaultdict(list)
    for g in games:
        if g["day"] >= before:
            continue
        t = total(g, cfg["periods"], cfg.get("ot", False))
        if t is None:
            continue
        out[g["home"]].append(t)
        out[g["away"]].append(t)
    return out


def team_rate(totals, line, d):
    """(hit rate, games) of a team's prior totals at `line`: above it for an over, below it for an under."""
    n = len(totals)
    if not n:
        return None, 0
    return sum(1 for t in totals if (t > line if d == "over" else t < line)) / n, n


def usable_rungs(markets, g, sec, d):
    """The game's quotable rungs for one direction: [dict(rung, ticker, bid, ask, price, side)], spread 5c or less, any line."""
    out = []
    for m in markets.get(sec, []):
        if event_teams(m) != (g["away"], g["home"]) or m.get("floor_strike") is None:
            continue
        bid, ask = D.number(m.get("yes_bid_dollars")), D.number(m.get("yes_ask_dollars"))
        if bid is None or ask is None or not 0 < ask < 1 or not 0 <= bid <= ask or ask - bid > MAX_SPREAD + EPS:
            continue
        price = ask if d == "over" else round(1 - bid, 4)
        if not 0 < price < 1:
            continue
        out.append(dict(rung=float(m["floor_strike"]), ticker=m["ticker"], bid=bid, ask=ask, price=price, side="yes" if d == "over" else "no",
                        no_ask=D.number(m.get("no_ask_dollars"))))
    return sorted(out, key=lambda r: r["rung"])


def v2_choose(rungs, per_team, line, d, bar=THRESHOLD, min_games=V2_MIN_GAMES, value_min=V2_VALUE_MIN):
    """(cushion pick, value pick) over the qualifying teams' own records. per_team: {team: [prior totals]}. A pick is dict(rung (the rung dict), team, rate, games, value).
    Cushion: the hardest rung at or past `line` the team still clears at `bar`; the harder of the teams'. Value: the biggest (hit rate - cost) among cleared rungs, at least value_min."""
    sign = 1 if d == "over" else -1
    cush, val = None, None
    for team, totals in per_team.items():
        for r in rungs:
            rate, n = team_rate(totals, r["rung"], d)
            if n < min_games or rate is None or rate < bar - EPS:
                continue
            if (r["rung"] - line) * sign >= -EPS and (cush is None or (r["rung"] - cush["rung"]["rung"]) * sign > EPS):
                cush = dict(rung=r, team=team, rate=rate, games=n, value=rate - cost(r["price"]))
            v = rate - cost(r["price"])
            if v >= value_min - EPS and (val is None or v > val["value"] + EPS):
                val = dict(rung=r, team=team, rate=rate, games=n, value=v)
    return cush, val


def v2_entries(state, games_doc, g, night, markets, now, tag=None):
    """The v2 rows of one game read: for every section and direction with a qualifying team (v1's gate), the cushion and the value rung."""
    tag = tag or {}
    new = []
    for sec in SECTIONS:
        history = None
        for d in DIRS:
            rows = team_rows(games_doc["games"], sec, d, before=night)
            qual = [t for t in (g["home"], g["away"]) if (rows.get(t) or {}).get("qualifies")]
            if not qual:
                continue
            rungs = usable_rungs(markets, g, sec, d)
            if not rungs:
                continue
            if history is None:
                history = team_totals(games_doc["games"], sec, night)
            cush, val = v2_choose(rungs, {t: history.get(t, []) for t in qual}, LINES[sec][d], d)
            for kind, pick in (("cushion", cush), ("value", val)):
                if not pick:
                    continue
                r = pick["rung"]
                sign = 1 if d == "over" else -1
                rung = dict(ticker=r["ticker"], rung=r["rung"], offset=round((r["rung"] - LINES[sec][d]) * sign, 2), bid=r["bid"], ask=r["ask"], price=r["price"], side=r["side"])
                ln = lane_v2(sec, d, kind)
                row = _row(sec, d, False, g, night, rung, now, dict(kind=kind, team=pick["team"], rate=round(pick["rate"], 4), games=pick["games"], value=round(pick["value"], 4),
                                                                  v1_line=LINES[sec][d], **tag))
                row.update(id=f"{ln}:{r['ticker']}", rule=ln, no_ask=r.get("no_ask"))
                _place(state, row, night, new)
    return new


def fill_actuals(state, games_doc):
    """Every lane row's (v1 and v2, not the controls) actual total and 'cleared by' (actual minus the rung, signed for the direction: positive is a win), from the played games."""
    byid = {g["id"]: g for g in games_doc["games"]}
    for ln in tuple(l for l in ALL_LANES if not l.endswith("_blind")) + V2_LANES:
        for p in state["rules"].get(ln, {}).get("picks", []):
            if p.get("actual") is not None or p.get("status") not in ("won", "lost"):
                continue
            g = byid.get(p["game_id"])
            cfg = LINES[p["section"]]
            t = total(g, cfg["periods"], cfg.get("ot", False)) if g else None
            if t is not None:
                p["actual"] = t
                p["cleared"] = round((t - p["rung"]) * (1 if p["direction"] == "over" else -1), 1)


# ---------------------------------------------------------------- settle
def settle_row(row, payout):
    """payout is 1 or 0 for YES. The side bought pays 1 - payout for a NO. profit is dollars a contract after fees; ret a fraction of the cost."""
    px = row["price"]
    c = cost(px)
    pay = payout if row["side"] == "yes" else 1.0 - payout
    row["fee_in"] = round(fee(px), 4)
    row["payout"] = pay
    row["profit"] = round(pay - c, 4)
    row["ret"] = round(row["profit"] / c, 4)
    row["status"] = "won" if pay == 1 else "lost"
    return row


def settle(state, now, fetch=D.get):
    errs = []
    for ln in state["rules"].values():
        for row in ln["picks"]:
            if row["status"] != "open":
                continue
            if now < dt.datetime.fromisoformat(row["start"]) + dt.timedelta(hours=2):
                continue
            try:
                mk = fetch("markets/" + urllib.parse.quote(row["ticker"], safe="")).get("market", {})
                px = D.payout(mk)
                if px is None:
                    continue
                if 0 < px < 1:                                           # a scalar settlement is no result: left out of every record
                    row.update(status="void", payout=px, settled=now.isoformat())
                    continue
                settle_row(row, float(px))
                row["settled"] = now.isoformat()
            except Exception as e:                                   # noqa: BLE001
                errs.append(row["id"] + ": " + str(e)[:80])
    return errs


# ---------------------------------------------------------------- the record
def stats(picks):
    """n settled, won, open, return on cost, mean price, nights."""
    done = [p for p in picks if p.get("profit") is not None]
    out = dict(n=len(done), won=sum(1 for p in done if p["profit"] > 0), open=sum(1 for p in picks if p["status"] == "open"), ret=None, price=None, nights=0)
    if done:
        out["ret"] = sum(p["profit"] for p in done) / sum(cost(p["price"]) for p in done)
        out["price"] = sum(p["price"] for p in done) / len(done)
        out["nights"] = len({p["night"] for p in done})
    return out


def status_text(n):
    if n < REVIEW_AT[0]:
        return f"{n} of {REVIEW_AT[0]} settled · read at {REVIEW_AT[0]}"
    if n < REVIEW_AT[1]:
        return f"{n} settled · first read ({REVIEW_AT[0]}) due · next at {REVIEW_AT[1]}"
    return f"{n} settled · second read ({REVIEW_AT[1]}) due"


# ---------------------------------------------------------------- the one-off backfill of the first slate (2026-11-23)
# Club 90 was pre-registered before the Nov 23 tips but its first slate took no live read (the GitHub cron missed every window). That one night is
# recorded from Kalshi's 1-minute candles at tip-30, through the lane's OWN code path (team_rows before the night, pick_rung, MAX_SPREAD, the
# offsets, the blind controls, look_many). Every row says so: backfilled true, source "candles@tip-30". There is no general switch: the date is fixed.
BACKFILL_DAY = "2026-11-23"
BACKFILL_SOURCE = "candles@tip-30"
BACKFILL_LEAD_MIN = 30
BACKFILL_LOOKBACK_H = 6


def candle_quote(candles, at_ts):
    """(bid, ask) from the last 1-minute candle ending at or before at_ts (+1 minute) with a two-sided closing quote, else None. A candle is written
    when the quote or a trade changes, so the last one at or before the moment is the quote standing then."""
    best = None
    for c in sorted(candles or [], key=lambda c: c.get("end_period_ts") or 0):
        end = c.get("end_period_ts")
        if not end or end > at_ts + 60:
            continue
        px = lambda k: D.number(((c.get(k) or {}).get("close_dollars", (c.get(k) or {}).get("close")))) if isinstance(c.get(k), dict) else None   # noqa: E731
        b, a = px("yes_bid"), px("yes_ask")
        if b is not None and a is not None:
            best = (b, a)
    return best


def settled_markets(day_tags, fetch=D.get):
    """{section: [market]}: the settled markets of each section's series for events dated in day_tags."""
    out = {}
    for sec, cfg in LINES.items():
        v, cur = [], None
        for _ in range(6):
            r = fetch(f"markets?series_ticker={cfg['series']}&status=settled&limit=1000" + (f"&cursor={urllib.parse.quote(cur, safe='')}" if cur else ""))
            v += r.get("markets") or []
            cur = r.get("cursor")
            if not cur or not r.get("markets"):
                break
        out[sec] = [m for m in v if m["event_ticker"].split("-")[1][:7] in day_tags]
    return out


def candle_markets(markets, g, target, fetch=D.get):
    """The game's markets with their YES bid and ask set to the candle quote at `target` (a datetime); a market with no candle quote gets none, so
    pick_rung logs it exactly as a live read with no quote would."""
    ts = int(target.timestamp())
    out = {}
    for sec, ms in markets.items():
        mine = [m for m in ms if event_teams(m) == (g["away"], g["home"])]
        by_event = {}
        for m in mine:
            by_event.setdefault(m["event_ticker"], []).append(m)
        out[sec] = []
        for ev, group in by_event.items():
            try:
                d = fetch(f"series/{LINES[sec]['series']}/events/{ev}/candlesticks?start_ts={ts - BACKFILL_LOOKBACK_H * 3600}&end_ts={ts + 60}&period_interval=1")
                cs = dict(zip(d.get("market_tickers") or [], d.get("market_candlesticks") or []))
            except Exception:                                       # noqa: BLE001
                cs = {}
            for m in group:
                q = candle_quote(cs.get(m["ticker"]), ts)
                out[sec].append(dict(m, yes_bid_dollars=None if q is None else q[0], yes_ask_dollars=None if q is None else q[1]))
    return out


def backfill_slate(state, games_doc, now=None, day=BACKFILL_DAY, fetch=D.get):
    """The one-off: record the games of BACKFILL_DAY (and only that day) at tip-30 from candles, then settle normally. Games already read live are left
    alone. Returns the new row ids. Any other `day` is refused."""
    if day != BACKFILL_DAY:
        raise ValueError(f"the backfill is for {BACKFILL_DAY} only")
    now = now or dt.datetime.now(dt.timezone.utc)
    games = [g for g in games_doc["games"] if g["day"] == BACKFILL_DAY]
    if not games:
        return []
    tag = dict(backfilled=True, source=BACKFILL_SOURCE)
    tips = {g["id"]: dt.datetime.fromtimestamp(g["t"], dt.timezone.utc) for g in games}
    tags = {S.day_tag(dt.date.fromisoformat(BACKFILL_DAY))}
    markets = settled_markets(tags, fetch)
    new = []
    for g in sorted(games, key=lambda g: (g["t"], g["id"])):
        if g["id"] in state["looks"]:
            continue
        tip = tips[g["id"]]
        target = tip - dt.timedelta(minutes=BACKFILL_LEAD_MIN)
        game = dict(id=g["id"], tip=tip, home=g["home"], away=g["away"])
        new += look_many(state, games_doc, [game], candle_markets(markets, game, target, fetch), target, tag=tag)
    state["backfill"] = dict(day=BACKFILL_DAY, source=BACKFILL_SOURCE, at=now.isoformat(), games=len(games), rows=len(new))
    return new


# ---------------------------------------------------------------- run
def slate(now, get=S.espn_get):
    """Games not yet started with the tip inside the next day: [dict(id, tip, home, away)]."""
    out = {}
    for d in {now.astimezone(ET).date(), (now + dt.timedelta(hours=20)).astimezone(ET).date(), now.date()}:
        for e in get(S.ESPN_SB % d.strftime("%Y%m%d")).get("events", []):
            c = e["competitions"][0]
            if e.get("season", {}).get("type") != 2 or c["status"]["type"]["name"] != "STATUS_SCHEDULED":
                continue
            tip = dt.datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            out[str(e["id"])] = dict(id=str(e["id"]), tip=tip, home=next(t["team"]["abbreviation"] for t in c["competitors"] if t["homeAway"] == "home"),
                                     away=next(t["team"]["abbreviation"] for t in c["competitors"] if t["homeAway"] == "away"))
    return sorted(out.values(), key=lambda g: (g["tip"], g["id"]))


def run(state, games_doc, now=None, get=S.espn_get, fetch=D.get):
    """One pass: new finals into the played games, entries for games 15-40 minutes from tip, then settle. Returns (new row ids, errors)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    for k in ALL_LANES + V2_LANES + FADE_LANES + CHEAP_LANES:
        state["rules"].setdefault(k, {"picks": []})
    errs, new, nnew = [], [], 0
    try:
        nnew, e = refresh_games(games_doc, now, get)
        errs += e
    except Exception as e:                                           # noqa: BLE001
        errs.append(f"games refresh: {str(e)[:80]}")
    try:
        games = slate(now, get)
    except Exception as e:                                           # noqa: BLE001
        games = []
        errs.append(f"slate: {str(e)[:80]}")
    state["schedule"] = [g["tip"].isoformat() for g in games]
    todo = due(games, now, state["looks"])
    if todo:
        try:
            tags = {S.day_tag(g["tip"].astimezone(ET).date()) for g in todo}
            new += look_many(state, games_doc, todo, kalshi_markets(tags, fetch), now)
            state["last_live_read"] = now.isoformat()           # live reads only: a backfill or a settle pass never moves it
        except Exception as e:                                       # noqa: BLE001
            errs.append(f"entries: {str(e)[:100]}")
    settle_errs = settle(state, now, fetch)
    record_settle_errors(state, settle_errs, now)
    fill_actuals(state, games_doc)
    state["last_settle"] = now.isoformat()
    state["last_run"] = now.isoformat()
    state["games_through"] = max((g["day"] for g in games_doc["games"]), default=None)
    state["error"] = "; ".join(errs)[:1000] or None
    state["runs"] = (state.get("runs") or [])[-50:] + [dict(at=now.isoformat(), new=len(new), due=len(todo), games=nnew)]
    return new, errs + settle_errs


def record_settle_errors(state, errs, now):
    """2026-12-23: a pick whose settlement could not be read stays open and is read again on the next pass. It is NOT the ledger's `error`:
    that field marks the entry read as failed, and every Production feed built from this ledger then drops its open picks. The failures are
    kept here instead, each with the time it was first seen, and raised by --status (the daily health check) and the Control Center."""
    before = {e["id"]: e.get("since") for e in state.get("settle_errors") or []}
    state["settle_errors"] = [dict(id=i, since=before.get(i) or now.isoformat(), error=msg)
                              for i, _s, msg in (e.partition(": ") for e in errs)]


def settle_status(state):
    """(word, detail) for the health report: amber while any pick's settlement read is failing."""
    bad = state.get("settle_errors") or []
    if not bad:
        return "green", "every due settlement was read on the last pass"
    first = min(e["since"] for e in bad)[:16].replace("T", " ")
    return "amber", (f"{len(bad)} pick{'s' if len(bad) != 1 else ''} could not be settled on the last pass (since {first}Z): "
                     f"{bad[0]['error'][:80]}; other picks and the feeds are unaffected, retried every pass")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--status" in argv:                                # one line for the health report; reads only
        print("- %s · NBA quarter lines settlement · %s" % settle_status(load()))
        return 0
    now = dt.datetime.now(dt.timezone.utc)
    games_doc = load_games()
    state = load()
    if "--backfill-2026-11-23" in argv:                 # the one-off (no other date exists)
        refresh_games(games_doc, now)
        new = backfill_slate(state, games_doc, now)
        errs = settle(state, now)
        record_settle_errors(state, errs, now)
        state["last_settle"] = now.isoformat()
        state["error"] = None
        save(state)
        save_games(games_doc)
        print("nba_qlines backfill", state["backfill"], "new", len(new), "errors", errs)
        return 0
    new, errs = run(state, games_doc, now)
    save(state)
    save_games(games_doc)
    print("nba_qlines", state["runs"][-1], "new", new, "errors", errs)
    if state.get("settle_errors"):
        print("::warning title=NBA quarter lines settlement::" + settle_status(state)[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
