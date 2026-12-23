"""read_coverage.gnd in plain Python."""
import os
import re
import sys

from trail import WRITERS, calls, clip, events, is_generated, root, session_additions, written_text


def bare(row):
    return re.sub(r"^\s*(?:[^\s:]+[:-])?\d+(?:[\t→:|-]|\s*→)", "", row).strip()


def coverage(rows, seen):
    out, last = [], False
    for r in rows:
        t = r.strip()
        if len(t) >= 4:
            last = t in seen
        out.append(last)
    return out


def gaps(marks):
    out = []
    for i, m in enumerate(marks):
        if not m:
            if out and out[-1][1] == i:
                out[-1][1] = i + 1
            else:
                out.append([i + 1, i + 1])
    return out


def main():
    cwd = root()
    changed = sys.argv[1:] or [os.path.join(cwd, p) for p in session_additions("HEAD", cwd) if not is_generated(p)]
    if not changed:
        sys.exit("no files given and nothing has changed since HEAD")
    seen = set()
    for c in calls(events()):
        for r in (written_text(c) if c["name"] in WRITERS else c["text"]).splitlines():
            seen.add(r.strip())
            seen.add(bare(r))
        if c["name"] == "Bash":
            seen.update(r.strip() for r in written_text(c).splitlines())
    for path in changed:
        try:
            with open(path, encoding="utf-8") as f:
                rows = f.read().splitlines()
        except (OSError, UnicodeDecodeError) as e:
            print(f"{path}: {e}")
            continue
        marks = coverage(rows, seen)
        n = sum(marks)
        print(f"{round(100 * n / len(rows)) if rows else 100}% seen  {n}/{len(rows)} lines  {path}")
        for a, b in gaps(marks):
            print(f"    never seen: {a}-{b}  {clip(' '.join(rows[a - 1:b]), 70)}")


main()
