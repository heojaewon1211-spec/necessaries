"""Turns checked Ground units into one Python module. Used for programs without `guess`; machine.py is the
reference for what the result must do. Every Python line remembers its Ground line, so errors point home."""
from . import builtin as B
from .check import OWN, Function, arrange, declared, function, infer, target
from .facts import Facts, Whole, apart, base, quiet, surely
from .runtime import FILE, RUNTIME, Pattern, explain, give_rule
from .syntax import Kind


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


def own_names(f):
    out = set(f.params)
    declared(f.body, out)
    return out


def item_kind(name):
    """The kind of everything in the list that a built-in gives back, when it is always the same."""
    return "number" if name == "range" else "text" if name in ("lines", "split", "files", "args") else None


def flat(body):
    """Every statement, the inner ones too."""
    for s in body:
        yield s
        if s[0] == "if":
            for _, b in s[2]:
                yield from flat(b)
            yield from flat(s[3])
        elif s[0] in ("for", "while"):
            yield from flat(s[4])


def goes_on(body):
    """Is there a `continue` for the loop with this body?"""
    return any(s[0] == "continue" or s[0] == "if" and (any(goes_on(b) for _, b in s[2]) or goes_on(s[3])) for s in body)


class Compiler:
    def __init__(self, main, examples=False, only=None):
        self.space, self.consts, self.rules = dict(RUNTIME), {}, []
        self.facts = None      # what is known about the variables of the body being built
        self.bold = False      # leave every access unguarded, see `hopeful`
        self.straight = False  # is this expression evaluated exactly once, before anything of its statement took effect?
        self.risky = {}        # Python line -> the unguarded list accesses on it, see runtime.lost
        self.pending = []
        self.space.update({"b_" + n: f for t in (B.PURE, B.EFFECT) for n, f in t.items()})
        self.code, self.lines, self.pad = [], [], 1
        self.units, self.tests, self.count = [], [], 0
        self.collect(main)
        self.main = main
        self.built = [f for u in self.units for f in u.own] if only is None else only
        self.whole = self.flow = None
        if only is None and not examples and len(self.built) < 150:  # an example or the interpreter may call a function with anything
            whole = Whole(self.units, {u: self.outside(u) for u in self.units})
            self.whole, self.given, self.flow = whole.facts, whole.given, whole.flow
        for f in self.built:
            self.function(f, f.unit)
        if only is not None:
            self.write_rules()
            return
        for u in self.units:
            self.top(u, examples)
        if examples:
            for u in self.units:
                for f in u.own:
                    for line, call, want, shown, given in f.examples:
                        self.tests.append((u, f, line, want is not None, shown is not None, given is not None))
                        self.example(u, line, call, want, shown, given)
        self.write_rules()

    def outside(self, u):
        return u.open if u is self.main else {s[2] for s in u.body if s[0] == "let"}

    def collect(self, unit):
        for lib in unit.libs:
            self.collect(lib)
        if unit not in self.units:
            self.units.append(unit)
            unit.id = len(self.units)
            used = set()
            for f in unit.own:
                names_in([f.examples, f.specs], used)
                inner = set()
                names_in(f.body, inner)
                used |= inner - own_names(f)  # its own `n` is not the one at the top level
            # Top-level names that functions or other files read must be global; the rest can be fast locals.
            unit.open = {s[2] for s in unit.body if s[0] == "let"} & used

    # -- output
    def emit(self, line, source):
        self.code.append("    " * self.pad + source)
        self.risky[len(self.code)] = self.pending
        self.pending = []
        self.lines.append((self.unit, line))

    def temp(self):
        self.count += 1
        return f"_t{self.count}"

    def const(self, value):
        self.count += 1
        if value.__class__ is Pattern:  # one for each pattern, so that they share what they found
            for name, known in self.consts.items():
                if known.__class__ is Pattern and known.source == value.source:
                    known.many = True
                    return name
        name = f"_c{self.count}"
        self.space[name] = self.consts[name] = value
        self.find_rules(value, set())
        return name

    def find_rules(self, spec, seen):
        if isinstance(spec, Kind) and id(spec) not in seen:
            seen.add(id(spec))
            self.rules += [(rule, spec.fields) for rule in spec.rules if all(rule is not r for r, _ in self.rules)]
            for part in (spec.item, *(spec.fields or {}).values()):
                self.find_rules(part, seen)

    def write_rules(self):
        """Every `where` becomes a function of the parts."""
        self.ruled = []
        for n, (rule, fields) in enumerate(self.rules):
            self.begin(self.units[0], None, rule[0], f"def rule{n}({', '.join(f'a{i}' for i in range(len(fields)))}):")
            for i, (name, f) in enumerate(fields.items()):
                for own in (name, name + OWN):
                    self.where[own], self.kinds[own] = f"a{i}", f.known()
            self.emit(rule[0], f"return {self.expr(rule[1])}")
            self.ruled.append((rule, f"rule{n}", tuple(fields)))

    # -- scopes: self.where maps a Ground name to its Python name, self.kinds to its kind if that never changes
    def begin(self, unit, fn, line, source):
        self.unit, self.fn, self.where, self.kinds, self.mixed_now = unit, fn, {}, {}, False
        self.facts, self.straight, self.pending = None, False, []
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
        again, facts = self.repeats(f), self.whole[f].finish() if self.whole else Facts(u, f.body, f)

        def build():
            args = ", ".join(f"v_{p}" + ("=_D" if d else "") for p, _, d in f.specs)
            self.begin(u, f, f.line, f"def f{u.id}_{f.name}({args}):")
            self.facts = facts
            for p, spec, default in f.specs:
                if default:
                    self.emit(f.line, f"if v_{p} is _D: v_{p} = {self.expr(default)}")
                self.where[p] = "v_" + p
                if spec and not (self.whole and not default and surely(self.given[f][p], spec)):  # every call gives the right kind
                    self.check(f.line, "v_" + p, spec, f"`{f.name}`: `{p}`")
                self.mixed.add(p)
                self.kinds[p] = spec.known() if spec else None
            self.block(f.body)
            if f.gives:
                self.emit(f.line, f"return _check(None, {self.const(f.gives)}, {f'the result of `{f.name}`'!r})")
            elif not f.body:
                self.emit(f.line, "pass")
        self.settle_kinds(build)
        if again:
            self.pad = 0
            self.emit(f.line, f"f{u.id}_{f.name} = _recall(f{u.id}_{f.name}, {len(f.params)})")

    def repeats(self, f):
        """Is this a pure function that calls itself at least twice and reads nothing that can change?"""
        def count(node):
            if not isinstance(node, (tuple, list)):
                return 0
            return (len(node) == 4 and node[0] == "call" and node[2] == ("name", node[2][1], f.name)) + sum(map(count, node))

        def alone(g, seen):
            if g.effect or g.unit.fns.get(g.name) is not g:
                return False
            seen.add(g.name)
            for n in names_in([g.body, g.specs], set()) - own_names(g):
                h = function(n, g.unit)
                if h is None or isinstance(h, Function) and n not in seen and not alone(h, seen):
                    return False
            return True
        return bool(f.params) and not any(d for _, _, d in f.specs) and count(f.body) > 1 and alone(f, set())

    def check(self, line, name, spec, what):
        test = {"text": f"{name}.__class__ is not str", "number": f"{name}.__class__ not in _NUM", "bool": f"{name}.__class__ is not bool",
                "map": f"{name}.__class__ is not dict", "list": f"{name}.__class__ is not list"}.get(spec.base)
        test = "True" if not spec.plain() or not test else test
        self.emit(line, f"if {test}: _check({name}, {self.const(spec)}, {what!r})")

    def top(self, u, only_constants):
        facts = self.whole[u].finish() if self.whole else Facts(u, [s for s in u.body if s[0] not in ("fn", "use")], None, self.outside(u))

        def build():
            self.begin(u, None, 1, f"def main{u.id}():")
            self.facts = None if only_constants else facts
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

    def example(self, u, line, call, want, shown, given):
        n = len(self.tests)
        self.mixed = set()
        for which, e in (("got", call), ("want", want), ("shown", shown), ("given", given)):
            if e is None:
                continue
            self.begin(u, None, line, f"def {which}{n}():")
            self.emit(line, f"return {self.expr(e)}")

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

    def once(self, top):
        """`if xs[j] > xs[j + 1]` and then `j + 1` again in its body: work it out once. `top` is the first line of the body."""
        head, body = self.code[top - 1], self.code[top:]
        found = B.re.search(r"\((v_\w+) [+-] \(\d+\)\)", head)
        if not found or B.re.search(r" if | else |lambda| for |'|\"", head.strip()[3:]) or B.re.search(r" and | or ", head[:found.start()]):
            return
        text, name = found[0], found[1]
        if any(B.re.search(rf"\b{name}\b( :?=[^=]|,.* in )|(for|lambda).*\b{name}\b", x) for x in body) or sum(x.count(text) for x in body) < 2:
            return
        t = self.temp()
        self.code[top - 1] = head.replace(text, f"({t} := {text[1:-1]})", 1).replace(text, t)
        self.code[top:] = [x if "'" in x or '"' in x else x.replace(text, t) for x in body]

    def chain(self, heads):
        """`if xs[i] == a`, `elif xs[i] < b`: nothing happens between these questions, so look it up once."""
        first = self.code[heads[0]] if len(heads) > 1 and None not in heads else ""
        found = B.re.search(r"\bv_\w+\[v_\w+\]", first)
        if not found or B.re.search(r" and | or | if | for |lambda|not ", first[:found.start()].strip()[3:]) or any(B.re.search(r"['\"][^'\"]*v_| for |lambda", self.code[h]) for h in heads) or not any(found[0] in self.code[h] for h in heads[1:]):
            return
        t = self.temp()
        self.code[heads[0]] = first.replace(found[0], f"({t} := {found[0]})", 1)
        self.code[heads[0]] = self.code[heads[0]][:found.end() + len(t) + 6] + self.code[heads[0]][found.end() + len(t) + 6:].replace(found[0], t)
        for h in heads[1:]:
            self.code[h] = self.code[h].replace(found[0], t)

    def ahead(self, top, most):
        """`a[i][k]` in a loop over `k`: look up `a[i]` before the loop. Only for one line that calls and changes nothing,
        and only the first access on it, so that whatever fails is still what fails first."""
        body = self.code[top:]
        if len(body) != 1 or B.re.search(r"\w\(|'|\"|\] = | for |lambda| if | and | or ", body[0]):
            return
        found, counter = B.re.search(r"\b(v_\w+)\[(v_\w+)\]", body[0]), B.re.match(r" *for (v_\w+) in", self.code[top - 1])[1]
        changed = B.re.match(r" *(\w+) = ", body[0])
        if not found or not changed or body[0].index("[") != found.start(2) - 1 or {counter, changed[1]} & {found[1], found[2]}:
            return
        t, before = self.temp(), self.code[top - 2]
        self.code[top - 2] = before.replace("pass", f"if {most} > 0: {counter} = 0; {t} = {found[0]}")
        self.risky[top - 1], self.lines[top - 2] = [(found[1], found[2])], self.lines[top]
        self.code[top] = body[0].replace(found[0], t)

    def bind(self, name, known):
        local = self.fn is not None or name not in self.shared
        self.where[name] = ("v_" + name) if local else f"g{self.unit.id}_{name}"
        self.learn(name, known)
        return self.where[name]

    def type(self, e):
        return self.facts.of(e) if self.facts else None

    def infer(self, e):
        return base(self.type(e)) or infer(e, self.kinds, self.unit)

    def is_int(self, e):
        return self.type(e) == "int"

    def still(self, e):
        """Does this only read? Then what an unguarded access saw can be looked at again after it failed."""
        if isinstance(e, tuple) and e:
            if e[0] == "lit":
                return True
            if e[0] == "call":
                name, _ = target(e, self.unit)
                f = name and function(name, self.unit)
                if not name or name == "push" or isinstance(f, Function) and (f.effect or not quiet(f)):
                    return False
        return not isinstance(e, (tuple, list)) or all(map(self.still, e))

    def parts(self, e):
        """What is worked out before anything of e happens: of a call of a function, what it is given."""
        if e.__class__ is tuple and e and e[0] == "call":
            name, args = target(e, self.unit)
            f = name and function(name, self.unit)
            if isinstance(f, Function) or name == "push" and f is B.PURE["push"]:
                return args
        return [e]

    def nearly(self, e):
        """The type of e when it is not `none`; with `none`, Python stops where Ground does."""
        t = self.type(e)
        return t if t is not None or not self.whole or not self.flow else self.flow.nearly(e)

    def simple(self, e):
        """An expression that can be evaluated twice: names, constants, whole-number arithmetic and unguarded accesses."""
        if e[0] == "name":
            return e[2] in self.where or self.facts is not None and e[2] in self.facts.types
        if e[0] == "lit":
            return True
        if e[0] == "call":
            name, args = target(e, self.unit)
            return name == "len" and not isinstance(function(name, self.unit), Function) and len(args) == 1 and args[0][0] == "name" and self.simple(args[0]) and (self.type(args[0]) == "text" or self.type(args[0]).__class__ is tuple)
        if e[0] == "bin":
            if e[2] in ("%", "//") and e[4][0] == "lit" and e[4][2]:
                return self.is_int(e[3]) and self.is_int(e[4]) and self.simple(e[3])
            return e[2] in ("+", "-", "*") and self.is_int(e[3]) and self.is_int(e[4]) and self.simple(e[3]) and self.simple(e[4])
        if e[0] == "field":
            t = self.type(e[2])
            return t.__class__ is tuple and t[0] == "rec" and any(k == e[3] for k, _ in t[1]) and self.simple(e[2])
        return e[0] == "index" and self.direct(e)

    def listed(self, e):
        t = self.type(e)
        return t.__class__ is tuple and t[0] == "list"

    def fixed(self, seq, name, body):
        """`for d in [[1, 0], [0, 1]]` where d is only looked into: Python keeps such a table ready instead of making it each time."""
        def row(e):
            return e[0] == "list" and e[2] and all(x[0] == "lit" or self.minus(x) for x in e[2])

        def inside(e):
            if isinstance(e, tuple) and len(e) == 3 and e[0] == "name":
                return e[2] != name
            if isinstance(e, tuple) and len(e) == 4 and e[0] == "index" and e[2][0] == "name":
                return inside(e[3])
            return not isinstance(e, (tuple, list)) or all(map(inside, e))
        if self.facts and self.fn and self.facts.calm and seq[2] and all(map(row, seq[2])) and self.listed(("name", 0, name)) and inside(body) and all(s[0] != "set" or s[2][0] == "name" or s[2][2] != ("name", s[2][1], name) for s in flat(body)):
            return "(" + "".join("(" + "".join(self.expr(x) + ", " for x in e[2]) + "), " for e in seq[2]) + ")"
        return None

    def counted(self, args):
        """`range(...)` where it is only gone through."""
        parts, tests = [], []
        for a in args:
            x = self.expr(a)
            if self.is_int(a):
                parts.append(x)
            else:
                t = self.temp()
                tests.append(f"({t} := {x}).__class__ is int")
                parts.append(t)
        if len(tests) > 1 or tests and not all(self.simple(a) for a in args if self.is_int(a)):
            return f"_range({', '.join(self.expr(a) for a in args)})"
        plain = f"range({', '.join(parts)})"
        return f"({plain} if {tests[0]} else _range({', '.join(parts)}))" if tests else plain

    def direct(self, e):
        """Can `list[i]` be left to Python, which only fails when i is outside? runtime.lost words that failure."""
        t = self.type(e[2])
        return (self.straight or self.bold) and (self.is_int(e[3]) if t == "text" or t.__class__ is tuple and t[0] == "list" else t.__class__ is tuple and self.type(e[3]) in ("int", "text")) and self.simple(e[2]) and self.simple(e[3])

    def hopeful(self, build):
        """`a and xs[i]`: whether `xs[i]` is looked at depends on a, so it needs a check, or a second look when it failed.
        This leaves the check out, and has the whole expression with all its checks worked out again after a failure."""
        if not self.straight:
            return build()
        before, self.pending = self.pending, []
        plain, simple, self.pending, self.straight = build(), self.pending, [], False
        if "if -len(" not in plain and " in " not in plain and "_index(" not in plain and " else _arith(" not in plain and "_zero(" not in plain:
            self.pending, self.straight = before + simple, True
            return plain
        careful, self.bold = build(), True
        fast, self.bold, self.straight, self.pending = build(), False, True, before + simple
        if B.re.search(r"\bfor\b|\blambda\b|:= .*if -len\(|_index", fast) or B.re.search(r"\bfor\b|\blambda\b", careful):
            return plain
        self.pending = before + [(None, careful)]
        return fast

    def stmt(self, s):
        k, line = s[0], s[1]
        self.straight = k in ("let", "set", "return", "require", "show", "for", "expr") and self.facts is not None and (k != "return" or len(s) == 3) and self.still(self.parts(s[3] if k in ("let", "set") else s[2]) + ([] if k in ("let", "return", "expr") else [s[2], s[3]] if k in ("show", "require", "for") else [s[2]]))
        if k == "let":
            value, known = self.hopeful(lambda: self.expr(s[3])), self.infer(s[3])
            self.emit(line, f"{self.bind(s[2], known)} = {value}")
        elif k == "set":
            e = s[2]
            into = self.type(e[2]) if e[0] == "index" and e[2][0] in ("index", "field") else None
            if into.__class__ is tuple and self.simple(e[2]) and self.direct(e):  # `grid[r][c] = x`
                t = self.temp()
                self.emit(line, f"{t} = {self.expr(e[2])}")
                i = self.expr(e[3])
                if "[" in i:  # the key can fail too, and does so before the value
                    k = self.temp()
                    self.emit(line, f"{k} = {i}")
                    i = k
                value = self.expr(s[3])
                if into[0] == "list":
                    self.pending.append((t, i))
                self.emit(line, f"{t}[{i}] = {value}")
                return
            value, late, self.pending = self.expr(s[3]), self.pending, []  # the place is looked up before the value
            if e[0] == "name":
                self.pending = late
                self.learn(e[2], self.infer(s[3]))
                self.emit(line, f"{self.python_name(e[2])} = {value}")
            else:
                into, key = self.type(e[2]), e[3] if e[0] == "index" else ("lit", line, e[3])
                if e[2][0] == "name" and into.__class__ is tuple and into[0] != "list" and self.type(key) in ("text", "int"):
                    a, i = self.expr(e[2]), self.expr(key)
                    self.pending += late
                    if key[0] == "lit" or key[0] == "name":
                        self.emit(line, f"{a}[{i}] = {value}")
                    else:
                        t = self.temp()
                        self.emit(line, f"{t} = {i}; {a}[{t}] = {value}")
                    return
                if e[2][0] == "name" and into.__class__ is tuple and self.simple(key) and self.still(s[3]):
                    a, i = self.expr(e[2]), self.expr(key)
                    if self.direct(("index", line, e[2], key)) and "[" not in i:
                        self.pending += [*late, (a, i)]
                        self.emit(line, f"{a}[{i}] = {value}")
                        return
                    self.pending = []
                if e[2][0] == "name" and self.simple(e[2]) and key[0] == "lit" and key[2].__class__ is str:
                    a = self.expr(e[2])
                    for test in (f"if {a}.__class__ is dict: {a}[{key[2]!r}] = {value}", f"else: _put({a}, {key[2]!r}, {value})"):
                        self.pending = list(late)
                        self.emit(line, test)
                    return
                t, i, v = self.temp(), self.temp(), self.temp()
                place = f"{t} = {self.expr(e[2])}; {i} = {self.expr(e[3]) if e[0] == 'index' else repr(e[3])}"
                self.pending += late
                self.emit(line, f"{place}; {v} = {value}")
                if into.__class__ is tuple and into[0] == "list" and self.is_int(key):
                    self.emit(line, f"if -len({t}) <= {i} < len({t}): {t}[{i}] = {v}")
                else:
                    self.emit(line, f"if {t}.__class__ is dict and {i}.__class__ is str: {t}[{i}] = {v}")
                self.emit(line, f"else: _put({t}, {i}, {v})")
        elif k == "if":
            heads = []
            for i, (cond, body) in enumerate(s[2]):
                self.straight = self.facts is not None and self.still(cond)
                self.emit(line if i == 0 else cond[1], f"{'elif' if i else 'if'} {self.hopeful(lambda: self.cond(cond, 'an `if` condition'))}:")
                top = len(self.code)
                heads += [top - 1] if self.still(cond) else [None]
                self.nest(body, line)
                if i == 0:
                    self.once(top)
            self.chain(heads)
            if s[3]:
                self.emit(line, "else:")
                self.nest(s[3], line)
        elif k == "for":
            names, seq = s[2], s[3]
            fname, args = target(seq, self.unit) if seq[0] == "call" else (None, None)
            if len(names) == 1 and fname == "range":
                source, known = self.counted(args), "number"
            elif len(names) == 1 and seq[0] == "list":
                source, known = self.fixed(seq, names[0], s[4]) or self.expr(seq), None
            elif len(names) == 1 and seq[0] == "call" and self.listed(seq) and fname in ("lines", "split", "keys", "values", "sort", "filter", "map", "unique", "reverse", "match_all"):
                source, known = self.expr(seq), None  # nobody else holds this list
            else:
                source, known = f"{'_one' if len(names) == 1 else '_two'}({self.expr(seq)})", item_kind(fname) if len(names) == 1 else None
            again = B.re.match(r"range\((v_\w+)\)$", source)
            if again:
                self.emit(line, "pass")
            self.emit(line, f"for {', '.join(self.bind(n, known) for n in names)} in {source}:")
            top = len(self.code)
            self.nest(s[4], line)
            if again:
                self.ahead(top, again[1])
        elif k == "while" and self.facts and self.type(s[2]) == "bool" and not goes_on(s[4]) and self.facts.ends_in_time(s[2], s[3], s[4]):
            self.straight = self.still(s[2])
            self.emit(line, f"while {self.hopeful(lambda: self.cond(s[2], 'a `while` condition'))}:")
            self.nest(s[4], line)
        elif k == "while":
            most = self.temp()
            self.emit(line, f"{most} = {self.expr(s[3])}")
            c, what, loop = s[2], "a `while` condition", f"_times(None, {most})" if self.is_int(s[3]) else f"_rounds({most})"
            if s[3][0] == "lit" and s[3][2].__class__ is int and 0 < s[3][2] < 200:
                loop = f"(None,) * {s[3][2]}"  # a constant for Python

            def leave():
                """Whether to go on is asked again each time."""
                self.straight = self.facts is not None and self.still(c)
                if c[0] == "bin" and c[2] in ("==", "!="):
                    self.emit(line, f"if {self.hopeful(lambda: self.expr((*c[:2], '!=' if c[2] == '==' else '==', *c[3:])))}: break")
                else:
                    self.emit(line, f"if not {self.hopeful(lambda: self.cond(c, what))}: break")
            if goes_on(s[4]):  # `continue` must not pass by the question
                self.emit(line, f"for {self.temp()} in {loop}:")
                self.pad += 1
                leave()
                self.pad -= 1
                self.nest(s[4], line)
                self.emit(line, "else:")
                self.pad += 1
                self.straight = False
                self.emit(line, f"if {self.cond(c, what)}: raise _too_long({most})")
                self.pad -= 1
                return
            if not self.is_int(s[3]):
                loop = self.temp()
                self.emit(line, f"{loop} = _rounds({most})")
            self.straight = self.facts is not None and self.still(c)
            self.emit(line, f"if {self.hopeful(lambda: self.cond(c, what))}:")
            self.pad += 1
            self.emit(line, f"for {self.temp()} in {loop}:")
            self.nest(s[4], line)
            self.pad += 1
            leave()
            self.pad -= 1
            self.emit(line, f"else: raise _too_long({most})")
            self.pad -= 1
        elif k == "return":
            value = self.hopeful(lambda: self.expr(s[2]))
            if len(s) > 3:
                self.emit(line, f"v_result = {value}")
                saved = self.where, self.kinds
                self.where, self.kinds = {**saved[0], "result": "v_result"}, {**saved[1], "result": self.infer(s[2])}
                for at, promise in s[3]:
                    self.emit(at, f"_promise({self.cond(promise, 'an `ensures` promise')}, v_result, {at})")
                self.where, self.kinds = saved
                value = "v_result"
            if self.fn.gives and not (self.facts and surely(self.type(s[2]), self.fn.gives)):
                value = f"_check({value}, {self.const(self.fn.gives)}, {f'the result of `{self.fn.name}`'!r})"
            self.emit(line, f"return {value}")
        elif k in ("break", "continue"):
            self.emit(line, k)
        elif k == "show":
            self.emit(line, f"_show({self.expr(s[2])}, {self.expr(s[3]) if s[3] else 200})")
        elif k == "require":
            self.emit(line, f"if not {self.cond(s[2], 'a `require` condition')}: _failed({self.expr(s[3])})")
        else:
            e = s[2]
            if e[0] == "call" and target(e, self.unit)[0] == "push" and function("push", self.unit) is B.PURE["push"]:
                args = target(e, self.unit)[1]
                into = self.type(args[0])
                if into.__class__ is tuple and into[0] == "list":
                    self.emit(line, f"{self.expr(args[0])}.append({self.expr(args[1])})")
                    return
            self.emit(line, self.expr(e))

    # -- expressions
    def cond(self, e, what):
        if self.infer(e) == "bool":
            return self.expr(e)
        t = self.temp()
        return f"(({t} := {self.expr(e)}) is True or {t} is not False and _bool({t}, {what!r}))"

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
        form = "".join(p.replace("%", "%%") if isinstance(p, str) else "%s" for p in e[2])
        parts = [self.expr(p) if self.infer(p) in ("text", "number") else f"_text({self.expr(p)})" for p in e[2] if not isinstance(p, str)]
        return f"({form!r} % ({', '.join(parts)}{',' if parts else ''}))"  # Python turns this into its fastest form

    def e_list(self, e):
        return "[" + ", ".join(self.expr(x) for x in e[2]) + "]"

    def e_map(self, e):
        return "{" + ", ".join(f"{self.expr(a)}: {self.expr(b)}" for a, b in e[2]) + "}"

    def between(self, a, b):
        """`x >= 1 and x <= 9` as Python's `1 <= x <= 9`, which looks at x once."""
        if a[0] == b[0] == "bin" and (a[2] in (">=", ">") and b[2] in ("<=", "<") or a[2] in ("<=", "<") and b[2] in (">=", ">")) and a[3] == b[3] and a[3][0] != "lit" and a[4][0] == b[4][0] == "lit":
            kind = self.infer(a[3])
            if kind in ("number", "text") and self.type(a[3]) is not None and kind == self.infer(a[4]) == self.infer(b[4]) and self.still(a[3]):
                return f"({self.expr(a[4])} {({'>=': '<=', '>': '<', '<=': '>=', '<': '>'})[a[2]]} {self.expr(a[3])} {b[2]} {self.expr(b[4])})"
        return None

    def e_logic(self, e):
        if e[2] == "and":
            left = e[3]
            if left[0] == "logic" and left[2] == "and":
                both = self.aside(lambda: self.between(left[4], e[4]))
                if both:
                    return f"({self.cond(left[3], 'the left side of `and`')} and {both})"
            both = self.between(left, e[4])
            if both:
                return both
        return f"({self.cond(e[3], f'the left side of `{e[2]}`')} {e[2]} {self.aside(lambda: self.cond(e[4], f'the right side of `{e[2]}`'))})"

    def e_not(self, e):
        return f"(not {self.cond(e[2], 'the value after `not`')})"

    def e_ifx(self, e):
        cond = self.cond(e[2], "an `if` condition")
        return self.aside(lambda: f"({self.expr(e[3])} if {cond} else {self.expr(e[4])})")

    def e_try(self, e):
        return self.guarded(lambda: f"_attempt(lambda: {self.expr(e[2])})")

    def e_as(self, e):
        if e[2][0] == "call" and e[3].base == "list" and e[3].item and e[3].item.fields and not e[3].optional:
            name, args = target(e[2], self.unit)
            if name in ("read_json", "json_parse") and function(name, self.unit) in (B.PURE.get(name), B.EFFECT.get(name)):
                return f"_json({name!r}, {self.const(e[3])}, {self.expr(args[0])})"
            if name in ("read_csv", "csv_parse") and function(name, self.unit) in (B.PURE.get(name), B.EFFECT.get(name)):
                return f"_table({name!r}, {self.const(e[3])}, {', '.join(self.expr(a) for a in arrange(function(name, self.unit), args))})"
        return f"_as({self.expr(e[2])}, {self.const(e[3])})"

    def e_check(self, e):
        return f"_check({self.expr(e[2])}, {self.const(e[3])}, {f'`{e[4]}`'!r})"

    def e_settle(self, e):
        return f"_settle({self.expr(e[2])}, {self.expr(e[3])})"

    def e_fallback(self, e):
        return self.guarded(lambda: self.fallback(e))

    def fallback(self, e):
        left, right = e[2], self.expr(e[3])
        said = self.said(left)
        if said:
            t, (search, n, after) = self.temp(), said
            got = f"({t}[{n}] or '')" if n else f"{t}[0]"  # a group that took no part is ""
            return f"({got}{after} if ({t} := {search}) is not None else {right})"
        if left[0] in ("index", "field"):
            t = self.type(left[2])
            key = left[3] if left[0] == "index" else ("lit", left[1], left[3])
            if t.__class__ is tuple and t[0] != "list" and self.simple(left[2]) and self.simple(key) and self.type(key) in ("text", "int"):
                a, k = self.expr(left[2]), self.expr(key)
                return f"({a}[{k}] if {k} in {a} else {right})"
            if t.__class__ is tuple and t[0] != "list" and self.simple(left[2]) and key[0] == "index" and self.type(key) in ("text", "int") and self.listed(key[2]) and self.simple(key[2]) and self.simple(key[3]):
                a, xs, i, k = self.expr(left[2]), self.expr(key[2]), self.expr(key[3]), self.temp()
                return f"({a}[{k}] if -len({xs}) <= {i} < len({xs}) and ({k} := {xs}[{i}]) in {a} else {right})"
            if self.simple(left[2]) and self.simple(key) and len(right) < 80:
                a, k = self.expr(left[2]), self.expr(key)
                known = "" if key[0] == "lit" and key[2].__class__ is str else f" and {k}.__class__ is str"
                return f"(({a}[{k}] if {k} in {a} else {right}) if {a}.__class__ is dict{known} else _fallback(lambda: {self.expr(left)}, lambda: {right}))"
        path, e = [], left
        while e[0] == "field" or e[0] == "index" and e[3][0] == "lit" and e[3][2].__class__ is str:
            path.append(repr(e[3] if e[0] == "field" else e[3][2]))
            e = e[2]
        if len(path) > 1 and self.simple(e):  # m.a.b ?? default
            at = self.expr(e)
            for k in path[:0:-1]:
                t = self.temp()
                at = f"({t}[{k}] if ({t} := {at}).__class__ is dict and {k} in {t} else _gone({t}, {k}))"
            t, k = self.temp(), path[0]
            return f"({t}[{k}] if ({t} := {at}).__class__ is dict and {k} in {t} else {right} if {t}.__class__ is dict or {t} is _GONE else _index({t}, {k}))"
        # m.key ?? default, the common case, needs no exception
        if left[0] in ("index", "field") and left[2][0] == "name" and (left[0] == "field" or left[3][0] == "lit"):
            t, key = self.temp(), repr(left[3]) if left[0] == "field" else self.expr(left[3])
            if left[0] == "field" or isinstance(left[3][2], str):
                return f"({t}[{key}] if ({t} := {self.expr(left[2])}).__class__ is dict and {key} in {t} else {right} if {t}.__class__ is dict else _index({t}, {key}))"
        return f"_fallback(lambda: {self.expr(left)}, lambda: {right})"

    def said(self, e):
        """`match(line, 're').text` or `.groups[0]`, also trimmed, in a variable: no exception is needed when it is not there."""
        after = ""
        while e[0] == "call" and self.builtin(e) in ("trim", "lower", "upper") and len(target(e, self.unit)[1]) == 1:
            after = {"trim": ".strip()", "lower": ".lower()", "upper": ".upper()"}[self.builtin(e)] + after
            e = target(e, self.unit)[1][0]
        n = 0
        if e[0] == "index" and e[3][0] == "lit" and e[3][2].__class__ is int and e[3][2] >= 0 and e[2][0] == "field" and e[2][3] == "groups":
            n, e = e[3][2] + 1, e[2][2]
        elif e[0] == "field" and e[3] == "text":
            e = e[2]
        else:
            return None
        if e[0] != "call" or self.builtin(e) != "match":
            return None
        args = target(e, self.unit)[1]
        if len(args) != 2 or args[1][0] != "lit" or args[1][2].__class__ is not str or args[0][0] != "name" or self.infer(args[0]) != "text" or n > B.rx(args[1][2]).groups:
            return None
        return f"{self.const(Pattern(args[1][2]))}.search({self.expr(args[0])})", n, after

    def builtin(self, e):
        """The name of the built-in that is called here."""
        name = target(e, self.unit)[0]
        return name if name and name in B.PURE and not isinstance(function(name, self.unit), Function) else None

    def minus(self, e):
        """`-1` is read as `0 - 1`."""
        return e[0] == "bin" and e[2] == "-" and e[3][0] == e[4][0] == "lit" and e[3][2] == 0 and e[4][2].__class__ is int

    def e_bin(self, e):
        if self.minus(e):
            return f"(-{e[4][2]})"
        op, left, right = e[2:]
        ka, kb = self.infer(left), self.infer(right)
        a, b = self.expr(left), self.expr(right)
        small = right[0] == "lit" and right[2].__class__ is int
        if op == "matches":
            if right[0] == "lit" and ka == "text":
                return f"({self.const(Pattern(right[2]))}.search({a}) is not None)"
            if right[0] == "lit":
                rx, t = self.const(Pattern(right[2])), self.temp()
                return f"({rx}.search({t}) is not None if ({t} := {a}).__class__ is str else _match({t}, {b}))"
            return f"_match({a}, {b})"
        if op == "in" and (self.listed(right) or kb == "map" and ka in ("text", "number", "bool")):
            return f"({a} in {b})"
        if op == "in":
            if kb == "text" and ka == "text":
                return f"({a} in {b})"
            if self.simple(left) and self.simple(right):
                return f"({a} in {b} if {a}.__class__ is {b}.__class__ is str else _in({a}, {b}))"
            t, v = self.temp(), self.temp()
            return f"({t} in {v} if (({t} := {a}).__class__ is str) & (({v} := {b}).__class__ is str) else _in({t}, {v}))"
        if small and right[2] == 0 and op == "==" and self.is_int(left):
            return f"(not {a})"
        if small and op in ("//", "%") and right[2] > 1 and right[2] & (right[2] - 1) == 0 and self.is_int(left):
            return f"({a} & {right[2] - 1})" if op == "%" else f"({a} >> {right[2].bit_length() - 1})"
        if op in ("==", "!="):
            if ka == kb and ka or "none" in (ka, kb):
                return f"({a} {op} {b})"
            if right[0] == "lit" and right[2].__class__ is str:
                t = self.temp()
                return f"({t} {op} {b} if ({t} := {a}).__class__ is str else {'' if op == '==' else 'not '}_eq({t}, {b}))"
            t, v = self.temp(), self.temp()
            slow = f"_eq({t}, {v})" if op == "==" else f"(not _eq({t}, {v}))"
            return f"({t} {op} {v} if ({t} := {a}).__class__ is ({v} := {b}).__class__ else {slow})"
        if ka == kb == "number" and (op not in ("/", "//", "%") or (right[0] == "lit" and right[2] != 0)):
            return f"({a} {op} {b})"
        if ka == kb and (op == "+" and ka in ("text", "list") or op in ("<", "<=", ">", ">=") and ka == "text"):
            return f"({a} {op} {b})"
        if ka == kb == "number" and self.bold:
            return f"({a} {op} {b})"
        if ka == kb == "number" and self.simple(right):
            return f"({a} {op} {b} if {b} else _arith({op!r}, {a}, {b}))" if self.simple(left) else f"({a} {op} ({b} or _zero({op!r})))"
        order = op in ("<", "<=", ">", ">=")
        slow, t = "_less" if order else "_arith", self.temp()
        if small and (op not in ("/", "//", "%") or right[2] != 0):
            return f"({t} {op} {b} if ({t} := {a}).__class__ in _NUM else {slow}({op!r}, {t}, {b}))"
        if op in ("/", "//", "%"):
            return f"{ {'/': '_div', '//': '_floor', '%': '_rest'}[op]}({a}, {b})"
        v, fine = self.temp(), "_ORDER" if order else "_ADD" if op == "+" else "_NUM"
        return f"({t} {op} {v} if ({t} := {a}).__class__ is ({v} := {b}).__class__ and {t}.__class__ in {fine} else {slow}({op!r}, {t}, {v}))"

    def e_field(self, e):
        known = self.type(e[2]) or (self.straight or self.bold) and self.simple(e[2]) and self.nearly(e[2])
        if known.__class__ is tuple and known[0] == "rec" and any(k == e[3] for k, _ in known[1]):
            if self.type(e[2]) is None:
                self.pending.append((self.expr(e[2]), repr(e[3])))
            if e[3] == "groups" and e[2][0] == "call" and target(e[2], self.unit)[0] == "match":
                a = self.method("match", target(e[2], self.unit)[1])
                if a and a.startswith("_found("):
                    return f"_groups({a[7:]}"
            return f"{self.expr(e[2])}[{e[3]!r}]"
        if self.straight and e[2][0] == "name" and self.simple(e[2]):
            a = self.expr(e[2])
            self.pending.append((a, repr(e[3])))
            return f"{a}[{e[3]!r}]"
        t = self.temp()
        return f"({t}[{e[3]!r}] if ({t} := {self.expr(e[2])}).__class__ is dict and {e[3]!r} in {t} else _index({t}, {e[3]!r}))"

    def e_index(self, e):
        known = self.type(e[2])
        row = "list" if known == "text" else known[0] if known.__class__ is tuple else None  # a text is indexed like a list
        if self.direct(e):
            a, i = self.expr(e[2]), self.expr(e[3])
            self.pending.append((a, i))
            return f"{a}[{i}]"
        if row and self.simple(e[2]) and self.simple(e[3]) and self.type(e[3]) in ("int", "text"):
            a, i = self.expr(e[2]), self.expr(e[3])
            if row == "list" and self.is_int(e[3]):
                return f"({a}[{i}] if -len({a}) <= {i} < len({a}) else _index({a}, {i}))"
            if row != "list":
                return f"({a}[{i}] if {i} in {a} else _index({a}, {i}))"
        t, a = self.temp(), self.expr(e[2])
        if row == "list" and self.is_int(e[3]) and self.simple(e[3]):
            i = self.expr(e[3])
            return f"({t}[{i}] if -len({t} := {a}) <= {i} < len({t}) else _index({t}, {i}))"
        if e[3][0] == "lit" and e[3][2].__class__ is int:
            n = e[3][2]
            return f"({t}[{n}] if ({t} := {a}).__class__ is list and len({t}) > {n} else _index({t}, {n}))"
        i, b = self.temp(), self.expr(e[3])
        if self.infer(e[3]) == "number" or self.infer(e[2]) == "list" and self.infer(e[3]) is None:
            return f"({t}[{i}] if (({t} := {a}).__class__ is list) & (({i} := {b}).__class__ is int) and 0 <= {i} < len({t}) else _index({t}, {i}))"
        return f"({t}[{i}] if (({t} := {a}).__class__ is dict) & (({i} := {b}).__class__ is str) and {i} in {t} else _index({t}, {i}))"

    def aside(self, build):
        """Build a part that may run never, later or more than once."""
        saved, self.straight = self.straight, False
        out = build()
        self.straight = saved
        return out

    def guarded(self, build):
        """The same for a part whose failure is caught, or which is a function of its own."""
        saved, self.bold = self.bold, False
        out = self.aside(build)
        self.bold = saved
        return out

    def with_params(self, params, build, known=None):
        """Build something in which the lambda's parameters are visible, then forget them again."""
        saved, types = (dict(self.where), dict(self.kinds)), self.facts and self.facts.types
        for p in params:
            self.where[p], self.kinds[p] = "v_" + p, base(known)
        if types is not None:
            self.facts.types = {**types, **dict.fromkeys(params, known)}
        out = self.guarded(build)
        self.where, self.kinds = saved
        if types is not None:
            self.facts.types = types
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

    def method(self, name, args):
        """Built-ins that are one step in Python once the kinds are known."""
        types = [self.type(a) for a in args]
        first, item = types[0] if types else None, None
        if first.__class__ is tuple and first[0] == "list":
            item = first[1]
        if first == "text" and name == "text" and len(args) == 1:
            return self.expr(args[0])
        if first == "text" and set(types) == {"text"}:
            word = {"lines": "splitlines", "trim": "strip", "lower": "lower", "upper": "upper", "replace": "replace", "starts": "startswith", "ends": "endswith", "find": "find",
                    "split": "split" if len(args) == 1 or args[1][0] == "lit" and args[1][2] else None}.get(name)
            if word:
                return f"{self.expr(args[0])}.{word}({', '.join(map(self.expr, args[1:]))})"
        if name == "slice" and first is not None and base(first) in ("text", "list") and all(map(self.is_int, args[1:])):
            return f"{self.expr(args[0])}[{self.expr(args[1])}:{self.expr(args[2]) if len(args) > 2 else ''}]"
        if name in ("max", "min") and len(args) > 2 and set(types) <= {"int", "number"}:
            return f"{name}({', '.join(map(self.expr, args))})"
        if name in ("max", "min") and len(args) == 2 and set(types) <= {"int", "number"}:
            a, b, sign = self.expr(args[0]), self.expr(args[1]), "<" if name == "max" else ">"
            if not all(map(self.simple, args)):
                t, v = self.temp(), self.temp()
                return f"({v} if ({t} := {a}) {sign} ({v} := {b}) else {t})"
            return f"({b} if {a} {sign} {b} else {a})"
        if name == "split" and len(args) == 2 and first == "text" and args[1][0] == "lit" and args[1][2] == "":
            return f"list({self.expr(args[0])})"
        if name in ("max", "min") and len(args) == 1 and item in ("int", "number", "text"):
            t = self.temp()
            return f"({name}({t}) if ({t} := {self.expr(args[0])}) else b_{name}({t}))"
        if name == "number" and first in ("int", "number"):
            return self.expr(args[0])
        if name == "number" and first == "text" and len(args) == 1:
            t = self.temp()
            return f"(int({t}) if ({t} := {self.expr(args[0])}).isdecimal() and len({t}) < 99 else b_number({t}))"
        if name == "join" and item == "text" and args[1][0] == "lit" and types[1] == "text":
            return f"{args[1][2]!r}.join({self.expr(args[0])})"
        if name == "sum" and len(args) == 1 and item in ("int", "number") or name == "len" and (first == "text" or first.__class__ is tuple):
            return f"{name}({self.expr(args[0])})"
        if name == "match_replace" and args[1][0] == args[2][0] == "lit" and types == ["text"] * 3 and "\\" not in args[2][2]:
            return f"{self.const(Pattern(args[1][2]))}.sub({args[2][2]!r}, {self.expr(args[0])})"
        if name == "match" and args[1][0] == "lit" and types == ["text", "text"]:
            return f"_found({self.const(Pattern(args[1][2]))}, {self.expr(args[0])})"
        return None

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
        short = self.method(name, args)
        if short:
            return short
        if args and self.type(args[0]) is None:
            # Probably text, but nobody promised it: look, take the short way, and leave the rest to the built-in.
            word = {"trim": "strip()", "lower": "lower()", "upper": "upper()", "lines": "splitlines()"}.get(name) if len(args) == 1 else None
            if name in ("starts", "ends") and args[1][0] == "lit" and args[1][2].__class__ is str:
                word = f"{name}with({args[1][2]!r})"
            if name == "text" and len(args) == 1:
                t = self.temp()
                return f"({t} if ({t} := {self.expr(args[0])}).__class__ is str else b_text({t}))"
            if word:
                t = self.temp()
                return f"({t}.{word} if ({t} := {self.expr(args[0])}).__class__ is str else b_{name}({', '.join([t, *map(self.expr, args[1:])])}))"
            if name == "match_replace" and args[1][0] == args[2][0] == "lit" and args[1][2].__class__ is args[2][2].__class__ is str and "\\" not in args[2][2]:
                t = self.temp()
                return f"({self.const(Pattern(args[1][2]))}.sub({args[2][2]!r}, {t}) if ({t} := {self.expr(args[0])}).__class__ is str else b_{name}({t}, {args[1][2]!r}, {args[2][2]!r}))"
        if name == "len":
            t = self.temp()
            return f"(len({t}) if ({t} := {self.expr(args[0])}).__class__ in _SIZED else b_len({t}))"
        if name in ("map", "filter", "any", "all", "sum", "count", "count_by", "group_by", "sort", "max_by", "min_by") and len(args) == 2 and args[1][0] == "lambda" and len(args[1][2]) == 1 and (name in ("map", "filter", "any", "all", "sum", "count") or not self.has_effect(args[1])):
            t, p, body = self.temp(), args[1][2][0], args[1][3]
            listed, before, numeric = self.listed(args[0]), self.type(args[0]), False
            seq = target(args[0], self.unit) if args[0][0] == "call" else (None, None)
            if name in ("map", "filter", "any", "all", "sum", "count", "count_by") and listed and seq[0] == "range":
                source = self.counted(seq[1])
            else:
                source = self.expr(args[0])
            if name == "map" and listed and body[0] == "lit":
                return f"([{self.expr(body)}] * len({source}))"

            def build():
                nonlocal numeric
                numeric = self.infer(body) == "number"
                inner = self.expr(body)
                if name in ("filter", "any", "all", "count") and self.infer(body) != "bool":
                    inner = f"_truth({inner}, {name!r})"
                return inner
            inner = self.with_params([p], build, before[1] if listed else item_kind(target(args[0], self.unit)[0]) if args[0][0] == "call" else None)
            if name == "map" and listed and inner == f"v_{p}" and source[0] == "[" and source.endswith("]") and args[0][0] == "call":
                return source  # `[x for x in xs if c]` is a filter already
            keys = f"[{inner} for v_{p} in {t}]"
            if name not in ("any", "all", "sort") and not self.has_effect(body) and apart(self.unit, e[1], p, body):
                keys = f"_many(lambda _some: [{inner} for v_{p} in _some], {t})"
                shared = {"map": keys, "filter": f"_sift({t}, {keys})", "count_by": f"_count({keys})"}.get(name)
            loop = {"sum": f"{'sum' if numeric else '_sum'}({keys})", "count": f"sum({keys})", "group_by": f"_group({t}, {keys})", "sort": f"_sort({t}, lambda v_{p}: {inner})", "max_by": f"_ranked('max_by', max, {t}, {keys})", "min_by": f"_ranked('min_by', min, {t}, {keys})", "count_by": f"_count([{inner} for v_{p} in {t}])", "map": f"[{inner} for v_{p} in {t}]", "filter": f"[v_{p} for v_{p} in {t} if {inner}]"}.get(name, f"{name}({inner} for v_{p} in {t})")
            if keys[0] == "_":
                loop = shared or loop
            if listed:
                once = loop.replace(f" in {t}", f" in {source}") if keys[0] == "[" and name in ("map", "filter", "any", "all", "sum", "count", "count_by") and ":=" not in source else None  # Python forbids `:=` there
                return once or f"({loop} if ({t} := {source}) is not None else None)"
            return f"({loop} if ({t} := {source}).__class__ is list else _not_list({name!r}, {t}))"
        return f"b_{name}({', '.join(self.expr(a) for a in args)})"

    # -- running
    def load(self):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # Python's advice on `none.n` is not about the program's own lines
            self.binary = compile("\n".join(self.code), FILE, "exec")
        self.risky = {n: found for n, found in self.risky.items() if found}
        self.space["_risky"] = self.risky
        exec(self.binary, self.space)
        for rule, name, fields in self.ruled:
            give_rule(rule, self.space[name], fields)
        for f in self.built:
            self.space[f"f{f.unit.id}_{f.name}"].arity = f.arity

    def run(self):
        for u in self.units:
            self.space[f"main{u.id}"]()

    def explain(self, exc):
        return explain(exc, self.lines)
