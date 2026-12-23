"""The top of the Production page (2026-11-11): every lane's LIVE record from its first live bet, in percentages only.

Why: the old table restarted a lane's record at every version change and every stake raise, so NBA read -1.9% (counted from its v4 move) while its
live record since the first night was +18.7%, and a lane that had been retired disappeared with its losses. Here a lane's live record is every
settled live bet it ever placed. A version change or a raise is a small note inside the lane's fold, never a reset of the headline.

PUBLIC PAGE: win-loss records and return per unit staked after fees. No dollar amount, no balance, no stake size, anywhere.
Read-only: nothing here touches a lane, a stake or an order.
"""
import datetime as dt
import html as _h
import json
import os

import production_live as PL

GROUPS = ("NBA", "Soccer", "Crypto · Econ · S&P", "Commodities")
EARLY_N = 10                         # under this many settled bets a return is grey ("too early")
# The own-state lanes the follower runs from its own state files, and the lane a Production pair's live bets are read from.
OWN_RUNNING = ("arg_dip", "momentum_k5")     # momentum_k5: switched on 2026-12-04, first buys at the Mon Dec 7 open; sp_sweep: the S&P 500 opening sweep, live on Kalshi since 2026-11-18 (its own executor)           # nba_wm_yes and nba_wm_nofade went back to the Sandbox 2026-11-28: their live fills are Retired lines
# Lanes Olu retired by decision whose pair is still in the published feed: the page shows them under Retired lanes with their final live record and the
# dated reason (display only: the feed and the follower are not touched here). lane key -> reason shown on the line.
DISPLAY_RETIRED = {"arg_dip": "Retired in the Soccer review of Dec 4; its live record stays here as its final record. Its last bet was on Nov 29."}
OWN_RETIRED = ("o35_cheap_no", "top5_dip", "nba_wm_yes", "nba_wm_nofade", "sp_sweep")
# momentum_k5 (Kalshi stock perps) joined OWN_RUNNING and production_live.LIVE_FEEDS on 2026-12-04, when its switch went on. Until its first
# live trade it is a lane waiting for a first bet, with OWN_WAITING_NOTE; no record is shown before one.
OWN_WAITING_NOTE = {"momentum_k5": "Switched on Dec 4. The first buys are at the Mon Dec 7 open."}
# A dated note under a Retired own-state lane (2026-12-22). The S&P 500 opening sweep went back to the Sandbox on Dec 22 (CT) by decision, before its stop line was reached.
def _sweep_note(t):
    roi = "—" if t["roi"] is None else f'{t["roi"] * 100:+.1f}%'
    return (f"Pulled by decision on Dec 22, before the stop line was reached. Final live record {t['won']}–{t['lost']} on {t['n']} settled bets, {roi} after the exit fee: "
            "a sell resting at its target pays none, any other sale the taker fee (the rows do not record which sells rested, so a sale at the target price counts as resting "
            "and a sale above it as taker). The paper lane continues in the Sandbox.")


OWN_RETIRED_NOTE = {"sp_sweep": _sweep_note}
OWN_GROUP = {"momentum_k5": "Crypto · Econ · S&P", "sp_sweep": "Crypto · Econ · S&P", "nba_wm_yes": "NBA", "nba_wm_nofade": "NBA", "arg_dip": "Soccer", "o35_cheap_no": "Soccer", "top5_dip": "Soccer"}
OWN_RULE = {
    "momentum_k5": ("Holds up to five S&P 500 stocks that are up over every window from three years to one week, as Kalshi stock perps; "
                    "checked each Friday close, sold when the 21-day return is 0 or below. Its paper twin and SPY sit in the same row."),
    "sp_sweep": ("Rests a 10c bid on both sides of each S&P 500 15-minute window at the open and sells a fill at 3x; the paper record "
                 "from Nov 14 is its comparison on the Daily Markets page. The return is after the exit fee."),
    "nba_wm_yes": "Backs the Yes side of an NBA win-margin bracket and sells in two parts on the way up.",
    "nba_wm_nofade": "Backs No on an NBA win-margin bracket the market overrates.",
    "arg_dip": "Buys over 0.5 goals in an Argentine league match that stays goalless, at a price below its pre-match level, and sells back.",
    "o35_cheap_no": "Backed No on a cheap over 3.5 goals line in soccer, selling into a spike.",
    "top5_dip": "Buys over 1.5 goals in a top-five-league match that stays goalless, below its pre-match price, and sells back.",
}


PLAIN = {"finance_spx_nc_no": "S&P 500 near-certain NO", "finance_spx_nc_no|finance_daily": "S&P 500 near-certain NO"}


def plain(name):
    """A lane's display name: a raw id becomes words; a registered label is left as it is."""
    n = str(name or "")
    if n in PLAIN:
        return PLAIN[n]
    if n and "_" in n and " " not in n:
        return n.replace("_", " ").capitalize()
    return n


# A lane relaunched on a FRESH live record (Olu): pair key -> date its new record starts. The orders before it are the lane's earlier run: they
# leave the running lane's record and stay on the page as a Retired line (history), so the all-lanes totals keep counting them.
# The raise instants of the pairs whose fresh record starts at a stake raise, in order (2026-12-20/21, from the server). The LAST one is the fresh record's start (FRESH);
# the periods before it are dated history, each with its own record: the trial stake, then a first raised stake, then (S&P near-certain No) a higher one.
# S&P near-certain No: first raised 2026-11-22 17:49Z (between 17:49Z and 18:38Z; last trial-stake order Nov 20, first raised-stake order Nov 24), higher from 2026-12-21 01:02Z.
# Econ near-certain Yes: raised from 2026-12-21 01:00Z. No amount anywhere.
RAISE_STEPS = {"finance_spx_nc_no|finance_daily": ["2026-11-22T17:49:00+00:00", "2026-12-21T01:02:00+00:00"],
               "econ_nc_yes|econ_daily": ["2026-12-21T01:00:00+00:00"]}
FRESH = {"commod_fav_band|commodities_fav": "2026-11-12", "o15_ranked|soccer_o15_intl": "2026-11-22", "afq_dog_score|soccer_team1_intl": "2026-12-03"}
FRESH.update({k: v[-1] for k, v in RAISE_STEPS.items()})
RAISED_FRESH = set(RAISE_STEPS)


def esc(x):
    return _h.escape(str(x), quote=True)


def group_of(key):
    """The sport group a lane sits in, from its pair key ('source|sport') or its own-state lane name."""
    if key in OWN_GROUP:
        return OWN_GROUP[key]
    sport = key.split("|", 1)[1] if "|" in key else key
    if sport == "nba_wm" or sport.startswith("nba"):
        return "NBA"
    if sport.startswith("soccer"):
        return "Soccer"
    if sport in ("crypto_fav", "econ_daily", "finance_daily"):
        return "Crypto · Econ · S&P"
    if sport in ("gas_week", "commodities_fav") or sport.startswith("commod"):     # 2026-12-06: the AAA gas weekly lane is headed Commodities, not Other
        return "Commodities"
    return "Other"


def _day(x):
    t = PL._t(x)
    return f"{t:%b} {t.day}" if t else ""


def _first_sentence(text):
    text = " ".join(str(text or "").split())
    if not text:
        return ""
    i = text.find(". ")
    return text if i < 0 else text[:i + 1]


def tally(rows, own):
    """Won, lost, flat, open and the stake-weighted return per unit staked after fees over the SETTLED bets of one lane.

    A pair's orders are won or lost; an own-state lane's trades are W, F (flat, exited within +-2% of cost) or L, as the Production page has
    always classed them. A bet with no weight counts as one unit."""
    won = lost = flat = 0
    num = den = 0.0
    for o in rows:
        if own:
            c = PL.own_class(o)
            if not c:
                continue
            won += c == "W"
            flat += c == "F"
            lost += c == "L"
        else:
            if o.get("st") not in PL.SETTLED:
                continue
            won += o["st"] == "won"
            lost += o["st"] == "lost"
        if o.get("r") is not None:
            w = o.get("w") or 1.0
            num += w * o["r"]
            den += w
    return dict(won=won, lost=lost, flat=flat, n=won + lost + flat, roi=(num / den if den else None), num=num, den=den,
                open=sum(1 for o in rows if o.get("st") == "open"))


def lane_live(key, live_blob):
    """One Production pair's LIVE record from its first live bet, exactly as build() counts it for the Production page: an own-state pair
    (production_live.OWN_PAIRS) by every trade of its lane, any other pair by every order it placed. Versions and stake raises never reset it.
    The Soccer page's rows and tiles read this, so the two pages agree (2026-11-11)."""
    live_blob = live_blob or {}
    spec = PL.OWN_PAIRS.get(key)
    if spec:
        return tally(list((live_blob.get("lanes") or {}).get(spec[0]) or []), True)
    rows = list(((live_blob.get("pairs") or {}).get(key) or {}).get("orders") or [])
    if key in FRESH:                      # a lane relaunched on a fresh record: only the orders from that date (the earlier run is history, lane_earlier)
        rows = [o for o in rows if str(o.get("ko") or "") >= FRESH[key]]
    return tally(rows, False)


def lane_rows(key, live_blob):
    """The live rows lane_live counts for one Production pair (own-state trades, or the orders from a fresh record's date)."""
    live_blob = live_blob or {}
    spec = PL.OWN_PAIRS.get(key)
    if spec:
        return list((live_blob.get("lanes") or {}).get(spec[0]) or [])
    rows = list(((live_blob.get("pairs") or {}).get(key) or {}).get("orders") or [])
    return [o for o in rows if str(o.get("ko") or "") >= FRESH[key]] if key in FRESH else rows


def lane_earlier(key, live_blob):
    """(record, first day, last day, fresh-from day) of the earlier live run of a lane relaunched on a fresh record (FRESH), else None. The earlier run leaves the lane's
    live record and stays on the page as history, as the Production page's "earlier run" line does."""
    if key not in FRESH or PL.OWN_PAIRS.get(key):
        return None
    rows = [o for o in list(((live_blob or {}).get("pairs") or {}).get(key, {}).get("orders") or []) if str(o.get("ko") or "") < FRESH[key]]
    if not rows:
        return None
    sp = _span(rows)
    return tally(rows, False), sp[0], sp[1], FRESH[key]


def period_names(key):
    """The labels of a raised pair's periods before its fresh record: 'trial stake', then 'raised stake' (then 'raised stake · tier 2', ...)."""
    n = len(RAISE_STEPS.get(key) or [])
    return ["trial stake"] + ["raised stake" if i == 1 else f"raised stake · tier {i}" for i in range(1, n)]


def lane_runs(key, live_blob):
    """[(label, record, first day, last day, start, end)] for each earlier period of a raised-stake pair (RAISE_STEPS) that has orders, oldest first; the periods
    before the last raise, split at each earlier raise. [] for any other pair."""
    steps = RAISE_STEPS.get(key)
    if not steps or PL.OWN_PAIRS.get(key):
        return []
    rows = list(((live_blob or {}).get("pairs") or {}).get(key, {}).get("orders") or [])
    edges = [None] + list(steps)
    out = []
    for i, name in enumerate(period_names(key)):
        lo, hi = edges[i], edges[i + 1]
        part = [o for o in rows if (lo is None or str(o.get("ko") or "") >= lo) and str(o.get("ko") or "") < hi]
        if part:
            sp = _span(part)
            out.append((name, tally(part, False), sp[0], sp[1], lo, hi))
    return out


def lane_closed(key, live_blob):
    """(record, first day, last day) of a pair's live orders when the pair is NOT running live any more (a Sandbox row that traded live and was pulled), else None.
    A Sandbox row never shows paper only while the follower holds live orders for it."""
    if PL.OWN_PAIRS.get(key):
        return None
    rows = list(((live_blob or {}).get("pairs") or {}).get(key, {}).get("orders") or [])
    if not rows:
        return None
    sp = _span(rows)
    return tally(rows, False), sp[0], sp[1]


def combine(parts):
    """The combined record of several lanes: counts add, the return is stake-weighted across all their settled bets."""
    num = sum(p["num"] for p in parts)
    den = sum(p["den"] for p in parts)
    return dict(won=sum(p["won"] for p in parts), lost=sum(p["lost"] for p in parts), flat=sum(p["flat"] for p in parts),
                n=sum(p["n"] for p in parts), roi=(num / den if den else None), num=num, den=den, lanes=len(parts))


def _final_orders(key, rows):
    """A pulled pair's orders for its Retired line. The follower's pulled section carries no stake weights, so the pair's frozen final orders
    (data/final_live_orders.json, taken while it was listed) stand in when they cover every order the follower still reports: the Retired
    return is then the live return the pair left Production on (2026-12-06). Orders the file does not know leave the follower's rows as they are."""
    try:
        import json
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "final_live_orders.json")) as f:
            frozen = (json.load(f).get("pairs") or {}).get(key)
    except (OSError, ValueError):
        return rows
    if frozen and {o.get("id") for o in rows} <= {o.get("id") for o in frozen}:
        return list(frozen)
    return rows


def _own_paper(lane):
    """The paper record of an own-state lane the Production page has no Sandbox pair for. The S&P 500 opening sweep's is the same one the Daily Markets
    row prints: its 10c level, bids up 2 seconds after the open, paper from Nov 14 (sw15c2). Others stay empty."""
    if lane == "sp_sweep":
        try:
            import sw15c2 as C2
            h = C2.records(C2.load())["10"]["headline"]
            if h["n"]:
                return dict(n=h["n"], won=h["sold"], roi=h["roi"])
        except Exception:                                         # noqa: BLE001  the page still builds without it
            pass
    return dict(n=0, won=0, roi=None)


def build(live_blob, pairs, now=None):
    """Every lane the page shows, from the follower's live record and the Production page's own per-pair facts.

    `pairs` is {pair key: dict(name, sport_label, paper=<Sandbox assess>, raised_at, note)} for the pairs in Production. -> dict(running, waiting,
    retired, tiles) where each lane is dict(key, name, group, live, paper, since, last, notes, rule, paper_roi, clv)."""
    live_blob = live_blob or {}
    lp = live_blob.get("pairs") or {}
    own_rows = live_blob.get("lanes") or {}
    pulled = live_blob.get("pulled") or {}
    notes_by_lane = {}
    lanes = {}
    history = []                                                  # earlier runs of lanes relaunched on a fresh record (FRESH)

    def add(key, name, group, rows, own, paper, **kw):
        lanes[key] = dict(key=key, name=name, group=group, own=own, rows=rows, live=tally(rows, own), paper=paper, **kw)

    # -- the lanes in Production: a pair's own orders, or the own-state lane its live bets are read from
    for key, meta in sorted(pairs.items()):
        spec = PL.OWN_PAIRS.get(key)
        if spec:
            lane = spec[0]
            cur = lanes.get(lane)
            paper = meta.get("paper") or {}
            if cur is None:
                rows = list(own_rows.get(lane) or [])
                if lane in PL.OWN_FROM:           # a fresh record: the earlier run leaves the running lane and stays as a Retired line
                    early = [o for o in rows if str(o.get("ko") or "")[:10] < PL.OWN_FROM[lane]]
                    rows = [o for o in rows if str(o.get("ko") or "")[:10] >= PL.OWN_FROM[lane]]
                    if early:
                        sp = _span(early)
                        history.append(dict(key=lane + "#first-run", name=PL.LANE_NAMES.get(lane, lane) + f" · earlier run ({_day(sp[0])} – {_day(sp[1])})",
                                            group=group_of(lane), own=True, rows=early, live=tally(early, True), paper=None, notes=[],
                                            rule=OWN_RULE.get(lane, ""), clv=None, market=None, since=sp[0], last=sp[1]))
                    meta = dict(meta, note=f"Fresh live record from {_day(PL.OWN_FROM[lane])}. The earlier live run is under Retired lanes, as history.")
                add(lane, PL.LANE_NAMES.get(lane, meta["name"]), group_of(lane), rows, True,
                    dict(n=paper.get("n") or 0, won=paper.get("won") or 0, roi=paper.get("roi_fee")), notes=[], rule=OWN_RULE.get(lane, ""),
                    clv=None)
            else:
                cur["paper"]["n"] += paper.get("n") or 0
                cur["paper"]["won"] += paper.get("won") or 0
            if meta.get("note"):
                lanes[lane]["notes"].append(meta["note"])
            continue
        paper = meta.get("paper") or {}
        rows = list((lp.get(key) or {}).get("orders") or [])
        notes = [meta["note"]] if meta.get("note") else []
        if key in PL.LISTING_NOTES:
            notes.append(PL.LISTING_NOTES[key])
        if key == "spotter_fade_reb|nba_reb":
            import nba_spotter_reb_production as _NSR
            notes.append(_NSR.DISCLOSURE)
        if key == "qlines_2H_under|nba_2hu":
            import nba_qlines_2h_under_production as _N2U
            notes.append(_N2U.DISCLOSURE)
        for _mod in ("nba_qlines_2h_under_cushion_production", "nba_qlines_2h_under_value_production", "nba_qlines_2h_over_value_production", "nba_qlines_fade_4q_production", "nba_qlines_fade_1q_value_production"):          # 2026-12-21: the three 2H lanes moved in the NBA review
            _m = __import__(_mod)
            if key == _m.PAIR:
                notes.append(_m.DISCLOSURE)
        if key == "qlines_1H_under_blind|nba_1h":
            import nba_qlines_1h_production as _N1H
            notes.append(_N1H.DISCLOSURE)          # 2026-12-12: the plain disclosure sits on the lane until it has a live record
        if key in FRESH:
            early = [o for o in rows if str(o.get("ko") or "") < FRESH[key]]
            rows = [o for o in rows if str(o.get("ko") or "") >= FRESH[key]]
            if key in RAISE_STEPS:                                    # a stake raise: one dated history line per earlier period, each with its own record
                edges = [None] + list(RAISE_STEPS[key])
                for i, pname in enumerate(period_names(key)):
                    part = [o for o in early if (edges[i] is None or str(o.get("ko") or "") >= edges[i]) and str(o.get("ko") or "") < edges[i + 1]]
                    if part:
                        sp = _span(part)
                        history.append(dict(key=f"{key}#{pname}", name=plain(meta["name"]) + f" · {pname} ({_day(sp[0])} – {_day(sp[1])})",
                                            group=group_of(key), own=False, rows=part, live=tally(part, False), paper=None,
                                            notes=[], rule="", clv=None, market=meta.get("market"), since=sp[0], last=sp[1]))
                notes.append(f"Raised stake: a fresh live record from {_day(FRESH[key])}. The earlier runs are under Retired lanes, as history.")
                early = []
            if early:
                sp = _span(early)
                history.append(dict(key=key + "#first-run", name=(PL.HISTORY_NAMES[key] + f" ({_day(sp[0])} – {_day(sp[1])})") if key in PL.HISTORY_NAMES
                                    else plain(meta["name"]) + f" · earlier run ({_day(sp[0])} – {_day(sp[1])})",
                                    group=group_of(key), own=False, rows=early, live=tally(early, False), paper=None,
                                    notes=[], rule="", clv=None, market=meta.get("market"), since=sp[0], last=sp[1]))
            if key not in RAISE_STEPS:
                notes.append(f"Fresh live record from {_day(FRESH[key])}. The earlier live run is under Retired lanes, as history.")
        rule = _first_sentence(meta.get("rule")) or ""
        add(key, plain(meta["name"]), group_of(key), rows, False, dict(n=paper.get("n") or 0, won=paper.get("won") or 0, roi=paper.get("roi_fee")),
            notes=notes, rule=rule, clv=meta.get("clv"), market=meta.get("market"), listed=meta.get("since"))
    # an own-state lane in the file with live rows but no Production pair on the page yet still counts as running
    for lane in OWN_RUNNING:
        if lane not in lanes:
            rows = list(own_rows.get(lane) or [])
            add(lane, PL.LANE_NAMES.get(lane, lane), group_of(lane), rows, True, _own_paper(lane),
                notes=[OWN_WAITING_NOTE[lane]] if lane in OWN_WAITING_NOTE and not rows else [], rule=OWN_RULE.get(lane, ""), clv=None)

    shown_retired = []
    for k, why in DISPLAY_RETIRED.items():
        if k in lanes:
            lane = lanes.pop(k)
            lane["since"], lane["last"] = _span(lane["rows"])
            lane["notes"] = [why] + [n for n in lane.get("notes") or [] if "Fresh live record" not in n]
            if lane["live"]["n"] or lane["rows"]:
                shown_retired.append(lane)
    running, waiting = [], []
    for lane in lanes.values():
        lane["since"], lane["last"] = _span(lane["rows"])
        (running if lane["live"]["n"] else waiting).append(lane)

    retired = []
    for key, rows in sorted(pulled.items()):
        if key in pairs:
            continue                                              # back in Production: its orders are read from its own pair above
        rows = _final_orders(key, list(rows or []))
        src = key.split("|", 1)[0]
        retired.append(dict(key=key, name=plain(_pulled_name(key)), group=group_of(key), own=False, rows=rows, live=tally(rows, False), paper=None,
                            notes=[PL.HISTORY_NOTES[key]] if key in PL.HISTORY_NOTES else [], rule="", clv=None, market=_pulled_market(key), since=_span(rows)[0], last=_span(rows)[1]))
    for lane in OWN_RETIRED:
        if lane in lanes:
            continue                                              # still running (its pair is passed in): the running line is its record
        rows = list(own_rows.get(lane) or [])
        name = PL.LANE_NAMES.get(lane, lane)
        if lane in PL.OWN_FROM:                                   # a lane that ran twice and has ended: its first run is its own line, the second keeps the name
            early = [o for o in rows if str(o.get("ko") or "")[:10] < PL.OWN_FROM[lane]]
            rows = [o for o in rows if str(o.get("ko") or "")[:10] >= PL.OWN_FROM[lane]]
            if early:
                sp = _span(early)
                history.append(dict(key=lane + "#first-run", name=name + f" · earlier run ({_day(sp[0])} – {_day(sp[1])})", group=OWN_GROUP[lane], own=True,
                                    rows=early, live=tally(early, True), paper=None, notes=[], rule=OWN_RULE.get(lane, ""), clv=None, market=None,
                                    since=sp[0], last=sp[1]))
            name += f" · from {_day(PL.OWN_FROM[lane])}"
        lt = tally(rows, True)
        retired.append(dict(key=lane, name=name, group=OWN_GROUP[lane], own=True, rows=rows, live=lt,
                            paper=None, notes=[OWN_RETIRED_NOTE[lane](lt)] if lane in OWN_RETIRED_NOTE and lt["n"] else [], rule=OWN_RULE.get(lane, ""), clv=None, market=None,
                            since=_span(rows)[0], last=_span(rows)[1]))
    # A pair back in the Sandbox whose own feed still names it keeps its fills under `pairs` (not `pulled`): its record is a Retired line too.
    for key in PL.HISTORY_PAIRS:
        rows = list((lp.get(key) or {}).get("orders") or [])
        if key in pairs or key in pulled or not rows:
            continue
        rows = _final_orders(key, rows)
        retired.append(dict(key=key, name=plain(PL.HISTORY_NAMES.get(key) or _pulled_name(key)), group=group_of(key), own=False, rows=rows, live=tally(rows, False), paper=None,
                            notes=[PL.HISTORY_NOTES[key]] if key in PL.HISTORY_NOTES else [], rule="", clv=None, market=_pulled_market(key), since=_span(rows)[0], last=_span(rows)[1]))
    retired += history + shown_retired
    retired = [r for r in retired if r["live"]["n"] or r["rows"]]
    key = lambda l: (-(l["live"]["n"]), l["name"])
    running.sort(key=lambda l: (GROUPS.index(l["group"]) if l["group"] in GROUPS else 9, -(l["live"]["roi"] or -9), l["name"]))
    waiting.sort(key=lambda l: l["name"])
    retired.sort(key=lambda l: (l["live"]["roi"] if l["live"]["roi"] is not None else 9, l["name"]))
    tiles = dict(running=combine([l["live"] for l in running]), retired=combine([l["live"] for l in retired if l["live"]["n"]]),
                 everything=combine([l["live"] for l in running + retired if l["live"]["n"]]),
                 n_running=len(running), n_retired=len([r for r in retired if r["live"]["n"]]), n_waiting=len(waiting))
    return dict(running=running, waiting=waiting, retired=retired, tiles=tiles)


def _span(rows, today=None):
    """(first kickoff, last bet day). The last bet is the day the order was placed (`at`, from 2026-11-30), else its kickoff, and never a
    future day: an open bet on a match still to be played is not "last bet today" by its kickoff."""
    kos = sorted(str(o.get("ko") or "") for o in rows if o.get("ko"))
    today = today or dt.datetime.now(dt.timezone.utc).date().isoformat()
    placed = sorted(d for d in (str(o.get("at") or o.get("ko") or "") for o in rows) if d and d[:10] <= today)
    return (kos[0] if kos else None), (placed[-1] if placed else None)


def _pulled_name(key):
    import sandbox_sources as S
    src, _, sport = key.partition("|")
    try:
        return S.scoped_rule(src, sport)
    except Exception:                                            # noqa: BLE001
        return src


def _pulled_market(key):
    import sandbox_sources as S
    sport = key.partition("|")[2]
    return S.SPORTS.get(sport) or S.OWN_LEDGER_SPORTS.get(sport) or None


# ---------------------------------------------------------------------------------------------- html
def _pct(x, n=None):
    if x is None:
        return '<span class="mut">—</span>'
    cls = "mut" if (n is not None and n < EARLY_N) else ("pos" if x > 0 else "neg" if x < 0 else "mut")
    return f'<span class="{cls}">{x * 100:+.1f}%</span>'


def _paper_wl(paper):
    if not paper or not paper.get("n"):
        return "—"
    return f'{paper["won"]}–{paper["n"] - paper["won"]}'


def _ago(when, now=None):
    """'3d ago' / 'today' for a bet's day, or '' when unreadable."""
    try:
        d = dt.datetime.fromisoformat(str(when).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    n = int(((now or dt.datetime.now(dt.timezone.utc)) - d).total_seconds() // 86400)
    return "today" if n <= 0 else f"{n}d ago"


def dated_name(l):
    """A running lane's display name (2026-11-28): its plain name plus the day its live record starts, so two lanes never share a name."""
    import rule_names as RN
    nm = str(l["name"])
    src, _, sport = str(l.get("key") or "").partition("|")
    if RN.fixed_name(src):
        return RN.fixed_name(src)
    if RN.plain_for(src):                                   # one name map for Production and Soccer (rule_names.py)
        nm = RN.plain_for(src)
    if " · from " not in nm and RN.start_day(src, sport or None):   # dated by the day the lane's paper record began, the day Soccer prints
        return RN.dated(nm, src, sport or None)
    start = l.get("since") or l.get("listed")      # a lane with no live bet yet is dated by the day it entered Production
    if start and " · from " not in nm:
        nm += f" · from {_day(start)}"
    return nm


def retired_name(l):
    """A retired lane's name: the shared plain name and its dated form where rule_names knows the lane, else the name it was retired under."""
    import rule_names as RN
    src, _, sport = str(l.get("key") or "").partition("|")
    if RN.fixed_name(src):
        return RN.fixed_name(src)
    if RN.plain_for(src):
        return RN.dated(RN.plain_for(src), src, sport or None)
    return str(l["name"])


def _lane(l, retired=False, now=None):
    live = l["live"]
    bits = []
    if l["since"]:
        bits.append(f'Live since {esc(_day(l["since"]))}')
    if l["last"]:
        bits.append(f'last bet {esc(_day(l["last"]))}')
    lines = [f'<p class="sm">{" · ".join(bits)}</p>'] if bits else []
    if live["flat"]:
        lines.append(f'<p class="sm mut">{live["flat"]} more closed flat (within 2% of cost), not counted as a win or a loss.</p>')
    if live["open"]:
        lines.append(f'<p class="sm mut">{live["open"]} bet{"s" if live["open"] != 1 else ""} still open.</p>')
    for n in l.get("notes") or []:
        lines.append(f'<p class="sm mut">{esc(n)}</p>')
    if l.get("rule"):
        lines.append(f'<p class="sm">Rule: {esc(l["rule"])}</p>')
    if l.get("market"):
        lines.append(f'<p class="sm mut">Market: {esc(l["market"])}.</p>')
    if not retired and l.get("paper") is not None:
        p = l["paper"]
        bit = f'Paper (same rule, graded without placing bets): {_paper_wl(p)}'
        if p.get("roi") is not None and p.get("n"):
            bit += f', {p["roi"] * 100:+.1f}% after fees'
        lines.append(f'<p class="sm mut">{esc(bit)}.</p>')
    if l.get("clv"):
        lines.append(f'<p class="sm mut">Price move after the bet was logged: {esc(l["clv"])}.</p>')
    paper = ("" if retired else f'<span class="lp mut">{esc(_paper_wl(l.get("paper")))}</span>')
    body = "".join(lines) or '<p class="sm mut">Nothing more to say yet.</p>'
    tag = ""
    if not retired and l.get("last") and _ago(l["last"], now):
        tag = f' <span class="sm mut">· last bet {esc(_ago(l["last"], now))}</span>'
    return (f'<details class="lane"><summary><span class="ln">{esc(retired_name(l) if retired else dated_name(l))}{tag}</span>'
            f'<span class="lw">{live["won"]}–{live["lost"]}</span><span class="lr">{_pct(live["roi"], live["n"])}</span>{paper}</summary>'
            f'<div class="lane-body">{body}</div></details>')


def _head(retired=False):
    return ('<div class="lane-head"><span class="ln">Lane</span><span class="lw">Live</span><span class="lr">Return</span>'
            + ('' if retired else '<span class="lp">Paper</span>') + '</div>')


def _group(title, lanes, retired=False, opened=True, now=None):
    rec = combine([l["live"] for l in lanes if l["live"]["n"]]) if any(l["live"]["n"] for l in lanes) else None
    head = (f'<span class="mut sm">· live record {_pct(rec["roi"], rec["n"])} · {rec["won"]}–{rec["lost"]} · '
            f'{len(lanes)} lane{"s" if len(lanes) != 1 else ""}</span>') if rec else f'<span class="mut sm">· {len(lanes)} lane{"s" if len(lanes) != 1 else ""}</span>'
    if retired:
        rows = "".join(_lane(l, retired, now) for l in lanes)
    else:
        # Lanes under EARLY_N settled live bets sit under their own divider (2026-11-28): still ranked by return, but not at the top of the group.
        ready = [l for l in lanes if l["live"]["n"] >= EARLY_N]
        early = [l for l in lanes if l["live"]["n"] < EARLY_N]
        rows = "".join(_lane(l, retired, now) for l in ready)
        if early:
            rows += (f'<div class="lane-head too-early"><span class="ln">Too early (under {EARLY_N} live bets)</span></div>'
                     + "".join(_lane(l, retired, now) for l in early))
    return (f'<details class="fold lanes"{" open" if opened else ""}><summary><h3>{esc(title)}</h3>{head}</summary>'
            f'{_head(retired)}{rows}</details>')


def _waiting_lane(l):
    bits = []
    if l["live"]["open"]:
        bits.append(f'{l["live"]["open"]} bet{"s" if l["live"]["open"] != 1 else ""} placed, none settled yet')
    else:
        bits.append("No live bet yet")
    paper = l.get("paper") or {}
    lines = [f'<p class="sm">{esc(" · ".join(bits))}.</p>']
    for n in l.get("notes") or []:
        lines.append(f'<p class="sm mut">{esc(n)}</p>')
    if l.get("rule"):
        lines.append(f'<p class="sm">Rule: {esc(l["rule"])}</p>')
    if paper.get("n"):
        lines.append(f'<p class="sm mut">Paper (same rule, graded without placing bets): {_paper_wl(paper)}.</p>')
    return (f'<details class="lane"><summary><span class="ln">{esc(dated_name(l))}</span><span class="lw mut">0–0</span>'
            f'<span class="lr mut">—</span><span class="lp mut">{esc(_paper_wl(paper))}</span></summary><div class="lane-body">{"".join(lines)}</div></details>')


def tile(label, rec, extra=""):
    if not rec or not rec["n"]:
        return f'<div class="tile"><b class="mut">—</b><span>{esc(label)}</span></div>'
    return (f'<div class="tile"><b>{_pct(rec["roi"])}</b><span>{esc(label)}</span>'
            f'<span class="sub sm">{rec["won"]}–{rec["lost"]}{esc(extra)}</span></div>')


def tiles_html(model):
    t = model["tiles"]
    return ('<div class="tiles tiles3">'
            + tile("Lanes running now", t["running"], f' · {t["n_running"]} running' + (f' + {t["n_waiting"]} waiting for a first bet' if t.get("n_waiting") else ""))
            + tile("Retired lanes", t["retired"], f' · {t["n_retired"]} lanes')
            + tile("All lanes ever", t["everything"], f' · {t["n_running"] + t["n_retired"]} lanes')
            + '</div>')


APPROVED_PATH = os.path.join(PL.ROOT, "data", "approved_lanes.json")


def load_approved(path=None):
    """The lanes Olu has approved that are not betting yet (data/approved_lanes.json, a list of dicts with key, name, venue, stake, waiting_on, record).
    Any session that builds or ships a lane adds its row there and removes it when the lane is in the live list. [] when the file is missing."""
    try:
        with open(path or APPROVED_PATH) as f:
            rows = json.load(f)
    except (OSError, ValueError):
        return []
    rows = rows.get("lanes") if isinstance(rows, dict) else rows
    return [r for r in (rows or []) if isinstance(r, dict) and r.get("key") and r.get("name")]


def approved_rows(model, approved):
    """The registry rows still to show: a lane is listed here until it is in the live list (running or waiting for a first bet), never in both."""
    live = {l["key"] for l in (model.get("running") or []) + (model.get("waiting") or [])}
    return [r for r in approved if r["key"] not in live]


def approved_html(rows):
    """'Approved, going live': one row per approved lane that is not betting yet. Counted apart from running and waiting-for-a-first-bet lanes."""
    if not rows:
        return ""
    import rule_names as RN
    rows = [dict(r, name=RN.fixed_name(r["key"]) or r["name"]) for r in rows]     # the shared name map wins over the registry's free text (2026-12-01)
    def row(r):
        bits = [r.get("venue"), r.get("stake")]
        # venue and stake sit in the body: the summary row is a fixed grid (name, W-L, return, paper) and long text there overflows a phone
        body = [f'<p class="sm">{" · ".join(esc(b) for b in bits if b)}</p>'] if any(bits) else []
        body.append(f'<p class="sm">{esc(r["status"])}</p>' if r.get("status") else f'<p class="sm">Waiting on: {esc(r.get("waiting_on") or "—")}</p>')
        if r.get("record"):
            body.append(f'<p class="sm mut">Paper / control record so far: {esc(r["record"])}</p>')
        if r.get("note"):
            body.append(f'<p class="sm mut">{esc(r["note"])}</p>')
        return (f'<details class="lane approved-lane" data-key="{esc(r["key"])}"><summary><span class="ln">{esc(r["name"])}</span>'
                f'<span class="lw mut">0–0</span><span class="lr mut">—</span><span class="lp mut">—</span></summary><div class="lane-body">{"".join(body)}</div></details>')
    return (f'<details class="fold lanes approved" id="approved" open><summary><h3>Approved, going live</h3>'
            f'<span class="mut sm">· {len(rows)} lane{"s" if len(rows) != 1 else ""} approved, not betting yet (not counted as running or waiting for a first bet)</span></summary>'
            f'{"".join(row(r) for r in rows)}</details>')


def unplaced_html():
    """'Pulled before a first live bet': one dated line per lane taken off Production with no live bet on record (production_live.PULLED_UNPLACED).
    Not counted as running, waiting or retired: it has no live record."""
    if not PL.PULLED_UNPLACED:
        return ""
    rows = "".join(f'<details class="lane approved-lane"><summary><span class="ln">{esc(name)}</span><span class="lw mut">0–0</span><span class="lr mut">—</span>'
                   f'<span class="lp mut">—</span></summary><div class="lane-body"><p class="sm">Pulled {esc(_day(on))}.</p><p class="sm mut">{esc(why)}</p></div></details>'
                   for name, on, why in PL.PULLED_UNPLACED)
    n = len(PL.PULLED_UNPLACED)
    return (f'<details class="fold lanes unplaced" id="pulled-unplaced"><summary><h3>Pulled before a first live bet</h3>'
            f'<span class="mut sm">· {n} lane{"s" if n != 1 else ""}, no live record (not counted above)</span></summary>{rows}</details>')


def section_html(model, now=None, approved=None):
    """The lane section: 'Approved, going live' first, then sport groups of running lanes, 'Waiting for the first live bet', and 'Retired lanes'. Every group folds."""
    by = {g: [] for g in GROUPS}
    for l in model["running"]:
        by.setdefault(l["group"], []).append(l)
    parts = [approved_html(approved_rows(model, load_approved() if approved is None else approved))]
    parts += [_group(g, by[g], now=now) for g in GROUPS if by.get(g)]
    parts += [_group(g, ls, now=now) for g, ls in by.items() if g not in GROUPS and ls]
    if model["waiting"]:
        w = model["waiting"]
        parts.append(f'<details class="fold lanes"><summary><h3>Waiting for the first live bet</h3>'
                     f'<span class="mut sm">· {len(w)} lane{"s" if len(w) != 1 else ""}</span></summary>'
                     f'{_head()}{"".join(_waiting_lane(l) for l in w)}</details>')
    r = model["retired"]
    if r:
        parts.append(_group("Retired lanes", r, retired=True, opened=False, now=now))
    parts.append(unplaced_html())
    return "".join(parts)
