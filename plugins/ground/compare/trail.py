"""trail.gnd in plain Python: only what the four compared tools use."""
import glob
import json
import os
import re
import subprocess
import sys

WRITERS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def block_text(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(t for t in (str(b.get("text") or "") for b in content if isinstance(b, dict)) if t)


def is_human(row):
    if row.get("isMeta"):
        return False
    if "origin" in row:
        return (row["origin"] or {}).get("kind") == "human"
    said = block_text((row.get("message") or {}).get("content", ""))
    return not re.search(r"^(\[Request interrupted|<command-|<local-command|<task-notification)", said)


def row_events(row):
    out, at, type_ = [], row.get("timestamp", ""), row.get("type")
    if row.get("isSidechain"):
        return out
    if type_ == "attachment":
        att = row.get("attachment") or {}
        if att.get("type") == "queued_command" and (att.get("origin") or {}).get("kind") == "human":
            out.append({"what": "user", "text": block_text(att.get("prompt", "")), "at": at})
        elif isinstance(row.get("rendered"), list):
            out += [{"what": "context", "text": block_text(r.get("content", "")), "at": at} for r in row["rendered"]]
        return out
    if type_ not in ("user", "assistant"):
        return out
    content = (row.get("message") or {}).get("content", "")
    for b in [{"type": "text", "text": content}] if isinstance(content, str) else content:
        sort = b.get("type")
        if sort == "tool_use":
            out.append({"what": "call", "id": b["id"], "name": b["name"], "input": b["input"], "at": at})
        elif sort == "tool_result":
            out.append({"what": "result", "id": b["tool_use_id"], "text": block_text(b.get("content", "")), "error": bool(b.get("is_error")), "at": at})
        elif sort == "text":
            what = "say" if type_ == "assistant" else "user" if is_human(row) else "context"
            out.append({"what": what, "text": b["text"], "at": at})
    return out


def config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")


def session_id():
    return os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("GROUND_SESSION") or "none"


def state_dir(name):
    return os.path.join(config_dir(), "ground-state", re.sub(r"[^A-Za-z0-9_-]", "_", name))


def trail_path():
    if os.environ.get("GROUND_TRAIL"):
        return os.environ["GROUND_TRAIL"]
    found = glob.glob(os.path.join(config_dir(), "projects/*", session_id() + ".jsonl"))
    if not found:
        sys.exit("ground: no transcript found for this session. Set GROUND_TRAIL to a transcript .jsonl file.")
    project = re.sub(r"[^A-Za-z0-9]", "-", root())
    here = [f for f in found if os.path.basename(os.path.dirname(f)) == project]
    return max(here or found, key=os.path.getmtime)


def events():
    out = []
    with open(trail_path(), encoding="utf-8") as f:
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                out += row_events(row)
    return out


def calls(evs):
    out, by_id = [], {}
    for n, e in enumerate(evs):
        if e["what"] == "call":
            c = by_id[e["id"]] = {"n": n, "id": e["id"], "name": e["name"], "input": e["input"], "text": "", "error": False, "at": e["at"], "done": "", "finished": False}
            out.append(c)
        elif e["what"] == "result" and e["id"] in by_id:
            by_id[e["id"]].update(text=e["text"], error=e["error"], done=e["at"], finished=True)
    return out


def ask_git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def root():
    r = ask_git("rev-parse", "--show-toplevel")
    return r.stdout.strip() if r.returncode == 0 else os.getcwd()


def git(args, cwd):
    r = ask_git("-c", "core.quotepath=off", *args, cwd=cwd)
    if r.returncode:
        sys.exit(f"git {args[0]}: {r.stderr.strip()}")
    return r.stdout


def has_head(cwd):
    return ask_git("rev-parse", "--verify", "-q", "HEAD", cwd=cwd).returncode == 0


def added_lines(diff):
    out, file, at, in_hunk = {}, "", 0, 0
    for row in diff.split("\n"):
        if in_hunk > 0 and row.startswith("+"):
            out[file].append((at, row[1:]))
            at += 1
            in_hunk -= 1
        elif row.startswith("+++ "):
            name = row[4:].strip()
            file = "" if name == "/dev/null" else re.sub(r"^b/", "", re.sub(r'^"(.*)"$', r"\1", name))
            in_hunk = 0
        elif row.startswith("@@ "):
            start, count = re.search(r"\+(\d+)(?:,(\d+))?", row).groups()
            at, in_hunk = int(start), int(count or 1) if file else 0
            if in_hunk:
                out.setdefault(file, [])
    return out


def session_additions(base, cwd):
    out = added_lines(git(["diff", "-U0", "--no-color", "--no-ext-diff", "--no-prefix", "--dst-prefix=b/", base], cwd)) if has_head(cwd) else {}
    for path in filter(None, git(["ls-files", "--others", "--exclude-standard", "-z"], cwd).split("\0")):
        full = os.path.join(cwd, path)
        if os.path.isfile(full) and os.path.getsize(full) < 1000000:
            with open(full, encoding="utf-8", errors="replace") as f:
                body = f.read()
            if "\0" not in body:
                out[path] = list(enumerate(body.splitlines(), 1))
    return out


def is_test(path):
    return re.search(r"(^|/)(tests?|__tests__|spec|specs|testdata|fixtures|e2e)/|(^|/)(test_[^/]*|conftest)\.py$|[._-](test|spec)s?\.[A-Za-z]+$|Tests?\.(java|kt|cs|swift)$", path)


def is_generated(path):
    return re.search(r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|Cargo\.lock|go\.sum|Gemfile\.lock|composer\.lock)$|\.min\.(js|css)$|(^|/)(node_modules|dist|vendor|__pycache__)/|\.(svg|map|snap)$", path)


def clip(s, n):
    flat = re.sub(r"\s+", " ", s).strip()
    return flat if len(flat) <= n else flat[:n - 1] + "…"


def command_of(call):
    return str(call["input"].get("command") or "") if call["name"] == "Bash" else ""


def written_text(call):
    i = call["input"]
    if call["name"] == "Bash":
        cmd = command_of(call)
        bare = re.sub(r"\d?>&\d|&?\d?>+\s*/dev/null", "", cmd)
        return cmd if re.search(r">|\btee\b|\bsed\s+(-\S+\s+)*-i|\bpatch\b|write", bare) else ""
    if call["name"] in WRITERS:
        parts = [i.get("content"), i.get("new_string"), i.get("new_source"), *(e.get("new_string") for e in i.get("edits") or [])]
        return "\n".join(str(p) for p in parts if p)
    return ""
