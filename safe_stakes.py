"""Safe Stakes (@safestakess, Instagram multi-leg soccer tips): the forward track's ledger and the leads feed the follower reads (2026-11-30).

The track is pre-registered in ~/edge-research/safestakes_2026-11-02/FORWARD_PREREGISTERED.md: every post from Nov 2 2026, in posting order; a multi counts only if it was posted
before its first kickoff; flat 1 unit at the quoted odds; review at 10 settled multis, verdict at 30 (ROI > 0 and z >= 2 against the implied price of the quoted odds). Singles are
tracked and shown, never judged. Nothing here places an order and nothing here retunes a rule.

  data/safe_stakes_ledger.json   every post, its legs and (once graded) its result: W, L or None while open
  data/safe_stakes_leads.json    the feed (the follower's `feed.safe_stakes_url`): the open MULTI posts only, in the shape
      {"lane": "safe_stakes", "updated_at": ..., "leads": [{"id", "type": "multi", "posted_utc", "first_kickoff_utc", "quoted_odds",
        "legs": [{"league", "home", "away", "kickoff", "kind", "team", "n", "text"}]}]}
    kind is match_result, double_chance, total_gte (n = goals needed: over 2.5 is 3), btts, team_gte (team, n) or other; league is a board league name.

    python3 safe_stakes.py            rebuild the feed from the ledger
    python3 safe_stakes.py --add F    append the post(s) in the JSON file F (one post object or a list), validated, then rebuild the feed
    python3 safe_stakes.py --grade ID W|L   record a result (the daily track session grades against ESPN), then rebuild the feed
"""
import datetime as dt
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(ROOT, "data", "safe_stakes_ledger.json")
FEED = os.path.join(ROOT, "data", "safe_stakes_leads.json")
LANE = "safe_stakes"
KINDS = ("match_result", "double_chance", "total_gte", "btts", "team_gte", "other")
NEEDS_TEAM = ("match_result", "double_chance", "team_gte")
NEEDS_N = ("total_gte", "team_gte")
LEG_KEYS = ("league", "home", "away", "kickoff", "kind", "text")
REVIEW_AT, DECIDE_AT = 10, 30
# RETIRED 2026-12-29 (Olu, "Retire all these"): negative after 21 settled multis. The feed publishes no pick from now on, and no new post can be added; a multi
# already in the ledger is still graded when it settles and counts in the final record.
RETIRED_ON = "2026-12-29"


def load(path=LEDGER):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save(ledger, path=LEDGER):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, indent=1)
    os.replace(tmp, path)


def problems(post):
    """The reasons a post cannot go in the ledger / feed (empty when it can)."""
    out = []
    for k in ("id", "type", "posted_utc", "first_kickoff_utc", "quoted_odds", "legs"):
        if post.get(k) in (None, "", []):
            out.append(f"missing {k}")
    if post.get("type") not in ("multi", "single"):
        out.append("type must be multi or single")
    if post.get("type") == "multi" and len(post.get("legs") or []) < 2:
        out.append("a multi needs 2 or more legs")
    try:
        if float(post.get("quoted_odds")) <= 1.0:
            out.append("quoted_odds must be above 1.0")
    except (TypeError, ValueError):
        out.append("quoted_odds is not a number")
    for i, lg in enumerate(post.get("legs") or []):
        for k in LEG_KEYS:
            if not lg.get(k):
                out.append(f"leg {i + 1}: missing {k}")
        if lg.get("kind") not in KINDS:
            out.append(f"leg {i + 1}: kind must be one of {', '.join(KINDS)}")
        if lg.get("kind") in NEEDS_TEAM and not lg.get("team"):
            out.append(f"leg {i + 1}: {lg.get('kind')} needs team")
        if lg.get("kind") in NEEDS_N and lg.get("n") is None:
            out.append(f"leg {i + 1}: {lg.get('kind')} needs n")
    return out


def add_post(ledger, post):
    """Append a validated post (a post already in the ledger is left alone). Raises ValueError with the reasons."""
    bad = problems(post)
    if bad:
        raise ValueError(f'{post.get("id")}: ' + "; ".join(bad))
    if any(p["id"] == post["id"] for p in ledger["posts"]):
        return False
    if RETIRED_ON:
        return False            # retired: no new post is listed (the row is Retired, the feed is empty)
    ledger["posts"].append(dict(post, result=post.get("result")))
    return True


def grade(ledger, post_id, result):
    if result not in ("W", "L"):
        raise ValueError("result is W or L")
    for p in ledger["posts"]:
        if p["id"] == post_id:
            p["result"] = result
            return True
    raise ValueError(f"no post {post_id}")


def _t(raw):
    try:
        t = dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def posts_of(ledger, kind):
    return [p for p in ledger["posts"] if p["type"] == kind]


def stats(posts):
    """Flat 1 unit at the quoted odds: settled n, won, ROI, z against the implied price (won - sum 1/odds) / sqrt(sum p(1-p)), open count."""
    done = [p for p in posts if p.get("result") in ("W", "L")]
    won = sum(p["result"] == "W" for p in done)
    prof = sum((float(p["quoted_odds"]) - 1.0) if p["result"] == "W" else -1.0 for p in done)
    ps = [1.0 / float(p["quoted_odds"]) for p in done]
    var = sum(x * (1 - x) for x in ps)
    return dict(n=len(done), won=won, roi=(prof / len(done) if done else None), expected=sum(ps),
                z=((won - sum(ps)) / var ** 0.5 if var > 0 else 0.0), open=sum(1 for p in posts if p.get("result") not in ("W", "L")))


def feed(ledger, now=None):
    """The feed: the open multi posts that were posted before their first kickoff, in posting order (a graded or late post is not a lead)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    leads = []
    for p in ([] if RETIRED_ON else sorted(posts_of(ledger, "multi"), key=lambda p: p["posted_utc"])):
        if p.get("result") in ("W", "L") or problems(p):
            continue
        ko, posted = _t(p["first_kickoff_utc"]), _t(p["posted_utc"])
        if ko is None or posted is None or posted >= ko or now >= ko:
            continue
        leads.append({k: p[k] for k in ("id", "type", "posted_utc", "first_kickoff_utc", "quoted_odds")} | {"legs": p["legs"]})
    return {"lane": LANE, "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "leads": leads}


def write_feed(ledger=None, now=None, path=FEED):
    blob = feed(ledger if ledger is not None else load(), now)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(blob, fh, indent=1)
    os.replace(tmp, path)
    return blob


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    ledger = load()
    if argv[:1] == ["--add"]:
        with open(argv[1], encoding="utf-8") as fh:
            new = json.load(fh)
        for p in (new if isinstance(new, list) else [new]):
            known = any(q["id"] == p.get("id") for q in ledger["posts"])
            added = add_post(ledger, p)
            print(("added " if added else ("already there " if known else f"retired {RETIRED_ON}: not added ")) + str(p.get("id")))
        save(ledger)
    elif argv[:1] == ["--grade"]:
        grade(ledger, argv[1], argv[2])
        save(ledger)
        print(f"graded {argv[1]} {argv[2]}")
    blob = write_feed(ledger)
    s = stats(posts_of(ledger, "multi"))
    print(f"feed: {len(blob['leads'])} open lead(s); multis {s['won']}-{s['n'] - s['won']}, {s['open']} open")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
