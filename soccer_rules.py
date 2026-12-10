"""Soccer label rules (2026-10-17): 21 total-goals and 3 BTTS Sandbox paper lanes on Kalshi.

Registered by Olu on 674 matches, Aug 1 - Oct 17 2026, across 12 leagues and the Nations League
(research session 2026-10-17, memory soccer-totals-label-angles). Each team carries a label from
its last 10 COMPETITIVE matches before kickoff (ESPN, data/streaks_raw.json, only games already
played): O+ when it scores per match at least its league's mean goals per team, else O-; D+ when
it concedes at least that mean, else D-. The league mean is over the league's last 400
team-games before kickoff. Fewer than 6 prior matches, or fewer than 40 league team-games,
means no label and no entry. Label pairs are UNORDERED: home and away either way round, and
"v an O+ opponent" means the other team's O label is O+.

Paper only, at the Kalshi price with the 7% fee, settled on Kalshi's own result. Nothing here
is in Production and nothing is placed. One frozen entry per rule per match, taken 90 to 20
minutes before kickoff, inside the rule's price range, spread 5c or less. Over N buys YES at
the ask; Under N buys NO at 1 - the YES bid.

Group A — strong (repeats across leagues, or z >= +2)
  A1  MLS               O-D- v O-D+              Under 3.5  NO  50-75c   20/24, +30%, z +2.12
  A2  Bundesliga        O+D- v O+D-              Over 3.5   YES <=60c    8/8, +77%, z +2.63
  A3  La Liga           O-D- v O-D+              Under 3.5  NO  70-85c   8/8, +27%
  A4  Saudi Pro League  O+D- v O+D-              Over 2.5   YES <=75c    5/5, +42%
  A5  Nations League    either team O-           Under 3.5  NO  65-85c   39/41
  A6  Premier League    an O-D- team v an O+     Under 2.5  NO  <=55c    10/11
  A7  Champions League  either team O+D-         Over 3.5   YES <=55c    10/13
Group B — supported but thin
  B1  MLS               O-D+ v O-D+              Under 3.5  NO  45-70c
  B2  La Liga           O-D+ v O+D-              Over 3.5   YES <=45c
  B3  Eredivisie        an O+D- team v a D-      Over 3.5   YES <=55c
  B4  Scottish Prem     either team O-D-         Under 3.5  NO  60-75c
  B5  Premier League    O+D- v O+D-              Over 2.5   YES <=65c
  B6  Ligue 1           O+D- v O+D-              Over 2.5   YES <=75c
Group C — borderline (one league, z +1 to +1.9)
  C1  MLS               O+D- v O+D+              Over 3.5   YES <=50c
  C2  La Liga           O-D- v O+D-              Over 2.5   YES <=60c
  C3  Serie A           O+D- v O+D+              Over 2.5   YES <=60c
  C4  Serie A           O-D- v O+D-              Over 2.5   YES <=55c
  C5  Saudi Pro League  O-D+ v O-D+              Under 2.5  NO  <=50c
  C6  Ligue 1           an O-D- team v an O+     Under 2.5  NO  <=50c
  C7  Turkish Super Lig O-D+ v O+D-              Under 2.5  NO  <=50c
  C8  Nations League    O-D+ v O-D+              Under 2.5  NO  <=65c

The two patterns behind most of them: O+D- v O+D- goes over (Bundesliga 8/8 over 3.5, Saudi 5/5
over 2.5, EPL 5/7, Eredivisie 4/5 over 3.5, UCL 6/9 over 3.5), and O-D- v O-D+ stays under 3.5
(MLS 20/24, La Liga 8/8, Saudi 5/6, Scotland 3/3, Nations League 7/7). Kalshi totals overall
were about fair in that sample (overs -3%, unders lose to the fee).

Group BTTS — both teams to score (added 2026-10-17, same labels, window, ledger and page)
  Kalshi KX<league>BTTS, one market per match (ticker ends "-BTTS", YES = both teams score), in
  all 14 BTTS leagues below. Registered on 617 matches, Aug 1 - Oct 17 2026; kept only matchups
  positive in 3+ leagues AND pooled across all of them:
  D1  O+D- v O+D-   BTTS YES 45-75c   6 leagues (Serie A 7/9, La Liga 4/6, Bundesliga 4/5,
                                       Eredivisie 4/4, Saudi 3/4, Ligue 1 3/3); pooled 44/64 (69%)
                                       @61c, +10.4% after fee, z +1.34. Same matchup as the
                                       total-goals over pattern: corroboration across markets.
  D2  O-D- v O+D+   BTTS NO  30-60c   RETIRED from 2026-10-24 (see RETIRED). 5 leagues (EPL 5/7, Turkey 3/5, La Liga 3/4, Ligue 1 2/3,
                                       Scotland 3/3); pooled 25/49 @43c, +13.6%, z +1.11.
  D3  O-D- v O+D-   BTTS YES 40-70c   4 leagues (La Liga 10/14, Serie A 4/6, Primeira 4/6, UCL
                                       3/4); pooled 54/86 (63%) @56c, +8.2%, z +1.22.
  Caveat: no single box reached z +2. These are B-tier: breadth across leagues, not strength.

THE LINE COMES FROM THE MARKET TITLE ("Will over 2.5 goals be scored?"), never the ticker:
Kalshi renumbered the suffix between seasons (May 2026 -4 meant over 4.5; Oct 2026 -2 means
over 1.5). Kalshi publishes no kickoff, so a match's kickoff is ESPN's, and an event
("Home vs Away: Total Goals") is tied to its ESPN fixture by date (within a day) and by name
similarity (difflib 0.45 or more on both names).
"""
import datetime as dt
import difflib
import json
import os
import re
import urllib.parse

import daily_track as D
import settle_only

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "soccer_rules_ledger.json")
FEE = 0.07
WINDOW_MIN = (20, 90)            # minutes before kickoff
MAX_SPREAD = 0.05
FORM_N, FORM_MIN = 10, 6         # last 10 competitive matches; at least 6
LEAGUE_N, LEAGUE_MIN = 400, 40   # league mean over the last 400 team-games; at least 40
NAME_MIN = 0.45
ET = D.ET
MON = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()

# ESPN league name (streaks_fetch) -> Kalshi match total-goals series.
SERIES = {
    "Premier League": "KXEPLTOTAL", "La Liga": "KXLALIGATOTAL", "Bundesliga": "KXBUNDESLIGATOTAL",
    "Serie A": "KXSERIEATOTAL", "Ligue 1": "KXLIGUE1TOTAL", "Eredivisie": "KXEREDIVISIETOTAL",
    "Scottish Premiership": "KXSCOTTISHPREMTOTAL", "MLS": "KXMLSTOTAL",
    "Saudi Pro League": "KXSAUDIPLTOTAL", "Turkish Super Lig": "KXSUPERLIGTOTAL",
    "Champions League": "KXUCLTOTAL", "UEFA Nations League": "KXUEFANLTOTAL",
}
# ESPN league name -> Kalshi both-teams-to-score series (Group BTTS). Primeira and the Europa
# League have a BTTS series but no match-total rule.
BTTS_SERIES = {
    "Premier League": "KXEPLBTTS", "La Liga": "KXLALIGABTTS", "Bundesliga": "KXBUNDESLIGABTTS",
    "Serie A": "KXSERIEABTTS", "Ligue 1": "KXLIGUE1BTTS", "Eredivisie": "KXEREDIVISIEBTTS",
    "Primeira Liga": "KXLIGAPORTUGALBTTS", "Scottish Premiership": "KXSCOTTISHPREMBTTS",
    "MLS": "KXMLSBTTS", "Saudi Pro League": "KXSAUDIPLBTTS", "Turkish Super Lig": "KXSUPERLIGBTTS",
    "Champions League": "KXUCLBTTS", "Europa League": "KXUELBTTS", "UEFA Nations League": "KXUEFANLBTTS",
}
ALL = "*"                        # a rule for every league its market has a series in
GROUPS = {"A": "Strong · repeats across leagues, or z ≥ +2",
          "B": "Supported but thin",
          "C": "Borderline · one league, z +1 to +1.9",
          "BTTS": "Both teams to score · positive in 3+ leagues and pooled; no box reached z +2 (B-tier)"}


def _r(league, test, line, side, lo, hi, words, evidence=""):
    return dict(league=league, test=test, line=line, side=side, lo=lo, hi=hi, evidence=evidence,
                label=f"{words} · {'Over' if side == 'yes' else 'Under'} {line} · "
                      f"{side.upper()} {'≤' + str(round(hi * 100)) if lo == 0 else f'{round(lo * 100)}-{round(hi * 100)}'}c")


# test: ("pair", x, y) = one team has x and the other has y, either way round;
#       ("either", x) = at least one team has x. A part is a full label ("O+D-"), an O half
#       ("O+") or a D half ("D-").
RULES = {
    "A1": _r("MLS", ("pair", "O-D-", "O-D+"), 3.5, "no", 0.50, 0.75, "O−D− v O−D+", "20/24, +30%, z +2.12"),
    "A2": _r("Bundesliga", ("pair", "O+D-", "O+D-"), 3.5, "yes", 0, 0.60, "O+D− v O+D−", "8/8, +77%, z +2.63"),
    "A3": _r("La Liga", ("pair", "O-D-", "O-D+"), 3.5, "no", 0.70, 0.85, "O−D− v O−D+", "8/8, +27%"),
    "A4": _r("Saudi Pro League", ("pair", "O+D-", "O+D-"), 2.5, "yes", 0, 0.75, "O+D− v O+D−", "5/5, +42%"),
    "A5": _r("UEFA Nations League", ("either", "O-"), 3.5, "no", 0.65, 0.85, "Either team O−", "39/41"),
    "A6": _r("Premier League", ("pair", "O-D-", "O+"), 2.5, "no", 0, 0.55, "An O−D− team v an O+ opponent", "10/11"),
    "A7": _r("Champions League", ("either", "O+D-"), 3.5, "yes", 0, 0.55, "Either team O+D−", "10/13"),
    "B1": _r("MLS", ("pair", "O-D+", "O-D+"), 3.5, "no", 0.45, 0.70, "O−D+ v O−D+"),
    "B2": _r("La Liga", ("pair", "O-D+", "O+D-"), 3.5, "yes", 0, 0.45, "O−D+ v O+D−"),
    "B3": _r("Eredivisie", ("pair", "O+D-", "D-"), 3.5, "yes", 0, 0.55, "An O+D− team v a D− opponent"),
    "B4": _r("Scottish Premiership", ("either", "O-D-"), 3.5, "no", 0.60, 0.75, "Either team O−D−"),
    "B5": _r("Premier League", ("pair", "O+D-", "O+D-"), 2.5, "yes", 0, 0.65, "O+D− v O+D−"),
    "B6": _r("Ligue 1", ("pair", "O+D-", "O+D-"), 2.5, "yes", 0, 0.75, "O+D− v O+D−"),
    "C1": _r("MLS", ("pair", "O+D-", "O+D+"), 3.5, "yes", 0, 0.50, "O+D− v O+D+"),
    "C2": _r("La Liga", ("pair", "O-D-", "O+D-"), 2.5, "yes", 0, 0.60, "O−D− v O+D−"),
    "C3": _r("Serie A", ("pair", "O+D-", "O+D+"), 2.5, "yes", 0, 0.60, "O+D− v O+D+"),
    "C4": _r("Serie A", ("pair", "O-D-", "O+D-"), 2.5, "yes", 0, 0.55, "O−D− v O+D−"),
    "C5": _r("Saudi Pro League", ("pair", "O-D+", "O-D+"), 2.5, "no", 0, 0.50, "O−D+ v O−D+"),
    "C6": _r("Ligue 1", ("pair", "O-D-", "O+"), 2.5, "no", 0, 0.50, "An O−D− team v an O+ opponent"),
    "C7": _r("Turkish Super Lig", ("pair", "O-D+", "O+D-"), 2.5, "no", 0, 0.50, "O−D+ v O+D−"),
    "C8": _r("UEFA Nations League", ("pair", "O-D+", "O-D+"), 2.5, "no", 0, 0.65, "O−D+ v O−D+"),
}


def _btts(test, side, lo, hi, words, evidence):
    return dict(league=ALL, test=test, line=None, side=side, lo=lo, hi=hi, evidence=evidence,
                market="btts", group="BTTS",
                label=f"{words} · BTTS {side.upper()} {round(lo * 100)}-{round(hi * 100)}c")


RULES.update({
    "D1": _btts(("pair", "O+D-", "O+D-"), "yes", 0.45, 0.75, "O+D− v O+D−",
                "6 leagues; pooled 44/64 @61c, +10.4%, z +1.34"),
    "D2": _btts(("pair", "O-D-", "O+D+"), "no", 0.30, 0.60, "O−D− v O+D+",
                "5 leagues; pooled 25/49 @43c, +13.6%, z +1.11"),
    "D3": _btts(("pair", "O-D-", "O+D-"), "yes", 0.40, 0.70, "O−D− v O+D−",
                "4 leagues; pooled 54/86 @56c, +8.2%, z +1.22"),
})
for _k, _rule in RULES.items():
    _rule.setdefault("market", "total")
    _rule.setdefault("group", _k[0])
MARKETS = {"total": SERIES, "btts": BTTS_SERIES}

# Rules retired by hand: no new entry from the dated day on (Eastern), the ledger rows stay and
# keep settling, and the Soccer page's label-rules section shows the rule as Retired with this
# reason. Every other rule, A7/A6/D3 in Production included, behaves exactly as before.
RETIRED = {
    "D2": dict(on="2026-10-24",
               reason="3/11, −39.4% after fees on the paper record"),
    # 2026-10-31 (Olu), none in Production: each with the record it was retired on.
    "D1": dict(on="2026-10-31", reason="retired at 27: 14 won, 13 lost, −19.4% after fees"),
    "C5": dict(on="2026-10-31", reason="0–3; 0–10 across C5-C7, retired early by Olu"),
    "C6": dict(on="2026-10-31", reason="0–5; 0–10 across C5-C7, retired early by Olu"),
    "C7": dict(on="2026-10-31", reason="0–2; 0–10 across C5-C7, retired early by Olu"),
    # 2026-11-01 (Olu). D3 was in Production 2026-10-21 to 2026-10-28 and is a Sandbox rule again; retired here it
    # can no longer be re-promoted (no new entry means no lead for the Production feed, and it is not a pair there).
    # 2026-12-04 (Olu, the Soccer review): A7 (Champions League over 3.5), flat at its read; its two shadows end with it. Not in Production (pulled Nov 25).
    "A7": dict(on="2026-12-04", reason="12 won, 13 lost on 25, +4.1% after fees (won 12 v 11.4 priced); flat at its read"),
    # 2026-12-04 (Olu, the Soccer review): B5 (Premier League over 2.5), 0 won of 7 at 57c; the NO side runs as a fresh lane (FADES below).
    "B5": dict(on="2026-12-04", reason="0 won, 7 lost on 7 at an average 57c (priced to win 4.0), \u2212100% after fees"),
    # 2026-12-10 (Olu): negative under 10 settled, retired early on review.
    "A1": dict(on="2026-12-10", reason="retired early on review at 9 settled, negative after fees: 5\u20134, \u221217.0% after fees on 9"),
    "C2": dict(on="2026-12-10", reason="retired early on review at 8 settled, negative after fees: 4\u20134, \u221210.0% after fees on 8"),
    "C1": dict(on="2026-12-10", reason="retired early on review at 8 settled, negative after fees: 3\u20135, \u221221.4% after fees on 8"),
    "B4": dict(on="2026-12-10", reason="retired early on review at 8 settled, negative after fees: 4\u20134, \u221228.2% after fees on 8"),
    "B2": dict(on="2026-12-10", reason="retired early on review at 6 settled, negative after fees: 1\u20135, \u221245.2% after fees on 6"),
    "B6": dict(on="2026-12-10", reason="retired early on review at 6 settled, negative after fees: 2\u20134, \u221247.4% after fees on 6"),
    # 2026-12-10 (Olu): B3 (Eredivisie over 3.5), decided at 11 settled, negative after fees.
    "B3": dict(on="2026-12-10", reason="decided at 11 settled, negative after fees: 3\u20138, \u221247.3% after fees on 11"),
    "D3": dict(on="2026-11-01", reason="23 won of 38, +1.6% after fees past the 30-bet decision; flat, and it lost its Production week"),
}


# 2026-12-04 (Olu, the Soccer review): the fade of B5, and its control. Both live in the same ledger and the same read as the rules (state["rules"][key]) but are not
# rules: they never enter the Rules list, Production or the leaderboards' rule counts. B5F buys the NO on over 2.5 at the real NO ask on the matches B5 would have
# picked (its label test AND its YES ask in B5's band, same entry window, same read), taker fee, held to settlement. B5X is the control: the same NO on every Premier
# League match with a total, same window, no selection.
FADES = {
    "B5F": dict(league="Premier League", test=("pair", "O+D-", "O+D-"), gate="B5", line=2.5, name="Fade \u00b7 Premier League \u00b7 Over 2.5 \u00b7 two attacking tight sides"),
    "B5X": dict(league="Premier League", test=None, gate=None, line=2.5, name="NO on over 2.5, every Premier League match"),
}
FADE_REGISTERED = "2026-12-04"

# 2026-12-05 (Olu, the Soccer review): a control inside every running label rule that showed "\u2014" under "v control". One per league, line and side: the same market and side
# on EVERY match of that league in the same entry window and the same read, no label test and no price band. It lives in the ledger beside the rules (state["rules"][key]),
# is not a rule (never in the Rules list, Production or the rule counts), and starts on XCTRL_FROM: no stored quote exists for the matches a rule did not fire on, so there is
# no rebuild, and the page says "control from <date>". Costs no new data pull: it reads the same Kalshi events the rules read.
XCTRL_FROM = "2026-12-05"
XCTRL = {}


def _xkey(r):
    return "X-" + "".join(c for c in r["league"] if c.isalnum()) + f"-{r['line']:g}-{r['side']}"


for _k, _r_ in list(RULES.items()):
    if _k in RETIRED or _r_["market"] != "total" or _r_["league"] == ALL:
        continue
    _x = XCTRL.setdefault(_xkey(_r_), dict(league=_r_["league"], test=None, gate=None, line=_r_["line"], market="total", side=_r_["side"], since=XCTRL_FROM, parents=[],
                                           name=f"{'Over' if _r_['side'] == 'yes' else 'Under'} {_r_['line']:g} {_r_['side'].upper()}, every {_r_['league']} match"))
    _x["parents"].append(_k)
# The Premier League NO on over 2.5 is B5X (above), already every match: A6 judges against it, so no second control for it.
FADES["B5X"]["parents"] = ["A6"]
XCTRL.pop("X-PremierLeague-2.5-no", None)
FADES.update(XCTRL)


def fade_rules(f, labs, now):
    """The fade keys that apply to this fixture: B5F when the label test holds, B5X on every Premier League match."""
    out = []
    for k, r in FADES.items():
        if now.astimezone(ET).date().isoformat() < r.get("since", FADE_REGISTERED):
            continue
        if f.get("league") != r["league"]:
            continue
        if r["test"] is None or (labs and all(labs) and matches(r["test"], *labs)):
            out.append(k)
    return out


def fade_picks(f, labs, ev, now, keys):
    out = []
    for k in keys:
        r = FADES[k]
        m = market_at(ev, r["line"], "total")
        q = quote(m) if m else None
        if not q:
            continue
        b, a = q
        if r["gate"]:
            g = RULES[r["gate"]]
            if not g["lo"] - 1e-9 <= a <= g["hi"] + 1e-9:
                continue
        side = r.get("side", "no")
        px = a if side == "yes" else round(1 - b, 4)
        out.append(dict(id=f"{k}:{ev['event_ticker']}", rule=k, group="B", league=f["league"], event=ev["event_ticker"], match=f"{f['home']} v {f['away']}",
                        start=f["kickoff"], ticker=m["ticker"], line=r["line"], side=side, price=px, bid=b, ask=a,
                        title=m.get("title") or m.get("yes_sub_title"), logged=now.isoformat(), status="open",
                        labels=dict(home=(labs or (None, None))[0], away=(labs or (None, None))[1]),
                        why=f"{f['home']} v {f['away']} \u00b7 {'Over' if side == 'yes' else 'Under'} {r['line']} {side.upper()} {px:.2f}"))
    return out


def retired(rule, now):
    """True once `rule` is retired as of `now` (its dated day, Eastern, or later)."""
    r = RETIRED.get(rule)
    return bool(r) and now.astimezone(ET).date().isoformat() >= r["on"]


def live_rules(league, a, b, now):
    """applicable() minus the rules retired as of `now`."""
    return [k for k in applicable(league, a, b) if not retired(k, now)]


def fee(p):
    return FEE * p * (1 - p)


def load(path=PATH):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"version": "soccer-rules-v1", "rules": {k: {"picks": []} for k in RULES}, "runs": []}


# ---------- labels ----------

def _ko(f):
    return D.instant(f.get("kickoff"))


def _key(f, side):
    return str(f.get(f"{side}_id") or f.get(side))


def league_mean(fixtures, league, before):
    """Mean goals per team over the league's last 400 team-games before `before`, or None."""
    games = sorted(((t, f) for f in fixtures if f.get("league") == league and f.get("played")
                    and (t := _ko(f)) and t < before and f.get("home_goals") is not None), key=lambda x: x[0])
    goals = []
    for _t, f in reversed(games):
        goals += [f["home_goals"], f["away_goals"]]
        if len(goals) >= LEAGUE_N:
            break
    goals = goals[:LEAGUE_N]
    return sum(goals) / len(goals) if len(goals) >= LEAGUE_MIN else None


def form(fixtures, key, before):
    """(scored, conceded, n) per match over the team's last 10 competitive played matches."""
    games = []
    for f in fixtures:
        if not f.get("played") or not f.get("competitive") or f.get("home_goals") is None:
            continue
        t = _ko(f)
        if not t or t >= before:
            continue
        if _key(f, "home") == key:
            games.append((t, f["home_goals"], f["away_goals"]))
        elif _key(f, "away") == key:
            games.append((t, f["away_goals"], f["home_goals"]))
    games = sorted(games, key=lambda g: g[0])[-FORM_N:]
    if len(games) < FORM_MIN:
        return None
    return sum(g[1] for g in games) / len(games), sum(g[2] for g in games) / len(games), len(games)


def label(fixtures, key, league, before, mean=None):
    mean = league_mean(fixtures, league, before) if mean is None else mean
    fm = form(fixtures, key, before)
    if mean is None or fm is None:
        return None
    return ("O+" if fm[0] >= mean else "O-") + ("D+" if fm[1] >= mean else "D-")


def labels(fixtures, f):
    """(home label, away label) at kickoff, point in time, or (None, None)."""
    t = _ko(f)
    mean = league_mean(fixtures, f["league"], t) if t else None
    if mean is None:
        return None, None
    return (label(fixtures, _key(f, "home"), f["league"], t, mean),
            label(fixtures, _key(f, "away"), f["league"], t, mean))


def has(lab, part):
    if len(part) == 4:
        return lab == part
    return (lab[:2] if part[0] == "O" else lab[2:]) == part


def matches(test, a, b):
    if test[0] == "either":
        return has(a, test[1]) or has(b, test[1])
    _, x, y = test
    return (has(a, x) and has(b, y)) or (has(a, y) and has(b, x))


def in_league(r, league):
    return r["league"] == league or (r["league"] == ALL and league in MARKETS[r["market"]])


def applicable(league, a, b):
    if not a or not b:
        return []
    return [k for k, r in RULES.items() if in_league(r, league) and matches(r["test"], a, b)]


# ---------- Kalshi ----------

LINE_RE = re.compile(r"over\s+(\d+(?:\.\d+)?)\s+goals", re.I)


def line_of(m):
    """The goals line from the market's own words. The ticker suffix is never read."""
    for text in (m.get("title"), m.get("yes_sub_title")):
        hit = LINE_RE.search(str(text or ""))
        if hit:
            return float(hit.group(1))
    return None


def quote(m):
    b, a = D.number(m.get("yes_bid_dollars")), D.number(m.get("yes_ask_dollars"))
    if b is None or a is None or not 0 < b < a < 1 or a - b > MAX_SPREAD + 1e-9:
        return None
    return b, a


def _norm(name):
    s = re.sub(r"[^a-z0-9 ]", " ", str(name).lower())
    s = re.sub(r"\b(fc|cf|sc|afc|ac|club|de|the)\b", " ", s)
    return " ".join(s.split())


# Kalshi names ESPN's spelling cannot reach. Most short forms (PSG, "Los Angeles F", Enschede)
# are already in the repo's soccer alias table, sandbox_sources._score.
ALIASES = {"al suqoor": "neom"}


def similar(a, b):
    """difflib on the cleaned names, or the repo's alias-aware soccer score, whichever is higher."""
    x, y = _norm(a), _norm(b)
    x, y = ALIASES.get(x, x), ALIASES.get(y, y)
    if not x or not y:
        return 0.0
    if x in y or y in x:
        return 1.0
    best = difflib.SequenceMatcher(None, x, y).ratio()
    try:
        import sandbox_sources
        best = max(best, sandbox_sources._score(a, b, "soccer"))
    except Exception:                                           # noqa: BLE001
        pass
    return best


def event_date(ticker):
    """KXEPLTOTAL-26OCT18BOUSUN -> 2026-10-18."""
    m = re.match(r"^[A-Z0-9]+-(\d{2})([A-Z]{3})(\d{2})", str(ticker))
    if not m or m.group(2) not in MON:
        return None
    return dt.date(2000 + int(m.group(1)), MON.index(m.group(2)) + 1, int(m.group(3)))


def event_teams(ev):
    title = str(ev.get("title") or "").split(":")[0]
    parts = [p.strip() for p in re.split(r"\s+vs\.?\s+", title)]
    return parts if len(parts) == 2 else None


def find_event(f, events):
    """The Kalshi event for one ESPN fixture: date within a day, both names 0.45 or closer."""
    t = _ko(f)
    day = t.astimezone(ET).date() if t else None
    best = None
    for ev in events:
        d, names = event_date(ev.get("event_ticker")), event_teams(ev)
        if not d or not names or day is None or abs((d - day).days) > 1:
            continue
        for h, a in ((names[0], names[1]), (names[1], names[0])):
            sh, sa = similar(h, f["home"]), similar(a, f["away"])
            if sh >= NAME_MIN and sa >= NAME_MIN and (best is None or sh + sa > best[0]):
                best = (sh + sa, ev)
    return best[1] if best else None


def market_at(ev, line, market="total"):
    """The match total at `line`, or (market "btts") the one BTTS market, ticker ending -BTTS."""
    for m in ev.get("markets") or []:
        if m.get("status") not in ("active", "open"):
            continue
        if market == "btts" and str(m.get("ticker") or "").endswith("-BTTS"):
            return m
        if market == "total" and line_of(m) == line:
            return m
    return None


def _words(r, side):
    return "BTTS" if r["market"] == "btts" else f"{'Over' if side == 'yes' else 'Under'} {r['line']}"


def entry(rule, f, ev, m, px, b, a, labs, now):
    r = RULES[rule]
    side = r["side"]
    return dict(id=f"{rule}:{ev['event_ticker']}", rule=rule, group=r["group"], league=f["league"],
                event=ev["event_ticker"], match=f"{f['home']} v {f['away']}", start=f["kickoff"],
                ticker=m["ticker"], line=r["line"], side=side, price=round(px, 4), bid=b, ask=a,
                title=m.get("title") or m.get("yes_sub_title"), logged=now.isoformat(), status="open",
                labels=dict(home=labs[0], away=labs[1]),
                why=f"{f['home']} {labs[0]} v {f['away']} {labs[1]} · "
                    f"{_words(r, side)} {side.upper()} {px:.2f}")


def picks_for(f, labs, ev, now, market=None):
    """Entries for one fixture from one Kalshi event; `market` keeps the rules of that market only."""
    out = []
    for rule in live_rules(f["league"], *labs, now):
        r = RULES[rule]
        if market and r["market"] != market:
            continue
        m = market_at(ev, r["line"], r["market"])
        q = quote(m) if m else None
        if not q:
            continue
        b, a = q
        px = a if r["side"] == "yes" else round(1 - b, 4)
        if r["lo"] - 1e-9 <= px <= r["hi"] + 1e-9:
            out.append(entry(rule, f, ev, m, px, b, a, labs, now))
    return out


# ---------- the run ----------

def due(fixtures, now):
    """Unplayed fixtures in the rules' leagues kicking off 20-90 minutes from now."""
    if settle_only.on():
        return []                                # a settle-only pass adds no entries
    out = []
    for f in fixtures:
        if f.get("played") or not any(f.get("league") in s for s in MARKETS.values()):
            continue
        t = _ko(f)
        if t and WINDOW_MIN[0] * 60 <= (t - now).total_seconds() <= WINDOW_MIN[1] * 60:
            out.append(f)
    return out


def series_events(series, fetch):
    return D.pages(f"events?series_ticker={series}&status=open&limit=200&with_nested_markets=true",
                   "events", fetch)


def settle(state, now, fetch):
    errs = []
    for lane in state["rules"].values():
        for row in lane["picks"]:
            if row["status"] != "open":
                continue
            try:
                m = fetch("markets/" + urllib.parse.quote(row["ticker"], safe="")).get("market", {})
                px = D.payout(m)
                if px is None:
                    continue
                pay = px if row["side"] == "yes" else 1 - px
                row.update(payout=pay, profit=round(100 * (pay / (row["price"] + fee(row["price"])) - 1), 2),
                           status="won" if pay == 1 else "lost" if pay == 0 else "no_result", settled=now.isoformat())
            except Exception as e:                              # noqa: BLE001
                errs.append(row["id"] + ": " + str(e)[:80])
    return errs


def run(state, fixtures, now=None, fetch=D.get):
    now = now or dt.datetime.now(dt.timezone.utc)
    for k in list(RULES) + list(FADES):
        state["rules"].setdefault(k, {"picks": []})
    seen = {p["id"] for lane in state["rules"].values() for p in lane["picks"]}
    log, errs, cache = [], [], {}
    stats = dict(due=0, labelled=0, candidates=0, matched=0)
    for f in due(fixtures, now):
        stats["due"] += 1
        labs = labels(fixtures, f)
        fades = fade_rules(f, labs, now)
        if not all(labs) and not fades:
            continue
        stats["labelled"] += bool(all(labs))
        live = live_rules(f["league"], *labs, now) if all(labs) else []
        if not live and not fades:
            continue
        stats["candidates"] += 1
        found = False
        for market in sorted({RULES[k]["market"] for k in live} | {FADES[k].get("market", "total") for k in fades}):
            series = MARKETS[market][f["league"]]
            try:
                if series not in cache:
                    cache[series] = series_events(series, fetch)
                ev = find_event(f, cache[series])
                if not ev:
                    continue
                found = True
                for p in (picks_for(f, labs, ev, now, market) if all(labs) else []) + fade_picks(f, labs, ev, now, [k for k in fades if FADES[k].get("market", "total") == market]):
                    if p["id"] in seen:
                        continue
                    state["rules"][p["rule"]]["picks"].append(p)
                    seen.add(p["id"])
                    log.append(p["id"])
            except Exception as e:                              # noqa: BLE001
                errs.append(f"{f['home']} v {f['away']} {market}: {str(e)[:80]}")
        stats["matched"] += found
    errs += settle(state, now, fetch)
    state["last_run"] = now.isoformat()
    state["error"] = "; ".join(errs)[:1000] or None
    state["runs"] = (state.get("runs") or [])[-50:] + [dict(at=now.isoformat(), new=len(log), **stats)]
    return log


def main(argv=None):
    import sys
    import streaks_fetch
    argv = sys.argv[1:] if argv is None else argv
    out = argv[argv.index("--out") + 1] if "--out" in argv else PATH
    state = load(out)
    fixtures = streaks_fetch.load_or_fetch()["fixtures"]
    new = run(state, fixtures)
    tmp = out + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, out)
    for k, lane in state["rules"].items():
        if lane["picks"]:
            print(k, "picks", len(lane["picks"]), "open", sum(p["status"] == "open" for p in lane["picks"]))
    print("run", state["runs"][-1], "new", new, "error", state["error"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
