"""What a program may do to the computer. Nothing is allowed until the person who starts it says so.

Writing files, running programs and calling Python need permission. Reading does not, unless
--allow-read narrows it. The built-in functions ask here at the moment they act, so no
way of writing a program gets around it; `needs` only predicts, to refuse before anything ran."""
from .basic import Lazy, Problem

os, shlex = Lazy("os"), Lazy("shlex")

KINDS = ("write", "run", "python", "net", "read")
SAFE = ("math",)  # Python modules that can only compute
ALLOWED = {}      # kind -> True for everything, or a list of folders, commands or modules


def reset():
    ALLOWED.clear()
    ALLOWED.update(write=[], run=[], python=[], net=[], read=True)


reset()


def allow(option):
    """Apply one --allow-... option. Returns False when it is not a well-formed one."""
    name, eq, value = option.partition("=")
    if name == "--allow-all" and not eq:
        ALLOWED.update(dict.fromkeys(KINDS, True))
        return True
    kind = name[len("--allow-"):]
    if kind not in KINDS:
        return False
    if not eq:
        ALLOWED[kind] = True
        return True
    entries = [v.strip() for v in value.split(",") if v.strip()]
    if not entries:  # --allow-write= with an empty shell variable must never mean "everywhere"
        return False
    if ALLOWED[kind] is not True or kind == "read":
        ALLOWED[kind] = (ALLOWED[kind] if ALLOWED[kind] is not True else []) + entries
    return True


def denied(kind, what, value, flag):
    return Problem("permission", f"{what} is not allowed", None,
                   f"if the user agrees, put {shlex.quote(f'--allow-{kind}={flag}')} before the file name: `ground run --allow-{kind}=... FILE`"
                   if value is not None else f"if the user agrees, name what is allowed with `--allow-{kind}=...` before the file name")


def place(path):
    """Where a file replaced under this name really ends up: links in the folder count, the file's own does not."""
    head, tail = os.path.split(path)
    if tail in ("", ".", ".."):
        return os.path.realpath(path)
    return os.path.join(os.path.realpath(head or "."), tail)


def within(real, roots):
    real = os.path.normcase(real)
    for r in roots:
        root = os.path.normcase(os.path.realpath(r))
        if real in (root, os.path.normcase(place(r))) or real.startswith(root.rstrip(os.sep) + os.sep):
            return True
    return False


def write_ok(path):
    return ALLOWED["write"] is True or within(place(path), ALLOWED["write"])


def read_ok(path):
    return ALLOWED["read"] is True or within(os.path.realpath(path), ALLOWED["read"])


def run_ok(cmd, whole=True):
    """`git` allows every git command, `git status` only commands that begin with those words.
    With whole=False only the first words are known, and the answer is whether it could be allowed."""
    if ALLOWED["run"] is True:
        return True
    for entry in ALLOWED["run"]:
        words = entry.split()
        n = len(words) if whole else min(len(words), len(cmd))
        if cmd[:n] == words[:n]:
            return True
    return False


def module_ok(name):
    return ALLOWED["python"] is True or any(name == m or name.startswith(m + ".") for m in (*SAFE, *ALLOWED["python"]))


def host_of(url):
    """`example.com`, with the port when the address names one; None when it is not a web address."""
    from urllib.parse import urlsplit
    try:
        parts = urlsplit(url)
        # `http://a.com\\@b.com` and the like: programs disagree about which host that is
        if parts.scheme not in ("http", "https") or not parts.hostname or "@" in parts.netloc or any(c in "\\\"<>" or c <= " " for c in url):
            return None
        return parts.hostname + (f":{parts.port}" if parts.port else "")
    except ValueError:
        return None


def host_ok(host):
    """`example.com` allows that host on any port, `example.com:8080` one port, `*.example.com` all below it."""
    if ALLOWED["net"] is True:
        return True
    name = host.rsplit(":", 1)[0] if host.rsplit(":", 1)[-1].isdigit() else host
    return any(e.lower() in (host, name) or e.startswith("*.") and name.endswith(e[1:].lower()) for e in ALLOWED["net"])


def ask_net(url):
    host = host_of(url)
    if not host:
        raise Problem("type", f"fetch: `{url[:80]}` is not a web address", None, "write the whole address: `https://example.com/data.json`")
    if not host_ok(host):
        raise denied("net", f"fetching from `{host}`", host, host)


def ask_write(path):
    if not write_ok(path):
        raise denied("write", f"writing `{path}`", path, path)


def ask_read(path):
    if not read_ok(path):
        raise denied("read", f"reading `{path}`", path, path)


def ask_run(cmd):
    if not run_ok(cmd):
        raise denied("run", f"running `{' '.join(cmd)[:80]}`", cmd, cmd[0])


def ask_python(name):
    if not module_ok(name):
        raise denied("python", f"calling Python's `{name}`", name, name)


# ---------------------------------------------------------------- what a program would do

READS = ("read", "read_json", "read_csv", "read_jsonl", "files", "exists", "is_file", "mtime", "size")


def needs(unit):
    """Every effect the program can reach, as (kind, value or None when only known while running, unit, line)."""
    from . import builtin as B
    from .check import Function, function, target
    found, seen, todo = [], set(), []

    def value(name, args):
        if not args:
            return None
        a = args[0]
        if name in ("run", "run_status"):
            words = []
            while a[0] == "bin" and a[2] == "+":  # ["git"] + rest: the beginning is known
                a = a[3]
            for x in a[2] if a[0] == "list" else ():
                if x[0] != "lit" or not isinstance(x[2], str):
                    break
                words.append(x[2])
            return words or None
        if name == "fetch":
            start = a[2] if a[0] == "lit" else a[2][0] + ("" if "/" in a[2][0][8:] else "\0") if a[0] == "text" and a[2] and isinstance(a[2][0], str) else ""
            return host_of(start) if isinstance(start, str) and "\0" not in start else None
        return a[2] if a[0] == "lit" and isinstance(a[2], str) else None

    def use(name, args, u, line):
        f = function(name, u)
        if isinstance(f, Function):
            if id(f) not in seen:
                seen.add(id(f))
                todo.append((f.body, f.unit))
                todo.append(([d for _, _, d in f.specs if d], f.unit))
        elif name in B.EFFECT:
            kind = "read" if name in READS else "run" if name == "run_status" else "net" if name == "fetch" else name if name in ("write", "run", "python", "env") else None
            if kind:
                found.append((kind, value(name, args), u, line))

    def walk(e, u):
        if isinstance(e, tuple) and e:
            if e[0] == "lit":
                return
            if e[0] == "guess":
                found.append(("guess", e[2][2] if e[2][0] == "lit" and isinstance(e[2][2], str) else str(e[2][2]) if e[2][0] == "lit" else None, u, e[1]))
            if e[0] == "call":
                name, args = target(e, u)
                if name:
                    use(name, args, u, e[1])
                    for a in args:
                        walk(a, u)
                    return
            elif e[0] == "name" and len(e) == 3:
                use(e[2], (), u, e[1])
        if isinstance(e, (tuple, list)):
            for x in e:
                walk(x, u)

    def top(u, done):
        if id(u) not in done:
            done.add(id(u))
            for lib in u.libs:
                top(lib, done)
            todo.append(([s for s in u.body if s[0] not in ("fn", "use")], u))
    top(unit, set())
    while todo:
        walk(*todo.pop(0))
    return found


def refused(unit, found=None):
    """Problems for what is certainly not allowed, so that a program does not stop halfway."""
    out = []
    for kind, value, u, line in (needs(unit) if found is None else found):
        if kind in ("env", "guess"):
            continue
        if value is None:
            bad = not ALLOWED[kind]
            if bad:
                p = denied(kind, {"write": "writing a file", "run": "running a program", "python": "calling Python", "net": "using the network"}[kind], None, None)
        else:
            bad = not {"write": write_ok, "read": read_ok, "python": module_ok, "net": host_ok, "run": lambda c: run_ok(c, False)}[kind](value)
            if bad:
                try:
                    if kind == "net":
                        raise denied("net", f"fetching from `{value}`", value, value)
                    {"write": ask_write, "read": ask_read, "python": ask_python, "run": ask_run}[kind](value)
                    p = denied(kind, f"running `{' '.join(value)}`", value, value[0])
                except Problem as e:
                    p = e
        if bad:
            p.file, p.line = u, line
            out.append(p)
    return out


def summary(found):
    """(kind, what, lines) for people, and the options that would allow it."""
    rows, flags = {}, {}
    for kind, value, u, line in found:
        shown = "decided while running" if value is None else " ".join(value) if kind == "run" else value
        rows.setdefault((kind, shown), []).append(f"{os.path.basename(u.path)}:{line}")
        if kind in ("write", "run", "python", "net") and not (kind == "python" and value and value.split(".")[0] in SAFE):
            flags.setdefault(kind, [])
            one = {"write": "FOLDER", "run": "PROGRAM", "python": "MODULE", "net": "HOST"}[kind] if value is None else value[0] if kind == "run" else value
            if one not in flags[kind]:
                flags[kind].append(one)
    order = ("write", "run", "python", "net", "read", "env", "guess")
    return sorted(((k, w, at) for (k, w), at in rows.items()), key=lambda r: order.index(r[0])), [f"--allow-{k}={','.join(v)}" for k, v in sorted(flags.items(), key=lambda f: order.index(f[0]))]
