"""The three BTTS-by-league Sandbox lanes (soccer_btts_lanes.py, 2026-12-28) as rows on the Soccer page: one row per lane, its control
inside the row, every word and table inside the row's closed "Rule details" fold. Presentation only: every number is the ledger's own.
Percentages only; the backtest is research, shown apart from the record."""
import datetime as dt
import html as _h

import fmt
import soccer_btts_lanes as B
import soccer_lanes as L


def esc(x):
    return _h.escape(str(x))


def pct(v):
    return "—" if v is None else f"{v * 100:+.1f}%".replace("-", "−")


def params(cfg):
    sell = ("A resting sale 20c above the ask counts as filled only when a trade prints at least 1c above it after kickoff (through "
            "kickoff + 3.5 hours); otherwise held to settlement. Maker fee on the sale." if cfg["sell"] else "Held to settlement.")
    return [
        ("Entry", cfg["words"]),
        ("Price point", "The last quote at or before 5 minutes before ESPN's kickoff (1-minute candles), spread 5c or less, bought at the "
                        "real ask (BTTS NO: 1 minus the YES bid)."),
        ("Favourite", "The team with the higher win-market bid/ask middle at that same moment (a tie goes to the home team)."),
        ("Form", "That league's completed matches before kickoff, last season included for teams that were in the league; at least 5 "
                 "earlier matches per team, \"last 10\" = up to the 10 most recent."),
        ("Sale and fees", sell + " Taker fee on the entry."),
        ("Control", "The same league and the same trade in every match that has form and a valid quote but does not meet the setup."),
        ("Record", f"Fresh from {B.REGISTERED[:10]} (a match that kicks off before it does not count), paper only, one entry a match. "
                   f"Review at {B.REVIEW_N} settled setup entries. Won = the entry returned money after fees."),
    ]


def record_table(s, head="Record", read=True):
    rows = [("Settled entries", str(s["n"])), ("Won · lost", f'{s["won"]} · {s["n"] - s["won"]}'),
            ("ROI per entry, after fees", pct(s["roi"]))]
    if s.get("sold") is not None and "sold" in s:
        rows.append(("Resting sale filled", f'{s["sold"]} of {s["n"]}'))
    if read:
        rows.append(("Read", B.read_of(s["n"])))
    body = "".join(f'<tr><td>{esc(k)}</td><td class="num">{esc(v)}</td></tr>' for k, v in rows)
    return f'<div class="tbl"><table><thead><tr><th>{esc(head)}</th><th class="num">Figure</th></tr></thead><tbody>{body}</tbody></table></div>'


def research_table(cfg):
    body = f'<tr><td>{esc(cfg["research"])}</td></tr>'
    return ('<div class="tbl"><table><thead><tr><th>Research (never in the record)</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def _when(ts):
    return fmt.when(dt.datetime.fromtimestamp(ts, dt.timezone.utc).isoformat())


def entry_table(rows, sell):
    if not rows:
        return '<p class="sm mut">No entry yet.</p>'
    body = []
    for r in sorted(rows, key=lambda r: r["ko"], reverse=True):
        extra = f'<td>{"sold" if r["sold"] else "held"}</td>' if sell else ""
        body.append(f'<tr><td>{esc(_when(r["ko"]))}</td><td>{esc(r["title"])}</td><td class="num">{r["ask"] * 100:.0f}c</td>{extra}'
                    f'<td>{"yes" if r["btts"] == "yes" else "no"}</td><td class="num">{esc(pct(r["roi"]))}</td></tr>')
    return ('<div class="tbl"><table><thead><tr><th>Kickoff</th><th>Match</th><th class="num">Entry</th>'
            + ("<th>Sale</th>" if sell else "") + '<th>Both scored</th><th class="num">Return</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def panel(state, cfg):
    rows = B.rows_for(state, cfg["lane"])
    ctl = B.rows_for(state, cfg["lane"], control=True)
    s, cs = B.summary(rows), B.summary(ctl)
    n = len(rows)
    out = [L.params_html(params(cfg)), research_table(cfg), record_table(s),
           f'<details class="section-disclosure baseline"><summary><b>Control · every other {esc(B.LEAGUE_NAME[cfg["lg"]])} match, same trade</b>'
           f'<span>not a lane</span></summary>{record_table(cs, "Control", read=False)}</details>',
           f'<details class="section-disclosure"><summary><b>Entries</b><span>{n} entr{"y" if n == 1 else "ies"}</span></summary>'
           f'{entry_table(rows, cfg["sell"])}</details>']
    return "".join(out), s, cs, rows


def template_row(state, cfg):
    html, s, cs, rows = panel(state, cfg)
    r = L.row(cfg["lane"], "soccer", cfg["label"], cfg["market"], L.inplay_record(s["n"], s["won"], s["roi"], s["z"]), html,
              anchor=cfg["lane"].replace("_", "-"), kind="Pre-match",
              note="New paper lane, a fresh record from its first kickoff. Record: the real ask five minutes before kickoff, after fees, "
                   "one entry a match.")
    r["span_days"] = L.span_of(x["day"] for x in rows)
    if cs["n"]:
        r["controls"] = [dict(name=cfg["lane"] + "_control", since=None, a=dict(n=cs["n"], won=cs["won"], roi_fee=cs["roi"]),
                              label=f"every other {B.LEAGUE_NAME[cfg['lg']]} match with form and a valid quote, same trade, same ledger and dates")]
    else:
        r["controls"] = [dict(name=cfg["lane"] + "_control", since=B.SINCE, a=dict(n=0, won=0, roi_fee=None),
                              label=f"every other {B.LEAGUE_NAME[cfg['lg']]} match with form and a valid quote, same trade, same ledger and dates")]
    return r


def rows(state=None):
    state = state if state is not None else B.load()
    return [template_row(state, cfg) for cfg in B.LANES]
