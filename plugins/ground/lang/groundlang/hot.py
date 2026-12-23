"""Speed for programs that use `guess`. Where no guess can come in, a loop or function runs as compiled Python.

This is safe because it is decided twice. Once from the source: the code, and all it calls, contains no
`guess` and lets no function value in or out. And each time from the values: nothing it can read holds a
guess, and no guess decided that it runs. Then no guess can come out either, so there is nothing to follow."""
from . import builtin as B
from .check import OWN, Function, function, target

HOT = 40              # calls of a function, or rounds of a `for`, before compiling pays
BUDGET = 3_000_000    # items looked at in search of a guess, per run; after that the interpreter does it
SCALARS = {int, str, float, bool, type(None)}
ITEMS = "items" + OWN  # no program can contain this name
TAKES_FUNCTION = ("map", "filter", "any", "all", "sort", "sum", "count")


class Closed(Exception):
    """This code cannot run apart from the interpreter."""


def look(e, u, bound, free, fns):
    """Collect the variables and functions `e` uses. Raises Closed when a guess or a function value could pass."""
    if isinstance(e, list):
        for x in e:
            look(x, u, bound, free, fns)
        return
    if not isinstance(e, tuple) or not e:
        return
    k = e[0]
    if k == "lit":
        return
    if k in ("guess", "lambda", "named", "return"):
        raise Closed
    if k == "name" and len(e) == 3:
        if e[2] in bound:
            return
        if function(e[2], u):
            raise Closed  # a function used as a value
        free.add(e[2])
    elif k == "call":
        name, args = target(e, u)
        if not name or name == "python":
            raise Closed
        f = function(name, u)
        if isinstance(f, Function) and f not in fns:
            fns.append(f)
        for i, a in enumerate(args):
            if a[0] == "named":
                a = a[3]
            if i == 1 and name in TAKES_FUNCTION:
                if a[0] == "lambda":
                    look(a[3], u, bound | set(a[2]), free, fns)
                    continue
                g = function(a[2], u) if a[0] == "name" and a[2] not in bound else None
                if g:
                    if getattr(g, "bname", "") == "python":
                        raise Closed
                    if isinstance(g, Function) and g not in fns:
                        fns.append(g)
                    continue
            look(a, u, bound, free, fns)
    elif k in ("check", "as"):
        look(e[2], u, bound, free, fns)
    elif k in ("field", "index"):
        look(e[2], u, bound, free, fns)
        if k == "index":
            look(e[3], u, bound, free, fns)
    elif k == "text":
        look([x for x in e[2] if not isinstance(x, str)], u, bound, free, fns)
    elif k == "map":
        for a, b in e[2]:
            look([a, b], u, bound, free, fns)
    else:
        for x in e[2:]:
            look(x, u, bound, free, fns)


def statements(body, u, bound, free, fns, inside_function):
    """The same for statements. `bound` grows with what they define."""
    for s in body:
        k = s[0]
        if k == "let":
            look(s[3], u, bound, free, fns)
            bound.add(s[2])
        elif k == "if":
            for cond, b in s[2]:
                look(cond, u, bound, free, fns)
                statements(b, u, bound, free, fns, inside_function)
            statements(s[3], u, bound, free, fns, inside_function)
        elif k == "for":
            look(s[3], u, bound, free, fns)
            bound.update(s[2])
            statements(s[4], u, bound, free, fns, inside_function)
        elif k == "while":
            look([s[2], s[3]], u, bound, free, fns)
            statements(s[4], u, bound, free, fns, inside_function)
        elif k == "return":
            if not inside_function:
                raise Closed
            look(s[2], u, bound, free, fns)
            look([p for _, p in s[3]] if len(s) > 3 else [], u, bound | {"result"}, free, fns)
        else:
            look(s, u, bound, free, fns)


def assigned(body, out):
    for s in body:
        if s[0] == "set" and s[2][0] == "name":
            out.add(s[2][2])
        elif s[0] == "if":
            for _, b in s[2]:
                assigned(b, out)
            assigned(s[3], out)
        elif s[0] in ("for", "while"):
            assigned(s[4], out)
    return out


class Native:
    """One function, with all it calls, as Python."""

    def __init__(self, f, main):
        from .compiler import Compiler
        fns, self.reads = [f], []
        for g in fns:  # grows while it runs
            free, bound = set(), set(g.params)
            look([d for _, _, d in g.specs if d], g.unit, bound, free, fns)
            statements(g.body, g.unit, bound, free, fns, True)
            for n in free:
                owner = g.unit.shared.get(n) or g.unit
                if (owner, n) not in self.reads:
                    self.reads.append((owner, n))
        self.compiler = Compiler(main, only=fns)
        self.compiler.load()
        self.space = self.compiler.space
        self.reads = [(o, n, f"g{o.id}_{n}") for o, n in self.reads]
        self.go = self.space[f"f{f.unit.id}_{f.name}"]


class Heat:
    """Decides, for one run, what may leave the interpreter."""

    def __init__(self, main):
        self.main, self.left, self.count = main, BUDGET, 0

    def clean(self, v):
        """True when no guess and no function is anywhere inside."""
        c = v.__class__
        if c in SCALARS:
            return True
        if c is list:
            items = v
        elif c is dict:
            items = v.values()
        else:
            return False
        self.left -= 1 + len(v) // 8
        if self.left < 0:
            return False
        kinds = set(map(type, items))
        if kinds <= SCALARS:
            return True
        if not kinds <= SCALARS | {list, dict}:
            return False
        self.left -= len(v)
        try:
            return all(self.clean(x) for x in items if x.__class__ not in SCALARS)
        except RecursionError:
            return False

    def build(self, f):
        try:
            return Native(f, self.main)
        except Closed:
            return None

    def run(self, native, args):
        """(True, result), or (False, None) when a guess is in reach."""
        for a in args:
            if a.__class__ not in SCALARS and not self.clean(a):
                return False, None
        space = native.space
        for owner, name, key in native.reads:
            if name in owner.globals:
                v = owner.globals[name]
                if not self.clean(v):
                    return False, None
                space[key] = v
            else:
                space.pop(key, None)
        try:
            return True, native.go(*args)
        except Exception as e:
            raise native.compiler.explain(e) from None

    def loop(self, s, u):
        """For a loop: a function (frame, items) that runs it as Python if it can, and says whether it did."""
        body = [s if s[0] == "while" else ("for", s[1], s[2], ("name", s[1], ITEMS), s[4])]
        attempt = self.piece(u, s[1], body, None)
        return lambda fr, xs=None: attempt(fr, xs)[0]

    def over(self, e, name, args, u):
        """The same for `map(items, x -> ...)` and its relatives: (frame, items) -> (done, result)."""
        return self.piece(u, e[1], [], ("call", e[1], ("name", e[1], name), [("name", e[1], ITEMS), args[1]]))

    def piece(self, u, line, body, value):
        native, rounds, free, out = None, 0, [], []

        def prepare():
            nonlocal native, free, out
            names, bound = set(), set()
            try:
                statements(body, u, bound, names, [], False)
                look(value, u, bound, names, [])
                free = sorted(names)
                out = sorted(assigned(body, set()) & names)
                self.count += 1
                result = value or ("list", line, [("name", line, n) for n in out])
                f = Function(("fn", line, f"piece{OWN}{self.count}", [(n, None, None) for n in free], True, [], body + [("return", line, result)], None), u)
                native = Native(f, self.main)
            except Closed:
                native = False

        def attempt(fr, xs):
            nonlocal rounds
            if native is None:
                if xs is not None:
                    rounds += len(xs)
                    if rounds < HOT:
                        return False, None
                prepare()
            if not native:
                return False, None
            args = []
            for n in free:
                if n == ITEMS:
                    args.append(xs)
                elif n in fr:
                    args.append(fr[n])
                else:
                    owner = (u.shared.get(n) or u).globals
                    if n not in owner:
                        return False, None
                    args.append(owner[n])
            done, result = self.run(native, args)
            if done and value is None:
                fr.update(zip(out, result))
            return done, result
        return attempt
