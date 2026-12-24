"""Finds the places where a program believes its data more than it says, and lets them speak up when it matters.

Two of them: a difference of two amounts that nobody expects below zero, and a file or command without a single line.
The check costs the writer nothing: the program runs as it is, and the note comes only when the odd thing happens.
Whoever states what is meant (`let left: number 0.. = ...`, `let change: number = ...`, `?? ""`) hears nothing."""
from .check import PER_ITEM, Function, form, function, target

BELOW, EMPTY = "below\u00b7", "empty\u00b7"  # no program can type these names
STATED = ("abs",)


def mark(unit):
    top = {}
    unit.body = [s if s[0] == "fn" else Walk(unit, top, True).step(s) for s in unit.body]
    for f in unit.own:
        names = dict(top)
        names.update({("form", p): spec for p, spec, _ in f.specs})
        f.body = Walk(unit, names, False, f).block(f.body)


class Walk:
    def __init__(self, unit, names, outside, fn=None):
        self.unit, self.names, self.outside, self.fn = unit, names, outside, fn

    def block(self, body):
        return [self.step(s) for s in body]

    def step(self, s):
        k = s[0]
        if k == "let":
            out = (*s[:3], self.expr(s[3]), *s[4:])
            self.names["form", s[2]] = None if s[4] else form(s[3], self.names, self.unit)
            return out
        if k == "if":
            return k, s[1], [(self.expr(c), self.block(b)) for c, b in s[2]], self.block(s[3])
        if k == "for":
            over = form(s[3], self.names, self.unit)
            for n in s[2]:
                self.names["form", n] = over.item if over and n is s[2][-1] else None
            return (*s[:3], self.expr(s[3]), self.block(s[4]), *s[5:])
        if k == "while":
            return (*s[:2], self.expr(s[2]), self.expr(s[3]), self.block(s[4]), *s[5:])
        if k == "set":
            return (*s[:3], self.expr(s[3]), *s[4:])
        if k == "return" and s[2]:
            return (*s[:2], self.expr(s[2], len(s) > 3 or bool(self.fn and self.fn.gives)), *s[3:])
        if k in ("show", "expr"):
            return (*s[:2], self.expr(s[2]), *s[3:])
        return s

    def expr(self, e, stated=False):
        """`stated`: somebody already says what this may be, or only compares it."""
        if isinstance(e, list):
            return [self.expr(x, stated) for x in e]
        if not isinstance(e, tuple) or not e or e[0] in ("lit", "name", "guess", "settle", "fallback", "try"):
            return e
        k = e[0]
        if len(e) < 2 or not isinstance(k, str):
            return tuple(self.expr(x, stated) for x in e)
        if k in ("check", "as"):
            return (*e[:2], self.expr(e[2], True), *e[3:])
        if k == "lambda":
            return (*e[:3], self.expr(e[3], stated))
        if k == "index":
            return (*e[:2], self.expr(e[2], stated), self.expr(e[3], True))
        if k == "call":
            return self.call(e, stated)
        if k == "bin":
            stated = stated or e[2] in ("==", "!=", "<", "<=", ">", ">=", "in", "matches")
            out = (*e[:3], self.expr(e[3], stated), self.expr(e[4], stated))
            if e[2] == "-" and not stated and e[3][0] != "lit" and e[4][0] != "lit" and self.amount(e[3]) and self.amount(e[4]):
                return self.ask(BELOW, e[1], out)
            return out
        return (*e[:2], *(self.expr(x, stated) for x in e[2:]))

    def ask(self, name, line, e):
        lines = self.unit.lines
        source = lines[line - 1].strip() if 0 < line <= len(lines) else ""
        return "call", line, ("name", line, name), [e, ("lit", line, f"{self.unit.path}:{line}"), ("lit", line, source)]

    def call(self, e, stated):
        name, args = target(e, self.unit)
        if name == "lines" and self.outside and len(args) == 1 and not isinstance(function(name, self.unit), Function):
            a = args[0]
            source = a[2] if a[0] == "field" and a[3] == "out" else a
            if source[0] == "call" and target(source, self.unit)[0] in (("run",) if source is not a else ("read",)):
                return "call", e[1], ("name", e[1], name), [self.ask(EMPTY, a[1], a)]
        stated = stated or name in STATED
        if name in PER_ITEM and len(args) == 2 and args[1][0] == "lambda" and len(args[1][2]) == 1:
            whole, saved = form(args[0], self.names, self.unit), self.names
            first = self.expr(args[0], stated)
            self.names = {**saved, ("form", args[1][2][0]): whole.item if whole else None}
            second = self.expr(args[1], stated)
            self.names = saved
            return "call", e[1], ("name", e[1], name), [first, second]
        return (*e[:2], self.expr(e[2], stated), self.expr(e[3], stated), *e[4:])

    def amount(self, e):
        """Is this something that is never below zero, by what the program itself says?"""
        k = e[0]
        if k == "lit":
            return e[2].__class__ in (int, float) and e[2] >= 0
        if k == "bin":
            return e[2] in ("+", "*", "/", "//", "%") and self.amount(e[3]) and self.amount(e[4])
        kind = form(e, self.names, self.unit)
        if kind:
            return self.never_below(kind)
        if k != "call":
            return False
        name, args = target(e, self.unit)
        if isinstance(function(name, self.unit) if name else None, Function):
            return False
        if name in ("seconds", "len", "count", "size"):
            return True
        if name in ("round", "max", "min") and args and self.amount(args[0]):
            return all(map(self.amount, args if name != "round" else args[:1]))
        if name in ("sum", "max", "min") and args:
            whole = form(args[0], self.names, self.unit)
            if len(args) == 1:
                return bool(whole and whole.item and self.never_below(whole.item))
            if name == "sum" and args[1][0] == "lambda" and len(args[1][2]) == 1:
                saved = self.names
                self.names = {**saved, ("form", args[1][2][0]): whole.item if whole else None}
                out = self.amount(args[1][3])
                self.names = saved
                return out
        return False

    def never_below(self, kind):
        return kind.base == "number" and not kind.optional and kind.low is not None and kind.low >= 0
