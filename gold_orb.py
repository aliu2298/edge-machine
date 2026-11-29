#!/usr/bin/env python3
"""gold_orb.py — the Gold Asia-open breakout, a Sandbox PAPER lane on Coinbase gold futures.

Paper · never places an order. Nothing here touches Production or the Polymarket/Kalshi executor.

Why (research 2026-10-18, memory gold-asia-open-breakout): a friend's "Asia-open breakout" was
tested on 750 nights of gold minute data. A first pass looked good (+3.0bp/+1.0bp research/holdout
on the 5-minute range), but it filled at the range edge and judged both-sides minutes on their full
high/low, which is look-ahead; re-run look-ahead-free the same cell is +0.9bp (t +0.91) and -1.2bp.
Olu kept the lane anyway as a MEASUREMENT ("build both plans, let's see what turns up"): what do
the two versions really net at Coinbase Derivatives' gold future (GOL-<expiry>-CDE, 1 oz), and
what is that venue's real spread at that hour? Two pre-registered variants, not retuned:
    A  "friend"  range = the 30-minute candle 7:30-8:00 pm CST = 01:30-02:00 UTC, FIXED
    B  "5-min"   range = the five minutes 7:55-8:00 pm CST = 01:55-02:00 UTC
    signal  the first minute after 8:00 pm CST (02:00 UTC) that CLOSES above the range high (LONG) or
            below the range low (SHORT), within 60 minutes (to 03:00 UTC); decided only once that
            minute has finished
    entry   the NEXT minute's open
    exit    the close 15 minutes after entry (the close of the 15th minute held); no stop
A's range is the 30-minute candle as a chart draws it, from whatever traded; B keeps its
pre-registered skip, every one of its five minutes must have traded (Coinbase prints a candle only
for a minute with a trade).

Nights are Sunday to Thursday (Chicago dates). Outcomes that are not a trade are logged:
    no_range    B: a minute of the last five before the anchor has no candle; A: nothing traded in the 30
    no_break    no minute closed beyond the range within 60 minutes of the anchor
Two returns a trade, in bp of the entry price and in $ a contract:
    gross   side * (exit - entry), entry at the next minute's open
    net     at the venue: buy at the ask and sell at the bid, at entry and at exit (the book at the
            entry poll and at the exit poll), minus the fee a contract a side on both sides
AMENDMENT 2026-10-24 (Olu): fixed to 7:30 pm CST (01:30 UTC) per the original spec; the earlier
DST-following 7:30 pm CDT anchor was an hour early. The primary anchor is therefore the fixed UTC
range 01:30-02:00 UTC ("utc_0130", anchor instant 02:00 UTC), the same instant all year: 8:30 pm CDT
until Nov 1, 7:30 pm CST after. The 01:00 UTC China-open SHADOW ("utc_0100", range 00:30-01:00 UTC) is
kept as the second anchor. The DST-following 8:00 pm America/Chicago anchor ("ct_2000") is RETIRED
2026-10-24: its rows stay, labelled retired, and it logs nothing new. Nights are still Sunday to
Thursday by Chicago date; a night's anchors are on the next UTC day.
BACKFILL 2026-10-24: every past night since the lane started (2026-10-18) was re-run at the new
01:30 UTC anchor from Coinbase's historical 1-minute candles for the same contract (GOL-25NOV26-CDE).
Coinbase publishes no historical book, so those rows carry `backfilled` and "candles only, no
spread": they show on the page with their gross return and are kept out of every net-after-spread
statistic.

The live run (`--run`) is time-critical, so it runs on edge-vps from a user crontab
(scripts/vps_gold_orb.sh), not on GitHub's cron. Olu reviews at 10+ settled nights per variant.
"""
import datetime as dt
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(ROOT, "data", "gold_orb_ledger.json")
CT = ZoneInfo("America/Chicago")
UTC = dt.timezone.utc
API = "https://api.coinbase.com/api/v3/brokerage/market/"
CONTRACT = "GOL"                  # Coinbase Derivatives gold futures, GOL-<expiry>-CDE
CONTRACT_OZ = 1
BREAK_MIN, HOLD_MIN = 60, 15
# variant -> (range minutes before the anchor, minutes that must have traded, page name)
VARIANTS = {"A": (30, 1, "A · friend · 30-min range 7:30–8:00 pm CST"),
            "B": (5, 5, "B · 5-min range 7:55–8:00 pm CST")}
ANCHOR_UTC = (2, 0)               # 02:00 UTC: the end of the fixed 7:30-8:00 pm CST range (01:30-02:00 UTC)
SHADOW_UTC = (1, 0)               # 01:00 UTC, the China open (range 00:30-01:00 UTC)
RETIRED_ANCHORS = {"ct_2000": "2026-10-24"}   # the DST-following 8:00 pm CT anchor, off from this day
NIGHTS = (6, 0, 1, 2, 3)          # Sun-Thu, Chicago date
POLL_S = 5                        # the pre-anchor wait step
POLL_PAST_S = 2                   # polls land this many seconds after each minute boundary
RANGE_GRACE_S = 120               # a 7:59 candle can lag the clock; no_range only after this
# Fee a contract a side, in $. Source: Coinbase Derivatives' fee schedule filed with the CFTC in
# 2024 (cftc.gov/filings/orgrules/rules051624991.pdf), "Gold Futures" $0.10 per side for
# non-professionals, electronic. That is the EXCHANGE fee only: Coinbase Financial Markets' own
# commission is not in it, and the 2026 schedule could not be read. Olu chose this figure.
FEE_PER_SIDE = 0.10
FEE_NOTE = "the exchange fee per side (CDE 2024 filing, non-professional, exchange fee only)"      # no amounts on a public page (2026-11-28)
READ_AT = 10                      # Olu reviews at 10+ settled nights per variant
MAX_BOOK_AGE_S = 5                # a book whose own timestamp is older than this is stale
BOOK_WAIT_S = 12                  # re-poll an invalid book this long before giving up on it
BOOK_RETRY_S = 1.0


# ---------- the clock ----------

def is_night(day):
    return day.weekday() in NIGHTS


def anchors(day):
    """[(anchor key, anchor instant UTC, shadow?)] for the Chicago night `day`.

    Both are FIXED UTC instants on the next UTC day, so they are the same in October (CDT) and
    November (CST): "utc_0130" is the end of the 7:30-8:00 pm CST range (02:00 UTC), "utc_0100"
    the China-open shadow (01:00 UTC). The DST-following "ct_2000" is retired (RETIRED_ANCHORS)."""
    nxt = day + dt.timedelta(days=1)
    main = dt.datetime(nxt.year, nxt.month, nxt.day, *ANCHOR_UTC, tzinfo=UTC)
    shadow = dt.datetime(nxt.year, nxt.month, nxt.day, *SHADOW_UTC, tzinfo=UTC)
    return [("utc_0130", main, False), ("utc_0100", shadow, True)]


def night_of(now):
    """The Chicago night a run started at `now` belongs to: the evening's date in Chicago."""
    return now.astimezone(CT).date()


# ---------- the rule, on candles ----------

def to_next_poll(now):
    """Seconds to sleep so the next poll lands POLL_PAST_S after a minute boundary: a minute is judged
    only once it has finished, so the book seen on a poll just after the boundary is the one an order
    at the next minute's open would meet. Never less than one second."""
    past = now.second + now.microsecond / 1e6
    wait = 60.0 - past + POLL_PAST_S
    return max(1.0, wait - 60.0 if wait > 60.0 else wait)


def minute(t):
    return int(t.timestamp()) // 60 * 60


def by_minute(candles):
    """{minute start epoch: candle with float fields} from Coinbase's list (newest first)."""
    out = {}
    for c in candles or []:
        out[int(c["start"])] = {k: float(c[k]) for k in ("open", "high", "low", "close", "volume")}
    return out


def build_range(cm, anchor, variant):
    """(high, low) of the variant's range minutes before `anchor`, or None when fewer than its
    required minutes traded (B: all five; A: any of the thirty)."""
    length, need, _ = VARIANTS[variant]
    a = minute(anchor)
    mins = [a - 60 * i for i in range(length, 0, -1) if a - 60 * i in cm]
    if len(mins) < need:
        return None
    return max(cm[m]["high"] for m in mins), min(cm[m]["low"] for m in mins)


def find_signal(cm, anchor, hi, lo, upto=None):
    """First minute within BREAK_MIN of the anchor that CLOSES beyond the range, over minutes
    starting before `upto` (epoch; the live run passes the current minute so only finished
    minutes count). ("long"|"short", minute epoch) or None."""
    a = minute(anchor)
    for m in range(a, a + 60 * BREAK_MIN, 60):
        if upto is not None and m >= upto:
            break
        c = cm.get(m)
        if not c:
            continue
        if c["close"] > hi:
            return "long", m
        if c["close"] < lo:
            return "short", m
    return None


def entry_minute(signal_m):
    return signal_m + 60


def exit_due(entry_m):
    """The instant the hold ends: HOLD_MIN minutes after the entry minute opens."""
    return entry_m + 60 * HOLD_MIN


def fills(cm, signal_m):
    """(entry, entry_late?, exit, exit_carried?) from the candles, or None before any print.

    Entry is the open of the minute after the signal; if nothing traded in it, the first open
    after it inside the hold (entry_late). Exit is the close of the last minute held (the one
    ending HOLD_MIN minutes after entry opens); if nothing traded in it, the last close before
    (exit_carried)."""
    e = entry_minute(signal_m)
    held = sorted(m for m in cm if e <= m < exit_due(e))
    if held:
        entry, late = cm[held[0]]["open"], held[0] != e
    elif signal_m in cm:
        entry, late = cm[signal_m]["close"], True
    else:
        return None
    last = exit_due(e) - 60
    if last in cm:
        return entry, late, cm[last]["close"], False
    if held:
        return entry, late, cm[held[-1]]["close"], True
    return entry, late, entry, True


def returns(side, entry_px, exit_px, entry_book=None, exit_book=None, fee=FEE_PER_SIDE):
    """Gross and venue-net returns a contract, in $ and bp of the entry price."""
    s = 1 if side == "long" else -1
    gross_usd = s * (exit_px - entry_px) * CONTRACT_OZ
    out = dict(gross_usd=round(gross_usd, 4), gross_bp=round(1e4 * gross_usd / (entry_px * CONTRACT_OZ), 3))
    eb, xb = entry_book or {}, exit_book or {}
    if book_problem(eb) is None and book_problem(xb) is None:
        fill_in = eb["ask"] if s == 1 else eb["bid"]
        fill_out = xb["bid"] if s == 1 else xb["ask"]
        net_usd = s * (fill_out - fill_in) * CONTRACT_OZ - 2 * fee
        out.update(fill_in=fill_in, fill_out=fill_out, net_usd=round(net_usd, 4),
                   net_bp=round(1e4 * net_usd / (entry_px * CONTRACT_OZ), 3))
    return out


def book_problem(book, now=None, max_age=MAX_BOOK_AGE_S):
    """Why `book` cannot price a fill, or None when it can. A book is invalid when a side is
    missing, when bid >= ask (a crossed or locked top of book is a stale or torn read, never a
    real price), or, given `now`, when its own timestamp is more than `max_age` seconds old."""
    if not book:
        return "no book"
    if book.get("invalid"):
        return str(book["invalid"])
    bid, ask = book.get("bid"), book.get("ask")
    if not bid or not ask:
        return "a side is missing"
    if bid >= ask:
        return "crossed" if bid > ask else "locked"
    if now is not None and book.get("at"):
        try:
            t = dt.datetime.fromisoformat(str(book["at"]).replace("Z", "+00:00"))
        except ValueError:
            return "bad timestamp"
        if t.tzinfo is None:
            t = t.replace(tzinfo=UTC)
        if (now - t).total_seconds() > max_age:
            return "stale"
    return None


def spread_bp(book):
    if book_problem(book) is not None:
        return None
    mid = (book["bid"] + book["ask"]) / 2
    return round(1e4 * (book["ask"] - book["bid"]) / mid, 3)


def fresh_book(product, now_fn, fetch=None, sleep=time.sleep, wait_s=BOOK_WAIT_S, retry_s=BOOK_RETRY_S):
    """A valid top of book, re-polled until one arrives or `wait_s` passes. When none does, the last
    book read comes back with `invalid` set to why, so the row can say its book was unusable."""
    fetch = fetch or get
    t0 = now_fn()
    last = None
    while True:
        try:
            last = book_top(product, fetch)
            why = book_problem(last, now_fn())
        except Exception as e:                                     # noqa: BLE001
            last, why = last or {}, f"read failed: {str(e)[:60]}"
        if why is None:
            return last
        if (now_fn() - t0).total_seconds() >= wait_s:
            return dict(last or {}, invalid=why)
        sleep(retry_s)


# ---------- the ledger ----------

def load(path=PATH):
    if os.path.exists(path):
        with open(path) as f:
            return json.load(f)
    return {"version": "gold-orb-v2", "nights": [], "runs": []}


def save(state, path=PATH):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def row_for(state, day, variant, key, anchor, shadow):
    rid = f"{variant}:{key}:{day.isoformat()}"
    for r in state["nights"]:
        if r["id"] == rid:
            return r
    r = dict(id=rid, night=day.isoformat(), variant=variant, anchor=key, anchor_at=anchor.isoformat(),
             shadow=shadow, status="pending")
    state["nights"].append(r)
    return r


def summary(rows):
    """Settled trades: n, win % (net > 0), average gross, net and entry spread in bp, net $, t of net."""
    done = [r for r in rows if r.get("status") == "settled" and r.get("net_bp") is not None
            and not r.get("book_invalid") and not r.get("backfilled")]
    n = len(done)
    if not n:
        return dict(n=0, win=None, gross=None, net=None, spread=None, t=None, net_usd=None)
    net = [r["net_bp"] for r in done]
    mean = sum(net) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in net) / (n - 1)) if n > 1 else 0.0
    spreads = [r["entry_spread_bp"] for r in done if r.get("entry_spread_bp") is not None]
    return dict(n=n, win=sum(x > 0 for x in net) / n, gross=sum(r["gross_bp"] for r in done) / n, net=mean,
                spread=(sum(spreads) / len(spreads) if spreads else None),
                t=(mean / (sd / math.sqrt(n)) if sd > 0 else None),
                net_usd=sum(r["net_usd"] for r in done) / n)


def flag_book(row):
    """Mark which book (entry, exit, both) could not price a fill; those rows leave every net figure
    but keep their gross. Idempotent."""
    bad = [w for w, k in (("entry", "entry_book"), ("exit", "exit_book"))
           if row.get(k) is not None and book_problem(row[k]) is not None]
    if bad:
        row["book_invalid"] = "both" if len(bad) == 2 else bad[0]
    return row.get("book_invalid")


def regrade(state):
    """Move every settled live row whose stored entry or exit book was crossed, locked or one-sided
    out of net: the net, fills and the bad side's spread are removed, `book_invalid` says which side,
    the gross stays. The rule, anchors and variants are untouched. -> the row ids moved."""
    moved = []
    for r in state["nights"]:
        if r.get("backfilled") or r.get("status") != "settled" or r.get("book_invalid"):
            continue
        if not flag_book(r):
            continue
        for k in ("net_bp", "net_usd", "fill_in", "fill_out"):
            r.pop(k, None)
        if r["book_invalid"] in ("entry", "both"):
            r["entry_spread_bp"] = None
        if r["book_invalid"] in ("exit", "both"):
            r["exit_spread_bp"] = None
        moved.append(r["id"])
    return moved


def gross_all(rows):
    """Every settled trade with a gross return, whatever its book (live, invalid-book or backfilled):
    n, win % on gross, average gross bp, t of gross."""
    done = [r for r in rows if r.get("status") == "settled" and r.get("gross_bp") is not None]
    n = len(done)
    if not n:
        return dict(n=0, win=None, gross=None, t=None)
    g = [r["gross_bp"] for r in done]
    mean = sum(g) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in g) / (n - 1)) if n > 1 else 0.0
    return dict(n=n, win=sum(x > 0 for x in g) / n, gross=mean, t=(mean / (sd / math.sqrt(n)) if sd > 0 else None))


def gross_summary(rows):
    """Settled rows with a gross return and NO book (the 2026-10-24 backfill): n, win % on the gross
    return, the average gross bp. They never enter `summary`, which is the net-after-spread statistic."""
    done = [r for r in rows if r.get("status") == "settled" and r.get("backfilled") and r.get("gross_bp") is not None]
    n = len(done)
    if not n:
        return dict(n=0, win=None, gross=None)
    return dict(n=n, win=sum(r["gross_bp"] > 0 for r in done) / n, gross=sum(r["gross_bp"] for r in done) / n)


def retire_anchors(state):
    """Stamp the retired anchors' rows (their rows stay; nothing new is logged on them)."""
    n = 0
    for r in state["nights"]:
        day = RETIRED_ANCHORS.get(r.get("anchor"))
        if day and r.get("retired") != day:
            r["retired"] = day
            n += 1
    return n


# ---------- one poll: advance a row ----------

def step(row, cm, book, now, product):
    """Advance one variant-anchor row from the candles `cm` and the book seen at `now`.
    Returns True when the row changed."""
    if row["status"] not in ("pending", "ranged", "open"):
        return False
    anchor = dt.datetime.fromisoformat(row["anchor_at"])
    t = now.timestamp()
    a = minute(anchor)
    changed = False
    if row["status"] == "pending":
        if t < a:
            return False
        rng = build_range(cm, anchor, row["variant"])
        if rng is None:
            if t >= a + RANGE_GRACE_S:
                row.update(status="no_range", product=product, settled_at=now.isoformat())
                return True
            return False
        row.update(status="ranged", product=product, range_high=rng[0], range_low=rng[1])
        changed = True
    if row["status"] == "ranged":
        sig = find_signal(cm, anchor, row["range_high"], row["range_low"], upto=minute(now))
        if sig:
            side, m = sig
            # The first poll that sees the finished signal minute is the entry poll: its book is
            # the one an order at the next minute's open would meet.
            row.update(status="open", side=side, signal_at=dt.datetime.fromtimestamp(m, UTC).isoformat(),
                       entry_at=dt.datetime.fromtimestamp(entry_minute(m), UTC).isoformat(),
                       exit_at=dt.datetime.fromtimestamp(exit_due(entry_minute(m)), UTC).isoformat(),
                       entry_book=book, entry_spread_bp=spread_bp(book))
            if book_problem(book) is not None:
                row["entry_book_invalid"] = book_problem(book)
            changed = True
        elif minute(now) >= a + 60 * BREAK_MIN:
            row.update(status="no_break", settled_at=now.isoformat())
            return True
    if row["status"] == "open":
        sm = minute(dt.datetime.fromisoformat(row["signal_at"]))
        if t < exit_due(entry_minute(sm)):
            return changed
        f = fills(cm, sm)
        if f is None:
            return changed
        entry, late, exit_px, carried = f
        row.update(entry_px=entry, entry_late=late, exit_px=exit_px, exit_carried=carried, exit_book=book,
                   exit_spread_bp=spread_bp(book),
                   **returns(row["side"], entry, exit_px, row.get("entry_book"), book))
        if book_problem(book) is not None:
            row["exit_book_invalid"] = book_problem(book)
        flag_book(row)
        row.update(status="settled", settled_at=now.isoformat())
        changed = True
    return changed


# ---------- Coinbase ----------

def get(path, timeout=10):
    req = urllib.request.Request(API + path, headers={"User-Agent": "edge-machine-gold-orb"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def pick_product(products, now):
    """The GOL contract to read: most 24h volume among unexpired ones, nearest expiry on a tie."""
    best = None
    for p in products:
        fd = p.get("future_product_details") or {}
        if fd.get("contract_code") != CONTRACT or p.get("trading_disabled") or p.get("is_disabled"):
            continue
        try:
            exp = dt.datetime.fromisoformat(str(fd.get("contract_expiry")).replace("Z", "+00:00"))
        except ValueError:
            continue
        if exp <= now:
            continue
        key = (-float(p.get("volume_24h") or 0), exp)
        if best is None or key < best[0]:
            best = (key, p["product_id"])
    return best[1] if best else None


def candles(product, start, end, fetch=get):
    q = urllib.parse.urlencode(dict(granularity="ONE_MINUTE", start=int(start.timestamp()), end=int(end.timestamp())))
    return by_minute(fetch(f"products/{product}/candles?{q}").get("candles"))


def book_top(product, fetch=get):
    b = fetch(f"product_book?product_id={product}&limit=5").get("pricebook") or {}
    bid = (b.get("bids") or [{}])[0]
    ask = (b.get("asks") or [{}])[0]
    f = lambda x: float(x) if x not in (None, "") else None
    return dict(bid=f(bid.get("price")), bid_size=f(bid.get("size")), ask=f(ask.get("price")),
                ask_size=f(ask.get("size")), at=b.get("time"))


# ---------- the backfill (2026-10-24) ----------

BACKFILL_FROM = "2026-10-18"        # the first night the lane ran
BACKFILL_PRODUCT = "GOL-25NOV26-CDE"
BACKFILL_BASIS = "candles only, no spread"


def backfill(state, product=BACKFILL_PRODUCT, since=BACKFILL_FROM, until=None, fetch=get, log=print):
    """Re-run every past night at the CURRENT anchors from Coinbase's historical 1-minute candles.

    Coinbase publishes no historical book, so a backfilled row has a gross return and no spread or
    net: it is flagged `backfilled` with BACKFILL_BASIS and is kept out of the net statistics. A row
    that already exists (the live shadow rows, or an earlier backfill) is never touched. A night is
    done only once its whole window (signal hour, hold, margin) has passed. -> the new rows."""
    until = until or dt.datetime.now(UTC)
    day, last = dt.date.fromisoformat(since), night_of(until)
    new = []
    while day <= last:
        if is_night(day):
            for key, anchor, shadow in anchors(day):
                if any(r["id"] == f"{v}:{key}:{day.isoformat()}" for r in state["nights"] for v in VARIANTS):
                    continue
                horizon = anchor + dt.timedelta(minutes=BREAK_MIN + 1 + HOLD_MIN + 2)
                if horizon > until:
                    continue
                cm = candles(product, anchor - dt.timedelta(minutes=max(v[0] for v in VARIANTS.values()) + 1),
                             horizon + dt.timedelta(minutes=1), fetch)
                for v in VARIANTS:
                    row = row_for(state, day, v, key, anchor, shadow)
                    step(row, cm, None, horizon, product)
                    row.update(backfilled=True, basis=BACKFILL_BASIS, backfilled_on="2026-10-24")
                    new.append(row)
                    log(f"backfilled {row['id']}: {row['status']}"
                        + (f" {row['side']} gross {row['gross_bp']:+.1f}bp" if row.get("gross_bp") is not None else ""))
        day += dt.timedelta(days=1)
    return new


# ---------- an unpublished night (2026-11-09) ----------

def merge_unpublished(repo, work):
    """The repo ledger plus every night row and run the work file holds that the repo lacks, by id / start time.

    vps_gold_orb.sh used to start each night by copying the repo ledger over its work file. On 2026-11-09 the Nov 8
    publish gave up on a busy clone lock, so the next night's copy erased the only record of that night. When a
    publish has failed, the script now merges instead: nothing the work file holds is lost, nothing in the repo
    (a re-grade merged by PR) is overwritten. -> (merged state, ids added)."""
    out = dict(repo)
    have = {r["id"] for r in repo.get("nights") or []}
    added = [r for r in work.get("nights") or [] if r.get("id") and r["id"] not in have]
    out["nights"] = list(repo.get("nights") or []) + added
    runs = {r.get("at"): r for r in repo.get("runs") or []}
    for r in work.get("runs") or []:
        runs.setdefault(r.get("at"), r)
    out["runs"] = sorted(runs.values(), key=lambda r: r.get("at") or "")[-61:]
    out["last_run"] = max(filter(None, (repo.get("last_run"), work.get("last_run"))), default=None)
    return out, [r["id"] for r in added]


RESTORED_BASIS = "restored, not live-recorded"


def restore_night(state, night, product=BACKFILL_PRODUCT, log_values=None, fetch=get, log=print, on=None):
    """Rebuild one night whose live record was lost (2026-11-08: the publish gave up on a busy lock, the next start
    copied over it) from Coinbase's 1-minute candles with the normal rules (backfill()). The rows are flagged
    `restored` with RESTORED_BASIS and, like any backfilled row, carry a gross return only and stay out of every net
    figure. log_values {"A:utc_0100": 9.484 or "no_range", ...}: what the VPS log printed for the live night; each
    row keeps it as vps_log and says whether the restored status agrees (`vps_log_status_match`) and by how many bp
    the restored gross differs from it. -> the new rows."""
    day = dt.date.fromisoformat(night)
    until = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(6, 0), UTC)
    new = backfill(state, product, since=night, until=until, fetch=fetch, log=log)
    for r in new:
        key = f'{r["variant"]}:{r["anchor"]}'
        r.update(restored=True, basis=RESTORED_BASIS, backfilled_on=on or dt.date.today().isoformat())
        v = (log_values or {}).get(key)
        if v is None:
            continue
        r["vps_log"] = v
        if isinstance(v, str):
            r["vps_log_status_match"] = r["status"] == v
        else:
            r["vps_log_status_match"] = r["status"] == "settled"
            if r.get("gross_bp") is not None:
                r["vps_log_diff_bp"] = round(r["gross_bp"] - v, 3)
    return new


# ---------- the live run ----------

# 2026-11-11 (Olu): the lane is retired (A and B, both anchors): no night from LANE_RETIRED on. No profit after
# costs in forward paper trading, matching the earlier 750-night backtests that found no edge. The ledger stays.
LANE_RETIRED = "2026-11-11"


def run(state, now_fn=lambda: dt.datetime.now(UTC), fetch=get, sleep=time.sleep, path=None, log=print):
    """Watch tonight's two anchors until both are resolved. Writes `path` after each change."""
    start = now_fn()
    day = night_of(start)
    if day.isoformat() >= LANE_RETIRED:
        log(f"the gold breakout lane is retired ({LANE_RETIRED}); nothing to do")
        return []
    if not is_night(day):
        log(f"{day} ({day:%a}) is not a Sun-Thu night; nothing to do")
        return []
    rows = [row_for(state, day, v, k, a, s) for v in VARIANTS for k, a, s in anchors(day)]
    first = min(dt.datetime.fromisoformat(r["anchor_at"]) for r in rows)
    last = max(dt.datetime.fromisoformat(r["anchor_at"]) for r in rows)
    deadline = last + dt.timedelta(minutes=BREAK_MIN + 1 + HOLD_MIN + 5)
    longest = max(v[0] for v in VARIANTS.values())
    product = pick_product(fetch("products?product_type=FUTURE").get("products") or [], start)
    log(f"night {day} product {product} anchors " + ", ".join(sorted({r["anchor_at"] for r in rows})))
    if not product:
        for r in rows:
            r.update(status="error", error="no GOL contract listed")
        return rows
    errors = 0
    while True:
        now = now_fn()
        if all(r["status"] not in ("pending", "ranged", "open") for r in rows) or now > deadline:
            break
        if now < first - dt.timedelta(seconds=1):
            sleep(min(POLL_S, max(0.5, (first - now).total_seconds())))
            continue
        # Between anchors (the shadow resolved, the 02:00 UTC anchor still ahead) nothing can change:
        # wait for it instead of polling Coinbase every few seconds for an hour.
        waiting = [dt.datetime.fromisoformat(r["anchor_at"]) for r in rows if r["status"] == "pending"]
        if waiting and not any(r["status"] in ("ranged", "open") for r in rows) \
                and now < min(waiting) - dt.timedelta(seconds=10):
            sleep(min(30.0, (min(waiting) - now).total_seconds() - 5))
            continue
        try:
            cm = candles(product, first - dt.timedelta(minutes=longest + 1), now + dt.timedelta(minutes=1), fetch)
            book = fresh_book(product, now_fn, fetch, sleep)
            changed = [r for r in rows if step(r, cm, book, now, product)]
            for r in changed:
                log(f"{now:%H:%M:%SZ} {r['id']} -> {r['status']}")
            if changed and path:
                save(state, path)
        except Exception as e:                                    # noqa: BLE001
            errors += 1
            log(f"{now:%H:%M:%SZ} read failed: {str(e)[:120]}")
        sleep(to_next_poll(now_fn()))
    for r in rows:
        if r["status"] in ("pending", "ranged", "open"):
            r.update(status="error", error="run ended before the row resolved", settled_at=now_fn().isoformat())
    state["runs"] = (state.get("runs") or [])[-60:] + [dict(at=start.isoformat(), night=day.isoformat(),
                                                             product=product, read_errors=errors,
                                                             statuses={f"{r['variant']}:{r['anchor']}": r["status"] for r in rows})]
    state["last_run"] = now_fn().isoformat()
    return rows


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    out = argv[argv.index("--out") + 1] if "--out" in argv else PATH
    src = argv[argv.index("--from") + 1] if "--from" in argv else out
    if "--regrade" in argv:
        state = load(src)
        moved = regrade(state)
        save(state, out)
        print(f"{len(moved)} rows moved out of net:", moved)
        return 0
    if "--restore" in argv:
        night = argv[argv.index("--restore") + 1]
        vals = {}
        if "--log" in argv:
            for kv in argv[argv.index("--log") + 1].split(","):
                k, v = kv.split("=")
                try:
                    vals[k] = float(v)
                except ValueError:
                    vals[k] = v
        state = load(src)
        new = restore_night(state, night, log_values=vals)
        save(state, out)
        print("restored:", [(r["id"], r["status"], r.get("gross_bp"), r.get("vps_log")) for r in new])
        return 0
    if "--merge-unpublished" in argv:
        work = argv[argv.index("--merge-unpublished") + 1]
        merged, added = merge_unpublished(load(src), load(work))
        save(merged, out)
        print("unpublished rows carried:", added)
        return 0
    if "--run" not in argv and "--backfill" not in argv:
        st = load(src)
        for v in VARIANTS:
            for k, _a, _s in anchors(dt.date.today()):
                print(v, k, summary([r for r in st["nights"] if r.get("variant") == v and r.get("anchor") == k]))
        return 0
    state = load(src)
    if "--backfill" in argv:
        product = argv[argv.index("--product") + 1] if "--product" in argv else BACKFILL_PRODUCT
        n_retired = retire_anchors(state)
        print("books moved out of net:", regrade(state))
        new = backfill(state, product)
        save(state, out)
        print(f"backfilled {len(new)} rows, retired-anchor rows stamped {n_retired}")
        return 0
    rows = run(state, path=out)
    save(state, out)
    print("done", [(r["id"], r["status"], r.get("net_bp")) for r in rows])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
