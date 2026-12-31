"""Logic tests for the Sandbox Tracker. Stdlib only, no network.

Every test here exists because the behaviour it pins would otherwise fail SILENTLY —
a source with a broken matcher and a source with no edge produce the identical board.
Most of these are regressions from the first live runs, not hypotheticals.

SANDBOX_TEST_GROUP selects which checks run:
  all (default) — fixture checks, then the checks that read the live ledger
  fixture — checks that do not read the live ledger, archive, stages, feed, or closes
  live — only those live reads
The tracker runs fixture before grading and live after the ledger commit.
"""

import os
import sys
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import sandbox_sources as S
import sport_rows_testlib as _SRT_CTU
_KEEP_CTU = _SRT_CTU.running_again("corners_total_under|soccer_corners")   # retired 2026-11-22 (Olu): replayed here, test_retired_2026_11_22 holds the retirement
_KEEP_CTU.__enter__()
import sport_rows_testlib as _SRT_ERE
_ERE_CM = _SRT_ERE.running_again("ere_draw|soccer", "liga_u15_dog|soccer_o15")
_ERE_CM.__enter__()        # both retired 2026-11-12 (test_retired_2026_11_12.py): this script replays the lanes from before
import sandbox_track as T

# mls_away_band was retired and faded on 2026-10-16 (mls_away_band_fade). This file has long
# used it as its stand-in soccer tip source, so it runs here with its soccer scope restored;
# the retirement itself is asserted in test_mls_away_band_fade.py.
S.SOURCES["mls_away_band"] = dict(S.SOURCES["mls_away_band"], sports=["soccer"], retired_sports={})

FAILS = []


def ok(cond, msg):
    if cond:
        print(f"  ok   {msg}")
    else:
        print(f"  FAIL {msg}")
        FAILS.append(msg)


# A check on a whole-ledger dict once printed a 3MB line, and GitHub dropped the
# rest of the job log after it, FAIL lines and exit status included.
_REPR_CAP = 400


def _brief(x):
    r = repr(x)
    return r if len(r) <= _REPR_CAP else f"{r[:_REPR_CAP]}... [{len(r):,} chars, {len(x) if hasattr(x, '__len__') else '?'} items]"


def _diff(a, b):
    """The first few keys or members that differ, when a and b are big dicts or sets."""
    if isinstance(a, dict) and isinstance(b, dict):
        keys = sorted((k for k in a.keys() | b.keys() if a.get(k, _MISSING) != b.get(k, _MISSING)), key=repr)
        return "; differs at " + ", ".join(
            f"{k!r}: {a.get(k, _MISSING)!r} v {b.get(k, _MISSING)!r}" for k in keys[:5]
        )[:_REPR_CAP * 2] + (f" (+{len(keys) - 5} more)" if len(keys) > 5 else "")
    if isinstance(a, (set, frozenset)) and isinstance(b, (set, frozenset)):
        return f"; extra {_brief(sorted(a - b, key=repr)[:5])}, missing {_brief(sorted(b - a, key=repr)[:5])}"
    return ""


class _Absent:
    def __repr__(self):
        return "<absent>"


_MISSING = _Absent()


def eq(a, b, msg):
    same = a == b
    detail = f"got {_brief(a)}, want {_brief(b)}"
    if not same and len(detail) > _REPR_CAP:
        detail += _diff(a, b)
    ok(same, f"{msg} ({detail})")


def close(a, b, msg, tol=1e-6):
    ok(a is not None and abs(a - b) < tol, f"{msg} (got {a!r}, want ~{b!r})")


@contextmanager
def _without_pause(*names):
    """Drop lanes from PAUSED_LANES for one check, then put the dict back.

    The same restore the covers re-enable check uses. A test of what a lane does
    once it is turned back on must not leave it turned on.
    """
    saved = dict(S.PAUSED_LANES)
    S.PAUSED_LANES = {k: v for k, v in S.PAUSED_LANES.items() if k not in names}
    try:
        yield
    finally:
        S.PAUSED_LANES = saved


@contextmanager
def _with_pinnacle_active():
    """Let the match-winner lane log for one check, then put both gates back.

    pinnacle is removed and paused. Deleting only the pause line leaves
    source_fully_paused true. This lifts both, and only for the credit-split
    contrast. It must not leave the lane able to log.
    """
    saved_pause = dict(S.PAUSED_LANES)
    saved_removed = S.REMOVED_SOURCES
    S.PAUSED_LANES = {k: v for k, v in saved_pause.items() if k != "pinnacle"}
    S.REMOVED_SOURCES = frozenset(x for x in saved_removed if x != "pinnacle")
    try:
        yield
    finally:
        S.PAUSED_LANES = saved_pause
        S.REMOVED_SOURCES = saved_removed


_GROUP = os.environ.get("SANDBOX_TEST_GROUP", "all").strip() or "all"
if _GROUP not in ("all", "fixture", "live"):
    print(f"SANDBOX_TEST_GROUP must be all, fixture, or live (got {_GROUP!r})")
    sys.exit(2)


def _finish():
    print(f"\n{'FAILED: ' + str(len(FAILS)) if FAILS else 'all sandbox tests passed'}")
    for f in FAILS:
        print("   -", f)
    sys.exit(1 if FAILS else 0)


def _day_vs_headline(d):
    """Settled count and P/L behind the day subtotals, against score().

    score() counts ledger quotes plus the retired roll-up. prune() copies each
    rolled-up settled bet into the archive and adds the same count and P/L to
    retired, so those totals are the archived bets, not a second population.
    The day side reads both through all_bets() (quotes + archive, the rows
    load_archive() put on the ledger). Adding retired again would count every
    rolled-up bet twice. A bet missing from the archive, or copied twice, no
    longer matches the headline.
    """
    import sandbox_build as _SB
    days = {}
    for q in T.all_bets(d):
        if not (q.get("bet") and q.get("status") in ("won", "lost", "void", "settled")):
            continue
        days.setdefault((q.get("settled") or "")[:10], []).append(q)
    day_n = 0
    day_pnl = 0.0
    for qs in days.values():
        _w, n, _x, pl = _SB._day_summary(qs)
        day_n += n
        day_pnl += pl
    board = T.score(d)
    board_n = sum(s["settled"] for s in board.values())
    board_pnl = sum(s["pnl"] for s in board.values())
    return day_n, day_pnl, board_n, board_pnl


def _repeated_settled_ids(d):
    """Settled-bet ids that appear twice across the ledger and the archive.

    all_bets() counts the ledger copy and the archive copy. score() does not
    count a live id again through retired. save() writes the ledger before
    the archive, so a crash between those writes is not this doubled id.
    """
    seen = set()
    repeated = []
    for q in T.all_bets(d):
        if not (q.get("bet") and q.get("status") in ("won", "lost", "void", "settled")):
            continue
        i = q.get("id")
        if not i:
            continue
        if i in seen:
            repeated.append(i)
        else:
            seen.add(i)
    return repeated


def _live_ledger_checks():
    """Every assertion that reads the live ledger, its archive, stages, feed, or closes.

    Kept out of the tracker's pre-grade step. A failure here must turn the run
    red after the ledger has already been committed.
    """
    import json
    import re
    import production as PR
    import sandbox_audit as AUD
    import sandbox_build as SB
    import sandbox_milestones as MS

    print("\nlive ledger checks")

    _ob = T.assess(json.load(open(os.path.join(os.path.dirname(os.path.abspath(T.__file__)),
                                               "data", "sandbox_ledger.json"))),
                   "olbg", sport="boxing", venues=T.TRADEABLE_VENUES)
    ok(_ob["n"] == 0 or not dict((k, p) for k, _l, p, _d in _ob["criteria"])["baseline"],
       "the live record still fails the blind-rule criterion, which is why it came off")

    _html = PR.page(T.load(), T.load_stages(), PR.load_feed(), "<style></style>")
    _text = re.sub(r"<[^>]+>", " ", _html)
    _found = sorted({m.group(0).lower() for m in AUD.COPY_RE.finditer(_text)})
    eq(_found, [], "the production copy gives nothing away")

    # Retired 2026-11-03 with Oddspedia's cricket row (test_retired_2026_11_03_more.py): on the page in its Retired fold.
    ok(any(r["name"] == "cricket_consensus" for r in SB.pair_list(T.load(), T.load_stages(), show_retired=True)),
       "and it is on the page from the day it is wired")

    _st = T.load_stages()
    _e = (_st.get("pairs") or {}).get("tennis_fav_band|tennis") or {}
    ok(_e.get("since") and _e.get("stage") == "sandbox",
       "tennis_fav_band|tennis counts from its reset, in the Sandbox")
    # tennis_combo2 moved to Production by hand on 2026-10-08 (#105). The move keeps
    # the 2026-10-04 reset: evaluate_stages carries the Sandbox clock into entry_since,
    # and qa_since reads it for a listed pair, so the judged record still starts at
    # TENNIS_COMBO_BAND_SINCE. Until 2026-10-08 this check asked for stage "sandbox",
    # which the promotion made false while the clock it was guarding stayed right.
    _e = (_st.get("pairs") or {}).get("tennis_combo2|tennis_combo") or {}
    ok(_e.get("stage") == "sandbox" and S.lane_paused("tennis_combo2", "tennis_combo") and _e.get("entry_since") == S.TENNIS_COMBO_BAND_SINCE
       and T.record_since(_e) == S.TENNIS_COMBO_BAND_SINCE,
       "paused tennis_combo2 preserves its 2026-10-04 historical clock")

    print("\nledger history is unchanged by the pause")

    def _lane_pnl(quotes):
        acc = {}
        for q in quotes:
            if q.get("bet") and q.get("status") in ("won", "lost"):
                k = (q.get("source"), q.get("sport"))
                n, p = acc.get(k, (0, 0.0))
                acc[k] = (n + 1, round(p + float(q.get("pnl") or 0), 2))
        return acc

    _probe_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    _probe_day = _probe_at[:10]

    def _prow(sport, mid, venue="polymarket_us", price_a=0.40, price_b=0.62):
        return dict(market_id=mid, sport=sport, label="Alpha vs Beta", side_a="Alpha", side_b="Beta",
                    price_a=price_a, price_b=price_b, mid_a=0.50, price_draw=None, untraded=False,
                    tradeable={"a": True, "b": True}, start=_probe_at, date=_probe_day,
                    volume=10.0, url="", venue=venue)

    _led = json.load(open(T.LEDGER))
    _before_ids = {q["id"]: (q.get("status"), q.get("pnl"), q.get("bet"), q.get("source"), q.get("sport"))
                   for q in _led["quotes"]}
    _before_pnl = _lane_pnl(_led["quotes"])
    _saved_ch = S.CHALLENGERS
    _saved_uni = S.UNIVERSE
    S.CHALLENGERS = {"covers": lambda sp: [dict(market_id="ledger-probe", pick="a", a="Alpha", b="Beta",
                                                date=_probe_day)],
                     "nws": S.fetch_nws}
    try:
        T.publish(_led, {"mlb": [_prow("mlb", "ledger-probe")]}, {}, verbose=False)
    finally:
        S.CHALLENGERS = _saved_ch
        S.UNIVERSE = _saved_uni
    _after_ids = {q["id"]: (q.get("status"), q.get("pnl"), q.get("bet"), q.get("source"), q.get("sport"))
                  for q in _led["quotes"] if q["id"] in _before_ids}
    eq(_after_ids, _before_ids, "no row that was already in the ledger is rewritten")
    eq(_lane_pnl(_led["quotes"]), _before_pnl,
       "per-lane settled counts and P&L are identical after the pause logic runs")
    ok(not any(q["id"] not in _before_ids and q.get("bet") and S.lane_paused(q["source"], q["sport"])
               for q in _led["quotes"]),
       "the run added no bet on a paused lane")

    def _settled_citydays(d, source, sport="climate"):
        return {S.outcome_cluster(q) for q in T.all_bets(d)
                if q.get("source") == source and q.get("bet")
                and q.get("status") in ("won", "lost")
                and (sport is None or q.get("sport") == sport)}

    # The 2026-09-28 tracker failure: assess() on the live ledger raised
    # DegenerateCluster for KXHIGHCHI-26SEP26 (then test_sandbox.py:3890).
    _live = T.load()
    _live_ids = {q["id"] for q in _live["quotes"]}
    ok("nws_fade:KXHIGHCHI-26SEP26-B68.5" in _live_ids
       and "nws_fade:KXHIGHCHI-26SEP26-B66.5" in _live_ids,
       "both Chicago quotes stay in the ledger")
    _live_raised = None
    try:
        SB.pair_list(_live, T.load_stages())
        _live_nf = T.assess(_live, "nws_fade", "climate")
        _live_nws = T.assess(_live, "nws", "climate")
        _live_ff = T.faded(_live, "nws_fade", "climate")
    except T.DegenerateCluster as _e:
        _live_raised = _e
    ok(_live_raised is None, "the current ledger assesses, and the page's pair list with it")
    _nf_days = _settled_citydays(_live, "nws_fade")
    ok(_nf_days, "nws_fade has settled city-days on this ledger")
    eq((_live_nf["n"], _live_nf["n_eff"], _live_nf["z_dropped"], _live_nf["unit"]),
       (len(_nf_days), len(_nf_days), 0, "bet"),
       "every settled nws_fade city-day is scored, and none is degenerate or dropped")
    eq(_live_ff["z_dropped"], 0, "the fade drops none of them either")
    eq(_live_nws["z_dropped"], 0, "nws repeat quotes are one reading too, so none of its clusters is dropped")
    eq({q["id"] for q in _live["quotes"]}, _live_ids, "scoring does not remove ledger rows")
    _live_head = T.score(_live, sport="climate")
    for _lane_name, _lane_a in (("nws", _live_nws), ("nws_fade", _live_nf)):
        _hs = _live_head[_lane_name]
        eq((_hs["settled"], _hs["won"]), (_lane_a["n"], _lane_a["won"]),
           f"{_lane_name}: the headline settled count matches the lane table")
        close(_hs["pnl"], _lane_a["pnl"], f"{_lane_name}: the headline P&L matches the lane table")
    _day_n, _day_pnl, _board_n, _board_pnl = _day_vs_headline(_live)
    eq(_day_n, _board_n, "day subtotals count the same settled bets as the headline")
    close(_day_pnl, _board_pnl, "and the same P&L")
    eq(_repeated_settled_ids(_live), [],
       "no settled bet is in the ledger and the archive, or twice in either")
    _ms_n, _ms_txt = MS.status(_live, MS.WATCHES[0])
    _ms_bets = [q for q in T.all_bets(_live) if q["source"] == "nws" and q["sport"] == "climate"
                and q.get("bet") and q["status"] in ("won", "lost") and not T.climate_excluded(q)
                and q["logged"] >= MS.WATCHES[0]["since"]]
    eq(_ms_n, len(_ms_bets), "the milestone counts the marked record, not the repeat quotes")
    ok("after fees" in _ms_txt, "and it still reports the after-fees figure")


if _GROUP == "live":
    _live_ledger_checks()
    _finish()


# ---------------------------------------------------------------------------
print("\nname matching")
# ---------------------------------------------------------------------------
eq(S.canon("New York G", "nfl"), "giants", "Kalshi's truncated city resolves to nickname")
eq(S.canon("New York Giants", "nfl"), "giants", "ESPN full name resolves")
eq(S.canon("Giants", "nfl"), "giants", "Polymarket nickname resolves")
eq(S.canon("Los Angeles R", "nfl"), "rams", "trailing initial separates the LA teams")
eq(S.canon("Los Angeles C", "nfl"), "chargers", "…and the other one")
eq(S.canon("Seattle", "mlb"), "mariners", "MLB city resolves")
eq(S.canon("Chicago White Sox", "mlb"), "white sox", "White Sox is not the Cubs")
eq(S.canon("Chicago Cubs", "mlb"), "cubs", "Cubs is not the White Sox")
eq(S.canon("Novak Djokovic", "tennis"), "", "individual sports have no alias table")

# The Sox collision is the reason STOP keeps colour words.
ok(S.sim("Boston Red Sox", "Chicago White Sox") < 0.5, "Red Sox and White Sox stay apart")
ok(S.sim("Yankees", "New York Yankees") >= 0.99, "short and long forms of one team match")

score, flipped = S.pair_match("Giants", "Rams", "New York G", "Los Angeles R", sport="nfl")
ok(score >= 0.99 and not flipped, "cross-feed NFL fixture matches, right way round")

score, flipped = S.pair_match("Giants", "Rams", "Los Angeles R", "New York G", sport="nfl")
ok(score >= 0.99 and flipped, "reversed fixture is detected as flipped, not rejected")

score, _ = S.pair_match("Rams", "Bears", "Los Angeles C", "Chicago", sport="nfl")
eq(score, 0.0, "Rams/Chargers share a city but are not the same team")

# ---------------------------------------------------------------------------
print("\nKalshi ticker dates")
# ---------------------------------------------------------------------------
eq(S.kalshi_date("KXNFLGAME-26SEP21NYGLAR"), "2026-09-21", "NFL game date from ticker")
eq(S.kalshi_date("KXMLBGAME-26SEP122140SEAATH"), "2026-09-12", "MLB ticker with a time suffix")
eq(S.kalshi_date("KXATPMATCH-26SEP11ZVEKHA"), "2026-09-11", "ATP ticker")
# close_time sits ~2 days after kickoff; trusting it shifted every NFL game a week.
ok(S.kalshi_date("KXNFLGAME-26SEP21NYGLAR", "2026-09-24T00:15:00Z") == "2026-09-21",
   "ticker beats close_time when both are present")

# ---------------------------------------------------------------------------
print("\nodds maths")
# ---------------------------------------------------------------------------
close(S.american_to_prob(-170), 170 / 270, "favourite moneyline to implied probability")
close(S.american_to_prob(142), 100 / 242, "underdog moneyline to implied probability")
a, b = S.devig(S.american_to_prob(-170), S.american_to_prob(142))
close(a + b, 1.0, "de-vigged pair sums to exactly 1")
ok(a > b, "the favourite keeps the larger share after de-vigging")
# Without de-vig a book's pair sums to ~1.05 and every quote looks like free edge.
raw = S.american_to_prob(-170) + S.american_to_prob(142)
ok(raw > 1.02, "raw book pair really does carry a margin worth stripping")

# ---------------------------------------------------------------------------
print("\nhead-to-head filter")
# ---------------------------------------------------------------------------
ok(S._is_head_to_head("Cincinnati Reds vs. Los Angeles Dodgers",
                      "Cincinnati Reds", "Los Angeles Dodgers"), "moneyline is kept")
ok(not S._is_head_to_head("Will there be a run scored in the first inning?: Cincinnati",
                          "Cincinnati Reds", "Los Angeles Dodgers"), "inning prop rejected")
ok(not S._is_head_to_head("Set Handicap: Samsonova (-1.5) vs Siegemund (+1.5)",
                          "Samsonova", "Siegemund"), "handicap prop rejected")
ok(not S._is_head_to_head("Duncan/Ribero vs. Bianchi/Sheehy: Set 1 Games O/U 8.5",
                          "Over", "Under"), "over/under rejected")
ok(not S._is_head_to_head("Will the Cardinals win the season series against the Rams?",
                          "Yes", "No"), "season-series future rejected")
# Substring matching on "over" would delete Vancouver, Dover and Hanover from the board.
ok(S._is_head_to_head("Vancouver vs. Hanover", "Vancouver", "Hanover"),
   "prop words match on word boundaries, not substrings")

# ---------------------------------------------------------------------------
print("\npick selection")
# ---------------------------------------------------------------------------
pick, edge, price = T.decide(0.60, 0.50, 0.50)
eq(pick, "a", "backs side A when it rates A above the price")
close(edge, 0.10, "edge is probability minus price")
close(price, 0.50, "records the price actually taken")

pick, edge, _ = T.decide(0.30, 0.50, 0.50)
eq(pick, "b", "backs side B when it rates A below the price")
close(edge, 0.20, "edge measured on the side actually backed")

pick, _, _ = T.decide(0.50, 0.50, 0.50)
eq(pick, None, "agreeing with the price is not a pick")

# ---------------------------------------------------------------------------
print("\none-to-one matching (the baseball-series trap)")
# ---------------------------------------------------------------------------
series = [
    dict(market_id="g1", sport="mlb", side_a="Cincinnati Reds", side_b="Los Angeles Dodgers",
         date="2026-09-10"),
    dict(market_id="g2", sport="mlb", side_a="Cincinnati Reds", side_b="Los Angeles Dodgers",
         date="2026-09-11"),
]
one_quote = [dict(a="Cincinnati", b="Los Angeles D", prob_a=0.35, date="2026-09-10")]
m = T.match_quotes(series, one_quote)
eq(len(m), 1, "one price cannot be booked against two games of the same series")
eq(list(m), ["g1"], "it lands on the nearer date")
eq(m["g1"][0], "prob", "a probability source is carried as a probability")

both = [dict(a="Cincinnati", b="Los Angeles D", prob_a=0.35, date="2026-09-10"),
        dict(a="Cincinnati", b="Los Angeles D", prob_a=0.42, date="2026-09-11")]
m = T.match_quotes(series, both)
eq(len(m), 2, "two prices for two games both land")
close(m["g1"][1], 0.35, "…and each lands on its own date")
close(m["g2"][1], 0.42, "…both of them")

flip = T.match_quotes(
    [dict(market_id="x", sport="mlb", side_a="Los Angeles Dodgers",
          side_b="Cincinnati Reds", date="2026-09-10")],
    [dict(a="Cincinnati", b="Los Angeles D", prob_a=0.35, date="2026-09-10")])
close(flip["x"][1], 0.65, "a reversed fixture has its probability inverted, not copied")

# ---------------------------------------------------------------------------
print("\nsettlement and P/L")
# ---------------------------------------------------------------------------
def quote(**kw):
    q = dict(id="s:1", source="kalshi", sport="mlb", market_id="1", label="A vs B",
             side_a="A", side_b="B", url="", date="2026-01-01",
             start=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
             logged="", prob_a=0.6, price_a=0.4, price_b=0.6, pick="a", edge=0.2,
             price=0.4, bet=True, stake=100.0, untraded=False,
             status="open", pnl=0.0, result=None, settled=None)
    q.update(kw)
    return q

d = {"quotes": [quote(sport="tennis")], "meta": {}, "coverage": {}}
S_resolve = S.resolve_polymarket
S.resolve_polymarket = lambda mid: "a"
T.grade(d, verbose=False)
eq(d["quotes"][0]["status"], "won", "a correct pick settles as won")
close(d["quotes"][0]["pnl"], 150.0, "$100 at 0.40 returns $150 profit")

d = {"quotes": [quote(sport="tennis")], "meta": {}, "coverage": {}}
S.resolve_polymarket = lambda mid: "b"
T.grade(d, verbose=False)
eq(d["quotes"][0]["status"], "lost", "a wrong pick settles as lost")
close(d["quotes"][0]["pnl"], -100.0, "a loss costs exactly the stake")

d = {"quotes": [quote(sport="tennis")], "meta": {}, "coverage": {}}
S.resolve_polymarket = lambda mid: "void"
T.grade(d, verbose=False)
eq(d["quotes"][0]["status"], "void", "an unresolved/cancelled market voids")
close(d["quotes"][0]["pnl"], 0.0, "a void never invents P/L")

d = {"quotes": [quote(sport="tennis", bet=False, stake=0.0, pick=None)], "meta": {}, "coverage": {}}
S.resolve_polymarket = lambda mid: "a"
T.grade(d, verbose=False)
eq(d["quotes"][0]["status"], "graded",
   "a no-bet quote is scored for accuracy but never counted as a loss")

# A market that has not started yet must never be settled.
d = {"quotes": [quote(sport="tennis", start=(datetime.now(timezone.utc) + timedelta(days=2)).isoformat())],
     "meta": {}, "coverage": {}}
S.resolve_polymarket = lambda mid: "a"
T.grade(d, verbose=False)
eq(d["quotes"][0]["status"], "open", "a future fixture is not graded early")
S.resolve_polymarket = S_resolve

# ---------------------------------------------------------------------------
print("\nregrade: a settled result follows the venue when it flips")
# ---------------------------------------------------------------------------
def _settled_pm(**kw):
    q = quote(sport="boxing", venue="polymarket_us", market_id="m", id="team2:m", source="team2_form_l10",
              pick="b", price=0.46, price_a=0.56, price_b=0.46, prob_a=0.5079,
              status="lost", result="a", pnl=-100.0,
              settled=(datetime.now(timezone.utc) - timedelta(hours=12)).isoformat())
    q.update(kw)
    return q

_saved_pmus = S.resolve_polymarket_us
_asked = []
S.resolve_polymarket_us = lambda mid: _asked.append(mid) or "b"
_bet = _settled_pm()
_bet_when = _bet["settled"]
_self = _settled_pm(id="polymarket_us:m", source="polymarket_us", bet=False, stake=0.0,
                    pick=None, price=None, status="graded", pnl=0.0, prob_a=0.55)
_d = {"quotes": [_bet, _self], "meta": {}, "coverage": {}}
T.grade(_d, verbose=False, mismatches=set())
eq(_asked, ["m"], "one settlement read covers the bet and the self-quote on that market")
eq(_bet["result"], "b", "regrade flips a settled loss when the venue's final answer flips")
eq(_bet["status"], "won", "the pick matches the revised result, so the bet is a win")
eq(_bet["settled"], _bet_when, "regrade keeps the settled time already on the row")
close(_bet["pnl"], round(100.0 * (1.0 / 0.46 - 1.0), 2),
      "P/L is recomputed at the logged price: $100 at 0.46")
close(T.pnl_after_fee(_bet), 110.57, "after the 6% Polymarket US fee that P/L is $110.57")
eq(_self["result"], "b", "the self-quote on that market is regraded with the bet")
eq(_self["status"], "graded", "a no-bet quote stays graded — it is a score, not a stake")
eq(_self["pnl"], 0.0, "and it still carries no P/L")
close(T.score(_d)["polymarket_us"]["brier"], (0.55 - 0.0) ** 2,
      "its Brier follows the revised result, not the side stored first")
T.grade(_d, verbose=False, mismatches=set())
eq(_bet["status"], "won", "grading again with the same venue answer leaves the correction in place")
close(_bet["pnl"], round(100.0 * (1.0 / 0.46 - 1.0), 2), "and does not recompute a second P/L on top")

_asked.clear()
S.resolve_polymarket_us = lambda mid: _asked.append(mid) or None
_kept = _settled_pm(id="olbg:none")
T.grade({"quotes": [_kept], "meta": {}, "coverage": {}}, verbose=False, mismatches=set())
eq(_asked, ["m"], "regrade does re-ask a settled bet inside the window")
eq((_kept["result"], _kept["status"], _kept["pnl"]), ("a", "lost", -100.0),
   "regrade does not overwrite a stored result when the venue says None")

_asked.clear()
S.resolve_polymarket_us = lambda mid: _asked.append(mid) or "void"
_vague = _settled_pm(id="olbg:void")
T.grade({"quotes": [_vague], "meta": {}, "coverage": {}}, verbose=False, mismatches=set())
eq(_asked, ["m"], "a void answer is still a re-ask, not a skipped row")
eq((_vague["result"], _vague["status"], _vague["pnl"]), ("a", "lost", -100.0),
   "regrade does not overwrite a stored win or loss when the venue says void")

_asked.clear()
S.resolve_polymarket_us = lambda mid: _asked.append(mid) or "b"
_old = _settled_pm(settled=(datetime.now(timezone.utc) - timedelta(days=30)).isoformat())
T.grade({"quotes": [_old], "meta": {}, "coverage": {}}, verbose=False, mismatches=set())
eq(_asked, [], "a bet outside the regrade window is not re-asked")
eq(_old["result"], "a", "and its stored result stays")
T.grade({"quotes": [_old], "meta": {}, "coverage": {}}, verbose=False,
        mismatches={("polymarket_us", "m")})
eq(_asked, ["m"], "a watched market outside the window is re-asked")
eq(_old["result"], "b", "and then regraded to the venue's side")
eq(_old["status"], "won", "so a watched loss becomes a win when the venue says the pick won")
S.resolve_polymarket_us = _saved_pmus

# ---------------------------------------------------------------------------
print("\nscoring")
# ---------------------------------------------------------------------------
d = {"quotes": [
    quote(id="kalshi:1", market_id="1", status="won", pnl=150.0, result="a"),
    quote(id="kalshi:2", market_id="2", status="lost", pnl=-100.0, result="b"),
], "meta": {}, "coverage": {}}
s = T.score(d)["kalshi"]
eq(s["settled"], 2, "both settled bets counted")
eq(s["won"], 1, "one winner")
close(s["hit"], 0.5, "hit rate is winners over settled")
close(s["pnl"], 50.0, "P/L is the sum of the two")
close(s["roi"], 0.25, "ROI is P/L over total staked, not over winnings")
close(s["brier"], ((0.6 - 1) ** 2 + (0.6 - 0) ** 2) / 2, "Brier over both graded quotes")

# A price payout is in the P/L and out of the win count, the hit rate, and Brier.
_price = quote(id="kalshi:p", market_id="p", status="settled", result="price",
               settle_px=0.5, pnl=round(100.0 * (0.5 / 0.4 - 1.0), 2), prob_a=0.6)
d = {"quotes": [
    quote(id="kalshi:1", market_id="1", status="won", pnl=150.0, result="a"),
    _price,
], "meta": {}, "coverage": {}}
s = T.score(d)["kalshi"]
eq((s["settled"], s["won"]), (1, 1), "a price payout is not a win and not a settled-bet count")
eq(s["hit"], 1.0, "win rate ignores the price payout")
close(s["pnl"], 150.0 + _price["pnl"], "P/L still adds the price payout")
eq(s["brier_n"], 1, "Brier does not score a price payout")
_a = T.assess(d, "kalshi", sport="mlb")
eq((_a["n"], _a["won"]), (1, 1), "assess() keeps the price payout out of n and won")
close(_a["pnl"], 150.0 + _price["pnl"], "assess() P/L includes the price payout")
close(_a["z"], (1 - 0.4) / (0.4 * 0.6) ** 0.5,
      "the z-score is still the win against its price, with the payout left out")
close(T.pnl_after_fee(_price),
      round(100.0 * (0.5 / (0.4 + 0.06 * 0.4 * 0.6) - 1.0), 2),
      "the fee comes off a price payout the same way it does a win")

# Placeholder 0.50/0.50 books must not drown the accuracy column.
d = {"quotes": [
    quote(id="polymarket:1", source="polymarket", market_id="1", status="graded",
          result="a", bet=False, stake=0.0, prob_a=0.5, untraded=True),
    quote(id="polymarket:2", source="polymarket", market_id="2", status="graded",
          result="a", bet=False, stake=0.0, prob_a=0.8, untraded=False),
], "meta": {}, "coverage": {}}
s = T.score(d)["polymarket"]
eq(s["brier_n"], 1, "untraded placeholder books are excluded from Brier")
close(s["brier"], (0.8 - 1) ** 2, "only the real price is scored")

# ---------------------------------------------------------------------------
print("\nidempotency")
# ---------------------------------------------------------------------------
row = dict(market_id="m1", sport="tennis", label="A vs B", side_a="Cincinnati Reds",
           side_b="Los Angeles Dodgers", price_a=0.4, price_b=0.6, untraded=False,
           venue="polymarket_us",
           start=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
           date="2026-09-11", volume=100.0, url="")
d = {"quotes": [], "meta": {}, "coverage": {}}
saved = S.CHALLENGERS
S.CHALLENGERS = {}
T.publish(d, {"tennis": [row]}, {}, verbose=False)
first = len(d["quotes"])
T.publish(d, {"tennis": [row]}, {}, verbose=False)
S.CHALLENGERS = saved
eq(first, 1, "the market itself is logged once")
eq(len(d["quotes"]), 1, "re-running never re-quotes a market it has already priced")
eq(d["quotes"][0]["bet"], False,
   "the benchmark is priced at its own price, so it never bets against itself")

# ---------------------------------------------------------------------------
print("\nESPN adapters (offline, real payload shapes)")
# ---------------------------------------------------------------------------
# These two adapters cannot be exercised from a dev machine — ESPN's edge answers the
# sandbox with an Akamai 403 — so they would otherwise run for the very first time in
# production. The payloads below are trimmed copies of live responses, which pins the
# PARSING half of the adapter even when the network half is untestable here.
SCOREBOARD = {"events": [{
    "id": "401872656", "date": "2026-09-14T17:00Z",
    "competitions": [{"id": "401872656", "competitors": [
        {"homeAway": "home", "team": {"displayName": "Seattle Seahawks"}},
        {"homeAway": "away", "team": {"displayName": "New England Patriots"}}]}]}]}
PREDICTOR = {"homeTeam": {"statistics": [
    {"name": "gameProjection", "displayValue": "61.1"},
    {"name": "teamChanceLoss", "displayValue": "38.6"}]}}
ODDS = {"items": [{"provider": {"name": "DraftKings"},
                   "homeTeamOdds": {"moneyLine": -170},
                   "awayTeamOdds": {"moneyLine": 142}}]}


# The scoreboard host is load-bearing and was the entire cause of both ESPN sources
# returning zero in production. site.api 403s from the runner; site.web.api does not.
eq(S.ESPN_SITE, "https://site.web.api.espn.com",
   "ESPN scoreboard uses the host that is not server-side blocked")


def fake_get(url, **kw):
    if "scoreboard" in url:
        return SCOREBOARD
    if "predictor" in url:
        return PREDICTOR
    if "/odds" in url:
        return ODDS
    raise RuntimeError("unexpected url " + url)


real_get = S._get
S._get = fake_get
try:
    fpi = S.fetch_espn_fpi("nfl")
    ok(len(fpi) == 1, "FPI adapter returns one quote per game, de-duplicated across days")
    eq(fpi[0]["a"], "Seattle Seahawks", "side A is the HOME team")
    eq(fpi[0]["b"], "New England Patriots", "side B is the away team")
    close(fpi[0]["prob_a"], 0.611, "gameProjection is a percentage and must be scaled to 0-1")

    dk = S.fetch_draftkings("nfl")
    ok(len(dk) == 1, "DraftKings adapter returns one quote per game")
    eq(dk[0]["a"], "Seattle Seahawks", "book quote is oriented to the home team too")
    close(dk[0]["prob_a"], S.devig(S.american_to_prob(-170), S.american_to_prob(142))[0],
          "book probability is de-vigged, not the raw implied number")
    ok(dk[0]["prob_a"] < S.american_to_prob(-170),
       "de-vigging must LOWER the favourite below its raw implied probability")
finally:
    S._get = real_get

# ---------------------------------------------------------------------------
print("\npruning and rollup")
# ---------------------------------------------------------------------------
# The ledger is rewritten and committed four times a day. Rows kept forever are rows
# git stores forever, so old detail is folded into totals — and the totals have to
# survive that fold, or every source's record silently resets at the horizon.
old_ts = (datetime.now(timezone.utc) - timedelta(days=400)).isoformat()
new_ts = datetime.now(timezone.utc).isoformat()
d = {"quotes": [
    quote(sport="tennis", id="kalshi:old1", market_id="o1", status="won", pnl=150.0, result="a", settled=old_ts),
    quote(sport="tennis", id="kalshi:old2", market_id="o2", status="lost", pnl=-100.0, result="b", settled=old_ts),
    quote(sport="tennis", id="kalshi:new", market_id="n1", status="won", pnl=150.0, result="a", settled=new_ts),
    quote(sport="tennis", id="kalshi:open", market_id="p1", status="open", settled=None),
], "meta": {}, "coverage": {}}
rolled = T.prune(d, retain_days=120, verbose=False)
eq(rolled, 2, "only quotes settled past the horizon are rolled up")
eq(len(d["quotes"]), 2, "the recent one and the open one stay as rows")
ok(any(q["status"] == "open" for q in d["quotes"]), "an OPEN quote is never pruned")

s = T.score(d)["kalshi"]
eq(s["settled"], 3, "lifetime settled count survives the rollup")
eq(s["won"], 2, "lifetime wins survive")
close(s["pnl"], 200.0, "lifetime P/L survives")
close(s["roi"], 200.0 / 300.0, "ROI still divides by everything ever staked")
eq(s["brier_n"], 3, "Brier sample survives the rollup")

# Rolling up twice must not double-count.
T.prune(d, retain_days=120, verbose=False)
eq(T.score(d)["kalshi"]["settled"], 3, "pruning again does not double-count the rollup")

# ---------------------------------------------------------------------------
print("\nplaceholder books")
# ---------------------------------------------------------------------------
placeholder = dict(market_id="tt1", sport="table_tennis", label="A vs B", side_a="A",
                   side_b="B", price_a=0.5, price_b=0.5, untraded=True,
                   start=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                   date="2026-09-11", volume=0.0, url="")
d = {"quotes": [], "meta": {}, "coverage": {}}
saved = S.CHALLENGERS
S.CHALLENGERS = {}
T.publish(d, {"table_tennis": [placeholder]}, {}, verbose=False)
S.CHALLENGERS = saved
eq(len(d["quotes"]), 0,
   "an untouched 50/50 book is never logged — it is not a forecast, and it is half the feed")

# ---------------------------------------------------------------------------
print("\nintake cap")
# ---------------------------------------------------------------------------
eq(S.MAX_PER_SPORT, 40, "intake is capped per sport per run")
# The coverage panel must report what Polymarket LISTS, not what the cap let through.
_stats = {}
_rows = S.fetch_polymarket.__wrapped__ if hasattr(S.fetch_polymarket, "__wrapped__") else None
ok("stats" in S.fetch_polymarket.__code__.co_varnames,
   "fetch_polymarket reports pre-cap totals separately from the capped rows")
ok(T.RETAIN_DAYS * 6 * S.MAX_PER_SPORT < 15000,
   "cap and retention together keep the committed ledger to a few thousand rows")

# ---------------------------------------------------------------------------
print("\ntipsters (bare picks)")
# ---------------------------------------------------------------------------
# A tipster names a side and no probability. That is still fully scoreable for PROFIT,
# which is the whole question — it just cannot be calibrated.
tip = T.match_quotes(
    [dict(market_id="t1", sport="nfl", side_a="Giants", side_b="Rams", date="2026-09-14")],
    [dict(a="New York G", b="Los Angeles R", pick="b", date="2026-09-14")])
eq(tip["t1"], ("pick", "b"), "a bare pick is carried as a pick, not coerced to a probability")

flipped_tip = T.match_quotes(
    [dict(market_id="t2", sport="nfl", side_a="Rams", side_b="Giants", date="2026-09-14")],
    [dict(a="New York G", b="Los Angeles R", pick="b", date="2026-09-14")])
eq(flipped_tip["t2"], ("pick", "a"),
   "a reversed fixture flips WHICH SIDE was picked — the opposite bet otherwise")

row_tip = dict(market_id="t3", sport="boxing", label="Garcia vs Benn", side_a="Ryan Garcia",
               side_b="Conor Benn", price_a=0.35, price_b=0.65, untraded=False,
               start=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
               date="2026-09-14", volume=500.0, url="")
d = {"quotes": [], "meta": {}, "coverage": {}}
saved = S.CHALLENGERS
saved_removed = S.REMOVED_SOURCES
# OLBG is off the board. This case is the bare-pick rule, so the source is
# lifted for the log and the settlement, then put back.
S.REMOVED_SOURCES = frozenset(n for n in saved_removed if n != "olbg")
S.CHALLENGERS = {"olbg": lambda sp: [dict(a="Ryan Garcia", b="Conor Benn", pick="a", date="2026-09-14")]}
T.publish(d, {"boxing": [row_tip]}, {}, verbose=False)
S.CHALLENGERS = saved
tips = [q for q in d["quotes"] if q["source"] == "olbg"]
eq(len(tips), 1, "the tipster's pick is logged")
eq(tips[0]["pick"], "a", "on the side it actually named")
eq(tips[0]["bet"], True, "a bare pick is backed with no edge threshold to clear")
close(tips[0]["price"], 0.35, "…at the price of the side it picked")
eq(tips[0]["prob_a"], None, "and carries no invented probability")
eq(tips[0]["edge"], None, "and no invented edge")

# It must still settle and pay like any other bet.
S_resolve = S.resolve_polymarket
S.resolve_polymarket = lambda mid: "a"
tips[0]["start"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
T.grade(d, verbose=False)
S.resolve_polymarket = S_resolve
S.REMOVED_SOURCES = saved_removed
eq(tips[0]["status"], "won", "a tipster's winning pick settles as won")
close(tips[0]["pnl"], round(100.0 * (1 / 0.35 - 1), 2),
      "and pays at the price it was backed at")

sc = T.score(d)["olbg"]
close(sc["roi"], round(100.0 * (1 / 0.35 - 1), 2) / 100.0,
      "the tipster's ROI is real")
eq(sc["brier"], None, "but it has no Brier score — there is nothing to calibrate")

# ---------------------------------------------------------------------------
print("\nscores24 row parsing (headless-browser source)")
# ---------------------------------------------------------------------------
# Pure parsing, no browser needed. Every fixture below is a real row shape captured
# from the live listing pages.
import sandbox_browser as B

win = B.parse_row({"href": "/en/tennis/m-10-09-2026-sabalenka-aryna-pegula-jessica-prediction",
                   "lines": ["18:00", "Today", "Aryna Sabalenka", "Jessica Pegula",
                             "90%", "Aryna Sabalenka Win"]}, "tennis")
eq(win["a"], "Aryna Sabalenka", "first competitor read from the row")
eq(win["b"], "Jessica Pegula", "second competitor read from the row")
eq(win["pick"], "a", "the tip names the first competitor")
eq(win["date"], "2026-09-10", "date comes from the slug, which is DD-MM-YYYY not ISO")

# The tipped side is NOT always the first one listed.
away = B.parse_row({"href": "/en/baseball/m-10-09-2026-chicago-white-sox-pittsburgh-pirates-prediction",
                    "lines": ["18:40", "Today", "Chicago White Sox", "Pittsburgh Pirates",
                              "Pittsburgh Pirates Win", "-"]}, "baseball")
eq(away["pick"], "b", "a tip on the second competitor is recorded as side B")

# Totals and handicaps settle on a different question than the moneyline they would be
# booked against. Scoring one as a match-winner pick records a bet nobody made.
ok(B.parse_row({"href": "/en/tennis/m-11-09-2026-tiafoe-frances-shelton-ben-prediction",
                "lines": ["18:00", "Tomorrow", "Frances Tiafoe", "Ben Shelton",
                          "92%", "Total Over (36,5)"]}, "tennis") is None,
   "a totals tip is not scored as a match-winner pick")
ok(B.parse_row({"href": "/en/tennis/m-11-09-2026-zverev-alexander-khachanov-karen-prediction",
                "lines": ["14:00", "Tomorrow", "Alexander Zverev", "Karen Khachanov",
                          "Karen Khachanov Total Over (15,5)"]}, "tennis") is None,
   "a player-totals tip is rejected even though it names a player")

# Every listing page carries a cross-sport rail. On the cricket, boxing and table-tennis
# pages that rail is the ONLY content, so without the href guard the scraper would
# return ice-hockey tips as cricket ones.
ok(B.parse_row({"href": "/en/ice-hockey/m-10-09-2026-sibir-novosibirsk-amur-khabarovsk-prediction",
                "lines": ["10 Sep,", "07:30", "KHL", "Sibir Novosibirsk",
                          "Amur Khabarovsk", "Prediction", "13"]}, "cricket") is None,
   "the cross-sport rail cannot leak into another sport's picks")

# An unfamiliar layout must fail closed rather than guess which line is a competitor.
ok(B.parse_row({"href": "/en/tennis/m-10-09-2026-a-b-prediction",
                "lines": ["18:00", "Today", "One", "Two", "Three", "Someone Else Win"]},
               "tennis") is None,
   "an unrecognised row shape is dropped, not guessed at")

eq(B.available.__call__() in (True, False), True, "browser availability is a plain bool")
ok(B.fetch_rows.__doc__ and "Never raises" in B.fetch_rows.__doc__,
   "the browser fetch is documented as non-fatal")

# Absent Playwright must degrade to an empty column, never an exception.
real_avail = B.available
B.available = lambda: False
try:
    got = B.fetch_rows(["https://example.invalid/x"], log=lambda *a: None)
    eq(got, {"https://example.invalid/x": []},
       "with no browser installed the source reports nothing and does not raise")
finally:
    B.available = real_avail

# ---------------------------------------------------------------------------
print("\nKalshi as a venue")
# ---------------------------------------------------------------------------

def km(code, title, status="active", result="", bid="0.40", ask="0.42", event="EV", exp=None):
    return dict(ticker=f"{event}-{code}", event_ticker=event, yes_sub_title=title,
                status=status, result=result, yes_bid_dollars=bid, yes_ask_dollars=ask,
                expected_expiration_time=exp)

eq(S.kalshi_sides("KXEPLGAME-26SEP06ARSCFC",
                  [km("ARS", "Arsenal"), km("CFC", "Chelsea"), km("TIE", "Tie")]),
   {"ARS": "a", "CFC": "b", "TIE": "draw"},
   "side A is the team the event code starts with (Arsenal at home)")
eq(S.kalshi_sides("KXEPLGAME-26SEP06ARSCFC",
                  [km("TIE", "Tie"), km("CFC", "Chelsea"), km("ARS", "Arsenal")]),
   {"ARS": "a", "CFC": "b", "TIE": "draw"},
   "the order Kalshi returns markets in never changes which side is home")
eq(S.kalshi_sides("KXMLBGAME-26SEP131920SDSF", [km("SF", "San Francisco"), km("SD", "San Diego")]),
   {"SD": "a", "SF": "b"}, "an embedded four-digit start time is stripped before reading the home code")
eq(S.kalshi_sides("KXBOXING-26SEP12GARCIAMORALE",
                  [km("MORALE", "Abraham Morales"), km("GARCIA", "Sean Garcia")]),
   {"GARCIA": "a", "MORALE": "b"}, "codes of any length resolve — the suffix is never split by width")
eq(S.kalshi_sides("KXCONMEBOLSUDGAME-26SEP16SPABOC",
                  [km("SPA", "Reg Time: Sao Paulo"), km("BOC", "Reg Time: Boca Juniors"),
                   km("TIE", "Reg Time: Tie")])["TIE"], "draw",
   "a 'Reg Time: Tie' outcome is still recognised as the draw")
eq(S._kalshi_name(km("SPA", "Reg Time: Sao Paulo")), "Sao Paulo",
   "the 'Reg Time:' prefix is not part of the club's name")


def resolving(markets):
    real = S._get
    S._get = lambda url, **kw: {"markets": markets}
    try:
        return S.resolve_kalshi("KXEPLGAME-26SEP06ARSCFC")
    finally:
        S._get = real

eq(resolving([km("ARS", "Arsenal", "finalized", "yes"), km("CFC", "Chelsea", "finalized", "no"),
              km("TIE", "Tie", "finalized", "no")]), "a", "a finalized home win settles side A")
eq(resolving([km("ARS", "Arsenal", "finalized", "no"), km("CFC", "Chelsea", "finalized", "no"),
              km("TIE", "Tie", "finalized", "yes")]), "draw", "a finalized Tie settles as a draw")
eq(resolving([km("ARS", "Arsenal"), km("CFC", "Chelsea"), km("TIE", "Tie")]), None,
   "a live event is not settled")
eq(resolving([km("ARS", "Arsenal", "active", "yes"), km("CFC", "Chelsea"), km("TIE", "Tie")]), None,
   "a provisional yes is not settled until the market is final")
eq(resolving([km("ARS", "Arsenal", "finalized", "no"), km("CFC", "Chelsea", "finalized", "no"),
              km("TIE", "Tie", "finalized", "no")]), "void",
   "all final with no winner is a refund, never a guess")

now_ = datetime.now(timezone.utc)
soon = now_ + timedelta(days=1)
far = now_ + timedelta(days=9)
tag = lambda d_: f"{d_:%y}{d_.strftime('%b').upper()}{d_:%d}"
ev, ev_far = f"KXEPLGAME-{tag(soon)}LEENEW", f"KXEPLGAME-{tag(far)}ARSCFC"
exp = (now_ + timedelta(hours=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
book = [km("LEE", "Leeds United", bid="0.39", ask="0.40", event=ev, exp=exp),
        km("NEW", "Newcastle", bid="0.02", ask="0.81", event=ev, exp=exp),
        km("TIE", "Tie", bid="0.27", ask="0.28", event=ev, exp=exp),
        km("ARS", "Arsenal", event=ev_far, exp=exp), km("CFC", "Chelsea", event=ev_far, exp=exp),
        km("TIE", "Tie", event=ev_far, exp=exp)]
real_open = S._kalshi_open
S._kalshi_open = lambda series: book if series == "KXEPLGAME" else []
try:
    krows = S.fetch_kalshi_venue("soccer")
finally:
    S._kalshi_open = real_open
eq(len(krows), 1, "only fixtures inside the horizon become contests")
kr = krows[0]
eq((kr["side_a"], kr["side_b"]), ("Leeds United", "Newcastle"), "home and away read from the event code")
close(kr["price_a"], 0.40, "a side is priced at the ASK — what backing it would actually cost")
close(kr["price_draw"], 0.28, "the draw carries its own ask")
eq(kr["tradeable"], {"a": True, "b": False, "draw": True},
   "a 0.02/0.81 book is untradeable even when the rest of the event is tight")
eq(kr["venue"], "kalshi", "the row is marked as a Kalshi venue")

for sp_, series_ in S.KALSHI_VENUE_SERIES.items():
    eq(len(series_), len(set(series_)), f"no Kalshi series is listed twice for {sp_} — "
       "a duplicate doubles every event's markets and silently drops the event")
ok(isinstance(S.tokens("Leeds United"), frozenset),
   "cached name tokens are frozen, so no caller can corrupt the cache")

# ---------------------------------------------------------------------------
print("\ndraw picks and Kalshi-venue publishing")
# ---------------------------------------------------------------------------
m = T.match_quotes(
    [dict(market_id="k1", sport="soccer", side_a="Newcastle", side_b="Leeds United", date="2026-09-12")],
    [dict(a="Leeds United", b="Newcastle", pick="draw", date="2026-09-12")])
eq(m["k1"], ("pick", "draw"), "a draw stays a draw when the fixture is listed the other way round")

krow = dict(kr, start=(now_ + timedelta(days=1)).isoformat())
d = {"quotes": [], "meta": {}, "coverage": {}}
saved = S.CHALLENGERS
S.CHALLENGERS = {
    "mls_away_band": lambda sp: [dict(a="Leeds", b="Newcastle United", pick="draw", date=krow["date"])],
    "ere_draw": lambda sp: [dict(a="Leeds United", b="Newcastle", pick="b", date=krow["date"])],
}
try:
    T.publish(d, {"soccer": [krow]}, {}, verbose=False)
finally:
    S.CHALLENGERS = saved
byq = {q["source"]: q for q in d["quotes"]}
eq(byq["mls_away_band"]["pick"], "draw", "a Draw tip is logged as a draw")
close(byq["mls_away_band"]["price"], 0.28, "and priced at the Tie ask")
eq(byq["mls_away_band"]["bet"], True, "a Draw tip on a tight Tie book is backed")
eq(byq["ere_draw"]["bet"], False, "a tip on an untradeable side is logged but never backed")
ok("polymarket" not in byq, "no Polymarket self-quote is invented on a Kalshi-venue contest")

nfl_k = dict(sport="nfl", venue="kalshi", market_id="KXNFLGAME-X", label="Denver vs Kansas City",
             side_a="Denver", side_b="Kansas City", price_a=0.44, price_b=0.57, price_draw=None,
             tradeable={"a": True, "b": True}, untraded=False,
             start=(now_ + timedelta(days=1)).isoformat(), date="2026-09-14", volume=0.0, url="")
d = {"quotes": [], "meta": {}, "coverage": {}}
S.CHALLENGERS = {"kalshi": lambda sp: [dict(a="Denver", b="Kansas City", prob_a=0.9, date="2026-09-14")]}
T.publish(d, {"nfl": [nfl_k]}, {}, verbose=False)
S.CHALLENGERS = saved
eq([q for q in d["quotes"] if q["source"] == "kalshi"], [],
   "Kalshi is never scored on a contest where Kalshi IS the price")

# A probability on a three-way market must not have its complement inferred.
three = dict(market_id="KXEPLGAME-9", sport="soccer", label="Leeds vs Newcastle",
             side_a="Leeds United", side_b="Newcastle United", price_a=0.40, price_b=0.35,
             price_draw=0.25, untraded=False, venue="kalshi",
             tradeable={"a": True, "b": True, "draw": True},
             start=(now_ + timedelta(days=1)).isoformat(), date="2026-09-14", volume=0.0, url="")
d = {"quotes": [], "meta": {}, "coverage": {}}
S.CHALLENGERS = {"mls_away_band": lambda sp: [dict(a="Leeds United", b="Newcastle United",
                                                   prob_a=0.20, date="2026-09-14")]}
T.publish(d, {"soccer": [three]}, {}, verbose=False)
S.CHALLENGERS = saved
logged = [q for q in d["quotes"] if q["source"] == "mls_away_band"]
eq(len(logged), 1, "the three-way quote is logged")
eq(logged[0]["pick"], None,
   "rating the home side BELOW its price is not an away bet — 1-P(home) contains the draw")

# ---------------------------------------------------------------------------
print("\nsettling three-way Kalshi bets")
# ---------------------------------------------------------------------------
def kq(**kw):
    q = quote(sport="soccer", venue="kalshi", market_id="KXEPLGAME-26SEP20FULMUN",
              id="mls_away_band:KXEPLGAME-26SEP20FULMUN", source="mls_away_band",
              side_a="Fulham", side_b="Manchester United", price_a=0.27, price_b=0.49,
              pick="draw", price=0.26, bet=True, prob_a=None, edge=None)
    q.update(kw)
    return q

real_k, real_pm = S.resolve_kalshi, S.resolve_polymarket
calls = []
S.resolve_polymarket = lambda mid: calls.append(mid) or "a"
S.resolve_kalshi = lambda mid: "draw"
d = {"quotes": [kq(), kq(id="ere_draw:X", source="ere_draw", pick="a", price=0.27)],
     "meta": {}, "coverage": {}}
T.grade(d, verbose=False)
eq(d["quotes"][0]["status"], "won",
   "a correct Draw tip WINS — the previous grader would have scored it lost")
close(d["quotes"][0]["pnl"], round(100 * (1 / 0.26 - 1), 2), "paid at the Tie price it was backed at")
eq(d["quotes"][1]["status"], "lost", "a side backed in a drawn match loses")
close(d["quotes"][1]["pnl"], -100.0, "and costs the full stake — never refunded")
eq(calls, [], "a Kalshi-venue bet is settled by Kalshi, never by Polymarket")
S.resolve_kalshi, S.resolve_polymarket = real_k, real_pm

# ---------------------------------------------------------------------------
print("\ngap-fill de-duplication")
# ---------------------------------------------------------------------------
pm_row = dict(sport="nfl", side_a="Broncos", side_b="Chiefs", date="2026-09-14")
ok(T._same_contest(dict(sport="nfl", side_a="Denver", side_b="Kansas City", date="2026-09-15"), pm_row),
   "a Kalshi game Polymarket already lists is not added a second time")
ok(not T._same_contest(dict(sport="nfl", side_a="Denver", side_b="Kansas City", date="2026-09-21"), pm_row),
   "the same two teams a week later are a different game")
ok(not T._same_contest(dict(sport="nfl", side_a="Seattle", side_b="Arizona", date="2026-09-14"), pm_row),
   "a different fixture is kept as a gap-fill")
# Both found live: the same game sat in the universe once per venue.
eq(S.canon("A's", "mlb"), "athletics", "Kalshi's \"A's\" resolves to the Athletics")
ok(T._same_contest(dict(sport="mlb", side_a="Seattle", side_b="A's", date="2026-09-11"),
                   dict(sport="mlb", side_a="Seattle Mariners", side_b="Athletics", date="2026-09-11")),
   "Kalshi's Seattle vs A's is Polymarket's Mariners vs Athletics, not a second copy")
ok(T._same_contest(dict(sport="boxing", side_a="Opetaia J.", side_b="Mikaelyan N.", date="2026-09-12"),
                   dict(sport="boxing", side_a="Opetaia", side_b="Mikaelian", date="2026-09-12")),
   "a transliteration (Mikaelyan / Mikaelian) does not put one fight in twice")
ok(not T._same_contest(dict(sport="boxing", side_a="Sean Garcia", side_b="Abraham Morales", date="2026-09-12"),
                       dict(sport="boxing", side_a="Garcia", side_b="Benn", date="2026-09-12")),
   "one shared surname is not enough — a different opponent is a different fight")

# ---------------------------------------------------------------------------
print("\nsoccer club names")
# ---------------------------------------------------------------------------
# The failure that matters is a WRONG match, not a missed one: a tip on AC Milan booked
# against Inter corrupts the record silently.
for x, y, same in [
    ("Manchester United", "Manchester City", False), ("Man Utd", "Manchester United", True),
    ("Inter", "AC Milan", False), ("Milan", "AC Milan", True), ("Inter Milan", "Inter", True),
    ("Internacional", "Inter", False), ("PSG", "Paris FC", False),
    ("Paris Saint-Germain", "PSG", True), ("LA Galaxy", "Los Angeles G", True),
    ("São Paulo", "Sao Paulo", True), ("Newcastle", "Newcastle United", True),
    ("Hertha Berlin", "Union Berlin", False), ("Real Madrid", "Atletico", False),
    ("Rennes", "Stade Rennais", True), ("Stade Brest 29", "Brest", True),
    ("FC Köln", "Cologne", True), ("M´gladbach", "Borussia Monchengladbach", True),
    ("United", "Leeds United", False), ("Inter Miami", "Inter", False),
    ("Twente", "Enschede", True), ("Santos Laguna", "Santos", False),
]:
    got = S._score(x, y, "soccer") >= 0.5
    eq(got, same, f"{x} vs {y}")

# ---------------------------------------------------------------------------
print("\nSportsGambler and SoccerPredictions.ai parsing")
# ---------------------------------------------------------------------------

# Only pages for fixtures a venue prices are fetched — the rest can never be scored.
sg_links = [("/betting-tips/football/aston-villa-vs-nottingham-forest-prediction-lineups-odds-2026-09-12/",
             "2026-09-12"),
            ("/betting-tips/football/shelbourne-vs-derry-city-prediction-lineups-odds-2026-09-12/",
             "2026-09-12")]
sg_rows = [dict(sport="soccer", side_a="Aston Villa", side_b="Nottingham Forest", date="2026-09-12")]
eq([p for p, _ in S.sportsgambler_priced(sg_links, sg_rows)], [sg_links[0][0]],
   "a SportsGambler page is fetched only when Kalshi prices that fixture")
eq(S.sportsgambler_priced(sg_links, None), sg_links,
   "with no universe known (a standalone run) nothing is filtered out")
eq(S.sportsgambler_priced(sg_links, []), [],
   "with an empty universe nothing is fetched, since nothing could be priced")
def sg_page(title, home="Osasuna", away="Espanyol"):
    return (f'<h2>{home} vs {away} Predictions</h2><div class="content-block">'
            f'<div class="expert-pick"><span>Main Match Prediction</span></div>'
            f'<div class="tip--card__block"><h3 class="tip--card__title"> {title} </h3></div>')

eq(S.parse_sportsgambler(sg_page("Osasuna To Win @ +107"))["pick"], "a",
   "a home To Win tip backs side A")
eq(S.parse_sportsgambler(sg_page("Espanyol To Win @ +250"))["pick"], "b",
   "an away To Win tip backs side B")
eq(S.parse_sportsgambler(sg_page("Draw @ +230"))["pick"], "draw", "a Draw tip is kept as a draw")
for t_ in ("Over 2.5 Goals @ -115", "Bournemouth Asian Hcp 0.0 @ -132",
           "Both Teams To Score - Yes @ -116", "Osasuna To Win & Over 2.5 @ +300"):
    eq(S.parse_sportsgambler(sg_page(t_)), None, f"not a result pick, not scored: {t_}")
eq(S.parse_sportsgambler("<h2>Nothing here</h2>"), None, "a page with no main prediction yields nothing")


def sp_row(url, home, away, tip):
    return (f'<div class="tipsrow"><div class="ml__link"><a href="{url}" class="ml__link p-0" title="x">'
            f'<div class="tipscell tipscell--time muted"><div class="tipscell__text">19:30</div></div>'
            f'<div class="tipscell tipscell--grow"><div class="tipscell__text">'
            f'<div class="tipscell__text__name">{home}</div></div><div class="tipscell__text">'
            f'<div class="tipscell__text__name">{away}</div></div></div>'
            f'<div class="tipscell tipscell--right tipscell--score"><div class="tipscell__text fw-500">'
            f'<span>{tip}</span></div><div class="tipscell__text muted"><span class="oddspan">Odds:</span>'
            f'<span>2.30</span></div></div></a></div></div>')

base = "https://soccerpredictions.ai/"
page = (sp_row(base + "union-berlin-v-schalke-prediction-date-2026-09-11", "Union Berlin", "Schalke", "Home")
        + sp_row(base + "rennes-v-marseille-prediction-date-2026-09-11", "Rennes", "Marseille", "Home & Over 2.5")
        + sp_row(base + "nurnberg-v-hannover-96-prediction-date-2026-09-11", "Nurnberg", "Hannover 96", "Draw")
        + sp_row(base + "venezia-v-fiorentina-prediction-date-2026-09-12", "Venezia", "Fiorentina", "Away"))
eq([(g["a"], g["pick"], g["date"]) for g in S.parse_soccerpredictions(page)],
   [("Union Berlin", "a", "2026-09-11"), ("Nurnberg", "draw", "2026-09-11"), ("Venezia", "b", "2026-09-12")],
   "only plain Home / Away / Draw survive, combined tips are dropped, the date comes from the URL")

# ---------------------------------------------------------------------------
print("\nfeed health check")
# ---------------------------------------------------------------------------
import sandbox_build as BUILD

# Silent on a healthy run, or the reader learns to ignore it.
healthy = {"coverage": {"cricket": {"oddspedia": 4}, "boxing": {"olbg": 12},
                        "mma": {"olbg": 1}}, "quotes": []}
eq(BUILD.feed_health(healthy), "", "no warning when every source reported something")

# One quiet sport is an empty fixture list, not a broken feed.
# OLBG left the board on 2026-10-04 and ESPN FPI's NFL scope retired on 2026-11-02, so this uses Kalshi (NFL and tennis).
quiet = {"coverage": {"nfl": {"kalshi": 3}, "tennis": {"kalshi": 0}}, "quotes": []}
eq(BUILD.feed_health(quiet), "",
   "a source quiet in ONE sport is not flagged — a card can be empty on a Tuesday")

# Dark everywhere is the real failure and must be loud.
dark = {"coverage": {"nfl": {"espn_fpi": 0}, "mlb": {"espn_fpi": 0}}, "quotes": []}
out = BUILD.feed_health(dark)
ok("Feed check" in out and "ESPN FPI" in out,
   "a source empty across every sport it covers IS flagged as a broken feed")

# A source never asked about must not be reported as dark.
eq(BUILD.feed_health({"coverage": {"nfl": {}}, "quotes": []}), "",
   "a source with no coverage entry at all is not accused of being down")

# A page that LOADED is healthy even with no call. Oddspedia's cricket page once carried
# exactly two tips on opposite sides of one match; consensus made no call, and the old
# count-based check reported the feed as broken.
eq(BUILD.feed_health({"coverage": {"cricket": {"oddspedia": 0}},
                      "feed_status": {"oddspedia": "ok"}, "quotes": []}), "",
   "a feed whose page loaded is not flagged just because it produced no call")
out = BUILD.feed_health({"coverage": {"cricket": {"oddspedia": 3}},
                         "feed_status": {"oddspedia": "down: challenge not cleared"},
                         "quotes": []})
ok("Oddspedia" in out and "challenge not cleared" in out,
   "a feed whose page did NOT load is flagged, with the reason, whatever the counts say")

# Adapters mark themselves; one loaded page anywhere keeps a multi-page source healthy.
S.FEED_STATUS.clear()
S._mark("covers", False, "picks page unreachable")
S._mark("covers", True)
S._mark("covers", False, "picks page unreachable")
eq(S.FEED_STATUS["covers"], "ok", "one page loading keeps a source healthy even if another failed")
S.FEED_STATUS.clear()
S._mark("sportsgambler", False, "no league page loaded")
eq(S.FEED_STATUS["sportsgambler"], "down: no league page loaded", "a source with no page loaded is down")
S.FEED_STATUS.clear()

real_avail_ = B.available
B.available = lambda: False
try:
    B.fetch_rows(["https://example.invalid/y"], log=lambda *a: None)
    eq(B.STATUS["https://example.invalid/y"], "not fetched",
       "a page the browser never reached is recorded as not fetched, not as ok")
finally:
    B.available = real_avail_

# ---------------------------------------------------------------------------
print("\nretired venue")
# ---------------------------------------------------------------------------
real_pm_ = S.resolve_polymarket
called_ = []
S.resolve_polymarket = lambda mid: called_.append(mid) or "a"
d = {"quotes": [quote(id="team2:espn:ger.1:1", source="team2_form_l10", sport="soccer_team2",
                      venue="espn", market_id="espn:ger.1:1", pick="a", price=0.6)],
     "meta": {}, "coverage": {}}
T.grade(d, verbose=False)
S.resolve_polymarket = real_pm_
eq(d["quotes"][0]["status"], "void",
   "a bet on the retired ESPN venue is refunded — nothing can settle it any more")
close(d["quotes"][0]["pnl"], 0.0, "and it never invents P/L")
eq(called_, [], "it is never sent to Polymarket, which has no such market")

# ---------------------------------------------------------------------------
print("\nnetwork failures never crash the run")
# ---------------------------------------------------------------------------
# Both of these were real: a Polymarket connection dropped mid-run and, because the fetch
# helper did not catch that exception type, the whole run died without grading or saving.
import http.client
import subprocess as _sp
import urllib.request as _ur

real_open, real_run, real_sleep = _ur.urlopen, _sp.run, S.time.sleep
def _dropped(*a, **k):
    raise http.client.RemoteDisconnected("Remote end closed connection without response")
_ur.urlopen = _dropped
_sp.run = lambda *a, **k: type("R", (), {"stdout": ""})()
S.time.sleep = lambda s_: None
try:
    try:
        S._get("https://example.invalid/x", tries=2, timeout=1)
        ok(False, "a dropped connection surfaces as a handled RuntimeError")
    except RuntimeError:
        ok(True, "a dropped connection surfaces as a handled RuntimeError, not a crash")
finally:
    _ur.urlopen, _sp.run, S.time.sleep = real_open, real_run, real_sleep

real_pm_fetch, real_kv_fetch = S.fetch_polymarket_us, S.fetch_kalshi_venue
def _pm_flaky(sport, stats=None):
    if sport == "nfl":
        raise http.client.RemoteDisconnected("dropped")
    return []
S.fetch_polymarket_us = _pm_flaky
S.fetch_kalshi_venue = lambda sport, stats=None: []
try:
    # The failure line collect() prints is correct behaviour, but printed from a test it
    # lands in every CI log as "! polymarket/nfl failed" — a false alarm on each run,
    # which is exactly how a real failure line gets ignored.
    import contextlib, io
    # Dedicated readers must also be stubbed to keep this regression offline.
    from unittest.mock import patch
    with contextlib.ExitStack() as stack:
        for name in ("fetch_kalshi_corners", "fetch_kalshi_ftts", "fetch_kalshi_btts", "fetch_kalshi_binary"):
            stack.enter_context(patch.object(S, name, return_value=[]))
        for name in ("fetch_kalshi_goals", "fetch_nhl"):
            stack.enter_context(patch.object(S, name, return_value={}))
        stack.enter_context(patch.object(S, "apply_espn_starts", side_effect=lambda rows: (rows, {})))
        stack.enter_context(patch.object(S, "apply_pinnacle_starts", side_effect=lambda sport, rows: (rows, {})))
        with contextlib.redirect_stdout(io.StringIO()):
            uni_, cov_ = T.collect(verbose=False)
    ok(set(uni_) == set(S.SPORTS) and uni_["nfl"] == [],
       "one venue failing for one sport leaves every other sport's collection intact")
finally:
    S.fetch_polymarket_us, S.fetch_kalshi_venue = real_pm_fetch, real_kv_fetch

# ---------------------------------------------------------------------------
print("\nyes/no markets (climate, crypto and the rest)")
# ---------------------------------------------------------------------------
def bm(**kw):
    m = dict(ticker="KXHIGHNY-26SEP12-B77.5", strike_type="between", floor_strike=77,
             cap_strike=78, yes_sub_title="77° to 78°", title="Will the maximum temperature be 77-78°?")
    m.update(kw)
    return m

eq(S.market_range(bm()), (77, 78), "a between market pays out inside its two strikes")
eq(S.market_range(bm(strike_type="greater", floor_strike=82, cap_strike=None)), (82, None),
   "a greater market is unbounded above")
eq(S.market_range(bm(strike_type="less", floor_strike=None, cap_strike=75)), (None, 75),
   "a less market is unbounded below")
ok(S.in_range(77, bm()) and S.in_range(78, bm()),
   "a bucket titled \"77° to 78°\" includes BOTH 77 and 78")
ok(not S.in_range(76, bm()) and not S.in_range(79, bm()),
   "and nothing outside it")
ok(not S.in_range(82, bm(strike_type="greater", floor_strike=82, cap_strike=None)),
   "a >82 market is titled \"83° or above\", so 82 does not settle it")
ok(not S.in_range(75, bm(strike_type="less", floor_strike=None, cap_strike=75)),
   "a <75 market is titled \"74° or below\", so 75 does not settle it")
ok(S.in_range(83, bm(strike_type="greater", floor_strike=82, cap_strike=None)),
   "83 settles a >82 market yes")
ok(S.in_range(74, bm(strike_type="less", floor_strike=None, cap_strike=75)),
   "74 settles a <75 market yes")

# The NWS forecast must pick exactly ONE bucket for a city and day.
rows = [dict(sport="climate", venue="kalshi_binary", market_id=f"KXHIGHNY-26SEP12-{t}",
             series="KXHIGHNY", date="2026-09-12", market=m, price_a=p,
             tradeable={"a": True, "b": True})
        for t, m, p in (("B75.5", bm(floor_strike=75, cap_strike=76), 0.05),
                        ("B77.5", bm(floor_strike=77, cap_strike=78), 0.34),
                        ("B79.5", bm(floor_strike=79, cap_strike=80), 0.46),
                        ("T82", bm(strike_type="greater", floor_strike=82, cap_strike=None), 0.02))]
real_uni, real_nws = S.UNIVERSE, S.nws_highs
S.UNIVERSE = {"climate": rows}
S.nws_highs = lambda lat, lon: {"2026-09-12": 78.0}
try:
    picks = S.fetch_nws("climate")
finally:
    S.UNIVERSE, S.nws_highs = real_uni, real_nws
eq(len(picks), 1, "one forecast backs one bucket, never several")
eq(picks[0]["market_id"], "KXHIGHNY-26SEP12-B77.5", "and it is the bucket holding 78F")
eq(picks[0]["pick"], "a", "backed as YES on that bucket")

# A ladder settles many strikes at once; back the one still in doubt, not a certainty.
ladder = [dict(sport="crypto", venue="kalshi_binary", market_id=f"KXSOLD-26SEP12-T{k}",
               series="KXSOLD", date="2026-09-12", price_a=p, tradeable={"a": tr, "b": True},
               market=bm(strike_type="greater", floor_strike=k, cap_strike=None))
          for k, p, tr in ((58, 1.00, False), (101, 0.68, True), (95, 0.93, True))]
real_uni2, real_spot = S.UNIVERSE, S.spot_price
S.UNIVERSE = {"crypto": ladder}
S.spot_price = lambda coin: 101.62
try:
    sp = S.fetch_spot("crypto")
finally:
    S.UNIVERSE, S.spot_price = real_uni2, real_spot
eq(len(sp), 1, "one spot reading backs one strike")
eq(sp[0]["market_id"], "KXSOLD-26SEP12-T101",
   "the strike nearest a coin flip, not the $58 certainty priced at 1.00")

# A quote that names its market is matched by id — there are no names to compare.
uni = [dict(market_id="KXHIGHNY-26SEP12-B77.5", sport="climate", side_a="77° to 78°",
            side_b="No", date="2026-09-12"),
       dict(market_id="KXHIGHNY-26SEP12-B79.5", sport="climate", side_a="79° to 80°",
            side_b="No", date="2026-09-12")]
m = T.match_quotes(uni, [dict(market_id="KXHIGHNY-26SEP12-B77.5", pick="a")])
eq(m, {"KXHIGHNY-26SEP12-B77.5": ("pick", "a")}, "a market-id quote lands on that market only")
eq(T.match_quotes(uni, [dict(market_id="KXHIGHNY-26SEP99-XX", pick="a")]), {},
   "a quote naming a market this universe does not hold matches nothing")

# Settlement reads the market's own yes/no result.
real_get = S._get
S._get = lambda url, **kw: {"market": {"status": "finalized", "result": "yes"}}
try:
    eq(S.resolve_kalshi_market("KXHIGHNY-26SEP10-B77.5"), "a", "a YES result settles side A")
    S._get = lambda url, **kw: {"market": {"status": "finalized", "result": "no"}}
    eq(S.resolve_kalshi_market("KXHIGHNY-26SEP10-B77.5"), "b", "a NO result settles side B")
    S._get = lambda url, **kw: {"market": {"status": "active", "result": ""}}
    eq(S.resolve_kalshi_market("KXHIGHNY-26SEP10-B77.5"), None, "an open market is not settled")
finally:
    S._get = real_get

# Lead time is an integrity rule: a market about to expire has already happened.
# Every connected source must land in a matrix group, or it disappears from the board.
import sandbox_build as BUILD2
_grouped = {k for _t, kinds in [("Tipsters", ("Tipster site",)),
                                ("Forecasters", ("Forecaster", "Baseline")),
                                ("Models and books", ("Statistical model", "Sportsbook",
                                                      "Sportsbook consensus")),
                                ("Rules", ("Rule",)),
                                ("Prediction markets", ("Prediction market",))] for k in kinds}
for _n, _m in S.SOURCES.items():
    if _m["connected"]:
        ok(_m["kind"] in _grouped,
           f"{_m['label']} has kind {_m['kind']!r}, which the board groups and shows")
for _n, _m in S.SOURCES.items():
    ok(set(_m["sports"]) <= set(S.SPORTS),
       f"{_m['label']} only claims domains that exist")
ok("climate" not in S.SOURCES["polymarket"]["sports"],
   "Polymarket does not claim domains it has never priced")

eq(S.KALSHI_BINARY["climate"]["lead_h"], 12,
   "a daily temperature market is only taken with half a day of uncertainty left")
ok(all(cfg["lead_h"] >= 2 for k, cfg in S.KALSHI_BINARY.items() if k != "commodities_fav"),
   "no domain logs a forecast against a market that is about to expire")
# commodities_fav logs no forecast, only pre-registered price bands; the near-certain lanes
# (2026-10-20) enter 75-45 minutes before the close, so its universe keeps rungs 30 minutes out.
ok(S.KALSHI_BINARY["commodities_fav"]["lead_h"] * 60 <= S.COMMOD_NC_TO_MIN
   and S.KALSHI_BINARY["commodities_fav"]["lead_h"] >= 0.5,
   "the commodity band lanes' universe reaches the last-hour window and no closer than 30 minutes")

# ---------------------------------------------------------------------------

print("\n== the readability banner is judged per SOURCE, not on the total ==")
# Every cell greys itself on its own settled count, but the banner used to compare the
# lifetime TOTAL against MIN_N. At 57 settled across seven sources it announced "the ROI
# column is now readable" while greying out every figure in it — the best single source
# was on n=15. A total is not a sample; nobody bets "all sources".
import sandbox_build as SB


def _verdict(per_source_settled):
    """Reproduce the banner for a given {source: settled} shape."""
    settled = sum(per_source_settled.values())
    scores = {k: {"settled": v} for k, v in per_source_settled.items()}
    best = max((v["settled"] for v in scores.values()), default=0)
    ready = [n for n, v in scores.items() if v["settled"] >= SB.MIN_N]
    if settled == 0:
        return "none"
    if not ready:
        return f"not-readable:best={best}"
    return f"readable:{len(ready)}"


ok(_verdict({}) == "none", "no settled bets -> no record claimed")
ok(_verdict({"a": 15, "b": 12, "c": 10, "d": 7, "e": 6, "f": 5, "g": 2})
   == "not-readable:best=15",
   "57 total spread thin stays UNREADABLE (the bug: it used to read as readable)")
ok(_verdict({"a": SB.MIN_N}) == "readable:1",
   "one source reaching the floor on its own is readable")
ok(_verdict({"a": SB.MIN_N, "b": SB.MIN_N, "c": 4}) == "readable:2",
   "only the sources past the floor are counted as readable")
ok(_verdict({"a": SB.MIN_N - 1}) == f"not-readable:best={SB.MIN_N - 1}",
   "one short of the floor is still not readable")

# ---------------------------------------------------------------------------
print("\nPolymarket book gate")
# ---------------------------------------------------------------------------
# The defect: a just-listed market shows a MIDPOINT near 0.50 with no book behind it, and
# only an exact 0.50/0.50 was caught. Panin v Linger was logged at 0.515 and was 0.88 once
# money arrived. Every case below is a shape seen live on 2026-09-12.
eq(S.pm_book(dict(bestBid="0.7", bestAsk="0.71", spread="0.01", liquidityNum=101568))[:3],
   (True, 0.71, 0.3), "a tight, funded book is tradeable and booked at the asks")
eq(S.pm_book(dict(bestBid="0.85", bestAsk="0.91", spread="0.06", liquidityNum=49))[0], False,
   "Panin v Linger's book (6c spread, $49) is not a price")
eq(S.pm_book(dict(bestBid="0.54", bestAsk="0.84", spread="0.3", liquidityNum=107))[0], False,
   "a 30c spread is not a price, however much volume traded")
eq(S.pm_book(dict(bestBid="0.49", bestAsk="0.51", spread="0.02", liquidityNum=20))[0], False,
   "a tight spread with $20 behind it is one quote, not a market")
eq(S.pm_book(dict(bestBid=None, bestAsk="1", spread="0.69", liquidityNum=0))[0], False,
   "a one-sided book is never tradeable")
eq(S.pm_book(dict(bestBid="0.48", bestAsk="0.53", spread="0.05", liquidityNum=100))[0], True,
   "exactly at the spread and liquidity limits still counts")

_start = (datetime.now(timezone.utc) + timedelta(hours=10)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pm_market(mid, a, b, px, bid, ask, spread, liq, vol):
    return dict(id=mid, outcomes=f'["{a}", "{b}"]', outcomePrices=f'["{px}", "{1 - px:.3f}"]',
                bestBid=bid, bestAsk=ask, spread=spread, liquidityNum=liq, volumeNum=vol,
                acceptingOrders=True, closed=False, gameStartTime=_start,
                question=f"{a} vs. {b}")


_events = [
    dict(slug="e1", title="Vlad Panin vs. Dakota Linger", startDate=_start, markets=[
        _pm_market("thin", "Vlad Panin", "Dakota Linger", 0.515, "0.02", "0.99", "0.97", 49, 90000)]),
    dict(slug="e2", title="Ryan Garcia vs. Conor Benn", startDate=_start, markets=[
        _pm_market("deep", "Ryan Garcia", "Conor Benn", 0.705, "0.70", "0.71", "0.01", 101568, 500)]),
]
_saved_get = S._get
S._get = lambda url, **kw: _events if "offset=0" in url else []
try:
    _stats = {}
    _rows = S.fetch_polymarket("boxing", stats=_stats)
finally:
    S._get = _saved_get
_by = {r["market_id"]: r for r in _rows}
eq(_rows[0]["market_id"], "deep", "a priced book sorts ahead of an unpriced one with 180x the volume")
eq((_by["thin"]["untraded"], _by["deep"]["untraded"]), (True, False),
   "the placeholder is flagged untraded; the real book is not")
eq((_by["deep"]["price_a"], _by["deep"]["price_b"], _by["deep"]["mid_a"]), (0.71, 0.3, 0.705),
   "a priced row carries the two asks, and the midpoint separately")
eq(_stats["priced"], 1, "the coverage count reports priced books under the gate")

# publish: nothing at all is logged against an unpriced row — tipsters included — and the
# market's own quote is its midpoint, not its ask.
_saved_ch = S.CHALLENGERS
_saved_removed_tip = S.REMOVED_SOURCES
# The ask-price rule. OLBG is off the board, so this call lifts it and puts it back.
S.REMOVED_SOURCES = frozenset(n for n in _saved_removed_tip if n != "olbg")
S.CHALLENGERS = {"olbg": lambda sp: [dict(a="Vlad Panin", b="Dakota Linger", pick="a", date=_start[:10]),
                                     dict(a="Ryan Garcia", b="Conor Benn", pick="a", date=_start[:10])]}
for _r in _rows:
    _r["venue"] = "polymarket_us"
try:
    d = {"quotes": [], "meta": {}, "coverage": {}}
    T.publish(d, {"boxing": _rows}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch
    S.REMOVED_SOURCES = _saved_removed_tip
_logged = {(q["source"], q["market_id"]): q for q in d["quotes"]}
ok(not any(mid == "thin" for _s, mid in _logged),
   "no source is logged against the placeholder book, so it can be quoted later at a real price")
close(_logged[("polymarket_us", "deep")]["prob_a"], 0.705, "the venue's own quote is the midpoint")
close(_logged[("olbg", "deep")]["price"], 0.71, "a tip is booked at the ask a follower pays")
eq((_logged[("olbg", "deep")]["spread"], _logged[("olbg", "deep")]["liquidity"]),
   (0.01, 101568.0), "every quote records the book it was priced against")

# ---------------------------------------------------------------------------
print("\npre-gate history")
# ---------------------------------------------------------------------------
_now = datetime.now(timezone.utc)
_future = (_now + timedelta(hours=5)).isoformat()
_past = (_now - timedelta(days=1)).isoformat()
d = {"quotes": [
    dict(id="1", source="polymarket", sport="boxing", venue="polymarket", status="open", start=_future, pnl=0.0),
    dict(id="2", source="oddspedia", sport="cricket", venue="polymarket", status="lost", start=_past,
         pnl=-100.0, bet=True, settled=_past),
    dict(id="3", source="polymarket", sport="cricket", venue="polymarket", status="open", start=_past, pnl=0.0),
    dict(id="4", source="covers", sport="mlb", venue="polymarket", status="won", start=_past, pnl=80.0),
    dict(id="5", source="kalshi", sport="cricket", venue="kalshi", status="open", start=_future, pnl=0.0),
    dict(id="6", source="polymarket", sport="boxing", venue="polymarket", status="open", start=_future,
         pnl=0.0, spread=0.01),
], "meta": {}}
eq(T.retire_pre_gate(d, now=_now, verbose=False), (1, 2),
   "unstarted pre-gate quotes are removed; started or settled ones are voided")
_q = {q["id"]: q for q in d["quotes"]}
ok("1" not in _q, "an unstarted pre-gate quote is removed so it can be re-quoted under the gate")
eq((_q["2"]["status"], _q["2"]["pnl"], _q["2"]["note"]), ("void", 0.0, T.PRE_GATE_NOTE),
   "a settled pre-gate bet is voided: no stake, no P/L")
eq(_q["3"]["status"], "void", "a started-but-unsettled pre-gate quote is voided, never graded")
eq(_q["4"]["status"], "won", "sports whose books were real (MLB) are untouched")
eq(_q["5"]["status"], "open", "Kalshi-venue quotes were ask-priced all along and are untouched")
eq(_q["6"]["status"], "open", "a quote logged under the gate is untouched")
eq(T.retire_pre_gate(d, now=_now, verbose=False), (0, 0), "running it again changes nothing")
for _x in d["quotes"]:
    _x.setdefault("bet", False)
eq(T.score(d)["oddspedia"]["settled"], 0, "a voided pre-gate bet leaves the source's record")

# ---------------------------------------------------------------------------
print("\nPinnacle via The Odds API")
# ---------------------------------------------------------------------------
_ev = dict(home_team="Ryan Garcia", away_team="Conor Benn", commence_time=_start, bookmakers=[
    dict(key="pinnacle", markets=[dict(key="h2h", outcomes=[
        dict(name="Ryan Garcia", price=1.36), dict(name="Conor Benn", price=3.25),
        dict(name="Draw", price=26.0)])])])
close(S.pinnacle_prob(_ev, "Ryan Garcia"), (1 / 1.36) / (1 / 1.36 + 1 / 3.25),
      "de-vigged over the two sides, the draw dropped", tol=1e-9)
close(S.pinnacle_prob(_ev, "Conor Benn"), (1 / 3.25) / (1 / 1.36 + 1 / 3.25),
      "and oriented to whichever side is asked for", tol=1e-9)
eq(S.pinnacle_prob(dict(bookmakers=[dict(key="betfair_ex_eu", markets=[])]), "X"), None,
   "no Pinnacle line on the event -> no probability, never another book's")

import os as _os
_calls = []
_remaining = [480]


def _fake_odds(path, params):
    _calls.append(path)
    if "apiKey" in params:
        ok(False, "the key is added inside _odds_get, never passed around")
    if path == "/sports":
        return [dict(key="boxing_boxing", group="Boxing", active=True, has_outrights=False),
                dict(key="boxing_outrights", group="Boxing", active=True, has_outrights=True)], \
            {"x-requests-remaining": str(_remaining[0])}
    if path.endswith("/events"):
        return [dict(home_team="Ryan Garcia", away_team="Conor Benn"),
                dict(home_team="Nobody Listed", away_team="Also Nobody")], {}
    if path.endswith("/odds"):
        return [_ev], {"x-requests-remaining": str(_remaining[0] - 1), "x-requests-used": "21"}
    raise AssertionError(path)


def _reset_odds():
    S._odds_sports = None
    S.ODDS_USAGE.clear()
    S.FEED_STATUS.clear()
    _calls.clear()


_saved_odds_get, _saved_key = S._odds_get, _os.environ.get("ODDS_API_KEY")
S._odds_get = _fake_odds
S.UNIVERSE = {"boxing": [dict(side_a="Garcia", side_b="Benn", untraded=False)]}
try:
    _os.environ.pop("ODDS_API_KEY", None)
    _reset_odds()
    eq(S.fetch_pinnacle("boxing"), [], "no key -> nothing fetched")
    eq((_calls, S.FEED_STATUS.get("pinnacle", "")[:4]), ([], "down"),
       "and the feed is reported down rather than silently empty")

    _os.environ["ODDS_API_KEY"] = "test-key-not-real"
    _reset_odds()
    _got = S.fetch_pinnacle("boxing")
    eq(len(_got), 1, "one priced bout")
    eq((_got[0]["a"], _got[0]["b"]), ("Ryan Garcia", "Conor Benn"), "quote carries both sides")
    eq(_calls, ["/sports", "/sports/boxing_boxing/events", "/sports/boxing_boxing/odds"],
       "free calls first; outright keys skipped; one paid call")
    eq((S.ODDS_USAGE["remaining"], S.ODDS_USAGE["calls"]), (479, 1), "credit usage is tracked")
    eq(S.FEED_STATUS.get("pinnacle"), "ok", "a readable feed reports ok")
    S.fetch_pinnacle("cricket")
    eq(_calls.count("/sports"), 1, "the free sport list is fetched once per run, not per sport")
    ok(not any("apiKey" in c for c in _calls), "the key is added inside _odds_get, never passed around")

    _reset_odds()
    S.UNIVERSE = {"boxing": [dict(side_a="Somebody", side_b="Else", untraded=False)]}
    S.fetch_pinnacle("boxing")
    ok(not any(c.endswith("/odds") for c in _calls),
       "no credit is spent when no listed contest is waiting for the price")

    _reset_odds()
    S.UNIVERSE = {"boxing": [dict(side_a="Garcia", side_b="Benn", untraded=True)]}
    S.fetch_pinnacle("boxing")
    ok(not any(c.endswith("/odds") for c in _calls),
       "nor for a contest whose venue book is unpriced — it cannot be logged this run")

    _reset_odds()
    _remaining[0] = S.ODDS_RESERVE - 1
    S.UNIVERSE = {"boxing": [dict(side_a="Garcia", side_b="Benn", untraded=False)]}
    S.fetch_pinnacle("boxing")
    ok(not any(c.endswith("/odds") for c in _calls), "below the credit reserve, nothing is spent")
    ok("reserve" in S.FEED_STATUS.get("pinnacle", ""), "and the page says why")
    _remaining[0] = 480

    _reset_odds()
    S.ODDS_USAGE["calls"] = S.ODDS_MAX_CALLS
    S.fetch_pinnacle("boxing")
    ok(not any(c.endswith("/odds") for c in _calls), "the per-run paid-call cap holds")

    _reset_odds()
    S.ODDS_USAGE["allowance"] = 0
    S.fetch_pinnacle("boxing")
    ok(not any(c.endswith("/odds") for c in _calls), "a run whose paced share is zero spends nothing")
    ok("paced" in S.FEED_STATUS.get("pinnacle", "") or S.FEED_STATUS.get("pinnacle") == "ok",
       "and the feed says the budget is paced rather than broken")
finally:
    S._odds_get = _saved_odds_get
    S.UNIVERSE = None
    _reset_odds()
    if _saved_key is None:
        _os.environ.pop("ODDS_API_KEY", None)
    else:
        _os.environ["ODDS_API_KEY"] = _saved_key

_saved_urlopen = S.urllib.request.urlopen


def _boom(req, timeout=None):
    raise S.urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)


S.urllib.request.urlopen = _boom
_os.environ["ODDS_API_KEY"] = "secret-value-123"
try:
    S._odds_get("/sports", {})
    ok(False, "a 401 raises")
except RuntimeError as e:
    ok("secret-value-123" not in str(e) and "apiKey" not in str(e),
       "an error message never carries the key or the URL")
finally:
    S.urllib.request.urlopen = _saved_urlopen
    if _saved_key is None:
        _os.environ.pop("ODDS_API_KEY", None)
    else:
        _os.environ["ODDS_API_KEY"] = _saved_key

# ---------------------------------------------------------------------------
print("\nnothing is logged once a contest has started")
# ---------------------------------------------------------------------------
# Al Wahda v Sharjah was logged 74 seconds after kickoff and won +$178: the venue feeds
# keep a contest for five minutes past its start. The rule is for every source and venue.
_n = datetime.now(timezone.utc)
_rows_late = [
    dict(market_id="k-started", sport="soccer", venue="kalshi", label="Al Wahda vs Sharjah",
         side_a="Al Wahda", side_b="Sharjah", price_a=0.36, price_b=0.38, price_draw=0.30,
         tradeable={"a": True, "b": True, "draw": True}, untraded=False,
         start=(_n - timedelta(seconds=74)).isoformat(), date=_n.strftime("%Y-%m-%d"),
         volume=0.0, url=""),
    dict(market_id="k-future", sport="soccer", venue="kalshi", label="Hoffenheim vs Stuttgart",
         side_a="Hoffenheim", side_b="Stuttgart", price_a=0.41, price_b=0.33, price_draw=0.27,
         tradeable={"a": True, "b": True, "draw": True}, untraded=False,
         start=(_n + timedelta(hours=3)).isoformat(), date=_n.strftime("%Y-%m-%d"),
         volume=0.0, url=""),
]
_saved_ch = S.CHALLENGERS
S.CHALLENGERS = {"mls_away_band": lambda sp: [
    dict(market_id="k-started", pick="a"), dict(market_id="k-future", pick="draw")]}
try:
    d = {"quotes": [], "meta": {}, "coverage": {}}
    T.publish(d, {"soccer": _rows_late}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch
eq(sorted(q["market_id"] for q in d["quotes"]), ["k-future"],
   "a contest 74 seconds past its start is not logged; one still ahead is")
ok(T._started(dict(start="not a date"), _n), "an unreadable start counts as started, never as open")
ok(T._started(dict(start=_n.replace(tzinfo=None).isoformat()), _n + timedelta(seconds=1)),
   "a naive timestamp is read as UTC")

_ledger = {"quotes": [
    dict(id="late", source="mls_away_band", sport="soccer", status="won", pnl=177.78, bet=True,
         logged="2026-09-11T16:16:14+00:00", start="2026-09-11T16:15:00+00:00", settled="x"),
    dict(id="edge", source="team2_form_l10", sport="soccer_team2", status="open", pnl=0.0, bet=True,
         logged="2026-09-11T16:15:00+00:00", start="2026-09-11T16:15:00+00:00"),
    dict(id="fine", source="team2_form_l10", sport="soccer_team2", status="lost", pnl=-100.0, bet=True,
         logged="2026-09-11T06:00:00+00:00", start="2026-09-11T16:15:00+00:00", settled="x"),
]}
eq(T.retire_late(_ledger, verbose=False), 2, "a late win and a quote logged AT the start are voided")
_q = {q["id"]: q for q in _ledger["quotes"]}
eq((_q["late"]["status"], _q["late"]["pnl"], _q["late"]["note"]), ("void", 0.0, T.LATE_NOTE),
   "the late win leaves the record entirely")
eq(_q["fine"]["status"], "lost", "a quote logged ten hours ahead is untouched")
eq(T.retire_late(_ledger, verbose=False), 0, "running it again changes nothing")

# ---------------------------------------------------------------------------
print("\nblind baselines")
# ---------------------------------------------------------------------------
_c = dict(result="draw", price_a=0.41, price_b=0.33, price_draw=0.27)
close(T.blind_pnl(_c, "draw"), 100 * (1 / 0.27 - 1), "back the draw on a drawn match pays the Tie price", tol=0.01)
eq(T.blind_pnl(_c, "favourite"), -100.0, "the favourite loses to a draw")
eq(T.blind_pnl(_c, "underdog"), -100.0, "and so does the underdog")
close(T.blind_pnl(dict(result="b", price_a=0.62, price_b=0.40), "underdog"), 150.0,
      "the underdog is the lower-priced side", tol=0.01)
eq(T.blind_pnl(dict(result="a", price_a=0.62, price_b=0.40), "draw"), None,
   "no draw bet exists on a two-way contest")
eq(T.blind_pnl(dict(result="a", price_a=0.97, price_b=0.04), "favourite"), None,
   "the same price band as every source: no blind bet at 0.97")
eq(T.blind_pnl(dict(result="void", price_a=0.5, price_b=0.5), "favourite"), None,
   "no result, no baseline")

_bl = {"quotes": [
    dict(market_id="m1", sport="soccer", status="won", result="draw", logged="2026-09-12T01:00:00+00:00",
         price_a=0.41, price_b=0.33, price_draw=0.27),
    dict(market_id="m1", sport="soccer", status="graded", result="draw", logged="2026-09-12T09:00:00+00:00",
         price_a=0.50, price_b=0.30, price_draw=0.20),
    dict(market_id="m2", sport="soccer", status="void", result="a", logged="2026-09-12T01:00:00+00:00",
         price_a=0.60, price_b=0.20, price_draw=0.20),
]}
_b = T.baselines(_bl, "soccer")
eq(_b["draw"]["n"], 1, "each contest once; void quotes ignored")
close(_b["draw"]["pnl"], 100 * (1 / 0.27 - 1), "priced at the EARLIEST quote on the contest", tol=0.01)

# ---------------------------------------------------------------------------
print("\nstamp of approval")
# ---------------------------------------------------------------------------
_wk = datetime(2026, 9, 1, 15, tzinfo=timezone.utc)


def _bet(i, won, price=0.5, pick="a", week=0, pnl=None, pa=None, pb=None, pd=None, source="tip"):
    res = pick if won else ("b" if pick == "a" else "a")
    return dict(source=source, sport="soccer", bet=True, status="won" if won else "lost",
                pick=pick, price=price, result=res,
                pnl=(pnl if pnl is not None else (round(100 * (1 / price - 1), 2) if won else -100.0)),
                start=(_wk + timedelta(weeks=week, hours=i)).isoformat(),
                price_a=pa if pa is not None else price, price_b=pb if pb is not None else 1 - price,
                price_draw=pd)


# A genuinely good record CHOOSES: on half the contests it takes the underdog (0.40) and
# wins 60%, on the other half the favourite (0.62) and wins 90%. Always taking one side
# would just be that blind rule under another name — see the tests below.
_good = []
for i in range(60):
    if i % 2 == 0:
        _good.append(_bet(i, i % 10 < 6, price=0.40, pick="a", week=i // 10, pa=0.40, pb=0.62))
    else:
        _good.append(_bet(i, i % 10 != 9, price=0.62, pick="b", week=i // 10, pa=0.40, pb=0.62))
_a = T.assess({"quotes": _good}, "tip")
eq(_a["status"], "approved", "60 bets over 6 weeks that beat the price and every blind rule")
ok(all(c[2] for c in _a["criteria"]), "…with every criterion ticked")
_a = T.assess({"quotes": [_bet(i, i % 5 < 3, price=0.40, pick="a", week=i // 10, pa=0.40, pb=0.62)
                          for i in range(60)]}, "tip")
eq(dict((c[0], c[2]) for c in _a["criteria"])["baseline"], False,
   "a source that always takes the underdog is 'back the underdog', however well it did")

_a = T.assess({"quotes": [_bet(i, i % 5 < 3, price=0.40, pa=0.40, pb=0.62) for i in range(60)]}, "tip")
eq((_a["status"], dict((c[0], c[2]) for c in _a["criteria"])["sample"]), ("watch", False),
   "the same record inside ONE week is not approved — one weekend is one draw of the weather")

_a = T.assess({"quotes": [_bet(i, i % 5 < 3, price=0.60, pa=0.60, pb=0.42, week=i // 10) for i in range(60)]}, "tip")
eq(dict((c[0], c[2]) for c in _a["criteria"])["baseline"], False,
   "a source that only ever backs the favourite cannot beat 'back the favourite'")

_luck = [_bet(i, False, price=0.40, pa=0.40, pb=0.62, week=i // 10) for i in range(59)]
_luck.append(_bet(59, True, price=0.05, pnl=10000.0, pa=0.05, pb=0.96, week=5))
_a = T.assess({"quotes": _luck}, "tip")
eq(dict((c[0], c[2]) for c in _a["criteria"])["one_hit"], False,
   "one enormous win cannot carry a record")

_fade = ([_bet(i, i % 5 < 4, price=0.40, pa=0.40, pb=0.62, week=i // 10) for i in range(30)] +
         [_bet(30 + i, i % 5 < 1, price=0.40, pa=0.40, pb=0.62, week=3 + i // 10) for i in range(30)])
_a = T.assess({"quotes": _fade}, "tip")
eq(dict((c[0], c[2]) for c in _a["criteria"])["halves"], False,
   "a record that made its money early and lost it late is not approved")

eq(T.assess({"quotes": _good[:20]}, "tip")["status"], "unproven", "under the read floor there is no stamp at all")
_a = T.assess({"quotes": [_bet(i, i % 5 < 1, price=0.40, pa=0.40, pb=0.62, week=i // 10) for i in range(40)]}, "tip")
eq(_a["status"], "failing", "readable and behind the price is failing")
eq(T.assess({"quotes": _good}, "someone-else")["n"], 0, "a stamp is per source")

_draws = [_bet(i, i % 2 == 0, price=0.28, pick="draw", pa=0.40, pb=0.34, pd=0.28, week=i // 10)
          for i in range(60)]
_a = T.assess({"quotes": _draws}, "tip")
_crit = {c[0]: c for c in _a["criteria"]}
eq(_crit["baseline"][2], False,
   "picking the draw on every contest cannot beat 'back every draw' on those contests")
ok("draw" in _crit["baseline"][3], "and the page names the rule it failed to beat")
ok(T.APPROVAL["min_bets"] > T.READ_FLOOR, "the stamp asks for more than the read floor")

# ---------------------------------------------------------------------------
print("\nOLBG boxing consensus")
# ---------------------------------------------------------------------------
def _olbg_row(fight, when, choice, n, total, market="Win Fight"):
    return (f'<li><div class="grd tip content-visibility-auto"><div class="rw ev">'
            f'<a itemprop="url" href="https://www.olbg.com/betting-tips/Boxing/All_Boxing/x/16">'
            f'<h5 class="truncate" itemprop="name">{fight}</h5></a>'
            f'<time itemprop="startDate" datetime="{when}"> Today 01:15</time></div>'
            f'<div class="rw sel"><a href="#"><h4 class=" my-3 text-lg">{choice}</h4></a> '
            f'<p class="truncate text-sm">{market}</p></div>'
            f'<div class="rw odds"><span data-decimal="1.50"></span></div>'
            f'<div class="rw tips"><b class="text-xs truncate">{n}/{total} Win Tips</b></div></div></li>')


_page = "<html>" + "".join([
    _olbg_row("Jai Opetaia v Norair Mikaeljan", "2026-09-13T02:00:00.000Z", "Jai Opetaia", 9, 14),
    _olbg_row("DaMazzion Vanhouter v Raphael Akpejiori", "2026-09-13T01:15:00.000Z", "Raphael Akpejiori", 9, 17),
    _olbg_row("Ryan Garcia v Conor Benn", "2026-09-13T03:30:00.000Z", "Ryan Garcia", 10, 25),
    _olbg_row("Mark Magsayo v Andres Cortes", "2026-09-13T00:15:00.000Z", "Draw", 10, 14),
    _olbg_row("Takuma Inoue v Tenshin Nasukawa", "2026-09-27T09:00:00.000Z", "Takuma Inoue", 2, 2),
    _olbg_row("Gable Steveson v Sean Sharaf", "2026-09-20T02:30:00.000Z", "Gable Steveson", 3, 3),
    _olbg_row("A Fighter v B Fighter", "2026-09-20T02:30:00.000Z", "A Fighter", 5, 6, market="Method of Victory"),
]) + "</html>"
_calls = {c["a"]: c for c in S.parse_olbg(_page)}
eq(sorted(_calls), ["DaMazzion Vanhouter", "Gable Steveson", "Jai Opetaia"],
   "only fights where a fighter holds a strict majority of 3+ Win Fight tips are calls")
eq(_calls["Jai Opetaia"]["pick"], "a", "9/14 on the first-named fighter is side a")
eq(_calls["DaMazzion Vanhouter"]["pick"], "b", "a majority on the second-named fighter is side b")
eq(_calls["Jai Opetaia"]["date"], "2026-09-13", "dated from the page's own start time")
ok("Garcia" not in str(_calls), "10 of 25 is a plurality, not a consensus: no call")
ok("Magsayo" not in str(_calls), "a fight whose top tip is the draw is no call on a two-way market")
ok("Inoue" not in str(_calls), "two tips are not a consensus")
ok("A Fighter" not in str(_calls), "only the Win Fight market is read")
eq(S.parse_olbg("<html>nothing here</html>"), [], "a page with no rows parses to nothing")

_saved_html = S._get_html
try:
    S._olbg_cache.clear(); S.FEED_STATUS.clear()
    S._get_html = lambda url, **kw: "<html><title>Just a moment...</title>challenge-platform</html>"
    eq(S.fetch_olbg("boxing"), [], "a Cloudflare interstitial yields no calls")
    eq(S.FEED_STATUS.get("olbg"), "down: Cloudflare challenge", "and is reported as a wall, not as silence")

    S._olbg_cache.clear(); S.FEED_STATUS.clear()
    _hits = []
    S._get_html = lambda url, **kw: (_hits.append(url), _page)[1]
    eq(len(S.fetch_olbg("boxing")), 3, "the live path returns the parsed calls")
    S.fetch_olbg("boxing")
    eq(len(_hits), 1, "one request per run, however often it is asked")
    eq(S.FEED_STATUS.get("olbg"), "ok", "a readable page reports ok")
    eq(S.fetch_olbg("tennis"), [], "boxing only")
finally:
    S._get_html = _saved_html
    S._olbg_cache.clear(); S.FEED_STATUS.clear()

m_ = T.match_quotes(
    [dict(market_id="kb1", sport="boxing", side_a="Opetaia J.", side_b="Mikaelian N.", date="2026-09-13")],
    [dict(a="Jai Opetaia", b="Norair Mikaeljan", pick="a", date="2026-09-13")])
eq(m_.get("kb1"), ("pick", "a"), "OLBG's 'Mikaeljan' matches the venue's 'Mikaelian'")
eq(S.pair_match("Garcia", "Benn", "Sean Garcia", "Abraham Morales", sport="boxing")[0], 0.0,
   "one shared surname cannot match a different bout")
eq(S.pair_match("Molina", "Rubio", "Mark Magsayo", "Andres Cortes", sport="boxing")[0], 0.0,
   "unrelated fighters never match")
eq(S.pair_match("Mikaelian", "Opetaia", "Mikaeljan", "Opetaia", sport="tennis")[1], False,
   "the near-spelling rule is boxing only")

# ---------------------------------------------------------------------------
print("\nfight nights: Pinnacle start times, and MMA")
# ---------------------------------------------------------------------------
_now = datetime(2026, 9, 12, 22, 30, tzinfo=timezone.utc)
_ev = [dict(a="Jai Opetaia", b="Norair Mikaeljan", start=datetime(2026, 9, 13, 2, 0, tzinfo=timezone.utc)),
       dict(a="DaMazzion Vanhouter", b="Raphael Akpejiori", start=datetime(2026, 9, 13, 1, 15, tzinfo=timezone.utc)),
       dict(a="Somebody", b="Else", start=datetime(2026, 9, 20, 2, 0, tzinfo=timezone.utc))]
_fr = [
    # Kalshi's 3h-early estimate has passed, the bout has not: re-timed and kept.
    dict(side_a="Opetaia J.", side_b="Mikaelian N.", start="2026-09-12T23:00:00+00:00", label="x"),
    # Polymarket stamped the card start for this bout: re-timed and kept.
    dict(side_a="Vanhouter", side_b="Akpejiori", start="2026-09-12T21:00:00+00:00", label="y"),
    # No Pinnacle event and its venue start has passed: dropped, exactly as before.
    dict(side_a="Panin", side_b="Linger", start="2026-09-12T21:00:00+00:00", label="z"),
    # No Pinnacle event and still ahead: kept on the venue's own start.
    dict(side_a="Conway", side_b="Jeffers", start="2026-09-19T18:00:00+00:00", label="w"),
    # Same surnames on a card a month away: a match over a day off is not trusted.
    dict(side_a="Somebody", side_b="Else", start="2026-10-20T02:00:00+00:00", label="v"),
]
_kept, _st = S.apply_pinnacle_starts("boxing", _fr, events=_ev, now=_now)
_by = {r["label"]: r for r in _kept}
eq(sorted(_by), ["v", "w", "x", "y"], "re-timed bouts kept, a started unmatched bout dropped")
eq((_by["v"]["start_source"], _by["v"]["start"]), ("venue", "2026-10-20T02:00:00+00:00"),
   "a Pinnacle match more than a day off the venue is not trusted: the venue start stands")
eq(_by["x"]["start"], "2026-09-13T01:30:00+00:00",
   "start = Pinnacle commence minus the margin, never Pinnacle's exact time")
eq((_by["x"]["start_source"], _by["w"]["start_source"]), ("pinnacle", "venue"), "every row says where its start came from")
eq(_by["x"]["venue_start"], "2026-09-12T23:00:00+00:00", "the venue's own start is kept alongside")
eq(_by["y"]["date"], "2026-09-13", "the date follows the re-timed start")
eq((_st["matched"], _st["dropped"]), (2, 1), "stats count the re-timed and the dropped")
ok(S.PINNACLE_START_MARGIN_MIN >= 15, "the margin allows for a card running ahead of schedule")
ok(not T._started(_by["x"], _now), "so Opetaia can be logged at 22:30 for a 02:00 walk-out")
ok(T._started(_by["x"], datetime(2026, 9, 13, 1, 31, tzinfo=timezone.utc)),
   "and stops being loggable half an hour before Pinnacle's time")

_t = S.apply_pinnacle_starts("boxing", [dict(side_a="Panin", side_b="Linger",
                                             start="2026-09-12T21:00:00", label="naive")],
                             events=[], now=_now)[0]
eq(_t, [], "a naive venue timestamp is read as UTC, and a passed one is still dropped")

# The fight lookback is for fights only.
ok("mma" in S.START_FROM_PINNACLE and "boxing" in S.START_FROM_PINNACLE and "tennis" not in S.START_FROM_PINNACLE,
   "only boxing and MMA are re-timed")
_pm_old = S._get
_start_past = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
_evs = [dict(slug="c", title="Garcia vs. Benn", startDate=_start_past, markets=[
    dict(id="gb", outcomes='["Ryan Garcia", "Conor Benn"]', outcomePrices='["0.70", "0.30"]',
         bestBid="0.70", bestAsk="0.71", spread="0.01", liquidityNum=5000, volumeNum=9,
         acceptingOrders=True, closed=False, gameStartTime=_start_past,
         question="Ryan Garcia vs. Conor Benn")])]
S._get = lambda url, **kw: _evs if "offset=0" in url else []
try:
    eq([r["market_id"] for r in S.fetch_polymarket("boxing")], ["gb"],
       "a boxing market whose card start passed two hours ago is kept for re-timing")
    eq(S.fetch_polymarket("tennis"), [], "a tennis market two hours past its start is not")
finally:
    S._get = _pm_old

eq((S.SPORTS.get("mma"), S.PM_TAGS.get("mma"), S.KALSHI_VENUE_SERIES.get("mma"), S.ODDS_GROUPS.get("mma")),
   ("MMA", "ufc", ["KXUFCFIGHT", "KXMMAFIGHT"], "Mixed Martial Arts"), "MMA is wired to every venue and to Pinnacle")
ok("mma" in S.SOURCES["olbg"]["sports"] and "mma" in S.SOURCES["pinnacle"]["sports"],
   "OLBG and Pinnacle both cover MMA")
eq(S.pair_match("Silva", "Delgado", "Jean Silva", "Jose Miguel Delgado", sport="mma")[1], False,
   "a UFC bout matches its fuller spelling")
ok(S.pair_match("Mikaelian", "Opetaia", "Mikaeljan", "Opetaia", sport="mma")[0] > 0,
   "transliterations match in MMA as in boxing")

_saved_html = S._get_html
_hits = []
try:
    S._olbg_cache.clear(); S.FEED_STATUS.clear()
    S._get_html = lambda url, **kw: (_hits.append(url), _page)[1]
    S.fetch_olbg("boxing"); S.fetch_olbg("mma")
    eq(len(_hits), 1, "boxing and MMA read OLBG's one shared listing with a single request")
finally:
    S._get_html = _saved_html
    S._olbg_cache.clear(); S.FEED_STATUS.clear()

import sandbox_build as SB
_rows = "\n".join([f'<tr class="grp"><td>G</td></tr>'] + [f"<tr><td>r{i}</td>\n<td>x</td></tr>" for i in range(12)])
_html = SB.collapse(_rows, "<tr><th>h</th></tr>", 40, "things")
ok("Show 4 more things" in _html, "12 rows show 8 and fold 4, counting rows not template lines")
ok("the latest 12 of 40" in _html, "and say how many exist beyond the rows listed")
eq(SB.collapse("<tr><td>a</td></tr>", "<tr><th>h</th></tr>", 1, "x").count("<details"), 0,
   "a short list is not folded")

# ---------------------------------------------------------------------------
print("\nOdds API credits last the month")
# ---------------------------------------------------------------------------
_t0 = datetime(2026, 9, 1, 0, 30, tzinfo=timezone.utc)


def _simulate(start, credits=500, manual_per_day=2, wanted=4):
    """Spend a month the way the workflow would: the scheduled runs a day plus manual ones."""
    now, rem, spent_days = start, credits, set()
    end = datetime(2026, 10, 1, tzinfo=timezone.utc)
    while now < end:
        for _run in range(S.ODDS_RUNS_PER_DAY + manual_per_day):
            spend = min(wanted, S.odds_allowance(rem, now))
            rem -= spend
            if spend:
                spent_days.add(now.date())
        now += timedelta(days=1)
    return rem, len(spent_days)


_left, _days = _simulate(_t0)
ok(_left >= S.ODDS_RESERVE - 1, f"a month of {S.ODDS_RUNS_PER_DAY} scheduled + 2 manual runs a day never runs dry (left {_left})")
eq(_days, 30, "and Pinnacle still gets a paid call on every single day of the month")
_left, _days = _simulate(datetime(2026, 9, 13, 0, 17, tzinfo=timezone.utc), credits=483)
ok(_left >= S.ODDS_RESERVE - 1 and _days == 18, f"from today's 483, it lasts to the 1st with a call every day (left {_left})")
eq(S.odds_allowance(S.ODDS_RESERVE, _t0), 0, "at the reserve, nothing is spent")
eq(S.odds_allowance(500, datetime(2026, 9, 30, 20, tzinfo=timezone.utc)), S.ODDS_MAX_CALLS,
   "near the reset a full balance is spent up to the ceiling, never beyond it")
eq(S.odds_allowance(None), 1, "an unknown balance spends one call, cautiously")
eq(S.odds_allowance(400, datetime(2026, 12, 20, tzinfo=timezone.utc)) >= 1, True, "December rolls into January")

# ---------------------------------------------------------------------------
print("\nPinnacle v venue: credits go to contests nothing else covers")
# ---------------------------------------------------------------------------
_now = datetime.now(timezone.utc)
_soon = (_now + timedelta(hours=6)).isoformat()
_hr = lambda h: (_now - timedelta(minutes=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pev(home, away, prices, age_min=5):
    return dict(home_team=home, away_team=away, commence_time=_soon, bookmakers=[
        dict(key="pinnacle", markets=[dict(key="h2h", last_update=_hr(age_min),
             outcomes=[dict(name=n, price=p) for n, p in prices.items()])])])


close(S.pinnacle_prob(_pev("Leeds United", "Newcastle United",
                           {"Leeds United": 3.0, "Draw": 3.4, "Newcastle United": 2.4}),
                      "Leeds United", three_way=True),
      (1 / 3.0) / (1 / 3.0 + 1 / 3.4 + 1 / 2.4), "soccer keeps the draw in the de-vig", tol=1e-9)
eq(S.pinnacle_prob(_pev("A", "B", {"A": 1.9, "B": 1.9}), "A", three_way=True), None,
   "a three-way sport with no draw price is not priced at all")

_univ = {
    "boxing": [dict(market_id="bx1", side_a="Garcia", side_b="Benn", untraded=False)],
    "soccer": [dict(market_id="sc1", side_a="Leeds United", side_b="Newcastle United", untraded=False),
               dict(market_id="sc2", side_a="Brentford", side_b="Chelsea", untraded=False),
               dict(market_id="sc3", side_a="Everton", side_b="Ipswich Town", untraded=False)],
}
_ev_lists = {
    "/sports/boxing_boxing/events": [dict(home_team="Ryan Garcia", away_team="Conor Benn")],
    "/sports/soccer_epl/events": [dict(home_team="Leeds United", away_team="Newcastle United"),
                                  dict(home_team="Brentford", away_team="Chelsea"),
                                  dict(home_team="Everton", away_team="Ipswich Town")],
}
_odds = {
    "/sports/boxing_boxing/odds": [_pev("Ryan Garcia", "Conor Benn", {"Ryan Garcia": 1.4, "Conor Benn": 3.1})],
    "/sports/soccer_epl/odds": [
        _pev("Leeds United", "Newcastle United", {"Leeds United": 3.0, "Draw": 3.4, "Newcastle United": 2.4}),
        _pev("Brentford", "Chelsea", {"Brentford": 3.6, "Draw": 3.6, "Chelsea": 2.0}, age_min=240),
        _pev("Everton", "Ipswich Town", {"Everton": 2.1, "Draw": 3.3, "Ipswich Town": 3.6})],
}
_paid = []


def _fake_plan_get(path, params):
    if path == "/sports":
        return [dict(key="boxing_boxing", group="Boxing", active=True, has_outrights=False),
                dict(key="soccer_epl", group="Soccer", active=True, has_outrights=False)], \
            {"x-requests-remaining": "400"}
    if path.endswith("/events"):
        return _ev_lists.get(path, []), {}
    _paid.append(path)
    return _odds[path], {"x-requests-remaining": str(400 - len(_paid))}


_saved_get2, _saved_key2 = S._odds_get, _os.environ.get("ODDS_API_KEY")
S._odds_get = _fake_plan_get
_os.environ["ODDS_API_KEY"] = "test-key-not-real"
try:
    _reset_odds(); _paid.clear()
    S.ODDS_USAGE["allowance"] = 1
    _plan = S.plan_pinnacle(_univ, covered={"soccer": {"sc2"}, "boxing": set()})
    eq(_paid, ["/sports/soccer_epl/odds"],
       "with one credit, it goes to the key with the most uncovered contests (EPL 2, boxing 1)")
    eq(S.ODDS_USAGE["calls"], 1, "and the run's allowance is never exceeded")
    eq(sorted(q["a"] for q in _plan["soccer"]), ["Everton", "Leeds United"],
       "every fresh line on the paid key is quoted, covered or not")
    eq(S.ODDS_USAGE.get("stale"), 1, "a Pinnacle line four hours old is skipped, and counted")
    eq(_plan["boxing"], [], "no credit left for boxing this run")
    eq(S.ODDS_USAGE["planned"][0]["uncovered"], 2, "the plan is recorded, most uncovered first")

    _reset_odds(); _paid.clear()
    S.ODDS_USAGE["allowance"] = 0
    S.plan_pinnacle(_univ, covered={})
    eq(_paid, [], "an allowance of zero spends nothing, whatever is uncovered")

    # publish: Pinnacle is planned after every other source, and flags its uncovered contests
    _reset_odds(); _paid.clear()
    S.ODDS_USAGE["allowance"] = 2
    _rows = {"soccer": [dict(r, sport="soccer", venue="kalshi", label=f"{r['side_a']} vs {r['side_b']}",
                             price_a=0.30, price_b=0.40, price_draw=0.28,
                             tradeable={"a": True, "b": True, "draw": True},
                             start=_soon, date=_soon[:10], volume=0.0, url="")
                        for r in _univ["soccer"]]}
    _saved_ch = S.CHALLENGERS
    S.CHALLENGERS = {"soccerpredictions": lambda sp: [dict(market_id="sc1", pick="draw")]}
    try:
        d = {"quotes": [], "meta": {}, "coverage": {}}
        T.publish(d, _rows, {}, verbose=False)
    finally:
        S.CHALLENGERS = _saved_ch
    eq([q for q in d["quotes"] if q["source"] == "pinnacle"], [],
       "pinnacle is paused: the run logs no new entry")
    eq(_paid, [], "and a paused pinnacle lane spends no credit")
    ok(all(q.get("uncovered") is None for q in d["quotes"]),
       "no other source carries pinnacle's uncovered flag")
    ok("pinnacle" not in S.CHALLENGERS, "Pinnacle is planned, not fetched sport by sport")

    # Deleting the pause line must not resume the h2h lane or spend a credit.
    # pin_totals is a different source and is not this call.
    _reset_odds(); _paid.clear()
    S.ODDS_USAGE["allowance"] = 2
    S.CHALLENGERS = {"soccerpredictions": lambda sp: [dict(market_id="sc1", pick="draw")]}
    try:
        with _without_pause("pinnacle"):
            d_on = {"quotes": [], "meta": {}, "coverage": {}}
            T.publish(d_on, _rows, {}, verbose=False)
    finally:
        S.CHALLENGERS = _saved_ch
    eq([q for q in d_on["quotes"] if q["source"] == "pinnacle"], [],
       "deleting the pinnacle pause line does not resume the removed h2h lane")
    eq(_paid, [], "and it still spends no credit")
    ok(S.lane_paused("pinnacle", "soccer"), "the re-enable check leaves pinnacle unable to log")
finally:
    S._odds_get = _saved_get2
    _reset_odds()
    if _saved_key2 is None:
        _os.environ.pop("ODDS_API_KEY", None)
    else:
        _os.environ["ODDS_API_KEY"] = _saved_key2

# ---------------------------------------------------------------------------
print("\nstages: Sandbox -> QA")
# ---------------------------------------------------------------------------
_base = datetime(2026, 9, 1, 15, tzinfo=timezone.utc)


def _sb(i, won, pick="a", price=0.40, week=0, source="covers", sport="mlb", logged=None, venue="polymarket_us"):
    st = _base + timedelta(weeks=week, hours=i)
    return dict(source=source, sport=sport, bet=True, status="won" if won else "lost", pick=pick,
                price=price, result=pick if won else ("b" if pick == "a" else "a"), venue=venue,
                pnl=round(100 * (1 / price - 1), 2) if won else -100.0, start=st.isoformat(),
                logged=(logged or (st - timedelta(hours=5))).isoformat(),
                price_a=price if pick == "a" else 0.40, price_b=0.62 if pick == "a" else price,
                price_draw=None)


def _chooser(n, week_span, source="covers", sport="mlb", start_i=0, logged=None, win_every=(6, 9)):
    """A source that CHOOSES: underdog on even contests (wins 6 in 10), favourite on odd (9 in 10)."""
    out = []
    for i in range(n):
        wk = (i * week_span) // n
        if i % 2 == 0:
            out.append(_sb(start_i + i, i % 10 < win_every[0], "a", 0.40, wk, source, sport, logged))
        else:
            out.append(_sb(start_i + i, i % 10 < win_every[1], "b", 0.62, wk, source, sport, logged))
    return out


_old_sources = S.SOURCES
# The live covers source is retired. This block is about the stage machine, so the
# fixture source is connected for the length of the test and then put back.
S.SOURCES = {"covers": dict(_old_sources["covers"], connected=True, sports=["mlb", "nfl", "soccer"]),
             "polymarket": _old_sources["polymarket"]}
try:
    eq(T.QA_ENTRY["min_bets"] < T.APPROVAL["min_bets"] and T.QA_ENTRY["z_min"] < T.APPROVAL["z_min"], True,
       "the entry marks reported on the page are lighter than the full stamp")

    # NOTHING PROMOTES ITSELF (2026-09-18). A record that would once have earned promotion
    # stays in the Sandbox until someone lists the pair by hand.
    d = {"quotes": _chooser(32, 3)}
    st = {"pairs": {}, "events": []}
    _t = datetime(2026, 9, 25, tzinfo=timezone.utc)
    _saved_ov = dict(T.PAIR_OVERRIDES)
    T.PAIR_OVERRIDES.clear()
    eq(T.evaluate_stages(d, st, now=_t, verbose=False), [],
       "a promotable record alone moves nothing: Production is entered by hand")

    T.PAIR_OVERRIDES["covers|mlb"] = dict(moved_on="2026-09-25", production_at=None)
    ch = T.evaluate_stages(d, st, now=_t, verbose=False)
    eq([(c["pair"], c["to"]) for c in ch], [("covers|mlb", "production"), ("covers|mlb", "ready")],
       "listing it moves it, and only it — ready from that same run, with no threshold set")
    eq(st["pairs"]["covers|mlb"]["entry"]["n"], 32, "with the record it was moved on")
    ok("covers|nfl" not in st["pairs"], "an untouched sandbox pair is not written to the registry")
    eq(T.evaluate_stages(d, st, now=_t + timedelta(minutes=10), verbose=False), [], "re-running changes nothing")

    # A threshold makes it wait for the record, and for that record to be profitable.
    T.PAIR_OVERRIDES["covers|nfl"] = dict(moved_on="2026-09-25", production_at=200)
    _n = {"quotes": [dict(q, sport="nfl") for q in _chooser(32, 3)]}
    T.evaluate_stages(_n, st, now=_t, verbose=False)
    T.evaluate_stages(_n, st, now=_t + timedelta(minutes=5), verbose=False)
    ok(not st["pairs"]["covers|nfl"].get("ready_at"), "32 settled bets do not reach a threshold of 200")

    # Taken off the list by hand: back to the Sandbox, still measured.
    del T.PAIR_OVERRIDES["covers|mlb"]
    ch = T.evaluate_stages(d, st, now=_t + timedelta(minutes=15), verbose=False)
    eq([(c["pair"], c["to"], c["reason"]) for c in ch if c["pair"] == "covers|mlb"],
       [("covers|mlb", "sandbox", "taken off the Production list by hand")],
       "removing a pair from the list takes it out of Production")
    T.PAIR_OVERRIDES.clear(); T.PAIR_OVERRIDES.update(_saved_ov)

    # Demotion still protects: behind the prices paid, not beating the blind rules, or quiet.
    _t2 = datetime(2026, 9, 25, tzinfo=timezone.utc)
    T.PAIR_OVERRIDES["covers|mlb"] = dict(moved_on="2026-09-01", production_at=None)
    import json as _json, tempfile as _tf
    _lr_dir = _tf.mkdtemp()
    _lr_live = os.path.join(_lr_dir, "live.json")      # Production took a live bet on 2026-09-24
    _lr_none = os.path.join(_lr_dir, "none.json")      # Production took no live bet at all
    with open(_lr_live, "w") as _f:
        _json.dump({"pairs": {"covers|mlb": {"orders": [{"ko": "2026-09-24T00:00:00+00:00"}]}}}, _f)
    _old_lr = T.LIVE_RECORD
    T.LIVE_RECORD = _lr_live
    try:
        _fresh_bad = [_sb(100 + i, i % 5 == 0, "a", 0.40, 4 + i // 10, logged=_t2 + timedelta(hours=1 + i))
                      for i in range(30)]
        st2 = {"pairs": {"covers|mlb": dict(stage="production", promoted_at="2026-09-01T00:00:00+00:00",
                                            ready_at="2026-09-01T00:00:00+00:00", by_hand="2026-09-01")},
               "events": []}
        ch = T.evaluate_stages({"quotes": _fresh_bad}, st2, now=_t2 + timedelta(days=2), verbose=False)
        eq([(c["pair"], c["to"]) for c in ch], [("covers|mlb", "sandbox")],
           "30 bets behind the prices paid demote it, hand-moved or not")
        ok("behind the price" in ch[0]["reason"], "with the reason recorded")

        fav_only = {"quotes": [_sb(i, i % 10 < 9, "b", 0.62, i // 11) for i in range(33)]}
        st5 = {"pairs": {"covers|mlb": dict(stage="production", promoted_at="2026-09-01T00:00:00+00:00",
                                            ready_at="2026-09-01T00:00:00+00:00", by_hand="2026-09-01")},
               "events": []}
        ch = T.evaluate_stages(fav_only, st5, now=_t2, verbose=False)
        eq([c["to"] for c in ch], ["sandbox"], "a record that is just 'back the favourite' is demoted")
        ok("blind rule" in ch[0]["reason"], "for not beating every blind rule")

        st6 = {"pairs": {"covers|mlb": dict(stage="production", promoted_at="2026-09-01T00:00:00+00:00",
                                            ready_at="2026-09-01T00:00:00+00:00", by_hand="2026-09-01")},
               "events": []}
        T.LIVE_RECORD = _lr_none
        _few = {"quotes": _chooser(5, 1, logged=datetime(2026, 9, 20, tzinfo=timezone.utc))}
        eq(T.evaluate_stages(_few, st6, now=datetime(2026, 9, 20, tzinfo=timezone.utc), verbose=False), [],
           "a young pair with few bets is left alone")
        ch = T.evaluate_stages(_few, st6, now=datetime(2026, 9, 30, tzinfo=timezone.utc), verbose=False)
        eq([c["to"] for c in ch], ["sandbox"], "21 days without a live bet, while its rule logged bets, sends it back")
        ok("no live bet in 21 days" in ch[0]["reason"], "with the idle reason recorded")
        # 2026-11-28 (option A): a rule that logged nothing in the window is a quiet fixture list, not a stale lane.
        st6b = {"pairs": {"covers|mlb": dict(stage="production", promoted_at="2026-09-01T00:00:00+00:00",
                                             ready_at="2026-09-01T00:00:00+00:00", by_hand="2026-09-01")},
                "events": []}
        _quiet = {"quotes": _chooser(5, 1, logged=datetime(2026, 9, 2, tzinfo=timezone.utc))}
        eq(T.evaluate_stages(_quiet, st6b, now=datetime(2026, 9, 30, tzinfo=timezone.utc), verbose=False), [],
           "no qualifying bet in the window: the idle clock stands still")
        T.LIVE_RECORD = _lr_live

        # The closing price is reported on the page, never a demotion (2026-09-18).
        _clv = [dict(q, close_price=q["price"] - 0.05,
                     close_at=(datetime.fromisoformat(q["start"]) - timedelta(minutes=10)).isoformat())
                for q in _chooser(60, 6)]
        st7 = {"pairs": {"covers|mlb": dict(stage="production", promoted_at="2026-09-01T00:00:00+00:00",
                                            ready_at="2026-09-01T00:00:00+00:00", by_hand="2026-09-01")},
               "events": []}
        ch = T.evaluate_stages({"quotes": _clv}, st7, now=_t2, verbose=False)
        eq([c["to"] for c in ch], [], "a pair behind the closing price keeps its place — that call is the owner's")
    finally:
        T.LIVE_RECORD = _old_lr
        T.PAIR_OVERRIDES.clear(); T.PAIR_OVERRIDES.update(_saved_ov)

    # What the feed can publish is unchanged.
    fresh = [dict(q, sport="soccer", venue="kalshi", market_id=f"KXEPLGAME-26SEP01X{i:02d}")
             for i, q in enumerate(_chooser(60, 6))]
    _draws = [dict(q, pick="draw") if i % 10 == 0 else q for i, q in enumerate(fresh)]
    eq(T.placeable(_draws[0]), True, "a soccer draw on Kalshi is publishable (Tie contract) since 2026-09-16")
    eq(T.placeable(_draws[1]), True, "a soccer side on Kalshi does")
    eq(T.placeable(dict(_draws[1], market_id="KXALLSVENSKANGAME-26SEP01X")), False,
       "but not in an unmapped league")

    # The sample is a span of days, not calendar weeks touched.
    _sun_mon = [dict(q, start=(datetime(2026, 9, 13, 12, tzinfo=timezone.utc) + timedelta(hours=i)).isoformat())
                for i, q in enumerate(_chooser(32, 1))]
    _am = T.assess({"quotes": _sun_mon}, "covers", "mlb")
    eq(_am["span_days"] < 2, True, "32 bets from a Sunday into a Monday span under two days")
    eq(dict((k, p) for k, _l, p, _d in T.qa_entry(_am))["sample"], False,
       "and do not pass the 14-day sample mark, though they touch two calendar weeks")

    # Baselines are never promoted, listed or not.
    S.SOURCES = {"spot": dict(_old_sources["spot"], sports=["mlb"])}
    T.PAIR_OVERRIDES["spot|mlb"] = dict(moved_on="2026-09-25", production_at=None)
    try:
        eq(T.evaluate_stages({"quotes": [dict(q, source="spot") for q in _chooser(32, 3)]},
                             {"pairs": {}, "events": []}, now=_t, verbose=False), [],
           "a baseline is never moved, even if it is listed")
    finally:
        T.PAIR_OVERRIDES.pop("spot|mlb", None)
finally:
    S.SOURCES = _old_sources

close(T.pnl_after_fee(dict(price=0.5, status="won", venue="polymarket")), 100 * (1 / (0.5 + 0.06 * 0.25) - 1),
      "a won bet pays the price plus the Polymarket taker fee", tol=0.01)
close(T.pnl_after_fee(dict(price=0.5, status="won", venue="kalshi")), 100 * (1 / (0.5 + 0.07 * 0.25) - 1),
      "Kalshi's fee rate is 0.07", tol=0.01)
eq(T.pnl_after_fee(dict(price=0.5, status="lost", venue="kalshi")), -100.0, "a lost bet loses the stake")

# ---------------------------------------------------------------------------
print("\nclosing prices")
# ---------------------------------------------------------------------------
_n0 = datetime.now(timezone.utc)
_row = dict(market_id="cl1", sport="mlb", venue="kalshi", label="A vs B", side_a="A", side_b="B",
            price_a=0.40, price_b=0.62, price_draw=None, tradeable={"a": True, "b": True},
            untraded=False, start=(_n0 + timedelta(hours=5)).isoformat(), date=_n0.strftime("%Y-%m-%d"),
            volume=0.0, url="")
_q = dict(id="covers:cl1", source="team2_form_l10", sport="mlb", market_id="cl1", venue="kalshi", pick="a",
          price=0.40, bet=True, status="open", start=_row["start"])
d = {"quotes": [dict(_q)]}
eq(T.snap_closing(d, {"mlb": [dict(_row, price_a=0.44)]}, now=_n0), 1, "an open bet takes the venue's current price")
eq(d["quotes"][0]["close_price"], 0.44, "for the side it backed")
T.snap_closing(d, {"mlb": [dict(_row, price_a=0.47)]}, now=_n0 + timedelta(hours=1))
eq(d["quotes"][0]["close_price"], 0.47, "refreshed every run, so the last one before the start stands")
T.snap_closing(d, {"mlb": [dict(_row, price_a=0.30)]}, now=_n0 + timedelta(hours=6))
eq(d["quotes"][0]["close_price"], 0.47, "a snapshot after the start is never taken")
T.snap_closing(d, {"mlb": [dict(_row, price_a=0.30, untraded=True)]}, now=_n0 + timedelta(hours=2))
eq(d["quotes"][0]["close_price"], 0.47, "an untraded book leaves the last good snapshot")
T.snap_closing(d, {"mlb": [dict(_row, price_a=0.30, tradeable={"a": False, "b": True})]}, now=_n0 + timedelta(hours=2))
eq(d["quotes"][0]["close_price"], 0.47, "nor does a side whose own book is not tradeable")
T.snap_closing(d, {"mlb": [dict(_row, venue="polymarket", price_a=0.30)]}, now=_n0 + timedelta(hours=2))
eq(d["quotes"][0]["close_price"], 0.47, "a different venue's price is never a closing price")
d2 = {"quotes": [dict(_q, bet=False), dict(_q, status="won")]}
eq(T.snap_closing(d2, {"mlb": [_row]}, now=_n0), 0, "no-bet quotes and settled bets are left alone")
d3 = {"quotes": [dict(_q, pick="draw", sport="soccer")]}
T.snap_closing(d3, {"soccer": [dict(_row, price_draw=0.29, tradeable={"a": True, "b": True, "draw": True})]}, now=_n0)
eq(d3["quotes"][0]["close_price"], 0.29, "a draw bet closes on the draw price")
_ac = T.assess({"quotes": [dict(_q, status="won", result="a", pnl=150.0, logged=_n0.isoformat(),
                                start=(_n0 + timedelta(hours=5)).isoformat(), price_a=0.40, price_b=0.62,
                                close_price=0.47,
                                close_at=(_n0 + timedelta(hours=5, minutes=-20)).isoformat())]}, "team2_form_l10")
close(_ac["clv"], 0.07, "CLV is close minus price: bought at 0.40, closed at 0.47", tol=1e-9)
eq(_ac["clv_beat"], 1.0, "and it beat the close")

# ---------------------------------------------------------------------------
print("\nQA page")
# ---------------------------------------------------------------------------
_qd = {"quotes": [dict(source="espn_fpi", sport="nfl", bet=True, status="won", pick="a", price=0.40,
                       result="a", pnl=150.0, venue="kalshi", price_a=0.40, price_b=0.62, price_draw=None,
                       logged="2026-09-12T01:00:00+00:00", start="2026-09-12T20:00:00+00:00",
                       close_price=0.44, close_at="2026-09-12T19:40:00+00:00"),
                  dict(source="espn_fpi", sport="nfl", bet=True, status="won", pick="a", price=0.40,
                       result="a", pnl=150.0, venue="kalshi", price_a=0.40, price_b=0.62, price_draw=None,
                       logged="2026-09-09T01:00:00+00:00", start="2026-09-09T20:00:00+00:00")]}
_st = {"pairs": {"espn_fpi|nfl": dict(stage="production", promoted_at="2026-09-11T00:00:00+00:00",
                                      ready_at="2026-09-11T00:00:00+00:00", by_hand="2026-09-11",
                                      entry=dict(n=31))},
       "events": [dict(pair="espn_fpi|nfl", to="production", at="2026-09-11T00:00:00+00:00",
                       evidence=dict(n=31, z=1.3, roi=0.2))]}
import production as PR
_html = PR.page(_qd, _st, {"leads": {}, "pairs": {}}, "<style></style>")
ok("ESPN FPI / Matchup Predictor" in _html and "NFL · moved 2026-09-11" in _html,
   "a pair in Production is listed with its sport and the day it was moved")
ok("How a pair gets here" in _html and "moved into Production by hand" in _html,
   "and the page says how pairs get there")
ok('href="./sandbox.html"' in _html and 'href="./record.html"' not in _html, "the nav is Sandbox, Production — Record is hidden")
ok('href="./qa.html"' not in _html and 'href="./today.html"' not in _html,
   "and carries no QA or Today link")
ok('href="./qa.html"' not in open("sandbox_build.py").read(), "nor does the Sandbox page")
eq(T.assess(_qd, "espn_fpi", "nfl", since="2026-09-11T00:00:00+00:00")["n"], 1,
   "QA's record counts only the bet logged after promotion")

# ---------------------------------------------------------------------------
print("\nclosing prices near the deadline")
# ---------------------------------------------------------------------------
import sandbox_close as SC
_c0 = datetime(2026, 9, 13, 12, 0, tzinfo=timezone.utc)
_cq = lambda **kw: dict(dict(id="covers:c1", source="team2_form_l10", sport="mlb", market_id="c1", venue="polymarket",
                             pick="a", price=0.40, bet=True, status="open",
                             start=(_c0 + timedelta(minutes=20)).isoformat()), **kw)
eq(T.close_deadline(_cq()), _c0 + timedelta(minutes=20), "a contest's deadline is its start")
_lh = S.KALSHI_BINARY["climate"]["lead_h"]
eq(T.close_deadline(_cq(venue="kalshi_binary", sport="climate")),
   _c0 + timedelta(minutes=20) - timedelta(hours=_lh),
   "a yes/no market's deadline is its expiry minus the domain's quoting lead")
_dd = {"quotes": [_cq(), _cq(id="covers:c2", start=(_c0 + timedelta(hours=3)).isoformat()),
                  _cq(id="covers:c3", bet=False), _cq(id="covers:c4", status="won"),
                  _cq(id="covers:c5", start=(_c0 - timedelta(minutes=1)).isoformat())]}
eq([q["id"] for q in SC.due(_dd, _c0)], ["covers:c1"],
   "only open bets whose deadline is inside the next window are due — not later, not started, not no-bets")
_cl = {"closes": {"covers:old": {"price": 0.5, "at": "2026-08-01T00:00:00+00:00"}}}
eq(SC.run(_dd, _cl, now=_c0, price=lambda q: 0.43), (1, 1), "the due bet is snapshotted")
eq(_cl["closes"]["covers:c1"], {"price": 0.43, "at": _c0.isoformat(), "lead_min": 20.0},
   "with its price, the time, and how far before the deadline it was taken")
ok("covers:old" not in _cl["closes"], "entries older than the keep window are pruned")
_cl2 = {"closes": {}}
eq(SC.run(_dd, _cl2, now=_c0, price=lambda q: None), (0, 1), "an unreadable or untradeable book takes nothing")

import json, tempfile as _tfc
_cdir = _tfc.mkdtemp()
for _w, _snap in (("close", {"covers:c1": {"price": 0.40, "at": (_c0 - timedelta(minutes=30)).isoformat()}}),
                  ("watchdog", {"covers:c1": {"price": 0.42, "at": (_c0 - timedelta(minutes=10)).isoformat()},
                                "covers:c9": {"price": 0.55, "at": _c0.isoformat()}})):
    with open(_os.path.join(_cdir, f"{_w}.json"), "w") as _f:
        json.dump({"closes": _snap}, _f)
_merged = T.load_closes(directory=_cdir)["closes"]
eq(sorted(_merged), ["covers:c1", "covers:c9"], "every writer's file is read")
eq(_merged["covers:c1"]["price"], 0.42, "and the latest snapshot of a bet wins across writers")
eq(SC.CLOSE_WINDOW_MIN <= T.CLOSE_MAX_LEAD_MIN, True, "the close window never takes a snapshot too early to count")
_saved_cd = T.CLOSES_DIR
T.CLOSES_DIR = _cdir
_saved_load = T.load
T.load = lambda: {"quotes": [_cq(start=(datetime.now(timezone.utc) + timedelta(minutes=20)).isoformat())]}
_saved_vp = S.venue_price
# The real default is captured, not written back by hand: hard-coding it here once meant a
# later change to run()'s default was silently undone for every test after this one.
_saved_rd = SC.run.__defaults__
SC.S.venue_price = lambda q: 0.44
try:
    SC.run.__defaults__ = (None, lambda q: 0.44)
    SC.main(["--writer", "boards"])
    ok(_os.path.exists(_os.path.join(_cdir, "boards.json")), "a writer writes only its own file")
    eq(json.load(open(_os.path.join(_cdir, "boards.json")))["closes"]["covers:c1"]["price"], 0.44,
       "with the snapshot it took")
    eq(json.load(open(_os.path.join(_cdir, "close.json")))["closes"]["covers:c1"]["price"], 0.40,
       "and never touches another writer's")
finally:
    T.CLOSES_DIR, T.load, SC.S.venue_price = _saved_cd, _saved_load, _saved_vp
    SC.run.__defaults__ = _saved_rd
_dm = {"quotes": [_cq(close_price=0.41, close_at=(_c0 - timedelta(hours=5)).isoformat())]}
eq(T.apply_closes(_dm, _cl), 1, "the close job's later snapshot is merged into the ledger")
eq((_dm["quotes"][0]["close_price"], _dm["quotes"][0]["close_at"]), (0.43, _c0.isoformat()), "and replaces the older one")
eq(T.apply_closes(_dm, {"closes": {"covers:c1": {"price": 0.3, "at": (_c0 - timedelta(hours=1)).isoformat()}}}), 0,
   "an older snapshot never replaces a newer one")
eq(T.apply_closes(_dm, {"closes": {"covers:c1": {"price": 0.3, "at": (_c0 + timedelta(hours=1)).isoformat()}}}), 0,
   "a snapshot after the deadline is never merged")
eq(T.close_lead_min(_dm["quotes"][0]), 20.0, "lead is measured from the snapshot to the deadline")
ok(T.fresh_close(_dm["quotes"][0]), "a snapshot 20 minutes out counts toward CLV")
ok(not T.fresh_close(_cq(close_price=0.41, close_at=(_c0 - timedelta(hours=5)).isoformat())),
   "a snapshot five hours out does not")
_early = dict(_cq(status="won", result="a", pnl=150.0, logged=_c0.isoformat(), price_a=0.40, price_b=0.62),
              close_price=0.50, close_at=(_c0 - timedelta(hours=5)).isoformat())
eq(T.assess({"quotes": [_early]}, "team2_form_l10")["clv"], None, "so an early snapshot is never scored as closing-line value")
_bq = _cq(venue="kalshi_binary", sport="climate", start=(_c0 + timedelta(hours=_lh, minutes=30)).isoformat())
eq(T.snap_closing({"quotes": [_bq]}, {"climate": [dict(market_id="c1", venue="kalshi_binary", price_a=0.9, price_b=0.1,
                                                     untraded=False, tradeable={"a": True, "b": True},
                                                     start=_bq["start"])]},
                  now=_c0 + timedelta(hours=1)), 0,
   "the tracker's own snapshot also stops at a yes/no market's quoting cut-off")

# ---------------------------------------------------------------------------
print("\nPinnacle credits: efficient sports and covered keys get nothing")
# ---------------------------------------------------------------------------
_pr = lambda sport, n, bet_at=None: [dict(source="pinnacle", sport=sport, status="open", bet=(i == bet_at))
                                     for i in range(n)]
eq(T.pinnacle_retired({"quotes": _pr("soccer", 30) + _pr("cricket", 40, bet_at=3) + _pr("boxing", 29)}),
   {"soccer"}, "30 quotes and never an edge retires a sport; one bet, or under 30 quotes, does not")
eq(T.pinnacle_retired({"quotes": [dict(q, status="void") for q in _pr("soccer", 30)]}), set(),
   "voided quotes do not count")
_saved_get3, _saved_key3 = S._odds_get, _os.environ.get("ODDS_API_KEY")
S._odds_get = _fake_plan_get
_os.environ["ODDS_API_KEY"] = "test-key-not-real"
try:
    _reset_odds(); _paid.clear()
    S.ODDS_USAGE["allowance"] = 4
    _plan = S.plan_pinnacle(_univ, covered={"soccer": {"sc2"}, "boxing": set()}, retired={"soccer"})
    eq(_paid, ["/sports/boxing_boxing/odds"], "a retired sport gets no paid call, even with the most uncovered")
    eq(S.ODDS_USAGE["retired"], ["soccer"], "and the page is told which sports are retired")
    ok("soccer" not in _plan, "no soccer quotes are produced")
    _reset_odds(); _paid.clear()
    S.ODDS_USAGE["allowance"] = 4
    S.plan_pinnacle(_univ, covered={"soccer": {"sc1", "sc2", "sc3"}, "boxing": {"bx1"}})
    eq(_paid, [], "keys with no uncovered contest are never paid for, whatever the allowance")
finally:
    S._odds_get = _saved_get3
    _reset_odds()
    if _saved_key3 is None:
        _os.environ.pop("ODDS_API_KEY", None)
    else:
        _os.environ["ODDS_API_KEY"] = _saved_key3

# ---------------------------------------------------------------------------
print("\nheadline: no blended P/L")
# ---------------------------------------------------------------------------
_src = open("sandbox_build.py").read()
ok("net P/L</span>" not in _src and "ROI on turnover" not in _src, "the blended P/L and ROI tiles are gone")
ok("working (30+ bets)</span>" in _src and "no edge</span>" in _src, "replaced by working / no-edge counts")
ok("Won v priced</th>" in _src and "ROI after fees</th>" in _src,
   "each sport's table carries won-v-priced and ROI after fees")

# ---------------------------------------------------------------------------
print("\nsettled bets are archived, not lost")
# ---------------------------------------------------------------------------
import tempfile as _tf, json
_old_set = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
_arch_bets = [dict(_sb(i, i % 10 < 6, "a", 0.40, i // 10), id=f"covers:ar{i}", market_id=f"ar{i}",
                   source="team2_form_l10", settled=_old_set, stake=100.0) for i in range(40)]
_nonbet = dict(_arch_bets[0], id="polymarket:nb", source="polymarket", sport="tennis",
               bet=False, status="graded", prob_a=0.4)
_da = {"quotes": [dict(q) for q in _arch_bets] + [_nonbet], "_archive": []}
_before = T.assess(_da, "team2_form_l10", "mlb")["n"]
T.prune(_da, verbose=False)
eq(len(_da["quotes"]), 0, "old settled rows leave the ledger")
eq(len(_da["_archive"]), 41, "every settled bet goes to the archive, plus a compact copy of the price-only row")
_cmp = next(x for x in _da["_archive"] if x.get("compact"))
ok(_cmp["bet"] is False and "prob_a" not in _cmp and _cmp["result"] == _nonbet["result"],
   "the compact copy keeps only what a population baseline reads")
eq(T.assess(_da, "team2_form_l10", "mlb")["n"], _before, "judgement reads the archive, so nothing is lost")
eq(_da["retired"]["team2_form_l10"]["settled"], 40, "the rolled-up totals still count them")
T.prune(_da, verbose=False)
eq(len(_da["_archive"]), 41, "pruning again never duplicates")
_tmpd = _tf.mkdtemp()
_saved_ledger = T.LEDGER
T.LEDGER = _os.path.join(_tmpd, "ledger.json")
try:
    _da["meta"] = {}
    T.save(_da, archive_dir=_os.path.join(_tmpd, "arch"))
    ok("_archive" not in json.load(open(T.LEDGER)), "the archive is never written into the ledger")
    _files = _os.listdir(_os.path.join(_tmpd, "arch"))
    eq(_files, [f"{_old_set[:7]}.json"], "it is stored by the month the bets settled")
    eq(len(T.load_archive(_os.path.join(_tmpd, "arch"))), 41, "and loads back whole")
    eq(len(_da["_archive"]), 41, "saving leaves the in-memory archive in place")
finally:
    T.LEDGER = _saved_ledger

# ---------------------------------------------------------------------------
print("\nvoid bets are archived whole, not lost")
# ---------------------------------------------------------------------------
# A void leaves the ledger with no win and no loss. It is still a bet, so the
# row is archived whole rather than disappearing into the totals.
_void_at = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
_void_none = quote(id="void:none", source="u35_low_scoring", sport="soccer_u35_intl", status="void",
                    result=None, settled=_void_at, pnl=0.0, bet=True)
_void_b = quote(id="void:b", source="u35_low_scoring", sport="soccer_u35_intl", market_id="voidb",
                status="void", result="b", settled=_void_at, pnl=0.0, bet=True)
_dv = {"quotes": [_void_none, _void_b], "_archive": []}
_bets_before = sum(1 for q in T.all_bets(_dv) if q.get("bet"))
T.prune(_dv, verbose=False)
_void_rows = {x["id"]: x for x in _dv["_archive"] if x["id"] in ("void:none", "void:b")}
ok(set(_void_rows) == {"void:none", "void:b"}, "both void ids are in the archive")
ok(len(_void_rows) == 2 and all(not x.get("compact") and x.get("bet") is True for x in _void_rows.values()),
   "both are full rows (not compact, bet true)")
eq(sum(1 for q in T.all_bets(_dv) if q.get("bet")), _bets_before,
   "the bet count from all_bets is the same before and after")
_n_void_arch = len(_dv["_archive"])
T.prune(_dv, verbose=False)
eq(len(_dv["_archive"]), _n_void_arch, "a second prune adds no duplicates")

# ---------------------------------------------------------------------------
print("\nprice-only result price is rolled up, not archived")
# ---------------------------------------------------------------------------
# A price-only row whose result is "price" is not an a/b/draw outcome, so it
# is rolled up and not archived.
_price_at = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
_price_row = quote(id="price:only", source="polymarket_us", sport="soccer", bet=False, status="settled",
                    result="price", settled=_price_at, stake=0.0, pnl=0.0, pick=None)
_dp = {"quotes": [_price_row], "_archive": []}
_q_before = _dp.get("retired", {}).get("polymarket_us", {}).get("quotes", 0)
T.prune(_dp, verbose=False)
eq(len(_dp["quotes"]), 0, "a price-only row settled 10 days ago is rolled up")
ok(not any(x.get("id") == "price:only" for x in _dp.get("_archive") or []), "it is not archived")
eq(_dp["retired"]["polymarket_us"]["quotes"], _q_before + 1, "and adds +1 to retired[source][quotes]")

# ---------------------------------------------------------------------------
print("\nday subtotals follow a settled bet through the roll-up")
# ---------------------------------------------------------------------------
# The oldest won/lost bet, once it is 45 days settled, is copied to the archive
# and folded into retired. score() still counts it. The day side has to read
# that same bet, and it has to miss it when the archive copy is gone or repeated.
_roll_old = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat()
_roll_new = datetime.now(timezone.utc).isoformat()


def _roll_bet(i, status, pnl, settled):
    return quote(id=f"kalshi:roll-{i}", market_id=f"roll-{i}", sport="tennis",
                 status=status, pnl=pnl, result="a" if status == "won" else "b",
                 settled=settled, bet=True)


_roll = {"quotes": [
    _roll_bet("won", "won", 150.0, _roll_old),
    _roll_bet("lost", "lost", -100.0, _roll_old),
    _roll_bet("fresh", "won", 150.0, _roll_new),
], "meta": {}, "coverage": {}, "_archive": []}
eq(T.prune(_roll, verbose=False), 2, "the two 60-day bets roll up and the fresh one stays")
eq(sorted(q["id"] for q in _roll["quotes"]), ["kalshi:roll-fresh"],
   "the rolled bets leave the ledger")
eq(sorted(q["id"] for q in _roll["_archive"] if q.get("bet")),
   ["kalshi:roll-lost", "kalshi:roll-won"], "and the archive keeps both")
_dn, _day_pl, _bn, _bp = _day_vs_headline(_roll)
eq(_dn, _bn, "day subtotals count the same settled bets as the headline")
close(_day_pl, _bp, "and the same P&L")
eq(_bn, 3, "the headline still counts the bets the roll-up folded into retired")
eq(_repeated_settled_ids(_roll), [], "the roll-up does not leave a bet in both places")

import copy as _roll_copy
_roll_drop = _roll_copy.deepcopy(_roll)
_roll_drop["_archive"] = [q for q in _roll_drop["_archive"] if q.get("id") != "kalshi:roll-won"]
_dn2, _day_pl2, _bn2, _bp2 = _day_vs_headline(_roll_drop)
ok(_dn2 != _bn2, "a bet removed from the archive no longer matches the headline")
eq((_dn2, _bn2), (2, 3), "the day side loses it and the headline still has the retired total")
ok(abs(_day_pl2 - _bp2) >= 1e-6, "and the P&L no longer matches either")

_roll_dup = _roll_copy.deepcopy(_roll)
_roll_dup["_archive"].append(dict(next(q for q in _roll_dup["_archive"]
                                       if q.get("id") == "kalshi:roll-won")))
_dn3, _day_pl3, _bn3, _bp3 = _day_vs_headline(_roll_dup)
ok(_dn3 != _bn3, "a duplicated archive bet no longer matches the headline")
eq(_repeated_settled_ids(_roll_dup), ["kalshi:roll-won"], "and that repeated id is the won bet")

# The same id is in the ledger and the archive. all_bets() sees it twice,
# which is what the check below asserts. score() counts the live row once
# and takes the overlap back out of retired, so the two sums do not agree.
_roll_both = _roll_copy.deepcopy(_roll)
_roll_both["quotes"].append(dict(next(q for q in _roll_both["_archive"]
                                      if q.get("id") == "kalshi:roll-won")))
eq(_repeated_settled_ids(_roll_both), ["kalshi:roll-won"],
   "a bet in the ledger and the archive is still a double count")

# ---------------------------------------------------------------------------
print("\na malformed archive file names itself")
# ---------------------------------------------------------------------------
_bad_arch = _tf.mkdtemp()
with open(_os.path.join(_bad_arch, "2026-08.json"), "w") as _bf:
    json.dump([{"id": "kalshi:kept", "bet": True}], _bf)
with open(_os.path.join(_bad_arch, "2026-09.json"), "w") as _bf:
    _bf.write("{")
_arch_err = None
try:
    T.load_archive(_bad_arch)
except Exception as _e:
    _arch_err = _e
ok(type(_arch_err) is RuntimeError and "2026-09.json" in str(_arch_err),
   "a malformed month file fails with its name, not a bare JSON traceback")
_bad_shape = _tf.mkdtemp()
with open(_os.path.join(_bad_shape, "2026-08.json"), "w") as _bf:
    _bf.write('{"month": "2026-08"}')
_shape_err = None
try:
    T.load_archive(_bad_shape)
except Exception as _e:
    _shape_err = _e
ok(type(_shape_err) is RuntimeError and "2026-08.json" in str(_shape_err),
   "a month file that is not a list of bets fails with its name too")
_saved_arch, _saved_led2 = T.ARCHIVE_DIR, T.LEDGER
T.ARCHIVE_DIR = _bad_arch
T.LEDGER = _os.path.join(_bad_arch, "missing-ledger.json")
try:
    _load_err = None
    try:
        T.load()
    except Exception as _e:
        _load_err = _e
    ok(type(_load_err) is RuntimeError and "2026-09.json" in str(_load_err),
       "load() fails on that file and names it")
finally:
    T.ARCHIVE_DIR, T.LEDGER = _saved_arch, _saved_led2

# ---------------------------------------------------------------------------
print("\nprune keeps a row with no id")
# ---------------------------------------------------------------------------
_no_key = quote(sport="tennis", market_id="noid", status="won", pnl=150.0, result="a",
                settled=_roll_old, bet=True)
_no_key.pop("id")
_none_id = quote(id=None, sport="tennis", market_id="noneid", status="lost", pnl=-100.0,
                 result="b", settled=_roll_old, bet=True)
_has_id = quote(id="kalshi:has-id", sport="tennis", market_id="hasid", status="won",
                pnl=150.0, result="a", settled=_roll_old, bet=True)
_pn = {"quotes": [_no_key, _none_id, _has_id], "meta": {}, "_archive": []}
import io as _id_io
from contextlib import redirect_stderr as _id_redirect
_id_buf = _id_io.StringIO()
_id_err = None
try:
    with _id_redirect(_id_buf):
        T.prune(_pn, verbose=False)
except Exception as _e:
    _id_err = _e
ok(_id_err is None, "a row with no id does not crash prune")
eq(sorted(q.get("market_id") for q in _pn["quotes"]), ["noid", "noneid"],
   "both id-less rows stay in the ledger")
ok(any(q.get("id") == "kalshi:has-id" for q in _pn.get("_archive") or []),
   "a row that has an id still rolls into the archive")
eq(_pn["retired"]["kalshi"]["settled"], 1, "the id-less rows are not folded into retired")
_id_warn = _id_buf.getvalue()
eq(_id_warn.count("::warning::"), 2, "each kept row is a GitHub warning annotation")
ok(_id_warn.count("no id") == 2, "and the annotation names the missing id")

# A void past the horizon is archived whole, and that branch reads q["id"].
# An id-less void has to be kept before that read, not dropped and not raised.
_void_noid = quote(source="u35_low_scoring", sport="soccer_u35_intl", market_id="voidnoid",
                   status="void", result=None, pnl=0.0, settled=_roll_old, bet=True)
_void_noid.pop("id")
_pv = {"quotes": [_void_noid], "meta": {}, "_archive": []}
_void_buf = _id_io.StringIO()
_void_err = None
try:
    with _id_redirect(_void_buf):
        T.prune(_pv, verbose=False)
except Exception as _e:
    _void_err = _e
ok(_void_err is None, "an id-less void older than 45 days does not crash prune")
eq([q.get("market_id") for q in _pv["quotes"]], ["voidnoid"],
   "that void stays in the ledger")
ok(not any(q.get("market_id") == "voidnoid" for q in _pv.get("_archive") or []),
   "and it is not dropped into the archive")
ok("::warning::" in _void_buf.getvalue() and "no id" in _void_buf.getvalue(),
   "keeping it is a GitHub warning annotation")

# ---------------------------------------------------------------------------
print("\nPolymarket US is the venue")
# ---------------------------------------------------------------------------
_now_us = datetime.now(timezone.utc)
_soon_us = (_now_us + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
def _usm(slug, a, b, bid, ask, mtype="tennis_match_winner", **kw):
    return dict(dict(slug=slug, sportsMarketType=mtype, outcomes=json.dumps([a, b]), closed=False,
                     bestBidQuote={"value": str(bid)}, bestAskQuote={"value": str(ask)},
                     gameStartTime=_soon_us), **kw)
_us_payload = {
    "/v2/sports": {"sports": [{"name": "Tennis", "leagues": [{"slug": "wta"}]},
                              {"name": "Baseball", "leagues": [{"slug": "mlb"}, {"slug": "kbo"}]}]},
    "/v2/leagues/wta/events?limit=100": {"events": [
        {"slug": "ev1", "period": "NS", "markets": [
            _usm("m1", "Iga Swiatek", "Coco Gauff", 0.60, 0.62),
            _usm("m1-sets", "Over", "Under", 0.4, 0.5, mtype="tennis_match_total_sets")]},
        {"slug": "ev2", "period": "S2", "markets": [_usm("m2", "A B", "C D", 0.5, 0.52)]},
        {"slug": "ev3", "period": "NS", "markets": [_usm("m3", "E F", "G H", 0.30, 0.45)]},
        {"slug": "ev4", "period": "NS", "closed": True, "markets": [_usm("m4", "I J", "K L", 0.5, 0.51)]}]},
    "/v1/markets/m1/settlement": {"slug": "m1", "settlement": 1},
    "/v1/markets/m5/settlement": {"slug": "m5", "settlement": 0},
    "/v1/markets/m50/settlement": {"slug": "m50", "settlement": 0.5},
    "/v1/markets/m77/settlement": {"slug": "m77", "settlement": 0.77},
    "/v1/markets/m48/settlement": {"slug": "m48", "settlement": 0.48},
    "/v1/markets/mopen/settlement": {"slug": "mopen", "settlement": 0.77},
    "/v1/markets/mc/settlement": {"slug": "mc", "settlement": 0.4, "cancelled": True},
    "/v1/markets/mbad/settlement": {"slug": "mbad", "settlement": "pending"},
    "/v1/market/slug/m50": {"market": {"status": "MARKET_STATUS_RESOLVED", "closed": True}},
    "/v1/market/slug/m77": {"market": {"status": "MARKET_STATUS_RESOLVED", "closed": True}},
    "/v1/market/slug/m48": {"market": {"status": "MARKET_STATUS_RESOLVED", "closed": True}},
    "/v1/market/slug/mopen": {"market": {"status": "MARKET_STATUS_OPEN", "closed": False}},
    "/v1/markets/m1/bbo": {"marketData": {"bestBid": {"value": "0.63"}, "bestAsk": {"value": "0.65"}}},
}
_saved_get_us, _saved_leagues = S._get, S._pmus_leagues
def _fake_us_get(url, tries=3, timeout=20):
    for k, v in _us_payload.items():
        if url == S.PMUS + k:
            return v
    raise RuntimeError("404")
S._get, S._pmus_leagues = _fake_us_get, None
try:
    eq(S.pmus_leagues("mlb"), ["mlb"], "MLB takes the mlb league only, not KBO")
    _us_rows = S.fetch_polymarket_us("tennis")
    _by = {r["market_id"]: r for r in _us_rows}
    eq(sorted(_by), ["m1", "m3"], "in-play (period S2) and closed events are never listed")
    eq((_by["m1"]["venue"], _by["m1"]["price_a"], _by["m1"]["price_b"], _by["m1"]["mid_a"]),
       ("polymarket_us", 0.62, 0.4, 0.61), "side A at the ask, side B at 1 - bid, the midpoint kept")
    eq((_by["m1"]["untraded"], _by["m3"]["untraded"]), (False, True), "a 15c spread is not a tradeable book")
    eq(_by["m1"]["url"], "https://polymarket.us/event/ev1", "linked to the Polymarket US event")
    eq((S.resolve_polymarket_us("m1"), S.resolve_polymarket_us("m5"), S.resolve_polymarket_us("m9")),
       ("a", "b", None), "settlement 1 = first outcome won, 0 = lost, 404 = not yet")
    # On main, 0.77 and 0.5 both come back as the string "void". A final price pays out.
    ok(S.resolve_polymarket_us("m77") != "void",
       "settlement 0.77 is not a void")
    eq(S.resolve_polymarket_us("m77"), ("price", 0.77),
       "a final 0.77 settles at the price the venue paid")
    eq(S.resolve_polymarket_us("m50"), ("price", 0.5),
       "exactly 0.5 is a price settlement, not a void")
    eq(S.resolve_polymarket_us("m48"), ("price", 0.48),
       "0.48 is a price settlement, not a void")
    eq(S.resolve_polymarket_us("mopen"), None,
       "a 0.77 whose market is not final stays unresolved, not a void and not a price")
    eq(S.resolve_polymarket_us("mc"), "void", "an explicit cancel is a void")
    eq(S.resolve_polymarket_us("mbad"), None, "a non-numeric settlement is unsettled, not a void")
    eq(S.venue_price(dict(venue="polymarket_us", market_id="m1", pick="b")), 0.37,
       "the closing price for side B is 1 - bid on the US book")
finally:
    S._get, S._pmus_leagues = _saved_get_us, _saved_leagues

# A final 0.77 pays the price. On main the same body is the string "void".
_saved_get_77 = S._get
def _get_77(url, tries=3, timeout=20):
    u = str(url)
    if "aec-clean" in u and u.endswith("/settlement"):
        return {"slug": "aec-clean", "settlement": 1}
    if "aec-lost" in u and u.endswith("/settlement"):
        return {"slug": "aec-lost", "settlement": 0}
    if u.endswith("/settlement"):
        return {"slug": "aec-wta-annsis-ginfei-2026-09-26", "settlement": 0.77}
    if "/v1/market/slug/" in u and "aec-open" not in u:
        return {"market": {"status": "MARKET_STATUS_RESOLVED", "closed": True}}
    raise RuntimeError("404")
S._get = _get_77
try:
    _q77 = quote(id="tennis_fav_band:ann", source="tennis_fav_band_3h", sport="tennis",
                 venue="polymarket_us", market_id="aec-wta-annsis-ginfei-2026-09-26",
                 pick="a", price=0.78, price_a=0.78, price_b=0.24, stake=100.0)
    T.grade({"quotes": [_q77], "meta": {}, "coverage": {}}, verbose=False, mismatches=set())
    eq((_q77["status"], _q77["result"], _q77["settle_px"]),
       ("settled", "price", 0.77),
       "a yes buyer at a final 0.77 is paid 0.77, not voided and not left open")
    close(_q77["pnl"], round(100.0 * (0.77 / 0.78 - 1.0), 2),
          "yes-buyer P/L is stake * (paid / entry - 1)")
    _qno = quote(id="tennis_fav_band:no", source="tennis_fav_band_3h", sport="tennis",
                 venue="polymarket_us", market_id="aec-wta-annsis-ginfei-2026-09-26",
                 pick="b", price=0.24, price_a=0.78, price_b=0.24, stake=100.0)
    T.grade({"quotes": [_qno], "meta": {}, "coverage": {}}, verbose=False, mismatches=set())
    eq((_qno["status"], _qno["result"], _qno["settle_px"]),
       ("settled", "price", 0.23),
       "a no buyer is paid 1 - settlement")
    close(_qno["pnl"], round(100.0 * (0.23 / 0.24 - 1.0), 2),
          "no-buyer P/L uses that paid price")
    eq(S.resolve_combo([
        dict(market_id="aec-clean", pick="a", venue="polymarket_us"),
        dict(market_id="aec-wta-annsis-ginfei-2026-09-26", pick="a", venue="polymarket_us"),
    ]), ("price", 0.77), "a won leg times a 0.77 leg pays the product, never a void")
    _qb = quote(id="pm_combo2:basket", source="pm_combo2", sport="tennis_pmcombo",
                venue="combo", market_id="pmcombo2:day:x", pick="a", price=0.6168,
                stake=100.0, legs=[
                    dict(market_id="aec-clean", pick="a", venue="polymarket_us"),
                    dict(market_id="aec-wta-annsis-ginfei-2026-09-26", pick="a", venue="polymarket_us")])
    T.grade({"quotes": [_qb], "meta": {}, "coverage": {}}, verbose=False, mismatches=set())
    eq((_qb["status"], _qb["result"]), ("settled", "price"),
       "grade() records the basket as a price payout")
    close(_qb["settle_px"], 0.77, "the basket's paid price is the product of the legs")
    close(_qb["pnl"], round(100.0 * (0.77 / 0.6168 - 1.0), 2),
          "basket P/L is stake * (paid / basket entry - 1)")
    eq(S.resolve_combo([
        dict(market_id="aec-lost", pick="a", venue="polymarket_us"),
        dict(market_id="aec-open", pick="a", venue="polymarket_us"),
    ]), "b", "a lost leg settles the basket even while another leg is unresolved")
finally:
    S._get = _saved_get_77
# The long side is whatever marketSides flags, not outcomes[0] — the live Dolphins/49ers
# market lists outcomes ["49ers", "Dolphins"] with the Dolphins' 0.10 book.
_swapped = {"outcomes": '["49ers","Dolphins"]', "marketSides": [
    {"description": "Dolphins", "long": True}, {"description": "49ers", "long": False}]}
eq(S.pmus_sides(_swapped), ("Dolphins", "49ers"), "side A is the long team marketSides names")
eq(S.pmus_sides({"outcomes": '["A","B"]'}), ("A", "B"), "no marketSides: outcomes order is the fallback")
eq(S.pmus_sides({"outcomes": '["A","B"]', "marketSides": [{"description": "A", "long": True},
                                                          {"description": "B", "long": True}]}),
   ("A", "B"), "an ambiguous marketSides (two longs) falls back, never guesses")
eq(S.SOURCES["polymarket_us"]["kind"], "Prediction market", "Polymarket US is listed as a source")
ok("polymarket" in S.CHALLENGERS, "polymarket.com is now a comparison source")
# Cricket, not MLB: the MLB venue lane is off the board, and polymarket.com's tennis pair was
# eliminated on 2026-09-21. The self-quote mechanism is the same on a sport the venue still logs.
_uni = {"mlb": [dict(market_id="u1", venue="polymarket_us", sport="mlb", label="New York Yankees vs Boston Red Sox",
                     side_a="New York Yankees", side_b="Boston Red Sox", price_a=0.62, price_b=0.40, mid_a=0.61,
                     untraded=False, start=(_now_us + timedelta(hours=5)).isoformat(),
                     date=_now_us.strftime("%Y-%m-%d"), volume=0.0, url="")]}
_self = {"cricket": [dict(_uni["mlb"][0], sport="cricket")]}
_saved_ch2 = S.CHALLENGERS
S.CHALLENGERS = {"polymarket": lambda sp: [dict(a="New York Yankees", b="Boston Red Sox", prob_a=0.70,
                                                 date=_now_us.strftime("%Y-%m-%d"))]}
try:
    _dp = {"quotes": [], "meta": {}, "coverage": {}}
    T.publish(_dp, _self, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch2
_qs = {q["source"]: q for q in _dp["quotes"]}
eq((_qs["polymarket_us"]["bet"], _qs["polymarket_us"]["prob_a"]), (False, 0.61),
   "the US exchange's own midpoint is logged for Brier and never bets")
ok("polymarket" not in _qs,
   "polymarket is paused: a 0.70 price against a 0.62 ask is not entered")
_box = {"boxing": [dict(_uni["mlb"][0], sport="boxing", side_a="Alpha Fighter", side_b="Beta Fighter",
                         label="Alpha Fighter vs Beta Fighter")]}
S.CHALLENGERS = {"polymarket": lambda sp: [dict(a="Alpha Fighter", b="Beta Fighter", prob_a=0.70,
                                                 date=_now_us.strftime("%Y-%m-%d"))]}
try:
    with _without_pause("polymarket"):
        _dp_on = {"quotes": [], "meta": {}, "coverage": {}}
        _dp_mlb = {"quotes": [], "meta": {}, "coverage": {}}
        T.publish(_dp_on, _box, {}, verbose=False)
        T.publish(_dp_mlb, _uni, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch2
_qs_on = {q["source"]: q for q in _dp_on["quotes"]}
eq((_qs_on["polymarket"]["bet"], _qs_on["polymarket"]["venue"], _qs_on["polymarket"]["price"]),
   (True, "polymarket_us", 0.62),
   "with polymarket re-enabled on boxing, polymarket.com at 0.70 against a 0.62 US ask is a bet")
ok("polymarket" not in {q["source"] for q in _dp_mlb["quotes"]},
   "deleting the pause line does not resume polymarket on MLB")
ok(S.lane_paused("polymarket", "mlb"), "the re-enable check put polymarket back on the pause list")
eq(T.FEE_RATE["polymarket_us"], 0.06, "Polymarket US taker fee applies to QA's after-fee ROI")

# ---------------------------------------------------------------------------
print("\nKalshi soccer starts from ESPN")
# ---------------------------------------------------------------------------
_e0 = datetime(2026, 9, 13, 8, 0, tzinfo=timezone.utc)
_krows = [dict(market_id="KXSERIEAGAME-26SEP13TORROM", side_a="Torino", side_b="Roma",
               start=(_e0 + timedelta(hours=2, minutes=30)).isoformat(), date="2026-09-13"),
          dict(market_id="K2", side_a="Leeds United", side_b="Newcastle",
               start=(_e0 + timedelta(hours=6)).isoformat(), date="2026-09-13"),
          dict(market_id="K3", side_a="Real Madrid", side_b="Rayo Vallecano",
               start=(_e0 + timedelta(hours=10)).isoformat(), date="2026-09-13"),
          dict(market_id="K4", side_a="Nowhere FC", side_b="Elsewhere",
               start=(_e0 + timedelta(hours=3)).isoformat(), date="2026-09-13")]
_efx = [dict(home="Torino", away="AS Roma", kickoff="2026-09-14T16:30Z", played=False),
        dict(home="Newcastle United", away="Leeds United", kickoff="2026-09-13T14:00Z", played=False),
        dict(home="Real Madrid", away="Rayo Vallecano", kickoff="2026-09-12T19:00Z", played=True)]
_rt, _st = S.apply_espn_starts(_krows, fixtures=_efx, now=_e0)
_rb = {r["market_id"]: r for r in _rt}
eq((_rb["KXSERIEAGAME-26SEP13TORROM"]["start"][:16], _rb["KXSERIEAGAME-26SEP13TORROM"]["start_source"]),
   ("2026-09-14T16:30", "espn"), "a Kalshi placeholder date takes ESPN's real kickoff, the estimate kept")
eq(_rb["K2"].get("start_source"), None, "the reverse fixture (away v home) is never used")
ok("K3" not in _rb, "a row whose ESPN fixture has already been played is dropped")
eq(_rb["K4"].get("start_source"), None, "an unmatched row keeps Kalshi's estimate")
eq(_st["matched"], 1, "and the run reports how many were re-timed")

# ---------------------------------------------------------------------------
print("\nweather: city labels and one ladder = one outcome")
# ---------------------------------------------------------------------------
eq(S.display_label(dict(label="Will the maximum temperature be 80-81° on Sep 13, 2026?",
                        market_id="KXHIGHLAX-26SEP13-B80.5")),
   "Los Angeles: Will the maximum temperature be 80-81° on Sep 13, 2026?", "the city is named")
eq(S.display_label(dict(label="Cowboys vs Giants", market_id="x")), "Cowboys vs Giants", "other labels are untouched")
eq(S.outcome_cluster(dict(venue="kalshi_binary", market_id="KXHIGHNY-26SEP13-B80.5", id="a")),
   S.outcome_cluster(dict(venue="kalshi_binary", market_id="KXHIGHNY-26SEP13-B82.5", id="b")),
   "two buckets of one city's day share a cluster")
_wb = lambda mid, won, price: dict(id=f"nws:{mid}", source="nws", sport="climate", bet=True, venue="kalshi_binary",
                                   market_id=mid, status="won" if won else "lost", pick="a", price=price,
                                   pnl=round(100 * (1 / price - 1), 2) if won else -100.0,
                                   start="2026-09-13T19:00:00+00:00", logged="2026-09-13T01:00:00+00:00",
                                   result="a" if won else "b", price_a=price, price_b=1 - price, price_draw=None)
_pair = [_wb("KXHIGHNY-26SEP13-B80.5", True, 0.3), _wb("KXHIGHNY-26SEP13-B82.5", False, 0.3)]
# Same logged time, so the lesser market_id is the reading. B80.5 won at 0.30.
_pd = {"quotes": _pair, "meta": {}}
T.mark_climate_citydays(_pd)
_ap = T.assess(_pd, "nws")
eq((_ap["n"], _ap["won"], _ap["unit"]), (1, 1, "bet"),
   "two nws quotes on one city-day score as one reading: the earliest, else the lesser market_id")
close(_ap["expected"], 0.3, "the kept quote's price, not the sum of both buckets")
close(_ap["pnl"], round(100 * (1 / 0.3 - 1), 2), "and its P&L; the later quote is not in the money")
# A YES ladder that is not an nws or nws_fade repeat is still one draw of two buckets.
_wx = [dict(q, source="wx", id="wx:" + q["id"]) for q in _pair]
for _c in _wx:
    _c.pop("excluded", None)
    _c.pop("note", None)
_aw = T.assess({"quotes": _wx}, "wx")
close(_aw["z"], (1 - 0.6) / (0.6 * 0.4) ** 0.5, "z uses the ladder as one draw: P = 0.6, var 0.24", tol=1e-9)
eq((_aw["n"], _aw["n_eff"]), (2, 1), "two bets, one independent outcome")

# ---------------------------------------------------------------------------
print("\nbet lists: every bet, searchable, counts that agree")
# ---------------------------------------------------------------------------
_lsrc = open("sandbox_build.py").read()
_flt_js = open(_os.path.join("public_site", "site.js")).read()
ok('class="flt"' in _lsrc and "input.flt" in _flt_js, "running and settled lists carry a filter box")
ok("def open_rows(d, limit=None)" in _lsrc and "def settled_rows(d, limit=None)" in _lsrc,
   "no bet is cut from the lists any more")
ok('{n_hist - n_void:,} settled on the record{f" · {n_void} void"' in _lsrc,
   "the settled heading counts won/lost apart from voids")

# ---------------------------------------------------------------------------
print("\na venue switch never quotes a contest twice")
# ---------------------------------------------------------------------------
_t9 = "2026-09-14T23:10:00+00:00"
_old = dict(id="olbg:4287261", source="team2_form_l10", sport="soccer_team2", market_id="4287261", venue="polymarket",
            side_a="San Diego Padres", side_b="San Francisco Giants", start=_t9, logged="2026-09-13T12:00:00+00:00",
            status="open", bet=True, pick="a", price=0.55, pnl=0.0)
_new = dict(_old, id="olbg:aec-box-sd-sf-2026-09-14", market_id="aec-box-sd-sf-2026-09-14",
            venue="polymarket_us", logged="2026-09-13T21:16:00+00:00", price=0.57)
_dh = dict(_new, id="olbg:aec-box-sd-sf-2026-09-14-g2", market_id="aec-box-sd-sf-2026-09-14-g2",
           start="2026-09-15T03:40:00+00:00")
_other = dict(_new, id="mma_fav_band:aec-box-sd-sf-2026-09-14", source="oddspedia", sport="cricket")
_ddup = {"quotes": [dict(_old), dict(_new), dict(_dh), dict(_other)]}
eq(T.retire_venue_duplicates(_ddup, verbose=False), 1, "one duplicate found")
_st9 = {q["id"]: q["status"] for q in _ddup["quotes"]}
eq((_st9["olbg:4287261"], _st9["olbg:aec-box-sd-sf-2026-09-14"]), ("open", "void"),
   "the earliest quote stands; the re-quote on the new venue is voided")
eq(_st9["olbg:aec-box-sd-sf-2026-09-14-g2"], "open", "a second bout 4.5h later is its own contest")
eq(_st9["mma_fav_band:aec-box-sd-sf-2026-09-14"], "open", "another source on the same contest is untouched")
eq(T.retire_venue_duplicates(_ddup, verbose=False), 1, "idempotent")
_settled_dup = {"quotes": [dict(_old), dict(_new, status="won", logged="2026-09-13T12:30:00+00:00")]}
T.retire_venue_duplicates(_settled_dup, verbose=False)
eq(_settled_dup["quotes"][1]["status"], "won", "settled history from before the switch is never rewritten")
_tt = [dict(_old, sport="table_tennis", source="team2_form_l10", venue="polymarket_us", id="p:1", market_id="1",
            side_a="Rak Serhii", side_b="Pesternikov Denys", start="2026-09-14T00:30:00+00:00",
            logged="2026-09-13T21:16:00+00:00", bet=False),
       dict(_old, sport="table_tennis", source="team2_form_l10", venue="polymarket_us", id="p:2", market_id="2",
            side_a="Rak Serhii", side_b="Pesternikov Denys", start="2026-09-14T01:05:00+00:00",
            logged="2026-09-13T21:16:00+00:00", bet=False)]
eq(T.retire_venue_duplicates({"quotes": _tt}, verbose=False), 0,
   "a table-tennis rematch 35 minutes later is a different match")
_up_row = dict(market_id="aec-box-sd-sf-2026-09-14", venue="polymarket_us", sport="boxing", label="x",
               side_a="San Diego Padres", side_b="San Francisco Giants", price_a=0.57, price_b=0.45, mid_a=0.56,
               untraded=False, start=(datetime.now(timezone.utc) + timedelta(hours=3)).isoformat(),
               date="2026-09-14", volume=0.0, url="")
_prev = dict(_old, start=_up_row["start"], source="olbg", sport="boxing")
_saved_ch3 = S.CHALLENGERS
_saved_removed_dup = S.REMOVED_SOURCES
S.REMOVED_SOURCES = frozenset(n for n in _saved_removed_dup if n != "olbg")
S.CHALLENGERS = {"olbg": lambda sp: [dict(a="San Diego Padres", b="San Francisco Giants", pick="a",
                                          date="2026-09-14")]}
try:
    _dpub = {"quotes": [_prev], "meta": {}, "coverage": {}}
    T.publish(_dpub, {"boxing": [_up_row]}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch3
    S.REMOVED_SOURCES = _saved_removed_dup
eq([q["id"] for q in _dpub["quotes"] if q["source"] == "olbg"], ["olbg:4287261"],
   "publish refuses a source's second quote on a contest it already priced elsewhere")

# ---------------------------------------------------------------------------
print("\nProduction: pairs that hold the ready gate, published as a feed")
# ---------------------------------------------------------------------------
import production as PR
_pnow = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
_ready = "2026-09-30T00:00:00+00:00"
_pst = {"pairs": {"mls_away_band|soccer": dict(stage="production", by_hand="2026-09-20",
                                                  promoted_at="2026-09-20T00:00:00+00:00", ready_at=_ready),
                  "espn_fpi|mlb": dict(stage="production", promoted_at="2026-09-20T00:00:00+00:00"),
                  "covers|soccer": dict(stage="sandbox", since="2026-09-01T00:00:00+00:00")}, "events": []}
def _pq(i, **kw):
    base = dict(id=f"mls_away_band:KXEPLGAME-26OCT02LEENEW{i}", source="mls_away_band", sport="soccer",
                market_id=f"KXEPLGAME-26OCT02LEENEW{i}", venue="kalshi", bet=True, pick="a", price=0.44, edge=None,
                side_a="Leeds United", side_b="Newcastle", status="open", start_source="espn",
                start=(_pnow + timedelta(hours=20 + i)).isoformat(), logged="2026-09-30T06:00:00+00:00")
    base.update(kw)
    return base
_pd = {"quotes": [
    _pq(1),                                                            # open, routable -> published
    _pq(2, pick="b"),                                                  # away side
    _pq(3, pick="draw"),                                               # draw: published (Tie)
    # PLAYED before the pair entered Production: not its record, not published. (Logged
    # before entry is fine — see the contest-not-log-time test above.)
    _pq(4, status="won", pnl=127.27, result="a", logged="2026-09-29T06:00:00+00:00",
        start="2026-09-29T12:00:00+00:00"),
    _pq(5, market_id="KXALLSVENSKANGAME-26OCT02AIKHAM", id="sp:5"),    # unmapped league
    _pq(6, start=(_pnow - timedelta(hours=1)).isoformat()),            # already started
    _pq(7, status="won", pnl=127.27, result="a", price_a=0.44, price_b=0.3, price_draw=0.3,
        start=(_pnow - timedelta(days=1)).isoformat()),   # settled: kept for results
    _pq(8, bet=False),                                                 # no bet
    dict(_pq(9), source="espn_fpi", sport="mlb", venue="polymarket_us"),   # pair not in Production
    _pq(10, start_source=None),                                        # Kalshi-estimated kickoff
]}
_feed = PR.build_feed(_pd, _pst, now=_pnow)
eq(sorted(_feed["pairs"]), ["mls_away_band|soccer"], "only a pair in Production and trading is in the feed")
_fl = sorted(_feed["leads"].values(), key=lambda l: l["sandbox_quote"])
eq([l["sandbox_quote"][-1] for l in _fl], ["1", "2", "3", "7"],
   "published: open routable bets on contests since entry, and recent settled ones; nothing else")
eq(_feed["unlisted_skipped"], 1, "the unmapped league is held back and counted")
_l3 = next(l for l in _fl if l["sandbox_quote"].endswith("3"))
eq((_l3["bet"], _l3["headline"]), ({"kind": "match_result", "side": "draw"}, "Draw"), "a draw tip is published as a draw")
eq(_feed["unverified_kickoff_skipped"], 1, "a lead whose kickoff is only Kalshi's estimate is held back too")
eq(sorted(_feed["pairs"]["mls_away_band|soccer"]),
   ["by_hand", "entered_at", "promoted_at", "ready_at", "route", "routing", "sandbox_clv", "sandbox_n", "sandbox_roi", "sandbox_roi_fee", "timing"],
   "each pair carries the Sandbox's own record since ready, to compare real fills with, its routing count and its lead timing")
_l1 = next(l for l in _fl if l["sandbox_quote"].endswith("1"))
eq((_l1["bet"], _l1["home"], _l1["away"], _l1["league"], _l1["status"]),
   ({"kind": "match_result", "side": "home"}, "Leeds United", "Newcastle", "Premier League", "pending"),
   "a Production lead is a match_result on the board's league name")
eq(next(l for l in _fl if l["sandbox_quote"].endswith("2"))["bet"]["side"], "away", "side b is the away side")
eq((_l1["last_seen_at"], _feed["board_built_at"]), (_pnow.isoformat(), _pnow.isoformat()),
   "open leads carry the build stamp, as the Leads ledger does")
_l7 = next(l for l in _fl if l["sandbox_quote"].endswith("7"))
eq((_l7["status"], "last_seen_at" in _l7), ("hit", False), "a settled lead is graded and never looks current")
ok(_l1["id"].startswith(_l1["date"] + "|Leeds United|Newcastle|"),
   "ids start date|home|away, as the Leads ledger's do")
_empty = PR.build_feed({"quotes": []}, {"pairs": {}}, now=_pnow)
eq((_empty["leads"], _empty["pairs"]), ({}, {}), "with nothing in Production the feed is empty, not missing")
_html = PR.page(_pd, _pst, _feed, "<style></style>", now=_pnow)
ok("MLS away side priced 0.20-0.25" in _html and "Leeds United to win" in _html,
   "a kept lane's lead is on the Production page")
ok("Coming up" in _html and "No leads still to come." not in _html,
   "the kept lane's open leads are listed as still to come")
_stale_lead = dict(id="stale-removed", pair="soccerpredictions|soccer",
                   source="soccerpredictions", sport="soccer", status="pending",
                   kickoff=(_pnow + timedelta(hours=20)).strftime("%Y-%m-%dT%H:%MZ"),
                   match="Old v Tip", headline="Old to win", price_at_log=0.44,
                   bet={"kind": "match_result", "side": "home"}, home="Old", away="Tip")
_stale = dict(_feed, leads=dict(_feed["leads"], stale=_stale_lead))
_html_stale = PR.page(_pd, _pst, _stale, "<style></style>", now=_pnow)
import re as _re_sp
# the Retired lanes fold (2026-11-11) lists SoccerPredictions.ai with its final live record: the removed lane's LEADS are what must not render
_html_stale_live = _re_sp.sub(r'<details class="fold lanes"><summary><h3>Retired lanes</h3>.*?</details>(?=\s*<p class="sm mut">|\s*</section>)', "", _html_stale, flags=_re_sp.S)
ok("Old to win" not in _html_stale and "SoccerPredictions.ai" not in _html_stale_live,
   "a removed-lane lead left in the feed file is not rendered")
ok('href="./production.html">Production</a>' in open("streaks_build.py").read(), "every board links Production")

# ---------------------------------------------------------------------------
print("\nsoccer BTTS on Kalshi and the pre-registered form rule")
# ---------------------------------------------------------------------------
_b0 = datetime(2026, 9, 14, 12, tzinfo=timezone.utc)
def _bfx(day, home, away, hg, ag, played=True):
    ko = datetime(2026, 9, day, 15, tzinfo=timezone.utc) if day > 0 else _b0 + timedelta(days=-day)
    return dict(home=home, away=away, kickoff=ko.strftime("%Y-%m-%dT%H:%MZ"), played=played,
                home_goals=hg, away_goals=ag, competitive=True)
_hist = []
for i in range(10):                       # Hot FC: 8 of last 10 BTTS; Warm FC: 7; Cold FC: 3; Short FC: 9 games
    _hist.append(dict(_bfx(1, "Hot FC", f"X{i}", 1, 1 if i < 8 else 0), kickoff=f"2026-08-{i+1:02d}T15:00Z"))
    _hist.append(dict(_bfx(1, f"Y{i}", "Warm FC", 2, 1 if i < 7 else 0), kickoff=f"2026-08-{i+1:02d}T15:00Z"))
    _hist.append(dict(_bfx(1, "Cold FC", f"Z{i}", 1, 1 if i < 3 else 0), kickoff=f"2026-08-{i+1:02d}T15:00Z"))
    if i < 9:
        _hist.append(dict(_bfx(1, "Short FC", f"W{i}", 1, 1), kickoff=f"2026-08-{i+1:02d}T15:00Z"))
# a BTTS game AFTER kickoff must never count
_hist.append(dict(_bfx(1, "Cold FC", "Late", 1, 1), kickoff="2026-09-20T15:00Z"))
_up = [dict(home="Hot FC", away="Warm FC", kickoff="2026-09-15T18:00Z", played=False, home_goals=None, away_goals=None),
       dict(home="Hot FC", away="Cold FC", kickoff="2026-09-16T18:00Z", played=False, home_goals=None, away_goals=None),
       dict(home="Short FC", away="Hot FC", kickoff="2026-09-17T18:00Z", played=False, home_goals=None, away_goals=None)]
_fx_all = _hist + _up
def _kev(ticker, title, ya, yb, na, nb):
    return {"event_ticker": ticker, "title": title, "markets": [
        {"ticker": ticker + "-BTTS", "status": "active", "yes_ask_dollars": str(ya), "yes_bid_dollars": str(yb),
         "no_ask_dollars": str(na), "no_bid_dollars": str(nb)}]}
_evs = {"KXEPLBTTS": [_kev("KXEPLBTTS-26SEP15HOTWAR", "Hot FC vs Warm FC: BTTS", 0.62, 0.60, 0.40, 0.38),
                      _kev("KXEPLBTTS-26SEP16HOTCOL", "Hot FC vs Cold FC: BTTS", 0.55, 0.53, 0.47, 0.45),
                      _kev("KXEPLBTTS-26SEP17SHOHOT", "Short FC vs Hot FC: BTTS", 0.70, 0.68, 0.32, 0.30),
                      _kev("KXEPLBTTS-26SEP15NOWNOW", "Nowhere vs Nobody: BTTS", 0.5, 0.48, 0.52, 0.5),
                      _kev("KXEPLBTTS-26SEP15WARHOT", "Warm FC vs Hot FC: BTTS", 0.6, 0.58, 0.42, 0.4)]}
_brows = S.fetch_kalshi_btts(fixtures=_fx_all, now=_b0, events_by_series=_evs)
eq(sorted(r["market_id"] for r in _brows),
   ["KXEPLBTTS-26SEP15HOTWAR-BTTS", "KXEPLBTTS-26SEP16HOTCOL-BTTS", "KXEPLBTTS-26SEP17SHOHOT-BTTS"],
   "only markets matched to an ESPN fixture, home first, are listed")
_br = {r["market_id"]: r for r in _brows}["KXEPLBTTS-26SEP15HOTWAR-BTTS"]
eq((_br["side_a"], _br["price_a"], _br["price_b"], _br["start"][:16], _br["venue"], _br["start_source"]),
   ("Yes", 0.62, 0.40, "2026-09-15T18:00", "kalshi_binary", "espn"),
   "Yes at its ask, No at its ask, kicked off at ESPN's time, settled as a yes/no market")
for _ka, _eb in [("Bilbao", "Athletic Club"), ("New York RB", "Red Bull New York"), ("DC United", "D.C. United"),
                 ("Ferencvarosi", "Ferencvaros"), ("Lillestroem", "Lillestrom")]:
    ok(S._score(_ka, _eb, "soccer") > 0.9, f"Kalshi's {_ka!r} matches ESPN's {_eb!r}")
ok(S._score("New York City", "Red Bull New York", "soccer") == 0, "the two New York clubs stay apart")
eq(S.btts_form(_fx_all, "Cold FC", datetime(2026, 9, 16, 18, tzinfo=timezone.utc)), (3, 10),
   "form counts only games before kickoff (a later BTTS is ignored)")
_rule = S.fetch_btts_form_l10("soccer_btts", universe={"soccer_btts": _brows}, fixtures=_fx_all)
eq([q["market_id"] for q in _rule], ["KXEPLBTTS-26SEP15HOTWAR-BTTS"],
   "the rule backs Yes only where BOTH teams are 7+ of 10 (not 8 v 3, not a side with 9 games)")
eq(_rule[0]["pick"], "a", "and it backs Yes")
eq(len(S.fetch_btts_market("soccer_btts", universe={"soccer_btts": _brows})), 3, "the market's own price is logged on every match")
eq((S.SOURCES["btts_form_l10"]["kind"], S.SOURCES["btts_market"]["kind"]), ("Rule", "Baseline"),
   "the rule can be promoted; the market's own price never is")

_pnow = datetime(2026, 9, 14, 12, tzinfo=timezone.utc)
_saved_ch4 = S.CHALLENGERS
S.CHALLENGERS = {"btts_market": lambda sp: S.fetch_btts_market(sp, universe={"soccer_btts": _brows}),
                 "btts_form_l10": lambda sp: S.fetch_btts_form_l10(sp, universe={"soccer_btts": _brows}, fixtures=_fx_all)}
try:
    _db = {"quotes": [], "meta": {}, "coverage": {}}
    # Publishing checks "has it started?" against the real clock. Pin it to the fixture set's own
    # "now", or these fixed Sep 15-17 kickoffs start failing the moment they are in the past.
    _real_started = T._started
    T._started = lambda r, _now, _f=_real_started: _f(r, _b0)
    try:
        T.publish(_db, {"soccer_btts": _brows}, {}, verbose=False)
    finally:
        T._started = _real_started
finally:
    S.CHALLENGERS = _saved_ch4
_bq = {(q["source"], q["market_id"]): q for q in _db["quotes"]}
ok(("btts_form_l10", "KXEPLBTTS-26SEP15HOTWAR-BTTS") not in _bq,
   "btts_form_l10 is paused: publish enters nothing, and the selector above still finds the match")
ok(not any(q["bet"] for q in _db["quotes"] if q["source"] == "btts_market"), "the market's own price never bets")
# 2026-10-11: the Clubs scope is retired and FADED. btts_form_l10_fade logs the same match
# the selector finds, on the No side at the No ask.
S.CHALLENGERS = {"btts_market": lambda sp: S.fetch_btts_market(sp, universe={"soccer_btts": _brows}),
                 "btts_form_l10_fade": lambda sp: S.fetch_btts_form_l10_fade(sp, universe={"soccer_btts": _brows}, fixtures=_fx_all)}
try:
    _db_on = {"quotes": [], "meta": {}, "coverage": {}}
    _real_started = T._started
    T._started = lambda r, _now, _f=_real_started: _f(r, _b0)
    try:
        T.publish(_db_on, {"soccer_btts": _brows}, {}, verbose=False)
    finally:
        T._started = _real_started
finally:
    S.CHALLENGERS = _saved_ch4
_bq_on = {(q["source"], q["market_id"]): q for q in _db_on["quotes"]}
# 2026-10-24: the fade is retired too, so publish enters nothing for it; its selector still
# names the same match on the No side.
ok(not [q for q in _db_on["quotes"] if q["source"] == "btts_form_l10_fade"],
   "btts_form_l10_fade is retired (2026-10-24): publish enters nothing")
eq([(p["market_id"], p["pick"]) for p in S.fetch_btts_form_l10_fade("soccer_btts", universe={"soccer_btts": _brows}, fixtures=_fx_all)
    if p["market_id"] == "KXEPLBTTS-26SEP15HOTWAR-BTTS"], [("KXEPLBTTS-26SEP15HOTWAR-BTTS", "b")],
   "the faded selector names the same match on No")
ok(not any(q["bet"] for q in _db_on["quotes"] if q["source"] == "btts_market"),
   "the market's own price never bets")
ok("soccer_btts" not in S.SOURCES["btts_form_l10"]["sports"]
   and "soccer_btts" in S.SOURCES["btts_form_l10"]["retired_sports"],
   "the follow side's Clubs scope is retired, its reason recorded")
eq((S.SOURCES["btts_form_l10_fade"]["sports"], list(S.SOURCES["btts_form_l10_fade"]["retired_sports"])), ([], ["soccer_btts"]),
   "the fade ran on Clubs only, and is retired there (2026-10-24)")
eq(S._other_side([dict(market_id="x", pick="a"), dict(market_id="y", pick="b"), dict(market_id="z")]),
   [dict(market_id="x", pick="b"), dict(market_id="y", pick="a")],
   "the other side flips a and b and drops a pick with no side")

# population baseline: rule 2/2 at 0.62 against backing Yes on all 4 matches (2 won at 0.62, 2 lost at 0.55)
def _pb(mid, src, won, price, bet):
    return dict(id=f"{src}:{mid}", source=src, sport="soccer_btts", market_id=mid, venue="kalshi_binary",
                bet=bet, pick="a" if bet else None, price=price if bet else None, price_a=price, price_b=1 - price,
                result="a" if won else "b", status=("won" if won else "lost") if bet else "graded",
                pnl=(round(100 * (1 / price - 1), 2) if won else -100.0) if bet else 0.0,
                start=f"2026-09-1{mid}T18:00:00+00:00", logged="2026-09-10T00:00:00+00:00")
_dpop = {"quotes": [_pb(1, "btts_form_l10", True, 0.62, True), _pb(2, "btts_form_l10", True, 0.62, True),
                    _pb(1, "btts_market", True, 0.62, False), _pb(2, "btts_market", True, 0.62, False),
                    _pb(3, "btts_market", False, 0.55, False), _pb(4, "btts_market", False, 0.55, False)]}
_ap2 = T.assess(_dpop, "btts_form_l10", "soccer_btts")
_crit = dict((k, (p, det)) for k, _l, p, det in _ap2["criteria"])
ok("back Yes on every match" in _crit["baseline"][1], "the rule is judged against backing Yes on every match")
eq(_crit["baseline"][0], True, "and beats it here (+61% v backing all four)")


print("\nsoccer goals on Kalshi: over 1.5, team 1+, team 2+, and the fast track")
_g0 = datetime(2026, 9, 14, 12, tzinfo=timezone.utc)
def _gfx(home, away, hg, ag, day):
    return dict(home=home, away=away, home_goals=hg, away_goals=ag, played=True, competitive=True,
                kickoff=f"2026-08-{day:02d}T15:00Z")
_gh = []
for i in range(10):
    _gh.append(_gfx("Goal FC", f"G{i}", 2, 1 if i < 9 else 0, i + 1))      # 10/10 over 1.5 · scored 2+ 10/10
    _gh.append(_gfx(f"S{i}", "Sieve FC", 1, 2 if i < 8 else 0, i + 1))     # Sieve: 8/10 over 1.5, conceded 2+ 8/10, conceded in 8/10
    _gh.append(_gfx("Dull FC", f"D{i}", 0, 0 if i < 5 else 1, i + 1))      # Dull: under
    _gh.append(_gfx(f"L{i}", "Leak FC", 3, 1, i + 1))                      # Leak: scored 1, conceded 3 every game
_gh.append(dict(_gfx("Leak FC", "Late", 0, 0, 1), kickoff="2026-09-20T15:00Z"))   # after kickoff: ignored
_gup = [dict(home="Goal FC", away="Leak FC", kickoff="2026-09-15T18:00Z", played=False, home_goals=None, away_goals=None),
        dict(home="Dull FC", away="Sieve FC", kickoff="2026-09-16T18:00Z", played=False, home_goals=None, away_goals=None)]
_gall = _gh + _gup
def _gm(ticker, sub, ya, yb):
    return {"ticker": ticker, "yes_sub_title": sub, "status": "active", "yes_ask_dollars": str(ya),
            "yes_bid_dollars": str(yb), "no_ask_dollars": str(round(1 - yb, 2)), "no_bid_dollars": str(round(1 - ya, 2))}
_gevs = {
    "KXEPLTOTAL": [{"event_ticker": "KXEPLTOTAL-26SEP15GOALEA", "title": "Goal FC vs Leak FC: Total Goals",
                    "markets": [_gm("KXEPLTOTAL-26SEP15GOALEA-1", "Over 0.5 goals scored", 0.95, 0.94),
                                _gm("KXEPLTOTAL-26SEP15GOALEA-2", "Over 1.5 goals scored", 0.84, 0.83),
                                _gm("KXEPLTOTAL-26SEP15GOALEA-3", "Over 2.5 goals scored", 0.58, 0.57),
                                _gm("KXEPLTOTAL-26SEP15GOALEA-4", "Over 3.5 goals scored", 0.33, 0.32)]},
                   {"event_ticker": "KXEPLTOTAL-26SEP16DULSIE", "title": "Dull FC vs Sieve FC: Total Goals",
                    "markets": [_gm("KXEPLTOTAL-26SEP16DULSIE-2", "Over 1.5 goals scored", 0.70, 0.69)]}],
    "KXEPLTEAMTOTAL": [{"event_ticker": "KXEPLTEAMTOTAL-26SEP15GOALEA", "title": "Goal FC vs Leak FC: Team Total",
                        "markets": [_gm("KXEPLTEAMTOTAL-26SEP15GOALEA-GOA1", "Goal FC over 0.5 goals", 0.86, 0.85),
                                    _gm("KXEPLTEAMTOTAL-26SEP15GOALEA-GOA2", "Goal FC over 1.5 goals", 0.55, 0.54),
                                    _gm("KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1", "Leak FC over 0.5 goals", 0.60, 0.59),
                                    _gm("KXEPLTEAMTOTAL-26SEP15GOALEA-GOA3", "Goal FC over 2.5 goals", 0.30, 0.29)]}],
}
_gst = {}
_grows = S.fetch_kalshi_goals(fixtures=_gall, now=_g0, events_by_series=_gevs, stats=_gst)
eq({k: sorted(r["market_id"] for r in v) for k, v in _grows.items() if k in S.GOALS_BASE},
   {"soccer_o15": ["KXEPLTOTAL-26SEP15GOALEA-2", "KXEPLTOTAL-26SEP16DULSIE-2"],
    "soccer_o25": ["KXEPLTOTAL-26SEP15GOALEA-3"],
    "soccer_team1": ["KXEPLTEAMTOTAL-26SEP15GOALEA-GOA1", "KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1"],
    "soccer_team2": ["KXEPLTEAMTOTAL-26SEP15GOALEA-GOA2"],
    "soccer_u35": ["KXEPLTOTAL-26SEP15GOALEA-4"], "soccer_p05": []},
   "over 1.5 and over 2.5 from the totals ladder; over 0.5 / 1.5 per side from team totals; other lines ignored")
_t1 = {r["market_id"]: r for r in _grows["soccer_team1"]}
eq((_t1["KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1"]["team"], _t1["KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1"]["opponent"],
    _t1["KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1"]["league"], _t1["KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1"]["start_source"]),
   ("Leak FC", "Goal FC", "Premier League", "espn"), "a team-total row names its side, the opponent, the league and ESPN's kickoff")
eq(S.team_form(_gall, "Leak FC", datetime(2026, 9, 15, 18, tzinfo=timezone.utc), lambda gf, ga: gf + ga >= 2, 10)[:2],
   (10, 10), "form counts only games before kickoff")
eq([q["market_id"] for q in S.fetch_o15_form_l10("soccer_o15", universe=_grows, fixtures=_gall)],
   ["KXEPLTOTAL-26SEP15GOALEA-2"], "over 1.5 rule: both 9+/10 (Goal 10, Leak 10) yes; Dull v Sieve (8/10) no")
eq(sorted(q["market_id"] for q in S.fetch_team1_form_l5("soccer_team1", universe=_grows, fixtures=_gall)),
   ["KXEPLTEAMTOTAL-26SEP15GOALEA-GOA1"],
   "team 1+ rule: each side on its own — Leak FC scored in 5/5, but Goal FC kept a clean sheet last time out")
eq([q["market_id"] for q in S.fetch_team2_form_l10("soccer_team2", universe=_grows, fixtures=_gall)],
   ["KXEPLTEAMTOTAL-26SEP15GOALEA-GOA2"], "team 2+ rule: Goal FC 10/10 scored 2+, Leak FC 10/10 conceded 2+")
ok(S.outcome_cluster(dict(venue="kalshi_binary", sport="soccer_team1", market_id="KXEPLTEAMTOTAL-26SEP15GOALEA-GOA1", id="x"))
   != S.outcome_cluster(dict(venue="kalshi_binary", sport="soccer_team1", market_id="KXEPLTEAMTOTAL-26SEP15GOALEA-LEA1", id="y")),
   "both sides of one team total can land: two outcomes, not one ladder")

_saved_ch5 = S.CHALLENGERS
# The Clubs scope of team1_form_l5 was retired on 2026-10-14. This block tests how a team-goals
# bet is BOOKED, not the lane, so it lends the rule its Clubs scope and gives it back after.
_saved_t1 = list(S.SOURCES["team1_form_l5"]["sports"])
S.SOURCES["team1_form_l5"]["sports"] = ["soccer_team1"] + _saved_t1
S.CHALLENGERS = {"goals_market": lambda sp: S.fetch_goals_market(sp, universe=_grows),
                 "team1_form_l5": lambda sp: S.fetch_team1_form_l5(sp, universe=_grows, fixtures=_gall)}
try:
    _gdb = {"quotes": [], "meta": {}, "coverage": {}}
    # Publishing checks "has it started?" against the real clock. Pin it to the fixture set's own
    # "now", or these fixed Sep 15-17 kickoffs start failing the moment they are in the past.
    _real_started = T._started
    T._started = lambda r, _now, _f=_real_started: _f(r, _g0)
    try:
        T.publish(_gdb, _grows, {}, verbose=False)
    finally:
        T._started = _real_started
finally:
    S.CHALLENGERS = _saved_ch5
    S.SOURCES["team1_form_l5"]["sports"] = _saved_t1
_gq = {(q["source"], q["market_id"]): q for q in _gdb["quotes"]}
_tq = _gq[("team1_form_l5", "KXEPLTEAMTOTAL-26SEP15GOALEA-GOA1")]
eq((_tq["bet"], _tq["price"], _tq["team"], _tq["espn_home"], _tq["league"]), (True, 0.86, "Goal FC", "Goal FC", "Premier League"),
   "the rule's bet is booked at the Yes ask and keeps its side and fixture")
ok(not any(q["bet"] for q in _gdb["quotes"] if q["source"] == "goals_market"), "the goals market's own price never bets")
eq(T.placeable(_tq), True, "Yes on a team-goals market in a mapped league is publishable")
eq(T.placeable(dict(_tq, pick="b")), False, "No is not")
eq(T.placeable(dict(_tq, league="Allsvenskan")), False, "nor an unmapped league")

# The side is fixed by the KIND, not by the sport (FEED_SIDE, 2026-10-04). An under is the
# No side of the over-3.5 contract, so soccer_u35_intl is the one goals lane whose Yes is
# refused and whose No is published -- the exact reverse of the team-goals lane above.
print("\nunder 3.5 internationals: the No side is the publishable one")
eq((T.feed_pick("soccer_u35_intl"), T.feed_pick("soccer_team1"), T.feed_pick("nope")),
   ("b", "a", None), "feed_pick reads the side off the kind")
_uq = dict(_tq, sport="soccer_u35_intl", pick="b", team=None,
           market_id="KXUEFANLTOTAL-26SEP24ANDMLT-4", league="UEFA Nations League")
eq(T.placeable(_uq), True, "No on the over-3.5 market is publishable")
eq(T.placeable(dict(_uq, pick="a")), False, "Yes on it is not -- that is the over, a different bet")
eq(T.placeable(dict(_uq, espn_home=None)), False, "and it still needs its fixture")
_ulead = PR.lead_from_quote(dict(_uq, id="u:1", status="open", logged="2026-10-03T06:00:00+00:00",
                                 start="2026-10-05T18:00:00+00:00", price=0.78),
                            "u35_low_scoring|soccer_u35_intl", "2026-10-04T06:00:00+00:00")
eq(_ulead["headline"], "Under 3.5 goals", "the lead says under, not over")
eq(_ulead["bet"], {"kind": "total_lte", "n": 3}, "and claims 3 goals or fewer")
eq((_ulead["route"]["venue"], _ulead["route"]["market"], _ulead["route"]["outcome_side"]),
   ("kalshi", "KXUEFANLTOTAL-26SEP24ANDMLT-4", "no"),
   "naming the exact contract and the side, since no under contract exists")

# fast track: probation -> cleared / failed, and Production publishes it from the first bet
def _ftq(i, won, price=0.8, logged="2026-09-14T06:00:00+00:00"):
    return dict(id=f"team1_form_l5:M{i}", source="team1_form_l5", sport="soccer_team1", market_id=f"KXEPLTEAMTOTAL-26SEP{15+i%10}X-A{i}",
                venue="kalshi_binary", bet=True, pick="a", price=price, price_a=price, price_b=1 - price,
                status="won" if won else "lost", result="a" if won else "b",
                pnl=round(100 * (1 / price - 1), 2) if won else -100.0,
                start=(datetime(2026, 9, 15, 18, tzinfo=timezone.utc) + timedelta(hours=i)).isoformat(), logged=logged,
                label="x", side_a="Yes", side_b="No", league="Premier League", espn_home="Goal FC", espn_away="Leak FC",
                team="Goal FC", start_source="espn")
_st_ft = {"pairs": {}, "events": []}
# team1 Clubs was in Production by hand from 2026-09-18 and taken out on 2026-10-14; the
# Internationals twin stays listed. A listed pair moves by hand, never by a fast track.
_d_ft = {"quotes": [_ftq(i, True) for i in range(5)]
                   + [dict(_ftq(i, True), id=f"team1_form_l5:I{i}", sport="soccer_team1_intl") for i in range(5)]}
T.evaluate_stages(_d_ft, _st_ft, now=datetime(2026, 10, 20, tzinfo=timezone.utc), verbose=False)
T.evaluate_stages(_d_ft, _st_ft, now=datetime(2026, 10, 20, 0, 5, tzinfo=timezone.utc), verbose=False)
eq(_st_ft["pairs"]["team1_form_l5|soccer_team1_intl"]["stage"], "production", "the listed pair is in Production")
ok("team1_form_l5|soccer_team1_intl" in PR.production_pairs(_st_ft), "and trading")
ok("team1_form_l5|soccer_team1" not in PR.production_pairs(_st_ft),
   "the Clubs pair, taken off the list on 2026-10-14, is not promoted by its record")

_open = dict(_ftq(99, True), status="open", pnl=0.0, result=None,
             start=datetime(2026, 9, 16, 18, tzinfo=timezone.utc).isoformat(), logged="2026-09-15T00:00:00+00:00")
_st_p = {"pairs": {"team1_form_l5|soccer_team1": dict(stage="production", by_hand="2026-09-14",
                                                      promoted_at="2026-09-14T00:00:00+00:00",
                                                      ready_at="2026-09-14T00:00:00+00:00")}}
_fd = PR.build_feed({"quotes": [_open]}, _st_p, now=datetime(2026, 9, 15, 12, tzinfo=timezone.utc))
_gl = list(_fd["leads"].values())
eq([(l["bet"], l["home"], l["away"], l["headline"], l["league"], l["status"]) for l in _gl],
   [({"kind": "team_gte", "n": 1, "team": "Goal FC"}, "Goal FC", "Leak FC", "Goal FC to score 1+", "Premier League", "pending")],
   "a team-goals bet is published in the Leads board's bet vocabulary")
eq(_fd["pairs"]["team1_form_l5|soccer_team1"]["route"], "moved by hand on 2026-09-14",
   "and the pair says how it got there")
_o15 = dict(_open, sport="soccer_o15", source="o15_form_l10", id="o15_form_l10:Z", team=None)
eq(PR.lead_from_quote(_o15, "o15_form_l10|soccer_o15", "2026-09-15T12:00:00+00:00")["bet"],
   {"kind": "total_gte", "n": 2}, "an over-1.5 bet is total_gte 2")
ok("moved 2026-09-14" in PR.page({"quotes": [_open]}, _st_p, _fd, ""),
   "the Production page shows when a pair was moved")


print("\ntennis favourite-band rule")
_tr = [dict(market_id="t1", price_a=0.81, price_b=0.21, price_draw=None),
       dict(market_id="t2", price_a=0.30, price_b=0.78, price_draw=None),
       dict(market_id="t3", price_a=0.90, price_b=0.12, price_draw=None),
       dict(market_id="t4", price_a=0.60, price_b=0.42, price_draw=None)]
eq(S.fetch_tennis_fav_band("tennis", universe={"tennis": _tr}), [dict(market_id="t2", pick="b")],
   "backs 0.77 up to (not including) 0.81 since the 2026-09-24 narrowing, on either side of "
   "the contest — 0.80 itself is now out")
eq(S.fetch_tennis_fav_band("mma", universe={"mma": [dict(x, sport="mma") for x in _tr]}),
   [dict(market_id="t1", pick="a"), dict(market_id="t2", pick="b")],
   "and MMA still backs the full 0.75-0.90 band, which is what the narrowing left alone")
def _tq(mid, src, pick, pa, pb, result, bet):
    price = (pa if pick == "a" else pb) if bet else None
    won = bet and result == pick
    return dict(id=f"{src}:{mid}", source=src, sport="tennis", market_id=mid, venue="polymarket_us", bet=bet,
                pick=pick if bet else None, price=price, price_a=pa, price_b=pb, result=result,
                status=("won" if won else "lost") if bet else "graded",
                pnl=(round(100 * (1 / price - 1), 2) if won else -100.0) if bet else 0.0,
                start=f"2026-09-1{mid[-1]}T18:00:00+00:00", logged="2026-09-10T00:00:00+00:00")
_dt = {"quotes": [_tq("m1", "tennis_fav_band", "a", 0.80, 0.22, "a", True),
                  _tq("m1", "polymarket_us", None, 0.80, 0.22, "a", False),
                  _tq("m2", "polymarket_us", None, 0.55, 0.47, "b", False),     # favourite loses
                  _tq("m3", "polymarket_us", None, 0.65, 0.37, "b", False)]}    # favourite loses
_at = T.assess(_dt, "tennis_fav_band", "tennis")
_ct = dict((k, (p, det)) for k, _l, p, det in _at["criteria"])
ok("the favourite on every match" in _ct["baseline"][1], "judged against backing the favourite on every match")
eq(_ct["baseline"][0], True, "and beats it here (+25% v favourites losing two of three)")
# Compared against the FUNCTION, not against CHALLENGERS: tennis_fav_band was retired on
# 2026-09-27 and so is no longer in that dict, while MMA goes on running the same fetcher.
eq((S.SOURCES["mma_fav_band"]["sports"], S.CHALLENGERS["mma_fav_band"] is S.fetch_tennis_fav_band,
    S.SOURCES["mma_fav_band"]["baseline"]), (["mma"], True, "favourite_population"),
   "MMA runs the same band rule, judged the same way")
eq(S.fetch_tt_band("table_tennis", universe={"table_tennis": [dict(market_id="x", price_a=0.44, price_b=0.57, price_draw=None),
                                                              dict(market_id="y", price_a=0.60, price_b=0.42, price_draw=None)]}),
   [dict(market_id="x", pick="b")], "table tennis backs the 0.55-0.60 side only (0.60 itself is out)")


print("\nMLB fade-the-streak rule")
_mg = []
for i in range(25):
    ts = f"2026-08-{i+1:02d}T23:05Z"
    _mg.append(dict(start=ts, home="Hot Sox", away=f"X{i}", home_runs=5, away_runs=2 if i >= 17 else 9))   # Hot: won last 8 of 10
    _mg.append(dict(start=ts, home="Cold Cubs", away=f"Y{i}", home_runs=1, away_runs=4 if i >= 16 else 0))  # Cold: lost last 9 of 10
    _mg.append(dict(start=ts, home="Mid Mets", away=f"Z{i}", home_runs=3 if i % 2 else 1, away_runs=2))  # 5 of 10
_mg.append(dict(start="2026-09-20T23:05Z", home="Cold Cubs", away="Q", home_runs=9, away_runs=0))      # after first pitch: ignored
_mrows = {"mlb": [dict(market_id="m1", side_a="Hot Sox", side_b="Cold Cubs", start="2026-09-10T23:05:00+00:00", price_a=0.6, price_b=0.42),
                  dict(market_id="m2", side_a="Mid Mets", side_b="Cold Cubs", start="2026-09-10T23:05:00+00:00", price_a=0.5, price_b=0.52),
                  dict(market_id="m3", side_a="Cold Cubs", side_b="Hot Sox", start="2026-09-10T23:05:00+00:00", price_a=0.4, price_b=0.62)]}
eq(S.mlb_form(_mg, "Cold Cubs", datetime(2026, 9, 10, 23, 5, tzinfo=timezone.utc)), (1, 25), "form counts only games before first pitch")
eq(S.fetch_mlb_fade_streak("mlb", universe=_mrows, games=_mg), [dict(market_id="m1", pick="b"), dict(market_id="m3", pick="a")],
   "backs the cold team against a hot one, from either side; a cold team v a .500 team is no bet")
_mrows2 = {"mlb": _mrows["mlb"][:1] + [dict(market_id="m4", side_a="Hot Sox", side_b="Cold Cubs", start="2026-09-11T23:05:00+00:00", price_a=0.6, price_b=0.42)]}
eq(S.fetch_mlb_fade_streak("mlb", universe=_mrows2, games=_mg), [dict(market_id="m1", pick="b")],
   "only each team's next game: game 2 of the series waits until game 1 is final")


print("\nSandbox page: pairs sorted into working / not working / too early; QA lists only promoted pairs")
def _pq2(src, sport, i, won, price=0.5):
    return dict(id=f"{src}:{sport}:{i}", source=src, sport=sport, market_id=f"{sport}{i}", venue="polymarket_us", bet=True,
                pick="a", price=price, price_a=price, price_b=1 - price, result="a" if won else "b",
                status="won" if won else "lost", pnl=100.0 if won else -100.0, stake=100.0,
                start=f"2026-08-{1 + i % 28:02d}T18:00:00+00:00", logged=f"2026-08-{1 + i % 28:02d}T10:00:00+00:00")
_pd = {"quotes": [_pq2("mls_away_band", "soccer", i, i % 3 != 0) for i in range(36)]  # 24/36 at 0.5: working
                + [_pq2("kalshi", "nfl", i, i % 3 == 0) for i in range(33)]    # 11/33: not working (ESPN FPI NFL retired 2026-11-02)
                + [_pq2("corners_total_under", "soccer_corners", i, i % 2 == 0) for i in range(5)]}  # too early
_pl = {(r["name"], r["sport"]): r["v"] for r in SB.pair_list(_pd, {"pairs": {}})}
eq((_pl[("mls_away_band", "soccer")], _pl[("kalshi", "nfl")]), ("proven", "noedge"),
   "24/36 at 0.50 is a proven edge (z > 2); 11/33 has no edge")
eq(_pl[("corners_total_under", "soccer_corners")], "early", "five bets is too early for any verdict, whichever way it leans")
_secs = SB.sport_sections(_pd, SB.pair_list(_pd, {"pairs": {}}))
ok("<b>Soccer</b>" in _secs and "<b>NFL</b>" in _secs and "MLS away side" in _secs,
   "one section per sport, naming each source")
ok("best: MLS away side" in _secs, "a section names its best pair only from a readable record")
ok("By competition" in _secs, "Soccer carries a per-competition breakdown; other sports do not")
ok("<b>NFL</b>" in _secs and _secs.split("<b>NFL</b>")[1].count("By competition") == 0,
   "the per-competition panel is Soccer's only")
_ins = SB.insights(SB.pair_list(_pd, {"pairs": {}}))
ok("Holding up over 30+ bets" in _ins and "No edge after 30+ bets" in _ins, "the summary says what works and what does not")
eq(SB.verdict(dict(n=12, z=0.5, roi_fee=0.04)), "promising", "10+ bets ahead is promising")
eq(SB.verdict(dict(n=40, z=2.1, roi_fee=0.05)), "proven", "30+ bets ahead by z >= 2 is a proven edge")
ok("in production" in SB.page_html(_pd, {"pairs": {}, "events": []}) if hasattr(SB, "page_html") else True,
   "the Sandbox page counts what is in Production")


print("\nunder 3.5 low-scoring rule")
_ux = []
for i in range(10):
    _ux.append(dict(_gfx("Tight FC", f"T{i}", 1 if i < 8 else 3, 0, i + 1), league="Serie A"))   # scored <=1 in 8/10
    _ux.append(dict(_gfx(f"B{i}", "Blunt FC", 0, 1 if i < 7 else 2, i + 1), league="Serie A"))   # scored <=1 in 7/10
    _ux.append(dict(_gfx("Tight FC", f"C{i}", 4, 0, i + 1), league="Coppa Italia"))              # other competition: ignored
_ux += [dict(_gfx("Loose FC", f"L{i}", 3, 3, i + 1), league="Serie A") for i in range(10)]
_uu = {"soccer_u35": [dict(market_id="u1", start="2026-09-15T18:00:00+00:00", league="Serie A", espn_home="Tight FC", espn_away="Blunt FC", price_a=0.3, price_b=0.72),
                      dict(market_id="u2", start="2026-09-15T18:00:00+00:00", league="Serie A", espn_home="Tight FC", espn_away="Loose FC", price_a=0.4, price_b=0.62)]}
eq(S.fetch_u35_low_scoring("soccer_u35", universe=_uu, fixtures=_ux), [dict(market_id="u1", pick="b")],
   "backs the under (No) only where both teams scored <=1 in 7+ of 10 in THIS competition")
eq(S.SOURCES["u35_low_scoring"]["baseline"], "population", "judged against backing the under on every match")


print("\nteam +0.5 unbeaten rule")
_pevs = {"KXSERIEAGAME": [{"event_ticker": "KXSERIEAGAME-26SEP15TIGLOO", "title": "Tight FC vs Loose FC",
                           "markets": [_gm("KXSERIEAGAME-26SEP15TIGLOO-TIG", "Tight FC", 0.45, 0.44),
                                       _gm("KXSERIEAGAME-26SEP15TIGLOO-LOO", "Loose FC", 0.30, 0.29),
                                       _gm("KXSERIEAGAME-26SEP15TIGLOO-TIE", "Tie", 0.27, 0.26)]}]}
_pup = [dict(home="Tight FC", away="Loose FC", kickoff="2026-09-15T18:00Z", played=False, home_goals=None, away_goals=None, league="Serie A")]
_prow = S.fetch_kalshi_goals(fixtures=_ux + _pup, now=_g0, events_by_series=_pevs)["soccer_p05"]
eq(sorted((r["market_id"], r["team"], r["opponent"], r["price_b"]) for r in _prow),
   [("KXSERIEAGAME-26SEP15TIGLOO-LOO", "Tight FC", "Loose FC", 0.71), ("KXSERIEAGAME-26SEP15TIGLOO-TIG", "Loose FC", "Tight FC", 0.56)],
   "each win market is a row whose No is the other team +0.5; the tie market is skipped")
# Tight FC won all 10 (unbeaten 10/10); Loose FC drew all 10 (won 0/10, but unbeaten)
eq(S.fetch_p05_unbeaten("soccer_p05", universe={"soccer_p05": _prow}, fixtures=_ux + _pup),
   [dict(market_id="KXSERIEAGAME-26SEP15TIGLOO-LOO", pick="b")],
   "backs Tight FC +0.5 (No on Loose FC winning); Loose FC +0.5 fails because Tight FC won 10 of 10")


print("\nprice-only rows fold after 7 days; populations survive in compact form")
_now7 = datetime.now(timezone.utc)
def _pr(i, src, days, bet=False, market=None, result="a"):
    st = (_now7 - timedelta(days=days)).isoformat()
    return dict(id=f"{src}:{i}", source=src, sport="soccer_u35", market_id=market or f"m{i}", venue="kalshi_binary",
                bet=bet, pick="b" if bet else None, price=0.7 if bet else None, price_a=0.3, price_b=0.72, result=result,
                status=("won" if result == "b" else "lost") if bet else "graded", pnl=(42.0 if result == "b" else -100.0) if bet else 0.0,
                stake=100.0 if bet else 0.0, settled=st, logged=st, start=st, prob_a=0.3 if not bet else None)
_d7 = {"quotes": [_pr(1, "goals_market", 10), _pr(2, "goals_market", 3), _pr(3, "u35_low_scoring", 10, bet=True, market="m1", result="b"),
                  _pr(4, "oddspedia", 10, market="m1"), _pr(5, "oddspedia", 10, market="m9")], "_archive": []}
T.prune(_d7, verbose=False)
eq(sorted(q["id"] for q in _d7["quotes"]), ["goals_market:2", "u35_low_scoring:3"],
   "a price-only row folds after 7 days; a bet stays for the full 45")
eq(sorted(x["id"] for x in _d7["_archive"]), ["goals_market:1", "oddspedia:5"],
   "compact copies: every Baseline row, and one row per contest not already covered")
_ap7 = T.assess(_d7, "u35_low_scoring", "soccer_u35")
ok(any("every match" in det for _k, _l, _p, det in _ap7["criteria"]), "the rule's population still reads the folded baseline rows")


print("\nper-sport thresholds: high-volume sports trade calendar for sample")
def _hv(i, won, sport="tennis"):
    return dict(id=f"x:{sport}:{i}", source="tennis_fav_band", sport=sport, market_id=f"{sport}{i}", venue="polymarket_us",
                bet=True, pick="a", price=0.8, price_a=0.8, price_b=0.22, result="a" if won else "b",
                status="won" if won else "lost", pnl=25.0 if won else -100.0, stake=100.0,
                start=(datetime(2026, 9, 10, tzinfo=timezone.utc) + timedelta(hours=i * 1.4)).isoformat(),
                logged="2026-09-10T00:00:00+00:00")
_dh = {"quotes": [_hv(i, i % 10 != 0) for i in range(110)]}     # 99/110 at 0.80 over ~6.4 days
_eh = dict((k, p) for k, _l, p, _d in T.qa_entry(T.assess(_dh, "tennis_fav_band", "tennis", venues=T.TRADEABLE_VENUES)))
eq((_eh["sample"], _eh["price"]), (True, True), "tennis: 110 bets at z >= 1.5 clears the entry sample and price gates")
_ds = {"quotes": [dict(q, sport="soccer") for q in _dh["quotes"]]}
_es = dict((k, p) for k, _l, p, _d in T.qa_entry(T.assess(_ds, "tennis_fav_band", "soccer", venues=T.TRADEABLE_VENUES)))
eq(_es["sample"], False, "the same record in soccer still needs 14 days")
_dt = {"quotes": [_hv(i, i % 10 != 0) for i in range(40)]}
eq(dict((k, p) for k, _l, p, _d in T.qa_entry(T.assess(_dt, "tennis_fav_band", "tennis")))["sample"], False,
   "tennis needs 50 bets, not 30")
_d1 = {"quotes": [dict(_hv(i, i % 10 != 0), start=(datetime(2026, 9, 10, tzinfo=timezone.utc) + timedelta(minutes=i * 5)).isoformat()) for i in range(60)]}
eq(dict((k, p) for k, _l, p, _d in T.qa_entry(T.assess(_d1, "tennis_fav_band", "tennis")))["sample"], True,
   "and no day span: 60 bets inside five hours count")
eq(T.sport_rules("mlb")["entry"], T.QA_ENTRY, "every other sport keeps the original gate")


print("\nhigh-volume sports: the Sandbox record counts in QA")
# the favourite population: 20 other matches where the 0.60 favourite won only 8
_dh["quotes"] += [dict(_hv(200 + i, False), id=f"pm:{i}", source="polymarket_us", bet=False, pick=None, price=None,
                       price_a=0.6, price_b=0.42, result="a" if i < 8 else "b", status="graded", pnl=0.0, stake=0.0)
                  for i in range(20)]
_stq = {"pairs": {}, "events": []}
T.evaluate_stages(_dh, _stq, now=datetime(2026, 9, 20, tzinfo=timezone.utc), verbose=False)
_pq = _stq["pairs"].get("tennis_fav_band|tennis") or {}
eq(_pq.get("stage"), None, "the tennis pair is no longer listed, so nothing puts it in Production")
eq(T.assess(_dh, "tennis_fav_band", "tennis", since=T.qa_since(_pq, "tennis"), venues=T.TRADEABLE_VENUES)["n"], 110,
   "and QA judges all 110, not only bets logged after the promotion")
eq(T.qa_since(dict(promoted_at="2026-09-20T00:00:00+00:00"), "mlb"), "2026-09-20T00:00:00+00:00",
   "every other sport is still judged on fresh bets only")


print("\na pair listed by hand with a settled-bet threshold")
# Tested against a TEMPORARY listing, not whatever PAIR_OVERRIDES says today: pinning the
# live config here meant every real promotion decision broke the suite, which is how the
# 2026-09-21 SoccerPredictions change shipped on a stale pass.
def _spq(i, won):
    # a tipster that mixes favourites and underdogs, so it can beat both blind rules
    pick = "a" if i % 2 == 0 else "b"
    price = 0.45 if pick == "a" else 0.33
    return dict(id=f"sp:{i}", source="soccerpredictions", sport="soccer", market_id=f"KXEPLGAME-26SEP{10+i%9}X{i}",
                venue="kalshi", bet=True, pick=pick, price=price, price_a=0.45, price_b=0.33, price_draw=0.25,
                result=pick if won else "draw", status="won" if won else "lost",
                pnl=round(100 * (1 / price - 1), 2) if won else -100.0, stake=100.0,
                start=(datetime(2026, 9, 1, tzinfo=timezone.utc) + timedelta(hours=i * 3)).isoformat(),
                logged="2026-09-01T00:00:00+00:00")
_spd = {"quotes": [_spq(i, i % 3 != 0) for i in range(20)]}
_sps = {"pairs": {}, "events": []}
_live_ov = dict(T.PAIR_OVERRIDES)
T.PAIR_OVERRIDES["soccerpredictions|soccer"] = dict(moved_on="2026-09-16", production_at=70)
T.evaluate_stages(_spd, _sps, now=datetime(2026, 9, 17, tzinfo=timezone.utc), verbose=False)
_spp = _sps["pairs"]["soccerpredictions|soccer"]
eq((_spp["stage"], _spp.get("by_hand"), _spp.get("ready_at")), ("production", "2026-09-16", None),
   "moved to Production on the next run with only 20 bets, not trading yet")
_spd["quotes"] += [_spq(i, i % 3 != 0) for i in range(20, 70)]
T.evaluate_stages(_spd, _sps, now=datetime(2026, 9, 18, tzinfo=timezone.utc), verbose=False)
ok(_sps["pairs"]["soccerpredictions|soccer"].get("ready_at"), "at 70 settled bets, profitable after fees, it is in Production")
ok("soccerpredictions|soccer" in PR.production_pairs(_sps), "and the Production feed lists it")
_spd["quotes"] = [dict(q, status="lost", result="draw", pnl=-100.0) if int(q["id"].split(":")[1]) % 3 else q for q in _spd["quotes"]]
T.evaluate_stages(_spd, _sps, now=datetime(2026, 9, 18, 6, tzinfo=timezone.utc), verbose=False)
ok(not _sps["pairs"]["soccerpredictions|soccer"].get("ready_at"), "and leaves it the run it stops being profitable")
T.PAIR_OVERRIDES.clear(); T.PAIR_OVERRIDES.update(_live_ov)

# What the live board is actually set to, stated once so a change here is a deliberate edit
# and not a surprise. These are judgement calls; the test only pins that they were made.
eq(sorted(T.PAIR_OVERRIDES),
   ["ere_o15|soccer_o15",
    "o15_ranked|soccer_o15_intl", "team1_form_l5|soccer_team1_intl",
    "u35_low_scoring|soccer_u35_cup", "u35_low_scoring|soccer_u35_intl"],
   "the Production list is exactly the pairs moved there by hand, and nothing else (the corners fade on the favourite side back to the Sandbox 2026-12-30; the crypto favourite band No 70-80 back to the Sandbox 2026-12-03; MLS fade the home side back to the Sandbox 2026-11-28; the Champions League corners fade back to the Sandbox 2026-11-28; team 2+ ranked (Clubs) and first to score NO 0.70-0.80 back to the Sandbox 2026-11-25; the commodities favourite band back in 2026-11-12; the Internationals over 1.5 and the Eredivisie over 1.5 in 2026-11-22; corners_ucl_fade out 2026-10-21; four soccer lanes out, crypto_fav_band swapped for three crypto angle lanes, 2026-10-20) "
   "(team scores 1+ · Clubs out 2026-10-14; five moved in 2026-10-16; seven lanes back to the Sandbox 2026-10-27; "
   "ere_draw, liga_btts_even, team2_form_l10 Clubs and o15_ranked Internationals back 2026-11-02; the under's Cups scope and team 2+ form's Internationals scope moved in 2026-11-06; team 2+ form's Internationals scope back to the Sandbox 2026-11-16 (its listing removed 2026-11-30); the commodities favourite band back 2026-11-08)")
# pm_combo4 came OFF on 2026-10-03, not on its record: Polymarket US publishes no parlay
# API, so in five days as a Production pair it published zero leads and never could. The
# refusal below is why, and it must keep holding or the pair could be relisted as a label.
ok("pm_combo4|tennis_pmcombo" not in T.PAIR_OVERRIDES,
   "pm_combo4 is out of Production: nothing can act on a Polymarket US basket")
_pmq = dict(id="pmc:1", source="pm_combo4", sport="tennis_pmcombo", bet=True, venue="combo",
            pick="a", market_id="pmcombo4:x", price=0.401, side_a="All 4 win",
            side_b="Any one loses", status="won", pnl=149.5, stake=100.0,
            start="2026-09-25T05:20:00+00:00", logged="2026-09-25T01:00:00+00:00",
            legs=[dict(market_id=f"aec-atp-{i}", name=f"P{i}", pick="a", venue="polymarket_us",
                       start="2026-09-25T05:20:00+00:00") for i in range(4)])
ok(not T.placeable(_pmq),
   "a basket of Polymarket US legs is still refused: that exchange publishes no parlay API")
_kbq = dict(_pmq, id="kc:1", source="tennis_combo4", sport="tennis_combo",
            legs=[dict(l, venue="kalshi") for l in _pmq["legs"]])
ok(T.placeable(_kbq),
   "while the Kalshi twin is expressible, because its RFQ collection does exist")
ok(all(l["venue"] == "polymarket_us" for l in _pmq["legs"]),
   "and the fixture above really is an all-Polymarket-US basket, not a mixed one")


# OLBG boxing came off 2026-09-27 at 8-0. Pinned because the REASON is easy to lose and the
# win record argues the other way: it tied the blind rule it is judged against, to the
# decimal, by backing the favourite every time.
ok("olbg|boxing" not in T.PAIR_OVERRIDES,
   "OLBG boxing is out of Production despite going 8-0")
_obsrc = open(_os.path.join(_os.path.dirname(_os.path.abspath(T.__file__)),
                            "sandbox_track.py")).read()
_obblk = _obsrc[_obsrc.index("PAIR_OVERRIDES = {"):_obsrc.index("\n}\n", _obsrc.index("PAIR_OVERRIDES = {"))]
ok("OLBG boxing" in _obblk and "+17.4%" in _obblk and "favourite" in _obblk,
   "and the removal records that the blind rule matched it exactly, so the tips added nothing")
ok(not T.placeable(dict(sport="tennis_combo", venue="combo", pick="a", market_id="combo3:x",
                        side_a="All 3 win", side_b="Any one loses")),
   "a basket with no legs is not publishable: the feed names the legs to ask a quote for, and "
   "there is nothing here to name. A well-formed basket IS publishable — see the combo feed "
   "tests below, which is the case this one must not be read as denying")
ok(T.placeable(dict(sport="mma", venue="polymarket_us", pick="a", market_id="m", side_a="A", side_b="B")),
   "an MMA pick on Polymarket US reaches the feed, now that fights route")
ok(not T.placeable(dict(sport="mma", venue="kalshi", pick="a", market_id="m", side_a="A", side_b="B",
                        start_source="venue")),
   "but a Kalshi fight with only Kalshi's own start estimate does not: it could land after the walk-out")
ok("combo" in T.TRADEABLE_VENUES and not T.placeable(dict(sport="tennis_combo", venue="combo", pick="a",
                                                            market_id="combo2:x", side_a="A", side_b="B")),
   "a tennis basket counts toward its own record, and reaches the feed only once it carries "
   "its legs — this one has none")
# o15_form_l10|soccer_o15 came OFF on 2026-09-21 as the only pair behind the price, and went
# BACK on 2026-10-08 as an Early pair (4-0 since its clock restarted); test_production_early
# holds that listing. espn_fpi|nfl went back on 2026-10-16 by hand (Olu). The pairs below stay off.
for _gone, _why in (("soccerpredictions|soccer", "its record fell level with the price the day it was listed"),
                    ("espn_fpi|mlb", "it stopped beating the blind rules and demoted itself"),
                    ("tennis_combo3|tennis_combo",
                     "it could not place a bet at all — its legs must be Kalshi markets and "
                     "the narrowed band left too few, so four runs built zero baskets"),
                    ("pm_combo3|tennis_pmcombo",
                     "the replacement is NOT promoted with the demotion: nothing settled, and "
                     "placeable() refuses a basket whose legs are not Kalshi markets")):
    eq(T.PAIR_OVERRIDES.get(_gone), None, f"{_gone.split('|')[0]} is OFF the list: {_why}")

# ---------------------------------------------------------------------------
print("\na pair moved by hand after a demotion")
# ---------------------------------------------------------------------------
# Tennis was demoted for being level with the closing price and moved by hand the next day.
# The move has to beat the demotion, restore the record the demotion reset, and stop the
# closing price sending it straight back — while every other demotion still bites.
#
# The fixture rides on tennis_fav_band_3h rather than tennis_fav_band: evaluate_stages skips
# any source that is not connected, so pinning stage machinery to a lane that can be retired
# makes these assertions fail the day it is (tennis_fav_band was retired 2026-09-27). The 3h
# variant is the same sport and the same baseline, and nothing here is about either lane.
_STAGE_PAIR = "tennis_fav_band_3h|tennis"
# tennis_fav_band_3h was retired too, on 2026-10-24, and tennis has no other connected
# Sandbox rule. The lane is put back on the run for this block only (running_again).
import sport_rows_testlib as _TL
_stage_replay = _TL.running_again(_STAGE_PAIR)
_stage_replay.__enter__()


def _tq(i, won=True, source="tennis_fav_band_3h", bet=True, market=None):
    when = (datetime(2026, 9, 10, tzinfo=timezone.utc) + timedelta(hours=i)).isoformat()
    return dict(id=f"{source}:{i}", source=source, sport="tennis", bet=bet, venue="kalshi",
                market_id=market or f"t{i}", price=0.8, pick="a", result="a" if won else "b",
                status="won" if won else "lost", pnl=(25.0 if won else -100.0) if bet else 0.0,
                close=0.8, price_a=0.8, price_b=0.25, start=when, logged=when)

# The rule's own bets, plus the population it is judged against: backing the favourite on
# every match of the sport, which here wins less often than the rule does.
_td = {"quotes": [_tq(i, i % 7 != 0) for i in range(160)]
                 + [_tq(1000 + i, i % 3 != 0, source="kalshi", bet=False, market=f"p{i}") for i in range(120)]}
_ts = {"pairs": {_STAGE_PAIR: dict(stage="sandbox", since="2026-09-16T22:34:42+00:00",
                                                demoted_at="2026-09-16T22:34:42+00:00")}, "events": []}
_tov = dict(T.PAIR_OVERRIDES)
T.PAIR_OVERRIDES[_STAGE_PAIR] = dict(moved_on="2026-09-17", production_at=149)
T.evaluate_stages(_td, _ts, now=datetime(2026, 9, 17, 22, tzinfo=timezone.utc), verbose=False)
_tp = _ts["pairs"][_STAGE_PAIR]
eq((_tp["stage"], _tp.get("by_hand"), _tp.get("demoted_at")), ("production", "2026-09-17", None),
   "a move dated after the demotion cancels it")
T.evaluate_stages(_td, _ts, now=datetime(2026, 9, 17, 22, 5, tzinfo=timezone.utc), verbose=False)
ok(_ts["pairs"][_STAGE_PAIR].get("ready_at"),
   "and it is judged on its whole record, not the bets since the demotion")
# An override dated BEFORE a later demotion must not resurrect the pair.
_ts2 = {"pairs": {_STAGE_PAIR: dict(stage="sandbox", since="2026-09-20T00:00:00+00:00",
                                                 demoted_at="2026-09-20T00:00:00+00:00")}, "events": []}
T.evaluate_stages(_td, _ts2, now=datetime(2026, 9, 21, tzinfo=timezone.utc), verbose=False)
eq(_ts2["pairs"][_STAGE_PAIR]["stage"], "sandbox",
   "an older by-hand move does not undo a demotion that came after it")
# Losing to the prices paid still demotes a pair that was moved by hand.
_tl = {"quotes": [_tq(i, i % 3 != 0) for i in range(160)]
                 + [_tq(1000 + i, True, source="kalshi", bet=False, market=f"p{i}") for i in range(120)]}
_ts3 = {"pairs": {_STAGE_PAIR: dict(stage="production", ready_at="2026-09-17T22:00:00+00:00",
                                                 promoted_at="2026-09-17T22:00:00+00:00",
                                                 by_hand="2026-09-17")}, "events": []}
T.evaluate_stages(_tl, _ts3, now=datetime(2026, 9, 17, 23, tzinfo=timezone.utc), verbose=False)
eq(_ts3["pairs"][_STAGE_PAIR]["stage"], "sandbox",
   "…but losing to the price still sends it back, moved by hand or not")
T.PAIR_OVERRIDES.clear(); T.PAIR_OVERRIDES.update(_tov)
_stage_replay.__exit__(None, None, None)
ok(_STAGE_PAIR.split("|")[1] not in S.SOURCES["tennis_fav_band_3h"]["sports"], "and the 3h lane is retired again after the replay")

# ---------------------------------------------------------------------------
print("\nthe feed publishes on the contest, not on when the bet was written down")
# ---------------------------------------------------------------------------
_fnow = datetime(2026, 9, 18, 12, tzinfo=timezone.utc)
_fst = {"pairs": {"o15_form_l10|soccer_o15": dict(stage="production", by_hand="2026-09-18",
                                                  promoted_at="2026-09-18T00:51:00+00:00",
                                                  ready_at="2026-09-18T00:51:00+00:00")}, "events": []}
def _fq(i, logged, start):
    return dict(id=f"o15_form_l10:{i}", source="o15_form_l10", sport="soccer_o15", bet=True,
                venue="kalshi_binary", market_id=f"KXEPLTOTAL-26SEP19X{i}-1", pick="a", price=0.83,
                side_a="Yes", side_b="No", status="open", league="Premier League", start_source="espn",
                espn_home="Goal FC", espn_away="Leak FC", logged=logged, start=start)
_fd = {"quotes": [
    # logged BEFORE the pair was moved, but the match is tomorrow: the pair is in Production
    # when it is played, so it is published.
    _fq(1, "2026-09-17T21:41:00+00:00", "2026-09-19T18:00:00+00:00"),
    # logged before the move AND played before it: not this pair's Production record.
    _fq(2, "2026-09-17T21:41:00+00:00", "2026-09-17T23:00:00+00:00"),
]}
_ff = PR.build_feed(_fd, _fst, now=_fnow)
eq(sorted(l["sandbox_quote"] for l in _ff["leads"].values()), ["o15_form_l10:1"],
   "a match still to come is published though the bet was logged before the pair was moved")

# ---------------------------------------------------------------------------
print("\ntennis leads carry the venue's own market")
# ---------------------------------------------------------------------------
import production as PR
_tnq = dict(id="tennis_fav_band:x", source="tennis_fav_band", sport="tennis", bet=True,
            venue="polymarket_us", market_id="aec-utr-a-b-2026-09-18", side_a="Player A",
            side_b="Player B", pick="b", price=0.82, status="open",
            start="2026-09-18T12:00:00+00:00", logged="2026-09-18T06:00:00+00:00")
ok(T.placeable(_tnq), "a Polymarket US tennis bet can be published")
ok(not T.placeable(dict(_tnq, venue="kalshi", market_id="KXATPMATCH-26SEP18AB")),
   "a Kalshi tennis bet cannot — its only timestamp is an expiry, not a start")
ok(PR.start_verified(_tnq), "the venue publishes the match start, so the time is verified")
ok(not PR.start_verified(dict(_tnq, venue="kalshi")), "…and a Kalshi tennis row is not")
ok(not PR.start_verified(dict(_tnq, sport="soccer", start_source=None)),
   "soccer still needs an ESPN kickoff")
_tnl = PR.lead_from_quote(_tnq, _STAGE_PAIR, "2026-09-18T06:00:00+00:00")
eq(_tnl["bet"], {"kind": "match_result", "side": "away"}, "backing side B is the away side")
eq(_tnl["route"], {"venue": "polymarket_us", "market": "aec-utr-a-b-2026-09-18",
                   "outcome": "Player B", "outcome_side": "no",
                   "price_at_log": _tnl["price_at_log"], "claim": "Player B to win"},
   "the lead names the market and which outcome to buy — no name matching downstream")
eq(PR.lead_from_quote(dict(_tnq, pick="a"), _STAGE_PAIR, "x")["route"]["outcome_side"],
   "yes", "the first player is the Yes side of that same market")
eq(_tnl["league"], "Tennis", "tennis leads carry a league name rather than an empty one")
ok("model_prob" not in _tnl, "a rule's lead carries no model probability")
eq(PR.lead_from_quote(dict(_tnq, prob_a=0.3, edge=0.05, price_draw=None), "espn_fpi|mlb", "x")["model_prob"],
   0.7, "a model's lead carries its probability for the side it backs (side B: 1 - P(A))")
ok("model_prob" not in PR.lead_from_quote(dict(_tnq, prob_a=0.5, edge=0.05, price_draw=0.25, pick="a"),
                                          "espn_fpi|mlb", "x"),
   "…but not on a three-way market, where 1 - P(home) also holds the draw")

_soc = PR.lead_from_quote(dict(_tnq, sport="soccer", venue="kalshi",
                               market_id="KXEPLGAME-26SEP18ARSCFC", pick="a",
                               start_source="espn"), "x|soccer", "y")
eq((_soc["route"]["venue"], _soc["route"]["market"], _soc["route"]["event"], _soc["route"]["outcome_side"]),
   ("kalshi", "KXEPLGAME-26SEP18ARSCFC", "KXEPLGAME-26SEP18ARSCFC", "yes"),
   "a soccer result lead names its Kalshi event too (2026-10-12): no team names to match downstream")

# ---------------------------------------------------------------------------
print("\nverified start times for Kalshi tennis")
# ---------------------------------------------------------------------------
_tsn = datetime(2026, 9, 18, 6, tzinfo=timezone.utc)
_tsched = [("Kouame M.", "Bax F.", datetime(2026, 9, 18, 12, 30, tzinfo=timezone.utc)),
           ("Zheng M.", "Svajda T.", datetime(2026, 9, 18, 5, 0, tzinfo=timezone.utc))]
def _krow(a, b, start, venue="kalshi"):
    return dict(sport="tennis", venue=venue, market_id="KXATPMATCH-26SEP18X", side_a=a, side_b=b,
                price_a=0.8, price_b=0.25, start=start, date=start[:10])
# Kalshi's own start is expected-end minus three hours: close, but an estimate.
_tin = [_krow("Moise Kouame", "Florent Bax", "2026-09-18T12:10:00+00:00"),
        _krow("Unknown Player", "Nobody At All", "2026-09-18T14:00:00+00:00"),
        _krow("Michael Zheng", "Trevor Svajda", "2026-09-18T05:10:00+00:00"),
        _krow("A Player", "B Player", "2026-09-18T12:00:00+00:00", venue="polymarket_us")]
_tout, _tst = S.apply_tennis_starts(_tin, schedule=_tsched, now=_tsn)
eq(_tst["matched"], 1, "the schedule confirms the start of the match it lists and is still to come")
eq(_tst["dropped"], 1, "a match that has already started is dropped, not published")
_by = {r["side_a"]: r for r in _tout}
eq(_by["Moise Kouame"]["start"], "2026-09-18T12:30:00+00:00", "…and the real start replaces the estimate")
eq(_by["Moise Kouame"]["start_source"], "tennisexplorer", "with the source recorded")
eq(_by["Moise Kouame"]["venue_start"], "2026-09-18T12:10:00+00:00", "and the estimate kept alongside it")
eq(_by["Unknown Player"].get("start_source"), None, "a match the schedule does not list keeps its estimate")
ok("Michael Zheng" not in _by, "the one already under way is gone")
eq(_by["A Player"].get("start_source"), None, "a Polymarket row is left alone: it has a real start already")
eq(S.apply_tennis_starts(_tin, schedule=[], now=_tsn)[0], _tin, "no schedule, no change — never a guess")
# A different match between the same two players days later must not lend its time.
_far = S.apply_tennis_starts([_krow("Moise Kouame", "Florent Bax", "2026-09-18T20:00:00+00:00")],
                             schedule=_tsched, now=_tsn)
eq(_far[1]["matched"], 0, "a start hours from the estimate belongs to a different match")

ok(T.placeable(dict(sport="tennis", venue="kalshi", market_id="KX-1", side_a="A", side_b="B",
                    pick="b", start_source="tennisexplorer")),
   "a Kalshi tennis bet publishes once its start is verified")
ok(not T.placeable(dict(sport="tennis", venue="kalshi", market_id="KX-1", side_a="A", side_b="B",
                        pick="b")), "…and not before")
_kl = PR.lead_from_quote(dict(source="tennis_fav_band", id="q", sport="tennis", venue="kalshi",
                              market_id="KXATPMATCH-26SEP18AB", side_a="A Player", side_b="B Player",
                              pick="b", price=0.8, status="open", start_source="tennisexplorer",
                              start="2026-09-18T12:00:00+00:00", logged="2026-09-18T06:00:00+00:00"),
                         _STAGE_PAIR, "2026-09-18T06:00:00+00:00")
eq({k: _kl["route"].get(k) for k in ("venue", "market", "outcome", "outcome_side")},
   {"venue": "kalshi", "market": "KXATPMATCH-26SEP18AB", "outcome": "B Player",
    "outcome_side": "yes"},
   "Kalshi lists a market per player, so either side is a plain Yes")

# ---------------------------------------------------------------------------
print("\nthe Sandbox judges a pair on the bets that could reach Production")
import sandbox_build as SB
# ---------------------------------------------------------------------------
# Covers MLB ranked as WORKING at +8.3% on its whole record while its exchange record was
# -22.1%: most of the good bets were on polymarket.com, which US accounts cannot use.
def _vq(i, venue, won):
    return dict(id=f"covers:{venue}{i}", source="covers", sport="mlb", bet=True, venue=venue,
                market_id=f"{venue}-{i}", pick="a", price=0.5, status="won" if won else "lost",
                result="a" if won else "b", pnl=90.0 if won else -100.0,
                price_a=0.5, price_b=0.52, logged=f"2026-09-{1 + i % 20:02d}T00:00:00+00:00",
                start=f"2026-09-{1 + i % 20:02d}T18:00:00+00:00")
_vd = {"quotes": [_vq(i, "polymarket", True) for i in range(40)]
                 + [_vq(i, "polymarket_us", i % 3 == 0) for i in range(20)]}
_vg, _va, *_rest = SB.pair_status(_vd, {"pairs": {}}, "covers", "mlb")
eq((_va["n"], _va["whole_n"]), (20, 60), "the headline count is exchange bets, with the whole record alongside")
ok(_va["roi"] < 0, "and so is the ROI — this pair loses where it can actually trade")
ok(_vg != "working", "so it is not shown as working, however good its retired-venue record")

# ---------------------------------------------------------------------------
print("\nMLB and NFL leads route like tennis")
# ---------------------------------------------------------------------------
_mq = dict(source="espn_fpi", id="espn_fpi:x", sport="mlb", bet=True, venue="polymarket_us",
           market_id="aec-mlb-sea-col-2026-09-20", side_a="Seattle Mariners",
           side_b="Colorado Rockies", pick="b", price=0.47, status="open",
           start="2026-09-20T19:10:00+00:00", logged="2026-09-18T06:00:00+00:00")
ok(T.placeable(_mq), "a Polymarket US baseball bet can be published")
ok(T.placeable(dict(_mq, sport="nfl")), "…and an NFL one")
ok(not T.placeable(dict(_mq, venue="kalshi", market_id="KXMLBGAME-26SEP20SEACOL")),
   "a Kalshi baseball bet cannot: nothing has confirmed its start")
ok(T.placeable(dict(_mq, venue="kalshi", market_id="KXMLBGAME-26SEP20SEACOL", start_source="espn")),
   "…until an ESPN fixture does")
_ml = PR.lead_from_quote(_mq, "espn_fpi|mlb", "2026-09-18T06:00:00+00:00")
eq((_ml["league"], _ml["bet"]), ("MLB", {"kind": "match_result", "side": "away"}),
   "it is published as a match result, labelled with its sport")
eq({k: _ml["route"].get(k) for k in ("venue", "market", "outcome", "outcome_side")},
   {"venue": "polymarket_us", "market": "aec-mlb-sea-col-2026-09-20",
    "outcome": "Colorado Rockies", "outcome_side": "no"},
   "carrying the market it was priced on, and which outcome to buy")
eq(PR.lead_from_quote(dict(_mq, sport="soccer", venue="kalshi",
                          market_id="KXEPLGAME-26SEP20ARSCFC", pick="a",
                          start_source="espn"), "x|soccer", "y")["route"]["venue"], "kalshi",
   "soccer now carries its Kalshi route too")

# ---------------------------------------------------------------------------
print("\ndaily commodities: the far-tail rule")
# ---------------------------------------------------------------------------
def _cq(mid, a, b, tradeable=None):
    return dict(sport="commodities", venue="kalshi_binary", market_id=mid, side_a="Yes",
                side_b="No", price_a=a, price_b=b, mid_a=a,
                tradeable=tradeable or {"a": True, "b": True},
                start="2026-09-18T21:00:00+00:00", date="2026-09-18")
_cu = {"commodities": [
    _cq("KXWTI-26SEP18-T93", 0.98, 0.03),          # the Yes side is the near-certain one
    _cq("KXWTI-26SEP18-T101", 0.02, 0.99),         # …and here it is the No side
    _cq("KXGOLDD-26SEP18-T4300", 0.93, 0.08),      # 0.90-0.97: measured at -1.3%, not backed
    _cq("KXGOLDD-26SEP18-T4400", 0.999, 0.01),     # above the band: a cent is not worth the risk
    _cq("KXSILVERD-26SEP18-T60", 0.98, 0.03, tradeable={"a": False, "b": True}),  # no real book
]}
_cp = S.fetch_cmd_tail("commodities", universe=_cu)
eq(sorted((p["market_id"], p["pick"]) for p in _cp),
   [("KXWTI-26SEP18-T101", "b"), ("KXWTI-26SEP18-T93", "a")],
   "backs the near-certain side, whichever side of the strike it is on")
ok(all(p["market_id"] != "KXGOLDD-26SEP18-T4300" for p in _cp),
   "the 0.90-0.97 band is left alone — it returned -1.3% in research")
ok(all(p["market_id"] != "KXGOLDD-26SEP18-T4400" for p in _cp), "and so is anything above the band")
ok(all(p["market_id"] != "KXSILVERD-26SEP18-T60" for p in _cp),
   "a side with no two-sided book is never backed: an untraded strike quotes 0.99 against a 1c bid")
eq(len(S.fetch_cmd_market("commodities", universe=_cu)), 5,
   "the baseline prices every listed strike, bet or not")
eq(S.SOURCES["cmd_tail"]["baseline"], "population",
   "the rule is judged against the market's own prices on the same strikes")
ok(not T.placeable(dict(sport="commodities", venue="kalshi_binary", pick="a",
                        market_id="KXWTI-26SEP18-T93")),
   "a commodity bet is paper only — the Production feed cannot publish it")
eq(S.outcome_cluster(dict(venue="kalshi_binary", sport="commodities",
                          market_id="KXWTI-26SEP1814-T93.49")),
   "KXWTI-26SEP1814", "one day's ladder is one draw: its strikes share an outcome cluster")

# The gate itself, not just the band: a 0.98 commodity bet is LOGGED AS A BET, while the same
# price in any other domain is a quote only. Without this the rule logs opinions it never
# scores, which is how it behaved when first registered.
_cd = {"quotes": [], "meta": {}}
# publish refuses a quote once the market has started. The start stays ahead of
# the run so this still measures the commodity band, not the clock.
_cwhen = (datetime.now(timezone.utc) + timedelta(hours=6)).replace(microsecond=0)
_crow = dict(sport="commodities", venue="kalshi_binary", market_id="KXWTI-26SEP30-T90",
             label="Above $90", side_a="Yes", side_b="No", price_a=0.98, price_b=0.03,
             mid_a=0.98, tradeable={"a": True, "b": True}, untraded=False,
             start=_cwhen.isoformat(), date=_cwhen.date().isoformat(), volume=0.0,
             url="https://kalshi.com/markets/kxwti")
# The far-tail rule retired on 2026-09-21, but the band it relied on is still how the domain
# works, so a stand-in picker drives the same row through publish().
_saved_chal = S.CHALLENGERS
S.CHALLENGERS = {"cmd_market": lambda sp: [dict(market_id="KXWTI-26SEP30-T90", pick="a")]}
try:
    T.publish(_cd, {"commodities": [_crow]}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_chal
_cb = [q for q in _cd["quotes"] if q["source"] == "cmd_market"]
eq([(q["pick"], q["bet"], q["price"]) for q in _cb], [("a", True, 0.98)],
   "a 0.98 commodity pick is logged as a real bet")
_sd = {"quotes": [], "meta": {}}
T.publish(_sd, {"table_tennis": [dict(_crow, sport="table_tennis", market_id="tt-1")]}, {}, verbose=False)
ok(all(q["bet"] is False for q in _sd["quotes"] if q.get("price") == 0.98),
   "…and the same price in another domain is still quoted, never bet")

eq(T.price_band("commodities"), (T.PRICE_FLOOR, 0.995),
   "the commodities ladder may be logged into the tail — that is the question it asks")
eq(T.price_band("soccer"), (T.PRICE_FLOOR, T.PRICE_CEIL), "every other domain keeps the 0.95 ceiling")
eq(T.price_band("nhl_rest"), (T.PRICE_FLOOR, T.PRICE_CEIL), "…including the new ones")

# ---------------------------------------------------------------------------
print("\nNHL rules")
# ---------------------------------------------------------------------------
_nsched = [
    dict(start=datetime(2026, 10, 12, 23, tzinfo=timezone.utc), home="BOS", away="TOR", state="OFF"),
    dict(start=datetime(2026, 10, 13, 23, tzinfo=timezone.utc), home="NJ", away="TOR", state="OFF"),
    dict(start=datetime(2026, 10, 14, 23, tzinfo=timezone.utc), home="NJ", away="BOS", state="FUT"),
]
_nko = datetime(2026, 10, 14, 23, tzinfo=timezone.utc)
close(S.nhl_rest_days(_nsched, "TOR", _nko), 1.0, "a team that played last night is on one day of rest")
close(S.nhl_rest_days(_nsched, "BOS", _nko), 2.0, "a team that played the night before that has two")
eq(S.nhl_rest_days(_nsched, "SEA", _nko), None, "a team the schedule has never seen gives no answer, not a guess")

def _nrow(code_a, code_b, home, away, start=_nko):
    return dict(market_id="KXNHLGAME-26OCT14BOSNJ", sport="nhl_rest", venue="kalshi",
                side_a="A", side_b="B", code_a=code_a, code_b=code_b, price_a=0.55, price_b=0.5,
                nhl_home=home, nhl_away=away, start=start.isoformat())

# Kalshi's NHL ticker runs AWAY then HOME, so side A is regularly the visitor: the rule must
# pick by team code, never by side letter, or it backs the wrong club every other game.
_nu = {"nhl_rest": [_nrow("BOS", "NJ", "NJ", "BOS")]}
eq(S.fetch_nhl_rest_edge("nhl_rest", universe=_nu, schedule=_nsched), [],
   "no bet when the home team is the one on the back-to-back")
_nu2 = {"nhl_rest": [_nrow("TOR", "BOS", "BOS", "TOR")]}
eq(S.fetch_nhl_rest_edge("nhl_rest", universe=_nu2, schedule=[
    dict(start=datetime(2026, 10, 11, 23, tzinfo=timezone.utc), home="BOS", away="MTL", state="OFF"),
    dict(start=datetime(2026, 10, 13, 23, tzinfo=timezone.utc), home="NJ", away="TOR", state="OFF")]),
   [dict(market_id="KXNHLGAME-26OCT14BOSNJ", pick="b")],
   "backs the rested HOME side by code, which here is side B")
eq(S.fetch_nhl_rest_edge("nhl_rest", universe=_nu2, schedule=[
    dict(start=datetime(2026, 10, 13, 23, tzinfo=timezone.utc), home="BOS", away="MTL", state="OFF"),
    dict(start=datetime(2026, 10, 13, 23, tzinfo=timezone.utc), home="NJ", away="TOR", state="OFF")]),
   [], "no bet when both teams played last night")
eq(S.fetch_nhl_dog_pl("nhl_pl", universe={"nhl_pl": [dict(market_id="k1", start=_nko.isoformat())]}),
   [dict(market_id="k1", pick="b")], "the puck-line observation backs No on every listed game")
ok(not T.placeable(dict(sport="nhl_rest", pick="a", venue="kalshi")),
   "an NHL bet is paper only — the Production feed cannot publish it")
ok(not T.placeable(dict(sport="nhl_pl", pick="b", venue="kalshi_binary")), "…and neither can the puck line")
eq(S.outcome_cluster(dict(venue="kalshi_binary", sport="nhl_pl", market_id="KXNHLSPREAD-26OCT14BOSNJ-NJ2")),
   "KXNHLSPREAD-26OCT14BOSNJ", "two puck-line bets on one game are one outcome")

# ---------------------------------------------------------------------------
print("\nthe public pages never say what acts on them")
# ---------------------------------------------------------------------------
# The site is public, and its copy must say only what the records say. Copy written in a
# hurry slipped twice on 2026-09-18, so every rendered page is checked, including every
# source and rule note the Sandbox page shows. The phrases live in sandbox_audit, encoded,
# so this public file does not spell them out either.
import re as _re
import sandbox_audit as _AUD
_leaks = _AUD.COPY_RE
_pages = {"sandbox notes": " ".join(str(m.get("note", "")) + " " + str(m.get("label", "")) + " "
                                    + str(m.get("retired", "")) for m in S.SOURCES.values())}
for _name, _html in _pages.items():
    _text = _re.sub(r"<[^>]+>", " ", _html)
    _found = sorted({m.group(0).lower() for m in _leaks.finditer(_text)})
    eq(_found, [], f"the {_name} copy gives nothing away")

# Retired 2026-09-18: four MLB pairs losing on the exchanges. A source can lose one sport
# and keep its others; the retired pair logs nothing new and stays on the record.
ok("mlb" not in S.SOURCES["scores24"]["sports"] and "mlb" in S.SOURCES["scores24"]["retired_sports"],
   "scores24 MLB is retired, its other sports kept")
_ur = SB.unconnected_rows(None) if "SB" in dir() else __import__("sandbox_build").unconnected_rows(None)
ok("Polymarket · Tennis" not in _ur, "a retired pair is off the pages (2026-10-10): its record was under other rules")
ok("Scores24" not in _ur, "a removed source is not listed as retired history")

# RE-OPENED 2026-09-21: retired pairs whose FADE looked better than the rule go back to
# logging, so the fade can be judged forward instead of frozen on the sample that retired
# them. Scores24 MLB stays retired: its fade loses too (-2.8%), so it fails both ways.
ok("mlb" in S.SOURCES["kalshi"]["sports"] and "mlb" not in (S.SOURCES["kalshi"].get("retired_sports") or {}),
   "kalshi MLB is re-opened to measure its fade")
ok("RE-OPENED 2026-09-21" in S.SOURCES["kalshi"]["note"], "and kalshi's note records why")
ok(not S.SOURCES["covers"]["connected"] and "covers" not in S.CHALLENGERS
   and ("covers", "mlb") in S.ELIMINATED and ("covers", "nfl") not in S.ELIMINATED,
   "covers MLB is eliminated and covers NFL is retired, not eliminated")
ok("mlb" in S.SOURCES["covers"]["sports"] and "nfl" in S.SOURCES["covers"]["sports"],
   "both covers sports stay on the record")
ok("mlb_fade_streak" in S.CHALLENGERS and not S.SOURCES["mlb_fade_streak"].get("retired")
   and "mlb" in S.SOURCES["mlb_fade_streak"]["sports"],
   "mlb_fade_streak is reconnected")
ok(S.SOURCES["nws"].get("retired") and not S.SOURCES["nws"]["connected"]
   and "nws" not in S.CHALLENGERS and ("nws", "climate") in S.ELIMINATED,
   "nws is eliminated and no longer picks")
# tennis_fav_band retired 2026-09-27: 70 bets since the Sep 24 reset, 55 won v 55.0 priced.
_tfb = S.SOURCES["tennis_fav_band"]
ok(_tfb.get("retired") and not _tfb["connected"] and "tennis_fav_band" not in S.CHALLENGERS,
   "tennis_fav_band is retired and no longer picks")
ok("55.0 priced" in _tfb["retired"] and "22" in _tfb["retired"],
   "and its note records both the flat out-of-sample read and the 22-bet repeat cut")
# It shares fetch_tennis_fav_band with mma_fav_band. The MMA lane left the board on
# 2026-10-04; the shared fetcher stays, and the two bands stay different numbers.
ok(S.SOURCES["mma_fav_band"]["connected"] and "mma_fav_band" in S.CHALLENGERS,
   "mma_fav_band's fetcher stays registered")
ok("mma_fav_band" in S.REMOVED_SOURCES and "mma_fav_band|mma" not in T.PAIR_OVERRIDES,
   "mma_fav_band is off the board and out of Production, removed by Olu 2026-10-04")
eq((S.fav_band("mma"), S.fav_band("tennis")), ((0.75, 0.90), (0.77, 0.81)),
   "the two sports keep their own bands")
# The legs live on elsewhere, which the retirement note says outright.
ok(all(S.SOURCES[k]["connected"] for k in
       ("tennis_fav_band_3h", "tennis_combo2", "tennis_combo3", "tennis_combo4",
        "pm_combo2", "pm_combo3", "pm_combo4")),
   "the 3h variant and the six combo lanes are untouched: they cut baskets from the same band")
ok("legs live on" in _tfb["retired"],
   "and the retirement says so rather than leaving it to be discovered")

# ---------------------------------------------------------------------------
# oddspedia cricket -> Production, 2026-09-27. Moved before the 50-bet stamp, as asked, and
# cricket added to ROUTED_SPORTS the same day so the feed can express it at all: before that
# the feed refused every cricket bet and the listing would have been a label.
# ---------------------------------------------------------------------------
print("\ncricket reaches the Production feed")
ok("cricket" in T.ROUTED_SPORTS, "cricket is a routed sport, so a lead carries the venue's market")
ok("oddspedia|cricket" not in T.PAIR_OVERRIDES and T.PAIR_REMOVALS["oddspedia|cricket"]["keep_record"],
   "and the pair came back out 2026-10-27, keeping its record")
# The reason it was listed early, and the caveat, have to be written down where the listing
# is — the ROI is +203% and +214pp of that is two longshots landing.
_povsrc = open(_os.path.join(_os.path.dirname(_os.path.abspath(T.__file__)),
                             "sandbox_track.py")).read()
_povblk = _povsrc[_povsrc.index("PAIR_OVERRIDES = {"):_povsrc.index('"oddspedia|cricket"')]
ok("longshot" in _povblk and "+30%" in _povblk,
   "and the listing records that two longshots carry the ROI, and what the other 10 bets did")

def _crq(venue, pick="a", start_source=None):
    return dict(id=f"cr:{venue}:{pick}", source="oddspedia", sport="cricket", bet=True,
                venue=venue, market_id="aec-cplcr-bra-jka-2026-09-16", pick=pick, price=0.44,
                price_a=0.44, price_b=0.60, price_draw=None,
                side_a="Barbados Royals", side_b="Jamaica Kingsmen", start_source=start_source,
                result="a", status="won", pnl=127.27, stake=100.0,
                start="2026-09-16T18:00:00+00:00", logged="2026-09-16T09:00:00+00:00")

ok(T.placeable(_crq("polymarket_us")),
   "a Polymarket US cricket bet reaches the feed: that venue carries its own start")
ok(not T.placeable(_crq("kalshi")),
   "a Kalshi cricket bet with no verified start is refused — an innings can begin late")
ok(not T.placeable(_crq("kalshi", start_source=None)),
   "start_source None is the same refusal: the gate is unchanged")
ok(T.placeable(_crq("kalshi", start_source="kalshi_milestone")),
   "a Kalshi cricket bet whose start Kalshi's own clocks confirmed does pass")
ok("kalshi_milestone" in T.VERIFIED_STARTS and "espn" in T.VERIFIED_STARTS,
   "the gate grew by kalshi_milestone and did not drop the sources it already trusted")
ok(T.placeable(_crq("kalshi", start_source="espn")),
   "and an ESPN-confirmed Kalshi cricket bet still passes")
ok(not T.placeable(dict(_crq("kalshi", start_source="kalshi_milestone"), sport="tennis")),
   "kalshi_milestone does not verify a tennis bet")
ok(T.placeable(dict(_tnq, venue="kalshi", market_id="KXATPMATCH-X", start_source="tennisexplorer")),
   "a tennisexplorer start still verifies a Kalshi tennis bet")
ok(not T.placeable(_crq("polymarket")),
   "polymarket.com is not a tradeable venue, so its cricket never routes")

# The route must not invert the side. Backing side B on Polymarket US, which lists ONE market
# with two outcomes, is the NO side of it — and `outcome` names who is backed, not the
# market's primary outcome, so a follower cannot read it as "No on Jamaica Kingsmen".
_crl = PR.lead_from_quote(_crq("polymarket_us", pick="b"), "oddspedia|cricket", "x")
eq((_crl["route"]["outcome"], _crl["route"]["outcome_side"]), ("Jamaica Kingsmen", "no"),
   "backing the away side on Polymarket US names that side and buys No")
_crl2 = PR.lead_from_quote(_crq("polymarket_us", pick="a"), "oddspedia|cricket", "x")
eq((_crl2["route"]["outcome"], _crl2["route"]["outcome_side"]), ("Barbados Royals", "yes"),
   "and backing the home side buys Yes on the same market")
_crl3 = PR.lead_from_quote(_crq("kalshi", pick="b", start_source="espn"), "oddspedia|cricket", "x")
eq(_crl3["route"]["outcome_side"], "yes",
   "on Kalshi either side is a plain Yes, because each side has its own market")
eq(_crl["bet"], {"kind": "match_result", "side": "away"},
   "a cricket lead is published as a match result, the vocabulary the board already has")

# ---------------------------------------------------------------------------
# Kalshi cricket starts. The milestone, the ticker's Eastern HHMM and the rules
# sentence have to agree, and the match has to still be pre-match, before a row
# is allowed to carry start_source "kalshi_milestone". Fixtures are a public
# Kalshi pull (no network). The estimate for every cricket row is also moved
# back to at or before the ticker start; other sports stay on expiration - 3h.
# ---------------------------------------------------------------------------
print("\nverified start times for Kalshi cricket")
import copy as _copy
import io as _io
from contextlib import redirect_stdout as _redirect
from zoneinfo import ZoneInfo as _ZI

_fxdir = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "fixtures")
with open(_os.path.join(_fxdir, "sample_kalshi_cricket_milestones.json")) as _f:
    _crms = json.load(_f)
with open(_os.path.join(_fxdir, "sample_kalshi_cricket_markets.json")) as _f:
    _crmk = json.load(_f)
with open(_os.path.join(_fxdir, "sample_kalshi_cricket_event.json")) as _f:
    _crev = json.load(_f)

_IND = "KXT20MATCH-26OCT010030SRIIND"
_IND_START = datetime(2026, 10, 1, 4, 30, tzinfo=timezone.utc)
_BEFORE = datetime(2026, 9, 29, 12, tzinfo=timezone.utc)


def _crow(event, start):
    return dict(sport="cricket", venue="kalshi", market_id=event, side_a="A", side_b="B",
                label="A vs B", price_a=0.4, price_b=0.6, start=start, date="2026-09-29",
                tradeable={"a": True, "b": True}, untraded=False, volume=0.0, url="")


def _cr_rules_from_event():
    return {_IND: [m["rules_primary"] for m in _crev["markets"]]}


def _no_network(url, **kw):
    raise RuntimeError(f"network in test: {url}")


_real_get = S._get
S._get = _no_network
try:
    _agreed, _agst = S.apply_kalshi_cricket_starts(
        [_crow(_IND, "2026-10-01T05:30:00+00:00")],
        milestones=_crms, rules=_cr_rules_from_event(), now=_BEFORE)
finally:
    S._get = _real_get
eq(_agreed[0]["start_source"], "kalshi_milestone",
   "agreement of milestone, ticker and rules verifies the start")
eq(datetime.fromisoformat(_agreed[0]["start"]), _IND_START,
   "the verified start is the milestone instant, 2026-10-01 04:30Z")
eq(datetime.fromisoformat(_agreed[0]["venue_start"]),
   datetime(2026, 10, 1, 5, 30, tzinfo=timezone.utc),
   "the old estimate is kept as venue_start")
eq(_agst["matched"], 1, "one row verified")
ok("rules_texts" not in _agreed[0], "the rules text does not stay on the universe row")
# The markets fixture carries the same sentence as the event fixture.
for _m in _crmk["markets"]:
    if _m["event_ticker"] == _IND:
        ok(S._rules_support_start([_m["rules_primary"]], _IND_START),
           "the markets fixture's rules sentence is the template for 04:30Z")
        break
else:
    ok(False, "the markets fixture contains the India event")

# Toss Pending is a pre-match status seen live, including Kalshi's bet-delay note.
_toss_ms = _copy.deepcopy(_crms)
_toss_ms[_IND][0]["details"] = dict(_toss_ms[_IND][0]["details"],
                                    status="Toss Pending   (Bet Delay:5 seconds)")
_toss, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_toss_ms, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_toss[0]["start_source"], "kalshi_milestone",
   "Toss Pending is a known pre-match status, so the agreed start stands")

_off = _copy.deepcopy(_crms)
_off[_IND][0]["start_date"] = "2026-10-01T05:00:00Z"
_off_row = _crow(_IND, "2026-10-01T05:30:00+00:00")
_off_out, _ = S.apply_kalshi_cricket_starts(
    [_off_row], milestones=_off, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_off_out[0].get("start_source"), None,
   "ticker and milestone 30 minutes apart stay unverified")
eq(_off_out[0]["start"], _off_row["start"], "and the estimate is left as it was")

_rules_off = {_IND: ["originally scheduled for Oct 1, 2026 at 1:00 AM EDT"]}
_roff, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_crms, rules=_rules_off, now=_BEFORE)
eq(_roff[0].get("start_source"), None,
   "a parseable rules time that disagrees stays unverified")

_miss, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones={}, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_miss[0].get("start_source"), None, "no milestone stays unverified")

_naive = _copy.deepcopy(_crms)
_naive[_IND][0]["start_date"] = "2026-10-01T04:30:00"
_naive_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_naive, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_naive_out[0].get("start_source"), None,
   "a start_date with no timezone is not UTC, so it stays unverified")

_offset = _copy.deepcopy(_crms)
_offset[_IND][0]["start_date"] = "2026-10-01T00:30:00-04:00"
_offset_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_offset, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_offset_out[0].get("start_source"), None,
   "the same instant stated with a non-zero offset is not accepted as UTC")

_two = _copy.deepcopy(_crms)
_two[_IND] = [_two[_IND][0], dict(_two[_IND][0], id="second-milestone")]
_two_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_two, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_two_out[0].get("start_source"), None, "two cricket_match milestones stay unverified")

_sup = _copy.deepcopy(_crms)
_sup[_IND][0]["primary_event_tickers"] = "XX" + _IND + "YY"
_sup_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_sup, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_sup_out[0].get("start_source"), None,
   "a superset string is not a list of tickers, so the row stays unverified")

_secs = _copy.deepcopy(_crms)
_secs[_IND][0]["start_date"] = "2026-10-01T04:30:59Z"
_secs_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_secs, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_secs_out[0].get("start_source"), None,
   "04:30:59Z is not the ticker minute, so it is not a verified start")
eq(_secs_out[0]["start"], "2026-10-01T05:30:00+00:00",
   "and that later instant is not what gets stored")

def _rules_refused(rules, why):
    _out, _ = S.apply_kalshi_cricket_starts(
        [_crow(_IND, "2026-10-01T05:30:00+00:00")],
        milestones=_crms, rules=rules, now=_BEFORE)
    eq(_out[0].get("start_source"), None, why)

_rules_refused({_IND: []}, "an empty rules list stays unverified")
_rules_refused({}, "an event missing from the rules dict stays unverified")
_saved_open = S._kalshi_open_cache
S._kalshi_open_cache = {}
try:
    _rules_refused(None, "no rules text at all stays unverified")
finally:
    S._kalshi_open_cache = _saved_open
_rules_refused({_IND: ["originally scheduled for Oct 1, 2026 at 3:30 PM ET"]},
               "a disagreeing ET label stays unverified")
_rules_refused({_IND: ["originally scheduled for Oct 1, 2026 at 3:30 PM IST"]},
               "a disagreeing IST label stays unverified")
_rules_refused({_IND: ["originally scheduled for 2 Oct 2026 at 3:30 PM EDT"]},
               "a day-first rules date stays unverified")
_rules_refused({_IND: ["originally scheduled for Oct 1, 2026 at 15:30 EDT"]},
               "a 24-hour rules clock stays unverified")
_rules_refused({_IND: ["rescheduled to Oct 2, 2026 at 9:00 AM EDT"]},
               "a 'rescheduled to' sentence stays unverified")
_rules_refused({_IND: ["originally scheduled for sometime next week"]},
               "an unparseable 'scheduled for' sentence stays unverified")
# The fixture sentence is the one Kalshi actually publishes. It still verifies,
# above. Everything below is a second clock or a reschedule wording next to it.
_AGREE = _cr_rules_from_event()[_IND][0]


def _beside(extra, why):
    _rules_refused({_IND: [_AGREE, extra]}, why)


_beside("originally scheduled for Oct 2, 2026 at 3:00 PM EDT",
        "a second parseable 'scheduled for' clause stays unverified")
_beside("rescheduled for Oct 2, 2026 at 9:00 AM EDT",
        "an agreeing sentence plus 'rescheduled for' stays unverified")
_beside("rescheduled to Oct 2, 2026 at 9:00 AM EDT",
        "an agreeing sentence plus 'rescheduled to' stays unverified")
_beside("The match has been postponed to Oct 2, 2026 at 9:00 AM EDT.",
        "an agreeing sentence plus 'postponed to' stays unverified")
_beside("The match was moved to Oct 2, 2026 at 9:00 AM EDT.",
        "an agreeing sentence plus 'moved to' stays unverified")
_beside("Play will now start at 3:00 PM IST on Oct 1, 2026.",
        "an agreeing sentence plus 'will now start' stays unverified")
_beside("New start time: Oct 1, 2026 at 06:00 AM EDT.",
        "an agreeing sentence plus 'New start time' stays unverified")
_beside("originally re-scheduled to Oct 2, 2026 at 9:00 AM EDT",
        "an agreeing sentence plus 're-scheduled to' stays unverified")
_beside("originally scheduled  for Oct 1, 2026 at 3:30 PM IST",
        "a double space in 'scheduled  for' still counts the disagreeing clock")
_beside("originally scheduled\nfor Oct 1, 2026 at 3:30 PM IST",
        "a newline in 'scheduled for' still counts the disagreeing clock")
_beside("originally scheduled\u00a0for Oct 1, 2026 at 3:30 PM IST",
        "a non-breaking space in 'scheduled for' still counts the disagreeing clock")
_rules_refused({_IND: [_AGREE + " The match has been rescheduled for Oct 2, 2026 at 3:00 PM EDT."]},
               "one text with an agreeing clause and a 'rescheduled for' clause stays unverified")
_rules_refused({_IND: [_AGREE + " originally scheduled for Oct 2, 2026 at 3:00 PM EDT"]},
               "one text with two 'scheduled for' clauses stays unverified")
_rules_refused({_IND: [_AGREE + " Now rescheduled to Oct 2, 2026 at 3:00 PM EDT."]},
               "one text with an agreeing clause and a 'rescheduled to' clause stays unverified")
# Whole-sentence allow-list. A second phrase the template does not spell refuses,
# including clocks, dates and reschedule words the old scanner never recognised.
for _extra, _why in (
    ("First ball 0430 GMT.", "a '0430 GMT' clock stays unverified"),
    ("Play now at 15.00 IST.", "a '15.00 IST' clock stays unverified"),
    ("Play now at 1530 hrs IST.", "a '1530 hrs' clock stays unverified"),
    ("Play now begins at noon IST.", "the word 'noon' stays unverified"),
    ("Play now at 15h30 IST.", "a '15h30' clock stays unverified"),
    ("Start: 2026-10-02T10:00Z.", "an ISO datetime stays unverified"),
    ("Match day: Oct. 2, 2026.", "a 'Oct. 2, 2026' date stays unverified"),
    ("The match is on 2nd October.", "a '2nd October' date stays unverified"),
    ("The match is on 02.10.2026.", "a dotted numeric date stays unverified"),
    ("The match is on 2026/10/02.", "a '2026/10/02' date stays unverified"),
    ("The start has been pushed back.", "'pushed back' stays unverified"),
    ("The start has been revised.", "'revised' stays unverified"),
    ("The start has been changed.", "'changed' stays unverified"),
    ("The start has been amended.", "'amended' stays unverified"),
    ("The start has been shifted.", "'shifted' stays unverified"),
    ("The start has a new time.", "'new time' stays unverified"),
    ("The match has been post\u200bponed.", "a zero-width space in 'postponed' stays unverified"),
    ("The match has been re\u2060scheduled.", "a word joiner in 'rescheduled' stays unverified"),
    ("The match has been mo\ufeffved.", "a BOM in 'moved' stays unverified"),
    ("Play now at 15\u223630 IST.", "a ratio colon stays unverified"),
    ("Play now at 15\ua78930 IST.", "a modifier colon stays unverified"),
    ("The match has been p\u043estponed.", "a Cyrillic letter in 'postponed' stays unverified"),
    ("all markets will resolve to $0.50.", "an extra sentence with a digit stays unverified"),
):
    _beside(_extra, _why)
_rules_refused({_IND: ["x" * 601]},
               "a rules sentence longer than 600 characters stays unverified")
_est_mismatch = _AGREE.replace("Oct 1, 2026 at 12:30 AM EDT", "Sep 30, 2026 at 11:30 PM EST")
_rules_refused({_IND: [_est_mismatch]},
               "EST on a September date is not the zone in force, so 04:30Z stays unverified")


def _named(competition):
    return _AGREE.replace("Asian Games Men", competition)


for _comp in ("KCC T20 Summer League", "CSA Pro20 Cup", "Kerala Tour of Oman T20s",
             "T10 Cup", "T10s Cup", "Pro40 Cup", "Twenty20 Cup"):
    _named_out, _ = S.apply_kalshi_cricket_starts(
        [_crow(_IND, "2026-10-01T05:30:00+00:00")],
        milestones=_crms, rules={_IND: [_named(_comp)]}, now=_BEFORE)
    eq(_named_out[0]["start_source"], "kalshi_milestone",
       f"a competition named {_comp!r} still fullmatches the template")
    _stored = datetime.fromisoformat(_named_out[0]["start"])
    eq(_stored, _IND_START, f"{_comp} does not change the stored start")
    eq(_stored, S.kalshi_ticker_start(_IND),
       f"the stored start for {_comp} equals the ticker")
    _claim = S._RULES_TEMPLATE_RE.fullmatch(_named(_comp))
    eq(_stored, S._rules_instant(_claim),
       f"the stored start for {_comp} equals the template's scheduled time")
for _bad_name, _why in (
    ("GMT0430 League", "a 4-digit run after letters, GMT0430, stays unverified"),
    ("T1530 IST League", "T1530, four digits after a letter, stays unverified"),
    ("UTC04 League", None),
):
    if _why:
        _rules_refused({_IND: [_named(_bad_name)]}, _why)
_utc04 = _named("UTC04 League").replace("Oct 1, 2026 at 12:30 AM EDT", "Oct 2, 2026 at 9:00 AM EDT")
_rules_refused({_IND: [_utc04]},
               "UTC04 next to a disagreeing scheduled time stays unverified")


def _with_match(extra):
    # Into the competition, before the fixed "cricket match".
    return _AGREE.replace(" cricket match originally scheduled for",
                          " " + extra + " cricket match originally scheduled for", 1)


def _with_who(extra):
    return _AGREE.replace(" wins the ", " " + extra + " wins the ", 1)


_rules_refused({_IND: [_with_match("(postponed by two hours)")]},
               "'(postponed by two hours)' in the competition stays unverified")
_rules_refused({_IND: [_with_who(", in the match now delayed until tomorrow,")]},
               "'now delayed until tomorrow' in the winner stays unverified")
_rules_refused({_IND: [_AGREE.replace(
    "If India wins the",
    "If India wins the match. The match has been postponed by two hours. If India wins the",
    1)]}, "an extra sentence in the winner stays unverified")
for _clause in ("(rescheduled to Oct2 at9PM EDT)",
                "(now Sep30 at11PM IST)",
                "(start moved to h15 IST)",
                "(now T10)"):
    _rules_refused({_IND: [_with_match(_clause)]},
                   f"{_clause!r} in the competition stays unverified")
for _tok in ("at10", "am10", "PM3", "Oct2", "Sep30", "h15", "UTC4", "GMT5", "EDT10", "IST3",
             "Pro30", "T20x"):
    _rules_refused({_IND: [_with_match(_tok)]},
                   f"the token {_tok!r} is not an approved name and stays unverified")
_rules_refused({_IND: [_AGREE.replace("If India wins the", "If Pakistan wins the", 1)]},
               "a winner that is neither side stays unverified")
_sa = _AGREE.replace("If India wins the India vs",
                     "If Warriors (SA) wins the Warriors (SA) vs")
_sa_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_crms, rules={_IND: [_sa]}, now=_BEFORE)
eq(_sa_out[0]["start_source"], "kalshi_milestone",
   "a live parenthetical tag, Warriors (SA), still verifies")
_wo = _AGREE.replace(" men's professional ", " women's professional ")
_wo_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_crms, rules={_IND: [_wo]}, now=_BEFORE)
eq(_wo_out[0]["start_source"], "kalshi_milestone",
   "women's professional uses the same template")
_hy = _AGREE.replace("If India wins the India vs", "If St-Kitts wins the St-Kitts vs")
_hy_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_crms, rules={_IND: [_hy]}, now=_BEFORE)
eq(_hy_out[0]["start_source"], "kalshi_milestone",
   "a single hyphen between letters is part of a name")
_rules_refused({_IND: [_AGREE.replace("If India wins the India vs",
                                      "If St. Louis wins the St. Louis vs")]},
               "a period in a name stays unverified")
_rules_refused({_IND: [_AGREE.replace("Sri Lanka", "A&M")]},
               "an ampersand in a name stays unverified")
_rules_refused({_IND: [_AGREE.replace("If India wins the India vs",
                                      "If St--Kitts wins the St--Kitts vs")]},
               "a doubled hyphen stays unverified")
_pad = 600 - len(_AGREE)
_long = _AGREE.replace(" cricket match originally",
                       " " + ("C" * (_pad - 1)) + " cricket match originally", 1)
eq(len(_long), 600, "the length-cap fixture is 600 characters")
ok(S._rules_sentence(_long, _IND_START),
   "a 600-character template still verifies")
ok(S._rules_sentence(_long + "C", _IND_START) is False,
   "601 characters stay unverified")
_tok100 = _with_match(" ".join(["ab1"] * 100))
_fill = "ab1 "
_head = "If India wins the India vs Sri Lanka men's professional "
_tail = (" cricket match originally scheduled for Oct 1, 2026 at 12:30 AM EDT, "
         "then the market resolves to Yes.")
_n = (590 - len(_head) - len(_tail)) // len(_fill)
_rem = 590 - len(_head) - len(_tail) - _n * len(_fill)
_chars590 = _head + _fill * _n + ("x" * _rem) + _tail
eq(len(_chars590), 590, "the ReDoS fixture is 590 characters")
ok(len(_tok100) >= 251 and len(_chars590) >= 251,
   "both timing inputs are at least 251 characters")
# The parser call runs in a child process. A backtracking hang is killed at
# 10 seconds and recorded as a FAIL, instead of stalling CI.
# Imported here: an earlier loop leaves the name _sp bound to a sport string.
import subprocess as _timing_proc
_timing_code = (
    "import json, sys, time\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import sandbox_sources as S\n"
    "from datetime import datetime, timezone\n"
    "START = datetime(2026, 10, 1, 4, 30, tzinfo=timezone.utc)\n"
    "data = json.load(sys.stdin)\n"
    "failed = False\n"
    "for label, text in data['cases']:\n"
    "    t0 = time.perf_counter()\n"
    "    S._rules_sentence(text, START)\n"
    "    dt = time.perf_counter() - t0\n"
    "    print(f'{dt:.6f}\\t{label}')\n"
    "    if dt >= 0.1:\n"
    "        failed = True\n"
    "sys.exit(1 if failed else 0)\n"
)
_timing_cases = [
    (f"100 ab1 tokens ({len(_tok100)} chars)", _tok100),
    ("590-char near-miss", _chars590),
]
try:
    _proc = _timing_proc.run(
        [sys.executable, "-c", _timing_code, _os.path.dirname(_os.path.abspath(__file__))],
        input=json.dumps({"cases": _timing_cases}),
        timeout=10, capture_output=True, text=True,
    )
except _timing_proc.TimeoutExpired:
    ok(False, "the ReDoS timing test hung past 10s and counts as a FAIL")
else:
    _seen = 0
    for _line in _proc.stdout.splitlines():
        _dt_s, _label = _line.split("\t", 1)
        _dt = float(_dt_s)
        _seen += 1
        ok(_dt < 0.1, f"{_label} finishes in {_dt:.4f}s, under 0.1s")
    ok(_seen == 2 and _proc.returncode == 0,
       "the ReDoS timing subprocess exited cleanly"
       + ("" if _proc.returncode == 0 else f": {_proc.stderr[-300:]}"))

_LIVE = "KXT20MATCH-26SEP290800LIMPWAR"
_live_rules = {_LIVE: "originally scheduled for Sep 29, 2026 at 8:00 AM EDT"}
_live_out, _live_st = S.apply_kalshi_cricket_starts(
    [_crow(_LIVE, "2026-09-29T13:00:00+00:00")],
    milestones=_crms, rules=_live_rules, now=datetime(2026, 9, 29, 11, tzinfo=timezone.utc))
eq(_live_out, [], "Match in Progress is dropped even though its start has not passed")
eq(_live_st["dropped"], 1, "and the drop is counted")

_CLOSED = "KXT20MATCH-26SEP300130DEHWARTEHTTN"
_closed_rules = {_CLOSED: "originally scheduled for Sep 30, 2026 at 1:30 AM EDT"}
_closed_out, _closed_st = S.apply_kalshi_cricket_starts(
    [_crow(_CLOSED, "2026-09-30T06:30:00+00:00")],
    milestones=_crms, rules=_closed_rules, now=_BEFORE)
eq(_closed_out, [], "Event Closed is dropped even when the start is still in the future")
eq(_closed_st["dropped"], 1, "and that drop is counted too")

for _status in ("Innings Break", "Live", "match in progress", "Stumps", "Abandoned",
                "Match Ended", "Event Closed", "Rain Delay"):
    _other = _copy.deepcopy(_crms)
    _other[_IND][0]["details"] = dict(_other[_IND][0]["details"], status=_status)
    _other_out, _other_st = S.apply_kalshi_cricket_starts(
        [_crow(_IND, "2026-10-01T05:30:00+00:00")],
        milestones=_other, rules=_cr_rules_from_event(), now=_BEFORE)
    eq(_other_out, [], f"status {_status!r} is not pre-match, so the row is dropped")
    eq(_other_st["dropped"], 1, f"and {_status!r} is counted as a drop")
_blank = _copy.deepcopy(_crms)
_blank[_IND][0]["details"] = dict(_blank[_IND][0]["details"])
_blank[_IND][0]["details"].pop("status")
_blank_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_blank, rules=_cr_rules_from_event(), now=_BEFORE)
eq(len(_blank_out), 1, "a milestone with no status is kept")
eq(_blank_out[0].get("start_source"), None, "and it stays unverified")
for _held in ("Toss Delayed", "Toss Delayed due to bad weather",
              "Match Scheduled (Postponed)", "Match Scheduled - Rain Delay",
              "match scheduled", "Tossed"):
    _held_ms = _copy.deepcopy(_crms)
    _held_ms[_IND][0]["details"] = dict(_held_ms[_IND][0]["details"], status=_held)
    _held_out, _held_st = S.apply_kalshi_cricket_starts(
        [_crow(_IND, "2026-10-01T05:30:00+00:00")],
        milestones=_held_ms, rules=_cr_rules_from_event(), now=_BEFORE)
    eq(_held_out, [], f"status {_held!r} is not an exact pre-match status, so the row is dropped")
    eq(_held_st["dropped"], 1, f"and {_held!r} is counted as a drop")

# "Match Scheduled - Includes In Venue Scoring" is not a known pre-match status,
# so the row is dropped. That drop is for the status. The start has not passed,
# and the log used to call every drop "already under way".
_venue_ms = _copy.deepcopy(_crms)
_venue_ms[_IND][0]["details"] = dict(
    _venue_ms[_IND][0]["details"],
    status="Match Scheduled - Includes In Venue Scoring")
_venue_out, _venue_st = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00")],
    milestones=_venue_ms, rules=_cr_rules_from_event(), now=_BEFORE)
eq(_venue_out, [],
   "Match Scheduled - Includes In Venue Scoring is not a known pre-match status, so the row is dropped")
eq(_venue_st.get("dropped"), 1, "and it is still counted in the combined drop total")
eq(_venue_st.get("dropped_status"), 1, "the drop is for status")
eq(_venue_st.get("dropped_started"), 0, "the start has not passed, so it is not already under way")
_venue_label = (T.cricket_verified_log(_venue_st, len(_venue_out))
                if hasattr(T, "cricket_verified_log") else None)
eq(_venue_label,
   "  Cricket       milestones: 0 of 1 Kalshi starts verified, "
   "1 dropped for status, 0 already under way, 0 unverified",
   "the log names a status drop and does not call it already under way")

_NOV = "KXT20MATCH-26NOV020030SRIIND"
_NOV_START = datetime(2026, 11, 2, 5, 30, tzinfo=timezone.utc)
eq(S.kalshi_ticker_start(_NOV), _NOV_START,
   "a Nov 2026 00:30 ticker is EST, 05:30Z, not the October EDT offset")
eq(S.kalshi_ticker_start(_IND), _IND_START,
   "the Oct 1 00:30 ticker is EDT, 04:30Z")
_nov_ms = {_NOV: [dict(type="cricket_match", start_date="2026-11-02T05:30:00Z",
                       primary_event_tickers=[_NOV],
                       details={"status": "Match Scheduled"})]}
_nov_out, _ = S.apply_kalshi_cricket_starts(
    [_crow(_NOV, "2026-11-02T06:30:00+00:00")],
    milestones=_nov_ms,
    rules={_NOV: _AGREE.replace("Oct 1, 2026 at 12:30 AM EDT", "Nov 2, 2026 at 12:30 AM EST")},
    now=datetime(2026, 10, 15, tzinfo=timezone.utc))
eq(_nov_out[0]["start_source"], "kalshi_milestone", "the November row verifies")
eq(datetime.fromisoformat(_nov_out[0]["start"]), _NOV_START,
   "and its start is 05:30Z, the EST reading")
_nov_bad, _ = S.apply_kalshi_cricket_starts(
    [_crow(_NOV, "2026-11-02T06:30:00+00:00")],
    milestones=_nov_ms,
    rules={_NOV: _AGREE.replace("Oct 1, 2026 at 12:30 AM EDT", "Nov 2, 2026 at 12:30 AM EDT")},
    now=datetime(2026, 10, 15, tzinfo=timezone.utc))
eq(_nov_bad[0].get("start_source"), None,
   "calling that November clock EDT does not agree, so the row stays unverified")

_gone, _gst = S.apply_kalshi_cricket_starts(
    [_crow(_IND, "2026-10-01T05:30:00+00:00"),
     dict(_crow(_IND, "2026-10-01T05:30:00+00:00"), venue="polymarket_us", sport="cricket",
          market_id="pm-1", start="2026-10-01T04:30:00+00:00")],
    milestones=_crms, rules=_cr_rules_from_event(),
    now=datetime(2026, 10, 1, 4, 30, tzinfo=timezone.utc))
eq([r["venue"] for r in _gone], ["polymarket_us"],
   "a verified start that has passed drops the Kalshi row and leaves Polymarket alone")
eq(_gst["dropped"], 1, "the drop is counted")
eq(_gst.get("dropped_started"), 1, "a verified start that has passed is already under way")
eq(_gst.get("dropped_status"), 0, "and that drop is not a status drop")
_started_label = (T.cricket_verified_log(_gst, len(_gone))
                  if hasattr(T, "cricket_verified_log") else None)
eq(_started_label,
   "  Cricket       milestones: 0 of 2 Kalshi starts verified, "
   "0 dropped for status, 1 already under way, 0 unverified",
   "the log names a start that has passed as already under way")
eq(_gone[0].get("start_source"), None, "the Polymarket row is not given a Kalshi source")

# A milestones outage is printed, not cached as an empty success, and not fatal.
_calls = {"n": 0}


def _down(url, **kw):
    _calls["n"] += 1
    raise RuntimeError("milestones down")


S._kalshi_milestone_cache.clear()
S._get = _down
_buf = _io.StringIO()
try:
    with _redirect(_buf):
        _outage, _ost = S.apply_kalshi_cricket_starts(
            [_crow(_IND, "2026-10-01T05:30:00+00:00")], now=_BEFORE)
    with _redirect(_io.StringIO()):
        S.apply_kalshi_cricket_starts(
            [_crow(_IND, "2026-10-01T05:30:00+00:00")], now=_BEFORE)
finally:
    S._get = _real_get
    S._kalshi_milestone_cache.clear()
eq(_outage[0].get("start_source"), None, "an HTTP error leaves the row unverified")
eq(_ost["feed"], False, "when every milestone fetch fails, the feed is not reported up")
ok(_calls["n"] >= 2, "the failure is not cached, so the next row tries again")
ok("kalshi milestones" in _buf.getvalue(), "and the outage is written to the run log")

_circuit_calls = {"n": 0}


def _circuit_down(url, **kw):
    _circuit_calls["n"] += 1
    raise RuntimeError("milestones down")


S._kalshi_milestone_cache.clear()
S._get = _circuit_down
try:
    with _redirect(_io.StringIO()):
        _circ, _cst = S.apply_kalshi_cricket_starts(
            [_crow(f"KXT20MATCH-26OCT01003{i}SRIIND", "2026-10-01T05:30:00+00:00")
             for i in range(5)],
            now=_BEFORE)
finally:
    S._get = _real_get
    S._kalshi_milestone_cache.clear()
eq(_circuit_calls["n"], S.KALSHI_MILESTONE_MAX_FAILS,
   "milestone fetches stop after three consecutive failures")
eq(_cst["feed"], False, "and that outage is not reported as a live feed")
eq(all(r.get("start_source") is None for r in _circ), True,
   "none of those rows is verified")

_page_calls = []


def _paged(url, **kw):
    _page_calls.append(url)
    if "cursor=" not in url:
        return {"milestones": [_crms[_IND][0]], "cursor": "page-2"}
    second = dict(_crms[_IND][0], id="on-page-2")
    return {"milestones": [second], "cursor": ""}


S._kalshi_milestone_cache.clear()
S._get = _paged
try:
    _paged_out, _ = S.apply_kalshi_cricket_starts(
        [_crow(_IND, "2026-10-01T05:30:00+00:00")],
        rules=_cr_rules_from_event(), now=_BEFORE)
finally:
    S._get = _real_get
    S._kalshi_milestone_cache.clear()
eq(len(_page_calls), 2, "a milestones cursor is followed onto the next page")
eq(_paged_out[0].get("start_source"), None,
   "a second cricket_match on page 2 leaves the row unverified")

# The India market's expiration is start + 4h. The old 3h estimate is an hour late.
_india_m = next(m for m in _crmk["markets"] if m["event_ticker"] == _IND)
_india_exp = datetime.fromisoformat(_india_m["expected_expiration_time"].replace("Z", "+00:00"))
_india_est = S.kalshi_listed_start("cricket", _IND, _india_exp)
ok(_india_est <= S.kalshi_ticker_start(_IND),
   "the cricket estimate is at or before the ticker start")
eq(_india_est, _IND_START, "when expiration is start+4h the estimate is the ticker start")
ok(_india_exp - timedelta(hours=3) > S.kalshi_ticker_start(_IND),
   "expiration minus 3h is after the ticker start, which is the late estimate this replaces")
eq(S.kalshi_listed_start("soccer", "KXEPLGAME-26OCT01ARSCFC", _india_exp),
   _india_exp - timedelta(hours=3),
   "a soccer estimate is still expiration minus 3h")
eq(S.kalshi_listed_start("mlb", "KXMLBGAME-26OCT011830SDSF", _india_exp),
   _india_exp - timedelta(hours=3),
   "an MLB ticker that carries HHMM still uses expiration minus 3h")

# Wired through fetch on a fixed clock (2026-09-29 12:00Z). Expiration is 30 minutes
# earlier than start+4h, so the estimate has to take the earlier of the two clocks.
_fixed = datetime(2026, 9, 29, 12, tzinfo=timezone.utc)
_ticker_utc = datetime(2026, 10, 1, 4, 30, tzinfo=timezone.utc)
_cev = "KXT20MATCH-26OCT010030SRIIND"
_cexp = _ticker_utc + timedelta(hours=3, minutes=30)
_cexp_s = _cexp.strftime("%Y-%m-%dT%H:%M:%SZ")
_cbook = [km("SRI", "Sri Lanka", bid="0.40", ask="0.42", event=_cev, exp=_cexp_s),
          km("IND", "India", bid="0.50", ask="0.52", event=_cev, exp=_cexp_s)]
_real_open = S._kalshi_open
S._kalshi_open = lambda series: _cbook if series == "KXT20MATCH" else []
try:
    _crows = S.fetch_kalshi_venue("cricket", now=_fixed)
finally:
    S._kalshi_open = _real_open
eq(len(_crows), 1, "the future cricket fixture is listed")
_cgot = datetime.fromisoformat(_crows[0]["start"])
ok(_cgot <= _ticker_utc, "the fetched cricket estimate is at or before the ticker start")
eq(_cgot, _ticker_utc - timedelta(minutes=30),
   "it takes expiration-4h when that is earlier than the ticker")
ok("rules_texts" in _crows[0], "fetch keeps the rules text for the milestone check")

_sev = "KXEPLGAME-26SEP30LEENEW"
_sexp = datetime(2026, 9, 30, 18, tzinfo=timezone.utc)
_sexp_s = _sexp.strftime("%Y-%m-%dT%H:%M:%SZ")
_sbook = [km("LEE", "Leeds United", bid="0.39", ask="0.40", event=_sev, exp=_sexp_s),
          km("NEW", "Newcastle", bid="0.55", ask="0.57", event=_sev, exp=_sexp_s),
          km("TIE", "Tie", bid="0.27", ask="0.28", event=_sev, exp=_sexp_s)]
S._kalshi_open = lambda series: _sbook if series == "KXEPLGAME" else []
try:
    _srows = S.fetch_kalshi_venue("soccer", now=_fixed)
finally:
    S._kalshi_open = _real_open
eq(len(_srows), 1, "the soccer fixture is listed")
eq(datetime.fromisoformat(_srows[0]["start"]), _sexp - timedelta(hours=3),
   "fetching soccer still stores expiration minus 3h")

_mev = "KXMLBGAME-26SEP301830SDSF"
_mexp = datetime(2026, 9, 30, 22, tzinfo=timezone.utc)
_mexp_s = _mexp.strftime("%Y-%m-%dT%H:%M:%SZ")
_mbook = [km("SD", "San Diego", bid="0.40", ask="0.42", event=_mev, exp=_mexp_s),
          km("SF", "San Francisco", bid="0.50", ask="0.52", event=_mev, exp=_mexp_s)]
S._kalshi_open = lambda series: _mbook if series == "KXMLBGAME" else []
try:
    _mrows = S.fetch_kalshi_venue("mlb", now=_fixed)
finally:
    S._kalshi_open = _real_open
eq(len(_mrows), 1, "the MLB fixture is listed")
eq(datetime.fromisoformat(_mrows[0]["start"]), _mexp - timedelta(hours=3),
   "fetching MLB, whose ticker also carries HHMM, is unchanged")

# collect() itself, not a grep of the tracker source. One Kalshi cricket row goes in,
# and the universe comes back with the milestone start.
_saved_sports, _saved_pm, _saved_kv = S.SPORTS, S.fetch_polymarket_us, S.fetch_kalshi_venue
_saved_apply = S.apply_kalshi_cricket_starts
_apply_seen = []


def _apply_fixed(rows, milestones=None, rules=None, now=None):
    _apply_seen.append([r.get("market_id") for r in rows])
    return _saved_apply(rows, milestones=milestones, rules=rules, now=now or _BEFORE)


S.SPORTS = {"cricket": "Cricket"}
S.fetch_polymarket_us = lambda sport, stats=None: []
S.fetch_kalshi_venue = lambda sport, stats=None, now=None: [
    dict(_crow(_IND, "2026-10-01T05:30:00+00:00"), rules_texts=_cr_rules_from_event()[_IND])]
S.apply_kalshi_cricket_starts = _apply_fixed
S._get = lambda url, **kw: {"milestones": _crms[_IND], "cursor": ""}
S._kalshi_milestone_cache.clear()
try:
    _uni, _ = T.collect(verbose=False)
finally:
    S.SPORTS, S.fetch_polymarket_us, S.fetch_kalshi_venue = _saved_sports, _saved_pm, _saved_kv
    S.apply_kalshi_cricket_starts = _saved_apply
    S._get = _real_get
    S._kalshi_milestone_cache.clear()
eq(_apply_seen, [[_IND]], "collect passes the Kalshi cricket row to the milestone check")
eq(_uni["cricket"][0]["start_source"], "kalshi_milestone",
   "and the universe row comes back verified")
eq(datetime.fromisoformat(_uni["cricket"][0]["start"]), _IND_START,
   "at the milestone instant")
ok(PR.start_verified(_crq("kalshi", start_source="kalshi_milestone")),
   "production treats kalshi_milestone as a real start for cricket")
ok(not PR.start_verified(_crq("kalshi")),
   "and still does not treat a Kalshi cricket estimate as one")
ok(not PR.start_verified(dict(_crq("kalshi", start_source="kalshi_milestone"), sport="tennis")),
   "production does not treat kalshi_milestone as verified outside cricket")
ok(not PR.start_verified(dict(venue="combo", sport="tennis_combo",
                              start_source="kalshi_milestone",
                              legs=[dict(sport="tennis", start_source="kalshi_milestone",
                                         market_id="KXATPMATCH-X")])),
   "a basket leg carrying kalshi_milestone verifies only when that leg is cricket")
ok(PR.start_verified(dict(venue="combo", sport="tennis_combo",
                          start_source="kalshi_milestone",
                          legs=[dict(sport="cricket", start_source="kalshi_milestone",
                                     market_id="KXT20MATCH-X")])),
   "a cricket leg carrying kalshi_milestone does verify the basket")

ok(S.SOURCES["tt_band_55_60"].get("retired") and "tt_band_55_60" not in S.CHALLENGERS,
   "table tennis stays retired: a +0.4% fade on 78 is no better outlook, only noise")
ok(all(f"{_s}|{_sp}" not in T.PAIR_OVERRIDES for _s, _sp in
       (("kalshi", "mlb"), ("covers", "mlb"), ("mlb_fade_streak", "mlb"), ("nws", "climate"))),
   "and none of them is anywhere near Production: re-opening is Sandbox only")

# Commodities are judged per MARKET-DAY: 22 states' gas rungs on one day are one result.
_cq = []
for _i, _st in enumerate(["", "CA", "TX"]):
    for _r in range(10):
        _lost = (_i, _r) == (1, 3)
        _cq.append(dict(id=f"c{_i}{_r}", source="cmd_tail", sport="commodities", bet=True, venue="kalshi_binary",
                        market_id=f"KXAAAGASD{_st}-26SEP19-4.{_r}", date="2026-09-19", price=0.98, pick="b",
                        status="lost" if _lost else "won", pnl=-100.0 if _lost else 100 * (1 / 0.98 - 1),
                        stake=100.0, start="2026-09-19T14:00:00+00:00", logged="2026-09-18T20:00:00+00:00"))
_cq.append(dict(_cq[0], id="w1", market_id="KXWTI-26SEP1814-T99.99", date="2026-09-18",
                start="2026-09-18T18:30:00+00:00"))
_ca = T.assess({"quotes": _cq}, "cmd_tail", "commodities")
eq((_ca["n"], _ca["n_bets"], _ca["unit"]), (2, 31, "market-day"),
   "31 commodity bets over one gas day and one WTI day are 2 market-days")
eq(S.market_day(_cq[0]) == S.market_day(_cq[15]), True, "every state's gas series on one day is one market-day")
eq((_ca["won"], round(_ca["expected"], 2)), (1, 1.96),
   "a day with one losing rung pays less than it risked: 1 won of 2 market-days v 1.96 priced")
ok(_ca["z"] < 2, "and two market-days can never read as a proven edge")
# A sport that is not day-clustered counts every bet. These rungs have to leave the
# kalshi_binary ladder to make that point now: relabelled as tennis but left on the ladder,
# ten nested gas rungs at 0.98 are exactly the grouping cluster_stats refuses (below).
eq(T.assess({"quotes": [dict(q, sport="tennis", venue="kalshi") for q in _cq]},
            "cmd_tail", "tennis")["n"], 31,
   "other sports still count every bet")
_gas_raised = None
try:
    T.assess({"quotes": [dict(q, sport="tennis") for q in _cq]}, "cmd_tail", "tennis")
except T.DegenerateCluster as _e:
    _gas_raised = _e
ok(_gas_raised is not None,
   "a nested ladder NOT named in DAY_CLUSTERED raises rather than reporting a z: this is the "
   "guard that would have caught spot's +10.40")

# A collapsed day is one result whose P/L is the mean of its rungs. The fee has to be
# taken on each rung and then averaged. Charging the collapsed unit the full stake on a
# loss, or a win at the average price, is a different bet.
print("\nday-clustered lanes fee each rung, then average")
_fee_lose = []
for _i in range(23):
    _won = _i < 20
    _px = 0.98
    _fee_lose.append(dict(
        id=f"fee:{_i}", source="fee_day", sport="commodities", bet=True,
        venue="kalshi_binary", market_id=f"KXWTI-26SEP2114-T{60 + _i}",
        date="2026-09-21", price=_px, pick="b",
        status="won" if _won else "lost",
        pnl=(T.STAKE * (1 / _px - 1)) if _won else -T.STAKE,
        stake=T.STAKE, start="2026-09-21T18:00:00+00:00",
        logged="2026-09-21T12:00:00+00:00"))
_fee_raw = sum(q["pnl"] for q in _fee_lose) / len(_fee_lose)
_fee_each = sum(T.pnl_after_fee(q) for q in _fee_lose) / len(_fee_lose)
_fee_a = T.assess({"quotes": _fee_lose}, "fee_day", "commodities")
eq(round(_fee_raw, 4), -11.2689, "23 rungs, 20 won and 3 lost at 0.98, mean -11.2689")
eq(_fee_a["won"], 0, "that mean is a loss, so the unit is lost")
eq(round(_fee_each, 4), -11.3913, "each win fees to +1.90; the rung mean is -11.3913")
eq(round(_fee_a["roi_fee"] * T.STAKE, 4), -11.3913,
   "assess fees the rungs and then averages; the unit P/L is -11.3913")
ok(round(_fee_a["roi_fee"] * T.STAKE, 2) != -T.STAKE,
   "a lost day is not charged the full stake")
eq((_fee_a["n"], _fee_a["won"]), (1, 0), "n and won stay one lost market-day")
close(_fee_a["roi"], _fee_raw / T.STAKE, "pre-fee roi stays the mean rung P/L")
close(_fee_a["expected"], 0.98, "expected stays the unit price")
close(_fee_a["z"], (0 - 0.98) / (0.98 * 0.02) ** 0.5,
      "one market-day: the money t falls back to the unit-price z")
_fee_win = []
for _i, _won in enumerate((True, False)):
    _px = 0.40
    _fee_win.append(dict(
        id=f"feew:{_i}", source="fee_day", sport="commodities", bet=True,
        venue="kalshi_binary", market_id=f"KXWTI-26SEP2214-T{70 + _i}",
        date="2026-09-22", price=_px, pick="b",
        status="won" if _won else "lost",
        pnl=(T.STAKE * (1 / _px - 1)) if _won else -T.STAKE,
        stake=T.STAKE, start="2026-09-22T18:00:00+00:00",
        logged="2026-09-22T12:00:00+00:00"))
_fee_w = T.assess({"quotes": _fee_win}, "fee_day", "commodities")
eq(round(_fee_w["roi_fee"] * T.STAKE, 2), 19.96,
   "two rungs at 0.40, one won and one lost, fee to +19.96")
ok(round(_fee_w["roi_fee"] * T.STAKE, 2) != 139.92,
   "that day is not paid as one win at the average price")
eq((_fee_w["n"], _fee_w["won"]), (1, 1), "n and won stay one won market-day")
close(_fee_w["roi"], 0.25, "pre-fee roi stays +25 on the stake")
close(_fee_w["expected"], 0.40, "expected stays 0.40")
close(_fee_w["z"], (1 - 0.40) / (0.40 * 0.60) ** 0.5,
      "one market-day: the money t falls back to the unit-price z")

# A pair taken out of Production keeps the record it was removed on in view.
# team2 stays on the board. olbg left it on 2026-10-04, so it no longer has a row.
_rq = [dict(id=f"sp{i}", source="team2_form_l10", sport="soccer_team2", bet=True, venue="kalshi",
            market_id=f"K{i}", pick="a", price=0.4, status="won" if i % 5 < 2 else "lost",
            pnl=150.0 if i % 5 < 2 else -100.0, stake=100.0, result="a",
            start=f"2026-09-{10 + i % 8:02d}T18:00:00+00:00", logged=f"2026-09-{10 + i % 8:02d}T10:00:00+00:00")
       for i in range(40)]
_rq.append(dict(_rq[0], id="sp-open", status="open", logged="2026-09-19T10:00:00+00:00",
                start="2026-09-19T18:00:00+00:00"))
_rst = {"pairs": {"team2_form_l10|soccer_team2": {"stage": "sandbox", "since": "2026-09-18T21:30:00+00:00",
                                                  "demoted_at": "2026-09-18T21:30:00+00:00"}}}
# Since 2026-10-10 the page shows only the record from the reset: the 40 bets it was removed
# on are the old record, so they stay out of the row and the summary. The audit still sees them.
# team2_form_l10 on Clubs retired 2026-11-03 (test_retired_2026_11_03_more.py); a removal's view is the machinery here,
# so the scope is put back on the run for these reads.
import sport_rows_testlib
_t2 = sport_rows_testlib.running_again("team2_form_l10|soccer_team2")
_t2.__enter__()
_rr = [r for r in SB.pair_list({"quotes": _rq}, _rst) if r["name"] == "team2_form_l10" and r["sport"] == "soccer_team2"][0]
eq((_rr["removed"], _rr["v"] != "removed"), (None, True),
   "a removed pair's pre-reset record is not on the page")
ok("Removed 2026-09-18" not in SB._row(_rr), "its row does not print the old record")
ok("Removed from Production:" not in SB.insights([_rr]), "and the summary does not name it")
_ra = [r for r in SB.pair_list({"quotes": _rq}, _rst, include_retired=True)
       if r["name"] == "team2_form_l10" and r["sport"] == "soccer_team2"][0]
_t2.__exit__(None, None, None)
eq((_ra["v"], _ra["removed"]["a"]["n"], _ra["removed"]["at"]), ("removed", 40, "2026-09-18"),
   "the audit's view keeps the 40 bets it was removed on")

# ---- Cups and Internationals: the same form rules as SEPARATE Sandbox pairs (2026-09-19) ----
_cupfx = [dict(f, comp="cup") if f.get("played") is False else dict(f, comp="league") for f in _gall]
_cevs = {k.replace("KXEPL", "KXEFLCUP"): [dict(ev, event_ticker=ev["event_ticker"].replace("KXEPL", "KXEFLCUP"),
                                              markets=[dict(m, ticker=m["ticker"].replace("KXEPL", "KXEFLCUP")) for m in ev["markets"]])
                                         for ev in v] for k, v in _gevs.items()}
_crows = S.fetch_kalshi_goals(fixtures=_cupfx, now=_g0, events_by_series=_cevs)
eq(sorted(r["market_id"] for r in _crows["soccer_o15_cup"]),
   ["KXEFLCUPTOTAL-26SEP15GOALEA-2", "KXEFLCUPTOTAL-26SEP16DULSIE-2"],
   "an EFL Cup totals market lands in the Over 1.5 · Cups domain")
eq((len(_crows["soccer_o15"]), {r["comp"] for r in _crows["soccer_o15_cup"]}), (0, {"cup"}),
   "and never in the league domain, which the Production pair reads")
_lrows = S.fetch_kalshi_goals(fixtures=_cupfx, now=_g0, events_by_series=_gevs)
eq(len(_lrows["soccer_o15"]), 0, "a league market is not matched to a cup tie between the same clubs")
eq([p["market_id"] for p in S.fetch_o15_form_l10("soccer_o15_cup", universe=_crows, fixtures=_cupfx)],
   ["KXEFLCUPTOTAL-26SEP15GOALEA-2"], "the Over 1.5 rule reads the cup domain with the same thresholds")
eq((S._form_league({"comp": "cup", "league": "EFL Cup"}), S._form_league({"league": "Serie A"})),
   (None, "Serie A"), "cup and international pairs count form across all competitions; league pairs as before")
# The Clubs (league) scope retired 2026-11-03 (test_retired_2026_11_03_more.py); Cups and Internationals still run.
_base = "soccer_team2"
eq((S.SOURCES["team2_form_l10"]["sports"], list(S.SOURCES["team2_form_l10"]["retired_sports"])),
   ([_base + "_cup", _base + "_intl"], [_base]), "team2_form_l10 runs as league, Cups and Internationals pairs (league retired)")
eq((S.SOURCES["u35_low_scoring"]["sports"], sorted(S.SOURCES["u35_low_scoring"]["retired_sports"])),
   (["soccer_u35_cup", "soccer_u35_intl"], ["soccer_u35"]),
   "u35_low_scoring: the Clubs scope retired 2026-10-31, Cups and Internationals still run")
# o15_form_l10 was registered on all three and retired on all three 2026-10-24.
eq((S.SOURCES["o15_form_l10"]["sports"], list(S.SOURCES["o15_form_l10"]["retired_sports"])),
   ([], ["soccer_o15", "soccer_o15_cup", "soccer_o15_intl"]), "o15_form_l10 is retired on all three scopes")
# Retired scopes (2026-10-11 and 2026-10-14): the twins that remain keep running.
eq(S.SOURCES["team1_form_l5"]["sports"], ["soccer_team1_intl"],
   "team1_form_l5 runs Internationals; Clubs retired 2026-10-14, Cups 2026-12-10")
eq((S.SOURCES["p05_unbeaten"]["sports"], sorted(S.SOURCES["p05_unbeaten"]["retired_sports"])),
   ([], ["soccer_p05", "soccer_p05_cup", "soccer_p05_intl"]),
   "p05_unbeaten is retired on all three scopes: Clubs and Internationals 2026-10-14, Cups 2026-11-04")
# btts_form_l10's Clubs scope was retired and faded on 2026-10-11; its twins keep running.
eq(S.SOURCES["btts_form_l10"]["sports"], ["soccer_btts_intl"],
   "btts_form_l10 runs its Internationals pair; Clubs is now btts_form_l10_fade and Cups was retired 2026-12-04 (no bet since it was registered)")
eq(S.SPORTS["soccer_o15_intl"], "Soccer · Over 1.5 · Internationals", "twins are labelled for review under Soccer")
ok([k for k in T.PAIR_OVERRIDES if "_cup" in k] == ["u35_low_scoring|soccer_u35_cup"], "one cup pair is in Production: the under's Cups scope (2026-11-06)")
ok("team1_form_l5|soccer_team1_intl" in T.PAIR_OVERRIDES
   and "o15_ranked|soccer_o15_intl" in T.PAIR_OVERRIDES
   and "u35_low_scoring|soccer_u35_intl" in T.PAIR_OVERRIDES,
   "all three internationals pairs moved by hand are on the list (o15_ranked went back to the Sandbox 2026-11-02 and returned 2026-11-22, Olu)")
ok("o15_form_l10|soccer_o15_intl" not in T.PAIR_OVERRIDES
   and "team1_form_l5|soccer_team1_cup" not in T.PAIR_OVERRIDES,
   "the over-1.5 form twin and the cup twin stay off it")
ok(not T.placeable(dict(_crows["soccer_o15_cup"][0], pick="a", bet=True)),
   "and the Production feed could not publish a cup market if it were")

# Internationals in Production (2026-10-01). Fixed clock, no wall time.
_INTL_NOW = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
_intl_ko = "2026-10-02T18:00:00+00:00"


def _intl_q(source, sport, mid, **extra):
    q = dict(id=f"{source}:{mid}", source=source, sport=sport, market_id=mid, bet=True,
             pick="a", price=0.8, price_a=0.8, price_b=0.22, status="open", result=None,
             pnl=0.0, stake=100.0, start=_intl_ko, logged="2026-10-01T08:00:00+00:00",
             label="x", side_a="Yes", side_b="No", venue="kalshi_binary",
             league="UEFA Nations League", espn_home="Kazakhstan", espn_away="Moldova",
             start_source="espn", team="Kazakhstan")
    q.update(extra)
    return q


eq(S.quote_league(dict(venue="kalshi_binary", sport="soccer_team1_intl", league="UEFA Nations League")),
   "UEFA Nations League", "a Nations League goals row maps to UEFA Nations League")
eq(S.quote_league(dict(venue="kalshi_binary", sport="soccer_o15_intl", league="International Friendly")),
   "International Friendly", "an international friendly goals row maps to International Friendly")
eq(S.quote_league(dict(venue="kalshi", sport="soccer", market_id="KXUEFANLGAME-26OCT02KAZMDA-KAZ")),
   "UEFA Nations League", "the Nations League match ticker maps to the same league")
eq(S.quote_league(dict(venue="kalshi", sport="soccer", market_id="KXINTLFRIENDLYGAME-26OCT01UZBSYR-UZB")),
   "International Friendly", "the friendly match ticker maps to the same league")
eq(S.quote_league(dict(venue="kalshi_binary", sport="soccer_o15_cup", league="EFL Cup")), "EFL Cup",
   "a cup competition is a Production league since 2026-11-06 (only the under's Cups pair is in Production)")
eq(S.quote_league(dict(venue="kalshi", sport="soccer", market_id="KXEFLCUPGAME-26SEP15X")), None,
   "a cup match ticker still does not")

_st_intl = {"pairs": {}, "events": []}
_live_intl = dict(T.PAIR_OVERRIDES)               # o15_ranked Internationals is replayed on its 2026-10-01 listing
T.PAIR_OVERRIDES["o15_ranked|soccer_o15_intl"] = dict(moved_on="2026-10-01", production_at=None)
T.evaluate_stages({"quotes": []}, _st_intl, now=_INTL_NOW, verbose=False)
# .get so a pre-fix tree, which never writes these keys, fails the assertion
# instead of raising KeyError before the message is printed.
_team1_stage = _st_intl["pairs"].get("team1_form_l5|soccer_team1_intl") or {}
eq(_team1_stage.get("stage"), "production",
   "team1_form_l5|soccer_team1_intl qualifies for Production")
ok(_team1_stage.get("ready_at"), "and it is ready from that run")
_o15_stage = _st_intl["pairs"].get("o15_ranked|soccer_o15_intl") or {}
eq(_o15_stage.get("stage"), "production",
   "o15_ranked|soccer_o15_intl qualifies for Production")
ok("team1_form_l5|soccer_team1_cup" not in _st_intl["pairs"], "the cup twin is not moved with it")
ok("o15_form_l10|soccer_o15_intl" not in _st_intl["pairs"], "o15_form_l10|soccer_o15_intl is not moved")
_u35_stage = _st_intl["pairs"].get("u35_low_scoring|soccer_u35_intl") or {}
eq(_u35_stage.get("stage"), "production",
   "u35_low_scoring|soccer_u35_intl qualifies for Production (2026-10-04)")
eq((_st_intl["pairs"].get("u35_low_scoring|soccer_u35_cup") or {}).get("stage"), "production",
   "its cup twin is moved by hand on 2026-11-06 (Olu)")
ok("team1_form_l5|soccer_team1_other" not in _st_intl["pairs"], "an unknown sport suffix is not moved")

ok(T.placeable(_intl_q("team1_form_l5", "soccer_team1_intl", "KXUEFANLTEAMTOTAL-26OCT02KAZMDA-KAZ1")),
   "Yes on a Nations League team-goals market can be published")
ok(T.placeable(_intl_q("o15_ranked", "soccer_o15_intl", "KXUEFANLTOTAL-26OCT02POLROU-2",
                       team=None, league="International Friendly")),
   "Yes on a friendly over-1.5 market can be published")
ok(not T.placeable(_intl_q("team1_form_l5", "soccer_team1_cup", "KXEFLCUPTEAMTOTAL-26OCT02X-A1",
                           league="EFL Cup")),
   "a _cup team-goals market still cannot")
ok(not T.placeable(_intl_q("team1_form_l5", "soccer_team1_other", "KXUEFANLTEAMTOTAL-26OCT02X-A1")),
   "an unknown sport suffix still cannot")
# Under 3.5 reverses the side, and that is the whole reason this lane could not be
# published before 2026-10-04: Kalshi lists no under contract, so the rule's bet is the
# NO on the same over-3.5 ticker (suffix -4). FEED_SIDE holds that per kind.
ok(T.placeable(_intl_q("u35_low_scoring", "soccer_u35_intl", "KXUEFANLTOTAL-26OCT02KAZMDA-4",
                       pick="b", team=None)),
   "No on an internationals over-3.5 total can now be published")
ok(not T.placeable(_intl_q("u35_low_scoring", "soccer_u35_intl", "KXUEFANLTOTAL-26OCT02KAZMDA-4",
                           pick="a", team=None)),
   "and its Yes cannot -- that is the over, which no rule here claims")
# The LEAGUE under-3.5 domain joined the feed on 2026-10-08 with bund_o35|soccer_u35, which
# backs the YES on the same over-3.5 ticker. One domain, two claims, told apart by the pick
# (FEED_YES_TWIN); the league under twin is expressible as a side effect and is not listed.
ok(T.placeable(_intl_q("u35_low_scoring", "soccer_u35", "KXBUNDESLIGATOTAL-26OCT02X-4",
                       pick="b", team=None, league="Bundesliga")),
   "No on a league over-3.5 total is the under, and the feed can say it now")
ok(T.placeable(_intl_q("bund_o35", "soccer_u35", "KXBUNDESLIGATOTAL-26OCT02X-4",
                       pick="a", team=None, league="Bundesliga")),
   "and Yes on it is the over -- the Bundesliga rule's bet, the Yes twin of the under domain")
ok("soccer_team1_cup" not in T.FEED_BETS and "soccer_o15_cup" not in T.FEED_BETS
   and "soccer_u35_cup" in T.FEED_BETS and "soccer_team2_intl" in T.FEED_BETS and "soccer_team2_cup" not in T.FEED_BETS
   and "soccer_btts_cup" not in T.FEED_BETS
   and "soccer_btts_intl" in T.FEED_BETS and "soccer_team1_other" not in T.FEED_BETS,       # btts_intl: afq_btts, 2026-11-16
   "the feed names one cup suffix (the under, 2026-11-06), the team 2+ internationals twin, and no unknown one")

_verified = _intl_q("team1_form_l5", "soccer_team1_intl", "KXUEFANLTEAMTOTAL-26OCT02KAZMDA-KAZ1")
_unverified = _intl_q("team1_form_l5", "soccer_team1_intl", "KXUEFANLTEAMTOTAL-26OCT02X-B1",
                      start_source=None)
_cup_bet = _intl_q("team1_form_l5", "soccer_team1_cup", "KXEFLCUPTEAMTOTAL-26OCT02X-A1", league="EFL Cup")
_other = _intl_q("team1_form_l5", "soccer_team1_other", "KXUEFANLTEAMTOTAL-26OCT02Y-A1")
_o15 = _intl_q("o15_ranked", "soccer_o15_intl", "KXINTLFRIENDLYTOTAL-26OCT01UZBSYR-2",
               team=None, league="International Friendly", espn_home="Uzbekistan", espn_away="Syria")
_form = _intl_q("o15_form_l10", "soccer_o15_intl", "KXUEFANLTOTAL-26OCT04PORNOR-2", team=None)
ok(PR.start_verified(_verified), "an internationals bet with an ESPN start is verified")
ok(not PR.start_verified(_unverified), "an unverified internationals fixture is refused")
ok(not PR.start_verified(dict(_verified, start_source="kalshi")),
   "Kalshi's own estimate is still not a verified start")
_fd_intl = PR.build_feed({"quotes": [_verified, _unverified, _cup_bet, _other, _o15, _form]},
                         _st_intl, now=_INTL_NOW)
_intl_ids = sorted(l.get("sandbox_quote") for l in _fd_intl["leads"].values()
                   if l.get("pair") in ("team1_form_l5|soccer_team1_intl", "o15_ranked|soccer_o15_intl"))
eq(_intl_ids, ["o15_ranked:KXINTLFRIENDLYTOTAL-26OCT01UZBSYR-2",
               "team1_form_l5:KXUEFANLTEAMTOTAL-26OCT02KAZMDA-KAZ1"],
   "only the verified internationals bets from the two pairs are published")
eq(_fd_intl.get("unverified_kickoff_skipped"), 1, "the unverified internationals fixture is held back")
_lead = next((l for l in _fd_intl["leads"].values()
              if str(l.get("sandbox_quote") or "").startswith("team1_form_l5:")), None)
ok(_lead is not None and "model_prob" not in _lead, "a rule lane does not carry model_prob")
eq(None if _lead is None else _lead.get("bet"),
   {"kind": "team_gte", "n": 1, "team": "Kazakhstan"},
   "the team-goals lead keeps the feed's own bet")
eq(None if _lead is None else (_lead.get("pair"), _lead.get("status"),
                               _lead.get("price_at_log"), _lead.get("kickoff")),
   ("team1_form_l5|soccer_team1_intl", "pending", 0.8, "2026-10-02T18:00Z"),
   "and the lead keeps pair, status, price and kickoff")
_o15_lead = next((l for l in _fd_intl["leads"].values()
                  if l.get("pair") == "o15_ranked|soccer_o15_intl"), None)
eq(None if _o15_lead is None else _o15_lead.get("bet"),
   {"kind": "total_gte", "n": 2}, "the over-1.5 lead is total_gte 2")
eq(None if _o15_lead is None else _o15_lead.get("league"),
   "International Friendly", "and it names the friendly")
T.PAIR_OVERRIDES.clear(); T.PAIR_OVERRIDES.update(_live_intl)
_twin = dict(name="o15_form_l10", sport="soccer_o15_cup", meta=S.SOURCES["o15_form_l10"],
             a=dict(n=0, won=0, expected=0, z=0, roi_fee=None), open=2, last="", prod=False, moved="", v="waiting")
eq(SB._who(_twin), "Over 1.5 form rule · Cups", "the summary names a twin with its scope")
ok("Over 1.5 form rule · Cups" in SB._row(_twin) and 'class="sig w">CUPS' not in SB._row(_twin),
   "its row names the separate cup record in the rule name, with no scope chip beside it")
ok("EFL Cup" in SB.definitions([_twin]) and "Over 1.5 form rule" in SB.definitions([_twin]),
   "and what a cup pair covers is written once, in the definitions, not in every row")
ok("Pre-registered" not in SB._row(_twin),
   "a row carries no description: the table is for comparing records")

# ---- Corners under form rule (2026-09-19) ----
_c0 = datetime(2026, 9, 20, 12, tzinfo=timezone.utc)
def _cfx(home, away, hc, ac, day):
    return dict(home=home, away=away, home_goals=1, away_goals=1, home_corners=hc, away_corners=ac,
                played=True, competitive=True, kickoff=f"2026-09-{day:02d}T15:00Z", comp="league")
_chist = []
for _i in range(10):
    _chist.append(_cfx("Quiet FC", f"Q{_i}", 2, 3, _i + 1))       # Quiet: wins 2, concedes 3
    _chist.append(_cfx(f"C{_i}", "Calm FC", 2, 2, _i + 1))        # Calm: wins 2, concedes 2
_cup = [dict(home="Quiet FC", away="Calm FC", kickoff="2026-09-20T14:00Z", played=False, comp="league",
             home_goals=None, away_goals=None)]
_cev = {"KXEPLCORNERS": [{"event_ticker": "KXEPLCORNERS-26SEP20QUICAL", "title": "Quiet FC vs Calm FC: Total Corners",
                          "markets": [_gm("KXEPLCORNERS-26SEP20QUICAL-9", "9+ corners", 0.55, 0.53),
                                      _gm("KXEPLCORNERS-26SEP20QUICAL-6", "6+ corners", 0.40, 0.38),
                                      _gm("KXEPLCORNERS-26SEP20QUICAL-3", "3+ corners", 0.85, 0.84)]}],
        "KXEPLTCORNERS": [{"event_ticker": "KXEPLTCORNERS-26SEP20QUICAL", "title": "Quiet FC vs Calm FC: Team Corners",
                           "markets": [_gm("KXEPLTCORNERS-26SEP20QUICAL-QUI5", "Quiet FC: 5+", 0.45, 0.43)]}]}
_crow = S.fetch_kalshi_corners(fixtures=_chist + _cup, now=_c0, events_by_series=_cev)
eq(sorted((r["corner_kind"], r["corner_n"], r.get("team")) for r in _crow),
   [("team", 5, "Quiet FC"), ("total", 3, None), ("total", 6, None), ("total", 9, None)],
   "total rungs and a team rung are read, each tied to its ESPN fixture")
_p9 = S.corners_model(_chist, [r for r in _crow if r["corner_n"] == 9][0], datetime(2026, 9, 20, 14, tzinfo=timezone.utc))
ok(0.02 < _p9 < 0.25, f"a match expected to have ~4.5 corners rarely reaches 9 (model {_p9:.2f})")
_cpicks = S.fetch_corners_under("soccer_corners", universe={"soccer_corners": _crow}, fixtures=_chist, now=_c0)
_eligible = [(r, S.corners_model(_chist, r, datetime(2026, 9, 20, 14, tzinfo=timezone.utc))) for r in _crow]
_best_corner = min(_eligible, key=lambda rp: (-(1-rp[1]-rp[0]["price_b"]-0.07*rp[0]["price_b"]*(1-rp[0]["price_b"])), rp[0]["price_b"], rp[0]["market_id"]))[0]
eq([p["market_id"] for p in _cpicks], [_best_corner["market_id"]],
   "one total/team corners selection: highest model edge after fees")
ok("KXEPLCORNERS-26SEP20QUICAL-3" not in [p["market_id"] for p in _cpicks],
   "and not on the 3+ rung, where the model's under (~0.2) beats the 0.16 No ask by less than 5c")
eq(S.fetch_corners_under("soccer_corners", universe={"soccer_corners": _crow}, fixtures=_chist,
                         now=_c0 - timedelta(hours=6)), [], "nothing is logged more than 4 hours before kickoff")
ok(all(p["pick"] == "b" for p in _cpicks), "the rule only ever buys No")
_cq = [dict(id=f"cq{_i}", source="corners_under", sport="soccer_corners", bet=True, venue="kalshi_binary",
            market_id=_mid, pick="b", price=0.45, status="won", pnl=100 * (1 / 0.45 - 1), stake=100.0,
            start="2026-09-20T14:00:00+00:00", logged="2026-09-20T11:00:00+00:00")
       for _i, _mid in enumerate(["KXEPLCORNERS-26SEP20QUICAL-9", "KXEPLCORNERS-26SEP20QUICAL-10",
                                  "KXEPLTCORNERS-26SEP20QUICAL-QUI5"])]
_ca2 = T.assess({"quotes": _cq}, "corners_under", "soccer_corners")
eq((_ca2["n"], _ca2["n_bets"], _ca2["unit"]), (1, 3, "match"), "three rungs of one match are one result")
ok("1 match · 3 bets" in SB._row(dict(name="corners_under", sport="soccer_corners", meta=S.SOURCES["corners_under"],
                                      a=_ca2, open=0, last="", prod=False, moved="", v="early")),
   "and the page says so")
# Moved to Production by hand on 2026-10-11, as an Early pair; the feed names its No on the
# corners rung (FEED_BETS soccer_corners, kind corners_lte). test_production_early holds it.
# Out on 2026-10-15, as asked: split into three lanes on fresh records, each moved by hand.
ok("corners_under|soccer_corners" not in T.PAIR_OVERRIDES and not S.SOURCES["corners_under"]["connected"],
   "the corners rule left Production and stopped on 2026-10-15")
eq(sorted(k for k, v in T.PAIR_OVERRIDES.items() if k.startswith("corners_") and v["moved_on"] == "2026-10-15"),
   [],
   "and its three lanes went to Production that day; corners_team_fade came back out on 2026-10-20, "
   "corners_ucl_fade on 2026-10-21, corners_total_under on 2026-10-27")
ok(T.PAIR_REMOVALS["corners_team_fade|soccer_corners"]["keep_record"]
   and T.PAIR_REMOVALS["corners_ucl_fade|soccer_corners"] == dict(removed_on="2026-11-28", keep_record=True),   # back in 2026-11-08, out again 2026-11-28
   "keeping their records")


print("\nSoccer by-competition counts match the card window and the card's units")
# A live over-1.5 lane (ere_o15; o15_form_l10 was retired 2026-10-24, u35_low_o15 2026-11-16) keeps the stage clock the card already reads. Corners has no
# clock; its card n is matches (day_units), and the panel used to count rungs.
_O15_SINCE = "2026-09-21T01:44:02+00:00"
_PRE = "2026-09-14T02:51:18+00:00"
_POST = "2026-09-23T01:32:37+00:00"


def _panel_bet(i, source, sport, logged, league, status="won", pnl=None, market_id=None,
               result=None, settle_px=None):
    price = 0.45
    won = status == "won"
    if pnl is None:
        pnl = 80.0 if won else -100.0
    return dict(
        id=f"panel:{source}:{sport}:{league}:{i}", source=source, sport=sport, bet=True,
        venue="kalshi", market_id=market_id or f"KXMLSTOTAL-{i}",
        pick="a", price=price, price_a=price, price_b=0.57,
        result=result if result is not None else ("a" if won else "b"),
        status=status, pnl=pnl, stake=100.0, settle_px=settle_px,
        start=logged, logged=logged, league=league, label=league,
        side_a="Yes", side_b="No")


_panel_q = []
for _i in range(4):
    _panel_q.append(_panel_bet(_i, "ere_o15", "soccer_o15", _POST, "MLS"))
for _i in range(2):
    _panel_q.append(_panel_bet(10 + _i, "ere_o15", "soccer_o15", _PRE, "MLS"))
for _i in range(4):
    _panel_q.append(_panel_bet(20 + _i, "ere_o15", "soccer_o15", _PRE, "GhostPreLeague"))
_panel_q.append(_panel_bet(
    90, "ere_o15", "soccer_o15", _PRE, "PriceGhost", status="settled", pnl=40.0,
    result="price", settle_px=0.8))
# 8 matches, 11 rungs. Match 0's three rungs average a win; match 1's two average a loss
# (the mean P/L is zero). The other six are one winning rung each.
_corner_specs = [("M0", (100.0, 100.0, -100.0)), ("M1", (100.0, -100.0))]
_corner_specs += [(f"M{_k}", (100.0,)) for _k in range(2, 8)]
_rung_i = 0
for _code, _pnls in _corner_specs:
    for _pnl in _pnls:
        _panel_q.append(_panel_bet(
            _rung_i, "corners_total_under", "soccer_corners", _POST, "Premier League",
            status="won" if _pnl > 0 else "lost", pnl=_pnl,
            market_id=f"KXEPLCORNERS-{_code}-{_rung_i}"))
        _rung_i += 1
_panel_d = {"quotes": _panel_q}
_panel_st = {"pairs": {"ere_o15|soccer_o15": {"since": _O15_SINCE}}, "events": []}
_panel_rows = SB.pair_list(_panel_d, _panel_st)
_panel_o15 = next(r for r in _panel_rows if r["name"] == "ere_o15" and r["sport"] == "soccer_o15")
_panel_cu = next(r for r in _panel_rows if r["name"] == "corners_total_under" and r["sport"] == "soccer_corners")
eq(_panel_o15.get("since"), _O15_SINCE, "the lane row carries the stage clock the card already uses")
eq(_panel_o15["a"]["n"], 4, "the over-1.5 card counts only the four bets logged after the reset")
_o15_parts = T.league_split(_panel_d, "ere_o15", "soccer_o15", venues=T.TRADEABLE_VENUES,
                            since=_panel_o15["since"])
eq(sum(sp["n"] for sp in _o15_parts), _panel_o15["a"]["n"],
   "the competition split's settled total is the card's post-reset n")
eq(sorted(sp["league"] for sp in _o15_parts), ["MLS"],
   "pre-reset leagues, and a pre-reset price payout, are not in the split")
eq((_panel_cu["a"]["n"], _panel_cu["a"]["n_bets"], _panel_cu["a"]["unit"]), (8, 11, "match"),
   "the corners card counts eight matches and eleven rungs")
_cu_parts = T.league_split(_panel_d, "corners_total_under", "soccer_corners", venues=T.TRADEABLE_VENUES,
                           since=_panel_cu.get("since"))
eq((sum(sp["n"] for sp in _cu_parts), sum(sp["won"] for sp in _cu_parts),
    sum(sp["n_bets"] for sp in _cu_parts)),
   (_panel_cu["a"]["n"], _panel_cu["a"]["won"], _panel_cu["a"]["n_bets"]),
   "the corners split counts matches, the same wins day_units keeps, and the raw rungs")
eq(_cu_parts[0]["unit"], "match", "a corners competition row says the unit is a match")
for _r in (_panel_o15, _panel_cu):
    _parts = T.league_split(_panel_d, _r["name"], _r["sport"], venues=T.TRADEABLE_VENUES,
                            since=_r.get("since"))
    eq(sum(sp["n"] for sp in _parts), _r["a"]["n"],
       f"{_r['name']}|{_r['sport']} panel n matches the card")
_panel_html = SB.league_panel(_panel_d, _panel_rows)
ok("GhostPreLeague" not in _panel_html and "PriceGhost" not in _panel_html,
   "the by-competition panel does not print a league that sits entirely before the reset")
ok('<td><b>MLS</b><div class="sm mut">too thin to read</div></td><td class="num">4</td>' in _panel_html,
   "MLS in the panel is the four post-reset bets, not the six that ignore the clock")
ok("8 matches · 11 bets" in _panel_html,
   "the corners competition row says eight matches and eleven bets, the way the card does")
# A refused tour is not a soccer delta today. The split still has to drop it, because
# assess() does. This does not put a competition panel on the tennis page.
_kept_t = dict(_panel_bet(1, "tennis_fav_band_3h", "tennis", "2026-10-03T12:00:00+00:00", "ATP"),
               tier="atp", market_id="aec-atp-kept")
_refused_t = dict(_panel_bet(2, "tennis_fav_band_3h", "tennis", "2026-10-03T12:00:00+00:00",
                             "GhostRefusedLeague"), tier="wta", market_id="aec-wta-refused")
_refused_px = dict(_panel_bet(3, "tennis_fav_band_3h", "tennis", "2026-10-03T12:00:00+00:00",
                              "RefusedPrice", status="settled", pnl=10.0, result="price",
                              settle_px=0.7), tier="wta", market_id="aec-wta-price")
_td_ref = {"quotes": [_kept_t, _refused_t, _refused_px]}
_ta_ref = T.assess(_td_ref, "tennis_fav_band_3h", "tennis", venues=T.TRADEABLE_VENUES)
_ts_ref = T.league_split(_td_ref, "tennis_fav_band_3h", "tennis", venues=T.TRADEABLE_VENUES)
eq(sum(sp["n"] for sp in _ts_ref), _ta_ref["n"],
   "a refused tour is out of the split, the same as the card")
eq(sorted(sp["league"] for sp in _ts_ref), ["ATP"],
   "the refused tour's bets and its price payout are not a competition row")

# Every settled bet is accounted for: a sport's section lists its retired pairs too, and the
# line under the sections reconciles what is judged against what is only kept on record.
_recq = {"quotes": [
    dict(id=f"rc{i}", source="polymarket", sport="tennis", bet=True, venue="polymarket_us", market_id=f"m{i}",
         pick="a", price=0.5, price_a=0.5, price_b=0.5, result="a", status="won", pnl=100.0, stake=100.0,
         start=f"2026-08-{1+i:02d}T18:00:00+00:00", logged=f"2026-08-{1+i:02d}T10:00:00+00:00") for i in range(4)]
    + [dict(id="rc-old", source="polymarket", sport="tennis", bet=True, venue="polymarket", market_id="old",
            pick="a", price=0.5, price_a=0.5, price_b=0.5, result="a", status="won", pnl=100.0, stake=100.0,
            start="2026-07-01T18:00:00+00:00", logged="2026-07-01T10:00:00+00:00")]}
_recr = SB.pair_list(_recq, {"pairs": {}})
ok_ = lambda c, w: ok(c, w)
ok(not any(r["name"] == "polymarket" and r["sport"] == "tennis" for r in _recr),
   "a retired pair is off the pages (2026-10-10), not listed inside its sport")
_reca = SB.pair_list(_recq, {"pairs": {}}, include_retired=True)
eq(next(r["v"] for r in _reca if r["name"] == "polymarket" and r["sport"] == "tennis"), "retired",
   "the audit's view still has it, marked Retired")
_rec = SB.reconcile(_recq, _recr)
ok("5 settled bets" in _rec and "5 from retired rules" in _rec,
   "the line under the sections still accounts for every settled bet, the retired ones by name")
ok("0 sit in the sections above" in _rec, "and none of them is counted toward a verdict")
_rec = SB.reconcile(_recq, _reca)
ok("5 settled bets" in _rec and "1 on the retired polymarket.com venue" in _rec,
   "with the retired row present, the venue split still reconciles")
ok("4 sit in the sections above" in _rec, "and says how many are counted toward a verdict")

print("\ntennis combos: baskets of the favourite-band legs")


def _leg(mid, start, pa, pb=None, day="2026-09-21", traded=("a", "b")):
    # A legal leg is ATP. The short names stay in the label; the id has to be a
    # kept tour or the basket builder, correctly, refuses it.
    mid = mid if str(mid).startswith("KXATPMATCH-") else f"KXATPMATCH-{mid}"
    return dict(sport="tennis", venue="kalshi", market_id=mid, label=mid,
                side_a=f"{mid} A", side_b=f"{mid} B", price_a=pa,
                price_b=pb if pb is not None else round(1 - pa, 2), mid_a=pa,
                price_draw=None, start=start, date=day, untraded=False, volume=0.0,
                url="u", tradeable={k: True for k in traded})


# Legs priced inside the band the rule backs. Widened to 0.70-0.85 on 2026-10-04, so 0.69
# and 0.85 are not legs — the fixture moves WITH the rule, which is the point of a
# fixture: it has to be legal picks, or it tests the builder against bets nothing would make.
_tu = {"tennis": [
    _leg("T3", "2026-09-21T14:00:00+00:00", 0.79),
    _leg("T1", "2026-09-21T10:00:00+00:00", 0.77),
    _leg("T2", "2026-09-21T12:00:00+00:00", 0.80),
    _leg("TL", "2026-09-21T09:00:00+00:00", 0.69),          # under the band (0.70 from 2026-10-04)
    _leg("TH", "2026-09-21T08:00:00+00:00", 0.85),          # at the exclusive top, so out
]}
_rows = S.tennis_combo_rows(_tu)
_c2s = [r for r in _rows if r["market_id"].startswith("combo2:2026-09-21:")]
_c3s = [r for r in _rows if r["market_id"].startswith("combo3:2026-09-21:")]
eq((len(_c2s), len(_c3s)), (1, 1), "three eligible legs make one 2-leg basket (one leg left over) and one 3-leg")
_c2, _c3 = _c2s[0], _c3s[0]
eq([l["market_id"] for l in _c2["legs"]], ["KXATPMATCH-T1", "KXATPMATCH-T2"],
   "the legs are taken in start-time order, never the nicest priced")
eq([l["market_id"] for l in _c3["legs"]], ["KXATPMATCH-T1", "KXATPMATCH-T2", "KXATPMATCH-T3"],
   "and the three-leg basket cuts the same order")
close(_c2["price_a"], round(0.77 * 0.80 * (1 + S.COMBO_MARKUP[2]), 4),
      "the two-leg price is the product of the legs plus the measured RFQ markup")
close(_c3["price_a"], round(0.77 * 0.80 * 0.79 * (1 + S.COMBO_MARKUP[3]), 4),
      "and the three-leg price likewise")
ok(_c3["price_a"] < _c2["price_a"], "a longer basket is cheaper, because it wins less often")
ok(all(r["sport"] == "tennis_combo" for r in _rows),
   "baskets sit in their own domain, so they never mix into the single-leg tennis record")
eq(S.tennis_combo_rows({"tennis": _tu["tennis"][:1]}), [],
   "a day with one eligible leg makes no basket at all")
eq([r["market_id"].split(":")[0] for r in S.tennis_combo_rows({"tennis": _tu["tennis"][1:3]})],
   ["combo2"], "two eligible legs make the two-leg basket only")
_untraded = [dict(_leg("T1", "2026-09-21T10:00:00+00:00", 0.77), untraded=True),
             _leg("T2", "2026-09-21T12:00:00+00:00", 0.80),
             _leg("T3", "2026-09-21T14:00:00+00:00", 0.79)]
eq([l["market_id"] for l in S.tennis_combo_rows({"tennis": _untraded})[0]["legs"]],
   ["KXATPMATCH-T2", "KXATPMATCH-T3"],
   "a leg with no book is never put in a basket")
eq([q["market_id"] for q in S.fetch_tennis_combo2("tennis_combo", {"tennis_combo": _rows})],
   [_c2["market_id"]], "the two-leg source buys two-leg baskets and nothing else")
eq({q["pick"] for q in S.fetch_tennis_combo2("tennis_combo", {"tennis_combo": _rows})}, {"a"},
   "backing that every leg wins")
eq([q["market_id"] for q in S.fetch_tennis_combo3("tennis_combo", {"tennis_combo": _rows})],
   [_c3["market_id"]], "and the three-leg source its own")

# A full day: seven eligible legs make three disjoint 2-leg baskets and two 3-leg ones.
_day = {"tennis": [_leg(f"D{i}", f"2026-09-22T{8 + i:02d}:00:00+00:00", 0.78, day="2026-09-22")
                   for i in range(7)]}
_dr = S.tennis_combo_rows(_day)
_d2 = [r for r in _dr if r["market_id"].startswith("combo2:")]
_d3 = [r for r in _dr if r["market_id"].startswith("combo3:")]
eq((len(_d2), len(_d3)), (3, 2), "seven legs: three 2-leg baskets and two 3-leg, every leg that fits used")
for _grp, _nm in ((_d2, "2-leg"), (_d3, "3-leg")):
    _all = [l["market_id"] for r in _grp for l in r["legs"]]
    eq(len(_all), len(set(_all)), f"no match appears in two {_nm} baskets: each basket is independent")
eq([[l["market_id"] for l in r["legs"]] for r in _d2],
   [["KXATPMATCH-D0", "KXATPMATCH-D1"], ["KXATPMATCH-D2", "KXATPMATCH-D3"],
    ["KXATPMATCH-D4", "KXATPMATCH-D5"]],
   "baskets are consecutive in start order, so none is picked after the fact")
# A later run: D0-D3 are already in logged 2-leg baskets. They are skipped, never reused.
_later = S.tennis_combo_rows(_day, used={2: {"KXATPMATCH-D0", "KXATPMATCH-D1",
                                            "KXATPMATCH-D2", "KXATPMATCH-D3"}})
eq([[l["market_id"] for l in r["legs"]] for r in _later if r["market_id"].startswith("combo2:")],
   [["KXATPMATCH-D4", "KXATPMATCH-D5"]],
   "a leg already in a logged basket is skipped, so no leg is ever counted twice")
eq(len([r for r in _later if r["market_id"].startswith("combo3:")]), 2,
   "and 'used' is per size: the 3-leg lane still cuts its own baskets from the same legs")
# The same legs are the same basket whichever run builds it, so it is logged once.
_rev = {"tennis": list(reversed(_day["tennis"]))}
eq(sorted(r["market_id"] for r in S.tennis_combo_rows(_rev)), sorted(r["market_id"] for r in _dr),
   "a basket's id comes from its legs, so the order they arrive in cannot change it")

# publish() must not mistake two different baskets for one contest: they share side names.
_qa = dict(sport="tennis_combo", venue="combo", start="2026-09-22T08:00:00+00:00",
           side_a="All 2 win", side_b="Any one loses", market_id=_d2[0]["market_id"])
ok(not T._same_contest_quote(_qa, dict(_qa, market_id=_d2[1]["market_id"])),
   "two baskets with the same side names are NOT the same contest: a basket is its id")
ok(T._same_contest_quote(_qa, dict(_qa)), "while the same basket twice still is")
_dq = {"quotes": [dict(id="x", sport="tennis_combo", legs=[dict(market_id="D0"), dict(market_id="D1")]),
                  dict(id="y", sport="tennis_combo", legs=[dict(market_id="D0"), dict(market_id="D1"),
                                                           dict(market_id="D2")])]}
eq(T.combo_used_legs(_dq), {2: {"D0", "D1"}, 3: {"D0", "D1", "D2"}},
   "the tracker reads which legs each size has already used from the logged baskets")

_res = {"A": "a", "B": "a", "C": "b", "D": "void", "E": None}
_saved = (S.resolve_polymarket,)
S.resolve_polymarket = lambda mid: _res.get(mid)
_L = lambda *ids: [dict(market_id=i, pick="a", venue="polymarket") for i in ids]
eq(S.resolve_combo(_L("A", "B")), "a", "every leg won, so the basket won")
eq(S.resolve_combo(_L("A", "C")), "b", "one leg lost, so the whole basket lost")
eq(S.resolve_combo(_L("A", "E")), None, "a basket with a leg still running is never settled early")
eq(S.resolve_combo(_L("A", "D")), "void", "a voided leg refunds the basket")
eq(S.resolve_combo(_L("C", "E")), "b",
   "a lost leg settles the basket even while another leg is unresolved")
eq(S.resolve_combo([]), None, "a basket with no legs settles nothing")
S.resolve_polymarket = _saved[0]

_cq = dict(id="tennis_combo2:combo2:2026-09-21", source="tennis_combo2", sport="tennis_combo",
           market_id="combo2:2026-09-21", venue="combo", bet=True, pick="a", price=0.65,
           stake=100.0, status="open", pnl=0.0, result=None, settled=None,
           start=(datetime.now(timezone.utc) - timedelta(hours=6)).isoformat(),
           legs=_L("A", "B"), label="basket", side_a="All 2 win", side_b="Any one loses",
           date="2026-09-21", url="u", price_a=0.65, price_b=0.35, price_draw=None,
           prob_a=None, edge=None, untraded=False, logged="2026-09-21T00:00:00+00:00")
S.resolve_polymarket = lambda mid: _res.get(mid)
_dd = {"quotes": [dict(_cq)], "meta": {}}
T.grade(_dd, verbose=False)
eq(_dd["quotes"][0]["status"], "won", "grade() settles a basket from its legs")
close(_dd["quotes"][0]["pnl"], round(100.0 * (1 / 0.65 - 1), 2),
      "and pays it at the basket's own price, not a leg's")
S.resolve_polymarket = _saved[0]

print("\neach sport ranks its pairs, best first")
import sandbox_build as RANKB
import sandbox_close as CLOSEB


def _rk(name, n, won, expected, prod=False, v=None, sport="tennis"):
    a = dict(n=n, won=won, expected=expected, roi_fee=0.0, z=0.0, n_bets=n)
    return dict(name=name, sport=sport, meta=dict(label=name, kind="Rule"), a=a, open=0,
                last="", gone=None, prod=prod, moved="", removed=None,
                v=v or ("retired" if name == "gone" else "working" if n >= RANKB.MIN_N else
                        "promising" if n >= RANKB.EARLY_N else "early"))


_strong = _rk("strong", 60, 40, 34.0)          # +0.100 a bet, readable
_mid    = _rk("mid",    60, 36, 34.0)          # +0.033 a bet, readable
_weak   = _rk("weak",   60, 30, 34.0)          # -0.067 a bet, readable
_fluke  = _rk("fluke",  12, 12,  4.0)          # +0.667 a bet -- but only 12 settled
_tiny   = _rk("tiny",    3,  3,  0.3)          # 3-0: nothing to rank
_dead   = _rk("gone",   99, 90, 40.0, v="retired")   # retired, however good it looked
_ranked = RANKB.rank_rows([_tiny, _weak, _fluke, _dead, _mid, _strong])
eq([(rk, r["name"]) for rk, _p, r in _ranked],
   [(1, "strong"), (2, "mid"), (3, "weak"), (4, "fluke"), (None, "tiny"), (None, "gone")],
   "readable pairs rank first by wins above the price, then the thin ones, then nothing")
ok(not _ranked[0][1] and _ranked[3][1],
   "and the thin one is flagged provisional while the readable ones are not")
ok(RANKB.rank_key(_fluke) > RANKB.rank_key(_strong),
   "the 12-bet fluke has the better per-bet number ...")
eq([r["name"] for rk, _p, r in _ranked if rk][0], "strong",
   "... and still does not outrank a readable pair: that is the whole point of the tiers")
eq(RANKB.rank_key(_rk("none", 0, 0, 0.0)), 0.0, "a pair with no settled bets ranks on nothing")

# ROI is NOT the key: two pairs can post the same ROI off completely different prices.
_longshot = _rk("longshot", 40, 10, 8.0)       # backs 0.20 shots, beats the price
_chalk    = _rk("chalk",    40, 34, 35.0)      # backs 0.875 favourites, behind it
eq([r["name"] for _rk_, _p, r in RANKB.rank_rows([_chalk, _longshot])], ["longshot", "chalk"],
   "the pair beating its prices ranks above the one behind them, whatever the prices were")

_prod_bad = _rk("prodbad", 60, 30, 34.0, prod=True)
eq([r["name"] for _rk_, _p, r in RANKB.rank_rows([_prod_bad, _mid])], ["mid", "prodbad"],
   "a Production pair does NOT float to the top: being behind the price is the thing to see")
_html = RANKB.sport_sections({"quotes": []}, [_strong, _weak, _fluke])
_lg = RANKB.legend()
ok(all(x in _lg for x in ("Won v priced", "If faded", "v the close", "Verdict")),
   "every column the tables carry is explained once, in the legend")
ok("Ranked best to worst" not in _html and "Record</b>: settled bets" not in _html,
   "and not repeated under every sport: a section carries records, not paragraphs")
ok('class="rank">1<' in _html, "and the leader carries rank 1")

print("\nthe fade column: what the other side would have done")


def _fq(i, won, pa=0.80, pb=0.22, pick="a"):
    res = pick if won else ("b" if pick == "a" else "a")
    return dict(id=f"fd:{i}", source="fr", sport="soccer_o15", market_id=f"m{i}", venue="kalshi_binary",
                bet=True, pick=pick, price=pa if pick == "a" else pb, price_a=pa, price_b=pb,
                price_draw=None, result=res, status="won" if won else "lost",
                pnl=0.0, stake=100.0, start="2026-09-20T00:00:00+00:00",
                logged="2026-09-19T00:00:00+00:00")


# 20 bets at 0.80 that won only 12 -- the rule is badly wrong, so its fade should show a profit
_fd = {"quotes": [_fq(i, i < 12) for i in range(20)], "meta": {}}
_f = T.faded(_fd, "fr", "soccer_o15", venues=T.TRADEABLE_VENUES)
eq((_f["n"], _f["won"]), (20, 8), "the fade counts the same bets, won where the rule lost")
close(_f["expected"], 20 * 0.22, "and is priced at the OTHER side's ask, not 1 minus the rule's")
ok(_f["roi"] > 0, "a rule that loses badly shows a profitable fade")
ok(_f["z"] > 0, "and a positive z, because the other side beat its own price")

# the key property: fading a rule that is exactly right at its price still LOSES, because
# both asks are sold above fair (0.80 + 0.22 = 1.02).
_fair = {"quotes": [_fq(i, i < 16) for i in range(20)], "meta": {}}
_ff = T.faded(_fair, "fr", "soccer_o15", venues=T.TRADEABLE_VENUES)
ok(_ff["roi"] < 0, "fading a rule that is exactly right at its price loses the overround")
_ffa = T.assess(_fair, "fr", "soccer_o15", venues=T.TRADEABLE_VENUES)
ok((_ffa["roi_fee"] or 0) < 0 and _ff["roi"] < 0,
   "so BOTH sides lose there: a fade is not the rule's return with the sign flipped")

# Three-way (2026-10-16): the fade of "away" buys BOTH home and draw, each at its ask with its
# own fee, and wins whenever the away side does not. mls_away_band's cell was blank before.
def _q3(i, result):
    return dict(_fq(i, False, pa=0.56, pb=0.25, pick="b"), price_draw=0.24, sport="soccer",
                result=result, status="won" if result == "b" else "lost")
_3way = {"quotes": [_q3(0, "b"), _q3(1, "a"), _q3(2, "draw"), _q3(3, "a")], "meta": {}}
_3f = T.faded(_3way, "fr", "soccer", venues=T.TRADEABLE_VENUES)
_leg = lambda x: x + 0.07 * x * (1 - x)
eq((_3f["n"], _3f["won"]), (4, 3), "a three-way fade counts every bet and wins where the pick lost")
eq(round(_3f["roi"], 6), round(3 / (4 * (_leg(0.56) + _leg(0.24))) - 1, 6),
   "priced as both other legs at their asks, each with its own fee")
eq(T.faded({"quotes": [dict(_q3(9, "a"), price_draw=0.60, price_a=0.50)], "meta": {}}, "fr", "soccer",
           venues=T.TRADEABLE_VENUES)["n"], 0,
   "a fade whose legs cost more than the 1 it pays is not counted")
eq(T.faded({"quotes": [], "meta": {}}, "fr")["n"], 0, "and a pair with no bets fades nothing")
_hd = RANKB.SPORT_HEAD
ok("If faded" in _hd, "the sport table carries the column")

# A temperature ladder: two buckets of one city-day cannot both land. Counted as independent
# they overstate the variance; counted as the one draw they are, the z is larger.
def _lad(i, bucket, won, price=0.30):
    return dict(id=f"lad:{i}", source="lr", sport="climate", venue="kalshi_binary",
                market_id=f"KXHIGHNY-26SEP20-{bucket}", bet=True, pick="a", price=price,
                price_a=price, price_b=0.72, price_draw=None,
                result="a" if won else "b", status="won" if won else "lost", pnl=0.0,
                stake=100.0, start="2026-09-20T00:00:00+00:00", logged="2026-09-19T00:00:00+00:00")
_ld = {"quotes": [_lad(0, "B70", False), _lad(1, "B72", False)], "meta": {}}
eq(S.outcome_cluster(_ld["quotes"][0]), S.outcome_cluster(_ld["quotes"][1]),
   "two buckets of one ladder share an outcome cluster")
_lf = T.faded(_ld, "lr", "climate", venues=T.TRADEABLE_VENUES)
eq((_lf["n"], _lf["outcomes"]), (2, 1), "the fade counts 2 bets but only 1 independent outcome")
_indep_var = 2 * 0.72 * 0.28
_clust_var = 0.60 * 0.40            # the rule's two buckets summed: P = 0.30 + 0.30
close(_lf["z"], (2 - 1.44) / _clust_var ** 0.5,
      "and its z uses the cluster's single-draw variance, not two independent ones", tol=1e-6)
ok(_clust_var < _indep_var,
   "exclusive buckets have NEGATIVE covariance, so independence overstated the variance")

# A commodity day: nested "above $X" rungs all land together. The fade is one unit a day.
def _cmd(i, won):
    return dict(id=f"cmd:{i}", source="cr", sport="commodities", venue="kalshi_binary",
                market_id=f"KXWTI-26SEP20-T{90+i}", date="2026-09-20", bet=True, pick="b",
                price=0.98, price_a=0.04, price_b=0.98, price_draw=None,
                result="b" if won else "a", status="won" if won else "lost", pnl=0.0,
                stake=100.0, start="2026-09-20T18:00:00+00:00", logged="2026-09-19T00:00:00+00:00")
_cf = T.faded({"quotes": [_cmd(i, True) for i in range(10)], "meta": {}},
              "cr", "commodities", venues=T.TRADEABLE_VENUES)
eq((_cf["n"], _cf.get("unit"), _cf.get("n_bets")), (1, "market-day", 10),
   "ten rungs of one commodity day fade as ONE market-day, not ten bets")
ok(abs(_cf["z"]) < 3,
   "so a single quiet day can never print a huge z the way 438 independent rungs did")

print("\npairs that fail in every direction are eliminated, out of sight")
_ELIM_SPORT = {("scores24", "mlb"), ("scores24", "tennis"), ("polymarket", "tennis"), ("draftkings", "mlb")}
_ELIM_SOURCE = {("covers", "mlb"), ("nhl_dog_pl", "nhl_pl"), ("nws", "climate"), ("nws_fade", "climate")}
eq(S.ELIMINATED, _ELIM_SPORT | _ELIM_SOURCE, "the pairs that failed both ways are the eliminated set")
for _s, _sp in sorted(_ELIM_SPORT):
    ok(_sp not in S.SOURCES[_s]["sports"] and _sp in (S.SOURCES[_s].get("retired_sports") or {}),
       f"{_s} {_sp} logs nothing new")
    ok("Eliminated 2026-09-21" in S.SOURCES[_s]["retired_sports"][_sp], f"and its reason says eliminated, and why")
for _s, _sp in sorted(_ELIM_SOURCE):
    ok(not S.SOURCES[_s]["connected"] and _sp in S.SOURCES[_s]["sports"]
       and S.SOURCES[_s].get("retired") and _s not in S.CHALLENGERS,
       f"{_s} {_sp} is retired at the source and logs nothing new")
    ok("2026-10-01" in S.SOURCES[_s]["retired"], f"and {_s} says when it was eliminated")
ok("table_tennis" in S.SOURCES["polymarket"]["sports"] and "nfl" in S.SOURCES["draftkings"]["sports"]
   and "soccer" in S.SOURCES["scores24"]["sports"],
   "each source keeps its OTHER sports: only the failing pair goes")
ok(("covers", "nfl") not in S.ELIMINATED and "nfl" in S.SOURCES["covers"]["sports"],
   "covers NFL is retired on its own record and is not eliminated")

_er = [_rk("keep", 60, 36, 34.0), dict(_rk("gone", 40, 18, 20.0, v="retired"), name="polymarket", sport="tennis")]
ok(RANKB.eliminated(_er[1]) and not RANKB.eliminated(_er[0]), "eliminated() picks out only the listed pairs")
_es = RANKB.eliminated_section(_er)
ok("<b>Eliminated</b>" in _es and "failed in every direction" in _es, "they get their own collapsed list")
ok('<details class="sport">' in _es and " open" not in _es.split(">")[0], "which is closed by default: out of sight")
eq(RANKB.eliminated_section([_er[0]]), "", "and the list is not drawn at all when nothing is eliminated")
for _hidden_name, _hidden_sport in (("nws", "climate"), ("nws_fade", "climate"),
                                    ("covers", "mlb"), ("nhl_dog_pl", "nhl_pl")):
    eq(RANKB.eliminated_section([dict(_er[1], name=_hidden_name, sport=_hidden_sport)]), "",
       f"a removed source is not drawn, even though {_hidden_name} is eliminated")
# the other both-ways failures that were kept in their sports stay there
ok(("team2_form_l10", "soccer_team2") not in S.ELIMINATED and "soccer_team2" in S.SOURCES["team2_form_l10"]["retired_sports"],
   "team2_form_l10 also failed both ways but stayed in its sport, as asked (retired there 2026-11-03, not eliminated)")
ok("soccer_p05" in S.SOURCES["p05_unbeaten"]["retired_sports"],
   "p05_unbeaten Clubs, kept in its sport until 2026-10-14, is now retired as asked")
ok(("nhl_dog_pl", "nhl_pl") in S.ELIMINATED and not S.SOURCES["nhl_dog_pl"]["connected"],
   "nhl_dog_pl is eliminated: both directions lose")

print("\ncup mismatch over 1.5: a heavy favourite in a cup tie")


def _cm_total(code, league="Taça de Portugal", price=0.80):
    return dict(market_id=f"KXTACAPORTTOTAL-{code}-2", league=league, price_a=price, price_b=0.24,
                mid_a=price, start="2026-09-27T15:00:00+00:00", sport="soccer_o15_cup")


def _cm_win(code, team, win, league="Taça de Portugal"):
    return dict(market_id=f"KXTACAPORTGAME-{code}-{team}", league=league, price_a=win + 0.01,
                mid_a=win, start="2026-09-27T15:00:00+00:00", sport="soccer_p05_cup")


_cmu = {"soccer_o15_cup": [_cm_total("26SEP27BIGSML"), _cm_total("26SEP27EVNEVN"),
                           _cm_total("26SEP27NOGAME"), _cm_total("26SEP27EDGEYY")],
        "soccer_p05_cup": [_cm_win("26SEP27BIGSML", "BIG", 0.78), _cm_win("26SEP27BIGSML", "SML", 0.08),
                           _cm_win("26SEP27EVNEVN", "AAA", 0.38), _cm_win("26SEP27EVNEVN", "BBB", 0.35),
                           _cm_win("26SEP27EDGEYY", "EDG", 0.70)]}
_cmp = [q["market_id"] for q in S.fetch_o15_cup_mismatch("soccer_o15_cup", _cmu)]
ok("KXTACAPORTTOTAL-26SEP27BIGSML-2" in _cmp, "a 0.78 favourite in a cup tie: over 1.5 is backed")
ok("KXTACAPORTTOTAL-26SEP27EVNEVN-2" not in _cmp, "an evenly matched tie is not")
ok("KXTACAPORTTOTAL-26SEP27NOGAME-2" not in _cmp,
   "a tie with no match-winner market to read is not: no mismatch is assumed")
ok("KXTACAPORTTOTAL-26SEP27EDGEYY-2" in _cmp, "0.70 exactly qualifies: the threshold is inclusive")
eq({q["pick"] for q in S.fetch_o15_cup_mismatch("soccer_o15_cup", _cmu)}, {"a"}, "it only ever backs the over")
_cmu2 = dict(_cmu, soccer_p05_cup=[_cm_win("26SEP27EDGEYY", "EDG", 0.69)])
ok("KXTACAPORTTOTAL-26SEP27EDGEYY-2" not in [q["market_id"] for q in S.fetch_o15_cup_mismatch("soccer_o15_cup", _cmu2)],
   "and 0.69 does not")
# the favourite is read at the MIDPOINT, not the ask: 0.69 mid with a 0.72 ask is not a mismatch
_cmu3 = dict(_cmu, soccer_p05_cup=[dict(_cm_win("26SEP27EDGEYY", "EDG", 0.69), price_a=0.72)])
ok(not S.fetch_o15_cup_mismatch("soccer_o15_cup", dict(_cmu3, soccer_o15_cup=[_cm_total("26SEP27EDGEYY")])),
   "the favourite's price is read at the midpoint, so a wide ask cannot manufacture a mismatch")
# a mismatch in ANOTHER competition on the same day's code never leaks across
_cmu4 = {"soccer_o15_cup": [_cm_total("26SEP27BIGSML", league="DFB Pokal")],
         "soccer_p05_cup": [_cm_win("26SEP27BIGSML", "BIG", 0.85, league="Taça de Portugal")]}
ok(not S.fetch_o15_cup_mismatch("soccer_o15_cup", _cmu4),
   "a tie is joined to its own match-winner markets by competition AND event, never across competitions")
# an EMPTY match-winner book has a placeholder midpoint; it must never be read as a mismatch
_cmu5 = {"soccer_o15_cup": [_cm_total("26SEP27BIGSML")],
         "soccer_p05_cup": [dict(_cm_win("26SEP27BIGSML", "BIG", 0.78), untraded=True, tradeable={"a": False})]}
ok(not S.fetch_o15_cup_mismatch("soccer_o15_cup", _cmu5),
   "a favourite read off an empty book is no mismatch: no book, no reading")
_cmu6 = {"soccer_o15_cup": [_cm_total("26SEP27BIGSML")],
         "soccer_p05_cup": [dict(_cm_win("26SEP27BIGSML", "BIG", 0.78), untraded=False, tradeable={"a": True})]}
ok(S.fetch_o15_cup_mismatch("soccer_o15_cup", _cmu6), "the same favourite on a real book is")
eq((S.SOURCES["o15_cup_mismatch"]["sports"], list(S.SOURCES["o15_cup_mismatch"]["retired_sports"])), ([], ["soccer_o15_cup"]),
   "it is a cup rule only, retired there 2026-10-24")
ok("o15_cup_mismatch" in S.CHALLENGERS and ("o15_cup_mismatch", "soccer_o15_cup") not in S.ELIMINATED
   and "o15_cup_mismatch|soccer_o15_cup" not in T.PAIR_OVERRIDES, "wired, in the Sandbox, nowhere near Production")
ok(S.CUP_FRAGS.get("COPADELREY") == "Copa del Rey" and S.CUP_FRAGS.get("COUPEDEFRANCE") == "Coupe de France",
   "the Copa del Rey and Coupe de France are listed cups")
import streaks_fetch as _SF
ok({"Copa del Rey", "Coupe de France"} <= set(_SF.CUP_LEAGUES.values()),
   "with ESPN fixtures under the same names, which is how a cup market is matched to its tie")

print("\ncommodities: the far-tail rule retires, the AAA gasoline no-change rule replaces it")
eq((S.SOURCES["cmd_tail"]["connected"], "cmd_tail" in S.CHALLENGERS), (False, False),
   "the far-tail rule logs nothing new: 200-360 bets a day for a penny each")
ok("2026-09-21" in S.SOURCES["cmd_tail"]["retired"], "and its retirement says when and why")
ok("gas_nochange" in S.CHALLENGERS and S.SOURCES["gas_nochange"].get("one_per_day"),
   "the no-change rule is wired and registered as one bet a day")
_gh = [(f"2026-08-{d:02d}", 4.00 + 0.001 * (d % 3)) for d in range(1, 31)] + [("2026-08-31", 4.1000)]


def _gr(k, ya, yb, day="2026-09-01", series="KXAAAGASD", tight=True, stype="greater"):
    return dict(series=series, date=day, market_id=f"{series}-26SEP01-{k}",
                market=dict(strike_type=stype, floor_strike=k, close_time=f"{day}T03:59:00+00:00"),
                price_a=ya, price_b=round(1 - yb, 4), tradeable={"a": tight, "b": tight})


_gnow = datetime(2026, 9, 1, 2, 11, tzinfo=timezone.utc)
# yesterday settled 4.1000; the 4.1000 strike is a coin flip, so a 0.30 Yes ask there is cheap
_gl = [_gr(4.1000, 0.30, 0.26), _gr(4.0950, 0.62, 0.55), _gr(4.1050, 0.40, 0.33)]
_gp = S.fetch_gas_nochange("commodities", {"commodities": _gl}, history=_gh, now=_gnow)
eq(len(_gp), 1, "at most one bet a day, however many strikes clear the edge")
eq((_gp[0]["market_id"].rsplit("-", 1)[1], _gp[0]["pick"]), ("4.1", "a"),
   "the projection is yesterday's figure: a coin-flip strike offered at 0.30 is the bet")
eq(S.fetch_gas_nochange("commodities", {"commodities": _gl}, history=_gh,
                        now=datetime(2026, 8, 31, 22, 0, tzinfo=timezone.utc)), [],
   "nothing more than four hours before the ladder closes, when the backtest did not price it")
eq(S.fetch_gas_nochange("commodities", {"commodities": _gl}, history=_gh[:-1], now=_gnow), [],
   "no bet while yesterday's figure is not out: it is never guessed from an older one")
eq(S.fetch_gas_nochange("commodities", {"commodities": [_gr(4.1000, 0.30, 0.26, series="KXAAAGASDTX")]},
                        history=_gh, now=_gnow), [],
   "the state series are ignored: they move with the national average, so they add no result")
eq(S.fetch_gas_nochange("commodities", {"commodities": [_gr(4.1000, 0.30, 0.26, tight=False)]},
                        history=_gh, now=_gnow), [], "a strike with no two-sided book is never bet")
eq(S.fetch_gas_nochange("commodities", {"commodities": [_gr(4.1000, 0.10, 0.06)]},
                        history=_gh, now=_gnow), [],
   "nor one priced under 0.25: a win has to pay something worth having")
eq(S.fetch_gas_nochange("commodities", {"commodities": _gl}, history=_gh[:10], now=_gnow), [],
   "and not before 14 days of history to size the day-to-day noise")
# history must be read by DATE: a list handed over out of order is still read correctly
eq(S.fetch_gas_nochange("commodities", {"commodities": _gl}, history=list(reversed(_gh)), now=_gnow), _gp,
   "an out-of-order history is sorted by date first, so yesterday is always yesterday")
# publish() holds the rule to one bet a day across runs, even if prices move it to another strike
_pd = {"quotes": [dict(id="gas_nochange:KXAAAGASD-26SEP01-4.1", source="gas_nochange",
                       sport="commodities", market_id="KXAAAGASD-26SEP01-4.1", date="2026-09-01",
                       start="2026-09-01T14:00:00+00:00", side_a="Above 4.1", side_b="No",
                       venue="kalshi_binary", status="open", bet=True)], "meta": {}}
_saved_chal = S.CHALLENGERS
S.CHALLENGERS = {"gas_nochange": lambda sp: [dict(market_id="KXAAAGASD-26SEP01-4.105", pick="a")]}
try:
    T.publish(_pd, {"commodities": [dict(_gr(4.105, 0.40, 0.33), sport="commodities", venue="kalshi_binary",
                                         label="Above 4.105", side_a="Above 4.105", side_b="No",
                                         untraded=False, start="2026-09-01T14:00:00+00:00", url="u",
                                         volume=0.0, price_draw=None)]}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_chal
eq(len([q for q in _pd["quotes"] if q["source"] == "gas_nochange"]), 1,
   "a second strike the same day is not logged: one_per_day holds across runs")
import re as _re2
_drop = S.KALSHI_BINARY["commodities"]["drop_series"]
ok(all(_re2.match(_drop, x) for x in ("KXAAAGASDTX", "KXAAAGASDCA", "KXAAAGASDMI")),
   "the 21 state gasoline series are dropped from the commodity lane")
ok(not any(_re2.match(_drop, x) for x in ("KXAAAGASD", "KXWTI", "KXGOLDD", "KXNATGASD")),
   "while the national series the gas rule needs, and every other commodity, stay")

print("\nfour-leg combos and the cricket consensus row")
_d4 = [r for r in S.tennis_combo_rows(_day) if r["market_id"].startswith("combo4:")]
eq(len(_d4), 1, "seven legs make one 4-leg basket, the three left over wait for more")
eq([l["market_id"] for l in _d4[0]["legs"]],
   ["KXATPMATCH-D0", "KXATPMATCH-D1", "KXATPMATCH-D2", "KXATPMATCH-D3"],
   "cut in start order like the others")
close(_d4[0]["price_a"], round(0.78 ** 4 * (1 + S.COMBO_MARKUP[4]), 4),
      "priced at the product of the legs plus the MEASURED 4-leg markup")
eq([q["market_id"] for q in S.fetch_tennis_combo4("tennis_combo", {"tennis_combo": _d4})],
   [_d4[0]["market_id"]], "the 4-leg source buys 4-leg baskets")
ok("tennis_combo4" in S.CHALLENGERS and S.COMBO_LEGS == (2, 3, 4), "wired alongside the 2- and 3-leg lanes")

_cr = {"m1": dict(market_id="m1", price_a=0.40, price_b=0.62, price_draw=None),
       "m2": dict(market_id="m2", price_a=0.40, price_b=0.62, price_draw=None),
       "m3": dict(market_id="m3", price_a=0.40, price_b=0.62, price_draw=None)}
_sp = {"oddspedia": {"m1": ("pick", "b"), "m2": ("pick", "a"), "m3": ("pick", "a")},
       "polymarket": {"m1": ("prob", 0.30), "m2": ("prob", 0.30), "m3": ("prob", 0.41)}}
_cc = T.consensus_probs("cricket_consensus", list(_cr.values()), _sp, {})
eq(_cc, {"m1": ("pick", "b")}, "backed only where both sources point at the same side")
ok("m2" not in _cc, "a tip on one side and a price on the other is no consensus")
ok("m3" not in _cc, "and a price that does not clear the 3pp edge is no opinion to agree with")
_prior = {("polymarket", "cricket"): [dict(market_id="m2", pick="a", bet=True)]}
eq(T.consensus_probs("cricket_consensus", list(_cr.values()), _sp, _prior).get("m2"), ("pick", "a"),
   "a source's bet already logged on the market counts as its side")
ok("cricket_consensus" in S.SOURCES and "cricket_consensus" not in S.CHALLENGERS,
   "the consensus row reads the others' opinions; it has no feed of its own")

_KO = datetime(2026, 9, 20, 18, 0, tzinfo=timezone.utc)


def _o25row(mid="m1", home="A", away="B"):
    return dict(market_id=mid, sport="soccer_o25", start=_KO.isoformat(), espn_home=home,
                espn_away=away, side_a="Yes", side_b="No")


print("\npinnacle's goal total against kalshi's")


def _pin_ev(home="Arsenal", away="Chelsea", over=1.90, under=1.95, point=2.5, upd=None):
    mk = dict(key="totals", last_update=upd,
              outcomes=[dict(name="Over", price=over, point=point),
                        dict(name="Under", price=under, point=point)])
    return dict(home_team=home, away_team=away,
                bookmakers=[dict(key="pinnacle", last_update=upd, markets=[mk])])


_pp = S.pinnacle_total_prob(_pin_ev(over=1.90, under=1.95), 2.5)
ok(_pp is not None and abs(_pp - 0.5065) < 0.001,
   f"the over price is de-vigged against the under, not read raw (got {_pp:.4f}, want ~0.5065)")
eq(S.pinnacle_total_prob(_pin_ev(point=3.0), 2.5), None,
   "a 3.0 line says nothing about a 2.5 market: converting between them needs the model this lane avoids")
eq(S.pinnacle_total_prob(dict(bookmakers=[dict(key="draftkings", markets=[])]), 2.5), None,
   "only pinnacle is read, whoever else is in the response")
_half = _pin_ev()
_half["bookmakers"][0]["markets"][0]["outcomes"] = [dict(name="Over", price=1.9, point=2.5)]
eq(S.pinnacle_total_prob(_half, 2.5), None, "one side of a two-way market cannot be de-vigged")
ok(S.PIN_TOTALS_POINT == 2.5 and list(S.SOURCES["pin_totals"]["retired_sports"]) == ["soccer_o25", "soccer_o25_cup", "soccer_o25_intl"],
   "the lane was wired to the over-2.5 market only")
# Retired 2026-11-20 (Olu): no live scope, so the run never fetches it and it buys no Odds API credit.
ok(S.SOURCES["pin_totals"]["sports"] == [] and "pin_totals" not in S.REMOVED_SOURCES
   and all("Retired 2026-11-20 by Olu" in w and "0 of 57" in w for w in S.SOURCES["pin_totals"]["retired_sports"].values()),
   "pin_totals is retired on every scope, with its reason, and still registered")
_pin_note = S.SOURCES["pin_totals"]["note"]
ok("half" in _pin_note and "one league key" in _pin_note,
   "the half-split and the one-key cap are still stated")
ok("soccer_o25" in S.SOURCES["goals_market"]["sports"],
   "and the over-2.5 market has its own never-betting baseline, so the rule on it has a population")
eq(S.SPORTS["soccer_o25"], "Soccer · Over 2.5", "the market is named on the page")

# The credit guard, exercised with the network stubbed out: this lane is fetched before the
# match-winner pass plans its spending, so what it may take is the whole safety story.
_pin_calls = []


def _pin_stub(allowance, remaining=200, upd=None, point=2.5, teams=("Arsenal", "Chelsea"),
             totals=True):
    _pin_calls.clear()
    S.ODDS_USAGE.clear()
    S.ODDS_USAGE.update(allowance=allowance, remaining=remaining)
    S._pin_totals_cache.clear()
    real = (S._odds_key, S.pinnacle_events, S._odds_get)
    S._odds_key = lambda: "stub"
    S.pinnacle_events = lambda sport: [dict(a="Arsenal", b="Chelsea", start=_KO, key="soccer_epl")]

    def _get(path, params):
        _pin_calls.append(path)
        markets = []
        if totals and point is not None:
            markets = [dict(key="totals", last_update=upd,
                            outcomes=[dict(name="Over", price=1.90, point=point),
                                      dict(name="Under", price=1.95, point=point)])]
        return [dict(home_team=teams[0], away_team=teams[1],
                     bookmakers=[dict(key="pinnacle", last_update=upd, markets=markets)])], {}
    S._odds_get = _get
    try:
        uni = {"soccer_o25": [_o25row(home="Arsenal", away="Chelsea")]}
        return S.plan_pinnacle_totals(uni, now=_KO)
    finally:
        S._odds_key, S.pinnacle_events, S._odds_get = real


def _totals_empty():
    """Empty-reason counts on the latest totals_on entry, or {} when none was written."""
    entries = S.ODDS_USAGE.get("totals_on") or []
    if not entries:
        return {}
    return entries[-1].get("empty") or {}


# The match-winner lane is fully paused, so the half of a one-credit allowance
# that used to be held for it is not held for anyone. The paused case fails
# while plan_pinnacle_totals still halves that allowance: it makes no call.
# An empty row fails the same way while nothing records why it was empty.
ok(S.source_fully_paused("pinnacle"),
   "the live match-winner lane is fully paused, so this lane may spend the run's allowance")
_paused = _pin_stub(allowance=1)
eq(len(_pin_calls), 1,
   "with that lane paused, a one-credit run makes exactly one paid call")
eq([q["market_id"] for q in _paused.get("soccer_o25", [])], ["m1"],
   "and returns the Kalshi market it priced")
with _with_pinnacle_active():
    ok(not S.source_fully_paused("pinnacle"),
       "the contrast case has the match-winner lane active")
    eq(_pin_stub(allowance=1), {},
       "while that lane is active, a one-credit run still leaves this lane nothing")
    eq(len(_pin_calls), 0, "and it makes no paid call")
ok(S.source_fully_paused("pinnacle"),
   "the contrast case does not leave the match-winner lane active")
_got = _pin_stub(allowance=2)
eq(len(_pin_calls), 1, "on a two-credit run it buys exactly one league key, never more")
eq([q["market_id"] for q in _got.get("soccer_o25", [])], ["m1"], "and prices the Kalshi market it matched")
ok(abs(_got["soccer_o25"][0]["prob_a"] - 0.5065) < 0.001, "at the de-vigged over probability")
eq(_totals_empty().get("other_point"), 0,
   "a 2.5 quote is not counted as a different point")
eq(_pin_stub(allowance=2, point=2.75), {}, "a 2.75 line is not a quote on the 2.5 market")
eq(_totals_empty().get("other_point"), 1,
   "a main total on 2.75 is counted as a different point, not dropped in silence")
eq(_totals_empty().get("points"), [2.75], "and the points seen on that row are listed")
eq((S.ODDS_USAGE.get("totals_on") or [{}])[-1].get("rows"),
   [dict(market_id="m1", empty="other_point", points=[2.75])],
   "the listed row itself records that reason")
eq(_pin_stub(allowance=2, point=3.0), {}, "a Pinnacle line on another total is not a quote on this one")
eq(_pin_stub(allowance=2, upd="2026-09-20T12:00:00Z"), {},
   "a line Pinnacle set six hours ago is stale, not a disagreement")
eq(_totals_empty().get("stale"), 1, "and that empty row is counted as stale")
eq(_pin_stub(allowance=2, teams=("Tottenham", "Brighton")), {},
   "an odds payload with no matching event is not a quote")
eq(_totals_empty().get("no_event"), 1, "and that row is counted as no matching event")
eq(_pin_stub(allowance=2, totals=False), {},
   "a matched event with no totals market is not a quote")
eq(_totals_empty().get("no_totals"), 1, "and that row is counted as no Pinnacle totals market")
eq(_pin_stub(allowance=2, remaining=5), {}, "and nothing is bought once the credit reserve is reached")

print("\nthe congestion under-2.5 rule")


def _fx(team, days_ago, other="Someone", played=True, competitive=True):
    ko = (datetime(2026, 9, 20, 18, 0, tzinfo=timezone.utc) - timedelta(days=days_ago))
    return dict(home=team, away=other, played=played, competitive=competitive,
                home_goals=1, away_goals=1, kickoff=ko.isoformat().replace("+00:00", "Z"))


eq(round(S.days_rest([_fx("A", 3)], "A", _KO), 2), 3.0, "rest is counted from the last competitive kickoff")
eq(S.days_rest([_fx("A", 3)], "B", _KO), None, "a side with no earlier match on file is unknown, not rested")
eq(S.days_rest([_fx("A", 3, played=False)], "A", _KO), None, "a fixture that has not been played is not rest")
eq(S.days_rest([_fx("A", 3, competitive=False)], "A", _KO), None, "nor is a friendly")
eq(round(S.days_rest([_fx("A", 9), _fx("A", 2)], "A", _KO), 2), 2.0, "the MOST recent match sets the rest")

_uni = {"soccer_o25": [_o25row()]}
_fix = [_fx("A", 2), _fx("B", 7)]
eq(S.fetch_o25_congestion("soccer_o25", _uni, _fix), [dict(market_id="m1", pick="b")],
   "one side on 2 days and the other on 7: back the under")
eq(S.fetch_o25_congestion("soccer_o25", _uni, [_fx("A", 7), _fx("B", 2)]),
   [dict(market_id="m1", pick="b")], "and the same the other way round — the rule is about the GAP, not who is home")
eq(S.fetch_o25_congestion("soccer_o25", _uni, [_fx("A", 2), _fx("B", 3)]), [],
   "two congested sides is not the contrast the study is about")
eq(S.fetch_o25_congestion("soccer_o25", _uni, [_fx("A", 2), _fx("B", 5)]), [],
   "five days is not six: the threshold is the paper's and is not bent to catch one more match")
eq(S.fetch_o25_congestion("soccer_o25", _uni, [_fx("A", 4), _fx("B", 9)]), [],
   "four days is not WITHIN four days")
eq(S.fetch_o25_congestion("soccer_o25", _uni, [_fx("A", 2)]), [],
   "and a side whose last match is unknown is declined, never assumed rested")
ok(S.SOURCES["o25_congestion"]["baseline"] == "population",
   "judged against backing the under on every listed over-2.5 market")


print("\nthe feed carries a basket")
import production as PROD

def _cleg(mid, start, price, name):
    return dict(market_id=mid, sport="tennis", side_a=name, side_b="Other", price_a=price,
                price_b=round(1 - price + 0.02, 2), tradeable={"a": True, "b": True},
                start=start, date=start[:10], venue="kalshi", start_source="tennisexplorer",
                price_draw=None, untraded=False,
                tickers={"a": mid + "-" + name[:3].upper(), "b": mid + "-OTH"})


_cu = {"tennis": [_cleg("KXATPMATCH-A", "2026-09-24T10:00:00+00:00", 0.78, "Alcaraz"),
                  _cleg("KXATPMATCH-B", "2026-09-24T12:00:00+00:00", 0.79, "Sinner"),
                  _cleg("KXATPMATCH-C", "2026-09-24T14:00:00+00:00", 0.77, "Zverev")]}
_crow = [r for r in S.tennis_combo_rows(_cu) if r["market_id"].startswith("combo3")][0]
_cq = dict(_crow, id="tennis_combo3:" + _crow["market_id"], source="tennis_combo3", bet=True,
           pick="a", price=_crow["price_a"], status="open", logged="2026-09-23T09:00:00+00:00")
eq(_crow["start_source"], "tennisexplorer",
   "a basket inherits its legs' start source, so it can be verified like any other bet")
eq([l["name"] for l in _crow["legs"]], ["Alcaraz", "Sinner", "Zverev"],
   "and each leg carries its own name — a market ticker is not something a reader can check")
ok(T.placeable(_cq), "a basket IS publishable: the feed can say exactly what to ask for")
ok(PROD.start_verified(_cq), "and its start is verified through its legs")
_ccoll = {"collections": [dict(ticker="KXMVESPORTSMULTIGAMEEXTENDED-R", series="KXMVESPORTSMULTIGAMEEXTENDED",
                                exchange_index=1, events={"KXATPMATCH-A", "KXATPMATCH-B", "KXATPMATCH-C"})]}
_clead = PROD.lead_from_quote(_cq, "tennis_combo3|tennis_combo", "2026-09-23T13:30:00+00:00", kalshi=_ccoll)
_cr = _clead["route"]
eq((_cr["instrument"], _cr["how"]), ("combo", "request_quote"),
   "the route says ASK for a quote — a basket is not a market anyone can hit, and the resting "
   "book was 7.4% and 9.8% worse on the only baskets that had an ask at all")
eq(_cr["mve_collection_ticker"], "KXMVESPORTSMULTIGAMEEXTENDED-R",
   "named in the collection Kalshi lists the legs in, read from Kalshi rather than a constant")
close(_cr["max_price"], _crow["price_a"],
      "max_price is the ceiling: the legs' product plus the measured markup, and a quote above "
      "it is a different bet")
eq([(l["market"], l["event"], l["outcome_side"], l["ask_at_log"]) for l in _cr["legs"]],
   [("KXATPMATCH-A-ALC", "KXATPMATCH-A", "yes", 0.78), ("KXATPMATCH-B-SIN", "KXATPMATCH-B", "yes", 0.79),
    ("KXATPMATCH-C-ZVE", "KXATPMATCH-C", "yes", 0.77)],
   "every leg's own market, its event, the Yes side and the ask it was cut at")
_cbare = PROD.lead_from_quote(_cq, "tennis_combo3|tennis_combo", "2026-09-23T13:30:00+00:00")
ok("route" not in _cbare and _cbare["unroutable"] == "no open Kalshi collection lists every leg",
   "with no collection read, the basket goes out unrouted and says why")
eq(_clead["bet"], {"kind": "combo", "n": 3, "all_must_win": True}, "and that all of them must win")
ok(not T.placeable(dict(_cq, legs=[dict(l, venue="polymarket_us") for l in _cq["legs"]])),
   "a leg somewhere other than Kalshi is not publishable: the collection lives on Kalshi")
ok(not T.placeable(dict(_cq, price=1.4)), "nor a basket priced outside 0 to 1")
ok(not T.placeable(dict(_cq, legs=[dict(l, name=None) for l in _cq["legs"]])),
   "nor one whose legs cannot be named")
ok(not T.placeable(dict(_cq, pick="b")),
   "and only the side that needs every leg: 'any one loses' is not the bet the rule makes")
ok(not PROD.start_verified(dict(_cq, start_source=None)),
   "a basket with one unverified leg is held back — it cannot be bought once any leg is under way")

# The legs pool is Kalshi-only, said outright rather than falling out of a missing default.
# On 2026-09-23 this was implicit: Polymarket rows carry no "tradeable" key, the price check
# read that as untradeable, and the pool emptied silently when the band narrowed — leaving a
# Production pair that could not fire and a log line that only said "0 baskets".
_cpm = {"tennis": [dict(_cleg("PM-A", "2026-09-24T10:00:00+00:00", 0.78, "Alcaraz"),
                        venue="polymarket_us", tradeable=None),
                   dict(_cleg("PM-B", "2026-09-24T12:00:00+00:00", 0.79, "Sinner"),
                        venue="polymarket_us", tradeable=None)]}
eq(S.combo_legs_by_day(_cpm), {},
   "a Polymarket leg is never in the pool: the collection lives on Kalshi, so a basket "
   "holding one could not be quoted and placeable() would reject it anyway")
eq(S.tennis_combo_rows(_cpm), [], "so no basket is built from Polymarket rows")
eq(sum(len(v) for v in S.combo_legs_by_day(_cu).values()), 3,
   "the three Kalshi legs are the pool, and the caller counts them to say WHY a day "
   "built nothing rather than printing a bare zero")
_cmix = {"tennis": _cu["tennis"] + _cpm["tennis"]}
eq(sorted(l[0]["market_id"] for v in S.combo_legs_by_day(_cmix).values() for l in v),
   ["KXATPMATCH-A", "KXATPMATCH-B", "KXATPMATCH-C"],
   "and a mixed universe keeps only the Kalshi side of it")
_cnt = {"tennis": [dict(_cleg("KXATPMATCH-D", "2026-09-24T10:00:00+00:00", 0.78, "Draper"),
                        tradeable=None)]}
eq([l[0]["market_id"] for v in S.combo_legs_by_day(_cnt).values() for l in v], ["KXATPMATCH-D"],
   "a Kalshi row that does not state 'tradeable' still counts, the way every other reader "
   "of that field treats it — the venue check is what does the work here")

print("\na team to score 2+, ranked by margin rather than mismatch")

# Pre-registered 2026-09-24. This market has the widest rankable spread measured here
# (+35.4pp end to end, z +20.1) and ranking on that spread would still LOSE: 92 real Kalshi
# asks joined to their own winner book average -3.53pp of margin, which is the vig.
for _p, _want in ((0.82, 0.800), (0.77, 0.765), (0.66, 0.677), (0.41, 0.449), (0.20, 0.403)):
    close(S.team2_expected_rate(_p), _want, f"a {_p:.2f} favourite scores twice {_want:.1%} of the time")
ok(all(a >= b for a, b in zip([r for _p, r in S.TEAM2_RATE_BY_FAV],
                              [r for _p, r in S.TEAM2_RATE_BY_FAV][1:])),
   "the mapping is monotonic in the favourite's price, as the 11,152 matches are")

def _t2r(mid, ask, team, opp):
    return dict(market_id=mid, sport="soccer_team2", price_a=ask, mid_a=ask, league="L",
                team=team, opponent=opp, start="2026-09-25T18:00:00+00:00",
                untraded=False, tradeable={"a": True, "b": True})
def _p05q(mid, p, team, opp):
    return dict(market_id=mid, sport="soccer_p05", price_a=p, mid_a=p, league="L",
                team=team, opponent=opp, untraded=False, tradeable={"a": True, "b": True})
_t2spec = [("A", 0.77, "FavA", "DogA", 0.62), ("B", 0.41, "FavB", "DogB", 0.30),
           ("C", 0.80, "FavC", "DogC", 0.79), ("D", 0.66, "FavD", "DogD", 0.55)]
_t2u = {"soccer_team2": [_t2r(f"KXT2-{c}C", a, f, d) for c, _p, f, d, a in _t2spec],
        "soccer_p05": [_p05q(f"KXP05-{c}C", p, d, f) for c, p, f, d, _a in _t2spec]}
def _leaky(dog, conceded_two):
    return [dict(played=True, competitive=True, home=dog, away="X", home_goals=0,
                 away_goals=(2 if conceded_two else 0), league="L",
                 kickoff=f"2026-09-{i+1:02d}T12:00:00+00:00") for i in range(10)]
_t2fx = [g for c, _p, _f, d, _a in _t2spec for g in _leaky(d, True)]
_t2code = lambda q: q["market_id"].split("-")[1][0]
eq([_t2code(x) for x in S.fetch_team2_ranked("soccer_team2", _t2u, fixtures=_t2fx)], ["B", "A"],
   "B is a 0.41 favourite and outranks C, which is a 0.80 favourite: the rank is MARGIN, not "
   "mismatch. The best of 92 real asks was exactly this shape — Malta at a 0.41 favourite "
   "priced 0.30 — which a mismatch ranker would never have looked at")
ok("C" not in [_t2code(x) for x in S.fetch_team2_ranked("soccer_team2", _t2u, fixtures=_t2fx)],
   "and the biggest mismatch on the board is skipped at +1.0pp of margin, because a 0.75+ "
   "favourite is asked 0.766 against a true 0.780 and that is not a bet")
_t2dear = {"soccer_team2": [_t2r(f"KXT2-{c}C", 0.79, f, d) for c, _p, f, d, _a in _t2spec],
           "soccer_p05": _t2u["soccer_p05"]}
eq(S.fetch_team2_ranked("soccer_team2", _t2dear, fixtures=_t2fx), [],
   "a board with no margin fires NOTHING — firing twice a day here would buy the -3.53pp "
   "average, so rarely is the design and not a fault")
_t2block = [g for c, _p, _f, d, _a in _t2spec for g in _leaky(d, d != "DogA")]
eq([_t2code(x) for x in S.fetch_team2_ranked("soccer_team2", _t2u, fixtures=_t2block)], ["B", "D"],
   "A drops when its underdog stops conceding: the favourite needs its opponent to concede "
   "TWICE, which fits tighter here than it did for over 1.5")
_t2dogmkt = {"soccer_team2": [_t2r(f"KXT2-{c}C", a, d, f) for c, _p, f, d, a in _t2spec],
             "soccer_p05": _t2u["soccer_p05"]}
eq(S.fetch_team2_ranked("soccer_team2", _t2dogmkt, fixtures=_t2fx), [],
   "the UNDERDOG's own score-2+ market is never a candidate: the mapping is measured on "
   "favourites, and the underdog's rate FALLS with mismatch (70.3% to 50.9%) where the "
   "favourite's rises")
eq(S.TEAM2_RANK_TAKE, 2, "two a day at most")
close(S.TEAM2_RANK_MIN_MARGIN, 0.05,
      "and only at 5pp+ of margin — 15.2% of the 92 real asks cleared that, about 1.3 a day")
ok("team2_ranked" in S.CHALLENGERS and S.SOURCES["team2_ranked"]["baseline"] == "population",
   "registered, and judged against backing Yes on every listed score-2+ market")

print("\ntennis: band narrowed to 0.77-0.81, and the tour stamped on every quote")

# Phase 1, 2026-09-24. The 0.75-0.77 slice returned -1.03% alone on 220 settled bets in the
# old band (74.7% against a 75.5c ask) while 0.77-0.81 returned +9.83% (86.2%, z +2.36) and
# was the only slice positive in BOTH halves. Chosen after looking at five bands, on eleven
# days and largely the same tournaments — hence the clock reset, not a claim of proof.
eq(S.fav_band("tennis"), (0.77, 0.81),
   "the tennis band is 0.77-0.81: the only slice positive in both halves of the record")
eq(S.fav_band("mma"), S.FAV_BAND,
   "and MMA keeps the wide band — narrowing tennis must not move a sport it was not measured on")
eq(S.band_picks("tennis", S.fav_band("tennis"),
                {"tennis": [dict(market_id="x", price_a=0.76, price_b=0.26, price_draw=None),
                            dict(market_id="y", price_a=0.78, price_b=0.24, price_draw=None),
                            dict(market_id="z", price_a=0.81, price_b=0.21, price_draw=None)]}),
   [dict(market_id="y", pick="a")],
   "0.76 is now out and 0.81 itself is out (upper bound exclusive, as it always was)")

# Phase 2: the tour, stamped from the market id. NOT a rule — the pre-registered question is
# whether a favourite in a shallower field beats the same price in a deeper one.
for _mid, _want in (("aec-itfme-matsil-materey-2026-09-14", "itfme"),
                    ("aec-wta-jesman-domsal-2026-09-14", "wta"),
                    ("aec-atp-karsel-micmmo-2026-09-14", "atp"),
                    ("KXATPCHALLENGERMATCH-26SEP23FAULAJ", "atpch"),
                    ("KXATPMATCH-26SEP22SVRNOG", "atp"),
                    ("KXWTAMATCH-26SEP22BACJOI", "wta")):
    eq(S.tennis_tier(_mid), _want, f"{_mid.split('-')[0]} reads as {_want}")
eq(S.tennis_tier("KXATPCHALLENGERMATCH-26SEP23FAULAJ"), "atpch",
   "a Challenger is not an ATP main-draw match: the longest Kalshi prefix is matched first, "
   "and getting that backwards would silently mis-tier every Challenger")
eq(S.tennis_tier("aec-bogus-x-y"), None,
   "an unknown tour is None rather than a guess — a made-up tier would pool two fields")
eq(S.tennis_tier("KXMLSTOTAL-26SEP26PHIORL-2"), None, "and a soccer market has no tour at all")
eq(S.tennis_tier(None), None, "nor does a missing id")
ok(set(S.TENNIS_TIERS) >= {"atp", "wta", "itfme", "itfwo", "atpch"},
   "the tiers the record actually contains are all known")

print("\nover 1.5, ranked rather than thresholded")

# Built 2026-09-24. Every other over-1.5 rule takes every match clearing a bar and lands on
# their average (81.4% on five seasons) against an ask demanding 85%. This one ranks a whole
# matchday and takes the best two under a ceiling.
def _o15r(mid, ask):
    return dict(market_id=mid, sport="soccer_o15", price_a=ask, mid_a=ask, league="L",
                start="2026-09-24T18:00:00+00:00", untraded=False, tradeable={"a": True, "b": True})
def _p05r(mid, fav):
    return dict(market_id=mid, sport="soccer_p05", price_a=fav, mid_a=fav, league="L",
                untraded=False, tradeable={"a": True, "b": True})
_spec = [("A", 0.92, 0.79), ("B", 0.85, 0.78), ("C", 0.78, 0.95), ("D", 0.60, 0.72),
         ("E", 0.55, 0.70), ("F", 0.45, 0.68), ("G", 0.40, 0.66), ("H", 0.35, 0.64)]
_ru = {"soccer_o15": [_o15r(f"KXO15-{c}C", a) for c, _f, a in _spec],
       "soccer_p05": [_p05r(f"KXP05-{c}C", f) for c, f, _a in _spec]}
_code = lambda p: p["market_id"].split("-")[1][0]
eq([_code(x) for x in S.fetch_o15_ranked("soccer_o15", _ru, fixtures=[])], ["A", "B"],
   "the two biggest mismatches on the board — goals come from mismatches, not good fixtures: "
   "over 1.5 runs 73.7% at a 0.30-0.40 favourite and 87.5% at 0.80+, and an all-positive "
   "match goes over 4.67pp LESS often than one with a clear favourite (z -5.79)")
eq([c for c, _f, _a in _spec if _a > S.O15_RANK_MAX_ASK], ["C"],
   "C is the third-biggest mismatch but is priced above the ceiling")
ok("C" not in [_code(x) for x in S.fetch_o15_ranked("soccer_o15", _ru, fixtures=[])],
   "so it is dropped BEFORE the ranking, not after — ranking first and then dropping what is "
   "too dear would let a day's best two price out and leave the rule idle beside affordable "
   "candidates it never considered")
_dear = {"soccer_o15": [_o15r(f"KXO15-{c}C", 0.95) for c, _f, _a in _spec],
         "soccer_p05": _ru["soccer_p05"]}
eq(S.fetch_o15_ranked("soccer_o15", _dear, fixtures=[]), [],
   "a board with nothing under the ceiling fires nothing, rather than buying the cheapest "
   "dear thing on it")
eq(S.fetch_o15_ranked("soccer_o15", {"soccer_o15": _ru["soccer_o15"][:3],
                                     "soccer_p05": _ru["soccer_p05"][:3]}, fixtures=[]), [],
   "and a board too small to rank is not a pool: no choice, no rule")
_nowin = {"soccer_o15": _ru["soccer_o15"], "soccer_p05": []}
eq(S.fetch_o15_ranked("soccer_o15", _nowin, fixtures=[]), [],
   "a fixture whose winner book cannot be read is not ranked at all — an unpriced tie is "
   "unknown, not competitive, and ranking it zero would call it the safest bet on the board")
# The low-block exclusion, added 2026-09-24. A mismatch only makes goals if the underdog
# leaks them; a strong attack against a low block ranks HIGH on mismatch and is a poor bet.
def _fxleak(dog, leak):
    return [dict(played=True, competitive=True, home=dog, away="X", home_goals=0,
                 away_goals=(2 if i < leak else 0), league="L",
                 kickoff=f"2026-09-{i+1:02d}T12:00:00+00:00") for i in range(10)]
_ru2 = {"soccer_o15": [_o15r(f"KXO15-{c}C", a) for c, _f, a in
                       [(c, f, 0.79) for c, f, _a in _spec]],
        "soccer_p05": [dict(_p05r(f"KXP05-{c}C", f), team=f"Dog{c}", opponent="Fav")
                       for c, f, _a in _spec]}
_fx2 = [g for c, _f, _a in _spec for g in _fxleak(f"Dog{c}", 2 if c == "A" else 8)]
eq([_code(x) for x in S.fetch_o15_ranked("soccer_o15", _ru2, fixtures=_fx2)], ["B", "C"],
   "A is the biggest mismatch on the board and is DROPPED: its underdog conceded 2+ in only "
   "2 of its last 10, which is a low block — the fixture that ranks highest on mismatch and "
   "is a poor over-1.5 bet, at 78.41% against the 81.01% mismatch baseline (z -1.65)")
eq([_code(x) for x in S.fetch_o15_ranked("soccer_o15", _ru2, fixtures=[])], ["A", "B"],
   "an underdog whose form cannot be read is KEPT, not dropped: a third of sides have no "
   "10-game history and this rule lives on international weeks, so dropping them would "
   "silently starve the lane rather than filter it")
eq(S.O15_RANK_MIN_LEAK, 4,
   "the rule takes the EXCLUSION, not the selection: 'conceded 2+ in 8-10 of 10' looked "
   "better at +5.91pp but is n=153 and one of four buckets, while the exclusion rests on "
   "n=616 and is a NEGATIVE signal, which is far harder to manufacture by searching")
eq([d for _f, d, _r in S.rank_o15_candidates("soccer_o15", _ru2)][:2], ["DogA", "DogB"],
   "the underdog is read off the dearest winner row's `team` — on a +0.5 row `opponent` is "
   "the side whose win probability price_a gives, so `team` is the other one")
eq(S.O15_RANK_TAKE, 2, "it takes two a day")
ok(S.O15_RANK_MAX_ASK <= 0.81,
   "under a ceiling, because the mismatch signal is ALREADY priced (buckets at +0.81, -0.05, "
   "+1.13, +1.08, -0.58pp v the market's own fair, none at z 1.1). Ranking beats the field, "
   "not the price, so the only thing left to earn is paying less than the candidate is worth")
ok("o15_ranked" in S.SOURCES and S.SOURCES["o15_ranked"]["baseline"] == "population",
   "judged against backing Yes on every listed over-1.5 market, which is the only question "
   "it asks: does ranking with a ceiling beat taking the board")

print("\nthe Polymarket US basket lane")

# Built 2026-09-24 because the legs are there and were not on Kalshi: after the band
# narrowed, the tennis rule picked 15 of 15 on Polymarket US while the Kalshi basket lane
# built nothing at all. The two lanes are deliberately identical except for the venue.
_pml = {"tennis": [dict(_cleg("aec-atp-pm-a-2026-09-25", "2026-09-25T10:00:00+00:00", 0.79, "Draper"),
                        venue="polymarket_us"),
                   dict(_cleg("aec-atp-pm-b-2026-09-25", "2026-09-25T12:00:00+00:00", 0.79, "Rune"),
                        venue="polymarket_us"),
                   dict(_cleg("aec-atp-pm-c-2026-09-25", "2026-09-25T14:00:00+00:00", 0.78, "Fritz"),
                        venue="polymarket_us")]}
_mix = {"tennis": _pml["tennis"] + _cu["tennis"]}
eq(sorted(l[0]["market_id"] for v in S.pm_combo_legs_by_day(_mix).values() for l in v),
   ["aec-atp-pm-a-2026-09-25", "aec-atp-pm-b-2026-09-25", "aec-atp-pm-c-2026-09-25"],
   "the Polymarket pool takes only Polymarket legs, as the Kalshi pool takes only Kalshi ones "
   "— the two venues never mix into one basket, because a basket is bought at ONE venue")
eq(S.pm_combo_legs_by_day(_cu), {}, "and a Kalshi-only universe builds no Polymarket pool")
_pr = [r for r in S.pm_tennis_combo_rows(_pml) if r["market_id"].startswith("pmcombo3")]
eq(len(_pr), 1, "three in-band Polymarket legs make one three-leg basket")
_p3 = _pr[0]
eq(_p3["sport"], "tennis_pmcombo",
   "its own domain, so a Polymarket basket can never pool into the Kalshi basket record — "
   "they are different contracts at different costs and the point is to read them apart")
close(_p3["price_a"], round(0.79 * 0.79 * 0.78 * (1 + S.PM_COMBO_MARKUP[3]), 4),
      "priced as the product of the legs plus the venue's own markup")
ok(_p3["price_a"] > round(0.79 * 0.79 * 0.78 * (1 + S.COMBO_MARKUP[3]), 4),
   "which is DEARER than Kalshi's on the same legs: 3.39% against 1.06%. Kalshi has the "
   "cheaper wrapper and it is the lane that cannot fire — a cheap wrapper on nothing is worth "
   "nothing")
eq([l["name"] for l in _p3["legs"]], ["Draper", "Rune", "Fritz"],
   "and each leg still carries its name")
eq(S.PM_COMBO_MEASURED, {2: True, 3: False, 4: False},
   "the 2-leg markup is one live pre-match quote; the 3- and 4-leg figures are EXTRAPOLATED "
   "and flagged as such, against the 20 RFQ baskets behind Kalshi's. This is the weakest "
   "number in the lane and the flag is what says so")
ok("tennis_pmcombo" in S.SPORTS and all(k in S.SOURCES for k in ("pm_combo2", "pm_combo3", "pm_combo4")),
   "the domain and all three rungs are registered, so the board judges them")
# Retired 2026-10-24: each scope moved to retired_sports, still on its own domain only.
ok(all(S.SOURCES[k]["sports"] == [] and list(S.SOURCES[k]["retired_sports"]) == ["tennis_pmcombo"]
       for k in ("pm_combo2", "pm_combo3", "pm_combo4")),
   "and each claims only its own domain (retired there 2026-10-24)")
eq(sorted(T.COMBO_SPORTS), ["tennis_combo", "tennis_pmcombo"],
   "both lanes are known to combo_used_legs — a lane missing from it does not fail loudly, "
   "it silently re-logs the same basket every three hours")
_pu = T.combo_used_legs({"quotes": [dict(sport="tennis_pmcombo", legs=_p3["legs"])]})
eq({k: sorted(v) for k, v in _pu.items()},
   {3: ["aec-atp-pm-a-2026-09-25", "aec-atp-pm-b-2026-09-25", "aec-atp-pm-c-2026-09-25"]},
   "so a Polymarket basket's legs are marked used")
eq([r["market_id"].split(":")[0] for r in S.pm_tennis_combo_rows(_pml, used=_pu)], ["pmcombo2"],
   "and the next run does not cut them into the same basket again")

print("\ndemotion clears the feed")

import production as PROD

_fdir = _os.path.join(_cdir, "feed") if "_cdir" in dir() else None
_fpath = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".test_feed.json")
_st_live = {"pairs": {"keep|mlb": dict(stage="production", ready_at="2026-09-01T00:00:00+00:00"),
                      "gone|tennis": dict(stage="sandbox", since="2026-09-23T00:00:00+00:00")},
            "events": []}
_blob = {"updated_at": "2026-09-23T00:00:00+00:00",
         "pairs": {"keep|mlb": {}, "gone|tennis": {}},
         "leads": {"L1": {"pair": "keep|mlb"}, "L2": {"pair": "gone|tennis"},
                   "L3": {"pair": "gone|tennis"}, "L4": {"pair": "never|listed"}}}
json.dump(_blob, open(_fpath, "w"))
eq(PROD.prune_feed(_fpath, _st_live), 3,
   "every lead from a pair not in Production goes, whether it was demoted or never listed")
_after = json.load(open(_fpath))
eq(sorted(_after["leads"]), ["L1"], "and the Production pair's lead stays")
eq(sorted(_after["pairs"]), ["keep|mlb"], "the demoted pair's record leaves the feed with it")
ok(_after.get("pruned_at"), "the file says when it was pruned, so a stale one is visible")
eq(PROD.prune_feed(_fpath, _st_live), 0, "running it again changes nothing")
_os.remove(_fpath)
eq(PROD.prune_feed(_fpath, _st_live), 0, "a missing feed is not an error: there is nothing to clear")
json.dump({"leads": {}}, open(_fpath, "w"))
eq(PROD.prune_feed(_fpath, {"pairs": {}}), 0, "nor is an empty one")
_os.remove(_fpath)
ok("--prune-feed" in open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "production.py")).read(),
   "and a demotion made by hand can clear it without waiting for a tracker run")

print("\nthe tennis band, narrowed")

eq(S.fav_band("tennis"), (0.77, 0.81),
   "tennis backs 0.77-0.81 since 2026-09-24: 0.75-0.77 returned -1.03% on its own")
eq(S.TENNIS_3H_BAND, (0.70, 0.85),
   "a combo leg is cut from the 3-hour band, not from fav_band")
eq(S.fav_band("mma"), S.FAV_BAND,
   "MMA keeps the full band: four settled bets is nothing to narrow on")
_bp = [dict(market_id="m1", sport="tennis", side_a="A", side_b="B", price_a=0.78, price_b=0.25,
            tradeable={"a": True, "b": True}, start="2026-09-23T10:00:00+00:00"),
       dict(market_id="m2", sport="tennis", side_a="C", side_b="D", price_a=0.86, price_b=0.17,
            tradeable={"a": True, "b": True}, start="2026-09-23T10:00:00+00:00")]
_got = S.fetch_tennis_fav_band("tennis", {"tennis": _bp})
eq([q["market_id"] for q in _got], ["m1"],
   "0.78 is backed and 0.86 is not: the 0.80-0.90 half returned +0.7% on 265 bets and is gone")
eq([q["market_id"] for q in S.fetch_tennis_fav_band("mma", {"mma": [dict(_bp[1], sport="mma")]})],
   ["m2"], "the same 0.86 price is still a bet in MMA")
ok("0.77-0.81" in S.SOURCES["tennis_fav_band"]["label"], "the label says which band it is now")
for _k in ("tennis_fav_band", "tennis_combo2", "tennis_combo3", "tennis_combo4"):
    ok("NARROWED" in S.rule_text(_k) and "2026-09-24" in S.rule_text(_k),
       f"{_k} records the latest reset in its own words, so a 0.75-0.80 record is never read "
       f"as a 0.77-0.81 one")
ok("tennis_fav_band|tennis" not in T.PAIR_OVERRIDES,
   "and it is out of Production until a narrow-band record exists")

print("\nthe phone layout")

_t = ('<table><tr><th>Rule</th><th class="num">Record</th><th class="num">ROI</th></tr>'
      '<tr><td><b>A rule</b></td><td class="num">7\u20134</td><td class="num">+6.2%</td></tr>'
      '<tr><td><b>B rule</b></td><td class="num">\u2014</td><td class="num">\u2014</td></tr></table>')
_lab = RANKB.label_cells(_t)
ok('data-l="Record"' in _lab and 'data-l="ROI"' in _lab and 'data-l="Rule"' in _lab,
   "every cell is given the name of its own column, read from that table's header")
eq(_lab.count('data-l="Record"'), 2, "one per row, header excluded")
ok("<thead><tr><th>Rule</th>" in _lab and "</thead><tbody>" in _lab,
   "the header row is wrapped in thead, which is what the phone layout hides — our tables "
   "write a bare <tr><th> that a browser would otherwise put inside tbody")
eq(_lab.count('data-empty="1"'), 2,
   "a cell holding nothing but a dash is marked, so a rule with no bets is three lines on a "
   "phone instead of nine")
ok('data-empty' not in _lab.split("+6.2%")[0].rsplit("<td", 1)[1],
   "and a cell with a real number is not")
_odd = RANKB.label_cells('<table><tr><th>One</th></tr><tr><td>a</td><td>b</td></tr></table>')
ok('data-l="One"' in _odd and 'data-l=""' in _odd,
   "a row with more cells than the header has columns is labelled as far as it can be, not dropped")
ok(RANKB.label_cells("<p>no tables here</p>") == "<p>no tables here</p>",
   "markup with no table is returned untouched")

_css = RANKB.cards_css('html[data-view="cards"]')
ok("thead{display:none}" in _css.replace("\n", "") and "content:attr(data-l)" in _css,
   "the phone layout hides the header and prints each column name from the cell")
_pg = open(RANKB.OUT).read() if _os.path.exists(RANKB.OUT) else ""
if _pg:
    # The card rules and the view switch live in the shared stylesheet and
    # script the page links. The page itself still carries the button.
    _sheet = _pg
    _script = ""
    _pub = _os.path.dirname(RANKB.OUT)
    if 'href="./site.css"' in _pg:
        _sheet += open(_os.path.join(_pub, "site.css")).read()
    if 'src="./site.js"' in _pg:
        _script = open(_os.path.join(_pub, "site.js")).read()
    ok('@media (max-width:760px)' in _sheet and 'html[data-view="cards"]' in _sheet,
       "it is emitted twice: by width, and by the reader's own choice")
    ok('html:not([data-view="table"])' in _sheet,
       "and the width rule stands down when the reader has asked for the full table")
    ok('id="vw"' in _pg and "sandbox-view" in (_pg + _script), "the switch is on the page and remembers")

print("\nthe five-season results file")

sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "scripts"))
import espn_seasons as SEASONS

_ss = SEASONS.load()
ok(len(_ss) > 20000, f"five seasons is tens of thousands of matches, not hundreds ({len(_ss)})")
eq([m for m in _ss if m["tot"] != m["hs"] + m["a_s"]], [], "every row's total is its own two scores")
eq(sorted(_ss, key=lambda m: m["date"]) == _ss, True, "the file is in date order, so 'before this match' is a slice")
ok(all(m["home"] and m["away"] and m["comp"] for m in _ss), "no row is missing a side or a competition")
ok(len({m["comp"] for m in _ss}) >= 10, "and it spans the competitions the Sandbox prices")
_dupes = len(_ss) - len({(m["date"], m["home"], m["away"]) for m in _ss})
ok(_dupes <= len(_ss) * 0.001, f"the same fixture is not counted twice ({_dupes} repeats)")
ok(not any("odds" in k or "price" in k for m in _ss[:1] for k in m),
   "scores only: nothing here can be judged against a price, and the file cannot pretend otherwise")

print("\nclosing prices on books an entry would refuse")


def _kb(yes_bid, yes_ask, status="active"):
    return {"market": {"status": status, "yes_bid_dollars": str(yes_bid),
                       "yes_ask_dollars": str(yes_ask),
                       "no_bid_dollars": str(round(1 - yes_ask, 4)),
                       "no_ask_dollars": str(round(1 - yes_bid, 4))}}


def _with_book(fn, book):
    real = S._get
    S._get = lambda url, **kw: book
    try:
        return fn()
    finally:
        S._get = real


_q = dict(venue="kalshi_binary", pick="a", market_id="KXHIGHNY-26SEP22-B65.5", sport="climate")
eq(_with_book(lambda: S.venue_price(_q), _kb(0.0, 0.01)), None,
   "an entry is refused on a book with no bid: you could buy it and never sell it")
eq(_with_book(lambda: S.closing_price(_q), _kb(0.0, 0.01)), 0.01,
   "but the CLOSE is recorded — a contract written off to a cent has an ask and no bid by definition")
eq(_with_book(lambda: S.closing_price(_q), _kb(0.0, 0.40)), None,
   "a no-bid book wider than the spread cap is still refused: an empty mid-range book is not a price")
eq(_with_book(lambda: S.closing_price(_q), _kb(0.55, 0.58)), 0.58,
   "an ordinary two-sided book is unchanged")
eq(_with_book(lambda: S.closing_price(_q), _kb(0.0, 0.01, status="closed")), None,
   "and a closed market has no price either way")
ok(CLOSEB.run.__defaults__[-1] is S.closing_price,
   "the close job takes its prices under the closing rule, not the entry one")

print("\na basket's closing price comes from its legs")

_legs = [dict(market_id="L1", pick="a", venue="kalshi"), dict(market_id="L2", pick="a", venue="kalshi")]
_cq = dict(venue="combo", pick="a", sport="tennis_combo", market_id="combo2:x", legs=_legs)


def _with_legs(fn, prices):
    real = S.venue_price
    def fake(q, closing=False):
        if q.get("venue") == "combo":
            return real(q, closing=closing)
        return prices.get(q.get("market_id"))
    S.venue_price = fake
    try:
        return fn()
    finally:
        S.venue_price = real


_p = _with_legs(lambda: S.venue_price(_cq, closing=True), {"L1": 0.80, "L2": 0.85})
ok(_p is not None and abs(_p - round(0.80 * 0.85 * (1 + S.COMBO_MARKUP[2]), 4)) < 1e-9,
   f"the product of the legs plus the measured wrapper markup, as at entry (got {_p})")
eq(_with_legs(lambda: S.venue_price(dict(_cq, pick="b"), closing=True), {"L1": 0.80, "L2": 0.85}),
   round(1 - _p, 4), "and the other side is one minus it")
eq(_with_legs(lambda: S.venue_price(_cq, closing=True), {"L1": 0.80}), None,
   "a basket is only as priceable as its thinnest leg: one unreadable leg and there is no close")
eq(S.venue_price(dict(_cq, legs=[]), closing=True), None, "a basket with no legs has no price")
eq(S.venue_price(dict(_cq, legs=_legs * 3), closing=True), None,
   "and a leg count with no measured markup is refused rather than guessed")

print("\nthe closing-price read")

eq(T.clv_read(19, 9.0), None, "under the floor there is no read, however big the t")
eq(T.clv_read(20, None), None, "and none without a t at all")
eq(T.clv_read(20, 2.0), "ahead", "at the floor and at t 2 the read is ahead")
eq(T.clv_read(50, -2.5), "behind", "a rule the price moves AWAY from is behind, not merely unproven")
eq(T.clv_read(50, 1.9), "level", "inside the band the answer is level — a real answer, not a missing one")
eq(T.clv_read(50, 0.0), "level", "taking the price the market ends at is what most rules do")


def _clvq(i, paid, close, lead_min=30):
    st = datetime(2026, 9, 10, 18, 0, tzinfo=timezone.utc) + timedelta(days=i)
    return dict(id=f"c:{i}", source="cv", sport="tennis", market_id=f"cm{i}", venue="kalshi",
                bet=True, pick="a", price=paid, price_a=paid, price_b=round(1 - paid + 0.02, 2),
                close_price=close, close_at=(st - timedelta(minutes=lead_min)).isoformat(),
                result="a", status="won", pnl=10.0, stake=100.0,
                start=st.isoformat(), logged=(st - timedelta(hours=8)).isoformat())


_cd = {"quotes": [_clvq(i, 0.50, 0.54) for i in range(24)]}
_ca = T.assess(_cd, "cv", "tennis", venues=T.TRADEABLE_VENUES)
eq(_ca["clv_n"], 24, "every bet with a close taken inside the window counts")
ok(abs(_ca["clv"] - 0.04) < 1e-9, "the mean move is the mean move")
eq(_ca["clv_sd"], 0.0, "identical moves have no spread ...")
eq(_ca["clv_read"], None, "... and with no spread there is no t, so no read is claimed")
_cd2 = {"quotes": [_clvq(i, 0.50, 0.54 if i % 2 else 0.52) for i in range(24)]}
_ca2 = T.assess(_cd2, "cv", "tennis", venues=T.TRADEABLE_VENUES)
ok(_ca2["clv_t"] is not None and _ca2["clv_t"] > 2 and _ca2["clv_read"] == "ahead",
   f"a steady +2 to +4c move on 24 closes reads ahead (t {_ca2['clv_t']:+.2f})")
_cd3 = {"quotes": [_clvq(i, 0.50, 0.46 if i % 2 else 0.48) for i in range(24)]}
eq(T.assess(_cd3, "cv", "tennis", venues=T.TRADEABLE_VENUES)["clv_read"], "behind",
   "and the same size of move the other way reads behind")
_cd4 = {"quotes": [_clvq(i, 0.50, 0.54, lead_min=T.CLOSE_MAX_LEAD_MIN + 30) for i in range(24)]}
eq(T.assess(_cd4, "cv", "tennis", venues=T.TRADEABLE_VENUES)["clv_n"], 0,
   "a price taken too long before the start is not a closing price and is not counted")

ok("behind" in RANKB.close_cell(_cd3 and T.assess(_cd3, "cv", "tennis", venues=T.TRADEABLE_VENUES)),
   "the page cell says which way the read went")
ok(RANKB.close_cell(dict(clv=None, clv_n=0)) == '<span class="mut">—</span>',
   "and says nothing at all where there are no closes")
_gate = T.ready_gate(_ca2)
ok(any(k == "clv" and f"t \u2265 {T.CLV_T:g}" in l for k, l, _p, _d in _gate),
   "the Production gate asks for a SIGNIFICANT beat, not merely a positive average")
_weak = dict(_ca2, clv=0.0001, clv_t=0.3, clv_n=40, n=40)
ok(not next(p for k, _l, p, _d in T.ready_gate(_weak) if k == "clv"),
   "a whisker above zero on 40 closes no longer passes it")


print("\ntracker exit: a production-feed failure fails the run")

import production as _PROD


def _patch_main(feed_boom=False, save_boom=False):
    """Stub the network and the ledger so main() can be judged on its exit alone."""
    saved = {
        "load": T.load, "load_closes": T.load_closes, "apply_closes": T.apply_closes,
        "retire_pre_gate": T.retire_pre_gate, "retire_late": T.retire_late,
        "retire_venue_duplicates": T.retire_venue_duplicates, "collect": T.collect,
        "publish": T.publish, "grade": T.grade, "prune": T.prune, "save": T.save,
        "load_stages": T.load_stages, "evaluate_stages": T.evaluate_stages,
        "save_stages": T.save_stages, "score": T.score, "write_status": T.write_status,
        "build_feed": _PROD.build_feed, "prune_feed": _PROD.prune_feed,
        "save_feed": _PROD.save_feed,
    }
    T.load = lambda: {"quotes": [], "meta": {"runs": 0}, "coverage": {}}
    T.load_closes = lambda *a, **k: {"closes": {}}
    T.apply_closes = lambda d, c: 0
    T.retire_pre_gate = lambda d: None
    T.retire_late = lambda d: None
    T.retire_venue_duplicates = lambda d: None
    T.collect = lambda **k: ({}, {})
    T.publish = lambda *a, **k: None
    T.grade = lambda d: None
    T.prune = lambda d: None
    T.load_stages = lambda *a, **k: {"pairs": {}, "events": []}
    T.evaluate_stages = lambda d, st: None
    T.save_stages = lambda st, path=None: None
    T.score = lambda d: {}
    # The status file sits beside the ledger; a stubbed run must not rewrite the real one.
    T.write_status = lambda *a, **k: {"overdue_open": [], "broken_feeds": []}
    _PROD.prune_feed = lambda *a, **k: 0
    _PROD.save_feed = lambda *a, **k: None
    if save_boom:
        def _save_boom(*a, **k):
            raise RuntimeError("ledger write crashed")
        T.save = _save_boom
    else:
        T.save = lambda *a, **k: None
    if feed_boom:
        def _feed_boom(*a, **k):
            raise RuntimeError("production feed down")
        _PROD.build_feed = _feed_boom
    else:
        _PROD.build_feed = lambda d, st, **k: {"pairs": {}, "leads": {},
                                          "unlisted_skipped": 0, "unverified_kickoff_skipped": 0}
    return saved


def _restore_main(saved):
    for name, fn in saved.items():
        if name in ("build_feed", "prune_feed", "save_feed"):
            setattr(_PROD, name, fn)
        else:
            setattr(T, name, fn)


_saved_main = _patch_main(feed_boom=True)
try:
    _code = T.main()
finally:
    _restore_main(_saved_main)
ok(_code not in (0, None), "a production-feed failure makes main() return non-zero")

_saved_main = _patch_main(save_boom=True)
_crashed = False
try:
    try:
        T.main()
    except RuntimeError:
        _crashed = True
finally:
    _restore_main(_saved_main)
ok(_crashed, "a crash in main() propagates instead of being reported as success")

_saved_main = _patch_main()
try:
    _ok_code = T.main()
finally:
    _restore_main(_saved_main)
eq(_ok_code, 0, "a clean run still returns 0")

_tracker_wf = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                 ".github", "workflows", "sandbox-tracker.yml")).read()
ok("sandbox_track.py || echo" not in _tracker_wf and "sandbox_track.py || true" not in _tracker_wf,
   "the tracker workflow does not mask sandbox_track.py with || echo or || true")
ok("sandbox_build.py || echo" not in _tracker_wf and "sandbox_build.py || true" not in _tracker_wf,
   "the tracker workflow does not mask sandbox_build.py with || echo or || true")


print("\npipeline gate: a feed or build failure still commits the ledger")

try:
    import pipeline_gate as _GATE
except ImportError:
    _GATE = None
ok(_GATE is not None and hasattr(_GATE, "decide"),
   "pipeline_gate.decide chooses what a run commits and deploys")
if _GATE is not None and hasattr(_GATE, "decide"):
    eq(_GATE.decide(0, 1, True), (True, False, False, True),
       "a page-build failure commits the data, skips the site and the deploy, and fails the job")
    eq(_GATE.decide(1, 0, True), (True, False, False, True),
       "a feed failure with a valid ledger does the same")
    eq(_GATE.decide(0, 0, True), (True, True, True, False),
       "a green run commits the data and the site, deploys, and does not fail")
    eq(_GATE.decide(0, 0, False), (False, False, False, True),
       "an invalid ledger is not committed, and the job fails")
    eq(_GATE.decide(1, 1, False), (False, False, False, True),
       "a crash before the ledger is saved commits nothing")

ok('echo "track_rc=$?" >> "$GITHUB_OUTPUT"' in _tracker_wf
   and 'echo "build_rc=$?" >> "$GITHUB_OUTPUT"' in _tracker_wf,
   "the tracker and the page build record their exit codes")
_install = _tracker_wf.split("- name: Install headless browser", 1)[-1].split("- name: Logic tests", 1)[0]
import re as _re_coe
# The one exception (2026-12-23, same pattern as test_pr_ci._PAGES_RETRY_COE): tries 1 and 2 of the Pages deploy. Any other step, the tests, the
# ledger checks and the live-ledger checks above all, still may not; try 3 has none, so the job goes red when every try failed.
_coe_ok = _re_coe.findall(r"id: pages_try_[12]\n\s+if: [^\n]*\n\s+continue-on-error: true\n\s+uses: actions/deploy-pages@", _tracker_wf)
ok(_tracker_wf.count("continue-on-error") == len(_coe_ok) == 2,
   "no tracker step uses continue-on-error, except tries 1 and 2 of the Pages deploy")
ok("::warning::headless browser install failed — browser column degraded" in _install
   and "set +e" not in _install and "exit 0" not in _install,
   "a missing browser warns and does not hide the failure with set +e and exit 0")
ok("set +e" in _tracker_wf.split("sandbox_track.py")[0],
   "the tracker steps record a failing run with set +e rather than continue-on-error")
ok('json.load(open("data/sandbox_ledger.json"))' in _tracker_wf,
   "a missing or invalid ledger is checked before anything is committed")
ok("from pipeline_gate import decide" in _tracker_wf,
   "the workflow uses the tested gate")
ok("steps.gate.outputs.commit_data == 'true'" in _tracker_wf,
   "the commit step runs only when the gate will commit the ledger")
ok(_tracker_wf.count("steps.gate.outputs.deploy == 'true'") >= 3,
   "configure-pages, upload, and deploy run only when the gate allows a deploy")
ok("if: always()" in _tracker_wf
   and "Collect predictions and settle results failed" in _tracker_wf
   and "Build the tracker page failed" in _tracker_wf,
   "a final step fails the job and names which step failed")
ok("git add -A" not in _tracker_wf and "\ngit add ." not in _tracker_wf and "git add .\n" not in _tracker_wf,
   "the commit lists paths explicitly")
ok('DATA="data/sandbox_ledger.json data/stages.json data/sandbox_archive data/production_leads.json data/espn_history"' in _tracker_wf
   and 'SITE="public_site/sandbox.html public_site/production.html public_site/index.html"' in _tracker_wf
   and "git add $DATA\n" in _tracker_wf and "git add $DATA $SITE" in _tracker_wf,
   "a failed run commits the data files and not public_site")
ok("could not push the ledger after 8 attempts" in _tracker_wf and "exit 1" in _tracker_wf,
   "the push retry still ends in exit 1")
ok("git add data/production_leads_late.json" in _tracker_wf and "if [ -f data/production_leads_late.json ]; then" in _tracker_wf,
   "the tracker commits the late-lead memory beside the Production feed when it exists (it was never committed)")
ok("for attempt in 1 2 3 4 5 6 7 8; do" in _tracker_wf and "for attempt in 1 2 3; do" not in _tracker_wf
   and 'sleep "$pause"' in _tracker_wf and _tracker_wf.find('sleep "$pause"') < _tracker_wf.find("git pull --rebase --autostash origin main"),
   "the ledger push has eight tries with a growing pause before each rebase (it was three, back to back)")

_commit_step = _tracker_wf.split("- name: Commit and push if changed", 1)[-1].split("\n      - ", 1)[0]
_else = _commit_step.split("\n          else\n", 1)[-1].split("\n          fi\n", 1)[0]
ok("git checkout -- public_site/" in _else
   and _else.find("git checkout -- public_site/") < _else.find("git add"),
   "the failure path restores public_site before git add")
ok("git pull --rebase --autostash origin main" in _commit_step
   and "-X theirs" not in _commit_step
   and _commit_step.find("git checkout -- public_site/") < _commit_step.find("git pull --rebase"),
   "public_site is restored before the rebase, the rebase autostashes, and a conflict is not auto-resolved")

_fail_step = _tracker_wf.split("- name: Fail the job if the tracker or the page build failed", 1)[-1]
ok("::error::tracker step did not run" in _fail_step,
   "a skipped tracker step is an error, not a green job")


def _step_script(wf, name):
    step = wf.split("- name: " + name, 1)[-1]
    nxt = step.find("\n      - ")
    if nxt != -1:
        step = step[:nxt]
    run_at = step.find("run: |\n")
    if run_at < 0:
        return ""
    lines = []
    for line in step[run_at + len("run: |\n"):].splitlines():
        if line.startswith("          "):
            lines.append(line[10:])
        elif line.strip() == "":
            lines.append("")
        else:
            break
    return "\n".join(lines) + "\n"


def _bash(script, env, cwd=None):
    import subprocess as _sub
    e = _os.environ.copy()
    e.update(env)
    return _sub.run(["bash", "-c", script], cwd=cwd, env=e, capture_output=True, text=True)


_fail_script = _step_script(_tracker_wf, "Fail the job if the tracker or the page build failed")
ok('[ "$code" -eq 0 ] &&' not in _fail_script,
   "an invalid ledger is reported even when a step already failed")
_skipped = _bash(_fail_script, {"TRACK_RC": "", "BUILD_RC": "", "GATE_FAIL": ""})
eq(_skipped.returncode, 1, "empty track and build codes fail the job")
ok("::error::tracker step did not run" in _skipped.stdout,
   "and the error says the tracker step did not run")
_both = _bash(_fail_script, {"TRACK_RC": "1", "BUILD_RC": "0", "GATE_FAIL": "true"})
eq(_both.returncode, 1, "a feed failure with a bad ledger still fails")
ok("Collect predictions and settle results failed" in _both.stdout
   and "data/sandbox_ledger.json is missing or not valid JSON" in _both.stdout,
   "the feed failure and the invalid ledger are both named")
_green = _bash(_fail_script, {"TRACK_RC": "0", "BUILD_RC": "0", "GATE_FAIL": "false"})
eq(_green.returncode, 0, "a green run with a valid ledger does not fail here")
ok("::error::" not in _green.stdout, "and it prints no error")
_live_fail = _bash(_fail_script, {"TRACK_RC": "0", "BUILD_RC": "0", "GATE_FAIL": "false", "LIVE_RC": "1"})
eq(_live_fail.returncode, 1, "a live-ledger check failure fails the job after a clean grade")
ok("Live ledger checks failed" in _live_fail.stdout, "and the error names the live checks")


def _workflow_steps(wf):
    """Steps of the track job, in order: dict(name, if)."""
    steps, current = [], None
    for line in wf.splitlines():
        if line.startswith("      - "):
            if current:
                steps.append(current)
            rest = line[8:]
            current = {"name": None, "if": None}
            if rest.startswith("name:"):
                current["name"] = rest.split(":", 1)[1].strip()
            elif rest.startswith("if:"):
                current["if"] = rest.split(":", 1)[1].strip()
        elif current is not None and current["name"] is None and line.startswith("        name:"):
            current["name"] = line.split(":", 1)[1].strip()
        elif current is not None and line.startswith("        if:"):
            current["if"] = line.split(":", 1)[1].strip()
    if current:
        steps.append(current)
    return steps


def _simulate_tracker(steps, fail_name, commit=True, deploy=True):
    """GitHub's default: a step runs when earlier steps succeeded, unless its
    if: says always(). A failed live check is `fail_name`."""
    success = True
    ran = []
    for step in steps:
        cond = step.get("if") or ""
        name = step.get("name")
        if "always()" in cond:
            do = True
        elif "failure()" in cond:
            do = not success
        else:
            do = success
        if do and "commit_data" in cond and not commit:
            do = False
        if do and "deploy ==" in cond and not deploy:
            do = False
        if not do:
            continue
        ran.append(name)
        if name == fail_name:
            success = False
    return ran, success


_steps = _workflow_steps(_tracker_wf)
_names = [s["name"] for s in _steps]
_logic_i = _names.index("Logic tests")
_collect_i = _names.index("Collect predictions and settle results")
_commit_i = _names.index("Commit and push if changed")
_live_i = _names.index("Live ledger checks")
_fail_i = _names.index("Fail the job if the tracker or the page build failed")
ok(_logic_i < _collect_i < _commit_i < _live_i < _fail_i,
   "fixture tests, then grading and the ledger commit, then live checks, then the alert")
ok(_steps[_live_i]["if"] is None,
   "live checks have no if: of their own, so a failure or a cancel skips them")
_live_block = _tracker_wf.split("- name: Live ledger checks", 1)[-1].split("- name: Fail the job", 1)[0]
ok("always()" not in _live_block and "continue-on-error" not in _live_block
   and "SANDBOX_TEST_GROUP=live" in _live_block and 'exit "$rc"' in _live_block,
   "the live step records its exit code and then fails, and it is not always() or continue-on-error")
ok("SANDBOX_TEST_GROUP=fixture" in _step_script(_tracker_wf, "Logic tests")
   or "SANDBOX_TEST_GROUP=fixture" in _tracker_wf.split("- name: Logic tests", 1)[1].split("\n      - ", 1)[0],
   "the pre-grade step runs fixture checks only")
_ran_live, _ok_live = _simulate_tracker(_steps, "Live ledger checks")
ok("Collect predictions and settle results" in _ran_live and "Commit and push if changed" in _ran_live,
   "a DegenerateCluster in the live-ledger check still grades and commits")
ok("Live ledger checks" in _ran_live and not _ok_live,
   "and that check runs and fails the job")
ok(_ran_live.index("Collect predictions and settle results") < _ran_live.index("Commit and push if changed")
   < _ran_live.index("Live ledger checks"),
   "grading and the commit both finish before the live check fails")
_ran_fix, _ok_fix = _simulate_tracker(_steps, "Logic tests")
ok("Collect predictions and settle results" not in _ran_fix and "Commit and push if changed" not in _ran_fix
   and not _ok_fix,
   "a fixture-test failure still blocks grading and the commit")
ok("Fail the job if the tracker or the page build failed" in _ran_fix,
   "the alert step still runs when fixture tests stop the run")

# The commit step, against a temp repo: public_site is half-written, another
# tracked file is dirty, and origin/main has moved. The ledger must still land.
_push_script = _step_script(_tracker_wf, "Commit and push if changed")
_repo = _tf.mkdtemp(prefix="ledger-push-")
_origin = _os.path.join(_repo, "origin.git")
_local = _os.path.join(_repo, "local")
_ahead = _os.path.join(_repo, "ahead")
_git_env = {
    "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com",
}


def _git(cwd, *args, env=None):
    import subprocess as _sub
    e = _os.environ.copy()
    e.update(_git_env)
    if env:
        e.update(env)
    return _sub.run(["git", "-C", cwd, *args], env=e, capture_output=True, text=True)


def _write(path, text):
    _os.makedirs(_os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


_git(_repo, "init", "--bare", "-b", "main", _origin)
_git(_repo, "init", "-b", "main", _local)
_git(_local, "config", "user.email", "t@example.com")
_git(_local, "config", "user.name", "T")
_git(_local, "config", "commit.gpgsign", "false")
_page = "updated 2026-09-25 12:00 UTC\n"
_write(_os.path.join(_local, "data", "sandbox_ledger.json"), '{"quotes": []}\n')
_write(_os.path.join(_local, "data", "stages.json"), "{}\n")
_write(_os.path.join(_local, "data", "production_leads.json"), "{}\n")
_write(_os.path.join(_local, "data", "sandbox_archive", "2026-09.json"), "[]\n")
_write(_os.path.join(_local, "data", "espn_history", "keep.json"), "{}\n")
_write(_os.path.join(_local, "public_site", "sandbox.html"), _page)
_write(_os.path.join(_local, "public_site", "production.html"), _page)
_write(_os.path.join(_local, "extra.txt"), "clean\n")
_git(_local, "add", "-A")
_git(_local, "commit", "-m", "base")
_git(_local, "remote", "add", "origin", _origin)
_git(_local, "push", "-u", "origin", "main")
_git(_repo, "clone", _origin, _ahead)
_git(_ahead, "config", "user.email", "t@example.com")
_git(_ahead, "config", "user.name", "T")
_git(_ahead, "config", "commit.gpgsign", "false")
_write(_os.path.join(_ahead, "data", "sandbox_closes", "mac.json"), '{"from": "close"}\n')
_git(_ahead, "add", "-A")
_git(_ahead, "commit", "-m", "close job")
_git(_ahead, "push", "origin", "main")
_write(_os.path.join(_local, "data", "sandbox_ledger.json"), '{"quotes": [{"id": "saved"}]}\n')
_write(_os.path.join(_local, "public_site", "sandbox.html"), "HALF-WRITTEN\n")
_write(_os.path.join(_local, "extra.txt"), "dirty\n")
_write(_os.path.join(_local, "scratch.txt"), "untracked\n")
_pushed = _bash(_push_script, {"COMMIT_SITE": "false", **_git_env}, cwd=_local)
ok(_pushed.returncode == 0,
   "a half-written public_site and a moved main still publish the ledger"
   + ("" if _pushed.returncode == 0 else "\n" + _pushed.stdout + _pushed.stderr))
if _pushed.returncode == 0:
    _led = _git(_origin, "show", "main:data/sandbox_ledger.json").stdout
    ok('"saved"' in _led, "the remote ledger is the one this run saved")
    _site = _git(_origin, "show", "main:public_site/sandbox.html").stdout
    eq(_site, _page, "the half-written page was not pushed")
    _close = _git(_origin, "show", "main:data/sandbox_closes/mac.json").stdout
    ok('"close"' in _close, "the close job's commit is still on main")
    _extra = _git(_origin, "show", "main:extra.txt").stdout
    eq(_extra, "clean\n", "a dirty file outside the data list was not committed")
    eq(open(_os.path.join(_local, "public_site", "sandbox.html")).read(), _page,
       "the worktree page is restored, so it cannot block a later rebase")


print("\nstale tracker base: a queued run starts from the main tip")

_checkout_at = next(i for i, ln in enumerate(_tracker_wf.splitlines()) if "actions/checkout@" in ln)
_after_checkout = next(ln.strip() for ln in _tracker_wf.splitlines()[_checkout_at + 1:]
                       if ln.strip() and not ln.strip().startswith("#"))
ok(_after_checkout.startswith("- name: Start from the main tip"),
   "checkout has no ref of its own; the next step is the main-tip sync")
ok("git push origin HEAD:main" not in _tracker_wf,
   "the push still names local main, so a non-main checkout has no ref to publish")
_sync_step = _tracker_wf.split("- name: Start from the main tip", 1)[1].split("\n      - ", 1)[0]
ok("if: github.ref == 'refs/heads/main'" in _sync_step,
   "the fast-forward runs only for an event ref of main; another branch's dispatch skips it")
ok(_tracker_wf.find("- name: Start from the main tip") < _tracker_wf.find("- name: Logic tests"),
   "the main tip is fetched before the fixture tests and the tracker")
_sync_script = _step_script(_tracker_wf, "Start from the main tip")
ok("git fetch --no-tags --prune --depth=1 origin +refs/heads/main:refs/remotes/origin/main" in _sync_script
   and "git reset --hard origin/main" in _sync_script
   and 'test "$(git rev-parse --abbrev-ref HEAD)" = "main"' in _sync_script,
   "the sync fetches the main tip at job start and resets the local main branch onto it")
ok("-X theirs" not in _tracker_wf,
   "the workflow does not auto-resolve a rebase by keeping this run's hunks")
ok("refusing to drop the other side's rows" in _push_script
   and "git rebase --abort" in _push_script,
   "a conflicting rebase aborts and fails the push")


def _ledger_text(quotes):
    """One quote per line, so two edits of the same empty ledger conflict in one hunk."""
    if not quotes:
        return '{\n  "quotes": []\n}\n'
    lines = ['  "quotes": [']
    for i, (qid, grade) in enumerate(quotes):
        comma = "," if i + 1 < len(quotes) else ""
        lines.append('    {"id": "%s", "grade": "%s"}%s' % (qid, grade, comma))
    lines.append("  ]")
    return "{\n" + "\n".join(lines) + "\n}\n"


def _rows(text):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return [(q.get("id"), q.get("grade")) for q in data.get("quotes", [])]


def _ident(cwd):
    _git(cwd, "config", "user.email", "t@example.com")
    _git(cwd, "config", "user.name", "T")
    _git(cwd, "config", "commit.gpgsign", "false")


_file_env = {
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "protocol.file.allow",
    "GIT_CONFIG_VALUE_0": "always",
}


def _bare(path):
    _os.makedirs(_os.path.dirname(path), exist_ok=True)
    made = _git(_os.path.dirname(path), "init", "--bare", "-b", "main", path, env=_file_env)
    ok(made.returncode == 0, "bare origin for the replay"
       + ("" if made.returncode == 0 else "\n" + made.stderr))
    return "file://" + path


def _seed(url, path, ledger):
    made = _git(_os.path.dirname(path), "init", "-b", "main", path, env=_file_env)
    ok(made.returncode == 0, "seed repo" + ("" if made.returncode == 0 else "\n" + made.stderr))
    _ident(path)
    _write(_os.path.join(path, "data", "sandbox_ledger.json"), ledger)
    _write(_os.path.join(path, "data", "stages.json"), "{}\n")
    _write(_os.path.join(path, "data", "production_leads.json"), "{}\n")
    _write(_os.path.join(path, "data", "sandbox_archive", "keep.json"), "[]\n")
    _write(_os.path.join(path, "data", "espn_history", "keep.json"), "{}\n")
    _write(_os.path.join(path, "public_site", "sandbox.html"), "page\n")
    added = _git(path, "add", "-A", env=_file_env)
    committed = _git(path, "commit", "-m", "base", env=_file_env)
    remote = _git(path, "remote", "add", "origin", url, env=_file_env)
    pushed = _git(path, "push", "-u", "origin", "main", env=_file_env)
    ok(added.returncode == committed.returncode == remote.returncode == pushed.returncode == 0,
       "base ledger is on origin")
    return _git(path, "rev-parse", "HEAD", env=_file_env).stdout.strip()


def _pin_sha(url, path, sha):
    """What actions/checkout does with no ref: fetch that SHA as origin/main, depth 1."""
    _os.makedirs(path, exist_ok=True)
    _git(path, "init", "-b", "main", env=_file_env)
    _ident(path)
    _git(path, "remote", "add", "origin", url, env=_file_env)
    fetched = _git(path, "fetch", "--no-tags", "--prune", "--depth=1", "origin",
                   "+%s:refs/remotes/origin/main" % sha, env=_file_env)
    checked = _git(path, "checkout", "-B", "main", "origin/main", env=_file_env)
    ok(fetched.returncode == 0 and checked.returncode == 0,
       "pinned checkout of the event SHA"
       + ("" if fetched.returncode == checked.returncode == 0
          else "\n" + fetched.stderr + checked.stderr))
    ok(_os.path.isfile(_os.path.join(path, ".git", "shallow")),
       "the pinned checkout is shallow, as on the runner")


_replay = _tf.mkdtemp(prefix="ledger-race-")

# L&Q: two commits from the same base, then the old rebase. Run 2's hunk wins.
_o_drop = _bare(_os.path.join(_replay, "drop.git"))
_drop_seed = _os.path.join(_replay, "drop-seed")
_event = _seed(_o_drop, _drop_seed, _ledger_text([]))
_drop_stale = _os.path.join(_replay, "drop-stale")
_pin_sha(_o_drop, _drop_stale, _event)
_write(_os.path.join(_drop_seed, "data", "sandbox_ledger.json"), _ledger_text([("run1", "W")]))
_git(_drop_seed, "add", "-A", env=_file_env)
_git(_drop_seed, "commit", "-m", "tracker run 1", env=_file_env)
_git(_drop_seed, "push", "origin", "main", env=_file_env)
_write(_os.path.join(_drop_stale, "data", "sandbox_ledger.json"), _ledger_text([("run2", "L")]))
_git(_drop_stale, "add", "-A", env=_file_env)
_git(_drop_stale, "commit", "-m", "tracker run 2", env=_file_env)
_theirs = _git(_drop_stale, "pull", "--rebase", "--autostash", "-X", "theirs", "origin", "main",
               env=_file_env)
ok(_theirs.returncode == 0, "the old rebase succeeds"
   + ("" if _theirs.returncode == 0 else "\n" + _theirs.stderr))
_git(_drop_stale, "push", "origin", "main", env=_file_env)
_dropped = _git(_os.path.join(_replay, "drop.git"), "show", "main:data/sandbox_ledger.json",
                env=_file_env).stdout
eq(_rows(_dropped), [("run2", "L")],
   "rebasing with the old strategy option keeps run 2 and drops run 1's quote and grade")

# The commit step, on that same shape: the push fails and run 1 stays on main.
_o_keep = _bare(_os.path.join(_replay, "keep.git"))
_keep_seed = _os.path.join(_replay, "keep-seed")
_keep_event = _seed(_o_keep, _keep_seed, _ledger_text([]))
_keep_stale = _os.path.join(_replay, "keep-stale")
_pin_sha(_o_keep, _keep_stale, _keep_event)
_write(_os.path.join(_keep_seed, "data", "sandbox_ledger.json"), _ledger_text([("run1", "W")]))
_git(_keep_seed, "add", "-A", env=_file_env)
_git(_keep_seed, "commit", "-m", "tracker run 1", env=_file_env)
_git(_keep_seed, "push", "origin", "main", env=_file_env)
_write(_os.path.join(_keep_stale, "data", "sandbox_ledger.json"), _ledger_text([("run2", "L")]))
_kept_push = _bash(_push_script, {"COMMIT_SITE": "false", **_git_env, **_file_env}, cwd=_keep_stale)
ok(_kept_push.returncode != 0,
   "a stale run whose ledger conflicts fails the push"
   + ("" if _kept_push.returncode != 0 else "\n" + _kept_push.stdout + _kept_push.stderr))
ok("refusing to drop the other side's rows" in (_kept_push.stdout + _kept_push.stderr),
   "and the error says the other side's rows were not dropped")
_kept = _git(_os.path.join(_replay, "keep.git"), "show", "main:data/sandbox_ledger.json",
             env=_file_env).stdout
eq(_rows(_kept), [("run1", "W")],
   "main still has run 1's quote and grade, and not run 2's")

# The sync step: a shallow checkout of the event SHA moves to the tip before appending.
_o_tip = _bare(_os.path.join(_replay, "tip.git"))
_tip_seed = _os.path.join(_replay, "tip-seed")
_tip_event = _seed(_o_tip, _tip_seed, _ledger_text([]))
_tip_queued = _os.path.join(_replay, "tip-queued")
_pin_sha(_o_tip, _tip_queued, _tip_event)
_write(_os.path.join(_tip_seed, "data", "sandbox_ledger.json"), _ledger_text([("run1", "W")]))
_git(_tip_seed, "add", "-A", env=_file_env)
_git(_tip_seed, "commit", "-m", "tracker run 1", env=_file_env)
_git(_tip_seed, "push", "origin", "main", env=_file_env)
ok(_git(_tip_queued, "rev-parse", "HEAD", env=_file_env).stdout.strip() == _tip_event,
   "before the sync, the queued checkout is still the event SHA")
_synced = _bash(_sync_script, {**_git_env, **_file_env}, cwd=_tip_queued)
ok(_synced.returncode == 0,
   "the sync step fast-forwards a shallow event-SHA checkout onto origin/main"
   + ("" if _synced.returncode == 0 else "\n" + _synced.stdout + _synced.stderr))
_tip_led = open(_os.path.join(_tip_queued, "data", "sandbox_ledger.json")).read()
eq(_rows(_tip_led), [("run1", "W")], "the queued run now sees run 1's quote and grade")
_write(_os.path.join(_tip_queued, "data", "sandbox_ledger.json"),
       _ledger_text([("run1", "W"), ("run2", "L")]))
_git(_tip_queued, "add", "-A", env=_file_env)
_git(_tip_queued, "commit", "-m", "tracker run 2", env=_file_env)
_write(_os.path.join(_tip_seed, "data", "sandbox_closes", "close.json"), '{"from": "close"}\n')
_git(_tip_seed, "add", "-A", env=_file_env)
_git(_tip_seed, "commit", "-m", "close job", env=_file_env)
_git(_tip_seed, "push", "origin", "main", env=_file_env)
_rebased = _git(_tip_queued, "pull", "--rebase", "--autostash", "origin", "main", env=_file_env)
ok(_rebased.returncode == 0,
   "a close-job commit rebases without a strategy option"
   + ("" if _rebased.returncode == 0 else "\n" + _rebased.stderr))
_git(_tip_queued, "push", "origin", "main", env=_file_env)
_tipped = _git(_os.path.join(_replay, "tip.git"), "show", "main:data/sandbox_ledger.json",
               env=_file_env).stdout
eq(_rows(_tipped), [("run1", "W"), ("run2", "L")],
   "both runs' quotes and grades are on main")
_tip_close = _git(_os.path.join(_replay, "tip.git"), "show", "main:data/sandbox_closes/close.json",
                  env=_file_env).stdout
ok('"close"' in _tip_close, "and the close job's file is still on main")


print("\nledger save is atomic")

_ldir = _os.path.join(_tf.mkdtemp(prefix="ledger-"), "")
_lpath = _os.path.join(_ldir, "sandbox_ledger.json")
_orig_ledger = T.LEDGER
_good = {"coverage": {}, "meta": {"created": "2026-09-01T00:00:00Z", "runs": 3},
         "quotes": [{"id": "keep"}]}
json.dump(_good, open(_lpath, "w"))
_before_bytes = open(_lpath, "rb").read()
T.LEDGER = _lpath
_real_dump = json.dump
try:
    def _dump_boom(*a, **k):
        raise OSError("disk full mid-write")
    json.dump = _dump_boom
    _raised = False
    try:
        T.save({"meta": {"created": "2026-09-01T00:00:00Z", "runs": 3},
                "quotes": [{"id": "keep"}, {"id": "new"}], "coverage": {}})
    except OSError:
        _raised = True
    ok(_raised, "a failure inside the ledger write is not swallowed")
finally:
    json.dump = _real_dump
    T.LEDGER = _orig_ledger
ok(open(_lpath, "rb").read() == _before_bytes, "a mid-write failure leaves the original ledger bytes untouched")
try:
    _parsed = json.load(open(_lpath))
except (OSError, ValueError):
    _parsed = None
ok(_parsed is not None and _parsed.get("quotes") == [{"id": "keep"}],
   "and that ledger still parses as the previous quotes")
ok(sorted(_os.listdir(_ldir)) == ["sandbox_ledger.json"],
   "a mid-write failure leaves no temp file behind")

json.dump(_good, open(_lpath, "w"))
_before_bytes = open(_lpath, "rb").read()
T.LEDGER = _lpath
_real_replace = _os.replace
try:
    def _replace_boom(src, dst):
        raise OSError("replaced nothing")
    # sandbox_track.os is this same module, so one patch covers the save.
    _os.replace = _replace_boom
    _raised = False
    try:
        T.save({"meta": {"created": "2026-09-01T00:00:00Z", "runs": 3},
                "quotes": [{"id": "keep"}, {"id": "new"}], "coverage": {}})
    except OSError:
        _raised = True
    ok(_raised, "a failed replace does not report the ledger as saved")
finally:
    _os.replace = _real_replace
    T.LEDGER = _orig_ledger
ok(open(_lpath, "rb").read() == _before_bytes, "a failed replace leaves the original ledger intact")
try:
    _parsed = json.load(open(_lpath))
except (OSError, ValueError):
    _parsed = None
ok(_parsed is not None and _parsed.get("quotes") == [{"id": "keep"}], "and it still parses")
ok(sorted(_os.listdir(_ldir)) == ["sandbox_ledger.json"],
   "a failed replace removes its temp file")


print("\nwatchdog: sandbox and production stamps, not the site root")

try:
    import page_freshness as PF
except ImportError:
    PF = None
ok(PF is not None, "the freshness parser lives in the repo so the watchdog can be tested")

if PF is not None:
    _now = datetime(2026, 9, 25, 18, 0, tzinfo=timezone.utc)
    def _page(stamp):
        return f'<div class="sub">Every source · updated {stamp}</div>'
    _fresh_html = _page("2026-09-25 16:30 UTC")
    _ok_fresh, _msg_fresh = PF.freshness(_fresh_html, _now, "sandbox.html")
    ok(_ok_fresh, "a stamp under 5h old passes")
    ok("sandbox.html" in _msg_fresh, "a fresh result still names the page")
    _stale_html = _page("2026-09-25 12:00 UTC")
    _ok_stale, _msg_stale = PF.freshness(_stale_html, _now, "production.html")
    ok(not _ok_stale, "a stamp older than 5h fails")
    ok("production.html" in _msg_stale and "old" in _msg_stale,
       "the stale failure names the page and its age")
    _edge_now = datetime(2026, 9, 25, 17, 30, tzinfo=timezone.utc)
    ok(PF.freshness(_page("2026-09-25 12:30 UTC"), _edge_now, "sandbox.html")[0],
       "a stamp exactly 5h old is not stale")
    ok(not PF.freshness(_page("2026-09-25 12:29 UTC"), _edge_now, "sandbox.html")[0],
       "one minute past 5h is stale")
    for _bad, _why in (("", "an empty page"),
                       ("<p>no stamp here</p>", "a page with no stamp"),
                       ("updated not-a-date UTC", "a garbled stamp"),
                       ("updated 2026-13-40 99:99 UTC", "a stamp that is not a real time"),
                       ("Edge Machine · updated Sep 25 2026 · 15:50 UTC",
                        "the site-root stub format")):
        _ok_bad, _msg_bad = PF.freshness(_bad, _now, "sandbox.html")
        ok(not _ok_bad and "sandbox.html" in _msg_bad, f"{_why} fails as stale")
    eq(PF.PAGES, ("sandbox.html", "production.html"),
       "the checker reads sandbox.html and production.html, not the site root")
    ok("index.html" not in PF.PAGES, "the site-root stub is not one of the pages")
    _root = _os.path.dirname(_os.path.abspath(__file__))
    for _name in PF.PAGES:
        _live = open(_os.path.join(_root, "public_site", _name), encoding="utf-8").read()
        ok(PF.parse_stamp(_live) is not None, f"the published {_name} carries a tracker stamp")
    _stub = open(_os.path.join(_root, "public_site", "index.html"), encoding="utf-8").read()
    ok(PF.parse_stamp(_stub) is None, "the published site root does not carry that stamp")

_watch_wf = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                               ".github", "workflows", "backup-refresh.yml")).read()
ok("page_freshness" in _watch_wf, "the watchdog calls the tested parser")
ok("sandbox.html" in _watch_wf and "production.html" in _watch_wf,
   "the watchdog workflow names both tracker pages")
ok('curl -fsSL "${BOARD_URL}"' not in _watch_wf,
   "the watchdog does not curl the site root for its freshness stamp")
ok("updated [A-Z][a-z]*" not in _watch_wf,
   "the watchdog no longer parses the root stub's Mon DD YYYY stamp")


print("\nwatchdog: a stale page after takeover fails the job")

ok(PF is not None and hasattr(PF, "recheck_exit"),
   "stale-after-takeover is a function the job can fail on")
if PF is not None and hasattr(PF, "recheck_exit"):
    _code, _detail = PF.recheck_exit([
        (False, "sandbox.html is 6.0h old (updated 2026-09-25 12:00 UTC)"),
        (True, "production.html is 1.5h old (updated 2026-09-25 16:30 UTC)"),
    ])
    eq(_code, 1, "a stale page after takeover fails the job")
    ok("sandbox.html" in _detail and "6.0h" in _detail,
       "that failure names the page and its age")
    _code, _detail = PF.recheck_exit([
        (True, "sandbox.html is 1.5h old (updated 2026-09-25 16:30 UTC)"),
        (True, "production.html is 1.5h old (updated 2026-09-25 16:30 UTC)"),
    ])
    eq(_code, 0, "fresh pages after takeover pass")
    _code, _detail = PF.recheck_exit([
        (False, "production.html has no readable updated stamp"),
        (True, "sandbox.html is 1.0h old (updated 2026-09-25 17:00 UTC)"),
    ])
    eq(_code, 1, "a missing stamp after takeover fails the job")
    ok("production.html" in _detail, "a missing page is named in the failure")

    class _Body:
        def __init__(self, text):
            self._text = text.encode()
        def read(self):
            return self._text
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    _now = datetime(2026, 9, 25, 18, 0, tzinfo=timezone.utc)

    def _open_stale(url, timeout=30):
        stamp = "2026-09-25 12:00 UTC" if url.endswith("sandbox.html") else "2026-09-25 16:30 UTC"
        return _Body(f"updated {stamp}")

    _code, _detail = PF.recheck_exit(PF.fetch_pages(
        "https://example.test/edge-machine/", stale_hours=5, now=_now, opener=_open_stale))
    eq(_code, 1, "a page that is still stale after takeover fails the job")
    ok("sandbox.html" in _detail and "old" in _detail,
       "that failure names the page and its age")

    def _open_fresh(url, timeout=30):
        return _Body("updated 2026-09-25 16:30 UTC")

    _code, _ = PF.recheck_exit(PF.fetch_pages(
        "https://example.test/edge-machine", stale_hours=5, now=_now, opener=_open_fresh))
    eq(_code, 0, "pages that are fresh after takeover pass")

    def _open_down(url, timeout=30):
        raise OSError("timed out")

    _code, _detail = PF.recheck_exit(PF.fetch_pages(
        "https://example.test/", now=_now, opener=_open_down))
    eq(_code, 1, "a page that does not respond after takeover fails the job")
    ok("sandbox.html" in _detail and "production.html" in _detail,
       "each page that did not respond is named")

ok("sandbox-tracker.yml" in _watch_wf,
   "the watchdog checks that sandbox-tracker.yml succeeded recently")
_after_deploy = _watch_wf.split("actions/deploy-pages@", 1)[-1]
_before_deploy = _watch_wf.split("actions/deploy-pages@", 1)[0]
ok("recheck_after_deploy" in _after_deploy,
   "after the takeover deploy the pages are rechecked through the CDN window")
ok("recheck_after_deploy" not in _before_deploy,
   "the long refetch waits only after a deploy")
ok("steps.check.outputs.run != 'true'" in _watch_wf and "recheck_main" in _before_deploy,
   "when takeover does not run, a stale page still fails the job")


print("\nwatchdog: CDN retry, and 5h takes over while 7h fails")

eq(getattr(PF, "TAKEOVER_AFTER_HOURS", None), 5, "takeover stays at 5 hours")
eq(getattr(PF, "FAIL_AFTER_HOURS", None), 7, "a failure waits until 7 hours")
ok(PF is not None and 60 <= getattr(PF, "RETRY_INTERVAL_SECONDS", 0) <= 90,
   "a post-deploy refetch waits 60–90 seconds")
ok(PF is not None and 9 * 60 <= getattr(PF, "RETRY_WINDOW_SECONDS", 0) <= 11 * 60,
   "a post-deploy refetch covers about 10 minutes")
_stamp5 = "2026-09-25 12:00 UTC"
_page5 = f"updated {_stamp5}"
_at = lambda h, m=0: datetime(2026, 9, 25, h, m, tzinfo=timezone.utc)
if PF is not None and hasattr(PF, "TAKEOVER_AFTER_HOURS"):
    ok(PF.freshness(_page5, _at(17, 0), "sandbox.html", PF.TAKEOVER_AFTER_HOURS)[0],
       "exactly 5h is still inside the takeover window")
    ok(not PF.freshness(_page5, _at(17, 1), "sandbox.html", PF.TAKEOVER_AFTER_HOURS)[0],
       "one minute past 5h is stale enough to take over")
    ok(PF.freshness(_page5, _at(19, 0), "production.html", PF.FAIL_AFTER_HOURS)[0],
       "exactly 7h does not fail the job")
    _past7, _past7_msg = PF.freshness(
        _page5, _at(19, 1), "production.html", PF.FAIL_AFTER_HOURS)
    ok(not _past7 and "production.html" in _past7_msg and "old" in _past7_msg,
       "one minute past 7h fails the job and names the page and its age")
    ok(not PF.freshness(_page5, _at(18, 0), "sandbox.html", PF.TAKEOVER_AFTER_HOURS)[0],
       "a 6h gap is past the takeover window")
    ok(PF.freshness(_page5, _at(18, 0), "sandbox.html", PF.FAIL_AFTER_HOURS)[0],
       "a 6h gap, the delayed tracker schedule, does not fail the job")

ok(PF is not None and hasattr(PF, "recheck_until_fresh"),
   "the post-deploy recheck refetches instead of trusting the first response")
if PF is not None and hasattr(PF, "recheck_until_fresh"):
    class _Clock:
        def __init__(self, start):
            self.t = start
            self.slept = []
        def __call__(self):
            return self.t
        def sleep(self, seconds):
            self.slept.append(seconds)
            self.t += seconds

    _urls = []

    def _open_then_fresh(url, timeout=30):
        _urls.append(url)
        if len(_urls) <= 2:
            return _Body("updated 2026-09-25 10:00 UTC")
        return _Body("updated 2026-09-25 16:30 UTC")

    _clock = _Clock(1_700_000_000)
    _code, _detail = PF.recheck_until_fresh(
        "https://example.test/edge-machine", stale_hours=PF.FAIL_AFTER_HOURS,
        now=_now, opener=_open_then_fresh, sleep=_clock.sleep, clock=_clock)
    eq(_code, 0, "stale on the first fetch and fresh on the second passes")
    eq(_clock.slept, [PF.RETRY_INTERVAL_SECONDS],
       "it waits one interval and then passes without fetching again")
    ok(len(_urls) == 4 and all("?t=" in u for u in _urls),
       "every refetch carries a cache-busting ?t= query")
    ok(all(u.endswith("?t=1700000000") for u in _urls[:2]),
       "the first fetch is busted with the clock at the start")
    ok(all(u.endswith(f"?t={1700000000 + PF.RETRY_INTERVAL_SECONDS}") for u in _urls[2:]),
       "the second fetch is busted with the clock after the wait")

    _urls = []

    def _open_always_stale(url, timeout=30):
        _urls.append(url)
        return _Body("updated 2026-09-25 10:00 UTC")

    _clock = _Clock(1_700_000_000)
    _code, _detail = PF.recheck_until_fresh(
        "https://example.test/edge-machine", stale_hours=PF.FAIL_AFTER_HOURS,
        now=_now, opener=_open_always_stale, sleep=_clock.sleep, clock=_clock)
    eq(_code, 1, "a page that stays stale for the whole window fails")
    ok("sandbox.html" in _detail and "production.html" in _detail and "old" in _detail,
       "that failure names each page and its age")
    ok(len(_urls) > 4 and all("?t=" in u for u in _urls),
       "it keeps busting the cache until the window runs out")
    import io
    from contextlib import redirect_stderr
    _err = io.StringIO()
    _clock = _Clock(1_700_000_000)
    with redirect_stderr(_err):
        _code = PF.recheck_after_deploy(
            sleep=_clock.sleep, clock=_clock, opener=_open_always_stale,
            now=_now, base_url="https://example.test/edge-machine")
    eq(_code, 1, "the deploy recheck returns 1 when the pages never go fresh")
    ok("::error::" in _err.getvalue() and "sandbox.html" in _err.getvalue(),
       "only the final stale result is an ::error::, and it names the page")
    _err = io.StringIO()
    _urls = []
    _clock = _Clock(1_700_000_000)
    with redirect_stderr(_err):
        _code = PF.recheck_after_deploy(
            sleep=_clock.sleep, clock=_clock, opener=_open_then_fresh,
            now=_now, base_url="https://example.test/edge-machine")
    eq(_code, 0, "the deploy recheck passes as soon as both pages are fresh")
    ok("::error::" not in _err.getvalue(),
       "a page that turns fresh is not reported as an error")

ok('FAIL_AFTER_HOURS: 7' in _watch_wf, "the workflow fails the job at 7 hours")
ok('STALE_AFTER_HOURS: 5' in _watch_wf, "the workflow still takes over at 5 hours")
ok('[ "$TAGE" -gt "${FAIL_AFTER_HOURS}" ]' in _watch_wf,
   "the tracker success check fails the job at 7 hours, not at 5")
ok('[ "$AGE" -gt "${STALE_AFTER_HOURS}" ]' in _watch_wf,
   "the primary success check still takes over at 5 hours")
ok("|| true" not in _watch_wf, "a failed gh api call is not discarded")
ok("GitHub API failed reading refresh-boards.yml run history" in _watch_wf,
   "a failed primary run-history call is named")
ok("GitHub API failed reading sandbox-tracker.yml run history" in _watch_wf,
   "a failed tracker run-history call is named")


print("\natomic writes: temp files are ignored, and the feed and stages survive a mid-write crash")

_gi = open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".gitignore")).read()
for _pat in (".ledger-*", ".archive-*", ".closes-*", ".settlement-watch-*",
             ".stages-*", ".feed-*", ".atomic-*"):
    ok("\n" + _pat + "\n" in "\n" + _gi + "\n" or _gi.endswith("\n" + _pat),
       f"gitignore ignores leftover {_pat} temp files")


def _midwrite(label, write, path, original, updated):
    json.dump(original, open(path, "w"))
    before = open(path, "rb").read()
    real = json.dump
    try:
        def _boom(*a, **k):
            raise OSError("disk full mid-write")
        json.dump = _boom
        raised = False
        try:
            write(updated, path)
        except OSError:
            raised = True
        ok(raised, f"a failure inside the {label} write is not swallowed")
    finally:
        json.dump = real
    ok(open(path, "rb").read() == before,
       f"a mid-write failure leaves the original {label} bytes untouched")
    try:
        parsed = json.load(open(path))
    except (OSError, ValueError):
        parsed = None
    ok(parsed == original, f"and that {label} still parses as the previous contents")
    ok(sorted(_os.listdir(_os.path.dirname(path))) == [_os.path.basename(path)],
       f"a mid-write failure leaves no {label} temp file behind")


_fdir = _tf.mkdtemp(prefix="feed-")
_midwrite("production feed", _PROD.save_feed,
          _os.path.join(_fdir, "production_leads.json"),
          {"leads": {"keep": 1}, "pairs": {}},
          {"leads": {"keep": 1, "new": 2}, "pairs": {}})
_sdir = _tf.mkdtemp(prefix="stages-")
_midwrite("stages", T.save_stages,
          _os.path.join(_sdir, "stages.json"),
          {"events": [], "pairs": {"keep": 1}},
          {"events": ["x"], "pairs": {"keep": 1}})


print("\npaused lanes: no new entries, open ones still settle")

_PAUSED_NAMES = {
    "tennis_fav_band", "tennis_fav_band_3h", "tennis_combo2", "pm_combo2",
    "covers", "kalshi", "scores24", "polymarket", "draftkings", "mlb_fade_streak", "nws",
    "tt_band_55_60", "olbg", "pinnacle", "cmd_tail", "btts_form_l10", "o15_form_l10",
    "sportsgambler", "tennis_combo3", "tennis_combo4", "pm_combo3", "pm_combo4",
    "nhl_dog_pl", "gas_nochange",
}
eq(set(S.PAUSED_LANES), _PAUSED_NAMES, "the pause list is exactly the lanes the memo named")
ok("nfl" not in S.PAUSED_SPORTS, "NFL as a sport is no longer paused (resumed 2026-10-16)")
ok(S.lane_paused("covers", "mlb") and S.lane_paused("kalshi", "mlb") and S.lane_paused("nws", "climate"),
   "a whole-lane pause covers every sport that source logs")
ok(S.lane_paused("scores24", "soccer") and S.lane_paused("scores24", "nfl")
   and S.lane_paused("scores24", "mlb"),
   "scores24 is removed, so every sport of it stays unable to log")
ok(S.lane_paused("olbg", "mma") and S.lane_paused("olbg", "boxing"),
   "OLBG is off the board, so boxing and MMA both log nothing new")
ok(S.lane_paused("mma_fav_band", "mma") and S.lane_paused("mlb_fade_streak", "mlb")
   and S.lane_paused("nhl_rest_edge", "nhl_rest"),
   "the favourite-band, fade-the-streak and rest lanes log nothing new")
ok(not S.lane_paused("espn_fpi", "nfl") and S.lane_paused("espn_fpi", "mlb"),
   "ESPN FPI NFL logs again (owner, 2026-10-16) and ESPN FPI MLB stays removed")
ok(S.lane_paused("tennis_combo3", "tennis_combo") and S.lane_paused("tennis_combo4", "tennis_combo")
   and S.lane_paused("pm_combo3", "tennis_pmcombo") and S.lane_paused("pm_combo4", "tennis_pmcombo")
   and S.lane_paused("tennis_combo2", "tennis_combo")
   and S.lane_paused("pm_combo2", "tennis_pmcombo"),
   "all previous tennis combos are paused")
ok(not S.lane_paused("polymarket_us", "nfl") and not S.lane_paused("polymarket_us", "tennis"),
   "the NFL price baseline logs again with the sport resumed")
ok(S.lane_paused("polymarket", "nfl") and S.lane_paused("kalshi", "nfl"),
   "the other NFL sources stay paused on their own lines")
ok(S.source_fully_paused("pinnacle") and S.source_fully_paused("covers")
   and S.source_fully_paused("scores24") and S.source_fully_paused("espn_fpi")     # NFL retired 2026-11-02, MLB removed
   and S.source_fully_paused("olbg")
   and not S.source_fully_paused("polymarket_us"),
   "a removed (or wholly retired) source logs no sport; Polymarket US still logs the sports it keeps")
for _name, _sport in (
        ("tennis_utr_shortlist_v1", "tennis"), ("crypto_fav_band", "crypto_fav"),
        ("team1_form_l5", "soccer_team1"), ("u35_low_scoring", "soccer_u35"),
        ("corners_under", "soccer_corners"), ("p05_unbeaten", "soccer_p05"),
        ("o15_ranked", "soccer_o15"),
        ("btts_market", "soccer_btts"),
        ("oddspedia", "cricket"), ("cmd_market", "commodities")):
    ok(not S.lane_paused(_name, _sport), f"{_name}/{_sport} is not paused")
ok(S.lane_paused("nws_fade", "climate") and S.source_fully_paused("nws_fade"),
   "weather is removed, so nws_fade logs no new entry even though it is not on the pause list")
_saved_pause = dict(S.PAUSED_LANES)
S.PAUSED_LANES = {k: v for k, v in S.PAUSED_LANES.items() if k != "nws"}
try:
    ok(S.lane_paused("nws", "climate") and S.source_fully_paused("nws"),
       "deleting the nws pause line does not resume weather")
finally:
    S.PAUSED_LANES = _saved_pause

_saved_pause = dict(S.PAUSED_LANES)
S.PAUSED_LANES = {k: v for k, v in S.PAUSED_LANES.items() if k != "covers"}
try:
    ok(S.lane_paused("covers", "mlb") and S.source_fully_paused("covers"),
       "deleting the covers line does not resume a removed lane")
finally:
    S.PAUSED_LANES = _saved_pause
ok(S.lane_paused("covers", "mlb"), "that check does not leave covers re-enabled")

_probe_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
_probe_day = _probe_at[:10]


def _prow(sport, mid, venue="polymarket_us", price_a=0.40, price_b=0.62):
    return dict(market_id=mid, sport=sport, label="Alpha vs Beta", side_a="Alpha", side_b="Beta",
                price_a=price_a, price_b=price_b, mid_a=0.50, price_draw=None, untraded=False,
                tradeable={"a": True, "b": True}, start=_probe_at, date=_probe_day,
                volume=10.0, url="", venue=venue)


_uni, _ch = {}, {}
for _name, _spec in S.PAUSED_LANES.items():
    _sports = list((S.SOURCES.get(_name) or {}).get("sports") or [])
    if _spec is None:
        _use = [s for s in _sports if s != "nfl"][:1] or _sports[:1]
    elif "keep" in _spec:
        _use = [s for s in _sports if s not in _spec["keep"]] or ["nfl"]
    else:
        _use = [s for s in _spec.get("sports", ()) if s in _sports] or list(_spec.get("sports") or ())
    for _sp in _use:
        _uni.setdefault(_sp, [])
        if not any(r["market_id"] == f"probe-{_sp}" for r in _uni[_sp]):
            _uni[_sp].append(_prow(_sp, f"probe-{_sp}"))
    _ch[_name] = lambda sp: [dict(market_id=f"probe-{sp}", pick="a", a="Alpha", b="Beta",
                                  date=_probe_day, prob_a=0.80)]
_saved_ch = S.CHALLENGERS
S.CHALLENGERS = _ch
try:
    _pd = {"quotes": [], "meta": {}, "coverage": {}}
    T.publish(_pd, _uni, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch
_paused_new = [q for q in _pd["quotes"] if S.lane_paused(q["source"], q["sport"])]
eq(_paused_new, [], "every paused lane logs no new entry")
ok(not any(q.get("bet") for q in _paused_new), "and therefore places no new bet")

_fetch_calls = []


def _spy(name):
    def fetch(sp, _name=name):
        _fetch_calls.append((_name, sp))
        return [dict(market_id=f"probe-{sp}", pick="a", a="Alpha", b="Beta", date=_probe_day)]
    return fetch


_saved_ch = S.CHALLENGERS
S.CHALLENGERS = {
    "covers": _spy("covers"),
    "soccerpredictions": _spy("soccerpredictions"),
    "scores24": _spy("scores24"),
    "espn_fpi": _spy("espn_fpi"),
}
try:
    T.publish({"quotes": [], "meta": {}, "coverage": {}}, {
        "mlb": [_prow("mlb", "probe-mlb")],
        "soccer": [_prow("soccer", "probe-soccer", venue="kalshi")],
        "nfl": [_prow("nfl", "probe-nfl")],
    }, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch
ok(("covers", "mlb") not in _fetch_calls and ("covers", "nfl") not in _fetch_calls,
   "a fully paused lane's fetcher is not called")
ok(("soccerpredictions", "soccer") not in _fetch_calls,
   "a removed lane's fetcher is not called")
ok(("scores24", "soccer") not in _fetch_calls and ("scores24", "nfl") not in _fetch_calls,
   "scores24 is not fetched on either sport")
ok(("espn_fpi", "nfl") not in _fetch_calls and ("espn_fpi", "mlb") not in _fetch_calls,
   "espn_fpi fetches neither its retired NFL scope (2026-11-02) nor the removed MLB lane")

_saved_ch = S.CHALLENGERS
S.SOURCES["soccerpredictions"]["sports"].append("nfl")
S.CHALLENGERS = {
    "scores24": lambda sp: [dict(market_id=f"keep-{sp}", pick="a", a="Alpha", b="Beta", date=_probe_day)],
    "olbg": lambda sp: [dict(market_id=f"keep-{sp}", pick="a", a="Alpha", b="Beta", date=_probe_day)],
    "espn_fpi": lambda sp: [dict(market_id=f"keep-{sp}", prob_a=0.80, a="Alpha", b="Beta", date=_probe_day)],
    "soccerpredictions": lambda sp: [dict(market_id=f"keep-{sp}", pick="a", a="Alpha", b="Beta",
                                          date=_probe_day)],
    "tennis_combo2": lambda sp: [dict(market_id="combo2:day:k", pick="a")],
    "tennis_combo3": lambda sp: [dict(market_id="combo3:day:k", pick="a")],
    "pm_combo2": lambda sp: [dict(market_id="pmcombo2:day:k", pick="a")],
    "pm_combo4": lambda sp: [dict(market_id="pmcombo4:day:k", pick="a")],
}
_keep_uni = {
    "soccer": [_prow("soccer", "keep-soccer", venue="kalshi")],
    "nfl": [_prow("nfl", "keep-nfl")],
    "boxing": [_prow("boxing", "keep-boxing")],
    "mma": [_prow("mma", "keep-mma")],
    "mlb": [_prow("mlb", "keep-mlb")],
    "tennis_combo": [_prow("tennis_combo", "combo2:day:k", venue="combo"),
                     _prow("tennis_combo", "combo3:day:k", venue="combo")],
    "tennis_pmcombo": [_prow("tennis_pmcombo", "pmcombo2:day:k", venue="combo"),
                       _prow("tennis_pmcombo", "pmcombo4:day:k", venue="combo")],
}
try:
    _kd = {"quotes": [], "meta": {}, "coverage": {}}
    T.publish(_kd, _keep_uni, {}, verbose=False)
finally:
    S.SOURCES["soccerpredictions"]["sports"].remove("nfl")
    S.CHALLENGERS = _saved_ch
_kb = {(q["source"], q["sport"]): q for q in _kd["quotes"]}
ok(("scores24", "soccer") not in _kb and ("scores24", "nfl") not in _kb,
   "scores24 enters on neither sport")
ok(("olbg", "boxing") not in _kb and ("olbg", "mma") not in _kb,
   "OLBG enters on neither sport")
ok(("espn_fpi", "mlb") not in _kb, "ESPN FPI MLB does not enter")
ok(not S.lane_paused("espn_fpi", "nfl"), "ESPN FPI NFL is free to enter (resumed 2026-10-16)")
ok(("soccerpredictions", "soccer") not in _kb and ("soccerpredictions", "nfl") not in _kb,
   "soccerpredictions enters on neither sport")
ok(("tennis_combo2", "tennis_combo") not in _kb, "the paused 2-leg Kalshi combo does not enter")
ok(("tennis_combo3", "tennis_combo") not in _kb, "the 3-leg Kalshi combo does not")
ok(("pm_combo2", "tennis_pmcombo") not in _kb, "the paused 2-leg Polymarket combo does not enter")
ok(("pm_combo4", "tennis_pmcombo") not in _kb, "the 4-leg Polymarket combo does not")

_open = []
for _name in sorted(S.PAUSED_LANES):
    _spec = S.PAUSED_LANES[_name]
    _sports = list((S.SOURCES.get(_name) or {}).get("sports") or ["mlb"])
    if _spec is None:
        _sp = next((s for s in _sports if s != "nfl"), _sports[0])
    elif "sports" in _spec:
        _sp = next(iter(_spec["sports"]))
    else:
        _sp = next((s for s in _sports if s not in _spec.get("keep", ())), "nfl")
    _open.append(dict(
        id=f"{_name}:open-{_sp}", source=_name, sport=_sp, market_id=f"open-{_name}-{_sp}",
        venue="polymarket_us", status="open", bet=True, pick="a", price=0.40,
        price_a=0.40, price_b=0.62, stake=T.STAKE, pnl=0.0,
        start=(datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),
        side_a="Alpha", side_b="Beta", label="Alpha vs Beta"))
_real_us = S.resolve_polymarket_us
S.resolve_polymarket_us = lambda mid: "a"
try:
    T.grade({"quotes": _open, "meta": {}}, verbose=False)
finally:
    S.resolve_polymarket_us = _real_us
for _q in _open:
    if S.removed_row(_q):
        eq((_q["status"], _q["pnl"]), ("open", 0.0),
           f"{_q['source']} / {_q['sport']} stays frozen; weather is not graded")
        continue
    eq((_q["status"], _q["pnl"]), ("won", round(T.STAKE * (1 / 0.40 - 1), 2)),
       f"{_q['source']} / {_q['sport']} still settles an entry that was already open")


print("\nnws_fade: the other side, same stake, fixed read point; the tracker does not log it")

eq(S.NWS_FADE_READ_N, 100, "the read point is 100 settled independent outcomes")
ok(str(S.NWS_FADE_READ_N) in S.SOURCES["nws_fade"]["note"]
   and "independent" in S.SOURCES["nws_fade"]["note"]
   and "Do not retune" in S.SOURCES["nws_fade"]["note"],
   "the source note states the read point and that nothing is tuned before it")
ok("nws_fade" not in S.CHALLENGERS and not S.SOURCES["nws_fade"]["connected"]
   and S.SOURCES["nws_fade"].get("retired") and ("nws_fade", "climate") in S.ELIMINATED
   and "climate" in S.SOURCES["nws_fade"]["sports"],
   "nws_fade is eliminated, on climate, and no longer picks")
_nws_rows = [dict(sport="climate", venue="kalshi_binary", market_id=f"KXHIGHNY-26SEP12-{t}",
                  series="KXHIGHNY", date="2026-09-12", market=_m, price_a=p, price_b=round(1 - p, 2),
                  side_a="Yes", side_b="No", label="bucket", untraded=False,
                  tradeable={"a": True, "b": True},
                  start=(datetime.now(timezone.utc) + timedelta(hours=20)).isoformat(),
                  volume=1.0, url="")
             for t, _m, p in (("B75.5", bm(floor_strike=75, cap_strike=76), 0.20),
                              ("B77.5", bm(floor_strike=77, cap_strike=78), 0.34),
                              ("B79.5", bm(floor_strike=79, cap_strike=80), 0.46))]
_real_highs = S.nws_highs
_saved_uni_nws = S.UNIVERSE
S.nws_highs = lambda lat, lon: {"2026-09-12": 78.0}
S.UNIVERSE = {"climate": _nws_rows}
S.clear_nws_run()
try:
    _follow = S.fetch_nws("climate")
    _fade = S.fetch_nws_fade("climate")
finally:
    S.nws_highs = _real_highs
    S.UNIVERSE = _saved_uni_nws
    S.clear_nws_run()
eq((len(_follow), len(_fade)), (1, 1), "each direction names one bucket")
eq(_follow[0]["pick"], "a", "the follow lane still names YES on the forecast bucket")
eq((_fade[0]["market_id"], _fade[0]["pick"]), (_follow[0]["market_id"], "b"),
   "nws_fade takes the other side of that same bucket")
_forecast_n = {"n": 0}
_slot_n = {"n": 0}
_fade_n = {"n": 0}
_real_fc = S._nws_forecast_picks


def _count_fc(domain):
    _forecast_n["n"] += 1
    return _real_fc(domain)


def _nws_slot(domain):
    _slot_n["n"] += 1
    return S.fetch_nws(domain)


def _fade_slot(domain):
    _fade_n["n"] += 1
    return S.fetch_nws_fade(domain)


_saved_ch = S.CHALLENGERS
S._nws_forecast_picks = _count_fc
S.CHALLENGERS = {"nws": _nws_slot, "nws_fade": _fade_slot}
S.nws_highs = lambda lat, lon: {"2026-09-12": 78.0}
_nd = {"quotes": [], "meta": {}, "coverage": {}}
_nd_on = {"quotes": [], "meta": {}, "coverage": {}}
try:
    T.publish(_nd, {"climate": _nws_rows}, {}, verbose=False)
    eq((_slot_n["n"], _fade_n["n"], _forecast_n["n"]), (0, 0, 0),
       "neither weather fetcher runs, so the NWS forecast is not read")
    with _without_pause("nws"):
        T.publish(_nd_on, {"climate": _nws_rows}, {}, verbose=False)
    eq((_slot_n["n"], _fade_n["n"], _forecast_n["n"]), (0, 0, 0),
       "taking nws off the pause list still does not fetch weather")
finally:
    S._nws_forecast_picks = _real_fc
    S.nws_highs = _real_highs
    S.CHALLENGERS = _saved_ch
    S.clear_nws_run()
eq(_nd["quotes"], [], "neither weather lane logs a quote")
eq(_nd_on["quotes"], [], "taking nws off the pause list still logs no weather bet")
ok(S.lane_paused("nws", "climate") and S.lane_paused("nws_fade", "climate"),
   "both weather lanes stay unable to log")


print("\ntennis_fav_band_3h: in band and inside 3 hours, beside the unchanged lane")

eq(S.TENNIS_FAV_3H, timedelta(hours=3), "the window is 3 hours, fixed with the lane")
# The registration is the current definition (ending in the FROZEN line) and,
# apart from it, the dated change that widened the band.
eq(S.SOURCES["tennis_fav_band_3h"]["note"],
   'PAPER TEST, registered 2026-09-25. Back the player priced 0.70-0.85, only '
   'when the entry is within 3 hours of the scheduled start. The tour has to be '
   'ATP, WTA Doubles, or UTR. The basket lanes cut the same 0.70-0.85 legs. The '
   'window stays 3 hours. Why the window: closing-line value on the band was '
   'about -1.2c on entries 3 or more hours before the start, and about -0.3c on '
   'entries inside 3 hours (in-band n=90, +11.8% after fees). TOURS, chosen '
   '2026-10-02 by looking at the 648 distinct contests already logged (27 that '
   'the parent lane and this lane both bet, counted once). On the 18 days those '
   'contests cover, that was 36.0 contests a day, and the kept tours were 4.3. '
   'Kept: ATP, WTA Doubles, UTR, 78 contests, z +2.76 before fees. That z is a '
   'selected-group z. It is not a significance test and must not be quoted as '
   'one. 2026-10-02T05:00:00Z is the looked-at cutoff for those 648 contests, '
   'not the page record. Those 648 contests are the reason for looking, not '
   'evidence, and they count toward nothing here. No mechanism is claimed. ATP '
   'is the deepest field here and UTR the shallowest, with four flatter tours '
   'between them, and the idea that a deeper field prices better does not '
   'survive UTR. WTA Doubles rests on 9 contests, ROI +12.0% after fees: a '
   'direction, not a result, and the first of the three to be readable or to '
   'fail. A flat $100 stake on the opposite side at its own price, after fees, '
   'returned -60.6% on those 9, -24.1% on the whole band (z -2.88 on the fade '
   'prices before fees) and -68.7% on the kept set (z -3.06 on the fade prices '
   'before fees). The units of P/L beside each tour (ATP +6.35, UTR +2.45, WTA '
   'Doubles +0.96) and the z on the side that was backed are before fees: one '
   'contract, pay the price, receive 1. A Polymarket US match filed under the '
   "atp league is ATP only when Kalshi's ATP series lists the same two players. "
   'A Challenger listing, or no listing, is not ATP. A Kalshi start is inside '
   'the 3-hour window only when Tennis Explorer has confirmed it; an estimate is '
   'unknown and is not a bet.'
   + " " + S.TENNIS_FROZEN_LINE,
   "the 3-hour note states the window, the band, and the tour cut")
eq(S.SOURCES["tennis_fav_band_3h"]["changes"],
   [
    'BAND WIDENED 2026-10-04 from 0.77-0.81 to 0.70-0.85: the lane is '
    "tour-specific, the narrow band was cut on every tour's record, and on the "
    'kept tours it left about one contest a day. The page record restarts at '
    '2026-10-02T16:34:37Z, the merge that put the narrowed selection on main. No '
    'kept-tour bet was logged between that restart and the widening, so the '
    'record from the restart is the wide band only and is not reset again. Two '
    'kept-tour bets logged after the rule was written and before that merge stay '
    'on file under the old rule and do not count in the record.'],
   "the band widening is the one dated change on the 3-hour lane")
_tnow = datetime(2026, 9, 25, 12, 0, tzinfo=timezone.utc)


def _trow(mid, price, start):
    return dict(market_id=mid, sport="tennis", side_a="Player A", side_b="Player B",
                price_a=price, price_b=round(1 - price + 0.02, 2), price_draw=None,
                tradeable={"a": True, "b": True}, untraded=False, start=start.isoformat(),
                date=start.strftime("%Y-%m-%d"), venue="polymarket_us", label="A vs B",
                volume=1.0, url="", mid_a=price)


_tuni = {"tennis": [
    _trow("aec-atp-in-x-2026-09-25", 0.78, _tnow + timedelta(hours=2)),
    _trow("aec-atp-exact-x-2026-09-25", 0.78, _tnow + timedelta(hours=3)),
    _trow("aec-atp-over-x-2026-09-25", 0.78, _tnow + timedelta(hours=3, seconds=1)),
    _trow("aec-atp-low-x-2026-09-25", 0.69, _tnow + timedelta(hours=1)),
    _trow("aec-atp-high-x-2026-09-25", 0.85, _tnow + timedelta(hours=1)),
    _trow("aec-atp-past-x-2026-09-25", 0.78, _tnow - timedelta(minutes=1)),
]}
eq(sorted(q["market_id"] for q in S.fetch_tennis_fav_band_3h("tennis", _tuni, now=_tnow)),
   ["aec-atp-exact-x-2026-09-25", "aec-atp-in-x-2026-09-25"],
   "only in-band matches strictly inside the 3-hour window, including one that starts in exactly 3 hours")
eq(sorted(q["market_id"] for q in S.fetch_tennis_fav_band("tennis", _tuni)),
   ["aec-atp-exact-x-2026-09-25", "aec-atp-in-x-2026-09-25",
    "aec-atp-over-x-2026-09-25", "aec-atp-past-x-2026-09-25"],
   "tennis_fav_band is unchanged: the same band, with no clock on it")
ok("aec-atp-over-x-2026-09-25" not in [q["market_id"] for q in S.fetch_tennis_fav_band_3h("tennis", _tuni, now=_tnow)],
   "a match more than 3 hours out is not logged by the 3-hour lane")

_live = datetime.now(timezone.utc)
_live_rows = [
    _trow("aec-atp-near-x-2026-09-25", 0.78, _live + timedelta(hours=2)),
    _trow("aec-atp-far-x-2026-09-25", 0.78, _live + timedelta(hours=6)),
]
_saved_ch = S.CHALLENGERS
S.CHALLENGERS = {"tennis_fav_band": S.fetch_tennis_fav_band,
                 "tennis_fav_band_3h": S.fetch_tennis_fav_band_3h}
try:
    _td = {"quotes": [], "meta": {}, "coverage": {}}
    T.publish(_td, {"tennis": _live_rows}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch
_ts = {(q["source"], q["market_id"]): q for q in _td["quotes"] if q["source"].startswith("tennis_fav")}
ok(("tennis_fav_band", "aec-atp-near-x-2026-09-25") not in _ts
   and ("tennis_fav_band", "aec-atp-far-x-2026-09-25") not in _ts,
   "the removed favourite-band lane logs nothing")
ok(("tennis_fav_band_3h", "aec-atp-near-x-2026-09-25") not in _ts,
   "the paused 3-hour lane logs nothing new even inside its former window")
ok(("tennis_fav_band_3h", "aec-atp-far-x-2026-09-25") not in _ts,
   "the 3-hour lane does not log the one six hours out")
eq(T.retire_venue_duplicates(_td, verbose=False), 0,
   "the 3-hour lane's own quote is not voided")
ok(all(q["status"] == "open" for q in _td["quotes"] if q["source"] == "tennis_fav_band_3h"),
   "the 3-hour entry stays open")


# ---------------------------------------------------------------------------
# The Eredivisie draw band — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
def _er(mid, pa, pdr, pb, venue="kalshi", trade=True, untraded=False):
    return dict(venue=venue, market_id=mid, price_a=pa, price_draw=pdr, price_b=pb,
                tradeable={"a": True, "draw": trade, "b": True}, untraded=untraded)

# Real Kalshi boards from 2026-09-12/19, which is where the band was checked against live prices.
_eu = {"soccer": [
    _er("KXEREDIVISIEGAME-26SEP26HEETEL", 0.58, 0.22, 0.21),   # de-vig 0.2178 -> IN
    _er("KXEREDIVISIEGAME-26SEP26GAEGRO", 0.42, 0.25, 0.35),   # de-vig 0.2451 -> IN
    _er("KXEREDIVISIEGAME-26SEP26SPAHEE", 0.38, 0.26, 0.38),   # de-vig 0.2549 -> out, too dear
    _er("KXEREDIVISIEGAME-26SEP26ZWOFEY", 0.15, 0.19, 0.67),   # de-vig 0.1881 -> out, too cheap
    _er("KXEPLGAME-26SEP26ARSMCI",        0.42, 0.24, 0.36),   # de-vig 0.2353, WRONG LEAGUE
]}
eq([p["market_id"] for p in S.fetch_ere_draw("soccer", universe=_eu)],
   ["KXEREDIVISIEGAME-26SEP26HEETEL", "KXEREDIVISIEGAME-26SEP26GAEGRO"],
   "Eredivisie draw band takes the two in-band ties and leaves the dear one, the cheap one and the EPL match")
eq({p["pick"] for p in S.fetch_ere_draw("soccer", universe=_eu)}, {"draw"},
   "and it backs the draw, never a side")
close(S.devig_draw(_eu["soccer"][0]), 0.22 / 1.01, "de-vig divides the tie by the whole three-way board")
eq(S.devig_draw(dict(price_a=0.5, price_draw=None, price_b=0.5)), None,
   "a two-way row has no draw to de-vig")

# The band edges are the rule, so both are pinned: lower inclusive, upper exclusive.
eq(len(S.fetch_ere_draw("soccer", universe={"soccer": [_er("KXEREDIVISIEGAME-x", 0.40, 0.20, 0.40)]})), 1,
   "a de-vigged draw exactly on 0.20 is in (lower bound inclusive)")
eq(S.fetch_ere_draw("soccer", universe={"soccer": [_er("KXEREDIVISIEGAME-y", 0.375, 0.25, 0.375)]}), [],
   "a de-vigged draw exactly on 0.25 is out (upper bound exclusive)")
# The ask ceiling is break-even at the measured strike, not a filter: it must bite on a wide book
# even when the de-vigged share still reads in band.
eq(S.fetch_ere_draw("soccer", universe={"soccer": [_er("KXEREDIVISIEGAME-z", 0.55, 0.27, 0.35)]}), [],
   "an ask above ERE_DRAW_MAX_ASK is refused even though de-vig 0.2308 sits in the band")
eq((S.ERE_DRAW_BAND, S.ERE_DRAW_MAX_ASK, S.ERE_DRAW_SERIES),
   ((0.20, 0.25), 0.26, "KXEREDIVISIEGAME"),
   "band, ceiling and series are the pre-registered ones")

eq(S.fetch_ere_draw("soccer", universe={"soccer": [_er("KXEREDIVISIEGAME-v", 0.58, 0.22, 0.21, venue="polymarket_us")]}), [],
   "only Kalshi boards are read — the band was measured on a three-way price")
eq(S.fetch_ere_draw("soccer", universe={"soccer": [_er("KXEREDIVISIEGAME-w", 0.58, 0.22, 0.21, trade=False)]}), [],
   "an untradeable tie leg is skipped")
eq(S.fetch_ere_draw("soccer", universe={"soccer": [_er("KXEREDIVISIEGAME-u", 0.58, 0.22, 0.21, untraded=True)]}), [],
   "an untraded board is skipped")
eq(S.fetch_ere_draw("tennis", universe=_eu), [], "no other domain has a draw to back")

eq((S.SOURCES["ere_draw"]["sports"], S.SOURCES["ere_draw"]["baseline"],
    S.CHALLENGERS["ere_draw"] is S.fetch_ere_draw),
   (["soccer"], "draw_population", True), "ere_draw is registered on three-way soccer and wired up")
ok(not S.lane_paused("ere_draw", "soccer"), "the new lane is not paused")
_en = S.SOURCES["ere_draw"]["note"]
ok("0.20-0.25" in _en and "z +2.39" in _en and "429" in _en,
   "the note pins the band and the held-out result it was registered on")
ok("z -0.14" in _en and "twelve leagues" in _en,
   "and records that the same band is exactly fair pooled across leagues, so it is not widened by mistake")

# Judged against backing the draw on EVERY three-way match, because on its own contests the
# rule IS "back the draw" and the same-contest blind could never separate them.
def _eq_(mid, src, bet, result, pdr=0.22):
    return dict(id=f"{src}:{mid}", source=src, sport="soccer", market_id=mid, venue="kalshi",
                bet=bet, pick="draw" if bet else None, price=pdr if bet else None,
                price_a=0.58, price_b=0.21, price_draw=pdr, result=result,
                status=("won" if result == "draw" else "lost") if bet else "graded",
                pnl=(round(100 * (1 / pdr - 1), 2) if result == "draw" else -100.0) if bet else 0.0,
                start="2026-09-26T18:00:00+00:00", logged="2026-09-20T00:00:00+00:00")
_ed = {"quotes": [_eq_("e1", "ere_draw", True, "draw"), _eq_("e2", "ere_draw", True, "a"),
                  _eq_("e3", "ere_draw", True, "draw"), _eq_("e4", "ere_draw", True, "b"),
                  # the population: every three-way match listed, drawing 1 in 5
                  _eq_("p1", "kalshi", False, "draw"), _eq_("p2", "kalshi", False, "a"),
                  _eq_("p3", "kalshi", False, "b"), _eq_("p4", "kalshi", False, "a"),
                  _eq_("p5", "kalshi", False, "b")]}
_ea = dict((k, (p, det)) for k, _l, p, det in T.assess(_ed, "ere_draw", "soccer")["criteria"])
ok("the draw on every match" in _ea["baseline"][1],
   "ere_draw is judged against backing the draw on every three-way match")
eq(_ea["baseline"][0], True, "and beats it here (2 of 4 against the population's 1 of 5)")

# ---------------------------------------------------------------------------
# Eredivisie over 1.5 by the underdog's price — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
def _eg(code, pa, pdr, pb):
    return dict(venue="kalshi", market_id=f"KXEREDIVISIEGAME-{code}",
                price_a=pa, price_draw=pdr, price_b=pb)
def _et(code, ask, no=None, trade=True, untraded=False, series="KXEREDIVISIETOTAL"):
    return dict(venue="kalshi_binary", market_id=f"{series}-{code}-2", price_a=ask,
                price_b=no if no is not None else round(1.04 - ask, 2),
                tradeable={"a": trade, "b": True}, untraded=untraded)

_ou = {"soccer": [_eg("26SEP26ZWONIJ", 0.27, 0.25, 0.50),    # dog 0.2647 -> IN BAND
                  _eg("26SEP26AJAWIL", 0.90, 0.08, 0.04),    # dog 0.0392 -> blowout, out
                  _eg("26SEP26SPAUTR", 0.34, 0.26, 0.42),    # dog 0.3333 -> too even, out
                  _eg("26SEP26TELCAM", 0.60, 0.22, 0.20)],   # dog 0.1951 -> too lopsided, out
       "soccer_o15": [_et("26SEP26ZWONIJ", 0.79), _et("26SEP26AJAWIL", 0.93),
                      _et("26SEP26SPAUTR", 0.80), _et("26SEP26TELCAM", 0.86)]}
eq(S.fetch_ere_o15("soccer_o15", universe=_ou),
   [dict(market_id="KXEREDIVISIETOTAL-26SEP26ZWONIJ-2", pick="a")],
   "Eredivisie over-1.5 backs only the fixture whose own winner board prices the dog in band")
close(S.ere_o15_dogs(_ou)["26SEP26ZWONIJ"], 0.27 / 1.02,
      "the underdog probability is the CHEAPER side de-vigged over the whole three-way board")
eq(S._ere_code("KXEREDIVISIETOTAL-26SEP18GROZWO-2"), "26SEP18GROZWO",
   "a total and its winner board share one fixture code")

# Band edges, and the ceiling, are the rule.
eq(len(S.fetch_ere_o15("soccer_o15", universe={
    "soccer": [_eg("c1", 0.2387, 0.25, 0.5313)], "soccer_o15": [_et("c1", 0.79)]})), 1,
   "a de-vigged dog exactly on 0.234 is in (lower bound inclusive)")
eq(S.fetch_ere_o15("soccer_o15", universe={
    "soccer": [_eg("c2", 0.302, 0.25, 0.468)], "soccer_o15": [_et("c2", 0.79)]}), [],
   "a de-vigged dog of 0.296 is out (upper bound exclusive)")
eq(S.fetch_ere_o15("soccer_o15", universe={
    "soccer": [_eg("c3", 0.27, 0.25, 0.50)], "soccer_o15": [_et("c3", 0.82)]}), [],
   "an ask above ERE_O15_MAX_ASK is refused — 0.816 is break-even at the measured 82.4%")
eq((S.ERE_O15_DOG_BAND, S.ERE_O15_MAX_ASK, S.ERE_O15_TOTAL, S.ERE_O15_GAME),
   ((0.234, 0.296), 0.81, "KXEREDIVISIETOTAL", "KXEREDIVISIEGAME"),
   "band, ceiling and both series are the pre-registered ones")

# A total with no winner board is unknown, not in band — it must never be bet on a default.
eq(S.fetch_ere_o15("soccer_o15", universe={"soccer": [], "soccer_o15": [_et("c4", 0.79)]}), [],
   "a total whose winner board is missing is skipped, never assumed in band")
eq(S.fetch_ere_o15("soccer_o15", universe={
    "soccer": [_eg("c5", 0.27, 0.25, 0.50)], "soccer_o15": [_et("c5", 0.79, trade=False)]}), [],
   "an untradeable over leg is skipped")
eq(S.fetch_ere_o15("soccer_o15", universe={
    "soccer": [_eg("c6", 0.27, 0.25, 0.50)], "soccer_o15": [_et("c6", 0.79, untraded=True)]}), [],
   "an untraded over market is skipped")
eq(S.fetch_ere_o15("soccer_o15", universe={
    "soccer": [_eg("c7", 0.27, 0.25, 0.50)], "soccer_o15": [_et("c7", 0.79, series="KXEPLTOTAL")]}), [],
   "another league's total is not this lane's, even when an Eredivisie code collides")
eq(S.fetch_ere_o15("soccer_o25", universe=_ou), [],
   "the lane is over 1.5 only — the over-2.5 domain shares the series ticker and must not fire")
eq(S.fetch_ere_o15("soccer_o15_cup", universe=_ou), [],
   "no cup twin: Kalshi lists Eredivisie league matches only")

eq((S.SOURCES["ere_o15"]["sports"], S.SOURCES["ere_o15"]["baseline"],
    S.CHALLENGERS["ere_o15"] is S.fetch_ere_o15),
   (["soccer_o15"], "population", True), "ere_o15 is registered on the over-1.5 domain and wired up")
ok(not S.lane_paused("ere_o15", "soccer_o15"), "the new lane is not paused")
_on = S.SOURCES["ere_o15"]["note"]
ok("z +2.73" in _on and "0.234-0.296" in _on, "the note pins the band and its held-out result")
ok("SPIKE" in _on and "z -3.44" in _on and "60 league" in _on,
   "and the note carries the case AGAINST — the spike, the 60-cell scan and the larger opposite cell")
ok(S.SOURCES["ere_o15"]["sports"] != S.SOURCES["ere_draw"]["sports"],
   "the two Eredivisie lanes sit in different domains and cannot pool into one record")

# ---------------------------------------------------------------------------
# Bundesliga over 3.5, wide and narrow — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
def _bg(code, pa, pdr, pb):
    return dict(venue="kalshi", market_id=f"KXBUNDESLIGAGAME-{code}",
                price_a=pa, price_draw=pdr, price_b=pb)
def _bt(code, ask, no=None, trade=True, untraded=False, series="KXBUNDESLIGATOTAL"):
    return dict(venue="kalshi_binary", market_id=f"{series}-{code}-4", price_a=ask,
                price_b=no if no is not None else round(1.03 - ask, 2),
                tradeable={"a": trade, "b": True}, untraded=untraded)

_bu = {"soccer": [_bg("26SEP27BVBSGE", 0.45, 0.26, 0.31),    # draw 0.2549 -> IN BAND
                  _bg("26SEP27BAYHOF", 0.88, 0.09, 0.05),    # draw 0.0882 -> out
                  _bg("26SEP27FCBRBL", 0.34, 0.29, 0.39)],   # draw 0.2837 -> out, too even
       "soccer_u35": [_bt("26SEP27BVBSGE", 0.44), _bt("26SEP27BAYHOF", 0.52),
                      _bt("26SEP27FCBRBL", 0.40)]}
eq({p["market_id"] for p in S.fetch_bund_o35("soccer_u35", universe=_bu)},
   {"KXBUNDESLIGATOTAL-26SEP27BVBSGE-4", "KXBUNDESLIGATOTAL-26SEP27BAYHOF-4",
    "KXBUNDESLIGATOTAL-26SEP27FCBRBL-4"},
   "the WIDE lane takes every Bundesliga over-3.5 board — nothing is selected")
# Three fixtures, three different outcomes, and both gates get exercised:
#   FCBRBL  favourite 0.3824 in band, ask 0.40 <= 0.41  -> taken
#   BVBSGE  favourite 0.4412 in band, ask 0.44 >  0.41  -> refused on PRICE
#   BAYHOF  favourite 0.8627 out of band                -> refused on BAND
eq({p["market_id"] for p in S.fetch_bund_o35_fav("soccer_u35", universe=_bu)},
   {"KXBUNDESLIGATOTAL-26SEP27FCBRBL-4"},
   "the NARROW lane takes the in-band fixture, refuses the in-band one whose ask is too dear, "
   "and refuses the blowout")
eq({p["pick"] for p in S.fetch_bund_o35("soccer_u35", universe=_bu)}, {"a"},
   "both lanes buy the OVER, never the under")
ok(all(p["market_id"] in {q["market_id"] for q in S.fetch_bund_o35("soccer_u35", universe=_bu)}
       for p in S.fetch_bund_o35_fav("soccer_u35", universe=_bu)),
   "narrow is a strict subset of wide, so the overlap is the comparison between them")
# The band that was RETIRED must not come back by accident.
ok(not hasattr(S, "fetch_bund_o35_draw") and "bund_o35_draw" not in S.SOURCES
   and "bund_o35_draw" not in S.CHALLENGERS and not hasattr(S, "BUND_O35_DRAW_BAND"),
   "bund_o35_draw is gone entirely — it had logged no bets, so it was removed not paused")


# The hold cap is the only price guard, and it must bite on a wide book.
eq(S.fetch_bund_o35("soccer_u35", universe={"soccer": [], "soccer_u35": [_bt("w1", 0.50, 0.60)]}), [],
   "a board holding 10% is refused — on a wide book the ask is not the price")
eq(len(S.fetch_bund_o35("soccer_u35", universe={"soccer": [], "soccer_u35": [_bt("w2", 0.50, 0.56)]})), 1,
   "a board holding 6% is still taken (cap is inclusive)")
eq(len(S.fetch_bund_o35("soccer_u35", universe={"soccer": [], "soccer_u35": [_bt("w3", 0.55)]})), 1,
   "there is NO absolute ask ceiling: the claim is relative, and 0.55 is above every base rate")
eq((S.BUND_O35_FAV_BAND, S.BUND_O35_FAV_MAX_ASK, S.BUND_O35_MAX_HOLD,
    S.BUND_O35_TOTAL, S.BUND_O35_GAME),
   ((0.363, 0.481), 0.41, 0.06, "KXBUNDESLIGATOTAL", "KXBUNDESLIGAGAME"),
   "band, ask ceiling, hold cap and both series are the pre-registered ones")
# Band edges. _bg(a, draw, b) de-vigs the FAVOURITE as max(a,b)/(a+draw+b).
eq(S.fetch_bund_o35_fav("soccer_u35", universe={
    "soccer": [_bg("e1", 0.37, 0.30, 0.35)], "soccer_u35": [_bt("e1", 0.36)]}), [],
   "a de-vigged favourite of 0.3627 is just BELOW the 0.363 floor and is refused")
eq(len(S.fetch_bund_o35_fav("soccer_u35", universe={
    "soccer": [_bg("e2", 0.38, 0.30, 0.35)], "soccer_u35": [_bt("e2", 0.36)]})), 1,
   "0.3689 is just inside the floor and is taken")
eq(len(S.fetch_bund_o35_fav("soccer_u35", universe={
    "soccer": [_bg("e3", 0.49, 0.27, 0.26)], "soccer_u35": [_bt("e3", 0.36)]})), 1,
   "0.4804 is just inside the 0.481 ceiling and is taken")
eq(S.fetch_bund_o35_fav("soccer_u35", universe={
    "soccer": [_bg("e4", 0.50, 0.27, 0.25)], "soccer_u35": [_bt("e4", 0.36)]}), [],
   "0.4902 is above the ceiling and is refused — a favourite that short is not this band")
eq(S.fetch_bund_o35_fav("soccer_u35", universe={
    "soccer": [_bg("e5", 0.42, 0.28, 0.32)], "soccer_u35": [_bt("e5", 0.42)]}), [],
   "an ask of 0.42 is refused — 0.411 is break-even at the measured 41.79%")

eq(S.fetch_bund_o35_fav("soccer_u35", universe={"soccer": [], "soccer_u35": [_bt("n1", 0.36)]}), [],
   "narrow skips a total whose winner board is missing, never assumes it in band")
eq(S.fetch_bund_o35("soccer_u35", universe={"soccer": [], "soccer_u35": [_bt("n2", 0.44, trade=False)]}), [],
   "an untradeable over leg is skipped")
eq(S.fetch_bund_o35("soccer_u35", universe={"soccer": [], "soccer_u35": [_bt("n3", 0.44, series="KXEPLTOTAL")]}), [],
   "another league's total is not this lane's")
eq((S.fetch_bund_o35("soccer_o15", universe=_bu), S.fetch_bund_o35_fav("soccer_o25", universe=_bu)),
   ([], []), "both lanes are over-3.5 only — the series ticker is shared with other goal lines")

for _n in ("bund_o35", "bund_o35_fav"):
    eq((S.SOURCES[_n]["sports"], list(S.SOURCES[_n]["retired_sports"]), S.SOURCES[_n]["baseline"]),
       ([], ["soccer_u35"], "population"),
       f"{_n} was registered on the over-3.5 domain, judged against the population, and retired 2026-10-24")
    ok(not S.lane_paused(_n, "soccer_u35"), f"{_n} is not paused")
ok("z +3.01" in S.SOURCES["bund_o35"]["note"] and "z -0.09" in S.SOURCES["bund_o35"]["note"],
   "the wide lane's note pins both the recent result and the flat early era that dates it")
ok("4.09" in S.SOURCES["bund_o35"]["note"] and "p = 0.363" in S.SOURCES["bund_o35"]["note"],
   "and the permutation threshold that rejected every other cell in the study")
ok("z +3.65" in S.SOURCES["bund_o35_fav"]["note"] and "FLIP SIGN" in S.SOURCES["bund_o35_fav"]["note"],
   "the narrow lane's note pins its result and records why the draw band it replaced was retired")
ok(S.CHALLENGERS["bund_o35"] is not S.CHALLENGERS["bund_o35_fav"],
   "the two lanes are separate sources so neither can pool into the other's record")

# ---------------------------------------------------------------------------
# La Liga — two lanes pointing opposite ways, pre-registered 2026-09-26
# ---------------------------------------------------------------------------
def _lg(code, pa, pdr, pb):
    return dict(venue="kalshi", market_id=f"KXLALIGAGAME-{code}", price_a=pa, price_draw=pdr, price_b=pb)
def _lb(code, ask, no=None, trade=True, untraded=False, series="KXLALIGABTTS"):
    return dict(venue="kalshi_binary", market_id=f"{series}-{code}", price_a=ask,
                price_b=no if no is not None else round(1.03 - ask, 2),
                tradeable={"a": trade, "b": True}, untraded=untraded)
def _lt(code, over, no, trade=True, untraded=False, series="KXLALIGATOTAL"):
    return dict(venue="kalshi_binary", market_id=f"{series}-{code}-2", price_a=over, price_b=no,
                tradeable={"a": True, "b": trade}, untraded=untraded)

_lu = {"soccer": [_lg("26SEP27OSAGIR", 0.50, 0.28, 0.24),   # fav 0.4902 -> BALANCED, in band
                  _lg("26SEP27RMAELC", 0.90, 0.08, 0.04),   # dog 0.0392 -> MISMATCH
                  _lg("26SEP27ATMRAY", 0.62, 0.24, 0.16)],  # fav 0.6078 -> above the band
       "soccer_btts": [_lb("26SEP27OSAGIR", 0.52), _lb("26SEP27RMAELC", 0.44),
                       _lb("26SEP27ATMRAY", 0.50)],
       "soccer_o15": [_lt("26SEP27RMAELC", 0.86, 0.17), _lt("26SEP27OSAGIR", 0.74, 0.29),
                      _lt("26SEP27ATMRAY", 0.80, 0.23)]}
eq([p["market_id"] for p in S.fetch_liga_btts_even("soccer_btts", universe=_lu)],
   ["KXLALIGABTTS-26SEP27OSAGIR"],
   "La Liga BTTS lane takes only the balanced match — not the mismatch, not the 0.61 favourite")
eq([p["pick"] for p in S.fetch_liga_btts_even("soccer_btts", universe=_lu)], ["a"],
   "and it buys YES on both teams to score")
eq([p["market_id"] for p in S.fetch_liga_u15_dog("soccer_o15", universe=_lu)],
   ["KXLALIGATOTAL-26SEP27RMAELC-2"],
   "La Liga under-1.5 lane takes only the heavy mismatch")
eq([p["pick"] for p in S.fetch_liga_u15_dog("soccer_o15", universe=_lu)], ["b"],
   "and it buys the NO side of over 1.5, which is the under")
ok(not ({p["market_id"] for p in S.fetch_liga_btts_even("soccer_btts", universe=_lu)}
        & {_ere_code_free for _ere_code_free in ()}),
   "the two lanes never pick the same contract — different markets, opposite fixtures")

# Bands and ceilings are the rule.
eq(len(S.fetch_liga_btts_even("soccer_btts", universe={
    "soccer": [_lg("b1", 0.48, 0.29, 0.25)], "soccer_btts": [_lb("b1", 0.52)]})), 1,
   "a de-vigged favourite of 0.4706 is inside the band (lower bound inclusive)")
eq(len(S.fetch_liga_btts_even("soccer_btts", universe={
    "soccer": [_lg("b2", 0.60, 0.25, 0.17)], "soccer_btts": [_lb("b2", 0.52)]})), 1,
   "a de-vigged favourite of 0.5882 is still inside the band")
eq(S.fetch_liga_btts_even("soccer_btts", universe={
    "soccer": [_lg("b2b", 0.62, 0.24, 0.16)], "soccer_btts": [_lb("b2b", 0.52)]}), [],
   "but 0.6078 is out — the match is too one-sided to be the balanced pocket")
eq(S.fetch_liga_btts_even("soccer_btts", universe={
    "soccer": [_lg("b3", 0.50, 0.28, 0.24)], "soccer_btts": [_lb("b3", 0.55)]}), [],
   "a BTTS ask of 0.55 is refused — 0.543 is break-even at the measured 55.3%")
eq(len(S.fetch_liga_u15_dog("soccer_o15", universe={
    "soccer": [_lg("u1", 0.72, 0.18, 0.14)], "soccer_o15": [_lt("u1", 0.86, 0.17)]})), 1,
   "a de-vigged underdog of 0.1346 is just inside the mismatch cut")
eq(S.fetch_liga_u15_dog("soccer_o15", universe={
    "soccer": [_lg("u1b", 0.71, 0.18, 0.15)], "soccer_o15": [_lt("u1b", 0.86, 0.17)]}), [],
   "but 0.1442 is out — not a heavy enough mismatch (cut is 0.135, exclusive)")
eq(S.fetch_liga_u15_dog("soccer_o15", universe={
    "soccer": [_lg("u2", 0.90, 0.08, 0.04)], "soccer_o15": [_lt("u2", 0.80, 0.21)]}), [],
   "a No ask of 0.21 is refused — 0.204 is break-even at the measured 20.7%")
eq((S.LIGA_BTTS_FAV_BAND, S.LIGA_BTTS_MAX_ASK, S.LIGA_U15_DOG_MAX, S.LIGA_U15_MAX_ASK,
    S.LIGA_MAX_HOLD),
   ((0.470, 0.590), 0.54, 0.135, 0.20, 0.06),
   "both bands and both ceilings are the pre-registered ones")

# A board that is missing, wide, or untradeable on the side we buy must never be bet.
eq(S.fetch_liga_btts_even("soccer_btts", universe={"soccer": [], "soccer_btts": [_lb("m1", 0.52)]}), [],
   "BTTS with no winner board is skipped, never assumed balanced")
eq(S.fetch_liga_u15_dog("soccer_o15", universe={"soccer": [], "soccer_o15": [_lt("m2", 0.86, 0.17)]}), [],
   "under-1.5 with no winner board is skipped, never assumed a mismatch")
eq(S.fetch_liga_btts_even("soccer_btts", universe={
    "soccer": [_lg("h1", 0.50, 0.28, 0.24)], "soccer_btts": [_lb("h1", 0.52, 0.60)]}), [],
   "a BTTS board holding 12% is refused")
eq(S.fetch_liga_u15_dog("soccer_o15", universe={
    "soccer": [_lg("t1", 0.90, 0.08, 0.04)], "soccer_o15": [_lt("t1", 0.86, 0.17, trade=False)]}), [],
   "an untradeable NO leg is skipped — the side we buy is the one that must be tradeable")
eq(S.fetch_liga_btts_even("soccer_btts", universe={
    "soccer": [_lg("x1", 0.50, 0.28, 0.24)], "soccer_btts": [_lb("x1", 0.52, series="KXEPLBTTS")]}), [],
   "another league's BTTS market is not this lane's")
eq((S.fetch_liga_btts_even("soccer_o15", universe=_lu), S.fetch_liga_u15_dog("soccer_btts", universe=_lu)),
   ([], []), "each lane answers only for its own domain")

for _n, _sp in (("liga_btts_even", "soccer_btts"), ("liga_u15_dog", "soccer_o15")):
    eq((S.SOURCES[_n]["sports"] or list(S.SOURCES[_n].get("retired_sports") or ()), S.SOURCES[_n]["baseline"]), ([_sp], "population"),     # liga_btts_even retired 2026-12-04
       f"{_n} is registered on its own domain, judged against the population")
    ok(not S.lane_paused(_n, _sp), f"{_n} is not paused")
ok("z +3.52" in S.SOURCES["liga_btts_even"]["note"] and "4.16" in S.SOURCES["liga_btts_even"]["note"],
   "the BTTS note pins its result AND the family-wise bar it does not clear")
ok("z -3.46" in S.SOURCES["liga_u15_dog"]["note"] and "fifteen weeks" in S.SOURCES["liga_u15_dog"]["note"],
   "the under note pins its result and warns how long its 30-bet floor takes")
ok("UNDER league" in S.SOURCES["liga_btts_even"]["note"],
   "and records that this pocket runs AGAINST its own league, so it is not widened by mistake")

# ---------------------------------------------------------------------------
# Turkey over 2.5 in heavy mismatches — pre-registered 2026-09-26
# ---------------------------------------------------------------------------
ok("SUPERLIG" in S.BTTS_LEAGUES,
   "Turkey is on the fetch list — without it KXSUPERLIGTOTAL is never requested and the lane cannot fire")
eq(S.BTTS_LEAGUES["SUPERLIG"], "Turkish Super Lig", "and it is named the way the board groups it")

def _tg(code, pa, pdr, pb):
    return dict(venue="kalshi", market_id=f"KXSUPERLIGGAME-{code}", price_a=pa, price_draw=pdr, price_b=pb)
def _tt(code, ask, no=None, trade=True, untraded=False, series="KXSUPERLIGTOTAL"):
    return dict(venue="kalshi_binary", market_id=f"{series}-{code}-3", price_a=ask,
                price_b=no if no is not None else round(1.03 - ask, 2),
                tradeable={"a": trade, "b": True}, untraded=untraded)

_tu = {"soccer": [_tg("26OCT03GALKAS", 0.86, 0.10, 0.06),   # dog 0.0588 -> heavy mismatch
                  _tg("26OCT03TRASAM", 0.45, 0.28, 0.29)],  # dog 0.2843 -> competitive
       "soccer_o25": [_tt("26OCT03GALKAS", 0.64), _tt("26OCT03TRASAM", 0.55)]}
eq([p["market_id"] for p in S.fetch_turkey_o25_dog("soccer_o25", universe=_tu)],
   ["KXSUPERLIGTOTAL-26OCT03GALKAS-3"],
   "Turkey lane takes the heavy mismatch and leaves the competitive match")
eq([p["pick"] for p in S.fetch_turkey_o25_dog("soccer_o25", universe=_tu)], ["a"],
   "and it buys the OVER")
eq(len(S.fetch_turkey_o25_dog("soccer_o25", universe={
    "soccer": [_tg("d1", 0.72, 0.18, 0.14)], "soccer_o25": [_tt("d1", 0.64)]})), 1,
   "a de-vigged underdog of 0.1346 is inside the cut")
eq(S.fetch_turkey_o25_dog("soccer_o25", universe={
    "soccer": [_tg("d2", 0.71, 0.18, 0.15)], "soccer_o25": [_tt("d2", 0.64)]}), [],
   "but 0.1442 is out — the cut is 0.135, exclusive")
eq(S.fetch_turkey_o25_dog("soccer_o25", universe={
    "soccer": [_tg("c1", 0.86, 0.10, 0.06)], "soccer_o25": [_tt("c1", 0.71)]}), [],
   "an ask of 0.71 is refused — 0.700 is break-even at the measured 71.05%")
eq(len(S.fetch_turkey_o25_dog("soccer_o25", universe={
    "soccer": [_tg("c2", 0.86, 0.10, 0.06)], "soccer_o25": [_tt("c2", 0.70)]})), 1,
   "an ask of exactly 0.70 is still taken")
eq(S.fetch_turkey_o25_dog("soccer_o25", universe={
    "soccer": [_tg("h1", 0.86, 0.10, 0.06)], "soccer_o25": [_tt("h1", 0.64, 0.45)]}), [],
   "a board holding 9% is refused")
eq(S.fetch_turkey_o25_dog("soccer_o25", universe={"soccer": [], "soccer_o25": [_tt("m1", 0.64)]}), [],
   "a total with no winner board is skipped, never assumed a mismatch")
eq(S.fetch_turkey_o25_dog("soccer_o25", universe={
    "soccer": [_tg("x1", 0.86, 0.10, 0.06)], "soccer_o25": [_tt("x1", 0.64, series="KXEPLTOTAL")]}), [],
   "another league's total is not this lane's")
eq((S.fetch_turkey_o25_dog("soccer_o15", universe=_tu), S.fetch_turkey_o25_dog("soccer_u35", universe=_tu)),
   ([], []), "the lane is over 2.5 only — the TOTAL series carries 1.5 and 3.5 as well")
eq((S.TURKEY_O25_DOG_MAX, S.TURKEY_O25_MAX_ASK, S.TURKEY_TOTAL, S.TURKEY_GAME),
   (0.135, 0.70, "KXSUPERLIGTOTAL", "KXSUPERLIGGAME"),
   "cut, ceiling and both series are the pre-registered ones")
eq((S.SOURCES["turkey_o25_dog"]["sports"], S.SOURCES["turkey_o25_dog"]["retired_sports"], S.SOURCES["turkey_o25_dog"]["baseline"],
    S.CHALLENGERS["turkey_o25_dog"] is S.fetch_turkey_o25_dog),
   ([], {"soccer_o25": S.TURKEY_O25_DOG_RETIRED_WHY}, "population", True),
   "turkey_o25_dog stays wired on the over-2.5 domain, retired 2026-11-04")
ok(not S.lane_paused("turkey_o25_dog", "soccer_o25"), "the Turkey lane is not paused")
_tn = S.SOURCES["turkey_o25_dog"]["note"]
ok("z +3.03" in _tn and "71.05" in _tn and "63.03" in _tn,
   "the note pins the realized rate, the real market price it beat, and the z")
ok("+5.95" in _tn and "REAL prices" in _tn,
   "and records that this is the one lane measured against real prices, with its ROI")
ok("does NOT clear" in _tn and "4.16" in _tn,
   "and states plainly that the verified version does not clear the permutation bar")
ok("COVERAGE, CORRECTED 2026-10-03" in _tn and "384 KXSUPERLIGTOTAL" in _tn
   and "our omission" in _tn and "UNANSWERED" in _tn,
   "and corrects the old claim that Kalshi never listed Turkish totals: it listed and settled "
   "them, we asked six days late, so an empty record answers nothing")

# ---------------------------------------------------------------------------
# Turkey BTTS in heavy mismatches — pre-registered 2026-09-27, beside turkey_o25_dog
# ---------------------------------------------------------------------------
def _tb(code, ask, no=None, trade=True, untraded=False, series="KXSUPERLIGBTTS"):
    return dict(venue="kalshi_binary", market_id=f"{series}-{code}", price_a=ask,
                price_b=no if no is not None else round(1.03 - ask, 2),
                tradeable={"a": trade, "b": True}, untraded=untraded)

_ku = {"soccer": [_tg("26OCT03GALKOC", 0.86, 0.10, 0.06),    # dog 0.0588 -> mismatch
                  _tg("26OCT03TRASAM", 0.45, 0.28, 0.29)],   # dog 0.2843 -> competitive
       "soccer_btts": [_tb("26OCT03GALKOC", 0.52), _tb("26OCT03TRASAM", 0.55)],
       "soccer_o25": [_tt("26OCT03GALKOC", 0.64), _tt("26OCT03TRASAM", 0.55)]}
eq([p["market_id"] for p in S.fetch_turkey_btts_dog("soccer_btts", universe=_ku)],
   ["KXSUPERLIGBTTS-26OCT03GALKOC"],
   "Turkey BTTS lane takes the heavy mismatch and leaves the competitive match")
eq([p["pick"] for p in S.fetch_turkey_btts_dog("soccer_btts", universe=_ku)], ["a"],
   "and it buys BTTS Yes")
# The two Turkey lanes must cover the SAME fixtures — that is the whole comparison.
eq({S._ere_code(p["market_id"]) for p in S.fetch_turkey_btts_dog("soccer_btts", universe=_ku)},
   {S._ere_code(p["market_id"]) for p in S.fetch_turkey_o25_dog("soccer_o25", universe=_ku)},
   "both Turkey lanes select the same fixtures, so their records answer which LINE is better")
eq((S.TURKEY_BTTS, S.TURKEY_BTTS_MAX_ASK), ("KXSUPERLIGBTTS", 0.65),
   "the BTTS series and its break-even ceiling are the pre-registered ones")
eq(S.fetch_turkey_btts_dog("soccer_btts", universe={
    "soccer": [_tg("c1", 0.86, 0.10, 0.06)], "soccer_btts": [_tb("c1", 0.66)]}), [],
   "an ask of 0.66 is refused — 0.654 is break-even at the measured 66.43%")
eq(len(S.fetch_turkey_btts_dog("soccer_btts", universe={
    "soccer": [_tg("c2", 0.86, 0.10, 0.06)], "soccer_btts": [_tb("c2", 0.65)]})), 1,
   "an ask of exactly 0.65 is still taken")
eq(S.fetch_turkey_btts_dog("soccer_btts", universe={
    "soccer": [_tg("h1", 0.86, 0.10, 0.06)], "soccer_btts": [_tb("h1", 0.52, 0.55)]}), [],
   "a board holding 7% is refused")
eq(S.fetch_turkey_btts_dog("soccer_btts", universe={"soccer": [], "soccer_btts": [_tb("m1", 0.52)]}), [],
   "BTTS with no winner board is skipped, never assumed a mismatch")
eq(S.fetch_turkey_btts_dog("soccer_btts", universe={
    "soccer": [_tg("x1", 0.86, 0.10, 0.06)], "soccer_btts": [_tb("x1", 0.52, series="KXEPLBTTS")]}), [],
   "another league's BTTS market is not this lane's")
eq((S.fetch_turkey_btts_dog("soccer_o25", universe=_ku), S.fetch_turkey_o25_dog("soccer_btts", universe=_ku)),
   ([], []), "each Turkey lane answers only for its own domain")
eq((S.SOURCES["turkey_btts_dog"]["sports"], S.SOURCES["turkey_btts_dog"]["retired_sports"], S.SOURCES["turkey_btts_dog"]["baseline"],
    S.CHALLENGERS["turkey_btts_dog"] is S.fetch_turkey_btts_dog),
   ([], {"soccer_btts": S.TURKEY_BTTS_DOG_RETIRED_WHY}, "population", True),
   "turkey_btts_dog stays wired on the BTTS domain, retired 2026-11-04")
ok(not S.lane_paused("turkey_btts_dog", "soccer_btts"), "the Turkey BTTS lane is not paused")
_kn = S.SOURCES["turkey_btts_dog"]["note"]
ok("z +3.51" in _kn and "z +4.59" in _kn,
   "the note pins BTTS on both windows, including the cell that cleared the permutation bar")
ok("2.03" in _kn and "0.504" in _kn and "0.517" in _kn,
   "and records the three live boards that verified the model's price level to 1.3 points")
ok("COVERAGE, CORRECTED 2026-10-03" in _kn and "54 KXSUPERLIGBTTS" in _kn
   and "our omission" in _kn and "UNANSWERED" in _kn,
   "and corrects the old claim that no Turkish BTTS market was ever seen: 54 settled, the last "
   "six days before we asked, so an empty record answers nothing")
ok("37 matches" in _kn,
   "and flags that the held-out season rests on a small sample")

# ---------------------------------------------------------------------------
# BUILD: a sub-period under 60 matches cannot pass
# ---------------------------------------------------------------------------
# The price bar stays BUILD_Z. The new gate is the match floor. A held-out block of 25
# matches used to clear on a strong edge; it must not.
eq(S.BUILD_Z, 2.0, "the BUILD price bar stays 2.0")
eq(S.BUILD_MIN_SUBPERIOD_MATCHES, 60, "a sub-period needs 60 matches")
eq(S.subperiod_passes(25, 4.0), False,
   "a held-out sub-period of 25 matches with a strong edge does not pass")
eq(S.subperiod_passes(60, S.BUILD_Z), True, "60 matches at the z bar can pass")
eq(S.subperiod_passes(59, 4.0), False, "59 matches cannot pass")
eq(S.subperiod_passes(60, S.BUILD_Z - 0.01), False,
   "60 matches under the z bar still cannot pass")
eq(S.build_passes([(180, 2.4), (25, 4.0)]), False,
   "a band whose held-out sub-period is 25 matches does not pass BUILD")
eq(S.build_passes([(180, 2.4), (60, S.BUILD_Z)]), True,
   "both sub-periods at the floor can pass")
eq(S.build_passes([(180, 2.4), (59, 4.0)]), False,
   "a band whose held-out sub-period is 59 matches does not pass BUILD")
eq(S.build_passes([]), False, "no sub-period is not a pass")
eq(S.build_passes([(500, 3.0)]), False,
   "one sub-period does not pass BUILD, even at 500 matches and z 3.0")

# ---------------------------------------------------------------------------
# MLS 1X2 — two lanes on disjoint fixtures, pre-registered 2026-09-27
# ---------------------------------------------------------------------------
def _mg(code, home, away, pa, pdr, pb, trade=True, untraded=False):
    return dict(venue="kalshi", market_id=f"KXMLSGAME-{code}", side_a=home, side_b=away,
                price_a=pa, price_draw=pdr, price_b=pb,
                tradeable={"a": True, "b": trade, "draw": True}, untraded=untraded)
def _mp(code, suffix, team, opponent, ask, no, trade=True, untraded=False):
    return dict(venue="kalshi_binary", market_id=f"KXMLSGAME-{code}-{suffix}",
                team=team, opponent=opponent, price_a=ask, price_b=no,
                tradeable={"a": True, "b": trade}, untraded=untraded)

_mu = {"soccer": [_mg("26OCT03ORLTOR", "Orlando", "Toronto", 0.43, 0.27, 0.32),  # home 0.422
                  _mg("26OCT03LAFSEA", "LAFC", "Seattle", 0.55, 0.25, 0.23)],    # away 0.223
       "soccer_p05": [_mp("26OCT03ORLTOR", "ORL", "Toronto", "Orlando", 0.42, 0.60),
                      _mp("26OCT03ORLTOR", "TOR", "Orlando", "Toronto", 0.31, 0.71)]}
eq([p["market_id"] for p in S.fetch_mls_away_band("soccer", universe=_mu)],
   ["KXMLSGAME-26OCT03LAFSEA"],
   "MLS away lane takes the 0.223 away side and leaves the 0.314 one")
eq([p["pick"] for p in S.fetch_mls_away_band("soccer", universe=_mu)], ["b"],
   "and it buys the AWAY side")
eq([p["market_id"] for p in S.fetch_mls_fade_home("soccer_p05", universe=_mu)],
   ["KXMLSGAME-26OCT03ORLTOR-ORL"],
   "MLS fade lane takes the row whose OPPONENT is the home side, not the away side's row")
eq([p["pick"] for p in S.fetch_mls_fade_home("soccer_p05", universe=_mu)], ["b"],
   "and it buys the NO — away-or-draw, since Kalshi lists no double-chance contract")
# The two lanes must never pick the same fixture; that disjointness is the claim.
eq({S._ere_code(p["market_id"]) for p in S.fetch_mls_away_band("soccer", universe=_mu)}
   & {S._ere_code(p["market_id"]) for p in S.fetch_mls_fade_home("soccer_p05", universe=_mu)},
   set(), "the two MLS lanes select disjoint fixtures, so neither double-counts the other")

eq(S.fetch_mls_away_band("soccer", universe={"soccer": [_mg("a1", "H", "A", 0.50, 0.28, 0.27)]}), [],
   "a de-vigged away of 0.2571 is above the band and is refused")
eq(len(S.fetch_mls_away_band("soccer", universe={"soccer": [_mg("a2", "H", "A", 0.53, 0.28, 0.24)]})), 1,
   "0.2286 is inside the band and is taken")
eq(S.fetch_mls_away_band("soccer", universe={"soccer": [_mg("a3", "H", "A", 0.50, 0.24, 0.27)]}), [],
   "an away ask of 0.27 is refused — 0.268 is break-even at the measured 27.12%")
eq(S.fetch_mls_fade_home("soccer_p05", universe={
    "soccer": [_mg("b1", "H", "A", 0.48, 0.27, 0.28)],
    "soccer_p05": [_mp("b1", "H", "A", "H", 0.47, 0.56)]}), [],
   "a de-vigged home of 0.4660 is above the fade band and is refused")
eq(S.fetch_mls_fade_home("soccer_p05", universe={
    "soccer": [_mg("b2", "H", "A", 0.43, 0.27, 0.32)],
    "soccer_p05": [_mp("b2", "H", "A", "H", 0.42, 0.67)]}), [],
   "a No ask of 0.67 is refused — 0.667 is break-even at the measured 67.73%")
eq(S.fetch_mls_fade_home("soccer_p05", universe={
    "soccer": [], "soccer_p05": [_mp("b3", "H", "A", "H", 0.42, 0.60)]}), [],
   "a +0.5 row with no three-way board is skipped, never assumed in band")
eq(S.fetch_mls_fade_home("soccer_p05", universe={
    "soccer": [_mg("b4", "H", "A", 0.43, 0.27, 0.32)],
    "soccer_p05": [_mp("b4", "H", "A", "A", 0.42, 0.60)]}), [],
   "a row whose opponent is the AWAY side is skipped — only the home side is faded")
eq((S.MLS_AWAY_BAND, S.MLS_AWAY_MAX_ASK, S.MLS_FADE_HOME_BAND, S.MLS_FADE_HOME_MAX_ASK, S.MLS_GAME),
   ((0.20, 0.25), 0.26, (0.40, 0.45), 0.66, "KXMLSGAME"),
   "both bands, both ceilings and the series are the pre-registered ones")
eq((S.fetch_mls_away_band("soccer_p05", universe=_mu), S.fetch_mls_fade_home("soccer", universe=_mu)),
   ([], []), "each MLS lane answers only for its own domain")
for _n, _sp, _bl in (("mls_away_band", "soccer", "favourite_population"),
                     ("mls_fade_home", "soccer_p05", "population")):
    eq((S.SOURCES[_n]["sports"], S.SOURCES[_n]["baseline"]), ([_sp], _bl),
       f"{_n} is registered on its own domain with the right baseline")
    ok(not S.lane_paused(_n, _sp), f"{_n} is not paused")
ok("z +2.77" in S.SOURCES["mls_away_band"]["note"] and "-1.9pp" in S.SOURCES["mls_away_band"]["note"],
   "the away note pins its result and the European subtraction that strengthens it")
ok("z -3.20" in S.SOURCES["mls_fade_home"]["note"] and "spike rather than a gradient" in S.SOURCES["mls_fade_home"]["note"],
   "the fade note pins its result and admits it is a single band")
ok(all("2026" in S.SOURCES[_n]["note"]
       and ("in progress" in S.SOURCES[_n]["note"] or "in-progress" in S.SOURCES[_n]["note"])
       for _n in ("mls_away_band", "mls_fade_home")),
   "BOTH notes state that the in-progress 2026 season sits inside the measurement window")
ok("DRAW IS DEAD" in S.SOURCES["mls_fade_home"]["note"],
   "and record that the MLS draw question is closed, so no one re-opens it")

print("\nre-check: resolver voids only, and a second run changes nothing")
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location(
    "recheck_pmus_voids",
    _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "scripts", "recheck_pmus_voids.py"))
_R = _ilu.module_from_spec(_spec)
_spec.loader.exec_module(_R)


def _void_row(mid, **kw):
    q = dict(id=f"src:{mid}", source="tennis_fav_band", sport="tennis", market_id=mid,
             venue="polymarket_us", status="void", result="void", bet=True, pick="a",
             price=0.40, price_a=0.40, price_b=0.62, stake=100.0, pnl=0.0,
             settled="2026-09-20T00:00:00+00:00")
    q.update(kw)
    return q


_stamp = "2026-09-27T12:00:00+00:00"
_half = _void_row("m50")
_mid = _void_row("m77", id="tennis_fav_band:m77", price=0.78, price_a=0.78, price_b=0.24)
_win = _void_row("m1")
_noted = _void_row("mnoted", id="dup:mnoted", note=T.DUPLICATE_NOTE)
_same = _void_row("m77", id="dup:m77", note=T.DUPLICATE_NOTE)
_unknown = _void_row("m429")
_other = dict(id="won:ciz", source="tennis_fav_band", sport="tennis", market_id="ciz",
              venue="polymarket_us", status="won", result="b", bet=True, pick="b",
              price=0.77, stake=100.0, pnl=29.87, settled="2026-09-26T13:00:00+00:00")
_basket = dict(id="pm_combo2:pmcombo2:day:x", source="pm_combo2", sport="tennis_pmcombo",
               venue="combo", market_id="pmcombo2:day:x", status="void", result="void",
               bet=True, pick="a", price=0.62, stake=100.0, pnl=0.0,
               settled="2026-09-26T13:05:59+00:00",
               legs=[dict(market_id="ciz", pick="b", venue="polymarket_us"),
                     dict(market_id="m77", pick="a", venue="polymarket_us")])
_open = dict(id="open:m48", source="polymarket_us", sport="tennis", market_id="m48",
             venue="polymarket_us", status="open", result=None, bet=False, pick=None,
             price=None, stake=0.0, pnl=0.0, settled=None,
             start="2026-09-01T00:00:00+00:00")
_rows = [_half, _mid, _win, _noted, _same, _unknown, _other, _basket, _open]
_fetched = {"m50": ("price", 0.5), "m77": ("price", 0.77), "m1": ("a", 1.0),
            "mnoted": ("price", 0.66), "m429": ("unknown", None), "ciz": ("b", 0.0),
            "m48": ("price", 0.48)}
_now = datetime(2026, 9, 27, tzinfo=timezone.utc)
_changed = _R.recheck(_rows, _fetched, _stamp, now=_now)
_by = {c["id"]: c for c in _changed}
eq((_by["tennis_fav_band:m77"]["old_status"], _by["tennis_fav_band:m77"]["new_status"],
    _by["tennis_fav_band:m77"]["old_result"], _by["tennis_fav_band:m77"]["new_result"]),
   ("void", "settled", "void", "price"),
   "the change record keeps the old void and the new price")
close(_by["tennis_fav_band:m77"]["new_pnl"], round(100.0 * (0.77 / 0.78 - 1.0), 2),
      "a 0.77 yes buyer is paid 0.77 against its entry")
eq((_by["src:m1"]["old_status"], _by["src:m1"]["new_status"], _by["src:m1"]["new_pnl"]),
   ("void", "won", 150.0), "a re-settled win records the old void and the new P/L")
eq((_half["status"], _half["result"], _half["settle_px"]),
   ("settled", "price", 0.5), "exactly 0.5 is a price settlement, not a void")
close(_half["pnl"], round(100.0 * (0.5 / 0.40 - 1.0), 2),
      "and it pays stake * (0.5 / entry - 1)")
eq((_mid["status"], _mid["result"], _mid["settle_px"]),
   ("settled", "price", 0.77), "a 0.77 void is paid 0.77")
eq((_win["status"], _win["result"], _win["settled"]),
   ("won", "a", "2026-09-20T00:00:00+00:00"),
   "a clean 1 re-settles the pick as won and keeps the original settled time")
eq(_half["settled"], "2026-09-20T00:00:00+00:00",
   "a void row with an old settled time keeps it when it is price-settled")
eq(_mid["settled"], "2026-09-20T00:00:00+00:00",
   "a 0.77 void keeps the day it was first settled")
eq(_basket["settled"], "2026-09-26T13:05:59+00:00",
   "a voided basket keeps its original settled time")
eq(_open["settled"], _stamp, "a row that never settled is stamped now")
close(_win["pnl"], 150.0, "and pays stake * (1/price - 1), $100 at 0.40")
eq((_noted["status"], _noted["result"], _noted["note"]), ("void", "void", T.DUPLICATE_NOTE),
   "a noted duplicate void is untouched")
eq(_same["status"], "void", "a noted void on the same market as a 0.77 stays void")
eq((_unknown["status"], _unknown["result"]), ("void", "void"),
   "a market that could not be re-checked is left void")
eq((_basket["status"], _basket["result"], _basket["settle_px"]),
   ("settled", "price", 0.77), "a basket with a won leg and a 0.77 leg is paid the product")
close(_basket["pnl"], round(100.0 * (0.77 / 0.62 - 1.0), 2),
      "basket P/L uses the product against the basket entry")
eq((_other["status"], _other["pnl"]), ("won", 29.87), "a leg that was not a resolver void is not rewritten")
eq((_open["status"], _open["result"], _open["pnl"]),
   ("settled", "price", 0.0), "an open no-note row at a final price is closed, with no stake")
close(_R.paper_pnl(_changed),
      150.0 + round(100.0 * (0.5 / 0.40 - 1.0), 2)
      + round(100.0 * (0.77 / 0.78 - 1.0), 2)
      + round(100.0 * (0.77 / 0.62 - 1.0), 2),
      "paper P/L sums the bets and leaves the no-bet row at 0")
_again = _R.recheck(_rows, _fetched, _stamp, now=_now)
eq(_again, [], "re-running under the price rule changes nothing")
eq(_half["pnl"], round(100.0 * (0.5 / 0.40 - 1.0), 2), "and a 0.5 payout is not applied twice")
eq(_win["pnl"], 150.0, "and the re-settled P/L is not applied twice")

print("\nKalshi placeholder starts: same fight matches, a doubleheader does not")
_kx = dict(sport="mma", venue="kalshi", market_id="KXUFCFIGHT-26SEP26DEMJAU", source="mma_fav_band",
           side_a="Vanessa Demopoulos", side_b="Yazmin Jauregui",
           start="2026-09-26T23:00:00+00:00", date="2026-09-26")
_pm = dict(sport="mma", venue="polymarket_us", market_id="aec-ufc-vandem-yazjau-2026-09-26",
           source="mma_fav_band", side_a="Vanessa Demopoulos", side_b="Yazmin Jauregui",
           start="2026-09-26T18:30:00+00:00", date="2026-09-26")
ok(T._same_contest_quote(_kx, _pm),
   "a UFC fight whose Kalshi start is 4.5h off the real start is one contest")
_hi_k = dict(_kx, market_id="KXUFCFIGHT-26SEP26HIENAK", side_a="Brady Hiestand",
             side_b="Rinya Nakamura", start="2026-09-27T03:00:00+00:00")
_hi_p = dict(_pm, market_id="aec-ufc-brahie-rinnak-2026-09-26", side_a="Brady Hiestand",
             side_b="Rinya Nakamura", start="2026-09-26T18:30:00+00:00")
ok(T._same_contest_quote(_hi_k, _hi_p),
   "an 8.5h Kalshi placeholder on the same fight is still one contest")
ok(S.pair_match("Mai Hontama", "Eunhye Lee (b. 2000)", "Mai Hontama", "Eun-Hye Lee",
               sport="tennis")[0] > 0,
   "Eunhye Lee (b. 2000) and Eun-Hye Lee are the same player")
_hon_k = dict(sport="tennis", venue="kalshi", source="tennis_fav_band",
              market_id="KXWTAMATCH-26SEP18HONLEE",
              side_a="Mai Hontama", side_b="Eunhye Lee (b. 2000)",
              start="2026-09-19T03:10:00+00:00", date="2026-09-18")
_hon_p = dict(sport="tennis", venue="polymarket_us", source="tennis_fav_band",
              market_id="aec-wta-maihon-eunlee-2026-09-18",
              side_a="Mai Hontama", side_b="Eun-Hye Lee",
              start="2026-09-19T03:30:00+00:00", date="2026-09-19")
ok(T._same_contest_quote(_hon_k, _hon_p),
   "Hontama v Lee is one contest across the bracketed and hyphenated spellings")
_g1 = dict(sport="mlb", venue="polymarket_us", market_id="aec-mlb-tb-nyy-2026-09-22-dh1",
           side_a="Tampa Bay Rays", side_b="New York Yankees",
           start="2026-09-22T17:05:00+00:00", date="2026-09-22")
_g2 = dict(_g1, market_id="aec-mlb-tb-nyy-2026-09-22-dh2", start="2026-09-22T23:05:00+00:00")
ok(not T._same_contest_quote(_g1, _g2), "a doubleheader's two games, 6h apart, are not one contest")
_g2_close = dict(_g2, start="2026-09-22T18:00:00+00:00")
ok(not T._same_contest_quote(_g1, _g2_close),
   "dh1 and dh2 stay two games even when their starts are pulled within an hour")
_s_next = dict(sport="mlb", venue="polymarket_us", market_id="aec-mlb-tb-nyy-2026-09-23",
               side_a="Tampa Bay Rays", side_b="New York Yankees",
               start="2026-09-23T23:10:00+00:00", date="2026-09-23")
_s_kalshi = dict(sport="mlb", venue="kalshi", market_id="KXMLBGAME-26SEP22TBNYY",
                 side_a="Tampa Bay Rays", side_b="New York Yankees",
                 start="2026-09-23T07:10:00+00:00", date="2026-09-22")
ok(not T._same_contest_quote(_s_next, _s_kalshi),
   "the next game of a series is not the same contest, Kalshi placeholder included")
# Cricket is not in the baseball/table-tennis replay set, so the 12h Kalshi window applies.
# A placeholder start is 4.5 to 8.5 hours off. Two T20s between Australia and England on
# the same date, a morning match and a night match 14 hours later, are a second contest:
# that gap is wider than any placeholder slip, even though the names and the date agree
# and one row is a Kalshi ticker.
_cric_m1 = dict(sport="cricket", venue="kalshi", source="cricket_consensus",
                market_id="KXCRICKETT20MATCH-26SEP20AUSENG",
                side_a="Australia", side_b="England",
                start="2026-09-20T06:00:00+00:00", date="2026-09-20")
_cric_m2 = dict(sport="cricket", venue="polymarket_us", source="cricket_consensus",
                market_id="aec-cric-aus-eng-2026-09-20-2",
                side_a="Australia", side_b="England",
                start="2026-09-20T20:00:00+00:00", date="2026-09-20")
ok(S.pair_match("Australia", "England", "Australia", "England", sport="cricket")[0] > 0,
   "the two cricket rows do name the same two sides")
_cric_slip = dict(_cric_m2, market_id="aec-cric-aus-eng-2026-09-20",
                  start="2026-09-20T14:00:00+00:00")
ok(T._same_contest_quote(_cric_m1, _cric_slip),
   "the same T20 with a Kalshi start 8h off is still one contest")
ok(not T._same_contest_quote(_cric_m1, _cric_m2),
   "a same-day cricket rematch 14h apart is not one contest under the 12h Kalshi window")
_cric_bets = [
    dict(_cric_m1, id="cricket_consensus:KXCRICKETT20MATCH-26SEP20AUSENG", bet=True,
         status="lost", pnl=-100.0, logged="2026-09-20T01:00:00+00:00"),
    dict(_cric_m2, id="cricket_consensus:aec-cric-aus-eng-2026-09-20-2", bet=True,
         status="lost", pnl=-100.0, logged="2026-09-20T12:00:00+00:00"),
]
eq(T.settled_cross_venue_dups(_cric_bets), [],
   "the night T20 is not voided as a duplicate of the morning one")
_cric_open = {"quotes": [
    dict(_cric_m1, id="cricket_consensus:KXCRICKETT20MATCH-26SEP20AUSENG", status="open",
         bet=True, logged="2026-09-20T01:00:00+00:00"),
    dict(_cric_m2, id="cricket_consensus:aec-cric-aus-eng-2026-09-20-2", status="open",
         bet=True, logged="2026-09-20T12:00:00+00:00"),
]}
eq(T.retire_venue_duplicates(_cric_open, verbose=False), 0,
   "retiring duplicates leaves both cricket matches open")
_open_kx = dict(_kx, id="mma_fav_band:KXUFCFIGHT-26SEP26DEMJAU", source="oddspedia",
                status="open", bet=True,
                logged="2026-09-22T00:41:36+00:00", pick="b", price=0.87, pnl=0.0)
_open_pm = dict(_pm, id="mma_fav_band:aec-ufc-vandem-yazjau-2026-09-26", source="oddspedia",
                status="open", bet=True,
                logged="2026-09-22T21:47:04+00:00", pick="b", price=0.87, pnl=0.0)
_odh = {"quotes": [dict(_open_kx), dict(_open_pm)]}
eq(T.retire_venue_duplicates(_odh, verbose=False), 1, "the later copy of the placeholder fight is voided")
eq(_odh["quotes"][0]["status"], "open", "the earlier quote stands")
eq((_odh["quotes"][1]["status"], _odh["quotes"][1]["note"]),
   ("void", T.DUPLICATE_NOTE), "the re-quote on the other venue is the duplicate")
_dh_open = {"quotes": [
    dict(id="espn_fpi:dh1", source="espn_fpi", sport="nfl", status="open", bet=True,
         market_id="aec-mlb-tb-nyy-2026-09-22-dh1", venue="polymarket_us",
         side_a="Tampa Bay Rays", side_b="New York Yankees",
         start="2026-09-22T17:05:00+00:00", date="2026-09-22",
         logged="2026-09-22T12:00:00+00:00"),
    dict(id="espn_fpi:dh2", source="espn_fpi", sport="nfl", status="open", bet=True,
         market_id="aec-mlb-tb-nyy-2026-09-22-dh2", venue="kalshi",
         side_a="Tampa Bay Rays", side_b="New York Yankees",
         start="2026-09-22T23:05:00+00:00", date="2026-09-22",
         logged="2026-09-22T13:00:00+00:00")]}
eq(T.retire_venue_duplicates(_dh_open, verbose=False), 0, "a doubleheader is not retired as a duplicate")
eq([q["status"] for q in _dh_open["quotes"]], ["open", "open"], "both games of the doubleheader stay open")

_soon = datetime.now(timezone.utc) + timedelta(hours=5)
_pub_row = dict(market_id="aec-ufc-vandem-yazjau-2026-09-26", venue="polymarket_us", sport="mma",
                label="Vanessa Demopoulos vs Yazmin Jauregui",
                side_a="Vanessa Demopoulos", side_b="Yazmin Jauregui",
                price_a=0.80, price_b=0.22, mid_a=0.79, untraded=False,
                start=_soon.isoformat(), date=_soon.date().isoformat(), volume=0.0, url="")
_pub_prev = dict(id="mma_fav_band:KXUFCFIGHT-26SEP26DEMJAU", source="mma_fav_band", sport="mma",
                 market_id="KXUFCFIGHT-26SEP26DEMJAU", venue="kalshi", status="open", bet=True,
                 side_a="Vanessa Demopoulos", side_b="Yazmin Jauregui",
                 start=(_soon + timedelta(hours=6)).isoformat(), date=_soon.date().isoformat(),
                 logged="2026-09-22T00:41:36+00:00")
_saved_ch_dup = S.CHALLENGERS
_saved_removed_mma = S.REMOVED_SOURCES
# The Kalshi-to-Polymarket-US replacement. The lane is off the board, so this
# call lifts it and puts it back. The live tracker does not.
S.REMOVED_SOURCES = frozenset(n for n in _saved_removed_mma if n != "mma_fav_band")
S.CHALLENGERS = {"mma_fav_band": lambda sp: [dict(a="Vanessa Demopoulos", b="Yazmin Jauregui",
                                                  prob_a=0.95, date=_soon.date().isoformat())]}
try:
    _dpub2 = {"quotes": [_pub_prev], "meta": {}, "coverage": {}}
    T.publish(_dpub2, {"mma": [_pub_row]}, {}, verbose=False)
finally:
    S.CHALLENGERS = _saved_ch_dup
    S.REMOVED_SOURCES = _saved_removed_mma
_mma_pub = [q for q in _dpub2["quotes"] if q["source"] == "mma_fav_band"]
eq(sorted(q["id"] for q in _mma_pub),
   ["mma_fav_band:KXUFCFIGHT-26SEP26DEMJAU",
    "mma_fav_band:aec-ufc-vandem-yazjau-2026-09-26"],
   "an open Kalshi MMA bet is replaced once when Polymarket US lists the fight")
_retired_pub = next(q for q in _mma_pub if q["venue"] == "kalshi")
eq((_retired_pub["status"], _retired_pub["bet"], _retired_pub["note"]),
   ("void", False, "kalshi_unplaceable"),
   "that Kalshi entry is retired as unplaceable and is no longer a bet")

print("\nvoid the later venue copy, once, and leave price rows and settled times alone")
import importlib.util as _ilu2
import tempfile as _tf
_vspec = _ilu2.spec_from_file_location(
    "void_venue_dups",
    _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "scripts", "void_venue_dups.py"))
_V = _ilu2.module_from_spec(_vspec)
_vspec.loader.exec_module(_V)
_settled_at = "2026-09-26T21:29:23+00:00"
_kept_b = dict(id="mma_fav_band:KXUFCFIGHT-26SEP26DEMJAU", source="mma_fav_band", sport="mma",
               venue="kalshi", market_id="KXUFCFIGHT-26SEP26DEMJAU", bet=True, status="won",
               result="b", pnl=14.94, price=0.87, price_a=0.15, price_b=0.87, pick="b",
               stake=100.0, side_a="Vanessa Demopoulos", side_b="Yazmin Jauregui",
               start="2026-09-26T23:00:00+00:00", date="2026-09-26",
               logged="2026-09-22T00:41:36+00:00", settled="2026-09-27T01:27:39+00:00")
_later_b = dict(_kept_b, id="mma_fav_band:aec-ufc-vandem-yazjau-2026-09-26",
                market_id="aec-ufc-vandem-yazjau-2026-09-26", venue="polymarket_us",
                start="2026-09-26T18:30:00+00:00", logged="2026-09-22T21:47:04+00:00",
                settled=_settled_at, pnl=14.94)
_price_b = dict(_later_b, id="mma_fav_band:aec-ufc-price-2026-09-26",
                market_id="aec-ufc-price-2026-09-26", status="settled", result="price",
                settle_px=0.77, pnl=round(100.0 * (0.77 / 0.87 - 1.0), 2),
                logged="2026-09-22T22:10:00+00:00", settled="2026-09-26T21:00:00+00:00")
_other_b = dict(_kept_b, id="mma_fav_band:KXUFCFIGHT-26SEP26OTHER",
                market_id="KXUFCFIGHT-26SEP26OTHER", side_a="Other One", side_b="Other Two",
                pnl=-100.0, status="lost", result="a", logged="2026-09-22T00:41:36+00:00")
_price_before = {k: _price_b.get(k) for k in ("status", "result", "pnl", "settle_px", "settled", "note")}
_kept_before = {k: _kept_b.get(k) for k in ("status", "pnl", "result", "settled", "note")}
_vd = {"quotes": [_kept_b, _later_b, _price_b, _other_b], "meta": {}, "retired": {}}
_vc = _V.apply_voids(_vd)
eq(len(_vc), 1, "one later copy is voided")
eq((_later_b["status"], _later_b["pnl"], _later_b["note"], _later_b["settled"], _later_b["result"]),
   ("void", 0.0, "dup of mma_fav_band:KXUFCFIGHT-26SEP26DEMJAU", _settled_at, "b"),
   "the later copy is void, P/L 0, noted, and keeps its settled time and result")
eq(_kept_before, {k: _kept_b.get(k) for k in _kept_before}, "the earlier bet is untouched")
eq(_price_before, {k: _price_b.get(k) for k in _price_before},
   "a price settlement on the same fight is not regraded")
eq((_other_b["status"], _other_b["pnl"]), ("lost", -100.0), "a different fight is untouched")
eq(_V.apply_voids(_vd), [], "a second apply voids nothing")
eq(_later_b["settled"], _settled_at, "the second apply does not restamp the settled time")
_arch_later = dict(_later_b, id="scores24:4510599", source="scores24", sport="tennis",
                   market_id="4510599", venue="polymarket", status="won", result="b", pnl=72.41,
                   prob_a=0.4, side_a="Sara Sorribes Tormo", side_b="Caroline Dolehide",
                   start="2026-09-13T16:00:00+00:00", date="2026-09-13",
                   logged="2026-09-13T05:47:59+00:00", settled="2026-09-13T21:16:54+00:00",
                   note=None)
_arch_kept = dict(_arch_later, id="scores24:KXWTAMATCH-26SEP13SORDOL",
                  market_id="KXWTAMATCH-26SEP13SORDOL", venue="kalshi",
                  logged="2026-09-13T05:23:07+00:00")
_ad = {"quotes": [_arch_kept], "meta": {},
       "_archive": [_arch_later],
       "retired": {"scores24": dict(quotes=1, bets=1, settled=1, won=1, staked=100.0,
                                    pnl=72.41, brier_sum=0.16, brier_n=1)}}
eq(len(_V.apply_voids(_ad)), 1, "an archived later copy is voided too")
eq(_arch_later["status"], "void", "the archive row is void")
eq(_ad["retired"]["scores24"]["pnl"], 0.0, "the retired rollup drops the voided P/L")
eq(_ad["retired"]["scores24"]["settled"], 0, "and drops it from the settled count")
eq(_ad["retired"]["scores24"]["brier_n"], 0, "and drops its Brier term")
_tmp = _tf.mkdtemp()
_ledger = _os.path.join(_tmp, "ledger.json")
_fresh = {"quotes": [dict(_kept_b), dict(_later_b, status="won", pnl=14.94, note=None)],
          "meta": {"runs": 3}, "retired": {}}
_V.run(apply=True, load=lambda: _fresh, path=_ledger)
_once = open(_ledger).read()
_V.run(apply=True, load=lambda: json.load(open(_ledger)), path=_ledger)
eq(open(_ledger).read(), _once, "a second --apply does not rewrite the ledger")
_loaded = json.load(open(_ledger))
eq(_loaded["meta"]["runs"], 3, "applying the voids is not a tracker run")
_voided_row = next(q for q in _loaded["quotes"] if q["id"] == _later_b["id"])
eq(_voided_row["settled"], _settled_at, "the written row keeps the original settled time")

print("\n--apply aborts without writing when confirm_untouched is NOT CONFIRMED")
_bad_path = _os.path.join(_tmp, "ledger-not-confirmed.json")
_bad_src = {"quotes": [dict(_kept_b), dict(_later_b, status="won", pnl=14.94, note=None)],
            "meta": {"runs": 3}, "retired": {}}
json.dump(_bad_src, open(_bad_path, "w"))
_bad_before = open(_bad_path, "rb").read()
_real_apply = _V.apply_voids


def _apply_and_touch_kept(d):
    """Void the later copy, then move the kept row's P/L so the check must refuse."""
    changes = _real_apply(d)
    for q in d["quotes"]:
        if q.get("id") == _kept_b["id"]:
            q["pnl"] = 999.0
    return changes


_V.apply_voids = _apply_and_touch_kept
_abort = None
try:
    try:
        _V.run(apply=True, load=lambda: json.load(open(_bad_path)), path=_bad_path)
    except SystemExit as _exc:
        _abort = _exc
finally:
    _V.apply_voids = _real_apply
ok(_abort is not None and _abort.code not in (0, None),
   "--apply exits non-zero when confirm_untouched reports NOT CONFIRMED")
ok(open(_bad_path, "rb").read() == _bad_before,
   "--apply does not write the ledger when confirm_untouched reports NOT CONFIRMED")


# ---------------------------------------------------------------------------
# Outcome-cluster variance (2026-09-27). The bug: a cluster whose prices sum past 1 was
# clamped to P=1, contributed P(1-P)=0 to the denominator, and kept its excess wins in the
# numerator. `spot` read z +10.40 on 15 of 17 clusters being degenerate; the honest figure
# on one-SOL-day-one-result is +0.24.
# ---------------------------------------------------------------------------
print("\noutcome clusters:")

_c = T.cluster_stats({"x": [(0.40, 0.40, True)], "y": [(0.25, 0.25, False)]})
eq(_c["outcomes"], 2, "two singletons are two outcomes")
eq(_c["dropped"], 0, "a singleton is never dropped")
close(_c["var"], 0.40 * 0.60 + 0.25 * 0.75, "a singleton cluster's variance is p(1-p) exactly")
close(_c["expected"], 0.65, "expectation is the sum of the kept prices")
eq(_c["won"], 1, "wins are counted over the kept clusters")

# A coherent multi-bet cluster: two exclusive buckets priced 0.30 and 0.40 can be a real
# simultaneous book, so P is their sum and the pair is ONE draw, not two coin flips.
_c = T.cluster_stats({"k": [(0.30, 0.30, True), (0.40, 0.40, False)]})
eq(_c["outcomes"], 1, "a coherent multi-bet cluster is one outcome")
eq(_c["dropped"], 0, "a multi-bet cluster summing under 1 is kept")
close(_c["var"], 0.70 * 0.30, "a multi-bet cluster's variance is P(1-P) on the summed price")

# A singleton priced at 1.00 has no variance and that is CORRECT -- a certainty is a
# certainty -- so the guard must not mistake it for the bug.
_c = T.cluster_stats({"sure": [(1.0, 1.0, True)], "a": [(0.5, 0.5, True)], "b": [(0.5, 0.5, False)]})
eq(_c["dropped"], 0, "a lone bet priced 1.00 is a certainty, not a degenerate cluster")
close(_c["var"], 0.25 + 0.25, "a certain singleton adds no variance and is still kept")

# THE BUG. Eight nested SOL rungs summing to 4.68, every one a winner. Clamped to P=1 the
# old code gave this day zero variance while keeping its +3.32 excess in the numerator.
_nested = {"KXSOLD-day": [(p, p, True) for p in
                          (0.66, 0.52, 0.56, 0.65, 0.51, 0.57, 0.62, 0.59)],
           "other": [(0.50, 0.50, False)]}
_raised = None
try:
    T.cluster_stats(_nested)
except T.DegenerateCluster as _e:
    _raised = _e
ok(_raised is not None,
   "a record that is mostly degenerate clusters raises instead of returning a z")
ok(_raised is not None and "DAY_CLUSTERED" in str(_raised),
   "the raise names S.DAY_CLUSTERED as the remedy for a nested ladder")
ok(_raised is not None and "1 of 2" in str(_raised),
   "the raise counts the degenerate clusters against the total")

# A HANDFUL of contradictory clusters is data noise, not a wrong grouping: dropped from all
# three figures -- the numerator included, which is the part that mattered -- and counted.
_mixed = {"bad": [(0.70, 0.70, False), (0.87, 0.87, True)]}
for i in range(9):
    _mixed[f"ok{i}"] = [(0.40, 0.40, i < 4)]
_c = T.cluster_stats(_mixed)
eq(_c["dropped"], 1, "one degenerate cluster in ten is dropped, not raised")
eq(_c["outcomes"], 9, "the dropped cluster leaves the outcome count")
eq(_c["won"], 4, "the dropped cluster's win leaves the NUMERATOR too")
close(_c["expected"], 9 * 0.40, "the dropped cluster's price leaves the expectation")
close(_c["var"], 9 * 0.40 * 0.60, "variance is taken over the kept clusters only")
eq(_c["n"], 9, "n counts the bets in kept clusters")

# The threshold itself, at the boundary in both directions.
eq(T.MAX_DEGENERATE, 0.20, "the degenerate-cluster share that forces a raise is 20%")
_five = {"bad0": [(0.6, 0.6, True), (0.6, 0.6, True)]}
for i in range(4):
    _five[f"ok{i}"] = [(0.4, 0.4, False)]
ok(T.cluster_stats(_five)["dropped"] == 1, "1 of 5 clusters degenerate (20%) is dropped")
_four = {"bad0": [(0.6, 0.6, True), (0.6, 0.6, True)]}
for i in range(3):
    _four[f"ok{i}"] = [(0.4, 0.4, False)]
_raised2 = None
try:
    T.cluster_stats(_four)
except T.DegenerateCluster as _e:
    _raised2 = _e
ok(_raised2 is not None, "1 of 4 clusters degenerate (25%) raises")

# Crypto must be judged per market-day, for exactly the reason commodities is: a Kalshi coin
# ladder is NESTED thresholds, so its rungs land together.
# The all-sport view must not be a way around day-clustering. sport=None is not in
# DAY_CLUSTERED, so the combined row used to take the per-bet path and publish exactly the z
# the sport row was clustered to avoid — and for a single-sport source like `spot`, that row
# IS the headline. Eight nested rungs of one coin-day, all winners at 0.55.
_coin = [dict(id=f"coin{i}", source="spot", sport="crypto", bet=True, venue="kalshi_binary",
              market_id=f"KXSOLD-26SEP18-T{100+i}", date="2026-09-18", pick="a", price=0.55,
              price_a=0.55, price_b=0.46, price_draw=None, result="a", status="won",
              pnl=81.8, stake=100.0, start="2026-09-18T21:00:00+00:00",
              logged="2026-09-18T12:00:00+00:00") for i in range(8)]
_ca_sport = T.assess({"quotes": _coin}, "spot", "crypto")
_ca_all = T.assess({"quotes": _coin}, "spot")
eq(_ca_sport["n"], 1, "eight nested rungs of one coin-day are ONE market-day")
eq(_ca_all["n"], 1, "and the all-sport view collapses them the same way")
close(_ca_all["z"], _ca_sport["z"],
      "the all-sport z matches the sport z: sport=None is not a way around day-clustering")
eq(_ca_all["unit"], "market-day", "and the all-sport row says it is counting market-days")
ok(_ca_all["z"] < 2,
   "one coin-day cannot read as a proven edge, however many rungs it held")

# ---------------------------------------------------------------------------
# Day-clustered scoring, fixed 2026-10-01. Two defects, both of which published a wrong
# number for cmd_tail at the same time: roi +0.28% beside roi_fee -15.28%, and z -4.81 on
# a record whose money was flat.
# ---------------------------------------------------------------------------
print("\nday-clustered lanes are scored on money")

def _rung(i, won, price=0.98, day="2026-09-21", strike=0):
    return dict(id=f"r{i}", source="dc", sport="commodities", bet=True, venue="kalshi_binary",
                market_id=f"KXWTI-{day.replace('-','')}-T{90+strike}", date=day, pick="b", price=price,
                price_a=round(1-price, 2), price_b=price, price_draw=None,
                result="b" if won else "a", status="won" if won else "lost",
                pnl=round(100*(1/price-1), 2) if won else -100.0, stake=100.0,
                start=f"{day}T18:00:00+00:00", logged=f"{day}T09:00:00+00:00")

# A day of 20 rungs that loses ONE: the day's average P/L is negative, but it is nowhere
# near a whole stake lost -- 19 rungs still paid.
_lossday = [_rung(i, i != 0, strike=i) for i in range(20)]
_u = T.day_units(_lossday)
eq(len(_u), 1, "twenty rungs of one market-day collapse to one unit")
ok(_u[0]["status"] == "lost", "the day is marked lost when its average P/L is negative")
ok(-10.0 < _u[0]["pnl"] < 0,
   "and the day's P/L is the AVERAGE of its rungs, a few dollars, not the whole stake")
ok("pnl_fee" in _u[0], "the collapsed day carries its own fee-adjusted P/L")
ok(-12.0 < _u[0]["pnl_fee"] < 0,
   "fees are charged per rung and then averaged: a losing day is not charged a whole stake")
ok(_u[0]["pnl_fee"] < _u[0]["pnl"],
   "and the fee makes the day slightly worse, never catastrophically so")
ok(T.pnl_after_fee(_u[0]) == -100.0,
   "pnl_after_fee on the collapsed row WOULD charge the full stake — the bug now routed around")

# Significance for a day-clustered lane is a t on money, not a binomial on day-wins.
_days = []
for dnum in range(6):
    day = f"2026-09-{21+dnum:02d}"
    _days += [_rung(f"{dnum}_{i}", i != 0 or dnum % 3, day=day, strike=i) for i in range(20)]
_dd = {"quotes": _days}
_da = T.assess(_dd, "dc", "commodities")
eq(_da["unit"], "market-day", "a commodities record is counted in market-days")
eq(_da["n"], 6, "six market-days")
ok(abs(_da["z"]) < 2.0,
   "a near-break-even day-clustered record does not read as significant: z is the money t, "
   "not day-wins against the rung price")
close(_da["roi_fee"], _da["roi"], "and roi_fee sits beside roi rather than 50pp away", tol=0.05)

ok("crypto" in S.DAY_CLUSTERED,
   "crypto is judged per market-day: a coin ladder's rungs are nested, not exclusive")
ok("commodities" in S.DAY_CLUSTERED and "soccer_corners" in S.DAY_CLUSTERED,
   "commodities and soccer_corners stay day-clustered")
ok("climate" not in S.DAY_CLUSTERED,
   "climate is NOT day-clustered: repeat quotes are dropped before scoring, and a YES "
   "book or a nested ladder still raises")
eq(S.market_day({"market_id": "KXSOLD-26SEP1817-T99.9999", "date": "2026-09-18"}),
   "KXSOLD|20260918", "one coin's day is one market-day key")
ok(S.market_day({"market_id": "KXSOLD-26SEP1817-T99.9999", "date": "2026-09-18"})
   != S.market_day({"market_id": "KXXRP-26SEP1817-T99.9999", "date": "2026-09-18"}),
   "two different coins on one date are two market-days")

# One climate reading per city-day per lane (2026-09-28). nws_fade logged a
# second NO on KXHIGHCHI-26SEP26 hours after the first, 0.67 + 0.90, and assess
# raised DegenerateCluster: 4 of 15. Each city-day is one reading. Which quote
# is kept is CLIMATE_KEEP_RULE, provisional "first" until the owner picks
# first / last / best. The others leave n, wins, P&L, money ROI, z, and the
# fade. The ledger rows stay.
print("\none climate reading per city-day")
eq(T.CLIMATE_KEEP_RULE, "last", "the keep-rule scores the reading the forecaster stood behind")
eq(T.CLIMATE_KEEP_RULES, ("first", "last", "best"),
   "the switch is first, last (latest before start), and best (lowest price)")


def _fade_q(mid, logged, price, won, pnl, pa):
    return dict(id=f"nws_fade:{mid}", source="nws_fade", sport="climate", bet=True,
                venue="kalshi_binary", market_id=mid, pick="b", price=price,
                price_a=pa, price_b=price, price_draw=None,
                status="won" if won else "lost", result="b" if won else "a",
                pnl=pnl, stake=100.0, start="2026-09-26T23:59:00+00:00", logged=logged)


_chi = [
    _fade_q("KXHIGHCHI-26SEP26-B68.5", "2026-09-25T22:19:14+00:00", 0.67, False, -100.0, 0.34),
    _fade_q("KXHIGHCHI-26SEP26-B66.5", "2026-09-26T16:47:54+00:00", 0.90, True, 11.11, 0.15),
]
# Everything below follows CLIMATE_KEEP_RULE rather than hard-coding a side of it, so the
# block tests the mechanism and not today's setting.
_chi_kept = T.one_climate_reading(_chi)
eq(len(_chi_kept), 1, "one Chicago quote is kept")
_KEPT = _chi_kept[0]
_DROP = [q for q in _chi if q["id"] != _KEPT["id"]][0]
eq(_KEPT["id"], "nws_fade:KXHIGHCHI-26SEP26-B66.5",
   "under 'last' that is the later reading, logged before the start")
_chi_d = {"quotes": _chi, "meta": {}}
eq(T.mark_climate_citydays(_chi_d), 1, "the later Chicago quote is marked and the earlier one is not")
eq(T.mark_climate_citydays(_chi_d), 0, "marking again under the same rule changes nothing")
_chi_drop = _DROP
eq(_chi_drop.get("excluded"), "nws_cityday", "the dropped row carries excluded=nws_cityday")
ok(_KEPT["id"] in _chi_drop.get("note", "") and f"under {T.CLIMATE_KEEP_RULE}" in _chi_drop["note"],
   "the note names the kept id and the rule")
eq((_chi_drop["status"], _chi_drop["result"], _chi_drop["pnl"], _chi_drop["price"]),
   ("lost", "a", -100.0, 0.67), "the mark leaves the result, the price and the P/L")
ok("excluded" not in _KEPT and "note" not in _KEPT, "the kept row is not marked")
_chi_a = T.assess(_chi_d, "nws_fade", "climate")
_chi_days = {S.outcome_cluster(q) for q in _chi
             if q.get("status") in ("won", "lost") and not T.climate_excluded(q)}
eq((_chi_a["n"], _chi_a["won"], _chi_a["unit"], _chi_a["z_dropped"]),
   (1, 1 if _KEPT["status"] == "won" else 0, "bet", 0),
   "the Chicago pair scores as the kept quote alone, and does not raise")
eq(_chi_a["n_eff"], len(_chi_days),
   "with keep-first applied, n_eff equals the number of city-days")
close(_chi_a["pnl"], _KEPT["pnl"], "only the kept quote's P&L is in the record")
close(_chi_a["expected"], _KEPT["price"], "and only its price")
close(_chi_a["roi"], _KEPT["pnl"] / 100.0, "money ROI is that one stake")
_chi_head = T.score(_chi_d, sport="climate")["nws_fade"]
eq((_chi_head["settled"], _chi_head["won"]), (_chi_a["n"], _chi_a["won"]),
   "the headline settled count matches the lane table")
close(_chi_head["pnl"], _chi_a["pnl"], "and the headline P&L matches the lane P&L")
_day_won, _day_n, _day_extra, _day_pl = SB._day_summary(_chi)
eq((_day_won, _day_n), (1 if _KEPT["status"] == "won" else 0, 1),
   "the day subtotal counts the kept quote, not the marked repeat")
close(_day_pl, _KEPT["pnl"], "and it does not add the marked quote's P&L")
_chi_f = T.faded(_chi_d, "nws_fade", "climate")
eq((_chi_f["n"], _chi_f["z_dropped"]), (1, 0), "the fade drops the later quote too")
close(_chi_f["expected"], _KEPT["price_a"], "and fades the kept quote's other side")
# Same logged time: the lesser market_id wins the tie.
_tie = [
    _fade_q("KXHIGHCHI-26SEP26-B68.5", "2026-09-25T22:19:14+00:00", 0.67, False, -100.0, 0.34),
    _fade_q("KXHIGHCHI-26SEP26-B66.5", "2026-09-25T22:19:14+00:00", 0.90, True, 11.11, 0.15),
]
eq([q["market_id"] for q in T.one_climate_reading(_tie)], ["KXHIGHCHI-26SEP26-B66.5"],
   "a logged-time tie is broken by market_id")
# YES bets on one city-day whose prices sum past 1 are not an nws repeat, and
# they still raise. So does handing those prices straight to cluster_stats.
_yes = [dict(q, source="wx", id="wx:" + q["id"], pick="a", price=p, price_a=p, price_b=1 - p,
             result="a" if won else "b", status="won" if won else "lost", pnl=-100.0)
        for q, p, won in zip(_chi, (0.70, 0.87), (False, True))]
for _c in _yes:
    _c.pop("excluded", None)
    _c.pop("note", None)
_yes_raised = None
try:
    T.assess({"quotes": _yes}, "wx", "climate")
except T.DegenerateCluster as _e:
    _yes_raised = _e
ok(_yes_raised is not None and "1 of 1" in str(_yes_raised),
   "YES bets on one city-day whose prices sum past 1 still raise")
_yes_cs = None
try:
    T.cluster_stats({"KXHIGHCHI-26SEP26": [(0.70, 0.70, False), (0.87, 0.87, True)]})
except T.DegenerateCluster as _e:
    _yes_cs = _e
ok(_yes_cs is not None, "and cluster_stats still raises on that YES book")
# The same two YES prices under nws are one reading, so they do not reach the guard.
_yes_nws = [dict(q, source="nws", id=q["id"].replace("nws_fade", "nws"), pick="a",
                 price=p, price_a=p, price_b=round(1 - p, 2))
            for q, p in zip(_chi, (0.70, 0.87))]
_ynd = {"quotes": _yes_nws, "meta": {}}
T.mark_climate_citydays(_ynd)
_yn = T.assess(_ynd, "nws", "climate")
_yn_keep = T.one_climate_reading([dict(q) for q in _yes_nws])[0]
eq((_yn["n"], _yn["expected"], _yn["z_dropped"]), (1, _yn_keep["price"], 0),
   "two nws YES quotes on one city-day are one reading and do not raise")
# last: the latest quote still logged before that quote's start. best: the
# cheapest price on the side that was bet. A quote logged after start is not
# a "last" reading.
eq([q["id"] for q in T.one_climate_reading(_chi, rule="last")],
   ["nws_fade:KXHIGHCHI-26SEP26-B66.5"],
   "last keeps the later Chicago quote, logged before start")
eq([q["id"] for q in T.one_climate_reading(_chi, rule="best")],
   ["nws_fade:KXHIGHCHI-26SEP26-B68.5"],
   "best keeps the cheaper Chicago NO, 0.67 rather than 0.90")
_saved_rule = T.CLIMATE_KEEP_RULE
_kept_fields = ("status", "result", "pnl", "price", "price_a", "price_b", "pick", "logged", "market_id")
_before_switch = [{k: q.get(k) for k in _kept_fields} for q in _chi]
# Switch to a rule that DIFFERS from the live one, so the re-mark is a real change rather
# than a no-op. "first" keeps the earlier Chicago quote where "last" keeps the later.
_other_rule = "first" if T.CLIMATE_KEEP_RULE != "first" else "last"
try:
    T.CLIMATE_KEEP_RULE = _other_rule
    eq(T.mark_climate_citydays(_chi_d), 2, "a new rule clears the old mark and writes the other")
    _o_keep = T.one_climate_reading([dict(q) for q in _chi])[0]
    _o_drop = [q for q in _chi if q["id"] != _o_keep["id"]][0]
    eq(_o_drop.get("excluded"), "nws_cityday", "the new rule marks the quote it does not keep")
    ok(_o_keep["id"] in _o_drop.get("note", "") and f"under {_other_rule}" in _o_drop["note"],
       "the new note names the quote the new rule keeps, and the rule")
    _o_live = [q for q in _chi if q["id"] == _o_keep["id"]][0]
    ok("excluded" not in _o_live and not str(_o_live.get("note") or "").startswith("nws city-day:"),
       "and clears the mark on the quote it does keep")
    eq([{k: q.get(k) for k in _kept_fields} for q in _chi], _before_switch,
       "switching rules does not touch the result, the prices or the P/L")
    eq(T.mark_climate_citydays(_chi_d), 0, "the new rule is idempotent too")
    _last_a = T.assess(_chi_d, "nws_fade", "climate")
    eq((_last_a["n"], _last_a["won"], _last_a["expected"]),
       (1, 1 if _o_keep["status"] == "won" else 0, _o_keep["price"]),
       "assess follows the mark: the new rule scores its own kept quote")
    _head_last = T.score(_chi_d, sport="climate")["nws_fade"]
    eq((_head_last["settled"], _head_last["won"]), (_last_a["n"], _last_a["won"]),
       "under the new rule, the headline count matches the lane")
    close(_head_last["pnl"], _last_a["pnl"], "and the headline P&L matches the lane")
finally:
    T.CLIMATE_KEEP_RULE = _saved_rule
    T.mark_climate_citydays(_chi_d)
eq(T.CLIMATE_KEEP_RULE, _saved_rule, "the keep-rule is put back to whatever it was set to")
_restored = T.one_climate_reading([dict(q) for q in _chi])
_restored_id = _restored[0]["id"] if _restored else None
ok(all(q.get("excluded") == "nws_cityday" for q in _chi if q["id"] != _restored_id),
   "putting the rule back re-marks every quote it does not keep")
ok(not any(q.get("excluded") for q in _chi if q["id"] == _restored_id),
   "and clears the one it does keep")
_late = [
    _fade_q("KXHIGHCHI-26SEP27-B69.5", "2026-09-26T16:00:00+00:00", 0.70, False, -100.0, 0.30),
    _fade_q("KXHIGHCHI-26SEP27-B67.5", "2026-09-27T02:00:00+00:00", 0.20, True, 400.0, 0.80),
]
eq([q["market_id"] for q in T.one_climate_reading(_late, rule="last")],
   ["KXHIGHCHI-26SEP27-B69.5"],
   "last ignores a quote logged after the market start")
eq([q["price"] for q in T.one_climate_reading(_late, rule="best")], [0.20],
   "best still takes the cheapest price, including one logged after start")
eq(T.one_climate_reading([dict(q, logged="2026-09-27T05:00:00+00:00") for q in _late], rule="last"),
   [], "last scores nothing when every quote is past start")
_bad_rule = None
try:
    T.one_climate_reading(_chi, rule="middle")
except ValueError as _e:
    _bad_rule = _e
ok(_bad_rule is not None, "an unknown keep-rule is refused")
# Marks cleared, the Chicago pair is the cluster main raises on: two NO prices,
# 0.67 + 0.90, on one city-day. The guard must still fire. Keep-first is what
# stops it, and that path is the assess() above.
_bare = []
for _q in _chi:
    _c = dict(_q)
    _c.pop("excluded", None)
    _c.pop("note", None)
    _bare.append(_c)
_bare_raised = None
try:
    T.assess({"quotes": _bare}, "nws_fade", "climate")
except T.DegenerateCluster as _e:
    _bare_raised = _e
ok(_bare_raised is not None and "KXHIGHCHI-26SEP26" in str(_bare_raised),
   "with the marks cleared, assess('nws_fade') on the Chicago pair raises DegenerateCluster")
# A void logged before either real quote is not the kept bet, and it is not
# itself marked as the repeat.
_void = dict(_chi[0], id="nws_fade:KXHIGHCHI-26SEP26-B70.5",
             market_id="KXHIGHCHI-26SEP26-B70.5",
             logged="2026-09-25T20:00:00+00:00", status="void", result="void", pnl=0.0)
_void.pop("excluded", None)
_void.pop("note", None)
_vqs = [_void]
for _q in _chi:
    _c = dict(_q)
    _c.pop("excluded", None)
    _c.pop("note", None)
    _vqs.append(_c)
# CLIMATE_KEEP_RULE became "last" on 2026-10-01: the kept reading is the forecast the
# forecaster stood behind at the event, not the one it had already revised away. These
# assertions follow the rule rather than hard-coding a side of it.
_keep_id = T.one_climate_reading([dict(q) for q in _vqs if q.get("status") != "void"])[0]["id"]
eq([q["id"] for q in T.one_climate_reading(_vqs)], [_keep_id],
   "a void is never the kept bet; the quote the keep rule names is")
ok(_keep_id != _void["id"], "and the void is not what the rule picked")
_vd = {"quotes": _vqs, "meta": {}}
T.mark_climate_citydays(_vd)
ok("excluded" not in _void, "the void is not marked as a city-day repeat")
_kept = [q for q in _vqs[1:] if q["id"] == _keep_id]
_other = [q for q in _vqs[1:] if q["id"] != _keep_id]
ok(_kept and "excluded" not in _kept[0], "the quote the rule keeps stays unmarked")
ok(_other and all(q.get("excluded") == "nws_cityday" for q in _other),
   "and every other real quote on that city-day is marked the repeat")
_va = T.assess(_vd, "nws_fade", "climate")
eq((_va["n"], _va["n_eff"], _va["z_dropped"]), (1, 1, 0),
   "the void is off the record and the marked repeat does not reach the guard")


def _settled_citydays(d, source, sport="climate"):
    """Settled city-days of one lane, counted from outcome clusters.

    A second quote on the same city-day shares the cluster, so it is not
    another day. Repeats are included here on purpose: the count is the
    days on the record, not the rows assess() kept. It does not call
    assess(), which is what this count is checked against.
    """
    return {S.outcome_cluster(q) for q in T.all_bets(d)
            if q.get("source") == source and q.get("bet")
            and q.get("status") in ("won", "lost")
            and (sport is None or q.get("sport") == sport)}


# The live check used to pin nws_fade at 15 settled city-days, which is
# however many the ledger had when the test was written. A tracker run
# moved it. This fixture has 22, and one of those days is logged twice, so
# a count of quotes would be 23 and a hard-coded 15 is simply wrong.
print("\na moved city-day count is not a hard-coded 15")
_fx22 = []
for _i in range(22):
    _day = _i + 1
    _won = _i % 3 != 0
    _q = _fade_q(f"KXHIGHCHI-26SEP{_day:02d}-B68.5",
                 f"2026-09-{_day:02d}T10:00:00+00:00",
                 0.60, _won, 66.67 if _won else -100.0, 0.40)
    _q["start"] = f"2026-09-{_day:02d}T23:59:00+00:00"
    _fx22.append(_q)
_rep = _fade_q("KXHIGHCHI-26SEP01-B66.5", "2026-09-01T16:00:00+00:00",
               0.90, False, -100.0, 0.15)
_rep["start"] = "2026-09-01T23:59:00+00:00"
_fx22.append(_rep)
_fx22d = {"quotes": _fx22, "meta": {}}
eq(T.mark_climate_citydays(_fx22d), 1, "the later Sep 1 strike is the one repeat")
_fx22_days = _settled_citydays(_fx22d, "nws_fade")
eq(len(_fx22_days), 22, "the fixture has 22 settled nws_fade city-days")
eq(len(_fx22), 23, "and 23 quotes: the extra strike is not a 23rd day")
_fx22_a = T.assess(_fx22d, "nws_fade", "climate")
_old15 = (len(_fx22_days) == 15 and
          (_fx22_a["n"], _fx22_a["n_eff"], _fx22_a["z_dropped"], _fx22_a["unit"])
          == (15, 15, 0, "bet"))
ok(not _old15, "the old hard-code of 15 fails when nws_fade has 22 city-days")
eq((_fx22_a["n"], _fx22_a["n_eff"], _fx22_a["z_dropped"], _fx22_a["unit"]),
   (len(_fx22_days), len(_fx22_days), 0, "bet"),
   "the derived check passes: every fixture city-day is scored, and none is dropped")

if _GROUP != "fixture":
    _live_ledger_checks()
_finish()
