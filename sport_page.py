#!/usr/bin/env python3
"""One template for every sport page (redesign, phase 3).

Head, one scope line, four tiles; a filter row whose scope and stage chips drive
the rules and the events together; the Production rules as one compact list, a
row per rule (name, badges, market, record, ROI after fees, won v priced,
evidence n/30, verdict), the first few shown and the rest folded; the Sandbox
rules in the same rows inside a closed fold, sorted by evidence, the too-early
rows greyed and sunk; the events in three tabs, Next 24h, In progress and
Completed (14 days), each empty state saying why; the method folded.

No prose on load. A rule's definition, registration, parameters, dated changes
and recent picks sit in its row's closed "Rule details" fold; nothing in the
Rules section is a sentence until a reader opens one.

Presentation only. Every number is the ledger's own, read through sandbox_build
(pair_list rows, VERDICTS, MIN_N, EARLY_N), sandbox_track (assess, record_text)
and production (the since-Production window, the Early badge). Each sport hands
the template a spec: its rows, the events its rules own, how a rule is named and
defined, and the text of its method fold. Nothing here grades, settles, or
chooses a bet.
"""
import datetime
import re
from datetime import timedelta, timezone

import fmt
import production
import sandbox_build as B
import sandbox_sources as S
import sandbox_track as T
import site_chrome as C

# The events tabs.
NEXT_H = 24
DONE_DAYS = 14
EVIDENCE_FLOOR = T.READ_FLOOR      # "Evidence 4/30"
SANDBOX_OPEN_MAX_PROD = 1             # the Sandbox fold opens on load with this many Production rules or fewer
SANDBOX_OPEN_MAX_ROWS = 4             # ... and this many Sandbox rules or fewer, so Events stays on the first screen
TOO_EARLY_N = B.EARLY_N            # under this many settled, a Sandbox row is too early
# The verdicts a Sandbox row carries while it has too little to say. Phase 4
# owns the vocabulary; this file only reads it.
EARLY_VERDICTS = ("early", "waiting", "nobets")

TOC = (("rules", "Rules"), ("events", "Events"), ("method", "Method"))
SCOPE_KEYS = {"": "clubs", "_cup": "cups", "_intl": "intl"}
SCOPE_WORDS = {"clubs": S.CLUB_SCOPE_LABEL, "cups": S.SCOPE_LABEL["_cup"], "intl": S.SCOPE_LABEL["_intl"]}
FOOT = "Read-only static export · rebuilt by GitHub Actions · research, not betting advice."
_FAR = datetime.datetime.max.replace(tzinfo=timezone.utc)


def esc(x):
    return C.esc("" if x is None else x)


def as_utc(now):
    if now is None:
        return datetime.datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def instant(raw):
    """A stored timestamp as a UTC instant, or None when it cannot be read."""
    if not raw:
        return None
    try:
        return fmt.chicago(raw).astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


# ------------------------------------------------------------------ the spec
def spec(**kw):
    """The page description a sport hands the template.

    family, key, title, description, scope: the words. rows: the Sandbox rows
    (sport_tab.family_rows). events(d, rows, now) -> [event]. rule_name(row),
    definition(d, row) -> html, recent(d, row, now) -> html, market(d, row) -> str,
    unit(row) -> 'bet' | 'market-day'. method(d, rows, now) -> (label, hint, html,
    open). venue: the venue word the empty states name. open_picks(d, rows) ->
    int, or None to count the events' open picks. scoped: whether the scope chips
    are drawn when the rows span more than one scope.
    """
    out = dict(
        family="", key="", title="", description="", scope="", venue="Kalshi",
        rule_name=B.rule_name, definition=default_definition, recent=None,
        market=None, unit=lambda row: str((row.get("a") or {}).get("unit") or "bet"),
        method=None, open_picks=None, scoped=True, events=lambda d, rows, now: [],
        extra_rows=lambda d, rows: [],
        # pooled(rows) -> (record, note): a family whose lanes can share a market pools its own
        # way (Culture counts each market once); None pools the rows (sandbox_record).
        pooled=None,
        # deadline: True when an event's time is a CLOSE, not a start (Culture's markets close; a
        # Trump mentions market closes the moment the word is said). The empty states then speak
        # of closing, not starting; the buckets already key on the event time either way.
        deadline=False,
        # empty_reason(d, rows, idle, now) -> str: why nothing is due in the next 24 hours, for a
        # family that keeps its own ledger and not the tracker's coverage (None: coverage_reason).
        empty_reason=None,
        # record_head: the Record column's header ("Record (games)" where a row's record counts games, NBA 2026-11-05).
        # extra_cols: [(after, header, fn(row) -> html)] cells drawn after the "record" or the "roi" cell, for a page
        # whose rows carry more than the template's figures (NBA: entries won, live fills). A row with extra cells
        # takes the wider grid (.sp-line.is-wide).
        record_head="Record", extra_cols=(),
        # retired: rows for rules retired by hand (sport_tab.retired_rows), drawn in their own
        # folded list under the Sandbox with the record they stopped on and the dated reason.
        # They count in no tile and no Sandbox total.
        retired=(),
        # live (2026-11-11, Soccer): a Production row's record and ROI cells show the follower's LIVE record from its first live bet
        # (production_overview.lane_live, the Production page's own count; raises and versions are notes, never resets), with the row's
        # full paper record under it; the tiles pool exactly those cells. fold_prod: the Production list is a closed fold. compact: the row drops its "Won v priced"
        # and "Evidence" cells (both stay in the fold; the verdict carries the evidence count) and the name may wrap.
        live=False, fold_prod=False, compact=False,
        # group_sandbox (2026-11-28, Soccer): the Sandbox list becomes two folds, the rules being read (10+ settled) and the ones too early (under 10); a retired
        # row leaves it for the Retired block, so no rule is listed twice.
        group_sandbox=False,
        # grid (2026-11-28, NBA): a named column grid for the rows (is-<grid>); extra_cols may sit after "market" as well.
        grid="",
        # retired_extra: html listed under the retired rows (lanes kept outside the tracker, e.g. the NFL page's
        # retired college football cheap-side lanes, 2026-11-11), each its final record and dated reason.
        retired_extra="",
        # retired_lean (2026-12-04, Soccer): a retired row opens to its name and market only; the row and the line under it carry the final record and the dated reason.
        retired_lean=False,
    )
    out.update(kw)
    return out


def event(when, label, picks, href=None, sub="", key=None):
    """One contest (or one market-day) and the picks the rules have on it."""
    return dict(when=when, label=label, href=href, sub=sub, picks=list(picks),
                key=key or (when.isoformat() if when else "", label))


def pick(row, q, text, state, price=None, legs="", href=None, status=None, settled=None):
    """One rule's position on an event.

    `state` is open / watch / won / lost / void / price. `settled` is the
    settlement instant for a settled pick with no readable start.
    """
    return dict(row=row, q=q, text=text, state=state, price=price, legs=legs,
                href=href if href is not None else (S.market_url(q) if q else None),
                status=status, settled=settled)


# ------------------------------------------------------------------ words
def scope_key(row):
    if row.get("scope") in SCOPE_WORDS:        # a row that names its own scope (the Nations League watch is Internationals)
        return row["scope"]
    return SCOPE_KEYS.get(B._scope(row.get("sport") or ""), "clubs")


def stage_key(row):
    return "production" if row.get("prod") else "sandbox"


def is_early(row):
    """A Sandbox row with too little settled to read: greyed and sunk in the table."""
    a = row.get("a") or {}
    return row.get("v") in EARLY_VERDICTS or int(a.get("n") or 0) < TOO_EARLY_N


# ------------------------------------------------------------------ the verdict
# One vocabulary on every page, read off the evidence ladder:
#   Too early            under TOO_EARLY_N settled (no result yet included)
#   Collecting n/30 · Promising | Behind
#                        TOO_EARLY_N up to the read floor, with the lean so far
#   Working | No edge | Proven
#                        at the read floor and over
# The grading is sandbox_build.verdict(), unchanged; only the words are here.
# Removed, Retired and Fails BUILD are not points on the ladder: they say what
# happened to the rule, so they keep their own words.
VERDICT_WORDS = {               # key -> (word, chip class)
    "proven": ("Proven", "y"),
    "working": ("Working", "y"),
    "noedge": ("No edge", "x"),
    "promising": ("Promising", "w"),
    "behind": ("Behind", "n"),
    "early": ("Too early", "n"),
    "control": ("Control", "n"),
    "waiting": ("Too early", "n"),
    "nobets": ("Too early", "n"),
    "removed": ("Removed from Production", "x"),
    "retired": ("Retired", "x"),
    "build_fail": ("Fails BUILD", "x"),
}
COLLECTING = ("promising", "behind")


def verdict_label(key, n=0, floor=EVIDENCE_FLOOR):
    """(text, chip) for a verdict key at n settled units: 'Collecting 14/30 · Promising'."""
    word, chip = VERDICT_WORDS.get(key, (str(key), "n"))
    if key in COLLECTING and n:
        return f"Collecting {int(n)}/{int(floor)} · {word}", chip
    return word, chip


def verdict_text(row, floor=EVIDENCE_FLOOR):
    """The verdict words alone, for a place that prints text, not a chip."""
    return verdict_label(row["v"], (row.get("a") or {}).get("n") or 0, floor)[0]


def verdict_badge(row, floor=EVIDENCE_FLOOR):
    """The verdict chip every page prints: the Sandbox and sport tables, the rule
    cards, the trading table and the Control Center's scorecard. `row` needs "v"
    and, for the Collecting count, "a" with "n"; `floor` is the read floor of the
    row's own unit (30 settled, or 30 entry days on the trading lane)."""
    text, chip = verdict_label(row["v"], (row.get("a") or {}).get("n") or 0, floor)
    return f'<span class="sig {chip}" data-verdict="{esc(row["v"])}">{esc(text)}</span>'


COMBO_SPORTS = ("tennis_combo", "tennis_pmcombo")


def settled_unit(row):
    """What one settled count is for this rule: a market-day where a day's ladder
    is one result (crypto, commodities), a match for the corners ladder, a basket
    for a combo, a bet otherwise. The count itself is assess()'s n."""
    unit = (row.get("a") or {}).get("unit")
    if unit in ("market-day", "match"):
        return unit
    if B._base_sport(row.get("sport") or "") in COMBO_SPORTS:
        return "basket"
    return "bet"


def unit_count(n, unit):
    """'1 bet', '12 market-days', '3 matches', '4 baskets'."""
    n = int(n or 0)
    if n == 1:
        return f"1 {unit}"
    return f"{n} {unit}{'es' if unit == 'match' else 's'}"


def roi_html(row, grey_under=B.MIN_N):
    a = row["a"]
    if not a.get("n"):
        return '<span class="mut">—</span>'
    klass = "mut" if a["n"] < grey_under else fmt.tone(a["roi_fee"], ".1f", 100)
    return f'<span class="{klass}">{B.pct(a["roi_fee"], sign=True)}</span>'


def won_v_priced(a):
    """'4 v 3.5': wins against the wins the prices implied, or a dash. An in-play exit (a take-profit sell)
    has no priced-win count, so its record carries expected None and reads a dash (soccer_lanes, 2026-11-05)."""
    if not a.get("n") or ("expected" in a and a["expected"] is None):
        return "—"
    return f'{int(a.get("won") or 0)} v {float(a.get("expected") or 0):.1f}'


def evidence(a, floor=EVIDENCE_FLOOR):
    """'4/30', or a row's own later read floor ('39/50': a lane kept to a later decision, row["floor"])."""
    return f'{int(a.get("n") or 0)}/{int(floor)}'


# A rule's definition is its registration, verbatim. It is only ever drawn inside
# the rule's closed "Rule details" fold: the page shows numbers on load, never prose.
def public_copy(text):
    """A registered note as public copy: percentages, never a money amount, and no person's name."""
    text = re.sub(r"at \$\d[\d,]* a (bet|pick|contract)", r"on a flat stake a \1", text)
    text = re.sub(r"flat \$\d[\d,]* stake", "flat stake", text)         # a registered note is frozen by hash, so the dollar goes at render
    text = re.sub(r" \(Olu\)", "", text)
    text = re.sub(r"\(Olu, ", "(", text)
    text = re.sub(r"\bby Olu\b", "by hand", text)
    return re.sub(r"\bOlu\b", "the owner", text)


def definition_html(note, extra_class=""):
    """The registered definition as one paragraph, for inside a closed fold."""
    text = " ".join(str(note or "").split())
    if not text:
        return '<p class="sp-def mut">No registered description.</p>'
    return f'<p class="sp-def{(" " + extra_class) if extra_class else ""}">{esc(text)}</p>'


def default_definition(d, row):
    return definition_html(row["meta"].get("note"))


def stage_badges(row):
    """Production (with its Early count), Frozen, Combo: the chips beside a name."""
    bits = []
    if row.get("prod"):
        bits.append('<span class="badge stage production">Production</span>' + production.early_html(row.get("early")))
    else:
        bits.append('<span class="badge stage">Sandbox</span>')
    frozen = row["meta"].get("frozen")
    if frozen:
        bits.append(f'<span class="badge stage">Frozen {esc(frozen)}</span>')
    if B._base_sport(row.get("sport") or "") in ("tennis_combo", "tennis_pmcombo"):
        bits.append('<span class="badge stage">Combo</span>')
    if row.get("gone") or row.get("v") == "retired":
        bits.append('<span class="badge stage">Retired</span>')
    if row.get("unavailable"):
        bits.append(f'<span class="badge neg">{esc(row["unavailable"])}</span>')
    return " ".join(bits)


# ------------------------------------------------------------------ the tiles
def since_production(d, st, rows, late=None):
    """One record across this sport's Production rules since each entered, the way the
    Production page's sport line counts it (production._assess_since_kickoff). Pooled
    only across rules in Production, never with a Sandbox row.

    `late` is production.late_set(feed): leads first published inside the follower's cutoff stay out of the
    record here as they do on the Production page (default: the committed feed's)."""
    if late is None:
        late = production.late_set(production.load_feed())
    pairs = (st or {}).get("pairs") or {}
    lives = []
    names = []
    for row in rows:
        if not row.get("prod"):
            continue
        # A row may name its stage key (`pair`): an own-ledger Production lane (Culture's Trump
        # mentions, the Econ Daily lanes) is staged under its feed's pair, not "<name>|<page key>",
        # and its builder passes that adapter's quotes and pairs as `d` and `st`.
        key = row.get("pair") or f'{row["name"]}|{row["sport"]}'
        import production_overview as PO
        pair = pairs.get(key) or {}
        if key not in PO.RAISED_FRESH:                                # a raised stake restarts the record (2026-11-06) ...
            pair = production.fresh_view(key, pair)
        # ... except the two near-certain lanes (2026-12-23): their LIVE record restarts at the raise, their paper record (what this tile counts) keeps its true start.
        if production.entered_at(pair) is None:
            continue
        # The legs the follower can take (2026-11-06): the tile counts what the follower could trade, as the rows' headlines do.
        lives.append(production._assess_since_kickoff(d, key, pair, late=late, tradeable=True))
        names.append(row)
    return production._group_record(lives), names


def sandbox_record(rows):
    """One record across this family's live Sandbox rules, for a page with no rule in Production
    (2026-10-20). Each row's own record pooled, so the ROI after fees is the rows' own (per
    contract), and a day-clustered family (crypto, commodities) stays per market-day as its rows
    are. Baselines and retired rows are left out: they are not rules under test."""
    live = [r for r in rows if not r.get("prod") and not r.get("gone") and r.get("v") != "retired"
            and (r.get("meta") or {}).get("kind") != "Baseline"]
    return production._group_record([r["a"] for r in live]), live


def annotate_live(d, st, rows, late=None):
    """Mark each Production row with its LIVE record from its first live bet (row["_live"], production_overview.lane_live: the Production
    page's own count, never reset by a version change or a stake raise; None when no live file is published), its paper record (row["_paper"],
    the row's own full record) and the raise / version note for its fold (row["_live_note"]). 2026-11-11, Olu."""
    import production_live as PL
    import production_overview as PO
    blob = PL.load()
    for row in rows:
        if not row.get("prod"):
            continue
        key = row.get("pair") or f'{row["name"]}|{row["sport"]}'
        row["_paper"] = row["a"]
        row["_live"] = PO.lane_live(key, blob) if blob is not None else None
        row["_live_note"] = production._overview_note(key, None, None, None, ())
    return rows


def live_words(lv):
    """'12–6', '12–1–6' with flats, or 'none yet'."""
    if lv is None:
        return "not published"
    if not lv["n"]:
        return "none yet"
    return f'{lv["won"]}–{lv["flat"]}–{lv["lost"]}' if lv.get("flat") else f'{lv["won"]}–{lv["lost"]}'


def _pct_html(x, n, early_n=None):
    if x is None or not n:
        return '<span class="mut">—</span>'
    klass = "mut" if early_n and n < early_n else fmt.tone(x, ".1f", 100)
    return f'<span class="{klass}">{B.pct(x, sign=True)}</span>'


def live_tiles(sp, rows, open_n):
    """Open picks · rules (the same counts as the lists) · the LIVE record of the Production rows · its ROI, the paper record of the
    same window under it. Every figure is the sum of the rows' own cells."""
    import production_overview as PO
    prod = [r for r in rows if r.get("prod")]
    sand = [r for r in rows if not r.get("prod") and r.get("v") != "retired"]
    counts = sp["rules_count"](rows) if sp.get("rules_count") else None        # a page whose Rules list counts differently (Soccer: folded controls, Club 82)
    n_prod, n_sand, n_club = counts if counts else (len(prod), len(sand), 0)
    live = PO.combine([r["_live"] for r in prod if r.get("_live")])
    paper = production._group_record([r["_paper"] for r in prod if r.get("_paper")])
    pn = int(paper.get("n") or 0)
    paper_line = (f'Paper {record_compact(paper)} · {B.pct(paper["roi_fee"], sign=True)}'
                  if pn and paper.get("roi_fee") is not None else "Paper —")
    rec = live_words(live) if live["n"] else "—"
    if live["n"] and live["roi"] is not None:
        roi_class = "mut" if live["n"] < production.EARLY_N else fmt.tone(live["roi"], ".1f", 100)
        roi_text = B.pct(live["roi"], sign=True)
    else:
        roi_class, roi_text = "mut", "—"
    return (
        '<div class="tiles sp-tiles">'
        f'<div class="tile"><b>{open_n}</b><span>open picks</span></div>'
        f'<div class="tile"><b>{n_prod + n_sand + n_club}</b><span>rules · {n_prod} Production · {n_sand} Sandbox{f" · {n_club} Club 82" if n_club else ""}</span></div>'
        f'<div class="tile"><b>{esc(rec)}</b><span>Live · from the first live bet · {len(prod)} rules</span></div>'
        f'<div class="tile"><b class="{roi_class}">{roi_text}</b><span>Live ROI after fees</span>'
        f'<small class="mut tile-sub">{paper_line}</small></div></div>')


def tiles_html(sp, d, st, rows, open_n):
    if sp.get("live") and any(r.get("prod") for r in rows):
        return live_tiles(sp, rows, open_n)
    # A retired rule (v "retired", 2026-10-24) is not active, whatever its record holds.
    active = sum(1 for r in rows if r.get("v") != "retired"
                 and (r["a"].get("n") or r["a"].get("n_price") or r.get("open")))
    rec, prod_rows = since_production(d, st, rows)
    lane_tiles = sp.get("lane_tiles")
    lanes = lane_tiles() if lane_tiles else None            # a page whose own cheap-side lanes sit outside its rules table (tennis, NFL)
    if lanes:
        active += lanes["active"]
    if prod_rows:
        who = (sp["rule_name"](prod_rows[0]) if len(prod_rows) == 1
               else f"{len(prod_rows)} rules")
        label = f"since Production · {who}"
        import tennis_cards
        rec_tile = tennis_cards.record_tile(rec, label)
        n = int(rec.get("n") or 0) + int(rec.get("n_price") or 0)
        if n and rec.get("roi_fee") is not None:
            klass = "mut" if int(rec.get("n") or 0) < production.EARLY_N else fmt.tone(rec["roi_fee"], ".1f", 100)
            roi = f'<b class="{klass}">{B.pct(rec["roi_fee"], sign=True)}</b>'
        else:
            roi = '<b class="mut">—</b>'
        roi_tile = f'<div class="tile">{roi}<span>ROI after fees · since Production</span></div>'
    else:
        # No rule in Production: the Sandbox's own record, labelled as paper so Production is
        # never implied. An em dash only when nothing in the Sandbox has settled either.
        import tennis_cards
        rec, note = sp["pooled"](rows) if sp.get("pooled") else (sandbox_record(rows)[0], "")
        if lanes and lanes.get("record") and not (int(rec.get("n") or 0) + int(rec.get("n_price") or 0)):
            rec, note = lanes["record"], "cheap-side lanes, held"       # nothing in the rules table has settled: the lanes' own pooled record
        rec_tile = tennis_cards.record_tile(rec, "Sandbox record · paper" + (f" · {note}" if note else ""))
        n = int(rec.get("n") or 0) + int(rec.get("n_price") or 0)
        if n and rec.get("roi_fee") is not None:
            klass = "mut" if int(rec.get("n") or 0) < production.EARLY_N else fmt.tone(rec["roi_fee"], ".1f", 100)
            roi = f'<b class="{klass}">{B.pct(rec["roi_fee"], sign=True)}</b>'
        else:
            roi = '<b class="mut">—</b>'
        roi_tile = f'<div class="tile">{roi}<span>ROI after fees · Sandbox, paper</span></div>'
    return (
        '<div class="tiles sp-tiles">'
        f'<div class="tile"><b>{open_n}</b><span>open picks</span></div>'
        f'<div class="tile"><b>{active}</b><span>active rules</span></div>'
        f'{rec_tile}{roi_tile}</div>')


# ------------------------------------------------------------------ the filter row
def scopes_present(rows):
    return sorted({scope_key(r) for r in rows}, key=list(SCOPE_WORDS).index)


def filters_html(sp, rows):
    chips = []
    present = scopes_present(rows) if sp["scoped"] else []
    if len(present) > 1:
        parts = ['<button type="button" data-value="all" aria-pressed="true">All</button>']
        parts += [f'<button type="button" data-value="{k}" aria-pressed="false">{esc(SCOPE_WORDS[k])}</button>'
                  for k in present]
        chips.append(f'<nav class="sp-filter" aria-label="Scope" data-filter="scope">{"".join(parts)}</nav>')
    parts = ['<button type="button" data-value="all" aria-pressed="true">All</button>',
             '<button type="button" data-value="production" aria-pressed="false">Production</button>',
             '<button type="button" data-value="sandbox" aria-pressed="false">Sandbox</button>']
    chips.append(f'<nav class="sp-filter" aria-label="Stage" data-filter="stage">{"".join(parts)}</nav>')
    return f'<div class="sp-filters" data-controls="rules events">{"".join(chips)}</div>'


# ------------------------------------------------------------------ the rules
def _open_count(ev_list, row):
    return sum(1 for e in ev_list for p in e["picks"]
               if p["state"] == "open" and p["row"] is row)


# The Production rows shown before the "Show N more" fold. Header, tiles, filters,
# these rows and the folded Sandbox fit one 1366x768 screen with Events below them.
# Leave room for the event tabs when the shared page navigation wraps. A
# crowded rule list keeps every remaining rule in the existing Show more fold.
PROD_VISIBLE = 4


def row_badges(row):
    """The small badges on a rule's row: Early with its count, Frozen, Combo, Retired.
    The stage is the list a row sits in (the Production list, or the Sandbox fold),
    so the row does not repeat it; data-stage carries it for the chips."""
    bits = []
    if row.get("prod") and row.get("early"):
        bits.append(production.early_html(row.get("early")).strip())
    frozen = row["meta"].get("frozen")
    if frozen:
        # A small badge, the date in its tooltip and in the rule's details.
        bits.append(f'<span class="badge stage" title="Frozen {esc(frozen)}">Frozen</span>')
    if B._base_sport(row.get("sport") or "") in COMBO_SPORTS:
        bits.append('<span class="badge stage">Combo</span>')
    if row.get("gone") or row.get("v") == "retired":
        bits.append('<span class="badge stage">Retired</span>')
    if row.get("raised"):
        # The live follower trades this pair at a raised stake (raised_stakes.py, 2026-11-05). No amount: public copy.
        bits.append('<span class="badge stage raised" title="The live follower trades this rule at a raised stake">Raised stake</span>')
    if row.get("unavailable"):
        bits.append(f'<span class="badge neg">{esc(row["unavailable"])}</span>')
    return " ".join(bits)


def record_compact(a):
    """'13–8' on the row, with a no-result count as a small tail: '13–8 +6 n/r'."""
    n, n_price, won = int(a.get("n") or 0), int(a.get("n_price") or 0), int(a.get("won") or 0)
    if not n and not n_price:
        return '<span class="mut">—</span>'
    tail = (f' <small class="mut" title="{n_price} no result">+{n_price} n/r</small>' if n_price else "")
    return f"{won}–{max(0, n - won)}{tail}"


def rule_details(sp, d, row, now, ev_list=()):
    """What a rule says in words: its full name and market, the registered definition
    (parameters, registration, dated changes, anything a sport adds), and its recent
    picks. Drawn only inside the row's closed "Rule details" fold."""
    open_n = _open_count(ev_list, row)
    market = sp["market"](d, row) if sp["market"] else ""
    frozen = row["meta"].get("frozen")
    facts = [esc(market)] if market else []
    if frozen:
        facts.append(f"frozen {esc(frozen)}")
    head = (f'<p class="sp-details-name"><b>{esc(sp["rule_name"](row))}</b>'
            f'{" · " + " · ".join(facts) if facts else ""}</p>')
    if sp.get("compact"):
        a = row.get("_paper") or row["a"]
        full = (f'Full paper record {record_compact(a)} · ROI {roi_html(dict(row, a=a))} · won {esc(won_v_priced(a))} priced · '
                f'evidence {esc(evidence(a, row.get("floor") or EVIDENCE_FLOOR))}')
        head += f'<p class="sm mut sp-details-figures">{full}</p>'
        if sp.get("live") and row.get("prod"):
            lv = row.get("_live")
            note = (row.get("_live_note") or "").strip()
            head += (f'<p class="sm mut">Live counts every live bet since the first one'
                     + (f' ({esc(live_words(lv))}, {B.pct(lv["roi"], sign=True)})' if lv and lv["n"] and lv.get("roi") is not None else "")
                     + f'.{(" " + esc(note)) if note else ""}</p>')
    recent = sp["recent"](d, row, now) if sp["recent"] else ""
    recent_html = (f'<h4 class="sp-details-sub">Recent picks{f" · {open_n} open" if open_n else ""}</h4>{recent}'
                   if recent else "")
    inner = f'{head}{sp["definition"](d, row)}{row.get("legs_html") or ""}{recent_html}'
    if sp.get("cap_html"):                       # a page that keeps its rows' pick lists light (Soccer, 2026-11-28: the latest 10 of each)
        inner = sp["cap_html"](inner, row)
    return f'<div class="sp-details-body">{inner}</div>'


def lean_details(sp, d, row):
    """A retired row's fold (2026-12-04, Olu: nothing on the page that is not relevant): its name and market, and nothing else.
    The final record, dates, control and the dated reason are on the row and the line under it; no picks, research or shadows."""
    market = sp["market"](d, row) if sp["market"] else ""
    return (f'<div class="sp-details-body"><p class="sp-details-name"><b>{esc(sp["rule_name"](row))}</b>'
            f'{" · " + esc(market) if market else ""}</p></div>')


def rule_row(sp, d, row, now, scoped, ev_list=(), lean=False):
    """One rule on one line: name and badges, market, (scope,) record, ROI after fees,
    won v priced, evidence n/30, verdict. The row is the summary of a closed
    <details> named "Rule details"; opening it shows the words."""
    a = row["a"]
    early = (not row.get("prod")) and is_early(row)
    name = sp["rule_name"](row)
    # With a Scope column the name drops its scope suffix ("· Clubs"): the column says it.
    shown_name = name
    if scoped:
        suffix = f" · {SCOPE_WORDS[scope_key(row)]}"
        if shown_name.endswith(suffix):
            shown_name = shown_name[:-len(suffix)]
    market = sp["market"](d, row) if sp["market"] else ""
    scope_cell = (f'<span class="sp-cell sp-c-scope" data-l="Scope">{esc(SCOPE_WORDS[scope_key(row)])}</span>'
                  if scoped else "")
    badges = row_badges(row)
    extra = _extra_cells(sp, row)
    wide = f" is-{sp['grid']}" if sp.get("grid") else (" is-wide" if sp.get("extra_cols") else (" is-compact" if sp.get("compact") else ""))
    record_cell, roi_cell = record_compact(a), roi_html(row)
    rec_label, roi_label = sp.get("record_head") or "Record", "ROI after fees"
    if sp.get("live") and row.get("prod") and not sp.get("index_cells"):
        rec_label, roi_label = "Live / Paper", "ROI · live / paper"
        lv, pp = row.get("_live"), row.get("_paper") or {}
        record_cell = (f'<span class="lp"><b>Live {esc(live_words(lv))}</b>'
                       f'<small class="mut">Paper {record_compact(pp) if pp.get("n") or pp.get("n_price") else "none yet"}</small></span>')
        roi_cell = (f'<span class="lp"><b>{_pct_html((lv or {}).get("roi"), (lv or {}).get("n"))}</b>'
                    f'<small class="mut">{_pct_html(pp.get("roi_fee"), pp.get("n"))}</small></span>')
    figures = ("" if sp.get("compact") else
               f'<span class="sp-cell num" data-l="Won v priced">{esc(won_v_priced(a))}</span>'
               f'<span class="sp-cell num" data-l="Evidence">{esc(evidence(a, row.get("floor") or EVIDENCE_FLOOR))}</span>')
    return (
        f'<details class="sp-rule{" is-early" if early else ""}"{f" id=\"{esc(row["anchor"])}\"" if row.get("anchor") else ""} '
        f'data-source="{esc(row["name"])}" '
        f'data-sport="{esc(row["sport"])}" data-scope="{scope_key(row)}" data-stage="{stage_key(row)}"'
        f'{" data-early=\"1\"" if early else ""}>'
        f'<summary class="sp-line{" is-scoped" if scoped else ""}{wide}">'
        f'<span class="sp-cell sp-c-name"><span class="sp-chev" aria-hidden="true">›</span>'
        f'<b class="sp-name" title="{esc(name)}">{esc(shown_name)}</b>'
        f'{f"<span class=\"sp-badges\">{badges}</span>" if badges else ""}'
        f'<span class="sr-only"> · Rule details</span></span>'
        f'<span class="sp-cell sp-c-market" data-l="Market">{esc(market) or "—"}</span>{scope_cell}{extra["market"]}'
        f'<span class="sp-cell num" data-l="{esc(rec_label)}">{record_cell}</span>{extra["record"]}'
        f'<span class="sp-cell num" data-l="{esc(roi_label)}">{roi_cell}</span>{extra["roi"]}'
        f'{figures}'
        f'<span class="sp-cell sp-c-verdict" data-l="Verdict">{verdict_badge(row, row.get("floor") or EVIDENCE_FLOOR)}</span>'
        f'</summary>{lean_details(sp, d, row) if lean else rule_details(sp, d, row, now, ev_list)}</details>')


def _extra_cells(sp, row):
    """{"record": html, "roi": html}: a page's extra cells (spec extra_cols), each labelled for the phone cards."""
    out = {"market": "", "record": "", "roi": ""}
    for after, head, fn in sp.get("extra_cols") or ():
        out[after] += f'<span class="sp-cell {"sp-c-stage" if after == "market" else "num"}" data-l="{esc(head)}">{fn(row)}</span>'
    return out


def list_head(scoped, first="Rule", sp=None):
    sp = sp or {}
    scope = '<span class="sp-cell sp-c-scope">Scope</span>' if scoped else ""
    extra = {"market": "", "record": "", "roi": ""}
    for after, head, _fn in sp.get("extra_cols") or ():
        extra[after] += f'<span class="sp-cell {"sp-c-stage" if after == "market" else "num"}">{esc(head)}</span>'
    wide = f" is-{sp['grid']}" if sp.get("grid") else (" is-wide" if sp.get("extra_cols") else (" is-compact" if sp.get("compact") else ""))
    figures = "" if sp.get("compact") else '<span class="sp-cell num">Won v priced</span><span class="sp-cell num">Evidence</span>'
    return (f'<div class="sp-line sp-head-line{" is-scoped" if scoped else ""}{wide}" aria-hidden="true">'
            f'<span class="sp-cell sp-c-name">{esc(first)}</span><span class="sp-cell sp-c-market">Market</span>{scope}{extra["market"]}'
            f'<span class="sp-cell num">{esc(sp.get("record_head") or "Record")}</span>{extra["record"]}'
            f'<span class="sp-cell num">ROI after fees</span>{extra["roi"]}'
            f'{figures}'
            f'<span class="sp-cell sp-c-verdict">Verdict</span></div>')


def sandbox_order(row):
    """Most evidence first; a too-early row sinks under every read one; retired last. A row with row["pin"] set goes first
    (2026-11-08: the soccer phase-4 WATCH lanes, asked for near the top of the Soccer page while they have no record)."""
    a = row["a"]
    retired = bool(row.get("gone")) or row.get("v") == "retired"
    roi = a["roi_fee"] if a.get("n") and a.get("roi_fee") is not None else float("-inf")
    return (retired, not row.get("pin"), is_early(row), -int(a.get("n") or 0), -roi, sp_name(row))


production_order = sandbox_order


def sp_name(row):
    return B.rule_name(row)


def place_after(rows, given=None):
    """Rows with row["after"] = a source id go right under that row, in the order given (2026-11-06: T1's siblings
    T1-H and T1-M under T1), instead of where the sort puts them. A row whose parent is not in the list stays put.
    `given` is the list in its original (unsorted) order: the children keep that order, not the sort's (2026-11-07: the
    sort had put T1-M above T1-H once their records differed)."""
    kids = [r for r in rows if r.get("after") and any(x["name"] == r["after"] and not x.get("after") for x in rows)]
    if given is not None:
        pos = {id(r): i for i, r in enumerate(given)}
        kids.sort(key=lambda r: pos.get(id(r), len(pos)))
    out = [r for r in rows if not any(r is k for k in kids)]
    for k in reversed(kids):
        i = next(i for i, x in enumerate(out) if x["name"] == k["after"])
        out.insert(i + 1, k)
    return out


def rules_html(sp, d, rows, now, ev_list):
    if sp.get("rules_fn"):                      # a page that lays its own Rules section out (Soccer, 2026-11-28: ranked open tables)
        return sp["rules_fn"](sp, d, rows, now, ev_list)
    prod = place_after(sorted((r for r in rows if r.get("prod")), key=production_order), rows)
    sand = place_after(sorted((r for r in rows if not r.get("prod")), key=sandbox_order), rows)
    scoped = sp["scoped"] and len(scopes_present(rows)) > 1
    family = esc(sp["family"] if sp["family"].isupper() else sp["family"].lower())   # "NBA", not "nba"
    if prod and sp.get("fold_prod"):
        # One closed fold, every Production row inside (2026-11-11, Soccer): the record column is live over paper.
        psp = dict(sp, record_head="Live / Paper") if sp.get("live") else sp
        body_p = "".join(rule_row(sp, d, r, now, scoped, ev_list) for r in prod)
        what = "live from each rule's first live bet · paper, its full record" if sp.get("live") else "since each moved"
        prod_html = (f'<details class="fold sp-prodfold" id="production"><summary><h3>Production rules</h3>'
                     f'<span class="sm mut">· {len(prod)} rule{"s" if len(prod) != 1 else ""} · {what}</span></summary>'
                     f'<div class="sp-rules-list sp-prod" data-list="production">{list_head(scoped, "Production rule", psp)}{body_p}</div>'
                     f'</details>')
    elif prod:
        shown = "".join(rule_row(sp, d, r, now, scoped, ev_list) for r in prod[:PROD_VISIBLE])
        rest = prod[PROD_VISIBLE:]
        more = ""
        if rest:
            more = (f'<details class="fold sp-more-rules"><summary>Show {len(rest)} more Production '
                    f'rule{"s" if len(rest) != 1 else ""}</summary>'
                    f'{"".join(rule_row(sp, d, r, now, scoped, ev_list) for r in rest)}</details>')
        prod_html = (f'<div class="sp-rules-list sp-prod" data-list="production">'
                     f'{list_head(scoped, "Production rule", sp)}{shown}{more}</div>')
    else:
        prod_html = f'<p class="sp-empty" data-empty="production">No {family} rule is in Production.</p>'
    if sp.get("group_sandbox"):
        return _grouped_rules(sp, d, rows, prod, sand, prod_html, now, scoped, ev_list, family)
    # Retired rules (v "retired") stay in the Sandbox list, last, and are counted apart: they are
    # not under test, so neither "too early to read" nor "in the Sandbox" counts them (2026-10-24).
    n_retired = sum(1 for r in sand if r.get("v") == "retired")
    n_early = sum(1 for r in sand if is_early(r) and r.get("v") != "retired")
    if sand:
        body = "".join(rule_row(sp, d, r, now, scoped, ev_list) for r in sand)
        count = f'{len(sand)} rule{"s" if len(sand) != 1 else ""}'
        if n_early:
            count += f' · {n_early} too early to read'
        if n_retired:
            count += f' · {n_retired} retired'
        # Open on load when the family has at most one Production rule and a short Sandbox list
        # (2026-10-21): with the Production list empty or a single row, a closed fold hid every
        # record on the page (Culture and Finance Daily read as blank). A longer Sandbox list stays
        # folded so the Events heading keeps its place on the first screen (tennis, cricket).
        opened = " open" if (len(prod) <= SANDBOX_OPEN_MAX_PROD and len(sand) <= SANDBOX_OPEN_MAX_ROWS and not sp.get("fold_prod")) else ""
        sand_html = (f'<details class="fold sp-sandbox" id="sandbox"{opened}><summary><h3>Sandbox rules</h3>'
                     f'<span class="sm mut">· {esc(count)} · by evidence</span></summary>'
                     f'<div class="sp-rules-list" data-list="sandbox">{list_head(scoped, sp=sp)}{body}</div></details>')
    else:
        sand_html = f'<p class="sp-empty" data-empty="sandbox">No {family} rule is in the Sandbox.</p>'
    count = (f'{len(prod)} in Production · {len(sand)} in the Sandbox' if rows
             else "no rule has a record yet")
    if rows and n_retired:
        count = f'{len(prod)} in Production · {len(sand) - n_retired} active in the Sandbox · {n_retired} retired'
    return (f'<section id="rules" class="sp-section">'
            f'<div class="sp-section-head"><h2>Rules</h2><span class="sm mut">{esc(count)}</span></div>'
            f'{prod_html}{sand_html}</section>')


def sandbox_retired(rows):
    """The Sandbox rows whose verdict is retired: with group_sandbox they are listed in the Retired block, not in the Sandbox."""
    return sorted((r for r in rows if not r.get("prod") and (r.get("v") == "retired")), key=sandbox_order)


def _grouped_rules(sp, d, rows, prod, sand, prod_html, now, scoped, ev_list, family):
    """Rules with three groups (2026-11-28): In Production (above), the Sandbox rules being read (10+ settled), and the ones too early (under 10)."""
    if not sand:
        count = f'{len(prod)} in Production · 0 in the Sandbox' if rows else "no rule has a record yet"
        return (f'<section id="rules" class="sp-section"><div class="sp-section-head"><h2>Rules</h2><span class="sm mut">{esc(count)}</span></div>'
                f'{prod_html}<p class="sp-empty" id="sandbox" data-empty="sandbox">No {family} rule is in the Sandbox.</p></section>')
    live = [r for r in sand if r.get("v") != "retired"]
    read = [r for r in live if not is_early(r)]
    early = [r for r in live if is_early(r)]
    n_gone = len(sand) - len(live)

    def fold(ident, title, hint, items, opened=False):
        if not items:
            return f'<p class="sp-empty" id="{ident}" data-empty="{ident}">No {family} rule is {esc(hint)}.</p>'
        body = "".join(rule_row(sp, d, r, now, scoped, ev_list) for r in items)
        n = f'{len(items)} rule{"s" if len(items) != 1 else ""}'
        return (f'<details class="fold sp-sandbox" id="{ident}"{" open" if opened else ""}><summary><h3>{esc(title)}</h3>'
                f'<span class="sm mut">· {esc(n)} · by evidence</span></summary>'
                f'<div class="sp-rules-list" data-list="sandbox">{list_head(scoped, sp=sp)}{body}</div></details>')
    count = f'{len(prod)} in Production · {len(read)} being read · {len(early)} too early' + (f' · {n_gone} retired' if n_gone else "")
    return (f'<section id="rules" class="sp-section">'
            f'<div class="sp-section-head"><h2>Rules</h2><span class="sm mut">{esc(count)}</span></div>'
            f'{prod_html}{fold("sandbox", "Sandbox rules being read", "being read in the Sandbox (10+ settled)", read)}'
            f'{fold("too-early", "Too early to read", "too early to read", early)}</section>')


def retired_html(sp, d, now):
    """Rules retired by hand: their own folded section after Events (so the first screen keeps
    Rules and the Events heading), each row its final record and its dated reason."""
    gone = sorted(sp.get("retired") or (), key=lambda r: (-int(r["a"].get("n") or 0), sp_name(r)))
    gone = gone + [r for r in sp.get("retired_from_sandbox") or ()]
    extra = sp.get("retired_extra") or ""
    if not gone and not extra:
        return ""
    scoped = sp["scoped"] and not sp.get("index_cells") and len(scopes_present(gone)) > 1
    body = "".join(
        rule_row(sp, d, r, now, scoped, lean=bool(sp.get("retired_lean")))
        + f'<p class="sm mut sp-retired-why" data-source="{esc(r["name"])}" data-sport="{esc(r["sport"])}">'
          f'{esc(r.get("gone") or "")}</p>'
        for r in gone)
    n_all = len(gone) + extra.count("<li ")
    n = f'{n_all} rule{"s" if n_all != 1 else ""}'
    rules = f'<div class="sp-rules-list" data-list="retired">{list_head(scoped, sp=sp)}{body}</div>' if gone else ""
    return (f'<section id="retired" class="sp-section"><details class="fold sp-retired"><summary><h3>Retired rules</h3>'
            f'<span class="sm mut">· {esc(n)} · final records · no new entries</span></summary>'
            f'{rules}{extra}</details></section>')


# ------------------------------------------------------------------ the events
STATE_WORD = {"open": ("upcoming", "is-next"), "watch": ("watching", "is-watch"),
              "won": ("W", "is-won"), "lost": ("L", "is-lost"), "void": ("Void", "is-void"),
              "price": (T.NO_RESULT_LABEL, "is-price")}


def pick_state(p, now):
    """(word, class) for one pick on the page clock: in play from the start, unsettled
    with its age past the settler's own flag, W / L / Void / No result once settled."""
    if p["state"] == "open":
        when = instant((p["q"] or {}).get("start"))
        if when is not None and when <= now:
            age = (now - when).total_seconds() / 3600
            if age > T.OVERDUE_H:
                return f"unsettled · {age:.0f}h", "is-late"
            return "in play", "is-live"
        return STATE_WORD["open"]
    if p["state"] == "price":
        return T.no_result_label(p["q"]), "is-price"
    return STATE_WORD.get(p["state"], (p["state"], "is-none"))


def _pick_html(sp, p, now):
    word, cls = pick_state(p, now)
    row = p["row"]
    text = esc(p["text"]) or "—"
    if p["href"] and p["state"] != "watch":
        text = B.safe_href(p["href"], p["text"])
    price = fmt.cents(p["price"]) if p["price"] is not None else "—"
    legs = f'<span class="sp-legs">{esc(p["legs"])}</span>' if p["legs"] else ""
    prod = ' <span class="badge stage production">Production</span>' if row.get("prod") else ""
    return (f'<div class="sp-pick {cls}" data-source="{esc(row["name"])}" data-sport="{esc(row["sport"])}" '
            f'data-scope="{scope_key(row)}" data-stage="{stage_key(row)}">'
            f'<span class="sp-pos">{text}{legs}</span>'
            f'<span class="sp-price">{esc(price)}</span>'
            f'<span class="sp-pick-rule">{esc(sp["rule_name"](row))}{prod}</span>'
            f'<span class="sp-state {cls}">{esc(word)}</span></div>')


def _event_html(sp, e, now, tab):
    when = e["when"]
    if when is None:
        clock = '<span class="sp-tbc">time TBC</span>'
    else:
        clock = esc(fmt.clock(when))
    live = tab == "live"
    scopes = " ".join(sorted({scope_key(p["row"]) for p in e["picks"]}))
    stages = " ".join(sorted({stage_key(p["row"]) for p in e["picks"]}))
    label = B.safe_href(e["href"], e["label"]) if e["href"] else esc(e["label"])
    sub = f'<small>{esc(e["sub"])}</small>' if e["sub"] else ""
    picks = "".join(_pick_html(sp, p, now) for p in e["picks"])
    return (f'<div class="sp-event{" is-live" if live else ""}" data-scopes="{scopes}" data-stages="{stages}">'
            f'<div class="sp-when">{clock}</div>'
            f'<div class="sp-what">{label}{sub}</div>'
            f'<div class="sp-picks">{picks}</div></div>')


def _day_of(e):
    if e["when"] is not None:
        return fmt.chicago(e["when"]).date()
    q = (e["picks"][0]["q"] if e["picks"] else None) or {}
    raw = q.get("date")
    if isinstance(raw, str):
        try:
            return datetime.date.fromisoformat(raw.strip()[:10])
        except ValueError:
            return None
    return None


def _day_label(day, today):
    text = f"{day.strftime('%a')} {fmt._MONTHS[day.month - 1]} {day.day}"
    delta = (day - today).days
    if delta == 0:
        return f"{text}<small>Today</small>"
    if delta == 1:
        return f"{text}<small>Tomorrow</small>"
    if delta == -1:
        return f"{text}<small>Yesterday</small>"
    return text


def _days_html(sp, events, now, tab, newest_first=False):
    today = fmt.chicago(now).date()
    days, undated = {}, []
    for e in events:
        day = _day_of(e)
        (undated if day is None else days.setdefault(day, [])).append(e)
    blocks = []
    for day in sorted(days, reverse=newest_first):
        rows_html = "".join(_event_html(sp, e, now, tab) for e in days[day])
        blocks.append(f'<section class="sp-day"><h4 class="sp-day-head">{_day_label(day, today)}</h4>{rows_html}</section>')
    if undated:
        rows_html = "".join(_event_html(sp, e, now, tab) for e in undated)
        blocks.append(f'<section class="sp-day"><h4 class="sp-day-head">Date TBC</h4>{rows_html}</section>')
    return "".join(blocks)


def bucket(events, now):
    """(next24, later, live, done): the events each tab lists, in its own order."""
    end = now + timedelta(hours=NEXT_H)
    floor = now - timedelta(days=DONE_DAYS)
    nxt, later, live, done = [], [], [], []
    for e in events:
        pending = [p for p in e["picks"] if p["state"] in ("open", "watch")]
        settled = [p for p in e["picks"] if p["state"] not in ("open", "watch")]
        when = e["when"]
        if pending:
            pe = dict(e, picks=pending)
            if when is None or when > now:
                (nxt if when is None or when <= end else later).append(pe)
            else:
                if any(p["state"] == "open" for p in pending):
                    live.append(dict(e, picks=[p for p in pending if p["state"] == "open"]))
        if settled:
            kept = []
            for p in settled:
                at = when or p.get("settled") or instant((p["q"] or {}).get("settled"))
                if at is None or at >= floor:
                    kept.append(p)
            if kept:
                done.append(dict(e, picks=kept))
    by_when = lambda e: (e["when"] or _FAR, e["label"])
    nxt.sort(key=by_when)
    later.sort(key=by_when)
    live.sort(key=by_when)
    done.sort(key=lambda e: (e["when"] or datetime.datetime.min.replace(tzinfo=timezone.utc), e["label"]), reverse=True)
    return nxt, later, live, done


def _count(events):
    return sum(len(e["picks"]) for e in events)


def coverage_reason(sp, d, rows, idle, now):
    """Why the next 24 hours are empty, from the last run's stored coverage.

    'no qualifying {venue} price' when the venue offered markets and no rule's band
    was met; 'no {venue} market listed' when it offered none; 'history still warming'
    when rules are registered and have never met a qualifying contest; 'no read stored'
    when the ledger has no coverage for the sport at all.
    """
    cov = d.get("coverage") or {}
    sports = {r["sport"] for r in rows} | {s for lane in idle for s in lane.get("sports", ())}
    offered = picked = 0
    seen = False
    for sport in sports:
        cell = cov.get(sport) or {}
        for name, value in cell.items():
            if isinstance(value, dict):
                seen = True
                offered += int(value.get("offered") or 0)
                picked += int(value.get("picked") or 0)
    venue = sp["venue"]
    never = [r for r in rows if not (r["a"].get("n") or r["a"].get("n_price") or r.get("open"))]
    if not seen:
        why = "no read is stored for this sport yet"
    elif offered and not picked:
        why = f"no qualifying {venue} price: the last read offered {offered} market{'s' if offered != 1 else ''} and no rule's band was met"
    elif not offered:
        why = f"no {venue} market was listed on the last read"
    else:
        why = f"the last read picked {picked} of {offered} markets; none starts in the next {NEXT_H} hours"
    if never or idle:
        n = len(never) + len(idle)
        why += f" · history still warming for {n} rule{'s' if n != 1 else ''} that has not met a qualifying contest"
    import tennis_cards
    nxt = tennis_cards.next_check(now)
    if nxt is not None:
        why += f" · next check {fmt.when(nxt)}"
    return why


def events_html(sp, d, rows, now, ev_list, idle):
    nxt, later, live, done = bucket(ev_list, now)
    # 2026-11-11: "Next 24h" counts only picks starting within 24 hours; the ones after that have their own "Later" tab (the tab once
    # counted both while its panel said nothing started in the next 24 hours).
    counts = dict(next=_count(nxt), later=_count(later), live=_count(live), done=_count(done))
    default = "next" if nxt else ("later" if later else ("live" if live else ("done" if done else "next")))
    tabs = "".join(
        f'<button type="button" role="tab" data-tab="{key}" aria-selected="{"true" if key == default else "false"}" '
        f'aria-controls="events-{key}" id="tab-{key}">{label} <span class="sp-count">{counts[key]}</span></button>'
        for key, label in (("next", f"Next {NEXT_H}h"), ("later", "Later"), ("live", "In progress"),
                           ("done", f"Completed · {DONE_DAYS} days")) if key != "later" or later)
    # Next 24h.
    verb, noun = ("closes", "close") if sp.get("deadline") else ("starts", "start")
    if nxt:
        next_body = _days_html(sp, nxt, now, "next")
    else:
        why = (sp["empty_reason"](d, rows, idle, now) if sp.get("empty_reason")
               else coverage_reason(sp, d, rows, idle, now))
        next_body = (f'<p class="sp-empty" data-empty="next">No pick {verb} in the next {NEXT_H} hours: '
                     f'{esc(why)}.</p>')
    if later:
        later_body = _days_html(sp, later, now, "later")
    else:
        later_body = f'<p class="sp-empty" data-empty="later">No pick starts after the next {NEXT_H} hours yet.</p>' 
    # In progress.
    if live:
        live_body = _days_html(sp, live, now, "live")
    else:
        soon = nxt[0] if nxt else (later[0] if later else None)
        tail = f" Next {noun} {fmt.when(soon['when'])}." if soon and soon["when"] else ""
        state = "passed its close" if sp.get("deadline") else "started"
        live_body = f'<p class="sp-empty" data-empty="live">Nothing is in progress: no open pick has {state} and not settled.{esc(tail)}</p>'
    # Completed.
    if done:
        done_body = _days_html(sp, done, now, "done", newest_first=True)
    else:
        ever = any((r["a"].get("n") or r["a"].get("n_price")) for r in rows)
        why = ("the rules have settled picks, the last one before this window" if ever
               else "no rule has settled a pick yet, so there is no history to show")
        done_body = f'<p class="sp-empty" data-empty="done">No pick settled in the last {DONE_DAYS} days: {esc(why)}.</p>'
    panels = (
        f'<section class="sp-panel" id="events-next" role="tabpanel" aria-labelledby="tab-next" data-tab="next"'
        f'{"" if default == "next" else " hidden"}><h3 class="sp-panel-title">Next {NEXT_H}h</h3>{next_body}</section>'
        + (f'<section class="sp-panel" id="events-later" role="tabpanel" aria-labelledby="tab-later" data-tab="later"'
           f'{"" if default == "later" else " hidden"}><h3 class="sp-panel-title">Later · starting after the next {NEXT_H}h</h3>{later_body}</section>'
           if later else "") +
        f'<section class="sp-panel" id="events-live" role="tabpanel" aria-labelledby="tab-live" data-tab="live"'
        f'{"" if default == "live" else " hidden"}><h3 class="sp-panel-title">In progress</h3>{live_body}</section>'
        f'<section class="sp-panel" id="events-done" role="tabpanel" aria-labelledby="tab-done" data-tab="done"'
        f'{"" if default == "done" else " hidden"}><h3 class="sp-panel-title">Completed · {DONE_DAYS} days</h3>{done_body}</section>')
    total = counts["next"] + counts["later"] + counts["live"] + counts["done"]
    return (f'<section id="events" class="sp-section" data-default-tab="{default}">'
            f'<div class="sp-section-head"><h2>Events</h2><span class="sm mut">{total} pick{"s" if total != 1 else ""}</span></div>'
            f'<div class="sp-tabs" role="tablist" aria-label="Events">{tabs}</div>{panels}</section>')


# ------------------------------------------------------------------ the method
def method_html(label, hint, inner, opened=False):
    return (f'<section id="method" class="sp-method">'
            f'<details{" open" if opened else ""}><summary><b>{esc(label)}</b><small>{esc(hint)}</small></summary>'
            f'<div>{inner}</div></details></section>')


# ------------------------------------------------------------------ the page
def body(sp, d, st, now, rows=None, idle=()):
    now = as_utc(now)
    rows = rows if rows is not None else sp["rows"]
    ev_list = sp["events"](d, rows, now)
    open_n = (sp["open_picks"](d, rows) if sp["open_picks"]
              else sum(1 for e in ev_list for p in e["picks"] if p["state"] == "open"))
    label, hint, inner, opened = sp["method"](d, rows, now) if sp["method"] else ("Method", "", "", False)
    if sp.get("live"):
        annotate_live(d, st, rows)
    return (
        f'<div class="sp-head"><p class="eyebrow">Rules under test</p><h1>{esc(sp["family"])}</h1>'
        f'<p class="scope">{esc(sp["scope"])} · All times Central</p></div>\n'
        f'{tiles_html(sp, d, st, rows, open_n)}\n'
        f'{filters_html(sp, rows)}\n'
        f'{rules_html(sp, d, rows, now, ev_list)}\n'
        f'{events_html(sp, d, rows, now, ev_list, idle)}\n'
        f'{retired_html(dict(sp, retired_from_sandbox=sandbox_retired(rows)) if sp.get("group_sandbox") else sp, d, now)}\n'
        f'{method_html(label, hint, inner, opened)}\n'
        f'<footer>{FOOT}</footer>\n')


def page(sp, d=None, st=None, now=None, rows=None, idle=()):
    """The whole document for one sport, cells labelled for the phone cards."""
    now = as_utc(now)
    d = d if d is not None else T.load()
    st = st if st is not None else T.load_stages()
    html = C.document(
        sp["title"], sp["description"], sp["key"], TOC, C.stamp(now),
        body(sp, d, st, now, rows=rows, idle=idle),
        script_src="./site.js", scripts=("./tables.js",), sports=True)
    return B.label_cells(html)
