"""ground fmt: indentation and blank lines. It never changes what a program means, and checks that itself."""
import sys

from .syntax import CONTINUES, soften, Problem, tokenize


def meaning(src):
    def plain(toks):
        return [(k, [p if isinstance(p, str) else plain(p) for p in v] if k == "str" else v) for k, v, _ in toks]
    return plain(tokenize(src))


def tidy(src):
    inside = set()
    by_line = {}
    for tok in soften(tokenize(src, inside=inside)):
        if tok[0] not in ("nl", "eof"):
            by_line.setdefault(tok[2], []).append(tok)
    out, level, depth, previous = [], 0, 0, None
    for n, raw in enumerate(src.split("\n"), 1):
        toks = by_line.get(n, [])
        if n in inside:
            out.append(raw)
        else:
            body = raw.strip()
            first = toks[0] if toks else None
            word = first[1] if first and first[0] == "kw" else None
            closers = 0
            for t in toks:
                if t[0] != "op" or t[1] not in (")", "]", "}"):
                    break
                closers += 1
            if word in ("end", "elif", "else") and not depth:
                level = max(0, level - 1)
            continued = previous and previous[0] in ("op", "kw") and previous[1] in CONTINUES
            piped = first and first[:2] == ("op", "|>")
            extra = depth - closers if depth else int(bool(continued or piped))
            if body:
                out.append("  " * (level + max(0, extra)) + body)
            elif out and out[-1] != "":
                out.append("")
            if not depth and (word in ("fn", "if", "for", "while", "elif", "else")):
                level += 1
        for t in toks:
            if t[0] == "op":
                depth += (t[1] in ("(", "[", "{")) - (t[1] in (")", "]", "}"))
        if toks:
            previous = toks[-1]
    text = "\n".join(out).strip("\n") + "\n"
    if meaning(text) != meaning(src):
        raise Problem("fmt", "formatting would change this file, so it was left alone")
    return text


def fmt(paths, only_check):
    code = 0
    for path in paths:
        try:
            with open(path, encoding="utf-8", newline="") as f:
                src = f.read()
            new = tidy(src)
        except (OSError, Problem) as e:
            print(f"{path}: {e}", file=sys.stderr)
            code = 2
            continue
        if new != src:
            print(f"{path}: {'needs formatting' if only_check else 'formatted'}")
            code = max(code, int(only_check))
            if not only_check:
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(new)
    return code
