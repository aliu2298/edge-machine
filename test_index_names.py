#!/usr/bin/env python3
"""The Sandbox's Index by sport names every lane from the shared name map and lists no retired lane (2026-12-01).

A Production lane prints the name the Production page prints (production_overview.dated_name, rule_names for soccer); a daily-market lane prints
lane_names.display; a Combo line that is a Production lane's live record prints that lane's name; NBA lists the Club 90 rules, never the retired
win margin lanes; "best" is never a losing record."""
import html as H
import os
import re
import sys

import lane_names as LN
import production_overview as PO
import rule_names as RN
import sandbox_build as B

FAILS = []
ROOT = os.path.dirname(os.path.abspath(__file__))


def check(label, got, want):
    ok = got == want
    print(f"  {'ok  ' if ok else 'FAIL'} {label}" + ("" if ok else f" (got {got!r}, want {want!r})"))
    if not ok:
        FAILS.append(label)


def row(name, sport, n, roi, prod=False, v="working", label=None):
    return dict(name=name, sport=sport, prod=prod, v=v, a=dict(n=n, roi_fee=roi), meta=dict(label=label or name))


print("names from the map")
crypto_pair = "crypto_fav_band_below|crypto_fav"
prod_name = "Crypto favourite band, No 70–80 · from Oct 18"
prod = {crypto_pair: dict(name=prod_name, group="Crypto · Econ · S&P", live=dict(n=35, roi=-0.034))}
rows = [row("crypto_fav_band_below", "crypto_fav", 40, 0.11, prod=True, label="Crypto favourite band, below"),
        row("crypto_fav_band_60", "crypto_fav", 12, 0.05, label="Crypto fav band 60"),
        row("sr_a6", "soccer_o25", 12, 0.2, label="EPL O−D− v an O+ opponent · under 2.5"),
        row("old_rule", "soccer_o25", 30, 0.9, v="retired")]
es = B._index_entries(rows, prod)
dm = {e["key"]: e for e in es["Daily Markets"]}
check("a Production lane prints the Production page's name, on its live record", (dm[crypto_pair]["name"], dm[crypto_pair]["n"], dm[crypto_pair]["live"]),
      (prod_name, 35, True))
check("a Sandbox daily-market lane prints lane_names.display", dm["crypto_fav_band_60|crypto_fav"]["name"], LN.display("crypto_fav_band_60"))
soc = {e["key"]: e for e in es["Soccer"]}
check("a soccer rule prints rule_names' plain, dated name (no O+/D− codes)", soc["sr_a6|soccer_o25"]["name"],
      PO.dated_name(dict(name="x", key="sr_a6|soccer_o25")))
check("  ... which is rule_names' own words", soc["sr_a6|soccer_o25"]["name"].startswith(RN.plain_for("sr_a6")), True)
check("a retired Sandbox lane is not listed", "old_rule|soccer_o25" in soc, False)
combo = {e["key"]: e for e in es.get("Combo", [])}
if crypto_pair in combo:
    check("the Combo crypto line is the same lane under the same name", combo[crypto_pair]["name"], prod_name)
check("no Combo line keeps the third name 'Crypto No single' while that lane is in Production", any(e["name"] == "Crypto No single" for e in es.get("Combo", [])), False)

print("\nSafe Stakes: one name on Production and Soccer")
import safe_stakes_build as SSB
ss = RN.fixed_name("safe_stakes_multis")
check("the map names it", ss, "Safe Stakes · multis · from Nov 2")
check("the Soccer row prints the map's name", SSB.LABEL, ss)
appr = PO.approved_html([dict(key="safe_stakes_multis", name="Safe Stakes multis · Nov 2 rules", venue="v")])
check("Production's 'Approved, going live' row prints the map's name, not the registry's free text",
      (H.unescape(re.search(r'class="ln">(.*?)</span>', appr).group(1)), "Nov 2 rules" in appr), (ss, False))
check("a running or retired Safe Stakes lane is named the same way", (PO.dated_name(dict(name="x", key="safe_stakes_multis")), PO.retired_name(dict(name="x", key="safe_stakes_multis"))), (ss, ss))
for f in ("production.html", "soccer.html"):
    pth = os.path.join(ROOT, "public_site", f)
    if os.path.exists(pth):
        pg = H.unescape(open(pth, encoding="utf-8").read())
        names = re.findall(r'class="(?:ln|sp-name)"[^>]*>(Safe Stakes[^<]*)<', pg)
        check(f"{f}: every Safe Stakes lane name is the map's name", [m.strip() for m in names if m.strip() != ss], [])

print("\nNBA: the Club 90 rules, never the retired win margin lanes")
nba = es.get("NBA", [])
check("no win margin lane in the NBA row", [e["name"] for e in nba if "win margin" in e["name"].lower() or e["key"].startswith("nba_winmargin")], [])
check("no chaos-ledger NBA lane at all (moneyline dog, team total cheap)", [e["key"] for e in nba if e["key"].startswith(("nba_ml_", "nba_tt_cheap", "nba_winmargin"))], [])

print("\nbest is never a loser")
only_neg = [dict(key="a", name="A", n=35, roi=-0.034, prod=True, live=True), dict(key="b", name="B", n=3, roi=0.5, prod=False, live=False)]
best, worst = B.best_worst(only_neg)
check("one readable lane, negative: no best, it is the worst", (best, worst and worst["key"]), (None, "a"))
best, worst = B.best_worst([dict(key="a", name="A", n=12, roi=0.1), dict(key="b", name="B", n=12, roi=-0.2)])
check("a positive and a negative: best +, worst −", (best["key"], worst["key"]), ("a", "b"))
best, worst = B.best_worst([dict(key="a", name="A", n=12, roi=0.1)])
check("one readable positive lane: it is the best, worst is empty", (best["key"], worst), ("a", None))

print("\nthe built page")
path = os.path.join(ROOT, "public_site", "sandbox.html")
if os.path.exists(path):
    page = open(path, encoding="utf-8").read()
    idx = page[page.find('<section id="index">'):]
    idx = idx[:idx.find("</section>")]
    text = lambda h: H.unescape(re.sub(r"<[^>]+>", "", h)).strip()   # noqa: E731
    trs = [[text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr)] for tr in re.findall(r"<tr>(.*?)</tr>", idx)]
    trs = [t for t in trs if t]
    named = [c for t in trs for c in t[3:5] if c != "—"]
    check("no code-style label name (O−D−) in best or worst", [c for c in named if re.search(r"\bO[+−-]D[+−-]", c)], [])
    check("no retired lane (win margin) in best or worst", [c for c in named if "win margin" in c.lower()], [])
    import sandbox_track as _T
    # Crypto No 70-80 went back to the Sandbox on 2026-12-03: its Combo paper line is then the lane's only name, so the check holds only while it is in Production.
    check("no third name for a Production lane ('Crypto No single', 'favourite band, below')",
          [c for c in named if ("No single" in c or "band, below" in c) and crypto_pair in _T.PAIR_OVERRIDES], [])
    check("no negative best", [t[0] for t in trs if re.search(r"−\d+(\.\d+)?%", t[3])], [])
    # every name that names a registered daily-market lane is that lane's display name exactly
    words = {v[0]: LN.display(k) for k, v in LN.LANES.items()}
    bad = []
    for c in named:
        nm = re.sub(r" [+−]\d+(\.\d+)?% .*$", "", c)
        for w, disp in words.items():
            if nm.startswith(w) and not any(nm == LN.display(k) for k, v in LN.LANES.items() if v[0] == w):
                bad.append(nm)
    check("a registered daily-market lane prints its lane_names display name", bad, [])
    print("\neach row's lane count is its page's own count")
    counts = {t[0]: int(t[1]) for t in trs}
    pub = lambda f: open(os.path.join(ROOT, "public_site", f), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, "public_site", f)) else None   # noqa: E731
    import page_lanes
    tile = lambda pg, lab: int(re.search(rf'<b>(\d+)</b><span>{lab}', pg).group(1))   # noqa: E731
    for sec, f in (("Soccer", "soccer.html"), ("Daily Markets", "daily_markets.html")):
        pg = pub(f)
        if pg and sec in counts:
            check(f"{sec}: the index counts the lanes the page lists ({len(page_lanes.running(pg))})", counts[sec], len(page_lanes.running(pg)))
    pg = pub("nba.html")
    if pg and "NBA" in counts:
        check("NBA: the index counts the page's 'rules running' tile", counts["NBA"], tile(pg, "rules running"))
    pg = pub("trading.html")
    if pg and "Trading" in counts:
        check("Trading: the index counts the page's running + scheduled tiles", counts["Trading"], tile(pg, "rules running") + tile(pg, "scheduled"))
    pg = pub("combo.html")
    if pg and "Combo" in counts:
        check("Combo: the index counts the page's lines", counts["Combo"], len(re.findall(r'<details class="sp-rule[^"]*"', pg[:page_lanes.retired_at(pg)])) or counts["Combo"])
else:
    print("  (built page not present: the page checks run after the build)")

print(f"\n{'ALL PASS' if not FAILS else str(len(FAILS)) + ' FAILED'}")
sys.exit(1 if FAILS else 0)
