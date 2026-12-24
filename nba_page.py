"""The NBA page's lanes in the Econ Daily layout (2026-11-05, Olu): tiles, the stage filter, the Rules table (one row per
lane: the win margin YES split and the NO fade), an empty Sandbox fold; nba_pace_build adds Research, Games, Retired and
the method around it.

Presentation only. Every figure is read from the ledgers nba_layout already read:
  * the record is version 4 (nba_wm_v4prod, from the night of 2026-11-08), else version 3 (nba_wm_v3), the executor's own decisions with the
    fills replayed from prints; older versions sit in the Older versions fold. Two Sandbox rows are the comparison (2026-11-08): the version 3
    YES rule and the 75% NO bid on paper, fresh from the switch night.
    Counted per GAME as the page has always counted it (chaos_replay.stats over the YES entries; nba_wm_v3.no_games for
    the NO fade, a game's filled buckets one row). The Record cell is games won-lost (a game is won when its entries'
    summed profit is positive, the NO fade's own rule); "Entries won" is the entries, which is what Production counts;
  * live fills are the follower's own orders (data/live_record.json, production_live.record). The YES split sells early,
    and until its sell fills are published a held-only count would read as the lane's result, so it says so;
  * the since-Production tiles are the Production page's own record over the lanes' pairs (nba_wm_production).
A table whose ledger was last read well before the newest read on the page carries a "stale" tag with its read time.
"""
import datetime as dt
import html as _h
import os

import chaos_build as CB
import chaos_replay as C
import nba_index as NI
import nba_layout as NL
import nba_wm_bucket_priority as CP
import nba_wm_nofade as N
import nba_wm_nofade_build as NB
import fmt
import mentions_split as MS
import nba_wm_v3 as V3
import nba_wm_v4 as V4
import nba_wm_v4prod as V4P
import nba_wm_v5 as V5
import nba_wm_yes610 as Y610
import nba_wm_no85_1h as NO85
import sport_page as SP

NO_DIP = V4.NO_DIP
STALE_H = 12                 # a ledger read this long before the newest read on the page is tagged stale
YES_ID, NO_ID = NL.YES_ID, NL.NO_ID
YES5_ID, NO5_ID = V5.YES_LANE, V5.NO_LANE                # the Sandbox candidates for the next version (paper)
NO85_ID = NO85.LANE                                     # 2026-11-29: NO at 85% of pregame, first hour only, held (paper)
YES610_ID = Y610.LANE                                    # 2026-11-28: the version 3 YES split on the 6-10 bucket only (paper)
YES3P_ID, NO75_ID = V4.RULE_V3["lane"], V4.NO75_LANE      # the Sandbox comparison lanes: the version 3 YES rule and the 75% NO bid, on paper
SWITCH_ON = V4P.SWITCH_ON
RETIRED_ON = V4P.RETIRED_ON
# 2026-11-29: both Nov 8 rules move to the Retired block, records intact; their replay takes nothing from this night on (nba_wm_v4prod.RETIRED_ON).
RETIRE_REASON = (f"Retired {RETIRED_ON}: the in-game price spike both lanes relied on ended around Nov 8 (see the Nov 29 research); "
                 "live Nov 3–28 YES 147–22–192 (won–flat–lost) +3.4%, NO 113–43 +5.4%, both negative since Nov 8.")
LIVE_KEY = {YES_ID: "nba_wm_yes", NO_ID: "nba_wm_nofade"}
RULE_LINES = {
    YES_ID: ("Entry: buy YES on a 1-5 or 6-10 win margin bucket (either team) at the ask, 10-20c, an hour before the tip.",
             "Exit: rest a sell for half at 2x and half at 3x, filled only by prints strictly through the target from the tip on; "
             "the rest is held to settlement. Traded live until 2026-11-28; Sandbox paper since."),
    NO_ID: ("Entry: after the tip, rest a post-only NO bid at 75% of a bucket's pregame NO price (10-95c); a bucket already at "
            "or under the bid at the tip is no entry. From 2026-11-11 the 21+ rung is not entered at all.",
            "Exit: sell it back at the pregame price on a print strictly above it, else hold to settlement. Traded live until 2026-11-28; Sandbox paper since."),
}


RULE_LINES_V4 = {
    YES_ID: ("Entry: buy YES on a 1-5, 6-10 or 11-20 win margin bucket (either team) at the ask, 10-20c, an hour before the tip; "
             "skip a game whose favourite's pregame win share is 70% or more.",
             "Exit: rest half at 2x and half at 2.5x of the ask, filled only by prints strictly through the target from the tip on; "
             "the rest is held to settlement. Traded live from the night of 2026-11-08 (the Nov 8 rules) until 2026-11-28; Sandbox paper since."),
    NO_ID: ("Entry: after the tip, rest a post-only NO bid at 65% of a bucket's pregame NO price (10-95c); a bucket already at "
            "or under the bid at the tip is no entry.",
            "Exit: sell it back at the pregame price on a print strictly above it, else hold to settlement. "
            "Traded live from the night of 2026-11-08 (the Nov 8 rules) until 2026-11-28; Sandbox paper since."),
}
RULE_LINES_PAPER = {
    YES3P_ID: ("Entry: buy YES on a 1-5 or 6-10 win margin bucket (either team) at the ask, 10-20c, an hour before the tip; no matchup skip.",
               "Exit: rest half at 2x and half at 3x, filled only by prints strictly through the target from the tip on; the rest is held. "
               "Sandbox, paper: the Nov 3 rules, kept running from the night of 2026-11-08 to compare with Production."),
    NO75_ID: ("Entry: after the tip, rest a post-only NO bid at 75% of a bucket's pregame NO price (10-95c); a bucket already at "
              "or under the bid at the tip is no entry.",
              "Exit: sell it back at the pregame price on a print strictly above it, else hold to settlement. "
              "Sandbox, paper: the Nov 3 rules, kept running from the night of 2026-11-08 to compare with Production."),
}
RULE_LINES_610 = (
    "Entry: buy YES on a 6-10 win margin bucket (either team) at the ask, 10-20c, an hour before the tip; no matchup skip. No 1-5, 11-20 or 21+.",
    "Exit: rest half at 2x and half at 3x of the ask, filled only by prints strictly through the target from the tip on; the rest is held to settlement. "
    "Sandbox, paper: the Nov 3 YES rule on the 6-10 bucket only.")
RULE_LINES_V5 = {
    YES5_ID: ("Entry: buy YES on a 6-10 or 11-20 win margin bucket (either team) at the ask, 10-20c, an hour before the tip; skip a game whose "
              "favourite's pregame win share is 70% or more. No 1-5 and no 21+.",
              "Exit: rest half at 2x and half at 2.5x of the ask, filled only by prints strictly through the target from the tip on; the rest is held. "
              + V5.LABEL + "."),
    NO5_ID: ("Entry: after the tip, rest a post-only NO bid at 65% of a bucket's pregame NO price (10-95c) on the 1-5 and 6-10 buckets and the "
             "alternate ladder (11+, 11-15, 16-25, 26+). No 11-20 on the main ladder and no 21+.",
             "Exit: sell it back at the pregame price on a print strictly above it, else hold to settlement. " + V5.LABEL + "."),
}


def esc(x):
    return _h.escape("" if x is None else str(x))


def _t(raw):
    try:
        t = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def stale_tag(last, latest):
    """A small "stale" tag when `last` (a ledger's last read) is STALE_H+ hours before `latest`, else ""."""
    a, b = _t(last), _t(latest)
    if a is None or b is None or (b - a).total_seconds() < STALE_H * 3600:
        return ""
    return (f' <span class="badge neg stale" title="This table\'s ledger was last read {esc(last)}, before the newest read on the page '
            f'({esc(latest)})">stale · last read {esc(str(last)[:16].replace("T", " "))}Z</span>')


def fold(title, hint, body, ident=None, tag=""):
    return (f'<details class="section-disclosure"{f" id={chr(34)}{esc(ident)}{chr(34)}" if ident else ""}><summary><b>{esc(title)}</b>'
            f'<span>{esc(hint)}</span>{tag}</summary>{body}</details>')


def load_all():
    chaos = C.load() if os.path.exists(C.PATH) else C.empty()
    import production_live as PL
    return chaos, N.load(), V3.load(), PL.load() or {}


def latest_read(chaos, nofade, v3, v4p=None):
    stamps = [_t(x.get("last_run")) for x in (chaos, nofade, v3, v4p) if x]
    stamps = [s for s in stamps if s]
    return max(stamps).isoformat() if stamps else None


# ------------------------------------------------------------------ the records
def games_of(rows):
    """(won, settled) games: a game's entries summed, won when that profit is positive (as nba_wm_v3.no_games counts a game)."""
    by = {}
    for r in rows:
        by[r["event"]] = by.get(r["event"], 0.0) + float(r.get("profit") or 0)
    return sum(1 for p in by.values() if p > 0), len(by)


def yes_record(chaos, v3, v4p=None):
    """(a, entries, entries_won) for the YES split: version 4, the page's headline since 2026-11-08, else version 3 (since 2026-11-04;
    empty before it)."""
    yr = V3.yes_rows(v4p) if (v4p or {}).get("since") else V3.yes_rows(v3) if (v3 or {}).get("since") else []
    s = C.stats(yr)
    gw, gn = games_of(yr)
    return dict(n=gn, won=gw, n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
                z_known=s["z"] is not None, unit="game"), s["n"], s["won"]


def no_record(nofade, v3, v4p=None):
    head = v4p if (v4p or {}).get("since") else v3
    if (head or {}).get("since"):
        g = V3.no_games(head)
        rows = [r for r in head["rows"].values() if r["lane"] == V3.NO_LANE and not r.get("no_entry") and "profit" in r]
    else:
        g = N.game_rows(nofade["entries"], N.vkey(N.HEAD), None, "v2")
        rows = []
    s = C.stats(g)
    entries = sum(r.get("fills", 1) for r in g)
    won_entries = sum(1 for r in rows if r["profit"] > 0) if rows else None
    return dict(n=s["n"], won=s["won"], n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
                z_known=s["z"] is not None, unit="game"), entries, won_entries


def live_orders(lane, live, pair=None, since3=None, since4=None):
    """The follower's own trades of this lane: all of them, or (with `pair`) those of the version window that pair reads."""
    import production_live as PL
    orders = ((live or {}).get("lanes") or {}).get(LIVE_KEY[lane]) or []
    if pair:
        win = PL.own_rows(live, pair, since3, since4)
        if win is not None:
            return win
    return orders


def live_cell(lane, live, pair=None, since3=None, since4=None):
    """The follower's own fills for this lane, as the Production page reads them (held to settlement). With `pair`, only the version window
    that pair reads (version 4 counts from its first slate, not the older versions' trades)."""
    import production_live as PL
    orders = live_orders(lane, live, pair, since3, since4)
    if not orders:
        return '<span class="mut">—</span>'
    if PL.current_schema(orders):
        # each entry as a trade after fees: the sells the follower logged plus the unsold remainder (2026-11-07)
        t = PL.own_summary(orders, third="2.5x" if pair and pair.startswith("nba_winmargin_v4") else "3x")
        roi = "" if t["roi"] is None else f' <small class="mut">{t["roi"] * 100:+.1f}%</small>'
        legs = f' <small class="mut">· legs 2x {t["legs2"]}, {t["third"]} {t["legs3"]}</small>' if t["split"] else ""
        open_ = f' <small class="mut">· {t["open"]} open</small>' if t["open"] else ""
        return f'{PL.wfl(t)}{roi}{legs}{open_}'
    rec = PL.record(orders)
    tail = f' <small class="mut">· {rec["open"]} open</small>' if rec["open"] else ""
    if LIVE_KEY[lane] in PL.EXITS and not rec["sold"]:
        return f'held {rec["won"]}–{rec["lost"]}, exits pending{tail}'
    roi = "" if rec["roi"] is None or LIVE_KEY[lane] in PL.EXITS else f' <small class="mut">{rec["roi"] * 100:+.1f}%</small>'
    sold = f' <small class="mut">· {rec["sold"]} exited early</small>' if rec["sold"] else ""
    return f'{rec["won"]}–{rec["lost"]}{roi}{sold}{tail}'


# ------------------------------------------------------------------ the rows
def _rec(rows):
    s = C.stats(rows)
    gw, gn = games_of(rows)
    return dict(n=gn, won=gw, n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
                z_known=s["z"] is not None, unit="game"), s["n"], s["won"]


def v3paper_record(v3p):
    return _rec(V4.yes_rows(v3p or {"rows": {}}))


def no75_record(nofade):
    g = V4.no75_games(nofade)
    s = C.stats(g)
    return dict(n=s["n"], won=s["won"], n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
                z_known=s["z"] is not None, unit="game"), sum(r.get("fills", 1) for r in g), None


def v5_records(nofade, v5y):
    ya, yn, yw = _rec(V5.yes_rows(v5y or {"rows": {}}))
    g = V5.no_games(nofade)
    s = C.stats(g)
    na = dict(n=s["n"], won=s["won"], n_price=0, expected=None, roi_fee=s["roi"], z=s["z"] if s["z"] is not None else 0.0,
              z_known=s["z"] is not None, unit="game")
    return (ya, yn, yw), (na, sum(r.get("fills", 1) for r in g), None)


def sandbox_rows(nofade, v3p, v5y=None):
    """The two Sandbox rows are the comparison (2026-11-08): the version 3 YES rule and the 75% NO bid on paper, fresh from the switch night.
    The 2026-11-06 paper lanes of version 4's rules are Production's now and are not listed twice (their ledger stays)."""
    import sandbox_build as B
    out = []
    for lane, (a, n_e, w_e), label, market, anchor in (
            (YES3P_ID, v3paper_record(v3p), "NBA margin YES · Nov 3 rules (paper)", "Win margin · YES", "wm-yes-v3-paper-row"),
            (NO75_ID, no75_record(nofade), "NBA margin NO · Nov 3 rules (paper)", "Win margin · NO", "wm-no-75-row")):
        out.append(dict(name=lane, sport="nba_wm", meta=dict(label=label, kind="Rule"), a=a, prod=False, open=0,
                        since=V4.SINCE_V3_PAPER, v=B.verdict(a) if a.get("z_known") or not a["n"] else "early", anchor=anchor,
                        entries=n_e, entries_won=w_e, live=None, market=market, label=label))
    y5, n5 = v5_records(nofade, v5y)
    for lane, (a, n_e, w_e), label, anchor in ((YES5_ID, y5, "NBA margin YES · Nov 11 rules (paper)", "wm-yes-v5-row"),
                                              (NO5_ID, n5, "NBA margin NO · Nov 11 rules (paper)", "wm-no-v5-row")):
        out.append(dict(name=lane, sport="nba_wm", meta=dict(label=label, kind="Rule"), a=a, prod=False, open=0, since=V5.SINCE,
                        v=B.verdict(a) if a.get("z_known") or not a["n"] else "early", anchor=anchor,
                        entries=n_e, entries_won=w_e, live=None, market="Win margin · YES" if lane == YES5_ID else "Win margin · NO", label=label))
    return out


def rows(chaos, nofade, v3, live, v4=None, v4p=None, v3p=None, v5y=None):
    """`v4` is kept for callers of the 2026-11-06 signature (the Sandbox paper ledger of version 4's rules); `v4p` is Production version 4's
    ledger, `v3p` the version 3 YES paper ledger."""
    import nba_wm_production as P
    v4p = v4p if v4p is not None else V4P.load()
    v3p = v3p if v3p is not None else V4.load(None, V4.RULE_V3)
    since, since4 = (v3 or {}).get("since"), (v4p or {}).get("since")
    cur = P.current_version(v3, v4p)
    ya, yn, yw = yes_record(chaos, v3, v4p)
    na, nn, nw = no_record(nofade, v3, v4p)
    yes_lane, no_lane = {"v4": (P.YES4_LANE, P.NO4_LANE), "v3": (P.YES3_LANE, P.NO3_LANE), "v2": (P.YES_LANE, P.NO_LANE)}[cur]
    yes_pair, no_pair = f"{yes_lane}|{P.SPORT}", f"{no_lane}|{P.SPORT}"
    rules_on = "Nov 8" if cur == "v4" else "Nov 3"      # 2026-11-28: a lane is named by the date its rules started, the same on every page
    import sandbox_build as B
    out = []
    for lane, a, n_e, w_e, pair, label, market in (
            (YES_ID, ya, yn, yw, yes_pair, f"NBA margin YES · {rules_on} rules", "Win margin · YES"),
            (NO_ID, na, nn, nw, no_pair, f"NBA margin NO · {rules_on} rules", "Win margin · NO")):
        out.append(dict(name=lane, sport="nba_wm", meta=dict(label=label, kind="Rule"), a=a, prod=not P.ENDED_ON, pair=None if P.ENDED_ON else pair, open=0,
                        # z by night needs 3 nights (chaos_replay.MIN_NIGHTS_Z): until then the record cannot be read either way.
                        since=since4 or since, v=B.verdict(a) if a.get("z_known") or not a["n"] else "early", anchor=("wm-yes" if lane == YES_ID else "wm-no"),
                        entries=n_e, entries_won=w_e, live=live_cell(lane, live, pair, since, since4), market=market, label=label))
    return out + sandbox_rows(nofade, v3p, v5y if v5y is not None else V5.load()) + yes610_rows(None, v3p) + no85_rows(nofade)


def yes610_rows(y610, v3p):
    """The NBA margin YES 6-10 · Nov 29 rules row (2026-11-28): its own fresh record, the pooled version 3 rule on the same nights as its control,
    the date span in the read cell."""
    import sandbox_build as B
    y610 = y610 if y610 is not None else Y610.load()
    rs, cs, _a, c = Y610.summary(y610, v3p)
    a = Y610.record(rs)
    return [dict(name=YES610_ID, sport="nba_wm", meta=dict(label=Y610.NAME, kind="Rule"), a=a, prod=False, open=0, since=Y610.SINCE,
                 v=B.verdict(a) if a.get("z_known") or not a["n"] else "early", anchor="wm-yes-610-row", entries=None, entries_won=None,
                 live=None, market="Win margin · YES 6-10", label=Y610.NAME, stage_text="Sandbox · paper",
                 control=dict(n=c["n"], won=c["won"], ret=c["roi"]) if c["n"] else None,
                 read=f'{NI.read_text(a["n"])} · {Y610.span(rs)}')]


def prod_rows(live, now=None, listing=None):
    """The NBA lane in Production (2026-11-30): the 2H over line in every game, once nba_qlines_production lists its pair. Its row sits at the
    top of the Rules table with a "Live · Production" tag and the follower's live record; it IS the control, so it has none of its own."""
    import nba_qlines_build as QB
    import production_live as PL
    key = QB.prod_pair("2H", "over", "v1", now, listing)
    if not key:
        return one_h_rows(live, now, listing)
    import nba_qlines_production as QP
    r = PL.record(((live or {}).get("pairs") or {}).get(key, {}).get("orders") or [])
    a = dict(n=r["n"], won=r["won"], n_price=0, roi_fee=r["roi"], expected=None, unit="bet")
    since = str(QP.GO_LIVE or "")[:10]
    name = QP.NAME                              # one name on every page and in the feed (2026-12-03); the lead id uses QP.ID_LABEL
    return [dict(name=key.split("|")[0], sport=key.split("|")[1], meta=dict(label=name, kind="Rule"), a=a, prod=True, open=r["open"], since=since,
                 v="early" if r["n"] < 10 else "promising" if (r["roi"] or 0) > 0 else "behind", anchor="qlines-2h-prod", label=name,
                 market="2nd half total over 100.5 · every game", stage_text="Production · live", control=None,
                 read=f'{r["n"]} settled live since {since}' if since else f'{r["n"]} settled live',
                 detail_html=(f'<p class="sm">{esc(QP.NOTE)}. Traded live from {esc(since or "its first slate")}; the record is the follower\'s own fills '
                              'after fees. Its paper record and the 90% filter beside it are the 2H over rows below and on the Production page.</p>'))]


# 2026-12-23: the lanes whose own rule row IS the Production lane (one row a lane, never a second one). Each is read from its module's own
# pairs(), so a lane pulled back to the Sandbox returns to its paper row by itself. This is the one source of the NBA Production count: the
# page's header and the Sandbox index both count running_rows().
OWN_ROW_PRODUCTION = ("nba_qlines_2h_under_production", "nba_qlines_2h_under_cushion_production", "nba_qlines_2h_under_value_production",
                      "nba_qlines_2h_over_value_production", "nba_qlines_fade_4q_production", "nba_qlines_fade_1q_value_production",
                      "nba_spotter_reb_production")


def _paper_words(html_):
    """A rule's paper details as shown under its Production row: nothing says the lane is paper only, and the paper figures are not headed Live."""
    for a, b in ((" Paper only; the ask", " In the paper record the ask"), (" Paper only.", ""), ("Fresh record from", "Paper record from"),
                 (">Live · W–L<", ">Paper · W–L<"), (">Live · ROI after fees<", ">Paper · ROI after fees<"), (">Live · settled<", ">Paper · settled<")):
        html_ = html_.replace(a, b)
    return html_


def production_rows(rows_, live, now=None):
    """`rows_` with every listed lane shown as Production: its Production name, its live record from GO_LIVE (as the Production page counts it),
    its pair, and its paper record kept in the details. A retired row and an unlisted lane are untouched."""
    import production_overview as PO
    mods = {m.LANE: m for m in map(__import__, OWN_ROW_PRODUCTION) if m.PAIR in m.pairs(now)}
    out = []
    for r in rows_:
        m = mods.get(r["name"])
        if m is None or r.get("gone"):
            out.append(r)
            continue
        lv = PO.lane_live(m.PAIR, live)
        since = str(m.GO_LIVE)[:10]
        p, c = r["a"], r.get("control") or {}
        wl = lambda x: f'{x["won"]}–{x["n"] - x["won"]}, {NI.B._pct(x.get("roi_fee", x.get("ret")), True)} after fees on {x["n"]}' if x.get("n") else "none settled yet"   # noqa: E731
        paper = (f'<p class="sm"><b>Paper record</b> {esc(wl(p))} settled' + (f' · its control ({esc(c.get("label") or "control")}) {esc(wl(c))}' if c else "") + ".</p>")
        out.append(dict(r, prod=True, pair=m.PAIR, label=m.NAME, meta=dict(r["meta"], label=m.NAME), _paper=p, control=None, open=lv["open"], since=since,
                        a=dict(n=lv["n"], won=lv["won"], n_price=0, roi_fee=lv["roi"], expected=None, unit="bet"), read_at=None,
                        v="early" if lv["n"] < 10 else "promising" if (lv["roi"] or 0) > 0 else "behind", stage_text="Production · small trial stake",
                        read=f'{lv["n"]} settled live since {since}' if lv["n"] else "waiting for the first settled live bet",
                        detail_html=paper + _paper_words(r.get("detail_html", ""))))
    return out


import nba_qlines_1h_production as _N1H
ONE_H_DISCLOSURE = _N1H.DISCLOSURE


def one_h_rows(live, now=None, listing=None):
    """The NBA 1H under in Production (2026-12-12): the under 119.5 line in every game, once nba_qlines_1h_production lists its pair. Its paper twin
    stays on this page as its own row ("1H under · control"). The row is the follower's live record, fresh from its first live bet."""
    import nba_qlines_build as QB
    import production_live as PL
    key = QB.prod_pair("1H", "under", "v1", now, listing)
    if not key:
        return []
    import nba_qlines_1h_production as QP
    r = PL.record(((live or {}).get("pairs") or {}).get(key, {}).get("orders") or [])
    a = dict(n=r["n"], won=r["won"], n_price=0, roi_fee=r["roi"], expected=None, unit="bet")
    since = str(QP.GO_LIVE or "")[:10]
    name = QP.NAME
    return [dict(name=key.split("|")[0], sport=key.split("|")[1], paper_twin=True, meta=dict(label=name, kind="Rule"), a=a, prod=True, open=r["open"],
                 since=since, v="early" if r["n"] < 10 else "promising" if (r["roi"] or 0) > 0 else "behind", anchor="qlines-1h-prod", label=name,
                 market="1st half total under 119.5 · every game", stage_text="Production · small trial stake", control=None,
                 read=f'{r["n"]} settled live since the first live bet' if r["n"] else "waiting for the first live bet",
                 detail_html=(f'<p class="sm">{esc(QP.NOTE)}. Under 119.5 first-half points in every game (the nearest harder rung 1 to 3 points away when '
                              'it is not listed), from the ask read about 30 minutes before the tip, held to settlement. A small trial stake. The record is '
                              'the follower\'s own fills after fees and starts fresh at its first live bet. Its paper twin is the 1H under · control row.</p>'
                              f'<p class="sm"><b>Read this first.</b> {esc(ONE_H_DISCLOSURE)}</p>'))]


def no85_rows(nofade):
    """The NBA margin NO · first hour 85% · Nov 30 rules row (2026-11-29): a filter on the NO fade replay, its blind set (the same bid at any
    time) as the control, the date span in the read cell. Games with a fill are the unit."""
    import sandbox_build as B
    a, b, nights = NO85.summary(nofade)
    rec = NO85.record(a)
    stop = NO85.stop_text(a, b)
    return [dict(name=NO85_ID, sport="nba_wm", meta=dict(label=NO85.NAME, kind="Rule"), a=rec, prod=False, open=0, since=NO85.SINCE,
                 v="retired", anchor=NO85.ANCHOR, entries=None, entries_won=None,
                 live=None, market="Win margin · NO", label=NO85.NAME, stage_text="Sandbox · paper",
                 control=dict(n=b["games"], won=b["won_games"], ret=b["roi"], label="blind set, the same bid at any time") if b["games"] else None,
                 read=f'{NI.read_text(rec["n"])} · {NO85.span(nights)}' + (f" · {stop}" if stop else ""), gone=NO85.RETIRED_WHY)]


def no85_panel(nofade):
    a, b, nights = NO85.summary(nofade)
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in NO85.RULE_LINES)
    out += (f'<p class="sm"><b>{esc(NO85.NAME)}</b> · fresh record from {esc(NO85.SINCE)} · {esc(NO85.span(nights))} · '
            f'pre-registered in {esc(NO85.PREREG)} before the first slate.</p><p class="sm">{esc(NO85.STOP_RULES)}</p>'
            f'<p class="sm mut">{esc(NO85.RESEARCH)}</p>')
    def row(name, s, ret):
        win = "—" if s["win"] is None else "%.0f%%" % (s["win"] * 100)
        per = "—" if s["per_game"] is None else "%.2f" % s["per_game"]
        return (f'<tr><td><b>{esc(name)}</b></td><td class="num">{s["games"]}</td><td class="num">{s["fills"]}</td>'
                f'<td class="num">{NL._pct(s[ret])}</td><td class="num">{win}</td><td class="num">{NL._z(s["z"])}</td><td class="num">{per}</td></tr>')
    out += ('<div class="tbl" id="wm-no85-1h"><table><tr><th>Record</th><th class="num">Games with a fill</th><th class="num">Fills</th>'
            '<th class="num">Return after fees (equal stake)</th><th class="num">Fills won</th><th class="num">z (by night)</th><th class="num">Fills a game</th></tr>'
            + row(NO85.NAME, a, "roi") + row(NO85.NAME + " · same fills sold back at pregame", a, "roi_sold") + row(NO85.BLIND_NAME, b, "roi")
            + f'</table></div><p class="sm mut">{a["games_read"]} games read · status: {esc(NO85.stage(a, b))}. The blind set is every 85% fill, '
            'held, with no time limit and no cap, on the same games. Paper only; no feed reads it.</p>')
    return out


def entries_cell(row):
    if not row.get("entries"):
        return '<span class="mut">—</span>'
    won = row.get("entries_won")
    return f'{won if won is not None else "—"}/{row["entries"]}'


# ------------------------------------------------------------------ the folds
def switch_note(v4p):
    """The one-paragraph note on what changed and when, in the Production folds (2026-11-08)."""
    since = (v4p or {}).get("since")
    when = f"from the night of {esc(since)}" if since else f"from the night of {esc(SWITCH_ON)} (its first entries have not settled yet)"
    return ('<p class="sm"><b>What changed.</b> Production moved to the Nov 8 rules ' + when + ': the YES split also buys the 11-20 bucket, skips games whose '
            'favourite has a 70% or higher pregame win share, and sells half at 2x and half at 2.5x (was 2x and 3x); the NO fade bids at 65% of '
            'the pregame price (was 75%). The record starts fresh. The Nov 3 rules stay below under Older versions, and the Nov 3 YES rule and '
            'the 75% bid keep running on paper in the Sandbox, to compare.</p>')


def bucket_priority_note(v3, v4p):
    """The Bucket Priority note (nba_wm_bucket_priority), once version 4 is the record or any row has been ceded; else nothing."""
    if (v4p or {}).get("since") or any((x or {}).get("ceded") or (x or {}).get("kept") for x in (v3, v4p)):
        return CP.note_html(v3, v4p)
    return ""


def pre_switch_fold(v4, nofade, kind):
    """The Sandbox paper lanes of 2026-11-06 (the version 4 rules before they were Production): the nights before the switch, apart."""
    if kind == "yes":
        rows = [r for r in V4.yes_rows(v4 or {"rows": {}}) if r["night"] < SWITCH_ON]
        body = _block(f"{NL.WM_RULES[4]} on paper", rows, V4.SINCE_YES, "wm-yes-v4-paper",
                      "the tracker's rows as the entries, fills replayed from prints; the nights before the switch")
    else:
        rows = [r for r in V4.no_games(nofade) if r["night"] < SWITCH_ON]
        body = _block("NO fade 65% on paper", rows, V4.SINCE_NO, "wm-no-65-paper", "the 65% bid replayed from prints; the nights before the switch")
    return fold("Sandbox paper before the switch", f"{V4.SINCE_YES} to the night before {SWITCH_ON}, the {NL.WM_RULES[4]} on paper", body)


def yes_panel(chaos, nofade, v3, latest, v4p=None, v4=None):
    lanes = NL._lanes(chaos)
    L = lanes.get(YES_ID)
    since = (v3 or {}).get("since")
    since4 = (v4p or {}).get("since")
    ch_tag = stale_tag(chaos.get("last_run"), latest)
    nf_tag = stale_tag(nofade.get("last_run"), latest)
    if since4:
        head = NL._v3_block(NL.WM_RULES[4], V3.yes_rows(v4p), since4, "wm-yes-v4")
    else:
        head = (NL._v3_block(NL.WM_RULES[3], V3.yes_rows(v3), since, "wm-yes-v3") if since else (NL._record(L) if L else ""))
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in (RULE_LINES_V4 if since4 else RULE_LINES)[YES_ID]) + switch_note(v4p) + bucket_priority_note(v3, v4p) + head
    cur_rows = V3.yes_rows(v4p) if since4 else (V3.yes_rows(v3) if since else [])
    if cur_rows:
        yr = cur_rows
        hold = (sum(r["hold_roi"] for r in yr) / len(yr)) if yr else None
        hold_line = (f'<p class="sm">{NL.WM_RULES[4 if since4 else 3]} · the same {len(yr)} entries held to settlement: '
                     f'{NL._pct(hold)} after fees (the split headline is {NL._pct(C.stats(yr)["roi"])}).</p>')
    else:
        hold_line = ""
    if L:
        bad = CB.unverified(L)[0]
        out += CB.basis_line(L) + (f'<p class="sm mut">Skipped as unverified ask: {bad}.</p>' if bad else "")
        others = [k for k in (L.get("exits") or C.EXITS) if k not in (C.SPLIT,)]
        out += fold("Alternate exits", "hold, sell all at 2x and the other exits, each against its hold control",
                    hold_line + (CB.variant_table(L, skip=(C.SPLIT,)) if others else ""), tag=ch_tag)
        v1 = lanes.get(NL.V1_ID)
        older = (fold(f"{NL.WM_RULES[3]} (to the night before {since4})", "executor decisions, fills from prints; its record stays",
                      NL._v3_block(NL.WM_RULES[3], V3.yes_rows(v3), since, "wm-yes-v3"), ident="wm-yes-v3-fold") if since4 else "")
        older += (fold(f"{NL.WM_RULES[2]} (to the night before {since})" if since else NL.WM_RULES[2], "entries judged from prints; its record stays",
                       CB.voided_line(L) + NL._record(L), ident="wm-yes-v2", tag=ch_tag) if since else "")
        if v1 is not None:
            older += fold(f"{NL.WM_RULES[1]} (folded)", f"{v1.get('since')} to 2026-11-01 · sells filled on a print at the target",
                          '<p class="sm mut">The paper lane before it mirrored live orders. Its record stays as it was; it is not the '
                          f'Production record.</p>{NL._record(v1)}', ident="wm-yes-v1")
        out += fold("Older versions", f"the {NL.WM_RULES[3]}, the {NL.WM_RULES[2]} and the {NL.WM_RULES[1]}" if since4 else f"the {NL.WM_RULES[2]} and the {NL.WM_RULES[1]}", older)
        out += pre_switch_fold(v4, nofade, "yes")
        sample = lanes.get(NL.SAMPLE_ID)
        if sample is not None:
            out += fold("In-sample research (not evidence)", f"{sample.get('since')} to {sample.get('until') or 'the first night'}, the days the rule was chosen on",
                        '<p class="sm mut">The same rule on the days it was found on. It is NOT evidence and is never the headline.</p>'
                        + NL._record(sample) + CB.variant_table(sample, skip=(C.SPLIT,)), ident=f"{YES_ID}-insample")
    out += fold("YES / NO overlap", "the two lanes side by side, and the games where both traded", NB.side_by_side(nofade, chaos), tag=nf_tag)
    if L:
        out += fold("Last 30 trades", "split, T target, S stop, H held to settlement", CB.trade_list(L), tag=ch_tag)
    return out


def no_panel(chaos, nofade, v3, latest, v4p=None, v4=None):
    since = (v3 or {}).get("since")
    since4 = (v4p or {}).get("since")
    nf_tag = stale_tag(nofade.get("last_run"), latest)
    c = N.counts(nofade["entries"], None, "v2")
    i = N.counts(nofade["entries"], True)
    c1 = N.counts(nofade["entries"], None, "v1")
    head = (NL._v3_block(NL.WM_RULES[4], V3.no_games(v4p), since4, "wm-no-v4") if since4 else
            NL._v3_block(NL.WM_RULES[3], V3.no_games(v3), since, "wm-no-v3") if since
            else NB.variant_rows(nofade, False, dips=(N.HEAD,), phase="v2"))
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in (RULE_LINES_V4 if since4 else RULE_LINES)[NO_ID]) + switch_note(v4p) + bucket_priority_note(v3, v4p) + head
    out += f'<p class="sm mut">Skipped as unverified ask: {c["unverified"]} of {c["unverified"] + c["verified"]} buckets.</p>'
    out += fold("Alternate exits", f"the NO bid at 85% and {'75%' if since4 else '65%'} of pregame ({'65%' if since4 else '75%'} is the rule); it sells back at pregame, so no hold row",
                NB.variant_rows(nofade, False, dips=tuple(x for x in N.DIPS if x != (V4P.NO_DIP if since4 else N.HEAD)), phase="v2"), tag=nf_tag)
    older = (fold(f"{NL.WM_RULES[3]} (to the night before {since4})", "executor decisions, fills from prints; its record stays",
                  NL._v3_block(NL.WM_RULES[3], V3.no_games(v3), since, "wm-no-v3"), ident="wm-no-v3-fold") if since4 else "")
    older += (fold(f"{NL.WM_RULES[2]} (to the night before {since})", "entries judged from prints; its record stays",
                   NB.variant_rows(nofade, False, dips=(N.HEAD,), phase="v2"), ident="wm-no-v2", tag=nf_tag) if since else "")
    older += fold(f"{NL.WM_RULES[1]} (folded)", f"{N.SINCE} to {N.V2_FROM}, fills and sells on a print at the price · {c1['games']} games read",
                  '<p class="sm mut">The paper lane before it mirrored live orders. Its record stays as it was; it is not the Production record.</p>'
                  + NB.variant_rows(nofade, False, dips=(N.HEAD,), phase="v1"), ident="nofade-v1")
    out += fold("Older versions", f"the {NL.WM_RULES[3]}, the {NL.WM_RULES[2]} and the {NL.WM_RULES[1]}" if since4 else f"the {NL.WM_RULES[2]} and the {NL.WM_RULES[1]}", older)
    out += pre_switch_fold(v4, nofade, "no")
    out += fold("In-sample research (not evidence)", f"{N.SINCE_IN} to {N.SINCE}, the days the rule was chosen on",
                f'<p class="sm mut">The same rule on Oct 20-30. {i["games"]} games read, {i["unverified"]} of {i["unverified"] + i["verified"]} '
                'buckets skipped as unverified ask. NOT evidence, never the headline.</p>' + NB.variant_rows(nofade, True), ident="nofade-insample")
    out += fold("YES / NO overlap", "the two lanes side by side, and the games where both traded", NB.side_by_side(nofade, chaos), tag=nf_tag)
    out += fold("Last 30 trades", "games with a fill · the headline row", NB.trade_list(nofade), tag=nf_tag)
    last = nofade.get("last_run")
    out += f'<p class="sm mut">NO fade ledger last read {esc(last or "not yet")}{(" · " + esc(nofade["error"])) if nofade.get("error") else ""}.</p>'
    return out


def _block(title, rows, since, ident, intro):
    """A Sandbox lane's record table (the columns of the version 3 block), counted per game."""
    s = C.stats(rows)
    events = len({r["event"] for r in rows})
    return (f'<div class="v3-block" id="{ident}"><p class="sm"><b>{esc(title)}</b> · from {esc(since)}: {esc(intro)}</p>'
            '<div class="tbl"><table><tr><th>Record</th><th class="num">Settled events</th><th class="num">Entries</th><th class="num">Won</th>'
            '<th class="num">ROI after fees</th><th class="num">z (by night)</th><th>Status</th></tr>'
            f'<tr><td><b>{esc(title)}</b></td><td class="num">{events}</td><td class="num">{s["n"]}</td><td class="num">{s["won"]}</td>'
            f'<td class="num">{NL._pct(s["roi"])}</td><td class="num">{NL._z(s["z"])}</td><td>{esc(MS.status(events))}</td></tr></table></div></div>')


def _compare(rows_by_label):
    """[(label, game rows)] as a small table: games, ROI after fees, z by night, nights."""
    body = ""
    for label, g in rows_by_label:
        s = C.stats(g)
        body += (f'<tr><td><b>{esc(label)}</b></td><td class="num">{s["n"]}</td><td class="num">{NL._pct(s["roi"])}</td>'
                 f'<td class="num">{NL._z(s["z"])}</td><td class="num">{s["nights"]}</td></tr>')
    return ('<div class="tbl"><table><tr><th>Row</th><th class="num">Games</th><th class="num">ROI after fees</th>'
            f'<th class="num">z (by night)</th><th class="num">Nights</th></tr>{body}</table></div>')


def yes3p_panel(v3p):
    yr = V4.yes_rows(v3p)
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in RULE_LINES_PAPER[YES3P_ID])
    out += ('<p class="sm mut">This row is the comparison: Production moved to the Nov 8 rules on the night of ' + esc(SWITCH_ON) + ', and this is what the Nov 3 YES rule '
            'would have done since, on paper, with its own fresh record.</p>')
    out += _block(f"{NL.WM_RULES[3]} on paper", yr, V4.SINCE_V3_PAPER, "wm-yes-v3-paper", "the tracker's rows as the entries, fills replayed from prints")
    hold = (sum(r["hold_roi"] for r in yr) / len(yr)) if yr else None
    f2, f3 = sum(1 for r in yr if r["filled_2x"]), sum(1 for r in yr if r["filled_3x"])
    out += fold("Alternate exits", "the same entries held to settlement",
                f'<p class="sm">The same {len(yr)} entries held: {NL._pct(hold)} after fees (the split headline is {NL._pct(C.stats(yr)["roi"])}). '
                f'Legs filled: 2x {f2}, 3x {f3}.</p>')
    return out


def no75_panel(nofade, latest):
    nf_tag = stale_tag(nofade.get("last_run"), latest)
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in RULE_LINES_PAPER[NO75_ID])
    out += ('<p class="sm mut">This row is the comparison: Production moved to the 65% bid on the night of ' + esc(SWITCH_ON) + ', and this is the 75% bid on the '
            'same games, on paper, with its own fresh record.</p>')
    out += _block("NO fade 75%", V4.no75_games(nofade), V4.SINCE_V3_PAPER, "wm-no-75",
                  "the 75% bid replayed from prints under the follower's strict rules")
    c = N.counts([e for e in nofade["entries"] if e["night"] >= V4.SINCE_V3_PAPER and N.phase_of(e["night"]) == "v2"], None, "v2")
    out += f'<p class="sm mut">Skipped as unverified ask: {c["unverified"]} of {c["unverified"] + c["verified"]} buckets.</p>'
    out += fold("Alternate exits", "the 65% bid (the Production rule) on the same nights; it sells back at pregame, so no hold row",
                _compare([("NO fade · 75%", V4.no75_games(nofade)), ("NO fade · 65%", V4.no_games(nofade, V4P.NO_DIP, V4.SINCE_V3_PAPER))]), tag=nf_tag)
    return out


def yes610_panel(y610, v3p):
    y610 = y610 if y610 is not None else Y610.load()
    rs, cs, _a, _c = Y610.summary(y610, v3p)
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in RULE_LINES_610)
    out += (f'<p class="sm"><b>{esc(Y610.NAME)}</b> · fresh record from {esc(Y610.SINCE)} · {esc(Y610.span(rs))} · read at {Y610.READ_N} settled entries, '
            f'judge at {Y610.JUDGE_N}. Pre-registered in {esc(Y610.PREREG)} before the first night.</p>'
            f'<p class="sm mut">{esc(Y610.HINDSIGHT)}</p>')
    out += _block(Y610.NAME, rs, Y610.SINCE, "wm-yes-610", "the tracker's rows as the entries, fills replayed from prints")
    out += fold("Against its control", "the Nov 3 YES rule, 1-5 + 6-10 pooled, on the same nights",
                _compare([(Y610.NAME + " · " + Y610.span(rs), _g(rs)), (Y610.CONTROL_NAME + " · " + (Y610.span(cs) if cs else "the same nights"), _g(cs))]))
    hold = (sum(r["hold_roi"] for r in rs) / len(rs)) if rs else None
    out += fold("Alternate exits", "the same entries held to settlement",
                f'<p class="sm">The same {len(rs)} entries held: {NL._pct(hold)} after fees (the split headline is {NL._pct(C.stats(rs)["roi"])}). '
                f'Legs filled: 2x {sum(1 for r in rs if r.get("filled_2x"))}, 3x {sum(1 for r in rs if r.get("filled_3x"))}.</p>')
    return out


def _v5_head(label):
    return (f'<p class="sm"><b>{esc(label)}</b> · fresh record from {esc(V5.SINCE)}, review at 10 nights, decide at 30 entries. '
            f'Pre-registered in {esc(V5.PREREG)} before the first night. Production is untouched and runs the Nov 8 rules.</p>')


def yes5_panel(v5y, v4):
    yr = V5.yes_rows(v5y)
    events = {r["event"] for r in yr}
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in RULE_LINES_V5[YES5_ID]) + _v5_head(V5.LABEL)
    out += _block("YES · Nov 11 rules on paper", yr, V5.SINCE, "wm-yes-v5", "the tracker's rows as the entries, fills replayed from prints")
    out += fold("Against the Nov 8 rules", "the Nov 8 rule on the same games, and on all of its games since the start",
                _compare([("YES · Nov 11 rules · its games", _g(yr)), ("YES · Nov 8 rules · the same games", _g(V5.yes_v4_rows(v4, events=events))),
                          ("YES · Nov 8 rules · all its games", _g(V5.yes_v4_rows(v4)))]))
    hold = (sum(r["hold_roi"] for r in yr) / len(yr)) if yr else None
    out += fold("Alternate exits", "the same entries held to settlement",
                f'<p class="sm">The same {len(yr)} entries held: {NL._pct(hold)} after fees (the split headline is {NL._pct(C.stats(yr)["roi"])}).</p>')
    return out


def _g(rows):
    """Entries as one row per game, as the page counts a game (summed cost and profit)."""
    by = {}
    for r in rows:
        g = by.setdefault(r["event"], dict(event=r["event"], night=r["night"], cost=0.0, profit=0.0, reason="game"))
        g["cost"] += float(r.get("cost") or 0)
        g["profit"] += float(r.get("profit") or 0)
    out = []
    for g in by.values():
        g["roi"], g["won"] = (g["profit"] / g["cost"] if g["cost"] else 0.0), g["profit"] > 0
        out.append(g)
    return out


def no5_panel(nofade, latest):
    nf_tag = stale_tag(nofade.get("last_run"), latest)
    g5 = V5.no_games(nofade)
    events = {r["event"] for r in g5}
    out = "".join(f'<p class="sm sp-rule-line">{esc(x)}</p>' for x in RULE_LINES_V5[NO5_ID]) + _v5_head(V5.LABEL)
    out += _block("NO · Nov 11 rules", g5, V5.SINCE, "wm-no-v5", "the 65% bid replayed from prints under the follower's strict rules")
    out += fold("Against the Nov 8 rules", "the Nov 8 rule (65% on every bucket) on the same games, and on all of its games since the start",
                _compare([("NO · Nov 11 rules · its games", g5), ("NO · Nov 8 rules · the same games", V5.no_v4_games(nofade, events=events)),
                          ("NO · Nov 8 rules · all its games", V5.no_v4_games(nofade))]), tag=nf_tag)
    return out


# ------------------------------------------------------------------ the tiles
def tiles(rows_, d, st, live, v3=None, v4p=None):
    """Open bets (live), active lanes, the since-Production record and ROI (the Production page's own, every pair of the
    two lanes: each version from its own first night), and the live record of the version Production is on."""
    import nba_wm_production as P
    import production
    import production_live as PL
    import sandbox_build as B
    import tennis_cards
    pseudo = [dict(name=k.split("|")[0], sport=k.split("|")[1], prod=True, pair=k) for k in P.pairs(None) | P.pairs({"since": "x"}, {"since": "x"})]
    rec, _names = SP.since_production(d, st, pseudo)
    n = int(rec.get("n") or 0)
    roi = ('<b class="mut">—</b>' if not n or rec.get("roi_fee") is None else
           f'<b class="{"mut" if n < production.EARLY_N else fmt.tone(rec["roi_fee"], ".1f", 100)}">{B.pct(rec["roi_fee"], sign=True)}</b>')
    s3, s4 = (v3 or {}).get("since"), (v4p or {}).get("since")
    cur = P.current_version(v3, v4p)
    lanes_ = {"v4": (P.YES4_LANE, P.NO4_LANE), "v3": (P.YES3_LANE, P.NO3_LANE), "v2": (P.YES_LANE, P.NO_LANE)}[cur]
    orders = [o for lane, k in zip(lanes_, (YES_ID, NO_ID)) for o in live_orders(k, live, f"{lane}|{P.SPORT}", s3, s4)]
    lrec = PL.record(orders) if orders else None
    yes_pending = not PL.record(live_orders(YES_ID, live, f"{lanes_[0]}|{P.SPORT}", s3, s4) or [])["sold"]
    live_big = f'{lrec["won"]}–{lrec["lost"]}' if lrec and lrec["n"] else "—"
    if orders and PL.current_schema(orders):
        live_big = PL.wfl(PL.own_summary(orders))
        live_label = "live record · W–F–L, trades after fees"
    else:
        live_label = "live record · held to settlement" + (" · YES exits pending" if yes_pending else "")
    prod_label, rec_tile = "since Production", tennis_cards.record_tile(rec, "since Production · entries")
    if P.ENDED_ON:
        # 2026-11-29: no win margin lane is live, so these tiles are history; a live NBA lane (the 2H over control) takes the live tile.
        hist = f"win margin Nov 2–{int(P.ENDED_ON[-2:])} (retired)"
        prod_label, rec_tile = f"since Production · {hist}", tennis_cards.record_tile(rec, f"since Production · {hist} · entries")
        live_label = "win margin, retired · W–F–L"
        import nba_qlines_build as QB
        key = QB.prod_pair("2H", "over", "v1")
        if key:
            o2 = ((live or {}).get("pairs") or {}).get(key, {}).get("orders") or []
            r2 = PL.record(o2)
            live_big = f'{r2["won"]}–{r2["lost"]}' if r2["n"] else "—"
            import nba_qlines_production as _QP
            live_label = f"{_QP.NAME} · live"          # one name everywhere (2026-12-03)
            lrec = r2
    # 2026-11-30 (Olu: simple reads): three tiles, short labels. Open bets counts every running rule's open entries and live orders.
    open_n = (lrec["open"] if lrec else 0) + sum(int(r.get("open") or 0) for r in rows_ if r.get("v") != "retired")
    return ('<div class="tiles sp-tiles">'
            f'<div class="tile"><b>{open_n}</b><span>open bets</span></div>'
            f'<div class="tile"><b>{sum(1 for r in rows_ if r.get("v") != "retired")}</b><span>rules running</span></div>'
            f'<div class="tile"><b>{esc(live_big)}</b><span>{esc(live_label)}</span></div></div>')


def running_rows(now=None):
    """The rows the page's "rules running" tile counts (2026-12-01): the Production row and every Rules row not retired, read through the same
    rules_section the page renders, so the Sandbox index counts exactly what this page counts."""
    _head, _rules, rows_ = rules_section(now=now, moved_out=[])
    live = load_all()[3]
    seen = {(r["name"], r.get("sport")) for r in rows_}
    return [r for r in prod_rows(live, now) if (r["name"], r.get("sport")) not in seen] + [r for r in rows_ if r.get("v") != "retired"]


# ------------------------------------------------------------------ the section
def apply_stages(rows_, st):
    """A win margin lane is in Production only while its stage says so: a lane pulled back to the Sandbox lands in the Sandbox groups by itself."""
    for r in rows_:
        stage = ((st.get("pairs") or {}).get(f"{r['name']}|nba_wm") or {}).get("stage")
        if r["name"] in (YES_ID, NO_ID) and stage:
            r["prod"] = stage == "production"
    return rows_


def figures_line(r):
    """The figures the old columns carried (entries won, games for evidence, live fills) now open with the row."""
    if r.get("entries") is None and not r.get("live"):
        return ""
    n = int((r.get("a") or {}).get("n") or 0)
    span = _span_text(r.get("since"))
    return (f'<p class="sm mut" data-l="Dates">Record span <b>{esc(span)}</b>{" · pooled across rule versions" if r.get("pooled") else ""}</p>' if span else "") + (f'<p class="sm mut" data-l="Entries won">Entries won <b>{entries_cell(r)}</b> · games <b>{n}/30</b> to read'
            f'{" · live fills " + str(r["live"]) if r.get("live") else ""}</p>')


def _span_text(since):
    """The date span a record covers (2026-11-28): the day its rules started to date, e.g. "Nov 8 to date"."""
    try:
        import datetime as _d
        d = _d.date.fromisoformat(str(since)[:10])
        return f"{d.strftime('%b')} {d.day} to date"
    except (TypeError, ValueError):
        return ""


def stage_cell(r):
    return esc(r.get("stage_text") or ("Production" if r.get("prod") else "Sandbox · paper"))


def read_cell(r):
    return esc(r.get("read") or NI.read_text(int((r.get("a") or {}).get("n") or 0)))


def spec(rows_, details):
    """One table of every NBA lane (2026-11-28): lane, market, stage, record, ROI after fees, v control, settled n / read point, verdict; a row opens in place to its details."""
    return SP.spec(
        family="NBA", key="nba", title="Edge Machine · NBA", scoped=False,
        rule_name=lambda r: r.get("label") or r["name"], market=lambda d, r: r.get("market") or "",
        definition=lambda d, r: r.get("detail_html") or (figures_line(r) + details.get(r["name"], "")), recent=None,
        record_head="Record", compact=True, grid="index", group_sandbox=True,
        # 2026-11-30 (Olu: "very simple reads"): the Rules section is one open table, six columns (nba_simple.py).
        rules_fn=__import__("nba_simple").rules_html,
        extra_cols=(("market", "Stage", stage_cell), ("roi", "Control", NI.control_cell), ("roi", "Settled · read", read_cell)))


def rules_section(chaos=None, nofade=None, v3=None, live=None, now=None, v4=None, v4p=None, v3p=None, v5y=None, moved_out=None):
    """(tiles_and_filters_html, rules_html, rows): the head figures and the Rules section. Never raises for a lane:
    a lane whose fold fails says so inside its fold."""
    if chaos is None or nofade is None or v3 is None or live is None:
        c0, n0, v0, l0 = load_all()
        chaos, nofade, v3, live = chaos or c0, nofade or n0, v3 or v0, live if live is not None else l0
    now = now or dt.datetime.now(dt.timezone.utc)
    v4 = v4 if v4 is not None else V4.load()
    v4p = v4p if v4p is not None else V4P.load()
    v3p = v3p if v3p is not None else V4.load(None, V4.RULE_V3)
    v5y = v5y if v5y is not None else V5.load()
    rows_ = rows(chaos, nofade, v3, live, v4, v4p, v3p, v5y)
    latest = latest_read(chaos, nofade, v3, v4p)
    details = {}
    for lane, fn in ((YES_ID, lambda: yes_panel(chaos, nofade, v3, latest, v4p, v4)), (NO_ID, lambda: no_panel(chaos, nofade, v3, latest, v4p, v4)),
                     (YES3P_ID, lambda: yes3p_panel(v3p)), (NO75_ID, lambda: no75_panel(nofade, latest)),
                     (YES5_ID, lambda: yes5_panel(v5y, v4)), (NO5_ID, lambda: no5_panel(nofade, latest)),
                     (YES610_ID, lambda: yes610_panel(None, v3p)), (NO85_ID, lambda: no85_panel(nofade))):
        try:
            details[lane] = fn()
        except Exception as exc:                                # noqa: BLE001
            details[lane] = f'<p class="sm mut">This lane\'s details could not be built ({esc(type(exc).__name__)}).</p>'
    for lane in (YES_ID, NO_ID):
        details[lane] = f'<p class="sm retired-reason"><b>{esc(RETIRE_REASON)}</b></p>' + details.get(lane, "")
    details[YES610_ID] = f'<p class="sm retired-reason"><b>{esc(Y610.retired_reason(Y610.rows(Y610.load())))}</b></p>' + details.get(YES610_ID, "")
    sp = spec(rows_, details)
    import nba_wm_production as P
    d, st, _blob = P.page_inputs({"quotes": []}, {"pairs": {}}, {"leads": {}, "pairs": {}}, chaos, nofade, now=now, v3=v3, v4=v4p)
    if moved_out is not None:
        # The stage comes from the stages (2026-11-28), so a win margin lane pulled back to the Sandbox lands in the Sandbox groups by itself.
        apply_stages(rows_, st)
        # The comparison lanes (version 3, 75%, version 5 paper) are no-edge comparisons: the Retired group.
        for r in rows_:
            if r["name"] in (YES3P_ID, NO75_ID, YES5_ID, NO5_ID):
                r["v"], r["gone"] = "retired", "Retired 2026-11-28: a paper comparison lane with no edge; its record stays"
            elif r["name"] in (YES_ID, NO_ID):
                r["v"], r["gone"] = "retired", RETIRE_REASON
            elif r["name"] == YES610_ID:                     # 2026-12-03 (Olu: retire the losing lanes)
                r["v"], r["gone"] = "retired", Y610.retired_reason(Y610.rows(Y610.load()))
        try:
            import nba_qlines as _Q
            _st = _Q.load()
            rows_ = rows_ + NI.rows(_st) + NI.fade_rows(_st)          # 2026-12-03: the fades of the retired over rules and their every-game controls
            # 2026-12-04: the every-game controls are rows too; the 2H over one is already the Production row once listed
            _prod = {r["name"] for r in prod_rows(live, now) if not r.get("paper_twin")}   # the 1H under keeps its paper twin as its own row
            rows_ = rows_ + NI.control_rows(_st, skip=_prod) + NI.cheap_rows(_st)        # + the two under-60c lanes (2026-12-04)
        except Exception:                                       # noqa: BLE001
            pass
        try:                                                    # 2026-12-04 (Olu: nothing hidden): the Spotter boards are Rules rows
            import nba_spotter_build as _SPB
            rows_ = rows_ + _SPB.rule_rows(now=now)
        except Exception:                                       # noqa: BLE001
            pass
        rows_ = production_rows(rows_, live, now)
    if moved_out is not None:
        # 2026-11-28 (Olu): the version 3, 75% and version 5 paper rows are comparisons with no edge: they go to the page's Retired block, records and details intact.
        cmp_ids = {YES3P_ID, NO75_ID, YES5_ID, NO5_ID, YES_ID, NO_ID}       # + the two Nov 8 rules, retired 2026-11-29
        # + every retired row (the losing over rules and YES 6-10, 2026-12-03): the Retired block, final records kept.
        moved = [r for r in rows_ if r["name"] in cmp_ids or r.get("gone")]
        keep = prod_rows(live, now) + [r for r in rows_ if r["name"] not in cmp_ids and not r.get("gone")]
        head = tiles([r for r in keep if r.get("v") != "retired"], d, st, live, v3, v4p)
        # 2026-12-04: the Retired rows in the Rules table's own columns and market order, open under the running rows (nba_pace_build).
        moved_out.append(__import__("nba_simple").retired_html(sp, d, moved, now))
        moved_out.append(len(moved))
        return head, SP.rules_html(sp, d, keep, now, []), rows_
    head = tiles(rows_, d, st, live, v3, v4p) + SP.filters_html(sp, rows_)
    return head, SP.rules_html(sp, d, rows_, now, []), rows_
