# From superpowers review-package: everything a reviewer needs in one file.
import os
import subprocess
import sys

if len(sys.argv) != 4:
    sys.exit("usage: review-package BASE HEAD OUTFILE")
base, head, out = sys.argv[1:]
span = f"{base}..{head}"


def git(*words):
    return subprocess.run(["git", *words], capture_output=True, text=True, check=True).stdout


for name in (base, head):
    git("rev-parse", "--verify", "--quiet", name + "^{commit}")
git("merge-base", "--is-ancestor", base, head)
commits = int(git("rev-list", "--count", span))
if commits == 0:
    sys.exit(f"empty commit range: {span}")

body = f"# Review package: {span}\n\n## Commits\n{git('log', '--format=medium', span).strip()}\n\n## Files changed\n{git('diff', '--stat', span)}\n## Diff\n{git('diff', '-U10', span)}"
with open(out, "w", encoding="utf-8") as f:
    f.write(body)
print(f"wrote {out}: {commits} commit(s), {os.path.getsize(out)} bytes")
