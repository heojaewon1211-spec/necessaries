"""What kind of value every variable and expression of a function has, as far as the source proves it.
compiler.py leaves out each test whose answer is known here.

A type is "int", "number", "text", "bool", "none", "function", ("list", of), ("map", keys, values),
("rec", ((name, type), ...)) for a map whose parts are known, NEVER for what no line produces, or None when unknown.

What is inside a list or map is only believed in a *calm* function: one where all that changes a list or map
does so through a name that only ever holds lists or maps made right there. Then nothing that came in from
elsewhere changes, and every change to the own ones is seen."""
from . import builtin as B
from .check import Function, arrange, function, returns, target

NEVER = "never"
NUMBERS = ("int", "number")
PER_ITEM = ("map", "filter", "any", "all", "sort", "group_by", "count_by", "key_by", "max_by", "min_by", "sum", "count")
FRESH = {"map", "filter", "sort", "unique", "reverse", "range", "keys", "values", "split", "lines", "slice", "group_by", "count_by", "key_by", "match_all", "files", "args"}
MATCH = ("rec", (("text", "text"), ("groups", ("list", "text")), ("at", "int")))


def base(t):
    """The kind, in the words of builtin.kind."""
    if t is None or t == NEVER:
        return None
    if t.__class__ is tuple:
        return "list" if t[0] == "list" else "map"
    return "number" if t == "int" else t


def join(a, b, deep=0):
    if a == b or b == NEVER:
        return a
    if a == NEVER:
        return b
    if a is None or b is None or deep > 3:
        return None
    if a in NUMBERS and b in NUMBERS:
        return "number"
    if a.__class__ is tuple and b.__class__ is tuple:
        if a[0] == b[0] == "list":
            return "list", join(a[1], b[1], deep + 1)
        if a[0] == b[0] == "rec" and [k for k, _ in a[1]] == [k for k, _ in b[1]]:
            return "rec", tuple((k, join(x, y, deep + 1)) for (k, x), (_, y) in zip(a[1], b[1]))
        if "list" not in (a[0], b[0]):
            (_, k, v), (_, l, w) = loose(a), loose(b)
            return "map", join(k, l), join(v, w, deep + 1)
    return None


def loose(t):
    """A map with known parts as any map."""
    if t[0] != "rec":
        return t
    v = NEVER
    for _, x in t[1]:
        v = join(v, x)
    return "map", "text" if t[1] else NEVER, v


def of_kind(k, calm):
    """The type of a value that was checked against a declared Kind."""
    if k is None or k.optional or k.base == "any":
        return None
    if k.base == "list":
        return "list", of_kind(k.item, calm) if calm and k.item else None
    if k.base == "map" and k.item:
        return "map", None, of_kind(k.item, calm) if calm and k.name is None else None
    if k.base == "map":
        if calm and k.fields and k.name is None:
            return "rec", tuple((n, of_kind(f, calm)) for n, f in k.fields.items() if not f.optional)
        if calm and k.fields:
            return "rec", tuple((n, None if f.fields or f.item else of_kind(f, calm)) for n, f in k.fields.items() if not f.optional)  # it may contain itself
        return "map", None, None
    return k.base


def settled(t):
    if t == NEVER:
        return None
    if t.__class__ is tuple:
        if t[0] == "rec":
            return "rec", tuple((k, settled(x)) for k, x in t[1])
        return (t[0], *map(settled, t[1:]))
    return t


def shallow(t):
    """The type without what it says about contents."""
    return ("list", None) if base(t) == "list" else ("map", None, None) if base(t) == "map" else t


def both(a, b):
    """What is known when a and b are both true."""
    if a is None or a == NEVER:
        return b
    if a == "number" and b == "int":
        return b
    if a.__class__ is tuple and b.__class__ is tuple and a[0] == b[0] == "list":
        return "list", both(a[1], b[1])
    return b if a == ("map", None, None) and base(b) == "map" else a


class Whole:
    """The whole program at once: what each function is called with, and what it gives back."""

    def __init__(self, units, open_names):
        self.given, self.gives, self.facts = {}, {}, {}
        functions = [f for u in units for f in u.own]
        tops = [(u, [s for s in u.body if s[0] not in ("fn", "use")]) for u in units]
        for f in functions:
            self.given[f], self.gives[f] = dict.fromkeys(f.params, NEVER), NEVER
        for _ in range(12):
            before = {f: dict(g) for f, g in self.given.items()}, dict(self.gives)
            for f in functions:
                facts = self.facts[f] = Facts(f.unit, f.body, f, (), self)
                for _, _, default in f.specs:
                    if default:
                        self.visit(facts, default)
                self.block(facts, f.body)
                out = [facts.of(s[2]) if s[2] else "none" for s in returns(f.body)]
                if not f.body or f.body[-1][0] != "return":
                    out.append("none")
                for t in out:
                    self.gives[f] = join(self.gives[f], t)
            for u, body in tops:
                facts = self.facts[u] = Facts(u, body, None, open_names[u], self)
                self.block(facts, body)
            if before == (self.given, self.gives):
                return
        self.facts = None

    def block(self, facts, body):
        for s in body:
            if s[0] == "if":
                for cond, b in s[2]:
                    self.visit(facts, cond)
                    self.block(facts, b)
                self.block(facts, s[3])
            elif s[0] in ("for", "while"):
                self.visit(facts, list(s[2:4]))
                self.block(facts, s[4])
            else:
                self.visit(facts, list(s[2:]))

    def visit(self, facts, e):
        """Note every call of a function of the program in this expression."""
        if isinstance(e, list):  # may hold bare names, and a variable may be called `call`
            for x in e:
                self.visit(facts, x)
            return
        if not isinstance(e, tuple) or not e or e[0] == "lit":
            return
        if e[0] == "name" and len(e) == 3:
            f = function(e[2], facts.unit)
            if isinstance(f, Function) and e[2] not in facts.types:  # used as a value: anyone may call it with anything
                self.given[f] = dict.fromkeys(f.params)
            return
        if e[0] == "lambda":
            self.under(facts, e, None)
            return
        if e[0] == "call":
            name, args = target(e, facts.unit)
            f = name and function(name, facts.unit)
            if isinstance(f, Function):
                for p, a in zip(f.params, arrange(f, args)):
                    if a is not None:
                        self.given[f][p] = join(self.given[f][p], facts.of(a))
                self.visit(facts, args)
                return
            if name in PER_ITEM and len(args) == 2 and args[1][0] == "lambda":
                self.visit(facts, args[0])
                self.under(facts, args[1], facts.item(facts.of(args[0])))
                return
            if name:
                self.visit(facts, args)
                return
        for x in e[1:] if isinstance(e, tuple) else e:
            self.visit(facts, x)

    def under(self, facts, e, t):
        saved = facts.types
        facts.types = {**saved, **dict.fromkeys(e[2]), **({e[2][0]: t} if e[2] else {})}
        self.visit(facts, e[3])
        facts.types = saved


class Scan:
    """What one body does to lists and maps, without types."""

    def __init__(self, unit, body, params=()):
        self.unit, self.binds, self.changes, self.calls, self.wild = unit, [], [], set(), False
        self.names = set(params)
        self.stale = set(params)  # names that hold something from elsewhere
        self.block(body)
        self.calm = not self.wild and all(n in self.names and n not in self.stale for n, _, _ in self.changes)

    def block(self, body):
        for s in body:
            k = s[0]
            if k == "let" or k == "set" and s[2][0] == "name":
                name = s[2] if k == "let" else s[2][2]
                if k == "let" or name in self.names:
                    self.bind(name, "value", s[3])
                self.look(s[3], False)
            elif k == "set":
                e = s[2]
                if e[2][0] == "name":
                    self.changes.append((e[2][2], e[3], s[3]))
                else:
                    self.wild = True
                self.look([e[2], e[3], s[3]], False)
            elif k == "if":
                for cond, b in s[2]:
                    self.look(cond, False)
                    self.block(b)
                self.block(s[3])
            elif k == "for":
                self.look(s[3], False)
                for i, n in enumerate(s[2]):
                    self.bind(n, ("item",) if len(s[2]) == 1 else ("pair", i), s[3])
                self.block(s[4])
            elif k == "while":
                self.look([s[2], s[3]], False)
                self.block(s[4])
            elif k not in ("fn", "use"):
                self.look(list(s[2:]), False)

    def bind(self, name, how, e):
        self.names.add(name)
        self.binds.append((name, how, e))
        if how != "value" or not self.fresh(e):
            self.stale.add(name)

    def fresh(self, e):
        return e[0] in ("list", "map", "lit", "text") or e[0] == "call" and target(e, self.unit)[0] in FRESH and not isinstance(function(target(e, self.unit)[0], self.unit), Function)

    def look(self, e, inside):
        if isinstance(e, list):
            for x in e:
                self.look(x, inside)
        elif isinstance(e, tuple) and e:
            if e[0] == "lit":
                return
            if e[0] == "name" and len(e) == 3:
                f = function(e[2], self.unit)
                if isinstance(f, Function):
                    self.calls.add(f)
                elif f is B.PURE["push"]:
                    self.wild = True  # `push` as a value
                return
            if e[0] == "call":
                name, args = target(e, self.unit)
                if not name:
                    self.wild = True
                elif isinstance(function(name, self.unit), Function):
                    self.calls.add(function(name, self.unit))
                elif name == "push" and args:
                    if args[0][0] == "name":
                        self.changes.append((args[0][2], None, args[1] if len(args) > 1 else None))
                        self.wild = self.wild or inside  # the name may be a parameter of the lambda
                    else:
                        self.wild = True
                if name:
                    self.look(args, inside)
                    return
            for x in e[1:]:
                self.look(x, inside or e[0] == "lambda")


def quiet(f, seen=None):
    """Does this function, with all it calls, leave alone every list and map it did not make itself?"""
    seen = set() if seen is None else seen
    if f in seen:
        return True
    seen.add(f)
    if f.scan is None:
        f.scan = Scan(f.unit, [("expr", f.line, d) for _, _, d in f.specs if d] + f.body, f.params)
    return f.scan.calm and all(quiet(g, seen) for g in f.scan.calls)


class Facts:
    def __init__(self, unit, body, fn=None, outside=(), whole=None):
        """`outside`: names that other functions can reach, so nothing is known about them."""
        self.unit, self.types, self.whole = unit, {}, whole
        scan = Scan(unit, body, fn.params if fn else ())
        self.calm = calm = scan.calm and all(quiet(f) for f in scan.calls)
        fixed = dict.fromkeys(outside)
        types = self.types
        for p, spec, default in fn.specs if fn else ():
            types[p] = of_kind(spec, calm)
            if whole:
                t = join(whole.given[fn][p], self.of(default)) if default else whole.given[fn][p]
                types[p] = both(types[p], t if calm else shallow(t))
            elif default and types[p] is None:
                fixed[p] = None
        types.update({n: NEVER for n in scan.names if n not in types})
        types.update(fixed)
        for _ in range(25):
            before = dict(types)
            for name, how, e in scan.binds:
                if name not in fixed:
                    t = self.of(e)
                    types[name] = join(types[name], t if how == "value" else self.item(t, how))
            for name, key, value in scan.changes:
                if name in fixed or name not in types or types[name].__class__ is not tuple:
                    continue
                t, v = types[name], None if value is None else self.of(value)
                if not calm:
                    v = None
                if t[0] == "list":
                    types[name] = "list", join(t[1], v)
                else:
                    if t[0] == "rec":
                        name_of = key if isinstance(key, str) else key[2] if key is not None and key[0] == "lit" else None
                        if name_of.__class__ is str and any(n == name_of for n, _ in t[1]):  # nothing ever removes a part
                            types[name] = "rec", tuple((n, join(x, v) if n == name_of else x) for n, x in t[1])
                            continue
                    k = "text" if isinstance(key, str) else None if key is None else self.of(key)
                    _, a, b = loose(t)
                    types[name] = "map", join(a, k), join(b, v)
            if types == before:
                break
        else:
            types.clear()
        if not whole:
            for name, t in types.items():
                types[name] = settled(t)

    def finish(self):
        self.types = {name: settled(t) for name, t in self.types.items()}
        return self

    def item(self, t, how=("item",)):
        """The type of what a `for` hands out."""
        if t == NEVER:
            return NEVER
        if t.__class__ is not tuple:
            return None
        if t[0] == "list":
            return t[1] if how[0] == "item" else ("int", t[1])[how[1]]
        return None if how[0] == "item" else loose(t)[1 + how[1]]

    def inside(self, params, t, body):
        """The type of a lambda's body when its first parameter has type t."""
        saved = self.types
        self.types = {**saved, **dict.fromkeys(params), params[0]: t} if params else saved
        try:
            return self.of(body)
        finally:
            self.types = saved

    def of(self, e):
        t = self.look(e)
        return t if self.calm or t.__class__ is not tuple else shallow(t)

    def look(self, e):
        k = e[0]
        if k == "lit":
            v = e[2]
            return "bool" if v is True or v is False else "none" if v is None else {int: "int", float: "number", str: "text"}.get(v.__class__)
        if k == "name":
            return self.types.get(e[2]) if e[2] in self.types or not function(e[2], self.unit) else "function"
        if k == "text":
            return "text"
        if k == "list":
            t = NEVER
            for x in e[2]:
                t = join(t, self.of(x))
            return "list", t if self.calm else None
        if k == "map":
            if not self.calm:
                return "map", None, None
            if e[2] and all(a[0] == "lit" and a[2].__class__ is str for a, _ in e[2]) and len({a[2] for a, _ in e[2]}) == len(e[2]):
                return "rec", tuple((a[2], self.of(b)) for a, b in e[2])
            a = b = NEVER
            for x, y in e[2]:
                a, b = join(a, self.of(x)), join(b, self.of(y))
            return "map", a, b
        if k == "try":
            return "map", None, None
        if k == "lambda":
            return "function"
        if k in ("logic", "not"):
            return "bool"
        if k == "bin":
            return self.of_bin(e)
        if k in ("ifx", "fallback"):
            return join(self.of(e[-2]), self.of(e[-1]))
        if k in ("check", "as"):
            return of_kind(e[3], self.calm)
        if k == "settle":
            return self.of(e[2])
        if k in ("field", "index"):
            t = self.of(e[2])
            if t == "text":
                return "text"
            if t.__class__ is not tuple:
                return t if t == NEVER else None
            if t[0] == "list":
                return t[1] if k == "index" else None
            key = e[3] if k == "field" else e[3][2] if e[3][0] == "lit" else None
            return t[2] if t[0] == "map" else dict(t[1]).get(key) if key.__class__ is str else None
        if k == "call":
            return self.of_call(e)
        return None

    def of_bin(self, e):
        op = e[2]
        if op in ("==", "!=", "<", "<=", ">", ">=", "in", "matches"):
            return "bool"
        a, b = self.of(e[3]), self.of(e[4])
        if op == "/":
            return "number"
        if op != "+":
            return "int" if a in ("int", NEVER) and b in ("int", NEVER) else "number"
        if a == b == NEVER:
            return NEVER
        if base(a) == base(b) or NEVER in (a, b):
            return join(a, b)
        a = base(a) or base(b)  # `+` joins two of the same kind or stops the program
        return ("list", None) if a == "list" else a if a in ("text", "number") else None

    def of_call(self, e):
        name, args = target(e, self.unit)
        f = name and function(name, self.unit)
        if not f or isinstance(f, Function):
            if not f:
                return None
            t = of_kind(f.gives, self.calm)
            return both(t, self.whole.gives[f]) if self.whole else t
        first = self.of(args[0]) if args and args[0][0] != "named" else None
        item = first[1] if first.__class__ is tuple and first[0] == "list" else NEVER if first == NEVER else None
        by = args[1] if len(args) > 1 and args[1][0] == "lambda" else None
        if name == "sum" and by:
            return "int" if self.inside(by[2], item, by[3]) == "int" else "number"
        if name in ("len", "count", "count_by", "find"):
            return ("map", (self.inside(by[2], item, by[3]) if by else None) if self.calm else None, "int") if name == "count_by" else "int"
        if name in ("lines", "split", "files", "args"):
            return "list", "text"
        if name == "range":
            return "list", "int"
        if name == "abs":
            return "int" if first == "int" else "number"
        if name in ("min", "max") and len(args) == 1:
            return item if item in ("int", "number", "text", NEVER) else None
        if name in ("min", "max"):
            return "int" if all(self.of(a) == "int" for a in args) else None
        if name == "sum":
            return "int" if item == "int" else "number"
        if name == "slice":
            return first if first == "text" or first.__class__ is tuple and first[0] == "list" else None
        if self.calm:
            if name == "map":
                return "list", self.inside(by[2], item, by[3]) if by else None
            if name in ("filter", "sort", "unique", "reverse", "push"):
                return "list", item if name != "push" else None
            if name in ("only", "max_by", "min_by"):
                return item
            if name in ("group_by", "key_by"):
                return "map", self.inside(by[2], item, by[3]) if by else None, ("list", item) if name == "group_by" else item
            if name in ("keys", "values") and first.__class__ is tuple and first[0] != "list":
                return "list", loose(first)[1 if name == "keys" else 2]
            if name == "match":
                return MATCH
            if name == "match_all":
                return "list", MATCH
        t = B.RESULT.get(name)
        return ("list", None) if t == "list" else ("map", None, None) if t == "map" else t
