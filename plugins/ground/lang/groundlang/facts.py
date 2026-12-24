"""What kind of value every variable and expression of a function has, as far as the source proves it.
compiler.py leaves out each test whose answer is known here.

A type is "int", "number", "text", "bool", "none", "function", ("list", of), ("map", keys, values),
("rec", ((name, type), ...)) for a map whose parts are known, ("rec", ((name, type), ...), "more") when it has these and maybe others, NEVER for what no line produces, or None when unknown.

What is inside a list or map is only believed in a *calm* function: one where all that changes a list or map
does so through a name that only ever holds lists or maps made right there. Then nothing that came in from
elsewhere changes, and every change to the own ones is seen."""
from . import builtin as B
from .check import Function, arrange, function, returns, target
from .flow import Flow, falls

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
        if a[0] == b[0] == "rec" and len(a) == len(b) == 2 and [k for k, _ in a[1]] == [k for k, _ in b[1]]:
            return "rec", tuple((k, join(x, y, deep + 1)) for (k, x), (_, y) in zip(a[1], b[1]))
        if "list" not in (a[0], b[0]):
            (_, k, v), (_, l, w) = loose(a), loose(b)
            return "map", join(k, l), join(v, w, deep + 1)
    return None


def loose(t):
    """A map with known parts as any map."""
    if t[0] != "rec":
        return t
    if len(t) == 3:
        return "map", None, None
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


def surely(t, k):
    """Is every value of type t of the declared Kind k, so that nobody has to look?"""
    if k.base == "any" or t == NEVER:
        return True
    if t is None or k.low is not None or k.high is not None or k.choices or k.key or k.fields is not None:
        return False
    if t.__class__ is tuple:
        if t[0] == "list":
            return k.base == "list" and (k.item is None or surely(t[1], k.item))
        return k.base == "map" and (k.item is None or t[0] == "map" and surely(t[2], k.item))
    return k.base == "number" and (t == "int" or t == "number" and not k.form) or t in ("text", "bool") and k.base == t and not k.form


def settled(t):
    if t == NEVER:
        return None
    if t.__class__ is tuple:
        if t[0] == "rec":
            return "rec", tuple((k, settled(x)) for k, x in t[1]), *t[2:]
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


def meet(a, b):
    """What is so when both the types a and b are true of a value."""
    if a is None or b is None or a == NEVER:
        return b if a is None else a
    if a == "number" and b == "int":
        return b
    if a.__class__ is tuple and b.__class__ is tuple:
        if a[0] == b[0] == "list":
            return "list", meet(a[1], b[1])
        if a[0] == b[0] == "map":
            return "map", meet(a[1], b[1]), meet(a[2], b[2])
        if a[0] == b[0] == "rec":
            x, y = dict(a[1]), dict(b[1])
            whole = a if len(a) == 2 else b if len(b) == 2 else None
            return ("rec", tuple((k, meet(x.get(k), y.get(k))) for k in dict(whole[1])) if whole else tuple((k, meet(x.get(k), y.get(k))) for k in {**x, **y}), *(() if whole else ("more",)))
        if "list" not in (a[0], b[0]):
            return a if a[0] == "rec" else b
    return a


class Whole:
    """The whole program at once: what each function is called with, and what it gives back."""

    def __init__(self, units, open_names):
        self.given, self.gives, self.facts = {}, {}, {}
        flow = Flow(units, lambda f: Scan(f.unit, f.body, f.params).names)
        self.flow = flow if flow.fine else None
        self.constants = {}  # what is known of a `let` at the top level, whoever reads it: its kind, but not what it holds
        functions = [f for u in units for f in u.own]
        tops = [(u, [s for s in u.body if s[0] not in ("fn", "use")]) for u in units]
        for f in functions:
            self.given[f], self.gives[f] = dict.fromkeys(f.params, NEVER), NEVER
        for u, body in tops:
            names = [n for n, _, _ in Scan(u, body).binds]
            self.constants[u] = {s[2]: NEVER for s in body if s[0] == "let" and not s[4] and names.count(s[2]) == 1}
        for _ in range(12):
            before = {f: dict(g) for f, g in self.given.items()}, dict(self.gives), {u: dict(c) for u, c in self.constants.items()}
            for f in functions:
                facts = self.facts[f] = Facts(f.unit, f.body, f, (), self)
                for _, _, default in f.specs:
                    if default:
                        self.visit(facts, default)
                self.block(facts, f.body)
                out = [facts.of(s[2]) if s[2] else "none" for s in returns(f.body)]
                if falls(f.body):
                    out.append("none")
                for t in out:
                    self.gives[f] = join(self.gives[f], t)
            for u, body in tops:
                facts = self.facts[u] = Facts(u, body, None, open_names[u], self)
                self.block(facts, body)
                for s in body:
                    if s[0] == "let" and s[2] in self.constants[u]:
                        t = facts.of(s[3])
                        self.constants[u][s[2]] = join(self.constants[u][s[2]], shallow(t) if t.__class__ is tuple else t)
            if before == (self.given, self.gives, self.constants):
                if self.flow:
                    self.given = {f: {p: meet(settled(t), self.flow.told(self.flow.given[f][p])) for p, t in g.items()} for f, g in self.given.items()}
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
        self.deep = []  # (name, key, key, value): changes inside something that the name holds, as `grid[r][c] = x`
        self.names, self.params = set(params), set(params)
        self.stale = set(params)  # names that hold something from elsewhere
        self.block(body)
        self.calm = not self.wild and all(n in self.names and n not in self.stale for n, _, _ in self.changes)
        rows = {n for n, _, _, _ in self.deep}
        self.calm = self.calm and all(n in self.names and n not in self.stale for n in rows) and all(self.rows_of_its_own(e) for n, _, e in self.binds if n in rows) \
            and all(e is not None and self.fresh(e) for n, _, e in self.changes if n in rows)

    def rows_of_its_own(self, e):
        """A new list or map in which every list and map is new too?"""
        if e[0] == "name" and e[2] in self.names:
            return e[2] not in self.stale and all(self.rows_of_its_own(x) for n, _, x in self.binds if n == e[2]) and all(x is not None and self.fresh(x) for n, _, x in self.changes if n == e[2])
        if e[0] == "list":
            return all(map(self.fresh, e[2]))
        if e[0] == "map":
            return all(self.fresh(v) for _, v in e[2])
        name, args = target(e, self.unit) if e[0] == "call" else (None, None)
        f = name and function(name, self.unit)
        if isinstance(f, Function):
            return makes(f)[1]
        return name == "map" and len(args) == 2 and args[1][0] == "lambda" and self.fresh(args[1][3]) or name == "pairs\u00b7" and args[0][0] == "call" and args[0][3][1][3][0] == "list" and self.fresh(args[0][3][1][3][2][1])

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
                    self.inner(e[2], e[3], s[3], False)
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

    def inner(self, e, key, value, inside):
        if e[0] in ("index", "field") and e[2][0] == "name" and not inside:
            self.deep.append((e[2][2], e[3], key, value))
        else:
            self.wild = True

    def bind(self, name, how, e):
        self.names.add(name)
        self.binds.append((name, how, e))
        if how != "value" or not self.fresh(e):
            self.stale.add(name)

    def fresh(self, e):
        if e[0] != "call":
            return e[0] in ("list", "map", "lit", "text")
        name = target(e, self.unit)[0]
        f = name and function(name, self.unit)
        return makes(f)[0] if isinstance(f, Function) else name in FRESH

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
                        self.inner(args[0], None, args[1] if len(args) > 1 else None, inside)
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
        f.own = False, False
        f.scan = Scan(f.unit, [("expr", f.line, d) for _, _, d in f.specs if d] + f.body, f.params)
        f.own = None
    return f.scan.calm and all(quiet(g, seen) for g in f.scan.calls)


def makes(f):
    """(is what this function gives back a list or map that it made and nobody else holds, is that also so for those directly inside)"""
    if f.own is None:
        calm = quiet(f)
        f.own = False, False  # also the answer for a function that asks about itself
        if not f.effect and calm:
            out = [s[2] for s in returns(f.body) if s[2]]
            f.own = all(f.scan.fresh(e) or e[0] == "name" and e[2] in f.scan.names and e[2] not in f.scan.stale for e in out), all(map(f.scan.rows_of_its_own, out))
    return f.own


def takes_time(f, seen=None):
    """May one call of this function be a lot of work? It has a loop, or calls itself or something that does."""
    seen = set() if seen is None else seen
    if f in seen:
        return True
    seen = seen | {f}

    def loops(e):
        return isinstance(e, (tuple, list)) and len(e) > 0 and (e[0] in ("for", "while", "lambda") or any(map(loops, e)))
    quiet(f)
    return loops(f.body) or any(takes_time(g, seen) for g in f.scan.calls)


def apart(unit, line, name, body):
    """Can `body` be worked out for each item on its own, in any order, and is that worth it? Then several processors can share it."""
    scan = Scan(unit, [("expr", line, body)], [name])
    return bool(scan.calls) and scan.calm and not any(f.effect for f in scan.calls) and all(map(quiet, scan.calls)) and any(map(takes_time, scan.calls))


def terms(e):
    """The names added up in e."""
    return [e[2]] if e[0] == "name" else terms(e[3]) + terms(e[4]) if e[0] == "bin" and e[2] == "+" else []


def bare(e):
    """The expression without its line numbers."""
    return (e[0], *map(bare, e[2:])) if e.__class__ is tuple and len(e) > 1 and e[0].__class__ is str and e[1].__class__ is int else tuple(map(bare, e)) if e.__class__ in (tuple, list) else (e.__class__, e)


class Facts:
    def __init__(self, unit, body, fn=None, outside=(), whole=None):
        """`outside`: names that other functions can reach, so nothing is known about them."""
        self.unit, self.types, self.whole = unit, {}, whole
        scan = self.scan = Scan(unit, body, fn.params if fn else ())
        self.own = scan.names if fn else set()
        self.calm = calm = scan.calm and all(quiet(f) for f in scan.calls)
        fixed = dict.fromkeys(outside)
        types = self.types
        known = whole.constants[unit] if whole else {}
        if fn:
            types.update((n, t) for n, t in known.items() if n not in scan.names)
        else:
            fixed.update((n, t) for n, t in known.items() if n in fixed)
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
            for name, *keys, value in (*scan.changes, *scan.deep):
                if name not in fixed and name in types:
                    types[name] = self.changed(types[name], keys, None if value is None or not calm else self.of(value))
            if types == before:
                break
        else:
            types.clear()
        if not whole:
            for name, t in types.items():
                types[name] = settled(t)
        elif whole.flow:
            for name in scan.names:
                v = whole.flow.names.get((fn or unit, name))
                if v:
                    types[name] = meet(types[name], whole.flow.told(v))

    def changed(self, t, keys, v):
        """The type after `x[key] = v` or, with two keys, `x[key][key] = v`. A key None stands for `push`."""
        if t.__class__ is not tuple:
            return t
        key, rest = keys[0], keys[1:]
        if t[0] == "list":
            return "list", self.changed(t[1], rest, v) if rest else join(t[1], v)
        if t[0] == "rec":
            part = key if isinstance(key, str) else key[2] if key is not None and key[0] == "lit" else None
            if part.__class__ is str and any(n == part for n, _ in t[1]):  # nothing ever removes a part
                return "rec", tuple((n, (self.changed(x, rest, v) if rest else join(x, v)) if n == part else x) for n, x in t[1])
        _, a, b = loose(t)
        if rest:  # the key is there already, or the program stops
            return "map", a, self.changed(b, rest, v)
        return "map", join(a, "text" if isinstance(key, str) else None if key is None else self.of(key)), join(b, v)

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

    def steady(self, e):
        """A list that nothing in this function changes?"""
        t = self.of(e)
        return self.calm and t.__class__ is tuple and t[0] == "list" and all(c[0] != e[2] for c in self.scan.changes + self.scan.deep)

    def ends_in_time(self, cond, most, body):
        """`while i < E upto E`, where i is never below 0 and grows in every round, also `i + n < E`: the limit cannot be passed."""
        size = most[3][0] if most[0] == "call" and target(most, self.unit)[0] == "len" and not isinstance(function("len", self.unit), Function) and len(most[3]) == 1 else most
        if size[0] != "name" or size[2] not in self.own or self.of(most) != "int" or size is not most and self.of(size) != "text" and not self.steady(size):
            return False
        inside = Scan(self.unit, body, self.scan.names)
        if any(n == size[2] for n, _, _ in inside.binds):
            return False
        while cond[0] == "logic" and cond[2] == "and":
            cond = cond[3]
        if cond[0] != "bin" or cond[2] != "<" or bare(cond[4]) != bare(most):
            return False
        return self.least(cond[3], 0) and any(self.grows(n, body, inside) for n in terms(cond[3]))

    def grows(self, i, body, inside):
        """Does each round make i at least 1 larger, and nothing ever make it smaller here?"""
        def more(e, by):
            left = terms(e)
            if e[0] != "bin" or left.count(i) != 1 or e[4] == ("name", e[4][1], i):
                return False
            return e[3] == ("name", e[3][1], i) and self.least(e[4], by)
        return all(how == "value" and more(e, 0) for n, how, e in inside.binds if n == i) and any(s[0] == "set" and s[2][0] == "name" and s[2][2] == i and more(s[3], 1) for s in body)

    def least(self, e, low, seen=()):
        """Is this whole number surely `low` or more, `low` being 0 or 1?"""
        k = e[0]
        if k == "lit":
            return e[2].__class__ is int and e[2] >= low
        if k == "name":
            if e[2] in seen:
                return True  # it holds as long as nothing else breaks it
            if e[2] not in self.own or e[2] in self.scan.params or self.types.get(e[2]) != "int":
                return False
            ways = [(how, x) for n, how, x in self.scan.binds if n == e[2]]
            return bool(ways) and all(self.least(x, low, (*seen, e[2])) if how == "value" else how == ("item",) and self.starts(x, low, (*seen, e[2])) for how, x in ways)
        if k == "bin" and e[2] == "+":
            return self.least(e[3], low, seen) and self.least(e[4], 0, seen) or low == 1 and self.least(e[3], 0, seen) and self.least(e[4], 1, seen)
        return k == "call" and low == 0 and target(e, self.unit)[0] == "len" and not isinstance(function("len", self.unit), Function)

    def starts(self, e, low, seen):
        """`range(a, b)` with a of `low` or more?"""
        name, args = target(e, self.unit) if e[0] == "call" else (None, None)
        return name == "range" and not isinstance(function(name, self.unit), Function) and (len(args) == 1 and low == 0 or len(args) == 2 and self.least(args[0], low, seen))

    def of(self, e):
        t = self.look(e)
        if not self.calm and t.__class__ is tuple:
            t = shallow(t)
        return meet(t, self.whole.flow.type(e)) if self.whole and self.whole.flow else t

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
