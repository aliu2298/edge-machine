"""Controls, baselines and blind sets are never their own lane row (2026-11-29, Olu: they read as lanes, and one nearly went to Production under the wrong name).

A control shows INSIDE the lane it judges, beside the filtered record: "with filter: 12–4, +9.1% · every match (control): 30–20, +1.2%". One shared helper so every page
renders it the same way:

  * fold(rows, spec): drop each control row from a page's rows and hang it on every lane it judges (a control that judges several lanes appears inside each).
    spec = {control row name: dict(label="every match", parents=[lane row names])}. A row keeps its own rank: lanes rank on their own record.
  * line_html(row): the sentence inside the lane's details.
  * cell_html(row): the short "v control" cell: "30–20 · +1.2%".
  * looks_like_control(text): the words that mark a row as a control, baseline or blind set; a test fails if an active ranked row's name or stage has them.
Percentages only."""
import html as _h
import re

import sandbox_build as B

CONTROL_WORDS = re.compile(r"\b(control|baseline|blind)\b", re.I)


def esc(x):
    return _h.escape("" if x is None else str(x))


REGISTERED_ROLE_LANES = ("S&P No 3h · 80c · control", "S&P No 3h · 60c · control")      # 2026-12-03: pre-registered paper lanes named by role (finance_no_bands.NAMES)


def looks_like_control(*texts):
    """True when a row's name or stage marks it as a control, baseline or blind set. The two S&P No 3h "control" lanes are registered lanes of their own (the
    unfiltered rule, its own pre-registered record and read point), a named exception: the filtered lanes still show them inside the row."""
    return any(CONTROL_WORDS.search(str(t or "")) and str(t or "").replace("&amp;", "&").strip() not in REGISTERED_ROLE_LANES for t in texts)


def fold(rows, spec):
    """(lanes, folded): `rows` without the control rows named in `spec`, each judged lane carrying row["controls"] = [dict(name, label, a)]. A control whose parents are
    all absent is dropped (it judges nothing on this page)."""
    ctrl = {r["name"]: r for r in rows if r["name"] in spec}
    out = []
    for r in rows:
        if r["name"] in spec:
            continue
        mine = [dict(name=c, label=spec[c]["label"], a=ctrl[c]["a"], since=spec[c].get("since")) for c in spec if c in ctrl and r["name"] in spec[c]["parents"]]
        out.append(dict(r, controls=mine) if mine else r)
    return out, [ctrl[c] for c in spec if c in ctrl]


def record_text(a):
    """'30–20, +1.2%' for a record dict (n, won, roi_fee), '—' when empty."""
    n = int(a.get("n") or 0)
    if not n:
        return "—"
    won = int(a.get("won") or 0)
    roi = a.get("roi_fee")
    return f"{won}–{n - won}" + (f", {B.pct(roi, sign=True)}" if roi is not None else "")


def line_html(row):
    """The lane's own record beside each control's, for the top of its details; "" for a lane with no control."""
    ctl = row.get("controls") or []
    if not ctl:
        return ""
    mine = f"<b>with filter:</b> {esc(record_text(row['a']))}"
    return ('<p class="sm lane-controls">' + mine + "".join(f" · <b>{esc(c['label'])} (control):</b> {esc(record_text(c['a']))}" + (f" ({esc(c['extra'])})" if c.get("extra") else "") for c in ctl) + "</p>")


def _cell_text(c):
    """A control's record for the cell; one that started on a date and has nothing settled yet says when it started ("from Dec 5")."""
    text = record_text(c["a"]).replace(", ", " \u00b7 ")
    if text == "\u2014" and c.get("since"):
        import datetime as _dt
        d = _dt.date.fromisoformat(str(c["since"])[:10])
        return f"from {d.strftime('%b')} {d.day}"
    return text


def cell_html(row):
    """The short cell for a 'v control' column: each control's record, the label in its tooltip; '—' with none."""
    ctl = row.get("controls") or []
    if not ctl:
        return None
    return " / ".join(f'<span title="{esc(c["label"])} (control)">{esc(_cell_text(c))}</span>' for c in ctl)


def fold_archive(rows):
    """Archived-lane rows (label, status, record, roi, note): a "Baseline · ..." row is folded into the lane row before it (the lane it judged), as one line in that
    row's note, and is no row of its own."""
    import re as _re
    strip = lambda x: _h.unescape(_re.sub(r"<[^>]+>", "", str(x)))      # noqa: E731
    out = []
    for r in rows:
        label, status, rec, roi, note = r
        if str(label).startswith("Baseline ·") and out:
            pl, ps, prec, proi, pnote = out[-1]
            line = f"with filter: {strip(prec)}, {strip(proi)} · every game (control): {strip(rec)}, {strip(roi)}"
            out[-1] = (pl, ps, prec, proi, (str(pnote) + " · " if pnote else "") + line)
            continue
        out.append(r)
    return out
