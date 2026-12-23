"""Every workflow that saves records checks out the latest main (2026-12-23).

A run that waits in a concurrency group otherwise checks out the commit that queued it, from before the
previous run's save, and its own save then conflicts in the ledgers it writes (Club 82 on 2026-12-19, Econ and
Finance on 2026-12-22). A workflow that diffs HEAD~1..HEAD to read its trigger commit must not do that on
main's tip any more: it reads github.sha."""
import glob
import re
import sys

bad = []
n = 0
for path in sorted(glob.glob(".github/workflows/*.yml")):
    lines = open(path).read().split("\n")
    code = [l for l in lines if not l.strip().startswith("#")]
    if not any("save_records" in l for l in code):
        continue
    n += 1
    name = path.split("/")[-1]
    idx = [i for i, l in enumerate(code) if "actions/checkout" in l]
    if len(idx) != 1:
        bad.append((name, f"{len(idx)} checkout steps"))
        continue
    i = idx[0]
    block = []
    for l in code[i + 1:i + 8]:
        if re.match(r"\s*- ", l):
            break
        block.append(l.strip())
    if "ref: main" not in block:
        bad.append((name, "checkout without ref: main"))
    if any("git diff --name-only HEAD~1 HEAD" in l for l in code):
        bad.append((name, "reads HEAD~1..HEAD, which is main's tip once ref: main is set"))
    if not any(re.match(r"\s*concurrency:", l) for l in code):
        bad.append((name, "saves records with no concurrency group"))

print(f"{n} workflows save records")
if n < 29:
    bad.append(("(all)", f"only {n} save_records workflows found"))
for b in bad:
    print("  FAIL", b)
print("ALL PASS" if not bad else f"{len(bad)} FAILED")
sys.exit(1 if bad else 0)
