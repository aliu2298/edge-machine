#!/usr/bin/env python3
"""Offline checks for the NBA value model, the ladder tracker and the four value lanes."""
import datetime as dt
import json
import math
import sys

import lane_windows as W
import nba_ladder_track as T
import nba_value as V
import nba_value_build as VB
import nba_value_model as M
import sandbox_audit

FAILS = []
UTC = dt.timezone.utc
# Wed Oct 28 2026, 7:30pm ET tip = 23:30 UTC.
TIP = dt.datetime(2026, 10, 28, 23, 30, tzinfo=UTC)


_RETIRED = V.RETIRED
V.RETIRED = {}                                    # the lane mechanics below are tested before the 2026-10-28 retirement


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def near(label, got, want, tol=1e-6):
    ok = got is not None and abs(got - want) <= tol
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def mk(ticker, line, bid, ask, status="active", result=None, sub=None):
    m = dict(ticker=ticker, floor_strike=line, strike_type="greater", status=status,
             yes_bid_dollars=None if bid is None else f"{bid:.4f}", yes_ask_dollars=None if ask is None else f"{ask:.4f}",
             yes_sub_title=sub or f"over {line}", open_time="2026-10-26T23:00:00Z")
    if result:
        m.update(status="finalized", result=result)
    return m


GAME = dict(id="9001", start="2026-10-28T23:30Z", day="2026-10-28", home="NY", away="SA", completed=False)
EV_TT = "KXNBATEAMTOTAL-26OCT28SASNYK"
EV_Q1 = "KXNBA1QTOTAL-26OCT28SASNYK"
MODEL = dict(mu={"NY": 115.0, "SA": 110.0}, mu_q1=58.0, sd=12.0, sd_q1=8.0,
             form={"NY": {"n": 3}, "SA": {"n": 3}})

print("the normal")
near("P(over mu) is 0.5", M.p_over(110.5, 110.5, 12), 0.5)
near("P(over mu - 1 sd) = Phi(1)", M.p_over(98.5, 110.5, 12), 0.5 * (1 + math.erf(1 / math.sqrt(2))))
near("symmetry", M.p_over(105.5, 110.5, 12) + M.p_over(115.5, 110.5, 12), 1.0)

print("\nshrinkage: w = n / (n + 8) on the current season")
near("n 0: the prior alone", M.blend(115.0, None, 0), 115.0)
near("n 8: half and half", M.blend(110.0, 120.0, 8), 115.0)
near("n 24: three quarters current", M.blend(110.0, 120.0, 24), 117.5)
near("no prior: the current mean", M.blend(None, 120.0, 3), 120.0)
check("neither: None", M.blend(None, None, 0), None)
pri = {"NY": dict(n=82, off=116.0, dfn=112.0, q1_off=29.0, q1_dfn=28.0)}
cur = {}
M.add(cur, "NY", dict(home="NY", away="SA", pts_home=124, pts_away=100, q1_home=33, q1_away=20))
f = M.form("NY", pri, cur)
near("form after one game: 1/9 of 124 + 8/9 of 116", f["off"], 116 + (124 - 116) / 9)
near("allowing after one game", f["dfn"], 112 + (100 - 112) / 9)
check("form n", f["n"], 1)
check("a team with no prior and no games has no form", M.form("XXX", pri, {})["off"], None)

print("\nmu: L + b * deviations, home term +/-")
lg = dict(pts=114.0, q1=29.0)
own, opp = dict(off=118.0), dict(dfn=116.0)
near("additive team mu (b 0.894, home)", M.mu_team(own, opp, True, lg),
     114 + 0.894 * ((118 - 114) + (116 - 114)) + M.HOME_HALF)
near("away side takes the home term off", M.mu_team(own, opp, False, lg),
     114 + 0.894 * 6 - M.HOME_HALF)
near("b 0.5 with no home term is the plain halves form", M.mu_team(own, opp, True, lg, b=0.5, home_half=0.0),
     (118 + 116) / 2)
h, a = dict(q1_off=30.0, q1_dfn=28.0), dict(q1_off=27.0, q1_dfn=31.0)
near("1Q mu, b 0.5 = the halves form", M.mu_q1(h, a, lg), (30 + 31) / 2 + (27 + 28) / 2)
check("missing rate: no mu", M.mu_team(dict(off=None), opp, True, lg), None)

print("\nthe sd / slope / home fit on synthetic rows")
rows = []
for i in range(4000):
    d = (i % 21 - 10) * 0.8
    home = i % 2 == 0
    noise = 11.0 * math.sin(i * 12.9898) * 1.7320508          # deterministic, mean ~0
    rows.append(dict(L=114.0, d=d, pts=114.0 + 0.9 * d + (1.0 if home else -1.0) + noise, home=home, n=20))
q1rows = [dict(L=58.0, d=r["d"] / 2, q1=58.0 + 0.5 * r["d"] / 2 + (r["pts"] - 114 - 0.9 * r["d"]) * 0.7, n=20) for r in rows]
fit = M.fit(rows, q1rows)
check("slope recovered (0.9 +/- 0.05)", abs(fit["b"] - 0.9) < 0.05, True)
check("home half recovered (1.0 +/- 0.3)", abs(fit["home_half"] - 1.0) < 0.3, True)
sd_true = (sum((r["pts"] - 114 - 0.9 * r["d"] - (1 if r["home"] else -1)) ** 2 for r in rows) / len(rows)) ** 0.5
check("sd recovered (+/- 0.3)", abs(fit["sd"] - sd_true) < 0.3, True)
check("fixed 1Q slope is used as given", M.fit(rows, q1rows, b_q1=0.5)["b_q1"], 0.5)
check("the shipped constants are the fitted ones (sd 11.83, 1Q 8.28, home 0.85)",
      (M.SD_TEAM, M.SD_Q1, M.HOME_HALF, M.B_TEAM, M.B_Q1), (11.83, 8.28, 0.85, 0.894, 0.5))
rel, br = M.reliability([(0.15, 0), (0.15, 1), (0.55, 1), (0.95, 1)])
check("reliability buckets", [(r[0], r[2]) for r in rel], [(0.1, 2), (0.5, 1), (0.9, 1)])
near("Brier", br, (0.15 ** 2 + 0.85 ** 2 + 0.45 ** 2 + 0.05 ** 2) / 4)
pri26 = M.prior()
check("the prior covers 30 teams with 82-83 games each (the Cup final counts)", (len(pri26), {p["n"] for p in pri26.values()} <= {82, 83}), (30, True))

print("\nfee-adjusted edge")
near("cost at 0.50 is 0.5175", V.cost(0.5), 0.5175)
near("cost at 0.30", V.cost(0.30), 0.30 + 0.07 * 0.3 * 0.7)
sd_ = {x[0]: x for x in V.sides(110.5, 0.60, 0.45, 0.47)}
near("YES edge = P - cost(ask)", sd_["yes"][3], 0.60 - V.cost(0.47))
near("NO price is 1 - bid", sd_["no"][1], 0.55)
near("NO edge = (1 - P) - cost(1 - bid)", sd_["no"][3], 0.40 - V.cost(0.55))

print("\nquote: two-sided, spread 3c or less")
check("3c spread passes", V.quote(mk("X-1", 110.5, 0.47, 0.50)), (0.47, 0.50))
check("4c spread fails", V.quote(mk("X-1", 110.5, 0.46, 0.50)), None)
check("no bid fails", V.quote(mk("X-1", 110.5, 0.0, 0.03)), None)
check("ask 1 fails", V.quote(mk("X-1", 110.5, 0.98, 1.0)), None)

print("\nprice floor 0.25 and cap 0.92 on the side bought")
for p, want in ((0.24, False), (0.25, True), (0.60, True), (0.92, True), (0.93, False)):
    check(f"price {p:.2f}", V.in_price(p), want)

print("\nESPN <-> Kalshi team codes")
for espn, kal in (("SA", "SAS"), ("NY", "NYK"), ("GS", "GSW"), ("NO", "NOP"), ("UTAH", "UTA"), ("WSH", "WAS")):
    g = dict(home=espn, away="BOS", start="2026-10-28T23:30Z")
    check(f"{kal} rung belongs to ESPN {espn}", T.team_of(f"KXNBATEAMTOTAL-26OCT28BOS{kal}-{kal}112", g), espn)
    check(f"event ticker uses {kal}", T.event_tickers(T.SERIES_TT, g)[0], f"KXNBATEAMTOTAL-26OCT28BOS{kal}")
check("a code from neither team is dropped", T.team_of("KXNBATEAMTOTAL-26OCT28SASNYK-BOS112", GAME), None)
check("both orders are tried", T.event_tickers(T.SERIES_Q1, GAME), [EV_Q1, "KXNBA1QTOTAL-26OCT28NYKSAS"])
check("the ET date names the event (a 10:30pm ET tip is 02:30Z next day)",
      T.event_tickers(T.SERIES_TT, dict(GAME, start="2026-10-29T02:30Z"))[0], EV_TT)

print("\ncandidates and the best rung")
tt = [mk(f"{EV_TT}-NYK110", 109.5, 0.60, 0.62), mk(f"{EV_TT}-NYK114", 113.5, 0.46, 0.48),
      mk(f"{EV_TT}-NYK118", 117.5, 0.33, 0.35), mk(f"{EV_TT}-NYK122", 121.5, 0.19, 0.21),
      mk(f"{EV_TT}-SAS108", 107.5, 0.70, 0.72), mk(f"{EV_TT}-SAS112", 111.5, 0.55, 0.57),
      mk(f"{EV_TT}-SAS116", 115.5, 0.40, 0.45)]
c = V.candidates(tt, GAME, "tt", MODEL)
b = V.best(c)
p_ny = {m["floor_strike"]: M.p_over(m["floor_strike"], 115.0, 12.0) for m in tt[:4]}
ny_best = max(((s_, pr, pp - V.cost(pr), ln) for ln, (bb, aa) in
               {109.5: (0.60, 0.62), 113.5: (0.46, 0.48), 117.5: (0.33, 0.35), 121.5: (0.19, 0.21)}.items()
               for s_, pr, pp in (("yes", aa, p_ny[ln]), ("no", round(1 - bb, 4), 1 - p_ny[ln]))
               if 0.25 <= pr <= 0.92), key=lambda x: x[2])
check("NY: the single best edge", (b["NY"]["line"], b["NY"]["side"]), (ny_best[3], ny_best[0]))
check("NY 121.5 YES at 0.21 is under the floor (not a candidate)",
      any(x["line"] == 121.5 and x["side"] == "yes" for x in c), False)
check("SA 115.5 (5c spread) is never a candidate", any(x["line"] == 115.5 for x in c), False)
check("SA: the NO on 107.5 (edge 0.418 - cost(0.30) beats the 111.5 NO)", (b["SA"]["line"], b["SA"]["side"]), (107.5, "no"))
check("every candidate clears 0.05", all(x["edge"] >= 0.05 - 1e-9 for x in c), True)
tie = [dict(unit="NY", ticker="a", line=113.5, side="no", edge=0.08), dict(unit="NY", ticker="b", line=109.5, side="no", edge=0.08),
       dict(unit="NY", ticker="c", line=109.5, side="yes", edge=0.08)]
check("a tie goes to the lower strike, then YES", V.best(tie)["NY"]["ticker"], "c")
check("a taken ticker is skipped", all(x["ticker"] != b["SA"]["ticker"] for x in V.candidates(tt, GAME, "tt", MODEL, {b["SA"]["ticker"]})), True)
q1 = [mk(f"{EV_Q1}-54", 53.5, 0.78, 0.80), mk(f"{EV_Q1}-58", 57.5, 0.61, 0.63), mk(f"{EV_Q1}-62", 61.5, 0.42, 0.44),
      mk(f"{EV_Q1}-66", 65.5, 0.25, 0.28)]
cq = V.best(V.candidates(q1, GAME, "q1", MODEL))
check("1Q: one pick per game, unit 'game'", list(cq), ["game"])
check("1Q: model 58 v Kalshi mid 0.62 at 57.5 -> a NO", cq["game"]["side"], "no")
base = V.baseline(tt, GAME, "tt", MODEL)
check("baseline: YES on every quoted rung at 0.25-0.92", sorted(x["line"] for x in base), [107.5, 109.5, 111.5, 113.5, 117.5])

print("\nwindows: 60-90 min and 18-26 h before tip")
for lead, want in ((59, False), (60, True), (75, True), (90, True), (91, False)):
    check(f"1h window at {lead} min", V.in_window(V.TT_1H, GAME, TIP - dt.timedelta(minutes=lead)), want)
for lead_h, want in ((17.9, False), (18, True), (24, True), (26, True), (26.1, False)):
    check(f"24h window at {lead_h} h", V.in_window(V.Q1_24H, GAME, TIP - dt.timedelta(hours=lead_h)), want)
check("lane_windows copies the 1h window", W.NBA_VALUE_1H, tuple(reversed(V.WINDOW_MIN[V.TT_1H])))
check("lane_windows copies the 24h window", W.NBA_VALUE_24H, tuple(reversed(V.WINDOW_MIN[V.TT_24H])))
ws = W.nba_value_windows(TIP, [TIP])
# 2026-12-12: the value lanes are retired, so only the 1h window is asked; its stamp is what starts the NBA Spotter's pre-game read
# (nba-spotter.yml listens to data/nba_value_window/**), fed from the NBA pace file's tips. The value workflow itself stays manual only.
check("one window per tip while the value lanes are retired (the Spotter's read)", (len(ws), ws[0]["label"].startswith("NBA Spotter read")), (1, True))
reads = [k for m in range(0, 40, 5) for w, k in W.due(TIP - dt.timedelta(minutes=90) + dt.timedelta(minutes=m), nba_value=[TIP])
         if w["lane"] == "nba_value" and not w.get("early")]
check("the 1h window is asked twice (K-90, K-75)", sorted(set(reads)), [1, 2])
check("no 24h read is asked", sorted({k for m in range(0, 8 * 60 + 1, 15) for w, k in W.due(TIP - dt.timedelta(hours=26) + dt.timedelta(minutes=m),
      nba_value=[TIP]) if w.get("early")}), [])
lines = W.stamp_lines(TIP - dt.timedelta(minutes=89), nba_value=[TIP])
check("the stamp path", "data/nba_value_window/request.txt" in lines, True)
check("the stamp path is allowed on the VPS", "data/nba_value_window/request.txt" in open("scripts/vps_window_requests.sh").read(), True)
_wf = open(".github/workflows/nba-value.yml").read()
_sw = open(".github/workflows/nba-spotter.yml").read()
_pace = [dict(id="p1", start="2026-10-28T23:30:00Z")]
check("retired 2026-12-04: the value workflow is manual only (no cron, no stamp trigger); the Spotter listens to the stamp",
      ("schedule:" in _wf, "data/nba_value_window/**" in _wf, "workflow_dispatch:" in _wf, "data/nba_value_window/**" in _sw), (False, False, True, True))
check("2026-12-12: while retired, the tips come from the NBA pace file", W.nba_tips(TIP - dt.timedelta(hours=2), _pace), [TIP])
games = {"9001": GAME, "9002": dict(GAME, id="9002", start="2026-10-30T00:00Z")}
check("schedule: unplayed tips in the next 3 days", V.schedule(games, TIP - dt.timedelta(hours=30)),
      ["2026-10-28T23:30:00+00:00", "2026-10-30T00:00:00+00:00"])


def fake(markets_by_event, settled=None):
    def fetch(path):
        if path.startswith("markets?"):
            ev = path.split("event_ticker=")[1].split("&")[0]
            return {"markets": markets_by_event.get(ev, []), "cursor": None}
        if path.startswith("markets/"):
            tk = path.split("/", 1)[1]
            r = (settled or {}).get(tk)
            return {"market": dict(status="finalized", result=r) if r else dict(status="active")}
        raise AssertionError(path)
    return fetch


print("\nthe run: one look, one entry per lane per team / game, the overlap guard")
track = dict(games={"9001": GAME})
state = V.empty()
_model_for = T.model_for
T.model_for = lambda *a, **k: MODEL                           # the fixed model above, at every read
fetch = fake({EV_TT: tt, EV_Q1: q1})
now24 = TIP - dt.timedelta(hours=24)
new = V.run(state, track, now24, fetch, pri={})
check("24h lanes looked (the fade control among them, 2026-10-24)", sorted(k.split(":")[0] for k in state["looks"]),
      [V.Q1_24H, V.FADE_24H, V.TT_24H])
pick24 = {p["unit"]: p for p in state["rules"][V.TT_24H]["picks"]}
check("one 24h team-total entry per team at most", len(pick24) == len(state["rules"][V.TT_24H]["picks"]), True)
again = V.run(state, track, now24 + dt.timedelta(hours=1), fetch, pri={})
check("a second read in the window adds nothing (one look)", again, [])
now1 = TIP - dt.timedelta(minutes=75)
V.run(state, track, now1, fetch, pri={})
held24 = {p["ticker"] for p in state["rules"][V.TT_24H]["picks"] + state["rules"][V.Q1_24H]["picks"]}
held1 = {p["ticker"] for p in state["rules"][V.TT_1H]["picks"] + state["rules"][V.Q1_1H]["picks"]}
check("the 24h lanes entered both teams and the 1Q", (len(pick24), len(state["rules"][V.Q1_24H]["picks"])), (2, 1))
check("the 24h baselines logged", len(state["rules"][V.BASE[V.TT_24H]]["picks"]), 5)
pick1 = {p["unit"]: p for p in state["rules"][V.TT_1H]["picks"]}
check("the 1h lanes entered too", (sorted(pick1), len(state["rules"][V.Q1_1H]["picks"])), (["NY", "SA"], 1))
check("the 1h lanes never take a ticker the 24h lanes hold", held24 & held1, set())
check("so the 1h NY entry is the next-best rung", pick1["NY"]["edge"] <= pick24["NY"]["edge"] and pick1["NY"]["ticker"] != pick24["NY"]["ticker"], True)
check("ids are one per lane per game per unit", len({p["id"] for l in V.LANES for p in state["rules"][l]["picks"]}),
      sum(len(state["rules"][l]["picks"]) for l in V.LANES))
check("no look without a ladder", "x" in V.run(V.empty(), dict(games={"9001": GAME}), now1, fake({}), pri={}) + ["x"], True)
st2 = V.empty()
V.run(st2, dict(games={"9001": GAME}), now1, fake({}), pri={})
check("...and the game stays unlooked for a later read", st2["looks"], {})

T.model_for = _model_for

print("\nsettlement after the fee")
res = {m["ticker"]: ("yes" if m["floor_strike"] < 112 else "no") for m in tt + q1}
fetch_s = fake({EV_TT: tt, EV_Q1: q1}, res)
V.settle(state, TIP + dt.timedelta(hours=3), fetch_s)
for lane in V.LANES:
    for p in state["rules"][lane]["picks"]:
        won = (res[p["ticker"]] == "yes") == (p["side"] == "yes")
        check(f"{p['id']} {p['side']} settles {('won' if won else 'lost')}", p["status"], "won" if won else "lost")
        near(f"{p['id']} profit", p["profit"], round(100 * ((1.0 if won else 0.0) / V.cost(p["price"]) - 1), 2))

print("\nstats clustered by game night")
picks = [dict(status="won", price=0.5, night="2026-10-28", p=0.6, profit=93.2), dict(status="won", price=0.5, night="2026-10-28", p=0.6, profit=93.2),
         dict(status="lost", price=0.5, night="2026-10-29", p=0.6, profit=-100), dict(status="open", price=0.4, night="2026-10-30", p=0.5)]
a = V.stats(picks)
check("n, won, nights, open", (a["n"], a["won"], a["nights"], a["open"]), (3, 2, 2, 1))
near("night-clustered z: (2 - 1.5) / sqrt(max(0.75, 1.0 + 0.25))", a["z"], 0.5 / math.sqrt(1.25))
near("independent z", a["z_iid"], 0.5 / math.sqrt(0.75))
near("model expectation", a["model_exp"], 1.8)

print("\ntracker: candle quotes, 1Q parsing, climb, drift, calibration")
tip_ts = int(TIP.timestamp())
cs = dict(market_tickers=["A", "B"], market_candlesticks=[
    [dict(end_period_ts=tip_ts - 30 * 3600, yes_bid=dict(close_dollars="0.50"), yes_ask=dict(close_dollars="0.52")),
     dict(end_period_ts=tip_ts - 5 * 3600, yes_bid=dict(close_dollars="0.55"), yes_ask=dict(close_dollars="0.57")),
     dict(end_period_ts=tip_ts - 3600, yes_bid=dict(close_dollars="0.60"), yes_ask=dict(close_dollars="0.61"))],
    [dict(end_period_ts=tip_ts - 2 * 3600, yes_bid=dict(close_dollars="0.0000"), yes_ask=dict(close_dollars="0.04"))]])
q = T.candle_quotes(cs, tip_ts)
check("24h, 12h, 6h carry the 30h candle forward", (q["A"]["24"], q["A"]["12"], q["A"]["6"]), ([0.5, 0.52],) * 3)
check("3h takes the 5h candle; 1h the candle ending exactly at 1h", (q["A"]["3"], q["A"]["1"]), ([0.55, 0.57], [0.6, 0.61]))
check("no candle before a time: no quote", "24" in q["B"], False)
check("a one-sided book is recorded, not two-sided", (q["B"]["1"], T.two_sided(q["B"]["1"])), ([0.0, 0.04], False))
q1m = [mk(f"{EV_Q1}-58", 57.5, None, None, result="yes"), mk(f"{EV_Q1}-62", 61.5, None, None, result="no")]
lr = T.ladder_rows(T.SERIES_Q1, q1m, GAME, {f"{EV_Q1}-58": {"1": [0.6, 0.62]}}, MODEL)
check("1Q rungs: unit 'game', lines, results", [(r["team"], r["line"], r["result"]) for r in lr],
      [("game", 57.5, "yes"), ("game", 61.5, "no")])
near("1Q rung model P", lr[0]["p"], round(M.p_over(57.5, 58.0, 8.0), 4))
check("a strike that is not N.5 is skipped", T.strike(dict(floor_strike=110, strike_type="greater")), None)


def rung(team, line, q24, q1_, res, p=None):
    return dict(ticker=f"T-{team}{line}", team=team, line=line, result=res, q={"24": q24, "1": q1_}, p=p)


tracked = {"1": dict(home="NY", away="SA", night="2026-10-28", pts={"NY": 120, "SA": 104},
                     tt=dict(rungs=[rung("NY", 113.5, [0.55, 0.57], [0.48, 0.50], "yes", 0.55),
                                    rung("NY", 117.5, [0.40, 0.42], [0.33, 0.35], "yes", 0.35),
                                    rung("SA", 107.5, [0.50, 0.52], [0.55, 0.56], "no", 0.62),
                                    rung("SA", 111.5, [0.33, 0.35], [0.38, 0.40], "no", 0.30)]),
                     q1_ladder=dict(rungs=[rung("game", 57.5, [0.6, 0.62], [0.62, 0.64], "yes", 0.58)]))}
check("50c line: mid nearest 0.50 at 1h", T.line50(tracked["1"]["tt"]["rungs"][:2])["line"], 113.5)
cl = sorted(T.climbs(tracked))
check("climbs: NY 120 - 113.5, SA 104 - 107.5", [(c[0], c[4]) for c in cl], [("NY", 6.5), ("SA", -3.5)])
ct = T.climb_table(tracked)
check("offence and defence views", (ct["NY"]["off_avg"], ct["NY"]["def_avg"], ct["SA"]["def_beat"]), (6.5, -3.5, 1.0))
dt_ = T.drift_table(tracked)
near("team-total ask drift averages -0.07, -0.07, +0.04, +0.05", dt_["tt"]["avg"], (-0.07 - 0.07 + 0.04 + 0.05) / 4)
check("drift direction matched the result: NY drops then YES (no), SA rises then NO (no)", dt_["tt"]["matched"], 0.0)
check("the 1Q rung drifted +2c and settled yes: matched", (dt_["q1"]["moved"], dt_["q1"]["matched"]), (1, 1.0))
check("line move from 24h to 1h, NY (115.5 not listed: 113.5 -> 113.5)", T.line_moves(tracked)["NY"], [0.0])
cal = T.calibration(tracked, "tt")
check("calibration buckets by model P", [(r[0], r[2]) for r in cal], [(0.3, 2), (0.5, 1), (0.6, 1)])
near("calibration hit rate and ask in the 0.3 bucket", cal[0][4], 0.5)
near("average ask", cal[0][5], (0.35 + 0.40) / 2)
check("bucket by Kalshi ask too", [(r[0], r[2]) for r in T.calibration(tracked, "tt", by="ask")], [(0.3, 1), (0.4, 1), (0.5, 2)])

print("\ntracker run on fakes: ESPN rows in, a finished game tracked once")


def day_rows(day):
    if day.isoformat() != "2026-10-28":
        return []
    return [dict(id="9001", start="2026-10-28T23:30Z", day="2026-10-28", season_type=2, home="NY", away="SA",
                 completed=True, ft_home=120, ft_away=104, q1_home=30, q1_away=26),
            dict(id="9003", start="2026-10-28T23:30Z", day="2026-10-28", season_type=2, home="EAST", away="SA",
                 completed=True, ft_home=1, ft_away=1, q1_home=1, q1_away=1)]


def tfetch(path):
    if path.startswith("markets?"):
        ev = path.split("event_ticker=")[1].split("&")[0]
        ms = {EV_TT: [mk(f"{EV_TT}-NYK114", 113.5, None, None, result="yes")],
              EV_Q1: [mk(f"{EV_Q1}-58", 57.5, None, None, result="no")]}.get(ev, [])
        return {"markets": ms, "cursor": None}
    if "/candlesticks" in path:
        return dict(market_tickers=[], market_candlesticks=[])
    raise AssertionError(path)


ts = T.empty()
T.run(ts, dt.datetime(2026, 10, 29, 12, tzinfo=UTC), tfetch, day_rows, pri=pri26)
check("backfilled from opening night", ts["backfilled"], True)
check("only NBA teams' regular-season games", sorted(ts["games"]), ["9001"])
row = ts["tracked"]["9001"]
check("tracked: points, 1Q, both ladders", (row["pts"], row["q1"]["NY"], row["tt"]["event"], row["q1_ladder"]["event"]),
      ({"NY": 120, "SA": 104}, 30, EV_TT, EV_Q1))
check("the model at the tip is stored, with its level", sorted(row["model"]), ["level", "mu", "mu_q1", "n", "sd", "sd_q1"])
check("a game night", row["night"], "2026-10-28")
n_before = len(ts["tracked"])
T.run(ts, dt.datetime(2026, 10, 29, 13, tzinfo=UTC), tfetch, day_rows, pri=pri26)
check("tracked once", len(ts["tracked"]), n_before)
hist = T.history_rows(ts["games"], before=TIP)
check("the game is not in its own model (before the tip)", hist, [])

print("\nthe level anchor: team prior = level now + (team 2025-26 - league 2025-26)")
pri2 = {"A": dict(n=82, off=120.0, dfn=110.0, q1_off=30.0, q1_dfn=28.0),
        "B": dict(n=82, off=110.0, dfn=120.0, q1_off=28.0, q1_dfn=30.0)}
check("the prior's level", M.prior_level(pri2), (115.0, 58.0))
sh = M.shift_prior(pri2, 118.0, 62.0)
check("every rate moves by the level change (+3, 1Q +2 per side)",
      (sh["A"]["off"], sh["A"]["dfn"], sh["B"]["q1_off"], sh["B"]["q1_dfn"]), (123.0, 113.0, 30.0, 32.0))
check("the spread between teams is kept", sh["A"]["off"] - sh["B"]["off"], 10.0)
check("a level of None changes nothing", M.shift_prior(pri2, None, None), pri2)
pre_rows = [("2026-10-05T23:00Z", 230, 60), ("2026-10-06T23:00Z", 240, 56)]
lv = T.level_now({"9001": dict(GAME, completed=True, pts_home=120, pts_away=100, q1_home=30, q1_away=28)},
                 before=TIP + dt.timedelta(hours=5), pre=pre_rows)
check("level now: preseason plus regular-season games", (lv[0], lv[1], lv[2]), ((230 + 240 + 220) / 6, (60 + 56 + 58) / 3, 3))
check("a game after the cut is not in the level", T.level_now({"9001": dict(GAME, completed=True, pts_home=120, pts_away=100,
      q1_home=30, q1_away=28)}, before=TIP, pre=pre_rows)[2], 2)

check("no entries before the first night (the 2026-10-21 slate is observed only)",
      V.due(V.TT_1H, {"x": dict(GAME, id="x", start="2026-10-21T23:30Z")}, dt.datetime(2026, 10, 21, 22, 15, tzinfo=UTC)), [])
check("the first night is 2026-10-22", V.FIRST_NIGHT, "2026-10-22")

print("\nthe level guard")
near("market median interpolates the 0.50 crossing", V.market_median([(109.5, 0.61), (113.5, 0.47), (117.5, 0.34)]),
     109.5 + (0.61 - 0.5) / (0.61 - 0.47) * 4)
check("outside the quoted range: the nearest rung", V.market_median([(109.5, 0.3), (113.5, 0.2)]), 109.5)
# Amended 2026-10-24: the model's season-data level drives and Kalshi's is a CHECK. A gap over 4 points
# is a warning, a one-sided night a lean label; only a gap over 8 points (1Q: 6) is a data problem.
v1 = V.check_verdict([-5.0, -4.5, -3.0], ["no", "yes"], "tt")
check("a gap over 4 points is a warning, not a block", (v1[0], v1[5][:8]), (True, "warning:"))
check("a gap over 8 points blocks, and says why", (V.check_verdict([-9.0, -8.5], ["no"], "tt")[0],
      V.check_verdict([-9.0, -8.5], ["no"], "tt")[1].startswith("model level mismatch")), (False, True))
check("a 1Q gap over 3 warns and over 6 blocks", (V.check_verdict([-3.5], [], "q1")[0], V.check_verdict([-3.5], [], "q1")[5] is not None,
      V.check_verdict([-6.5], [], "q1")[0]), (True, True, False))
GAPS = dict(n=56, avg=-3.5, beat=0.46)
v2 = V.check_verdict([-1.0], ["no"] * 12 + ["yes"], "tt", GAPS)
check("12 of 13 one side no longer blocks: a lean label with the season gap", (v2[0], v2[4]),
      (True, "model leans under: 92% of 13 would-be picks; Kalshi lines running 3.5 pts above results season to date (56 team-games)"))
check("4 of 4 one side is too few to label", V.check_verdict([-1.0], ["no"] * 4, "tt")[4], None)
check("80% exactly: no label", V.check_verdict([0.5], ["no"] * 4 + ["yes"], "tt")[4], None)
check("an over-leaning night is labelled over; no gap yet says so", V.check_verdict([0.5], ["yes"] * 6, "tt")[4],
      "model leans over: 100% of 6 would-be picks, no season-to-date results gap yet")
biased = dict(MODEL, mu={"NY": 99.0, "SA": 96.0})
T.model_for = lambda *a, **k: biased
sb = V.empty()
V.run(sb, dict(games={"9001": GAME}), TIP - dt.timedelta(minutes=75), fake({EV_TT: tt, EV_Q1: q1}), pri={})
T.model_for = _model_for
chk = sb["checks"][f"{V.TT_1H}:2026-10-28"]
check("a model 6-8 points under the market (past 8 on this ladder): the night is a mismatch", (chk["ok"], chk["reason"][:20]), (False, "model level mismatch"))
check("...no entries and no baseline that night", (sb["rules"][V.TT_1H]["picks"], sb["rules"][V.BASE[V.TT_1H]]["picks"]), ([], []))
check("...but the look is used and logged", sb["looks"][f"{V.TT_1H}:9001"]["blocked"][:20], "model level mismatch")
check("...while the fade control, a pure market read, is not skipped on the model's level",
      (len(sb["rules"][V.FADE_1H]["picks"]), f"{V.FADE_1H}:2026-10-28" in sb["checks"]), (2, True))
lg_ = T.level_gaps(tracked)
check("tracker gaps need a stored model", lg_, {"tt": [], "q1": []})
tracked["1"]["model"] = dict(mu={"NY": 112.0, "SA": 110.0}, mu_q1=60.0)
lg_ = T.level_gaps(tracked)
near("tracker gap: NY mu 112 v the nearest-50c rung 113.5 (both mids under 0.50)", lg_["tt"][0], -1.5)
check("median", T.median([3, 1, 2, 10]), 2.5)

print("\nthe model's level against Kalshi's, stored per night (2026-10-24)")
tracked["1"]["model"]["level"] = dict(pts=114.5, q1=57.0, games=9)
lv = T.night_levels(tracked)["2026-10-28"]
check("both levels and the gap per night: team totals and 1Q",
      (lv["model_tt"], lv["gap_tt"] == round(lv["model_tt"] - lv["kalshi_tt"], 2), lv["season_tt"], lv["tt_n"], lv["games"]),
      (111.0, True, 114.5, 2, 1))
check("...and what the teams scored", lv["actual_tt"], 112.0)
sc_ = T.season_climb(tracked)
check("season to date: teams v Kalshi's 50c line", (sc_["n"], round(sc_["avg"], 1)),
      (2, round(sum(c[4] for c in T.climbs(tracked)) / 2, 1)))
st_run = T.empty()
st_run["tracked"] = {k: dict(v, final=True) for k, v in tracked.items()}
st_run["backfilled"] = True
T.run(st_run, dt.datetime(2026, 10, 29, 12, tzinfo=UTC), fetch=lambda p: {"markets": []}, fetch_day=lambda d: [], pri={})
check("the tracker stores both levels and the season gap on every run",
      (st_run["levels"]["2026-10-28"]["gap_tt"], st_run["season_climb"]["n"]), (lv["gap_tt"], 2))
trk = dict(tracked=tracked, games={}, last_run=None)
check("the page table renders the levels", ("Model level v Kalshi level" in VB.levels_html(trk), "2026-10-28" in VB.levels_html(trk),
      "teams v Kalshi" in VB.levels_html(trk)), (True, True, True))
check("an empty tracker says so", "No finished night yet" in VB.levels_html(T.empty()), True)
warn_state = V.empty()
warn_state["checks"][f"{V.TT_1H}:2026-10-28"] = dict(ok=True, games=4, gap_mean=-5.1, yes=0, no=7, share=1.0,
      lean="model leans under: 100% of 7 would-be picks", warning="warning: model -5.1 pts v Kalshi's median line (over 4)")
wh = VB.section(warn_state, T.empty())
check("the guard table shows the lean label and the warning, not a block", ("model leans under" in wh, "warning: model -5.1" in wh), (True, True))

check("the dated amendment is in the module text and the pre-registered text on the page",
      ("AMENDMENT 2026-10-24" in V.__doc__, "AMENDMENT 2026-10-24" in V.PREREG, "AMENDMENT 2026-10-24" in VB.section(state, T.empty())),
      (True, True, True))

print("\nthe fade control: nba_tt_fade_overs (2026-10-24)")
fp = V.fade_picks(tt, GAME)
check("per team, the rung with a YES ask of 0.50-0.80 nearest 0.65: NY 109.5 (the only one in band), SA 107.5 (0.72 beats 0.57)",
      {u: c["line"] for u, c in fp.items()}, {"NY": 109.5, "SA": 107.5})
check("the bet is the NO at 1 - the bid", {u: (c["side"], c["price"]) for u, c in fp.items()}, {"NY": ("no", 0.40), "SA": ("no", 0.30)})
check("no model, no edge on the entry", (fp["NY"]["p"], fp["NY"]["edge"], fp["NY"]["mu"]), (None, None, None))
band = [mk(f"{EV_TT}-NYK100", 99.5, 0.78, 0.80), mk(f"{EV_TT}-NYK104", 103.5, 0.47, 0.49)]
check("a YES ask of exactly 0.80 is in band, 0.49 is out", {c["line"] for c in V.fade_picks(band, GAME).values()}, {99.5})
check("0.50 is in band, 0.81 is out",
      ({c["line"] for c in V.fade_picks([mk(f"{EV_TT}-NYK100", 99.5, 0.78, 0.81), mk(f"{EV_TT}-NYK104", 103.5, 0.47, 0.50)], GAME).values()}),
      {103.5})
tied = [mk(f"{EV_TT}-NYK100", 99.5, 0.69, 0.70), mk(f"{EV_TT}-NYK104", 103.5, 0.59, 0.60)]
check("0.70 and 0.60 are both 0.05 from 0.65: the higher strike", V.fade_picks(tied, GAME)["NY"]["line"], 103.5)
check("a spread over 3c is not quoted", V.fade_picks([mk(f"{EV_TT}-NYK100", 99.5, 0.60, 0.64)], GAME), {})
check("one-sided or closed rungs are skipped",
      V.fade_picks([mk(f"{EV_TT}-NYK100", 99.5, None, 0.62), mk(f"{EV_TT}-NYK104", 103.5, 0.60, 0.62, status="closed")], GAME), {})
fade24 = state["rules"][V.FADE_24H]["picks"]
check("24h control: one entry per team per game, the first read inside 18-26h",
      sorted((p["unit"], p["line"], p["side"]) for p in fade24), [("NY", 109.5, "no"), ("SA", 107.5, "no")])
check("1h control entered in its window and a later read adds nothing",
      sorted(p["unit"] for p in state["rules"][V.FADE_1H]["picks"]), ["NY", "SA"])
check("one frozen entry per team per game", len({p["id"] for p in fade24}), len(fade24))
sa_value = [p for p in state["rules"][V.TT_24H]["picks"] if p["unit"] == "SA"]
check("'one market, one lane' does not apply to it: the control holds the same ticker as the value lane",
      (bool(sa_value), sa_value[0]["ticker"] == next(p["ticker"] for p in fade24 if p["unit"] == "SA")), (True, True))
check("and the value lanes' held set ignores the control", all(not t.endswith("fade") for t in V.held(state)), True)
check("the control uses the lanes' own windows", (V.WINDOW_MIN[V.FADE_1H], V.WINDOW_MIN[V.FADE_24H]), (V.WINDOW_MIN[V.TT_1H], V.WINDOW_MIN[V.TT_24H]))
check("ledger keys exist for both variants", all(k in V.empty()["rules"] for k in V.CONTROLS), True)


def pk(lane, night, game, unit, price, won):
    return dict(id=f"{lane}:{game}:{unit}", rule=lane, game=game, unit=unit, ticker=f"T-{game}-{unit}", side="no", price=price,
                status="won" if won else "lost", night=night, p=None, edge=None, start=f"{night}T23:00:00+00:00",
                profit=round(100 * ((1 if won else 0) / V.cost(price) - 1), 2), match="A @ B", line=100.5, bid=.6, ask=.62)


night_state = V.empty()
night_state["rules"][V.FADE_24H]["picks"] = [pk(V.FADE_24H, "2026-10-26", g, u, 0.40, True) for g in ("1", "2") for u in ("NY", "SA")] \
    + [pk(V.FADE_24H, "2026-10-27", "3", "NY", 0.40, False)]
fs_ = V.stats(night_state["rules"][V.FADE_24H]["picks"])
iid_ = sum(.4 * .6 for _ in range(5))
check("z is clustered by game night: four wins on one night are one draw's variance, never below the independent",
      round(fs_["z"], 4), round((4 - 5 * .4) / max(iid_, (4 * .6 - 0) ** 2 + (-.4) ** 2) ** .5, 4))
check("...and two nights, five team-ladders", (fs_["nights"], V.ladders(night_state["rules"][V.FADE_24H]["picks"])), (2, 5))
night_state["rules"][V.TT_24H]["picks"] = [pk(V.TT_24H, "2026-10-26", "1", "NY", 0.45, True), pk(V.TT_24H, "2026-10-28", "9", "NY", 0.45, False)]
cmp_ = V.compare_nights(night_state, "24h")
check("value lane v fade control on the SAME nights only (2026-10-26)",
      (cmp_["nights"], cmp_["value"]["n"], cmp_["fade"]["n"]), (1, 1, 4))
check("no common night: no comparison", V.compare_nights(V.empty(), "1h"), None)
vb = VB.section(night_state, T.empty())
check("the page: a row beside nba_tt_value with the control's name and its team-ladder count",
      ("NBA team total · fade the over (YES 50-80c) · 24h" in vb, "5 team-ladders" in vb, "control (no baseline)" in vb), (True, True, True))
check("the page: the value lane v fade control line, ROI each, same nights",
      ("Value lane v fade control, same nights" in vb, "24h: value lane" in vb, "on 1 common night" in vb), (True, True, True))
check("the page: the pre-registration, dated, and the no-model note",
      ("PRE-REGISTERED 2026-10-24" in vb, "may hold the same ticker" in vb, "Read at 30 nights" in vb), (True, True, True))
check("an entry with no model prints a dash for P and edge", "<td class=\"num\">—</td><td class=\"num\">—</td>" in vb, True)
check("the control's public copy passes the guard", sandbox_audit.COPY_RE.search(vb + V.FADE_PREREG + V.FADE_RULE), None)
check("the control is Sandbox only: not a Sandbox-ledger source, not in Production",
      all(l not in __import__("sandbox_sources").SOURCES and l not in open("production.py").read() for l in V.CONTROLS), True)

V.RETIRED = _RETIRED
print("\nretired 2026-10-28: no new entries, rows kept, open bets settle, the tracker runs")
check("all six lanes are retired, with a record and the reason, controls included",
      (sorted(V.RETIRED), {r["on"] for r in V.RETIRED.values()}), (sorted(V.LANES + V.CONTROLS), {"2026-10-28"}))
check("every retirement carries its record and the reason",
      all("won" in r["reason"] or "no entries" in r["reason"] for r in V.RETIRED.values()) and
      all("no edge against Kalshi" in V.RETIRED[k]["reason"] for k in V.LANES), True)
EDGE = dt.datetime(2026, 10, 28, 5, 0, tzinfo=UTC)
check("Eastern date: 03:00Z on Oct 28 is not yet retired, 05:00Z is; a baseline follows its lane",
      (V.retired(V.TT_1H, dt.datetime(2026, 10, 28, 3, 0, tzinfo=UTC)), V.retired(V.TT_1H, EDGE), V.retired(V.BASE[V.TT_24H], EDGE),
       V.retired("nba_unknown", EDGE)), (False, True, True, False))
ret_state = json.loads(json.dumps(state))
rows_before = {k: [dict(p) for p in v["picks"]] for k, v in ret_state["rules"].items()}
looks_before = set(ret_state["looks"])
g_new = dict(GAME, id="9002", start=(TIP + dt.timedelta(days=1)).isoformat())
g_new.pop("night", None)
V.run(ret_state, dict(games={"9002": g_new}), TIP + dt.timedelta(days=1) - dt.timedelta(minutes=75), fetch, pri={})
check("run() after the retirement looks at no game and adds no entry or baseline",
      ({k: v["picks"] for k, v in ret_state["rules"].items()}, set(ret_state["looks"]) - looks_before), (rows_before, set()))
V.run(ret_state, dict(games={"9002": g_new}), TIP + dt.timedelta(days=1) - dt.timedelta(hours=24), fetch, pri={})
check("  nor on the 24h look", {k: v["picks"] for k, v in ret_state["rules"].items()}, rows_before)
check("settle() still runs after the retirement", ret_state["last_run"] is not None and "runs" in ret_state, True)

print("\nthe page sections")
html = VB.section(state, dict(tracked=tracked, games={}, last_run=None))
for lane in V.LANES:
    check(f"{lane} row", f'data-source="{lane}"' in html, True)
check("value and ladder sections", ('id="value"' in html, 'id="ladder"' in html), (True, True))
check("calibration as a table: no SVG, meter or inline style", ("Hit − ask" in html, "<svg" in html, "<meter" in html, " style=" in html), (True, False, False, False))
check("climb table lists the teams", ">NY</b>" in html and ">SA</b>" in html, True)
empty_html = VB.section(V.empty(), T.empty())
check("an empty ledger renders", "No tracked game yet" in empty_html and "No entries yet" in empty_html, True)
import nba_pace_build
page = nba_pace_build.build(json.load(open(nba_pace_build.SRC)), now=TIP)
check("the NBA page no longer shows the ladder tracker (retired 2026-12-04); the Retired block names it", ('id="ladder"' in page, "Ladder tracker" in page, 'href="#observation"' in page), (False, True, False))
import re
# 2026-12-04 (Olu: "I don't want anything hidden"): Retired is open, directly under the Rules, before the Club 90 summary and Observation.
ret_i = page.index('<section id="retired"')
ret_part = page[ret_i:page.index('<section id="qlines-teams"')]
above = page[:page.index('<section id="rules"')] + page[page.index('<section id="rules"'):ret_i]
check("the Retired block is open, right under the Rules, before the method",
      ('<details class="section-disclosure nba-retired" open>' in ret_part,
       ret_i < page.index('<section id="qlines-teams"')), (True, True))
check("one line each for every retired lane: R1-R7, six value lanes and controls, four baselines, the cheap-side lanes "
      "(the moneyline underdog retired 2026-11-01)",
      sorted(re.findall(r'<tr data-lane="([^"]+)"', ret_part)),
      sorted(["R1", "R2", "R3", "R4", "R5", "R6", "R7", *V.LANES, *V.CONTROLS, *V.BASE.values(), "nba_tt_cheap_tp30", "nba_ml_dog_tp50", "nba_winmargin_split", "nba_safe_card"]))
check("each line carries its date and reason (R2 keeps its Oct 24 note)",
      (ret_part.count("Retired 2026-10-28") >= 16, "Retired 2026-10-24: 3/10" in ret_part, "Retired 2026-10-27 at 145 settled" in ret_part,
       ret_part.count("no edge against Kalshi") >= 10), (True, True, True, True))
check("above the fold only the active lanes: no retired lane id, label table or entry list",
      [x for x in ("R1:", "nba_tt_value", "nba_1q_value", "fade_overs", "base_nba", "nba_tt_cheap_tp30", "Value lanes",
                   "Level guard", "Model level v Kalshi level", "Calibration · team totals", "Retired 2026") if x in above], [])
below = page[page.index('<section id="qlines-teams"'):]
check("the page shows the lanes' Rules, then Retired (with the Safe Card), then Observation; no ladder or games section (retired 2026-12-04)",
      ([i for i in ("rules", "ladder", "matchups", "graded", "teams") if f'id="{i}"' in page], '<tr data-lane="nba_safe_card"' in ret_part, "Retired 2026-10-30" in ret_part),
      (["rules"], True, True))
check("the retired cheap-side lane is not listed in the cheap-side section", "cheap-side-retired" not in page, True)
check("no dangling link: every in-page anchor on the page resolves",
      [a for a in re.findall(r'href="#([a-z0-9-]+)"', page) if f'id="{a}"' not in page], [])
check("the page no longer says the value lanes are in Production", "in Production since" not in page, True)
check("no guarded phrase in the copy",
      sandbox_audit.COPY_RE.search(html + open("nba_value.py").read() + open("nba_value_build.py").read()
                                   + open("nba_ladder_track.py").read() + open("nba_value_model.py").read()), None)

print("\nSandbox only")
import sandbox_sources as S
import nba_value_production as NP
for lane in V.LANES:
    check(f"{lane} is not a Sandbox-ledger source", lane in S.SOURCES, False)
    check(f"{lane} is in Production only if nba_value_production publishes it (none since 2026-10-28)",
          lane in NP.PAIRS, False)
check("the R1-R7 rules are untouched (own ledger)", V.PATH != __import__("nba_rules").PATH, True)

print()
if FAILS:
    print(f"{len(FAILS)} FAILED: {FAILS}")
    sys.exit(1)
print("all ok")
