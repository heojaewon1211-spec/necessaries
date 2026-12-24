"""Where every value of a whole program can come from, also when functions change each other's lists and maps.

facts.py is exact but gives up on what is inside a list that others can reach. Here all lists and maps that one name
can hold share one Cell, so whatever is put into any of them is known to everyone who looks. What the program gets from
outside, or gives to code that is not followed, is *open*: it may hold anything."""
from . import builtin as B
from .check import Function, arrange, function, returns, target

INT, FLOAT, TEXT, BOOL, NONE, FN, LIST, MAP = (1 << n for n in range(8))
NUMBER, HOLDS = INT | FLOAT, LIST | MAP
SCALAR = {"number": NUMBER, "text": TEXT, "bool": BOOL}
KINDS = {**SCALAR, "list": LIST, "map": MAP, "none": NONE}
WHOLE = ("len", "count", "find")
SAME = ("filter", "sort", "unique", "reverse")
PER_ITEM = ("map", "filter", "any", "all", "sort", "group_by", "count_by", "key_by", "max_by", "min_by", "sum", "count")


class Values:
    """What an expression, a name or a place in a list can be."""
    __slots__ = ("up", "kinds", "open", "cell")

    def __init__(self, kinds=0):
        self.up, self.kinds, self.open, self.cell = None, kinds, False, None


class Cell:
    """The lists and maps that may be each other: all that is in them."""
    __slots__ = ("up", "item", "key", "fields", "sure", "slots", "leaked")

    def __init__(self, sure=(), slots=None):
        self.up, self.item, self.key, self.fields = None, Values(), Values(), {}
        self.sure = set(sure)  # the parts that each of these maps has had from the start; nothing removes one
        self.slots, self.leaked = slots, False  # the places of `[1000, "M"]`, as long as every one of these lists is written like that


def top(x):
    while x.up:
        x = x.up
    return x


def falls(body):
    """Can this body end without a `return`?"""
    last = body[-1] if body else None
    return not last or last[0] != "return" and not (last[0] == "if" and last[3] and not falls(last[3]) and not any(falls(b) for _, b in last[2]))


class Flow:
    def __init__(self, units, names_of):
        self.names_of, self.changed = names_of, True
        self.at, self.cells, self.names, self.keep = {}, {}, {}, []
        self.given, self.gives = {}, {}
        functions = [f for u in units for f in u.own]
        for f in functions:
            self.given[f], self.gives[f] = {p: Values() for p in f.params}, Values()
        self.own = {f: names_of(f) for f in functions}
        self.lambdas = []
        for _ in range(60):
            if not self.changed:
                self.fine = True
                return
            self.changed = False
            for f in functions:
                self.unit, self.fn = f.unit, f
                for p, spec, default in f.specs:
                    if default:
                        self.flow(self.given[f][p], self.eval(default))
                    self.narrow(self.name(p), self.given[f][p], spec, (f, p))
                self.block(f.body)
                if falls(f.body):
                    self.add(self.gives[f], NONE)
            for u in units:
                self.unit, self.fn = u, None
                self.block([s for s in u.body if s[0] not in ("fn", "use")])
        self.fine = False

    # -- what can be where
    def add(self, v, kinds):
        v = top(v)
        if kinds & ~v.kinds:
            v.kinds |= kinds
            self.changed = True
        return v

    def flow(self, to, v):
        """All that v can be, `to` can be."""
        to, v = top(to), top(v)
        if to is v:
            return
        if v.open:
            self.open(to)
            return
        self.add(to, v.kinds)
        if v.cell:
            if to.open:
                self.leak(v.cell)
            elif to.cell:
                self.unify(to.cell, v.cell)
            else:
                to.cell, self.changed = v.cell, True

    def open(self, v):
        v = top(v)
        if not v.open:
            v.open = self.changed = True
            if v.cell:
                self.leak(v.cell)

    def leak(self, c):
        """Code that is not followed has these lists and maps."""
        c = top(c)
        if not c.leaked:
            c.leaked = self.changed = True
            self.mix(c)
            c.sure = set()
            for v in (c.item, c.key, *c.fields.values()):
                self.open(v)

    def mix(self, c):
        """From now on the places of the list are not told apart."""
        c = top(c)
        slots, c.slots = c.slots, None
        for v in slots or ():
            self.changed = True
            self.merge(c.item, v)

    def merge(self, a, b):
        a, b = top(a), top(b)
        if a is b:
            return
        b.up, self.changed = a, True
        a.kinds |= b.kinds
        one, two = a.cell, b.cell
        a.cell = one or two
        if a.open or b.open:
            a.open = True
            for c in (one, two):
                if c:
                    self.leak(c)
        elif one and two:
            self.unify(one, two)

    def unify(self, a, b):
        a, b = top(a), top(b)
        if a is b:
            return
        b.up, self.changed = a, True
        a.sure &= b.sure
        mine, others = a.slots, b.slots
        a.slots = mine if mine and others and len(mine) == len(others) else None
        if a.slots:
            for v, w in zip(mine, others):
                self.merge(v, w)
        else:
            for v in (*(mine or ()), *(others or ())):
                self.merge(a.item, v)
        self.merge(a.item, b.item)
        self.merge(a.key, b.key)
        for k, v in b.fields.items():
            if k in a.fields:
                self.merge(a.fields[k], v)
            else:
                a.fields[k] = v
        if a.leaked or b.leaked:
            a.leaked = False
            self.leak(a)

    def inside(self, v, to):
        """`to` can be anything that is in the lists and maps v."""
        v = top(v)
        if v.open:
            self.open(to)
        elif v.cell:
            c = top(v.cell)
            for x in (c.item, *c.fields.values(), *(c.slots or ())):
                self.flow(to, x)
        return to

    def keys(self, v, to):
        v = top(v)
        if v.open:
            self.open(to)
        elif v.cell:
            c = top(v.cell)
            self.flow(to, c.key)
            if c.fields:
                self.add(to, TEXT)

    def site(self, e, kinds, sure=(), slots=None):
        """The Values of an expression that makes a new list or map."""
        v = self.of(e)
        if id(e) not in self.cells:
            self.keep.append(e)
            c = self.cells[id(e)] = Cell(sure, slots)
            self.flow(v, self.holding(c, kinds))
        self.add(v, kinds)
        return v, top(self.cells[id(e)])

    def holding(self, c, kinds):
        v = Values(kinds)
        v.cell = c
        return v

    def of(self, e, extra=None):
        key = id(e) if extra is None else (id(e), extra)
        if key not in self.at:
            self.keep.append(e)
            self.at[key] = Values()
        return self.at[key]

    def narrow(self, to, v, spec, where):
        """`to` can be what v can be and passes the check for the Kind spec."""
        want = 0 if spec is None else NUMBER if spec.base == "number" and spec.form != "int" else INT if spec.base == "number" else KINDS.get(spec.base, 0)
        if not want:
            return self.flow(to, v)
        want |= NONE if spec.optional else 0
        v = top(v)
        if v.open:
            self.add(to, want)
            if want & HOLDS:
                if where not in self.cells:
                    self.cells[where] = Cell()
                    self.leak(self.cells[where])
                self.flow(to, self.holding(self.cells[where], want & HOLDS))
            return None
        self.add(to, v.kinds & want)
        if v.cell and want & HOLDS:
            self.flow(to, self.holding(v.cell, v.kinds & want & HOLDS))
        return None

    def name(self, n):
        """The Values of a variable, or None."""
        for params in reversed(self.lambdas):
            if n in params:
                return params[n]
        if self.fn and n in self.own[self.fn]:
            owner = self.fn
        elif function(n, self.unit):
            return None
        else:
            owner = self.unit.shared.get(n) or self.unit
        if (owner, n) not in self.names:
            self.names[owner, n] = Values()
        return self.names[owner, n]

    # -- the program
    def block(self, body):
        for s in body:
            k = s[0]
            if k == "let" or k == "set" and s[2][0] == "name":
                v = self.eval(s[3])
                self.flow(self.name(s[2] if k == "let" else s[2][2]), v)
            elif k == "set":
                self.put(s[2], self.eval(s[3]))
            elif k == "if":
                for cond, b in s[2]:
                    self.eval(cond)
                    self.block(b)
                self.block(s[3])
            elif k == "for":
                self.loop([self.name(n) for n in s[2]], self.eval(s[3]))
                self.block(s[4])
            elif k == "while":
                self.eval(s[2])
                self.eval(s[3])
                self.block(s[4])
            elif k == "return":
                v = self.eval(s[2]) if s[2] else Values(NONE)
                self.narrow(self.gives[self.fn], v, self.fn.gives, (self.fn, "return")) if self.fn else None
                if len(s) > 3:
                    self.lambdas.append({"result": self.gives[self.fn]})
                    for _, promise in s[3]:
                        self.eval(promise)
                    self.lambdas.pop()
            elif k in ("fn", "use", "break", "continue", "skip"):
                pass
            else:  # show, require, expr
                for x in s[2:]:
                    if x.__class__ is tuple:
                        self.eval(x)

    def loop(self, to, v):
        v = top(v)
        if len(to) == 1:
            if v.open or v.kinds & MAP:
                self.open(to[0])
            self.inside(v, to[0])
        else:
            if v.open:
                self.open(to[0])
            if v.kinds & LIST:
                self.add(to[0], INT)
            if v.kinds & MAP:
                self.keys(v, to[0])
            self.inside(v, to[1])

    def put(self, e, v):
        """`x[key] = v`, `x.key = v`"""
        into = top(self.eval(e[2]))
        key = e[3] if e[0] == "field" else e[3][2] if e[3][0] == "lit" else None
        at = Values(TEXT) if e[0] == "field" else self.eval(e[3])
        if into.open:
            self.lose(v)
        elif into.cell:
            self.store(into, key, at, v)

    def store(self, into, key, at, v):
        c = top(into.cell)
        if key.__class__ is str:
            if c.leaked:
                self.lose(v)
                return
            if key not in c.fields:
                c.fields[key], self.changed = Values(), True
            self.flow(c.fields[key], v)
        elif key.__class__ is int and not into.kinds & MAP and c.slots and -len(c.slots) <= key < len(c.slots):
            self.flow(c.slots[key], v)
        else:
            self.mix(c)
            self.flow(c.item, v)
            self.flow(c.key, at)

    def lose(self, v):
        """v goes where it is not followed."""
        v = top(v)
        if v.cell:
            self.leak(v.cell)

    def eval(self, e):
        k = e[0]
        if k == "name":
            v = self.name(e[2])
            if v is None:
                f = function(e[2], self.unit)
                if f in self.given:  # used as a value: anyone may call it with anything
                    for p in self.given[f].values():
                        self.open(p)
                    self.lose(self.gives[f])
                return self.add(self.of(e), FN)
            self.at[id(e)] = v
            return v
        if k == "check":
            self.narrow(self.of(e), self.eval(e[2]), e[3], id(e))
            return self.of(e)
        if k == "as":
            v = Values()
            self.lose(self.eval(e[2]))
            v.open = True
            self.narrow(self.of(e), v, e[3], id(e))
            if e[3] is None or not top(self.of(e)).kinds:
                self.open(self.of(e))
            return self.of(e)
        if k == "lambda":  # a lambda that is not followed
            self.under(e, None)
            return self.add(self.of(e), FN)
        if k == "call":
            return self.call(e)
        if k == "list":
            many = len(e[2]) > 6 or not e[2]
            v, c = self.site(e, LIST, (), None if many else [Values() for _ in e[2]])
            for i, x in enumerate(e[2]):
                x = self.eval(x)
                c = top(c)
                self.flow(c.slots[i] if c.slots else c.item, x)
            if not e[2] and c.slots:
                self.mix(c)
            return v
        if k == "map":
            v, c = self.site(e, MAP, {a[2] for a, _ in e[2] if a[0] == "lit" and a[2].__class__ is str})
            for a, b in e[2]:
                at, b = self.eval(a), self.eval(b)
                self.store(self.holding(c, MAP), a[2] if a[0] == "lit" else None, at, b)
            return v
        if k in ("field", "index"):
            v, out = top(self.eval(e[2])), self.of(e)
            at = None if k == "field" else self.eval(e[3])
            if v.open:
                self.open(out)
                return out
            if k == "index" and v.kinds & TEXT:
                self.add(out, TEXT)
            if v.cell:
                c, key = top(v.cell), e[3] if k == "field" else e[3][2] if e[3][0] == "lit" else None
                if key.__class__ is str:
                    if key in c.fields:
                        self.flow(out, c.fields[key])
                    self.flow(out, c.item)
                elif key.__class__ is int and not v.kinds & MAP and c.slots and -len(c.slots) <= key < len(c.slots):
                    self.flow(out, c.slots[key])
                else:
                    self.inside(v, out)
            return out
        out = self.of(e)
        if k == "lit":
            x = e[2]
            self.add(out, NONE if x is None else {bool: BOOL, int: INT, float: FLOAT, str: TEXT}.get(x.__class__, 0))
            if not out.kinds:
                self.open(out)
        elif k == "text":
            for x in e[2]:
                if x.__class__ is tuple:
                    self.eval(x)
            self.add(out, TEXT)
        elif k == "logic":
            self.eval(e[3])
            self.eval(e[4])
            self.add(out, BOOL)
        elif k == "not":
            self.eval(e[2])
            self.add(out, BOOL)
        elif k == "bin":
            self.binary(e, out)
        elif k == "ifx":
            self.eval(e[2])
            self.flow(out, self.eval(e[3]))
            self.flow(out, self.eval(e[4]))
        elif k == "fallback":
            self.flow(out, self.eval(e[2]))
            self.flow(out, self.eval(e[3]))
        else:  # `try`, and anything that is not followed
            for x in e[2:]:
                if x.__class__ is tuple:
                    self.lose(self.eval(x))
            self.open(out)
        return out

    def binary(self, e, out):
        op, a, b = e[2], top(self.eval(e[3])), top(self.eval(e[4]))
        if op in ("==", "!=", "<", "<=", ">", ">=", "in", "matches"):
            self.add(out, BOOL)
            return
        x, y = (0xff if v.open else v.kinds for v in (a, b))
        # what is no number stops the program, so only the numbers count
        if x & NUMBER and y & NUMBER:
            if op == "/":
                self.add(out, NUMBER)
            else:
                self.add(out, (INT if x & y & INT else 0) | (FLOAT if (x | y) & FLOAT else 0))
        if op == "+":
            self.add(out, x & y & TEXT)
            if x & y & LIST:
                _, c = self.site(e, LIST)
                for v in (a, b):
                    self.inside(v, c.item)
                    if v.open:
                        self.open(c.item)

    def under(self, e, item):
        """The Values of a lambda's body, when its first parameter is something from `item`."""
        params = {}
        for i, p in enumerate(e[2]):
            params[p] = v = self.of(e, p)
            if item is None or i:
                self.open(v)
            else:
                self.flow(v, item)
        self.lambdas.append(params)
        out = self.eval(e[3])
        self.lambdas.pop()
        if item is None:
            self.lose(out)
        return out

    def call(self, e):
        name, args = target(e, self.unit)
        if e[2][0] == "name" and self.name(e[2][2]) is not None:
            name = None  # a variable that holds a function
        f, out = name and function(name, self.unit), self.of(e)
        if isinstance(f, Function) and f in self.given:
            try:
                args = arrange(f, args)
            except ValueError:
                args = None
            if args is not None:
                for p, a in zip(f.params, args):
                    if a is not None:
                        self.flow(self.given[f][p], self.eval(a))
                self.flow(out, self.gives[f])
                return out
            args = target(e, self.unit)[1]
        if not name or f is not B.PURE.get(name) and f is not B.EFFECT.get(name) or any(a[0] == "named" for a in args):
            if not name:
                self.eval(e[2])
            for a in args:
                self.lose(self.eval(a[3] if a[0] == "named" else a))
            self.open(out)
            return out
        by = args[1] if name in PER_ITEM and len(args) == 2 and args[1][0] == "lambda" else None
        first = top(self.eval(args[0])) if args else None
        if by:
            each = self.of(e, "each")
            if first.open or first.kinds & MAP or len(by[2]) != 1:
                self.lose(first)
                self.open(each)
            self.inside(first, each)
            got = top(self.under(by, each))
        else:
            rest = [self.eval(a) for a in args[1:]]
            got = None
        self.built_in(e, name, first, rest if not by else [], got, out)
        return out

    def built_in(self, e, name, first, rest, got, out):
        known = B.RESULT.get(name)
        if name in WHOLE:
            self.add(out, INT)
        elif name == "sum":
            v = got or self.inside(first, self.of(e, "each"))
            v = top(v)
            self.add(out, NUMBER if v.open or v.kinds & FLOAT else INT)
        elif name == "abs":
            self.add(out, NUMBER if first.open or first.kinds & FLOAT else INT)
        elif known in SCALAR:
            self.add(out, SCALAR[known])
        elif name in ("max", "min"):
            if rest:
                for v in (first, *rest):
                    self.flow(out, v)
            else:
                self.inside(first, out)
        elif name in ("only", "max_by", "min_by"):
            if first.kinds & MAP:
                self.lose(first)
                self.open(out)
            self.inside(first, out)
            for v in rest:
                self.lose(v)
        elif name == "push":
            v = rest[0] if rest else Values()
            if first.open:
                self.lose(v)
            elif first.cell:
                self.mix(first.cell)
                self.flow(top(first.cell).item, v)
            self.flow(out, first)
        elif name == "slice":
            self.add(out, TEXT if first.open else first.kinds & TEXT)
            if first.open or first.kinds & LIST:
                self.gather(e, first)
        elif name in SAME:
            if first.kinds & MAP:
                self.lose(first)
            self.gather(e, first)
        elif name == "map" and got:
            self.flow(self.site(e, LIST)[1].item, got)
        elif name in ("lines", "split", "files", "args", "range"):
            self.add(self.site(e, LIST)[1].item, INT if name == "range" else TEXT)
        elif name in ("keys", "values"):
            to = self.site(e, LIST)[1].item
            (self.keys if name == "keys" else self.inside)(first, to)
        elif name in ("group_by", "key_by", "count_by") and got:
            _, c = self.site(e, MAP)
            self.flow(c.key, got)
            if name == "group_by":
                each = self.cells.setdefault((id(e), "group"), Cell())
                self.inside(first, top(each).item)
                self.flow(top(c).item, self.holding(top(each), LIST))
            elif name == "key_by":
                self.inside(first, c.item)
            else:
                self.add(c.item, INT)
        elif name == "pairs\u00b7":
            pair, c = top(self.inside(first, self.of(e, "pair"))), self.site(e, MAP)[1]
            if pair.open or not pair.cell:
                self.open(c.key) if pair.open else None
                self.open(c.item) if pair.open else None
            else:
                two = top(pair.cell).slots
                self.flow(c.key, two[0]) if two and len(two) == 2 else self.inside(pair, c.key)
                self.flow(c.item, two[1]) if two and len(two) == 2 else self.inside(pair, c.item)
        elif name in ("match", "match_all"):
            if name == "match_all":
                _, c = self.site(e, LIST)
                one = self.cells.setdefault((id(e), "one"), Cell(("text", "groups", "at")))
                self.flow(c.item, self.holding(top(one), MAP))
                self.found(e, one)
            else:
                self.found(e, self.site(e, MAP, ("text", "groups", "at"))[1])
        else:
            for v in (first, *rest):
                if v:
                    self.lose(v)
            if known in KINDS:
                self.leak(self.site(e, KINDS[known])[1])
            else:
                self.open(out)

    def found(self, e, c):
        """The map that `match` gives."""
        groups = self.cells.setdefault((id(e), "groups"), Cell())
        self.add(top(groups).item, TEXT)
        for k, v in (("text", Values(TEXT)), ("at", Values(INT)), ("groups", self.holding(top(groups), LIST))):
            self.store(self.holding(top(c), MAP), k, None, v)

    def gather(self, e, first):
        _, c = self.site(e, LIST)
        self.inside(first, c.item)

    # -- for facts.py
    def type(self, e):
        v = self.at.get(id(e))
        return self.told(v) if v else None

    def nearly(self, e):
        """The type of a value that can also be `none`, when it is not."""
        v = self.at.get(id(e))
        v = v and top(v)
        if not v or v.open or not v.kinds & NONE or not v.cell:
            return None
        return self.told(self.holding(v.cell, v.kinds & ~NONE))

    def told(self, v, deep=0):
        """These Values in the words of facts.py; None when they can be of several kinds."""
        v = top(v)
        if v.open or not v.kinds or deep > 3:
            return None
        one = {INT: "int", FLOAT: "number", NUMBER: "number", TEXT: "text", BOOL: "bool", NONE: "none", FN: "function"}.get(v.kinds)
        if one or v.kinds not in (LIST, MAP):
            return one
        c = top(v.cell)
        if v.kinds == LIST:
            return "list", self.all_of((c.item, *(c.slots or ())), deep)
        if c.leaked:
            return "map", None, None
        rest = top(c.item)
        empty = not rest.kinds and not rest.open
        if c.sure:
            return "rec", tuple((k, self.all_of((x, c.item), deep)) for k, x in sorted(c.fields.items()) if k in c.sure), *(() if empty and c.sure == set(c.fields) else ("more",))
        return "map", self.all_of((c.key, *([Values(TEXT)] if c.fields else [])), deep), self.all_of((c.item, *c.fields.values()), deep)

    def all_of(self, values, deep):
        """One type for several Values, without joining them for good."""
        kinds, cells = 0, set()
        for v in map(top, values):
            if v.open:
                return None
            kinds |= v.kinds
            if v.cell:
                cells.add(top(v.cell))
        if len(cells) > 1:
            return {LIST: ("list", None), MAP: ("map", None, None)}.get(kinds)
        one = Values(kinds)
        one.cell = cells.pop() if cells else None
        return self.told(one, deep + 1)
