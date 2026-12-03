"""The NBA page's Rules section as ONE open table (2026-11-30, Olu: "very simple reads"): the rule's dated name, its live record, its
control and the ROI. Exactly six columns:

    Rule | Live W–L | Live ROI | Control W–L | Control ROI | Settled

Live is the rule's own live paper record (no backfill); Control is its every-game control (or blind set, or pooled rule) over the same
nights, "—" where a lane has none; Settled is the rule's settled count against its next read point ("7 / 10"). Rules with 10+ settled come
first, then the rest, each by live ROI best first; a rule under 10 settled stays in the table, greyed, with a small "too early" tag. A row
in Production sits at the top with a "Live · Production" tag. Everything else (market, stage, the record with the backfill, the verdict,
the bets, the control's bets, the team cushions) opens in the row's details. Percentages only. Presentation only: every figure is the
row's own, as the page already computes it."""
import html as _h

import sport_page as SP

EARLY = 10
# 2026-12-03 (Olu): "Live" means traded live on the Soccer page, so the paper columns are W–L and ROI; only the Production row says Live.
HEAD = ("Rule", "W–L", "ROI", "Control W–L", "Control ROI", "Settled")


def esc(x):
    return _h.escape(str(x))


def pct(x):
    return "—" if x is None else f"{x * 100:+.1f}%".replace("-", "−")


def wl(won, n):
    return f"{won}–{n - won}" if n else "—"


def settled(n):
    """The settled count against the next read point: "7 / 10", "12 / 30", then the count alone."""
    return f"{n} / 10" if n < 10 else f"{n} / 30" if n < 30 else str(n)


def _a(r):
    a = r.get("a") or {}
    return int(a.get("n") or 0), int(a.get("won") or 0), a.get("roi_fee")


def order(rows):
    """Production first; then 10+ settled; then the rest; each by live ROI, best first (no record last), ties to the larger settled count."""
    def key(r):
        n, _w, roi = _a(r)
        return (not r.get("prod"), n < EARLY, roi is None, -(roi or 0.0), -n, (r.get("label") or r["name"]))
    return sorted(rows, key=key)


def _tone(x):
    return "" if x is None else (" pos" if x > 0 else " neg" if x < 0 else "")


def cells(r):
    """The six cells of one row, each labelled for the phone cards."""
    n, won, roi = _a(r)
    c = r.get("control") or None
    cn = int((c or {}).get("n") or 0)
    tag = ('<span class="badge stage">Live · Production</span>' if r.get("prod")
           else '<span class="badge stage tag-early">too early</span>' if n < EARLY else "")
    name = r.get("label") or r["name"]
    return (f'<span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span><b class="sp-name" title="{esc(name)}">{esc(name)}</b>'
            f'{f"<span class=\"sp-badges\">{tag}</span>" if tag else ""}<span class="sr-only"> · Rule details</span></span>'
            f'<span class="sp-cell num" data-l="W–L">{wl(won, n)}</span>'
            f'<span class="sp-cell num{_tone(roi if n else None)}" data-l="ROI">{pct(roi) if n else "—"}</span>'
            f'<span class="sp-cell num" data-l="Control W–L">{wl(int(c.get("won") or 0), cn) if c else "—"}</span>'
            f'<span class="sp-cell num{_tone(c.get("ret") if c and cn else None)}" data-l="Control ROI">{pct(c.get("ret")) if c and cn else "—"}</span>'
            f'<span class="sp-cell num" data-l="Settled">{settled(n)}</span>')


def details(sp, d, r, now):
    """What used to crowd the row: market, stage, the read (live and with the backfill), the verdict, the control in words, then the
    rule's own details (its bets, the control's bets, the team cushions)."""
    c = r.get("control")
    facts = [("Market", esc(r.get("market") or "—")), ("Stage", esc(r.get("stage_text") or ("Production" if r.get("prod") else "Sandbox · paper"))),
             ("Read", esc(r.get("read") or "")), ("Verdict", SP.verdict_badge(r, r.get("floor") or SP.EVIDENCE_FLOOR))]
    if c:
        label = c.get("label") or "control"
        facts.append(("Control", esc(f'{label}: {wl(int(c.get("won") or 0), int(c.get("n") or 0))} · {pct(c.get("ret"))} · {int(c.get("n") or 0)} settled')))
    dl = '<dl class="sp-params nba-facts">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in facts if v) + "</dl>"
    body = SP.rule_details(sp, d, r, now, ())
    return body.replace('<div class="sp-details-body">', '<div class="sp-details-body">' + dl, 1)


def row_html(sp, d, r, now):
    n, _w, _roi = _a(r)
    early = n < EARLY and not r.get("prod")
    anchor = f' id="{esc(r["anchor"])}"' if r.get("anchor") else ""
    return (f'<details class="sp-rule nba-simple{" is-early" if early else ""}"{anchor} data-source="{esc(r["name"])}" data-sport="{esc(r["sport"])}"'
            f' data-stage="{"production" if r.get("prod") else "sandbox"}"{" data-early=\"1\"" if early else ""}>'
            f'<summary class="sp-line is-simple">{cells(r)}</summary>{details(sp, d, r, now)}</details>')


def rules_html(sp, d, rows, now, _ev_list=()):
    """The open table (sport_page's rules_fn hook): every active NBA rule, one row each."""
    active = [r for r in rows if r.get("v") != "retired" and not r.get("gone")]
    head = "".join(f'<span class="sp-cell{" sp-c-name" if i == 0 else " num"}">{esc(h)}</span>' for i, h in enumerate(HEAD))
    body = "".join(row_html(sp, d, r, now) for r in order(active))
    n_early = sum(1 for r in active if _a(r)[0] < EARLY and not r.get("prod"))
    n_prod = sum(1 for r in active if r.get("prod"))
    count = f'{len(active)} rules · {n_prod} in Production · {n_early} too early (under {EARLY} settled, greyed)'
    return (f'<section id="rules" class="sp-section"><div class="sp-section-head"><h2>Rules</h2><span class="sm mut">{esc(count)}</span></div>'
            '<p class="sm mut">W–L and ROI are each rule\'s paper record, logged as the games happened (no backfill); only a row tagged Live · Production '
            'is traded live. Control = the same line in every game (or the lane\'s blind set, or the every-game fade) over the same nights. Click a rule '
            'for its market, the record with the backfill, the verdict and the bets.</p>'
            f'<div class="sp-rules-list nba-simple-list" data-list="rules"><div class="sp-line sp-head-line is-simple" aria-hidden="true">{head}</div>'
            f'{body or "<p class=\"sp-empty\">No NBA rule is running.</p>"}</div></section>')
