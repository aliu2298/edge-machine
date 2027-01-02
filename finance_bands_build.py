"""The four S&P No 3h paper lanes on the Daily Markets Finance (S&P) section (2026-12-03).

Two things are written here, both read from the lanes' own ledger (data/finance_no_bands_ledger.json, finance_no_bands.py):
  * rows(): the four lanes as rule rows (details.sp-rule, Sandbox stage). The Daily Markets scoreboard lifts them like every lane and ranks them; the
    Sandbox index counts them from the page. A filtered row shows its control inside it (Control W-L, Control ROI); a control lane is a row of its own
    with the control cell "—". Each row's details split the record by afternoon direction and keep the past-data note, labelled as not counted.
  * section(): the one comparison table in the section, the live 90-98c rule over the same days as the reference row above the four.
Percentages only.
"""
import html as _h

import finance_nc as FN
import finance_no_bands as B

SECTION_ID = "finance-bands"
PAST = {
    "80": ("A back-check on 46 days (Sep 28 to Dec 2), read at 3 hours before the close, spread gate 5c: the 80c rung every day went 39–5, +8.4% "
           "(Sep 28 to Oct 20: 13–2, +6.2%; Oct 21 to Dec 2: 26–3, +9.6%)."),
    "60": ("A back-check on 46 days (Sep 28 to Dec 2), read at 3 hours before the close, spread gate 5c: the 60c rung every day went 30–12, +16.8% "
           "(first half 7–7, −17.3%; second half 23–5, +33.9%)."),
}
PAST_FILTER = ("On those 26 and 14 days the afternoon went down on 21 of 26 days that followed 5 down days, and on 5 of 14 days that followed 5 up days. "
               "The filter was found on these same 46 days, so these figures are in-sample.")
PAST_LABEL = "Past data, not counted"


def esc(x):
    return _h.escape(str(x))


def pct(v):
    return "—" if v is None else f"{v * 100:+.1f}%".replace("-", "−")


def tone(v, n):
    if v is None or not n:
        return "mut"
    return "mut" if n < 10 else "pos" if v > 0 else "neg"


def wl(rec):
    return f'{rec["won"]}–{rec["n"] - rec["won"]}' if rec["n"] else "—"


def lane_data(state):
    out = {}
    for lane in B.LANES:
        picks = (state.get("lanes") or {}).get(lane, {}).get("picks") or []
        out[lane] = dict(picks=picks, rec=B.record(picks), split=B.split(picks), skips=(state.get("lanes") or {}).get(lane, {}).get("skips") or [])
    return out


def _split_table(split):
    rows = ""
    for label, key in (("Down afternoons", "down"), ("Up afternoons", "up"), ("Direction not recorded", "unknown")):
        r = split[key]
        if key == "unknown" and not r["n"]:
            continue
        rows += (f'<tr><td data-l="Afternoon">{label}</td><td class="num" data-l="Market-days">{r["n"]}</td><td class="num" data-l="Won–lost">{wl(r)}</td>'
                 f'<td class="num" data-l="Return after fees">{pct(r["roi_fee"])}</td></tr>')
    return ('<h4 class="sp-details-sub">Record by afternoon direction</h4><p class="sm mut">Down = the index settled below its level at the read, the level being the '
            'strike of the rung nearest a 50c NO ask at the read.</p><div class="tbl"><table><thead><tr><th>Afternoon</th><th class="num">Market-days</th>'
            f'<th class="num">Won–lost</th><th class="num">Return after fees</th></tr></thead><tbody>{rows}</tbody></table></div>')


def _entries(picks, filtered):
    if not picks:
        return '<p class="sm mut">No entry yet. The first read is in the 2 to 3.5 hours before the 16:00 ET close.</p>'
    rows = ""
    for p in sorted(picks, key=lambda p: p["day"], reverse=True)[:20]:
        res = "open" if p["status"] == "open" else p["status"]
        closes = f'{p["close_d1"]:g} v {p["close_d6"]:g}' if p.get("close_d1") and p.get("close_d6") else "—"
        rows += (f'<tr><td data-l="Day">{esc(p["day"])}</td><td data-l="Rung">{p["strike"]:g}</td><td class="num" data-l="NO ask">{p["price"] * 100:.0f}c</td>'
                 f'<td class="num" data-l="Minutes to close">{p.get("minutes_to_close", "—")}</td><td data-l="Closes (D−1 v D−6)">{closes}</td>'
                 f'<td data-l="Afternoon">{esc(p.get("afternoon") or "—")}</td><td data-l="Result">{esc(res)}</td>'
                 f'<td class="num" data-l="Return">{pct(p["profit"] / 100) if "profit" in p else "—"}</td></tr>')
    return ('<details class="fold"><summary>Entries · newest 20</summary><div class="tbl"><table><thead><tr><th>Day</th><th>Rung</th><th class="num">NO ask</th>'
            '<th class="num">Minutes to close</th><th>Closes (D−1 v D−6)</th><th>Afternoon</th><th>Result</th><th class="num">Return</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div></details>')


def _skips(skips):
    if not skips:
        return ""
    by = {}
    for s in skips:
        by.setdefault(s["why"], []).append(s["day"][5:])
    lis = "".join(f'<li>{esc(", ".join(days[-8:]))}: {esc(why)}</li>' for why, days in by.items())
    return f'<details class="fold"><summary>Days with no entry · {len(skips)}</summary><ul class="sm">{lis}</ul></details>'


def row(lane, d, control_d=None):
    band, filtered = B.LANES[lane]
    rec, picks = d["rec"], d["picks"]
    n = rec["n"]
    name = B.NAMES[lane]
    ctl_txt = '<span class="mut">—</span>'
    ctl_body = ""
    if filtered and control_d is not None:
        c = control_d["rec"]
        ctl_txt = f'<span class="mut" title="Control W–L, control return after fees">{wl(c)} · {pct(c["roi_fee"])}</span>'
        ctl_body = (f'<p class="sm control-inline"><b>With filter:</b> {wl(rec)}, {pct(rec["roi_fee"])} · <b>Control (the same rule, every market-day):</b> '
                    f'{wl(c)}, {pct(c["roi_fee"])}</p>')
    status = ('<span class="sig n">Too early (%d/%d)</span>' % (n, B.READ_AT)) if n < 10 else '<span class="sig w">Collecting %d/%d</span>' % (n, B.READ_AT)
    past = (f'<details class="fold"><summary>{PAST_LABEL}</summary><p class="sm">{esc(PAST[band])}'
            + (f' {esc(PAST_FILTER)}' if filtered else "") + "</p></details>")
    band_txt = f"{'0.75–0.85' if band == '80' else '0.55–0.65'}"
    body = (f'<p class="sp-details-name"><b>{esc(name)}</b> · Kalshi · Sandbox paper · fresh record from the first read after Dec 3</p>'
            f'<dl class="sp-params"><dt>Market</dt><dd>S&amp;P 500 above X, the 16:00 ET close event only, side NO</dd>'
            f'<dt>Rung</dt><dd>the NO ask nearest {B.BANDS[band]["target"]:.2f} within {band_txt}, ties to the lower strike; two-sided quote, spread 5c or less, 25+ contracts</dd>'
            f'<dt>Entry</dt><dd>one read a day, 2 to 3.5 hours before the close'
            + ('; only when the last 5 days were down (the previous close below the close five trading days before it)' if filtered else '; every market-day')
            + f'</dd><dt>Settle</dt><dd>held to Kalshi\'s settlement, taker fee, counted per market-day; read at {B.READ_AT} market-days</dd></dl>'
            f'<p class="sp-def">{esc(B.NOTE)}</p>{ctl_body}{_split_table(d["split"])}{_entries(picks, filtered)}{_skips(d["skips"])}{past}')
    return (f'<details class="sp-rule{"" if n >= 10 else " is-early"}" id="finance-{lane}" data-source="{lane}" data-sport="finance_daily" data-scope="clubs" data-stage="sandbox">'
            f'<summary class="sp-line"><span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span><b class="sp-name" title="{esc(name)}">{esc(name)}</b>'
            f'<span class="sr-only"> · Rule details</span></span>'
            f'<span class="sp-cell sp-c-market" data-l="vs control">{ctl_txt}</span>'
            f'<span class="sp-cell num" data-l="Record">{wl(rec)}</span>'
            f'<span class="sp-cell num" data-l="Return after fees"><span class="{tone(rec["roi_fee"], n)}">{pct(rec["roi_fee"])}</span></span>'
            f'<span class="sp-cell num" data-l="Won v priced">{rec["won"]} v {rec["expected"]:.1f}</span>'
            f'<span class="sp-cell num" data-l="Evidence">{min(n, B.READ_AT)}/{B.READ_AT} market-days</span>'
            f'<span class="sp-cell sp-c-verdict" data-l="Status">{status}</span></summary><div class="sp-details-body">{body}</div></details>')


def reference(state):
    """The live 90-98c rule's record over the same market-days (from the first read), as a plain row of the comparison table."""
    reads = state.get("reads") or []
    start = min((r["day"] for r in reads), default=None)
    picks = [p for p in (FN.load().get("picks") or []) if start and FN.day_of(p).isoformat() >= start]
    return B.record([p for p in picks if p["status"] != "open"]), start


def section(state=None):
    state = B.load() if state is None else state
    data = lane_data(state)
    rows = "".join(row(l, data[l], data.get(B.CONTROL_OF.get(l))) for l in B.LANES)
    rec, start = reference(state)
    head = ('<tr><th>Lane</th><th class="num">Record</th><th class="num">Return after fees</th><th class="num">Control W–L</th>'
            '<th class="num">Control return</th><th class="num">Settled, read at 30</th></tr>')
    ref = (f'<tr><td data-l="Lane"><b>S&amp;P near-certain, No 90–98¢ 3h</b> <span class="sm mut">· the live rule, same days'
           f'{" from " + esc(start) if start else ", from the first read"}</span></td><td class="num" data-l="Record">{wl(rec)}</td>'
           f'<td class="num" data-l="Return after fees"><span class="{tone(rec["roi_fee"], rec["n"])}">{pct(rec["roi_fee"])}</span></td>'
           f'<td class="num" data-l="Control W–L">—</td><td class="num" data-l="Control return">—</td><td class="num" data-l="Settled, read at 30">{rec["n"]}/{B.READ_AT}</td></tr>')
    lines = ""
    for lane in B.LANES:
        d = data[lane]
        c = data.get(B.CONTROL_OF.get(lane))
        n = d["rec"]["n"]
        lines += (f'<tr><td data-l="Lane">{esc(B.NAMES[lane])}</td><td class="num" data-l="Record">{wl(d["rec"])}</td>'
                  f'<td class="num" data-l="Return after fees"><span class="{tone(d["rec"]["roi_fee"], n)}">{pct(d["rec"]["roi_fee"])}</span></td>'
                  f'<td class="num" data-l="Control W–L">{wl(c["rec"]) if c else "—"}</td><td class="num" data-l="Control return">{pct(c["rec"]["roi_fee"]) if c else "—"}</td>'
                  f'<td class="num" data-l="Settled, read at 30">{n}/{B.READ_AT}</td></tr>')
    return (f'<section id="{SECTION_ID}"><details class="fold sec dm-sub"><summary><h3>S&amp;P No 3h · 80c and 60c · four paper lanes</h3>'
            f'<span class="mut sm">· paper · fresh from Dec 3 · read at {B.READ_AT} market-days</span></summary>'
            f'<p class="sm">Sandbox paper only: no Production pair, no order. The live 90–98¢ rule is the reference row. A filtered lane enters only when the last 5 days were '
            f'down; its control is the same rule on every market-day. To be kept: positive after fees, not negative on up afternoons, ahead of the live rule over the same days, '
            f'and a filtered lane ahead of its control.</p>'
            f'<div class="tbl"><table><thead>{head}</thead><tbody>{ref}{lines}</tbody></table></div>'
            f'<div class="fb-rows">{rows}</div></details></section>')
