#!/usr/bin/env python3
"""Offline checks for the NBA quarter lines lane (nba_qlines.py): the tracker (no look-ahead), the gate, the rung rule (harder direction only), one entry for
two qualifying teams, the blind control, drop and re-enter, settlement, the page and the public copy."""
import datetime as dt
import json
import os
import re
import sys

import nba_qlines as Q
import nba_qlines_build as B
import sandbox_audit
import sandbox_build
from fmt import when as fmt_when

FAILS = []
UTC = dt.timezone.utc
ET = Q.ET


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def game(i, day, home, away, h, a):
    """h, a: period lists."""
    t = dt.datetime.fromisoformat(day + "T19:00:00").replace(tzinfo=ET)
    return dict(id=str(i), t=t.timestamp(), day=day, home=home, away=away, ls={home: h, away: a})


def days(n, start=dt.date(2026, 10, 20)):
    return [(start + dt.timedelta(days=i)).isoformat() for i in range(n)]


# ---- the tracker: hits, games, no look-ahead
print("tracker")
HI, LO = [35, 35, 35, 35], [20, 20, 20, 20]               # 3Q combined 70 (over 53.5 and 64.5 hit, under miss) / 40 (over miss, under hit)
ds = days(12)
games = [game(i, ds[i], "AAA", "BBB", HI, HI) for i in range(10)]
r = Q.team_rows(games, "3Q", "over")
check("10 hits in 10 games qualifies at 100%", (r["AAA"]["hits"], r["AAA"]["n"], r["AAA"]["qualifies"]), (10, 10, True))
check("qualified since the 10th game's day", r["AAA"]["since"], ds[9])
check("9 games is below the floor even at 100%", Q.team_rows(games[:9], "3Q", "over")["AAA"]["qualifies"], False)
r = Q.team_rows(games, "3Q", "over", before=ds[9])
check("no look-ahead: games on or after the night are not counted", (r["AAA"]["n"], r["AAA"]["qualifies"]), (9, False))
check("under counts the other side (total below the line)", Q.team_rows(games, "3Q", "under")["AAA"]["hits"], 0)
check("1H is the first two periods", Q.total(game(1, ds[0], "A", "B", [10, 20, 99, 99], [30, 40, 99, 99]), (1, 2)), 100)
ot = game(2, ds[0], "A", "B", [10, 10, 10, 10, 7], [10, 10, 10, 10, 5])
check("2H counts overtime, 4Q does not", (Q.total(ot, (3, 4), True), Q.total(ot, (4,))), (52, 20))
check("an unscorable game (3 periods) is skipped", Q.hit(game(3, ds[0], "A", "B", [1, 2, 3], [1, 2, 3]), "4Q", "over"), None)

# ---- drop and re-enter
print("\ndrop and re-enter")
seq = games + [game(10, ds[10], "AAA", "BBB", LO, LO)]            # 10/11 = 90.9%, still in
check("10/11 is 91%: still qualifies", Q.team_rows(seq, "3Q", "over")["AAA"]["qualifies"], True)
seq2 = seq + [game(11, ds[11], "AAA", "BBB", LO, LO)]             # 10/12 = 83%: out at once
r = Q.team_rows(seq2, "3Q", "over")
check("10/12 is below 90%: stops at once, no since", (r["AAA"]["qualifies"], r["AAA"]["since"]), (False, None))
more = [game(20 + i, days(30)[12 + i], "AAA", "BBB", HI, HI) for i in range(10)]   # 20/22 = 90.9%
r = Q.team_rows(seq2 + more, "3Q", "over")
check("climbs back: qualifies again, since the game that put it back over the bar", (r["AAA"]["qualifies"], r["AAA"]["since"]), (True, days(30)[19]))

# ---- the rung rule
print("\nrung rule")
def mk(strike, bid, ask, g="BBB@AAA"):
    a, h = g.split("@")
    return dict(ticker=f"KXNBA3QTOTAL-26NOV23{a}{h}-{int(strike + 0.5)}", event_ticker=f"KXNBA3QTOTAL-26NOV23{a}{h}", floor_strike=strike,
                yes_bid_dollars=str(bid), yes_ask_dollars=str(ask))
G = dict(id="9", tip=dt.datetime(2026, 11, 23, 23, 0, tzinfo=UTC), home="AAA", away="BBB")
ladder = {"3Q": [mk(50.5, .80, .82), mk(52.5, .60, .62), mk(54.5, .40, .42), mk(55.5, .30, .32), mk(56.5, .20, .22), mk(64.5, .50, .52), mk(63.5, .46, .48), mk(62.5, .30, .33), mk(66.5, .70, .72)]}
x, why = Q.pick_rung(ladder, G, "3Q", "over")
check("over 53.5 not listed: the nearest HIGHER rung (54.5), never the lower 52.5", (x["rung"], x["offset"], x["price"], x["side"]), (54.5, 1, 0.42, "yes"))
x, why = Q.pick_rung(ladder, G, "3Q", "under")
check("under 64.5 listed: the exact line, NO price = 1 - YES bid", (x["rung"], x["offset"], x["price"], x["side"]), (64.5, 0, 0.5, "no"))
lad2 = {"3Q": [mk(66.5, .70, .72), mk(61.5, .2, .22)]}
x, why = Q.pick_rung(lad2, G, "3Q", "under")
check("under: only a HIGHER rung (66.5) or one 3 away below (61.5): 61.5 is 3 points harder, used", (x["rung"], x["offset"]), (61.5, 3))
x, why = Q.pick_rung({"3Q": [mk(66.5, .70, .72)]}, G, "3Q", "under")
check("under: a higher rung is never taken", (x, why), (None, "no rung within 3 points"))
x, why = Q.pick_rung({"3Q": [mk(52.5, .6, .62)]}, G, "3Q", "over")
check("over: a lower rung is never taken", (x, why), (None, "no rung within 3 points"))
x, why = Q.pick_rung({"3Q": [mk(53.5, .40, .50)]}, G, "3Q", "over")
check("a wide spread (10c) is no entry", (x, why), (None, "wide"))
x, why = Q.pick_rung({"3Q": [mk(54.5, .40, .42, "ZZZ@AAA")]}, G, "3Q", "over")
check("another game's market is not used", (x, why), (None, "no market"))

# ---- entries: one for two qualifying teams, blind in every game, nothing for non-qualifying
print("\nentries")
doc = {"games": [game(i, ds[i], "AAA", "BBB", HI, HI) for i in range(10)] + [game(100 + i, ds[i], "CCC", "DDD", LO, LO) for i in range(10)]}
st = Q.empty()
now = dt.datetime(2026, 11, 23, 22, 30, tzinfo=UTC)
mk3 = {s: [] for s in Q.SECTIONS}
mk3["3Q"] = [mk(53.5, .60, .62), mk(64.5, .50, .52), mk(53.5, .60, .62, "DDD@CCC"), mk(64.5, .50, .52, "DDD@CCC")]
g1 = dict(id="1", tip=dt.datetime(2026, 11, 23, 23, 0, tzinfo=UTC), home="AAA", away="BBB")
g2 = dict(id="2", tip=dt.datetime(2026, 11, 23, 23, 0, tzinfo=UTC), home="CCC", away="DDD")
new = Q.look_many(st, doc, [g1, g2], mk3, now)
over = st["rules"]["qlines_3Q_over"]["picks"]
check("both AAA and BBB qualify on 3Q over: ONE entry", (len(over), over[0]["qualifying"], over[0]["game_id"]), (1, ["AAA", "BBB"], "1"))
check("an over buys the YES ask", (over[0]["side"], over[0]["price"]), ("yes", 0.62))
check("no entry for the game whose teams do not qualify", [p["game_id"] for p in over], ["1"])
check("the blind control covers BOTH games", sorted(p["game_id"] for p in st["rules"]["qlines_3Q_over_blind"]["picks"]), ["1", "2"])
und_rows = st["rules"]["qlines_3Q_under"]["picks"]
check("under: only the LO game (CCC, DDD at 10/10 below 64.5) enters, one entry, NO at 1 - bid; blind in both games",
      ([(p["game_id"], p["qualifying"], p["side"], p["price"]) for p in und_rows], len(st["rules"]["qlines_3Q_under_blind"]["picks"])), ([("2", ["CCC", "DDD"], "no", 0.5)], 2))
check("a section with no markets enters nothing", len(st["rules"]["qlines_1Q_over_blind"]["picks"]), 0)
check("each game is read once and logged", sorted(st["looks"]), ["1", "2"])
check("the lane row points at its blind row", over[0]["matches"] in [p["id"] for p in st["rules"]["qlines_3Q_over_blind"]["picks"]], True)
check("due(): only a game 15-40 minutes out and not yet read",
      [g["id"] for g in Q.due([dict(g1, tip=now + dt.timedelta(minutes=30)), dict(g2, tip=now + dt.timedelta(minutes=50)),
                               dict(g1, id="3", tip=now + dt.timedelta(minutes=10))], now, {})], ["1"])
# the gate is as of the night: games finished earlier the same night do not count
today_game = game(500, "2026-11-23", "AAA", "BBB", LO, LO)
doc2 = {"games": doc["games"] + [today_game]}
st2 = Q.empty()
Q.look_many(st2, doc2, [g1], mk3, now)
check("a game played TONIGHT is not in the gate (still one entry)", len(st2["rules"]["qlines_3Q_over"]["picks"]), 1)
tr = {"games": [game(i, ds[i], "AAA", "BBB", HI, HI) for i in range(9)]}
st3 = Q.empty()
Q.look_many(st3, tr, [g1], mk3, now)
check("9 games: no entry (the floor)", len(st3["rules"]["qlines_3Q_over"]["picks"]), 0)

# ---- settle
print("\nsettle")
row = dict(over[0], status="open")
Q.settle_row(row, 1.0)
c = 0.62 + Q.fee(0.62)
check("over wins when YES pays: profit 1 - cost", (row["status"], row["profit"]), ("won", round(1 - c, 4)))
und = dict(id="u", rule="qlines_3Q_under", side="no", price=0.5, night="2026-11-23", status="open")
Q.settle_row(und, 1.0)
check("an under (NO) loses when YES pays", (und["status"], und["payout"], und["profit"] < 0), ("lost", 0.0, True))
und2 = dict(und, status="open")
Q.settle_row(und2, 0.0)
check("an under (NO) wins when YES does not pay", (und2["status"], und2["payout"]), ("won", 1.0))


class FakeFetch:
    def __init__(self, result):
        self.result = result

    def __call__(self, path):
        return {"market": dict(status="settled", result=self.result)}


st4 = {"rules": {"qlines_3Q_over": {"picks": [dict(over[0], status="open")]}}}
errs = Q.settle(st4, now + dt.timedelta(hours=6), FakeFetch("yes"))
check("settle() grades a finished game from Kalshi's result", (errs, st4["rules"]["qlines_3Q_over"]["picks"][0]["status"]), ([], "won"))
st5 = {"rules": {"qlines_3Q_over": {"picks": [dict(over[0], status="open")]}}}
Q.settle(st5, now, FakeFetch("yes"))
check("an unfinished game is left open", st5["rules"]["qlines_3Q_over"]["picks"][0]["status"], "open")
check("status text reads n of 10, then 30", (Q.status_text(3), Q.status_text(12), Q.status_text(31)),
      ("3 of 10 settled · read at 10", "12 settled · first read (10) due · next at 30", "31 settled · second read (30) due"))

# ---- the config and the live data
print("\nconfig")
check("six sections, all with both lines (the half lines are live)", [(s, Q.LINES[s]["over"], Q.LINES[s]["under"]) for s in Q.SECTIONS],
      [("1Q", 51.5, 59.5), ("2Q", 50.5, 63.5), ("3Q", 53.5, 64.5), ("4Q", 48.5, 62.5), ("1H", 104.5, 119.5), ("2H", 100.5, 115.5)])
check("24 lanes (6 sections x 2 directions x lane and blind)", len(Q.ALL_LANES), 24)
check("the bar and the floor are config", (Q.THRESHOLD, Q.MIN_GAMES), (0.9, 10))
live = Q.load_games()["games"]
if len(live) >= 200:
    TOP = lambda s, d: {t: f"{v['hits']}/{v['n']}" for t, v in Q.team_rows(live, s, d, before="2026-11-23").items() if v["qualifies"]}   # noqa: E731
    check("Nov 22 sanity (3Q over 53.5): MIL 17/17, MEM 16/17, PHX 14/15", {t: TOP("3Q", "over").get(t) for t in ("MIL", "MEM", "PHX")},
          {"MIL": "17/17", "MEM": "16/17", "PHX": "14/15"})
    check("Nov 22 sanity: 4Q under 62.5 SAC 16/16, 1Q under 59.5 MIL 16/17", (TOP("4Q", "under").get("SAC"), TOP("1Q", "under").get("MIL")), ("16/16", "16/17"))

# ---- the page
print("\npage")
html = B.section(st, doc)
check("eight collapsed folds (bets, the six sections, rule details), none open", (html.count('class="fold nba-qline"'), bool(re.search(r"<details[^>]*\bopen\b", html))), (8, False))
check("the sections in order", [s for s in ("1q", "2q", "3q", "4q", "1h", "2h") if f'id="qlines-{s}"' in html], ["1q", "2q", "3q", "4q", "1h", "2h"])
check("one line a rule (Nov 23, Nov 25 cushion, Nov 25 value, control), each with the read rule", [x for x in ("filtered", "filtered · cushion", "filtered · value", "control") if f"<b>{x}" in html] == list(("filtered", "filtered · cushion", "filtered · value", "control"))
      and "read at 10, then 30" in html, True)
check("the category table: a row per category and line, a column per dated rule and the control", (html.count('class="club-cats"'), "<th>Category</th>" in html and all(f'<th class="num">{x}</th>' in html for x in ("filtered", "filtered · cushion", "filtered · value", "control")),
      html[html.index('class="club-cats"'):].split("</table>")[0].count("<tr>") - 1), (1, True, 12))
check("the qualifying line stays", "Qualifying now" in html, True)
check("a collapsed team cushion table per direction: hit rate, median cushion, safe line, last v2 value rung", ("Team cushions · over" in html, "Median cushion" in html, "Safe line" in html), (True, True, True))
check("the 3Q table lists the qualifying teams with hits/games", "10/10" in html and "AAA" in html, True)
check("header: entries and the tracker's last day, not games read", ("0 entries" in html or "1 entry" in html or "entries" in html, "games read" in html, "tracker through" in html), (True, False, True))
check("the tables carry no thead (sandbox_build.label_cells names their cells for the phone cards)", "<thead" in html, False)
labelled = sandbox_build.label_cells(html)
check("after labelling: the record cells carry their column names", all(f'data-l="{c}"' in labelled for c in ("Category",) + ("filtered", "filtered · cushion", "filtered · value", "control") + ("Cleared by", "Actual")), True)
check("the open team table lists only teams at 85%+ (a 40% team is in All teams only)", ('<td><b>CCC</b></td>' in B.teams_table(doc["games"], "3Q", "over"), '<td><b>CCC</b></td>' in B.teams_table(doc["games"], "3Q", "over", True)), (False, True))
check("team codes follow Kalshi's (ESPN NY, SA, GS, NO, UTAH, WSH)", [B.code(x) for x in ("NY", "SA", "GS", "NO", "UTAH", "WSH", "MIL")], ["NYK", "SAS", "GSW", "NOP", "UTA", "WAS", "MIL"])
check("every one of the 30 teams maps to a code the leaderboard uses", sorted(B.code(t) for t in {x for g in live for x in (g["home"], g["away"])}) == sorted(
      "ATL BKN BOS CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAS SAC TOR UTA WAS".split()) if len(live) >= 200 else True, True)
check("a game name is shown with Kalshi codes", B.game_name("NY @ GS"), "NYK @ GSW")
check("n of 10 shows", "of 10 settled" in html, True)
idx = B.index_html(st)
check("the Sandbox index links each running filtered rule to the NBA Rules list (the summary fold is gone, 2026-12-04); 4Q has none (over retired Dec 3, under Dec 4)",
      (idx.count('href="./nba.html#rules"'), "./nba.html#qlines-" in idx), (len([1 for s in Q.SECTIONS for d in Q.DIRS if Q.lane(s, d) not in Q.RETIRED]), False))
bad = [m.group(0) for m in sandbox_audit.COPY_RE.finditer(html + idx)]
check("public copy passes the guard", bad, [])
check("no inline style or SVG", ("style=" in html or "<svg" in html), False)
check("display names: each fold and index row is Club 90 · <section> · <role>, lane ids unchanged; a retired rule leaves the index", (all(f"<h3>Club 90 · {x}</h3>" in html for x in Q.SECTIONS), "Club 90 · 3Q under · filtered" in B.index_html(st), "qlines_3Q_under" in B.index_html(st), "qlines_3Q_over\"" in B.index_html(st)), (True, True, True, False))   # 3Q over retired 2026-12-03
check("an empty ledger still renders", "<h2>Club 90 · quarter &amp; half lines</h2>" in B.section(Q.empty(), {"games": []}), True)

# ---- the one-off backfill of the first slate (2026-11-23)
print("\nbackfill")
BTIP = dt.datetime(2026, 11, 24, 0, 30, tzinfo=UTC)                          # a Nov 23 (ET) tip
bg = lambda i, h, a, day="2026-11-23": dict(id=str(i), t=BTIP.timestamp(), day=day, home=h, away=a, ls={h: [35] * 4, a: [35] * 4})   # noqa: E731
past = [game(i, ds[i], "AAA", f"Q{i}", 35, 35) for i in range(10)]
for g in past:
    g["ls"] = {"AAA": [35, 35, 35, 35], g["away"]: [35, 35, 35, 35]}
bdoc = {"games": past + [bg(900, "AAA", "BBB"), bg(901, "XXX", "YYY", day="2026-11-22")]}
ev = "KXNBA3QTOTAL-26NOV23BBBAAA"
settled = {"markets": [dict(ticker=ev + "-54", event_ticker=ev, floor_strike=54.5, status="finalized", result="yes"),
                       dict(ticker=ev + "-56", event_ticker=ev, floor_strike=56.5, status="finalized", result="yes"),
                       dict(ticker=ev + "-65", event_ticker=ev, floor_strike=64.5, status="finalized", result="no")], "cursor": ""}
tgt = int((BTIP - dt.timedelta(minutes=30)).timestamp())
cand = lambda end, b, a: {"end_period_ts": end, "yes_bid": {"close_dollars": str(b)}, "yes_ask": {"close_dollars": str(a)}}   # noqa: E731


def bfetch(path):
    if "status=settled" in path:
        return settled if "KXNBA3QTOTAL" in path else {"markets": [], "cursor": ""}
    if "/candlesticks" in path and "KXNBA3QTOTAL" in path:
        return {"market_tickers": [ev + "-54", ev + "-56", ev + "-65"],
                "market_candlesticks": [[cand(tgt - 3600, 0.50, 0.52), cand(tgt - 60, 0.60, 0.62), cand(tgt + 600, 0.10, 0.90)], [cand(tgt - 60, 0.20, 0.40)],
                                        [cand(tgt - 60, 0.30, 0.45)]]}
    return {"market_tickers": [], "market_candlesticks": []}


stb = Q.empty()
new = Q.backfill_slate(stb, bdoc, BTIP + dt.timedelta(hours=6), fetch=bfetch)
lane_rows = stb["rules"]["qlines_3Q_over"]["picks"]
snap = dict(lane_rows[0])
check("the candle quote at tip-30 is the price: the last candle at or before it (not the later wide one)", [(p["rung"], p["price"], p["offset"]) for p in lane_rows], [(54.5, 0.62, 1)])
check("a rung whose candle spread is wider than 5c is the live 'wide' skip", (len(stb["rules"]["qlines_3Q_under"]["picks"]), stb["looks"]["900"]["skipped"].get("3Q under: wide")), (0, 1))
check("every row is tagged backfilled with the source, entered at tip-30", all(p.get("backfilled") is True and p["source"] == "candles@tip-30" and p["lead_min"] == 30.0
      for ln in stb["rules"].values() for p in ln["picks"]), True)
check("only Nov 23 games are read (the Nov 22 game is not)", sorted(stb["looks"]), ["900"])
check("the qualifier is the lane's own: AAA at 10/10 before the night, so a lane row and a control row", (len(lane_rows), len(stb["rules"]["qlines_3Q_over_blind"]["picks"])), (1, 1))
check("it settles normally from Kalshi's result", Q.settle(stb, BTIP + dt.timedelta(hours=6), lambda p: {"market": dict(status="finalized", result="yes")}) == []
      and lane_rows[0]["status"], "won")
check("a second pass adds nothing (a game already read is left alone)", Q.backfill_slate(stb, bdoc, BTIP, fetch=bfetch), [])
live = Q.empty()
g_live = dict(id="900", tip=BTIP, home="AAA", away="BBB")
mk_live = {s: [] for s in Q.SECTIONS}
mk_live["3Q"] = [dict(ticker=ev + "-54", event_ticker=ev, floor_strike=54.5, yes_bid_dollars="0.60", yes_ask_dollars="0.62")]
Q.look_many(live, bdoc, [g_live], mk_live, BTIP - dt.timedelta(minutes=30))
lr = live["rules"]["qlines_3Q_over"]["picks"][0]
check("the backfill reuses look_many: the same row a live read at tip-30 writes, but for the tag", {k: v for k, v in snap.items() if k not in ("backfilled", "source")}, lr)
try:
    Q.backfill_slate(Q.empty(), bdoc, BTIP, day="2026-11-24", fetch=bfetch)
    refused = False
except ValueError:
    refused = True
check("the date is hard-coded: any other day is refused", refused, True)
page = B.section(stb, bdoc)
check("backfilled rows sit under their own toggle and the count stays visible", ("Backfilled entries" in page, "(1 backfilled)" in page, "1 of 1 entries backfilled" in page), (True, True, True))
check("a ledger with no backfill shows no marker", ("backfilled" in B.section(Q.empty(), {"games": []})), False)
check("the backfill copy passes the public guard", [m.group(0) for m in sandbox_audit.COPY_RE.finditer(page)], [])

# ---- copy fixes (2026-11-24): the overall line, the live-reads sentence, last live read / last settle
print("\ncopy")
ov = B.section(stb, bdoc)
a24 = Q.stats([p for s in Q.SECTIONS for d in Q.DIRS for p in stb["rules"][Q.lane(s, d)]["picks"]])
b24 = Q.stats([p for s in Q.SECTIONS for d in Q.DIRS for p in stb["rules"][Q.lane(s, d, True)]["picks"]])
check("an overall line under the header: lane won-lost, return v blind return and its won-lost, labelled incl. Nov 23 backfill (2026-11-29)",
      f'<b>All sections (incl. Nov 23 backfill):</b> {a24["won"]}-{a24["n"] - a24["won"]} · {B._pct(a24["ret"], True)} v blind {B._pct(b24["ret"], True)} ({b24["won"]}-{b24["n"] - b24["won"]})</p>' in ov, True)
check("the overall return is profit over price plus fee across the settled rows",
      round(a24["ret"], 6), round(sum(p["profit"] for ln in stb["rules"].values() for p in ln["picks"] if p["rule"].count("blind") == 0 and p.get("profit") is not None)
                                   / sum(Q.cost(p["price"]) for ln in stb["rules"].values() for p in ln["picks"] if p["rule"].count("blind") == 0 and p.get("profit") is not None), 6))
check("no live reads yet: the sentence about live reads is hidden", "were live reads" in ov, False)
mixed = Q.empty()
mixed["rules"]["qlines_3Q_over"]["picks"] = [dict(lane_rows[0], backfilled=True), dict(lane_rows[0], id="live1", backfilled=False)]
check("once live reads exist it says how many", "1 were live reads." in B.section(mixed, bdoc) and "1 of 2 entries backfilled" in B.section(mixed, bdoc), True)
check("labelled 'Last live read' and 'Last settle'; none yet on an empty ledger", ("Last live read none yet · Last settle none yet" in B.section(Q.empty(), {"games": []}), "Last read" in B.section(Q.empty(), {"games": []})), (True, False))
NOWC = dt.datetime(2026, 11, 25, 3, 0, tzinfo=UTC)
sr = Q.empty()
Q.run(sr, {"games": []}, NOWC, get=lambda u: {"events": []}, fetch=lambda p: {"markets": [], "cursor": ""})
check("a run with no game due settles but is not a live read", (sr.get("last_settle"), sr.get("last_live_read")), (NOWC.isoformat(), None))
check("the backfill is not a live read either", "last_live_read" in stb, False)
check("a read in the window stamps the last live read", "last_live_read" in (lambda s: (Q.run(s, bdoc, BTIP - dt.timedelta(minutes=30), get=lambda u: {"events": [dict(id="900", date=BTIP.strftime("%Y-%m-%dT%H:%MZ"), season={"type": 2}, competitions=[dict(status={"type": {"name": "STATUS_SCHEDULED"}}, competitors=[dict(homeAway="home", team={"abbreviation": "AAA"}), dict(homeAway="away", team={"abbreviation": "BBB"})])])]} if "scoreboard" in u else {}, fetch=bfetch), s)[1])(Q.empty()), True)

# ---- the last live read comes from the looks (2026-11-24)
print("\nlast live read")
ll = Q.empty()
ll["looks"] = {"1": dict(at="2026-11-24T23:30:33+00:00", game="DET @ ORL", priced=7, skipped={"2H over: wide": 1}, entered={}, lead_min=29.4),
               "2": dict(at="2026-11-23T23:30:00+00:00", game="MEM @ CHA", priced=12, skipped={}, entered={}, lead_min=30.0, backfilled=True, source="candles@tip-30"),
               "3": dict(at="2026-11-24T20:00:00+00:00", game="X @ Y", priced=1, skipped={}, entered={}, lead_min=20.0)}
check("a look with only controls and skips (no lane entry) counts; the newest live look wins", B.last_live_read(ll), "2026-11-24T23:30:33+00:00")
ll["looks"]["4"] = dict(at="2026-11-25T05:00:00+00:00", game="Z @ W", priced=3, skipped={}, entered={}, lead_min=30.0, backfilled=True)
check("a backfilled look never counts, however late its stamp", B.last_live_read(ll), "2026-11-24T23:30:33+00:00")
check("with no live look it falls back to the stored stamp, else None", (B.last_live_read(dict(looks={"4": ll["looks"]["4"]}, last_live_read="2026-11-24T21:00:00+00:00")),
      B.last_live_read(dict(looks={"4": ll["looks"]["4"]}))), ("2026-11-24T21:00:00+00:00", None))
check("the page shows it as the last live read, not 'none yet'", ("Last live read none yet" in B.section(ll, bdoc), "Last live read none yet" in B.section(Q.empty(), {"games": []})), (False, True))
import fmt
check("and shows the 23:30Z read's own time", fmt.when("2026-11-24T23:30:33+00:00") in B.section(ll, bdoc), True)

# ---- v2: cushion and value rungs (2026-11-25)
print("\nv2")
V = [30] * 10 + [31] * 10                                     # 20 prior games' 3Q totals for team AAA: 18 over 53.5 by a lot
v2games = [game(i, ds[i % 14], "AAA", f"Z{i}", 35, 35) for i in range(10)]       # total 70 each: over 53.5/56.5/60.5/64.5 all hit, 70.5 miss
for g in v2games:
    g["ls"] = {"AAA": [35, 35, 35, 35], g["away"]: [35, 35, 35, 35]}
v2doc = {"games": v2games}
evv = "KXNBA3QTOTAL-26NOV25BBBAAA"
ladder_v2 = {s: [] for s in Q.SECTIONS}
mkv = lambda f, b, a: dict(ticker=f"{evv}-{int(f + .5)}", event_ticker=evv, floor_strike=f, yes_bid_dollars=str(b), yes_ask_dollars=str(a))   # noqa: E731
ladder_v2["3Q"] = [mkv(53.5, .90, .92), mkv(56.5, .84, .86), mkv(60.5, .70, .72), mkv(64.5, .50, .52), mkv(70.5, .10, .12)]
g2 = dict(id="777", tip=dt.datetime(2026, 11, 26, 0, 0, tzinfo=UTC), home="AAA", away="BBB")
st2 = Q.empty()
Q.look_many(st2, v2doc, [g2], ladder_v2, dt.datetime(2026, 11, 25, 23, 30, tzinfo=UTC))
cu, va = st2["rules"]["nba_qlines_v2_3Q_over_cushion"]["picks"], st2["rules"]["nba_qlines_v2_3Q_over_value"]["picks"]
check("v2_cushion: the hardest rung AAA still clears at 90% over 10 games: 64.5 (the 70.5 rung has a 0% record)", [(p["rung"], p["offset"], p["team"], p["price"]) for p in cu], [(64.5, 11.0, "AAA", 0.52)])
check("v2_value: the biggest hit rate minus cost among cleared rungs: the cheap 64.5 (100% at 0.52 + fee)", [(p["rung"], round(p["value"], 3)) for p in va], [(64.5, round(1 - Q.cost(0.52), 3))])
check("v2 rows carry the v1 line, the team's record and the lane id", (cu[0]["v1_line"], cu[0]["rate"], cu[0]["games"], cu[0]["rule"], cu[0]["id"].startswith("nba_qlines_v2_3Q_over_cushion:")), (53.5, 1.0, 10, "nba_qlines_v2_3Q_over_cushion", True))
check("v1 is unchanged beside it: its lane row is at the v1 line", [p["rung"] for p in st2["rules"]["qlines_3Q_over"]["picks"]], [53.5])
st9 = Q.empty()
Q.look_many(st9, {"games": v2games[:9]}, [g2], ladder_v2, dt.datetime(2026, 11, 25, 23, 30, tzinfo=UTC))
check("v2 shares v1's gate: a team under the floor (9 games) gets no v2 row", sum(len(st9["rules"][n]["picks"]) for n in Q.V2_LANES), 0)
ch, vl = Q.v2_choose(Q.usable_rungs(ladder_v2, g2, "3Q", "over"), {"AAA": [70] * 10}, 53.5, "over")
check("v2_choose directly: cushion 64.5 and value 64.5 on a 70-point team", (ch["rung"]["rung"], vl["rung"]["rung"]), (64.5, 64.5))
ch, vl = Q.v2_choose(Q.usable_rungs(ladder_v2, g2, "3Q", "over"), {"AAA": [70] * 9}, 53.5, "over")
check("fewer than 10 games: no v2 pick", (ch, vl), (None, None))
ch, vl = Q.v2_choose(Q.usable_rungs(ladder_v2, g2, "3Q", "over"), {"AAA": [70] * 10, "BBB": [58] * 10}, 53.5, "over")
check("both teams qualifying: the harder rung (the team that clears more)", ch["team"], "AAA")
under_l = {s: [] for s in Q.SECTIONS}
under_l["3Q"] = [dict(ticker="U-60", event_ticker=evv, floor_strike=60.5, yes_bid_dollars="0.10", yes_ask_dollars="0.12"), dict(ticker="U-64", event_ticker=evv, floor_strike=64.5, yes_bid_dollars="0.30", yes_ask_dollars="0.32"),
                 dict(ticker="U-70", event_ticker=evv, floor_strike=70.5, yes_bid_dollars="0.80", yes_ask_dollars="0.82")]
ch, vl = Q.v2_choose(Q.usable_rungs(under_l, g2, "3Q", "under"), {"AAA": [50] * 10}, 64.5, "under")
check("an under: harder means LOWER (60.5 over 64.5), priced as NO at 1 - bid", (ch["rung"]["rung"], ch["rung"]["price"], ch["rung"]["side"]), (60.5, 0.9, "no"))
check("a wide quote is not a v2 rung", [r["rung"] for r in Q.usable_rungs({"3Q": [mkv(53.5, .50, .70)]}, g2, "3Q", "over")], [])
# actual and cleared by
cu0 = cu[0]
sx = Q.empty()
sx["rules"]["nba_qlines_v2_3Q_over_cushion"]["picks"] = [dict(cu0, status="won", game_id="900")]
Q.fill_actuals(sx, bdoc)
check("a settled v2 row stores the actual total and 'cleared by' (actual - rung, signed for the direction)", (sx["rules"]["nba_qlines_v2_3Q_over_cushion"]["picks"][0]["actual"],
      sx["rules"]["nba_qlines_v2_3Q_over_cushion"]["picks"][0]["cleared"]), (70, 5.5))
check("24 v2 lanes with their own ids; v1 lane list unchanged", (len(Q.V2_LANES), len(Q.ALL_LANES)), (24, 24))

# ---- the bets list (2026-11-25)
print("\nbets list")
bs = Q.empty()
mkp = lambda i, start, rule, status, cleared, backfilled=False, **kw: dict(id=i, rule=rule, section="3Q", direction="over", game="NY @ GS", start=start, line=53.5, rung=54.5, price=0.6, status=status,   # noqa: E731
                                                                          cleared=cleared, actual=None if cleared is None else 54.5 + cleared, ret=0.5 if status == "won" else -1.0, backfilled=backfilled, **kw)
bs["rules"]["qlines_3Q_over"]["picks"] = [mkp("a", "2026-11-24T23:00:00+00:00", "qlines_3Q_over", "won", 3.5), mkp("b", "2026-11-25T23:00:00+00:00", "qlines_3Q_over", "open", None),
                                         mkp("c", "2026-11-23T23:00:00+00:00", "qlines_3Q_over", "lost", -2.5, backfilled=True)]
bs["rules"]["nba_qlines_v2_3Q_over_cushion"]["picks"] = [mkp("d", "2026-11-25T01:00:00+00:00", "nba_qlines_v2_3Q_over_cushion", "won", 9.5)]
bh = B.bets_html(bs)
live_part = bh.split("Backfilled entries")[0]
check("newest first: the Nov 25 open bet, then the Nov 25 01:00 v2 bet, then the Nov 24 one", [x for x in re.findall(r"<tr><td>([^<]*)</td>", live_part)][:3], [fmt_when("2026-11-25T23:00:00+00:00"), fmt_when("2026-11-25T01:00:00+00:00"), fmt_when("2026-11-24T23:00:00+00:00")])
check("each bet names its version, category and rung; the actual and 'cleared by' show, green for a win and red for a miss", ("filtered · cushion · 3Q over 54.5" in bh, '<span class="pos">+9.5</span>' in bh, '<span class="neg">−2.5</span>' in bh, "<td class=\"num\">64</td>" in bh), (True, True, True, True))
check("the backfilled bet is under the toggle, not in the live list", ("−2.5" in bh.split("Backfilled entries")[1], "−2.5" in live_part), (True, False))

print("\nALL PASS" if not FAILS else f"\n{len(FAILS)} FAILED: {FAILS}")
sys.exit(1 if FAILS else 0)
