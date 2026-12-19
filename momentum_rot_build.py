"""The Trading page's "Momentum rotation (paper)" section (momentum_rot.py). Percentages only. Never breaks the page."""
import html as _h

import momentum_rot as M
import trading_layout as L

SECTION_ID = "momentum-rot"


def esc(x):
    return _h.escape(str(x))


def _pct(v, sign=True, d=1):
    if v is None:
        return "—"
    return f"{v * 100:+.{d}f}%" if sign else f"{v * 100:.{d}f}%"


# One plain display name per rule, the same on every page (2026-11-28); the id stays in the details.
NAMES = {"momentum_rot_30": "Momentum 30-day · Dec 4 rules", "momentum_rot_90": "Momentum 90-day · Dec 4 rules"}
EARLY = 10                                      # rules with fewer closed trades sit below the "Too early" divider


def span(r):
    """The record's date span: the first check to the last bar read."""
    eq = (r.get("equity") or {}).get("lane") or []
    return f"from the {M.START_CHECK} close · none yet" if not eq else f"{eq[0][0]} to {eq[-1][0]}"


def ranked(res):
    """(read, early) variant ids: EARLY+ closed trades first, each group by the lane's return, best first, ties to more closed trades."""
    ret = lambda v: res[v]["stats"]["lane"]["ret"]                  # noqa: E731
    key = lambda v: (ret(v) is None, -(ret(v) or 0.0), -res[v]["closed"], v)     # noqa: E731
    vs = [v for v in M.VARIANTS if v in res]
    return sorted([v for v in vs if res[v]["closed"] >= EARLY], key=key), sorted([v for v in vs if res[v]["closed"] < EARLY], key=key)


def started(now=None):
    """True from the first Friday check's close on (the rules are scheduled before it, not running)."""
    import datetime as _dt
    now = now or _dt.datetime.now(_dt.timezone.utc)
    from zoneinfo import ZoneInfo
    close = _dt.datetime.combine(_dt.date.fromisoformat(M.START_CHECK), _dt.time(16), ZoneInfo("America/New_York"))
    return now >= close


def _sh(v):
    return "—" if v is None else f"{v:.2f}"


def _eq(series):
    return "—" if not series else f"{series[-1][1] * 100:.1f}"


def _stats_table(r):
    s, e = r["stats"], r["equity"]
    rows = "".join(
        f'<tr><td><b>{esc(name)}</b></td><td class="num">{_eq(e[key])}</td><td class="num">{_pct(s[key]["ret"])}</td>'
        f'<td class="num">{_pct(s[key]["maxdd"], False)}</td><td class="num">{_sh(s[key]["sharpe"])}</td>'
        f'<td class="num">{s[key]["days"]}</td></tr>'
        for name, key in (("Momentum rotation", "lane"), ("SPY, held", "spy"), ("Random shadow", "random")))
    return ('<div class="tbl"><table class="mom-stats"><tr><th>Book</th><th class="num">Equity (start 100)</th>'
            '<th class="num">Return after costs</th><th class="num">Max drawdown</th><th class="num">Sharpe</th>'
            f'<th class="num">Days</th></tr>{rows}</table></div>')


def _holdings(r):
    if not r["holdings"]:
        return '<p class="sm mut">No holdings yet.</p>'
    rows = "".join(
        f'<tr><td><b>{esc(h["sym"])}</b></td><td>{esc(h["entry"])}</td><td class="num">{h["entry_px"]:.2f}</td>'
        f'<td class="num">{h["last"]:.2f}</td><td class="num">{_pct(h["ret"])}</td></tr>' for h in r["holdings"])
    return ('<div class="tbl"><table><tr><th>Holding</th><th>Bought at the open on</th><th class="num">Entry</th>'
            f'<th class="num">Last close</th><th class="num">Return since</th></tr>{rows}</table></div>')


def _pending(r):
    p = r.get("pending")
    if not p:
        return ""
    sells = ", ".join(p["sells"]) or "none"
    buys = ", ".join(p["buys"]) or "none"
    return f'<p class="sm">Orders for the next open: sell {esc(sells)}; buy {esc(buys)}.</p>'


def _trades(r):
    rows = "".join(
        f'<tr><td><b>{esc(t["sym"])}</b></td><td>{esc(t["entry"])}</td><td>{esc(t["exit"])}</td>'
        f'<td class="num">{_pct(t["ret"])}</td><td>{esc(t.get("why") or "")}</td></tr>'
        for t in sorted(r["trades"], key=lambda t: t["exit"], reverse=True)[:40])
    if not rows:
        return L.fold("Closed trades · none yet", '<p class="sm mut">No trade has closed.</p>')
    return L.fold(f'Closed trades · {len(r["trades"])}',
                  '<div class="tbl"><table><tr><th>Name</th><th>Bought</th><th>Sold</th>'
                  f'<th class="num">Return after costs</th><th>Note</th></tr>{rows}</table></div>')


def _card(v, r):
    b = M.BACKTEST[v]
    v_ = r["verdict"]
    ref = (f'<p class="sm mut"><b>Backtest reference, not part of the record:</b> {b["cagr"] * 100:.1f}% a year · '
           f'{b["maxdd"] * 100:.0f}% max drawdown · Sharpe {b["sharpe"]:.2f} (2016 to Nov 2026, 10 bp a side, '
           f'{b["holdings"]} holdings, the index as it was each day).</p>')
    rule = (f'<p class="sm">{r["label"].capitalize()}: exit when the {M.VARIANTS[v]["exit_days"]}-day return is 0 or below, '
            f'then fill from the names up over every window, best 63-day return first.</p>')
    return (f'<div class="mom-card" id="{esc(v)}"><h3>{esc(NAMES[v])} {L.sig(v_["text"], v_["tone"])}</h3>'
            f'<p class="sm mut">Rule id {esc(v)} · {esc(span(r))}</p>{rule}'
            f'{_stats_table(r)}{ref}{_pending(r)}{_holdings(r)}{_trades(r)}</div>')


def k5_card(state=None):
    """The Kalshi 5 rule's paper twin (momentum_k5.py): the same table as the other rules, on its own universe. "" when unavailable."""
    try:
        import momentum_k5 as K
        state = K.load() if state is None else state
        b, r = K.BACKTEST, state.get("result")
        ref = (f'<b>Replay reference, not part of the record:</b> {b["cagr"] * 100:.1f}% a year · {b["maxdd"] * 100:.0f}% max drawdown · '
               f'Sharpe {b["sharpe"]:.2f} against SPY\'s {b["spy_sharpe"]:.2f} (Jan 2024 to Nov 2026, 10 bp a side, {b["holdings"]} holdings, '
               f'the list of stocks as it stood in Nov 2026).')
        rule = ('The 30-day rule on a smaller list: only S&amp;P 500 stocks that also trade as a stock perp on Kalshi, five holdings. '
                'Exit when the 21-day return is 0 or below, then fill from the names up over every window, best 63-day return first. '
                'This is the paper twin: ideal fills at the stock\'s next open, 10 bp a side. It never skips a name.')
        live = ('<p class="sm"><b>Live in Production:</b> switched on Dec 4, first buys at the Mon Dec 7 open. Its live record is on the '
                'Production page; this card stays the paper twin it is judged against.</p>'
                '<p class="sm"><b>Amended Dec 19, in force from that day:</b> if a check\'s table was missing or stale at the trade-day window, that check\'s '
                'buys run once at the next weekday\'s 9:31 to 9:35 ET window, with the same guards, never more than one day late. '
                'The paper twin still books the trade day\'s open.</p>')
        if not r:
            return (f'<div class="mom-card" id="{esc(K.LANE)}"><h3>{esc(K.NAME)} {L.sig("scheduled", "n")}</h3>'
                    f'<p class="sm mut">Rule id {esc(K.LANE)} · from the {esc(K.START_CHECK)} close · none yet</p>'
                    f'<p class="sm">{rule}</p>{live}<p class="sm mut">{ref}</p></div>')
        v_ = r["verdict"]
        note = state.get("note")
        return (f'<div class="mom-card" id="{esc(K.LANE)}"><h3>{esc(K.NAME)} {L.sig(v_["text"], v_["tone"])}</h3>'
                f'<p class="sm mut">Rule id {esc(K.LANE)} · paper twin · {esc(span(r))}</p><p class="sm">{rule}</p>{live}'
                f'{_stats_table(r)}<p class="sm mut">{ref}</p>{f"<p class=sm>{esc(note)}</p>" if note else ""}'
                f'{_pending(r)}{_holdings(r)}{_trades(r)}</div>')
    except Exception:                                            # noqa: BLE001  the other rules' cards never depend on this one
        return ""


def section(state=None):
    state = M.load() if state is None else state
    res = state.get("results") or {}
    if not res:
        inner = (f'<p class="sm">Two paper rules on the current S&amp;P 500, each against SPY held and a random shadow. '
                 f'The record starts at the {esc(M.START_CHECK)} close; the first fills are at the next open. '
                 f'It places nothing.</p>')
        for v in M.VARIANTS:
            b = M.BACKTEST[v]
            inner += (f'<p class="sm mut"><b>{esc(NAMES[v])}</b> (rule id {esc(v)}) · scheduled, from the {esc(M.START_CHECK)} close · '
                      f'Backtest reference, not part of the record: {b["cagr"] * 100:.1f}% a year · '
                      f'{b["maxdd"] * 100:.0f}% max drawdown · Sharpe {b["sharpe"]:.2f} ({b["holdings"]} holdings, the index as it was each day).</p>')
        inner += k5_card()
        return L.section(SECTION_ID, "Momentum rotation (paper)", "3 rules · starts " + esc(M.START_CHECK), inner)
    read, early = ranked(res)
    cards = "".join(_card(v, res[v]) for v in read)
    if early:
        cards += (f'<p class="sm mut mom-divider"><b>Too early (under {EARLY} closed trades)</b></p>' + "".join(_card(v, res[v]) for v in early))
    note = L.fold("How the record is kept", f"""<div class="note sm">Paper only: it places no order. The universe is the S&amp;P 500 as it stands at each Friday close
(stored with the record). A name is eligible when it is up over the last 756, 252, 126, 63, 21 and 5 trading days. Every Friday
close each holding whose exit-window return is 0 or below is sold, and the empty slots are filled with the eligible names that
have the best 63-day return. Fills are at the Monday open, 10 bp a side, equal-weight slots. SPY is bought at the first fill and
held; the random shadow keeps the same slot count and exit rule but fills random eligible names (seeded, so a replay gives the same
book). The record is replayed from {esc(M.START_CHECK)} on every run from adjusted prices, so a dividend cannot drift an old entry.
Review at {M.REVIEW_TRADES} closed trades or {M.REVIEW_MONTHS} months: it passes only if its Sharpe beats both SPY and its
random shadow; otherwise it stays paper or retires. Last bar read: {esc(state.get("last_bar") or "none yet")}.</div>""", cls="fold trade-method")
    return L.section(SECTION_ID, "Momentum rotation (paper)", f"3 rules · from {esc(M.START_CHECK)}", cards + k5_card() + note)


def safe_section():
    try:
        return section()
    except Exception as exc:                                    # noqa: BLE001
        return (f'<section id="{SECTION_ID}"><h2>Momentum rotation (paper)</h2>'
                f'<p class="sm mut">Section unavailable ({esc(type(exc).__name__)}).</p></section>')


def counts(state=None):
    """(rules running, closed trades) for the Trading page's header tiles."""
    state = M.load() if state is None else state
    res = state.get("results") or {}
    n, closed = len(M.VARIANTS), sum(r.get("closed", 0) for r in res.values())
    try:
        import momentum_k5 as K
        n, closed = n + 1, closed + ((K.load().get("result") or {}).get("closed", 0))
    except Exception:                                            # noqa: BLE001
        pass
    return n, closed
