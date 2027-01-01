"""Loading files, and finding every static problem before anything runs."""
import os

from . import builtin as B
from .runtime import TRUTH
from .syntax import FOREIGN, Problem, parse


def near(name, options):
    import difflib
    if name in FOREIGN:
        return f"Ground has no `{name}`; write `{FOREIGN[name]}`"
    m = difflib.get_close_matches(name, [str(o) for o in options], 1, 0.6)
    return f"did you mean `{m[0]}`?" if m else None


class Unit:
    """One source file and the functions it can see."""

    def __init__(self, path, loading=(), src=None):
        self.path = path
        try:
            if src is None:
                with open(path, encoding="utf-8") as f:
                    src = f.read()
        except OSError as e:
            raise Problem("file", f"cannot read {path}: {e.strerror}") from None
        except UnicodeDecodeError:
            raise Problem("file", f"{path} is not UTF-8 text") from None
        self.src = src
        self.lines = self.src.splitlines()
        try:
            body, parsed = parse(self.src)
            self.shapes = parsed.shapes
            self.body = separate(body)
        except Problem as p:
            p.file = p.file or self
            raise
        self.fns, self.own, self.libs = {}, [], []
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
                self.libs.append(lib)
                for n, shape in lib.shapes.items():
                    self.shapes.setdefault(n, shape)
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
        self.settle_kinds(parsed)
        Checker(self).run()

    def settle_kinds(self, parsed):
        """Fill in what kinds need the whole file for: names, `where` and `by`."""
        self.name_shapes(parsed.named)
        for shape in parsed.ruled:
            for rule in shape.rules:
                self.set_rule(shape, rule)
        for kind, line in parsed.keyed:
            if not kind.item.fields or kind.key not in kind.item.fields:
                self.note(line, "undefined", f"`by {kind.key}`: the items have no part `{kind.key}`", near(kind.key, kind.item.fields or ()) or "write `[Row by name]`, where `shape Row = {name: text}`")

    def set_rule(self, shape, rule):
        """Check a `where` and make it a function. It sees the parts of the map and the pure built-ins, nothing else."""
        line, cond, _, _ = rule
        cond = rule[1] = apart(cond, set(shape.fields) & (set(B.PURE) | set(B.EFFECT)))
        look = Checker(self, {k + OWN if k in B.PURE or k in B.EFFECT else k: f for k, f in shape.fields.items()})
        look.condition(cond, "a `where`")
        from .machine import Machine
        run = Machine().expr(cond, self)
        rule[2] = lambda v: run({**v, **{k + OWN: x for k, x in v.items() if k in B.PURE or k in B.EFFECT}})
        said, depth = self.lines[line - 1].split("where", 1)[-1].split("#")[0].strip(), 0
        for i, c in enumerate(said):
            depth += (c in "([{") - (c in ")]}")
            if depth < 0 or c == "," and not depth:
                said = said[:i]
                break
        rule[3] = said.split(" by ")[0].split(" ?? ")[0].strip()

    def name_shapes(self, named):
        for spec, line in named:
            name, chain = spec.name, []
            shape = self.shapes.get(name)
            while shape is not None and shape.base == "any" and shape.name and shape not in chain:  # shape A = B
                chain.append(shape)
                shape = self.shapes.get(shape.name)
            if shape is None or shape in chain:
                self.note(line, "undefined", f"there is no shape `{name}`" if shape is None else f"the shape `{name}` only refers to itself", near(name, self.shapes) or f"define it at the top: `shape {name} = {{name: text, age: int 0..}}`")
            else:
                spec.become(shape)

    def note(self, line, code, message, fix=None):
        self.problems.append(Problem(code, message.replace(OWN, ""), line, fix and fix.replace(OWN, ""), self))


UNITS = {}


def problems():
    return [p for u in UNITS.values() for p in u.problems]


def load(path, loading=()):
    path = os.path.abspath(path)
    if path not in UNITS:
        UNITS[path] = Unit(path, loading)
    return UNITS[path]


class Function:
    def __init__(self, node, unit):
        _, self.line, self.name, self.specs, self.effect, self.examples, self.body, self.gives = node
        self.params = [p[0] for p in self.specs]
        self.unit, self.code = unit, None
        self.native, self.calls = None, 0  # see hot.py
        self.scan = self.own = None  # see facts.py
        self.arity = (sum(p[2] is None for p in self.specs), len(self.specs))


def function(name, unit):
    return unit.fns.get(name) or B.PURE.get(name) or B.EFFECT.get(name)


def target(e, unit):
    """(function name or None, arguments) of a call. `x.f(a)` means `f(x, a)` whenever f is a function."""
    callee, args = e[2], e[3]
    if callee[0] == "field" and function(callee[3], unit):
        return callee[3], [callee[2]] + args
    if callee[0] == "name" and function(callee[2], unit):
        return callee[2], args
    return None, args


def arrange(f, args):
    """Put arguments in the order of the parameters; None marks one left to its default.
    Raises ValueError with (message, fix) when they do not fit."""
    if not isinstance(f, Function):
        for a in args:
            if a[0] == "named":
                raise ValueError(f"`{f.bname}` is built in and takes no named arguments", "pass the values in order")
        lo, hi = f.arity
        if not lo <= len(args) <= hi:
            raise ValueError(f"`{f.bname}` takes {lo if lo == hi else f'{lo} to {hi}'} argument(s), got {len(args)}", None)
        return args
    out, plain = [None] * len(f.params), [p.rstrip(OWN) for p in f.params]
    for i, a in enumerate(args):
        if a[0] == "named":
            if a[2] not in plain:
                raise ValueError(f"`{f.name}` has no parameter `{a[2]}`", near(a[2], plain) or f"its parameters are: {', '.join(plain)}")
            i, a = plain.index(a[2]), a[3]
            if out[i] is not None:
                raise ValueError(f"`{f.params[i]}` is given twice", None)
        elif i >= len(out):
            raise ValueError(f"`{f.name}` takes {len(out)} argument(s), got {len(args)}", None)
        elif i and args[i - 1][0] == "named":
            raise ValueError("a plain argument cannot follow a named one", None)
        out[i] = a
    missing = [p for p, a, (_, _, default) in zip(f.params, out, f.specs) if a is None and default is None]
    if missing:
        raise ValueError(f"`{f.name}` needs {', '.join(f'`{m}`' for m in missing)}", f"it is defined as `{f.name}({', '.join(f.params)})`")
    return out


SAME = ("filter", "sort", "unique", "reverse", "push", "slice")  # give back a list of the same items
ITEM = ("only", "max_by", "min_by")
PER_ITEM = ("map", "filter", "any", "all", "sort", "group_by", "count_by", "key_by", "max_by", "min_by", "sum", "count")  # call their function with each item


def form(e, names, unit):
    """The declared Kind of an expression, with its parts, or None when none was declared."""
    k = e[0]
    if k == "name":
        return names.get(("form", e[2]))
    if k in ("as", "check"):
        return e[3]
    if k in ("fallback", "ifx"):
        a = form(e[-2], names, unit)
        return a if a and a is form(e[-1], names, unit) else None
    if k in ("field", "index"):
        whole = form(e[2], names, unit)
        if whole and whole.item and (k == "index" or whole.base == "map"):
            return whole.item
        name = e[3] if k == "field" else e[3][2] if e[3][0] == "lit" else None
        return whole.fields.get(name) if whole and whole.fields and isinstance(name, str) else None
    if k == "call":
        name, args = target(e, unit)
        f = name and function(name, unit)
        if isinstance(f, Function):
            return f.gives
        if name in SAME or name in ITEM:
            whole = args and form(args[0], names, unit)
            return whole.item if whole and name in ITEM else whole or None
    return None


def assigned(node, out):
    """Every key that some line gives to a map after it was made."""
    if isinstance(node, tuple) and node and node[0] == "set" and isinstance(node[2], tuple) and node[2][0] in ("field", "index"):
        key = node[2][3]
        out.add(key if isinstance(key, str) else key[2] if key[0] == "lit" else "*")
    if isinstance(node, (tuple, list)):
        for x in node:
            assigned(x, out)
    return out


def infer(e, names, unit):
    """The kind an expression always has, or None when that depends on the run. `names` maps names to kinds."""
    k = e[0]
    if k == "lit":
        return B.kind(e[2])
    if k == "name":
        return names.get(e[2]) if not function(e[2], unit) else "function"
    if k in ("text", "list", "map"):
        return k
    if k == "try":
        return "map"
    if k == "lambda":
        return "function"
    if k in ("logic", "not"):
        return "bool"
    if k == "bin":
        if e[2] in ("==", "!=", "<", "<=", ">", ">=", "in", "matches"):
            return "bool"
        if e[2] != "+":
            return "number"
        a, b = infer(e[3], names, unit), infer(e[4], names, unit)
        return a or b  # `+` joins two of the same kind or stops the program
    if k in ("ifx", "fallback"):
        a, b = infer(e[-2], names, unit), infer(e[-1], names, unit)
        return a if a == b else None
    if k in ("check", "as"):
        return e[3].known()
    if k in ("field", "index"):
        f = form(e, names, unit)
        return f.known() if f else None
    if k in ("guess", "settle"):
        return infer(e[2], names, unit)
    if k == "call":
        name, _ = target(e, unit)
        f = name and function(name, unit)
        if isinstance(f, Function):
            return f.gives.known() if f.gives else None
        return B.RESULT.get(name)
    return None




REGEX = r"\\[dDwWsSbB]|\.[*+]|\[\^?\w-\w"  # what only a regular expression would contain
OWN = "\u00b7"  # added to a variable that has the name of a built-in; it cannot be typed, so it never clashes


def declared(node, out):
    """Every name that let, var, for or a lambda introduces below this node."""
    if isinstance(node, tuple) and node:
        if node[0] == "let" and len(node) == 5:
            out.add(node[2])
        elif node[0] in ("for", "lambda") and isinstance(node[2], list):
            out.update(n for n in node[2] if isinstance(n, str))
    if isinstance(node, (tuple, list)):
        for x in node:
            declared(x, out)
    return out


def apart(node, mine):
    """Let variables share a name with a built-in: `lines(x)` is the built-in, `lines` alone is the variable."""
    if isinstance(node, list):
        return [apart(x, mine) if not isinstance(x, str) else x + OWN if x in mine else x for x in node]
    if not isinstance(node, tuple) or not node:
        return node
    k = node[0]
    if k == "lit":
        return node
    if k == "name" and len(node) == 3:
        return (k, node[1], node[2] + OWN) if node[2] in mine else node
    if k == "call" and node[2][0] == "name":
        return (k, node[1], node[2], apart(node[3], mine))
    if k == "text":
        return (k, node[1], [x if isinstance(x, str) else apart(x, mine) for x in node[2]])
    if k == "let" and node[2] in mine:
        return (k, node[1], node[2] + OWN, apart(node[3], mine), node[4])
    return tuple(apart(x, mine) for x in node)


def returns(body):
    for s in body:
        if s[0] == "return":
            yield s
        elif s[0] == "if":
            for _, b in s[2]:
                yield from returns(b)
            yield from returns(s[3])
        elif s[0] in ("for", "while"):
            yield from returns(s[4])


def separate(body):
    """Apply `apart` to a file: names of its top level hold everywhere, names of a function only inside it."""
    names = set(B.PURE) | set(B.EFFECT)
    top = declared([s for s in body if s[0] != "fn"], set()) & names
    out = []
    for s in body:
        if s[0] != "fn":
            out.append(apart(s, top) if top else s)
            continue
        params = {p[0] for p in s[3]} & names
        mine = top | params | (declared(s[6], set()) & names)
        if mine:
            specs = [(p + OWN if p in params else p, k, d and apart(d, mine)) for p, k, d in s[3]]
            s = s[:3] + (specs, s[4], [(n, *(e and apart(e, top) for e in parts)) for n, *parts in s[5]], apart(s[6], mine), s[7])
        out.append(s)
    return out


class Checker:
    def __init__(self, unit, rule=None):
        self.rule = rule
        self.kinds = {}  # what is known about `let` names and parameters with a declared kind
        self.u, self.scopes, self.fn, self.loops = unit, [dict.fromkeys(unit.shared, False)], None, 0
        self.added, self.item = assigned(unit.body, set()), None
        if rule is not None:
            self.scopes = [dict.fromkeys(rule, False)]
            for name, f in rule.items():
                self.kinds[name], self.kinds["form", name] = f.known(), f

    def run(self):
        for s in self.u.body:
            if s[0] != "fn":
                self.stmt(s)
        self.run_functions()
        for body in [[s for s in self.u.body if s[0] != "fn"]] + [f.body for f in self.u.own]:
            self.unread_status(body)

    def unread_status(self, body):
        """`run_status` does not stop when the program fails, so whoever calls it has to look at the exit code."""
        asked, looked = [], False

        def walk(e):
            nonlocal looked
            if isinstance(e, tuple) and e:
                if e[0] == "call" and target(e, self.u)[0] == "run_status":
                    asked.append(e[1])
                looked = looked or e[0] == "field" and e[3] == "code" or e[0] == "index" and e[3][0] == "lit" and e[3][2] == "code"
            if isinstance(e, (tuple, list)):
                for x in e:
                    walk(x)
        walk(body)
        if asked and not looked and not any(s[2] for s in returns(body)):  # a function may hand the result on
            self.u.note(asked[0], "unread", "`run_status` does not stop when the program fails, and its `code` is never looked at", "use `run`, which stops, or decide by `r.code`")

    def run_functions(self):
        for f in self.u.own:
            self.fn, self.loops = f, 0
            if not f.effect and not f.examples:
                self.u.note(f.line, "no-example", f"`{f.name}` has no example", f"add `example {f.name}(...) is ...` as its first line, or mark it `effect` if it touches files, commands or output")
            self.scopes, self.kinds = [self.scopes[0], {}], {}
            for p, spec, default in f.specs:
                if default:
                    self.expr(default)
                    got = infer(default, self.kinds, self.u)
                    if spec and got and got != spec.base and spec.base != "any" and not (got == "none" and spec.optional):
                        self.u.note(f.line, "kind", f"the default of `{p}` is {got}, not {B.kind_text(spec)}")
                self.declare(p, False, f.line, spec.known() if spec else None, spec)
            for line, call, want, shown, given in f.examples:
                if not f.effect and (shown or given):
                    self.u.note(line, "example", f"`{f.name}` is pure: it shows nothing and reads nothing", "leave out `shows` and `with`, or mark the function `effect`")
                saved, self.scopes = self.scopes, self.scopes[:1]
                for e in (call, want, shown, given):
                    if e:
                        self.expr(e)
                self.scopes = saved
            if "result" in f.params and any(len(r) > 3 for r in returns(f.body)):
                self.u.note(f.line, "shadow", "in `ensures`, `result` means what the function gives back", "give the parameter another name")
            self.block(f.body)
            self.scopes = self.scopes[:1]
        self.fn = None

    def declare(self, name, mutable, line, known=None, shape=None):
        self.kinds[name] = None if mutable else known
        self.kinds["form", name] = None if mutable else shape
        # A function may reuse a top-level name, and a lambda any name: which one is meant is plain to see.
        if any(name in s for s in self.scopes[1 if self.fn else 0:]):
            self.u.note(line, "shadow", f"`{name}` is already defined here", f"to change it declare it with `var` and write `{name} = ...`; otherwise pick a new name")
        elif name in self.u.fns or name in B.PURE or name in B.EFFECT:
            self.u.note(line, "shadow", f"`{name}` is a function", "pick another name")
        self.scopes[-1][name] = mutable

    def block(self, body):
        self.scopes.append({})
        for i, s in enumerate(body):
            self.last = self.fn and i + 1 == len(body)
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
            self.declare(s[2], s[4], line, infer(s[3], self.kinds, self.u), form(s[3], self.kinds, self.u))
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
                self.condition(cond, "an `if` condition")
                self.block(body)
            self.block(s[3])
        elif k in ("for", "while"):
            self.scopes.append({})
            if k == "for":
                self.expr(s[3])
                over = form(s[3], self.kinds, self.u)
                for n in s[2]:
                    each = over.item if over and n is s[2][-1] else None
                    self.declare(n, False, line, each.known() if each else None, each)
            else:
                self.condition(s[2], "a `while` condition")
                self.expr(s[3])
                self.upto(s[3])
            self.loops += 1
            self.block(s[4])
            self.loops -= 1
            self.scopes.pop()
        elif k == "return":
            if not self.fn:
                self.u.note(line, "return", "`return` outside a function", "use `exit(0)`")
            self.expr(s[2])
            if len(s) > 3:
                saved = self.kinds
                self.scopes.append({"result": False})
                self.kinds = {**saved, "result": infer(s[2], saved, self.u)}
                for _, promise in s[3]:
                    self.condition(promise, "an `ensures` promise")
                self.kinds = saved
                self.scopes.pop()
        elif k in ("break", "continue"):
            if not self.loops:
                self.u.note(line, k, f"`{k}` outside a loop")
        elif k == "show":
            self.needs_effect("`show`", line)
            self.expr(s[2])
            if s[3]:
                self.expr(s[3])
                self.upto(s[3])
        elif k == "require":
            self.condition(s[2], "a `require` condition")
            self.expr(s[3])
        elif k == "expr":
            e = s[2]
            if e[0] != "call":
                self.u.note(line, "unused", "this value is computed and thrown away", "to give it back write `return ...`" if getattr(self, "last", False) else "assign it, `show` it, or delete the line")
            else:
                name, _ = target(e, self.u)
                if name in B.PURE and name != "push":
                    self.u.note(line, "unused", f"`{name}` returns a new value and changes nothing", f"use the result: `let x = {name}(...)`")
            self.expr(e)

    def upto(self, e):
        got = infer(e, self.kinds, self.u)
        if got not in (None, "number"):
            self.u.note(e[1], "kind", f"`upto` needs a number, got {got}")

    def condition(self, e, what):
        self.expr(e)
        got = infer(e, self.kinds, self.u)
        if got not in (None, "bool"):
            self.u.note(e[1], "kind", f"{what} must be true or false, got {got}", TRUTH.get(got))

    def pattern(self, e):
        if e[0] == "lit" and isinstance(e[2], str):
            try:
                B.rx(e[2])
            except Problem as p:
                self.u.note(e[1], "pattern", p.message, p.fix)

    def visible(self):
        return [n for s in self.scopes for n in s] + list(self.u.fns) + list(B.PURE) + list(B.EFFECT)

    def expr(self, e):
        k, line = e[0], e[1]
        if k == "name":
            n = e[2]
            if any(n in s for s in self.scopes):
                return
            if self.rule is not None and (n in B.EFFECT or n in self.u.fns):
                self.u.note(line, "undefined", f"a `where` cannot use `{n}`: it sees the parts of the shape and the pure built-in functions")
            elif n in B.EFFECT or (n in self.u.fns and self.u.fns[n].effect):
                self.needs_effect(f"`{n}`", line)
            elif n not in self.u.fns and n not in B.PURE:
                self.u.note(line, "undefined", f"`{n}` is not defined", near(n, self.visible()))
        elif k == "call":
            name, args = target(e, self.u)
            if not name:
                self.expr(e[2])
                if e[2][0] == "field" and e[2][3] in FOREIGN:
                    self.u.note(line, "undefined", f"`{e[2][3]}` is not defined", near(e[2][3], ()))
            else:
                self.expr(("name", line, name))
            whole = args and name in PER_ITEM and name in B.PURE and form(args[0], self.kinds, self.u)
            for i, a in enumerate(args):
                self.item = whole.item if whole and i == 1 and a[0] == "lambda" else None
                self.expr(a[3] if a[0] == "named" else a)
                if a[0] == "named" and not name:
                    self.u.note(line, "arguments", "named arguments only work when calling a function by its name")
            if name:
                f = function(name, self.u)
                try:
                    args = arrange(f, args)
                except ValueError as p:
                    self.u.note(line, "arguments", *p.args)
                    return
                if name in ("match", "match_all", "match_replace"):
                    self.pattern(args[1])
                elif name == "find" and any(a[0] == "lit" and isinstance(a[2], str) and B.re.search(REGEX, a[2]) for a in args):
                    self.u.note(line, "pattern", "`find` looks for plain text, but this is a regular expression", "write `match(text, '...')`, which gives {text, groups, at}; for the position alone add `.at`")
                self.argument_kinds(f, name, args, line)
        elif k == "as":
            self.expr(e[2])
        elif k == "check":
            self.expr(e[2])
            got = infer(e[2], self.kinds, self.u)
            if got and e[3].base not in ("any", got) and not (got == "none" and e[3].optional):
                self.u.note(line, "kind", f"`{e[4]}` must be {B.kind_text(e[3])}, got {got}")
        elif k == "field" and e[3] == "code" and e[2][0] == "call" and target(e[2], self.u)[0] == "run":
            self.u.note(line, "undefined", "`run` gives {out, err} and fails by itself when the program does", "leave the check out, or use `run_status(...)`, which gives {code, out, err}")
        elif k == "bin":
            self.expr(e[3])
            self.expr(e[4])
            self.operator(e)
        elif k in ("logic", "not"):
            for x in e[-2:] if k == "logic" else e[2:]:
                self.condition(x, f"each side of `{e[2]}`" if k == "logic" else "the value after `not`")
        elif k == "ifx":
            self.condition(e[2], "an `if` condition")
            self.expr(e[3])
            self.expr(e[4])
        elif k == "lambda":
            self.scopes.append({})
            known, each = dict(self.kinds), self.item if len(e[2]) == 1 else None
            for p in e[2]:
                self.scopes[-1][p], self.kinds[p], self.kinds["form", p] = False, each.known() if each else None, each
                if function(p, self.u):
                    self.u.note(line, "shadow", f"`{p}` is a function", "pick another name")
            self.expr(e[3])
            self.scopes.pop()
            self.kinds = known
        elif k == "map":
            for a, b in e[2]:
                self.expr(a)
                self.expr(b)
        elif k in ("list", "text"):
            for x in e[2]:
                if not isinstance(x, str):
                    self.expr(x)
        elif k == "named":
            self.u.note(line, "arguments", "a named argument can only appear in a call")
        elif k != "lit":
            for x in e[2:]:
                if isinstance(x, tuple):
                    self.expr(x)
            if k in ("field", "index") and "*" not in self.added:
                whole, name = form(e[2], self.kinds, self.u), e[3] if k == "field" else e[3][2] if e[3][0] == "lit" else None
                if whole and whole.fields and isinstance(name, str) and name not in whole.fields and name not in self.added:
                    self.u.note(line, "undefined", f"there is no `{name}` in {B.kind_text(whole)}", near(name, whole.fields) if name not in FOREIGN else None)

    def argument_kinds(self, f, name, args, line):
        for i, a in enumerate(args):
            got = infer(a, self.kinds, self.u) if a else None
            if got is None:
                continue
            if isinstance(f, Function):
                spec = f.specs[i][1]
                if spec and spec.base not in ("any", got) and not (got == "none" and spec.optional):
                    self.u.note(line, "kind", f"`{name}`: `{f.params[i]}` must be {B.kind_text(spec)}, got {got}")
            else:
                c = f.spec[i]
                if c != "a" and got not in B.KIND_WORD[c].replace(" or ", ", ").split(", "):
                    self.u.note(line, "kind", f"`{name}`: argument {i + 1} must be {B.KIND_WORD[c]}, got {got}")

    def operator(self, e):
        _, line, op, left, right = e
        a, b = infer(left, self.kinds, self.u), infer(right, self.kinds, self.u)
        if op == "matches":
            self.pattern(right)
        if not a or not b:
            return
        if op in ("==", "!="):
            if a != b and "none" not in (a, b):
                self.u.note(line, "kind", f"comparing {a} with {b} is always false", "convert one side: `number(x)` or `text(x)`")
        elif op in ("<", "<=", ">", ">="):
            if a != b or a not in ("number", "text"):
                self.u.note(line, "kind", f"cannot order {a} and {b}")
        elif op == "matches":
            if (a, b) != ("text", "text"):
                self.u.note(line, "kind", f"`matches` needs text on both sides, got {a} and {b}")
        elif op == "in":
            if b not in ("list", "map", "text") or (b == "text" and a != "text"):
                self.u.note(line, "kind", f"cannot look for {a} in {b}")
        elif not (a == b == "number" or (op == "+" and a == b and a in ("text", "list"))):
            self.u.note(line, "kind", f"cannot compute {a} {op} {b}", 'to build text write "{a} and {b}"' if "text" in (a, b) else None)
