"""One summary line for an index table (2026-11-28, Olu): the Sandbox only indexes. A paper-lane index section (Chaos, Paper watches, Shadows, Club 90, Club 82, ...) becomes
'Title · N lanes · best: name +x% · worst: name -y% · links to the sport pages', read from the section's own table, so the line and the table can never disagree."""
import html as _h
import re

PCT = re.compile(r"([−+-]?\d+(?:\.\d+)?)\s*%")


def _text(x):
    return _h.unescape(re.sub(r"<[^>]+>", "", x)).strip()


def parse(html):
    """(title, section id, [dict(name, roi or None)], [(href, label)]) from one index section."""
    sid = (re.search(r'<section id="([^"]+)"', html) or [None, None])[1]
    title = _text((re.search(r"<h2>(.*?)</h2>", html, re.S) or [None, ""])[1])
    table = re.search(r"<table[^>]*>(.*?)</table>", html, re.S)
    rows, links = [], []
    if table:
        trs = re.findall(r"<tr[^>]*>(.*?)</tr>", table.group(1), re.S)
        head = [_text(x) for x in re.findall(r"<th[^>]*>(.*?)</th>", trs[0], re.S)] if trs and "<th" in trs[0] else []
        col = next((i for i, h in enumerate(head) if re.search(r"ROI|Return", h, re.I)), None)
        for tr in trs[1 if head else 0:]:
            tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
            if not tds:
                continue
            roi = None
            if col is not None and col < len(tds):
                m = PCT.search(_text(tds[col]))
                roi = float(m.group(1).replace("−", "-")) if m else None
            rows.append(dict(name=_text(tds[0]), roi=roi))
            for href, label in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>', tr, re.S):
                if _text(label) not in [l for _h2, l in links]:
                    links.append((href, _text(label)))
    return title, sid, rows, links


def one_line(html):
    """A <li> with the section's id: title, lane count, best and worst by the table's ROI column, the sport pages it links to."""
    title, sid, rows, links = parse(html)
    if not sid:
        return ""
    scored = [r for r in rows if r["roi"] is not None and "in-sample" not in r["name"].lower()]       # an in-sample replay is not a record
    fmt = lambda r: f'{_h.escape(r["name"])} {("%+.1f" % r["roi"]).replace("-", "−")}%'   # noqa: E731
    bits = [f'{len(rows)} lane{"s" if len(rows) != 1 else ""}']
    if scored:
        best, worst = max(scored, key=lambda r: r["roi"]), min(scored, key=lambda r: r["roi"])
        bits.append(f"best: {fmt(best)}")
        if worst is not best:
            bits.append(f"worst: {fmt(worst)}")
    link_html = " · ".join(f'<a href="{_h.escape(h)}">{_h.escape(l)}</a>' for h, l in links[:6])
    return f'<li id="{_h.escape(sid)}"><b>{_h.escape(title)}</b> · {" · ".join(bits)}' + (f" · {link_html}" if link_html else "") + "</li>"
