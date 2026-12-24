"""Renders the Sandbox Tracker ledger into public_site/sandbox.html.

Pure presentation — it reads the ledger and writes a page, and never fetches or grades.
That split is deliberate: the page can always be rebuilt from the ledger, so a rendering
bug can never cost a settled result.
"""

import html
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import fmt
import production
import sandbox_sources as S
import sandbox_track as T
import site_chrome

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public_site", "sandbox.html")

# Below this many settled bets, ROI is noise dressed as a finding. Three lanes in this
# repo have already died from a rate being read without the sample behind it, so the
# board refuses to call a winner until the number can carry the claim.
MIN_N = T.READ_FLOOR

STAMP = {
    "approved": '<span class="sig y">✓ APPROVED</span>',
    "watch":    '<span class="sig w">WATCH</span>',
    "failing":  '<span class="st miss">FAILING</span>',
    "unproven": '<span class="sig n">NO READ</span>',
}

# The board covers two different things now, and one table of fourteen columns would be
# unreadable. Sports are contests between two named sides; the rest are yes/no questions
# with a forecaster on the other side of them.
SPORT_KEYS = [k for k in S.SPORTS if k.startswith("soccer")] + ["tennis", "table_tennis", "boxing", "mma", "nfl", "cricket", "mlb", "nhl_rest", "nhl_pl"]

# Long lists are the part of the page that grows without bound. The first few rows show
# what the list is; the rest sit behind a toggle so the tables that carry the verdicts
# stay near the top.
SHOW_ROWS = 8
MARKET_KEYS = ["climate", "crypto", "economics", "commodities", "finance", "politics",
               "elections"]


def esc(x):
    return html.escape(str(x))


# ASCII http(s) only, scheme case ignored. javascript: and data: are not links.
# Without re.ASCII, IGNORECASE treats the long s (ſ) as s, so "httpſ://" matches.
_SAFE_SCHEME = re.compile(r"^https?://", re.IGNORECASE | re.ASCII)


def safe_href(url, label):
    """Render label as an external link only when url is http or https.

    Contest links come from stored rows. Kalshi ones are built as https at
    render time; every other venue keeps the url it was logged with, and that
    stored value is not checked when it is written. Trim, then allow only an
    ASCII http:// or https://. Anything else — javascript: (including a tab or
    newline inside the word), data:, a scheme-relative url, an entity-encoded
    scheme, or a non-ASCII lookalike — is the escaped label with no href. The
    url is escaped too, so a quote in it cannot open a new attribute, and an
    external link does not leak the referrer.
    """
    text = esc(label)
    href = str("" if url is None else url).strip()
    if not _SAFE_SCHEME.match(href):
        return text
    return (f'<a href="{esc(href)}" target="_blank" rel="noopener noreferrer">'
            f"{text}</a>")


def pct(x, digits=1, sign=False):
    return fmt.pct(x, digits=digits, sign=sign)


def money(x):
    return fmt.money(x)


def cls(x):
    """Colour for a whole-dollar figure. A value that rounds to $0 is neutral."""
    return fmt.tone(x, spec=",.0f", scale=1)


def _pct_span(x, digits=1, thin=False):
    """A percent with a colour class that follows the displayed digits."""
    if x is None:
        return '<span class="mut">—</span>'
    klass = "mut" if thin else fmt.tone(x, spec=f".{digits}f", scale=100)
    return f'<span class="{klass}">{pct(x, digits=digits, sign=True)}</span>'


def _td_num(inner, digits, extra=""):
    """A numeric cell. data-v is the displayed number, escaped, never the raw text."""
    classes = "num" + (f" {extra}" if extra else "")
    if digits is None:
        return f'<td class="{classes}">{inner}</td>'
    return f'<td class="{classes}" data-v="{esc(digits)}">{inner}</td>'


def _price_cell(price):
    return _td_num(fmt.cents(price), fmt.shown_cents_digits(price))


def _money_cell(pnl, stake=100.0):
    """A settled bet's result as a return on its stake (public pages show percentages, never a money amount)."""
    extra = cls(pnl) if pnl is not None else ""
    if pnl is None:
        return _td_num("—", None, extra)
    return _td_num(fmt.pct_of_stake(pnl, stake), f"{pnl / stake * 100:.1f}", extra)


def _edge_cell(edge, digits=1):
    if edge is None:
        return '<td class="num"><span class="mut">pick</span></td>'
    return _td_num(_pct_span(edge, digits), fmt.shown_digits(edge, spec=f".{digits}f", scale=100))


def _row_id(q):
    return f' data-id="{esc(q.get("id") or "")}"'


def _side(q):
    if q.get("pick") == "a":
        return q.get("side_a")
    if q.get("pick") == "b":
        return q.get("side_b")
    return "Draw"


def _source_label(q):
    """The rule's display name on a ledger row, with its scope where the name is shared."""
    return S.scoped_rule(q["source"], q.get("sport"))




def _coverage_signal(cell):
    """The count feed_health can test, or None when the cell is not a signal.

    An int is the shape stored before offered-row counts. A dict uses the picks.
    An empty offer returns None, so an empty board does not mark the feed dark.
    A bare int 0 is unchanged, so a stored ledger still flags the way it did.
    """
    if isinstance(cell, dict):
        if int(cell.get("offered") or 0) == 0:
            return None
        return int(cell.get("picked") or 0)
    return cell


def dark_feeds(d):
    """[(source, label, reason)] for every connected source whose feed could not be read on
    the last run. The reason is the adapter's own ("down: ..." in feed_status) or "" when
    the verdict came from empty counts across every sport the source covers. The rule
    feed_health prints, as data, so the Control Center can list the same feeds.

    One definition: sandbox_track.broken_feeds, which data/status.json also writes."""
    return [(item["source"], item["label"], item["reason"]) for item in T.broken_feeds(d)]


def feed_health(d):
    """Name any connected source whose feed could not be READ on the last run.

    A source that could not be fetched and a source with nothing to say produce the same
    empty row, and the board would keep reporting "no bets" for weeks without anyone
    knowing why. So this separates the two.

    Where an adapter reports whether its pages loaded (the tipster sites), that is used:
    a page that loaded is healthy even with no usable tip. The first version counted
    matched calls instead, and flagged Oddspedia as broken on a day its page loaded fine
    carrying two tips on opposite sides of one match — which the consensus rule rightly
    turns into no call at all.

    Sources that report no status fall back to counts, flagged only when empty across
    EVERY sport they cover: a single quiet sport is just an empty fixture list, and
    warning about that would train the reader to ignore this line.
    """
    dark = [f"{label} ({reason})" if reason else label for _name, label, reason in dark_feeds(d)]
    if not dark:
        return ""
    return (f'<div class="note warn"><b>Feed check:</b> '
            f'{esc(", ".join(dark))} could not be read on the last run. That is a broken '
            f'feed, not an absence of opinion — until it is fixed, the row below '
            f'understates that source rather than describing it.</div>')


def sport_matrix(d, keys=None):
    """Source x sport: ROI where there is enough settled to say, sample size always shown.

    `d` is the filtered page copy. This is a cross-lane total, so a removed
    lane's bets are not a cell.

    This is the board's answer to the actual question. A single blended ROI per source
    hides the thing that matters — a tipster can be strong at one sport and hopeless at
    another — and rows are grouped by kind because tipsters, models and markets are
    staked differently and are not comparable on turnover.
    """
    keys = keys or list(S.SPORTS)
    head = "".join(f'<th class="num">{esc(S.SPORTS[k])}</th>' for k in keys)
    ncols = 2 + len(keys)
    # Every connected kind must appear in exactly one group, or the source silently
    # vanishes from the board — which is what happened to the weather forecaster and the
    # spot baseline the first time they published.
    groups = [("Tipsters", ("Tipster site",)),
              ("Forecasters", ("Forecaster", "Baseline")),
              ("Models and books", ("Statistical model", "Sportsbook", "Sportsbook consensus")),
              ("Rules", ("Rule",)),
              ("Prediction markets", ("Prediction market",))]
    out = []
    for title, kinds in groups:
        names = [n for n, m in S.SOURCES.items() if m["connected"] and m["kind"] in kinds
                 and any(k in m["sports"] for k in keys)]
        if not names:
            continue
        out.append(f'<tr class="grp"><td colspan="{ncols}">{esc(title)}</td></tr>')
        for name in sorted(names, key=lambda n: S.SOURCES[n]["label"]):
            meta = S.SOURCES[name]
            cells = []
            for sport in keys:
                if sport not in meta["sports"]:
                    cells.append('<td class="num mut">·</td>')
                    continue
                s = T.score(d, sport=sport)[name]
                if not s["settled"]:
                    pend = s["bets"]
                    cells.append(f'<td class="num mut">{("%d open" % pend) if pend else "—"}</td>')
                    continue
                thin = s["settled"] < MIN_N
                klass = "mut" if thin else fmt.tone(s["roi"], spec=".1f", scale=100)
                tick = (' <span class="pos">✓</span>'
                        if T.assess(d, name, sport)["status"] == "approved" else "")
                cells.append(f'<td class="num"><span class="{klass}">{pct(s["roi"], sign=True)}</span>'
                             f'{tick}<div class="sm mut">n={s["settled"]}</div></td>')
            tot = T.score(d)[name]  # lifetime, across every domain
            tot_roi = (f'<span class="{fmt.tone(tot["roi"], ".1f", 100) if tot["settled"] >= MIN_N else "mut"}">'
                       f'{pct(tot["roi"], sign=True)}</span>' if tot["settled"]
                       else '<span class="mut">—</span>')
            out.append(f"""<tr><td><b>{esc(meta['label'])}</b></td>{''.join(cells)}
<td class="num">{tot_roi}<div class="sm mut">n={tot['settled']}</div></td></tr>""")
    return f"""<div class="tbl"><table>
<tr><th>Source</th>{head}<th class="num">All</th></tr>
{''.join(out)}</table></div>"""


def vs_price(d, name, sport=None):
    """Wins, and the wins the PRICES implied. Returns (won, expected) or None.

    At these sample sizes this says more than ROI does. Each backed price is the
    market's own probability that the bet lands, so adding them up gives the number of
    winners a source should have had by luck alone. Beating the price is the whole test;
    a hot ROI on heavy favourites is not an edge.
    """
    rows = [q for q in T.bet_rows(d) if q["source"] == name
            and q["status"] in ("won", "lost") and not T.climate_excluded(q)
            and (sport is None or q["sport"] == sport)]
    if not rows:
        return None
    return sum(1 for q in rows if q["status"] == "won"), sum(q["price"] for q in rows)


def leaderboard(scores, d):
    """One row per source. `d` and `scores` are the filtered page copy.

    A removed lane's bets are not in this total, even when the source still
    has a kept sport.
    """
    rows = []
    for name, s in sorted(scores.items(),
                          key=lambda kv: (kv[1]["connected"], kv[1]["settled"]), reverse=True):
        if not s["connected"]:
            continue
        thin = s["settled"] < MIN_N
        roi = (f'<span class="{fmt.tone(s["roi"], ".1f", 100)}">{pct(s["roi"], sign=True)}</span>'
               if s["roi"] is not None and not thin
               else f'<span class="mut">{pct(s["roi"], sign=True)}</span>')
        # The verdict IS the stamp: "profitable" on its own was a hot ROI with nothing
        # behind it. Sources that never bet (Polymarket, the spine) carry no stamp.
        verdict = (STAMP[T.assess(d, name)["status"]] if s["bets"]
                   else '<span class="mut sm">price only</span>')
        a = T.assess(d, name) if s["bets"] else None
        vb_cell = "—"
        if a and a["base_roi"] is not None:
            gap = a["own_roi"] - a["base_roi"]
            kind = a["criteria"][2][3].split(" back the ")[-1]
            vb_cell = (f'<span class="{"mut" if thin else fmt.tone(gap, ".1f", 100)}">'
                       f'{pct(gap, digits=1, sign=True).replace("%", "pp")}</span>'
                       f'<div class="sm mut">v back the {esc(kind)} (control): {pct(a["base_roi"], sign=True)}</div>')
        vp = vs_price(d, name)
        vp_cell = "—"
        if vp:
            won, exp = vp
            vp_cell = (f'{won} v {exp:.1f}<div class="sm mut">'
                       f'{"+" if won - exp >= 0 else ""}{won - exp:.1f}</div>')
        rows.append(f"""<tr>
<td><b>{esc(s['label'])}</b><div class="mut sm">{esc(s['kind'])} · {esc(s['site'])}</div></td>
<td class="num">{s['quotes']:,}</td><td class="num">{s['bets']:,}</td>
<td class="num">{s['settled']:,}</td>
<td class="num">{pct(s['hit']) if s['hit'] is not None else '—'}</td>
<td class="num">{vp_cell}</td>
<td class="num">{roi}</td>
<td class="num">{vb_cell}</td>
<td class="num">{close_cell(a)}</td>
<td class="num {cls(s['pnl'])}">{fmt.pct_of_stake(s['pnl'], s['staked']) if s['staked'] else '—'}</td>
<td class="num">{f"{s['brier']:.4f}" if s['brier'] is not None else '—'}</td>
<td>{verdict}</td></tr>""")
    return "\n".join(rows)


def stamp_ledger(full, name):
    """The full ledger minus this source's own removed rows.

    A kept source has none, so its stamp row is the number main shows. Another
    source's removed rows stay, which is what keeps that baseline on main's
    number. This source's removed lanes and sports do not count in its row.
    """
    def drop(q):
        return q.get("source") == name and S.removed_row(q)

    out = dict(full)
    out["quotes"] = [q for q in (full.get("quotes") or []) if not drop(q)]
    if "_archive" in full:
        out["_archive"] = [q for q in (full.get("_archive") or []) if not drop(q)]
    return out


def source_retired(name):
    """True when a source runs no scope any more and every one it covered is retired."""
    m = S.SOURCES[name]
    return not m["sports"] and bool(m.get("retired_sports") or m.get("retired"))


def _own_ledger_label(name):
    """The label of a lane that keeps its own ledger (Superpack), for the stamp table."""
    try:
        import superpack as SPK
        return SPK.LABEL if name == SPK.LANE else name
    except Exception:                                           # noqa: BLE001
        return name


def archived_tabs_html():
    """The archived sport tabs' entry (tab_activity, 2026-11-05). Never breaks the page."""
    try:
        import tab_activity
        return tab_activity.archive_html()
    except Exception as exc:                                    # noqa: BLE001
        return f'<section id="archived-tabs"><p class="sm mut">Archived tabs unavailable ({esc(type(exc).__name__)}).</p></section>'


def own_ledger_judged():
    """[(name, assess)] for the lanes that keep their own ledger and sit in the stamp table: Superpack (2026-11-05),
    its entries judged on the same criteria as Sandbox-ledger quotes. Read by the page build only, so a table built
    from a test ledger holds that ledger alone."""
    try:
        import superpack as SPK
        return [(SPK.LANE, T.assess({"quotes": SPK.quotes(SPK.load())}, SPK.LANE))]
    except Exception:                                           # noqa: BLE001
        return []


def approval_table(d, scores, full=None, extra=()):
    """Every betting source against every criterion, so a stamp can be checked, not trusted.

    `scores` decides who has a row, from the filtered page copy. Each row is
    judged on `full` minus that source's own removed rows. A kept source has
    none, so its numbers are main's. A source that also had a removed sport
    is judged without those bets. A reset lane is judged only on bets logged
    since the tour clock, so a kept-tour bet from before that clock is not
    its stamp. A source reset on every sport it covers (S.source_reset_since) is
    judged from that clock the same way. pm_combo4 is not a reset lane.
    """
    full = d if full is None else full
    head = "".join(f'<th>{esc(label)}</th>' for _k, label, _p, _d in
                   T.assess(d, "__none__")["criteria"])
    rows = []
    order = {"approved": 0, "watch": 1, "failing": 2, "unproven": 3}
    judged = []
    for name, s in scores.items():
        if not (s["connected"] and name not in S.REMOVED_SOURCES
                and (s["bets"] or name in S.TENNIS_FAV_RESET)):
            continue
        # A source reset on every sport it covers is stamped from that clock too
        # (S.source_reset_since): Oddspedia's cricket record restarts, so its stamp does.
        since = S.tour_clock_since(source=name) or S.source_reset_since(name)
        judged.append((name, T.assess(stamp_ledger(full, name), name, since=since)))
    # Own-ledger lanes judged on the same criteria (the page passes Superpack's, own_ledger_judged()).
    judged += list(extra)
    for name, a in sorted(judged, key=lambda kv: (order[kv[1]["status"]], -kv[1]["n"])):
        cells = "".join(
            f'<td><span class="{"pos" if passed else "neg"}">{"✓" if passed else "✗"}</span>'
            f'<div class="sm mut">{esc(detail)}</div></td>'
            for _k, _l, passed, detail in a["criteria"])
        # A source retired on every scope it covered keeps its row (its record is still judged),
        # tagged so it does not read as a live lane (2026-11-04, Olu).
        tag = ' <span class="sig n" data-retired>RETIRED</span>' if name in S.SOURCES and source_retired(name) else ""
        label = S.SOURCES[name]["label"] if name in S.SOURCES else _own_ledger_label(name)
        rows.append(f'<tr><td><b>{esc(label)}</b>{tag}</td>'
                    f'<td>{STAMP[a["status"]]}</td>{cells}</tr>')
    return f"""<div class="tbl"><table>
<tr><th>Source</th><th>Stamp</th>{head}</tr>
{''.join(rows)}</table></div>"""


# Sports whose blind-baseline row comes off the Sandbox, decided by hand on 2026-10-05.
#
# A blind strategy is the bar a CHOICE has to clear. The five lanes taken off on
# 2026-10-04 were the last choosers in boxing and MMA, but their baseline rows went on
# rendering, because the VENUES still cover those sports and the contests stay in the
# ledger. What was left read as a lane in its own right -- "MMA, back the favourite,
# +20.8%, +$436" on a research page -- when it is the favourite-longshot bias, already
# priced, with nothing being tested against it. That is the exact misreading that
# eliminated the OLBG boxing pair, which tied its blind rule to the decimal.
#
# A HAND-KEPT LIST, not a rule derived from the registry or the ledger, because every
# general version of this was wrong. Keying on source KIND keeps boxing, since
# polymarket_us is a "Prediction market" and reads as a lane. Keying on the LEDGER drops
# bare soccer, whose only choosers are two MLS bands and a draw band that have never
# fired -- connected and waiting for Kalshi to list a market, not gone, and nothing in
# the ledger can tell WAITING from GONE. A registry rule then also takes table tennis,
# MLB and NHL Rest, which is a wider change than was asked for and contradicts the
# deliberate choices already pinned in test_tip_lanes_removed: boxing and MMA keep their
# venue sweep and their coverage row, like NHL Puck line, and table tennis keeps a
# baseline row whenever the full ledger holds its contests.
#
# So this is a judgement call written down as one. Records stay on file either way, and a
# sport comes off this list the day a chooser is registered in it again.
BASELINE_HIDDEN = ("boxing", "mma")


def judges_nothing(sport):
    """True when this sport's blind baseline has nothing left to judge (BASELINE_HIDDEN)."""
    return sport in BASELINE_HIDDEN


def baseline_table(d):
    """The blind strategies, per sport — the bar every source's choices have to clear.

    `d` is the filtered page copy. A contest that only a removed lane quoted
    is not a row here, and neither is a sport with no kept rule to judge
    (judges_nothing). A kept lane's own baseline is a different number, read
    from the full ledger on that lane's row.
    """
    rows = []
    for sport in SPORT_KEYS:
        if judges_nothing(sport):
            continue
        b = T.baselines(d, sport)
        for kind, label in (("favourite", "Back the favourite"),
                            ("underdog", "Back the underdog"), ("draw", "Back every draw")):
            r = b[kind]
            if not r["n"]:
                continue
            rows.append(f"""<tr><td>{esc(S.SPORTS[sport])}</td><td><b>{label}</b></td>
<td class="num">{r['n']}</td><td class="num">{r['won']} v {r['expected']:.1f}</td>
<td class="num"><span class="{fmt.tone(r['roi'], '.1f', 100) if r['n'] >= MIN_N else 'mut'}">{pct(r['roi'], sign=True)}</span></td>
<td class="num {cls(r['pnl'])}">{fmt.pct_of_stake(r['pnl'], 100.0 * r['n'])}</td></tr>""")
    if not rows:
        return '<div class="note">No settled contests yet.</div>'
    return f"""<div class="tbl"><table>
<tr><th>Sport</th><th>Blind strategy</th><th class="num">Contests</th>
<th class="num">Won v priced</th><th class="num">ROI</th><th class="num">Return</th></tr>
{''.join(rows)}</table></div>"""


def pinnacle_table(d):
    """The Pinnacle-versus-venue rule, on contests nothing else covers and on the rest."""
    rows = []
    for label, flag in (("Contests nothing else covers", True), ("Contests others also cover", False)):
        qs = [q for q in d["quotes"] if q["source"] == "pinnacle" and q.get("uncovered") is flag
              and q["status"] != "void" and not T.climate_excluded(q)]
        bets = [q for q in qs if q["bet"]]
        done = [q for q in bets if q["status"] in ("won", "lost")]
        priced = [q for q in bets if q.get("status") == "settled" and q.get("result") == "price"]
        won = sum(1 for q in done if q["status"] == "won")
        pnl = sum(q["pnl"] for q in done) + sum(q["pnl"] for q in priced)
        exp = sum(q["price"] for q in done)
        edges = [q["edge"] for q in qs if q.get("edge") is not None]
        rows.append(f"""<tr><td><b>{label}</b></td><td class="num">{len(qs)}</td>
<td class="num">{len(bets)}</td><td class="num">{len(done)}</td>
<td class="num">{f"{won} v {exp:.1f}" if done else "—"}</td>
<td class="num"><span class="{fmt.tone(pnl / ((len(done) + len(priced)) * T.STAKE), '.1f', 100) if (done or priced) and len(done) + len(priced) >= MIN_N else 'mut'}">{pct(pnl / ((len(done) + len(priced)) * T.STAKE), sign=True) if done or priced else '—'}</span></td>
<td class="num mut">{f"{max(edges)*100:+.1f}pp" if edges else "—"}</td></tr>""")
    ou = (d.get("meta") or {}).get("odds_api") or {}
    spent = ", ".join(f"{x['key']} ({x['uncovered']} uncovered)" for x in ou.get("spent_on", [])) or "none"
    retired = ", ".join(ou.get("retired") or []) or "none"
    return f"""<div class="tbl"><table>
<tr><th>Pinnacle v venue</th><th class="num">Quotes</th><th class="num">Bets</th>
<th class="num">Settled</th><th class="num">Won v priced</th><th class="num">ROI</th>
<th class="num">Largest gap</th></tr>
{''.join(rows)}</table></div>
<div class="note">Pinnacle's de-vigged probability against the venue's ask, backed only where it
beats the ask by {int(T.EDGE_MIN*100)}pp or more. Credits are spent where nothing else looks: every run
ranks the sports by how many listed contests have no tipster, model or book, and spends its
paced share of the month's credits from the top, and only on sport keys with at least one
uncovered contest. A sport stops getting paid calls once Pinnacle has {S.PINNACLE_RETIRE_N} quotes
there without one reaching the {int(T.EDGE_MIN*100)}pp edge — its venue already prices like Pinnacle
(retired now: {esc(retired)}). Unspent credits stay in the
balance for later runs. Lines more than {S.PINNACLE_MAX_AGE_MIN} minutes old
are skipped ({ou.get('stale', 0)} last run). Last run's paid calls: {esc(spent)}.</div>"""


def coverage_table(cov):
    """Sport x source grid of what each feed actually returned on the last run."""
    names = [n for n, m in S.SOURCES.items()
             if m["connected"] and n not in S.REMOVED_SOURCES]
    head = "".join(f'<th class="num">{esc(S.SOURCES[n]["label"].split(" (")[0])}</th>'
                   for n in names)
    rows = []
    for sport, label in S.SPORTS.items():
        # A sport leaves this table when its venue listings stop being swept:
        # table tennis and MLB, then boxing, MMA and NHL · Rest on 2026-10-05 with
        # the five lanes taken off the day before. Every other sport stays,
        # including one whose only lane is already gone (NHL · Puck line) and the
        # ones no source lists (Economics, Finance, Politics, Elections).
        if sport in S.REMOVED_SPORTS or sport in S.REMOVED_VENUE_SPORTS or sport == "nhl_rest":
            continue
        cells = []
        for n in names:
            v = (cov.get(sport) or {}).get(n)
            if sport not in S.SOURCES[n]["sports"] or (n, sport) in S.REMOVED_LANES:
                cells.append('<td class="num mut">n/a</td>')
            elif isinstance(v, dict) and "offered" in v:
                picked = int(v.get("picked") or 0)
                offered = int(v.get("offered") or 0)
                cls = "neg" if picked == 0 else "pos"
                cells.append(f'<td class="num {cls}">{picked:,} of {offered:,}</td>')
            elif v is None:
                cells.append('<td class="num neg">—</td>')
            elif v == 0:
                cells.append('<td class="num neg">0</td>')
            else:
                cells.append(f'<td class="num pos">{v:,}</td>')
        rows.append(f"<tr><td><b>{esc(label)}</b></td>{''.join(cells)}</tr>")
    return f"""<div class="tbl"><table>
<tr><th>Sport</th>{head}</tr>
{''.join(rows)}</table></div>"""


def off_record(q, st):
    """True for a bet the pages do not count: a retired rule's, or one logged before its rule's
    reset. Recently settled sends these to the archive (2026-10-13, by Olu) so the feed never
    mixes an old rule's results with the record beside it; the archive keeps every bet.
    """
    meta = S.SOURCES.get(q.get("source")) or {}
    if q.get("sport") in (meta.get("retired_sports") or {}):
        return True
    if meta.get("retired") and not meta.get("connected"):
        return True
    since = T.record_since(((st or {}).get("pairs") or {}).get(f"{q.get('source')}|{q.get('sport')}"))
    return bool(since) and str(q.get("logged") or "") < since


def open_rows(d, limit=None):
    """Running bets, soonest first. One flat table: Contest, then Price."""
    live = [q for q in d["quotes"] if q["status"] == "open" and q["bet"]
            and not T.climate_excluded(q) and not S.removed_row(q)]
    live.sort(key=lambda q: (q.get("start") or "", q.get("sport") or "", str(q.get("id") or "")))
    out = []
    for q in (live[:limit] if limit else live):
        out.append(f"""<tr{_row_id(q)}><td>{safe_href(S.market_url(q), S.position_label(q))}</td>
{_price_cell(q.get('price'))}
<td>{esc(S.SPORTS.get(q['sport'], q['sport']))}</td>
<td><b>{esc(_side(q))}</b></td>
<td>{esc(_source_label(q))}</td>
{_open_date_cell(q)}</tr>""")
    return "\n".join(out), len(live)


_HIST = ("won", "lost", "void", "settled")


def _badge(q):
    """(css class, label). A price payout is not painted as a win, a loss, or a void."""
    if q.get("result") == "price":
        return "price", "NO RESULT"
    return q.get("status") or "", str(q.get("status") or "").upper()


def _day_summary(qs):
    # A void stays in the list and adds nothing (its P/L is 0). A city-day
    # repeat keeps its original P/L, so it has to be left out of the sum.
    counted = [q for q in qs if not T.climate_excluded(q)]
    won = sum(1 for q in counted if q["status"] == "won")
    n = sum(1 for q in counted if q["status"] in ("won", "lost"))
    n_price = sum(1 for q in counted if q.get("result") == "price")
    pl = sum(q["pnl"] for q in counted)
    extra = f" · {n_price} no result" if n_price else ""
    return won, n, extra, pl


def _cityday_repeat(q):
    """A repeat city-day quote. A void is not one, even with a stale flag.

    load() clears excluded='nws_cityday' on voids. A caller that skips load
    can leave the flag in place. That row is still a void: it stays on the
    settled pages and in the void count, and out of the city-day count.
    """
    return T.climate_excluded(q) and q.get("status") != "void"


def settled_rows(d, limit=None):
    """Settled bets, newest first. One flat table: Contest, then P/L."""
    done = [q for q in T.bet_rows(d) if q["status"] in _HIST and q["bet"]
            and not _cityday_repeat(q) and not S.removed_row(q)]
    done.sort(key=lambda q: (q.get("settled") or "", str(q.get("id") or "")), reverse=True)
    out = []
    for q in (done[:limit] if limit else done):
        klass, label = _badge(q)
        out.append(f"""<tr{_row_id(q)}><td>{esc(S.position_label(q))}</td>
{_money_cell(q.get('pnl'), float(q.get('stake') or 100.0))}
<td>{esc(S.SPORTS.get(q['sport'], q['sport']))}</td>
<td>{esc(_side(q))}</td>
<td>{esc(_source_label(q))}</td>
<td><span class="st {klass}">{esc(label)}</span></td>
{_price_cell(q.get('price'))}
<td class="mut">{esc(_settled_day(q))}</td></tr>""")
    return "\n".join(out), len(done)


LIVE_HEAD = ('<tr><th>Contest</th><th class="num">Price</th><th>Sport</th>'
             '<th>Backing</th><th>Source</th><th>Starts</th></tr>')
HIST_HEAD = ('<tr><th>Contest</th><th class="num">Return</th><th>Sport</th><th>Backed</th>'
             '<th>Source</th><th>Status</th><th class="num">Price</th><th>Settled</th></tr>')


# Recently settled is this many America/Chicago calendar days, ending on the build date.
RECENT_DAYS = 7


def _settled_day(q):
    """When the bet settled, as 'Oct 6, 6:00 PM CT', or a placeholder if it cannot be read."""
    try:
        return fmt.when(q.get("settled"))
    except (TypeError, ValueError, OverflowError, OSError):
        return "—"


def _open_date_cell(q):
    """Start on a running row, as 'Oct 9, 8:50 AM CT'. A quote that stored a
    calendar day and no clock shows 'Oct 9'. A missing or unreadable date is
    the same dash the settled tables use. Its data-v is empty, which a
    numeric sort leaves last; a readable one sorts by its instant.
    """
    start = q.get("start")
    if isinstance(start, str) and start.strip():
        try:
            # The sort key is the Chicago minute, the same calendar the text
            # and the day-only fallback use, so a late evening never sorts
            # onto the next day.
            local = fmt.chicago(start.strip())
            return (f'<td class="mut" data-v="{local.strftime("%Y%m%d%H%M")}">'
                    f'{esc(fmt.when(local))}</td>')
        except (TypeError, ValueError, OverflowError, OSError):
            pass
    raw = q.get("date")
    text = raw.strip() if isinstance(raw, str) else ""
    if not text:
        return '<td class="mut" data-v="">—</td>'
    try:
        if len(text) == 10:
            day = datetime.strptime(text, "%Y-%m-%d").date()
            shown = f"{fmt._MONTHS[day.month - 1]} {day.day}"
        else:
            instant = fmt.chicago(text)
            day = instant.date()
            shown = fmt.when(text)
    except (TypeError, ValueError, OverflowError, OSError):
        return '<td class="mut" data-v="">—</td>'
    return f'<td class="mut" data-v="{day.strftime("%Y%m%d")}0000">{esc(shown)}</td>'


def _chicago_today(now):
    return fmt.chicago(now).date()


def _is_recent(q, today):
    """True when the settled Chicago date is one of the last RECENT_DAYS, including today."""
    try:
        day = fmt.chicago(q.get("settled")).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return False
    return 0 <= (today - day).days < RECENT_DAYS


def partition_settled(d, now, st=None):
    """(recent, older) settled bets. Recent is the last 7 Chicago dates through `now`.

    With `st`, a recent bet the pages do not count (off_record: a retired rule's, or one from
    before its rule's reset) goes to `older`, so Recently settled is only the current rules
    and every settled bet is still on exactly one page.

    Every settled bet that still counts is in exactly one of the two lists. The
    list is the live quotes plus archived bets (one row per id; compact price
    rows are not bets). A repeat city-day quote is in neither. A void is not a
    repeat, so a stale city-day flag does not remove it. A timestamp that cannot
    be placed on the Chicago calendar is older, so it still appears on an archive
    page. Removed rows are left out. Refused tours and eliminated pairs are
    filtered by the caller, the same way they were before the archive was read.
    """
    today = _chicago_today(now)
    done = [q for q in T.bet_rows(d) if q["status"] in _HIST and q["bet"]
            and not _cityday_repeat(q) and not S.removed_row(q)]
    done.sort(key=lambda q: (q.get("settled") or "", str(q.get("id") or "")), reverse=True)
    recent, older = [], []
    for q in done:
        current = st is None or not off_record(q, st)
        (recent if current and _is_recent(q, today) else older).append(q)
    return recent, older


def week_slug(q):
    """ISO week of the Chicago settled date, 'YYYY-Www'. Undated if it will not parse."""
    try:
        day = fmt.chicago(q.get("settled")).date()
    except (TypeError, ValueError, OverflowError, OSError):
        return "undated"
    iso = day.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def archive_groups(older):
    """{slug: [quotes]} for bets that are not on the main page."""
    groups = {}
    for q in older:
        groups.setdefault(week_slug(q), []).append(q)
    return groups


def _week_order(slugs):
    dated = sorted((s for s in slugs if s != "undated"), reverse=True)
    if "undated" in slugs:
        dated.append("undated")
    return dated


def _tools(placeholder, label, view=False):
    """Search box, and on the first card-capable table the Cards | Table control."""
    toggle = site_chrome.VIEW_TOGGLE if view else ""
    return (f'<div class="table-tools">{toggle}<input class="flt" type="search" '
            f'placeholder="{esc(placeholder)}" aria-label="{esc(label)}"></div>')


def _sortable(head, rows):
    return f'<div class="tbl"><table class="sortable">{head}{rows}</table></div>'


def _archive_links(groups, prefix):
    items = []
    for slug in _week_order(groups):
        n = len(groups[slug])
        label = "Undated" if slug == "undated" else slug
        items.append(
            f'<li><a href="{esc(prefix + slug + ".html")}">{esc(label)}</a>'
            f' <span class="mut">· {n:,} settled</span></li>')
    return '<ul class="weeks">' + "".join(items) + "</ul>" if items else ""


def collapse(rows_html, head, total, noun):
    """The first SHOW_ROWS rows in the open, the rest behind a toggle.

    Group header rows (class="grp") travel with the rows they introduce and do not count
    toward the limit, so a header is never left stranded above an empty table.
    """
    # Split on row tags: each row template spans several lines of source.
    rows = [r for r in re.split(r"(?=<tr[\s>])", rows_html) if r.strip()]
    grp = 'class="grp"'
    shown, hidden, real = [], [], 0
    for r in rows:
        if grp not in r:
            real += 1
        (shown if real <= SHOW_ROWS else hidden).append(r)
    # A header whose rows all fell into the hidden part belongs with them.
    while shown and grp in shown[-1]:
        hidden.insert(0, shown.pop())
    table = f'<div class="tbl"><table>{head}{"".join(shown)}</table></div>'
    if not hidden:
        return table
    n_hidden = sum(1 for r in hidden if grp not in r)
    n_listed = sum(1 for r in rows if grp not in r)
    extra = f" — the latest {n_listed} of {total:,}" if total > n_listed else ""
    return (table + f'<details class="more"><summary>Show {n_hidden} more {noun}{extra}'
            f'</summary><div class="tbl"><table>{head}{"".join(hidden)}</table></div>'
            f'</details>')


def unconnected_rows(d=None):
    out = []
    for name, m in S.SOURCES.items():
        if m["connected"] or name in S.REMOVED_SOURCES or m.get("retired"):
            continue
        rec = ""
        if m.get("retired") and d is not None:
            n = sum(1 for q in T.bet_rows(d) if q["source"] == name
                    and q["status"] in ("won", "lost") and not T.climate_excluded(q))
            rec = f'<div class="sm">{n} settled bets kept on record</div>'
        why = (f'<b class="neg">Retired</b> {esc(m["retired"])}' if m.get("retired") else esc(m["note"]))
        out.append(f"""<tr><td><b>{esc(m['label'])}</b>
<div class="mut sm">{esc(m['kind'])} · {esc(m['site'])}</div>{rec}</td>
<td class="mut">{why}</td></tr>""")
    return "\n".join(out)


def pair_status(d, st, name, sport):
    """(group, sandbox record, QA-entry record, open bets, last logged) for one (source, sport)."""
    pair = (st.get("pairs") or {}).get(f"{name}|{sport}") or {}
    # The pair's own clock, carried into entry_since when it was moved by hand.
    since = T.record_since(pair)
    # JUDGED ON THE US EXCHANGES ONLY — the bets that could ever reach Production. The whole
    # record includes the retired polymarket.com venue, and ranking on it showed Covers MLB as
    # working at +8.3% after fees when its exchange record was -22.1%: a pair can look ready on
    # bets that were never tradeable. The whole record is kept alongside, as context.
    a = T.assess(d, name, sport, since=since, venues=T.TRADEABLE_VENUES)
    whole = T.assess(d, name, sport, since=since)
    a = dict(a, whole_n=whole["n"], whole_roi=whole["roi"])
    qa = a
    mine = [q for q in T.bet_rows(d) if q["source"] == name and q["sport"] == sport
            and not S.tennis_refused_row(q)]
    open_n = sum(1 for q in mine if q["status"] == "open" and not T.climate_excluded(q))
    last = max((str(q.get("logged") or "") for q in mine), default="")
    if not a["n"]:
        # A reset with nothing counted yet stays Waiting. Dropping the row would
        # hide the lane for having no entries. A tour-clock reset is one; so is a
        # stage row carrying a reset note (sandbox_track.PAIR_RESETS).
        reset_empty = (S.tour_clock_since(since=T.record_since(pair)) is not None
                       or bool(pair.get("reset")))
        group = "waiting" if open_n or reset_empty else None
    elif a["n"] >= MIN_N:
        group = "working" if (a["roi"] or 0) > 0 and a["z"] > 0 else "failing"
    else:
        group = "leaning" if (a["roi"] or 0) > 0 and a["z"] > 0 else "behind"
    return group, a, qa, open_n, last, pair


# ------------------------------------------------------------------ the page's verdicts
# One plain word per pair instead of a z score. The numbers stay on the row; the word says
# what they add up to, on the same floor the ladder uses (MIN_N settled bets to read).
# The words are sport_page.VERDICT_WORDS (one vocabulary on every page; the
# badge is sport_page.verdict_badge). This table keeps the sort order and chip.
VERDICTS = {                     # key -> (label, chip class, sort order)
    "proven":    ("Proven", "y", 0),
    "working":   ("Working", "y", 1),
    "promising": ("Promising", "w", 2),
    "behind":    ("Behind", "n", 3),
    "early":     ("Too early", "n", 4),
    "noedge":    ("No edge", "x", 5),
    "waiting":   ("Too early", "n", 6),
    "removed":   ("Removed from Production", "x", 5),
    "nobets":    ("Too early", "n", 7),
    "retired":   ("Retired", "x", 8),
    "build_fail": ("Fails BUILD", "x", 5),
}
EARLY_N = 10      # under this, even a lean is not worth a word: 1-0 is not "promising"


def verdict(a):
    """proven / working / no edge at MIN_N+ settled; promising / behind from EARLY_N; early below.

    When the row carries BUILD sub-periods, a fail is build_passes and nothing else.
    A row without them is the live record, unchanged.
    """
    blocks = a.get("build_subperiods")
    if blocks is not None and not S.build_passes(blocks):
        return "build_fail"
    if not a["n"]:
        return "waiting"
    if a["n"] < EARLY_N:
        return "early"
    ahead = (a.get("roi_fee") or 0) > 0 and a["z"] > 0
    if a["n"] >= MIN_N:
        return ("proven" if a["z"] >= 2 else "working") if ahead else "noedge"
    return "promising" if ahead else "behind"


def family(sport):
    """The section a pair sits in: Soccer's markets together, the yes/no markets together."""
    return "Markets" if sport in MARKET_KEYS else S.SPORTS.get(sport, sport).split(" · ")[0]


def _fade_book(d, pair):
    """The book T.faded() reads for one pair.

    Other lanes pass the ledger through unchanged. A tour-clock reset passes
    only bets logged at or after the clock, and only on a kept tour, so the
    If-faded cell is that set and T.faded() itself is not retargeted.
    """
    clock = S.tour_clock_since(since=T.record_since(pair))
    if clock is None:
        return d

    def keep(q):
        return str(q.get("logged") or "") >= clock and not S.tennis_refused_row(q)
    out = dict(d)
    out["quotes"] = [q for q in (d.get("quotes") or []) if keep(q)]
    if d.get("_archive"):
        out["_archive"] = [q for q in d["_archive"] if keep(q)]
    return out


# ------------------------------------------------------------------ the side a lane bets
# A sport key names a MARKET, and its label names one side of it: "Under 3.5" is soccer_u35's
# No, "Over 1.5" is soccer_o15's Yes (sandbox_track.feed_pick). A lane can back the other side
# of the same market -- bund_o35 backs the Yes on soccer_u35, which is OVER 3.5 -- and printing
# the sport label beside it said the opposite of the bet (2026-10-19). side_label() words the
# market for the side the lane actually takes.
def pair_sides(d):
    """{(source, sport): "a" or "b"}, the side a pair backs on Yes/No markets, by majority."""
    votes = {}
    for q in T.bet_rows(d) + [q for q in (d.get("quotes") or []) if q.get("bet")]:
        if q.get("pick") in ("a", "b") and str(q.get("side_b")) == "No":
            c = votes.setdefault((q.get("source"), q.get("sport")), {"a": 0, "b": 0})
            c[q["pick"]] += 1
    return {k: ("a" if v["a"] >= v["b"] else "b") for k, v in votes.items()}


def side_words(sport, side, words=None):
    """The market words for `side` of `sport`: 'Under 3.5' -> 'Over 3.5', 'BTTS' -> 'BTTS · No'.

    Unchanged when the side is the one the label already names, when the side is unknown, or
    when the label states no side at all ('Corners', 'First to score', 'Team +0.5')."""
    words = S.SPORTS.get(sport, sport) if words is None else words
    base = _base_sport(sport)
    named = T.feed_pick(base) or T.feed_pick(sport) or "a"
    if side not in ("a", "b") or side == named:
        return words
    if "Over " in words or "Under " in words:
        return words.replace("Over ", "\0").replace("Under ", "Over ").replace("\0", "Under ")
    if named == "a":
        # Next to the market, ahead of a scope ("Team 2+ · No · Internationals").
        for scope in (" · Cups", " · Internationals"):
            if words.endswith(scope):
                return f"{words[:-len(scope)]} · No{scope}"
        return f"{words} · No"
    return words


def side_label(row):
    """A pair row's sport label, worded for the side it bets (see side_words)."""
    return side_words(row["sport"], row.get("side"))


def pair_list(d, st, include_retired=False, show_retired=False):
    """Every (source, sport) pair that has bet, with its record and verdict.

    Retired pairs are OFF the pages (2026-10-10, by Olu): each was judged under rules that
    no longer run, and listing its record beside a live rule's mixed old results with new.
    Their bets stay in the ledger. The audit passes include_retired=True so its raw recount
    still covers them. show_retired=True adds the retired pairs as rows (v "retired", `gone`
    the dated reason) WITHOUT the audit's extras, for a page that lists them in their own
    Retired fold, apart from the live rules (the Soccer page, 2026-10-24).
    """
    out = []
    sides = pair_sides(d)
    for name, meta in S.SOURCES.items():
        if name in S.REMOVED_SOURCES:
            continue
        if meta.get("kind") in T.NEVER_PROMOTED_KINDS:
            continue
        sports = list(meta["sports"]) if meta["connected"] else []
        retired = dict(
            {sp: why for sp, why in (meta.get("retired_sports") or {}).items()},
            **({sp: meta["retired"] for sp in meta["sports"]} if not meta["connected"] and meta.get("retired") else {}))
        gone = retired if (include_retired or show_retired) else {}
        for sport in sports + [sp for sp in gone if sp not in sports]:
            if S.lane_removed(name, sport):
                continue
            if sport in retired and not (include_retired or show_retired):
                continue
            unavailable = None
            try:
                group, a, _qa, open_n, last, pair = pair_status(d, st, name, sport)
            except Exception as exc:  # one pair's record must not take every page down
                # The audit (include_retired) still raises, as do test_sandbox.py and the live
                # ledger checks, so the cause stays visible. A page row says why it is empty.
                if include_retired:
                    raise
                unavailable = production.record_unavailable(f"{name}|{sport}", exc)
                pair = (st.get("pairs") or {}).get(f"{name}|{sport}") or {}
                group, open_n, last = None, 0, ""
                a = T.assess({"quotes": []}, name, sport)
            # A cup or international twin is listed from the day it is wired, so it can be
            # reviewed before its first qualifying match; other pairs appear once they bet.
            # A consensus row is listed from the day it is wired too: it only ever bets where
            # two sources agree, so it can sit empty for days and should be visible meanwhile.
            # A pair whose stage row carries a RESET has an empty window by construction --
            # the reset is why -- so skipping it for having no bets deletes the row entirely
            # and takes the record it was removed on with it. pm_combo4 left Production on
            # 2026-10-03 with no ongoing volume and disappeared from the page outright, while
            # olbg|boxing survived its own removal only because boxing kept betting. The
            # "removed" branch below exists for exactly this and never got the chance to run.
            reset_row = bool(T.record_since(pair)) and not unavailable and bool(
                T.assess(d, name, sport, venues=T.TRADEABLE_VENUES)["n"])
            # A Production pair is always listed (2026-10-19): corners_ucl_fade went in by hand
            # on 2026-10-15 and had not bet yet, so the Home scorecard counted 21 in Production
            # while the header tile and the feed counted 22.
            # A retired pair asked for by a page's Retired fold (show_retired) is listed even with
            # no bet: retiring a lane that never fired is still a decision the page records.
            if (group is None and not unavailable and name != "tennis_utr_shortlist_v1" and not _scope(sport)
                    and name not in T.CONSENSUS and not reset_row and pair.get("stage") != "production"
                    and not (show_retired and sport in gone)):
                continue
            # A pair taken out of Production restarts its count, which on its own reads as a
            # brand-new source ("Too early", nothing settled) and hides the record it was removed on.
            # Only the audit sees it: on a page it is a record from before the clock restarted.
            removed = None
            if include_retired and pair.get("demoted_at") and pair.get("stage") != "production":
                removed = dict(at=str(pair["demoted_at"])[:10],
                               a=T.assess(d, name, sport, until=pair["demoted_at"],
                                          venues=T.TRADEABLE_VENUES))
            v = verdict(a) if group is not None else "nobets"
            # "nobets" included: a removed pair with no volume since the removal has an empty
            # window by construction, and reading it as a source that has never bet is the
            # same erasure as dropping the row. pm_combo4 has four settled baskets.
            if removed and v in ("waiting", "early", "nobets"):
                v = "removed"
            if sport in gone:
                v = "retired"
            out.append(dict(name=name, sport=sport, meta=meta, a=a, open=open_n, last=last,
                            # Before its first bet a lane's side is read off its name: every
                            # "_fade" lane backs the No (team2_ranked_fade, corners_ucl_fade).
                            side=sides.get((name, sport)) or ("b" if name.endswith("_fade") else None),
                            fade=(None if unavailable else
                                  T.faded(_fade_book(d, pair), name, sport, venues=T.TRADEABLE_VENUES)),
                            unavailable=unavailable,
                            gone=gone.get(sport), prod=pair.get("stage") == "production",
                            moved=str(pair.get("by_hand") or pair.get("promoted_at") or "")[:10],
                            # "Early · N bets" while a pair moved on or after
                            # production.EARLY_STATE_SINCE has under EARLY_N settled since
                            # its move; None for every other row. The sport pages and the
                            # home cards print it beside the Production chip.
                            early=production.early_badge(d, f"{name}|{sport}", pair),
                            removed=removed, v=v, since=T.record_since(pair),
                            # The stage row's reset note, when it carries one, so a
                            # sport page can fold the record from before the clock.
                            reset=pair.get("reset")))
    return out


def rule_name(r):
    """A pair row's display name: the registered label with its scope where the name is
    shared across scopes. A row built without a source id (a test fixture, a frozen
    block) keeps the label it carries."""
    name = r.get("name")
    if name in S.SOURCES:
        return S.scoped_rule(name, r.get("sport"))
    return str((r.get("meta") or {}).get("label") or name or "").split(" (")[0]


def _who(r):
    """'Tennis favourite-band rule' or 'ESPN FPI / Matchup Predictor · MLB'."""
    label = rule_name(r)
    kind = r["meta"].get("kind")
    if kind == "Rule":
        return label
    return f"{label} · {S.SPORTS.get(r['sport'], r['sport'])}"


def _scope(sport):
    """'_cup' / '_intl' for a soccer form twin, '' otherwise."""
    return next((x for x in S.SCOPE_LABEL if str(sport).endswith(x)), "")


def _rec(r):
    a = r["a"]
    return (f'{a["won"]} won v {a["expected"]:.1f} the prices implied on {a["n"]} bets, '
            f'{pct(a["roi_fee"], sign=True)} after fees')


def insights(rows, now=None):
    """What the Sandbox says, in sentences — the reason to open the page."""
    now = now or datetime.now(timezone.utc)
    li = []
    good = sorted((r for r in rows if r["v"] in ("proven", "working")), key=lambda r: -r["a"]["z"])
    if good:
        li.append("<b>Holding up over 30+ bets:</b> " + "; ".join(
            f'{esc(_who(r))} — {esc(_rec(r))}{" (in Production)" if r["prod"] else ""}' for r in good) + ".")
    else:
        li.append(f"<b>Nothing is proven yet:</b> no rule or tipster has {MIN_N}+ settled bets and a lead over the prices.")
    close = sorted((r for r in rows if r["v"] == "promising"), key=lambda r: -r["a"]["n"])[:3]
    if close:
        li.append("<b>Closest to proven:</b> " + "; ".join(
            f'{esc(_who(r))} ({r["a"]["n"]} of {MIN_N} bets, {pct(r["a"]["roi_fee"], sign=True)})'
            for r in close) + ".")
    bad = sorted((r for r in rows if r["v"] == "noedge"), key=lambda r: r["a"]["roi_fee"] or 0)
    if bad:
        li.append("<b>No edge after 30+ bets:</b> " + "; ".join(
            f'{esc(_who(r))} ({pct(r["a"]["roi_fee"], sign=True)} on {r["a"]["n"]})' for r in bad) + ".")
    worst = sorted((r for r in rows if r["v"] == "behind" and r["a"]["n"] >= 10),
                   key=lambda r: r["a"]["roi_fee"] or 0)[:3]
    if worst:
        li.append("<b>Losing early:</b> " + "; ".join(
            f'{esc(_who(r))} ({pct(r["a"]["roi_fee"], sign=True)} on {r["a"]["n"]})' for r in worst) + ".")
    prod = [r for r in rows if r["prod"]]
    if prod:
        li.append(f'<b>In <a href="./production.html">Production</a> ({len(prod)}):</b> ' + "; ".join(
            f'{esc(_who(r))} ({r["a"]["n"]} bets, {pct(r["a"]["roi_fee"], sign=True)})' if r["a"]["n"]
            else f'{esc(_who(r))} (no settled bets yet)' for r in prod) + ".")
    gone = [r for r in rows if r.get("removed") and r["removed"]["a"]["n"]]
    if gone:
        li.append("<b>Removed from Production:</b> " + "; ".join(
            f'{esc(_who(r))} on {esc(r["removed"]["at"])} — {r["removed"]["a"]["won"]} won v '
            f'{r["removed"]["a"]["expected"]:.1f} priced over {r["removed"]["a"]["n"]} bets, '
            f'{pct(r["removed"]["a"]["roi_fee"], sign=True)} after fees' for r in gone)
            + ". Back in the Sandbox, counting again.")
    return '<ul class="ins">' + "".join(f"<li>{x}</li>" for x in li) + "</ul>"


SPORT_HEAD = ('<tr><th class="num">#</th><th>Rule or tipster</th><th>Verdict</th>'
              '<th class="num">Record</th>'
              '<th class="num">Won v priced</th><th class="num">ROI after fees</th>'
              '<th class="num">v the close</th>'
              '<th class="num">If faded</th>'
              '<th class="num">Open</th><th>Stage</th></tr>')


def close_cell(a):
    """Where this pair's entry prices sat against the closing price.

    Beside the record rather than inside it, because it answers a different question: not
    "did these bets win" but "did the price move toward them before the start". It is the
    only figure here that reads in tens of bets instead of thousands, which is the whole
    reason it is on the page — an efficient market will never hand over 5,000 settled bets.
    Greyed until there are enough fresh closes to say anything, and a pair that is level is
    told so plainly: taking the price the market ends at is what most of them do.
    """
    if not a or a.get("clv") is None or not a.get("clv_n"):
        return '<span class="mut">—</span>'
    read = a.get("clv_read")
    # Colour follows the cents that are printed. "behind" does not paint 0.0¢ red.
    tone = fmt.tone(a.get("clv"), spec=".1f", scale=100)
    t = a.get("clv_t")
    stat = (fmt.tstat(t) + " · ") if t is not None else ""
    bits = stat + f'{a["clv_n"]} close' + ("" if a["clv_n"] == 1 else "s")
    return (f'<span class="{tone}">{fmt.signed_cents(a["clv"])}</span>'
            f'<div class="sm mut">{bits}{" · " + read if read else ""}</div>')


def rank_key(r):
    """How far ahead of the price a pair is, per bet — the thing every verdict here turns on.

    Not ROI. ROI says how much a pair made, which depends on the prices it happened to be
    offered: a tipster backing 0.30 shots and one backing 0.85 favourites can post the same
    ROI off completely different skill. Wins above what the prices implied, divided by the
    bets, is the same number for both and is what "beating the market" actually means.
    """
    a = r["a"]
    return (a["won"] - a["expected"]) / a["n"] if a["n"] else 0.0


def rank_rows(rs):
    """A sport's pairs, best first, as [(rank|None, provisional, row)].

    Ranked in TIERS, because a ranking that lets 3-0 outrank 201-37 is worse than no
    ranking at all. A pair readable on its own terms (MIN_N settled) is ranked first; one
    with enough to lean on but not to read is ranked below every readable pair however
    pretty its numbers, and marked provisional. Anything thinner, and anything retired, is
    not ranked at all — there is nothing there to rank.
    """
    readable, thin, unranked, retired = [], [], [], []
    for r in rs:
        if r["v"] == "retired":
            retired.append(r)
        elif r["a"]["n"] >= MIN_N:
            readable.append(r)
        elif r["a"]["n"] >= EARLY_N:
            thin.append(r)
        else:
            unranked.append(r)
    readable.sort(key=lambda r: (-rank_key(r), -r["a"]["n"]))
    thin.sort(key=lambda r: (-rank_key(r), -r["a"]["n"]))
    unranked.sort(key=lambda r: (-r["a"]["n"], not r["prod"]))
    retired.sort(key=lambda r: -r["a"]["n"])
    out = [(i + 1, False, r) for i, r in enumerate(readable)]
    out += [(len(readable) + i + 1, True, r) for i, r in enumerate(thin)]
    return out + [(None, False, r) for r in unranked + retired]


def _row(r, rank=None, provisional=False, in_market=False):
    import sport_page
    a, meta = r["a"], r["meta"]
    badge = sport_page.verdict_badge(r)
    rm = r.get("removed")
    if rm and rm["a"]["n"]:
        ra = rm["a"]
        more_rm = (f'<div class="sm mut">Removed {esc(rm["at"])} on {ra["won"]} won v {ra["expected"]:.1f} '
                   f'priced over {ra["n"]} bets, {pct(ra["roi_fee"], sign=True)} after fees'
                   f'{" — no edge" if (ra["roi_fee"] or 0) <= 0 or ra["z"] <= 0 else ""}. '
                   f'Counting again from then.</div>')
    else:
        more_rm = ""
    more = (f'<div class="sm mut">{MIN_N - a["n"]} more {"market-days" if a.get("unit") == "market-day" else "matches" if a.get("unit") == "match" else "settled"} to read</div>'
            if r["v"] == "early" else "")
    sub = S.SPORTS.get(r["sport"], r["sport"])
    thin = a["n"] < MIN_N
    unit = (f'{a["n"]} {a["unit"]}{"" if a["n"] == 1 else ("es" if a["unit"] == "match" else "s")} · {a["n_bets"]} bets'
            if a.get("unit") in ("market-day", "match") else f'{a["n"]} settled')
    rec = (f'{T.record_html(a)}<div class="sm mut">{unit}</div>' if a["n"] or a.get("n_price") else "—")
    # The per-bet figure is what the ranking sorts on, shown here so a position can be
    # checked against the row rather than taken on trust.
    vp = (f'{a["won"]} v {a["expected"]:.1f}<div class="sm mut">{a["won"] - a["expected"]:+.1f} wins '
          f'· {rank_key(r):+.3f}/bet</div>' if a["n"] else "—")
    roi = (f'<span class="{"mut" if thin else fmt.tone(a["roi_fee"], ".1f", 100)}">{pct(a["roi_fee"], sign=True)}</span>'
           if a["n"] else "—")
    stage = (f'<span class="sig y">PRODUCTION</span><div class="sm mut">since {esc(r["moved"])}</div>'
             if r["prod"] else '<span class="mut sm">Sandbox</span>')
    # Backing the other side of the same bets. A big positive here is the loud complaint:
    # the selection is finding something and the direction is inverted. Greyed under the
    # read floor, and a dash where there is no single other side (three-way contests).
    fd = r.get("fade") or {}
    fade = ('<span class="mut">—</span>' if not fd.get("n") or fd.get("roi") is None else
            f'<span class="{"mut" if fd["n"] < MIN_N else fmt.tone(fd["roi"], ".1f", 100)}">{pct(fd["roi"], sign=True)}</span>'
            f'<div class="sm mut">{fd["won"]} v {fd["expected"]:.1f} on {fd["n"]}'
            f'{" " + fd["unit"] + ("s" if fd["n"] != 1 else "") if fd.get("unit") else ""}</div>')
    # The scope is part of the name now ("· Clubs", "· Cups", "· Internationals"), on
    # every rule that has a twin, so the row no longer needs a scope chip beside it.
    tag = ""
    # What a pair IS lives in one place per sport now ("How each rule is defined"), not in
    # every row. A table is for comparing records; a paragraph inside a row is read once and
    # then scrolled past forever, and 26 of them made the soccer section unreadable.
    gone = ""
    # The rank is greyed while a pair is too thin to read, so the number never pretends to
    # more than it has. An unranked pair shows a dash, not a position it has not earned.
    rk = ('<span class="mut">—</span>' if rank is None else
          f'<span class="{"mut" if provisional else "rank"}">{rank}</span>'
          + ('<div class="sm mut">early</div>' if provisional else ''))
    # A lone market family (Commodities, after weather left) used to print the
    # sport name under the rule. The subtitle is the kind — Rule — the same
    # word the folded market sections already use.
    subline = meta["kind"] if (in_market or r["sport"] in MARKET_KEYS) else sub
    return f"""<tr><td class="num">{rk}</td>
<td><b>{esc(rule_name(r))}</b>{tag}
<div class="sm mut">{esc(subline)}</div>{gone}</td>
<td>{badge}{more}{more_rm}</td>
<td class="num">{rec}</td><td class="num">{vp}</td><td class="num">{roi}</td>
<td class="num">{close_cell(a)}</td>
<td class="num">{fade}</td>
<td class="num">{r['open'] or '—'}</td><td>{stage}</td></tr>"""


def definitions(rs):
    """Every rule in this sport, in its own words, in ONE collapsed block.

    The pre-registration is the record: what a rule backs, where the claim came from, and
    what was fixed before it ran. That has to stay readable, and it has to stay out of the
    table, which exists to compare numbers. Cup and international twins share their parent's
    definition, so each is written once and its scopes are named beside it.
    """
    seen = {}
    for r in rs:
        note = (r["meta"].get("note") or "").strip()
        if not note:
            continue
        key = r["meta"]["label"].split(" (")[0]
        seen.setdefault(key, [note, set(), r["meta"]["kind"], [],
                              [str(c) for c in (r["meta"].get("changes") or [])]])
        sfx = _scope(r["sport"])
        seen[key][1].add(S.SCOPE_LABEL[sfx] if sfx else S.CLUB_SCOPE_LABEL)
        # Why a pair was retired belongs with its definition, not in the row: it is the last
        # thing written about it and the least often read.
        if r.get("gone") and str(r["gone"]) not in seen[key][3]:
            seen[key][3].append(str(r["gone"]))
    if not seen:
        return ""
    items = []
    for name, (note, scopes, kind, why, changes) in sorted(seen.items()):
        order = (S.CLUB_SCOPE_LABEL, "Cups", "Internationals")
        where = ", ".join(sorted(scopes, key=lambda x: order.index(x) if x in order else 9))
        # A cup or international twin is a SEPARATE record on a different set of competitions,
        # and which ones is part of the definition — it used to sit in the row and now lives
        # here, so the table stays a table and the scope is still written down somewhere.
        extra = "".join(
            f'<div class="sm"><b>{esc(S.SCOPE_NOTE[sfx].format(", ".join((S.CUP_FRAGS if sfx == "_cup" else S.INTL_FRAGS).values())))}</b></div>'
            for sfx, lab in S.SCOPE_LABEL.items() if lab in scopes)
        retired = "".join(f'<div class="sm"><b>Retired.</b> <span class="mut">{esc(w)}</span></div>'
                          for w in why)
        # A rule's dated resets sit under its current definition, folded: the
        # registration is read first, the history when it is wanted.
        history = ("".join(f'<li>{esc(c)}</li>' for c in changes) if changes else "")
        history = (f'<details class="sm"><summary>Changes · {len(changes)}</summary>'
                   f'<ol class="mut">{history}</ol></details>' if history else "")
        items.append(f'<div class="def"><b>{esc(name)}</b>'
                     f'<span class="mut sm"> · {esc(kind)} · {esc(where)}</span>'
                     f'{extra}{retired}<div class="sm mut">{esc(note)}</div>{history}</div>')
    return (f'<details class="sport"><summary><b>How each rule is defined</b>'
            f'<span class="mut"> · {len(items)} of them, as registered</span></summary>'
            f'<div class="note sm">What each one backs, where the claim came from, and what was '
            f'fixed before it ran. Written once and left alone: a definition that moves after the '
            f'bets start is not a pre-registration.</div>{"".join(items)}</details>')


def eliminated(r):
    """A pair that fails in every direction, moved out of the sport sections (S.ELIMINATED)."""
    return (r["name"], r["sport"]) in S.ELIMINATED


def _eliminated_visible(r):
    """True when an eliminated pair is drawn.

    Every removed source stays off this list, not only weather. covers, the
    NHL puck line, and both weather lanes are in S.ELIMINATED and in the
    removed set, so none of them comes back here.
    """
    return eliminated(r) and not S.lane_removed(r["name"], r.get("sport"))


def eliminated_section(rows):
    """The eliminated pairs, in one collapsed list below the sports: out of sight, on record."""
    gone = sorted((r for r in rows if _eliminated_visible(r)), key=lambda r: -r["a"]["n"])
    if not gone:
        return ""
    n_bets = sum(r["a"]["n"] for r in gone)
    return f"""<details class="sport"><summary><b>Eliminated</b>
<span class="mut"> · {len(gone)} pairs · {n_bets} settled bets · failed in every direction</span></summary>
<div class="note sm">Each of these lost after fees AND lost when the other side of the same bets was
backed instead. That is what a pair with no information looks like: with no skill, both sides of a
book lose, because the spread is paid whichever way you face. Retired pairs stay in their own sport;
these were moved out of the sport sections so they stop taking up room. They log nothing new, and
their bets are still counted in the line below.</div>
<div class="tbl"><table>{SPORT_HEAD}{''.join(_row(r) for r in gone)}</table></div></details>"""


def reconcile(d, rows):
    """Where every settled bet is. The sections judge a subset on purpose — a retired venue's
    bets, a baseline's, and anything logged before a pair's clock was reset are all excluded
    from a verdict — so the page says so in numbers rather than leaving a gap to find."""
    bets = [q for q in T.bet_rows(d) if q["status"] in ("won", "lost")
            and not T.climate_excluded(q) and not S.removed_row(q)]
    shown = {(r["name"], r["sport"]) for r in rows}
    in_sections = sum((r["a"].get("n_bets") or r["a"]["n"]) for r in rows)
    venue = base = before = other = gone = 0
    for q in bets:
        key = (q["source"], q["sport"])
        if key in shown:
            if (q.get("venue") or "polymarket") not in T.TRADEABLE_VENUES:
                venue += 1
            continue
        meta = S.SOURCES.get(q["source"]) or {}
        if meta.get("kind") in T.NEVER_PROMOTED_KINDS:
            base += 1
        elif q["sport"] in (meta.get("retired_sports") or {}) or (
                meta.get("retired") and not meta.get("connected")):
            gone += 1
        else:
            other += 1
    before = max(0, len(bets) - in_sections - venue - base - other - gone)
    parts = [f"{venue:,} on the retired polymarket.com venue" if venue else "",
             f"{before:,} logged before a pair's clock was reset" if before else "",
             f"{gone:,} from retired rules, which are off the pages" if gone else "",
             f"{base:,} from the never-betting baselines" if base else "",
             f"{other:,} elsewhere" if other else ""]
    return (f'<div class="note sm"><b>Where the {len(bets):,} settled bets are:</b> '
            f'{in_sections:,} sit in the sections above, counted toward a verdict. The rest are kept '
            f'on record but not judged — ' + ", ".join(p for p in parts if p) + '.</div>')


LEAGUE_HEAD = ('<tr><th>Rule or tipster</th><th>Market</th><th class="num">Record</th>'
               '<th class="num">Won v priced</th><th class="num">ROI after fees</th>'
               '<th class="num">If faded</th></tr>')

SUMMARY_HEAD = ('<tr><th>Competition</th><th class="num">Settled</th><th class="num">Both sides cost</th>'
                '<th class="num">Won v priced</th><th class="num">ROI after fees</th>'
                '<th class="num">If faded</th><th>Best rule here</th></tr>')

LEAGUE_FOLD_N = 8     # a competition gets its own table once it has this many settled bets
LEAGUE_MIN = 3        # under three, a competition has nothing to show, not even a lean


def _cell(v, n, fade=False):
    """A percentage, greyed while the competition is too thin for the number to mean anything."""
    return ('<span class="mut">—</span>' if v is None else
            f'<span class="{"mut" if n < EARLY_N else fmt.tone(v, ".1f", 100)}">{pct(v, sign=True)}</span>')


def _split_settled(sp):
    """How many settled units a competition row shows.

    A bet stays 'N settled'. A match or market-day says so, and keeps the raw
    bet count beside it, the same words the lane row uses for that unit.
    """
    n = sp["n"]
    unit = sp.get("unit")
    bets = sp.get("n_bets")
    if unit in ("match", "market-day") and bets:
        suffix = "" if n == 1 else ("es" if unit == "match" else "s")
        return f'{n} {unit}{suffix} · {bets} bets'
    return f'{n} settled'


def _league_row(r, sp):
    """One rule's record inside one competition. The sport table's columns, thinner."""
    rec = f'{T.record_html(sp)}<div class="sm mut">{_split_settled(sp)}</div>'
    vp = (f'{sp["won"]} v {sp["expected"]:.1f}<div class="sm mut">{sp["won"] - sp["expected"]:+.1f} wins '
          f'· {sp["edge"]:+.3f}/bet</div>')
    fade = ('<span class="mut">—</span>' if not sp["fade_n"] or sp["fade_roi"] is None else
            _cell(sp["fade_roi"], sp["n"])
            + f'<div class="sm mut">{sp["fade_won"]} v {sp["fade_expected"]:.1f} on {sp["fade_n"]}</div>')
    mkt = S.SPORTS.get(r["sport"], r["sport"]).split(" · ", 1)
    prod = '<span class="sig y">PRODUCTION</span>' if r["prod"] else ""
    return (f'<tr><td><b>{esc(rule_name(r))}</b> {prod}</td>'
            f'<td class="sm mut">{esc(mkt[1] if len(mkt) > 1 else mkt[0])}</td>'
            f'<td class="num">{rec}</td><td class="num">{vp}</td>'
            f'<td class="num">{_cell(sp["roi_fee"], sp["n"])}</td><td class="num">{fade}</td></tr>')


def _league_totals(items):
    """Every rule's bets in one competition added together — the summary row's numbers."""
    n = sum(sp["n"] for _r, sp in items)
    won = sum(sp["won"] for _r, sp in items)
    exp = sum(sp["expected"] for _r, sp in items)
    roi = sum(sp["roi_fee"] * sp["n"] for _r, sp in items) / n if n else None
    fn = sum(sp["fade_n"] for _r, sp in items)
    fade = (sum(sp["fade_roi"] * sp["fade_n"] for _r, sp in items if sp["fade_roi"] is not None)
            / fn) if fn else None
    return n, won, exp, roi, fade


def league_panel(d, rs):
    """Soccer's records split by the competition each bet was struck in.

    A table of every competition first, so the question "which league is a rule working in"
    is answered by scanning one column rather than opening thirty folds; then a table per
    competition with enough bets to be worth opening. Each competition carries its toll —
    what both sides of its markets cost above 100 — because that is the number every rule in
    it clears before it earns anything, and it runs from about 1.5% on a league match winner
    to 6.6% in a cup.
    """
    splits = {}
    for r in rs:
        if not r["a"]["n"]:
            continue
        for sp in T.league_split(d, r["name"], r["sport"], venues=T.TRADEABLE_VENUES,
                                 since=r.get("since")):
            splits.setdefault(sp["league"], []).append((r, sp))
    if not splits:
        return ""
    cost = T.league_cost(d, {r["sport"] for r in rs}, venues=T.TRADEABLE_VENUES)
    for items in splits.values():
        items.sort(key=lambda t: (-t[1]["edge"], -t[1]["n"]))
    # Ranked the way the sport tables rank: by wins above what the prices implied, per bet —
    # but in TIERS, because on this little data per competition an ordering that lets 3-1
    # outrank 18-7 is worse than none. A competition with enough settled bets to lean on is
    # ordered first; everything thinner sits below it however pretty its numbers, and
    # "Other competitions" is a bag of one-offs rather than a competition, so it sits last.
    def _order_key(lg):
        n, won, exp, _roi, _fade = _league_totals(splits[lg])
        return (lg == "Other competitions", n < EARLY_N, -(won - exp) / n)

    order = sorted((lg for lg in splits if _league_totals(splits[lg])[0] >= LEAGUE_MIN), key=_order_key)
    if not order:
        return ""
    summary, folds = [], []
    for lg in order:
        items = splits[lg]
        n, won, exp, roi, fade = _league_totals(items)
        hold, hold_n = cost.get(lg, (None, 0))
        best = items[0]
        thin = "" if n >= EARLY_N else '<div class="sm mut">too thin to read</div>'
        summary.append(
            f'<tr><td><b>{esc(lg)}</b>{thin}</td><td class="num">{n}</td>'
            f'<td class="num">{"—" if hold is None else f"{hold * 100:.1f}%"}'
            f'<div class="sm mut">{f"on {hold_n} quoted" if hold is not None else ""}</div></td>'
            f'<td class="num">{won} v {exp:.1f}<div class="sm mut">{won - exp:+.1f} wins '
            f'· {(won - exp) / n:+.3f}/bet</div></td>'
            f'<td class="num">{_cell(roi, n)}</td><td class="num">{_cell(fade, n)}</td>'
            f'<td class="sm">{esc(rule_name(best[0]))}'
            f'<div class="sm mut">{best[1]["won"]}–{best[1]["n"] - best[1]["won"]} '
            f'· {best[1]["edge"]:+.3f}/bet</div></td></tr>')
        if n >= LEAGUE_FOLD_N:
            cost_bit = "" if hold is None else f" · both sides cost {hold * 100:.1f}%"
            folds.append(f"""<details class="sport"><summary><b>{esc(lg)}</b>
<span class="mut"> · {n} settled{cost_bit} · {len(items)} rule{"" if len(items) == 1 else "s"}</span></summary>
<div class="tbl"><table>{LEAGUE_HEAD}{''.join(_league_row(r, sp) for r, sp in items)}</table></div></details>""")
    return f"""<details class="sport"><summary><b>By competition</b>
<span class="mut"> · {len(order)} competitions · which league a rule works in, and what that league costs</span></summary>
<div class="note sm">The same rules, split by the competition each bet was struck in, because they
are not one market: over the two years of results on file the Bundesliga scored 3.49 goals a game
and Serie A 2.38, and the toll in the <b>Both sides cost</b> column runs from about 1.5% to 6.6%.
That toll is what a rule has to clear in that competition before it earns anything.
<b>Read this as description, not as a verdict.</b> Cutting a record this many ways multiplies the
looks, and the best slice always looks good: across 47 league-by-market cells of the market's own
prices, five beat z 1.5 where chance alone produces six, and none reached z 2 where chance
produces two. Figures are greyed under {EARLY_N} settled, nothing here promotes or retires a rule,
and the verdict column above goes on reading the whole record. A competition gets its own table at
{LEAGUE_FOLD_N} settled bets; below that it is a summary row only.</div>
<div class="tbl"><table>{SUMMARY_HEAD}{''.join(summary)}</table></div>
{''.join(folds)}</details>"""


_TH = re.compile(r"<th(\s[^>]*)?>(.*?)</th>", re.S)
_TD = re.compile(r"<td(\s[^>]*)?>(.*?)</td>", re.S)
_DASH = re.compile(r"^(?:\s|—|-)*$")
_TR = re.compile(r"<tr(\s[^>]*)?>.*?</tr>", re.S)
_TABLE = re.compile(r"<table(\s[^>]*)?>(.*?)</table>", re.S)
_ATTR_INT = re.compile(r"\b([A-Za-z]+)\s*=\s*\"(\d+)\"")


def cards_css(sel):
    """One card per row instead of a wide table: the phone layout.

    Written once and applied twice on purpose. CSS cannot say "narrow screen OR the reader
    asked for it" in a single rule, so the same block is emitted inside the width query
    (unless the reader has asked for the table) and again for an explicit request. A reader
    on a phone who wants the full grid, and one on a laptop checking how it reads on a
    phone, both get what they asked for, and the choice is remembered.
    """
    return f"""
{sel} .tbl{{overflow-x:visible}}
{sel} table{{display:block}}
{sel} thead{{display:none}}
{sel} tbody,{sel} tr,{sel} td{{display:block;width:100%}}
{sel} tr{{padding:12px 14px;border-bottom:1px solid var(--bd)}}
{sel} tr:last-child{{border-bottom:none}}
{sel} td{{padding:3px 0;border:none;display:flex;gap:14px;align-items:baseline;
justify-content:space-between;text-align:right}}
{sel} td::before{{content:attr(data-l);color:var(--mut);font-size:10px;font-weight:700;
text-transform:uppercase;letter-spacing:.07em;text-align:left;white-space:nowrap;flex:0 0 auto}}
{sel} td{{flex-wrap:wrap}}
{sel} td>.sm{{flex:1 0 100%;text-align:right}}
{sel} td[data-l="#"]{{justify-content:flex-start;gap:8px;text-align:left}}
{sel} td[data-l="#"]::before{{content:none}}
{sel} td[data-l="Rule or tipster"],{sel} td[data-l="Competition"],{sel} td[data-l="Rule"],
{sel} td[data-l="Contest"],{sel} td[data-l="Source"]{{display:block;text-align:left;
padding:0 0 7px}}
{sel} td:first-child:not([data-l="#"]),{sel} td[data-l="#"]+td{{display:block;
text-align:left;padding:0 0 7px}}
{sel} td:first-child:not([data-l="#"])::before,{sel} td[data-l="#"]+td::before{{content:none}}
{sel} td:first-child:not([data-l="#"])>.sm,{sel} td[data-l="#"]+td>.sm{{text-align:left}}
{sel} td[data-l=""]::before{{content:none}}
{sel} td[data-empty]{{display:none}}
{sel} td[data-l="#"]>.sm{{flex:0 0 auto;text-align:left}}
"""


def _attr_int(attrs, name):
    """colspan/rowspan from a generated opening tag. Missing or zero means one."""
    for key, val in _ATTR_INT.findall(attrs or ""):
        if key.lower() == name:
            n = int(val)
            return n if n >= 1 else 1
    return 1


def _th_text(inner):
    """Header text with tags turned into spaces, so 'Leads<br>to come' stays two words."""
    return re.sub(r"<[^>]+>", " ", inner).strip()


def _header_rows(body):
    """The leading <tr> rows that are headers, and nothing after the first data row.

    Group rows are <tr class="grp"> and are not matched here, same as before. A header
    row is one that contains <th and no <td>.
    """
    rows = []
    for rm in _TR.finditer(body):
        row = rm.group(0)
        if "<th" in row and "<td" not in row:
            rows.append(rm)
            continue
        break
    return rows


def _column_labels(header_rows):
    """The name of each column, honouring rowspan and colspan.

    A cell's label is the header in the lowest header row of its column. A group
    title (colspan on the top row only) is not that name — the sub-header under it
    is. A rowspan cell occupies the rows below it, so it stays the label of that
    column. Reading every <th> in document order and pairing it with the Nth <td>
    mis-names the Production table: the group titles are not columns, and the
    second header row was being used as if it were the next cells of the first.
    """
    covered = {}
    ncols = 0
    for r, row_html in enumerate(header_rows):
        c = 0
        for m in _TH.finditer(row_html):
            while (r, c) in covered:
                c += 1
            attrs = m.group(1) or ""
            colspan = _attr_int(attrs, "colspan")
            rowspan = _attr_int(attrs, "rowspan")
            text = _th_text(m.group(2))
            for dr in range(rowspan):
                for dc in range(colspan):
                    covered[(r + dr, c + dc)] = text
            c += colspan
        ncols = max(ncols, c)
    labels = []
    nrows = len(header_rows)
    for col in range(ncols):
        lab = ""
        for r in range(nrows - 1, -1, -1):
            if (r, col) in covered:
                lab = covered[(r, col)]
                break
        labels.append(lab)
    return labels


def label_cells(page):
    """Give every table cell the name of its own column, for the phone layout.

    A ten-column table cannot be read on a 375px screen: three columns fit and the reader
    has to swipe sideways for the record, which is the part they came for. Under 760px the
    stylesheet stacks each row into a card and prints the column name beside the value —
    which only works if the cell knows its column. That is attached here, read from each
    table's own header, rather than written by hand in six different row builders where
    a column added to one and not the other would silently mislabel a number.

    Headers may be more than one row. rowspan and colspan are followed so a cell is
    named for the column it sits in, and every header row stays in <thead> — a second
    header row left in the body is a row of labels the phone layout would show as data.

    Generated markup only: no nested tables, every cell opened with a plain <td>.
    """
    out, pos = [], 0
    for m in _TABLE.finditer(page):
        out.append(page[pos:m.start()])
        attrs = m.group(1) or ""
        body = m.group(2)
        # A table that already has its <thead> was labelled by an earlier
        # pass (the NBA and Soccer pages label themselves). Labelling it
        # again would nest a second thead. Leave it as it is.
        if "<thead" in body:
            out.append(m.group(0))
            pos = m.end()
            continue
        heads = _column_labels([rm.group(0) for rm in _header_rows(body)])

        def one_row(rm):
            col = [0]

            def cell(cm):
                attrs = cm.group(1) or ""
                k = col[0]
                col[0] += _attr_int(attrs, "colspan")
                lab = heads[k] if k < len(heads) else ""
                # A cell holding nothing but a dash is a column this row has no answer for.
                # Worth a blank in a grid, where the eye skips it; worth nothing on a phone,
                # where it is a whole labelled line saying "no". Marked here, hidden there.
                inner = re.sub(r"<[^>]+>", "", cm.group(2))
                empty = ' data-empty="1"' if _DASH.match(html.unescape(inner)) else ""
                open_tag = cm.group(0)[:cm.group(0).index(">")]
                # A cell that already names its column (or names none, with
                # data-l="") keeps its own word: a spanning detail row is
                # not a Tip cell.
                if re.search(r'\sdata-l=', open_tag):
                    return f'{open_tag}{empty}>{cm.group(2)}</td>'
                return f'{open_tag} data-l="{esc(lab)}"{empty}>{cm.group(2)}</td>'
            return _TD.sub(cell, rm.group(0))

        body = _TR.sub(one_row, body)
        headers = _header_rows(body)
        if headers:
            first, last = headers[0], headers[-1]
            body = (body[:first.start()] + "<thead>" + body[first.start():last.end()]
                    + "</thead><tbody>" + body[last.end():] + "</tbody>")
        out.append(f"<table{attrs}>" + body + "</table>")
        pos = m.end()
    out.append(page[pos:])
    return "".join(out)


def legend():
    """What the columns mean — once, folded, for a reader who wants it.

    It used to be repeated in full under every sport, which is ten copies of the same
    paragraph in a page whose job is to let someone compare numbers.
    """
    return f"""<details class="sport"><summary><b>How to read this</b>
<span class="mut"> · what the columns mean</span></summary>
<div class="note sm"><b>Record</b> is settled bets won\u2013lost on the US exchanges, flat
stake at the price available before the start. <b>Won v priced</b> is wins against
the wins the prices implied \u2014 beating that is the whole test, and the ranking sorts on it per
bet rather than on ROI, which mostly reflects the prices a pair happened to be offered.
<b>Verdict</b> is one ladder on every page. Under {EARLY_N} settled a pair is <i>Too early</i> and is
not ranked at all. From {EARLY_N} to {MIN_N} it is <i>Collecting n/{MIN_N}</i>, with its lean so far:
<i>Promising</i> or <i>Behind</i>. At {MIN_N}+ it is read: <i>Proven</i> is ahead of the prices by
z \u2265 2, <i>Working</i> is ahead, <i>No edge</i> is not. <b>If faded</b> is what backing the OTHER side of the same bets would have
returned \u2014 not this row's ROI with the sign flipped, since both sides of a book are sold
above fair, so fading an average rule loses that overround plus its fee; a large positive there
means the rule is picking the wrong side, which is a different complaint from having no edge.
<b>v the close</b> is how far the price moved toward the pick between the bet and the start, in
cents, with t \u2014 the mean over its own standard error. It answers a different question and
answers it sooner: a win record carries the outcome's own noise, so near an even price a real 2%
edge needs thousands of settled bets to reach z 2, while the same closing prices read in tens.
Called <b>ahead</b> or <b>behind</b> at t {T.CLV_T:g} over {T.CLV_MIN_N}+ fresh closes;
<b>level</b> is a real answer, not a missing one. Beating the close is not the same as making
money, and nothing is promoted or retired on it alone. Production is entered by hand.</div>
</details>"""


def _base_sport(sport):
    """The market a pair trades, with its scope stripped: soccer_o15_cup -> soccer_o15."""
    for sfx in S.SCOPE_LABEL:
        if str(sport).endswith(sfx):
            return str(sport)[:-len(sfx)]
    return str(sport)


def market_folds(d, rs, fam):
    """Soccer's rules grouped by the MARKET they trade, rather than listed flat.

    Soccer is not one test, it is eight: over 1.5, over 2.5, under 3.5, a side to score 1+,
    a side to score 2+, a side +0.5, both to score, corners. Each asks a different question
    at a different toll — 2.4% on a side +0.5 against 4.8% on a side to score 1+, on the same
    fixtures — and each carries a cup and an international twin. Listed flat that came to 26
    rows of which 22 had never settled a bet, which is a list nobody reads. Grouped, a reader
    picks the market first and then reads three or four rows, and each market's rules are
    ranked against each other rather than against rules answering a different question.
    """
    groups = {}
    for r in rs:
        groups.setdefault(_base_sport(r["sport"]), []).append(r)
    out = []
    for base in sorted(groups, key=lambda b: (-sum(r["a"]["n"] for r in groups[b]),
                                              S.SPORTS.get(b, b))):
        g = groups[base]
        ranked = rank_rows(g)
        n = sum(r["a"]["n"] for r in g)
        hold, _hn = T.market_cost(d, {base, base + "_cup", base + "_intl"},
                                  venues=T.TRADEABLE_VENUES)
        prod = sum(r["prod"] for r in g)
        bits = [f"{len(g)} rule" + ("" if len(g) == 1 else "s"),
                f"{n} settled" if n else "nothing settled yet"]
        if hold is not None:
            bits.append(f"both sides cost {hold * 100:.1f}%")
        if prod:
            bits.append(f"{prod} in Production")
        # A sport key whose label IS the section's own title names nothing — "Soccer" under
        # Soccer, "Tennis" under Tennis. That domain is the match-winner market, so it is
        # called what it is. Climate and Commodities under Markets keep their own names.
        full = S.SPORTS.get(base, base)
        name = "Match winner" if full == fam else full.split(" · ")[-1]
        out.append(f"""<details class="sport"><summary><b>{esc(name)}</b>
<span class="mut"> · {esc(' · '.join(bits))}</span></summary>
<div class="tbl"><table>{SPORT_HEAD}{''.join(_row(r, rk, pv, in_market=True) for rk, pv, r in ranked)}</table></div></details>""")
    return "\n".join(out)


# Soccer only, for now: it is the one sport where the same rule meets a materially
# different market in each competition, and the one with enough competitions to sort.
BY_LEAGUE = ("Soccer",)


FAMILY_PAGE = {"nba": "nba.html", "nfl": "nfl.html", "nhl": "nhl.html", "soccer": "soccer.html", "tennis": "tennis.html", "cricket": "cricket.html", "culture": "culture.html",
               "boxing": "fights.html", "ufc": "fights.html", "mma": "fights.html", "fights": "fights.html", "crypto": "daily_markets.html", "commodities": "daily_markets.html",
               "econ": "daily_markets.html", "finance": "daily_markets.html", "weather": "daily_markets.html"}


def index_figure(r, blob):
    """(display name, ROI after fees, settled n, "live" or "paper") for one lane's line in the index. A Production lane with live bets reads its LIVE record and carries the
    date that record starts in its name; anything else reads its paper record (Sandbox: from the rule's start)."""
    name = r["meta"]["label"].split(" (")[0]
    a = r["a"]
    if r.get("prod") and blob is not None:
        import production_overview as PO
        pair = r.get("pair") or f'{r["name"]}|{r["sport"]}'
        lv = PO.lane_live(pair, blob)
        if lv["n"]:
            first = PO._span(PO.lane_rows(pair, blob))[0]
            return f"{name} · from {PO._day(first)}", lv["roi"], lv["n"], "live"
    return name, a.get("roi_fee"), a["n"], "paper"


# 2026-11-29 (Olu): the Sandbox index covers every page with lanes. A section is a nav page: the Sandbox families map onto it (the four
# daily-market families are one Daily Markets row), and NBA (its chaos lanes) and Trading (its running rules) are read
# from their own engines. A lane in Production shows its LIVE record (the Production page's own lanes, passed by the tracker build).
INDEX_SECTION = {"Crypto": "Daily Markets", "Commodities": "Daily Markets", "Econ": "Daily Markets", "Finance": "Daily Markets",
                 "Weather": "Daily Markets", "Markets": "Daily Markets", "Econ Daily": "Daily Markets", "Finance Daily": "Daily Markets",
                 "finance_daily": "Daily Markets", "gas_week": "Daily Markets", "weather": "Daily Markets"}
INDEX_PAGE = {"Daily Markets": "daily_markets.html", "NBA": "nba.html", "Trading": "trading.html"}
PROD_GROUP_SECTION = {"NBA": "NBA", "Soccer": "Soccer", "Crypto · Econ · S&P": "Daily Markets"}
PROD_LANES = {}                 # set by main() around the Sandbox render: production.LAST_LANES
PAGE_HTML = {}                  # set by main() before the Sandbox render: this build's soccer.html and daily_markets.html, which the index reads its rows from
PAGE_SECTION = {"soccer": "Soccer", "daily_markets": "Daily Markets"}


def _prod_section(key, lane):
    sec = PROD_GROUP_SECTION.get(lane.get("group"))
    if sec:
        return sec
    return "Daily Markets" if any(k in key for k in ("gas", "econ", "finance", "crypto", "commod")) else None


def nba_production_keys(prod_lanes=None):
    """{rule name: Production lane key} for every NBA lane the Production page lists, from production.LAST_LANES: the ONE source of the NBA
    in-Production count (2026-12-23). The Sandbox index counts these, and nba.html reads the same function. A Production key carries the market
    (qlines_2H_under|nba_2hu); the rule's paper row carries the family (qlines_2H_under|nba_qlines), so the rule name is the join."""
    prod_lanes = PROD_LANES if prod_lanes is None else prod_lanes
    return {k.split("|", 1)[0]: k for k, lane in prod_lanes.items() if _prod_section(k, lane) == "NBA"}


def index_name(r):
    """A Sandbox row's name in the index, from the shared name map (2026-12-01): lane_names for a daily-market lane, rule_names (via
    production_overview.dated_name) for a soccer rule, else the registered label, dated the same way the Production page dates it."""
    import lane_names as LN
    import production_overview as PO
    src = r["name"]
    return LN.display(src) or PO.dated_name(dict(name=r["meta"]["label"].split(" (")[0], key=f'{src}|{r["sport"]}'))


def _index_entries(rows, prod_lanes=None):
    """{section: [dict(key, name, n, roi, prod, live)]}: the Sandbox rows, every page's ACTIVE lanes, and the Production lanes on their live record under the
    name the Production page prints. A retired lane is never listed (2026-12-01)."""
    prod_lanes = PROD_LANES if prod_lanes is None else prod_lanes
    out = {}
    seen = set()
    try:
        import production_live as PL
        blob = PL.load()
    except Exception:                                           # noqa: BLE001
        blob = None
    for r in rows:
        if r.get("v") == "retired":
            continue
        f = family(r["sport"])
        key = r.get("pair") or f'{r["name"]}|{r["sport"]}'
        _name, roi, n, kind = index_figure(r, blob)             # a Production lane on its live record (2026-11-29, #581)
        name = index_name(r)
        if key in prod_lanes:                                   # the Production page's own name and live record for this pair
            lv = prod_lanes[key].get("live") or {}
            name, roi, n, kind = prod_lanes[key]["name"], lv.get("roi"), lv.get("n") or 0, "live"
        seen.add(key)
        out.setdefault(INDEX_SECTION.get(f, f), []).append(dict(key=key, name=name, n=n, roi=roi, prod=bool(r["prod"]) or key in prod_lanes, live=kind == "live"))
    try:                                                         # NBA: exactly the rows the NBA page's "rules running" tile counts (2026-12-01)
        import nba_page as NP
        nba_prod = nba_production_keys(prod_lanes)
        for r in NP.running_rows():
            key = f'{r["name"]}|{r.get("sport") or ""}'
            e = dict(key=key, name=r.get("label") or r["meta"]["label"], n=r["a"]["n"], roi=r["a"]["roi_fee"], prod=bool(r.get("prod")), live=bool(r.get("prod")))
            pkey = key if key in prod_lanes else nba_prod.get(r["name"])      # the Production lane of this rule: its key carries the market (nba_2hu), the paper row's carries nba_qlines
            if pkey:
                lv = prod_lanes[pkey].get("live") or {}
                e.update(name=prod_lanes[pkey]["name"], n=lv.get("n") or 0, roi=lv.get("roi"), prod=True, live=True)
                seen.add(pkey)
            seen.add(key)
            out.setdefault("NBA", []).append(e)
    except Exception:                                           # noqa: BLE001
        pass
    import page_lanes
    from_page = set()
    for page, sec in PAGE_SECTION.items():                      # a page this build rendered: its index row is exactly the lanes it lists (2026-12-01)
        if PAGE_HTML.get(page):
            out[sec] = page_lanes.running(PAGE_HTML[page])
            from_page.add(sec)
    for key, lane in sorted(prod_lanes.items()):                # own-feed Production lanes (dips, soccer rules, Econ, gas, the S&P sweep, NBA 2H over)
        sec = _prod_section(key, lane)
        if key in seen or not sec or sec in from_page:
            continue
        lv = lane.get("live") or {}
        out.setdefault(sec, []).append(dict(key=key, name=lane["name"], n=lv.get("n") or 0, roi=lv.get("roi"), prod=True, live=True))
    # Combo: closed 2026-12-03 (Olu, Combo page review) and archived: no line is running, so it has no row here (its records are in the Archives).
    try:                                                         # Trading: what trading.html lists as running + scheduled (2026-12-01)
        out["Trading"] = trading_index_entries()
    except Exception:                                           # noqa: BLE001
        out.setdefault("Trading", [])
    return out


def trading_index_entries(now=None):
    """The Trading page's lanes as it counts them (its "rules running" + "scheduled" tiles): the running earnings & news families, the momentum
    rules (running once momentum starts, scheduled before), and any running Invest or breakout rule. Names are the page's own."""
    import earnings_news as E
    import earnings_news_build as EB
    out = []
    summ = E.summary(E.load())
    for k in E.FAMILIES:
        if summ[k].get("role") == "running":
            out.append(dict(key=k, name=EB.NAMES.get(k, k), n=summ[k]["settled"], roi=summ[k]["avg_net"], prod=False, live=False))
    try:
        import momentum_rot_build as MB
        res = MB.M.load().get("results") or {}
        for v in MB.M.VARIANTS:
            r = res.get(v) or {}
            out.append(dict(key=v, name=MB.NAMES.get(v, v), n=r.get("closed", 0), roi=None, prod=False, live=False))
        try:
            import momentum_k5 as K
            out.append(dict(key=K.LANE, name=K.NAME, n=(K.load().get("result") or {}).get("closed", 0), roi=None, prod=False, live=False))
        except Exception:                                       # noqa: BLE001
            pass
    except Exception:                                           # noqa: BLE001
        pass
    extra = trading_totals(now)["rules"] - sum(1 for e in out if e["key"] in E.FAMILIES)   # Invest / breakout rules the tiles count, unnamed here
    try:
        import momentum_rot_build as MB
        extra -= MB.counts()[0] if MB.started(now) else 0
    except Exception:                                           # noqa: BLE001
        pass
    for i in range(max(0, extra)):
        out.append(dict(key=f"other_{i}", name="", n=0, roi=None, prod=False, live=False))
    return out


def best_worst(es):
    """(best, worst) of the readable lanes (10+ settled, a figure): the best is the top POSITIVE record, never a loser (2026-12-01); the worst is the
    lowest of the rest. Either is None when there is nothing to show."""
    read = [e for e in es if e["n"] >= EARLY_N and e["roi"] is not None]
    best = max((e for e in read if e["roi"] > 0), key=lambda e: e["roi"], default=None)
    worst = min((e for e in read if e is not best), key=lambda e: e["roi"], default=None)
    return best, worst


def sport_index(rows, prod_lanes=None):
    """The Sandbox is an index (2026-11-28, Olu): one line a page, its lanes, how many are in Production, the best and the worst readable record (10+ settled, after fees;
    a Production lane on its LIVE record, marked live), and the link to the page. The full tables are below, folded."""
    secs = _index_entries(rows, prod_lanes)
    try:                                                         # an archived tab (out of the nav, its records on the Archives entry) has no index row
        gone = {site_chrome.PAGES_LABEL_KEY.get(f, f.lower()) for f in secs} & set(site_chrome.archived_tabs())
        secs = {f: v for f, v in secs.items() if site_chrome.PAGES_LABEL_KEY.get(f, f.lower()) not in gone}
    except Exception:                                           # noqa: BLE001
        pass
    order = sorted(secs, key=lambda f: (-sum(e["prod"] for e in secs[f]), -len(secs[f]), f))
    pr = lambda x: f"{x * 100:+.1f}%".replace("-", "−")      # noqa: E731
    body = ""
    for f in order:
        es = secs[f]
        best, worst = best_worst(es)
        lab = lambda e: f'{esc(e["name"])} {pr(e["roi"])} ' + (f'· live {e["n"]}' if e["live"] else f'on {e["n"]}')      # noqa: E731
        page = INDEX_PAGE.get(f) or FAMILY_PAGE.get(f.lower())
        link = f'<a href="./{page}">{esc(f)} page</a>' if page else "—"
        body += (f'<tr><td><b>{esc(f)}</b></td><td class="num">{len(es)}</td><td class="num">{sum(1 for e in es if e["prod"])}</td>'
                 f'<td>{lab(best) if best else "—"}</td><td>{lab(worst) if worst else "—"}</td><td>{link}</td></tr>')
    return ('<section id="index"><h2>Index by sport</h2><p class="shell-kicker">Every lane is on its own sport page, near the top; this page only indexes them · best and worst are records of 10+ settled, after fees · a lane in Production is read on its live record</p>'
            '<div class="tbl"><table class="sport-index"><tr><th>Sport</th><th class="num">Lanes</th><th class="num">In Production</th><th>Best</th><th>Worst</th><th>Page</th></tr>'
            f'{body}</table></div></section>')


def sport_sections(d, rows):
    """One folding section per sport: Production and the strongest records first."""
    fams = {}
    for r in rows:
        fams.setdefault(family(r["sport"]), []).append(r)
    order = sorted(fams, key=lambda f: (-sum(r["prod"] for r in fams[f]),
                                        -sum(r["a"]["n"] for r in fams[f])))
    out = []
    for f in order:
        ranked = rank_rows(fams[f])
        rs = [r for _rk, _p, r in ranked]
        n_prod = sum(r["prod"] for r in rs)
        # The top of the ranking, named in the summary, so the order is visible without
        # opening the section. Only a readable pair can be "best" — never a provisional one.
        best = next((r for rk, prov, r in ranked if rk and not prov), None)
        bits = [f"{len(rs)} tested"] + ([f"{n_prod} in Production"] if n_prod else [])
        if best:
            bits.append(f"best: {best['meta']['label'].split(' (')[0]} "
                        f"{best['a']['won'] - best['a']['expected']:+.1f} wins v the price "
                        f"on {best['a']['n']}")
        out.append(f"""<details class="sport"><summary><b>{esc(f)}</b>
<span class="mut"> · {esc(' · '.join(bits))}</span></summary>
{market_folds(d, rs, f) if len({_base_sport(r["sport"]) for r in rs}) > 1 else '<div class="tbl"><table>' + SPORT_HEAD + ''.join(_row(r, rk, prov) for rk, prov, r in ranked) + '</table></div>'}
{league_panel(d, rs) if f in BY_LEAGUE else ''}
{definitions(rs)}</details>""")
    return "\n".join(out)


TRADE_HEAD = ('<tr><th>Rule</th><th>Verdict</th><th class="num">Entry days</th>'
              '<th class="num">Trades</th><th class="num">Mean per day</th>'
              '<th class="num">Edge</th><th class="num">Net per trade</th><th class="num">Last</th></tr>')   # percent, no amounts (2026-11-28)


def _trade_day(value):
    """A stored YYYY-MM-DD trading day as 'Oct 6'. Anything else is a dash."""
    text = str(value or "")[:10]
    try:
        day = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return "—"
    return f"{fmt._MONTHS[day.month - 1]} {day.day}"


RECORD_ONLY = "record only — not sent to Alpaca (needs a market-on-close order)"
# Where the lane runs. Named here once, so the page and its test cannot drift apart.
TRADE_RUNNER = ("market_track.py and market_exec.py in edge-machine, on edge-vps "
                "(edge-market.timer, weekdays 16:10 ET)")


def load_fills(path=None):
    """data/market_fills.json as the VPS published it (market_exec.reconcile), or None."""
    import market_exec as MX
    try:
        with open(path or MX.FILLS, encoding="utf-8") as fh:
            rep = json.load(fh)
    except (OSError, ValueError):
        return None
    return rep if isinstance(rep, dict) and isinstance(rep.get("summary"), dict) else None


def _rule_tag(name):
    """A rule's id on the execution line, or "removed rule" for one off the board: its shares
    can still be held at the broker (an exit-only rule is still selling them), but the page
    does not name a rule it no longer shows (2026-10-20)."""
    import market_track as MT
    return "removed rule" if MT.rule_removed(name) else name


def _shared_tags(held):
    """'DAL 24: [sw_gap_down_reversal 12] [sw_rsi2_pullback 12]' for each stock two or more
    rules hold: one position at the broker, one trade per rule in the record. One small
    badge per rule, so the line wraps on a phone instead of clipping one long badge."""
    tags = []
    for h in held or []:
        parts = h.get("rules") or []
        if len({p.get("rule") for p in parts}) < 2:
            continue
        badges = " ".join(f'<span class="badge">{esc(_rule_tag(p.get("rule")))} {int(p.get("qty") or 0)}</span>'
                          for p in parts)
        tags.append(f'<span class="trade-shared">{esc(h.get("symbol"))} {int(h.get("qty") or 0)}: {badges}</span>')
    return " · ".join(tags)


def _close_entry_on_board():
    """True while a rule still on the board enters at the close (none since 2026-10-20)."""
    import market_track as MT
    return any(r.get("entry") == "close" and not MT.rule_removed(n) for n, r in MT.RULES.items())


def trade_exec_html(fills, exiting=0):
    """The one-line Alpaca execution count, and its closed detail fold.

    The counts are the fill check's (market_exec.order_counts): every order sent, how many
    filled, how many finished with nothing filled, and how many are still working. Where two
    rules hold the same stock the line tags each rule's share. `exiting` is the open ledger
    rows on the exit-only removed rules (market_track.exiting): the line counts them, unnamed.
    """
    orders = ((fills or {}).get("summary") or {}).get("orders")
    if not orders:
        return ('<p class="sm trade-exec">Alpaca paper execution: no fill check has been '
                'published yet.</p>')
    since = orders.get("since")
    head = (f'Alpaca paper execution{" since " + esc(_trade_day(since)) if since else ""}: '
            f'{int(orders.get("sent") or 0)} sent · {int(orders.get("filled") or 0)} filled · '
            f'{int(orders.get("unfilled") or 0)} unfilled')
    if orders.get("working"):
        head += f' · {int(orders["working"])} waiting for the open'
    if exiting:
        head += f' · removed rule · exiting ({int(exiting)} open)'
    tags = _shared_tags(fills.get("held"))
    s = fills["summary"]
    held = fills.get("held") or []
    held_li = "".join(
        f'<li>{esc(h.get("symbol"))} {int(h.get("qty") or 0)}: '
        + esc(", ".join(f'{_rule_tag(p.get("rule"))} {int(p.get("qty") or 0)}' for p in h.get("rules") or []))
        + '</li>' for h in held)
    cost = ("nothing filled against a recorded price yet" if not s.get("fills") else
            f'{int(s["fills"])} fills matched to the record, measured cost '
            f'{s["mean_bps"]:+.1f}bp a side on average against the '
            f'{float(s.get("assumed_bps_per_side") or 0):.0f}bp the record first assumed; the rules '
            f'table charges the measured cost')
    drift = (f'<b class="neg">{int(s["orphans"])} fill(s) have no trade in the record.</b> '
             if s.get("orphans") else "")
    updated = fills.get("updated")
    detail = (
        '<details class="fold trade-exec-detail"><summary>Execution detail</summary>'
        f'<p class="sm">Each order is one rule\'s trade: its id is made from the trade, so the '
        f'account and the record match fill by fill, and two rules on one stock are two orders '
        f'sized separately. {esc(cost)}. {drift}</p>'
        + (f'<p class="sm">Held now, by rule:</p><ul class="sm">{held_li}</ul>' if held_li else
           '<p class="sm">Nothing is held now.</p>')
        + '<p class="sm mut">'
        + (f'The overnight rule is {esc(RECORD_ONLY)}. ' if _close_entry_on_board() else "")
        + (f'Fill check published {esc(_ct_phrase(updated))}.' if updated else "")
        + '</p></details>')
    return (f'<p class="sm trade-exec">{head}{(" · held by two rules: " + tags) if tags else ""}</p>{detail}')


def cost_note_html(cost):
    """How the cost a side is derived, under the rules table (market_track.measured_cost)."""
    import market_sources as MS
    import market_track as MT
    assumed = MS.COST_BPS_PER_SIDE
    if not cost:
        return (f'<p class="sm trade-cost">Cost: {assumed:g}bp a side, assumed. No Alpaca fill check '
                f'has been published, so nothing has measured it yet.</p>')
    since = f" since {_trade_day(cost['since'])}" if cost.get("since") else ""
    return (f'<p class="sm trade-cost">Cost a side is <b>measured</b> from the Alpaca paper fills: '
            f'<b>{cost["pooled"]:+.1f}bp</b> over {cost["n"]} fills{esc(since)}, against the '
            f'{assumed:g}bp a side the record first assumed, which is shown beneath each figure.</p>'
            '<details class="fold trade-cost-detail"><summary>How the cost is measured</summary>'
            f'<p class="sm">From 2026-10-29 every rule is judged at the mean adverse gap between each '
            f'Alpaca paper fill and the open the record used, positive on both sides. It rolls: the '
            f'fill check reads the last 120 days of orders every weekday. A rule with '
            f'{MT.MIN_RULE_FILLS}+ fills of its own is charged its own mean; one with fewer is '
            f'charged the mean over all fills. It is more than slippage: the record\'s open is '
            f'IEX\'s first print, and an order fills in the opening auction.</p>'
            f'<p class="sm">The ledger still stores each trade at {assumed:g}bp a side; the page '
            f'charges the measured cost when it judges. Entry and exit rules are unchanged.</p></details>')


def trading_rows(md, cost=None):
    """The trading lane: one row per rule, counted per ENTRY DAY (see market_track).

    With `cost` (market_track.measured_cost) each row is judged at the cost the Alpaca fills
    measured, and the 5bp the ledger assumes is shown under each figure for comparison."""
    import market_sources as MS
    import market_track as MT
    import sport_page
    rows = []
    for r in sorted(MT.report(md, cost=cost), key=lambda r: (MT.VERDICTS[r["verdict"]][2], -r["days"])):
        meta = MT.RULES[r["rule"]]
        badge = sport_page.verdict_badge(dict(v=r["verdict"], a={"n": r["days"]}), floor=MT.READ_FLOOR)
        more = (f'<div class="sm mut">{MT.READ_FLOOR - r["days"]} more entry days to read</div>'
                if r["verdict"] == "early" else
                f'<div class="sm mut">{esc(meta["retired"])}</div>' if r["verdict"] == "retired" else "")
        pc = lambda x: "—" if x is None else f'<span class="{fmt.tone(x, ".2f", 100)}">{fmt.pct(x, digits=2, sign=True)}</span>'
        # A stock pick is judged against SPY over its own days; a timing rule on an index or a
        # coin against cash, since set against its own asset it would show zero edge by design.
        vs = "v cash" if meta.get("bench") == "cash" else "v SPY"
        # A rule market_exec does not send (it would need a market-on-close order) says so on
        # its own row: its record is graded like every other, but no Alpaca order backs it.
        record_only = (f'<div class="sm mut trade-record-only">{esc(RECORD_ONLY)}</div>'
                       if meta.get("entry") == "close" else "")
        # Judged at the measured cost; the same record at the ledger's assumed 5bp sits under
        # each figure, so the change of cost is visible rather than silent.
        a = r.get("assumed")
        assumed_bps = MS.COST_BPS_PER_SIDE
        # Short lines only: a wider table scrolls inside its card and loses its sticky header.
        was = lambda x: f'<div class="sm mut trade-assumed">{assumed_bps:g}bp: {x}</div>'
        plain = lambda x: "—" if x is None else fmt.pct(x, digits=2, sign=True)
        measured = bool(a) and r["cost_from"] != "assumed"
        cost_line = (f'<div class="sm mut trade-cost-line">cost {r["cost_bps"]:.1f}bp a side, measured</div>'
                     if measured else
                     f'<div class="sm mut trade-cost-line">cost {r.get("cost_bps", assumed_bps):g}bp a side, assumed</div>')
        cost_about = (f'<div class="sm mut trade-cost-from">Charged {r["cost_bps"]:.1f}bp a side, measured '
                      f'over {esc(r["cost_from"])}; the {assumed_bps:g}bp figures beneath are the record '
                      f'at the cost first assumed.</div>' if measured else "")
        if a and a["verdict"] != r["verdict"]:
            more += was(esc(MT.VERDICTS[a["verdict"]][0]))
        rows.append(f"""<tr><td><b>{esc(meta['label'])}</b>
<div class="sm mut">{esc(meta['lane'].title())} · {esc(r['rule'])}</div>{cost_line}{record_only}</td>
<td>{badge}{more}</td>
<td class="num">{r['days']}</td>
<td class="num">{r['trades']}<div class="sm mut">{r['open']} open</div></td>
<td class="num">{pc(r['mean'])}<div class="sm mut">{fmt.tstat(r['t']) if r['days'] > 1 else ''}</div>{was(plain(a['mean'])) if a else ''}</td>
<td class="num">{pc(r['edge'])}<div class="sm mut">{vs}{(" · " + fmt.tstat(r['edge_t'])) if r['days'] > 1 else ''}</div>{was(plain(a['edge'])) if a else ''}</td>
<td class="num {cls(r['total'])}">{pc(r['total'] / (MT.STAKE * r['trades'])) if r['trades'] else '—'}{was(plain(a['total'] / (MT.STAKE * r['trades']))) if a and r['trades'] else ''}</td>
<td class="num mut sm">{esc(_trade_day(r['last']))}</td></tr>
<tr class="rule-about"><td colspan="8"><details class="rule-more"><summary>What this rule does</summary>
<div class="sm mut">{esc(meta['note'])}</div>{cost_about}
<div class="sm mut">Backtest before the lane went live ({esc(_trade_day((r.get('research_window') or ['', ''])[0]))} to
{esc(_trade_day((r.get('research_window') or ['', ''])[1]))}, not part of the record above):
{r['research_days']} entry days, {r['research_trades']} trades,
{'—' if r['research_edge'] is None else fmt.pct(r['research_edge'], digits=2, sign=True)} a day {vs}, {fmt.tstat(r['research_t'])}.</div></details></td></tr>""")
    return "\n".join(rows)


def _as_now(now):
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    return now_dt.astimezone(timezone.utc)


_FOOT = "Read-only static export · rebuilt by GitHub Actions · research, not betting advice."


def _week_crumb(slug):
    """2026-W39 -> W39. The archive trail uses the short week name."""
    if slug == "undated":
        return "Undated"
    match = re.fullmatch(r"\d{4}-(W\d{2})", slug or "")
    return match.group(1) if match else (slug or "")


def _archive_document(title, description, sections, body, now_dt, crumb):
    return site_chrome.document(
        title, description, "sandbox", sections,
        site_chrome.stamp(now_dt), body,
        script_src="./site.js", scripts=("./tables.js",),
        prefix="../", crumb=crumb,
    )


def archive_index_html(groups, now_dt):
    links = _archive_links(groups, "./")
    body = f"""<h1>Archive</h1>
<p class="lede">Settled bets older than the last {RECENT_DAYS} days in America/Chicago, one page per ISO week. Each bet is here or on the Sandbox, never both. Paper only.</p>
<section id="weeks">
<h2>Weeks</h2>
{links or '<div class="note">Nothing archived.</div>'}
</section>
<p><a href="../sandbox.html#archive">Back to the Sandbox</a></p>
<footer>{_FOOT}</footer>
"""
    return _archive_document(
        "Edge Machine · Archive",
        "Settled Sandbox bets by week.",
        (("weeks", "Weeks"),),
        body, now_dt,
        (("Archives", "../sandbox.html"), ("Archive", None)),
    )


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
           "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _ct_phrase(value):
    """5:15 PM CT Sep 28. The clock is America/Chicago, including the date."""
    local = fmt.chicago(value)
    return f"{fmt.clock(value)} {_MONTHS[local.month - 1]} {local.day}"


def _outage_days(o):
    start = fmt.chicago(o["start"])
    end = fmt.chicago(o["end"])
    if end < start:
        start, end = end, start
    return start.date(), end.date()


def outage_sentence(o):
    """The plain-English line for one outage. Times come from the record.

    A later outage with the same shape — nothing logged, nothing back-filled —
    gets the same sentence. One that did log, or was back-filled, does not claim
    the counts are a hole.
    """
    span = f"from {_ct_phrase(o['start'])} to {_ct_phrase(o['end'])}"
    if o.get("logged") is False and o.get("backfilled") is False:
        return (f"No quotes were logged {span} because of a tracker failure. "
                "Counts for those days are lower for that reason, not because of fewer opportunities.")
    if o.get("backfilled") is True:
        return ""
    return (f"The tracker failed {span}. "
            "Counts for those days are lower for that reason, not because of fewer opportunities.")


def outage_notes(d, day_lo=None, day_hi=None):
    """Note HTML for outages whose Chicago dates overlap [day_lo, day_hi].

    day_lo and day_hi both None means the counts cover the whole record, which
    is what a lane total does. Empty when nothing overlaps, so a page with no
    outage in range is unchanged. The trailing newline is part of the note, so
    dropping the note puts the surrounding markup back where it was.
    """
    if not d:
        return ""
    bits = []
    for o in (d.get("meta") or {}).get("outages") or []:
        if not isinstance(o, dict) or not o.get("start") or not o.get("end"):
            continue
        if day_lo is not None and day_hi is not None:
            a, b = _outage_days(o)
            if a > day_hi or b < day_lo:
                continue
        text = outage_sentence(o)
        if text:
            bits.append(f'<div class="note">{esc(text)}</div>')
    if not bits:
        return ""
    return "\n".join(bits) + "\n"


def _week_bounds(slug):
    """(Monday, Sunday) for an ISO week slug, or None for the undated bucket."""
    if not slug or slug == "undated":
        return None
    try:
        monday = datetime.strptime(slug + "-1", "%G-W%V-%u").date()
    except ValueError:
        return None
    return monday, monday + timedelta(days=6)


def archive_week_html(slug, rows, now_dt, d=None):
    rows_html, n = settled_rows({"quotes": rows})
    label = "Undated" if slug == "undated" else slug
    noun = "bet" if n == 1 else "bets"
    bounds = _week_bounds(slug)
    note = outage_notes(d, *bounds) if d is not None and bounds else ""
    body = f"""<h1>Archive · {esc(label)}</h1>
<p class="lede">{n:,} settled {noun}. Paper only. <a href="./index.html">All weeks</a> · <a href="../sandbox.html#recently-settled">Recently settled</a></p>
{note}{_tools("Search contests…", "Search this week", view=True) if n else ""}
{_sortable(HIST_HEAD, rows_html) if n else '<div class="note">Nothing settled this week.</div>'}
<footer>{_FOOT}</footer>
"""
    return _archive_document(
        f"Edge Machine · {label}",
        f"Sandbox bets settled in {label}.",
        (),
        body, now_dt,
        (("Archives", "../sandbox.html"), ("Archive", "./index.html"),
         (_week_crumb(slug), None)),
    )


def hide_refused_tours(d):
    """A page copy with reset-lane bets on a refused tour left out.

    The ledger file is not written. Stored rows stay where they are.
    pm_combo4 is not a reset lane, so its baskets stay in this copy.
    """
    if not d:
        return d
    out = dict(d)
    out["quotes"] = [q for q in (d.get("quotes") or []) if not S.tennis_refused_row(q)]
    if "_archive" in d:
        out["_archive"] = [q for q in (d.get("_archive") or []) if not S.tennis_refused_row(q)]
    return out


def hide_removed(d):
    """A page copy with removed quotes, coverage, and feed status left out.

    The ledger file is not written. Stored rows stay where they are. Weather
    and the tip lanes use the same gate.
    """
    if not d:
        return d
    out = dict(d)
    out["quotes"] = [q for q in d.get("quotes") or [] if not S.removed_row(q)]
    if "_archive" in d:
        out["_archive"] = [q for q in d.get("_archive") or [] if not S.removed_row(q)]
    cov = d.get("coverage")
    if cov:
        out["coverage"] = {
            sp: {name: n for name, n in (cells or {}).items()
                 if not S.lane_removed(name, sp)}
            for sp, cells in cov.items()
            if sp not in S.REMOVED_SPORTS and sp not in S.REMOVED_VENUE_SPORTS}
    status = d.get("feed_status")
    if status:
        out["feed_status"] = {k: v for k, v in status.items() if k not in S.REMOVED_SOURCES}
    return out


def render_pages(now=None, d=None, st=None):
    """Sandbox HTML, the archive index, and {{week slug: week HTML}}.

    Presentation only. `now` is the build time the 7-day window is measured from.
    Removed rows stay in the ledger. Headlines, counts and the bet tables use a
    copy without them. Baseline, comparison and verdict keep the full ledger,
    so hiding a lane does not move a kept lane's numbers. Each stamp row uses
    that ledger minus only the source being judged.
    """
    raw = T.load() if d is None else d
    shown = hide_refused_tours(hide_removed(raw))
    st = T.load_stages() if st is None else st
    now_dt = _as_now(now)
    sandbox = _sandbox_html(shown, st, now_dt, full=raw)
    recent, older = partition_settled(shown, now_dt, st)
    groups = archive_groups(older)
    weeks = {slug: archive_week_html(slug, groups[slug], now_dt, shown) for slug in _week_order(groups)}
    return sandbox, archive_index_html(groups, now_dt), weeks


def archive_documents(now=None, d=None, st=None):
    """{{'archive/index.html': html, 'archive/YYYY-Www.html': html}}."""
    _sandbox, index, weeks = render_pages(now, d=d, st=st)
    out = {"archive/index.html": index}
    for slug, html in weeks.items():
        out[f"archive/{slug}.html"] = html
    return out


def build(now=None, d=None, st=None):
    sandbox, _index, _weeks = render_pages(now, d=d, st=st)
    return sandbox


def _sandbox_html(d, st, now_dt, full=None):
    """`d` is the page copy. `full` is the unfiltered ledger.

    Each lane's own baseline, comparison and verdict read `full`, the ledger
    the tracker assesses. Each stamp row reads `full` minus that source's own
    removed rows, so a kept source matches the unfiltered number and its own
    removed sport does not count. A reset lane's stamp is only the bets logged
    since the tour clock. Blind baselines and every other cross-lane
    total — a leaderboard, a source-by-sport cell, a by-sport or
    by-competition total — read `d`.
    """
    full = d if full is None else full
    for q in T.all_bets(d):
        if q.get("bet") and q.get("status") in _HIST:
            T.note_unreadable_start(q)
    # `scores` decides which stamp rows exist. Each row is judged on `full`
    # minus that source's own removed rows. The blind-baseline table and the
    # by-sport sections below take `d`.
    scores = T.score(d)
    cov = d.get("coverage") or {}
    ou = (d.get("meta") or {}).get("odds_api") or {}
    odds_line = (f" Pinnacle prices come through The Odds API: {ou.get('calls', 0)} of "
                 f"{ou.get('allowance', '?')} allowed paid calls last run, "
                 f"{ou['remaining']} credits left until they reset on the 1st."
                 if ou.get("remaining") is not None else "")
    live_rows, n_live = open_rows(d)
    recent, older = partition_settled(d, now_dt, st)
    groups = archive_groups(older)
    recent_rows, _n_recent = settled_rows({"quotes": recent})
    n_hist = len(recent) + len(older)
    n_void = sum(1 for q in T.bet_rows(d)
                 if q["status"] == "void" and not S.removed_row(q))
    # A stale city-day flag does not make a void a repeat. The void stays in
    # this count and on the settled pages, and out of the city-day count.
    # Weather is not on the page, so its repeats are not in this count.
    n_city = sum(1 for q in T.bet_rows(d)
                 if _cityday_repeat(q) and not S.removed_row(q))
    _city = (f" · {n_city} city-day repeat set aside" if n_city == 1
             else (f" · {n_city} city-day repeats set aside" if n_city else ""))
    today = _chicago_today(now_dt)
    recent_note = outage_notes(d, today - timedelta(days=RECENT_DAYS - 1), today)
    # Lane tables add up every quote ever logged, so they cover any recorded outage.
    lane_note = outage_notes(d)
    archive_links = _archive_links(groups, "./archive/")
    n_unconnected = sum(1 for name, m in S.SOURCES.items()
                        if not m["connected"] and name not in S.REMOVED_SOURCES and not m.get("retired"))
    in_prod = sum(1 for p in (st.get("pairs") or {}).values() if p.get("stage") == "production")
    # Counted over the pairs still running. Pooling every bet ever logged put this at 46%,
    # but 952 of the misses were one retired rule that quoted hundreds of ladder rungs a day
    # and can never improve — a number dragged down by history says nothing about whether the
    # snapshots are working now.
    # Per-lane rows. The baseline, comparison and verdict on each one read
    # `full`; the sport sections then total those rows, which are kept lanes.
    rows = pair_list(full, st)
    live = {(r["name"], r["sport"]) for r in rows if r["v"] != "retired"}
    leads = sorted(x for x in (T.close_lead_min(q) for q in T.bet_rows(d)
                               if (q["source"], q["sport"]) in live)
                   if x is not None and x >= 0)
    close_line = (f" A closing price counts only when taken within {T.CLOSE_MAX_LEAD_MIN} minutes "
                  f"of the start ({sum(1 for x in leads if x <= T.CLOSE_MAX_LEAD_MIN)} of {len(leads)} "
                  f"on the pairs still running).") if leads else ""
    # Eliminated pairs leave the sport sections and the insights, but NOT the reconciliation:
    # every settled bet still has to be accounted for, out of sight or not.
    shown = [r for r in rows if not eliminated(r)]
    vc = {k: sum(1 for r in rows if r["v"] == k and not r.get("gone")) for k in VERDICTS}

    body = f"""<h1>Sandbox</h1>
<p class="lede">Which rules and tipsters are making money, and which are failing. Every one is backed at real prices and settled on real results. Paper only.</p>
{daily_health_card()}
<div class="tiles">
{_prod_tile(in_prod)}
<div class="tile"><b class="{'pos' if vc['proven'] + vc['working'] else ''}">{vc['proven'] + vc['working']}</b><span>working (30+ bets)</span></div>
<div class="tile"><b>{vc['promising']}</b><span>promising (10+ bets)</span></div>
<div class="tile"><b class="{'neg' if vc['noedge'] else ''}">{vc['noedge']}</b><span>no edge</span></div>
<div class="tile"><b>{n_live:,}</b><span>bets running</span></div>
</div>
{_count_note()}
{feed_health(d)}

{sport_index(shown)}

<section id="running">
<h2>Running ({n_live:,})</h2>
<p class="sm mut">Bets still open. The price is the number next to the contest.</p>
{_tools("Search contests…", "Search running bets", view=True) if n_live else ""}
{_sortable(LIVE_HEAD, live_rows) if n_live else '<div class="note">No open bets.</div>'}
</section>

<section id="recently-settled">
<h2>Recently settled ({len(recent):,})</h2>
<p class="sm mut">The last {RECENT_DAYS} days in America/Chicago, through the build date. {n_hist - n_void:,} settled on the record{f" · {n_void} void" if n_void else ""}{_city}; older bets are in the archive.</p>
{recent_note}{_tools("Search contests…", "Search recently settled bets", view=not n_live) if recent else ""}
{_sortable(HIST_HEAD, recent_rows) if recent else f'<div class="note">Nothing settled in the last {RECENT_DAYS} days.</div>'}
</section>

<section id="archive">
<h2>Archive</h2>
<p class="sm mut">One page per week. <a href="./archive/index.html">Archive index</a></p>
{archive_links or '<div class="note">Nothing archived.</div>'}
</section>
{archived_tabs_html()}

<section id="summary">
<details class="sec" open><summary><h2>What the Sandbox says</h2></summary>
<div class="note">{insights(shown)}</div></details>
</section>

<section id="by-sport">
<details class="sec"><summary><h2>Every rule and tipster, by sport</h2><span class="sm mut">the full tables, folded</span></summary>
<div class="folds-ctl"><button type="button" data-fold="sport" data-open="1">Open all</button><button type="button" data-fold="sport" data-open="0">Close all</button></div>
{legend()}
{lane_note}{sport_sections(d, shown)}
{eliminated_section(rows)}
{reconcile(d, rows)}

</details>
</section>

{chaos_html()}

<section id="reference">
<details class="sec"><summary><h2>Reference</h2></summary>
<details class="ref"><summary>Declared but not connected ({n_unconnected})</summary>
<div class="tbl"><table><tr><th>Source</th><th>Why it is not scored</th></tr>{unconnected_rows(d)}</table></div></details>
<details class="ref"><summary>Stamp of approval — every criterion, every source</summary>
<div class="note">The stamp needs <b>{T.APPROVAL['min_bets']}+ settled bets spanning {T.APPROVAL['min_days']}+ days</b>
({T.SPORT_RULES['high']['approval']['min_bets']}+ fresh bets at z ≥ {T.SPORT_RULES['high']['approval']['z_min']:g}, no day span, in high-volume sports),
wins beating the price by z ≥ {T.APPROVAL['z_min']:g}, ROI beating every blind rule on the same contests,
still profitable without its biggest win, and profitable in both halves. Fixed 2026-09-12.</div>
{approval_table(d, scores, full=full, extra=own_ledger_judged())}</details>
{"" if "pinnacle" in S.REMOVED_SOURCES else f'<details class="ref"><summary>Pinnacle v venue</summary>{pinnacle_table(d)}</details>'}
<details class="ref"><summary>Feed coverage on the last run</summary>{coverage_table(cov)}
<div class="note">A cell of the form k of n is quotes matched out of the board rows that lane examined: the right series, before its own band. 0 of 0 means nothing was offered. 0 of n means rows were offered and none qualified. A bare number is a count from a run that stored no denominator.</div></details>
<details class="ref" id="method"><summary>Method</summary><div class="note">
Tipsters and rules name a side and are backed every time; models, books and exchanges state a probability
and are backed only on a {int(T.EDGE_MIN*100)}pp disagreement with the price. <b>Polymarket US</b> is the venue
wherever it lists a contest; <b>Kalshi</b> is the venue for soccer and anything Polymarket US is missing, with
soccer kickoffs taken from ESPN. A contest is logged only with a real book (spread ≤ {int(S.MAX_SPREAD*100)}¢), at the
ask. Until 2026-09-13 the venue was polymarket.com; those bets still settle there but are not counted when a pair is judged.
Quotes logged before the book rule on boxing, cricket and table tennis were voided ({esc(T.PRE_GATE_NOTE)}).{odds_line}{close_line}
A positive ROI under {MIN_N} settled bets is not a finding.</div></details>

</details>
</section>

<footer>Read-only static export · rebuilt by GitHub Actions · research, not betting advice.</footer>
"""
    sections = (
        ("index", "Index"),
        ("running", "Running"),
        ("recently-settled", "Recently settled"),
        ("archive", "Archive"),
        ("summary", "What it says"),
        ("by-sport", "By sport"),
        ("paper-lanes", "Paper lanes"),
        ("reference", "Reference"),
    )
    return site_chrome.document(
        "Edge Machine · Sandbox",
        "Every source and rule under test, per sport, at real prices and settled on real results — what is working and what is not.",
        "sandbox",
        sections,
        site_chrome.stamp(now_dt),
        body,
        script_src="./site.js",
        scripts=("./tables.js",),
    )



# The QA page is gone (2026-09-18): the ladder is Sandbox, then Production by hand.
def _ticks(gate):
    passed = sum(1 for _k, _l, p, _d in gate if p)
    cells = "".join(
        f'<td><span class="{"pos" if p else "neg"}">{"✓" if p else "✗"}</span>'
        f'<div class="sm mut">{esc(det)}</div></td>' for _k, _l, p, det in gate)
    return passed, cells


def gold_orb_html():
    """The Gold Asia-open breakout paper section (gold_orb_build.py, 2026-10-18). Never breaks the page."""
    try:
        import gold_orb_build
        return gold_orb_build.section()
    except Exception as exc:                                    # noqa: BLE001
        return f'<section id="gold-orb"><p class="sm mut">Gold breakout section unavailable ({type(exc).__name__}).</p></section>'


def daily_health_card():
    """The newest twice-daily health report's verdict and its red and amber lines (daily_health.py, 2026-10-30)."""
    try:
        import daily_health
        return daily_health.safe_card()
    except Exception:                                           # noqa: BLE001
        return ""


def chaos_html():
    """The paper lanes that live on their own sport pages (Chaos, resting in-play buys, the 15-Minute Swing, the Weather lanes, Shadows, Club 90, Club 82, the paper
    watches): ONE section of one summary line each (2026-11-28, Olu: the Sandbox only indexes), read from each module's own index table, with links to the sport pages.
    Never breaks the page."""
    import index_line
    pieces = []
    for mod, fn in (("chaos_build", "section"), ("chaos_build", "in_play_index"), ("swing15_build", "index_html"), ("climate_lanes_build", "index_html"),
                    ("soccer_lanes", "shadows_index_html"), ("nba_qlines_build", "index_html"), ("nba_wm_no85_1h", "index_html"), ("club82_build", "index_html"), ("watch_index", "index_html")):
        try:
            pieces.append(getattr(__import__(mod), fn)())
        except Exception as exc:                                    # noqa: BLE001
            if (mod, fn) == ("chaos_build", "section"):
                return f'<section id="chaos"><p class="sm mut">Chaos section unavailable ({type(exc).__name__}).</p></section>'
    lines = "".join(index_line.one_line(p) for p in pieces if p)
    return ('<section id="paper-lanes"><h2>Paper lanes</h2><p class="shell-kicker">Each lane is on its own sport page, near the top; the Sandbox only indexes them · '
            f'paper · not in Production</p><ul class="index-lines sm">{lines}</ul></section>')


def invest_html():
    """The Kalshi Invest big-move section (invest_build.py, 2026-11-06) at the top of the Trading page.
    A placeholder row until the module lands; never breaks the page. -> (html, running rules, settled, open)."""
    import trading_layout as L
    try:
        import invest_build
    except ImportError:
        row = L.rule("invest_big_moves", "Big drops and jumps · fade or follow", "Kalshi Invest", "—", "—", "—", "—",
                     L.sig("research running"),
                     '<p class="sp-def">Up/Down perpetuals on US stocks at 1x, paper only. The rules (fade or follow, '
                     'drop or jump) are being pre-registered and tested on the stocks\' own history first.</p>')
        return (L.section("invest", "Kalshi Invest · big moves (paper)", "research running",
                          L.rules_list([row], key="invest")), 0, 0, 0)
    try:
        return invest_build.section_and_counts()
    except Exception as exc:                                    # noqa: BLE001
        return (f'<section id="invest"><h2>Kalshi Invest · big moves (paper)</h2>'
                f'<p class="sm mut">Section unavailable ({type(exc).__name__}).</p></section>', 0, 0, 0)


def _running_counts():
    """(rules running, settled entries) over the gold and Nasdaq breakouts. Never breaks the page.
    2026-11-11: both lanes retired, so they count nothing."""
    rules = settled = 0
    try:
        import gold_orb as G
        if getattr(G, "LANE_RETIRED", None):
            raise StopIteration
        state = G.load() if os.path.exists(G.PATH) else {"nights": []}
        for v in G.VARIANTS:
            rules += 1
            settled += G.summary([r for r in state.get("nights") or []
                                  if r.get("variant") == v and r.get("anchor") == "utc_0130"])["n"]
    except (Exception, StopIteration):                          # noqa: BLE001
        pass
    try:
        import nasdaq_orb as N
        for s in N.summary(N.load()).values():
            if not s.get("retired"):
                rules += 1
                settled += s["trades"]
    except Exception:                                           # noqa: BLE001
        pass
    return rules, settled


# 2026-11-28: the running rules first (earnings and news, then momentum from its first Friday close); the Invest gap log below them.
TRADING_LEDE = ("Paper lanes: earnings and news calls on Kalshi Invest stocks, and momentum rotation on S&amp;P 500 stocks from its first Friday close. "
                "Below them, the Kalshi Invest gap log (observation only). Paper only. Retired lanes and their records are at the bottom.")


def trading_totals(now=None):
    """What the Trading page's own tiles say (2026-11-29): rules running, settled entries, open now and the newest read of any running lane.
    The Home card reads this instead of the stock-rule ledger the page keeps under Retired. Each lane is read the way the page reads it;
    a lane that cannot be read counts nothing. -> dict(rules, settled, open, last_run)."""
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    run_rules, run_settled = _running_counts()
    try:
        import momentum_rot_build
        mom_rules, mom_closed = momentum_rot_build.counts()
        if momentum_rot_build.started(now_dt):
            run_rules, run_settled = run_rules + mom_rules, run_settled + mom_closed
    except Exception:                                           # noqa: BLE001
        pass
    inv_rules = inv_settled = inv_open = en_rules = en_settled = en_open = 0
    last = []
    try:
        import invest_build
        import invest as I
        _h, inv_rules, inv_settled, inv_open = invest_build.section_and_counts()
        last.append(I.load().get("last_run"))
    except Exception:                                           # noqa: BLE001
        pass
    try:
        import earnings_news as E
        import earnings_news_build
        _h, en_rules, en_settled, en_open = earnings_news_build.section_and_counts()
        last.append(E.load().get("last_run"))
    except Exception:                                           # noqa: BLE001
        pass
    return dict(rules=run_rules + inv_rules + en_rules, settled=run_settled + inv_settled + en_settled,
                open=inv_open + en_open, last_run=max([x for x in last if x] or [None], default=None))


def trading_page(now=None):
    """public_site/trading.html — the paper trading lanes, on their own page.

    2026-11-06 layout: Kalshi Invest first, then the gold and Nasdaq breakouts as one row per
    variant (daily rows in folds), and every retired stock and ETF rule, the Alpaca execution
    detail and the cost and method notes in ONE closed "Retired stock rules" block at the bottom.
    The header tiles count only lanes still running. trading_rows() is unchanged.
    """
    import market_sources as MS
    import market_track as MT
    import earnings_news_build
    import nasdaq_orb_build
    import momentum_rot_build
    import trading_layout as L
    now_dt = now or datetime.now(timezone.utc)
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)
    md = MT.load()
    fills = load_fills()
    cost = MT.measured_cost(fills)
    trade_rules = MT.report(md, cost=cost)
    trade_open = sum(r["open"] for r in trade_rules)
    trade_n = sum(r["trades"] for r in trade_rules)
    invest, inv_rules, inv_settled, inv_open = invest_html()
    run_rules, run_settled = _running_counts()
    try:
        import momentum_rot_build
        mom_rules, mom_closed = momentum_rot_build.counts()
        mom_started = momentum_rot_build.started(now_dt)
    except Exception:                                           # noqa: BLE001
        mom_rules = mom_closed = 0
        mom_started = False
    # 2026-11-28: the tiles say what is running and what is only scheduled (momentum starts at its first Friday close).
    mom_running, mom_scheduled = (mom_rules, 0) if mom_started else (0, mom_rules)
    run_rules, run_settled = run_rules + mom_running, run_settled + (mom_closed if mom_started else 0)
    try:
        _h, en_rules, en_settled, en_open = earnings_news_build.section_and_counts()
    except Exception:                                           # noqa: BLE001
        en_rules = en_settled = en_open = 0
    trade_note = (f'<p class="sm trade-source">Run by {esc(TRADE_RUNNER)}. The table is each '
                  f'rule\'s <b>paper record</b> since its registration, every signal at the bar\'s '
                  f'open; it is not the Alpaca account.</p>'
                  f'{trade_exec_html(fills, MT.exiting(md))}')
    try:
        import invest_build
        inv_retired = invest_build.retired_html()
    except Exception:                                           # noqa: BLE001
        inv_retired = ""
    still = f"{trade_open:,} still open" if trade_open else "all closed"
    try:                                                        # 2026-12-03: the retired earnings and news families are counted in the summary
        import earnings_news as _EN
        en_n = len(_EN.RETIRED_FAMILIES)
    except Exception:                                           # noqa: BLE001
        en_n = 0
    en_txt = f" · {en_n} earnings and news famil{'y' if en_n == 1 else 'ies'}" if en_n else ""
    retired = f"""<section id="retired"><details class="fold sp-retired"><summary><h3>Retired rules</h3><span class="sm mut">· Kalshi Invest big moves{en_txt} · gold and Nasdaq breakouts · {len(trade_rules)} stock rules · {trade_n:,} trades logged · {still} · records kept</span></summary>
{inv_retired}
{earnings_news_build.retired_html()}
{gold_orb_html()}
{nasdaq_orb_build.safe_section()}
{trade_note}
<h3>Stock and ETF rules, retired</h3>
<div class="tbl"><table><thead>{TRADE_HEAD}</thead><tbody>{trading_rows(md, cost)}</tbody></table></div>
{cost_note_html(cost)}
<p class="sm mut">Twelve earlier rules (retired 2026-10-04 and 2026-10-20) are off the board; their trades stay in the ledger.</p>
<details class="fold trade-method"><summary>How the record is kept</summary>
<div class="note sm">Each rule is <b>pre-registered</b>: its thresholds and the reason for them are fixed before it
logs a trade. A trade is logged only from bars that closed BEFORE it, and enters at the <b>next</b> bar's open —
never the signal bar's close. Costs are charged on entry and exit, at the cost the Alpaca fills measured
(above the table); the ledger itself stores each trade at the {MS.COST_BPS_PER_SIDE:g}bp a side first assumed.
<b>Judged per entry day</b>, because names bought the same morning rise and fall together, and against
<b>SPY over the identical days</b>: beating a rising market is not an edge. Read at {MT.READ_FLOOR}+ entry days
(<i>Working</i>, <i>No edge</i> or <i>Proven</i>); from {MT.EARLY_N} it is <i>Collecting n/{MT.READ_FLOOR}</i>
with its lean, <i>Promising</i> or <i>Behind</i>; under {MT.EARLY_N} a rule is only <i>Too early</i>. Open <b>What this rule does</b> under a row for its definition.</div>
</details>
</details></section>"""
    body = f"""<h1>Trading</h1>
<p class="lede">{TRADING_LEDE}</p>
<div class="tiles">
<div class="tile"><b>{run_rules + inv_rules + en_rules}</b><span>rules running</span></div>
<div class="tile"><b>{mom_scheduled}</b><span>scheduled{f" · from the {esc(momentum_rot_build.M.START_CHECK)} close" if mom_scheduled else ""}</span></div>
<div class="tile"><b>{run_settled + inv_settled + en_settled:,}</b><span>settled entries, running rules</span></div>
<div class="tile"><b>{inv_open + en_open:,}</b><span>open now</span></div>
</div>
{earnings_news_build.safe_section()}
{momentum_rot_build.safe_section()}
{invest}
{retired}
<footer>Read-only static export · rebuilt by GitHub Actions · research, not betting advice.</footer>
"""
    return site_chrome.document(
        "Edge Machine · Trading",
        "Paper trading lanes: earnings and news calls on Kalshi Invest stocks; retired lanes and stock rules kept at the bottom.",
        "trading",
        ((earnings_news_build.SECTION_ID, "Earnings & news"), (momentum_rot_build.SECTION_ID, "Momentum rotation"), ("invest", "Invest gaps"),
         ("retired", "Retired")),
        site_chrome.stamp(now_dt),
        body,
    )


def _count_note():
    """What counts as in Production, one closed fold under the tiles (the same words as Home)."""
    import production
    return (f'<details class="fold"><summary class="sm">What counts as in Production</summary>'
            f'<p class="sm mut">{esc(production.count_note(PROD_LANES))}</p></details>')


# Set by main() around the Sandbox render only (it builds Production first); a Sandbox built any other way shows its own count.
PROD_COUNT = {}


def _prod_tile(fallback):
    """The 'in Production' tile: the Production page's own count (production.count_tile), the same number on Home and Production."""
    import production
    value, sub = production.count_tile(fallback, PROD_COUNT)
    return (f'<div class="tile"><b>{value}</b><span>in Production{(" · " + esc(sub)) if sub else ""}</span></div>')


def not_found_page(now=None):
    """public_site/404.html — GitHub Pages serves it for any missing path.

    Same shell as every page. Links are absolute to the site root because the
    missing path can sit at any depth.
    """
    now_dt = _as_now(now)
    root = site_chrome.SITE_URL
    # The live nav, in its order (2026-11-29): what the header shows, Method included, then the archived tabs, whose pages are still
    # built, each marked archived. Generated, so a tab closed or added changes this list on the next build.
    live = site_chrome.shown_pages("index")
    links = "".join(f'<li><a href="{esc(root + href[2:])}">{esc(label)}</a></li>' for _key, label, href in live)
    shown = {k for k, _l, _h in live}
    gone = [(k, l) for k, l, _h in site_chrome.PAGES if k not in shown and site_chrome.PAGE_FILES.get(k)]
    if gone:
        links += ('<li>Archived: ' + ", ".join(f'<a href="{esc(root + site_chrome.PAGE_FILES[k])}">{esc(l)}</a>' for k, l in gone)
                  + '</li>')
    body = f"""<h1>Page not found</h1>
<p class="lede">Nothing is published at this address. The pages are rebuilt by GitHub Actions, so a link that worked once may have moved.</p>
<div class="note"><b>Go to:</b>
<ul class="weeks"><li><a href="{esc(root)}">Home</a></li>{links}</ul></div>
<footer>{_FOOT}</footer>
"""
    html = site_chrome.document(
        "Edge Machine · Page not found",
        "Nothing is published at this address.",
        "index", (), site_chrome.stamp(now_dt, machine=False), body)
    # Every same-origin asset absolute, so the page works from any missing path.
    return html.replace('href="./', f'href="{root}').replace('src="./', f'src="{root}')


def _write(path, text):
    import owner_scrub
    if path.endswith(".html"):
        text = owner_scrub.scrub(text)                 # the public pages never name the owner (2026-12-01)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def production_and_index(now, d, st, blob, extra=None):
    """Production page and the site root, on one clock.

    The root is the Control Center (control_center.page): its own tiles, one card per
    area, the attention list and the Running list, all read from the same ledger,
    stage file and feed this call renders production.html from. `extra` is
    control_center.inputs(): the NBA board, the trading ledger, the closing-price
    writers and, from the tracker build, the last workflow runs.
    """
    import control_center
    import production
    extra = extra if extra is not None else control_center.inputs()
    prod = label_cells(production.page(d, st, blob, "", now=now,
                                       daily=extra.get("daily"), culture=extra.get("culture"),
                                       soccer_rules=extra.get("soccer_rules"),
                                       nba_value=extra.get("nba_value"), qlines=extra.get("qlines"),
                                       soccer_team_rules=extra.get("soccer_team_rules"),
                                       o35=extra.get("o35"), nba_wm=extra.get("nba_wm"),
                                       top5_dip=extra.get("top5_dip"), arg_dip=extra.get("arg_dip"),
                                       challenger=extra.get("challenger"),
                                       gasweek=extra.get("gasweek")))
    # The Production page's own count (2026-11-29), passed on so Home and the Sandbox show the same Production number.
    index = control_center.page(now, d=d, st=st, blob=blob, extra=extra, prod_count=dict(production.LAST_COUNT), prod_lanes=dict(production.LAST_LANES))
    return prod, index


def main():
    now = datetime.now(timezone.utc)
    import production
    prod_out = os.path.join(os.path.dirname(OUT), "production.html")
    index_out = os.path.join(os.path.dirname(OUT), "index.html")
    # The tracker build is the one that reads the last workflow runs for the Control
    # Center's attention list; a fixture build passes its own inputs and reads nothing.
    try:                                               # the Soccer page first of all (2026-12-01): Home's Soccer card reads its rule count, and the index lists exactly its lanes
        import soccer_build
        PAGE_HTML["soccer"] = soccer_build.build(now=now)
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::soccer page not rebuilt ({type(exc).__name__}: {exc})")
    # Production is built first (2026-11-29): its count (production.LAST_COUNT) is the one the Sandbox tile shows.
    import control_center
    prod_html, index_html = production_and_index(
        now, T.load(), T.load_stages(), production.load_feed(),
        extra=control_center.inputs(runs=os.environ.get("EDGE_SKIP_RUNS") != "1"))
    if os.environ.get("EDGE_SKIP_RUNS") != "1" and control_center.LAST_RUNS_ERROR:
        print(f"::warning::workflow runs not read for the home page ({control_center.LAST_RUNS_ERROR})")
    PROD_COUNT.update(production.LAST_COUNT)          # the Sandbox tile shows the Production page's own count, for this render only
    PROD_LANES.update(production.LAST_LANES)          # and its index reads the Production lanes' live records
    try:
        import daily_markets_build
        PAGE_HTML["daily_markets"] = daily_markets_build.build(now)
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::daily markets page not built ({type(exc).__name__}: {exc})")
    try:
        sandbox, index, weeks = render_pages(now)
    finally:
        PROD_COUNT.clear()
        PROD_LANES.clear()
    _write(OUT, label_cells(sandbox))
    print(f"wrote {OUT}")
    _write(prod_out, prod_html)
    print(f"wrote {prod_out}")
    _write(index_out, index_html)
    print(f"wrote {index_out}")
    trade_out = os.path.join(os.path.dirname(OUT), "trading.html")
    _write(trade_out, label_cells(trading_page(now)))
    print(f"wrote {trade_out}")
    # Soccer rides the same rebuild because it reads the same ledger. A failure here must
    # not cost the Sandbox and Production pages that already rendered above.
    #
    # No Kalshi call happens here. lane-preflight.yml is deliberately `contents: read` with
    # no credentials, and a separate test asserts this job does not run the pre-flight at
    # all, because backup-refresh judges the tracker by its last success and a red
    # pre-flight must not read as a dead tracker. The Soccer page therefore renders the
    # pre-flight file only when one exists, and says how old it is.
    try:
        soccer_out = os.path.join(os.path.dirname(OUT), "soccer.html")
        if not PAGE_HTML.get("soccer"):
            raise RuntimeError("not built")
        _write(soccer_out, label_cells(PAGE_HTML["soccer"]))
        print(f"wrote {soccer_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::soccer page not rebuilt ({type(exc).__name__}: {exc})")
    # Tennis and Cricket read the same ledger. Each failure stays on its own page.
    # The Kalshi pre-flight file is soccer-specific, so neither page reads it.
    try:
        import tennis_build
        tennis_out = os.path.join(os.path.dirname(OUT), "tennis.html")
        _write(tennis_out, label_cells(tennis_build.build(now=now)))
        print(f"wrote {tennis_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::tennis page not rebuilt ({type(exc).__name__}: {exc})")
    try:
        import cricket_build
        cricket_out = os.path.join(os.path.dirname(OUT), "cricket.html")
        _write(cricket_out, label_cells(cricket_build.build(now=now)))
        print(f"wrote {cricket_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::cricket page not rebuilt ({type(exc).__name__}: {exc})")
    # The NFL tab (2026-10-17), the same template and helpers as Cricket.
    try:
        import nfl_build
        nfl_out = os.path.join(os.path.dirname(OUT), "nfl.html")
        _write(nfl_out, label_cells(nfl_build.build(now=now)))
        print(f"wrote {nfl_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::nfl page not rebuilt ({type(exc).__name__}: {exc})")
    # The NHL tab (2026-11-08): two in-play paper lanes after a goal, own ledger (nhl_goal_lanes.py).
    try:
        import nhl_build
        nhl_out = os.path.join(os.path.dirname(OUT), "nhl.html")
        _write(nhl_out, label_cells(nhl_build.build(now=now)))
        print(f"wrote {nhl_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::nhl page not rebuilt ({type(exc).__name__}: {exc})")
    # Daily Markets (2026-11-08): Crypto, Commodities, Econ Daily and Finance Daily on ONE tab, each built by its
    # own builder as before; crypto.html, commodities.html, econ_daily.html and finance_daily.html become redirects.
    try:
        import daily_markets_build
        for path in daily_markets_build.write(now=now, out_dir=os.path.dirname(OUT), page=PAGE_HTML.get("daily_markets")):
            print(f"wrote {path}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::daily markets page not rebuilt ({type(exc).__name__}: {exc})")
    PAGE_HTML.clear()                                  # read by this build's index only
    # The Culture tab (2026-10-16): four observation lanes, own ledger (culture_track.py).
    try:
        import culture_build
        culture_out = os.path.join(os.path.dirname(OUT), "culture.html")
        _write(culture_out, culture_build.build(now=now))
        print(f"wrote {culture_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::culture page not rebuilt ({type(exc).__name__}: {exc})")
    # The Fights page (2026-10-26): boxing and UFC cheap-side lanes, own ledgers (fights_split.py).
    try:
        import fights_build
        fights_out = os.path.join(os.path.dirname(OUT), "fights.html")
        _write(fights_out, fights_build.build(now=now))
        print(f"wrote {fights_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::fights page not rebuilt ({type(exc).__name__}: {exc})")
    # The Leaderboard (2026-10-30): named teams, players and assets ranked on the ledgers above (leaderboard.py).
    try:
        import leaderboard_build
        leaderboard_out = os.path.join(os.path.dirname(OUT), "archive", "leaderboard.html")
        _write(leaderboard_out, leaderboard_build.build(now=now))
        _write(os.path.join(os.path.dirname(OUT), "leaderboard.html"), leaderboard_build.redirect_page())
        print(f"wrote {leaderboard_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::leaderboard page not rebuilt ({type(exc).__name__}: {exc})")
    # The Combo page (2026-11-21, Olu): one paper crypto No + S&P No combo a day (combo_lane.py), in the Leaderboard's menu slot.
    try:
        import combo_build
        combo_out = os.path.join(os.path.dirname(OUT), "combo.html")
        _write(combo_out, combo_build.build(now=now))
        print(f"wrote {combo_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::leaderboard page not rebuilt ({type(exc).__name__}: {exc})")
    # The NBA board reads a file its own job writes four times a day. Rebuilt
    # here too, on the same clock as every other page, so its Upcoming list is
    # filtered by the real time rather than the file's own build stamp.
    try:
        import nba_pace_build
        if os.path.exists(nba_pace_build.SRC):
            nba_out = os.path.join(os.path.dirname(OUT), "nba.html")
            with open(nba_pace_build.SRC, encoding="utf-8") as fh:
                _write(nba_out, nba_pace_build.build(json.load(fh), now=now))
            print(f"wrote {nba_out}")
    except Exception as exc:                                    # noqa: BLE001
        print(f"::warning::nba page not rebuilt ({type(exc).__name__}: {exc})")
    _write(os.path.join(os.path.dirname(OUT), "404.html"), not_found_page(now))
    archive_dir = os.path.join(os.path.dirname(OUT), "archive")
    os.makedirs(archive_dir, exist_ok=True)
    keep = {"index.html", "leaderboard.html"}      # leaderboard.html is written above: the sweep below deleted it on every build (404 on the live site, 2026-12-23)
    _write(os.path.join(archive_dir, "index.html"), label_cells(index))
    for slug, html in weeks.items():
        name = slug + ".html"
        keep.add(name)
        _write(os.path.join(archive_dir, name), label_cells(html))
    for name in os.listdir(archive_dir):
        if name.endswith(".html") and name not in keep:
            os.remove(os.path.join(archive_dir, name))
    print(f"wrote {len(keep)} archive pages in {archive_dir}")
    import owner_scrub
    fixed = owner_scrub.scrub_site(os.path.dirname(OUT))            # any page a builder wrote by its own path
    if fixed:
        print(f"owner name removed from {fixed} page(s) written outside _write")
    return 0


if __name__ == "__main__":
    sys.exit(main())
