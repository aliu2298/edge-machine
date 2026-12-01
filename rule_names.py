"""One name map for a lane version, read by production.html and soccer.html alike (2026-11-30).

A label rule (sr_*), a team rule (st_*) and T1's rules are named in plain English once, here; the same words print on the Production page, the
Soccer page and anywhere else a lane is listed. The date after "from" is one number too: the day the lane's paper record began (its first logged
bet in the tracker), never the day its first live bet landed. The live record carries its own dates in its own cells.

`plain_for(source)` -> the plain name or None; `start_day(source, sport)` -> 'YYYY-MM-DD' or None; `dated(name, source, sport)` -> name + ' · from Oct 18'.
"""
import datetime as dt

_O = {"O+": "attacking", "O-": "low-scoring"}
_D = {"D+": "leaky", "D-": "tight"}
_FIRST = {}
# Own-ledger lanes with no rule test to put into words: source id -> (plain name, the day the lane's record began). One name on every page (2026-12-01).
FIXED = {"safe_stakes_multis": ("Safe Stakes · multis", "2026-11-02")}


def label_words(part):
    """'O+D-' -> 'attacking, tight'; 'O+' -> 'attacking'; 'D-' -> 'tight'."""
    part = part.replace("−", "-")
    if len(part) == 4:
        return f"{_O[part[:2]]}, {_D[part[2:]]}"
    return _O.get(part) or _D[part]


def _a(words):
    return ("an " if words[0] in "aeiou" else "a ") + words


def test_words(test):
    """A match test in words: 'two attacking, tight sides meet', 'a tight side meets an attacking one', 'either side is low-scoring'."""
    if test[0] == "either":
        return f"either side is {label_words(test[1])}"
    _, x, y = test
    if x == y:
        return f"two {label_words(x)} sides meet"
    return f"{_a(label_words(x))} side meets {_a(label_words(y))} one"


def plain_for(name):
    """The plain-English name of a label rule (sr_*), a team rule (st_*) or T1-M's readout, from its source id; None for any other source."""
    import soccer_rules as SR
    import soccer_team_rules as TR
    name = name or ""
    t1 = test_words(("pair", "O+D-", "O+D-"))
    if name.startswith("sr_"):
        r = SR.RULES.get(name[3:].upper())
        if not r:
            return None
        where = "Every BTTS league" if r["league"] == SR.ALL else r["league"]
        bet = (f'Both teams to score {"YES" if r["side"] == "yes" else "NO"}' if r.get("market") == "btts"
               else f'{"Over" if r["side"] == "yes" else "Under"} {r["line"]}')
        return f"{where} · {bet} when {test_words(r['test'])}"
    if name == "t1m_sell15":
        return f"Over 3.5 when {t1}, sold at 1.5x (readout)"
    if name == "st_t1h":
        return f"Home side scores 2+ when {t1}"
    if name == "st_t1m":
        return f"Over 3.5 when {t1}"
    if name.startswith("st_"):
        r = TR.RULES.get(name[3:].upper())
        if not r:
            return None
        bet = f"scores {r['goals']}+" if r["side"] == "yes" else f"held under {r['goals']}"
        if r["own"] == r["opp"]:
            return f"Team {bet} when two {label_words(r['own'])} sides meet"
        return f"{_a(label_words(r['own'])).capitalize()} side {bet} v {_a(label_words(r['opp']))} one"
    return None


def _firsts():
    """{(source, sport): first day} and {(source, None): first day}: the start day of a lane's first SETTLED pick, the number the Soccer page's
    date span starts from (soccer_index.spans_by_source), read from the tracker's ledger and from the label-rule and team-rule ledgers."""
    if not _FIRST:
        def put(source, sport, day):
            for k in ((source, sport), (source, None)):
                if day and day < _FIRST.get(k, "9"):
                    _FIRST[k] = day
        try:
            import sandbox_track as T
            for q in T.bet_rows(T.load()):
                if q.get("status") in ("won", "lost"):
                    put(q.get("source"), q.get("sport"), str(q.get("start") or q.get("date") or "")[:10])
        except Exception:                                       # noqa: BLE001
            pass
        for prefix, modname in (("sr_", "soccer_rules"), ("st_", "soccer_team_rules")):
            try:
                mod = __import__(modname)
                for key, rec in ((mod.load().get("rules") or {}).items()):
                    for p in (rec.get("picks") or []):
                        if p.get("status") in ("won", "lost"):
                            put(prefix + key.lower(), None, str(p.get("start") or p.get("logged") or "")[:10])
            except Exception:                                   # noqa: BLE001
                pass
        _FIRST.setdefault("loaded", True)
    return _FIRST


def start_day(source, sport=None):
    """The day the lane's paper record began (its first settled pick's start day), the same day the Soccer page's span starts on."""
    f = _firsts()
    return f.get((source, sport)) or f.get((source, None))


def day_words(iso):
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d:%b} {d.day}"


def fixed_name(source):
    """'Safe Stakes · multis · from Nov 2' for a FIXED lane, or None."""
    x = FIXED.get(str(source or "").partition("|")[0])
    return f"{x[0]} · from {day_words(x[1])}" if x else None


def dated(name, source, sport=None):
    """name + ' · from <day>' (once), the day from start_day; the name alone when no first bet is on record."""
    d = start_day(source, sport)
    return name if not d or " · from " in name else f"{name} · from {day_words(d)}"
