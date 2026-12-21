"""The Soccer page's Team scoring rules section: the 8 Sandbox team-total label rules
(soccer_team_rules.py): paper; T1 (2026-10-24 to 2026-10-28), T5 (2026-10-28 to 2026-11-02), T4 (2026-11-04 to 2026-11-08) and T7 (2026-10-28 to 2026-11-28) back in the Sandbox."""
import html as _h
import soccer_index as SI
import os

import fmt
import soccer_rules_build as SB
import soccer_team_rules as TR
import soccer_team_rules_production as TRP

SHORT = {"Premier League": "EPL", "Champions League": "UCL", "Europa League": "UEL"}


def esc(x):
    return _h.escape(str(x))


def section(state=None):
    if state is None:
        state = TR.load() if os.path.exists(TR.PATH) else {"rules": {k: {"picks": []} for k in TR.RULES}}
    groups, recent = [], []
    for g, words in TR.GROUPS.items():
        lines, picks_g = [], []
        for key, meta in TR.RULES.items():
            if meta["group"] != g:
                continue
            picks = (state.get("rules", {}).get(key) or {}).get("picks") or []
            leagues = ", ".join(SHORT.get(x, x) for x in meta["leagues"])
            # T1 moved to Production by hand 2026-10-24 (soccer_team_rules_production); its full
            # record stays here.
            label = meta["label"] + (f" · Production {TRP.T1_MOVED_ON} to {TRP.PULLED_ON}, back in the Sandbox" if key == "T1"
                                    else f" · Production {TRP.T5_PULLED[0]} to {TRP.T5_PULLED[1]}, back in the Sandbox" if key == "T5"
                                    else f" · Production {TRP.T4_PULLED[0]} to {TRP.T4_PULLED[1]}, back in the Sandbox" if key == "T4"
                                    else f" · Production {TRP.T7_PULLED[0]} to {TRP.T7_PULLED[1]}, back in the Sandbox" if key == "T7"
                                    else f" · Production {TRP.T1H_PULLED[0]} to {TRP.T1H_PULLED[1]}, back in the Sandbox" if key == "T1H"
                                    else f" · Production since {TRP.MOVED[key]}" if key in TRP.PAIRS else "")
            if key == "T1":                    # kept in the Sandbox, unchanged (Olu, 2026-11-01)
                label += " · Re-read at 50 settled (Olu, 2026-11-01)"
            gone = TR.RETIRED.get(key)
            if gone:                           # retired by hand: no new entries, rows kept
                label += f" · Retired {gone['on']}: {gone['reason']}. Its entries stay and settle"
            lines.append((gone is not None, SB.rule_line(key, leagues, label, meta.get("evidence"), picks, retired=gone)))
            picks_g += picks
        recent += picks_g
        lines = [l for _gone, l in sorted(lines, key=lambda x: x[0])]          # retired rules last, stable
        groups.append(SB.group_fold(g, words, lines, picks_g, opened=(g == "A"), scope="Leagues"))
    recent.sort(key=lambda p: p.get("start") or "", reverse=True)
    pick_rows = []
    for p in recent[:25]:
        res = {"open": "open", "won": "won", "lost": "lost", "no_result": "no result"}.get(p["status"], p["status"])
        money = f" · {SI.pct_of_stake(p['profit'])}" if p.get("profit") is not None else ""
        labs = p.get("labels") or {}
        pick_rows.append(f'<tr><td>{esc(fmt.when(p["start"]) if p.get("start") else "")}</td><td>{esc(p["match"])}</td>'
                         f'<td>{esc(p.get("team") or "")}</td>'
                         f'<td>{esc(labs.get("own") or "")} v {esc(labs.get("opp") or "")}</td>'
                         f'<td><b>{esc(p["rule"])}</b></td><td>{esc(p.get("title") or "")}</td><td>{esc(p["side"].upper())}</td>'
                         f'<td class="num">{p["price"] * 100:.0f}c</td><td>{esc(res + money)}</td></tr>')
    body = "".join(pick_rows) or ('<tr><td colspan="9" class="mut">No entries yet: rules enter 20–90 minutes before kickoff '
                                  'once both teams carry a label and Kalshi quotes the team total with a spread of 5c or less.</td></tr>')
    last = state.get("last_run")
    return f"""<section id="team-rules">
<div class="nba-section-head"><div><h2>Team scoring rules</h2><p class="shell-kicker">8 team-total label rules from 411 matches, Aug 1 – Oct 17 2026 (T6 and T8 retired 2026-10-31, T2 2026-11-01) · paper · T1 (2026-10-24 to 2026-10-28), T5 (2026-10-28 to 2026-11-02), T4 (2026-11-04 to 2026-11-08) and T7 (2026-10-28 to 2026-11-28) back in the Sandbox · Kalshi price, 7% fee</p></div></div>
{"".join(groups)}
<details class="section-disclosure"><summary><b>Entries</b><span>latest 25</span></summary>
<div class="tbl"><table><thead><tr><th>Kickoff</th><th>Match</th><th>Team</th><th>Labels</th><th>Rule</th><th>Contract</th><th>Side</th><th class="num">Price</th><th>Result</th></tr></thead>
<tbody>{body}</tbody></table></div></details>
<p class="sm mut">Labels: each team's last 10 competitive matches against its league's mean goals per team (O+/O− scores more/less, D+/D− concedes more/less), read as the contract's team v its opponent. 2+ is the over 1.5 rung, 3+ the over 2.5 rung. Last scan {esc(fmt.when(last) if last else "not yet")}{(" · " + esc(state["error"])) if state.get("error") else ""}.</p>
</section>"""
