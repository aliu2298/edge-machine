#!/usr/bin/env python3
"""lane_windows.py — every ladder lane's entry window, and which reads are due now.

Four lanes enter a Yes at 70-80c 2-3.5 hours before a contract's CLOSE, and each close
is different:

    crypto_fav_band   coin ladders          17:00 ET, every day
                      (and its siblings: _below, _60, _below_60, 2026-10-18)
    commod_fav_band   WTI                   14:30 ET, weekdays (the commodity calendar)
                      Brent, gold, silver,  17:00 ET, the commodity calendar
                      copper, natural gas
    commod_nc         the same six closes   75-45 min before the close (commod_nc_yes/_no,
                      2026-10-20), read every 10 minutes, so a 15-minute cron asks twice
    econ_daily        AAA gas               23:59 ET, every day
                      diesel                01:59 ET, every day
    finance_daily     Treasury yields       15:30 ET, weekdays
                      S&P 500 / Nasdaq-100  16:00 ET, weekdays

and the first-to-score lanes (2026-10-14), timed to the CENTRAL day and to each kickoff:

    ftts_no_*         the day's pick        09:00-10:30 CT, reads at 09:00, 09:30, 10:00
    ftts_lineup_lag   each kickoff K        K-60 to K-15 min, reads at K-60 and K-40

and the ATP total-games lane (tennis_atp_low_over, 2026-10-21), timed to each ESPN start K:

    tennis_totals     each ATP start K      K-45 to K-15 min, asked every 15 min until K-25

and the NFL team-total lanes (nfl_tt_over_3545, nfl_tt_over_main, 2026-10-21), timed to each kickoff K:

    nfl_tt            each NFL kickoff K    K-75 to K-45 min, asked every 15 min until K-55

and the NBA value lanes (nba_tt_value_* / nba_1q_value_*, 2026-10-21), timed to each tip K:

    nba_value         each NBA tip K        K-90 to K-60 min, asked every 15 min until K-70
                                            K-26h to K-18h, asked every hour (up to 8 reads)

GitHub's cron cannot hold a 90-minute window, so the VPS asks for each read by pushing one
line to a stamp file (scripts/vps_window_requests.sh). This module is the one place that
says when those reads are, computed from each lane's own constants so a schedule can
never drift from the rule it serves.

MULTIPLE READS, ONLY WHILE SOMETHING IS STILL UNSELECTED (asked for by Olu, 2026-10-13).
A window gets up to READS reads, READ_EVERY apart. A later read is not asked for once every
series of that close already holds an entry. Each lane's own dedupe still decides what a
read may add: one entry per series per close (crypto, commodities) or per event (the
Daily lanes), so a later read only ever fills a series that had nothing. The rule itself
is unchanged; a read is a time to look, not a new selection.

Usage:
  python3 lane_windows.py            # the windows around now, and the reads due
  python3 lane_windows.py --due      # one "<stamp file>\\t<stamp>" line per read due now
"""
import datetime as dt
import json
import os
import sys
from zoneinfo import ZoneInfo

import sandbox_sources as S

ROOT = os.path.dirname(os.path.abspath(__file__))
ET = ZoneInfo("America/New_York")
READS = 3
READ_EVERY = dt.timedelta(minutes=30)
# A read asked for later than this before the window ends could land after it: a tracker
# run takes a few minutes from the push to the scan.
LAST_ASK = dt.timedelta(minutes=10)
MIN_H, MAX_H = 2.0, 3.5

STAMP = {
    "crypto_fav_band": "data/crypto_window/request.txt",
    "commod_fav_band": "data/commodities_window/request.txt",
    # The near-certain commodity lanes (2026-10-20) share the commodity stamp: the tracker
    # workflow already triggers on it, and one run serves every lane whose window is open.
    "commod_nc": "data/commodities_window/request.txt",
    "econ_daily": "data/daily_window/request.txt",
    "finance_daily": "data/daily_window/request.txt",
    # 2026-10-20: the near-certain YES lane's last-hour window (daily_track.NC_LANES).
    "econ_nc_yes": "data/daily_window/request.txt",
    "ftts_no": "data/ftts_window/request.txt",
    "ftts_lineup_lag": "data/ftts_window/request.txt",
    # 2026-10-17: GitHub's cron never fired either lane on its own (culture.yml's hourly
    # schedule missed five hours in a row; the NBA rules need a read 20-90 min before each tip).
    "nba_rules": "data/nba_window/request.txt",
    # 2026-10-17 to 2026-11-28: "culture" (culture.yml, hourly). Culture was closed down 2026-11-28; no request.
    # 2026-10-17: the 21 soccer total-goals label rules (soccer_rules.py), 90-20 min before kickoff.
    "soccer_rules": "data/soccer_rules_window/request.txt",
    # 2026-10-17: the 8 soccer team-scoring label rules (soccer_team_rules.py), same timing.
    "soccer_team_rules": "data/soccer_team_rules_window/request.txt",
    # 2026-10-21: tennis_atp_low_over (tennis_totals.py), 45-15 min before each ATP start.
    "tennis_totals": "data/tennis_totals_window/request.txt",
    # 2026-10-21 to 2026-11-11: "nfl_tt" (the NFL team-total lanes, 75-45 min before each kickoff). Every NFL lane retired
    # 2026-11-11 (Olu, "END NFL"); no request.
    # 2026-10-21: the NBA value lanes (nba_value.py), 90-60 min and 26-18 h before each tip.
    "nba_value": "data/nba_value_window/request.txt",
    # 2026-10-25: the chaos replay (chaos_replay.py), once a night after the games have settled.
    "chaos": "data/chaos_window/request.txt",
    # 2026-11-01: the boxing and UFC cheap-side lanes (fights_split.py), once an hour. GitHub's hourly cron ran them
    # 6 times in 24 hours and 11 fights were never seen; the VPS asks every hour instead.
    "fights": "data/fights_window/request.txt",
    # 2026-11-08 to 2026-11-11: "nhl_goal" (the NHL goal lanes, hourly). Both lanes retired 2026-11-11; no request.
    # 2026-11-08: the soccer phase-4 WATCH lanes (soccer_p4_lanes.py) read each settled match once, after the fact, every hour.
    "soccer_p4": "data/soccer_p4_window/request.txt",
    # 2026-11-09: the 15-Minute Swing tracker (swing15.py) grades every settled 15-minute window once, every hour. GitHub's
    # hourly cron never fired it on its first night, so the VPS asks every hour (a 36-hour lookback catches a missed hour up).
    "swing15": "data/swing15_window/request.txt",
    # 2026-11-09: the Earnings & news calls lane (earnings_news.py). GitHub's "hourly" cron fired 3 times on Nov 9, so the
    # VPS asks every hour. Grading reads each call's fill at its own due time from Kalshi's 1-minute history, so a late
    # read never changes a price; it only has to happen.
    "earnings_news": "data/earnings_news_window/request.txt",
    # 2026-11-11: the jobless claims NO 70-85c paper lane (jobless_claims.py). Its entries are replayed from 1-minute candles
    # once the window (3h to 1h before the 8:29 ET close) has ended, so the reads only have to happen: hourly from 07:30 to
    # 11:30 ET on Wednesdays (a holiday-week release) and Thursdays.
    "jobless": "data/jobless_window/request.txt",
    # 2026-11-14: the weather lanes (climate_lanes.py) read once a night in the 22:00-22:50 ET window. GitHub's cron never fired
    # a single run on their first night (Nov 13), so the VPS asks four times (22:00, 22:15, 22:30, 22:45 ET).
    "climate": "data/climate_window/request.txt",
    # 2026-11-16: SETTLE-ONLY passes. These ledgers settle inside the same workflow that enters, and the entry reads follow the
    # kickoffs, so over the international break nothing ran and the Nov 8 picks sat "unsettled" for 186 hours. One read an hour while a
    # started pick is still open (settle_windows), outside the lane's own entry window; the workflow adds no entries (settle_only.py).
    "soccer_rules_settle": "data/soccer_rules_settle_window/request.txt",
    "soccer_team_rules_settle": "data/soccer_team_rules_settle_window/request.txt",
    "nba_rules_settle": "data/nba_rules_settle_window/request.txt",
    "nba_value_settle": "data/nba_value_settle_window/request.txt",
    "climate_settle": "data/climate_settle_window/request.txt",
    # 2026-11-24: Club 82 (club82.py) and Club 90 (nba_qlines.py). Their reads must land 30-60 and 15-40 minutes before a start, and the
    # shared cron/stamps did not reliably do that (Club 90 took no entry on its first slate). Each has its own window per start and a settle read.
    "club82": "data/club_eighty_two_window/request.txt",
    "club82_settle": "data/club_eighty_two_settle_window/request.txt",
    "nba_qlines": "data/nba_qlines_window/request.txt",
    "nba_qlines_settle": "data/nba_qlines_settle_window/request.txt",
}
# nfl_tt.WINDOW_MIN (45, 75), copied; test_nfl_tt.py checks the two agree.
NFL_FROM, NFL_TO = 75, 45                # minutes before the ESPN kickoff
NFL_EVERY = dt.timedelta(minutes=15)     # the VPS asks every 15 minutes
NFL_LAST_ASK = dt.timedelta(minutes=10)
# tennis_totals.WINDOW_MIN (15, 45), copied; test_tennis_totals.py checks the two agree.
TENNIS_FROM, TENNIS_TO = 45, 15          # minutes before the ESPN start
TENNIS_EVERY = dt.timedelta(minutes=15)  # the VPS asks every 15 minutes
TENNIS_LAST_ASK = dt.timedelta(minutes=10)
# nba_value.WINDOW_MIN, copied; test_nba_value.py checks the two agree.
NBA_VALUE_1H = (90, 60)                  # minutes before the ESPN tip
NBA_VALUE_1H_EVERY = dt.timedelta(minutes=15)
NBA_VALUE_1H_LAST_ASK = dt.timedelta(minutes=10)
NBA_VALUE_24H = (26 * 60, 18 * 60)       # minutes before the ESPN tip
NBA_VALUE_24H_EVERY = dt.timedelta(hours=1)
NBA_VALUE_24H_READS = 8
NBA_FROM, NBA_TO = 90, 20                # minutes before tip-off (nba_rules.WINDOW_MIN)
SOCCER_FROM, SOCCER_TO = 90, 20          # minutes before kickoff (soccer_rules.WINDOW_MIN)
# soccer_rules.SERIES: ESPN league -> Kalshi match total series. Copied, not imported, so this
# module stays light on the VPS; test_soccer_rules.py checks the two agree.
SOCCER_SERIES = {
    "Premier League": "KXEPLTOTAL", "La Liga": "KXLALIGATOTAL", "Bundesliga": "KXBUNDESLIGATOTAL",
    "Serie A": "KXSERIEATOTAL", "Ligue 1": "KXLIGUE1TOTAL", "Eredivisie": "KXEREDIVISIETOTAL",
    "Scottish Premiership": "KXSCOTTISHPREMTOTAL", "MLS": "KXMLSTOTAL",
    "Saudi Pro League": "KXSAUDIPLTOTAL", "Turkish Super Lig": "KXSUPERLIGTOTAL",
    "Champions League": "KXUCLTOTAL", "UEFA Nations League": "KXUEFANLTOTAL",
}
# soccer_rules.BTTS_SERIES (Group BTTS, 2026-10-17), copied for the same reason.
SOCCER_BTTS_SERIES = {
    "Premier League": "KXEPLBTTS", "La Liga": "KXLALIGABTTS", "Bundesliga": "KXBUNDESLIGABTTS",
    "Serie A": "KXSERIEABTTS", "Ligue 1": "KXLIGUE1BTTS", "Eredivisie": "KXEREDIVISIEBTTS",
    "Primeira Liga": "KXLIGAPORTUGALBTTS", "Scottish Premiership": "KXSCOTTISHPREMBTTS",
    "MLS": "KXMLSBTTS", "Saudi Pro League": "KXSAUDIPLBTTS", "Turkish Super Lig": "KXSUPERLIGBTTS",
    "Champions League": "KXUCLBTTS", "Europa League": "KXUELBTTS", "UEFA Nations League": "KXUEFANLBTTS",
}
# soccer_team_rules.SERIES: ESPN league -> Kalshi team-total series. Copied for the same reason;
# test_soccer_team_rules.py checks the two agree.
SOCCER_TEAM_SERIES = {
    "Premier League": "KXEPLTEAMTOTAL", "La Liga": "KXLALIGATEAMTOTAL",
    "Bundesliga": "KXBUNDESLIGATEAMTOTAL", "Serie A": "KXSERIEATEAMTOTAL",
    "Ligue 1": "KXLIGUE1TEAMTOTAL", "MLS": "KXMLSTEAMTOTAL",
    "Champions League": "KXUCLTEAMTOTAL", "Europa League": "KXUELTEAMTOTAL",
}
# sa_o15.LEAGUES (Argentina & Brasileirão over 1.5, 2026-10-18), copied for the same reason;
# test_sa_o15.py checks the two agree. The tracker logs no quotes for these series, so on the VPS
# their kickoffs come from the schedule sa_o15.py writes into its own ledger on every run.
SOCCER_SA_SERIES = {"Liga Profesional": "KXARGPREMDIVTOTAL", "Brasileirão": "KXBRASILEIROTOTAL"}
# btts_sa.LEAGUES (Brazil and Argentina BTTS YES, 2026-11-16), copied for the same reason; test_btts_sa.py checks the two agree.
# Its kickoffs come from the schedule btts_sa.py writes into its own ledger on every run (the tracker logs no quotes for these series).
SOCCER_BTTS_SA_SERIES = {"Liga Profesional": "KXARGPREMDIVBTTS", "Brasileirão": "KXBRASILEIROBTTS"}
# The Eastern day sa_o15's last row retired (sa_o15.RETIRED, 2026-11-03), copied; test_sa_o15.py checks the two agree.
SOCCER_SA_RETIRED_ON = "2026-11-03"
CT = ZoneInfo("America/Chicago")
FTTS_DAY = ((9, 0), (10, 30))
LINEUP_FROM, LINEUP_TO = 60, 15          # minutes before kickoff
LINEUP_EVERY = dt.timedelta(minutes=20)  # two reads fit before the last-ask cut-off
EVERY_DAY = tuple(range(7))
WEEKDAYS = (0, 1, 2, 3, 4)
# The Daily lanes' supported closes, the clocks daily_track.window_reason verifies.
DAILY_CLOSES = (
    ("econ_daily", "AAA gas", (23, 59), EVERY_DAY),
    ("econ_daily", "Diesel", (1, 59), EVERY_DAY),
    ("finance_daily", "Treasury yields", (15, 30), WEEKDAYS),
    ("finance_daily", "S&P 500 / Nasdaq-100", (16, 0), WEEKDAYS),
)
# The near-certain YES lane (2026-10-20) enters 75 to 45 minutes before the 23:59 ET close that
# AAA national gas and, since 2026-10-18, diesel both settle on. Its NO twin uses the 2-3.5h
# econ_daily window above. Reads every 10 minutes; the VPS asks every 15, so a window gets two.
NC_YES_CLOSE = (23, 59)
NC_YES_FROM, NC_YES_TO = 75, 45          # minutes before the close (daily_track.NC_LANES)
NC_YES_EVERY = dt.timedelta(minutes=10)
NC_YES_LAST_ASK = dt.timedelta(minutes=5)
assert (S.CRYPTO_FAV_MIN_H, S.CRYPTO_FAV_MAX_H) == (MIN_H, MAX_H)
assert (S.COMMOD_FAV_MIN_H, S.COMMOD_FAV_MAX_H) == (MIN_H, MAX_H)
# The near-certain lanes' last-hour window: 75 to 45 minutes before the close. Thirty minutes
# hold three reads only 10 minutes apart, and the last is asked for 5 minutes before the end.
NC_FROM, NC_TO = S.COMMOD_NC_FROM_MIN, S.COMMOD_NC_TO_MIN
NC_EVERY = dt.timedelta(minutes=10)
NC_LAST_ASK = dt.timedelta(minutes=5)


def _window(lane, label, close, series=()):
    return dict(lane=lane, label=label, series=tuple(series), close=close,
                start=close - dt.timedelta(hours=MAX_H), end=close - dt.timedelta(hours=MIN_H))


def _load_ledger(ledger):
    if ledger is not None:
        return ledger
    try:
        with open(os.path.join(ROOT, "data", "sandbox_ledger.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ftts_kickoffs(now, ledger=None):
    """Distinct first-to-score kickoffs within the next day, from the baseline's logged legs."""
    out = set()
    for q in (_load_ledger(ledger).get("quotes") or []):
        if q.get("sport") != "soccer_ftts" or not q.get("start"):
            continue
        try:
            ko = dt.datetime.fromisoformat(str(q["start"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now - dt.timedelta(hours=2) <= ko <= now + dt.timedelta(days=1):
            out.add(ko.astimezone(dt.timezone.utc))
    return sorted(out)


def ftts_windows(now, ledger=None):
    """The No lanes' daily pick window and one lineup window per kickoff, in UTC."""
    out = []
    local = now.astimezone(CT)
    for day in (local.date(), local.date() + dt.timedelta(days=1)):
        (h0, m0), (h1, m1) = FTTS_DAY
        start = dt.datetime(day.year, day.month, day.day, h0, m0, tzinfo=CT).astimezone(dt.timezone.utc)
        end = dt.datetime(day.year, day.month, day.day, h1, m1, tzinfo=CT).astimezone(dt.timezone.utc)
        out.append(dict(lane="ftts_no", label=f"First to score NO picks {day}", series=(),
                        close=end, start=start, end=end, every=READ_EVERY, last_ask=dt.timedelta(0),
                        day=day.isoformat()))
    for ko in ftts_kickoffs(now, ledger):
        out.append(dict(lane="ftts_lineup_lag", label=f"Lineup lag {ko:%H:%M}Z kickoff", series=(),
                        close=ko, start=ko - dt.timedelta(minutes=LINEUP_FROM),
                        end=ko - dt.timedelta(minutes=LINEUP_TO), every=LINEUP_EVERY))
    return out


def nba_tips(now, games=None):
    """Tip-offs of labelled, unplayed NBA games within the next day (data/nba_pace.json)."""
    if games is None:
        try:
            with open(os.path.join(ROOT, "data", "nba_pace.json")) as f:
                games = json.load(f).get("games") or []
        except (OSError, ValueError):
            return []
    out = set()
    for g in games:
        if g.get("completed") or g.get("skipped") or not g.get("start"):
            continue
        try:
            t = dt.datetime.fromisoformat(str(g["start"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        if now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(days=1):
            out.add(t.astimezone(dt.timezone.utc))
    return sorted(out)


def nba_windows(now, games=None):
    """One NBA label-rules window per tip-off: 90 to 20 minutes before, read every 30 minutes."""
    return [dict(lane="nba_rules", label=f"NBA rules {t:%H:%M}Z tip", series=(), close=t,
                 start=t - dt.timedelta(minutes=NBA_FROM), end=t - dt.timedelta(minutes=NBA_TO),
                 every=READ_EVERY) for t in nba_tips(now, games)]


def _when(v):
    try:
        t = dt.datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t.astimezone(dt.timezone.utc) if t.tzinfo else None


def _fixtures_cache():
    try:
        with open(os.path.join(ROOT, "data", "streaks_raw.json")) as f:
            return json.load(f).get("fixtures") or []
    except (OSError, ValueError):
        return []


def soccer_kickoffs(now, fixtures=None, ledger=None, series_map=None):
    """Kickoffs within the next day of unplayed matches in the soccer rules' leagues.

    From the ESPN fixtures cache (data/streaks_raw.json) when there is one. The VPS clone has
    no cache (it is not committed), so the tracker's own goals_market quotes, which log every
    Kalshi match total and team total with ESPN's kickoff, fill in from data/sandbox_ledger.json,
    and its btts_market quotes do the same for the BTTS series (Group BTTS). Quotes are read by
    event or, when they carry none, by market id. Tests pass `fixtures` (and `ledger`) and read
    neither file. `series_map` narrows it to one lane's league -> series map (the team-scoring
    rules); without it the total-goals and BTTS maps both count."""
    if series_map is None:
        maps = {"goals_market": SOCCER_SERIES, "btts_market": SOCCER_BTTS_SERIES}
    else:
        maps = {"goals_market": series_map}
    starts = []
    if fixtures is None:
        fixtures = _fixtures_cache()
        series = {src: tuple(s + "-" for s in mp.values()) for src, mp in maps.items()}
        for q in (_load_ledger(ledger).get("quotes") or []):
            tag = str(q.get("event") or q.get("market_id") or "")
            if q.get("source") in series and tag.startswith(series[q["source"]]):
                starts.append(q.get("start"))
    for f in fixtures:
        if not f.get("played") and any(f.get("league") in mp for mp in maps.values()):
            starts.append(f.get("kickoff"))
    out = set()
    for v in starts:
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(days=1):
            out.add(t)
    return sorted(out)


def _sa_schedule():
    try:
        with open(os.path.join(ROOT, "data", "sa_o15_ledger.json")) as f:
            return json.load(f).get("schedule") or []
    except (OSError, ValueError):
        return []


def sa_kickoffs(now, fixtures=None):
    """Kickoffs within the next day in Argentina and the Brasileirão (sa_o15, 2026-10-18).

    From the fixtures passed in (tests) or, live, the ESPN cache plus sa_o15's own schedule. None once the lane is
    retired (both rows, 2026-11-03): it enters nothing new, and its open entries settle on the soccer rules' runs."""
    if now.astimezone(ET).date().isoformat() >= SOCCER_SA_RETIRED_ON:
        return []
    starts = []
    if fixtures is None:
        fixtures = _fixtures_cache()
        starts += _sa_schedule()
    starts += [f.get("kickoff") for f in fixtures if not f.get("played") and f.get("league") in SOCCER_SA_SERIES]
    out = set()
    for v in starts:
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(days=1):
            out.add(t)
    return sorted(out)


def _btts_schedule():
    try:
        with open(os.path.join(ROOT, "data", "btts_sa_ledger.json")) as f:
            return json.load(f).get("schedule") or []
    except (OSError, ValueError):
        return []


def btts_kickoffs(now, fixtures=None):
    """Kickoffs within the next day in Argentina and the Brasileirao for the BTTS YES paper row (btts_sa, 2026-11-16).

    From the fixtures passed in (tests) or, live, the ESPN cache plus btts_sa's own schedule."""
    starts = []
    if fixtures is None:
        fixtures = _fixtures_cache()
        starts += _btts_schedule()
    starts += [f.get("kickoff") for f in fixtures if not f.get("played") and f.get("league") in SOCCER_BTTS_SA_SERIES]
    out = set()
    for v in starts:
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(days=1):
            out.add(t)
    return sorted(out)


def soccer_windows(now, fixtures=None, ledger=None):
    """One soccer label-rules window per kickoff: 90 to 20 minutes before, read every 30 minutes.

    The same stamp serves sa_o15's and btts_sa's Argentine and Brazilian matches (soccer-rules.yml runs them)."""
    kicks = sorted(set(soccer_kickoffs(now, fixtures, ledger)) | set(sa_kickoffs(now, fixtures))
                   | set(btts_kickoffs(now, fixtures)))
    return [dict(lane="soccer_rules", label=f"Soccer rules {t:%H:%M}Z kickoff", series=(), close=t,
                 start=t - dt.timedelta(minutes=SOCCER_FROM), end=t - dt.timedelta(minutes=SOCCER_TO),
                 every=READ_EVERY) for t in kicks]


# Club 82 (club82.py, 2026-11-24): its entry read is 30-60 minutes before kickoff. A stamp is asked for at the VPS's 15-minute runs, and the workflow
# starts a few minutes later, so the stamp window is 58-40 minutes before: any 15-minute run inside it starts the workflow at a lead of 30-58.
CLUB82_LEAGUES = ("Premier League", "La Liga", "Serie A", "Bundesliga", "Ligue 1", "Champions League")
CLUB82_SERIES = {k: SOCCER_SERIES[k] for k in CLUB82_LEAGUES}
CLUB82_FROM, CLUB82_TO = 58, 40
CLUB82_EVERY = dt.timedelta(minutes=9)
# Club 90 (nba_qlines.py, 2026-11-24): its read is 15-40 minutes before a tip: stamps 40-22 minutes before, so the run starts at a lead of 15-40.
QLINES_FROM, QLINES_TO = 40, 22
QLINES_EVERY = dt.timedelta(minutes=9)


def _schedule_times(now, values, ahead=dt.timedelta(days=1)):
    out = set()
    for v in values or ():
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + ahead:
            out.add(t)
    return out


def club_eighty_two_windows(now, fixtures=None, ledger=None, schedule=None):
    """One Club 82 window per kickoff in its six competitions: from the tracker's quotes (or the fixtures handed in) and from the schedule the
    lane's own ledger carries. `schedule` None (tests, the plain listing) adds none."""
    kicks = set(soccer_kickoffs(now, fixtures, ledger, CLUB82_SERIES)) | _schedule_times(now, schedule)
    return [dict(lane="club82", label=f"Club 82 {t:%H:%M}Z kickoff", series=(), close=t,
                 start=t - dt.timedelta(minutes=CLUB82_FROM), end=t - dt.timedelta(minutes=CLUB82_TO),
                 every=CLUB82_EVERY, last_ask=dt.timedelta(0), reads=2) for t in sorted(kicks)]


def nba_qlines_windows(now, games=None, schedule=None):
    """One Club 90 window per NBA tip: the pace file's games (`games`) and the lane's own schedule. Both None (tests, the plain listing) means none."""
    tips = set(nba_tips(now, games)) if games is not None else set()
    tips |= _schedule_times(now, schedule)
    return [dict(lane="nba_qlines", label=f"Club 90 {t:%H:%M}Z tip", series=(), close=t,
                 start=t - dt.timedelta(minutes=QLINES_FROM), end=t - dt.timedelta(minutes=QLINES_TO),
                 every=QLINES_EVERY, last_ask=dt.timedelta(0), reads=2) for t in sorted(tips)]


def soccer_team_windows(now, fixtures=None, ledger=None):
    """One team-scoring rules window per kickoff in the team rules' leagues, same timing."""
    return [dict(lane="soccer_team_rules", label=f"Team rules {t:%H:%M}Z kickoff", series=(), close=t,
                 start=t - dt.timedelta(minutes=SOCCER_FROM), end=t - dt.timedelta(minutes=SOCCER_TO),
                 every=READ_EVERY) for t in soccer_kickoffs(now, fixtures, ledger, SOCCER_TEAM_SERIES)]


def fights_windows(now):
    """The fights lanes read once an hour, every hour (fights.yml)."""
    h = now.replace(minute=0, second=0, microsecond=0)
    return [dict(lane="fights", label=f"Fights {h:%H}:00Z", series=(), close=h + dt.timedelta(hours=1),
                 start=h, end=h + dt.timedelta(hours=1), every=dt.timedelta(hours=1), last_ask=dt.timedelta(0))]


def swing15_windows(now):
    """The 15-Minute Swing tracker reads once an hour, every hour (swing15.yml)."""
    h = now.replace(minute=0, second=0, microsecond=0)
    return [dict(lane="swing15", label=f"15-min Swing {h:%H}:00Z", series=(), close=h + dt.timedelta(hours=1),
                 start=h, end=h + dt.timedelta(hours=1), every=dt.timedelta(hours=1), last_ask=dt.timedelta(0))]


def earnings_news_windows(now):
    """The Earnings & news calls lane reads once an hour, every hour (earnings-news.yml)."""
    h = now.replace(minute=0, second=0, microsecond=0)
    return [dict(lane="earnings_news", label=f"Earnings news {h:%H}:00Z", series=(), close=h + dt.timedelta(hours=1),
                 start=h, end=h + dt.timedelta(hours=1), every=dt.timedelta(hours=1), last_ask=dt.timedelta(0))]


def jobless_windows(now):
    """The jobless claims lane reads hourly from 07:30 to 11:30 ET (four reads) on Wednesdays and Thursdays, Eastern time, so a
    DST change or a holiday-week Wednesday release needs nothing (jobless-claims.yml)."""
    day = now.astimezone(ET).date()
    if day.weekday() not in (2, 3):
        return []
    at = lambda h, m: dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET).astimezone(dt.timezone.utc)  # noqa: E731
    return [dict(lane="jobless", label=f"Jobless claims {day:%a %b %d}", series=(), close=at(8, 30), start=at(7, 30),
                 end=at(11, 30), every=dt.timedelta(hours=1), reads=4, last_ask=dt.timedelta(0))]


def climate_windows(now):
    """The weather lanes read in the 22:00-22:50 ET window, every 15 minutes (four reads), Eastern time so a DST change needs nothing
    (climate-lanes.yml). The engine skips a city it already holds for the night, so a repeat read adds nothing; the lag is logged."""
    day = now.astimezone(ET).date()
    at = lambda h, m: dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET).astimezone(dt.timezone.utc)  # noqa: E731
    return [dict(lane="climate", label=f"Weather lanes {day:%a %b %d}", series=(), close=at(23, 0), start=at(22, 0),
                 end=at(22, 50), every=dt.timedelta(minutes=15), reads=4, last_ask=dt.timedelta(0))]


# lane -> (ledger files that hold its picks, entry lanes whose own run settles anyway). A settle read is asked only while a STARTED
# pick is open in one of the ledgers and none of the entry windows is open (an entry run settles too).
SETTLE_LANES = {
    "soccer_rules_settle": (("soccer_rules_ledger.json", "contender_overs_ledger.json", "sa_o15_ledger.json", "btts_sa_ledger.json", "flipped_unders_ledger.json", "fav_one_nil_ledger.json", "quiet_first_half_ledger.json"), ("soccer_rules",)),
    "soccer_team_rules_settle": (("soccer_team_rules_ledger.json",), ("soccer_team_rules",)),
    "nba_rules_settle": (("nba_rules_ledger.json",), ("nba_rules",)),
    "nba_value_settle": (("nba_value_ledger.json",), ("nba_value",)),
    "climate_settle": (("climate_lanes_ledger.json",), ("climate",)),
    "club82_settle": (("club82_ledger.json",), ("club82",)),
    "nba_qlines_settle": (("nba_qlines_ledger.json",), ("nba_qlines",)),
}


def _open_started(path, now):
    """True when the ledger holds a pick (or weather row) that is open and has started, or whose start is unknown."""
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return False
    if "rows" in d and "rules" not in d:                      # the weather ledger: a row settles once its day has ended
        today = now.astimezone(ET).date().isoformat()
        return any(r.get("status") == "open" and str(r.get("day") or "") < today for r in d.get("rows") or [])
    for lane in (d.get("rules") or {}).values():
        for p in lane.get("picks") or []:
            if p.get("status") != "open":
                continue
            t = _when(p["start"]) if p.get("start") else None
            if t is None or t <= now:
                return True
    return False


def settle_open(now, root=None):
    """{lane: True} for every settle lane with a started open pick. Only main() calls this (it reads the ledgers)."""
    base = os.path.join(root or ROOT, "data")
    return {lane: any(_open_started(os.path.join(base, f), now) for f in files) for lane, (files, _) in SETTLE_LANES.items()}


def settle_windows(now, settle=None):
    """One read this hour for every settle lane whose ledger holds a started open pick. `settle` None (tests, the plain listing) means none."""
    h = now.replace(minute=0, second=0, microsecond=0)
    return [dict(lane=lane, label=f"{lane.replace('_', ' ')} {h:%H}:00Z", series=(), close=h + dt.timedelta(hours=1), start=h,
                 end=h + dt.timedelta(hours=1), every=dt.timedelta(hours=1), last_ask=dt.timedelta(0))
            for lane, on in sorted((settle or {}).items()) if on]


def soccer_p4_windows(now):
    """The soccer phase-4 WATCH lanes read once an hour, every hour (soccer-p4.yml)."""
    h = now.replace(minute=0, second=0, microsecond=0)
    return [dict(lane="soccer_p4", label=f"Soccer p4 {h:%H}:00Z", series=(), close=h + dt.timedelta(hours=1),
                 start=h, end=h + dt.timedelta(hours=1), every=dt.timedelta(hours=1), last_ask=dt.timedelta(0))]


def tennis_starts(now):
    """Valid ATP singles starts in the next day (tennis_atp_low_over, 2026-10-21), read live.

    ESPN's ATP scoreboard is read here directly (one request a day-page, stdlib only) because a
    tennis start moves through the day as the order of play runs; the schedule the lane writes into
    its own ledger is the fallback when ESPN cannot be read. Only main() calls this, so windows()
    and the tests never touch the network."""
    import tennis_totals as TT
    try:
        starts = TT.schedule(TT.espn_matches(now), now)
    except Exception:                                           # noqa: BLE001
        try:
            with open(TT.PATH) as f:
                starts = json.load(f).get("schedule") or []
        except (OSError, ValueError):
            starts = []
    out = set()
    for v in starts:
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(days=1):
            out.add(t)
    return sorted(out)


def tennis_windows(now, starts=None):
    """One window per distinct ATP start: 45 to 15 minutes before, read every 15 minutes.

    The last ask is 10 minutes before the window ends, so a read lands by K-15 with the run's own
    start-up time. `starts` None (tests, the plain listing) means no tennis windows. The lane was
    retired 2026-10-29, so it asks for no more reads: its hourly run only settles what is open."""
    import tennis_totals as TT
    if TT.retired(now):
        return []
    return [dict(lane="tennis_totals", label=f"ATP totals {t:%H:%M}Z start", series=(), close=t,
                 start=t - dt.timedelta(minutes=TENNIS_FROM), end=t - dt.timedelta(minutes=TENNIS_TO),
                 every=TENNIS_EVERY, last_ask=TENNIS_LAST_ASK) for t in (starts or ())]


def nfl_kickoffs(now, path=None):
    """NFL kickoffs in the next day, from the schedule nfl_tt.py writes into its own ledger.

    NFL kickoffs are set days ahead, and the lane's hourly run refreshes the schedule from ESPN,
    so the VPS reads the committed ledger and makes no request of its own. Only main() calls
    this, so windows() and the tests never read the file."""
    try:
        with open(path or os.path.join(ROOT, "data", "nfl_tt_ledger.json")) as f:
            starts = json.load(f).get("schedule") or []
    except (OSError, ValueError):
        starts = []
    out = set()
    for v in starts:
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(days=1):
            out.add(t)
    return sorted(out)


def nfl_windows(now, kickoffs=None):
    """One window per distinct NFL kickoff: 75 to 45 minutes before, read every 15 minutes.

    The last ask is 10 minutes before the window ends, so a read lands by K-45 with the run's
    own start-up time. `kickoffs` None (tests, the plain listing) means no NFL windows."""
    return [dict(lane="nfl_tt", label=f"NFL team totals {t:%H:%M}Z kickoff", series=(), close=t,
                 start=t - dt.timedelta(minutes=NFL_FROM), end=t - dt.timedelta(minutes=NFL_TO),
                 every=NFL_EVERY, last_ask=NFL_LAST_ASK) for t in (kickoffs or ())]


NBA_VALUE_RETIRED = True             # 2026-12-04: the value lanes and the ladder tracker collect nothing


def nba_value_tips(now, path=None):
    """NBA tips in the next 27 hours, from the schedule nba_value.py writes into its own ledger.

    The lane's hourly run refreshes the schedule from ESPN, so the VPS reads the committed ledger
    and makes no request of its own. Only main() calls this, so windows() and the tests never read
    the file. Retired 2026-12-04 with the ladder tracker (nba-value.yml is manual only).

    2026-12-12: the same stamp (data/nba_value_window/request.txt) is also what starts the NBA Spotter's pre-game read (nba-spotter.yml
    listens to that path); retiring the value tips on Dec 4 stopped the stamp and the Spotter read no game Dec 7-12. While the value
    lanes are retired, the tips come from the NBA pace file (nba_pace.json, still refreshed for Club 90), so the stamp keeps the Spotter
    reading. Plumbing only: no rule, model or record change."""
    if NBA_VALUE_RETIRED and path is None:
        return nba_tips(now)
    try:
        with open(path or os.path.join(ROOT, "data", "nba_value_ledger.json")) as f:
            starts = json.load(f).get("schedule") or []
    except (OSError, ValueError):
        starts = []
    out = set()
    for v in starts:
        t = _when(v) if v else None
        if t and now - dt.timedelta(hours=2) <= t <= now + dt.timedelta(hours=27):
            out.add(t)
    return sorted(out)


def nba_value_windows(now, tips=None):
    """Two windows per distinct NBA tip: 90 to 60 minutes before (every 15 minutes) and 26 to 18
    hours before (every hour, up to 8 reads). `tips` None (tests, the plain listing) means none."""
    out = []
    for t in tips or ():
        a, b = NBA_VALUE_1H
        out.append(dict(lane="nba_value", label=f"NBA {'Spotter read' if NBA_VALUE_RETIRED else 'value 1h'} {t:%H:%M}Z tip", series=(), close=t,
                        start=t - dt.timedelta(minutes=a), end=t - dt.timedelta(minutes=b),
                        every=NBA_VALUE_1H_EVERY, last_ask=NBA_VALUE_1H_LAST_ASK))
        if NBA_VALUE_RETIRED:                    # 2026-12-12: only the 1h stamp (the Spotter's K-75 read); the value lanes' 24h read is retired
            continue
        a, b = NBA_VALUE_24H
        out.append(dict(lane="nba_value", label=f"NBA value 24h {t:%H:%M}Z tip", series=(), close=t,
                        start=t - dt.timedelta(minutes=a), end=t - dt.timedelta(minutes=b),
                        every=NBA_VALUE_24H_EVERY, last_ask=LAST_ASK, reads=NBA_VALUE_24H_READS, early=True))
    return out


CHAOS_AT = (4, 0)                        # ET: after the late games settle
CHAOS_EVERY = dt.timedelta(minutes=30)


def chaos_windows(now):
    """One window a night, 04:00-05:30 ET, read up to three times 30 minutes apart (a replay only does
    the events that have settled since the last one, so a repeat read is cheap)."""
    et = now.astimezone(ET)
    out = []
    for day in (et.date() - dt.timedelta(days=1), et.date(), et.date() + dt.timedelta(days=1)):
        start = dt.datetime(day.year, day.month, day.day, *CHAOS_AT, tzinfo=ET).astimezone(dt.timezone.utc)
        out.append(dict(lane="chaos", label=f"Chaos replay {day}", series=(), close=start + dt.timedelta(hours=2),
                        start=start, end=start + dt.timedelta(minutes=90), every=CHAOS_EVERY))
    return out


def ftts_day_full(day, ledger=None):
    """True once every LIVE No lane holds FTTS_NO_PICKS bets for that Central day.

    A retired lane (ftts_no_60_70, 2026-10-24) logs nothing, so counting it would keep the
    window open all morning for a lane that can never fill."""
    n = {k: 0 for k in ("ftts_no_70_80", "ftts_no_60_70")
         if "soccer_ftts" in (S.SOURCES.get(k) or {}).get("sports", ())}
    if not n:
        return True
    for q in (_load_ledger(ledger).get("quotes") or []):
        if q.get("source") in n and q.get("bet") and q.get("date") == day:
            n[q["source"]] += 1
    return all(v >= S.FTTS_NO_PICKS for v in n.values())


def windows(now, ledger=None, games=None, fixtures=None, tennis=None, nfl=None, nba_value=None, settle=None, schedules=None):
    """Every lane's windows whose close is within a day of `now`, soonest start first. UTC."""
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    et = now.astimezone(ET)
    out = []
    for day in (et.date() - dt.timedelta(days=1), et.date(), et.date() + dt.timedelta(days=1)):
        close = dt.datetime(day.year, day.month, day.day, S.CRYPTO_FAV_CLOSE_ET, 0, tzinfo=ET)
        out.append(_window("crypto_fav_band", "Crypto 17:00 ET", close, S.COINS))
        groups = {}
        for series in S.COMMOD_FAV_SERIES:
            groups.setdefault(S.commod_fav_close_et(series), []).append(series)
        for (h, m), series in sorted(groups.items()):
            if not S.commod_fav_trading_day(day, series[0]):
                continue
            close = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET)
            out.append(_window("commod_fav_band", f"Commodities {h:02d}:{m:02d} ET", close, series))
            out.append(dict(lane="commod_nc", label=f"Commodities last hour {h:02d}:{m:02d} ET",
                            series=tuple(series), close=close,
                            start=close - dt.timedelta(minutes=NC_FROM),
                            end=close - dt.timedelta(minutes=NC_TO),
                            every=NC_EVERY, last_ask=NC_LAST_ASK))
        for lane, label, (h, m), weekdays in DAILY_CLOSES:
            if day.weekday() not in weekdays:
                continue
            close = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=ET)
            out.append(_window(lane, f"{label} {h:02d}:{m:02d} ET", close))
        close = dt.datetime(day.year, day.month, day.day, *NC_YES_CLOSE, tzinfo=ET)
        out.append(dict(lane="econ_nc_yes", label="Near-certain YES (gas, diesel) 23:59 ET", series=(),
                        close=close, start=close - dt.timedelta(minutes=NC_YES_FROM),
                        end=close - dt.timedelta(minutes=NC_YES_TO), every=NC_YES_EVERY,
                        last_ask=NC_YES_LAST_ASK))
    out = [dict(w, close=w["close"].astimezone(dt.timezone.utc),
                start=w["start"].astimezone(dt.timezone.utc),
                end=w["end"].astimezone(dt.timezone.utc)) for w in out]
    out += ftts_windows(now, ledger)
    out += nba_windows(now, games)
    out += soccer_windows(now, fixtures, ledger)
    out += soccer_team_windows(now, fixtures, ledger)
    out += fights_windows(now)
    out += soccer_p4_windows(now)
    out += swing15_windows(now)
    out += earnings_news_windows(now)
    out += jobless_windows(now)
    out += climate_windows(now)
    out += tennis_windows(now, tennis)
    # nfl_windows (2026-10-21) stopped 2026-11-11: every NFL lane is retired.
    out += nba_value_windows(now, nba_value)
    out += chaos_windows(now)
    out += club_eighty_two_windows(now, fixtures, ledger, (schedules or {}).get("club82"))
    out += nba_qlines_windows(now, games, (schedules or {}).get("nba_qlines"))
    # A settle read is redundant while one of the lane's entry windows is open: that run settles too.
    in_entry = {w["lane"] for w in out if w["start"] <= now <= w["end"]}
    out += [w for w in settle_windows(now, settle) if not (set(SETTLE_LANES[w["lane"]][1]) & in_entry)]
    return sorted(out, key=lambda w: (w["start"], w["lane"]))


def _close_token(close):
    """'26OCT1317' for a 17:00 ET close on 2026-10-13: the token the ladder tickers carry."""
    et = close.astimezone(ET)
    return f"{et:%y}{et.strftime('%b').upper()}{et:%d}{et:%H}"


# The lanes one window reads for (2026-10-18). The crypto window serves four sibling lanes
# (Yes and No, 0.70-0.80 and 0.60-0.70); a later read is skipped only once a series holds an
# entry in EVERY one of them, so the Yes lane filling first never cuts off the No lanes' reads.
WINDOW_LANES = {
    "crypto_fav_band": ("crypto_fav_band", "crypto_fav_band_below", "crypto_fav_band_60",
                        "crypto_fav_band_below_60", "crypto_fav_band_v2"),
    "commod_fav_band": ("commod_fav_band",),
    "commod_nc": S.COMMOD_NC_LANES,
}


def entered_series(lane, close, ledger=None):
    """Series holding an entry for this close in every lane the window serves (crypto, commodities)."""
    if lane not in WINDOW_LANES:
        return set()
    if ledger is None:
        try:
            with open(os.path.join(ROOT, "data", "sandbox_ledger.json")) as f:
                ledger = json.load(f)
        except (OSError, ValueError):
            return set()
    token = _close_token(close)
    # Only the lanes still logging (2026-11-03): a retired sibling enters nothing, so waiting on it would never skip a read.
    names = [n for n in WINDOW_LANES[lane] if n not in S.SOURCES or S.SOURCES[n].get("sports")] or list(WINDOW_LANES[lane])
    got = {name: set() for name in names}
    for q in (ledger.get("quotes") or []) + (ledger.get("_archive") or []):
        if q.get("source") not in got or not q.get("bet"):
            continue
        parts = str(q.get("market_id") or "").split("-")
        if len(parts) >= 2 and parts[1].startswith(token[:7]):
            got[q["source"]].add(parts[0])
    return set.intersection(*got.values())


def due(now, ledger=None, games=None, fixtures=None, tennis=None, nfl=None, nba_value=None, settle=None, schedules=None):
    """[(window, read number)] for every read to ask for at `now`."""
    out = []
    for w in windows(now, ledger, games, fixtures, tennis, nfl, nba_value, settle, schedules):
        if not (w["start"] <= now <= w["end"] - w.get("last_ask", LAST_ASK)):
            continue
        k = int((now - w["start"]) / w.get("every", READ_EVERY))
        if k >= w.get("reads", READS):
            continue
        if w["series"] and set(w["series"]) <= entered_series(w["lane"], w["close"], ledger):
            continue                       # every series already entered: nothing left to read for
        if w["lane"] == "ftts_no" and ftts_day_full(w["day"], ledger):
            continue                       # both No lanes already hold their five for the day
        out.append((w, k + 1))
    return out


def stamp_lines(now, ledger=None, games=None, fixtures=None, tennis=None, nfl=None, nba_value=None, settle=None, schedules=None):
    """{stamp file: stamp text} for the reads due now. One file can serve several windows."""
    lines = {}
    for w, k in due(now, ledger, games, fixtures, tennis, nfl, nba_value, settle, schedules):
        text = f"{w['lane']}{' 24h' if w.get('early') else ''} {w['close'].isoformat()} read {k}"
        path = STAMP[w["lane"]]
        lines[path] = "\n".join(sorted(set((lines.get(path) or "").splitlines()) | {text})).strip()
    return lines


def own_schedules(now):
    """The kickoffs and tips the new lanes carry in their own ledgers, plus the NBA pace file's games (Club 90). Only main() reads the files."""
    def sched(name):
        try:
            with open(os.path.join(ROOT, "data", name)) as f:
                return json.load(f).get("schedule") or []
        except (OSError, ValueError):
            return []
    pace = [t.isoformat() for t in nba_tips(now)]
    return {"club82": sched("club82_ledger.json"), "nba_qlines": sched("nba_qlines_ledger.json") + pace}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    now = dt.datetime.now(dt.timezone.utc)
    if "--due" in argv:
        for path, text in sorted(stamp_lines(now, tennis=tennis_starts(now), nfl=nfl_kickoffs(now), schedules=own_schedules(now),
                                                       nba_value=nba_value_tips(now), settle=settle_open(now)).items()):
            print(f"{path}\t{text.replace(chr(10), ' | ')}")
        return 0
    for w in windows(now):
        if w["end"] < now - dt.timedelta(hours=6):
            continue
        print(f"{w['lane']:16} {w['label']:32} window {w['start'].astimezone(ET):%a %H:%M}-"
              f"{w['end'].astimezone(ET):%H:%M} ET  close {w['close'].astimezone(ET):%H:%M} ET")
    print("due now:", [f"{w['lane']} read {k}" for w, k in due(now)] or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
