"""A control, baseline or blind set is never its own lane row (2026-11-29, site-wide rule). It shows INSIDE the lane it judges, beside the lane's
own record: "With filter: 168 v 164.3 priced, +0.3% · Control (NO two warmer): 172 v 168.1 priced, +1.1%". Percentages only.

`line()` writes that one line from the lane's stats and its controls; `active_control_rows()` is the guard the tests use: it lists any running
(not retired) ranked row of a page whose name reads as a control, baseline or blind set.
"""
import html as _h
import re

CONTROL_NAME = re.compile(r"\b(control|baseline|blind)\b", re.I)


def esc(x):
    return _h.escape(str(x))


def _pct(v):
    return "—" if v is None else f"{v * 100:+.1f}%".replace("-", "−")


def piece(s):
    """'168 v 164.3 priced, +0.3%' (won v expected wins at the prices paid, return after fees), plus the open count when there is one."""
    if not s or not s.get("n"):
        return "nothing settled yet"
    exp = f' v {s["priced"] * s["n"]:.1f} priced' if s.get("priced") else ""
    out = f'{s["won"]}{exp}, {_pct(s["roi"])}'
    return out + (f' ({s["open"]} open)' if s.get("open") else "")


def line(main, controls):
    """main: stats dict(n, won, priced, roi, open); controls: [(label, stats)]. One paragraph, the lane first."""
    bits = [f'<b>With filter:</b> {esc(piece(main))}'] + [f'<b>Control ({esc(label)}):</b> {esc(piece(s))}' for label, s in controls]
    return f'<p class="sm control-inline">{" · ".join(bits)}</p>'


def active_control_rows(html):
    """Names of running ranked rows (details.sp-rule not marked retired) that read as a control, baseline or blind set."""
    bad = []
    for m in re.finditer(r'<details class="sp-rule[^"]*"([^>]*)>\s*<summary.*?<b class="sp-name"[^>]*>(.*?)</b>', html, re.S):
        attrs, name = m.group(1), re.sub(r"<[^>]+>", "", m.group(2))
        if 'data-stage="retired"' in attrs:
            continue
        if CONTROL_NAME.search(name):
            bad.append(name)
    return bad
