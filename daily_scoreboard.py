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


def parse(block, why=""):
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
    body = block[block.index("</summary>") + len("</summary>"):]
    return dict(
        id=_attr(head, "id"), source=_attr(head, "data-source"), name=_text(name.group(1)) if name else "",
        name_html=name.group(1) if name else "", badges=badges, retired=retired, prod=prod,
        early=vtext.lower().startswith("too early") or "is-early" in head, verdict=verdict, vtext=vtext,
        record=cells.get("Record", "—"), roi=cells.get("Return after fees") or cells.get("ROI after fees") or "—",
        control=cells.get("vs control", ""), evidence=cells.get("Evidence", "—"),
        body=body, why=why, tone=("is-early" if "is-early" in head else ""))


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
    if row["retired"]:
        return "retired"
    if row["prod"]:
        return "production"
    return "early" if row["early"] else "sandbox"


STAGE_WORD = {"production": "Production", "sandbox": "Sandbox", "early": "Sandbox", "retired": "Retired"}


def _summary(r, section):
    stage = STAGE_WORD[classify(r)]
    badges = "".join(f'<span class="badge stage">{esc(b)}</span> ' for b in r["badges"] if b not in ("Production", "Retired"))
    ctrl = r["control"] or '<span class="mut">—</span>'
    return (f'<summary class="sp-line is-board"><span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span>'
            f'<b class="sp-name" title="{esc(r["name"])}">{r["name_html"]}</b>{badges}<span class="sr-only"> · Rule details</span></span>'
            f'<span class="sp-cell sp-c-market" data-l="Section">{esc(section)}</span>'
            f'<span class="sp-cell sp-c-stage" data-l="Stage">{esc(stage)}</span>'
            f'<span class="sp-cell num" data-l="Record">{r["record"]}</span>'
            f'<span class="sp-cell num" data-l="Return after fees">{r["roi"]}</span>'
            f'<span class="sp-cell num" data-l="v control">{ctrl}</span>'
            f'<span class="sp-cell num" data-l="Settled / read at">{r["evidence"]}</span>'
            f'<span class="sp-cell sp-c-verdict" data-l="Verdict">{r["verdict"]}</span></summary>')


def row_html(r, section):
    attrs = f' id="{esc(r["id"])}"' if r["id"] else ""
    cls = "sp-rule" + (" is-early" if r["tone"] else "")
    why = r["why"]
    return (f'<details class="{cls}"{attrs} data-source="{esc(r["source"])}" data-stage="{esc(classify(r))}">'
            f'{_summary(r, section)}{r["body"]}{why}')


def head_line():
    cells = ['<span class="sp-cell sp-c-name">Lane</span>'] + [
        f'<span class="sp-cell{" num" if c in ("Record", "Return after fees", "v control", "Settled / read at") else ""}">{esc(c)}</span>' for c in COLS]
    return f'<div class="sp-line sp-head-line is-board" aria-hidden="true">{"".join(cells)}</div>'


def _list(rows, tag="sandbox"):
    return (f'<div class="sp-rules-list" data-list="{tag}">{head_line()}'
            + "".join(row_html(r, sec) for r, sec in rows) + "</div>")


def scoreboard(rows):
    """rows: [(row dict, section label)] for every running lane. Three groups, each its own list; an empty group is left out."""
    groups = (("production", "In Production"), ("sandbox", "Sandbox being read"), ("early", "Too early"))
    out = []
    for key, title in groups:
        rs = [x for x in rows if classify(x[0]) == key]
        if not rs:
            continue
        out.append(f'<h3 class="db-group">{esc(title)} <span class="sm mut">· {len(rs)}</span></h3>{_list(rs, key)}')
    n = sum(1 for x in rows)
    return (f'<section id="scoreboard" class="sp-section"><div class="sp-section-head"><h2>Scoreboard</h2>'
            f'<span class="sm mut">{n} running lane{"s" if n != 1 else ""} · paper unless it says Production</span></div>'
            f'{"".join(out)}</section>')


def retired_block(rows):
    """One closed block: every retired lane, its final record and its dated reason."""
    if not rows:
        return ""
    return (f'<section id="retired" class="sp-section"><details class="fold sp-retired"><summary><h3>Retired</h3>'
            f'<span class="sm mut">· {len(rows)} lane{"s" if len(rows) != 1 else ""} · final records · no new entries</span></summary>'
            f'{_list(sorted(rows, key=lambda x: (x[1], x[0]["name"])), "retired")}</details></section>')
