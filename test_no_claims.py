#!/usr/bin/env python3
"""The three NO claims added with the 2026-10-16 promotions: btts_no, win_no, ftts_no.

Each is the No of the exact Kalshi contract the quote names, and the feed says which team
the contract is about so the follower can confirm it before buying.
"""
import sys
from datetime import datetime, timezone
import production as PR
import sandbox_sources as S
import sandbox_track as T
import sport_rows_testlib as _SRT_NC
_KEEP_NC = _SRT_NC.running_again("liga_btts_even|soccer_btts")      # retired 2026-12-04 (test_soccer_dec4_review.py): the machinery is tested on it
_KEEP_NC.__enter__()

FAILS = []


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


BASE = dict(venue="kalshi_binary", pick="b", side_a="Yes", side_b="No", status="open", bet=True,
            start="2026-10-18T19:00:00+00:00", logged="2026-10-17T15:00:00+00:00", start_source="espn",
            price=0.60, label="x")
btts = dict(BASE, id="btts_form_l10_fade:KXEREDIVISIEBTTS-26OCT18GROAJA-BTTS", source="btts_form_l10_fade",
            sport="soccer_btts", market_id="KXEREDIVISIEBTTS-26OCT18GROAJA-BTTS", league="Eredivisie",
            espn_home="FC Groningen", espn_away="Ajax Amsterdam", kalshi_title="Both Teams To Score")
win = dict(BASE, id="mls_fade_home:KXMLSGAME-26OCT17LAGSD-LAG", source="mls_fade_home", sport="soccer_p05",
           market_id="KXMLSGAME-26OCT17LAGSD-LAG", league="MLS", espn_home="LA Galaxy", espn_away="San Diego FC",
           team="San Diego FC", opponent="LA Galaxy", kalshi_title="Los Angeles G")
ftts = dict(BASE, id="ftts_no_70_80:KXUELFTTS-26OCT15JAGARA-ARA", source="ftts_no_70_80", sport="soccer_ftts",
            market_id="KXUELFTTS-26OCT15JAGARA-ARA", league="Europa League", espn_home="Jagiellonia",
            espn_away="Ararat-Armenia", team="Ararat-Armenia", opponent="Jagiellonia",
            kalshi_title="FC Ararat-Armenia")

for name, q, kind, headline, team in (
        ("BTTS No", btts, "btts_no", "Both teams to score: No", None),
        ("home not to win", win, "win_no", "San Diego FC +0.5 (LA Galaxy not to win)", "LA Galaxy"),
        ("not to score first", ftts, "ftts_no", "Ararat-Armenia not to score first", "Ararat-Armenia")):
    print(f"\n{name}")
    check("the feed can publish it", T.placeable(q), True)
    lead = PR.lead_from_quote(q, f"{q['source']}|{q['sport']}", "2026-10-17T15:00:00+00:00")
    check("the claim", (lead["bet"]["kind"], lead["bet"].get("team")), (kind, team))
    check("the headline", lead["headline"], headline)
    check("the No of the exact contract", (lead["route"]["market"], lead["route"]["outcome_side"]),
          (q["market_id"], "no"))
    check("its Yes is not this claim", T.feed_bet(dict(q, pick="a")) == {"kind": kind}, False)

print("\nunder 2.5 (2026-10-18, o25_congestion|soccer_o25): the No on the over-2.5 contract")
o25 = dict(BASE, id="o25_congestion:KXUCLTOTAL-26OCT20ROMSLO-3", source="o25_congestion", sport="soccer_o25",
           market_id="KXUCLTOTAL-26OCT20ROMSLO-3", league="Champions League", espn_home="AS Roma",
           espn_away="Slovan Bratislava", price=0.27)
check("the feed can publish it", T.placeable(o25), True)
lead = PR.lead_from_quote(o25, "o25_congestion|soccer_o25", "2026-10-18T15:00:00+00:00")
check("the claim is 2 goals or fewer, headlined Under 2.5", (lead["bet"], lead["headline"]),
      ({"kind": "total_lte", "n": 2}, "Under 2.5 goals"))
check("the No of the exact over-2.5 contract", (lead["route"]["market"], lead["route"]["outcome_side"]),
      ("KXUCLTOTAL-26OCT20ROMSLO-3", "no"))
check("the Yes on the same contract is still the over (turkey_o25_dog)", T.feed_bet(dict(o25, pick="a")),
      {"kind": "total_gte", "n": 3})
check("listed 2026-10-18 and removed 2026-10-19; the cup twin was never listed",
      ("o25_congestion|soccer_o25" in T.PAIR_OVERRIDES, T.PAIR_REMOVALS["o25_congestion|soccer_o25"]["removed_on"],
       "o25_congestion|soccer_o25_cup" in T.PAIR_OVERRIDES), (False, "2026-10-19", False))

print("\nthe five promotions of 2026-10-16 (btts_form_l10_fade out again 2026-10-17, record kept)")
check("none of the five is still listed by hand that day (mls_fade_home 2026-11-28, espn_fpi|nfl back in the Sandbox 2026-10-27, team2_form_l10 Clubs 2026-11-02, ftts_no_70_80 2026-11-25)",
      sorted(k for k, v in T.PAIR_OVERRIDES.items() if v["moved_on"] == "2026-10-16"),
      [])
check("btts_form_l10_fade|soccer_btts is off the list and goes back keeping its record",
      ("btts_form_l10_fade|soccer_btts" in T.PAIR_OVERRIDES, T.PAIR_REMOVALS["btts_form_l10_fade|soccer_btts"]["keep_record"]),
      (False, True))
check("and since 2026-10-24 it is retired: off the run, its rows kept",
      ("soccer_btts" in S.SOURCES["btts_form_l10_fade"]["sports"],
       "soccer_btts" in S.SOURCES["btts_form_l10_fade"]["retired_sports"]), (False, True))
# The kept-record removal itself, on a pair of the same kind that still runs (liga_btts_even,
# out 2026-11-02 keeping its record; turkey_btts_dog was the example until it retired 2026-11-04):
# evaluate_stages only walks the live scopes.
_KR = "liga_btts_even|soccer_btts"
_rm = {"pairs": {_KR: dict(stage="production", promoted_at="2026-10-16T17:17:38+00:00",
                           entry_since=None, by_hand="2026-10-16")}, "events": []}
T.evaluate_stages({"quotes": []}, _rm, now=datetime(2026, 10, 18, 6, tzinfo=timezone.utc), verbose=False)
check("a kept-record removal returns to the Sandbox on its old clock (None = whole record), demoted_at set",
      {k: _rm["pairs"][_KR].get(k) for k in ("stage", "since", "demoted_at")},
      dict(stage="sandbox", since=None, demoted_at="2026-10-18T06:00:00+00:00"))
_rm2 = {"pairs": {"btts_form_l10|soccer_btts_intl": dict(stage="production", promoted_at="2026-10-01T00:00:00+00:00")}, "events": []}
T.evaluate_stages({"quotes": []}, _rm2, now=datetime(2026, 10, 18, 6, tzinfo=timezone.utc), verbose=False)
check("an ordinary removal still restarts the clock at the removal",
      _rm2["pairs"].get("btts_form_l10|soccer_btts_intl", {}).get("since"), "2026-10-18T06:00:00+00:00")
print("\na same-day listing cannot undo the net's demotion (the 2026-10-18 flip-flop)")
check("o25_congestion|soccer_o25 is off the list and goes back keeping its record",
      ("o25_congestion|soccer_o25" in T.PAIR_OVERRIDES, T.PAIR_REMOVALS["o25_congestion|soccer_o25"]["keep_record"]),
      (False, True))
_FF = "btts_form_l10|soccer_btts_intl"          # any live registered pair (pm_combo4 retired 2026-10-24); the override is put in for this check only
_saved = dict(T.PAIR_OVERRIDES)
T.PAIR_OVERRIDES[_FF] = dict(moved_on="2026-10-18", production_at=None)
_ff = {"pairs": {_FF: dict(stage="sandbox", since="2026-10-18T22:32:01+00:00", demoted_at="2026-10-18T22:32:01+00:00")},
       "events": []}
for _h in (1, 4, 8):                      # three tracker runs after the net's demotion
    T.evaluate_stages({"quotes": []}, _ff, now=datetime(2026, 10, 19, _h, tzinfo=timezone.utc), verbose=False)
check("demoted by the net on the listing's own day: the stale override never re-promotes it",
      (_ff["pairs"][_FF]["stage"], [e["to"] for e in _ff["events"] if e["pair"] == _FF]), ("sandbox", []))
T.PAIR_OVERRIDES[_FF] = dict(moved_on="2026-10-19", production_at=None)
T.evaluate_stages({"quotes": []}, _ff, now=datetime(2026, 10, 19, 12, tzinfo=timezone.utc), verbose=False)
check("a listing dated AFTER the demotion is a new decision and does move it",
      _ff["pairs"][_FF]["stage"], "production")
T.PAIR_OVERRIDES.clear()
T.PAIR_OVERRIDES.update(_saved)
_rm3 = {"pairs": {"o25_congestion|soccer_o25": dict(stage="sandbox", since=None, demoted_at="2026-10-19T02:23:41+00:00")},
        "events": []}
T.evaluate_stages({"quotes": []}, _rm3, now=datetime(2026, 10, 19, 12, tzinfo=timezone.utc), verbose=False)
check("with the live list, o25_congestion stays in the Sandbox on its whole record",
      {k: _rm3["pairs"]["o25_congestion|soccer_o25"].get(k) for k in ("stage", "since")}, dict(stage="sandbox", since=None))
check("ESPN FPI NFL is not paused", S.lane_paused("espn_fpi", "nfl"), False)
check("FTTS rows map to a league like a goals row", S.quote_league(ftts), "Europa League")

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
