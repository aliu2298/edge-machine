#!/usr/bin/env python3
"""Offline checks for momentum_k5.py (the Kalshi 5 paper twin and the Friday table): the Kalshi list filter and BRK-B, a universe
of S&P members with an active perp only, fixed the first time a check is seen, the table's rows, the trade date, the twin's five
slots, its own random seed, an unchanged table kept as it is, the page card and the copy guard. No network, no keys."""
import datetime as dt
import json
import os
import sys
import tempfile

import momentum_k5 as K
import momentum_rot as R
import momentum_rot_build as B

FAILS = []


def ok(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label)
    if not cond:
        FAILS.append(label)


def weekdays(start, n):
    d, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


DATES = weekdays("2024-01-01", 790)
START = next(d for d in DATES if d >= "2026-12-04" and dt.date.fromisoformat(d).weekday() == 4)
I0 = DATES.index(START)
NOW = dt.datetime(2026, 12, 5, 2, 10, tzinfo=dt.timezone.utc)
grow = lambda rate: (lambda i: 100.0 * (1 + rate) ** i)                             # noqa: E731
RATES = {"AA": 0.0016, "BB": 0.0015, "CC": 0.0014, "DD": 0.0013, "EE": 0.0012, "FF": 0.0011, "GG": 0.0010, "BRK-B": 0.0009, "NK": 0.0030}


def dip(i):                                  # up over the long windows, down over the last 21 days: not eligible, exit flag set
    return 100.0 * 1.0012 ** i * (0.9 if i > I0 - 15 else 1.0)


SERIES = dict({s: grow(r) for s, r in RATES.items()}, FLAT=lambda i: 100.0, DIP=dip, SPY=grow(0.0004))


def make(upto=None):
    dates = DATES if upto is None else DATES[:upto]
    close = {s: [f(i) for i in range(len(dates))] for s, f in SERIES.items()}
    return R.Data(dates, close, {s: list(v) for s, v in close.items()})


MEMBERS = sorted(set(SERIES) - {"SPY"}) + ["GONE"]                                    # the S&P list; NK has no Kalshi perp
RAW = {"markets": [{"ticker": f"KX{s.replace('-', '')}PERP", "asset_class": "Equities", "status": "active"} for s in SERIES if s not in ("SPY", "NK")]
       + [{"ticker": "KXSPYPERP", "asset_class": "Indices", "status": "active"}, {"ticker": "KXBTCPERP", "asset_class": "Crypto", "status": "active"},
          {"ticker": "KXOLDPERP", "asset_class": "Equities", "status": "inactive"}, {"ticker": "KXARMPERP", "asset_class": "Equities", "status": "active"}]}

print("the Kalshi list")
listed = K.kalshi_listed(lambda: RAW)
ok("BRK-B" in listed and listed["BRK-B"] == "KXBRKBPERP", "Kalshi's KXBRKBPERP is the list's BRK-B")
ok(not {"SPY", "BTC", "OLD"} & set(listed), "indices, crypto and inactive markets are left out")
ok("ARM" in listed, "an active stock perp outside the S&P is listed (the universe step drops it)")
try:
    K.kalshi_listed(lambda: {"markets": []})
    ok(False, "an empty list raises")
except ValueError:
    ok(True, "an empty list raises, so a check never gets an empty universe")

print("the universe of a check")
calls = []


def lister(raw=RAW):
    def f():
        calls.append(1)
        return K.kalshi_listed(lambda: raw)
    return f


state = K.load(os.path.join(tempfile.mkdtemp(), "none.json"))
data = make(I0 + 1)                                                                     # bars through the first check day only
payload = K.step(state, data, MEMBERS, lister(), NOW)
snap = state["snapshots"][START]
ok(snap == sorted(set(MEMBERS) & set(listed)), "the universe is the S&P members with an active perp")
ok("NK" not in snap and "ARM" not in snap and "GONE" not in snap, "no perp, not in the S&P, or neither: left out")
ok(state["tickers"][START]["BRK-B"] == "KXBRKBPERP", "the Kalshi ticker of each name is stored with the check")
n = len(calls)
smaller = {"markets": [m for m in RAW["markets"] if m["ticker"] != "KXAAPERP"]}
K.step(state, data, MEMBERS, lister(smaller), NOW)
ok(state["snapshots"][START] == snap and len(calls) == n, "a check's universe is fixed the first time it is seen (the list is not read again)")
s2 = K.load(os.path.join(tempfile.mkdtemp(), "none.json"))


def broken():
    raise OSError("down")


p2 = K.step(s2, data, MEMBERS, broken, NOW)
ok(p2 is None and not s2["snapshots"] and s2["result"] is None and "read again on the next run" in s2["note"], "an unreadable list: no universe, no table, a note, and the check waits")

print("the table")
rows = {r["symbol"]: r for r in payload["names"]}
ok((payload["lane"], payload["version"], payload["check"], payload["trade_date"]) == ("momentum_k5", "momk5-v1", START, K.next_trading_day(START)), "lane, version, check and trade date")
ok(set(rows) == set(snap), "one row for EVERY name in the universe, not only the top five")
ok(all(set(r) == {"symbol", "ticker", "eligible", "r63", "exit"} for r in rows.values()), "each row has exactly symbol, ticker, eligible, r63, exit")
ok(rows["AA"]["eligible"] and not rows["AA"]["exit"] and abs(rows["AA"]["r63"] - (1.0016 ** 63 - 1)) < 1e-5, "a name up over every window: eligible, no exit, its 63-day return")
ok(not rows["FLAT"]["eligible"] and rows["FLAT"]["exit"], "a flat name: not eligible, exit flag set (21-day return is 0)")
ok(not rows["DIP"]["eligible"] and rows["DIP"]["exit"], "a name down over the last 21 days: not eligible, exit flag set")
ok(not any(r["eligible"] and r["exit"] for r in rows.values()), "no row is both eligible and flagged exit")
ok(rows["BRK-B"]["ticker"] == "KXBRKBPERP", "the row carries Kalshi's ticker")
top = [r["symbol"] for r in sorted((r for r in rows.values() if r["eligible"]), key=lambda r: (-r["r63"], r["symbol"]))][:5]
ok(top == ["AA", "BB", "CC", "DD", "EE"], "ranked by 63-day return, the fastest S&P name (no perp) is not there")
ok("SPY" not in rows, "SPY is never in the table")

print("the trade date")
ok(K.next_trading_day("2026-12-04") == "2026-12-07", "a Friday check trades on the Monday")
ok(K.next_trading_day("2026-12-24") == "2026-12-28", "the Thursday check before Christmas trades on the Monday")
ok(K.next_trading_day("2027-01-15") == "2027-01-19", "a Monday holiday moves the trade to the Tuesday")
ok(K.next_trading_day("2026-12-04", ["2026-12-04", "2026-12-08"]) == "2026-12-08", "a later bar, when there is one, is the trade date")

print("the twin")
full = make()
state = K.load(os.path.join(tempfile.mkdtemp(), "none.json"))
K.step(state, full, MEMBERS, lister(), NOW)
r = state["result"]
held = sorted(h["sym"] for h in r["holdings"])
ok(held == ["AA", "BB", "CC", "DD", "EE"], "five holdings: the five best Kalshi-listed names")
ok("NK" not in held, "it never holds a name without a perp, however strong")
ok(all(h["entry"] == DATES[I0 + 1] for h in r["holdings"]), "bought at the next open after the first check")
ok(set(r["stats"]) == {"lane", "random", "spy"} and r["verdict"]["due"] is False, "the same three books and review as the other rules")
again = K.results(full, state["snapshots"])
ok(sorted(h["sym"] for h in again["random_holdings"]) == sorted(h["sym"] for h in r["random_holdings"]), "the random shadow is seeded: a replay gives the same book")
ok(K.rng("2026-12-04").random() == __import__("random").Random("momk5-v1|2026-12-04").random(), "its seed is momk5-v1|<check date>, as registered")
ok(R.rng_for("momentum_rot_30", "2026-12-04").random() == __import__("random").Random("momrot-v1|momentum_rot_30|2026-12-04").random(), "the Dec 4 rules keep their own seed")
ok(K.CFG == dict(exit_days=21, slots=5, label=K.CFG["label"]) and K.START_CHECK == R.START_CHECK, "21-day exit, 5 slots, the same first check")
ok(R.VARIANTS == {"momentum_rot_30": dict(exit_days=21, slots=3, label="30-day exit, 3 holdings"),
                  "momentum_rot_90": dict(exit_days=63, slots=5, label="90-day exit, 5 holdings")}, "the Dec 4 rules are unchanged")

print("writing the table")
path = os.path.join(tempfile.mkdtemp(), "leads.json")
ok(K.write_feed(payload, path) is True, "a new table is written")
later = dict(payload, updated_at="2026-12-06T02:10:00Z")
ok(K.write_feed(later, path) is False and json.load(open(path))["updated_at"] == payload["updated_at"], "an unchanged table keeps its first timestamp")
changed = dict(later, names=later["names"][:-1])
ok(K.write_feed(changed, path) is True and json.load(open(path))["updated_at"] == "2026-12-06T02:10:00Z", "a changed table is rewritten")

print("the page and the daily job")
card = B.k5_card(K.load(os.path.join(tempfile.mkdtemp(), "none.json")))
ok(K.NAME in card and "scheduled" in card and "Replay reference, not part of the record" in card, "before the first check: the card says scheduled, with the reference labelled as not the record")
card = B.k5_card(state)
ok(K.NAME in card and "paper twin" in card and "AA" in card and "Random shadow" in card, "after it: the twin's books and holdings")
ok("$" not in card, "percentages only: no dollar figure on the card")
sec = B.section({})
ok("3 rules" in sec and K.NAME in sec and B.NAMES["momentum_rot_30"] in sec, "the Momentum section lists three rules, the Dec 4 two unchanged")
sh = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts", "market_daily.sh")).read()
ok("python3 momentum_k5.py" in sh and sh.count("data/momentum_k5_ledger.json|data/momentum_k5_leads.json)") == 3, "the daily job runs it and may publish only its two files")
import sandbox_audit as A                                                               # noqa: E402
text = open(K.__file__).read() + open(B.__file__).read()
ok(not A.COPY_RE.search(text), "no guarded phrase in the module or the page builder")

print("the Dec 19 amendment (a missed table: one next-weekday buy window)")
pre = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs", "prereg_momentum_kalshi_2026-11-30.md")).read()
ok("**Amendment 2026-12-19" in pre and "Never more than one day late" in pre and "`momk5-v1`) are unchanged" in pre,
   "the pre-registration carries the dated amendment and keeps the version")
card = B.k5_card()
ok("Amended Dec 19" in card and "never more than one day late" in card and "$" not in card.split("Amended Dec 19")[1].split("</p>")[0],
   "the Trading page card states it, dated, with no amount")

print("\n" + ("ALL PASS" if not FAILS else f"{len(FAILS)} FAILED"))
sys.exit(1 if FAILS else 0)
