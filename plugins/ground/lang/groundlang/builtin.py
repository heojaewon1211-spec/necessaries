"""Ground's built-in functions. PURE ones may be used anywhere; EFFECT ones only in `effect` functions."""
import math  # noqa: F401  allowed without permission, so it must be the real one
import os
import posixpath
import sys
import time

from . import permit
from .syntax import Lazy, Problem

fnmatch, hashlib, json, re = map(Lazy, ("fnmatch", "hashlib", "json", "re"))
PATTERNS = {}


class Failure(Problem):
    """An expected failure (missing key, missing file...). `??` and `try` handle these, and only these."""

    def __init__(self, message, fix=None):
        super().__init__("failure", message, None, fix)


def bug(message, fix=None):
    return Problem("type", message, None, fix)


def kind(v):
    if v is None:
        return "none"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    return {str: "text", list: "list", dict: "map"}.get(type(v), "function")


def text(v):
    if isinstance(v, str):
        return v
    if v is None or isinstance(v, bool):
        return {None: "none", True: "true", False: "false"}[v]
    if isinstance(v, (int, float)):
        return str(v)
    if callable(v):
        return "<function>"
    try:
        return json.dumps(v, ensure_ascii=False, default=lambda x: "<function>")
    except (ValueError, RecursionError):
        return f"<a {kind(v)} that contains itself>"


def rx(pattern):
    known = PATTERNS.get(pattern)
    if known:
        return known
    if len(PATTERNS) > 500:
        PATTERNS.clear()
    try:
        PATTERNS[pattern] = re.compile(pattern)
        return PATTERNS[pattern]
    except re.error as e:
        raise bug(f"bad regular expression {pattern!r}: {e}", "write patterns as raw strings: '...'") from None


KIND_OF = {"t": (str,), "n": (int, float), "l": (list,), "m": (dict,), "s": (str, list), "c": (str, list, dict)}
KIND_WORD = {"t": "text", "n": "number", "l": "list", "m": "map", "f": "function", "s": "text or list", "c": "text, list or map"}


def wants(name, spec, args):
    """spec has one letter per argument; `a` accepts anything."""
    for i, (s, v) in enumerate(zip(spec, args), 1):
        if s != "a" and (kind(v) != "function" if s == "f" else v.__class__ not in KIND_OF[s]):
            raise bug(f"{name}: argument {i} must be {KIND_WORD[s]}, got {kind(v)}")


PURE, EFFECT = {}, {}


def define(table, spec, optional=0, name=None):
    def wrap(f):
        n = name or f.__name__.rstrip("_")

        # One- and two-argument built-ins get their own wrapper: they are the hot path.
        ok = [KIND_OF.get(c) for c in spec]
        if len(spec) == 1 and not optional and ok[0]:
            one = ok[0]

            def g(a):
                if a.__class__ not in one:
                    wants(n, spec, (a,))
                return f(a)
        elif len(spec) == 2 and not optional and ok[0] and ok[1]:
            one, two = ok

            def g(a, b):
                if a.__class__ not in one or b.__class__ not in two:
                    wants(n, spec, (a, b))
                return f(a, b)
        else:
            def g(*args):
                wants(n, spec, args)
                return f(*args)

        g.arity = (len(spec) - optional, len(spec))
        g.bname, g.spec = n, spec
        table[n] = g
        return f

    return wrap


def pure(spec, optional=0, name=None):
    return define(PURE, spec, optional, name)


def effect(spec, optional=0, name=None):
    return define(EFFECT, spec, optional, name)


def truth(v, who):
    if not isinstance(v, bool):
        raise bug(f"{who}: the function must return true or false, got {kind(v)}")
    return v


pure("c", name="len")(len)
pure("a", name="text")(text)
pure("a", name="kind")(kind)
pure("t", name="lines")(lambda s: s.splitlines())
pure("tt", 1, name="split")(lambda s, d=None: s.split() if d is None else s.split(d) if d else list(s))
pure("lt", name="join")(lambda xs, d: d.join(text(x) for x in xs))
pure("t", name="trim")(str.strip)
pure("t", name="lower")(str.lower)
pure("t", name="upper")(str.upper)
pure("ttt", name="replace")(str.replace)
pure("tt", name="starts")(str.startswith)
pure("tt", name="ends")(str.endswith)
pure("m", name="keys")(lambda m: list(m))
pure("m", name="values")(lambda m: list(m.values()))
pure("ma", name="has")(lambda m, k: kind(k) not in ("list", "map") and k in m)
pure("l", name="sum")(sum)
pure("l", name="reverse")(lambda xs: xs[::-1])
pure("tn", name="repeat")(lambda s, n: s * int(n))
pure("n", name="abs")(abs)
pure("nn", 1, name="round")(lambda x, d=0: round(x, int(d)) if d else round(x))
pure("lf", name="map")(lambda xs, f: [f(x) for x in xs])
pure("lf", name="filter")(lambda xs, f: [x for x in xs if truth(f(x), "filter")])
pure("lf", name="any")(lambda xs, f: any(truth(f(x), "any") for x in xs))
pure("lf", name="all")(lambda xs, f: all(truth(f(x), "all") for x in xs))
pure("t", name="escape")(lambda s: re.escape(s))
pure("t", name="hash")(lambda s: hashlib.sha256(s.encode("utf-8", "surrogateescape")).hexdigest()[:16])
pure("tt", name="glob_match")(lambda path, pattern: fnmatch.fnmatch(path, pattern))
pure("t", name="basename")(posixpath.basename)
pure("t", name="dirname")(posixpath.dirname)
pure("tt", name="path_join")(posixpath.join)
pure("tt", name="relative")(lambda p, base: posixpath.relpath(p, base))
pure("a", name="json_text")(lambda v: json.dumps(v, ensure_ascii=False))


@pure("snn", 1)
def slice_(x, a, b=None):
    return x[int(a):] if b is None else x[int(a):int(b)]


@pure("nn", 1)
def range_(a, b=None):
    return list(range(int(a))) if b is None else list(range(int(a), int(b)))


@pure("a")
def number(s):
    try:
        return s if kind(s) == "number" else (float(s) if "." in s else int(s))
    except (TypeError, ValueError):
        raise Failure(f"number: {text(s)[:40]!r} is not a number") from None


def found(m):
    return {"text": m.group(0), "groups": [g if g is not None else "" for g in m.groups()], "at": m.start()}


pure("tt", name="find")(str.find)  # as in Python: the position, or -1


@pure("tt")
def match(s, pattern):
    m = rx(pattern).search(s)
    if not m:
        raise Failure(f"match: {pattern!r} is not in the text")
    return found(m)


@pure("tt")
def match_all(s, pattern):
    return [found(m) for m in rx(pattern).finditer(s)]


@pure("ttt")
def match_replace(s, pattern, new):
    return rx(pattern).sub(lambda m: new, s)


@pure("lf", 1)
def sort(xs, f=None):
    try:
        return sorted(xs, key=f)
    except TypeError:
        raise bug("sort: the values are of different kinds and have no order", "pass a key: `sort(xs, x -> x.name)`") from None


@pure("l")
def unique(xs):
    seen, out = set(), []
    for x in xs:
        k = text(x) + kind(x)
        if k not in seen:
            seen.add(k)
            out.append(x)
    return out


def extreme(name, f):
    """`max(list)` or `max(a, b, ...)`, as in Python."""
    def g(*args):
        if len(args) == 1:
            wants(name, "l", args)
            args = args[0]
        if not args:
            raise Failure(f"{name}: the list is empty")
        try:
            return f(args)
        except TypeError:
            raise bug(f"{name}: the values are of different kinds and have no order", f"for the {name} by a key write `sort(xs, x -> x.name)[{0 if name == 'min' else -1}]`") from None
    g.arity, g.bname, g.spec = (1, 255), name, "a" * 255
    PURE[name] = g


extreme("min", min)
extreme("max", max)


@pure("t")
def json_parse(s):
    try:
        return json.loads(s)
    except ValueError as e:
        raise Failure(f"json_parse: {e}") from None


@pure("t")
def seconds(iso):
    import datetime
    try:
        return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        raise Failure(f"seconds: {iso!r} is not an ISO time") from None


# -- effects
@effect("t")
def read(path):
    permit.ask_read(path)
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()
    except OSError as e:
        raise Failure(f"read: {path}: {e.strerror}") from None


@effect("tt")
def write(path, s):
    """Atomic, private to the user."""
    permit.ask_write(path)
    try:
        os.makedirs(os.path.dirname(path) or ".", mode=0o700, exist_ok=True)
        tmp = f"{path}.{os.getpid()}.tmp"
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600), "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
            f.write(s)
        os.replace(tmp, path)
    except OSError as e:
        raise Failure(f"write: {path}: {e.strerror}") from None


@effect("t")
def read_jsonl(path):
    out = []
    for line in read(path).split("\n"):
        try:
            if line:
                out.append(json.loads(line))
        except ValueError:
            pass  # the last line of a live log can be half written
    return out


@effect("lt", 1)
def run(cmd, cwd=None):
    if not cmd or any(kind(c) != "text" for c in cmd):
        raise bug("run: the command must be a list of texts", 'write `run(["git", "status"])`')
    permit.ask_run(cmd)
    import subprocess
    try:
        p = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Failure(f"run: {cmd[0]}: {e}") from None
    return {"code": p.returncode, "out": p.stdout.decode("utf-8", "surrogateescape"), "err": p.stderr.decode("utf-8", "surrogateescape")}


@effect("t")
def env(name):
    if name not in os.environ:
        raise Failure(f"env: {name} is not set")
    return os.environ[name]


@effect("t")
def mtime(path):
    permit.ask_read(path)
    try:
        return os.stat(path).st_mtime
    except OSError as e:
        raise Failure(f"mtime: {path}: {e.strerror}") from None


@effect("t")
def size(path):
    permit.ask_read(path)
    try:
        return os.stat(path).st_size
    except OSError as e:
        raise Failure(f"size: {path}: {e.strerror}") from None


@effect("n")
def exit_(code):
    sys.stdout.flush()
    raise SystemExit(int(code))


@effect("t")
def exists(path):
    permit.ask_read(path)
    return os.path.exists(path)


@effect("t")
def is_file(path):
    permit.ask_read(path)
    return os.path.isfile(path)


@effect("t")
def files(pattern):
    import glob
    return sorted(p for p in glob.glob(pattern, recursive=True) if permit.read_ok(p))


effect("", name="cwd")(os.getcwd)
effect("", name="home")(lambda: os.path.expanduser("~"))
effect("", name="now")(time.time)
effect("t", name="absolute")(os.path.realpath)
effect("", name="stdin")(lambda: sys.stdin.buffer.read().decode("utf-8", "replace"))


def from_python(v, name):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple, set, frozenset)):
        return [from_python(x, name) for x in v]
    if isinstance(v, dict):
        return {k if isinstance(k, str) else str(k): from_python(x, name) for k, x in v.items()}
    raise bug(f"python: {name} returned {type(v).__name__}, which Ground cannot hold", "call a Python function that returns text, numbers, lists or maps")


@effect("t")
def python(name):
    """Any importable Python function or constant, by dotted name."""
    import importlib
    import types
    permit.ask_python(name)
    parts = name.split(".")
    for cut in range(len(parts), 0, -1):
        try:
            obj = importlib.import_module(".".join(parts[:cut]))
        except ImportError:
            continue
        try:
            for part in parts[cut:]:
                obj = getattr(obj, part)
                # A module can hold other modules: `json.codecs.open` is not part of json.
                inner = obj.__name__ if isinstance(obj, types.ModuleType) else name if part.startswith("_") else None
                if inner and permit.ALLOWED["python"] is not True and (part.startswith("_") or not permit.module_ok(inner)):
                    raise Problem("permission", f"`{name}` leaves the modules that are allowed", None, "name the function by the module it belongs to")
        except AttributeError:
            break
        if not callable(obj):
            return from_python(obj, name)

        def call(*args):
            try:
                return from_python(obj(*args), name)
            except Problem:
                raise
            except Exception as e:
                raise Failure(f"python: {name}: {type(e).__name__}: {e}") from None
        call.bname, call.arity = name, (0, 255)
        return call
    raise Failure(f"python: there is no {name}")


ARGS = []
effect("", name="args")(lambda: list(ARGS))


@pure("la")
def push(xs, v):
    """The one built-in that changes its argument."""
    xs.append(v)
    return xs


# What each built-in returns, where that is always the same kind.
RESULT = {}
for _kind, _names in {
    "number": "len find sum abs round number seconds mtime size now",
    "text": "text kind join trim lower upper replace repeat escape hash basename dirname path_join relative json_text match_replace read env cwd home absolute stdin",
    "bool": "starts ends has any all glob_match exists is_file",
    "list": "lines split keys values reverse map filter range match_all sort unique push read_jsonl files args",
    "map": "match run",
}.items():
    for _name in _names.split():
        RESULT[_name] = _kind


def fits(v, spec):
    """Does a value match a declared kind such as ("list", False, ("text", False, None))?"""
    base, optional, item = spec
    if v is None:
        return optional or base == "any"
    if base != "any" and kind(v) != base:
        return False
    return item is None or all(fits(x, item) for x in v)


def kind_text(spec):
    base, optional, item = spec
    return (f"[{kind_text(item)}]" if item else base) + ("?" if optional else "")


def check_kind(v, spec, what):
    if not fits(v, spec):
        got = kind(v)
        if spec[2] and got == "list":
            got = "a list holding " + ", ".join(sorted({kind(x) for x in v if not fits(x, spec[2])}))
        raise bug(f"{what} must be {kind_text(spec)}, got {got}")
    return v
