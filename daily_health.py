"""The Sandbox page's "Daily health" card (2026-10-30): the newest reports/daily report's verdict, its time,
and its red and amber lines. Built at page build from the files the twice-daily cloud health check writes
(format: reports/daily/README.md). With no report yet the card says so. Never breaks the page.

The card is public copy, the reports are not: a detail that carries a $ amount, a key-like string or a
phrase the public pages are kept free of is not shown on the card, only its status and component (the full
line stays in the report).
"""
import datetime as dt
import html as _h
import json
import os
import re
from zoneinfo import ZoneInfo

import bot_health
import sandbox_audit

ROOT = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(ROOT, "reports", "daily")
NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})-(am|pm)\.md$")
VERDICT = re.compile(r"^(All green|\d+ red, \d+ amber)$")
CHECKED = re.compile(r"^Checked (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) CT$")
LINE = re.compile(r"^- (green|amber|red) · ([^·]+?) · (.+)$")
REPO = "https://github.com/aliu2298/edge-machine/blob/main/reports/daily/"
CT = ZoneInfo("America/Chicago")
OVERDUE_H = 14          # past this the newest report is not shown as current (2026-11-30): the card says the check is overdue


def checked_at(rep, name):
    """When the report was checked, as an aware datetime: its "Checked" line (CT), else the file's date and slot (7:30 AM / PM CT)."""
    if rep.get("checked"):
        return dt.datetime.strptime(rep["checked"], "%Y-%m-%d %H:%M").replace(tzinfo=CT)
    m = NAME.match(name)
    return dt.datetime.strptime(m.group(1) + (" 07:30" if m.group(2) == "am" else " 19:30"), "%Y-%m-%d %H:%M").replace(tzinfo=CT)


def reports(d=DIR):
    """Report file names, newest first (the date, then pm after am)."""
    try:
        names = [f for f in os.listdir(d) if NAME.match(f)]
    except OSError:
        return []
    return sorted(names, key=lambda f: (NAME.match(f).group(1), NAME.match(f).group(2)), reverse=True)


def parse(text):
    """dict(verdict, checked, lines=[(status, component, detail)]) or None when line 1 is not a verdict."""
    rows = [r.rstrip() for r in (text or "").splitlines() if r.strip()]
    if not rows or not VERDICT.match(rows[0]):
        return None
    m = CHECKED.match(rows[1]) if len(rows) > 1 else None
    lines = [LINE.match(r).groups() for r in rows[1:] if LINE.match(r)]
    return dict(verdict=rows[0], checked=m.group(1) if m else None, lines=[tuple(x.strip() for x in g) for g in lines])


def _public(text):
    """The text if it is fit for a public page, else None."""
    if bot_health.guard(text) or sandbox_audit.COPY_RE.search(text):
        return None
    return text


def card(d=DIR, now=None):
    names = reports(d)
    if not names:
        return ('<div class="health-card" id="daily-health"><b>Daily health</b> · <span class="mut">no report yet: '
                'the first check runs at 7:30 AM or 7:30 PM Central.</span></div>')
    name = names[0]
    try:
        rep = parse(open(os.path.join(d, name), encoding="utf-8").read())
    except OSError:
        rep = None
    if rep is None:
        return (f'<div class="health-card" id="daily-health"><b>Daily health</b> · <span class="mut">the newest report '
                f'({_h.escape(name)}) is not in the expected format.</span></div>')
    bad = [x for x in rep["lines"] if x[0] in ("red", "amber")]
    bad.sort(key=lambda x: x[0] != "red")
    items = []
    for status, comp, detail in bad:
        comp_ok, det_ok = _public(comp), _public(detail)
        items.append(f'<li class="{status}"><b>{status}</b> · {_h.escape(comp_ok or "a component")}'
                     + (f' · {_h.escape(det_ok)}' if det_ok else ' · detail in the report') + '</li>')
    tone = "pos" if rep["verdict"] == "All green" else ("neg" if not rep["verdict"].startswith("0 red") else "")
    when = rep["checked"] + " CT" if rep["checked"] else name[:-3]
    now = now or dt.datetime.now(dt.timezone.utc)
    age_h = (now - checked_at(rep, name)).total_seconds() / 3600
    if age_h > OVERDUE_H:
        # An old red must not read as current: the card leads with "overdue" and keeps the last report's lines in a fold, labelled as such.
        last = (f'<details class="sm"><summary>What the last report said ({_h.escape(rep["verdict"])}), not current</summary>'
                f'<ul class="sm">{"".join(items)}</ul></details>' if items else "")
        return (f'<div class="health-card" id="daily-health"><b>Daily health</b> · <b class="neg">health check overdue</b>'
                f' · <span class="mut">the newest report was checked {_h.escape(when)}, {age_h:.0f} h ago (one is expected every 12 h) · '
                f'<a href="{REPO}{_h.escape(name)}">last report</a></span>{last}</div>')
    return (f'<div class="health-card" id="daily-health"><b>Daily health</b> · <b class="{tone}">{_h.escape(rep["verdict"])}</b>'
            f' · <span class="mut">checked {_h.escape(when)} · <a href="{REPO}{_h.escape(name)}">full report</a></span>'
            + (f'<ul class="sm">{"".join(items)}</ul>' if items else "") + '</div>')


HEARTBEAT_LIMIT_H = 1.5
GAP_PATH = os.path.join(ROOT, "data", "feed_gap.json")


def heartbeat_banner(path=GAP_PATH, now=None):
    """A banner while the feeds heartbeat is CURRENTLY quiet: now (the page build) minus the newest restamp that data/feed_gap.json records
    (heartbeat_last) is over HEARTBEAT_LIMIT_H. A gap that has closed shows nothing; the file stops being rewritten if the heartbeat
    dies, so the age is judged here, not read from a stored status. "" when fresh, missing or unreadable (2026-12-01)."""
    try:
        with open(path) as f:
            g = json.load(f)
        last = dt.datetime.fromisoformat(str(g.get("heartbeat_last")).replace("Z", "+00:00"))
    except (OSError, ValueError, TypeError, AttributeError):
        return ""
    now = now or dt.datetime.now(dt.timezone.utc)
    hours = (now - (last if last.tzinfo else last.replace(tzinfo=dt.timezone.utc))).total_seconds() / 3600
    if hours <= HEARTBEAT_LIMIT_H:
        return ""
    return (f'<div class="health-card" id="heartbeat-gap"><b>Feeds</b> · <b class="neg">feed refresh overdue</b>'
            f' · <span class="mut">the lane feeds were last refreshed about {hours:.0f} h ago (one is expected every 30 minutes), '
            f'so a lane may not have published a bet it qualified for.</span></div>')


HEALTH_PATH = os.path.join(ROOT, "data", "bot_health.json")


def security_banner(path=HEALTH_PATH):
    """A banner when the server watch is red (data/bot_health.json `security`, 2026-12-01): a change on the server that has
    not been reviewed, or the watch itself has stopped. Only the fixed reasons are shown; "" when it is green, not set up,
    missing or unreadable."""
    try:
        with open(path) as f:
            sec = (json.load(f) or {}).get("security")
    except (OSError, ValueError, AttributeError):
        return ""
    if not isinstance(sec, dict) or sec.get("status") != "red":
        return ""
    known = set(bot_health.WATCH_REASONS) | {"server watch has stopped", "a change to review"}
    reasons = [r for r in (sec.get("reasons") or []) if isinstance(r, str) and r in known] or ["a change to review"]
    return (f'<div class="health-card" id="server-watch"><b>Server</b> · <b class="neg">server change to review</b>'
            f' · <span class="mut">{_h.escape("; ".join(reasons))}. It stays red until the change is reviewed and accepted '
            f'on the server.</span></div>')


def safe_card(d=DIR):
    try:
        return card(d) + heartbeat_banner() + security_banner()
    except Exception:                                           # noqa: BLE001
        return ""
