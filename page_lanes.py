"""A page's running lanes read from the page itself (2026-12-01): the Sandbox index counts and names exactly what the Soccer and Daily Markets
pages list, so the two never disagree. A running lane is a rule row (details.sp-rule) above the page's Retired block whose verdict is not
retired; its name is the row's own name, its record the row's Record and return cells (the LIVE figure where the row shows live and paper)."""
import html as H
import re

ROW = re.compile(r'<details class="sp-rule[^"]*"([^>]*)>(.*?)</summary>', re.S)
WL = re.compile(r"(\d+)–(\d+)")
PCT = re.compile(r"([+−-]?\d+(?:\.\d+)?)%")


def _text(x):
    return H.unescape(re.sub(r"<[^>]+>", " ", x or "")).strip()


def _attr(attrs, k):
    m = re.search(rf'data-{k}="([^"]*)"', attrs)
    return m.group(1) if m else ""


def _cell(summary, *labels):
    for lab in labels:
        m = re.search(rf'data-l="{re.escape(lab)}">(.*?)</span>(?=<span class="sp-cell|$)', summary, re.S)
        if m:
            return m.group(1)
    return ""


def retired_at(page):
    """Where the page's Retired block starts (its section or fold), or the end of the page."""
    ms = [m.start() for m in re.finditer(r'id="retired[^"]*"|data-list="retired"', page)]
    return min(ms) if ms else len(page)


def running(page, start=None, end=None):
    """[dict(key, name, n, roi, prod, live)] for every running rule row of the page."""
    out = []
    end = retired_at(page) if end is None else end
    for m in ROW.finditer(page, start or 0, end):
        attrs, summ = m.group(1), m.group(2)
        if re.search(r'data-verdict="retired"', summ):
            continue
        nm = re.search(r'class="sp-name"[^>]*>(.*?)</b>', summ, re.S)
        rec, ret = _cell(summ, "Record"), _cell(summ, "Return after fees", "ROI after fees")
        prod = _attr(attrs, "stage") == "production"
        live = prod and ("Live" in _text(rec) or "live" in _text(_cell(summ, "Stage")).lower())
        w = WL.search(_text(rec))
        r = PCT.search(_text(ret))
        par = re.search(r'class="sp-parent[^"]*">(.*?)</span>', summ, re.S)
        out.append(dict(key=f'{_attr(attrs, "source")}|{_attr(attrs, "sport")}',
                        name=(_text(nm.group(1)) if nm else _attr(attrs, "source")) + (f" · {_text(par.group(1))}" if par else ""),
                        n=(int(w.group(1)) + int(w.group(2))) if w else 0, roi=(float(r.group(1).replace("−", "-")) / 100) if r else None,
                        prod=prod, live=live))
    return out
