#!/usr/bin/env python3
"""Ground: a small language for code written by an LLM. Usage: ground.py run|check|test FILE [args] | guide"""
import difflib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import builtins_ as B  # noqa: E402
from builtins_ import Failure, bug, kind, text  # noqa: E402
from syntax import Problem, parse  # noqa: E402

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


class Break(Exception):
    pass


class Continue(Exception):
    pass


def near(name, options):
    m = difflib.get_close_matches(name, [str(o) for o in options], 1, 0.6)
    return f"did you mean `{m[0]}`?" if m else None


# ---------------------------------------------------------------- static check

class Unit:
    """One source file and the functions it can see."""

    def __init__(self, path, loading=()):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.src = f.read()
        except OSError as e:
            raise Problem("file", f"cannot read {path}: {e.strerror}") from None
        self.lines = self.src.splitlines()
        try:
            self.body = parse(self.src)
        except Problem as p:
            p.file = p.file or self
            raise
        self.fns, self.own = {}, []
        self.shared = {}  # constants from used files: name -> the unit that holds the value
        self.problems = []
        self.globals = {}
        for s in self.body:
            if s[0] == "use":
                target = os.path.join(os.path.dirname(os.path.abspath(path)), s[2])
                if target in loading:
                    raise Problem("use", f"`{s[2]}` uses this file in a circle", s[1], None, self)
                if not os.path.isfile(target):
                    raise Problem("use", f"`{s[2]}` does not exist next to this file", s[1], None, self)
                lib = load(target, loading + (os.path.abspath(path),))
                for n, f in lib.fns.items():
                    if self.fns.get(n, f) is not f:
                        self.note(s[1], "duplicate", f"`{n}` comes from two different files")
                    self.fns[n] = f
                self.shared.update(lib.shared)
                self.shared.update({t[2]: lib for t in lib.body if t[0] == "let" and not t[4]})
            elif s[0] == "fn":
                if s[2] in self.fns or s[2] in B.PURE or s[2] in B.EFFECT:
                    self.note(s[1], "duplicate", f"`{s[2]}` is already defined" + (" as a built-in" if s[2] not in self.fns else ""), "rename it")
                f = Function(s, self)
                self.fns[s[2]] = f
                self.own.append(f)
        Checker(self).run()

    def note(self, line, code, message, fix=None):
        self.problems.append(Problem(code, message, line, fix, self))


UNITS = {}


def load(path, loading=()):
    path = os.path.abspath(path)
    if path not in UNITS:
        UNITS[path] = Unit(path, loading)
    return UNITS[path]


class Function:
    def __init__(self, node, unit):
        _, self.line, self.name, self.params, self.effect, self.examples, self.body = node
        self.unit, self.code = unit, None
        self.arity = (len(self.params), len(self.params))


class Checker:
    def __init__(self, unit):
        self.u, self.scopes, self.fn, self.loops = unit, [dict.fromkeys(unit.shared, False)], None, 0

    def run(self):
        for s in self.u.body:
            if s[0] != "fn":
                self.stmt(s)
        for f in self.u.own:
            self.fn, self.loops = f, 0
            if not f.effect and not f.examples:
                self.u.note(f.line, "no-example", f"`{f.name}` has no example", f"add `example {f.name}(...) is ...` as its first line, or mark it `effect` if it touches files, commands or output")
            self.scopes = [self.scopes[0], {}]
            for p in f.params:
                self.declare(p, False, f.line)
            for line, call, want in f.examples:
                if f.effect:
                    self.u.note(line, "example", f"`{f.name}` is an `effect` function, and examples are only for pure ones", "move the logic to a pure function and give that one the example")
                saved, self.scopes = self.scopes, self.scopes[:1]
                self.expr(call)
                if want:
                    self.expr(want)
                self.scopes = saved
            self.block(f.body)
            self.scopes = self.scopes[:1]

    def declare(self, name, mutable, line):
        if any(name in s for s in self.scopes):
            self.u.note(line, "shadow", f"`{name}` is already defined here", f"to change it declare it with `var` and write `{name} = ...`; otherwise pick a new name")
        elif name in self.u.fns or name in B.PURE or name in B.EFFECT:
            self.u.note(line, "shadow", f"`{name}` is a function", "pick another name")
        self.scopes[-1][name] = mutable

    def block(self, body):
        self.scopes.append({})
        for i, s in enumerate(body):
            self.stmt(s)
            if s[0] in ("return", "break", "continue") and i + 1 < len(body):
                self.u.note(body[i + 1][1], "unreachable", f"this line can never run: line {s[1]} already leaves the block")
        self.scopes.pop()

    def needs_effect(self, what, line):
        if self.fn and not self.fn.effect:
            self.u.note(line, "effect", f"{what} is an effect, but `{self.fn.name}` is pure", f"write `fn {self.fn.name}(...) effect`, or pass the data in as a parameter")

    def stmt(self, s):
        k, line = s[0], s[1]
        if k == "let":
            self.expr(s[3])
            self.declare(s[2], s[4], line)
        elif k == "set":
            self.expr(s[3])
            if s[2][0] == "name":
                name = s[2][2]
                scope = next((c for c in reversed(self.scopes) if name in c), None)
                if scope is None:
                    self.u.note(line, "undefined", f"`{name}` is not defined", near(name, self.visible()) or f"write `var {name} = ...` first")
                elif not scope[name]:
                    self.u.note(line, "constant", f"`{name}` cannot change: it was made with `let`, `for` or as a parameter", f"declare it with `var {name} = ...`")
                elif self.fn and scope is self.scopes[0]:
                    self.u.note(line, "global", f"a function cannot change the top-level `{name}`", "return the new value instead")
            else:
                self.expr(s[2])
        elif k == "if":
            for cond, body in s[2]:
                self.expr(cond)
                self.block(body)
            self.block(s[3])
        elif k in ("for", "while"):
            self.scopes.append({})
            if k == "for":
                self.expr(s[3])
                for n in s[2]:
                    self.declare(n, False, line)
            else:
                self.expr(s[2])
                self.expr(s[3])
            self.loops += 1
            self.block(s[4])
            self.loops -= 1
            self.scopes.pop()
        elif k == "return":
            if not self.fn:
                self.u.note(line, "return", "`return` outside a function", "use `exit(0)`")
            self.expr(s[2])
        elif k in ("break", "continue"):
            if not self.loops:
                self.u.note(line, k, f"`{k}` outside a loop")
        elif k == "show":
            self.needs_effect("`show`", line)
            self.expr(s[2])
            if s[3]:
                self.expr(s[3])
        elif k == "require":
            self.expr(s[2])
            self.expr(s[3])
        elif k == "expr":
            e = s[2]
            if e[0] != "call":
                self.u.note(line, "unused", "this value is computed and thrown away", "assign it, `show` it, or delete the line")
            elif e[2][0] == "name" and e[2][2] in B.PURE and e[2][2] != "push":
                self.u.note(line, "unused", f"`{e[2][2]}` returns a new value and changes nothing", f"use the result: `let x = {e[2][2]}(...)`")
            self.expr(e)

    def visible(self):
        return [n for s in self.scopes for n in s] + list(self.u.fns) + list(B.PURE) + list(B.EFFECT)

    def expr(self, e):
        k, line = e[0], e[1]
        if k == "name":
            n = e[2]
            if any(n in s for s in self.scopes):
                return
            if n in B.EFFECT or (n in self.u.fns and self.u.fns[n].effect):
                self.needs_effect(f"`{n}`", line)
            elif n not in self.u.fns and n not in B.PURE:
                self.u.note(line, "undefined", f"`{n}` is not defined", near(n, self.visible()))
        elif k == "call":
            self.expr(e[2])
            for a in e[3]:
                self.expr(a)
            if e[2][0] == "name" and not any(e[2][2] in s for s in self.scopes):
                n = e[2][2]
                f = self.u.fns.get(n) or B.PURE.get(n) or B.EFFECT.get(n)
                if f and not f.arity[0] <= len(e[3]) <= f.arity[1]:
                    lo, hi = f.arity
                    self.u.note(line, "arguments", f"`{n}` takes {lo if lo == hi else f'{lo} to {hi}'} argument(s), got {len(e[3])}")
        elif k == "lambda":
            self.scopes.append({})
            for p in e[2]:
                self.declare(p, False, line)
            self.expr(e[3])
            self.scopes.pop()
        elif k == "map":
            for a, b in e[2]:
                self.expr(a)
                self.expr(b)
        elif k in ("list", "text"):
            for x in e[2]:
                if not isinstance(x, str):
                    self.expr(x)
        elif k != "lit":
            for x in e[2:]:
                if isinstance(x, tuple):
                    self.expr(x)


# ---------------------------------------------------------------- evaluation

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
    if op in "/%" and b == 0:
        raise Failure("division by zero")
    return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b}[op]()


def inside(a, b):
    kb = kind(b)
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
for _op in "+-*/%":
    BINARY[_op] = lambda a, b, op=_op: arith(op, a, b)


def index(c, i):
    k = kind(c)
    if k == "map":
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


def boolean(v, what):
    if v is True or v is False:
        return v
    hints = {"list": "write `len(x) > 0`", "text": 'write `x != ""`', "map": "write `len(x) > 0`", "none": "write `x != none`", "number": "write `x != 0`"}
    raise bug(f"{what} must be true or false, got {kind(v)}", hints.get(kind(v)))


class Machine:
    def __init__(self, out=None):
        self.out = out or sys.stdout
        self.pc = NO_WHY   # reasons governing the branch being run
        self.rested = {}   # reasons that reached the output, in order
        self.depth = 0

    # -- functions
    def call(self, f, args):
        if isinstance(f, Guess):
            return wrap(self.call(f.v, args), f.why)
        if isinstance(f, Function):
            if len(args) != len(f.params):
                raise bug(f"`{f.name}` takes {len(f.params)} argument(s), got {len(args)}")
            frame = dict(zip(f.params, args))
            frame[None] = NO_WHY
            self.depth += 1
            if self.depth > MAX_DEPTH:
                raise Problem("depth", f"`{f.name}` calls itself more than {MAX_DEPTH} deep", None, "check the case that stops the recursion, or use a loop")
            try:
                if f.code is None:
                    f.code = self.block(f.body, f.unit)
                f.code(frame)
                result = None
            except Return as r:
                result = r.value
            except Problem as p:
                p.file = p.file or f.unit
                raise
            finally:
                self.depth -= 1
            return wrap(result, frame[None])
        if hasattr(f, "bname"):
            if f.bname == "push":
                return f(*args)
            why, plain = set(), []
            for a in args:
                if isinstance(a, Function) or getattr(a, "lam", None):
                    plain.append(self.callback(a, why))
                else:
                    v, w = strip(a)
                    why |= w
                    plain.append(v)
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
                except Problem as p:
                    if p.line is None or p.file is None:
                        p.line = p.line or line
                        p.file = p.file or unit
                    if p.values is None:
                        p.values = {k: strip(v)[0] for k, v in fr.items() if k is not None}
                    raise
        return go

    def governed(self, why, fr, body):
        if not why:
            return body(fr)
        saved, self.pc = self.pc, self.pc | why
        fr[None] = fr.get(None, NO_WHY) | why
        try:
            body(fr)
        finally:
            self.pc = saved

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
                    c = c.v if isinstance(c, Guess) else c
                    if kind(c) == "list":
                        index(c, i)
                    elif kind(c) != "map":
                        raise bug(f"cannot assign inside {kind(c)}")
                    c[i] = wrap(value(fr), self.pc)
        elif k == "if":
            arms = [(self.expr(c, u), self.block(b, u)) for c, b in s[2]]
            other = self.block(s[3], u)

            def go(fr):
                why = NO_WHY
                for cond, body in arms:
                    v, w = strip(cond(fr))
                    why |= w
                    if boolean(v, "an `if` condition"):
                        return self.governed(why, fr, body)
                return self.governed(why, fr, other)
        elif k == "for":
            names, seq, body = s[2], self.expr(s[3], u), self.block(s[4], u)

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

                def once(fr):
                    if len(names) == 2:
                        fr[names[0]], fr[names[1]] = item
                    else:
                        fr[names[0]] = item
                    body(fr)
                for item in pairs:
                    try:
                        self.governed(why, fr, once)
                    except Break:
                        break
                    except Continue:
                        pass
        elif k == "while":
            cond, limit, body = self.expr(s[2], u), self.expr(s[3], u), self.block(s[4], u)

            def go(fr):
                most, n = strip(limit(fr))[0], 0
                while True:
                    v, why = strip(cond(fr))
                    if not boolean(v, "a `while` condition"):
                        return
                    if n >= most:
                        raise Problem("limit", f"the loop is still going after its limit of {most} rounds", None, "the condition may never become false; if it is right, raise `upto`")
                    n += 1
                    try:
                        self.governed(why, fr, body)
                    except Break:
                        return
                    except Continue:
                        pass
        elif k == "return":
            value = self.expr(s[2], u)

            def go(fr):
                raise Return(wrap(value(fr), self.pc))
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
        rows = [text(x) for x in v] if isinstance(v, list) else [text(v)]
        rows = [r for row in rows for r in (row.split("\n") if row else [""])]
        shown = rows[:max(0, int(limit))]
        mark = ""
        if why:
            for w in sorted(why):
                self.rested.setdefault(w, len(self.rested) + 1)
            mark = "  [guess " + ",".join(str(n) for n in sorted(self.rested[w] for w in why)) + "]"
        for r in shown:
            self.emit(r + mark)
        if len(rows) > len(shown):
            self.emit(f"... {len(rows) - len(shown)} of {len(rows)} lines not shown")

    def emit(self, line):
        self.out.write(line.encode("utf-8", "replace").decode("utf-8") + "\n")

    # -- expressions
    def expr(self, e, u):
        k, line = e[0], e[1]
        if k == "lit":
            value = e[2]
            return lambda fr: value
        if k == "name":
            name = e[2]
            fixed = u.fns.get(name) or B.PURE.get(name) or B.EFFECT.get(name)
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
            f, args = self.expr(e[2], u), [self.expr(a, u) for a in e[3]]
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


def push(xs, v):
    xs = xs.v if isinstance(xs, Guess) else xs
    if kind(xs) != "list":
        raise bug(f"push: argument 1 must be list, got {kind(xs)}")
    xs.append(v)
    return xs


push.arity, push.bname = (2, 2), "push"
B.PURE["push"] = push


# ---------------------------------------------------------------- command line

def report(p):
    where = p.file.path if p.file else "ground"
    if p.file and not os.path.relpath(where).startswith(".."):
        where = os.path.relpath(where)
    rows = [f"{where}:{p.line or 1}: {p.code}: {p.message}"]
    if p.file and p.line and p.line <= len(p.file.lines):
        rows.append(f"    {p.line} | {p.file.lines[p.line - 1].strip()}")
    if p.fix:
        rows.append(f"    fix: {p.fix}")
    if p.values:
        vals = ", ".join(f"{k}={text(v)[:60]!r}" if isinstance(v, str) else f"{k}={text(v)[:60]}" for k, v in list(p.values.items())[-8:] if not callable(v) and not isinstance(v, Function))
        if vals:
            rows.append(f"    values here: {vals}")
    return "\n".join(rows)


def problems():
    return [p for u in UNITS.values() for p in u.problems]


def prepare(path):
    unit = load(path)
    found = problems()
    if found:
        print("\n".join(report(p) for p in found), file=sys.stderr)
        print(f"{len(found)} problem(s); nothing was run", file=sys.stderr)
        raise SystemExit(2)
    return unit


def execute(unit, machine):
    # A library's top level runs first, so its functions can see its constants.
    for s in unit.body:
        if s[0] == "use":
            lib = load(os.path.join(os.path.dirname(unit.path), s[2]))
            if not lib.globals.get(None):
                execute(lib, machine)
    unit.globals[None] = NO_WHY | {("ran", "", "")}
    machine.block(unit.body, unit)(unit.globals)


def test(unit):
    machine = Machine()
    execute_constants(machine)
    passed, failed = 0, []
    for u in UNITS.values():
        for f in u.own:
            for line, call, want in f.examples:
                try:
                    got = strip(machine.expr(call, u)(u.globals))[0]
                    if want is None:
                        failed.append(Problem("example", f"expected `{f.name}` to fail, got {text(got)}", line, None, u))
                        continue
                    exp = strip(machine.expr(want, u)(u.globals))[0]
                    if kind(got) == kind(exp) and got == exp:
                        passed += 1
                    else:
                        failed.append(Problem("example", f"got {text(got)}, expected {text(exp)}", line, None, u))
                except Failure as p:
                    if want is None:
                        passed += 1
                    else:
                        failed.append(Problem("example", f"failed: {p.message}", line, p.fix, u))
                except Problem as p:
                    failed.append(Problem("example", f"{p.message} (line {p.line or line})", line, p.fix, u))
    for p in failed:
        print(report(p))
    print(f"{passed} example(s) passed, {len(failed)} failed")
    return 1 if failed else 0


def execute_constants(machine):
    """Run only top-level `let`s that need no effects, so examples can use constants."""
    def calls_effect(n, u):
        if isinstance(n, (list, tuple)):
            if len(n) == 3 and n[0] == "name" and (n[2] in B.EFFECT or (n[2] in u.fns and u.fns[n[2]].effect)):
                return True
            return any(calls_effect(x, u) for x in n)
        return False
    for u in UNITS.values():
        for s in u.body:
            if s[0] == "let" and not calls_effect(s[3], u):
                try:
                    machine.block([s], u)(u.globals)
                except Problem:
                    pass  # it depended on something with effects


def main(argv):
    sys.setrecursionlimit(20000)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    if argv[:1] == ["guide"]:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "GUIDE.md"), encoding="utf-8") as f:
            print(f.read())
        return 0
    strict = "--strict" in argv[:2]
    if strict:
        argv.remove("--strict")
    if len(argv) < 2 or argv[0] not in ("run", "check", "test"):
        print(__doc__, file=sys.stderr)
        return 2
    B.ARGS[:] = argv[2:]
    machine = Machine()
    code = 0
    try:
        unit = prepare(argv[1])
        if argv[0] == "check":
            print("ok")
            return 0
        if argv[0] == "test":
            return test(unit)
        try:
            execute(unit, machine)
        except SystemExit as e:
            code = e.code
    except Problem as p:
        sys.stdout.flush()
        print(report(p), file=sys.stderr)
        code = 1
    except RecursionError:
        print("ground: the program is nested too deeply", file=sys.stderr)
        code = 1
    if machine.rested:
        print("\nThis output rests on guesses:")
        for (place, value, reason), n in machine.rested.items():
            print(f"  [guess {n}] {value} at {place}: {reason}")
        if strict and not code:
            code = 3
    return code


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        sys.exit(1)
