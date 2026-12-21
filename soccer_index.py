"""The Soccer page as one ranked index (2026-11-28, Olu: "see everything at one roll", like nba.html).

Presentation only: no rule or ledger changes. Every figure is read from the ledgers the page already reads.

  * One table per stage, open: Production, Sandbox (paper), and the Club 82 lanes with their every-game controls. Each table
    is ranked on every build: best ROI first, ties to the larger settled count. A rule with under 10 settled sits below a
    "Too early (under 10 settled)" divider, ranked the same way.
  * One basis a row reads from, so its badge, record, ROI and verdict cannot disagree. A Production rule reads its LIVE record
    (the follower's own fills, settled by Kalshi) when it has any; with none yet it reads its paper record and says so in the
    stage cell. A Sandbox rule reads its paper record from the rule's start. The other record stays inside the row's details.
  * Percentages only: a pick's result reads as a return on the stake, never a money amount.
  * A pooled row says it is pooled; every record states its date span.
  * Pick lists inside a row's details are capped at the latest 10 (the page weighed 1.1 MB when each rule embedded its whole list).
"""
import datetime as dt
import html as _h
import re

import club82 as C
import fmt
import lane_controls as LC
import production_overview as PO
import club_v2_page as P
import nba_index as NI
import sport_page as SP

TOO_EARLY = 10
# Controls and baselines on this page, folded into the lanes they judge (lane_controls.fold).
CONTROLS = {
    "btts_sa_no": dict(label="BTTS NO on Argentina's matches", parents=["btts_sa_arg"]),
    "pl_o25_fade_all": dict(label="NO on over 2.5, every Premier League match", parents=["pl_o25_fade"]),
    "corners_fav_fade_all": dict(label="Yes on the same rung, every match (no favourite filter)", parents=["corners_fav_fade"]),
    "afq_ctrl_fav": dict(label="favourite to score at 85c or more", parents=["afq_dog_score"]),
    "afq_ctrl_u35": dict(label="NO on over 3.5 under 80c", parents=["afq_u35_80"]),
    "futures_longshot_no_top4": dict(label="Top 4 market", parents=["futures_longshot_no"]),
    "futures_longshot_no_relegation": dict(label="Relegation market", parents=["futures_longshot_no"]),
}


def _xcontrols():
    """The every-match controls of the running label rules (soccer_rules.XCTRL, from 2026-12-05): each folds inside the rule rows it judges, the cell reading "from Dec 5" until it settles."""
    import soccer_rules as SR
    import soccer_rules_production as RP
    src = lambda k: RP.PAIRS[k][0] if k in RP.PAIRS else f"sr_{k.lower()}"      # noqa: E731
    out = {}
    for k, x in SR.XCTRL.items():
        out[k] = dict(label=f"{x['name']}, same window and read, no label test", parents=[src(p) for p in x["parents"]], since=x["since"])
    CONTROLS["pl_o25_fade_all"]["parents"] = ["pl_o25_fade", src("A6")]
    CONTROLS["pl_o25_fade_all"]["since"] = SR.FADE_REGISTERED
    return out


CONTROLS.update(_xcontrols())
PICK_CAP = 10
PICK_ROW = re.compile(r"<tr\b.*?</tr>", re.S)
LI_ROW = re.compile(r'<li class="rule-pick".*?</li>', re.S)
RULES_FROM = {"v1": "Nov 23", "cushion": "Nov 25", "value": "Nov 25", "control": "Nov 23"}   # the day each version's rules started (club82.py REGISTERED / v2 note)
VKIND = (("v1", "v1"), ("cushion", "v2 cushion"), ("value", "v2 value"), ("control", "control"))
KIND_TITLE = {"u35": "Under 3.5", "tt15": "Team 2+"}
KIND_MARKET = {"u35": "Under 3.5 · NO", "tt15": "Team over 1.5 · YES"}


def esc(x):
    return _h.escape("" if x is None else str(x))


APPROVED_TEXT = "Approved for Production · waiting for the March 2027 window"


def _approved_keys():
    """The pair keys the Production page lists as approved and waiting (data/approved_lanes.json); empty when unreadable. Wording only: nothing here switches a lane."""
    try:
        return {r["key"] for r in PO.load_approved()}
    except Exception:                                        # noqa: BLE001
        return set()


# ------------------------------------------------------------------ percentages, never money
def pct_of_stake(profit, stake=100.0):
    """A result as a return on the stake (fmt.pct_of_stake)."""
    return fmt.pct_of_stake(profit, stake)


# ------------------------------------------------------------------ light pick lists
RETIRED_CAP = 3


def cap(html, row=None, n=None):
    """Keep the latest `n` rows (10; 3 for a retired rule, which takes no new picks) of every pick table and pick list in a row's details (they are written newest first), and say how many were left out."""
    if n is None:
        n = RETIRED_CAP if (row and (row.get("gone") or row.get("v") == "retired")) else PICK_CAP

    def trim(m, rx, header_row):
        block = m.group(0)
        rows = rx.findall(block)
        data = [r for r in rows if "<th" not in r] if header_row else rows
        if len(data) <= n:
            return block
        drop = data[n:]
        for r in drop:
            block = block.replace(r, "", 1)
        return block + f'<p class="sm mut">Latest {n} of {len(data)} shown.</p>'
    html = re.sub(r"<table\b.*?</table>", lambda m: trim(m, PICK_ROW, True), html, flags=re.S)
    return re.sub(r'<ul class="rule-picks">.*?</ul>', lambda m: trim(m, LI_ROW, False), html, flags=re.S)


# ------------------------------------------------------------------ date spans, pooled
def _day(raw):
    try:
        t = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t.date()


def span_text(days):
    days = sorted(x for x in days if x)
    if not days:
        return "dates not recorded"
    f = lambda x: f"{x.strftime('%b')} {x.day}"                   # noqa: E731
    return f(days[0]) if days[0] == days[-1] else f"{f(days[0])} – {f(days[-1])}"


def spans_by_source(d):
    """{(source, sport): [start days of the settled picks]} from the ledger the page reads."""
    import sandbox_track as T
    out = {}
    for q in T.bet_rows(d):
        if q.get("status") in ("won", "lost"):
            out.setdefault((q.get("source"), q.get("sport")), []).append(_day(q.get("start") or q.get("date")))
    return out


MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
KICK_DAY = re.compile(r"<td>([A-Z][a-z]{2}) (\d{1,2})(?:,\s|\s)\d{1,2}:\d\d")      # '<td>Nov 23, 2:00 PM CT' and '<td>Nov 29 04:00 UTC'
READ_RANGE = re.compile(r"game days read, ([A-Z][a-z]{2}) (\d{1,2}), \d{1,2}:\d\d [AP]M CT to ([A-Z][a-z]{2}) (\d{1,2}), ")   # 'read, Nov 19, 6:00 PM CT to Dec 1, 6:00 PM CT' 


def days_from_entries(html, today=None, only_read_range=False):
    """The kickoff days in an own-ledger lane's entries table ('Nov 23, 2:00 PM CT'): a month after this one's is last year's."""
    today = today or dt.date.today()
    out = []
    pairs = [] if only_read_range else list(KICK_DAY.findall(html or ""))
    for m in READ_RANGE.findall(html or ""):
        pairs += [m[:2], m[2:]]
    for mon, day in pairs:
        if mon in MONTHS:
            y = today.year - (1 if MONTHS[mon] > today.month + 1 else 0)
            try:
                d = dt.date(y, MONTHS[mon], int(day))
            except ValueError:
                continue
            if d <= today:                           # a kickoff still to come is not part of the record's dates
                out.append(d)
    return out


POOLED_NAME = re.compile(r"(_all$|^sr_.*_all|pooled)")
POOLED_LABEL = re.compile(r"\b(every|all)\b.*\b(leagues?|teams?|matches)\b|\bpooled\b", re.I)


def is_pooled(row, name):
    return bool(POOLED_NAME.search(row.get("name") or "") or POOLED_LABEL.search(name or ""))


# ------------------------------------------------------------------ Club 82 as index rows
def _picks(state, ln):
    return ((state.get("rules") or {}).get(ln) or {}).get("picks") or []


# Club 82 Under 3.5 retired 2026-12-04 (Olu, the Soccer review): each version's final record, with the every-match control it ended behind.
CLUB82_RETIRED = {
    "u35": {"v1": "13\u20137, \u22124.7% after fees on 20", "value": "12\u20136, \u22127.8% after fees on 18", "cushion": "11\u20137, \u221212.2% after fees on 18",
            "control": "47\u201331, \u22123.1% after fees on 78"},
    # Team 2+ retired 2026-12-10 (Olu): decided at 13 to 18 settled, each negative after fees ("why" replaces the behind-the-control wording).
    "tt15": {"v1": "12\u20136, \u22125.4% after fees on 18", "value": "9\u20134, \u22120.3% after fees on 13", "cushion": "9\u20135, \u22128.9% after fees on 14",
             "control": "127\u2013152, \u22124.6% after fees on 279", "why": True},
}


def club82_rows(state, now=None):
    """One row per market and version (v1, v2 cushion, v2 value) and its control: 8 in all. The same shape as Club 90's rows on nba.html.
    A kind that has ended (C.ENDED_KINDS) comes back with its rows retired: gone text, the retired verdict and stage."""
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    for k in C.KINDS:
        ids = {"v1": C.lane(k), "cushion": C.lane_v2(k, "cushion"), "value": C.lane_v2(k, "value"), "control": C.lane(k, True)}
        ctl = P.stats(_picks(state, ids["control"]), C.cost)
        for kind, label in VKIND:
            if kind == "control":                      # the every-match control shows inside each version, never as its own row
                continue
            picks = _picks(state, ids[kind])
            s = P.stats(picks, C.cost)
            title = f"Club 82 · {KIND_TITLE[k]} · {label} · {RULES_FROM[kind]} rules"
            control_line = f'<p class="sm lane-controls"><b>with filter:</b> {esc(LC.record_text(dict(n=s["n"], won=s["won"], roi_fee=s["ret"])))} · <b>every match (control):</b> {esc(LC.record_text(dict(n=ctl["n"], won=ctl["won"], roi_fee=ctl["ret"])))}</p>'
            what = {"v1": f"Bets {KIND_TITLE[k].lower()} when a team clears {C.THRESHOLD * 100:.0f}% over {C.MIN_GAMES}+ games before the kickoff.",
                    "cushion": "Same gate as v1; bets the hardest listed rung the team still clears at the club rate over 10+ games.",
                    "value": "Same gate as v1; bets the rung with the biggest hit rate minus cost, 5 points or more.",
                    "control": f"Every match's {KIND_TITLE[k].lower()} read at the same moment, qualifying or not."}[kind]
            bets = P.bets_block(picks, lambda p: p["match"], lambda p, kk=kind: f"{kk if kk != 'control' else 'control'} · {p.get('team', '')} {p.get('rung', '')}",
                                lambda p: None if p.get("profit") is None else p["profit"] / 100, limit=PICK_CAP)
            days = [_day(p.get("start")) for p in picks if p.get("status") in ("won", "lost")]
            a = dict(n=s["n"], won=s["won"], n_price=0, roi_fee=s["ret"], expected=None, unit="bet")
            ended = C.kind_ended(k, now) and CLUB82_RETIRED.get(k)
            if ended and CLUB82_RETIRED[k].get("why"):
                gone = (f"Retired {C.ENDED_KINDS[k]}: decided at {CLUB82_RETIRED[k][kind].split(' on ')[-1]} settled, negative after fees: {CLUB82_RETIRED[k][kind]}. "
                        f"No new entries from that day; the every-match control ({CLUB82_RETIRED[k]['control']}) stops with it, its rows stay on file and open bets still settle into the final record.")
            else:
                gone = (f"Retired {C.ENDED_KINDS[k]}: behind its every-match control ({CLUB82_RETIRED[k]['control']}): {CLUB82_RETIRED[k][kind]}. "
                        "No new entries from that day; the control stops with it, its rows stay on file and open bets still settle.") if ended else None
            out.append(dict(gone=gone,
                name=ids[kind], sport="soccer_club82", meta=dict(label=title, kind="Rule"), a=a, prod=False, open=s["open"], since=C.REGISTERED,
                v="retired" if gone else NI.verdict(s["n"], s["ret"]), label=title, market=KIND_MARKET[k], stage_text="Retired" if gone else "Sandbox · paper",
                control=ctl, read=NI.read_text(s["n"]), span=span_text(days), club82=True,
                detail_html=cap(control_line + f'<p class="sm">{esc(what)} Paper only, on Kalshi; the price is read 30 to 60 minutes before the kickoff and held to settlement. '
                            f'Registered {esc(C.REGISTERED)}; read at {C.REVIEW_AT[0]} settled, then {C.REVIEW_AT[1]}.</p>{bets}')))
    return out


# ------------------------------------------------------------------ one basis per row
def _live_blob():
    import production_live as PL
    return PL.load()


def _live_ok(row):
    lv = row.get("_live")
    return bool(row.get("prod") and lv and lv.get("n"))


def display(row, name, spans):
    """A copy of the row that reads from ONE basis: Production its live record (paper when it has no live bet yet), Sandbox its paper record."""
    r = dict(row)
    a = row["a"]
    r["early"] = None                                           # the Early badge counted another basis (bets since the move)
    if row.get("club82"):
        r["pooled"] = False
        return r
    pair = row.get("pair") or f'{row["name"]}|{row["sport"]}'
    earlier = None
    if row.get("prod") and pair in PO.FRESH:            # relaunched on a fresh live record: the row reads that record (none yet is a 0), the earlier run is history
        import production_live as PL
        earlier = PO.lane_earlier(pair, PL.load())
        lv = row.get("_live") or dict(won=0, lost=0, flat=0, n=0, roi=None)
        r["a"] = dict(n=lv["n"], won=lv["won"], n_price=0, roi_fee=lv.get("roi"), expected=None, unit=a.get("unit") or "bet")
        r["stage_text"] = f"Production · fresh live record from {PO._day(PO.FRESH[pair])}"
        r["v"] = NI.verdict(lv["n"], lv.get("roi"))
        r["read"] = NI.read_text(lv["n"])
        r["_basis"] = "live"
        if earlier:
            rec = earlier[0]
            r["earlier_html"] = (f'<p class="sm lane-controls"><b>earlier run ({esc(PO._day(earlier[1]))} – {esc(PO._day(earlier[2]))}):</b> '
                                 f'{rec["won"]}–{rec["lost"]}' + (f', {fmt.pct(rec["roi"], sign=True)}' if rec.get("roi") is not None else "")
                                 + ' live, kept as history; the live record starts again on '
                                 f'{esc(PO._day(PO.FRESH[pair]))}.</p>')
    elif _live_ok(row):
        lv = row["_live"]
        r["a"] = dict(n=lv["n"], won=lv["won"], n_price=0, roi_fee=lv.get("roi"), expected=None, unit=a.get("unit") or "bet")
        r["stage_text"] = "Production · live"
        r["v"] = row["v"] if row.get("v") in ("retired", "removed", "build_fail") else NI.verdict(lv["n"], lv.get("roi"))
        r["read"] = NI.read_text(lv["n"])
        r["_basis"] = "live"
    else:
        r["stage_text"] = "Production · no live bet yet" if row.get("prod") else "Sandbox · paper"
        r["read"] = NI.read_text(int(a.get("n") or 0)) + (" · paper record" if row.get("prod") else "")
        r["_basis"] = "paper"
        closed = None if row.get("prod") else PO.lane_closed(pair, _live_blob())
        if closed and closed[0]["n"]:                     # a Sandbox row that traded live and was pulled: its closed live record sits beside the paper one
            rec, first, last = closed
            roi = f", {fmt.pct(rec['roi'], sign=True)}" if rec.get("roi") is not None else ""
            r["live_closed"] = f"live {PO._day(last)}, ended: {rec['won']}–{rec['lost']}{roi}"
            r["stage_text"] = f"Sandbox · paper · live {PO._day(last)}, ended"
            r["read"] = r["read"] + f" · {r['live_closed']}"
            r["earlier_html"] = (f'<p class="sm lane-controls"><b>live run ({esc(PO._day(first) if PO._day(first) == PO._day(last) else PO._day(first) + " – " + PO._day(last))}, ended):</b> '
                                 f'{rec["won"]}–{rec["lost"]}{roi} live, stake-weighted after fees, then pulled. The paper record beside it keeps running.</p>')
    if r.get("_basis") == "paper" and not row.get("prod") and not row.get("gone") and f'{row["name"]}|{row["sport"]}' in _approved_keys():
        r["stage_text"] = APPROVED_TEXT                      # the Production page's 'Approved, going live' list (data/approved_lanes.json): the same words here
    own = row.get("own") or {}
    days = (spans.get((row["name"], row["sport"])) or row.get("span_days") or days_from_entries(own.get("entries"))
            or days_from_entries(own.get("details"), only_read_range=True))     # a lane that prints its own range ('12 game days read, Nov 19 ... to Dec 1')
    if row.get("prod") and pair in PO.FRESH:
        r["span"] = f"from {PO._day(PO.FRESH[pair])}"
    else:
        r["span"] = span_text(days) if days else (f"since {row['since'][:10]}" if row.get("since") else ("no settled bets yet" if not int(a.get("n") or 0) else "dates not recorded"))
    if row.get("gone") or row.get("v") == "retired":
        r["stage_text"] = "Retired"
    r["pooled"] = is_pooled(row, name)
    r["_paper"] = row["a"]
    pop = a.get("pop") or {}
    if pop.get("n") and not r.get("controls") and not row.get("gone"):       # 2026-12-05: the population the tracker already judges this rule against, as its control (a separate cell, never in the live record)
        r["controls"] = [dict(name="population", since=None, a=dict(n=pop["n"], won=pop["won"], roi_fee=pop["roi"]),
                              label=("the same side on every Kalshi match " + ("in this rule's league and line" if pop.get("scoped") else "of this market in the same scope")
                                     + ", same dates, rebuilt from the stored market midpoints, before fees: a control, never part of the live record"))]
    return r


def rank_key(r):
    if r.get("control_row"):
        return (True, 0, 0, str(r.get("label")))
    """Early below the divider; best ROI first; ties to the larger settled count; then the name."""
    a = r["a"]
    n = int(a.get("n") or 0)
    roi = a.get("roi_fee") if n and a.get("roi_fee") is not None else float("-inf")
    return (n < TOO_EARLY, -roi, -n, str(r.get("label") or r["name"]))


def unique_names(rows, name_of):
    """{id(row): display name}: one name per lane version; two rows that would share a name say how they differ (the date their rule started)."""
    import rule_names as RN
    # One name map with the Production page (rule_names.py): the lane version's name plus the day its paper record began.
    names = [RN.dated(name_of(r), r.get("name"), r.get("sport")) for r in rows]
    out = {}
    for r, nm in zip(rows, names):
        if names.count(nm) > 1 and " · from " not in nm:
            d0 = _day(r.get("since")) if r.get("since") else None
            nm = f"{nm} · from {d0.strftime('%b')} {d0.day}" if d0 else f"{nm} · {r['name']}"
        out[id(r)] = nm
    return out


# ------------------------------------------------------------------ cells
def stage_cell(r):
    return esc(r.get("stage_text") or ("Production" if r.get("prod") else "Sandbox · paper"))


def control_cell(r):
    shared = LC.cell_html(r)
    if shared:
        return shared
    c = r.get("control")
    if c is None:
        return "—"
    return f'{P.wl(c)} · {P.pct(c["ret"])}'


def read_cell(r):
    n = int((r.get("a") or {}).get("n") or 0)
    pooled = ' · <b>pooled</b>' if r.get("pooled") else ""
    return f'{esc(r.get("read") or NI.read_text(n))}<small class="mut"> · {esc(r.get("span") or "dates not recorded")}{pooled}</small>'


# ------------------------------------------------------------------ the section
def _table(sp, d, now, ident, title, hint, rows, scoped, divider=True):
    ctl = [r for r in rows if r.get("control_row")]
    rows = [r for r in rows if not r.get("control_row")]
    ranked = sorted(rows, key=rank_key)
    read = [r for r in ranked if int((r["a"] or {}).get("n") or 0) >= TOO_EARLY]
    early = [r for r in ranked if int((r["a"] or {}).get("n") or 0) < TOO_EARLY]
    body = "".join(SP.rule_row(sp, d, r, now, scoped, []) for r in read)
    if early:
        body += (f'<div class="sp-divider" data-divider="too-early" role="separator">Too early (under {TOO_EARLY} settled)</div>'
                 + "".join(SP.rule_row(sp, d, r, now, scoped, []) for r in early))
    if ctl:
        body += ('<div class="sp-divider" data-divider="controls" role="separator">Every-game controls (not rules)</div>'
                 + "".join(SP.rule_row(sp, d, r, now, scoped, []) for r in ctl))
    n = f'{len(rows)} rule{"s" if len(rows) != 1 else ""}' + (f' · {len(ctl)} control{"s" if len(ctl) != 1 else ""}' if ctl else "")
    return (f'<details class="fold sp-sandbox sp-ranked" id="{ident}" open><summary><h3>{esc(title)}</h3>'
            f'<span class="sm mut">· {esc(n)} · {esc(hint)}</span></summary>'
            f'<div class="sp-rules-list" data-list="{ident}">{SP.list_head(scoped, sp=sp)}{body}</div></details>')


def club82_split(state, now=None):
    """(running rows, retired rows) of Club 82."""
    rows = club82_rows(state, now)
    return [r for r in rows if not r.get("gone")], [r for r in rows if r.get("gone")]


def running_counts(rows, club_state=None):
    """(Production, Sandbox, Club 82) counts of the rules the Rules list shows as running: the same filter and control fold rules_section uses."""
    live = [r for r in rows if r.get("v") != "retired" and not r.get("gone")]
    live, _ = LC.fold(live, CONTROLS)
    prod = sum(1 for r in live if r.get("prod"))
    return prod, len(live) - prod, len(club82_split(club_state)[0]) if club_state is not None else 0


def rules_section(sp, d, rows, now, ev_list, club_state=None):
    """The Rules section: Production, Sandbox, Club 82, each one ranked open table; Retired rules stay in their own fold."""
    spans = spans_by_source(d)
    live = [r for r in rows if r.get("v") != "retired" and not r.get("gone")]
    live, _folded = LC.fold(live, CONTROLS)
    names = unique_names(live, sp["rule_name"])
    shown = []
    for r in live:
        x = display(r, names[id(r)], spans)
        x["shown_name"] = names[id(r)] + (" · pooled" if x.get("pooled") and "pooled" not in names[id(r)].lower() else "")
        shown.append(x)
    prod = [r for r in shown if r.get("prod")]
    sand = [r for r in shown if not r.get("prod")]
    club = []
    if club_state is not None:
        club = club82_split(club_state)[0]
    scoped = False
    family = "soccer"
    parts = []
    parts.append(_table(sp, d, now, "production", "Production", "live record, best first", prod, scoped) if prod
                 else f'<p class="sp-empty" data-empty="production">No {family} rule is in Production.</p>')
    parts.append(_table(sp, d, now, "sandbox", "Sandbox · paper", "paper record, best first", sand, scoped) if sand
                 else f'<p class="sp-empty" data-empty="sandbox">No {family} rule is in the Sandbox.</p>')
    if club:
        parts.append(_table(sp, d, now, "club82", "Club 82", "versions v controls", club, scoped))
    n_gone = len(sp.get("retired") or [])                    # the Retired section's own count, so the header and the section agree
    count = (f'{len(prod)} Production · {len(sand)} Sandbox' + (f' · {len(club)} Club 82' if club else "") + (f' · {n_gone} retired' if n_gone else ""))
    return (f'<section id="rules" class="sp-section"><div class="sp-section-head"><h2>Rules</h2><span class="sm mut">{esc(count)}</span></div>'
            + "".join(parts) + "</section>")
