"""The NBA page's "Club 90 · quarter & half lines" block (nba_qlines.py), paper only, percentages and cents. Six collapsed sections (1Q 2Q 3Q 4Q 1H 2H),
each with the live qualifying-teams table, the lane's record beside its blind control, recent picks and a collapsed entries table. Never breaks the page:
nba_pace_build wraps the call."""
import datetime as dt
import html as _h
import os

import club_v2_page as P
import fmt
import nba_qlines as Q
import nba_spotter as S

E2K = {v: k for k, v in S.K2E.items()}        # ESPN's NY, SA, GS, NO, UTAH, WSH -> Kalshi's NYK, SAS, GSW, NOP, UTA, WAS, as the rest of the site writes them
NEAR = 0.85                                    # the open table lists teams at this rate or better (qualifying ones included)


def code(t):
    return E2K.get(t, t)


def game_name(text):
    return " @ ".join(code(x) for x in str(text).split(" @ "))


def esc(x):
    return _h.escape(str(x))


def _pct(v, sign=False, d=1):
    return "—" if v is None else (f"{v * 100:+.{d}f}%".replace("-", "−") if sign else f"{v * 100:.{d}f}%")


V2_RULES_DAY = "2026-11-25"                    # v2 cushion and value were pre-registered this day (docs/club_v2_2026-11-25.md); v1 on Q.REGISTERED


def day(x):
    """'2026-11-23' -> 'Nov 23'."""
    t = dt.date.fromisoformat(str(x)[:10])
    return f"{t:%b} {t.day}"


BF_TAG = f" · incl. {day(Q.BACKFILL_DAY)} backfill"        # follows the name of any record that pools in the backfilled first slate


# Each rule is named by the day its rules started (2026-11-29, Olu via the coordinator: dated names, not version numbers).
# 2026-12-03 (Olu: "it's neater to call them filtered version and control -- the dating can be confusing"): named by role, no date. The
# 90% rule is "filtered", its two later variants "filtered · cushion" and "filtered · value", the every-game line "control". The lines and the
# start dates are in each row's details.
KINDS = (("v1", "filtered"), ("cushion", "filtered · cushion"), ("value", "filtered · value"), ("control", "control"))
EARLY = 10                                     # rules with fewer settled live entries sit below the "Too early" divider


def rule_id(sec, d, kind):
    return Q.lane(sec, d, True) if kind == "control" else Q.lane(sec, d) if kind == "v1" else Q.lane_v2(sec, d, kind)


def rungs(state, sec, d, kind):
    """Every rung the rule has entered (or its configured line when it has none), easiest to hardest as written: "58.5/59.5"."""
    rs = sorted({float(p["rung"]) for p in _picks(state, rule_id(sec, d, kind)) if p.get("rung") is not None}) or [float(Q.LINES[sec][d])]
    return "/".join(f"{r:g}" for r in rs)


def line_name(state, sec, d, kind, pooled=False):
    """The one name a Club 90 rule has on the NBA page: section, direction, the rungs it covers, its dated rules. Unique per rule and per record:
    a record that pools in the backfilled first slate (pooled=True) carries it in the name (2026-11-29), the live-only record keeps the plain name.
    Every table on the page names its rows through here, so the two records can never share a name."""
    base = f"{sec} {d} · {dict(KINDS)[kind]}"
    return base + (BF_TAG if pooled and has_backfill(_picks(state, rule_id(sec, d, kind))) else "")


def src_parts(src):
    """(section, direction, kind) of a source lane id: qlines_1H_over -> v1, qlines_1H_over_blind -> control, nba_qlines_v2_1H_over_value -> value."""
    if src.startswith("nba_qlines_v2_"):
        _a, _b, _c, sec, d, kind = src.split("_")
        return sec, d, kind
    parts = src.split("_")
    return parts[1], parts[2], "control" if src.endswith("_blind") else "v1"


def fade_name(state, src):
    """The one name of a fade lane (2026-12-03): "Fade · <line> · every game · Dec 3 rules" for a control's fade, "Fade · <line> · <rule> picks ·
    Dec 3 rules" for a retired rule's. The rungs are the source rule's own, so the fade reads against the rule it fades."""
    sec, d, kind = src_parts(src)
    return f"Fade · {sec} {d} · {dict(KINDS)[kind]}"


def in_sample_fade(picks, src=None):
    """The fade computed on a rule's past live picks, before its fade's start (in-sample, never the headline), taker fee: NO at 1 minus the YES
    bid for an over rule, YES at the ask for an under rule. dict(n, won, roi) over the settled ones."""
    out = dict(n=0, won=0, roi=None)
    prof = cst = 0.0
    start = Q.fade_from(src) if src else Q.FADE_FROM
    for p in picks:
        if p.get("backfilled") or p.get("status") not in ("won", "lost") or p.get("night", "") >= start:
            continue
        px = p.get("ask") if p.get("direction") == "under" else (None if p.get("bid") is None else round(1 - p["bid"], 4))
        if px is None or not 0 < px < 1:
            continue
        c = Q.cost(px)
        win = p["status"] == "lost"                   # the rule's side lost: the other side won
        out["n"] += 1
        out["won"] += win
        prof += (1.0 if win else 0.0) - c
        cst += c
    out["roi"] = prof / cst if cst else None
    return out


def span(picks):
    """'Nov 23 to Nov 28' over the nights the picks cover; one night as 'Nov 23'; none as ''."""
    ns = sorted({p["night"] for p in picks if p.get("night")})
    return "" if not ns else day(ns[0]) if ns[0] == ns[-1] else f"{day(ns[0])} to {day(ns[-1])}"


def live(picks):
    """Live paper entries only: the backfilled first slate stays out."""
    return [p for p in picks if not p.get("backfilled")]


def has_backfill(picks):
    return any(p.get("backfilled") for p in picks)


def live_stats(picks, backfill=False):
    """Won, lost, ROI after fees (sum profit / sum price + fee in), settled, open, first live night and nights, over the live entries only
    (with `backfill`, the backfilled first slate too)."""
    lp = list(picks) if backfill else live(picks)
    done = [p for p in lp if p.get("profit") is not None]
    cost = sum(p["price"] + (p["fee_in"] if p.get("fee_in") is not None else Q.fee(p["price"])) for p in done)
    nights = sorted({p["night"] for p in lp})
    return dict(won=sum(1 for p in done if p["profit"] > 0), n=len(done), open=sum(1 for p in lp if p.get("status") == "open"),
                roi=(sum(p["profit"] for p in done) / cost) if cost else None, since=nights[0] if nights else None, nights=len(nights), entries=len(lp))


# 2026-11-29 (Olu via the coordinator): a rule and its control are ONE row. The control is the same section and direction bet in every game,
# read in the same window with the same spread gate, counted from the night the rule started (the Nov 25 rules from Nov 25), so the two
# records cover the same nights. No control is ever its own row.
RULE_START = {"v1": Q.REGISTERED, "cushion": V2_RULES_DAY, "value": V2_RULES_DAY}
# A control chosen for Production (2026-11-29, Olu): the 2H over line in every game. The 90% filter stays Sandbox paper. The page says "in
# Production" only once nba_qlines_production.pairs() lists the pair (own-feed lanes are never in data/stages.json; it lists it from GO_LIVE).
import nba_qlines_production as _NQP
import nba_qlines_1h_production as _N1H
# 2026-12-21: the 1H under was pulled back to the Sandbox (ENDED_ON set) before any live bet, so its rows read as plain paper controls again.
PROD_CONTROL = {("2H", "over", "v1"): _NQP.NAME, **({} if _N1H.ENDED_ON else {("1H", "under", "v1"): _N1H.NAME})}      # one name (2026-12-03): the line number and the date are in the row's details


def prod_pair(sec, d, kind, now=None, listing=None):
    """The Production pair key (lane|sport) of this rule's control once it is live (nba_qlines_production.pairs()), else None.
    `listing` stands in for that pairs() dict in tests."""
    if (sec, d, kind) not in PROD_CONTROL:
        return None
    try:
        import nba_qlines_production as QP
        import nba_qlines_1h_production as Q1
        if (sec, d, kind) == ("1H", "under", "v1"):
            QP = Q1                                             # the 1H under, every game (2026-12-12): its own feed and pair
        ps = listing if listing is not None else QP.pairs(now)
        return QP.PAIR if QP.PAIR in (ps or {}) else None
    except Exception:                                           # noqa: BLE001
        return None


def prod_note(sec, d, kind, now=None, listing=None):
    """'in Production' / 'chosen for Production, not live yet' for a control picked for Production, else ''."""
    if (sec, d, kind) not in PROD_CONTROL:
        return ""
    return "in Production" if prod_pair(sec, d, kind, now, listing) else "chosen for Production, not live yet"


FILTER_LABEL, CONTROL_LABEL = f"with {Q.THRESHOLD * 100:.0f}% filter", "every game (control)"


def control_picks(state, sec, d, kind):
    """The control's entries on the rule's nights: the blind lane from the night the rule started."""
    rid = rule_id(sec, d, kind)
    end = Q.LATE_ON.get(rid, "9999")              # 2026-12-10 / 12-11 retirees: the control stops on the same night as the rule
    return [p for p in _picks(state, rule_id(sec, d, "control")) if RULE_START[kind] <= p.get("night", "") < end]


def pair(state, sec, d, kind):
    """The rule and its control side by side: {live, all} x {rule, control}; `all` includes the backfilled first slate."""
    rp, cp = _picks(state, rule_id(sec, d, kind)), control_picks(state, sec, d, kind)
    return dict(rule=live_stats(rp), control=live_stats(cp), rule_all=live_stats(rp, True), control_all=live_stats(cp, True),
                backfill=has_backfill(rp) or has_backfill(cp))


def wl(s):
    return f"{s['won']}–{s['n'] - s['won']}"


def ranked(items):
    """(read, early): rules with EARLY+ settled first, then the rest; each by ROI after fees, best first, ties to the larger settled count."""
    key = lambda it: (it["s"]["roi"] is None, -(it["s"]["roi"] or 0.0), -it["s"]["n"], it["name"])     # noqa: E731
    return (sorted([it for it in items if it["s"]["n"] >= EARLY], key=key), sorted([it for it in items if it["s"]["n"] < EARLY], key=key))


def live_items(state):
    """One item per rule with at least one live entry, its control beside it (pair()); ranked on the rule's own live record."""
    out = []
    for sec in Q.SECTIONS:
        for d in Q.DIRS:
            for kind in ("v1", "cushion", "value"):
                pr = pair(state, sec, d, kind)
                if pr["rule"]["entries"]:
                    out.append(dict(rule=rule_id(sec, d, kind), name=line_name(state, sec, d, kind), s=pr["rule"], c=pr["control"],
                                    prod=PROD_CONTROL.get((sec, d, kind)), prod_note=prod_note(sec, d, kind)))
    return out


def live_table(state):
    """The ranked live table, re-ranked on every build: one row per rule, its control beside it. No amounts: record, ROI after fees, settled."""
    read, early = ranked(live_items(state))
    cols = 9
    row = lambda it: (f'<tr data-rule="{esc(it["rule"])}"><td><b>{esc(it["name"])}</b>'   # noqa: E731
                      + (f'<br><span class="sm mut">every game (control): {esc(it["prod_note"])} as {esc(it["prod"])}</span>' if it.get("prod") else "")
                      + f'</td><td class="num">{wl(it["s"])}</td>'
                      f'<td class="num">{_pct(it["s"]["roi"], True)}</td><td class="num">{it["s"]["n"]}</td>'
                      f'<td class="num">{wl(it["c"])}</td><td class="num">{_pct(it["c"]["roi"], True)}</td><td class="num">{it["c"]["n"]}</td>'
                      f'<td class="num">{it["s"]["open"]}</td>'
                      f'<td>{esc(it["s"]["since"] or "—")} · {it["s"]["nights"]} night{"" if it["s"]["nights"] == 1 else "s"}</td></tr>')
    body = "".join(row(it) for it in read)
    if early:
        body += f'<tr class="divider"><td colspan="{cols}" class="mut"><b>Too early (under {EARLY} settled)</b></td></tr>' + "".join(row(it) for it in early)
    if not body:
        body = f'<tr><td colspan="{cols}" class="mut">No live entry yet.</td></tr>'
    f, c = FILTER_LABEL.capitalize(), CONTROL_LABEL.capitalize()
    return (f'<h3 class="sm" id="qlines-live-picks">Club 90 rules, each beside its control</h3><div class="tbl"><table class="qline-live"><tr><th>Line</th>'
            f'<th class="num">{f} · W–L</th><th class="num">{f} · ROI after fees</th><th class="num">{f} · settled</th>'
            f'<th class="num">{c} · W–L</th><th class="num">{c} · ROI after fees</th><th class="num">{c} · settled</th>'
            '<th class="num">Open</th><th>Since</th></tr>' + body + '</table></div>')


def live_tables(state):
    """The top of the Club 90 section (2026-11-28): live paper entries only, from each rule's first live night, ranked best ROI first."""
    every = [p for v in (state.get("rules") or {}).values() for p in v.get("picks") or []]
    left = f" (the backfilled first slate, {esc(Q.BACKFILL_DAY)}, is left out)" if has_backfill(every) else ""
    return (f'<div id="qlines-live"><p class="sm mut">Live paper entries only{left} · ranked by the rule\'s own ROI after fees on every build · '
            f'each rule sits beside its control (the same line in every game, same window and spread gate, from the night the rule started) · '
            f'under {EARLY} settled sits below the divider</p>{live_table(state)}</div>')


def _picks(state, ln):
    return ((state.get("rules") or {}).get(ln) or {}).get("picks") or []


def _won_lost(s):
    return f"{s['won']}-{s['n'] - s['won']}"


def record_row(state, sec, d):
    a, b = Q.stats(_picks(state, Q.lane(sec, d))), Q.stats(_picks(state, Q.lane(sec, d, True)))
    return (f'<tr data-source="{esc(Q.lane(sec, d))}"><td><b>{esc(d.capitalize())} {Q.LINES[sec][d]}</b></td>'
            f'<td class="num">{_won_lost(a)}</td><td class="num">{_pct(a["ret"], True)}</td>'
            f'<td class="num">{_won_lost(b)} · {_pct(b["ret"], True)}</td><td class="num">{a["open"]}</td><td>{esc(Q.status_text(a["n"]))}</td></tr>')


def record_table(state, sec):
    return ('<div class="tbl"><table class="qline-record"><tr><th>Lane</th><th class="num">Won-lost</th><th class="num">Return after fees</th>'
            '<th class="num">Blind control</th><th class="num">Open</th><th>Read</th></tr>'
            + "".join(record_row(state, sec, d) for d in Q.DIRS) + "</table></div>")


def teams_table(games, sec, d, full=False):
    rows = Q.team_rows(games, sec, d)
    items = sorted(rows.items(), key=lambda kv: (-(kv[1]["rate"] or 0), -kv[1]["n"], kv[0]))
    if not full:
        items = [kv for kv in items if kv[1]["qualifies"] or ((kv[1]["rate"] or 0) >= NEAR - Q.EPS and kv[1]["n"] >= Q.MIN_GAMES // 2)]
    body = "".join(f'<tr data-team="{esc(t)}"><td><b>{esc(code(t))}</b></td><td class="num">{v["hits"]}/{v["n"]}</td><td class="num">{_pct(v["rate"], d=0)}</td>'
                   f'<td>{"yes" if v["qualifies"] else "no"}</td><td>{esc(v["since"] or "—")}</td></tr>' for t, v in items)
    if not body:
        body = '<tr><td colspan="5" class="mut">No team is at 85% yet.</td></tr>'
    return ('<div class="tbl"><table class="qline-teams"><tr><th>Team</th><th class="num">Hits/games</th><th class="num">Rate</th><th>Qualifies</th><th>Qualified since</th></tr>'
            f'{body}</table></div>')


def _row(p):
    res = {"open": "open", "won": "won", "lost": "lost", "void": "void"}.get(p["status"], p["status"])
    if p.get("ret") is not None:
        res += f" · {_pct(p['ret'], True)}"
    who = "/".join(code(t) for t in p.get("qualifying") or []) or "blind"
    off = "" if not p.get("offset") else f" (line {p['line']}, rung {p['rung']})"
    mark = ' <span class="sm mut">· backfilled</span>' if p.get("backfilled") else ""
    return (f'<tr><td>{esc(fmt.when(p["start"]))}</td><td>{esc(game_name(p["game"]))}</td><td>{esc(p["direction"])} {p["rung"]}{esc(off)}{mark}</td>'
            f'<td class="num">{p["price"] * 100:.0f}c</td><td>{esc(who)}</td><td>{esc(res)}</td></tr>')


HEAD = ('<div class="tbl"><table class="qline-picks"><tr><th>Tip</th><th>Game</th><th>Bet</th><th class="num">Price</th><th>Qualifying</th><th>Result</th></tr>'
        '{}</table></div>')


def picks_html(state, sec):
    lane_picks = [p for d in Q.DIRS for p in _picks(state, Q.lane(sec, d))]
    lane_picks.sort(key=lambda p: (p["start"], p["id"]), reverse=True)
    recent = "".join(_row(p) for p in lane_picks[:5]) or '<tr><td colspan="6" class="mut">No entries yet. A game enters when a team clears the bar before its tip.</td></tr>'
    blind = [p for d in Q.DIRS for p in _picks(state, Q.lane(sec, d, True))]
    blind.sort(key=lambda p: (p["start"], p["id"]), reverse=True)
    allrows = "".join(_row(p) for p in lane_picks) or '<tr><td colspan="6" class="mut">No entries yet.</td></tr>'
    blindrows = "".join(_row(p) for p in blind[:60]) or '<tr><td colspan="6" class="mut">No control rows yet.</td></tr>'
    return (f'<h4 class="sm">Recent picks</h4>{HEAD.format(recent)}'
            f'<details class="section-disclosure"><summary><b>All entries</b><span>{len(lane_picks)} in this section</span></summary>{HEAD.format(allrows)}</details>'
            f'<details class="section-disclosure"><summary><b>Blind control rows</b><span>latest 60 of {len(blind)}</span></summary>{HEAD.format(blindrows)}</details>')


def backfill_counts(state, sec=None):
    """(backfilled, all) lane entries (never the controls), for one section or every one."""
    rows = [p for s in ([sec] if sec else Q.SECTIONS) for d in Q.DIRS for p in _picks(state, Q.lane(s, d))]
    return sum(1 for p in rows if p.get("backfilled")), len(rows)


def last_live_read(state):
    """The newest live read: the latest `at` among the ledger's looks that are not backfilled (a look with only controls or skips counts, a lane entry is not
    needed), else the stored last_live_read stamp, else None."""
    ats = [l["at"] for l in (state.get("looks") or {}).values() if not l.get("backfilled") and l.get("at")]
    return max(ats) if ats else state.get("last_live_read")


def overall(state, blind=False):
    """Won, settled and return after fees over every section and direction, the lane's rows or the controls'."""
    return Q.stats([p for s in Q.SECTIONS for d in Q.DIRS for p in _picks(state, Q.lane(s, d, blind))])


def overall_line(state):
    a, b = overall(state), overall(state, True)
    inc = f" (incl. {day(Q.BACKFILL_DAY)} backfill)" if has_backfill([p for s in Q.SECTIONS for d in Q.DIRS for b in (False, True) for p in _picks(state, Q.lane(s, d, b))]) else ""
    return (f'<p class="sm" id="qlines-overall"><b>All sections{inc}:</b> {_won_lost(a)} · {_pct(a["ret"], True)} v blind {_pct(b["ret"], True)} ({_won_lost(b)})</p>')


def backfill_note(state, sec=None):
    nb, n = backfill_counts(state, sec)
    if not nb:
        return ""
    live = f"{n - nb} were live reads. " if n - nb else ""
    return (f'<p class="sm mut">{nb} of {n} entries backfilled: the first slate ({esc(Q.BACKFILL_DAY)}) took no live read, so it was recorded afterwards from 1-minute quotes '
            f'at 30 minutes before each tip, through the same rules. {live}Backfilled rows carry a marker.</p>')


def summary_line(state, sec):
    parts = []
    for d in Q.DIRS:
        g = groups_for(state, sec, d)
        s = {k: P.stats(g[k], Q.cost) for k in g}
        k = dict(KINDS)
        parts.append(f"{d} {Q.LINES[sec][d]}: {k['v1']} {_pct(s['v1']['ret'], True)} · {k['cushion']} {_pct(s['cushion']['ret'], True)} · "
                     f"{k['value']} {_pct(s['value']['ret'], True)} v control {_pct(s['control']['ret'], True)}")
    inc = BF_TAG if has_backfill([p for g in groups_for(state, sec).values() for p in g]) else ""
    return " · ".join(parts) + inc


def groups_for(state, sec=None, d=None):
    """{v1, cushion, value, control: [rows]} for one category (section and direction) or every one."""
    secs, dirs = ([sec] if sec else Q.SECTIONS), ([d] if d else Q.DIRS)
    g = {"v1": [], "cushion": [], "value": [], "control": []}
    for s in secs:
        for x in dirs:
            g["v1"] += _picks(state, Q.lane(s, x))
            g["cushion"] += _picks(state, Q.lane_v2(s, x, "cushion"))
            g["value"] += _picks(state, Q.lane_v2(s, x, "value"))
            g["control"] += _picks(state, Q.lane(s, x, True))
    return g


def version_of(p):
    r = p.get("rule", "")
    return dict(KINDS)["cushion" if r.endswith("_cushion") else "value" if r.endswith("_value") else "v1"]


def bets_html(state):
    rows = [p for s in Q.SECTIONS for x in Q.DIRS for p in groups_for(state, s, x)["v1"] + groups_for(state, s, x)["cushion"] + groups_for(state, s, x)["value"]]
    return P.bets_block(rows, lambda p: game_name(p["game"]), lambda p: f"{version_of(p)} · {p['section']} {p['direction']} {p['rung']:g}", lambda p: p.get("ret"))


def cushion_rows(games, sec, d, state):
    """Per team: hit rate at the v1 line, median cushion over it, the safe line (the hardest line still hit at the club rate over 10+ games) and the last v2 value rung."""
    cfg = Q.LINES[sec]
    L = cfg[d]
    sign = 1 if d == "over" else -1
    tt = Q.team_totals([dict(g, day="0000") for g in games], sec, "9999")
    last = {}
    for p in sorted(_picks(state, Q.lane_v2(sec, d, "value")), key=lambda p: p["start"]):
        last[p.get("team")] = p["rung"]
    out = []
    for team, totals in tt.items():
        rate, n = Q.team_rate(totals, L, d)
        margins = sorted((t - L) * sign for t in totals)
        median = margins[len(margins) // 2] if len(margins) % 2 else (margins[len(margins) // 2 - 1] + margins[len(margins) // 2]) / 2
        safe = None
        for x in range(30, 160):
            line = x + 0.5
            r, nn = Q.team_rate(totals, line, d)
            if nn >= Q.V2_MIN_GAMES and r >= Q.THRESHOLD - Q.EPS and (safe is None or (line - safe) * sign > 0):
                safe = line
        out.append(dict(team=team, rate=rate, n=n, median=median, safe=safe, value=last.get(team)))
    return sorted(out, key=lambda r: (-(r["median"]), r["team"]))


def cushion_table(games, sec, d, state):
    rows = "".join(f'<tr data-team="{esc(r["team"])}"><td><b>{esc(code(r["team"]))}</b></td><td class="num">{_pct(r["rate"], d=0)}</td><td class="num">{r["median"]:+.1f}</td>'
                   f'<td class="num">{"—" if r["safe"] is None else f"{r['safe']:g}"}</td><td class="num">{"—" if r["value"] is None else f"{r['value']:g}"}</td></tr>'
                   for r in cushion_rows(games, sec, d, state))
    return ('<div class="tbl"><table class="qline-cushion"><tr><th>Team</th><th class="num">Hit rate at the ' + esc(dict(KINDS)['v1']) + ' line</th><th class="num">Median cushion</th>'
            f'<th class="num">Safe line</th><th class="num">Last {esc(dict(KINDS)["value"])} rung</th></tr>{rows}</table></div>')


def qualifying_now(games, sec):
    return {d: sorted(t for t, v in Q.team_rows(games, sec, d).items() if v["qualifies"]) for d in Q.DIRS}


def section_html(state, games, sec):
    q = qualifying_now(games, sec)
    head = " · ".join(f"{d}: {', '.join(code(t) for t in q[d]) or 'none'}" for d in Q.DIRS)
    body = ""
    for d in Q.DIRS:
        body += (f'<details class="section-disclosure"><summary><b>Team cushions · {esc(d)} {Q.LINES[sec][d]}</b><span>hit rate at the {esc(dict(KINDS)['v1'])} line, median cushion, safe line, last {esc(dict(KINDS)['value'])} rung</span></summary>'
                 f'{cushion_table(games, sec, d, state)}</details>')
        body += (f'<h4 class="sm">Teams at {NEAR * 100:.0f}%+ · {esc(d)} {Q.LINES[sec][d]} · qualify at {Q.THRESHOLD * 100:.0f}% over {Q.MIN_GAMES}+ games</h4>{teams_table(games, sec, d)}'
                 f'<details class="section-disclosure"><summary><b>All teams · {esc(d)} {Q.LINES[sec][d]}</b><span>every team, {len(Q.team_rows(games, sec, d))} in all</span></summary>{teams_table(games, sec, d, True)}</details>')
    return (f'<details class="fold nba-qline" id="qlines-{esc(sec.lower())}"><summary><h3>Club 90 · {esc(sec)}</h3>'
            f'<span class="sm mut">{esc(summary_line(state, sec))}</span></summary>'
            f'<p class="sm">Qualifying now (games before tonight) · {esc(head)}</p>'
            f'{body}</details>')


def section(state=None, games_doc=None, now=None):
    """One clean block (2026-11-28): the header, one line a version and the category table are open; the bets list, the team cushions and the rule details are collapsed."""
    state = state if state is not None else Q.load()
    games = (games_doc if games_doc is not None else Q.load_games())["games"]
    last, settled = last_live_read(state), state.get("last_settle")
    err = f" · {esc(state['error'])}" if state.get("error") else ""
    sections = "".join(section_html(state, games, sec) for sec in Q.SECTIONS)
    tag = BF_TAG if has_backfill([p for g in groups_for(state).values() for p in g]) else ""
    cats = P.category_table([(f"{sec} {d} {Q.LINES[sec][d]:g}" + (BF_TAG if has_backfill([p for g in groups_for(state, sec, d).values() for p in g]) else ""),
                              groups_for(state, sec, d)) for sec in Q.SECTIONS for d in Q.DIRS], Q.cost, versions=KINDS)
    nb, entries = backfill_counts(state)
    backfilled = f" ({nb} backfilled)" if nb else ""
    entries = sum(len(_picks(state, Q.lane(sec, d))) for sec in Q.SECTIONS for d in Q.DIRS)
    through = max((g["day"] for g in games), default=None) or "not yet"
    n_live = sum(1 for sec in Q.SECTIONS for d in Q.DIRS for p in _picks(state, Q.lane(sec, d)) if not p.get("backfilled"))
    rules = (f'<p class="sm">Paper only, on Kalshi\'s game-total lines for each quarter and half. A team qualifies on a line when its season hit rate on games before tonight is {Q.THRESHOLD * 100:.0f}% or better over {Q.MIN_GAMES}+ games; a game with a qualifying team is one entry. Over: the YES ask. Under: the NO price. The ask is read 15 to 40 minutes before the tip (spread 5c or less), held to settlement. If the line itself is not listed, the nearest rung 1 to 3 points harder is used. Each lane has a blind control: the same line bet in every game that night. The filtered · cushion and filtered · value variants (from {day(V2_RULES_DAY)}) use the same gate and read: cushion bets the hardest rung the team still clears at the club rate over 10+ games; value bets the rung with the biggest hit rate minus cost, 5 points or more. Read at {Q.REVIEW_AT[0]} settled, then {Q.REVIEW_AT[1]}, against the control.</p>'
             f'{overall_line(state)}{backfill_note(state)}')
    return f"""<section id="qlines" class="sp-section">
<div class="sp-section-head"><h2>Club 90 · quarter &amp; half lines</h2><span class="sm mut">paper · {entries} entr{"y" if entries == 1 else "ies"}{backfilled} · tracker through {esc(through)}</span></div>
{live_tables(state)}
{P.version_lines(groups_for(state), Q.cost, tag=tag, versions=KINDS)}{cats}
<details class="fold nba-qline" id="qlines-bets"><summary><h3>Bets</h3><span class="sm mut">{n_live} live{f" · {nb} backfilled" if nb else ""} · newest first, with the actual and cleared by</span></summary>{bets_html(state)}</details>
{sections}
<details class="fold nba-qline" id="qlines-rules"><summary><h3>Rule details</h3><span class="sm mut">how a team qualifies, the rung, the read, the {day(V2_RULES_DAY)} rules</span></summary>{rules}</details>
<p class="sm mut">Last live read {esc(fmt.when(last) if last else "none yet")} · Last settle {esc(fmt.when(settled) if settled else "none yet")}{err}. Registered {esc(Q.REGISTERED)}.</p>
</section>"""


# 2026-12-04 (task 13): only the lines no running rule row shows. A running filtered rule shows every team's hit rate at its line in its Team
# cushions; these five lines have none (their filtered rules retired), yet the running fades are built from the teams that qualify on them.
REFERENCE_LINES = (("1Q", "over"), ("2Q", "over"), ("3Q", "over"), ("1H", "over"), ("4Q", "under"))


def reference(state=None, games_doc=None):
    """The Club 90 team reference (2026-12-04, Olu: the section x direction summary repeated the Rules list and is gone): one fold under
    Method, labelled reference. Per section, who qualifies tonight and the All teams table for each direction; then the qualifying rule
    and the last read and settle. The records, bets, control bets and team cushions are in each rule's row."""
    state = state if state is not None else Q.load()
    games = (games_doc if games_doc is not None else Q.load_games())["games"]
    last, settled = last_live_read(state), state.get("last_settle")
    err = f" · {esc(state['error'])}" if state.get("error") else ""
    body = ""
    for sec, d in REFERENCE_LINES:
        q = ", ".join(code(t) for t in qualifying_now(games, sec)[d]) or "none"
        body += (f'<details class="section-disclosure" id="qlines-teams-{esc(sec.lower())}-{esc(d)}"><summary><b>All teams · {esc(sec)} {esc(d)} {Q.LINES[sec][d]}</b>'
                 f'<span>qualifying now: {esc(q)} · every team, {len(Q.team_rows(games, sec, d))} in all</span></summary>{teams_table(games, sec, d, True)}</details>')
    through = max((g["day"] for g in games), default=None) or "not yet"
    rule = (f'<p class="sm">A team qualifies on a line when its season hit rate on games before tonight is {Q.THRESHOLD * 100:.0f}% or better over '
            f'{Q.MIN_GAMES}+ games. Over: the YES ask. Under: the NO price. The ask is read 15 to 40 minutes before the tip (spread 5c or less), held to '
            f'settlement. These five lines have no running filtered rule, but the fades of their retired rules bet against the teams that qualify, so who qualifies '
            f'is listed here. Every other line\'s teams are in its rule\'s Team cushions in the Rules list.</p>')
    return (f'<section id="qlines-teams" class="sp-section"><details class="fold nba-qline-teams"><summary><h3>Club 90 · team reference</h3>'
            f'<span class="sm mut">reference, not a record · the five lines the fades are built from · tracker through {esc(through)}</span></summary>'
            f'{rule}{body}<p class="sm mut">Last live read {esc(fmt.when(last) if last else "none yet")} · Last settle '
            f'{esc(fmt.when(settled) if settled else "none yet")}{err}. Registered {esc(Q.REGISTERED)}.</p></details></section>')


def index_html(state=None):
    """The Sandbox page's index of the six sections: one row each, linking to its fold on the NBA page."""
    state = state if state is not None else Q.load()
    body = ""
    for sec in Q.SECTIONS:
        for d in Q.DIRS:
            if Q.lane(sec, d) in Q.RETIRED:                     # 2026-12-03: retired; its fade is on the NBA page
                continue
            a, b = Q.stats(_picks(state, Q.lane(sec, d))), Q.stats(_picks(state, Q.lane(sec, d, True)))
            body += (f'<tr data-lane="{esc(Q.lane(sec, d))}"><td><b>Club 90 · {esc(line_name(state, sec, d, "v1", pooled=True))}</b></td>'
                     f'<td><a href="./nba.html#rules">NBA</a></td><td class="num">{_won_lost(a)}</td>'
                     f'<td class="num">{_pct(a["ret"], True)}</td><td class="num">{_won_lost(b)} · {_pct(b["ret"], True)}</td>'
                     f'<td>{esc(Q.status_text(a["n"]))}</td></tr>')
    return ('<section id="qlines-index"><h2>Club 90 · quarter &amp; half lines</h2><p class="shell-kicker">Quarter and half game-total lines · teams at 90% or better over 10+ games · '
            'each lane is a row of the NBA page\'s Rules list beside its blind control · paper · not in Production</p>'
            '<div class="tbl"><table class="shadow-index qline-index"><tr><th>Lane</th><th>Page</th><th class="num">Won-lost</th><th class="num">Return after fees</th>'
            '<th class="num">Blind control</th><th>Status</th></tr>' + body + '</table></div></section>')
