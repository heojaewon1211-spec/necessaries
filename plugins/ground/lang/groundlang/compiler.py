"""Turns checked Ground units into one Python module. Used for programs without `guess`; machine.py is the
reference for what the result must do. Every Python line remembers its Ground line, so errors point home."""
import sys

from . import builtin as B
from .builtin import Failure, bug, kind, text
from .check import Function, arrange, function, infer, target
from .machine import DEFAULT, arith, boolean, equal, index, inside, keep_promise, less, match, put, render, rounds, too_long
from .syntax import Problem

FILE = "<ground>"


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


def fallback(a, b):
    try:
        return a()
    except Failure:
        return b()


def attempt(a):
    try:
        return {"ok": True, "value": a(), "reason": ""}
    except Failure as p:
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


RUNTIME = {"_call": call, "_fallback": fallback, "_attempt": attempt, "_settle": settle, "_put": put, "_one": one, "_two": two,
           "_range": counting, "_show": show, "_failed": failed, "_not_list": not_list, "_truth": truth, "_text": text, "_bool": boolean,
           "_eq": equal, "_less": less, "_arith": arith, "_in": inside, "_match": match, "_index": index, "_check": B.check_kind, "_as": B.read_as, "_promise": keep_promise,
           "_too_long": too_long, "_rounds": rounds, "_D": DEFAULT, "_NUM": (int, float), "_SIZED": (str, list, dict)}


def names_in(node, out):
    if isinstance(node, tuple):
        if len(node) == 3 and node[0] == "name":
            out.add(node[2])
        for x in node:
            if isinstance(x, (tuple, list)):
                names_in(x, out)
    elif isinstance(node, list):
        for x in node:
            names_in(x, out)
    return out


class Compiler:
    def __init__(self, main, examples=False, only=None):
        self.space = dict(RUNTIME)
        self.space.update({"b_" + n: f for t in (B.PURE, B.EFFECT) for n, f in t.items()})
        self.code, self.lines, self.pad = [], [], 1
        self.units, self.tests, self.count = [], [], 0
        self.collect(main)
        self.main = main
        self.built = [f for u in self.units for f in u.own] if only is None else only
        for f in self.built:
            self.function(f, f.unit)
        if only is not None:
            return
        for u in self.units:
            self.top(u, examples)
        if examples:
            for u in self.units:
                for f in u.own:
                    for line, want_call, want in f.examples:
                        self.tests.append((u, f, line, want is not None))
                        self.example(u, line, want_call, want)

    def collect(self, unit):
        for lib in unit.libs:
            self.collect(lib)
        if unit not in self.units:
            self.units.append(unit)
            unit.id = len(self.units)
            used = set()
            for f in unit.own:
                names_in([f.body, f.examples, f.specs], used)
            # Top-level names that functions or other files read must be global; the rest can be fast locals.
            unit.open = {s[2] for s in unit.body if s[0] == "let"} & used

    # -- output
    def emit(self, line, source):
        self.code.append("    " * self.pad + source)
        self.lines.append((self.unit, line))

    def temp(self):
        self.count += 1
        return f"_t{self.count}"

    def const(self, value):
        self.count += 1
        self.space[f"_c{self.count}"] = value
        return f"_c{self.count}"

    # -- scopes: self.where maps a Ground name to its Python name, self.kinds to its kind if that never changes
    def begin(self, unit, fn, line, source):
        self.unit, self.fn, self.where, self.kinds, self.mixed_now = unit, fn, {}, {}, False
        self.pad = 0
        self.emit(line, source)
        self.pad = 1

    def settle_kinds(self, build):
        """Assume every name keeps one kind; when an assignment disagrees, forget that name and build again."""
        self.mixed = set()
        while True:
            mark = len(self.code)
            build()
            if not self.mixed_now:
                return
            del self.code[mark:], self.lines[mark:]

    def learn(self, name, known):
        if name in self.mixed:
            known = None
        elif self.kinds.get(name, known) != known or (known is None and self.kinds.get(name)):
            self.mixed.add(name)
            self.mixed_now = True
        self.kinds[name] = known

    def python_name(self, name):
        if name in self.where:
            return self.where[name]
        owner = self.unit.shared.get(name) or self.unit
        return f"g{owner.id}_{name}"

    def function(self, f, u):
        def build():
            args = ", ".join(f"v_{p}" + ("=_D" if d else "") for p, _, d in f.specs)
            self.begin(u, f, f.line, f"def f{u.id}_{f.name}({args}):")
            for p, spec, default in f.specs:
                if default:
                    self.emit(f.line, f"if v_{p} is _D: v_{p} = {self.expr(default)}")
                self.where[p] = "v_" + p
                if spec:
                    self.check(f.line, "v_" + p, spec, f"`{f.name}`: `{p}`")
                self.mixed.add(p)
                self.kinds[p] = spec.known() if spec else None
            self.block(f.body)
            if f.gives:
                self.emit(f.line, f"return _check(None, {self.const(f.gives)}, {f'the result of `{f.name}`'!r})")
            elif not f.body:
                self.emit(f.line, "pass")
        self.settle_kinds(build)

    def check(self, line, name, spec, what):
        test = {"text": f"{name}.__class__ is not str", "number": f"{name}.__class__ not in _NUM", "bool": f"{name}.__class__ is not bool",
                "map": f"{name}.__class__ is not dict", "list": f"{name}.__class__ is not list"}.get(spec.base)
        test = "True" if not spec.plain() or not test else test
        self.emit(line, f"if {test}: _check({name}, {self.const(spec)}, {what!r})")

    def top(self, u, only_constants):
        def build():
            self.begin(u, None, 1, f"def main{u.id}():")
            shared = sorted(u.open if u is self.main else {s[2] for s in u.body if s[0] == "let"})
            if only_constants:
                shared = sorted({s[2] for s in u.body if s[0] == "let"})
            if shared:
                self.emit(1, "global " + ", ".join(f"g{u.id}_{n}" for n in shared))
            self.shared = set(shared)
            body = [s for s in u.body if s[0] not in ("fn", "use")]
            if only_constants:
                body = [s for s in body if s[0] == "let" and not self.has_effect(s[3])]
                for s in body:
                    self.emit(s[1], "try:")
                    self.pad += 1
                    self.stmt(s)
                    self.pad -= 1
                    self.emit(s[1], "except Exception: pass")  # it depends on something that needs effects
            else:
                self.block(body)
            if not body:
                self.emit(1, "pass")
        self.settle_kinds(build)

    def has_effect(self, e):
        for n in names_in(e, set()):
            f = function(n, self.unit)
            if n in B.EFFECT or (isinstance(f, Function) and f.effect):
                return True
        return False

    def example(self, u, line, want_call, want):
        n = len(self.tests)
        self.mixed = set()
        for which, e in (("got", want_call), ("want", want)):
            self.begin(u, None, line, f"def {which}{n}():")
            self.emit(line, f"return {self.expr(e) if e else None}")

    # -- statements
    def block(self, body):
        for s in body:
            self.stmt(s)

    def nest(self, body, line):
        self.pad += 1
        before = len(self.code)
        self.block(body)
        if len(self.code) == before:
            self.emit(line, "pass")
        self.pad -= 1

    def bind(self, name, known):
        local = self.fn is not None or name not in self.shared
        self.where[name] = ("v_" + name) if local else f"g{self.unit.id}_{name}"
        self.learn(name, known)
        return self.where[name]

    def infer(self, e):
        return infer(e, self.kinds, self.unit)

    def stmt(self, s):
        k, line = s[0], s[1]
        if k == "let":
            value, known = self.expr(s[3]), self.infer(s[3])
            self.emit(line, f"{self.bind(s[2], known)} = {value}")
        elif k == "set":
            e = s[2]
            value = self.expr(s[3])
            if e[0] == "name":
                self.learn(e[2], self.infer(s[3]))
                self.emit(line, f"{self.python_name(e[2])} = {value}")
            else:
                self.emit(line, f"_put({self.expr(e[2])}, {self.expr(e[3]) if e[0] == 'index' else repr(e[3])}, {value})")
        elif k == "if":
            for i, (cond, body) in enumerate(s[2]):
                self.emit(line if i == 0 else cond[1], f"{'elif' if i else 'if'} {self.cond(cond, 'an `if` condition')}:")
                self.nest(body, line)
            if s[3]:
                self.emit(line, "else:")
                self.nest(s[3], line)
        elif k == "for":
            names, seq = s[2], s[3]
            fname, args = target(seq, self.unit) if seq[0] == "call" else (None, None)
            if len(names) == 1 and fname == "range":
                source, known = f"_range({', '.join(self.expr(a) for a in args)})", "number"
            else:
                source, known = f"{'_one' if len(names) == 1 else '_two'}({self.expr(seq)})", None
            self.emit(line, f"for {', '.join(self.bind(n, known) for n in names)} in {source}:")
            self.nest(s[4], line)
        elif k == "while":
            most, n = self.temp(), self.temp()
            self.emit(line, f"{most} = _rounds({self.expr(s[3])}); {n} = 0")
            self.emit(line, f"while {self.cond(s[2], 'a `while` condition')}:")
            self.pad += 1
            self.emit(line, f"if {n} >= {most}: raise _too_long({most})")
            self.emit(line, f"{n} += 1")
            self.pad -= 1
            self.nest(s[4], line)
        elif k == "return":
            value = self.expr(s[2])
            if len(s) > 3:
                self.emit(line, f"v_result = {value}")
                saved = self.where, self.kinds
                self.where, self.kinds = {**saved[0], "result": "v_result"}, {**saved[1], "result": self.infer(s[2])}
                for at, promise in s[3]:
                    self.emit(at, f"_promise({self.cond(promise, 'an `ensures` promise')}, v_result, {at})")
                self.where, self.kinds = saved
                value = "v_result"
            if self.fn.gives:
                value = f"_check({value}, {self.const(self.fn.gives)}, {f'the result of `{self.fn.name}`'!r})"
            self.emit(line, f"return {value}")
        elif k in ("break", "continue"):
            self.emit(line, k)
        elif k == "show":
            self.emit(line, f"_show({self.expr(s[2])}, {self.expr(s[3]) if s[3] else 200})")
        elif k == "require":
            self.emit(line, f"if not {self.cond(s[2], 'a `require` condition')}: _failed({self.expr(s[3])})")
        else:
            self.emit(line, self.expr(s[2]))

    # -- expressions
    def cond(self, e, what):
        return self.expr(e) if self.infer(e) == "bool" else f"_bool({self.expr(e)}, {what!r})"

    def expr(self, e):
        return getattr(self, "e_" + e[0])(e)

    def e_lit(self, e):
        return repr(e[2]) if not isinstance(e[2], (int, float)) or isinstance(e[2], bool) else f"({e[2]!r})"

    def e_name(self, e):
        f = function(e[2], self.unit) if e[2] not in self.where else None
        if isinstance(f, Function):
            return f"f{f.unit.id}_{f.name}"
        return "b_" + e[2] if f else self.python_name(e[2])

    def e_text(self, e):
        return "''.join((" + "".join((repr(p) if isinstance(p, str) else self.expr(p) if self.infer(p) == "text" else f"_text({self.expr(p)})") + ", " for p in e[2]) + "))"

    def e_list(self, e):
        return "[" + ", ".join(self.expr(x) for x in e[2]) + "]"

    def e_map(self, e):
        return "{" + ", ".join(f"{self.expr(a)}: {self.expr(b)}" for a, b in e[2]) + "}"

    def e_logic(self, e):
        return f"({self.cond(e[3], f'the left side of `{e[2]}`')} {e[2]} {self.cond(e[4], f'the right side of `{e[2]}`')})"

    def e_not(self, e):
        return f"(not {self.cond(e[2], 'the value after `not`')})"

    def e_ifx(self, e):
        return f"({self.expr(e[3])} if {self.cond(e[2], 'an `if` condition')} else {self.expr(e[4])})"

    def e_try(self, e):
        return f"_attempt(lambda: {self.expr(e[2])})"

    def e_as(self, e):
        return f"_as({self.expr(e[2])}, {self.const(e[3])})"

    def e_check(self, e):
        return f"_check({self.expr(e[2])}, {self.const(e[3])}, {f'`{e[4]}`'!r})"

    def e_settle(self, e):
        return f"_settle({self.expr(e[2])}, {self.expr(e[3])})"

    def e_fallback(self, e):
        left, right = e[2], self.expr(e[3])
        # m.key ?? default, the common case, needs no exception
        if left[0] in ("index", "field") and left[2][0] == "name" and (left[0] == "field" or left[3][0] == "lit"):
            t, key = self.temp(), repr(left[3]) if left[0] == "field" else self.expr(left[3])
            if left[0] == "field" or isinstance(left[3][2], str):
                return f"({t}[{key}] if ({t} := {self.expr(left[2])}).__class__ is dict and {key} in {t} else {right} if {t}.__class__ is dict else _index({t}, {key}))"
        return f"_fallback(lambda: {self.expr(left)}, lambda: {right})"

    def e_bin(self, e):
        op, left, right = e[2:]
        ka, kb = self.infer(left), self.infer(right)
        a, b = self.expr(left), self.expr(right)
        small = right[0] == "lit" and right[2].__class__ is int
        if op == "matches":
            if right[0] == "lit":
                rx, t = self.const(B.rx(right[2])), self.temp()
                return f"({rx}.search({t}) is not None if ({t} := {a}).__class__ is str else _match({t}, {b}))"
            return f"_match({a}, {b})"
        if op == "in":
            return f"({a} in {b})" if kb == "text" and ka == "text" else f"_in({a}, {b})"
        if op in ("==", "!="):
            if ka == kb and ka or "none" in (ka, kb):
                return f"({a} {op} {b})"
            t, v = self.temp(), self.temp()
            slow = f"_eq({t}, {v})" if op == "==" else f"(not _eq({t}, {v}))"
            return f"({t} {op} {v} if ({t} := {a}).__class__ is ({v} := {b}).__class__ else {slow})"
        if ka == kb == "number" and (op not in ("/", "//", "%") or (right[0] == "lit" and right[2] != 0)):
            return f"({a} {op} {b})"
        if ka == kb and (op == "+" and ka in ("text", "list") or op in ("<", "<=", ">", ">=") and ka == "text"):
            return f"({a} {op} {b})"
        slow = "_less" if op in ("<", "<=", ">", ">=") else "_arith"
        t = self.temp()
        if small and (op not in ("/", "//", "%") or right[2] != 0):
            return f"({t} {op} {b} if ({t} := {a}).__class__ is int else {slow}({op!r}, {t}, {b}))"
        if op in ("/", "//", "%"):
            return f"_arith({op!r}, {a}, {b})"
        v = self.temp()
        return f"({t} {op} {v} if ({t} := {a}).__class__ is ({v} := {b}).__class__ and {t}.__class__ is int else {slow}({op!r}, {t}, {v}))"

    def e_field(self, e):
        t = self.temp()
        return f"({t}[{e[3]!r}] if ({t} := {self.expr(e[2])}).__class__ is dict and {e[3]!r} in {t} else _index({t}, {e[3]!r}))"

    def e_index(self, e):
        return f"_index({self.expr(e[2])}, {self.expr(e[3])})"

    def with_params(self, params, build):
        """Build something in which the lambda's parameters are visible, then forget them again."""
        saved = dict(self.where), dict(self.kinds)
        for p in params:
            self.where[p], self.kinds[p] = "v_" + p, None
        out = build()
        self.where, self.kinds = saved
        return out

    def e_lambda(self, e):
        params, body = e[2], e[3]
        # Outer values are copied in as defaults, so a later change to a variable cannot reach the lambda.
        outer = sorted(n for n in names_in(body, set()) if n in self.where and n not in params)
        keep = "".join(f", v_{n}={self.where[n]}" for n in outer)

        def build():
            for n in outer:
                self.where[n] = "v_" + n
            return self.expr(body)
        head = ", ".join("v_" + p for p in params) + (", *" + keep if keep else "")
        return f"(lambda {head.lstrip(', ')}: {self.with_params(params, build)})"

    def e_call(self, e):
        name, args = target(e, self.unit)
        if not name:
            return f"_call({', '.join([self.expr(e[2])] + [self.expr(a) for a in args])})"
        f = function(name, self.unit)
        args = arrange(f, args)
        if isinstance(f, Function):
            while args and args[-1] is None:
                args = args[:-1]
            return f"f{f.unit.id}_{f.name}({', '.join(self.expr(a) if a else '_D' for a in args)})"
        if name == "len":
            t = self.temp()
            return f"(len({t}) if ({t} := {self.expr(args[0])}).__class__ in _SIZED else b_len({t}))"
        if name in ("map", "filter", "any", "all") and len(args) == 2 and args[1][0] == "lambda" and len(args[1][2]) == 1:
            t, p, body = self.temp(), args[1][2][0], args[1][3]
            source = self.expr(args[0])

            def build():
                inner = self.expr(body)
                if name != "map" and self.infer(body) != "bool":
                    inner = f"_truth({inner}, {name!r})"
                return inner
            inner = self.with_params([p], build)
            loop = {"map": f"[{inner} for v_{p} in {t}]", "filter": f"[v_{p} for v_{p} in {t} if {inner}]"}.get(name, f"{name}({inner} for v_{p} in {t})")
            return f"({loop} if ({t} := {source}).__class__ is list else _not_list({name!r}, {t}))"
        return f"b_{name}({', '.join(self.expr(a) for a in args)})"

    # -- running
    def load(self):
        exec(compile("\n".join(self.code), FILE, "exec"), self.space)
        for f in self.built:
            self.space[f"f{f.unit.id}_{f.name}"].arity = f.arity

    def run(self):
        for u in self.units:
            self.space[f"main{u.id}"]()

    def explain(self, exc):
        """Any exception from compiled code as a Problem at its Ground line."""
        tb, spot = exc.__traceback__, None
        while tb:
            if tb.tb_frame.f_code.co_filename == FILE:
                spot = tb
            tb = tb.tb_next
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
            p.file, p.line = self.lines[spot.tb_lineno - 1]
            if p.values is None:
                p.values = {k[2:]: v for k, v in spot.tb_frame.f_locals.items() if k.startswith("v_")}
        return p
