"""soccer_btts_lanes: three BTTS Sandbox PAPER lanes by league (2026-12-28; Olu: "okay build it on sandbox, and we will check back
after 10 entries", relayed by the Coordinator). Spec frozen in ~/edge-research/epl_btts_jumps_2026-12-27/SANDBOX_SPEC.md.

  btts_seriea_cs   "Serie A BTTS YES · favourite on clean sheets · sell +20c"
                   Serie A. The favourite kept a clean sheet in each of its last 2+ matches. Buy BTTS YES at the ask; a resting sale at
                   ask + 20c counts as filled only when a trade prints at least 1c ABOVE it after kickoff (through the market's
                   window, kickoff + 3.5h); otherwise held to settlement.
  btts_epl_leaky   "EPL BTTS NO · leaky favourite, weaker team strikes first"
                   Premier League. The weaker team scored the first goal in 50%+ of its last 10 AND the favourite conceded in 80%+ of
                   its last 10. Buy BTTS NO at the NO ask (1 - the YES bid), held.
  btts_laliga_quiet "La Liga BTTS YES · both quiet at this venue"
                   La Liga. The home team scored in 60% or fewer of its last 5 HOME matches AND the away team scored in 60% or fewer of
                   its last 5 AWAY matches. Buy BTTS YES at the ask, held.

SHARED DEFINITIONS (the spec's, frozen)
  ONE ENTRY A MATCH. The price point is the last quote at or before 5 minutes before ESPN's kickoff (1-minute candles, bid and ask both
  printed), spread 5c or less; bought at the real ask (YES ask, or NO ask = 1 - YES bid). The Sandbox reads each settled match once,
  after the fact, so "the quote at kickoff - 5 min" is exact.
  FAVOURITE = the team with the higher win-market bid/ask middle at that same moment (tie = home); the weaker team is the other.
  FORM = that league's completed matches before kickoff (ESPN; last season included), at least 5 earlier matches per team ("last 10" =
  up to the 10 most recent). A match with no quote, a wide spread or too little form is logged as a skip and counts for nothing.
  FEES = taker 0.07 p (1 - p) on the entry; the resting sale's maker fee 0.0175 p (1 - p). Settled on Kalshi's result.
  CONTROL (inside each lane's row) = the same league, the same trade, every match that has form and a valid quote but does NOT meet
  the setup, logged in the same ledger on the same dates.

RECORD: fresh from REGISTERED: only matches that kick off at or after it count; nothing is replayed. One row per match, ROI per entry
after fees, "won" = the entry returned money after fees. Review at 10 settled setup entries PER LANE. Backtest figures are research,
never in the record. Paper only: no order is placed and nothing here feeds a Production list or any order feed.

Own ledger data/soccer_btts_lanes_ledger.json plus the ESPN form cache data/soccer_btts_history.json, read hourly by
.github/workflows/soccer-btts.yml.
"""
import datetime as dt
import json
import math
import os
import statistics as stat
import sys

import chaos_lanes as CL
import chaos_replay as C
import daily_track as D
import nhl_goal_lanes as NG
import soccer_p4_lanes as P

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "soccer_btts_lanes_ledger.json")
HIST_PATH = os.path.join(ROOT, "data", "soccer_btts_history.json")
VERSION = "soccerbtts-v1"
REGISTERED = "2026-12-30T00:00:00Z"        # a match that kicks off before this does not count (the lanes merge before it)
SINCE = "2026-12-30"
UTC = dt.timezone.utc
ESPN = {"SERIEA": "ita.1", "EPL": "eng.1", "LALIGA": "esp.1"}
HISTORY_FROM = dt.date(2025, 8, 1)          # last season is form for teams that were in the league
QUOTE_BACK_S = 300                          # the price point: kickoff - 5 min
CANDLE_BACK_S, CANDLE_FWD_S = 7500, 12600   # candle window around kickoff (the reference track's)
MAX_SPREAD = 0.05
MIN_FORM = 5
SELL_X = 0.20
SELL_ABOVE = 0.0099                         # a trade must print at least 1c above the resting sale
TAKER_K, MAKER_K = 0.07, 0.0175
REVIEW_N = 10
MAX_MATCHES_PER_RUN = 40
SKIP_AFTER_D = 3


def fee(p, k=TAKER_K):
    return k * p * (1 - p)


# ------------------------------------------------------------------ the three setups (frozen; reference code: form.py, f1.py)
def _run(games, f):
    n = 0
    for g in reversed(games):
        if not f(g):
            break
        n += 1
    return n


def prof(games, ts, venue):
    """One team's form before `ts` (form.py prof()): None with fewer than 5 earlier matches."""
    x = [g for g in games if g["ts"] < ts - 7200]
    if len(x) < MIN_FORM:
        return None
    l10 = x[-10:]
    v = [g for g in x if g["v"] == venue][-5:]
    rate = lambda S, f: (sum(map(f, S)) / len(S)) if S else None      # noqa: E731
    return dict(n=len(l10), co10=rate(l10, lambda g: g["ga"] > 0), ff10=rate(l10, lambda g: g["first"]),
                sv=rate(v, lambda g: g["gf"] > 0), run_cs=_run(x, lambda g: g["ga"] == 0))


def setup_cs(rec):
    f = rec["profs"][rec["fav"]]
    return f["run_cs"] >= 2


def setup_leaky(rec):
    weak = rec["profs"]["away" if rec["fav"] == "home" else "home"]
    f = rec["profs"][rec["fav"]]
    return weak["ff10"] is not None and weak["ff10"] >= 0.5 and f["co10"] is not None and f["co10"] >= 0.8


def setup_quiet(rec):
    h, a = rec["profs"]["home"]["sv"], rec["profs"]["away"]["sv"]
    return h is not None and a is not None and h <= 0.6 and a <= 0.6


LANES = [
    dict(lane="btts_seriea_cs", label="Serie A BTTS YES · favourite on clean sheets · sell +20c", lg="SERIEA", side="yes", sell=True,
         setup=setup_cs, market="BTTS YES, Serie A",
         words="Serie A. The favourite kept a clean sheet in each of its last 2 or more matches. Buy BTTS YES at the ask; a resting sale 20c "
               "above the ask counts as filled only when a trade prints at least 1c above it after kickoff, otherwise held to settlement.",
         research="Backtest, research only: +20% on 35 matches (2025-26), then +22% on 10 (2026-27). Found by searching about 45 setups a "
                  "league: a lead, not proof."),
    dict(lane="btts_epl_leaky", label="EPL BTTS NO · leaky favourite, weaker team strikes first", lg="EPL", side="no", sell=False,
         setup=setup_leaky, market="BTTS NO, Premier League",
         words="Premier League. The weaker team scored the first goal in 50% or more of its last 10 matches AND the favourite conceded in "
               "80% or more of its last 10. Buy BTTS NO at the NO ask, held to settlement.",
         research="Backtest, research only: +31% on 30 matches (2025-26), then +16% on 27 (2026-27). Found by searching about 45 setups a "
                  "league: a lead, not proof."),
    dict(lane="btts_laliga_quiet", label="La Liga BTTS YES · both quiet at this venue", lg="LALIGA", side="yes", sell=False,
         setup=setup_quiet, market="BTTS YES, La Liga",
         words="La Liga. The home team scored in 60% or fewer of its last 5 HOME matches AND the away team scored in 60% or fewer of its "
               "last 5 AWAY matches. Buy BTTS YES at the ask, held to settlement.",
         research="Backtest, research only: +25% on 20 matches (2025-26), then +17% on 17 (2026-27). Found by searching about 45 setups a "
                  "league: a lead, not proof."),
]
BY_LANE = {c["lane"]: c for c in LANES}
LEAGUE_NAME = {"SERIEA": "Serie A", "EPL": "Premier League", "LALIGA": "La Liga"}


# ------------------------------------------------------------------ ESPN form history
def _iso(s):
    t = D.instant(s)
    return t.timestamp() if t else None


def empty_history():
    return {lg: dict(through=None, games={}) for lg in ESPN}


def load_history(path=HIST_PATH):
    try:
        with open(path) as f:
            h = json.load(f)
    except FileNotFoundError:
        h = {}
    for lg, v in empty_history().items():
        h.setdefault(lg, v)
    return h


def _game_of(ev):
    comp = (ev.get("competitions") or [{}])[0]
    if "FULL" not in str(((comp.get("status") or ev.get("status") or {}).get("type") or {}).get("name") or ""):
        return None
    side = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    if "home" not in side or "away" not in side or not ev.get("date"):
        return None
    hid, aid = str((side["home"].get("team") or {}).get("id")), str((side["away"].get("team") or {}).get("id"))
    try:
        hs, as_ = int(side["home"].get("score")), int(side["away"].get("score"))
    except (TypeError, ValueError):
        return None
    first = None
    for q in comp.get("details") or []:
        if q.get("scoringPlay"):
            first = "h" if str((q.get("team") or {}).get("id")) == hid else "a"
            break
    return dict(id=str(ev.get("id")), date=ev["date"], hid=hid, aid=aid, h=side["home"]["team"].get("displayName"),
                hshort=side["home"]["team"].get("shortDisplayName"), a=side["away"]["team"].get("displayName"),
                ashort=side["away"]["team"].get("shortDisplayName"), hs=hs, as_=as_, first=first)


def refresh_history(hist, now, get_json=None):
    """Add every completed match of the three leagues up to today (re-reading the last 5 days). Returns the error list."""
    get_json = get_json or CL._get_json
    errors = []
    for lg, slug in ESPN.items():
        h = hist[lg]
        d0 = HISTORY_FROM if not h["through"] else dt.date.fromisoformat(h["through"]) - dt.timedelta(days=5)
        top = now.date() + dt.timedelta(days=1)
        d = d0.replace(day=1)
        ok = True
        while d <= top:             # ESPN's site.web scoreboard answers month queries (dates=YYYYMM), not day ranges
            body = get_json(f"{CL.ESPN_SITE}/soccer/{slug}/scoreboard?dates={d:%Y%m}&limit=300")
            if not body or "events" not in body:
                errors.append(f"{lg} history {d:%Y-%m}")
                ok = False
                break
            for ev in body.get("events") or []:
                g = _game_of(ev)
                if g:
                    h["games"][g["id"]] = g
            d = (d.replace(day=28) + dt.timedelta(days=5)).replace(day=1)
        if ok:
            h["through"] = now.date().isoformat()
    return errors


def team_games(hist_lg, tid):
    """One team's completed matches, oldest first, in form.py's shape."""
    out = []
    for g in hist_lg["games"].values():
        ts = _iso(g["date"])
        if ts is None:
            continue
        for me, gf, ga, v in ((g["hid"], g["hs"], g["as_"], "h"), (g["aid"], g["as_"], g["hs"], "a")):
            if me == tid:
                out.append(dict(ts=ts, gf=gf, ga=ga, v=v, first=g["first"] == v))
    return sorted(out, key=lambda g: g["ts"])


def _espn_shape(g):
    return dict(id=g["id"], date=g["date"], teams=dict(home=dict(id=g["hid"], name=g["h"], short=g["hshort"]),
                                                       away=dict(id=g["aid"], name=g["a"], short=g["ashort"])))


# ------------------------------------------------------------------ one settled match
def _quote(rows, ts):
    """(bid, ask, age s) of the last 1-minute candle at or before ts with both sides printed, else None."""
    best = None
    for r in rows or []:
        if r[0] is None or r[0] > ts:
            break
        if r[1] is not None and r[2] is not None:
            best = r
    return None if best is None else (best[1], best[2], ts - best[0])


def replay(event, lg, fetch, now, hist, registered=None):
    """(match record, None) for a settled match, (None, reason) to skip it for good, (None, None) to retry later."""
    registered = registered or P.C._ts(REGISTERED)
    gms, garch = C.event_markets(event, fetch)
    if not gms or any(C.settled_result(m) is None for m in gms):
        return None, None
    day = C.event_date(event)
    stale = day is not None and (now.date() - day).days > SKIP_AFTER_D
    names = [m.get("yes_sub_title") for m in gms if (m.get("yes_sub_title") or "").lower() != "tie"]
    hl = hist[lg]
    g, kt = P.match_espn([_espn_shape(x) for x in hl["games"].values()], day, names) if day else (None, None)
    if g is None:
        return (None, "no completed ESPN match for the Kalshi names") if stale or day is None else (None, None)
    ko = C._ts(g["date"])
    if ko is None:
        return None, "no ESPN kickoff"
    if ko < registered:
        return None, "kicked off before the lanes were registered"
    leg = {}
    for m in gms:
        if (m.get("yes_sub_title") or "").lower() == "tie":
            continue
        side = P.team_of(m.get("yes_sub_title"), kt[0], kt[1])      # kt = Kalshi's names of ESPN's home and away
        if side:
            leg[side] = m
    if len(leg) != 2:
        return None, "no two win markets"
    suf = event.split("-", 1)[1]
    bevent = f"KX{lg}BTTS-{suf}"
    bms, barch = C.event_markets(bevent, fetch)
    bm = bms[0] if bms else None
    if bm is None:
        return (None, "no BTTS market") if stale else (None, None)
    res = C.settled_result(bm)
    if res is None:
        return None, None
    game = hl["games"][g["id"]]
    if (min(game["hs"], game["as_"]) > 0) != (res == "yes"):
        return None, "RESULT MISMATCH between ESPN and Kalshi"
    bc = C.fetch_candles(f"KX{lg}BTTS", bevent, [bm], ko - CANDLE_BACK_S, ko + CANDLE_FWD_S, fetch, barch).get(bm["ticker"]) or []
    rows = NG.compact(bc)
    q = _quote(rows, ko - QUOTE_BACK_S)
    lc = C.fetch_candles(f"KX{lg}GAME", event, list(leg.values()), ko - CANDLE_BACK_S, ko - 60, fetch, garch)
    mids = {}
    for side, m in leg.items():
        lq = _quote(NG.compact(lc.get(m["ticker"]) or []), ko - QUOTE_BACK_S)
        if lq:
            mids[side] = (lq[0] + lq[1]) / 2
    if q is None or len(mids) != 2:         # an empty candle read can be a rate limit or an archive not ready: retry until the match is stale
        return (None, "no quote") if stale else (None, None)
    if q[1] - q[0] > MAX_SPREAD + 1e-9:
        return None, "spread over 5c"
    profs = dict(home=prof(team_games(hl, g["teams"]["home"]["id"]), ko, "h"), away=prof(team_games(hl, g["teams"]["away"]["id"]), ko, "a"))
    if not (profs["home"] and profs["away"]):
        return None, "under 5 earlier matches"
    fav = "home" if mids["home"] >= mids["away"] else "away"
    ask = q[1]
    tgt = round(ask + SELL_X, 2)
    post = [r for r in rows if r[0] is not None and r[0] > ko + 60]
    hit = tgt < 0.985 and any((r[4] or 0) >= tgt + SELL_ABOVE for r in post)
    above = sum(r[6] or 0 for r in post if (r[4] or 0) >= tgt + SELL_ABOVE)
    home, away = g["teams"]["home"]["name"], g["teams"]["away"]["name"]
    return dict(event=event, league=lg, title=f"{home} v {away}", ko=ko, day=day.isoformat(), espn_id=g["id"], fav=fav,
                profs=profs, bid=q[0], ask=ask, quote_age_s=q[2], win_mid=mids, result=res, sold20=hit, vol_above=round(above),
                logged=now.isoformat(), version=VERSION), None


# ------------------------------------------------------------------ the ledger
def empty():
    return dict(version=VERSION, registered=REGISTERED, since=SINCE, matches=[], skips={}, last_run=None, error=None)


def load(path=PATH):
    try:
        with open(path) as f:
            s = json.load(f)
    except FileNotFoundError:
        return empty()
    for k, v in empty().items():
        s.setdefault(k, v)
    return s


def save(state, path=PATH):
    NG.save(state, path)


def run(state, hist, now=None, fetch=D.get, registered=None, since=None):
    """Read every settled match of the three leagues since the record began, once."""
    now = now or dt.datetime.now(UTC)
    lo = dt.date.fromisoformat(since or state["since"])
    seen = {g["event"] for g in state["matches"]} | set(state["skips"])
    errors, done = [], 0
    for lg in ESPN:
        if not hist[lg]["games"]:                               # no form read: skip nothing for good
            errors.append(f"{lg}: no ESPN history")
            continue
        try:
            events = C.list_events(f"KX{lg}GAME", lo, fetch, until=now.date(), cap=300)
        except Exception as exc:                                # noqa: BLE001
            errors.append(f"{lg} listing: {str(exc)[:80]}")
            continue
        for event in sorted(events):
            day = C.event_date(event)
            if event in seen or day is None or day < lo:
                continue
            if done >= MAX_MATCHES_PER_RUN:
                break
            try:
                rec, why = replay(event, lg, fetch, now, hist, registered)
            except Exception as exc:                            # noqa: BLE001
                errors.append(f"{event}: {str(exc)[:80]}")
                continue
            if rec is None and why is None:
                continue
            if why:
                state["skips"][event] = why
            else:
                state["matches"].append(rec)
            done += 1
    state["matches"].sort(key=lambda g: (g["ko"], g["event"]))
    state["last_run"] = now.isoformat()
    state["error"] = "; ".join(errors)[:600] or None
    return state


# ------------------------------------------------------------------ the record
def trade(cfg, m):
    """The lane's trade on one match record: (entry price, pnl per contract after fees, won)."""
    res = m["result"]
    if cfg["side"] == "no":
        a = 1 - m["bid"]
        pnl = (1.0 if res == "no" else 0.0) - a - fee(a)
        return a, pnl
    a = m["ask"]
    if cfg["sell"] and m["sold20"]:
        t = round(a + SELL_X, 2)
        return a, t - a - fee(a) - fee(t, MAKER_K)
    return a, (1.0 if res == "yes" else 0.0) - a - fee(a)


def rows_for(state, lane, control=False):
    """Every logged row of one lane (its setup matches, or with control=True the same league's matches that miss the setup)."""
    cfg = BY_LANE[lane]
    out = []
    for m in state.get("matches") or []:
        if m["league"] != cfg["lg"] or bool(cfg["setup"](m)) == control:
            continue
        a, pnl = trade(cfg, m)
        out.append(dict(event=m["event"], title=m["title"], ko=m["ko"], day=m["day"], fav=m["fav"], ask=a, pnl=pnl, cost=a, roi=pnl / a,
                        won=pnl > 0, sold=bool(cfg["sell"] and m["sold20"]), btts=m["result"], vol_above=m.get("vol_above"),
                        run_cs=m["profs"][m["fav"]]["run_cs"]))
    return sorted(out, key=lambda r: (r["ko"], r["event"]))


def summary(rows):
    """Settled entries, wins, ROI per entry after fees (money returned over money staked), z by entry."""
    n = len(rows)
    rois = [r["roi"] for r in rows]
    sd = stat.stdev(rois) if n > 2 else 0
    return dict(n=n, won=sum(1 for r in rows if r["won"]), roi=(sum(r["pnl"] for r in rows) / sum(r["cost"] for r in rows)) if rows else None,
                z=(stat.mean(rois) / (sd / math.sqrt(n))) if sd else None, sold=sum(1 for r in rows if r["sold"]))


def read_of(n):
    return f"too early ({n} of {REVIEW_N} settled setup entries)" if n < REVIEW_N else f"review ({n} settled setup entries)"


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    now = dt.datetime.now(UTC)
    path, hpath, registered, since = PATH, HIST_PATH, None, None
    if "--check" in argv:                       # a read-only backfill from a date, into a scratch ledger (the spec's reproduction check)
        i = argv.index("--check")
        since = argv[i + 1]
        path = argv[i + 2]
        registered = C._ts(f"{since}T00:00:00Z")
    hist = load_history(hpath)
    herr = refresh_history(hist, now)
    NG.save(hist, hpath)
    state = load(path) if registered is None else empty()
    state = run(state, hist, now, registered=registered, since=since)
    if herr:
        state["error"] = "; ".join([state["error"] or ""] + herr).strip("; ")[:600]
    save(state, path)
    parts = [f"{c['lane']} {summary(rows_for(state, c['lane']))['n']}" for c in LANES]
    print(f"soccer_btts_lanes: {len(state['matches'])} matches, {len(state['skips'])} skipped; " + ", ".join(parts)
          + f"; error {state['error']}")
    return 1 if state["error"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
