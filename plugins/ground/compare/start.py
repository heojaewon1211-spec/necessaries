"""start.gnd in plain Python."""
import json
import os
import re
import sys
import time

from trail import ask_git, is_generated, root, session_additions, session_id, state_dir


def is_secret(path):
    return re.search(r"(^|/)(\.env[^/]*|id_[a-z0-9]+|[^/]*\.(pem|key|p12|pfx|keystore)|[^/]*(credential|secret)[^/]*)$", path)


def main():
    try:
        hook = json.load(sys.stdin)
    except ValueError:
        hook = {}
    where = os.path.join(state_dir(hook.get("session_id") or session_id()), "start.json")
    if os.path.exists(where) or ask_git("rev-parse", "--git-dir").returncode:
        return
    cwd, kept = root(), {}
    for file, rows in session_additions("HEAD", cwd).items():
        if len(kept) < 300 and not is_generated(file):
            kept[file] = [] if is_secret(file) else [t for _, t in rows][:5000]
    os.makedirs(os.path.dirname(where), exist_ok=True)
    with open(where, "w", encoding="utf-8") as f:
        json.dump({"root": cwd, "at": int(time.time()), "files": kept}, f, ensure_ascii=False)


main()
