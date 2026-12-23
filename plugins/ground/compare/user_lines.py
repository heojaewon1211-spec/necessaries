"""user_lines.gnd in plain Python."""
import json
import os
import sys
from collections import Counter

from trail import session_additions, session_id, state_dir


def missing(had, rows):
    left, out = Counter(r.strip() for r in rows), []
    for h in had:
        t = h.strip()
        if len(t) >= 3:
            if left[t] > 0:
                left[t] -= 1
            else:
                out.append(h)
    return out


def main():
    try:
        with open(os.path.join(state_dir(session_id()), "start.json"), encoding="utf-8") as f:
            snap = json.load(f)
    except (OSError, ValueError):
        print("no snapshot from the start of this session (the plugin was not active then), so this cannot be answered")
        sys.exit(1)
    now_there = {text.strip(): file for file, rows in session_additions("HEAD", snap["root"]).items() for _, text in rows}
    lost = 0
    for file, had in snap["files"].items():
        full = os.path.join(snap["root"], file)
        try:
            with open(full, encoding="utf-8") as f:
                rows = f.read().splitlines()
        except (OSError, UnicodeDecodeError):
            rows = []
        gone = missing(had, rows)
        if gone:
            lost += 1
            print(f"{file}: {len(gone)} of {len(had)} uncommitted line(s) from before the session are gone" + ("" if os.path.exists(full) else " (the file was deleted)"))
            for g in gone[:60]:
                print(f"    - {g}" + (f"   (now in {now_there[g.strip()]})" if g.strip() in now_there else ""))
            if len(gone) > 60:
                print(f"... {len(gone) - 60} of {len(gone)} lines not shown")
    print(f"{len(snap['files'])} file(s) had uncommitted work at the start; {lost} lost lines")


main()
