"""combo.html (2026-11-21, redesigned 2026-11-28): the combo lines on one scoreboard, so one glance says what makes money and what does not.

Top: one table, one row per line (the paper crypto No + S&P No combo, its two legs as singles, the hand picks and the hand picks by
market), profitable first, each with its settled count against the read point, won-lost, return after fees, the same legs as singles and the
site's verdict ladder. Below it: one closed section per line (day by day, each leg with its price and result, and why a day had no combo).
At the bottom: one closed Rules fold. Percentages only. No inline style or SVG; header-row tables, labelled for the phone cards by
sandbox_build.label_cells.
"""
import collections
import datetime as dt
import html as _h
import os

import combo_lane as CL
import daily_scoreboard as SB
import lane_names
import hand_picks as HP
import daily_track as D
import site_chrome as C
import sport_page as SP

KEY = "combo"
TITLE = "Edge Machine · Combo"
DESCRIPTION = ("What makes money and what does not across the combo lines: the paper crypto No with S&P No combo, its legs as singles, "
               "and the hand picks, with the site's verdict on each.")
SECTIONS = (("board", "Scoreboard"), ("lines", "Lines"), ("rules", "Rules"))
PREREG_DOC = "docs/prereg_combo_crypto_sp_2026-11-21.md"
TEXT = ("Crypto NO with S&P NO, one two-leg paper combo a trading day. Both legs are chosen at the minute the crypto NO lane logs its pick: "
        "the crypto pick, and the cheapest S&P 16:00 ET rung with a NO ask of 90c to 98c, a spread of 3c or less and 25 or more contracts at "
        "that minute. Priced at 0.994 x 1.03 x the product of the two NO asks, plus the taker fee. The idea came from 19 days to Nov 19 2026 on "
        "which the two legs were priced at different times (17 landed, +23.1%); at one moment only 8 or 9 of those days could be formed "
        "(+5% to +30%). None of that counts: the row starts at zero. Read at 30 settled combos against the same legs as singles.")
RULE = ("Keep only if the return is above zero and the break-even markup is above the paper markup on those 30. Retire at once if either "
        "lane's own singles go under zero.")
NOTE = ("A combo leg is bought at the ask, at one minute. A lane that rests a bid or sells to a target cannot be a leg, because the combo "
        "has no resting order and cannot be sold early.")
HAND_RULES = ("Hand picks are two-leg combos placed by hand in NBA 1Q totals, 1H totals and player PRA, kept while the rule behind them is worked out. "
              "Each is settled leg by leg from the market results; a combo lands only if every leg wins, and a void leg counts at its settled value. "
              "Its return is the settled value over the price paid plus the fee. A pick that returned more than it cost counts as won, even at part "
              "value. Context picks (a three-leg combo, singles) are listed and never counted. Prices are as placed.")
LADDER = ("The verdict is the site's ladder: Too early under 10 settled, Collecting n/30 from 10, then Working, No edge or Proven at 30 settled. "
          "The return is after fees; the same legs as singles is each leg bought alone at its ask, with the taker fee, over the same days and picks "
          "as the line itself (so the paper combo's singles cover only its own days, not the single lanes' full record).")
READ = CL.READ_AT


def esc(x):
    return _h.escape(str(x), quote=True)


def pct(v, sign=True):
    return "—" if v is None else f"{v * 100:+.1f}%".replace("-", "−") if sign else f"{v * 100:.1f}%"


def cents(v):
    return f"{v * 100:.0f}c"


def when(iso):
    t = D.instant(iso)
    return t.astimezone(D.ET).strftime("%H:%M ET") if t else "—"


def ret_html(v, early=False):
    """A return as signed text with a direction mark: never colour alone. Under the site's too-early count it is greyed, as every page does."""
    if v is None:
        return '<span class="mut">—</span>'
    shown = pct(v)
    mark = "▲" if v > 0 else "▼"
    if early:
        return f'<span class="mut">{mark} {shown}</span>'
    if shown.lstrip("+−").strip("%") in ("0.0",):
        return f'<span class="mut">{shown}</span>'
    return f'<span class="pos">▲ {shown}</span>' if v > 0 else f'<span class="neg">▼ {shown}</span>'


def stat_a(rois, n=None):
    """The grading dict sandbox_build.verdict() reads, from a list of returns."""
    k = len(rois)
    m = sum(rois) / k if k else 0.0
    return dict(n=k if n is None else n, z=HP.z_of(rois), roi_fee=m)


# ------------------------------------------------------------------ the lines
def combo_line(state):
    done = [r for r in state["days"] if r["status"] in ("won", "lost", "no_result")]
    rois = [r["roi"] for r in done]
    rec = CL.record(state)
    return dict(key="combo", name="Crypto No + S&P No paper combo", n=len(done), floor=READ, won=sum(r > 0 for r in rois), lost=sum(r <= 0 for r in rois),
                ret=rec["mean_roi"], singles=rec["single_both"], a=stat_a(rois))


def crypto_quotes():
    try:
        import sandbox_track as T
        return [q for q in (T.load().get("quotes") or []) if q.get("source") == CL.CRYPTO_LANE and q.get("bet") and q.get("status") in ("won", "lost")], T
    except Exception:                                           # noqa: BLE001
        return [], None


def crypto_line():
    qs, T = crypto_quotes()
    try:
        a = T.assess(T.load(), CL.CRYPTO_LANE)
        return dict(key="crypto", name="Crypto No single", n=a["n"], floor=READ, won=a["won"], lost=a["n"] - a["won"], ret=a["roi_fee"], singles=None,
                    a=dict(n=a["n"], z=a["z"], roi_fee=a["roi_fee"] or 0.0), unit="market-days", live=(live_of(CRYPTO_PAIR) if CRYPTO_PAIR in T.PAIR_OVERRIDES else None),   # back in the Sandbox 2026-12-03: paper only here, the live fills stay on the Production page as history
                    paper_from=lane_names.start("crypto_fav_band_below"))
    except Exception:                                           # noqa: BLE001
        return dict(key="crypto", name="Crypto No single", n=0, floor=READ, won=0, lost=0, ret=None, singles=None, a=dict(n=0, z=0.0, roi_fee=0.0))


CRYPTO_PAIR = "crypto_fav_band_below|crypto_fav"
SP_PAIR = "finance_spx_nc_no|finance_daily"


def live_of(pair):
    """The Production page's own live record for a pair (the same source as Daily Markets), or None when no live file is published."""
    import production_live as PL
    return SB.live_pair(pair, PL.load())


def sp_all_rows():
    try:
        import finance_nc as FN
        return [r for r in (FN.load().get("picks") or []) if r.get("status") in ("won", "lost", "settled")]
    except Exception:                                           # noqa: BLE001
        return []


def sp_rows():
    """The S&P lane's settled picks from the day it entered Production (daily_production.FIN_PROMOTED): the same window the Production page and Daily
    Markets print (11 market-days), so the lane reads one number everywhere. Its earlier picks (logged from Oct 21, 23 in all) are still listed in
    its day-by-day fold, marked as from before Production."""
    import daily_production as DP
    cut = DP.FIN_PROMOTED[:10]
    return [r for r in sp_all_rows() if str(r.get("logged", ""))[:10] >= cut]


def sp_line():
    rows = sp_rows()
    rois = [r.get("profit", 0) / 100 for r in rows]
    n = len(rows)
    return dict(key="sp", name="S&amp;P No single", n=n, floor=READ, won=sum(r["status"] == "won" for r in rows), lost=sum(r["status"] != "won" for r in rows),
                ret=(sum(rois) / n) if n else None, singles=None, a=stat_a(rois), unit="market-days", live=live_of(SP_PAIR),
                paper_from=lane_names.start("finance_spx_nc_no"))


def hand_lines(picks_state):
    counted = [p for p in picks_state["picks"] if HP.is_counted(p)]
    out = [dict(HP.line_stats(counted), key="hand", name="Hand picks · all counted", floor=READ)]
    groups = (("hand_1q", "Hand picks · 1Q totals", "1Q"), ("hand_1h", "Hand picks · 1H totals", "1H"), ("hand_pra", "Hand picks · player PRA", "PRA"))
    for key, name, mk in groups:
        ps = [p for p in counted if {HP.market_of(l) for l in p["legs"]} == {mk}]
        out.append(dict(HP.line_stats(ps), key=key, name=name, floor=READ, picks=ps))
    mixed = [p for p in counted if len({HP.market_of(l) for l in p["legs"]}) > 1]
    if mixed:
        out.append(dict(HP.line_stats(mixed), key="hand_mixed", name="Hand picks · mixed markets", floor=READ, picks=mixed))
    return out


def all_lines(state, picks_state):
    return [combo_line(state), crypto_line(), sp_line()] + hand_lines(picks_state)


def read_n(x):
    """The settled count a line is ranked and divided on: its LIVE count for a line in Production, else its paper count."""
    lv = x.get("live")
    return lv["n"] if lv is not None else x["n"]


def read_ret(x):
    lv = x.get("live")
    return (lv["roi"] if lv["n"] else None) if lv is not None else x["ret"]


def sort_lines(lines):
    """Ranked automatically on every build, best return first, ties to the larger settled count; a line with under 10 settled goes below the divider
    (also ranked). A line in Production ranks on its live record, the others on paper."""
    def k(x):
        r = read_ret(x)
        return (read_n(x) < SP.TOO_EARLY_N, r is None, -(r or 0), -read_n(x))
    return sorted(lines, key=k)


def verdict_html(x):
    import sandbox_build as B
    row = dict(v=B.verdict(x["a"]), a=x["a"])
    return SP.verdict_badge(row, x["floor"])


def unit_of(x, n=None):
    """'combo', 'pick' or 'market-day', singular when there is one (2026-11-29: never '1 picks')."""
    n = x["n"] if n is None else n
    word = x.get("unit") or ("combos" if x["key"] == "combo" else "picks")
    return word[:-1] if n == 1 and word.endswith("s") else word


def settled_cell(x):
    lv = x.get("live")
    if lv is not None:
        return (f'<td class="num"><span class="lp"><b>Live {lv["n"]} of {x["floor"]} {unit_of(x, lv["n"])}</b>'
                f'<small>Paper {x["n"]} {unit_of(x)}</small></span></td>')
    return (f'<td class="num">{x["n"]} of {x["floor"]} {unit_of(x)}</td>' if x["n"] < x["floor"]
            else f'<td class="num">{x["n"]} {unit_of(x)}, past the read point</td>')


def _day(iso):
    return lane_names.day(iso)


def _span(a, b):
    return _day(a) if a == b else f"{_day(a)}–{_day(b)}"


def record_cell(x):
    """Won–lost. A line in Production shows its LIVE record first and its paper record under it, each with its dates."""
    wl = f'{x["won"]}–{x["lost"]}' if x["n"] else "—"
    lv = x.get("live")
    if lv is None:
        return f'<td class="num">{wl}</td>'
    live = f'Live {lv["won"]}–{lv["lost"]}' if lv["n"] else "Live 0 settled"
    span = _span(lv["first"], lv["last"]) if lv["n"] and lv["first"] else (f'since {_day(lv["since"])}' if lv.get("since") else "")
    paper = f'since {_day(x["paper_from"])}' if x.get("paper_from") else ""
    return (f'<td class="num"><span class="lp"><b>{live}</b><small class="mut">{span}</small>'
            f'<small>Paper {wl}</small><small class="mut">{paper}</small></span></td>')


def return_cell(x):
    lv = x.get("live")
    early = read_n(x) < SP.TOO_EARLY_N
    if lv is None:
        return f'<td class="num">{ret_html(x["ret"], early)}</td>'
    live = ret_html(lv["roi"] if lv["n"] else None, lv["n"] < SP.TOO_EARLY_N)
    return f'<td class="num"><span class="lp"><b>Live {live}</b><small>Paper {ret_html(x["ret"], x["n"] < SP.TOO_EARLY_N)}</small></span></td>'


def _row(x):
    early = read_n(x) < SP.TOO_EARLY_N
    return (f'<tr><td><b>{x["name"] if x["key"] == "sp" else esc(x["name"])}</b></td>'
            f'{settled_cell(x)}{record_cell(x)}{return_cell(x)}'
            f'<td class="num">{ret_html(x["singles"], early)}</td><td>{verdict_html(x)}</td></tr>')


HEAD = ('<tr><th>Line</th><th>Settled, read at 30</th><th>Won–lost, live first</th><th>Return after fees</th>'
        '<th>The same legs as singles</th><th>Verdict</th></tr>')


def scoreboard(lines):
    order = sort_lines(lines)
    main = [x for x in order if read_n(x) >= SP.TOO_EARLY_N]
    early = [x for x in order if read_n(x) < SP.TOO_EARLY_N]
    table = f'<div class="tbl"><table>{HEAD}{"".join(_row(x) for x in main)}</table></div>' if main else ""
    fold_ = (f'<details class="fold" id="board-early"><summary>Too early (under {SP.TOO_EARLY_N} settled) · {len(early)}</summary>'
             f'<div class="tbl"><table>{HEAD}{"".join(_row(x) for x in early)}</table></div></details>') if early else ""
    return ('<section id="board"><h1>Combo</h1>'
            '<p class="lede">Ranked on every build, best return first. A line in Production ranks on its live record, the rest on paper. '
            'Lines with under 10 settled are folded below.</p>'
            f'{table}{fold_}<p class="sm mut">{esc(LADDER)}</p></section>')


# ------------------------------------------------------------------ one section per line
def fold(fid, name, x, inner):
    """A closed section: the line's name, then its count and return in the summary."""
    tail = f' <span class="sm mut">· {x["n"]} {unit_of(x)} · {pct(x["ret"])}</span>' if x else ""
    return f'<details class="sec" id="{esc(fid)}"><summary><h2>{name}</h2>{tail}</summary>{inner}</details>'


def table(head, rows):
    h = "".join(f"<th>{c}</th>" for c in head)
    return f'<div class="tbl"><table><tr>{h}</tr>{"".join(rows)}</table></div>'


def res_word(v):
    return "open" if v is None else "won" if v == 1 else "lost" if v == 0 else f"part value {v:.2f}"


def combo_fold(state, now, x):
    today = now.astimezone(D.ET).date().isoformat()
    r0 = next((r for r in state["days"] if r["day"] == today), None)
    if r0 is None:
        head = ("<p class=\"sm\">No combo yet today. Both legs are read in one minute, about 13:35 ET on a weekday, right after the crypto No lane logs its pick.</p>"
                if now.astimezone(D.ET).weekday() < 5 else "<p class=\"sm\">No combo at weekends: the S&amp;P does not trade.</p>")
    elif r0["status"] == "no_combo":
        head = f'<p class="sm"><b>Today: no combo.</b> {esc(r0["reason"])}.</p>'
    else:
        head = (f'<p class="sm"><b>Today:</b> {esc(r0["crypto"].get("label") or r0["crypto"]["ticker"])} No at {cents(r0["crypto"]["ask"])} with S&amp;P '
                f'{esc(r0["sp"].get("title") or r0["sp"]["ticker"])} at {cents(r0["sp"]["ask"])}, read at {esc(when(r0["read_at"]))}. Combo price '
                f'{cents(r0["price"])} plus the fee, {cents(r0["cost"])} in all; status {esc(r0["status"])}.</p>')
    rows = []
    for r in sorted((r for r in state["days"] if r["status"] != "no_combo"), key=lambda r: r["day"], reverse=True):
        c, s = r["crypto"], r["sp"]
        legs = (f'{esc(c.get("label") or c["ticker"])} · No at {cents(c["ask"])} · {res_word(r.get("value_crypto"))}<br>'
                f'S&amp;P {esc(s.get("title") or s["ticker"])} · No at {cents(s["ask"])} · {res_word(r.get("value_sp"))}')
        res = "Open" if r["status"] == "open" else {"won": "Landed", "lost": "Missed"}.get(r["status"], "Part value")
        rows.append(f'<tr><td>{esc(r["day"])}</td><td>{legs}</td><td class="num">{cents(r["cost"])}</td><td>{res}</td>'
                    f'<td class="num">{ret_html(r.get("roi"))}</td><td class="num">{ret_html(_single_pair(r))}</td></tr>')
    body = table(["Day", "Legs, price and result", "Cost", "Result", "Return", "Same legs as singles"], rows) if rows else "<p class=\"sm\">No combo days yet.</p>"
    return fold("combo_line", esc(x["name"]), x, head + body + no_combo_note(state))


def _single_pair(r):
    a, b = r.get("roi_crypto"), r.get("roi_sp")
    return None if a is None or b is None else (a + b) / 2


def no_combo_note(state):
    """Why a day had no combo, once per reason."""
    by = collections.OrderedDict()
    for r in sorted((r for r in state["days"] if r["status"] == "no_combo"), key=lambda r: r["day"]):
        by.setdefault(r["reason"], []).append(r["day"][5:])
    if not by:
        return ""
    lines = "".join(f'<li>{esc(", ".join(days))}: {esc(why)}</li>' for why, days in by.items())
    return f'<p class="sm mut">Days with no combo ({sum(len(v) for v in by.values())}):</p><ul class="sm">{lines}</ul>'


def crypto_fold(x):
    qs, T = crypto_quotes()
    days = collections.defaultdict(list)
    for q in qs:
        days[q.get("date") or str(q.get("logged", ""))[:10]].append(q)
    rows = []
    for day in sorted(days, reverse=True):
        es = days[day]
        legs = "<br>".join(f'{esc(q.get("label") or q["market_id"])} · No at {cents(q["price"])} · {q["status"]}' for q in es)
        rets = [q["pnl"] / T.STAKE for q in es]
        w = sum(q["status"] == "won" for q in es)
        rows.append(f'<tr><td>{esc(day)}</td><td>{legs}</td><td class="num">{w}–{len(es) - w}</td><td class="num">{ret_html(sum(rets) / len(rets))}</td></tr>')
    body = table(["Day", "Legs, price and result", "Won–lost", "Return"], rows) if rows else "<p class=\"sm\">Nothing settled yet.</p>"
    note = (f'<p class="sm">The lane buys the No on crypto price ladders at 70c to 80c. The scoreboard counts market-days (one result per coin per day, {x["n"]} so far); '
            f'this table lists the {len(qs)} picks behind them, so its won\u2013lost counts picks.</p>')
    return fold("crypto_line", esc(x["name"]), x, note + body)


def sp_fold(x):
    rows = []
    import daily_production as DP
    for r in sorted(sp_all_rows(), key=lambda r: str(r.get("logged")), reverse=True):
        before = " · before Production" if str(r.get("logged", ""))[:10] < DP.FIN_PROMOTED[:10] else ""
        rows.append(f'<tr><td>{esc(str(r.get("logged", ""))[:10])}</td><td>{esc(r.get("title") or r["id"])} · No at {cents(r["price"])} · {esc(r["status"])}{before}</td>'
                    f'<td class="num">{ret_html(r.get("profit", 0) / 100)}</td></tr>')
    body = table(["Day", "Leg, price and result", "Return"], rows) if rows else "<p class=\"sm\">Nothing settled yet.</p>"
    return fold("sp_line", x["name"], x, '<p class="sm">One S&amp;P 500 No rung a day, 90c to 98c. The scoreboard counts from the day the lane entered Production (Nov 8), the same window as the Production and Daily Markets pages; the picks before it are marked.</p>' + body)


def _stamp(p):
    t = D.instant(str(p.get("placed_at") or "")) if "T" in str(p.get("placed_at") or "") else D.instant(str(p.get("placed_at") or "") + "T00:00:00Z")
    return t.timestamp() if t else 0.0


def picks_table(picks):
    rows = []
    for p in sorted(picks, key=lambda p: (not HP.is_counted(p), -_stamp(p))):
        legs = "<br>".join(
            f'{esc(l.get("label") or l["ticker"])} · {esc(str(l.get("side", "")).capitalize())}{(" at " + cents(l["ask"])) if l.get("ask") is not None else ""} · {res_word(l.get("value"))}'
            for l in p.get("legs") or [])
        res = {"won": "Landed", "lost": "Missed", "no_result": "Part value"}.get(p.get("result"), "Open")
        mult = f'{p["payout_multiple"]:.2f}x' if p.get("payout_multiple") is not None else "—"
        flag = "" if HP.is_counted(p) else " · context, not counted"
        rows.append(f'<tr><td>{esc(str(p.get("placed_at", ""))[:10])}</td><td>{legs}</td><td class="num">{mult}</td><td>{res}{flag}</td>'
                    f'<td class="num">{ret_html(HP.pick_return(p))}</td></tr>')
    return table(["Placed", "Legs, price and result", "Pays", "Result", "Return"], rows) if rows else "<p class=\"sm\">No hand picks logged yet.</p>"


def hand_folds(picks_state, lines):
    by_key = {x["key"]: x for x in lines}
    counted = [p for p in picks_state["picks"] if HP.is_counted(p)]
    context = [p for p in picks_state["picks"] if not HP.is_counted(p)]
    x = by_key["hand"]
    inner = ('<p class="sm">Every counted two-leg combo, then the context picks (not counted). A leg with no price shown had its price '
             'not recorded at the time.</p>'
             + picks_table(counted + context))
    out = [fold("hand_line", esc(x["name"]), x, inner)]
    for key in ("hand_1q", "hand_1h", "hand_pra", "hand_mixed"):
        y = by_key.get(key)
        if y is None:
            continue
        out.append(fold(key + "_line", esc(y["name"]), y, '<p class="sm">Counted combos whose legs are all in this market.</p>' + picks_table(y.get("picks") or [])
                        if key != "hand_mixed" else '<p class="sm">Counted combos with legs in two markets.</p>' + picks_table(y.get("picks") or [])))
    return out


def rules_fold():
    inner = (f'<h3>Verdict</h3><p class="sm">{esc(LADDER)}</p>'
             f'<h3>Paper combo: pre-registration</h3><p class="sm">{esc(TEXT)}</p><p class="sm">{esc(RULE)}</p><p class="sm">{esc(NOTE)}</p>'
             f'<p class="sm mut">Written before the first entry, in {esc(PREREG_DOC)} in the repository.</p>'
             f'<h3>Hand picks</h3><p class="sm">{esc(HAND_RULES)}</p>')
    return fold("rules", "Rules", None, inner)


def build(state=None, now=None, picks_state=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    state = state if state is not None else CL.load()
    picks_state = picks_state if picks_state is not None else HP.load()
    lines = all_lines(state, picks_state)
    by = {x["key"]: x for x in lines}
    order = sort_lines(lines)
    folds = {"combo": combo_fold(state, now, by["combo"]), "crypto": crypto_fold(by["crypto"]), "sp": sp_fold(by["sp"])}
    hand = hand_folds(picks_state, lines)
    for f in hand:
        folds[f.split('id="', 1)[1].split("_line", 1)[0]] = f
    sections = "".join(folds[x["key"]] for x in order if x["key"] in folds)
    body = scoreboard(lines) + f'<section id="lines"><h2 class="grp">Each line, day by day</h2>{sections}</section>' + f'<section>{rules_fold()}</section>'
    html = C.document(TITLE, DESCRIPTION, KEY, SECTIONS, C.stamp(now), body, script_src="./site.js", scripts=("./tables.js",))
    import sandbox_build
    return sandbox_build.label_cells(html)


def main():
    out = os.path.join(D.ROOT, "public_site", "combo.html")
    with open(out, "w") as f:
        f.write(build())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
