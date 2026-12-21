#!/usr/bin/env python3
"""Browser check (2026-11-29): the ranked Soccer tables keep the Rule column readable at 800px and 1366px (it was crushed to ~130px at desktop widths).

At 1366 the rows are one line of columns and the Rule cell is at least 240px; at 800 a row stacks into a card and the Rule cell takes the card's width. A
Production row stays short, and the 360px phone card layout is the existing one."""
import sys
from pathlib import Path
from urllib.parse import urlparse

import soccer_build
from require_browser import require_browser

ROOT = str(Path(__file__).resolve().parent)
FAILS = []


def ok(cond, msg):
    print(f"  {'ok  ' if cond else 'FAIL'} {msg}")
    if not cond:
        FAILS.append(msg)


page_html = soccer_build.build()
playwright = require_browser("test_soccer_index_layout.py")
if playwright is not None:
    with playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)

        def serve(route):
            name = Path(urlparse(route.request.url).path).name
            if name.endswith(".html"):
                route.fulfill(body=page_html, content_type="text/html")
            else:
                route.fulfill(path=str(Path(ROOT) / "public_site" / name))

        for width in (800, 1366):
            pg = browser.new_page(viewport={"width": width, "height": 900})
            pg.route("http://fixture.local/**", serve)
            pg.goto("http://fixture.local/soccer.html", wait_until="load")
            got = pg.evaluate("""() => {
                const out = {};
                for (const id of ['production', 'sandbox', 'club82']) {
                    const rows = [...document.querySelectorAll('#' + id + ' details.sp-rule > summary')];
                    const w = rows.map(r => r.querySelector('.sp-c-name').getBoundingClientRect().width);
                    const h = rows.map(r => r.getBoundingClientRect().height);
                    out[id] = { n: rows.length, minRule: Math.min(...w), maxHeight: Math.max(...h) };
                }
                out.overflow = document.documentElement.scrollWidth > innerWidth;
                return out;
            }""")
            ok(got["club82"]["n"] == 0, f"{width}px no Club 82 table while no Club 82 lane runs (Team 2+ retired 2026-12-10)")
            for ident in ("production", "sandbox"):
                g = got[ident]
                ok(g["n"] > 0 and g["minRule"] >= 240, f"{width}px {ident}: every Rule cell is at least 240px wide (narrowest {g['minRule']:.0f}px over {g['n']} rows)")
                ok(g["maxHeight"] <= 260, f"{width}px {ident}: no row is taller than 260px (tallest {g['maxHeight']:.0f}px)")
            ok(not got["overflow"], f"{width}px the page does not scroll sideways")
            pg.close()
        browser.close()

if FAILS:
    print(f"\nFAILED {len(FAILS)}")
    sys.exit(1)
print("\nPASSED")
