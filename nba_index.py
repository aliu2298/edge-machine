"""The NBA page as one index (2026-11-28, Olu: "like the soccer page, so I can review it"): every Club 90 lane becomes a row of the same table as the win margin
lanes: lane, market, stage, record, ROI after fees, v control, settled n / read point, verdict. A row expands in place to its rule and its bets (with the actual and
cleared by). Presentation only: every figure is read from the ledger the Club 90 block already reads."""
import club_v2_page as P
import fmt
import nba_qlines as Q
import nba_qlines_build as B

VKIND = B.KINDS                                    # the dated rule names (2026-11-29)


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
    return "Sandbox · control" if kind == "control" else "Sandbox · paper"


def lane_ids(sec, d):
    return {"v1": Q.lane(sec, d), "cushion": Q.lane_v2(sec, d, "cushion"), "value": Q.lane_v2(sec, d, "value"), "control": Q.lane(sec, d, True)}


def rows(state):
    """One row per section, direction and rule (the Nov 23, Nov 25 cushion and Nov 25 value rules) and the control: 48 in all."""
    out = []
    for sec in Q.SECTIONS:
        for d in Q.DIRS:
            ids = lane_ids(sec, d)
            ctl = P.stats(B._picks(state, ids["control"]), Q.cost)
            for kind, label in VKIND:
                picks = B._picks(state, ids[kind])
                s = P.stats(picks, Q.cost)
                line = Q.LINES[sec][d]
                a = dict(n=s["n"], won=s["won"], n_price=0, roi_fee=s["ret"], expected=None, unit="bet")
                name = ids[kind]
                # The whole record, backfill included: the name says so and the read states its span (2026-11-29), so it never shares a name
                # with the live-only row of the same rule in the Club 90 tables.
                title = B.line_name(state, sec, d, kind, pooled=True)
                sp = B.span(picks)
                inc = f" · {sp}" if sp and B.has_backfill(picks) else ""
                out.append(dict(
                    name=name, sport="nba_qlines", meta=dict(label=title, kind="Rule"), a=a, prod=False, open=s["open"], since=Q.REGISTERED,
                    v=verdict(s["n"], s["ret"]), label=title, market=f"{Q.NAMES[sec].capitalize()} total {d} {line:g}",
                    stage_text=stage_text(kind), control=None if kind == "control" else ctl, read=read_text(s["n"]) + inc,
                    detail_html=detail(state, sec, d, kind, picks)))
    return out


def detail(state, sec, d, kind, picks):
    line = Q.LINES[sec][d]
    what = {"v1": f"Bets the {d} {line:g} line when a team clears it at {Q.THRESHOLD * 100:.0f}% or better over {Q.MIN_GAMES}+ games before tonight; the nearest rung 1 to 3 points harder if it is not listed.",
            "cushion": f"Same gate as the {B.day(Q.REGISTERED)} rules; bets the hardest listed rung the team still clears at {Q.THRESHOLD * 100:.0f}% over {Q.V2_MIN_GAMES}+ games.",
            "value": f"Same gate as the {B.day(Q.REGISTERED)} rules; bets the rung with the biggest hit rate minus cost, {Q.V2_VALUE_MIN * 100:.0f} points or more.",
            "control": f"The {d} {line:g} line in every game that night, qualifying or not, read at the same moment as the lane."}[kind]
    rows_ = [dict(p, line=p.get("line", line)) for p in picks]
    bets = P.bets_block(rows_, lambda p: B.game_name(p["game"]), lambda p: f"{B.version_of(p) if kind != 'control' else 'control'} · {p['section']} {p['direction']} {p['rung']:g}",
                        lambda p: p.get("ret"), limit=20)
    return (f'<p class="sm">{what} Paper only; the ask is read 15 to 40 minutes before the tip, spread 5c or less, held to settlement. Read at {Q.REVIEW_AT[0]} settled, then {Q.REVIEW_AT[1]}.</p>{bets}')


def control_cell(row):
    c = row.get("control")
    if row.get("stage_text") is None or c is None:
        return "—"
    return f'{P.wl(c)} · {P.pct(c["ret"])}'
