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


def settled(n, read_at=None):
    """The settled count against the next read point: "7 / 10", "12 / 30", then the count alone; a lane with one read point of its own (the
    Spotter boards, 200) shows "110 / 200"."""
    if read_at:
        return f"{n} / {read_at}" if n < read_at else str(n)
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
           else '<span class="badge stage tag-retired">retired</span>' if r.get("gone") or r.get("v") == "retired"
           else '<span class="badge stage tag-early">too early</span>' if n < EARLY else "")
    name = r.get("label") or r["name"]
    return (f'<span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span><b class="sp-name" title="{esc(name)}">{esc(name)}</b>'
            f'{f"<span class=\"sp-badges\">{tag}</span>" if tag else ""}<span class="sr-only"> · Rule details</span></span>'
            f'<span class="sp-cell num" data-l="W–L">{wl(won, n)}</span>'
            f'<span class="sp-cell num{_tone(roi if n else None)}" data-l="ROI">{pct(roi) if n else "—"}</span>'
            f'<span class="sp-cell num" data-l="Control W–L">{wl(int(c.get("won") or 0), cn) if c else "—"}</span>'
            f'<span class="sp-cell num{_tone(c.get("ret") if c and cn else None)}" data-l="Control ROI">{pct(c.get("ret")) if c and cn else "—"}</span>'
            f'<span class="sp-cell num" data-l="Settled">{n if (r.get("gone") or r.get("v") == "retired") else settled(n, r.get("read_at"))}</span>')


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
    early = n < EARLY and not r.get("prod") and not r.get("gone")
    anchor = f' id="{esc(r["anchor"])}"' if r.get("anchor") else ""
    return (f'<details class="sp-rule nba-simple{" is-early" if early else ""}"{anchor} data-source="{esc(r["name"])}" data-sport="{esc(r["sport"])}"'
            f' data-stage="{"production" if r.get("prod") else "sandbox"}"{" data-early=\"1\"" if early else ""}>'
            f'<summary class="sp-line is-simple">{cells(r)}</summary>{details(sp, d, r, now)}</details>')


# 2026-12-04 (Olu: "I want to see everything on that list"): the list reads market by market. Production first; then each period, 1Q to 2H,
# its unders, overs and fades together (each with its control inside the row); then win margin; then player props (the Spotter boards).
PERIODS = ("1Q", "2Q", "3Q", "4Q", "1H", "2H")
PERIOD_NAMES = {"1Q": "1st quarter", "2Q": "2nd quarter", "3Q": "3rd quarter", "4Q": "4th quarter", "1H": "1st half", "2H": "2nd half"}
GROUPS = tuple(PERIOD_NAMES[p] for p in PERIODS) + ("Win margin", "Player props")
_KIND = {"v1": 0, "cushion": 1, "value": 2, "control": 3}


def _parts(r):
    """(period, side rank, kind rank) of a Club 90 row: under rules 0, over rules 1, fades 2."""
    import nba_qlines_build as QB
    name = r["name"]
    if name.endswith("_cheap"):                                # the under-60c lanes sit after their every-game control (2026-12-04)
        _q, sec, d, _c = name.split("_")
        return sec, (0 if d == "under" else 1), (0 if d == "under" else 1, 4)
    fade = name.startswith("qlines_fade_")
    sec, d, kind = QB.src_parts(name[len("qlines_fade_"):] if fade else name)
    return sec, (2 if fade else 0 if d == "under" else 1), (0 if d == "under" else 1, _KIND.get(kind, 9))


def group_of(r):
    sport = r.get("sport")
    if sport == "nba_qlines":
        try:
            return PERIOD_NAMES[_parts(r)[0]]
        except Exception:                                      # noqa: BLE001
            return "Win margin"
    if sport == "nba_spotter":
        return "Player props"
    return "Win margin"


def grouped(rows):
    """[(group, [rows])] in GROUPS order; inside a period: unders, overs, fades, each by kind; elsewhere by name."""
    out = []
    for g in GROUPS:
        mine = [r for r in rows if group_of(r) == g]
        if not mine:
            continue
        def key(r):
            if r.get("sport") == "nba_qlines":
                try:
                    _sec, side, kind = _parts(r)
                    return (side, kind, r.get("label") or r["name"])
                except Exception:                              # noqa: BLE001
                    pass
            order_ = ("spotter_hold", "spotter_hold_threes", "spotter_fade", "spotter_spike")
            return (9, (order_.index(r["name"]) if r["name"] in order_ else 9, 9), r.get("label") or r["name"])
        out.append((g, sorted(mine, key=key)))
    return out


def _group_head(g, rows):
    n = len(rows)
    return (f'<div class="sp-line nba-group-line" data-group="{esc(g)}"><span class="sp-cell sp-c-name"><b>{esc(g)}</b>'
            f'<span class="sm mut"> · {n} rule{"s" if n != 1 else ""}</span></span></div>')


def _list(sp, d, rows, now):
    return "".join(_group_head(g, rs) + "".join(row_html(sp, d, r, now) for r in rs) for g, rs in grouped(rows))


def _head_line():
    head = "".join(f'<span class="sp-cell{" sp-c-name" if i == 0 else " num"}">{esc(h)}</span>' for i, h in enumerate(HEAD))
    return f'<div class="sp-line sp-head-line is-simple" aria-hidden="true">{head}</div>'


def rules_html(sp, d, rows, now, _ev_list=()):
    """The open table (sport_page's rules_fn hook): every active NBA rule, one row each, the Production row first, then market by market."""
    active = [r for r in rows if r.get("v") != "retired" and not r.get("gone")]
    prod = [r for r in active if r.get("prod")]
    body = "".join(row_html(sp, d, r, now) for r in prod) + _list(sp, d, [r for r in active if not r.get("prod")], now)
    n_early = sum(1 for r in active if _a(r)[0] < EARLY and not r.get("prod"))
    count = f'{len(active)} rules · {len(prod)} in Production · {n_early} too early (under {EARLY} settled, greyed)'
    return (f'<section id="rules" class="sp-section"><div class="sp-section-head"><h2>Rules</h2><span class="sm mut">{esc(count)}</span></div>'
            '<p class="sm mut">Paper records, logged as the games happen; only a row tagged Live · Production is traded live.<br>'
            'Club 90 lines are entered about 30 minutes before the tip; Control is the same line in every game (or the blind set) over the same nights.<br>'
            'Read at 10 settled, decide at 30. Click a rule for its market, record and bets.</p>'
            f'<div class="sp-rules-list nba-simple-list" data-list="rules">{_head_line()}'
            f'{body or "<p class=\"sp-empty\">No NBA rule is running.</p>"}{_training_log(now)}</div></section>')


def _training_log(now):
    """The point picks row under the rules (2026-12-29): a training log, not a rule, so it is drawn here and never enters `rows`: no lane count, no ROI total."""
    try:
        import nba_point_picks_build as B
        return B.block(now)
    except Exception as exc:                                   # noqa: BLE001
        return f'<p class="sm mut">NBA point picks could not be read ({esc(type(exc).__name__)}).</p>'


def retired_details(r):
    """A retired row's details (2026-12-04, Olu: "I don't want things on the page that are not relevant"): the market, its dates, the final
    record, the control and the reason it retired. No bets, sub-folds or research; the data files keep everything."""
    n, won, roi = _a(r)
    c = r.get("control")
    facts = [("Market", esc(r.get("market") or "—")), ("Dates", esc(r.get("read") or (f"from {r['since']}" if r.get("since") else "—"))),
             ("Final record", esc(f"{wl(won, n)} · {pct(roi) if n else '—'} after fees · {n} settled"))]
    if c:
        facts.append(("Control", esc(f'{c.get("label") or "control"}: {wl(int(c.get("won") or 0), int(c.get("n") or 0))} · {pct(c.get("ret"))} · {int(c.get("n") or 0)} settled')))
    if r.get("final_live"):                                    # 2026-12-28: a rule that was once in Production keeps its live record here too
        facts.append(("Final live record", esc(r["final_live"])))
    why = r.get("gone") if isinstance(r.get("gone"), str) else "Retired; its record is kept."
    facts.append(("Why retired", esc(why)))
    return ('<div class="sp-details-body"><dl class="sp-params nba-facts">' + "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in facts) + "</dl></div>")


def retired_row_html(r):
    anchor = f' id="{esc(r["anchor"])}"' if r.get("anchor") else ""
    return (f'<details class="sp-rule nba-simple is-retired"{anchor} data-source="{esc(r["name"])}" data-sport="{esc(r["sport"])}"'
            f' data-stage="{"production" if r.get("prod") else "sandbox"}">'
            f'<summary class="sp-line is-simple">{cells(r)}</summary>{retired_details(r)}</details>')


def retired_html(sp, d, rows, now):
    """The Retired rows (final records), in the same columns and the same market order, open on the page; each row's details are its facts only."""
    gone = [r for r in rows if r.get("v") == "retired" or r.get("gone")]
    if not gone:
        return ""
    body = "".join(_group_head(g, rs) + "".join(retired_row_html(r) for r in rs) for g, rs in grouped(gone))
    return f'<div class="sp-rules-list nba-simple-list" data-list="retired">{_head_line()}{body}</div>'
