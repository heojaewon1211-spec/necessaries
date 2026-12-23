"""literal_origin.gnd in plain Python."""
import json
import re
import sys

from trail import ask_git, clip, command_of, events, has_head, is_generated, is_test, root, session_additions, written_text

ORDINARY = set("100 128 200 201 204 255 256 300 301 302 304 360 365 400 401 403 404 409 422 429 500 502 503 504 512 1000 1024 2048 4096 10000 100000 1000000 0.5 1.0 0.0 2.0 0.1 127.0.0.1 0.0.0.0 HEAD TODO README UTF_8 utf-8".split())
SHAPES = [(what, re.compile(rx)) for what, rx in (
    ("url", r"""https?://[^\s"'`<>)\]}\\]+"""),
    ("email", r"[\w.+-]+@[\w-]+\.[A-Za-z][\w.]+"),
    ("id", r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
    ("hash", r"\b(?=[0-9a-f]*[a-f])(?=[0-9a-f]*\d)[0-9a-f]{7,64}\b"),
    ("version", r"\bv?\d+\.\d+\.\d+(?:[-.][\w.]*\w)?\b"),
    ("model or image", r"(?<![\w.-])[a-z]{2,}[a-z0-9]*(?:[-/:][a-z0-9.]+)*[-:]\d[\w.]*(?:-[\w.]+)*\b"),
    ("setting name", r"""["'`]([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)["'`]|\benv\.([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)\b|^\s*(?:export |ENV |- )?([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)(?=[=:]\S)"""),
    ("number", r"(?<![\w.#-])\d[\d_]*\.\d+(?![\w.])|(?<![\w.#-])\d[\d_]{2,}(?![\w.])"),
)]


def values_in(s):
    out = []
    for what, rx in SHAPES:
        for m in rx.finditer(s):
            v = re.sub(r"[.,;:]+$", "", "".join(g or "" for g in m.groups()) or m[0])
            if v not in ORDINARY:
                out.append((v, what))
        s = rx.sub(" ", s)
    return out


def mentions(s, value):
    return value in s and re.search(r"(?<![\w])(?<!\d\.)" + re.escape(value) + r"(?!\w)(?!\.\d)", s)


def origin_of(value, evs, inputs):
    echo = ""
    for e in evs:
        if e["what"] == "call":
            if mentions(written_text(e), value):
                return ("echo", echo) if echo else ("none", "")
        elif e["what"] != "say" and mentions(e["text"], value):
            if e["what"] == "user":
                return "sourced", "the user's message"
            if e["what"] == "context":
                return "sourced", "session context"
            name, text = inputs.get(e["id"], ("a tool", ""))
            place = f"{name}: {clip(text, 70)}"
            if value not in text:
                return "sourced", place
            echo = place
    return ("echo", echo) if echo else ("generated", "")


def show(rows, limit=200):
    if rows:
        print("\n".join(rows[:limit]))
    if len(rows) > limit:
        print(f"... {len(rows) - limit} of {len(rows)} lines not shown")


def main():
    cwd, argv = root(), sys.argv[1:]
    base = argv[argv.index("--base") + 1] if "--base" in argv else "HEAD"
    evs = events()
    inputs = {e["id"]: (e["name"], command_of(e) if e["name"] == "Bash" else json.dumps(e["input"], ensure_ascii=False)) for e in evs if e["what"] == "call"}
    found = {}
    for file, rows in session_additions(base, cwd).items():
        if not is_generated(file) and ("--tests" in argv or not is_test(file)):
            for line, text in rows:
                for v, what in values_in(text):
                    found.setdefault(v, (what, []))[1].append(f"{file}:{line}")
    groups = {"none": [], "echo": [], "sourced": [], "generated": [], "repo": []}
    committed = has_head(cwd)
    for value, (what, places) in found.items():
        row = f"  {clip(value, 80)}  ({what})  {', '.join(places[:3])}" + (f" and {len(places) - 3} more" if len(places) > 3 else "")
        if committed and ask_git("grep", "-qwF", "-e", value, base, cwd=cwd).returncode == 0:
            groups["repo"].append(row)
        else:
            verdict, place = origin_of(value, evs, inputs)
            groups[verdict].append(f"{row}  <- {place}" if place else row)
    n = {k: len(v) for k, v in groups.items()}
    print(f"{len(found)} concrete value(s) added since {base}: {n['sourced']} sourced, {n['repo']} already in the repo, {n['none']} with NO origin, {n['echo']} only echoed, {n['generated']} from commands or outside the session (listed with --all)")
    if groups["none"]:
        print("\nNO ORIGIN - typed by Claude before anything in this session showed it:")
        show(groups["none"], 60)
    if groups["echo"]:
        print("\nONLY ECHOED - seen only in output of a command that itself contained the value:")
        show(groups["echo"], 30)
    if "--all" in argv:
        print("\nSOURCED:")
        show(groups["sourced"])
        print("\nFROM COMMANDS OR OUTSIDE THE SESSION (never typed by Claude):")
        show(groups["generated"])


main()
