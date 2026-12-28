"""The NBA page as one index (2026-11-28, Olu: "like the soccer page, so I can review it"): every Club 90 lane becomes a row of the same table as the win margin
lanes: lane, market, stage, record, ROI after fees, v control, settled n / read point, verdict. A row expands in place to its rule and its bets (with the actual and
cleared by). Presentation only: every figure is read from the ledger the Club 90 block already reads."""
import club_v2_page as P
import fmt
import nba_qlines as Q
import nba_qlines_build as B

VKIND = B.KINDS
esc = B.esc                                    # the dated rule names (2026-11-29)


def verdict(n, roi):
    """The sandbox vocabulary: too few settled is early; a read lane is promising or behind (10+), working or no edge (30+)."""
    if n < 10:
        return "early"
    if n < 30:
        return "promising" if roi is not None and roi > 0 else "behind"
    return "working" if roi is not None and roi > 0 else "noedge"


def read_text(n, per=30):
    if n < 10:
        return f"{n} of 10"
    if n < per:
        return f"{n} · read at {per}"
    return f"{n} · read"


def stage_text(kind):
    return "Sandbox · paper"


def lane_ids(sec, d):
    return {"v1": Q.lane(sec, d), "cushion": Q.lane_v2(sec, d, "cushion"), "value": Q.lane_v2(sec, d, "value"), "control": Q.lane(sec, d, True)}


def rows(state):
    """One row per section, direction and rule (the Nov 23, Nov 25 cushion and Nov 25 value rules): 36 in all. Each row is the rule WITH its
    control (2026-11-29, Olu: a control on its own row read as a lane): the record and rank are the rule's live entries with the 90% filter;
    the control (the same line in every game, same window and gate, from the night the rule started) sits in the control cell and the details;
    the read cell keeps both the live record and the one with the backfilled first slate."""
    out = []
    try:
        games = Q.load_games()["games"]
    except Exception:                                           # noqa: BLE001
        games = None
    for sec in Q.SECTIONS:
        for d in Q.DIRS:
            ids = lane_ids(sec, d)
            for kind, _label in VKIND:
                if kind == "control":
                    continue
                pr = B.pair(state, sec, d, kind)
                s, c = pr["rule"], pr["control"]
                line = Q.LINES[sec][d]
                a = dict(n=s["n"], won=s["won"], n_price=0, roi_fee=s["roi"], expected=None, unit="bet")
                title = B.line_name(state, sec, d, kind)
                read = f'{read_text(s["n"])} · live {B.wl(s)}'
                if pr["backfill"]:
                    read += f' · incl. {B.day(Q.BACKFILL_DAY)} backfill {B.wl(pr["rule_all"])}'
                gone = Q.retired_why(ids[kind])          # 2026-12-03 the losing over rules, 2026-12-04 the 4Q under filtered rules: final records kept
                out.append(dict(
                    name=ids[kind], sport="nba_qlines", meta=dict(label=title, kind="Rule"), a=a, prod=False, open=s["open"], since=B.RULE_START[kind],
                    v="retired" if gone else verdict(s["n"], s["roi"]), gone=gone, label=title, market=f"{Q.NAMES[sec].capitalize()} total {d} {line:g}",
                    final_live=final_live(sec, d, kind) if gone else None,
                    stage_text=stage_text(kind), read=read,
                    control=dict(n=c["n"], won=c["won"], ret=c["roi"], label=("every game · " + B.prod_note(sec, d, kind)) if B.PROD_CONTROL.get((sec, d, kind)) else "every game"),
                    detail_html=(f'<p class="sm retired-reason"><b>{esc(gone)}</b></p>' if gone else "") + detail(state, sec, d, kind, pr, games)))
    return out


def final_live(sec, d, kind):
    """The final live record of a retired rule that was once in Production and pulled ("2–2 · −40.0% on 4"), as the Production page's Retired
    line counts it, or None."""
    mod = {("2H", "over", "value"): "nba_qlines_2h_over_value_production"}.get((sec, d, kind))
    if not mod:
        return None
    import production_live as PL
    import production_overview as PO
    t = PO.tally((PL.load().get("pulled") or {}).get(__import__(mod).PAIR) or [], False)
    return f'{t["won"]}–{t["n"] - t["won"]} · {P.pct(t["roi"])} on {t["n"]} settled' if t["n"] else None


def side_by_side(pr):
    """The rule and its control as two rows: live, and (when the first slate was backfilled) with the backfill too."""
    cols = [("Live", "rule", "control")] + ([(f"Incl. {B.day(Q.BACKFILL_DAY)} backfill", "rule_all", "control_all")] if pr["backfill"] else [])
    head = "".join(f'<th class="num">{t} · W–L</th><th class="num">{t} · ROI after fees</th><th class="num">{t} · settled</th>' for t, _r, _c in cols)
    row = lambda label, k: (f'<tr><td><b>{label}</b></td>' + "".join(   # noqa: E731
        f'<td class="num">{B.wl(pr[x])}</td><td class="num">{B._pct(pr[x]["roi"], True)}</td><td class="num">{pr[x]["n"]}</td>'
        for x in (c[k] for c in cols)) + "</tr>")
    return (f'<div class="tbl"><table class="qline-pair"><tr><th>Record</th>{head}</tr>'
            f'{row(B.FILTER_LABEL.capitalize(), 1)}{row(B.CONTROL_LABEL.capitalize(), 2)}</table></div>')


def detail(state, sec, d, kind, pr, games=None):
    line = Q.LINES[sec][d]
    what = {"v1": f"Bets the {d} {line:g} line when a team clears it at {Q.THRESHOLD * 100:.0f}% or better over {Q.MIN_GAMES}+ games before tonight; the nearest rung 1 to 3 points harder if it is not listed.",
            "cushion": f"Same gate as the {B.day(Q.REGISTERED)} rules; bets the hardest listed rung the team still clears at {Q.THRESHOLD * 100:.0f}% over {Q.V2_MIN_GAMES}+ games.",
            "value": f"Same gate as the {B.day(Q.REGISTERED)} rules; bets the rung with the biggest hit rate minus cost, {Q.V2_VALUE_MIN * 100:.0f} points or more."}[kind]
    ctl = (f"Its control: the {d} {line:g} line in every game, qualifying or not, read at the same moment with the same spread gate, "
           f"from {B.day(B.RULE_START[kind])}.")
    prod = B.PROD_CONTROL.get((sec, d, kind))
    if prod:
        ctl += (f" The every-game record is {'the one in Production' if B.prod_pair(sec, d, kind) else 'chosen for Production (not live yet)'}, as {prod}; "
                f"the {Q.THRESHOLD * 100:.0f}% filter stays Sandbox paper.")
    if (sec, d, kind) == ("2H", "under", "v1"):          # 2026-12-12: this rule is the Production pair "2H under · filtered"; the row stays its paper record
        import nba_qlines_2h_under_production as _N2U
        if _N2U.pairs():
            ctl += (f" This rule is in Production at a small trial stake, as {_N2U.NAME}; the live record starts fresh "
                    f"and its paper record is kept here. {_N2U.DISCLOSURE}")
    _moved = {("2H", "under", "cushion"): "nba_qlines_2h_under_cushion_production", ("2H", "under", "value"): "nba_qlines_2h_under_value_production",
              ("2H", "over", "value"): "nba_qlines_2h_over_value_production"}.get((sec, d, kind))          # 2026-12-21 (Olu, NBA review)
    if _moved:
        _m = __import__(_moved)
        if _m.pairs():
            ctl += (f" This rule is in Production at a small trial stake, as {_m.NAME}; the live record starts fresh "
                    f"and its paper record is kept here. {_m.DISCLOSURE}")
    picks = B._picks(state, B.rule_id(sec, d, kind))
    rows_ = [dict(p, line=p.get("line", line)) for p in picks]
    bets = P.bets_block(rows_, lambda p: B.game_name(p["game"]), lambda p: f"{B.version_of(p)} · {p['section']} {p['direction']} {p['rung']:g}",
                        lambda p: p.get("ret"), limit=20)
    cp = [dict(p, line=p.get("line", line)) for p in B.control_picks(state, sec, d, kind)]
    cbets = P.bets_block(cp, lambda p: B.game_name(p["game"]), lambda p: f"every game · {p['section']} {p['direction']} {p['rung']:g}", lambda p: p.get("ret"), limit=20)
    lines = f'<p class="sm mut">Lines {esc(B.rungs(state, sec, d, kind))} · from {B.day(B.RULE_START[kind])}.</p>'
    return (f'{lines}<p class="sm">{what} {ctl} Paper only; the ask is read 15 to 40 minutes before the tip, spread 5c or less, held to settlement. '
            f'Read at {Q.REVIEW_AT[0]} settled, then {Q.REVIEW_AT[1]}.</p>{side_by_side(pr)}{bets}'
            f'<details class="section-disclosure"><summary><b>Control bets</b><span>{B.CONTROL_LABEL}, newest first</span></summary>{cbets}</details>'
            + _cushions(state, sec, d, games))


def _cushions(state, sec, d, games):
    """The team cushions for this section and direction (2026-11-30: in the row's details, not a page fold)."""
    if not games:
        return ""
    try:
        return (f'<details class="section-disclosure"><summary><b>Team cushions</b><span>hit rate at the line, median cushion, safe line</span></summary>'
                f'{B.cushion_table(games, sec, d, state)}</details>')
    except Exception:                                           # noqa: BLE001
        return ""


def control_cell(row):
    c = row.get("control")
    if row.get("stage_text") is None or c is None:
        return "—"
    lead = f'{c["label"]}: ' if c.get("label") else ""
    return f'{lead}{P.wl(c)} · {P.pct(c["ret"])} · {c["n"]} settled'


# ---------------------------------------------------------------- the every-game controls (2026-12-04)
def control_rows(state, skip=()):
    """The twelve every-game controls as rows of their own (2026-12-04, Olu: "I don't want anything hidden"): the same section and direction bet
    in every game, its whole live record (no backfill), named by role ("1H under · control"). They are still each filtered rule's control
    inside that rule's row. `skip` leaves out a control already on the page as its Production row."""
    out = []
    for sec in Q.SECTIONS:
        for d in Q.DIRS:
            ln = Q.lane(sec, d, True)
            if ln in skip:
                continue
            picks = B.live(B._picks(state, ln))
            s = B.live_stats(picks)
            line = Q.LINES[sec][d]
            name = B.line_name(state, sec, d, "control")
            a = dict(n=s["n"], won=s["won"], n_price=0, roi_fee=s["roi"], expected=None, unit="bet")
            rows_ = [dict(p, line=p.get("line", line)) for p in picks]
            bets = P.bets_block(rows_, lambda p: B.game_name(p["game"]), lambda p: f"every game · {p['section']} {p['direction']} {p['rung']:g}",
                                lambda p: p.get("ret"), limit=20)
            first = s.get("since")
            detail_html = (f'<p class="sm mut">Lines {esc(B.rungs(state, sec, d, "control"))} · from {B.day(first) if first else "—"}.</p>'
                           f'<p class="sm">The {d} {line:g} line in every game, qualifying or not, read 15 to 40 minutes before the tip, spread 5c or '
                           f'less, held to settlement, taker fee. Paper only. It is also the control inside each {sec} {d} filtered rule\'s row, counted '
                           f'there from the night that rule started.{" Its fade is its own row." if Q.fade_lane(ln) in Q.FADE_LANES else ""}</p>{bets}')
            out.append(dict(name=ln, sport="nba_qlines", meta=dict(label=name, kind="Rule"), a=a, prod=False, open=s["open"], since=first,
                            v=verdict(s["n"], s["roi"]), label=name, market=f"{Q.NAMES[sec].capitalize()} total {d} {line:g} · every game",
                            stage_text="Sandbox · paper", control=None, read=f'{read_text(s["n"])} · live {B.wl(s)}', detail_html=detail_html))
    return out


# ---------------------------------------------------------------- the under-60c lanes (2026-12-04)
CHEAP_NAMES = {"qlines_1H_under_cheap": "1H under · every game · under 60c", "qlines_1Q_under_cheap": "1Q under · every game · under 60c",
               "qlines_2Q_under_cheap": "2Q under · every game · under 80c"}
CHEAP_WHY = {"1H": "1H under every game 56–11, +15.4%, of which under 60c was 12–2, +64.8%",
             "1Q": "1Q under every game 49–18, +16.4%, of which under 60c was 22–8, +38.8%"}


def cheap_rows(state):
    """The every-game under lanes with a price cap (nba_qlines.CHEAP): the 1H and 1Q under 60c lanes and (2026-12-04) the 2Q under 80c lane. Fresh
    records from each lane's start night; the control inside the row is the matching every-game lane over the same nights. The look-back that
    found them is in the details only."""
    out = []
    for (sec, d), ln in Q.CHEAP.items():
        start, cap = Q.CHEAP_START[ln], Q.CHEAP_CAP[ln]
        cents = f"{cap * 100:.0f}c"
        picks = B.live(B._picks(state, ln))
        s = B.live_stats(picks)
        end = Q.LATE_ON.get(ln, "9999")                                   # 2026-12-10: a retired lane's control stops on its retired night
        c = B.live_stats([p for p in B.live(B._picks(state, Q.lane(sec, d, True))) if start <= p.get("night", "") < end])
        line = Q.LINES[sec][d]
        name = CHEAP_NAMES[ln]
        gone = Q.retired_why(ln)
        rows_ = [dict(p, line=p.get("line", line)) for p in picks]
        bets = P.bets_block(rows_, lambda p, cents=cents: B.game_name(p["game"]), lambda p, cents=cents: f"under {cents} · {p['section']} {p['direction']} {p['rung']:g}",
                            lambda p: p.get("ret"), limit=20)
        if sec == "2Q":
            why = (f'a look back at the 2Q under control\'s live record Nov 24 to Dec 4 (50 bets): under 80c was 21–3 at 73c on average, +17.1%; 80c or '
                   f'more was 19–7, −16.9%. The 80c cut was chosen after seeing those results and is not steady by night (t +0.13), so some fall-back is '
                   f'expected. The 2Q under filtered, filtered · cushion and filtered · value rules were the comparison; all retired 2026-12-10.')
        else:
            why = (f'a look back at the controls\' live records Nov 24 to Dec 3 (nine nights): {esc(CHEAP_WHY[sec])}. The 1H and 1Q lanes share the same '
                   f'games and are one finding; the Nov 27 slate went 11–0 on both, and the Nov 23 registration measured every-game baselines at −8.4% '
                   f'to +8.6%, so some fall-back is expected.')
        detail_html = (f'<p class="sm mut">Line {line:g} · from {B.day(start)}.</p>'
                       f'<p class="sm">Every game the {sec} under control bets (the {line:g} line, the same rung rule, read 15 to 40 minutes before the '
                       f'tip, spread 5c or less, taker fee, held to settlement), entered only when the under\'s price (the NO price paid) is below '
                       f'{cents}. Its control is the {sec} under every game over the same nights. Paper only. Fresh record from '
                       f'{B.day(start)}, no backfill; read at 10 settled, decide at 30: kept only if above zero after fees and ahead of its '
                       f'control per contract.</p><p class="sm mut"><b>Why it exists (in-sample, not its record):</b> {why}</p>{bets}')
        out.append(dict(name=ln, sport="nba_qlines", meta=dict(label=name, kind="Rule"), a=dict(n=s["n"], won=s["won"], n_price=0, roi_fee=s["roi"],
                        expected=None, unit="bet"), prod=False, open=s["open"], since=start, v="retired" if gone else verdict(s["n"], s["roi"]),
                        gone=gone, label=name, market=f"{Q.NAMES[sec].capitalize()} total under {line:g} · every game · under {cents}", stage_text="Sandbox · paper",
                        control=dict(n=c["n"], won=c["won"], ret=c["roi"], label=f"{sec} under · every game"),
                        read=f'{read_text(s["n"])} · from {B.day(start)}', detail_html=detail_html))
    return out


# ---------------------------------------------------------------- the fades (2026-12-03)
def fade_rows(state):
    """One row per fade lane (nba_qlines.FADE_LANES): the five every-game fades (their own control: none), the thirteen fades of the retired over
    rules, each with the every-game fade of the same line as its control, and (2026-12-04) the fade of the 4Q under filtered rule, with the
    every-game 4Q over as its control. Fresh records from each fade's start night; the in-sample figure (the fade of the rule's past picks) is in
    the details only, never the headline."""
    out = []
    for src in Q.FADE_SOURCES:
        sec, d, kind = B.src_parts(src)
        fl = Q.fade_lane(src)
        start = Q.fade_from(src)
        picks = B._picks(state, fl)
        s = B.live_stats(picks)
        ctl = None
        if d == "under":
            end = Q.LATE_ON.get(fl, "9999")                               # 2026-12-10: a retired fade's control stops on its retired night
            c = B.live_stats([p for p in B._picks(state, Q.lane(sec, "over", True)) if start <= p.get("night", "") < end])
            ctl = dict(n=c["n"], won=c["won"], ret=c["roi"], label=f"every game {sec} over")
        elif kind != "control":
            cl = Q.fade_lane(Q.lane(sec, d, True))
            end = Q.LATE_ON.get(fl, "9999")                               # 2026-12-22: a retired fade's control stops on its retired night
            c = B.live_stats([p for p in B._picks(state, cl) if p.get("night", "") < end])
            frozen = cl in Q.FADE_RETIRED                          # 2026-12-10: that fade retired; its record is frozen, not computed on
            ctl = dict(n=c["n"], won=c["won"], ret=c["roi"],
                       label=f"every game fade · frozen at its {Q.LATE_ON[cl]} retirement" if frozen else "every game fade")
        line = Q.LINES[sec][d]
        name = B.fade_name(state, src)
        a = dict(n=s["n"], won=s["won"], n_price=0, roi_fee=s["roi"], expected=None, unit="bet")
        market = f"YES on {Q.NAMES[sec]} over {line:g}" if d == "under" else f"NO on {Q.NAMES[sec]} over {line:g}"
        gone = Q.retired_why(fl)                                   # 2026-12-10: three every-game fades retired, final records kept
        out.append(dict(name=fl, sport="nba_qlines", meta=dict(label=name, kind="Rule"), a=a, prod=False, open=s["open"], since=start,
                        v="retired" if gone else verdict(s["n"], s["roi"]), gone=gone, label=name, market=market, stage_text="Sandbox · paper",
                        control=ctl, read=f'{read_text(s["n"])} · from {B.day(start)}',
                        detail_html=fade_detail(state, src, picks)))
    return out


# 2026-12-22: the two fades in Production (Olu, NBA review, Dec 21) name their Production lane in their paper row, as the three 2H rules do,
# so the name with its "from" date is the same on this page as on the Production page.
FADE_PROD = {"qlines_fade_qlines_4Q_over": "nba_qlines_fade_4q_production",
             "qlines_fade_nba_qlines_v2_1Q_over_value": "nba_qlines_fade_1q_value_production"}


def fade_prod_note(fl):
    mod = FADE_PROD.get(fl)
    if not mod:
        return ""
    m = __import__(mod)
    if not m.pairs():
        return ""
    return (f'<p class="sm">This fade is in Production at a small trial stake, as {esc(m.NAME)}; the live record starts fresh and its '
            f'paper record is kept here. {esc(m.DISCLOSURE)}</p>')


def fade_detail(state, src, picks):
    sec, d, kind = B.src_parts(src)
    line = Q.LINES[sec][d]
    start = Q.fade_from(src)
    ins = B.in_sample_fade(B._picks(state, src), src)
    rows_ = [dict(p, line=p.get("line", line)) for p in picks]
    if d == "under":
        ins_txt = ("no settled past pick" if not ins["n"] else
                   f'{ins["won"]}–{ins["n"] - ins["won"]} on {ins["n"]} settled, {B._pct(ins["roi"], True)} after fees (YES at the ask)')
        bets = P.bets_block(rows_, lambda p: B.game_name(p["game"]), lambda p: f"YES · {p['section']} over {p['rung']:g}", lambda p: p.get("ret"), limit=20)
        return (f'<p class="sm mut">Lines {esc(B.rungs(state, sec, d, kind))} · from {B.day(start)}.</p>'
                f'<p class="sm">YES on the games the retired {esc(B.line_name(state, sec, d, kind))} rule would still pick, on the contract it would '
                f'have bought NO on, at the YES ask, read 15 to 40 minutes before the tip, spread 5c or less, held to settlement, taker fee. The cushion '
                f'and value versions pick the same games, so this one row fades all three. Its control is the every-game {sec} over from '
                f'{B.day(start)}. Paper only. Fresh record from {B.day(start)}; read at {Q.REVIEW_AT[0]} settled, decide at {Q.REVIEW_AT[1]}.</p>'
                f'<p class="sm mut"><b>In-sample (not the record):</b> why it was started, the same fade on the rule\'s past picks, {esc(ins_txt)}.</p>{bets}')
    who = (f"every game's {Q.NAMES[sec]} over {line:g} (the every-game control's contract)" if kind == "control"
           else f"the games the retired {B.line_name(state, sec, d, kind)} would still pick, on the contract it would have bought")
    ins_txt = ("no settled past pick" if not ins["n"] else
               f'{ins["won"]}–{ins["n"] - ins["won"]} on {ins["n"]} settled, {B._pct(ins["roi"], True)} after fees (NO at 1 minus the YES bid)')
    bets = P.bets_block(rows_, lambda p: B.game_name(p["game"]), lambda p: f"NO · {p['section']} over {p['rung']:g}", lambda p: p.get("ret"), limit=20)
    return (f'<p class="sm mut">Lines {esc(B.rungs(state, sec, d, kind))} · from {B.day(start)}.</p>'
            f'<p class="sm">NO on {esc(who)}, at the NO ask (1 minus the YES bid where no NO ask is quoted), read 15 to 40 minutes before the tip, '
            f'spread 5c or less, held to settlement, taker fee. Paper only. Fresh record from {B.day(start)}; review at {Q.REVIEW_AT[0]} settled, '
            f'read at {Q.REVIEW_AT[1]}.</p>{fade_prod_note(Q.fade_lane(src))}'
            f'<p class="sm mut"><b>In-sample (not the record):</b> the same fade on the rule\'s past picks, {esc(ins_txt)}.</p>{bets}')
