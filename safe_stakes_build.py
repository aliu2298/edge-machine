"""The Safe Stakes lane's row on the Soccer page (safe_stakes.py): one own-ledger lane, its record and posts read from data/safe_stakes_ledger.json. Percentages only: a multi's
result is a return on a flat stake at the quoted odds, no fees (the track is pre-registered that way)."""
import rule_names as RN
import soccer_lanes as L
import safe_stakes as S

NAME = "safe_stakes_multis"
LABEL = RN.fixed_name(NAME)                     # the shared name map: the same words on Production and Soccer (2026-12-01)


def _ret(p):
    if p.get("result") not in ("W", "L"):
        return "open"
    r = (float(p["quoted_odds"]) - 1.0) if p["result"] == "W" else -1.0
    return ("won" if p["result"] == "W" else "lost") + f" · {r * 100:+.1f}%".replace("-", "−")


def rows(ledger=None):
    ledger = ledger if ledger is not None else S.load()
    multis, singles = S.posts_of(ledger, "multi"), S.posts_of(ledger, "single")
    s = S.stats(multis)
    single = S.stats(singles)
    a = dict(n=s["n"], n_price=0, won=s["won"], expected=s["expected"], roi_fee=s["roi"], z=s["z"], n_bets=s["n"], unit="bet")
    cols = [("Posted", lambda p: p["posted_utc"][:10]), ("Legs", lambda p: " + ".join(g["text"] for g in p["legs"])),
            ("Odds", lambda p: f'{float(p["quoted_odds"]):.2f}'), ("Result", _ret)]
    details = L.params_html([
        ("Source", "A tipster's multi-leg soccer posts on Instagram (doubles and trebles)"),
        ("Counting", "Every multi from Nov 2 2026, in posting order, flat stake at the quoted odds; a post made after its first kickoff is logged, not graded"),
        ("Pre-registered", "Nov 2 2026, before any forward result: review at 10 settled multis, verdict at 30 (return above 0 and z of 2 or more against the quoted odds)"),
        ("Singles", f"Tracked, never judged: {single['won']}-{single['n'] - single['won']} so far"),
        ("Venue", "Polymarket US only when it goes live; never Kalshi. Paper until then"),
    ])
    import datetime as dt
    days = [dt.date.fromisoformat(p["posted_utc"][:10]) for p in multis if p.get("result") in ("W", "L")]
    out = [L.row(NAME, "soccer_safe_stakes", LABEL, "Multi-leg soccer", a, details, open_n=s["open"], entries=L.entries_table(S.posts_of(ledger, "multi"), cols),
                  note="Safe Stakes multis: flat stake at the quoted odds.")]
    out[0]["span_days"] = days
    return out
