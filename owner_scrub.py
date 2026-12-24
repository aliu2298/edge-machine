"""The public pages never name the owner (2026-12-01).

Reasons and notes in the data say who decided ("Retired 2026-10-24 by Olu: ..."). Those stay in the source
and the record; the page shows the decision without the name. `scrub(html)` rewrites a built page and
`scrub_site(dir)` does every page in a folder; sandbox_build.main calls it last, so no builder has to remember.
sandbox_audit.check_copy fails on any tracked page that still carries the name, and test_owner_scrub.py
fails if a page the tests build does.
"""
import glob
import os
import re

NAME = r"(?:Olu|Aliu|Oluwarotimi)"
GUARD_RE = re.compile(rf"\b{NAME}\b", re.I)

STAKE_RE = re.compile(r"flat \$\d[\d,]* stake|\$\d[\d,]* flat\b")                          # 2026-12-23: public pages carry percentages, not a dollar stake

_RULES = [
    (STAKE_RE, "flat stake"),                                              # a frozen registered note keeps its text; the page drops the amount
    (re.compile(rf" by {NAME}\b"), ""),                                  # "Retired 2026-10-24 by Olu: x" -> "Retired 2026-10-24: x"
    (re.compile(rf"\s*\({NAME}\)"), ""),                                 # "from 2026-11-06 (Olu), as" -> "from 2026-11-06, as"
    (re.compile(rf"\({NAME}[:,]\s*"), "("),                              # "(Olu: close down Culture)" -> "(close down Culture)"
    (re.compile(rf"\b{NAME}(?:'s|&#x27;s|&#39;s|’s)"), "the owner’s"),    # possessive
    (re.compile(rf"\b{NAME}\b"), "the owner"),                           # anything left
]


def scrub(text):
    for rx, to in _RULES:
        text = rx.sub(to, text)
    return text


def scrub_site(folder):
    """Rewrite every .html page under `folder` that names the owner. -> number of pages changed."""
    n = 0
    for path in glob.glob(os.path.join(folder, "**", "*.html"), recursive=True):
        try:
            with open(path, errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if not (GUARD_RE.search(text) or STAKE_RE.search(text)):
            continue
        with open(path, "w") as f:
            f.write(scrub(text))
        n += 1
    return n
