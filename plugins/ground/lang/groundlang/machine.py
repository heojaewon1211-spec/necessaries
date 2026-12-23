"""The reference interpreter. It runs programs that use `guess`, because it can follow a guess through every
value and branch. Programs without one go through compiler.py, which must behave the same."""
import os
import sys

from . import builtin as B
from . import hot
from .builtin import Failure, bug, kind, text
from .check import TRUTH, Function, arrange, function, near, target
from .syntax import Problem

SHOW_DEFAULT = 200
MAX_DEPTH = 400


class Guess:
    """A value that rests on something unverified. `why` is a frozenset of (place, value, reason)."""
    __slots__ = ("v", "why")

    def __init__(self, v, why):
        self.v, self.why = v, why


NO_WHY = frozenset()
guessing = False  # stays False until a `guess` runs, so programs without one pay nothing


def strip(v):
    """Return (plain value, reasons), looking inside lists and maps."""
    if not guessing:
        return v, NO_WHY
    if isinstance(v, Guess):
        inner, why = strip(v.v)
        return inner, why | v.why
    if isinstance(v, list):
        parts = [strip(x) for x in v]
        why = NO_WHY.union(*(w for _, w in parts))
        return ([x for x, _ in parts], why) if why else (v, why)
    if isinstance(v, dict):
        parts = {k: strip(x) for k, x in v.items()}
        why = NO_WHY.union(*(w for _, w in parts.values()))
        return ({k: x for k, (x, _) in parts.items()}, why) if why else (v, why)
    return v, NO_WHY


def wrap(v, why):
    if not why:
        return v
    if isinstance(v, Guess):
        return Guess(v.v, v.why | why)
    return Guess(v, why)


class Return(Exception):
    def __init__(self, value):
        self.value = value


class Jump(Exception):
    why = NO_WHY  # the guesses that decided this jump


class Break(Jump):
    pass


class Continue(Jump):
    pass


DEFAULT = object()  # stands for an argument left to its default


def changed(body):
    """Names a block may change, so that they carry the guess that decided whether it ran."""
    out = set()
    for s in body:
        k = s[0]
        if k == "set":
            e = s[2]
            while e[0] != "name" and e[0] in ("index", "field"):
                e = e[2]
            if e[0] == "name":
                out.add(e[2])
        elif k == "expr" and s[2][0] == "call":
            _, _, callee, args = s[2]
            first = callee[2] if callee[0] == "field" else (args[0] if args else None)
            if first and first[0] == "name":
                out.add(first[2])
        elif k == "if":
            for _, b in s[2]:
                out |= changed(b)
            out |= changed(s[3])
        elif k in ("for", "while"):
            out |= changed(s[4])
    return out


def jumps(body, words):
    """Does a block contain one of these jumps, outside loops of its own for break and continue?"""
    for s in body:
        if s[0] in words:
            return True
        if s[0] == "if" and (any(jumps(b, words) for _, b in s[2]) or jumps(s[3], words)):
            return True
        if s[0] in ("for", "while") and "return" in words and jumps(s[4], ("return",)):
            return True
    return False


def mark(fr, names, why):
    if why:
        for n in names:
            if n in fr:
                fr[n] = wrap(fr[n], why)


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
    ka, kb = kind(a), kind(b)
    if ka != kb and "none" not in (ka, kb):
        raise bug(f"comparing {ka} with {kb} is always false", "convert one side: `number(x)` or `text(x)`")
    return a == b


def less(op, a, b):
    if kind(a) != kind(b) or kind(a) not in ("number", "text"):
        raise bug(f"cannot order {kind(a)} and {kind(b)}")
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def arith(op, a, b):
    ka, kb = kind(a), kind(b)
    if op == "+" and ka == kb and ka in ("text", "list", "number"):
        return a + b
    if ka != "number" or kb != "number":
        raise bug(f"cannot compute {ka} {op} {kb}", 'to build text write "{a} and {b}"' if "text" in (ka, kb) else None)
    if op in ("/", "//", "%") and b == 0:
        raise Failure("division by zero")
    return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "//": lambda: a // b, "%": lambda: a % b}[op]()


def inside(a, b):
    kb = kind(b)
    if kb == "map" and kind(a) in ("list", "map"):
        raise bug(f"a map key cannot be a {kind(a)}")
    if kb == "map" or kb == "list":
        return a in b
    if kb == "text" and kind(a) == "text":
        return a in b
    raise bug(f"cannot look for {kind(a)} in {kb}")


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
        raise Failure(f"the map has no key {text(i)!r}; it has: {', '.join(map(str, list(c)[:12])) or 'nothing'}", near(str(i), c) or "handle the missing case: `m.key ?? default`")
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


def too_long(most):
    return Problem("limit", f"the loop is still going after its limit of {most} rounds", None, "the condition may never become false; if it is right, raise `upto`")


class Machine:
    def __init__(self, strict=False, main=None):
        """`main`, when given, is the program whose guess-free parts may run as compiled Python."""
        self.strict, self.heat = strict, hot.Heat(main) if main else None
        self.pc = NO_WHY   # reasons governing the branch being run
        # When a guess decides whether a jump happens, everything after it depends on the guess too:
        self.after_return, self.after_break = NO_WHY, NO_WHY  # up to the end of the function, or of the loop
        self.rested = {}   # reasons that reached the output, in order
        self.depth = 0

    # -- functions
    def call(self, f, args):
        if isinstance(f, Guess):
            return wrap(self.call(f.v, args), f.why)
        if isinstance(f, Function):
            if not f.arity[0] <= len(args) <= f.arity[1]:
                raise bug(f"`{f.name}` takes {len(f.params)} argument(s), got {len(args)}")
            if self.heat and not self.pc and f.native is not False:
                f.calls += 1
                if f.calls > hot.HOT:
                    if f.native is None:
                        f.native = self.heat.build(f) or False
                    if f.native:
                        done, result = self.heat.run(f.native, args)
                        if done:
                            return result
            frame = {None: NO_WHY}
            self.depth += 1
            kept, self.after_return, self.after_break = (self.pc, self.after_return, self.after_break), NO_WHY, NO_WHY
            if self.depth > MAX_DEPTH:
                raise Problem("depth", f"`{f.name}` calls itself more than {MAX_DEPTH} deep", None, "check the case that stops the recursion, or use a loop")
            try:
                for i, (p, spec, default) in enumerate(f.specs):
                    v = args[i] if i < len(args) else DEFAULT
                    if v is DEFAULT:
                        v = self.expr(default, f.unit)(frame)
                    if spec:
                        B.check_kind(strip(v)[0], spec, f"`{f.name}`: `{p}`")
                    frame[p] = v
                if f.code is None:
                    f.code = self.block(f.body, f.unit)
                try:
                    f.code(frame)
                    result = None
                except Return as r:
                    result = r.value
                if f.gives:
                    B.check_kind(strip(result)[0], f.gives, f"the result of `{f.name}`")
            except Problem as p:
                p.line, p.file = p.line or f.line, p.file or f.unit
                raise
            finally:
                self.depth -= 1
                self.pc, self.after_return, self.after_break = kept
            return wrap(result, frame[None])
        if hasattr(f, "bname"):
            if f.bname == "push":  # it changes the list itself, so the list must not be copied
                f(args[0].v if isinstance(args[0], Guess) else args[0], args[1])
                return args[0]
            why, plain = set(), []
            for a in args:
                if isinstance(a, Function) or getattr(a, "lam", None):
                    plain.append(self.callback(a, why))
                else:
                    v, w = strip(a)
                    why |= w
                    plain.append(v)
            if why and f.bname in ("write", "run", "run_status", "fetch"):
                if self.strict:
                    raise Problem("guess", f"--strict: `{f.bname}` would use an unverified value ({sorted(why)[0][1]}: {sorted(why)[0][2]})", None, "verify it, then use `settle x by evidence`")
                for w in sorted(why):
                    self.rested.setdefault(w, len(self.rested) + 1)
            return wrap(f(*plain), frozenset(why))
        if getattr(f, "lam", None):
            return f(*args)
        raise bug(f"{kind(f)} cannot be called")

    def callback(self, f, why):
        def g(*args):
            v, w = strip(self.call(f, list(args)))
            why.update(w)
            return v
        return g

    # -- statements compile to python closures taking a frame (a dict)
    def block(self, body, unit):
        steps = [(self.stmt(s, unit), s[1]) for s in body if s[0] not in ("fn", "use")]

        def go(fr):
            for step, line in steps:
                try:
                    step(fr)
                except (Problem, TypeError, ValueError, ArithmeticError, AttributeError) as p:
                    if not isinstance(p, Problem):
                        p = Problem("type", f"{p.__class__.__name__}: {p}")
                    if p.line is None or p.file is None:
                        p.line = p.line or line
                        p.file = p.file or unit
                    if p.values is None:
                        p.values = {k: strip(v)[0] for k, v in fr.items() if k is not None}
                    raise p from None
        return go

    def governed(self, why, fr, body):
        if not why:
            return body(fr)
        saved, self.pc = self.pc, self.pc | why
        fr[None] = fr.get(None, NO_WHY) | why
        try:
            body(fr)
        except Jump as j:
            j.why |= why
            raise
        finally:
            self.pc = saved | self.after_return | self.after_break

    def looped(self, names, go):
        """Run a loop; what a `break` inside it left behind ends with the loop, except in the names it changed."""
        def whole(fr):
            pc, before = self.pc, self.after_break
            try:
                go(fr)
            finally:
                mark(fr, names, self.after_break - before)
                self.after_break = before
                self.pc = pc | self.after_return
        return whole

    def stmt(self, s, u):
        k = s[0]
        if k == "let":
            name, value = s[2], self.expr(s[3], u)

            def go(fr):
                fr[name] = wrap(value(fr), self.pc)
        elif k == "set":
            value, target = self.expr(s[3], u), s[2]
            if target[0] == "name":
                name = target[2]

                def go(fr):
                    fr[name] = wrap(value(fr), self.pc)
            else:
                box = self.expr(target[2], u)
                key = self.expr(target[3], u) if target[0] == "index" else (lambda fr, n=target[3]: n)

                def go(fr):
                    c, i = box(fr), strip(key(fr))[0]
                    put(c.v if isinstance(c, Guess) else c, i, wrap(value(fr), self.pc))
        elif k == "if":
            arms = [(self.expr(c, u), self.block(b, u)) for c, b in s[2]]
            other, names = self.block(s[3], u), changed([s])
            leaves, skips = jumps([s], ("return",)), jumps([s], ("break", "continue"))

            def go(fr):
                why = NO_WHY
                for cond, body in arms:
                    v, w = strip(cond(fr))
                    why |= w
                    if boolean(v, "an `if` condition"):
                        break
                else:
                    body = other
                if why and leaves:
                    self.after_return |= why
                if why and skips:
                    self.after_break |= why
                try:
                    self.governed(why, fr, body)
                finally:
                    mark(fr, names, why)
        elif k == "for":
            names, seq, body, touched = s[2], self.expr(s[3], u), self.block(s[4], u), changed(s[4])
            native = self.heat and self.heat.loop(s, u)

            def go(fr):
                xs = seq(fr)
                why = NO_WHY
                if isinstance(xs, Guess):
                    xs, why = xs.v, xs.why
                if kind(xs) == "map":
                    pairs = list(xs.items())
                elif kind(xs) == "list":
                    pairs = list(enumerate(xs)) if len(names) == 2 else xs[:]
                else:
                    raise bug(f"`for` needs a list or a map, got {kind(xs)}", "for text use `lines(x)` or `split(x, \"\")`" if kind(xs) == "text" else None)
                if kind(xs) == "map" and len(names) == 1:
                    raise bug("looping over a map needs two names", "write `for key, value in m`, or `for key in keys(m)`")
                if native and not why and not self.pc and native(fr, xs):
                    return

                def once(fr):
                    if len(names) == 2:
                        fr[names[0]], fr[names[1]] = item
                    else:
                        fr[names[0]] = item
                    body(fr)
                for item in pairs:
                    try:
                        self.governed(why, fr, once)
                    except Break as j:
                        mark(fr, touched, j.why | why)
                        break
                    except Continue as j:
                        mark(fr, touched, j.why)
                mark(fr, touched, why)
            go = self.looped(touched, go)
        elif k == "while":
            cond, limit, body, touched = self.expr(s[2], u), self.expr(s[3], u), self.block(s[4], u), changed(s[4])
            native = self.heat and self.heat.loop(s, u)

            def go(fr):
                if native and not self.pc and native(fr):
                    return
                most, n = rounds(strip(limit(fr))[0]), 0
                while True:
                    v, why = strip(cond(fr))
                    mark(fr, touched, why)
                    if not boolean(v, "a `while` condition"):
                        return
                    if n >= most:
                        raise too_long(most)
                    n += 1
                    try:
                        self.governed(why, fr, body)
                    except Break as j:
                        mark(fr, touched, j.why)
                        return
                    except Continue as j:
                        mark(fr, touched, j.why)
            go = self.looped(touched, go)
        elif k == "return":
            value = self.expr(s[2], u)
            promises = [(line, self.expr(e, u)) for line, e in s[3]] if len(s) > 3 else ()

            def go(fr):
                v = value(fr)
                if promises:
                    fr["result"] = v
                    for line, holds in promises:
                        try:
                            kept = boolean(strip(holds(fr))[0], "an `ensures` promise")
                        except Problem as p:
                            p.line = p.line or line
                            raise
                        keep_promise(kept, strip(v)[0], line, u)
                raise Return(wrap(v, self.pc))
        elif k == "break":
            def go(fr):
                raise Break
        elif k == "continue":
            def go(fr):
                raise Continue
        elif k == "show":
            value, limit = self.expr(s[2], u), s[3] and self.expr(s[3], u)

            def go(fr):
                self.show(value(fr), strip(limit(fr))[0] if limit else SHOW_DEFAULT)
        elif k == "require":
            cond, msg = self.expr(s[2], u), self.expr(s[3], u)

            def go(fr):
                if not boolean(strip(cond(fr))[0], "a `require` condition"):
                    raise Failure(text(strip(msg(fr))[0]))
        else:
            value = self.expr(s[2], u)

            def go(fr):
                value(fr)
        return go

    def show(self, v, limit):
        v, why = strip(v)
        why |= self.pc
        shown, total = render(v, limit)
        note = ""
        if why:
            for w in sorted(why):
                self.rested.setdefault(w, len(self.rested) + 1)
            note = "  [guess " + ",".join(str(n) for n in sorted(self.rested[w] for w in why)) + "]"
        for r in shown:
            sys.stdout.write(r + note + "\n")
        if total > len(shown):
            sys.stdout.write(f"... {total - len(shown)} of {total} lines not shown\n")

    # -- expressions
    def expr(self, e, u):
        k, line = e[0], e[1]
        if k == "lit":
            value = e[2]
            return lambda fr: value
        if k == "name":
            name = e[2]
            fixed = function(name, u)
            if fixed:
                return lambda fr: fixed
            shared = (u.shared.get(name) or u).globals

            def get(fr):
                if name in fr:
                    return fr[name]
                if name in shared:
                    return shared[name]
                raise Problem("undefined", f"`{name}` has no value yet", None, "its `let` runs later than this line")
            return get
        if k == "text":
            parts = [p if isinstance(p, str) else self.expr(p, u) for p in e[2]]

            def build(fr):
                out, why = [], NO_WHY
                for p in parts:
                    if isinstance(p, str):
                        out.append(p)
                    else:
                        v, w = strip(p(fr))
                        why |= w
                        out.append(text(v))
                return wrap("".join(out), why)
            return build
        if k == "list":
            items = [self.expr(x, u) for x in e[2]]
            return lambda fr: [x(fr) for x in items]
        if k == "map":
            pairs = [(self.expr(a, u), self.expr(b, u)) for a, b in e[2]]
            return lambda fr: {strip(a(fr))[0]: b(fr) for a, b in pairs}
        if k == "bin":
            f, a, b = BINARY[e[2]], self.expr(e[3], u), self.expr(e[4], u)

            def binary(fr):
                x, y = a(fr), b(fr)
                if not guessing:
                    return f(x, y)
                (x, wx), (y, wy) = strip(x), strip(y)
                return wrap(f(x, y), wx | wy)
            return binary
        if k == "logic":
            word, a, b = e[2], self.expr(e[3], u), self.expr(e[4], u)
            stop = word == "or"

            def logic(fr):
                x, wx = strip(a(fr))
                if boolean(x, f"the left side of `{word}`") is stop:
                    return wrap(x, wx)
                y, wy = strip(b(fr))
                return wrap(boolean(y, f"the right side of `{word}`"), wx | wy)
            return logic
        if k == "not":
            a = self.expr(e[2], u)

            def negate(fr):
                x, w = strip(a(fr))
                return wrap(not boolean(x, "the value after `not`"), w)
            return negate
        if k == "ifx":
            c, a, b = (self.expr(x, u) for x in e[2:5])

            def choose(fr):
                v, w = strip(c(fr))
                return wrap((a if boolean(v, "an `if` condition") else b)(fr), w)
            return choose
        if k == "fallback":
            a, b = self.expr(e[2], u), self.expr(e[3], u)

            def fallback(fr):
                try:
                    return a(fr)
                except Failure:
                    return b(fr)
            return fallback
        if k == "try":
            a = self.expr(e[2], u)

            def attempt(fr):
                try:
                    return {"ok": True, "value": a(fr), "reason": ""}
                except Failure as p:
                    return {"ok": False, "value": None, "reason": p.message}
            return attempt
        if k == "check":
            a, spec, what = self.expr(e[2], u), e[3], f"`{e[4]}`"

            def check(fr):
                v = a(fr)
                B.check_kind(strip(v)[0], spec, what)
                return v
            return check
        if k == "as":
            a, spec = self.expr(e[2], u), e[3]

            def change(fr):
                v, why = strip(a(fr))
                return wrap(B.read_as(v, spec), why)
            return change
        if k == "guess":
            a, b = self.expr(e[2], u), self.expr(e[3], u)
            place = f"{os.path.basename(u.path)}:{line}"

            def guess(fr):
                global guessing
                v, w = strip(a(fr))
                reason = text(strip(b(fr))[0]).strip()
                if not reason:
                    raise bug("a guess needs a reason", 'write `guess x because "why it is unverified"`')
                guessing = True
                return Guess(v, w | {(place, text(v)[:60], reason)})
            return guess
        if k == "settle":
            a, b = self.expr(e[2], u), self.expr(e[3], u)

            def settle(fr):
                v = strip(a(fr))[0]
                proof, w = strip(b(fr))
                if w:
                    raise bug("the evidence for `settle` is itself a guess")
                if proof is None or proof is False or proof in ("", [], {}):
                    raise Failure("the evidence for `settle` is empty")
                return v
            return settle
        if k == "lambda":
            params, body = e[2], self.expr(e[3], u)

            def make(fr):
                captured = dict(fr)  # a snapshot, so later loop rounds cannot change it

                def lam(*args):
                    if len(args) != len(params):
                        raise bug(f"this function takes {len(params)} argument(s), got {len(args)}")
                    inner = dict(captured)
                    inner.update(zip(params, args))
                    return body(inner)
                lam.lam = True
                return lam
            return make
        if k == "call":
            name, args = target(e, u)
            if name:
                f = function(name, u)
                native = self.heat and name in hot.TAKES_FUNCTION and len(args) == 2 and args[1][0] == "lambda" and self.heat.over(e, name, args, u)
                args = [self.expr(a, u) if a else (lambda fr: DEFAULT) for a in arrange(f, args)]
                if native:
                    items, action = args

                    def each(fr):
                        xs = items(fr)
                        if xs.__class__ is list and not self.pc:
                            done, result = native(fr, xs)
                            if done:
                                return result
                        return self.call(f, [xs, action(fr)])
                    return each
                return lambda fr: self.call(f, [a(fr) for a in args])
            f, args = self.expr(e[2], u), [self.expr(a, u) for a in args]
            return lambda fr: self.call(f(fr), [a(fr) for a in args])
        if k in ("index", "field"):
            box = self.expr(e[2], u)
            key = self.expr(e[3], u) if k == "index" else (lambda fr, n=e[3]: n)

            def look(fr):
                c = box(fr)
                why = NO_WHY
                if isinstance(c, Guess):
                    c, why = c.v, c.why
                i, w = strip(key(fr))
                return wrap(index(c, i), why | w)
            return look
        raise AssertionError(k)
