"""The NBA page's "NBA Spotter (Sandbox)" section (nba_spotter.py), paper only, percentages and cents. Never breaks the board: nba_pace_build wraps the call."""
import datetime as dt
import html as _h
import os

import fmt
import nba_spotter as S


def esc(x):
    return _h.escape(str(x))


def _pct(v, sign=False, d=0):
    return "—" if v is None else (f"{v * 100:+.{d}f}%" if sign else f"{v * 100:.{d}f}%")


def _pts(v):
    """Dollars a contract as points (cents) a contract."""
    return "—" if v is None else f"{v * 100:+.1f}"


def _t(v):
    return "—" if v is None else f"{v:+.2f}"


def _picks(state, lane):
    return ((state.get("rules") or {}).get(lane) or {}).get("picks") or []


def records_html(state):
    rows = []
    for board in (b for b in S.BOARDS if S.running(b)):
        a, b = S.stats(_picks(state, board)), S.stats(S.blind_picks(state, board))
        ex, tx, k = S.versus_blind(state, board)
        hit = "—" if not a["n"] else _pct(a["won"] / a["n"])
        sold = "" if board != "spotter_spike" or not a["n"] else f" · sold at 2x {a['sold']}/{a['n']}"
        rows.append(
            f'<tr data-source="{esc(board)}"><td><b>{esc(S.NAMES[board])}</b><br><span class="sm mut">{esc(board)}</span></td>'
            f'<td class="num">{a["n"]}</td><td class="num">{hit}</td><td class="num">{"—" if a["price"] is None else f"{a['price'] * 100:.0f}c"}</td>'
            f'<td class="num">{_pct(a["ret"], True, 1)}</td><td class="num">{_t(a["t"])} ({a["nights"]} night{"s" if a["nights"] != 1 else ""})</td>'
            f'<td class="num">{b["n"]} · {_pct(b["ret"], True, 1)}</td><td class="num">{_pts(ex)} pts{f" (t {_t(tx)}, {k} nights)" if k else ""}</td>'
            f'<td class="num">{a["open"]}</td><td>{esc(S.read_text(state, board))}{esc(sold)}</td></tr>')
    return ('<div class="tbl"><table><thead><tr><th>Board</th><th class="num">Graded</th><th class="num">Hit</th><th class="num">Avg price</th>'
            '<th class="num">Return after fees</th><th class="num">t (by night)</th><th class="num">Blind control</th><th class="num">Over blind</th>'
            f'<th class="num">Open</th><th>Read</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def retired_html(state):
    """The retired boards, one line each, under the running boards' table."""
    out = "".join(f'<p class="sm mut" data-retired="{esc(b)}"><b>{esc(S.NAMES[b])}</b>: {esc(S.retired_line(state, b))}</p>'
                  for b in S.BOARDS if not S.running(b))
    return out


# 2026-12-04 (Olu: "I don't want anything hidden ... with the proper naming"): every board is a row of the NBA Rules table, named by role,
# its blind control inside the row, the read point shown as "n / 200". A retired board is a row of the Retired block with its final record.
LABEL = {"spotter_hold": "NBA Spotter · hold", "spotter_fade": "NBA Spotter · fade", "spotter_spike": "NBA Spotter · spike",
         "spotter_hold_threes": "NBA Spotter · hold · threes · gap under 10", "spotter_fade_reb": "NBA Spotter · fade · rebounds",
         "spotter_fade_minup": "NBA Spotter · fade · minutes up"}
MARKET = {"spotter_hold": "Kalshi player props · YES where the model is 5+ points above the ask · held to the end",
          "spotter_fade": "Kalshi player props · NO where the model is 5+ points below the YES ask · held to the end",
          "spotter_spike": "Kalshi player props · YES at 49c or less · paper sell at 2x",
          "spotter_hold_threes": "Kalshi made-threes props · YES where the model is 5 to under 10 points above the ask · held to the end",
          "spotter_fade_reb": "Kalshi rebound props · NO where the model is 5+ points below the YES ask, NO ask 90c or less · held to the end",
          "spotter_fade_minup": "Kalshi points+rebounds+assists props · NO where the model is 5+ points below the YES ask and the player's last-5 "
                                "minutes are more than 2.0 above his season average · held to the end"}


MINUP_NOTE = ('<p class="sm mut"><b>A new version of the retired NBA Spotter · fade</b>, from Dec 26 (fresh record, no backfill), pre-registered before '
              'its first pick. The frozen model, screens, read time and fees are the fade board\'s; it takes only points+rebounds+assists, and only a '
              'player whose mean minutes over his last 5 games are more than 2.0 above his season average (those 5 included), on 6 or more games, '
              'from box scores before tonight. Checked at 30 settled, decided at 100: kept only if above zero after fees and 2+ points a contract over '
              'the control. <b>Not proven:</b> the filter was chosen by looking back through dozens of slices. On prices one hour before the tip, Nov 7 '
              'to Dec 23, it went 132–83, +8.5% after fees on 215 (t 1.48 by night): +16.3% on 32 to Nov 16, +7.1% on 183 after. Without the minutes '
              'jump the same fade went 386–303, −0.2% on 689. It is not steady at nearby settings: a jump of 1+ gave +3.0%, 1.5+ gave +7.2%, 3+ gave '
              '+4.8%. That research took "out" as did not appear, not the injury report. None of it counts in this record.</p>')


def _how(board):
    """How many it takes, and what its control is."""
    if board == S.MINUP:
        return ('One rung a player a night, the largest gap; no game or night cap. Its control: the same fade, one rung a player, on every player '
                'whose minutes difference is 2.0 or less.')
    return ('Up to 8 a night, 4 a game, one rung a player-stat. Its blind control: a random rung in the same game at about the same price with the '
            f'same exit{" (on the NO side)" if board.startswith("spotter_fade") else ""}.')


def board_detail(state, board, now=None):
    """One board's details for its row: what it bets, its record against the blind control, its open and latest graded picks, the rules."""
    now = now or dt.datetime.now(dt.timezone.utc)
    a, b = S.stats(_picks(state, board)), S.stats(S.blind_picks(state, board))
    ex, tx, k = S.versus_blind(state, board)
    hit = "—" if not a["n"] else _pct(a["won"] / a["n"])
    sold = f" · sold at 2x {a['sold']} of {a['n']}" if board == "spotter_spike" and a["n"] else ""
    mine = _picks(state, board)
    todo = "".join(_row(p, now) for p in sorted((p for p in mine if p["status"] == "open"), key=lambda p: p["start"]))
    done = "".join(_row(p, now) for p in sorted((p for p in mine if p["status"] != "open"), key=lambda p: p["start"], reverse=True)[:20])
    gone = f'<p class="sm retired-reason"><b>{esc(S.retired_line(state, board))}</b></p>' if not S.running(board) else "" if board == S.MINUP else GAP_NOTE
    ctl = "control" if board == S.MINUP else "blind control"
    return (f'{gone}<p class="sm">{esc(MARKET[board])}. {_how(board)}</p>'
            f'<p class="sm mut">{a["n"]} graded · {hit} hit · average price {"—" if a["price"] is None else f"{a['price'] * 100:.0f}c"} · '
            f'{_pct(a["ret"], True, 1)} after fees · t {_t(a["t"])} over {a["nights"]} nights · {ctl} {b["n"]} graded, '
            f'{_pct(b["ret"], True, 1)} · over {'control' if board == S.MINUP else 'blind'} {_pts(ex)} points a contract{f" (t {_t(tx)}, {k} nights)" if k else ""}{esc(sold)} · '
            f'{esc(S.read_text(state, board))}.</p>'
            + (f'<h4 class="sp-details-sub">Open picks</h4>{HEAD.format(todo)}' if todo else "")
            + f'<h4 class="sp-details-sub">Latest graded picks</h4>{HEAD.format(done or "<tr><td colspan=8 class=mut>No graded picks yet.</td></tr>")}'
            + (THREES_NOTE if board == "spotter_hold_threes" else REB_NOTE + _reb_prod_note() if board == "spotter_fade_reb" else MINUP_NOTE if board == S.MINUP else
               f'<p class="sm mut">Model fitted once on Oct 20 to Nov 6 2026 and frozen, registered {esc(S.REGISTERED)}. Read once at {S.READ_AT} graded '
               'picks: kept only if above zero after fees, t 2 or better by night, and 2+ points a contract over the blind control.</p>'))


# 2026-12-12: the pre-game read was not started Dec 7 to 12 (the stamp that starts it was retired with the value lanes on Dec 4; restored
# Dec 12). Those nights were never read and are not backfilled into any record.
def _reb_prod_note():
    """2026-12-12: once the rebound fade is listed in Production this row says so; the row stays the lane's paper record."""
    import nba_spotter_reb_production as _R
    if not _R.pairs():
        return ""
    return (f'<p class="sm">This lane is in Production at a small trial stake, as {esc(_R.NAME)}, waiting for its first live bet; the live record '
            f'starts fresh and this row stays its paper record. {esc(_R.DISCLOSURE)}</p>')


GAP_NOTE = ('<p class="sm mut gap-note"><b>Not read Dec 7 to Dec 12 2026:</b> the pre-game read was not started on those nights (a scheduling '
            'fault, fixed Dec 12). No pick was logged for them and none is backfilled; the record resumes from the next read.</p>')


REB_NOTE = ('<p class="sm mut">A new lane from Dec 5 (fresh record, no backfill), pre-registered before its first pick: the fade board\'s exact rule '
            '(the frozen model, screens, read time and fees) on rebound rungs only. Its blind control draws only rebound NO rungs within 3c of the '
            'pick\'s NO price, never the pick\'s player. Read at 10 settled, decide at 30: kept only if above zero after fees and 2+ points a contract '
            'over the blind control. <b>Not a found edge:</b> a choice to test. The fade board\'s rebound picks were only three (3–0, Nov 19 and '
            'Nov 24), and its blind rebound NO rungs went 14–12, −2.3% on 26; none of these count.</p>')


THREES_NOTE = ('<p class="sm mut">A new lane from Dec 5 (fresh record, no backfill), pre-registered before its first pick: the hold board\'s frozen model, '
               'screens, read time and fees, on made-threes rungs only where the model\'s chance is 5 to under 10 points above the ask. Its blind '
               'control draws only made-threes rungs, never the pick\'s player. Read at 10 settled, decide at 30: kept only if above zero after fees '
               'and 2+ points a contract over the blind control; t by night is reported. <b>Why it exists (in-sample, not its record):</b> on the hold '
               'board\'s graded picks Nov 18 to Dec 3, threes beat rebounds and a gap of 10+ points lost; threes with a gap under 10 went 25–16, '
               '+37.4%, t 1.47 over 14 nights. A pick may also be on the hold board the same night.</p>')


def _next_read(board, n):
    """The Settled cell's read point: 30 then 100 on the minutes-up lane, 200 on a first board, the table's own 10 and 30 on the others."""
    if board == S.MINUP:
        lo, hi = S.READS[board]
        return lo if n < lo else hi
    return None if board in S.NEW_LANES else S.READ_AT


def _verdict(state, board, a, NI):
    """The verdict chip. The minutes-up lane's says what its own read says, so the two never disagree."""
    if board == S.MINUP:
        lo, hi = S.READS[board]
        if a["n"] < lo:
            return "early"
        ahead = "ahead" in S.read_text(state, board)
        return ("working" if ahead else "noedge") if a["n"] >= hi else ("promising" if ahead else "behind")
    return "early" if board not in S.NEW_LANES and a["n"] < S.READ_AT else NI.verdict(a["n"], a["ret"])


def rule_rows(state=None, now=None):
    """The Spotter boards as NBA Rules rows (nba_simple's shape): W–L is graded won–lost, ROI the return after fees, the control the blind
    control's, settled against the 200-pick read. A retired board carries v="retired" and its reason in gone."""
    import nba_index as NI
    state = state if state is not None else S.load()
    out = []
    for board in S.BOARDS:
        a, b = S.stats(_picks(state, board)), S.stats(S.blind_picks(state, board))
        gone = None if S.running(board) else S.retired_line(state, board)
        out.append(dict(name=board, sport="nba_spotter", label=LABEL[board], meta=dict(label=LABEL[board], kind="Rule"),
                        a=dict(n=a["n"], won=a["won"], n_price=0, roi_fee=a["ret"], expected=None, unit="pick"), prod=False, open=a["open"],
                        control=dict(n=b["n"], won=b["won"], ret=b["ret"], label="same fade, minutes not up" if board == S.MINUP else "blind control"), market=MARKET[board],
                        stage_text="Sandbox · paper", read=S.read_text(state, board) + (" · not read Dec 7–12" if S.running(board) and board != S.MINUP else ""),
                        read_at=_next_read(board, a["n"]),
                        since=S.FADE_FROM if board == "spotter_fade" else S.NEW_LANES.get(board, S.REGISTERED),
                        v="retired" if gone else _verdict(state, board, a, NI), gone=gone, detail_html=board_detail(state, board, now)))
    return out


def _row(p, now):
    model = "—" if p.get("p") is None else _pct(p["p"])
    tip = fmt.when(p["start"])
    res = {"open": "open", "won": "won", "lost": "lost"}.get(p["status"], p["status"])
    if p.get("ret") is not None:
        res += f" · {_pct(p['ret'], True)}" + (" (sold at 2x)" if p.get("sold") else "")
    why = p.get("why") or ""
    if p.get("outs"):
        why += f" ({', '.join(p['outs'])} out)"
    tgt = f" → sell {p['target'] * 100:.0f}c" if p.get("target") else ""
    no = "NO on " if p.get("side") == "no" else ""
    return (f'<tr><td>{esc(tip)}</td><td>{esc(p["game"])}</td><td>{no}<b>{esc(p["player"])}</b> {esc(p["rung"])}+ {esc(p["unit"])}</td>'
            f'<td class="num">{p["price"] * 100:.0f}c{esc(tgt)}</td><td class="num">{model}</td><td>{esc(why)}</td>'
            f'<td>{esc(S.NAMES[p["rule"]])}</td><td>{esc(res)}</td></tr>')


HEAD = ('<div class="tbl"><table><thead><tr><th>Tip</th><th>Game</th><th>Contract</th><th class="num">Price</th><th class="num">Model chance</th>'
        '<th>Reason</th><th>Board</th><th>Result</th></tr></thead><tbody>{}</tbody></table></div>')


def picks_html(state, now):
    allp = [p for lane in S.BOARDS for p in _picks(state, lane)]
    tonight = [p for p in allp if p["status"] == "open"]
    tonight.sort(key=lambda p: (p["start"], p["rule"], -(p.get("edge") or 0)))
    todo = "".join(_row(p, now) for p in tonight) or ('<tr><td colspan="8" class="mut">No open picks. Each game is read once, 80 to 35 minutes before its tip; '
                                                       'the hold board needs a model chance 5+ points above the ask.</td></tr>')
    done = sorted((p for lane in S.BOARDS for p in _picks(state, lane) if p["status"] != "open"), key=lambda p: (p["start"], p["rule"]), reverse=True)[:30]
    body = "".join(_row(p, now) for p in done) or '<tr><td colspan="8" class="mut">No graded picks yet.</td></tr>'
    return (f'<h3 class="sm">Open picks</h3>{HEAD.format(todo)}'
            f'<details class="section-disclosure"><summary><b>Graded picks</b><span>latest 30</span></summary>{HEAD.format(body)}</details>')


def summary_line(state):
    """One line for the collapsed section: each board's return after fees against its blind control, and how far the 200-pick read is."""
    parts = []
    for board in (b for b in S.BOARDS if S.running(b)):
        a, b = S.stats(_picks(state, board)), S.stats(S.blind_picks(state, board))
        name = S.NAMES[board].replace("NBA Spotter, ", "").split(" (")[0]
        parts.append(f"{name} {_pct(a['ret'], True, 1)} v blind {_pct(b['ret'], True, 1)} ({a['n']} graded)")
    gone = [S.NAMES[b].replace("NBA Spotter, ", "").split(" (")[0] for b in S.BOARDS if not S.running(b)]
    return " · ".join(parts) + (f" · retired: {'; '.join(gone)}" if gone else "")    # '; ': a board name can hold a comma


def section(state=None, now=None):
    state = state if state is not None else S.load()
    now = now or dt.datetime.now(dt.timezone.utc)
    looks = state.get("looks") or {}
    last = state.get("last_run")
    err = f" · {esc(state['error'])}" if state.get("error") else ""
    return f"""<section id="spotter" class="sp-section">
<details class="fold nba-spotter" id="spotter-fold"><summary><h3>NBA Spotter (Sandbox)</h3><span class="sm mut">· paper · {len(looks)} read · {esc(summary_line(state))} · read once at {S.READ_AT} graded picks a board</span></summary>
<p class="sm">Paper only, on Kalshi player props. A frozen model scores every priced player rung about an hour before tip and enters two boards a night, up to 8 each. Hold: the model's chance is 5+ points above the ask, held to the end. Spike (retired Dec 4; its final record is under Retired): rungs at 49c or less ranked by the spike model, with a paper sell at 2x. Fade (from Nov 19): buy NO where the model's chance is 5+ points below the YES ask, at the real NO ask of 90c or less, held to the end. Each board has a blind control: a random rung in the same game at about the same price with the same exit (the fade's on the NO side).</p>
{records_html(state)}
{retired_html(state)}
{picks_html(state, now)}
<details class="section-disclosure"><summary><b>Rules and pre-registration</b><span>registered {esc(S.REGISTERED)}</span></summary>
<p class="sm">Model: fitted once on Oct 20 to Nov 6 2026 and frozen, no refit. Inputs known at entry only: the ask, the injury report's Out list, box scores to date, last season, the spread. Rungs 5c to 60c, spread 5c or less, one rung a player-stat a night, 4 a game at most so the first game does not take every slot. The sell fills only on a later trade print strictly above the target, 25 seconds after the entry at the earliest; fees on both legs; unsold means held to the end.</p>
<p class="sm">Read once, at {S.READ_AT} graded picks a board. Keep only if the return is above zero after fees, t is 2 or better by night, and the board beats its blind control by 2 or more points a contract. Offline, on Nov 7 to 16, neither board reached t 2 (hold +3% with t 0.7, spike +9% with t 0.7); this is the forward test.</p></details>
<p class="sm mut">Last read {esc(fmt.when(last) if last else "not yet")}{err}.</p>
</details>
</section>"""
