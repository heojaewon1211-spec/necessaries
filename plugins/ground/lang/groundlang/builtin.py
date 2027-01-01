"""Ground's built-in functions. PURE ones may be used anywhere; EFFECT ones only in `effect` functions."""
import math
import sys
from _operator import itemgetter

from . import permit
from .basic import Lazy, Problem

os, posixpath = Lazy("os"), Lazy("posixpath")  # more than a quarter of the time that Python itself needs to start

fnmatch, hashlib, json, re = map(Lazy, ("fnmatch", "hashlib", "json", "re"))
PATTERNS = {}


class Failure(Problem):
    """An expected failure (missing key, missing file...). `??` and `try` handle these, and only these."""

    def __init__(self, message, fix=None):
        super().__init__("failure", message, None, fix)


def bug(message, fix=None):
    return Problem("type", message, None, fix)


KIND_NAMES = {type(None): "none", bool: "bool", int: "number", float: "number", str: "text", list: "list", dict: "map"}


def kind(v):
    known = KIND_NAMES.get(v.__class__)
    if known:
        return known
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
ALONE = False  # the interpreter keeps one state for everything, so `together` takes turns there
WORLD = None  # while an example of an `effect` function runs: what there is, see world.py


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
        elif spec == "a" and not optional:
            g = f
        elif len(spec) == 2 and not optional and ok[0] and ok[1]:
            one, two = ok

            def g(a, b):
                if a.__class__ not in one or b.__class__ not in two:
                    wants(n, spec, (a, b))
                return f(a, b)
        elif len(spec) == 3 and not optional and all(ok):
            one, two, three = ok

            def g(a, b, c):
                if a.__class__ not in one or b.__class__ not in two or c.__class__ not in three:
                    wants(n, spec, (a, b, c))
                return f(a, b, c)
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


def add_up(xs):
    try:
        return sum(xs)
    except TypeError:
        raise bug(f"sum: every value must be a number, got {next(kind(x) for x in xs if kind(x) not in ('number', 'bool'))}") from None


pure("lf", 1, name="sum")(lambda xs, f=None: add_up(xs if f is None else [f(x) for x in xs]))
pure("lf", name="count")(lambda xs, f: sum([truth(f(x), "count") for x in xs]))
pure("l", name="reverse")(lambda xs: xs[::-1])
pure("tn", name="repeat")(lambda s, n: s * int(n))
pure("n", name="abs")(abs)
pure("nn", 1, name="round")(lambda x, d=0: round(x, int(d)) if d else round(x))
pure("lf", name="map")(lambda xs, f: [f(x) for x in xs])
pure("lf", name="filter")(lambda xs, f: [x for x in xs if truth(f(x), "filter")])
pure("lf", 1, name="any")(lambda xs, f=lambda x: x: any(truth(f(x), "any") for x in xs))
pure("lf", 1, name="all")(lambda xs, f=lambda x: x: all(truth(f(x), "all") for x in xs))
pure("t", name="escape")(lambda s: re.escape(s))
pure("t", name="hash")(lambda s: hashlib.sha256(s.encode("utf-8", "surrogateescape")).hexdigest()[:16])
pure("tt", name="glob_match")(lambda path, pattern: fnmatch.fnmatch(path, pattern))
pure("t", name="basename")(lambda p: posixpath.basename(p))
pure("t", name="dirname")(lambda p: posixpath.dirname(p))
pure("tt", name="path_join")(lambda a, b: posixpath.join(a, b))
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
    if s.__class__ is int or s.__class__ is float:
        return s
    try:
        if "_" not in s:  # Python would read 1_0 as 10
            return float(s) if "." in s else int(s)
    except (TypeError, ValueError):
        pass
    if s.__class__ is not str or not re.fullmatch(r"\s*[-+]?\d+(\.\d+)?[eE][-+]?\d{1,3}\s*", s):
        raise Failure(f"number: {text(s)[:40]!r} is not a number")
    if math.isinf(float(s)):
        raise Failure(f"number: {s[:40]} is too large")
    return float(s)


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
    return rx(pattern).sub((lambda m: new) if "\\" in new else new, s)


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


def once(pairs):
    out = dict(pairs)
    if len(out) != len(pairs):
        names = [k for k, _ in pairs]
        raise ValueError(f"the key {next(k for k in names if names.count(k) > 1)!r} is there twice")
    return out


def no_number(word):
    raise ValueError(f"{word} is not a number")


class Scanner:
    """How Python's own JSON reader is set up, without the parts of `json` that take long to load."""
    strict, object_hook, parse_float, parse_int, parse_constant, memo = True, None, float, int, staticmethod(no_number), {}

    def __init__(self, hook):
        self.object_pairs_hook = hook


def scan(s, hook):
    """The value, or an exception of any kind when there is something to look at more closely."""
    from _json import make_scanner
    v, end = make_scanner(Scanner(hook))(s, len(s) - len(s.lstrip(" \t\r\n")))
    if s[end:].strip(" \t\r\n"):
        raise ValueError
    return v


@pure("t")
def json_parse(s):
    try:
        return scan(s, once)
    except Exception:
        pass  # `json` words the error
    try:
        return json.loads(s, object_pairs_hook=once, parse_constant=no_number)
    except (ValueError, RecursionError) as e:
        raise Failure(f"json_parse: {e}") from None


@pure("tt", 1)
def csv_parse(s, sep=","):
    """One map per row, named by the header. A row that does not fit the header is a failure."""
    import csv
    rows = csv.reader(s.lstrip("\ufeff").splitlines(True), delimiter=sep if len(sep) == 1 else ",", strict=True)
    if len(sep) != 1:
        raise bug("csv_parse: the separator must be one character")
    head, out = None, []
    try:
        for row in rows:
            if not row or len(row) == 1 and not row[0].strip():
                continue
            if head is None:
                head = [h.strip() for h in row]
                if len(set(head)) != len(head):
                    raise Failure(f"csv_parse: two columns are called {max(head, key=head.count)!r}")
                continue
            if len(row) != len(head):
                raise Failure(f"csv_parse: line {rows.line_num} has {len(row)} cells, but the header has {len(head)}: {sample(sep.join(row))}")
            out.append(dict(zip(head, row)))
    except csv.Error as e:
        raise Failure(f"csv_parse: line {rows.line_num}: {e}") from None
    if head is None:
        raise Failure("csv_parse: there is no header, the text is empty")
    if not out:
        raise Failure("csv_parse: there is a header but no rows", "when that is fine, write `... ?? []`")
    return out


@pure("lt", 1)
def csv_text(rows, sep=","):
    import csv
    import io
    if any(kind(r) != "map" for r in rows):
        raise bug("csv_text: every row must be a map", "write `[{name: value}, ...]`")
    head, out = list(dict.fromkeys(k for r in rows for k in r)), io.StringIO()
    w = csv.writer(out, delimiter=sep, lineterminator="\n")
    w.writerow(head)
    w.writerows(["" if r.get(k) is None else text(r[k]) for k in head] for r in rows)
    return out.getvalue()


KEYS = (str, int, float, bool)


def a_key(k, name):
    if k.__class__ not in KEYS:
        raise bug(f"{name}: the key must be text, a number or true/false, got {kind(k)}")
    return k


def keys_of(xs, f, name):
    return [a_key(k, name) for k in [f(x) for x in xs]]


@pure("l")
def only(xs):
    """The single item. None or several mean that the data is not what the program believes."""
    if len(xs) != 1:
        raise Failure("only: the list is empty" if not xs else f"only: expected one item, got {len(xs)}: {', '.join(sample(x) for x in xs[:3])}")
    return xs[0]


@pure("lf")
def group_by(xs, f):
    out = {}
    for k, x in zip(keys_of(xs, f, "group_by"), xs):
        out.setdefault(k, []).append(x)
    return out


@pure("lf")
def count_by(xs, f):
    out = {}
    for k in keys_of(xs, f, "count_by"):
        out[k] = out.get(k, 0) + 1
    return out


@pure("lf")
def key_by(xs, f):
    out = {}
    for k, x in zip(keys_of(xs, f, "key_by"), xs):
        if k in out:
            raise Failure(f"key_by: two items have the key {sample(k)}: {sample(out[k])} and {sample(x)}", "when that is fine, use `group_by`")
        out[k] = x
    return out


def ranked(name, pick, xs, ranks):
    if not xs:
        raise Failure(f"{name}: the list is empty")
    try:
        top = pick(ranks)
    except TypeError:
        raise bug(f"{name}: the values are of different kinds and have no order") from None
    first = [x for x, r in zip(xs, ranks) if r == top]
    if len(first) > 1 and any(x != first[0] for x in first):
        raise Failure(f"{name}: {len(first)} items share {sample(top)}: {', '.join(sample(x) for x in first[:3])}", f"when any of them will do, write `sort(list, x -> key)[{-1 if name == 'max_by' else 0}]`")
    return first[0]


def best(name, pick):
    define(PURE, "lf", 0, name)(lambda xs, f: ranked(name, pick, xs, [f(x) for x in xs]))


best("max_by", max)
best("min_by", min)


def a_day(s, name):
    d = day(s)
    if not d:
        raise Failure(f"{name}: {s[:40]!r} is not a date like 2026-12-31")
    return d


@pure("tn")
def add_days(date, n):
    import datetime
    try:
        return (a_day(date, "add_days") + datetime.timedelta(days=int(n))).isoformat()
    except OverflowError:
        raise Failure("add_days: that date is too far away") from None


@pure("tt")
def days_between(a, b):
    days = (a_day(b, "days_between") - a_day(a, "days_between")).days
    if days < 0:
        raise Failure(f"days_between: {b} is before {a}", "when that is fine, write `-days_between(later, earlier)` for it")
    return days


@pure("t")
def weekday(date):
    return ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")[a_day(date, "weekday").weekday()]


@pure("t")
def seconds(iso):
    """Of a time like 09:30, the seconds since midnight; of a date with a time, those since 1970."""
    import datetime
    if re.fullmatch(CLOCK, iso, re.ASCII):
        return sum(int(p) * n for p, n in zip(iso.split(":"), (3600, 60, 1)))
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


def about(path, f, *args):
    try:
        return f(*args)
    except Failure as e:
        raise Failure(f"{path}: {e.message.split(': ', 1)[-1]}", e.fix) from None


effect("t", name="read_json")(lambda path: about(path, json_parse, read(path)))
effect("tt", 1, name="read_csv")(lambda path, sep=",": about(path, csv_parse, read(path), sep))


@effect("tm", 1)
def fetch(url, options=None):
    """The text at an address. An answer that reports an error is a failure."""
    import urllib.error
    import urllib.request
    o = {"method": None, "body": None, "headers": {}, "seconds": 30, **(options or {})}
    if set(o) - {"method", "body", "headers", "seconds"} or kind(o["headers"]) != "map" or kind(o["seconds"]) != "number":
        raise bug("fetch: the options are method, body, headers and seconds", '`fetch(url, {method: "POST", body: {name: "ann"}, headers: {accept: "text/plain"}})`')

    class Watched(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, new):
            permit.ask_net(new)  # an allowed address must not lead to one that is not
            return super().redirect_request(req, fp, code, msg, headers, new)

    if WORLD:
        return WORLD.fetch(url)
    permit.ask_net(url)
    headers, body = {str(k): text(v) for k, v in o["headers"].items()}, o["body"]
    if body is not None:
        if kind(body) != "text":
            body = json.dumps(body, ensure_ascii=False)
            headers.setdefault("content-type", "application/json")
        body = body.encode("utf-8", "surrogateescape")
    try:
        req = urllib.request.Request(url, body, {"user-agent": "ground", **headers}, method=o["method"])
        with urllib.request.build_opener(Watched).open(req, timeout=o["seconds"]) as r:
            data = r.read(100_000_001)
            if len(data) > 100_000_000:
                raise Failure(f"fetch: {url}: more than 100 MB")
            return data.decode(r.headers.get_content_charset() or "utf-8", "replace")
    except Problem:
        raise
    except urllib.error.HTTPError as e:
        raise Failure(f"fetch: {url}: the server answered {e.code} {e.reason}") from None
    except Exception as e:  # urllib lets many kinds through: timeouts, bad addresses, broken answers
        raise Failure(f"fetch: {url}: {getattr(e, 'reason', None) or e}") from None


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
def run_status(cmd, cwd=None):
    """What the program printed and its exit code, whatever that is."""
    if not cmd or any(kind(c) != "text" for c in cmd):
        raise bug("the command must be a list of texts", 'write `run(["git", "status"])`')
    if WORLD:
        return WORLD.run(cmd)
    permit.ask_run(cmd)
    import subprocess
    try:
        p = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Failure(f"cannot run {cmd[0]}: {e}") from None
    return {"code": p.returncode, "out": p.stdout.decode("utf-8", "surrogateescape"), "err": p.stderr.decode("utf-8", "surrogateescape")}


@effect("lt", 1)
def run(cmd, cwd=None):
    """What the program printed. A program that reports failure is a failure."""
    r = run_status(cmd, cwd)
    if r["code"]:
        said = (r["err"].strip() or r["out"].strip()).split("\n")[-1][:200]
        raise Failure(f"`{' '.join(cmd)[:80]}` ended with code {r['code']}" + (f": {said}" if said else ""), "when that code is an answer and not a failure, use `run_status(...)`, which gives {code, out, err}")
    return {"out": r["out"], "err": r["err"]}


@effect("lf")
def together(xs, f):
    """Like `map`, but waits for all the commands, files and addresses at the same time. Every one has ended when it returns or fails."""
    if ALONE or len(xs) < 2:
        return [f(x) for x in xs]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(min(len(xs), 16)) as pool:
        work = [pool.submit(f, x) for x in xs]
        try:
            return [w.result() for w in work]  # the first failure in the order of the list
        except BaseException:
            for w in work:
                w.cancel()  # those that have not begun never do
            raise


@effect("t")
def env(name):
    there = WORLD.env if WORLD else os.environ
    if name not in there:
        raise Failure(f"env: {name} is not set")
    return there[name]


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


@effect("")
def today():
    if WORLD:
        return WORLD.word("today")
    import datetime
    return datetime.date.today().isoformat()


effect("", name="cwd")(lambda: os.getcwd())
effect("", name="home")(lambda: os.getcwd() if WORLD else os.path.expanduser("~"))
effect("", name="now")(lambda: WORLD.word("now") if WORLD else __import__("time").time())
effect("t", name="absolute")(lambda p: os.path.realpath(p))
effect("", name="stdin")(lambda: WORLD.word("stdin") if WORLD else sys.stdin.buffer.read().decode("utf-8", "replace"))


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
    FOREIGN.append(name)
    permit.ask_python(name)
    if sys.flags.no_site and "site" not in sys.modules:  # bin/ground starts without the installed packages
        import site
        site.main()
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


DOUBTS = {}  # place -> what a program did not say it expected, see doubt.py


@pure("ntt", name="below\u00b7")
def below(v, place, source):
    if v < 0 and len(DOUBTS) < 5:
        DOUBTS.setdefault(place, (source, f"two amounts leave {text(v)}, which is below zero", "say what must hold, `as {...} where b <= a`, or that it is fine, `let change: number = a - b`"))
    return v


@pure("ttt", name="empty\u00b7")
def empty(v, place, source):
    if not v.strip() and len(DOUBTS) < 5:
        DOUBTS.setdefault(place, (source, "what was read is empty: it has not a single line", "when that is fine, write `?? []` behind it"))
    return v


@pure("l", name="pairs\u00b7")
def pairs(xs):
    """`{k: v for x in xs}`: a later one takes the place of an earlier one, as in Python."""
    return {a_key(k, "a map"): v for k, v in xs}


def say_doubts():
    """After the program, on the error output, so that nothing that reads its output is disturbed."""
    if DOUBTS:
        sys.stdout.flush()
        for place, (source, words, fix) in DOUBTS.items():
            path, line = place.rsplit(":", 1)
            try:
                near = os.path.relpath(path)
            except ValueError:  # another drive on Windows
                near = path
            print(f"{path if near.startswith('..') else near}:{line}: note: {words}\n    {line} | {source}\n    fix: {fix}", file=sys.stderr)
        DOUBTS.clear()


ARGS = []
FOREIGN = []  # Python functions that were asked for
effect("", name="args")(lambda: list(WORLD.word("args")) if WORLD else list(ARGS))


@pure("la")
def push(xs, v):
    """The one built-in that changes its argument."""
    xs.append(v)
    return xs


# What each built-in returns, where that is always the same kind.
RESULT = {}
for _kind, _names in {
    "number": "below\u00b7 days_between len count find sum abs round number seconds mtime size now",
    "text": "empty\u00b7 add_days weekday csv_text fetch today text kind join trim lower upper replace repeat escape hash basename dirname path_join relative json_text match_replace read env cwd home absolute stdin",
    "bool": "starts ends has any all glob_match exists is_file",
    "list": "csv_parse read_csv lines split keys values reverse map filter range match_all sort unique push read_jsonl files args together",
    "map": "group_by count_by key_by match run run_status pairs\u00b7",
}.items():
    for _name in _names.split():
        RESULT[_name] = _kind


DAY, CLOCK = r"\d{4}-\d\d-\d\d", r"([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?"


def day(s):
    """The date written as 2026-12-31, or None."""
    import datetime
    try:
        return datetime.date(int(s[:4]), int(s[5:7]), int(s[8:])) if re.fullmatch(DAY, s, re.ASCII) else None
    except ValueError:
        return None


def allowed(v, spec):
    """Is a value of the right base also within the limits of its kind?"""
    if spec.form == "int" and v != v // 1 or spec.low is not None and not v >= spec.low or spec.high is not None and not v <= spec.high:
        return False
    if spec.choices and v not in spec.choices:
        return False
    if spec.form and spec.form[0] == "'":
        return rx(spec.form[1:-1]).fullmatch(v) is not None
    return not (spec.form == "date" and not day(v) or spec.form == "time" and not re.fullmatch(CLOCK, v, re.ASCII))


def kind_text(spec, inside=False):
    if spec.name:
        out = spec.name
    elif spec.item and spec.base == "map":
        out = f"{{*: {kind_text(spec.item)}}}"
    elif spec.item:
        out = f"[{kind_text(spec.item)}" + (f" by {spec.key}]" if spec.key else "]")
    elif spec.fields is not None:
        out = "{" + ", ".join(f"{k}: {kind_text(f)}" for k, f in spec.fields.items()) + "}"
    elif spec.choices:
        out = " | ".join(json.dumps(c, ensure_ascii=False) for c in spec.choices)
    else:
        low, high = ("" if x is None else text(x) for x in (spec.low, spec.high))
        out = f"text {spec.form}" if spec.form and spec.form[0] == "'" else (spec.form or spec.base) + (f" {low}..{high}" if low or high else "")
    return out + (f" '{spec.cut}'" if spec.cut and not spec.name else "") + ("?" if spec.optional else "")


def taken(v, spec):
    """What the pattern of a kind cuts out of a text: `number '(\\S+) kg'`, `{name: text, age: int} '(\\S+) is (\\d+)'`. None when it does not fit."""
    rx = re.compile(spec.cut)
    if spec.fields is None and not rx.groups:  # `number 'kg$'`: the one number in a text like that
        found = re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\d.])", v) if rx.search(v) else ()
        return found[0] if len(found) == 1 else None
    m = rx.fullmatch(v)
    if not m:
        return None
    return m.group(1) if spec.fields is None else dict(zip(spec.fields, m.groups("")))


def sample(v):
    return json.dumps(v[:60], ensure_ascii=False) if isinstance(v, str) else text(v)[:60]


def keeps_rule(v, spec, what):
    """The `where` of a shape."""
    for _, _, holds, said in spec.rules:
        r = holds({**dict.fromkeys(spec.fields), **v})
        if kind(r) != "bool":
            raise bug(f"the `where` of a shape must be true or false, got {kind(r)}")
        if r:
            continue
        raise Failure(f"{what} breaks the rule `{said}` of {spec.name or 'its shape'}: {', '.join(f'{k}={sample(v.get(k))}' for k in list(spec.fields)[:6])}")


def no_twins(xs, key, at):
    seen = {}
    for i, x in enumerate(xs, 1):
        k = text(x.get(key))
        if k in seen:
            raise Failure(f"{at}item {seen[k]} and item {i} have the same `{key}`: {sample(x.get(key))}")
        seen[k] = i


def check_kind(v, spec, what):
    """Stop when a value is not of a declared kind. A wrong kind is a bug in the program; a value outside
    the limits is bad data, which `??` and `try` may handle."""
    if v is None:
        if not spec.optional and spec.base != "any":
            raise bug(f"{what} must be {kind_text(spec)}, got none")
        return v
    if spec.base == "any":
        return v
    if kind(v) != spec.base:
        raise bug(f"{what} must be {kind_text(spec)}, got {kind(v)}")
    if not allowed(v, spec):
        raise Failure(f"{what} must be {kind_text(spec)}, got {sample(v)}")
    if spec.item and spec.item.base != "any":
        for i, x in v.items() if spec.base == "map" else enumerate(v, 1):
            check_kind(x, spec.item, f"{what}, `{i}`" if spec.base == "map" else f"{what}, item {i}")
        if spec.key:
            no_twins(v, spec.key, f"{what}: ")
    for name, part in (spec.fields or {}).items():
        if name in v:
            check_kind(v[name], part, f"{what}, `{name}`")
        elif not part.optional:
            raise Failure(f"{what} has no `{name}`; it has: {', '.join(map(str, list(v)[:12])) or 'nothing'}", near(name, v))
    if spec.rules:
        keeps_rule(v, spec, what)
    return v


def near(name, options):
    import difflib
    m = difflib.get_close_matches(name, [str(o) for o in options], 1, 0.6)
    return f"did you mean `{m[0]}`?" if m else None


class Unusual(Exception):
    """The quick way does not know what to do with this value; `convert` decides and words the error."""


GOOD_DAYS = set()


def quick(spec):
    """A function that converts the usual values of a kind and raises Unusual for all others."""
    if spec.quick:
        return spec.quick
    spec.quick = lambda v: spec.quick(v)  # a shape can contain itself
    base, item, fields, optional = spec.base, spec.item, spec.fields, spec.optional
    low, high = (-math.inf if spec.low is None else spec.low), (math.inf if spec.high is None else spec.high)
    if base == "number":
        whole = spec.form == "int"

        def go(v):
            if v.__class__ is str:
                if "_" in v:
                    raise Unusual
                try:
                    v = int(v)
                except ValueError:
                    try:
                        v = float(v) if "." in v and not whole else None
                    except ValueError:
                        raise Unusual from None
            if (v.__class__ is int or v.__class__ is float and not whole) and low <= v <= high:
                return v
            raise Unusual
    elif base == "text" and spec.plain():
        def go(v):
            if v.__class__ is str:
                return v
            raise Unusual
    elif base == "text" and (spec.choices or spec.form == "date"):
        known, date = GOOD_DAYS if spec.form == "date" else set(spec.choices), spec.form == "date"

        def go(v):
            if v.__class__ is str:
                if v in known:
                    return v
                if date and day(v):
                    if len(known) < 20000:
                        known.add(v)
                    return v
            raise Unusual
    elif item and base == "map":
        one = quick(item)

        def go(v):
            if v.__class__ is dict:
                return {k: one(x) for k, x in v.items()}
            raise Unusual
    elif item and not spec.key:
        one = quick(item)

        def go(v):
            if v.__class__ is list:
                return [one(x) for x in v]
            raise Unusual
    elif fields is not None:
        parts, rules = [(k, quick(f)) for k, f in fields.items()], spec.rules

        def go(v):
            if v.__class__ is not dict:
                raise Unusual
            out = v.copy()
            try:
                for k, one in parts:
                    out[k] = one(v[k])
            except KeyError:
                raise Unusual from None
            for rule in rules:
                if rule[2](out) is not True:
                    raise Unusual
            return out
    else:
        def go(v):
            try:
                return convert(v, spec)
            except Failure:
                raise Unusual from None
    if optional and base != "any":
        need = go

        def go(v):
            return None if v is None or v == "" else need(v)
    if spec.cut:
        simple = go

        def go(v):
            if v.__class__ is not str:
                return simple(v)
            v = taken(v.strip(), spec)
            if v is None:
                raise Unusual
            return simple(v)
    spec.quick = go
    return go


def read_as(v, spec):
    """`value as KIND`"""
    try:
        return quick(spec)(v)
    except (Unusual, RecursionError):
        return convert(v, spec)


def convert(v, spec, at=""):
    """Read a value as the kind that was asked for, and refuse everything that does not fit, with the place."""
    if spec.base == "any":
        return v
    base = spec.base
    if v.__class__ is str and (base != "text" or not spec.plain()):
        v = v.strip()
        if v == "" and spec.optional:
            return None
        if spec.cut:
            got = taken(v, spec)
            if got is None:
                whole = re.search(spec.cut, v) and re.compile(spec.cut).groups
                raise Failure(f"{at or 'the value'} must be {kind_text(spec)}, got {sample(v)}", "the pattern has to cover the whole text" if whole else None)
            v = got
    if v is None:
        if spec.optional:
            return v
    elif base == "number":
        if v.__class__ is str:
            try:
                v = number(v)
            except Failure:
                pass
        if spec.form == "int" and v.__class__ is float and v.is_integer():
            v = int(v)
    elif base == "text" and kind(v) == "number":
        v = text(v)
    elif base == "bool" and v.__class__ is str and v.lower() in ("true", "false"):
        v = v.lower() == "true"
    if kind(v) != base or not allowed(v, spec):
        raise Failure(f"{at or 'the value'} must be {kind_text(spec)}, got {sample(v)}")
    if spec.item and base == "map":
        return {k: convert(x, spec.item, f"{at}, `{k}`" if at else f"`{k}`") for k, x in v.items()}
    if spec.item:
        part = spec.item
        out = [convert(x, part, f"{at}, item {i}" if at else f"item {i}") for i, x in enumerate(v, 1)]
        if spec.key:
            no_twins(out, spec.key, at and at + ": ")
        return out
    if spec.fields is not None:
        out = dict(v)
        for name, part in spec.fields.items():
            if name not in v and not part.optional:
                raise Failure(f"{at or 'the value'} has no `{name}`; it has: {', '.join(map(str, list(v)[:12])) or 'nothing'}", near(name, v))
            out[name] = convert(v.get(name), part, f"{at}, `{name}`" if at else f"`{name}`")
        if spec.rules:
            keeps_rule(out, spec, at or "the value")
        return out
    return v


def column(spec, cells):
    """Convert one column of texts at once. Raises Unusual when anything about it needs a closer look."""
    if spec.base == "any" or spec.base == "text" and spec.plain():
        return cells
    if spec.base == "number" and not spec.optional and not spec.cut:
        if "_" in "".join(cells):
            raise Unusual
        try:
            out = list(map(int, cells))
        except ValueError:
            pass
        else:
            if spec.low is not None and min(out) < spec.low or spec.high is not None and max(out) > spec.high:
                raise Unusual
            return out
    if spec.cut:
        raise Unusual
    one = quick(spec)
    if spec.base == "text" and not spec.optional:  # certain texts, dates, times: every different one needs a look only once
        if all(one(c) == c for c in set(cells)):
            return cells
        raise Unusual
    return [one(c) for c in cells]


def from_json(name, spec, a):
    """`read_json(...) as [Row]` and `json_parse(...) as [Row]` in one go."""
    if a.__class__ is str:
        s = read(a) if name == "read_json" else a
        try:
            v = scan(s, None)
            # As many keys as there are `:` in the whole text: so no key was there twice, or it would be missing here.
            if v and s.count(":") == sum(map(len, v)) == len(v) * len(spec.item.fields) and all(f.base in ("text", "number", "bool") for f in spec.item.fields.values()):
                return fresh(v, spec)
        except Exception:
            pass
        if name == "json_parse":
            return fresh(json_parse(s), spec)
    return fresh((EFFECT.get(name) or PURE[name])(a), spec)


def fresh(v, spec):
    """`as` for a list of maps that nothing else holds yet, column by column. It is only looked at, not copied."""
    try:
        item = spec.item
        if v.__class__ is not list or not v or set(map(type, v)) != {dict}:
            raise Unusual
        table = {}
        for name, part in item.fields.items():
            cells = table[name] = list(map(itemgetter(name), v))
            kinds = set(map(type, cells))
            if part.optional:
                raise Unusual
            if part.base == "number" and kinds <= {int, float} and (part.form != "int" or kinds == {int}):
                if part.low is not None and not min(cells) >= part.low or part.high is not None and not max(cells) <= part.high:
                    raise Unusual
            elif part.base == "text" and kinds == {str}:
                if not part.plain() and column(part, cells) is not cells:
                    raise Unusual
            elif part.base != "any" and not (part.base == "bool" and kinds == {bool}):
                raise Unusual
        if spec.key and len(set(table[spec.key])) != len(v) or not all(r is True for _, _, holds, _ in item.rules for r in map(holds.direct, *table.values())):
            raise Unusual
        return v
    except Exception:
        return read_as(v, spec)


def columns(s, sep, spec):
    from _csv import reader  # `csv` itself loads much that is not needed here
    rows = list(reader(s.lstrip("\ufeff").splitlines(True), delimiter=sep, strict=True))
    head, item = [h.strip() for h in rows[0]] if rows else [], spec.item
    if len(rows) < 2 or len(set(head)) != len(head) or set(map(len, rows)) != {len(head)} or len(head) == 1 or not item.fields.keys() <= set(head):
        raise Unusual
    del rows[0]
    table = dict(zip(head, zip(*rows)))
    for name, part in item.fields.items():
        table[name] = column(part, table[name])
    if spec.key and len(set(table[spec.key])) != len(rows):
        raise Unusual
    for _, _, holds, _ in item.rules:
        if not all(r is True for r in map(holds.direct, *(table[n] for n in item.fields))):
            raise Unusual
    names = [f"c{i}" for i in range(len(head))]
    row = ", ".join(f"{h!r}: {n}" for h, n in zip(head, names))  # a written-out map is made twice as fast
    return eval(f"lambda rows: [{{{row}}} for {', '.join(names)} in rows]", {})(zip(*table.values()))


def table(name, spec, *args):
    """`read_csv(...) as [Row]` and `csv_parse(...) as [Row]` in one go. Whatever is unusual takes the
    ordinary way, which knows how to word the error."""
    a, sep = args[0], args[1] if len(args) > 1 else ","
    if a.__class__ is not str or sep.__class__ is not str or len(sep) != 1:
        return read_as((EFFECT.get(name) or PURE[name])(*args), spec)
    s = read(a) if name == "read_csv" else a
    try:
        return columns(s, sep, spec)
    except Exception:
        pass
    return read_as(about(a, csv_parse, s, sep) if name == "read_csv" else csv_parse(s, sep), spec)
