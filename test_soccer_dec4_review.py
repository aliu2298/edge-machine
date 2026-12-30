#!/usr/bin/env python3
"""The Soccer review of 2026-12-04 (Olu: retire a rule at 10+ settled that is losing): eleven Sandbox rules move to the Retired fold with their final
records and reasons, each entry writer stops, and the corners favourite-side Yes fade starts on a fresh record with its control inside the lane row."""
import datetime as dt
import html as H
import re
import sys

import ko_bid
import club82
import mls_tie_split
import sandbox_sources as S
import shadows
import soccer_build
import soccer_lanes
import soccer_rules as SRL9
import under_piggyback
import soccer_p4_lanes
import soccer_team_rules as TR

FAILS = []
UTC = dt.timezone.utc


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


page = soccer_build.build()
lines = [re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", ln))) for ln in re.findall(r'<summary class="sp-line.*?</summary>', page, re.S)]


def line_of(prefix):
    for t in lines:
        if t.lstrip("› ").startswith(prefix):
            return t
    return None


print("the eleven rules sit in the Retired section with their final records")
for prefix, rec in (("Corners total · favourite-side NO (v2)", "5–8 −43.0%"),
                    ("Over 3.5 when two attacking, tight sides meet Retired", "5–9 −36.1%"),
                    ("Over 3.5 when two attacking, tight sides meet, sold at 1.5x", "5–5 −30.4%"),
                    ("Before-kickoff dump bid · National teams", "9–5 −22.6%"),
                    ("La Liga BTTS in balanced matches", "5–8 −28.4%"),
                    ("Favourite to score 2+, ranked, faded · Internationals", "6–6 −17.9%"),
                    ("T1 half-time sell (shadow)", "8–14 −17.8%"),
                    ("Mid NO Mismatch", "6–7 −11.8%"),
                    ("Top-5 goalless dip · live run (ended)", "6–6 −10.6%"),
                    ("MLS tie · split sell 2x/3x", "7–14 −7.9%"),
                    ("Home side scores 2+ when two attacking, tight sides meet Retired", "8–6 −4.2%"),
                    ("Team scores 2+ when two attacking, tight sides meet", "41–35 +2.6%"),
                    ("T1 2H BTTS YES (shadow)", "1–4 −52.0%"),
                    ("An attacking, tight side scores 2+ v a low-scoring, leaky one", "14–9 +1.5%"),
                    ("Champions League · Over 3.5 when either side is attacking, tight", "12–13 +4.1%"),
                    ("A7 2H BTTS YES (shadow)", "1–3 −40.0%"),
                    ("A7 half-time sell (shadow)", "1–7 −64.3%"),
                    ("Premier League · Over 2.5 when two attacking, tight sides meet", "0–7 −100.0%"),
                    ("Argentina goalless dip · live run (ended)", "0–2 −100.0%"),
                    ("BTTS form rule · Cups", "no settled bets yet")):
    t = line_of(prefix)
    check(f"{prefix}: Retired, {rec}", bool(t) and "Retired" in t and rec in t, True)

print("\nnone of them is still a running row")
running = [t for t in lines if "Retired" not in t[:400]]
for needle in ("favourite-side NO", "sold at 1.5x", "National teams", "Mid NO Mismatch", "split sell 2x/3x", "half-time sell (shadow)"):
    check(f"{needle}: no running row", [t for t in running if needle in t and "A7" not in t and "Club leagues" not in t], [])

print("\nthe Rules header and the Retired section agree")
head = int(re.search(r'<h2>Rules</h2><span class="sm mut">[^<]*· (\d+) retired', page).group(1))
fold = page[page.find('id="retired"'):]
check("the Rules header retired count is the number of rows the Retired section lists", head, len(re.findall(r'<summary class="sp-line', fold)))

print("\nthe fade runs on a fresh record, with its control inside the row")
fade = line_of("Fade · corners total · favourite side")
check("the fade is a live row (Sandbox, or Production since 2026-12-22), not a retired one", bool(fade) and ("Sandbox" in fade or "Production" in fade) and "Retired" not in fade, True)
text = H.unescape(re.sub(r"<[^>]+>", " ", page))
check("its control is the Yes on the same rung with no favourite filter, inside the row", "Yes on the same rung, every match (no favourite filter)" in text, True)
check("the control has no row of its own", line_of("Control · corners total"), None)

print("\nthe tracker: three scopes retired, two lanes new")
for lane, sport in (("corners_fav_no", "soccer_corners"), ("liga_btts_even", "soccer_btts"), ("team2_ranked_fade", "soccer_team2_intl")):
    meta = S.SOURCES[lane]
    check(f"{lane}: no live scope, a retired one with its reason", (sport in meta["sports"], "Retired 2026-12-04" in meta["retired_sports"][sport]), (False, True))
check("the fade reads soccer_corners, one a match, five a day", (S.SOURCES["corners_fav_fade"]["sports"], S.SOURCES["corners_fav_fade"].get("one_per_corners_fixture"),
                                                                   S.SOURCES["corners_fav_fade"].get("day_cap")), (["soccer_corners"], True, 5))
check("the control is its own match-dedupe, not the lanes' shared one", (S.SOURCES["corners_fav_fade_all"].get("one_per_corners_fixture"),
                                                                          S.SOURCES["corners_fav_fade_all"].get("one_per_corners_fixture_own")), (None, True))


def rung(code, n, no_ask, yes_ask, now):
    ko = now + dt.timedelta(hours=2)
    return dict(market_id=f"KXEPLCORNERS-{code}-{n}", sport="soccer_corners", venue="kalshi_binary", corner_kind="total", corner_n=n, league="Premier League",
                espn_home="H" + code[-3:], espn_away="A" + code[-3:], start=ko.isoformat(), date=ko.date().isoformat(), price_a=yes_ask, price_b=no_ask,
                price_draw=None, untraded=False, tradeable={"a": True, "b": True}, label=f"{code} {n}+", side_a="Yes", side_b="No", url="u", volume=0.0)


NOW = dt.datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
board = lambda code, h, d, a: dict(sport="soccer", venue="kalshi", market_id=f"KXEPLGAME-{code}", price_a=h, price_b=a, price_draw=d,   # noqa: E731
                                   start=(NOW + dt.timedelta(hours=2)).isoformat(), untraded=False)
U = {"soccer": [board("26DEC05ARSBUR", 0.70, 0.20, 0.12), board("26DEC05CHEMUN", 0.36, 0.30, 0.34)],
     "soccer_corners": [rung("26DEC05ARSBUR", 9, 0.58, 0.44, NOW), rung("26DEC05ARSBUR", 10, 0.66, 0.36, NOW),
                        rung("26DEC05CHEMUN", 9, 0.58, 0.44, NOW), rung("26DEC05CHEMUN", 10, 0.66, 0.36, NOW)]}
got = S.fetch_corners_fav_fade("soccer_corners", U, now=NOW)
check("the fade: the favourite's match only, the rung the No rule would pick (10+), the Yes side", [(g["market_id"].split("-")[-1], g["pick"]) for g in got], [("10", "a")])
check("the fade's detail says Yes ask", "Yes ask 0.36" in got[0]["detail"], True)
got_all = S.fetch_corners_fav_fade_all("soccer_corners", U, now=NOW)
check("the control: both matches, the same rung, the Yes side", sorted((g["market_id"].split("-")[1], g["market_id"].split("-")[-1], g["pick"]) for g in got_all),
      [("26DEC05ARSBUR", "10", "a"), ("26DEC05CHEMUN", "10", "a")])
check("the retired No rule's own fetch is unchanged (the No side)", [g["pick"] for g in S.fetch_corners_fav_no("soccer_corners", U, now=NOW)], ["b"])

print("\nthe entry writers stop")
d_now, d_before = dt.datetime(2026, 12, 4, 12, 0, tzinfo=UTC), dt.datetime(2026, 12, 3, 12, 0, tzinfo=UTC)
check("T1 and T4 are retired from 2026-12-04, not before", (TR.retired("T1", d_now), TR.retired("T4", d_now), TR.retired("T1", d_before), TR.retired("T4", d_before)), (True, True, False, False))
check("T1-H and T1-M are retired from 2026-12-04, not before", (TR.retired("T1H", d_now), TR.retired("T1M", d_now), TR.retired("T1H", d_before), TR.retired("T1M", d_before)),
      (True, True, False, False))
check("the T1 and A7 shadows stop on the day, not before", (shadows.LANE_ENDS, shadows.lane_ended("T1", d_now), shadows.lane_ended("A7", d_now), shadows.lane_ended("A7", d_before)), ({"T1": "2026-12-04", "A7": "2026-12-04"}, True, True, False))
import soccer_rules as _SRL
check("A7 is retired from 2026-12-04, not before", (_SRL.retired("A7", d_now), _SRL.retired("A7", d_before)), (True, False))
check("the national-teams dump bid reads no game day after 2026-12-03; the club leagues none after 2026-12-29 (retired, Olu)", ko_bid.GROUP_LAST_DAY, {"national": "2026-12-03", "club": "2026-12-29"})
check("the MLS tie split reads no day after 2026-12-03", mls_tie_split.LAST_DAY, "2026-12-03")
state = {"matches": [dict(event="E1", title="t", ko=1, day="2026-12-03", league="X", labels={}, entries=[]),
                     dict(event="E2", title="t", ko=2, day="2026-12-05", league="X", labels={}, entries=[])]}
cfg = soccer_p4_lanes.BY_LANE["p4_mid_no"]
state["matches"][0]["entries"] = [dict(kind=cfg["kind"], mom=cfg["mom"], side=cfg["side"], ask=0.5, ts=1, ticker="a", team="home")]
state["matches"][1]["entries"] = [dict(kind=cfg["kind"], mom=cfg["mom"], side=cfg["side"], ask=0.5, ts=2, ticker="b", team="home")]
state["matches"][0]["labels"] = state["matches"][1]["labels"] = {"home": "O+D+", "away": "O-D+"}
check("Mid NO Mismatch counts no match after 2026-12-03", [r["event"] for r in soccer_p4_lanes.rows_for(state, "p4_mid_no")], ["E1"])
check("every retired own-ledger row is named", sorted(soccer_lanes.RETIRED_DEC4), sorted(["st_t1m", "t1m_sell15", "ko_bid_national", "shadow_t1_ht_sell", "p4_mid_no",
                                                                                      "top5_dip_live_run", "mls_tie_split", "st_t1h"]))
check("the two rows retired with a reason of their own", sorted(soccer_lanes.RETIRED_DEC4_WHY), ["afq_o15_v2", "arg_dip_live_run", "shadow_a7_2h_btts", "shadow_a7_ht_sell", "shadow_t1_2h_btts"])

print("\nthe two approved African rows say what the Production page says, and the over 1.5 filter is retired")
for prefix in ("African qualifiers · underdog to score", "African qualifiers · NO on over 3.5 when the NO ask is 80c or more"):
    t = line_of(prefix)
    check(f"{prefix}: approved for Production, waiting for the March 2027 window, record unchanged",
          bool(t) and "Approved for Production · waiting for the March 2027 window" in t and "Sandbox · paper" not in t, True)
u35 = [t for t in lines if t.lstrip("› ").startswith("African qualifiers · NO on over 3.5 when the NO ask is 80c or more")]
check("the 80c row discloses September and the 80-85c band", all(x in H.unescape(page) for x in ("September disagreed with November", "80 to 85c band (12–0); 85c and above is 4–1")), True)
o15 = line_of("African qualifiers · YES on over 1.5 when the favourite's to-score ask is 90c or more")
check("the over 1.5 filter is Retired with its 0–3 record", bool(o15) and "Retired" in o15 and "0–3" in o15, True)
check("its reason carries the whole-window read", "11–4, −8.6%" in H.unescape(page), True)
import json
reg = {r["key"]: r["waiting_on"] for r in json.load(open("data/approved_lanes.json"))["lanes"]}
for k in ("afq_u35_80|soccer_u35_intl", "afq_dog_score|soccer_team1_intl"):
    check(f"{k}: the Production registry no longer waits on a go-ahead or a follower update", ("March 2027" in reg[k], "go-ahead" in reg[k], "follower update" in reg[k]), (True, False, False))
check("no other row says it", sum("Approved for Production" in t for t in lines), 2)

print("\nClub 82 Under 3.5: three rules retired behind their control; Team 2+ keeps running")
for label, rec in (("v1 · Nov 23 rules", "13–7 −4.7%"), ("v2 value · Nov 25 rules", "12–6 −7.8%"), ("v2 cushion · Nov 25 rules", "11–7 −12.2%")):
    t = line_of(f"Club 82 · Under 3.5 · {label}")
    check(f"Club 82 · Under 3.5 · {label}: Retired, {rec}, control 47-31 −3.1%", bool(t) and "Retired" in t and rec in t and "47-31 · −3.1%" in t, True)
for label, rec in (("v1 · Nov 23 rules", "12–6 −5.4%"), ("v2 value · Nov 25 rules", "9–4 −0.3%"), ("v2 cushion · Nov 25 rules", "9–5 −8.9%")):      # Team 2+ retired 2026-12-10 (test_soccer_retire_dec10.py)
    t2 = line_of(f"Club 82 · Team 2+ · {label}")
    check(f"Club 82 · Team 2+ · {label}: Retired 2026-12-10, {rec}", bool(t2) and "Retired" in t2 and rec in t2, True)
check("the Rules header has no Club 82 count while none runs", "Club 82 ·" in re.search(r'<h2>Rules</h2><span class="sm mut">[^<]*', page).group(0), False)
check("Under 3.5 stops being read from 2026-12-04, Team 2+ does not (it ended 2026-12-10)", (club82.kind_ended("u35", d_now), club82.kind_ended("u35", d_before), club82.kind_ended("tt15", d_now)), (True, False, False))

print("\nthe Premier League over 2.5 fade: a fresh lane with its control inside the row")
fade9 = line_of("Fade · Premier League · Over 2.5 · two attacking tight sides")
check("the fade is a Sandbox row", bool(fade9) and "Sandbox" in fade9 and "Retired" not in fade9, True)
check("its control (NO on over 2.5, every Premier League match) sits inside it, with no row of its own",
      ("NO on over 2.5, every Premier League match" in text, line_of("NO on over 2.5, every Premier League match")), (True, None))
check("the look-back is disclosed", "B5's YES side went 0 of 7" in text or "0 of 7 at an average 57c" in text, True)


def _f(lg="Premier League"):
    return dict(league=lg, home="H", away="A", kickoff=(NOW9 + dt.timedelta(minutes=60)).isoformat())


NOW9 = dt.datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
check("B5F applies to an O+D− v O+D− Premier League match, B5X to every one; neither before the registration day",
      (SRL9.fade_rules(_f(), ("O+D-", "O+D-"), NOW9), SRL9.fade_rules(_f(), ("O-D-", "O+D+"), NOW9), SRL9.fade_rules(_f(), (None, None), NOW9),
       [k for k in SRL9.fade_rules(_f("La Liga"), ("O+D-", "O+D-"), NOW9) if not k.startswith("X-")], SRL9.fade_rules(_f(), ("O+D-", "O+D-"), dt.datetime(2026, 12, 3, 12, tzinfo=UTC))),
      (["B5F", "B5X"], ["B5X"], ["B5X"], [], []))
_ev = dict(event_ticker="KXEPLTOTAL-26DEC06HAA", markets=[dict(ticker="KXEPLTOTAL-26DEC06HAA-3", status="active", title="Will over 2.5 goals be scored?", yes_bid_dollars="0.55", yes_ask_dollars="0.58")])
got = SRL9.fade_picks(_f(), ("O+D-", "O+D-"), _ev, NOW9, ["B5F", "B5X"])
check("both take the NO at 1 − the YES bid (0.45), side no, one entry each", [(g["rule"], g["side"], g["price"]) for g in got], [("B5F", "no", 0.45), ("B5X", "no", 0.45)])
_ev2 = dict(_ev, markets=[dict(_ev["markets"][0], yes_bid_dollars="0.66", yes_ask_dollars="0.69")])
check("B5's own band gates the fade: a YES ask over 65c is no B5F entry, the control still enters",
      [g["rule"] for g in SRL9.fade_picks(_f(), ("O+D-", "O+D-"), _ev2, NOW9, ["B5F", "B5X"])], ["B5X"])
check("B5 is retired and writes nothing new from 2026-12-04", (SRL9.retired("B5", d_now), SRL9.retired("B5", d_before)), (True, False))
check("Favourite 1-0 and the quiet first half read A5, A6 and C8, none retired today", (under_piggyback.SOURCES, [SRL9.retired(k, d_now) for k in under_piggyback.SOURCES]),
      (("A5", "A6", "C8"), [False, False, False]))
check("the Futures longshot NO row is not retired: it holds 31 entries from its 2026-12-01 checkpoint and waits on settlement and the next monthly checkpoint",
      bool(line_of("Futures longshot NO")) and "Retired" not in line_of("Futures longshot NO"), True)

if FAILS:
    print(f"\n{len(FAILS)} FAILED")
    sys.exit(1)
print("\nALL PASS")
