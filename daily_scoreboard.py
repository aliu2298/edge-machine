"""The Daily Markets scoreboard (2026-11-28): every lane of the tab in ONE table, retired lanes in ONE closed block.

LAYOUT ONLY. Each rule row is the one its own builder wrote (crypto_build, commodities_build, daily_build, swing15_build,
climate_lanes_build): this module lifts the rows out of their sections, puts them in one list grouped In Production ->
Sandbox being read -> Too early, and gives every row the same summary cells: section, lane, stage, record, return after fees,
v control, settled / read point, verdict. A row still expands in place to its own detail (rule, entries, controls). Every
retired row, with its dated reason, goes to one closed Retired block at the bottom. Nothing is recomputed: a number on a row
is the number its builder printed.
"""
import html as _h
import re

ROW = re.compile(r'<details class="sp-rule[^"]*"')
WHY = re.compile(r'\s*<p class="sm mut sp-retired-why" data-source="([^"]*)"')
HEAD_ONLY_LIST = re.compile(
    r'<div class="sp-rules-list[^"]*"[^>]*>\s*<div class="sp-line sp-head-line"[^>]*>(?:(?!</div>).)*</div>\s*</div>', re.S)
COLS = ("Section", "Stage", "Record", "Return after fees", "v control", "Settled / read at", "Verdict")


def esc(x):
    return _h.escape(str(x))


def _text(x):
    return re.sub(r"\s+", " ", _h.unescape(re.sub(r"<[^>]+>", "", x))).strip()


def _close(html, start, tag):
    depth = 0
    for m in re.finditer(rf"<(/?){tag}\b[^>]*>", html[start:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return start + m.end()
    return len(html)


def _attr(head, name):
    m = re.search(rf'\b{name}="([^"]*)"', head)
    return m.group(1) if m else ""


def lift(html):
    """(html without its rule rows, [row dicts]). A retired row takes its why-paragraph with it."""
    rows, out, i = [], [], 0
    while True:
        m = ROW.search(html, i)
        if not m:
            out.append(html[i:])
            break
        out.append(html[i:m.start()])
        end = _close(html, m.start(), "details")
        block = html[m.start():end]
        why = ""
        w = WHY.match(html, end)
        if w:
            e = html.index("</p>", w.start()) + 4
            why, end = html[w.start():e].strip(), e
        rows.append(parse(block, why))
        i = end
    return "".join(out), rows


NUM = re.compile(r"([+−-]?\d+(?:\.\d+)?)\s*%")
WL = re.compile(r"(\d+)–(\d+)")
EARLY_N = 10                      # under this many settled a lane is "Too early" (the divider inside each stage)
# Retired baselines that pool every market: their record is a hit rate over windows, never a W–L that reads like bets (2026-11-29).
POOLED = ("swing15_s2", "swing15_s3")
# Two read points on one lane: the registered paper rule reads once at 40 settled bets (sw15c2.LEVELS, docs/prereg_sw15_c2); the live trial's own
# gate is 30 live fills (review at 10). Said once per side (2026-12-03), never one number for both.
READ_POINTS = {"sw15c2_10": dict(live=30, paper=40)}


def _pct(x):
    return None if x is None else float(x.replace("−", "-"))


def parse(block, why=""):
    import lane_names
    head = block[:block.index(">") + 1]
    summ = re.search(r"<summary.*?</summary>", block, re.S).group(0)
    cells = {k: v for k, v in re.findall(r'data-l="([^"]+)">(.*?)</span>(?=<span class="sp-cell|</summary>)', summ, re.S)}
    name = re.search(r'<b class="sp-name"[^>]*>(.*?)</b>', summ, re.S)
    badges = [_text(b) for b in re.findall(r'<span class="badge[^"]*"[^>]*>(.*?)</span>', summ, re.S)]
    verdict = cells.get("Verdict") or cells.get("Status") or ""
    vtext = _text(verdict)
    retired = "Retired" in badges or vtext.lower().startswith("retired") or 'data-verdict="retired"' in verdict
    stage = _attr(head, "data-stage")
    prod = stage.startswith("production") or "Production" in badges or vtext.startswith("Production")
    source = _attr(head, "data-source")
    body = block[block.index("</summary>") + len("</summary>"):]
    rec = _text(cells.get("Record", "—"))
    roi_cell = cells.get("Return after fees") or cells.get("ROI after fees") or "—"
    m = WL.search(rec)
    won, lost = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    ev = _text(cells.get("Evidence", "—"))
    em = re.search(r"(\d+)\s*/\s*(\d+)(.*)", ev)
    return dict(
        id=_attr(head, "id"), source=source, sport=_attr(head, "data-sport"),
        name=lane_names.display(source) or _text(name.group(1)) if name else "",
        badges=badges, retired=retired, prod=prod, verdict=verdict, vtext=vtext,
        record=cells.get("Record", "—"), rec_text=rec, won=won, lost=lost, n=won + lost, weeks="wks" in rec,
        roi=_pct((NUM.search(_text(roi_cell)) or [None, None])[1]), roi_html=roi_cell,
        control=cells.get("vs control", ""), evidence=cells.get("Evidence", "—"),
        read_at=int(em.group(2)) if em else None, unit=(em.group(3).strip() if em else ""),
        controls_note=_text(cells.get("vs control", "")), body=body, why=why, tone=("is-early" if "is-early" in head else ""))


def drop_empty(html, group):
    """The sections the lifted rows leave empty: the group's Rules and Retired sections and the rules filter chips."""
    for sec in (f"{group}-rules", f"{group}-retired"):
        a = html.find(f'<section id="{sec}"')
        if a >= 0:
            html = html[:a] + html[_close(html, a, "section"):].lstrip()
    html = re.sub(r'<div class="sp-filters"[^>]*>.*?</div>\s*(?=<)', "", html, count=1, flags=re.S)
    return html


def drop_lists(html):
    return HEAD_ONLY_LIST.sub("", html)


def classify(row):
    return "retired" if row["retired"] else "production" if row["prod"] else "sandbox"


STAGE_WORD = {"production": "Production", "sandbox": "Sandbox", "retired": "Retired"}


# ---------------------------------------------------------------------------------------------------- live and paper
def live_pair(key, blob):
    """The Production page's own LIVE record for one pair key (production_overview.lane_live: every order the follower placed, from its first
    one), with the first and last settled day and the day the pair began. None when no live file is published."""
    import production_live as PL
    import production_overview as PO
    if blob is None:
        return None
    t = PO.lane_live(key, blob)
    pair = (blob.get("pairs") or {}).get(key) or {}
    rows = PO.lane_rows(key, blob) if key in PO.FRESH else (pair.get("orders") or [])      # a fresh record (a stake raise, a relaunch) spans only its own orders
    days = sorted(str(o.get("ko") or "")[:10] for o in rows if o.get("st") in PL.SETTLED and o.get("ko"))
    since = str(PO.FRESH[key])[:10] if key in PO.FRESH else str(pair.get("entered") or "")[:10] or None
    return dict(won=t["won"], lost=t["lost"], n=t["n"], roi=t["roi"], num=t["num"], den=t["den"], flat=t["flat"], first=days[0] if days else None,
                last=days[-1] if days else None, since=since)


def live_of(row, blob):
    """A Production row's live record (live_pair), None for a row that is not in Production."""
    import lane_names
    if not row["prod"]:
        return None
    own = lane_names.OWN_LIVE.get(row["source"])
    if own == "sp_sweep":                                       # the S&P 500 opening sweep: its executor's own live rows (production_live)
        import production_live as PL
        import production_overview as PO
        rows = PL.sp_sweep_rows()
        t = PO.tally(rows, True)
        days = sorted(str(o.get("ko") or "")[:10] for o in rows if o.get("st") != "open" and o.get("ko"))
        return dict(won=t["won"], lost=t["lost"], n=t["n"], roi=t["roi"], num=t["num"], den=t["den"], flat=t["flat"],
                    first=days[0] if days else None, last=days[-1] if days else None, since=PL.SP_SWEEP_FROM)
    return live_pair(lane_names.PAIRS.get(row["source"]) or f'{row["source"]}|{row["sport"]}', blob)


_PAPER = {}


def paper_of(row):
    """A Production row's paper record the way the Production page counts it (its Sandbox record for the pair: the tradeable-venue window), so
    the two pages never print two paper records for one lane (Crypto favourite band, No 70–80: 32–9 there, one bet fewer in the section's own
    builder). A lane with no staged pair keeps its row's own paper record, which the Production page prints the same."""
    if not row["prod"] or row["retired"]:
        return row
    key = f'{row["source"]}|{row["sport"]}'
    if "pairs" not in _PAPER:
        try:
            import sandbox_track as T
            _PAPER.update(raw=T.load(), pairs=(T.load_stages() or {}).get("pairs") or {}, T=T)
        except Exception:                                       # noqa: BLE001
            _PAPER.update(raw=None, pairs={}, T=None)
    pair = _PAPER["pairs"].get(key)
    if not pair or _PAPER["T"] is None or row.get("_paper_done"):
        return row
    T = _PAPER["T"]
    w = T.assess(_PAPER["raw"], row["source"], row["sport"], since=T.record_since(pair), venues=T.TRADEABLE_VENUES)
    if not w.get("n"):
        return row
    won, lost = int(w["won"]), int(w["n"]) - int(w["won"])
    roi = None if w.get("roi_fee") is None else w["roi_fee"] * 100
    klass = "" if roi is None else "pos" if roi > 0 else "neg" if roi < 0 else ""
    return dict(row, won=won, lost=lost, n=won + lost, rec_text=f"{won}–{lost}", roi=roi, _paper_done=True,
                roi_html=f'<span class="{klass}">{_fmt_roi(roi)}</span>')


def pool(rows):
    """The section's running rules added up: paper W–L summed (market-days, events or bets as each row counts them), the return weighted by
    settled count; a section whose only settled rule is weekly counts its weeks. None when nothing has settled."""
    day = dict(won=0, lost=0, rows=0, num=0.0, den=0)
    wk = dict(won=0, lost=0, rows=0, num=0.0, den=0)
    import finance_no_bands as FB
    for r in rows:
        r = paper_of(r)
        if r["retired"] or not r["n"] or r["source"] in FB.LANES:      # the four S&P No paper lanes share days with the live rule: not pooled into the tile
            continue
        t = wk if r["weeks"] else day
        t["won"] += r["won"]
        t["lost"] += r["lost"]
        t["rows"] += 1
        if r["roi"] is not None:
            t["num"] += r["n"] * r["roi"]
            t["den"] += r["n"]
    t, unit = (day, "") if day["won"] + day["lost"] else (wk, " wks")
    if not t["won"] + t["lost"]:
        return None
    return dict(won=t["won"], lost=t["lost"], wl=f'{t["won"]}–{t["lost"]}{unit}', rules=str(t["rows"]),
                roi=(f'{t["num"] / t["den"]:+.1f}%'.replace("-", "−") if t["den"] else None))


def _day(iso):
    import lane_names
    return lane_names.day(iso)


def _span(a, b):
    return _day(a) if a == b else f"{_day(a)}–{_day(b)}"


def _fmt_roi(x):
    return "—" if x is None else f'{x:+.1f}%'.replace("-", "−")


def read_n(row, live):
    """The settled count a lane is ranked and divided on: live for a Production lane, paper for a Sandbox one."""
    return live["n"] if live is not None else row["n"]


def read_roi(row, live):
    """Percent points: live (x100) for a Production lane, the row's own printed figure for paper."""
    if live is not None:
        return None if live["roi"] is None else live["roi"] * 100
    return row["roi"]


def verdict_of(row, live):
    """One plain verdict (2026-11-29): Retired · Too early (under 10 settled) · Working (return above zero) · Not working."""
    if row["retired"]:
        return "Retired", "x"
    n, roi = read_n(row, live), read_roi(row, live)
    if n < EARLY_N:
        return "Too early", "n"
    if roi is None or roi <= 0:
        return "Not working", "w"
    c = NUM.search(row["controls_note"] or "")
    if live is None and c and roi <= _pct(c.group(1)):        # 'v control' is the control's own return: a lane at or behind it has shown no edge
        return "Behind its control", "w"
    return "Working", "y"


def verdict_html(row, live):
    word, klass = verdict_of(row, live)
    return f'<span class="sig {klass}" data-verdict="{word.lower().replace(" ", "-")}">{word}</span>'


def _rec_cells(row, live):
    """(record cell, return cell, settled/read cell). A Production lane shows its LIVE record first and its paper record under it, each with its
    dates; a Sandbox lane its paper record and the date it started. A pooled baseline shows a hit rate over windows, never a W–L."""
    import lane_names
    start = lane_names.start(row["source"])
    paper_span = (f"{_day(start)}–retired" if row["retired"] else f"since {_day(start)}") if start else ""
    unit = " wks" if row["weeks"] else ""
    if row["source"] in POOLED:
        hit = row["won"] / row["n"] * 100 if row["n"] else 0
        mk = re.search(r"with windows (\d+)", row["body"])
        rec = (f'<span class="lp"><b>Pooled · {hit:.0f}% hit</b><small class="mut">{row["n"]:,} windows · '
               f'{esc(mk.group(1) if mk else "all markets")}</small></span>')
        roi = f'<span class="lp"><b>{row["roi_html"]}</b><small class="mut">pooled</small></span>'
        return rec, roi, f'{row["n"]:,} windows'
    read = f'/{row["read_at"]}{(" " + row["unit"]) if row["unit"] else ""}' if row["read_at"] else ""
    rp = READ_POINTS.get(row["source"])
    read_live, read_paper = (f'/{rp["live"]}', f'/{rp["paper"]}') if rp else (read, read)
    if live is not None:
        if live["n"]:
            lrec = f'Live {live["won"]}–{live["lost"]}{unit}'
            lspan = _span(live["first"], live["last"]) if live["first"] else ""
        else:
            lrec = "Live 0 settled"
            lspan = f'since {_day(live["since"])}' if live["since"] else ""
        rec = (f'<span class="lp"><b>{lrec}</b><small class="mut">{esc(lspan)}</small>'
               f'<small>Paper {esc(row["rec_text"])}</small><small class="mut">{esc(paper_span)}</small></span>')
        lroi = _fmt_roi(None if live["roi"] is None else live["roi"] * 100) if live["n"] else "—"
        roi = (f'<span class="lp"><b>Live {lroi}</b><small>Paper {row["roi_html"]}</small></span>')
        settled = (f'<span class="lp"><b>Live {live["n"]}{read_live}</b><small class="mut">Paper {row["n"]}{read_paper}</small></span>')
        return rec, roi, settled
    rec = f'<span class="lp"><b>Paper {esc(row["rec_text"])}</b><small class="mut">{esc(paper_span)}</small></span>'
    c = NUM.search(row["controls_note"] or "")
    if c and row["roi"] is not None and row["roi"] <= _pct(c.group(1)):
        # behind its own control: never green (2026-11-29); the gap is spelled out
        return rec, (f'<span class="lp"><b><span class="mut">{_fmt_roi(row["roi"])}</span></b>'
                     f'<small class="mut">behind control {_fmt_roi(_pct(c.group(1)))}</small></span>'), f'{row["n"]}{read}'
    return rec, row["roi_html"], f'{row["n"]}{read}'


def _raised_key(r):
    """The pair key when this row's lane started a fresh live record at a stake raise (production_overview.RAISED_FRESH), else None."""
    import lane_names
    import production_overview as PO
    key = lane_names.PAIRS.get(r["source"]) or f'{r["source"]}|{r["sport"]}'
    return key if r["prod"] and key in PO.RAISED_FRESH else None


def _raised_history(r):
    """Under a raised-stake lane: each earlier period of its live record, dated and with its own record, kept as history (the live record above starts again at
    the latest raise). A lane raised twice shows two. No amount."""
    import production_live as PL
    import production_overview as PO
    key = _raised_key(r)
    runs = PO.lane_runs(key, PL.load()) if key else []
    if not runs:
        return ""
    bits = []
    for name, rec, first, last, _lo, _hi in runs:
        roi = f', {_fmt_roi(rec["roi"] * 100)}' if rec.get("roi") is not None else ""
        bits.append(f'{esc(name.capitalize())} ({esc(PO._day(first))} – {esc(PO._day(last))}): {rec["won"]}–{rec["lost"]}{roi} live')
    import raised_stakes as RS
    return (f'<p class="sm mut sp-raised-history"><b>{esc(RS.label(key) or "Raised stake")} from {esc(PO._day(PO.FRESH[key]))}.</b> The live record starts again there. '
            f'Earlier, kept as history: {"; ".join(bits)}.</p>')


def _summary(r, section, live):
    rec, roi, settled = _rec_cells(r, live)
    import raised_stakes as RS
    rk = _raised_key(r)
    badge = (f'<span class="badge stage raised" title="The live follower trades this rule at a raised stake">{esc(RS.label(rk) or "Raised stake")}</span>' if rk else "")
    ctrl = r["control"] or '<span class="mut">—</span>'
    return (f'<summary class="sp-line is-board"><span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span>'
            f'<b class="sp-name" title="{esc(r["name"])}">{esc(r["name"])}</b>{badge}<span class="sr-only"> · Rule details</span></span>'
            f'<span class="sp-cell sp-c-market" data-l="Section">{esc(section)}</span>'
            f'<span class="sp-cell sp-c-stage" data-l="Stage">{esc(STAGE_WORD[classify(r)])}</span>'
            f'<span class="sp-cell num" data-l="Record">{rec}</span>'
            f'<span class="sp-cell num" data-l="Return after fees">{roi}</span>'
            f'<span class="sp-cell num" data-l="v control">{ctrl}</span>'
            f'<span class="sp-cell num" data-l="Settled / read at">{settled}</span>'
            f'<span class="sp-cell sp-c-verdict" data-l="Verdict">{verdict_html(r, live)}</span></summary>')


def row_html(r, section, live=None):
    attrs = f' id="{esc(r["id"])}"' if r["id"] else ""
    cls = "sp-rule" + (" is-early" if r["tone"] else "")
    frozen = ""
    if "Frozen" in r["badges"]:
        frozen = '<p class="sm mut">Frozen: the rule was fixed the day it was registered and has not changed.</p>'
    body = r["body"].replace('<div class="sp-details-body">', f'<div class="sp-details-body">{frozen}', 1) if frozen else r["body"]
    hist = _raised_history(r)
    if hist:
        body = body.replace('<div class="sp-details-body">', f'<div class="sp-details-body">{hist}', 1)
    return (f'<details class="{cls}"{attrs} data-source="{esc(r["source"])}" data-stage="{esc(classify(r))}">'
            f'{_summary(r, section, live)}{body}{r["why"]}')


def head_line():
    nums = ("Record · live first", "Return after fees", "v control", "Settled / read at")
    cells = ['<span class="sp-cell sp-c-name">Lane</span>'] + [
        f'<span class="sp-cell{" num" if c in nums else ""}">{esc(c)}</span>' for c in ("Section", "Stage") + nums + ("Verdict",)]
    return f'<div class="sp-line sp-head-line is-board" aria-hidden="true">{"".join(cells)}</div>'


def ranked(items):
    """[(row, section, live)] best return first; ties go to the larger settled count (2026-11-29). A lane with no return yet sorts last."""
    return sorted(items, key=lambda x: (read_roi(x[0], x[2]) is None, -(read_roi(x[0], x[2]) or 0), -read_n(x[0], x[2])))


def _stage_list(items, tag):
    """One stage: its lanes ranked, then a "Too early (under 10 settled)" divider and the lanes under it, ranked."""
    main = ranked([x for x in items if read_n(x[0], x[2]) >= EARLY_N])
    early = ranked([x for x in items if read_n(x[0], x[2]) < EARLY_N])
    body = "".join(row_html(*x) for x in main)
    if early:
        body += (f'<p class="db-divider sm mut" data-divider="early">Too early (under {EARLY_N} settled) · {len(early)}</p>'
                 + "".join(row_html(*x) for x in early))
    return f'<div class="sp-rules-list" data-list="{tag}">{head_line()}{body}</div>'


def scoreboard(rows, blob=None):
    """rows: [(row dict, section label)] for every running lane. Two stages, Production first; inside each, ranked best return first with a
    Too early divider. A Production lane ranks on its LIVE record (production_overview.lane_live), a Sandbox lane on paper."""
    items = [(paper_of(r), sec, live_of(r, blob)) for r, sec in rows]
    out = []
    for key, title in (("production", "In Production"), ("sandbox", "Sandbox")):
        rs = [x for x in items if classify(x[0]) == key]
        if rs:
            out.append(f'<h3 class="db-group">{esc(title)} <span class="sm mut">· {len(rs)}'
                       f'{" · ranked on the live record" if key == "production" else " · ranked on paper"}</span></h3>'
                       f'{_stage_list(rs, key)}')
    n = len(items)
    return (f'<section id="scoreboard" class="sp-section"><div class="sp-section-head"><h2>Scoreboard</h2>'
            f'<span class="sm mut">{n} running lane{"s" if n != 1 else ""}</span></div>'
            f'<p class="sm mut">Live = what was really bought. Paper = the record kept for every rule. Each with its dates.</p>'
            f'{"".join(out)}</section>')


def retired_block(rows, extra=""):
    """One closed block: every retired lane, its final record and its dated reason."""
    if not rows:
        return ""
    items = sorted(rows, key=lambda x: (x[1], x[0]["name"]))
    body = "".join(row_html(r, sec, None) for r, sec in items)
    return (f'<section id="retired" class="sp-section"><details class="fold sp-retired"><summary><h3>Retired</h3>'
            f'<span class="sm mut">· {len(rows)} lane{"s" if len(rows) != 1 else ""} · final records · no new entries</span></summary>'
            f'<div class="sp-rules-list" data-list="retired">{head_line()}{body}</div>{extra}</details></section>')
