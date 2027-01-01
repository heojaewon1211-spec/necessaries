"""Computing at the speed of the machine: the parts of a program that only compute with numbers, true/false and lists
are translated to Blood (https://github.com/anomalyco/blood), which makes a small library of machine code from them.

Nothing depends on it. Without Blood, or for what cannot be translated, the Python translation runs as always. And when
the library gives up (an index outside a list, a number beyond 64 bits, a broken promise), the same part runs again in
Python, which gives the exact answer or the worded error. That is allowed because only code without effects gets here."""
from .basic import Kind
from .check import OWN, Function, arrange, function, target
from .compiler import Compiler

BIG = 2 ** 63
WORD = {"I": "i64", "B": "bool", "F": "f64", "L": "i64"}
ZERO = {"I": "0", "B": "false", "F": "0.0", "L": "0"}
HEAD = '''namespace ground

// All lists lie in one row of words. A list is the place of its head: where its items are, how many, for how many there is room.
struct Heap { m: Vec<i64>, top: i64, keep: i64 }

fn bail() { assert false }
fn zeros(n: i64) -> Vec<i64> { std.Vec.filled(n.to_u64(), 0) }
fn heap(n: i64) -> Heap { Heap { m: zeros(n), top: 0, keep: 0 } }
fn bit(b: bool) -> i64 { if b { 1 } else { 0 } }
fn floor(a: i64, b: i64) -> i64 {
    let q = a / b
    if a % b != 0 && (a < 0) != (b < 0) { q - 1 } else { q }
}
fn rest(a: i64, b: i64) -> i64 {
    let r = a % b
    if r != 0 && (r < 0) != (b < 0) { r + b } else { r }
}
fn real(a: i64) -> f64 {
    if a > 9007199254740992 || a < -9007199254740992 { bail() }
    a.to_f64()
}
fn over(a: f64, b: f64) -> f64 {
    if b == 0.0 { bail() }
    a / b
}
fn most(a: i64, b: i64) -> i64 { if b > a { b } else { a } }
fn least(a: i64, b: i64) -> i64 { if b < a { b } else { a } }
fn mostf(a: f64, b: f64) -> f64 { if b > a { b } else { a } }
fn leastf(a: f64, b: f64) -> f64 { if b < a { b } else { a } }
fn size(a: i64) -> i64 { if a < 0 { -a } else { a } }
fn sizef(a: f64) -> f64 { if a <= 0.0 { 0.0 - a } else { a } }
fn put(mut o: [i64], mut p: i64, x: i64) {
    if p.to_u64() < o.len() { o[p.to_u64()] = x }
    p += 1
}
fn take(s: [i64], mut p: i64) -> i64 {
    p += 1
    s[(p - 1).to_u64()]
}
fn more(mut h: Heap, n: i64) -> i64 {
    let at = h.top
    h.top = at + n
    if h.top.to_u64() > h.m.len() {
        if h.top > 100000000 { bail() }
        std.Vec.append_copy(mut h.m, zeros(h.top + 1024))
    }
    at
}
fn new(mut h: Heap, room: i64) -> i64 {
    let a = more(mut h, 3 + room)
    h.m[a.to_u64()] = a + 3
    h.m[(a + 1).to_u64()] = 0
    h.m[(a + 2).to_u64()] = room
    a
}
fn sized(mut h: Heap, n: i64) -> i64 {
    let a = new(mut h, n)
    h.m[(a + 1).to_u64()] = n
    a
}
fn first(mut h: Heap, p: i64, x: i64) { h.m[p.to_u64()] = x }
fn len(h: Heap, a: i64) -> i64 { h.m[(a + 1).to_u64()] }
fn at(h: Heap, a: i64, i: i64) -> u64 {
    let n = len(h, a)
    let j = if i >= 0 { i } else { i + n }
    if j < 0 || j >= n { bail() }
    (h.m[a.to_u64()] + j).to_u64()
}
fn get(h: Heap, a: i64, i: i64) -> i64 { h.m[at(h, a, i)] }
fn set(mut h: Heap, a: i64, i: i64, x: i64) {
    if a < h.keep { bail() }
    let p = at(h, a, i)
    h.m[p] = x
}
fn push(mut h: Heap, a: i64, x: i64) {
    if a < h.keep { bail() }
    let n = len(h, a)
    let room = h.m[(a + 2).to_u64()]
    if n == room {
        let from = h.m[a.to_u64()]
        let plus = room + 4
        if from + room == h.top {
            let _ = more(mut h, plus)
        } else {
            let to = more(mut h, room + plus)
            for i in 0..n { h.m[(to + i).to_u64()] = h.m[(from + i).to_u64()] }
            h.m[a.to_u64()] = to
        }
        h.m[(a + 2).to_u64()] = room + plus
    }
    h.m[(h.m[a.to_u64()] + n).to_u64()] = x
    h.m[(a + 1).to_u64()] = n + 1
}
fn join(mut h: Heap, a: i64, b: i64) -> i64 {
    let n = new(mut h, len(h, a) + len(h, b))
    for i in 0..len(h, a) { let x = get(h, a, i)
        push(mut h, n, x) }
    for i in 0..len(h, b) { let x = get(h, b, i)
        push(mut h, n, x) }
    n
}
fn copy(mut h: Heap, a: i64) -> i64 {
    let n = new(mut h, len(h, a))
    for i in 0..len(h, a) { let x = get(h, a, i)
        push(mut h, n, x) }
    n
}
'''


class No(Exception):
    """This part cannot be translated."""


class T:
    """A kind that is found out step by step."""

    def __init__(self, k=None, item=None):
        self.k, self.item, self.same = k, item, None

    def end(self):
        t = self
        while t.same:
            t = t.same
        return t


def unify(a, b):
    """Make two kinds one. Was anything learned?"""
    a, b = a.end(), b.end()
    if a is b:
        return False
    if a.k and b.k:
        if a.k != b.k:
            raise No(f"{a.k} and {b.k}")
        if a.k != "L":
            return False
        new = unify(a.item, b.item)
        a.same = b
        return new
    if a.k:
        a, b = b, a
    a.same = b
    return True


def shape(t):
    """A kind as plain data: "I", "F", "B" or ["L", item]."""
    t = t.end()
    return ("L", shape(t.item)) if t.k == "L" else t.k or "I"


class Var:
    def __init__(self, name):
        self.name, self.t, self.code = name, T(), None


def inside(node, words):
    """Is this a node of one of these sorts? A plain list can hold names, and a name can be any word."""
    return node.__class__ is tuple and len(node) > 1 and node[0] in words and node[1].__class__ is int


def writes(node, unit, seen=None):
    """May this change a list that exists already?"""
    seen = set() if seen is None else seen
    if not isinstance(node, (tuple, list)) or not node:
        return False
    if inside(node, ("set",)) and node[2][0] != "name":
        return True
    if inside(node, ("call",)):
        name = target(node, unit)[0]
        f = name and function(name, unit)
        if name == "push":
            return True
        if isinstance(f, Function) and f not in seen:
            seen.add(f)
            if writes(f.body, f.unit, seen):
                return True
    return any(writes(x, unit, seen) for x in node)


def called(node, unit, out):
    """The program's own functions that this calls, at any depth."""
    if isinstance(node, (tuple, list)) and node:
        if inside(node, ("call",)):
            f = function(target(node, unit)[0] or "", unit)
            if isinstance(f, Function) and f not in out:
                out.append(f)
                called(f.body, f.unit, out)
        for x in node:
            called(x, unit, out)
    return out


def laborious(node, unit):
    """Is this worth a library: does it loop, or call something that does?"""
    def loops(n):
        if not isinstance(n, (tuple, list)) or not n:
            return False
        return inside(n, ("for", "while", "lambda")) or any(map(loops, n))
    fs = called(node, unit, [])
    return loops(node) or any(loops(f.body) or f in called(f.body, f.unit, []) for f in fs)


def fits(known, t):
    """Can a value of the kind that facts.py found be of this kind?"""
    t = t.end()
    if known is None or not t.k:
        return True
    if known.__class__ is tuple:
        return t.k == "L" and known[0] == "list" and fits(known[1], t.item)
    return {"int": "I", "number": "IF", "bool": "B"}.get(known, "-").count(t.k) > 0 or known not in ("int", "number", "bool", "text", "none")


class Region:
    """One part of a program in Blood: an expression, or a loop together with the outer variables it changes."""

    def __init__(self, number, unit, memo=lambda f: False):
        self.number, self.unit, self.memo = number, unit, memo
        self.kinds, self.vars, self.free, self.fns, self.specs = {}, {}, {}, {}, {}
        self.final = self.changed = False
        self.out, self.n = [], 0

    # -- what every expression is
    def join(self, a, b):
        self.changed |= unify(a, b)

    def kind(self, e, env):
        t = self.kinds.get(id(e))
        if not t:
            t = self.kinds[id(e)] = T()
        found = getattr(self, "k_" + e[0], self.cannot)(e, env, t)
        if found:
            self.join(t, found)
        return t

    def cannot(self, e, env, t):
        raise No(f"`{e[0]}` on line {e[1]}")

    def number_of(self, *ts):
        """The kinds of numbers, None while one is unknown."""
        for t in ts:
            if not t.end().k and self.final:
                self.join(t, T("I"))
        ks = [t.end().k for t in ts]
        if any(k not in ("I", "F", None) for k in ks):
            raise No("not a number")
        return None if None in ks else ks

    def k_lit(self, e, env, t):
        v = e[2]
        if v.__class__ is bool:
            return T("B")
        if v.__class__ is int and abs(v) < BIG:
            return T("I")
        if v.__class__ is float and v == v and abs(v) < 1e300:
            return T("F")
        raise No("literal")

    def k_name(self, e, env, t):
        return self.look(e[2], env, t).t

    def look(self, name, env, t=None):
        for scope in reversed(env):
            if name in scope:
                return scope[name]
        if env[0].get(None) is not None:  # inside a function: only constants of the file
            unit = env[0][None].unit
            s = next((s for s in unit.body if s[0] == "let" and s[2] == name and not s[4]), None) if name not in unit.shared else None
            if s and s[3][0] == "lit" and s[3][2].__class__ in (int, float, bool):
                v = Var(name)
                v.t, v.code = self.k_lit(s[3], env, None), self.literal(s[3][2])
                env[0][name] = v
                return v
            raise No("outer variable")
        if function(name, self.unit):
            raise No("function as a value")
        if name not in self.free:
            self.free[name] = Var(name)
        return self.free[name]

    def k_list(self, e, env, t):
        item = t.end().item if t.end().k == "L" else T()
        for x in e[2]:
            self.join(item, self.kind(x, env))
        return T("L", item)

    def k_bin(self, e, env, t):
        op, a, b = e[2], self.kind(e[3], env), self.kind(e[4], env)
        if op == "+" and "L" in (a.end().k, b.end().k):
            self.join(a, b)
            return a
        if op in ("==", "!=") and (a.end().k == "B" or b.end().k == "B"):
            self.join(a, b)
            return T("B")
        if op not in ("+", "-", "*", "/", "//", "%", "==", "!=", "<", "<=", ">", ">="):
            raise No(op)
        ks = self.number_of(a, b)
        if op in ("==", "!=", "<", "<=", ">", ">="):
            return T("B")
        if op == "/":
            return T("F")
        if not ks:
            return None
        if op in ("//", "%") and "F" in ks:
            raise No("floor of a float")
        return T("F" if "F" in ks else "I")

    def truth(self, e, env):
        self.join(self.kind(e, env), T("B"))

    def k_logic(self, e, env, t):
        self.truth(e[3], env)
        self.truth(e[4], env)
        return T("B")

    def k_not(self, e, env, t):
        self.truth(e[2], env)
        return T("B")

    def k_ifx(self, e, env, t):
        self.truth(e[2], env)
        self.join(self.kind(e[3], env), self.kind(e[4], env))
        return self.kind(e[3], env)

    def k_index(self, e, env, t):
        box = self.kind(e[2], env)
        self.join(self.kind(e[3], env), T("I"))
        if not box.end().k:
            self.join(box, T("L", T()))
        if box.end().k != "L":
            raise No("index")
        return box.end().item

    def limits(self, spec):
        """A declared kind that can be checked here."""
        if spec.optional or spec.choices or spec.fields is not None or spec.cut or spec.base not in ("number", "bool", "list", "any") or spec.form not in (None, "int") or spec.key:
            raise No("kind")
        if spec.item and not spec.item.plain():
            self.limits(spec.item)
            if spec.item.low is not None or spec.item.high is not None:
                raise No("limits of items")

    def promised(self, place, spec):
        """`declared`, the same object every time."""
        if place not in self.specs:
            self.specs[place] = self.declared(spec)
        return self.specs[place]

    def declared(self, spec):
        """The kind that a declaration promises, as far as it says."""
        self.limits(spec)
        if spec.base == "bool":
            return T("B")
        if spec.base == "number":
            return T("I") if spec.form == "int" else None
        if spec.base == "list":
            return T("L", spec.item and self.declared(spec.item) or T())

    def k_check(self, e, env, t):
        known = self.promised(id(e), e[3])
        inner = self.kind(e[2], env)
        if known:
            self.join(inner, known)
        return inner

    def each(self, seq, env):
        """The kind of the items of a list that may never have to exist."""
        name, args = target(seq, self.unit) if seq[0] == "call" else (None, ())
        if name == "range" and len(args) in (1, 2) and not isinstance(function(name, self.unit), Function):
            for a in args:
                self.join(self.kind(a, env), T("I"))
            return T("I")
        if name in ("map", "filter") and len(args) == 2 and args[1][0] == "lambda" and not isinstance(function(name, self.unit), Function):
            item = self.each(args[0], env)
            out = self.inner(args[1], item, env)
            if name == "filter":
                self.join(out, T("B"))
                return item
            return out
        t = self.kind(seq, env)
        if not t.end().k:
            self.join(t, T("L", T()))
        if t.end().k != "L":
            raise No("loop over that")
        return t.end().item

    def var(self, node, name):
        key = id(node), name
        if key not in self.vars:
            self.n += 1
            self.vars[key] = Var(name)
            self.vars[key].code = f"v{self.n}"
        return self.vars[key]

    def inner(self, lam, item, env):
        if len(lam[2]) != 1:
            raise No("lambda")
        v = self.var(lam, lam[2][0])
        self.join(v.t, item)
        return self.kind(lam[3], env + [{v.name: v}])

    def k_call(self, e, env, t):
        name, args = target(e, self.unit)
        f = name and function(name, self.unit)
        if not f:
            raise No(f"a call on line {e[1]}")
        if isinstance(f, Function):
            return self.call(f, args, env)
        if any(a[0] == "named" for a in args):
            raise No("named")
        n = len(args)
        if name in ("range", "map", "filter") and n in (1, 2):
            return T("L", self.each(e, env))
        if name == "len" and n == 1:
            self.each(args[0], env)
            return T("I")
        if name == "push" and n == 2:
            box, x = self.kind(args[0], env), self.kind(args[1], env)
            self.join(box, T("L", x))
            return box
        if name == "abs" and n == 1:
            t = self.kind(args[0], env)
            self.number_of(t)
            return t
        if name in ("max", "min") and n > 1:
            ts = [self.kind(a, env) for a in args]
            ks = self.number_of(*ts)
            if ks and len(set(ks)) > 1:
                raise No("max of both kinds")
            for t in ts[1:]:
                self.join(ts[0], t)
            return ts[0]
        if name in ("max", "min", "sum") and n == 1 or name in ("sum", "count", "any", "all") and n == 2 and args[1][0] == "lambda":
            item = self.each(args[0], env)
            if n == 2:
                item = self.inner(args[1], item, env)
            if name in ("count", "any", "all"):
                self.join(item, T("B"))
                return T("I" if name == "count" else "B")
            ks = self.number_of(item)
            if ks == ["F"] and name == "sum":
                raise No("the sum of floats")  # Python adds them up in a more exact way
            return item
        raise No(f"`{name}` on line {e[1]}")

    def call(self, f, args, env):
        if f.effect or self.memo(f) or any(d for _, _, d in f.specs) or f.unit is not self.unit:
            raise No("that function")
        args = arrange(f, args)
        if f not in self.fns:
            self.fns[f] = [[self.var(f, p) for p in f.params], T(), None]
            self.changed = True
        params, result, _ = self.fns[f]
        for p, a in zip(params, args):
            self.join(p.t, self.kind(a, env))
        return result

    # -- statements
    def body(self, f):
        """The kinds inside a function."""
        params, result, _ = self.fns[f]
        for v, (p, spec, _) in zip(params, f.specs):
            known = spec and self.promised((f, p), spec)
            if known:
                self.join(v.t, known)
        known = f.gives and self.promised((f, None), f.gives)
        if known:
            self.join(result, known)
        self.block(f.body, [{None: f}, {v.name: v for v in params}], result)

    def block(self, body, env, result):
        env = env + [{}]
        for s in body:
            self.stmt(s, env, result)

    def stmt(self, s, env, result):
        k = s[0]
        if k == "let":
            t = self.kind(s[3], env)
            if t.end().k == "N":
                raise No("none")
            v = self.var(s, s[2])
            self.join(v.t, t)
            env[-1][s[2]] = v
        elif k == "set":
            t = self.kind(s[3], env)
            if s[2][0] == "name":
                self.join(self.look(s[2][2], env).t, t)
            elif s[2][0] == "index":
                self.join(self.kind(s[2], env), t)
            else:
                raise No("set")
        elif k == "if":
            for c, b in s[2]:
                self.truth(c, env)
                self.block(b, env, result)
            self.block(s[3], env, result)
        elif k == "for":
            item, scope = self.each(s[3], env), {}
            for name, t in zip(s[2], (T("I"), item) if len(s[2]) == 2 else (item,)):
                v = scope[name] = self.var(s, name)
                self.join(v.t, t)
            self.block(s[4], env + [scope], result)
        elif k == "while":
            self.truth(s[2], env)
            self.join(self.kind(s[3], env), T("I"))
            self.block(s[4], env, result)
        elif k == "return":
            if result is None:
                raise No("return")
            self.join(result, T("N") if s[2] == ("lit", s[2][1], None) else self.kind(s[2], env))
            for _, promise in s[3] if len(s) > 3 else ():
                v = self.var(s, "result")
                self.join(v.t, result)
                self.truth(promise, env + [{"result": v}])
        elif k == "require":
            self.truth(s[2], env)
        elif k == "expr":
            self.kind(s[2], env)
        elif k not in ("break", "continue"):
            raise No(k)

    # -- code. Every method gives an expression; what must happen before it goes to self.out
    def temp(self, t, code):
        self.n += 1
        self.out.append(f"let t{self.n}: {WORD[t.end().k or 'I']} = {code}")
        return f"t{self.n}"

    def literal(self, v):
        if v.__class__ is bool:
            return "true" if v else "false"
        if v.__class__ is int:
            return f"{v}i64" if v >= 0 else f"(0i64 - {-v}i64)"
        return f"{v!r}f64" if v > 0 and "e" not in repr(v) and len(repr(v)) < 9 else f"std.f64.from_bits({self.bits(v)}u64)"

    @staticmethod
    def bits(v):
        from array import array
        return array("Q", array("d", [v]).tobytes())[0]

    def several(self, es, env):
        """Expressions in order: when a later one needs work before it, the earlier ones must be read first."""
        codes = []
        for e in es:
            mark = len(self.out)
            c = self.x(e, env)
            new = self.out[mark:]
            if new:
                del self.out[mark:]
                codes = [self.temp(self.kinds[id(o)], p) if "h" in p and "(" in p else p for p, o in zip(codes, es)]
                self.out += new
            codes.append(c)
        return codes

    def apart(self, make):
        """The code of something that may not happen: (what comes before, the expression)."""
        kept, self.out = self.out, []
        try:
            code = make()
            return self.out, code
        finally:
            self.out = kept

    def t(self, e):
        return self.kinds[id(e)].end()

    def x(self, e, env):
        return getattr(self, "x_" + e[0])(e, env)

    def x_lit(self, e, env):
        return self.literal(e[2])

    def x_name(self, e, env):
        return self.look(e[2], env).code

    def word(self, t, code):
        """As it lies in a list."""
        k = t.end().k
        return f"bit({code})" if k == "B" else f"std.f64.to_bits({code}).to_i64()" if k == "F" else code

    def back(self, t, code):
        k = t.end().k
        return f"({code} != 0)" if k == "B" else f"std.f64.from_bits({code}.to_u64())" if k == "F" else code

    def x_list(self, e, env):
        t, codes = self.t(e), self.several(e[2], env)
        codes = [self.temp(self.kinds[id(x)], c) if "h" in c and "(" in c else c for x, c in zip(e[2], codes)]
        n = self.temp(T("I"), f"{'sized' if codes else 'new'}(mut h, {len(codes)})")
        for i, c in enumerate(codes):
            self.out.append(f"first(mut h, {n} + {i + 3}, {self.word(t.item, c)})")
        return n

    def real(self, e, code):
        return code if self.t(e).k == "F" else f"real({code})"

    def x_bin(self, e, env):
        op, (a, b) = e[2], self.several([e[3], e[4]], env)
        ka, kb = self.t(e[3]).k, self.t(e[4]).k
        if ka == "L":
            return self.temp(T("I"), f"join(mut h, {a}, {b})")
        if op == "/":
            return f"over({self.real(e[3], a)}, {self.real(e[4], b)})"
        if "F" in (ka, kb):
            a, b = self.real(e[3], a), self.real(e[4], b)
        if op in ("//", "%"):
            return f"{'floor' if op == '//' else 'rest'}({a}, {b})"
        return f"({a} {op} {b})"

    def x_logic(self, e, env):
        a = self.x(e[3], env)
        before, b = self.apart(lambda: self.x(e[4], env))
        if not before:
            return f"({a} {'&&' if e[2] == 'and' else '||'} {b})"
        t = self.temp(T("B"), a)
        self.out += [f"if {t if e[2] == 'and' else '!' + t} {{", *before, f"{t} = {b}", "}"]
        return t

    def x_not(self, e, env):
        return f"(!{self.x(e[2], env)})"

    def x_ifx(self, e, env):
        c = self.x(e[2], env)
        (one, a), (two, b) = self.apart(lambda: self.x(e[3], env)), self.apart(lambda: self.x(e[4], env))
        if not one and not two:
            return f"(if {c} {{ {a} }} else {{ {b} }})"
        t = self.temp(self.t(e), ZERO[self.t(e).k or "I"])
        self.out += [f"if {c} {{", *one, f"{t} = {a}", "} else {", *two, f"{t} = {b}", "}"]
        return t

    def x_index(self, e, env):
        a, i = self.several([e[2], e[3]], env)
        t = self.t(e[2])
        return self.back(t.item, f"get(h, {a}, {i})")

    def guard(self, spec, t, code):
        """Stop when a value is outside its declared limits."""
        if spec.base == "number" and (spec.low is not None or spec.high is not None):
            real = t.end().k == "F"
            for op, n in (("<", spec.low), (">", spec.high)):
                if n is not None:
                    if not real and n != int(n):
                        raise No("limit")
                    self.out.append(f"if {code} {op} {self.literal(float(n) if real else int(n))} {{ bail() }}")

    def x_check(self, e, env):
        code = self.x(e[2], env)
        if e[3].low is None and e[3].high is None:
            return code
        code = self.temp(self.t(e), code)
        self.guard(e[3], self.t(e), code)
        return code

    def loop(self, seq, env, use, careful=False):
        """Do something with every item: `use(code of the item)` writes the inside of the loop."""
        name, args = target(seq, self.unit) if seq[0] == "call" else (None, ())
        own = name and isinstance(function(name, self.unit), Function)
        if name == "range" and not own:
            codes = self.several(args, env)
            low, high = codes if len(codes) == 2 else ("0", codes[0])
            low, high = self.temp(T("I"), low), self.temp(T("I"), high)
            self.n += 1
            i = f"i{self.n}"
            self.out.append(f"for {i} in {low}..{high} {{")
            use(i)
            self.out.append("}")
        elif name in ("map", "filter") and not own and len(args) == 2:
            lam = args[1]
            v = self.var(lam, lam[2][0])

            def step(item):
                self.out.append(f"let {v.code}: {WORD[v.t.end().k or 'I']} = {item}")
                got = self.x(lam[3], env + [{v.name: v}])
                if name == "map":
                    return use(got)
                self.out.append(f"if {got} {{")
                use(v.code)
                self.out.append("}")
            self.loop(args[0], env, step, careful or writes(lam, self.unit))
        else:
            a = self.x(seq, env)
            t = self.t(seq)
            a = self.temp(T("I"), f"copy(mut h, {a})" if careful and seq[0] != "list" else a)
            self.n += 1
            i = f"i{self.n}"
            self.out.append(f"for {i} in 0..len(h, {a}) {{")
            use(self.back(t.item, f"get(h, {a}, {i})"))
            self.out.append("}")

    def x_call(self, e, env):
        name, args = target(e, self.unit)
        f = function(name, self.unit)
        if isinstance(f, Function):
            args = arrange(f, args)
            codes = self.several(args, env)
            deep = ["d + 1" if env[0].get(None) in self.ring(f) else "0"] if f in self.ring(f) else []
            code = f"f_{self.number}_{list(self.fns).index(f)}({', '.join(['mut h', *deep, *self.still(args, codes)])})"
            return self.temp(self.t(e), code)
        if name in ("range", "map", "filter"):
            t = self.t(e)
            n = self.temp(T("I"), f"new(mut h, 0)")
            self.loop(e, env, lambda item: self.out.append(f"push(mut h, {n}, {self.word(t.item, self.fixed(t.item, item))})"))
            return n
        if name == "len":
            if args[0][0] == "call" and target(args[0], self.unit)[0] in ("range", "map", "filter"):
                n = self.temp(T("I"), "0")
                self.loop(args[0], env, lambda item: self.out.append(f"{n} += 1"))
                return n
            return f"len(h, {self.x(args[0], env)})"
        if name == "push":
            a, x = self.several(args, env)
            t = self.t(args[0])
            a = self.temp(T("I"), a)
            self.out.append(f"push(mut h, {a}, {self.word(t.item, self.fixed(t.item, x))})")
            return a
        real = self.t(e).k == "F"
        if name == "abs":
            return f"{'sizef' if real else 'size'}({self.x(args[0], env)})"
        pick = ("most" if name == "max" else "least") + ("f" if real else "")
        if name in ("max", "min") and len(args) > 1:
            codes = self.several(args, env)
            out = codes[0]
            for c in codes[1:]:
                out = f"{pick}({out}, {c})"
            return out
        lam = args[1] if len(args) == 2 else None
        r = self.temp(self.t(e), {"any": "false", "all": "true"}.get(name) or ZERO[self.t(e).k or "I"])
        first = self.temp(T("B"), "true") if name in ("max", "min") else None

        def step(item):
            if lam:
                v = self.var(lam, lam[2][0])
                self.out.append(f"let {v.code}: {WORD[v.t.end().k or 'I']} = {item}")
                item = self.x(lam[3], env + [{v.name: v}])
            if name == "sum":
                self.out.append(f"{r} += {item}")
            elif name == "count":
                self.out.append(f"if {item} {{ {r} += 1 }}")
            elif name in ("any", "all"):
                self.out += [f"if {'' if name == 'any' else '!'}{item} {{", f"{r} = {'true' if name == 'any' else 'false'}", "break", "}"]
            else:
                x = self.temp(self.t(e), item)
                self.out.append(f"if {first} {{ {r} = {x} }} else {{ {r} = {pick}({r}, {x}) }}")
                self.out.append(f"{first} = false")
        self.loop(args[0], env, step, lam is not None and writes(lam, self.unit))
        if first:
            self.out.append(f"if {first} {{ bail() }}")
        return r

    def fixed(self, t, code):
        """Something that reads the heap cannot stand in a call that changes it."""
        return self.temp(t, code) if "(" in code and "h" in code else code

    def still(self, args, codes):
        return [self.fixed(self.kinds[id(a)], c) for a, c in zip(args, codes)]

    def ring(self, f):
        """The functions that f may call and that may call f."""
        mine = called(f.body, f.unit, [])
        return [g for g in mine if f in called(g.body, g.unit, [])] if f in mine else []

    def write(self, body, env):
        env = env + [{}]
        for s in body:
            self.write_one(s, env)

    def write_one(self, s, env):
        k, out = s[0], self.out
        if k == "let":
            code = self.x(s[3], env)
            v = self.var(s, s[2])
            out.append(f"let {v.code}: {WORD[v.t.end().k or 'I']} = {code}")
            env[-1][s[2]] = v
        elif k == "set" and s[2][0] == "name":
            code = self.x(s[3], env)
            v = self.look(s[2][2], env)
            out.append(f"{v.code} = {code}")
        elif k == "set":
            a, i, value = self.several([s[2][2], s[2][3], s[3]], env)
            t = self.t(s[2][2])
            a, i, value = self.still([s[2][2], s[2][3], s[3]], [a, i, value])
            out.append(f"set(mut h, {a}, {i}, {self.word(t.item, value)})")
        elif k == "if":
            closing = 0
            for n, (c, b) in enumerate(s[2]):
                if n:
                    out.append("} else {")
                code = self.x(c, env)
                out.append(f"if {code} {{")
                closing += 1
                self.write(b, env)
            if s[3]:
                out.append("} else {")
                self.write(s[3], env)
            out += ["}"] * closing
        elif k == "for":
            vs = [self.var(s, name) for name in s[2]]
            count = self.temp(T("I"), "-1") if len(vs) == 2 else None

            def step(item):
                out.append(f"let {vs[-1].code}: {WORD[vs[-1].t.end().k or 'I']} = {item}")
                if count:
                    out.append(f"{count} += 1")
                    out.append(f"let {vs[0].code}: i64 = {count}")
                self.write(s[4], env + [{v.name: v for v in vs}])
            self.loop(s[3], env, step, writes(s[4], self.unit))
        elif k == "while":
            limit = self.temp(T("I"), self.x(s[3], env))
            n = self.temp(T("I"), "0")
            out.append("while true {")
            code = self.x(s[2], env)
            out.append(f"if !{code} {{ break }}")
            out.append(f"if {n} >= {limit} {{ bail() }}")
            out.append(f"{n} += 1")
            self.write(s[4], env)
            out.append("}")
        elif k == "return":
            f = env[0][None]
            _, result, _ = self.fns[f]
            none = result.end().k == "N"
            code = "0" if none else self.temp(result, self.x(s[2], env))
            if f.gives and not none:
                self.guard(f.gives, result, code)
            for _, promise in s[3] if len(s) > 3 else ():
                v = self.var(s, "result")
                out.append(f"let {v.code}: {WORD[v.t.end().k or 'I']} = {code}")
                kept = self.x(promise, env + [{"result": v}])
                out.append(f"if !{kept} {{ bail() }}")
            if self.frees(f):
                out.append("h.top = m")
            out.append(f"return {code}")
        elif k == "require":
            out.append(f"if !{self.x(s[2], env)} {{ bail() }}")
        elif k == "expr":
            code = self.x(s[2], env)
            if "(" in code:
                out.append(f"let _ = {code}")
        else:
            out.append(k)

    def frees(self, f):
        """Can the lists that f made be dropped when it returns? Not when it gives one back, or can hang one into another."""
        params, result, _ = self.fns[f]
        return result.end().k != "L" and not any(v.t.end().k == "L" and v.t.end().item.end().k == "L" for v in params)

    def function(self, f, n):
        params, result, _ = self.fns[f]
        self.out = out = []
        deep = f in self.ring(f)
        if deep:
            out.append("if d > 4000 { bail() }")
        if self.frees(f):
            out.append("let m = h.top")
        for i, (v, (_, spec, _)) in enumerate(zip(params, f.specs)):
            out.append(f"let {v.code}: {WORD[v.t.end().k or 'I']} = p{i}")
            if spec:
                self.guard(spec, v.t, v.code)
        self.write(f.body, [{None: f}, {v.name: v for v in params}])
        k = result.end().k
        if k != "N" and k:
            out.append("bail()")  # its end gives none
        kind = WORD.get(k, "i64")
        out.append(ZERO.get(k, "0"))
        ps = ", ".join(["mut h: Heap", *(["d: i64"] if deep else []), *(f"p{i}: {WORD[v.t.end().k or 'I']}" for i, v in enumerate(params))])
        return [f"fn f_{self.number}_{n}({ps}) -> {kind} {{", *out, "}"]

    # -- the whole
    def settle(self, work):
        """Go over it again until nothing new is found out."""
        for final in (False, True):
            self.final = final
            for _ in range(60):
                self.changed = False
                work()
                for f in list(self.fns):
                    self.body(f)
                if not self.changed:
                    break
            else:
                raise No("too hard")

    def reader(self, t):
        """Blood that reads a value of this kind from the words of the input: (helpers, expression)."""
        t = t.end()
        if t.k != "L":
            return [], self.back(t, "take(s, mut p)")
        self.n += 1
        fn = f"r_{self.number}_{self.n}"
        more, item = self.reader(t.item)
        return more + [f"fn {fn}(mut h: Heap, s: [i64], mut p: i64) -> i64 {{", "let n = take(s, mut p)", "let a = new(mut h, n)", "for i in 0..n {",
                       f"let x = {item}", f"push(mut h, a, {self.word(t.item, 'x')})", "}", "a", "}"], f"{fn}(mut h, s, mut p)"

    def writer(self, t, code):
        """Blood that writes it to the output. A list from outside or one that is there twice must stay the same list, so Python has to do it."""
        t = t.end()
        if t.k != "L":
            return [], f"put(mut o, mut p, {self.word(t, code)})"
        self.n += 1
        fn = f"w_{self.number}_{self.n}"
        more, item = self.writer(t.item, "x")
        return more + [f"fn {fn}(mut h: Heap, mut o: [i64], mut p: i64, a: i64) {{", "if a < h.keep || h.m[(a + 2).to_u64()] < 0 { bail() }", "h.m[(a + 2).to_u64()] = -1",
                       "let n = len(h, a)", "put(mut o, mut p, n)", "for i in 0..n {", f"let x = {self.back(t.item, 'get(h, a, i)')}", item, "}", "}"], f"{fn}(mut h, mut o, mut p, {code})"

    def finish(self, main, results):
        """All the code of this part. `main` writes its statements and gives the codes of the results."""
        lines = []
        for n, f in enumerate(self.fns):
            lines += self.function(f, n)
        free = list(self.free.values())
        self.out, out = [], []
        for i, v in enumerate(free):
            self.n += 1
            v.code = f"v{self.n}"
        codes = main()
        scalar = len(results) == 1 and results[0].end().k in (None, "I", "F", "B") and all(v.t.end().k != "L" for v in free)
        name, start = f"g_{self.number}", 1024 if any("(mut h" in line for line in [*lines, *self.out]) or not scalar else 0
        if scalar:
            out = [f'@export("{name}")', f"pub fn {name}({', '.join(f'a{i}: ' + ('f64' if v.t.end().k == 'F' else 'i64') for i, v in enumerate(free))}) -> {'f64' if results[0].end().k == 'F' else 'i64'} {{", f"let h = heap({start})"]
            out += [f"let {v.code}: {WORD[v.t.end().k or 'I']} = {f'a{i}' if v.t.end().k == 'F' else self.back(v.t, f'a{i}')}" for i, v in enumerate(free)]
            out += [*self.out, codes[0] if results[0].end().k == "F" else self.word(results[0], codes[0]), "}"]
        else:
            out = [f'@export("{name}")', f"pub fn {name}(s: [i64], mut o: [i64]) -> i64 {{", f"let h = heap(s.len().to_i64() * 4 + {start})", "let p: i64 = 0"]
            for v in free:
                more, code = self.reader(v.t)
                lines += more
                out.append(f"let {v.code}: {WORD[v.t.end().k or 'I']} = {code}")
            out += ["h.keep = h.top", *self.out, "p = 0"]
            for t, c in zip(results, codes):
                more, code = self.writer(t, c)
                lines += more
                out.append(code)
            out += ["p", "}"]
        return lines + out, scalar

    def expression(self, e):
        t = []
        self.settle(lambda: t.append(self.kind(e, [{}])))
        if t[-1].end().k == "N":
            raise No("none")
        code, scalar = self.finish(lambda: [self.x(e, [{}])], [t[-1]])
        return code, scalar, [t[-1]]

    def statement(self, s, changes):
        """A loop. `changes` are the outer variables it sets."""
        self.settle(lambda: self.block([s], [{}], None))
        for name in changes:
            if name not in self.free:
                raise No("unknown variable")
        results = [self.free[n].t for n in changes]

        def main():
            self.write([s], [{}])
            return [self.free[n].code for n in changes]
        code, scalar = self.finish(main, results)
        return code, scalar, results


SPEAK = '''
fn tiny(x: f64) -> str {
    let a = if x < 0.0 { 0.0 - x } else { x }
    if a >= 0.0001 || a < 0.000000001 { return "${x}" }
    std.text.replace("${x}", "e-", "e-0")
}
'''


class Program(Region):
    """A whole program that only computes and shows. It becomes a program of its own that needs neither Ground nor Python."""

    def shown(self, e, env):
        """Find the kinds in something that is shown."""
        if e[0] == "text":
            for p in e[2]:
                if not isinstance(p, str):
                    self.shown(p, env)
        elif e[0] == "ifx":
            self.truth(e[2], env)
            self.shown(e[3], env)
            self.shown(e[4], env)
        elif e[0] != "lit" or e[2].__class__ is not str:
            if self.kind(e, env).end().k == "N":
                raise No("none")

    @staticmethod
    def quoted(s):
        return '"' + "".join(c if c.isprintable() and c not in '"\\$' else f"\\u{{{ord(c):x}}}" for c in s) + '"'

    def line(self, code):
        self.n += 1
        self.out.append(f"let s{self.n}: str = {code}")
        return f"s{self.n}"

    def say(self, t, code, deep=False):
        """Blood for the text of a value."""
        t = t.end()
        if t.k == "F":
            return self.line(f"tiny({code})")
        if t.k != "L":
            return self.line(f'"${{{code}}}"') if "(" not in code else self.line(f'"${{{self.temp(t, code)}}}"')
        a, text = self.temp(T("I"), code), self.line('""')
        self.n += 1
        i = f"i{self.n}"
        self.out.append(f"for {i} in 0..len(h, {a}) {{")
        item = self.say(t.item, self.back(t.item, f"get(h, {a}, {i})"))
        self.out += [f'{text} = if {i} == 0 {{ {item} }} else {{ "${{{text}}}, ${{{item}}}" }}', "}"]
        return self.line(f'"[${{{text}}}]"')

    def spoken(self, e, env):
        """A variable with the text of something that is shown."""
        if e[0] == "text":
            parts = [self.quoted(p)[1:-1] if isinstance(p, str) else f"${{{self.spoken(p, env)}}}" for p in e[2]]
            return self.line('"' + "".join(parts) + '"')
        if e[0] == "lit" and e[2].__class__ is str:
            return self.line(self.quoted(e[2]))
        if e[0] == "ifx":
            c, t = self.x(e[2], env), self.line('""')
            self.out.append(f"if {c} {{")
            self.out.append(f"{t} = {self.spoken(e[3], env)}")
            self.out.append("} else {")
            self.out.append(f"{t} = {self.spoken(e[4], env)}")
            self.out.append("}")
            return t
        return self.say(self.kinds[id(e)], self.x(e, env))

    def stmt(self, s, env, result):
        if s[0] != "show" or result is not None:
            return super().stmt(s, env, result)
        self.shown(s[2], env)
        if s[3]:
            self.join(self.kind(s[3], env), T("I"))

    def write_one(self, s, env):
        if s[0] != "show":
            return super().write_one(s, env)
        out, put = self.out, 'std.sys.Stdio.write_out("${%s}\\n")?'
        most = self.temp(T("I"), self.x(s[3], env) if s[3] else "200")
        out.append(f"if {most} < 1 {{ bail() }}")
        t = self.kinds.get(id(s[2]))
        if not t or t.end().k != "L":
            whole = self.spoken(s[2], env)
            if s[2][0] not in ("lit", "text", "ifx") or "\\u{a}" not in "".join(out[-3:]):
                out.append(put % whole)
                return
            raise No("several lines at once")
        a, item = self.temp(T("I"), self.x(s[2], env)), t.end().item
        self.n += 1
        i = f"i{self.n}"
        out += [f"for {i} in 0..least(len(h, {a}), {most}) {{"]
        out += [put % self.say(item, self.back(item, f"get(h, {a}, {i})")), "}"]
        out += [f"if len(h, {a}) > {most} {{", f"let more: i64 = len(h, {a}) - {most}", f"let all: i64 = len(h, {a})", put.replace("${%s}", "... ${more} of ${all} lines not shown"), "}"]

    def whole(self, body):
        body = [s for s in body if s[0] not in ("fn", "use")]
        self.settle(lambda: self.block(body, [{}], None))
        if self.free:
            raise No("outer variable")
        lines = []
        for n, f in enumerate(self.fns):
            lines += self.function(f, n)
        self.out = []
        self.write(body, [{}])
        main = ["fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {", "let h = heap(1024)", *self.out, "}"]
        return HEAD + SPEAK + "\n".join(lines + main) + "\n"


def standalone(unit, tool, out):
    """Make a program for this computer. Returns (done, what Blood or the translation says)."""
    import os
    import shutil
    import subprocess
    import tempfile
    try:
        source = Program(0, unit).whole(unit.body)
    except (No, RecursionError, ValueError, KeyError) as e:
        return False, str(e)
    folder = tempfile.mkdtemp()
    try:
        for name, text in (("package", 'Package {\n    name: "ground"\n    version: "0.1.0"\n    entry: "ground.main"\n}\n'), ("main", source)):
            with open(f"{folder}/{name}.blood", "w", encoding="utf-8") as f:
                f.write(text)
        done = subprocess.run([tool, "build", "main.blood", "-o", "program"], cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if done.returncode:
            return False, done.stdout + done.stderr
        shutil.move(f"{folder}/program", out)
        return True, os.path.getsize(out)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def sets(node, out):
    """The names that are given a value, in order."""
    if isinstance(node, (tuple, list)) and node:
        if inside(node, ("set",)) and node[2][0] == "name" and node[2][2] not in out:
            out.append(node[2][2])
        for x in node:
            sets(x, out)
    return out


def made(node, out):
    """The names that are declared inside."""
    if isinstance(node, (tuple, list)) and node:
        if inside(node, ("let",)):
            out.add(node[2])
        if inside(node, ("for",)):
            out.update(node[2])
        for x in node:
            made(x, out)
    return out


def free_writes(node, unit, own):
    """Does this change a list that comes from outside?"""
    def root(e):
        while e[0] == "index":
            e = e[2]
        return e[0] == "name" and e[2] not in own
    if not isinstance(node, (tuple, list)) or not node:
        return False
    if inside(node, ("set",)) and node[2][0] != "name" and root(node[2]) or inside(node, ("call",)) and target(node, unit)[0] == "push" and root(target(node, unit)[1][0]):
        return True
    return any(free_writes(x, unit, own) for x in node)


class Native(Compiler):
    """Translates to Python as always, but hands what it can to Blood."""

    before = 0  # parts that the library already has; the tests put many programs in one

    def __init__(self, main):
        self.pieces, self.blood, self.known, self.busy, self.memory = [], [], {}, False, {}
        super().__init__(main)

    def memo(self, f):
        if f not in self.memory:
            self.memory[f] = self.repeats(f)
        return self.memory[f]

    def region(self, node, work, statement):
        """Translate one part, once. Gives (its number, the outer names it uses), or None when that is not possible."""
        key = id(node), statement
        if key not in self.known:
            self.known[key] = None
            r = Region(self.before + len(self.pieces), self.unit, self.memo)
            try:
                code, scalar, results = work(r)
                if not all(fits(self.type(("name", 0, n)), v.t) for n, v in r.free.items() if n[:1] != OWN):
                    return None
            except (No, RecursionError, ValueError, KeyError):
                return None
            self.blood += code
            self.pieces.append((scalar, [shape(v.t) for v in r.free.values()], [shape(t) for t in results], statement))
            self.known[key] = len(self.pieces) - 1, list(r.free)
        return self.known[key]

    def expr(self, e):
        if self.busy or e[0] != "call" or not laborious(e, self.unit) or self.has_effect(e) or self.returns(e):
            return super().expr(e)
        got = None if free_writes(e, self.unit, made(e, set())) else self.region(e, lambda r: r.expression(e), False)
        if got:
            names = [self.python_name(n) for n in got[1]]
            slow = self.plainly(lambda: super(Native, self).expr(e))
            return f"_n{got[0]}({', '.join([f'lambda {chr(44).join(names)}: {slow}', *names])})"
        else:  # perhaps the function itself can be, with what Python gives it
            name, given = target(e, self.unit)
            f = name and function(name, self.unit)
            if not isinstance(f, Function) or any(a[0] == "named" for a in given) or len(given) != len(f.params):
                return super().expr(e)
            stand = [("name", e[1], f"{OWN}{i}") for i in range(len(given))]
            call = ("call", e[1], ("name", e[1], name), stand)
            got = self.region(f, lambda r: r.expression(call), False)
            if not got:
                return super().expr(e)
            self.straight = False
            names, values = [f"_a{i}" for i in range(len(given))], ", ".join([self.expr(a) for a in given])
            used = [f"_a{n[len(OWN):]}" for n in got[1]]
            slow = f"f{f.unit.id}_{f.name}({', '.join(names)})"
            if used == names:
                return f"_n{got[0]}(lambda {', '.join(names)}: {slow}, {values})" if names else f"_n{got[0]}(lambda: {slow})"
            return f"(lambda {', '.join(names)}: _n{got[0]}({', '.join([f'lambda *_: {slow}', *used])}))({values})"

    def returns(self, node):
        """Does this come back to the function it stands in? The call from outside is handed over; in between that would only make the recursion deeper."""
        return self.fn is not None and self.fn in called(node, self.unit, [])

    def plainly(self, work):
        self.busy = True
        try:
            return work()
        finally:
            self.busy = False

    def stmt(self, s):
        if self.busy or s[0] not in ("for", "while") or self.has_effect(s) or not self.calm(s) or self.returns(s):
            return super().stmt(s)
        own = made(s, set())
        changes = [n for n in sets(s, []) if n not in own]
        if not changes or free_writes(s, self.unit, own):
            return super().stmt(s)
        got = self.region(s, lambda r: r.statement(s, changes), True)
        if not got:
            return super().stmt(s)
        t, line = self.temp(), s[1]
        self.emit(line, f"{t} = _n{got[0]}({', '.join(['None', *map(self.python_name, got[1])])})")
        self.emit(line, f"if {t} is None:")
        self.pad += 1
        self.plainly(lambda: super(Native, self).stmt(s))
        self.pad -= 1
        self.emit(line, f"else: {', '.join(map(self.python_name, changes))}, = {t}")

    def calm(self, node):
        """Nothing in it shows something or leaves the loop's function."""
        return not isinstance(node, (tuple, list)) or not inside(node, ("show", "return", "guess")) and all(map(self.calm, node))

    def source(self):
        return HEAD + "\n" + "\n".join(self.blood) + "\n"

    def parted(self, tool, room):
        """What fast.py needs, or None when nothing was translated."""
        if not self.pieces:
            return None
        from hashlib import sha256
        from .fast import Parts
        source = self.source()
        return Parts(tool, room, sha256(f"{tool}\0{source}".encode()).hexdigest()[:32], source, self.pieces)
