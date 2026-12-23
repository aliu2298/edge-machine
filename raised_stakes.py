"""Pairs the live follower trades at a raised stake (2026-11-05, Olu; read from the follower itself since 2026-11-06).

The follower sizes each order from its own config, risk.stake_usd_by_pair. The public pages are built here and cannot read that file, so
live_caps_publish.py (run in the follower's python on its host) exports, per Production pair, whether the stake is raised and the instant it
was first seen raised (data/live_caps.json, field raised_at). This module reads that: a pair listed there gets a small "Raised stake" badge on
its sport page's rule row, and the Production page counts its record from that instant (a NEW raise starts a new window by itself; the record
at the earlier stake stays in a fold). No amount is printed anywhere (public copy: sandbox_audit.COPY_RE), and nothing here changes what the
follower does. There is no hand-kept list.
"""
import live_caps as LC


def raised(pair):
    """True when the follower trades this Production pair ("source|sport") at a raised stake."""
    return LC.raised_at(pair) is not None


# A SECOND raise of a pair already raised (2026-12-21, confirmed from the follower's stake config): the export keeps only the instant a pair was
# FIRST seen raised, so a further step up is listed here with its instant until the export tracks tiers. {pair: [raise instants after the first]}. No amount.
LATER_STEPS = {"finance_spx_nc_no|finance_daily": ["2026-12-21T01:02:00+00:00"]}


def since(pair):
    """The instant (ISO, UTC) of the pair's LATEST stake raise, or None: the first raise the export saw, or a later step up (LATER_STEPS). Its fresh record starts there."""
    first = LC.raised_at(pair)
    if first is None:
        return None
    return max([first] + list(LATER_STEPS.get(pair) or []), key=lambda t: str(t)[:19])


def tier(pair):
    """0 not raised, 1 raised once, 2 raised again (a higher stake): the label a page prints, "Raised stake" or "Raised stake · tier 2"."""
    return 0 if LC.raised_at(pair) is None else 1 + len(LATER_STEPS.get(pair) or [])


def label(pair):
    """The badge text for a raised pair ('' when not raised). No amount: public copy."""
    t = tier(pair)
    return "" if not t else "Raised stake" if t == 1 else f"Raised stake · tier {t}"


def pairs():
    """{pair: raised_at} for every pair the follower trades at a raised stake."""
    return {p: g["raised_at"] for p, g in LC.load().items() if g.get("raised_at")}
