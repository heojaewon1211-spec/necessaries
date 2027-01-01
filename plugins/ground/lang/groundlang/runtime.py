"""What a compiled program needs while it runs: checked operations and the wording of their errors.
It must stay small, because every start loads it; see start.py."""
import _operator as operator  # `operator` itself loads more
import sys
from _collections import _count_elements, defaultdict
from itertools import chain, repeat

from . import builtin as B
from .builtin import Failure, bug, kind, text
from .basic import Problem

FILE = "<ground>"
DEFAULT = object()  # stands for an argument left to its default
TRUTH = {"list": "write `len(x) > 0`", "text": 'write `x != ""`', "map": "write `len(x) > 0`", "none": "write `x != none`", "number": "write `x != 0`"}


def near(name, options):
    from .check import near
    return near(name, options)


def rounds(n):
    if n.__class__ is not int and n.__class__ is not float:
        raise bug(f"`upto` needs a number, got {kind(n)}")
    return n


def render(v, limit):
    """The lines `show` prints. It always admits to what it leaves out."""
    rounds(limit)
    if v.__class__ is str and "\n" not in v and limit > 0:
        return [v], 1
    rows = [text(x) for x in v] if isinstance(v, list) else [text(v)]
    rows = [r for row in rows for r in (row.split("\n") if row else [""])]
    return rows[:max(0, int(limit))], len(rows)


def equal(a, b):
    if a.__class__ is b.__class__:
        return a == b
    ka, kb = kind(a), kind(b)
    if ka != kb and "none" not in (ka, kb):
        raise bug(f"comparing {ka} with {kb} is always false", "convert one side: `number(x)` or `text(x)`")
    return a == b


def less(op, a, b):
    if kind(a) != kind(b) or kind(a) not in ("number", "text"):
        raise bug(f"cannot order {kind(a)} and {kind(b)}")
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


NUM = (int, float)
PLAIN = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv, "//": operator.floordiv, "%": operator.mod}


def arith(op, a, b):
    if a.__class__ in NUM and b.__class__ in NUM and (b or op in ("+", "-", "*")):
        return PLAIN[op](a, b)
    ka, kb = kind(a), kind(b)
    if op == "+" and ka == kb and ka in ("text", "list", "number"):
        return a + b
    if ka != "number" or kb != "number":
        raise bug(f"cannot compute {ka} {op} {kb}", 'to build text write "{a} and {b}"' if "text" in (ka, kb) else None)
    if op in ("/", "//", "%") and b == 0:
        raise Failure("division by zero")
    return PLAIN[op](a, b)


def div(a, b):
    return a / b if a.__class__ in NUM and b.__class__ in NUM and b else arith("/", a, b)


def floor(a, b):
    return a // b if a.__class__ in NUM and b.__class__ in NUM and b else arith("//", a, b)


def rest(a, b):
    return a % b if a.__class__ in NUM and b.__class__ in NUM and b else arith("%", a, b)


def inside(a, b):
    if a.__class__ is str and b.__class__ in SIZED:
        return a in b
    kb = kind(b)
    if kb == "map" and kind(a) in ("list", "map"):
        raise bug(f"a map key cannot be a {kind(a)}")
    if kb == "map" or kb == "list":
        return a in b
    if kb == "text" and kind(a) == "text":
        return a in b
    raise bug(f"cannot look for {kind(a)} in {kb}")


SIZED = (str, list, dict)
GONE = object()


def gone(c, k):
    """What `c.k` gives on the way through `a.b.c ?? default`: a missing key is fine there, anything else is not."""
    if c is GONE or c.__class__ is dict:
        return GONE
    return index(c, k)


def match(a, b):
    if kind(a) != "text" or kind(b) != "text":
        raise bug(f"`matches` needs text on both sides, got {kind(a)} and {kind(b)}")
    return bool(B.rx(b).search(a))


BINARY = {"==": equal, "!=": lambda a, b: not equal(a, b), "in": inside, "matches": match}
for _op in ("<", "<=", ">", ">="):
    BINARY[_op] = lambda a, b, op=_op: less(op, a, b)
for _op in ("+", "-", "*", "/", "//", "%"):
    BINARY[_op] = lambda a, b, op=_op: arith(op, a, b)


def index(c, i):
    if c.__class__ is list and i.__class__ is int and -len(c) <= i < len(c):
        return c[i]
    k = kind(c)
    if k == "map":
        if kind(i) in ("list", "map"):
            raise bug(f"a map key cannot be a {kind(i)}")
        if i in c:
            return c[i]
        raise Failure(lambda: f"the map has no key {text(i)!r}; it has: {', '.join(map(str, list(c)[:12])) or 'nothing'}", lambda: near(str(i), c) or "handle the missing case: `m.key ?? default`")
    if k in ("list", "text"):
        if kind(i) != "number" or i != int(i):
            raise bug(f"a {k} is indexed by a whole number, got {kind(i)}")
        if -len(c) <= i < len(c):
            return c[int(i)]
        raise Failure(f"index {i} is outside the {k} of length {len(c)}")
    raise bug(f"cannot look inside {k}")


def put(c, i, v):
    if c.__class__ is dict:
        if kind(i) in ("list", "map"):
            raise bug(f"a map key cannot be a {kind(i)}")
    elif c.__class__ is list:
        index(c, i)
    else:
        raise bug(f"cannot assign inside {kind(c)}")
    c[i] = v


def boolean(v, what):
    if v is True or v is False:
        return v
    raise bug(f"{what} must be true or false, got {kind(v)}", TRUTH.get(kind(v)))


def keep_promise(kept, result, line, unit=None):
    if not kept:
        raise Problem("ensures", f"this promise does not hold for the result {text(result)[:60]}", line, "correct the function, or the promise if that is what is wrong", unit)


def turns(most):
    most = rounds(most)
    return repeat(None, max(0, int(most) + (most > int(most))))


def too_long(most):
    return Problem("limit", f"the loop is still going after its limit of {most} rounds", None, "the condition may never become false; if it is right, raise `upto`")


def call(f, *args):
    """A call whose function is only known while running."""
    if not callable(f):
        raise bug(f"{kind(f)} cannot be called")
    lo = hi = None
    if hasattr(f, "arity"):
        lo, hi = f.arity
    elif hasattr(f, "__code__"):
        lo = hi = f.__code__.co_argcount
    if lo is not None and not lo <= len(args) <= hi:
        raise bug(f"this function takes {hi} argument(s), got {len(args)}")
    return f(*args)


LOST = (IndexError, KeyError, TypeError, ZeroDivisionError)


def lost(exc):
    """The Problem that a plain Python error stands for. Compiled code leaves `list[i]` and `map.key` unguarded where it
    can be looked at again; `_risky` has the source of each such access, by line, or of a whole expression with every check in it."""
    tb = exc.__traceback__
    while tb.tb_next:
        tb = tb.tb_next
    if tb.tb_frame.f_code.co_filename == FILE:
        space, local = tb.tb_frame.f_globals, tb.tb_frame.f_locals
        for a, i in space["_risky"].get(tb.tb_lineno, ()):
            try:
                if a is None:
                    eval(i, space, local)
                else:
                    index(eval(a, space, local), eval(i, space, local))
            except Problem as p:
                return p
            except Exception:
                pass
    return None


def zero(op):
    raise Failure("division by zero")


def found(pattern, s):
    m = pattern.search(s)
    if not m:
        raise Failure(f"match: {pattern.source!r} is not in the text")
    return B.found(m)


def groups(pattern, s):
    m = pattern.search(s)
    if not m:
        raise Failure(f"match: {pattern.source!r} is not in the text")
    return [g if g is not None else "" for g in m.groups()]


def group(xs, keys):
    if not set(map(type, keys)).issubset(B.KEYS):
        for k in keys:
            B.a_key(k, "group_by")
    out = defaultdict(list)
    for k, x in zip(keys, xs):
        out[k].append(x)
    return dict(out)


def fallback(a, b):
    try:
        return a()
    except Failure:
        return b()
    except LOST as e:
        p = lost(e)
        if not isinstance(p, Failure):
            raise
        return b()


def attempt(a):
    try:
        return {"ok": True, "value": a(), "reason": ""}
    except Failure as p:
        return {"ok": False, "value": None, "reason": p.message}
    except LOST as e:
        p = lost(e)
        if not isinstance(p, Failure):
            raise
        return {"ok": False, "value": None, "reason": p.message}


def settle(v, proof):
    if proof is None or proof is False or proof in ("", [], {}):
        raise Failure("the evidence for `settle` is empty")
    return v


def one(xs):
    if xs.__class__ is list:
        return xs[:]
    if xs.__class__ is dict:
        raise bug("looping over a map needs two names", "write `for key, value in m`, or `for key in keys(m)`")
    raise bug(f"`for` needs a list or a map, got {kind(xs)}", 'for text use `lines(x)` or `split(x, "")`' if xs.__class__ is str else None)


def two(xs):
    if xs.__class__ is dict:
        return list(xs.items())
    return list(enumerate(one(xs)))


def counting(a, b=None):
    B.wants("range", "nn", (a, 0 if b is None else b))
    return range(int(a)) if b is None else range(int(a), int(b))


def show(v, limit):
    if v.__class__ is str and limit == 200 and "\n" not in v:
        sys.stdout.write(v + "\n")
        return
    shown, total = render(v, limit)
    sys.stdout.write("\n".join(shown) + "\n" if shown else "")
    if total > len(shown):
        sys.stdout.write(f"... {total - len(shown)} of {total} lines not shown\n")


def failed(message):
    raise Failure(text(message))


def not_list(name, v):
    raise bug(f"{name}: argument 1 must be list, got {kind(v)}")


def truth(v, name):
    if v is True or v is False:
        return v
    raise bug(f"{name}: the function must return true or false, got {kind(v)}")


def count(keys):
    """What `count_by` gives, from the list of keys."""
    out = {}
    try:
        _count_elements(out, keys)
    except TypeError:
        out = dict.fromkeys([None])  # some key cannot be one: say which
    for k in out:
        if k.__class__ not in B.KEYS:
            for x in keys:
                B.a_key(x, "count_by")
    return out


class Pattern:
    """A regular expression that is only prepared when it is needed: loading `re` takes longer than most programs."""
    __slots__ = ("source", "many", "search", "sub")

    def __init__(self, source, many=False):
        self.source, self.many, self.search, self.sub = source, many, self.first, self.first_sub  # many: written more than once in the program

    def first(self, s):
        search = B.rx(self.source).search
        self.search = twice(search) if self.many else search
        return self.search(s)

    def first_sub(self, new, s):
        self.sub = B.rx(self.source).sub
        return self.sub(new, s)


def twice(search):
    """The same text is often asked twice: `if line matches 'x'`, then `match(line, 'x')`."""
    last = result = None

    def again(s):
        nonlocal last, result
        if s is not last:
            last, result = s, search(s)
        return result
    return again


def many(work, xs):
    """`work` on all of xs: a list with one value for each. Nothing in it changes anything outside, so as soon as it turns
    out to take long, all processors share the rest. The result, a failure and its place are those of doing it in order."""
    n = len(xs)
    if n < 4:
        return work(xs)
    from time import perf_counter
    start, out, at, size = perf_counter(), [], 0, 1
    while at < n:
        out += work(xs[at:at + size])
        at += size
        spent = perf_counter() - start
        if spent > 0.01 and spent / at * (n - at) > 0.03:
            from .share import share
            return out + share(work, xs[at:], out)
        size *= 2
    return out


def recall(raw, words):
    """A pure function that calls itself more than once is asked the same things again and again, so remember its
    answers. Only whole numbers and texts are looked up: 1, 1.0 and true would be the same key."""
    known = {}
    keep = (int, str, float, bool)
    if words == 1:
        def f(a):
            if a.__class__ is not int and a.__class__ is not str:
                return raw(a)
            r = known.get(a)
            if r is None:
                r = raw(a)
                if r.__class__ in keep:
                    if len(known) > 200000:
                        known.clear()
                    known[a] = r
            return r
    else:
        def f(*args):
            for a in args:
                if a.__class__ is not int and a.__class__ is not str:
                    return raw(*args)
            r = known.get(args)
            if r is None:
                r = raw(*args)
                if r.__class__ in keep:
                    if len(known) > 200000:
                        known.clear()
                    known[args] = r
            return r
    return f


def every(xs, item):
    """`fits` for all of a list of numbers, texts or bools, or None when they must be seen one by one."""
    if item.optional or item.choices or item.form and item.form != "int":
        return None
    kinds = set(map(type, xs))
    if not kinds <= ({int} if item.form else PLAINLY[item.base]):
        return False
    if xs and (item.low is not None or item.high is not None):
        if kinds != {int}:
            return None  # `nan` is neither below nor above anything
        return (item.low is None or min(xs) >= item.low) and (item.high is None or max(xs) <= item.high)
    return True


def fits(v, spec):
    """A fast look: True when a value certainly is of its kind, False when that needs a closer one."""
    base, c = spec.base, v.__class__
    if base == "number":
        return (c is int or c is float and spec.form != "int") and (spec.low is None or v >= spec.low) and (spec.high is None or v <= spec.high)
    if base == "list" and c is list and not spec.key:
        item = spec.item
        if item is None or item.base == "any":
            return True
        if item.base in PLAINLY:
            quick = every(v, item)
            return quick if quick is not None else all(fits(x, item) for x in v)
        if item.base == "list" and item.item and item.item.base in PLAINLY and not item.key and set(map(type, v)) == {list}:
            quick = every(list(chain.from_iterable(v)), item.item)
            if quick is not None:
                return quick
        return all(fits(x, item) for x in v)
    if spec.plain():
        return base in PLAINLY and c in PLAINLY[base]
    return False


PLAINLY = {"number": {int, float}, "text": {str}, "bool": {bool}}


def check(v, spec, what):
    return v if fits(v, spec) else B.check_kind(v, spec, what)


RUNTIME = {"_call": call, "_fallback": fallback, "_attempt": attempt, "_settle": settle, "_put": put, "_one": one, "_two": two,
           "_range": counting, "_show": show, "_failed": failed, "_not_list": not_list, "_truth": truth, "_text": text, "_bool": boolean,
           "_eq": equal, "_less": less, "_arith": arith, "_in": inside, "_match": match, "_index": index, "_check": check, "_as": B.read_as, "_promise": keep_promise,
           "_too_long": too_long, "_rounds": turns, "_times": repeat, "_D": DEFAULT, "_NUM": NUM, "_ADD": (int, float, str, list), "_ORDER": (int, float, str), "_div": div, "_floor": floor, "_rest": rest,
           "_count": count, "_found": found, "_groups": groups, "_group": group, "_sort": B.sort, "_sum": B.add_up, "_ranked": B.ranked, "_zero": zero, "_json": B.from_json, "_risky": {}, "_recall": recall, "_many": many, "_sift": lambda xs, keep: [x for x, k in zip(xs, keep) if k], "_table": B.table, "_SIZED": SIZED, "_gone": gone, "_GONE": GONE}


def give_rule(rule, direct, fields):
    """Let the `where` of a shape use its compiled form."""
    def holds(v):
        return direct(*map(v.get, fields))
    holds.direct = direct
    rule[2] = holds


def explain(exc, lines):
    """Any exception from compiled code as a Problem at its Ground line."""
    tb, spot, outer = exc.__traceback__, None, {}
    while tb:
        if tb.tb_frame.f_code.co_filename == FILE and not tb.tb_frame.f_code.co_name.startswith("rule"):
            outer = {**outer, **spot.tb_frame.f_locals} if spot and tb.tb_frame.f_code.co_name[0] == "<" else {}  # a part of the same function
            spot = tb
        tb = tb.tb_next
    if isinstance(exc, LOST):
        exc = lost(exc) or exc
    if isinstance(exc, Problem):
        p = exc
    elif isinstance(exc, NameError):
        name = str(exc).split("'")[1].split("_", 1)[-1]
        p = Problem("undefined", f"`{name}` has no value yet", None, "its `let` runs later than this line")
    elif isinstance(exc, RecursionError):
        p = Problem("depth", "a function calls itself without end", None, "check the case that stops the recursion, or use a loop")
    elif isinstance(exc, TypeError) and "positional argument" in str(exc):
        p = bug("a function was given the wrong number of arguments", str(exc).replace("v_", ""))
    else:
        p = Problem("type", f"{exc.__class__.__name__}: {exc}")
    if spot:
        p.file, p.line = lines[spot.tb_lineno - 1]
        if p.values is None:
            p.values = {k[2:]: v for k, v in {**outer, **spot.tb_frame.f_locals}.items() if k.startswith("v_")}
    return p
