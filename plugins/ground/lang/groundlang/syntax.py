"""Tokenizer and parser for Ground. Nodes are tuples: (kind, line, ...fields)."""
from .basic import Kind, Lazy, Problem  # noqa: F401  Lazy is for others

KEYWORDS = {
    "as", "ensures", "fn", "effect", "example", "is", "fails", "end", "let", "var", "if", "then", "elif", "else",
    "for", "in", "while", "upto", "return", "break", "continue", "show", "require", "use",
    "and", "or", "not", "matches", "guess", "because", "settle", "by", "try", "true", "false", "none",
}
OPS = ["|>", "|", "..", "->", "??", "?", "+=", "-=", "*=", "/=", "//", "==", "!=", "<=", ">=", "<", ">", "=", "+", "-", "*", "/", "%",
       "(", ")", "[", "]", "{", "}", ",", ":", "."]
# A line ending in one of these continues on the next line.
CONTINUES = {"|>", "|", "->", "??", "+=", "-=", "*=", "/=", "//", "==", "!=", "<=", ">=", "<", ">", "=", "+", "-", "*", "/", "%", ",", "and", "or", "not"}
KINDS = ("text", "number", "int", "date", "time", "bool", "list", "map", "function", "any")
KIND_WORDS = {"str": "text", "string": "text", "String": "text", "integer": "int", "Number": "number", "datetime": "date", "whole": "int", "float": "number", "dict": "map", "object": "map", "Object": "map", "Array": "list", "List": "list", "Dict": "map", "Map": "map", "Any": "any", "None": "none", "boolean": "bool", "array": "list"}
# Words from other languages, and how Ground says them.
FOREIGN = {}
for _ours, _theirs in {
    "show x": "print println puts echo printf",
    "fn name(...)": "def function func",
    "none": "None null nil undefined",
    "true": "True",
    "false": "False",
    "let": "const",
    "elif": "elseif elsif case",
    "if ... elif": "switch match",
    'python("module.name")': "import from include",
    'require condition, "message"': "raise throw assert",
    "require condition": "requires assume",
    "try x` or `x ?? default": "except catch rescue",
    "shape Name = {part: kind}": "class struct interface type_alias dataclass",
    "while condition upto LIMIT": "loop do until",
    "for x in list": "foreach forEach each",
    "for i, x in list": "enumerate zip",
    "for key, value in map": "items entries",
    "text(x)": "str String toString",
    "number(x)": "int float parseInt parseFloat Number",
    "kind(x)": "type typeof isinstance",
    "unique(list)": "set Set",
    "push(list, x)": "append add",
    "trim(s)": "strip",
    "len(x)": "length",
    "x in list": "contains includes",
    "starts(s, prefix)": "startswith startsWith",
    "ends(s, suffix)": "endswith endsWith",
    "sort(list, x -> key)": "sorted",
    "reverse(list)": "reversed",
    "lines(s)": "splitlines",
    "upper(s)": "toUpperCase",
    "lower(s)": "toLowerCase",
    "find(s, part)": "indexOf",
    "match(s, 'regex')": "search",
    "match_all(s, 'regex')": "find_all findall finditer matchAll",
    "match_replace(s, 'regex', new)": "sub gsub",
    "s[from:to]": "substring substr",
    "map.key ?? default": "get",
    "read(path)` or `write(path, text)": "open",
    "stdin()": "input",
    'run(["program", "arg"])': "exec system subprocess",
    "json_parse(s)": "loads parse from_json parse_json",
    "read_json(path)": "load_json",
    "csv_parse(s)": "from_csv parse_csv DictReader",
    "group_by(list, x -> key)": "groupBy groupby",
    "count_by(list, x -> key)": "Counter countBy",
    "key_by(list, x -> key)": "keyBy index_by",
    "max_by(list, x -> key)": "maxBy argmax",
    "min_by(list, x -> key)": "minBy argmin",
    "together(list, x -> fetch(x))": "gather par_map parallel concurrent async await Promise",
    "fetch(url)": "urlopen curl http_get request requests",
    "today()": "date_today",
    "days_between(from, to)": "date_diff datediff days_until",
    "add_days(date, n)": "timedelta",
    "json_text(x)": "dumps stringify to_json json_dumps json_encode",
}.items():
    for _word in _theirs.split():
        FOREIGN[_word] = _ours
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "{": "{", "}": "}"}


def tokenize(src, first_line=1, inside=None):
    """`inside`, when given, collects the lines that begin inside a multi-line string."""
    toks, i, line, depth, n = [], 0, first_line, 0, len(src)

    def bad(msg, fix=None):
        raise Problem("syntax", msg, line, fix)

    while i < n:
        c = src[i]
        if c == "\n":
            if depth == 0 and toks and toks[-1][0] != "nl" and toks[-1][1] not in CONTINUES_TOK(toks[-1]):
                toks.append(("nl", "\n", line))
            line += 1
            i += 1
        elif c in " \t\r":
            i += 1
        elif c == "#":
            while i < n and src[i] != "\n":
                i += 1
        elif c == "'":
            j = src.find("'", i + 1)
            if j < 0 or "\n" in src[i:j]:
                bad("raw string '...' is not closed on this line", "close it, or use \"...\" if the text contains a '")
            toks.append(("raw", src[i + 1:j], line))
            i = j + 1
        elif c == "f" and src[i + 1:i + 2] == '"':  # every "..." fills in {x}, so Python's f changes nothing
            i += 1
        elif c == '"':
            parts, buf, i, start = [], [], i + 1, line
            while True:
                if i >= n:
                    line = start
                    bad('string "..." is never closed')
                c = src[i]
                if c == '"':
                    i += 1
                    break
                if c == "\\":
                    e = src[i + 1:i + 2]
                    if e not in ESCAPES:
                        bad(f"unknown escape \\{e}", "for regular expressions use a raw string: '...'")
                    buf.append(ESCAPES[e])
                    i += 2
                elif c == "{" and src[i + 1:i + 2] in ('"', "\\"):  # "{" and "{\"a\": 1}": a plain brace
                    buf.append(c)
                    i += 1
                elif c == "{":
                    j, d, quote, escaped = i + 1, 1, None, False
                    while j < n and d:
                        ch = src[j]
                        if src.startswith('\\"', j) and quote in (None, '\\"'):  # "{m[\"key\"]}", as other languages want it
                            quote, escaped = None if quote else '\\"', True
                            j += 1
                        elif quote:
                            if ch == "\\" and quote == '"':
                                j += 1
                            elif ch == quote:
                                quote = None
                        elif ch in "\"'":
                            quote = ch
                        elif ch == "{":
                            d += 1
                        elif ch == "}":
                            d -= 1
                        elif ch == "\n":
                            break
                        j += 1
                    if d:
                        bad('"{" in a string starts an expression that is never closed', 'write "\\{" for a literal brace')
                    if not src[i + 1:j - 1].strip():  # "{}" is just text
                        buf.append(src[i:j])
                        i = j
                        continue
                    if buf:
                        parts.append("".join(buf))
                        buf = []
                    piece = src[i + 1:j - 1]
                    parts.append(tokenize(piece.replace('\\"', '"') if escaped else piece, line))
                    i = j
                else:
                    if c == "\n":
                        line += 1
                        if inside is not None:
                            inside.add(line)
                    buf.append(c)
                    i += 1
            if buf or not parts:
                parts.append("".join(buf))
            toks.append(("str", parts, start))
        elif c.isdigit():
            j = i
            while j < n and (src[j].isdigit() or src[j] == "_"):
                j += 1
            if j + 1 < n and src[j] == "." and src[j + 1].isdigit():
                j += 1
                while j < n and src[j].isdigit():
                    j += 1
            if j < n and src[j] in "eE":
                k = j + 1 + (src[j + 1:j + 2] in ("+", "-"))
                if src[k:k + 1].isdigit():
                    j = k
                    while j < n and src[j].isdigit():
                        j += 1
            text = src[i:j].replace("_", "")
            toks.append(("num", int(text) if text.isdigit() else float(text), line))
            i = j
        elif c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            toks.append(("kw" if word in KEYWORDS else "name", word, line))
            i = j
        elif src[i:i + 2] in ("&&", "||") or c == "!" and src[i + 1:i + 2] != "=":  # JavaScript's words
            toks.append(("kw", {"&": "and", "|": "or"}.get(c, "not"), line))
            i += 1 if c == "!" else 2
        else:
            op = next((o for o in OPS if src.startswith(o, i)), None)
            if op is None:
                hints = {"&": "use `and`", "|": "use `or`, or `|>` to pipe a value", ";": "put each statement on its own line"}
                bad(f"unexpected character {c!r}", hints.get(c))
            if op == "|>" and toks and toks[-1][0] == "nl":
                toks.pop()  # a line may start with |> to continue the previous one
            depth += (op in ("(", "[", "{")) - (op in (")", "]", "}"))
            depth = max(depth, 0)
            toks.append(("op", op, line))
            i += len(op)
    if toks and toks[-1][0] != "nl":
        toks.append(("nl", "\n", line))
    toks.append(("eof", None, line))
    return toks


def CONTINUES_TOK(tok):
    return CONTINUES if tok[0] in ("op", "kw") else ()


def promised(body, promises):
    """Hang the `ensures` lines on every `return`."""
    out = []
    for s in body:
        if s[0] == "return":
            s = s + (promises,)
        elif s[0] == "if":
            s = s[:2] + ([(c, promised(b, promises)) for c, b in s[2]], promised(s[3], promises))
        elif s[0] in ("for", "while"):
            s = s[:4] + (promised(s[4], promises),)
        out.append(s)
    return out


def called(e):
    """The names an expression calls, outermost first."""
    if isinstance(e, tuple) and e and e[0] == "call" and e[2][0] in ("name", "field"):
        yield e[2][-1]
    if isinstance(e, (tuple, list)):
        for x in e:
            yield from called(x)


class Parser:
    def __init__(self, toks):
        self.t, self.p = toks, 0
        self.examples = None  # a list while inside a function
        self.loose = []       # examples written outside a function
        self.promises = None  # `ensures` lines, likewise
        self.kinds = {}       # `var` names with a declared kind
        self.rules, self.ruled, self.keyed = [], [], []  # `where` and `by` in kinds
        self.inner = []       # for each open `{` of a kind: the pattern that stood inside, but belongs behind the `}`
        self.key = None       # `by name` found inside the braces of an item
        self.own = {b[1] for a, b in zip(toks, toks[1:]) if a[0] == "kw" and a[1] in ("fn", "let", "var")}  # names that the program gives itself
        self.also_holds = None  # the `where` behind a `let`, on its way to become a `require`
        self.shapes, self.named = {}, []  # what `shape` lines define, and where shapes are used

    # -- helpers
    def at(self, *vals):
        k, v, _ = self.t[self.p]
        return k in ("op", "kw") and v in vals

    def line(self):
        return self.t[self.p][2]

    def next(self):
        tok = self.t[self.p]
        self.p += 1
        return tok

    def take(self, *vals):
        if self.at(*vals):
            return self.next()[1]
        return None

    def found(self):
        k, v, _ = self.t[self.p]
        return {"nl": "end of line", "eof": "end of file", "str": "a string", "raw": "a string"}.get(k) or f"`{v}`"

    def need(self, val, where, fix=None):
        if not self.at(val):
            raise Problem("syntax", f"expected `{val}` {where}, found {self.found()}", self.line(), fix)
        return self.next()

    def name(self, where):
        k, v, line = self.t[self.p]
        if k != "name":
            fix = f"`{v}` is a keyword; choose another name" if k == "kw" else None
            raise Problem("syntax", f"expected a name {where}, found {self.found()}", line, fix)
        self.p += 1
        return v

    def eol(self):
        if self.t[self.p][0] == "eof":
            return
        if self.t[self.p][0] != "nl":
            fix = None
            before = self.t[self.p - 1]
            if before[0] == "name" and before[1] in FOREIGN:
                fix = f"Ground has no `{before[1]}`; write `{FOREIGN[before[1]]}`"
            elif self.at("="):
                fix = "to compare use `==`; to define a new name use `let` or `var`"
            elif self.at("then"):
                fix = "to give back the value write `return if c then a else b`; the body of an `if` block starts on the next line and closes with `end if`"
            elif self.at(":", "{"):
                fix = "the body of a block starts on the next line and closes with `end ...`"
            raise Problem("syntax", f"expected end of line, found {self.found()}", self.line(), fix)
        self.p += 1

    def opened(self, *extra):
        """The end of a line that opens a block. A closing `:` or `then` says nothing new, so it is allowed."""
        if self.at(":", *extra) and self.t[self.p + 1][0] == "nl":
            self.p += 1
        self.eol()

    def skip_nl(self):
        while self.t[self.p][0] == "nl":
            self.p += 1

    # -- statements
    def program(self):
        body = []
        self.skip_nl()
        while self.t[self.p][0] != "eof":
            if self.at("end"):
                raise Problem("syntax", "`end` without an open block", self.line())
            s = self.stmt(top=True)
            if s[0] != "skip":
                body.append(s)
            self.held(body)
            self.skip_nl()
        fns = {s[2]: s for s in body if s[0] == "fn"}
        for ex in self.loose:  # an example outside a function belongs to the function it calls
            owner = next((n for n in called(ex[1]) if n in fns), None)
            if not owner:
                raise Problem("syntax", "this `example` calls no function of this file", ex[0], "put it inside the function it is about, as the first line")
            fns[owner][5].append(ex)
        return body

    def block(self, opened, label, stops=("end",)):
        body = []
        self.skip_nl()
        while not self.at(*stops):
            if self.t[self.p][0] == "eof":
                raise Problem("syntax", f"`{label}` opened on line {opened} is never closed", opened, f"add `end {label}`")
            s = self.stmt()
            if s[0] != "skip":
                body.append(s)
            self.held(body)
            self.skip_nl()
        return body

    def held(self, body):
        if self.also_holds:
            body.append(self.also_holds)
            self.also_holds = None

    def close(self, label, opened):
        line = self.need("end", f"to close `{label}`")[2]
        k, v, _ = self.t[self.p]
        if v != label or k not in ("kw", "name"):
            raise Problem("syntax", f"this `end` closes `{label}` (line {opened}) but says {self.found()}", line, f"write `end {label}`, or find the block above that is missing its own `end`")
        self.p += 1
        self.eol()

    def stmt(self, top=False):
        line = self.line()
        if self.take("fn"):
            if not top:
                raise Problem("syntax", "`fn` is only allowed at the top level", line, "move it out, or use a lambda: `x -> ...`")
            name = self.name("after `fn`")
            self.need("(", "after the function name")
            params = []
            while not self.at(")"):
                pname = self.name("for a parameter")
                pkind = self.kind() if self.take(":") else None
                default = self.expr() if self.take("=") else None
                if params and params[-1][2] and not default:
                    raise Problem("syntax", f"`{pname}` has no default but comes after one that has", line, "put parameters with defaults last")
                params.append((pname, pkind, default))
                if not self.take(","):
                    break
            self.need(")", "after the parameters")
            gives = self.kind() if self.take("->") else None
            effect = bool(self.take("effect"))
            self.opened()
            self.examples, self.promises, outer, self.kinds = [], [], self.kinds, {}
            body = self.block(line, name)
            examples, self.examples = self.examples, None
            promises, self.promises, self.kinds = self.promises, None, outer
            if promises:
                if not body or body[-1][0] != "return":
                    body.append(("return", line, ("lit", line, None)))
                body = promised(body, promises)
            self.close(name, line)
            return ("fn", line, name, params, effect, examples, body, gives)
        if self.at("let", "var"):
            kind = self.next()[1]
            name = self.name(f"after `{kind}`")
            spec = self.kind() if self.take(":") else None
            self.need("=", f"after `{kind} {name}`")
            value = self.expr()
            if self.t[self.p][:2] == ("name", "where"):  # what must hold for the value as a whole, in which it already has its name
                self.next()
                self.also_holds = ("require", line, self.expr(), ("lit", line, f"`{name}` breaks what stands after `where`"))
            self.eol()
            if spec:
                value = ("check", line, value, spec, name)
                if kind == "var":
                    self.kinds[name] = spec
            return ("let", line, name, value, kind == "var")
        if self.take("if"):
            arms, other = [], []
            cond = self.expr()
            self.opened("then")
            body = self.block(line, "if", ("end", "elif", "else"))
            arms.append((cond, body))
            while self.at("elif"):
                self.next()
                cond = self.expr()
                self.opened("then")
                arms.append((cond, self.block(line, "if", ("end", "elif", "else"))))
            if self.take("else"):
                if self.at("if"):
                    raise Problem("syntax", "`else if` is not a keyword", self.line(), "write `elif`")
                self.opened()
                other = self.block(line, "if")
            self.close("if", line)
            return ("if", line, arms, other)
        if self.take("for"):
            names = [self.name("after `for`")]
            if self.take(","):
                names.append(self.name("after `,`"))
            self.need("in", "in a `for`")
            seq = self.expr()
            self.opened()
            body = self.block(line, "for")
            self.close("for", line)
            return ("for", line, names, seq, body)
        if self.take("while"):
            cond = self.expr()
            self.need("upto", "after a `while` condition", "every `while` states its limit: `while cond upto 1000`")
            limit = self.expr()
            self.opened()
            body = self.block(line, "while")
            self.close("while", line)
            return ("while", line, cond, limit, body)
        if self.take("return"):
            value = ("lit", line, None) if self.t[self.p][0] == "nl" else self.expr()
            self.eol()
            return ("return", line, value)
        if self.at("break", "continue"):
            word = self.next()[1]
            self.eol()
            return (word, line)
        if self.take("show"):
            value = self.expr()
            limit = self.expr() if self.take("upto") else None
            self.eol()
            return ("show", line, value, limit)
        if self.take("require"):
            cond = self.expr()
            msg = self.expr() if self.take(",") else ("lit", line, "what this line requires does not hold")
            self.eol()
            return ("require", line, cond, msg)
        if self.take("use"):
            if not top:
                raise Problem("syntax", "`use` is only allowed at the top level", line)
            k, v, _ = self.next()
            if k != "raw" and not (k == "str" and len(v) == 1 and isinstance(v[0], str)):
                raise Problem("syntax", "`use` needs a plain string", line, 'write `use "lib.gnd"`')
            self.eol()
            return ("use", line, v if k == "raw" else v[0])
        if self.take("example"):
            if self.examples is None and not top:
                raise Problem("syntax", "`example` belongs inside a function", line)
            call = self.expr()
            want = shown = given = None
            if not self.take("fails"):
                if self.t[self.p][:2] != ("name", "shows"):
                    self.need("is", "in an example", "write `example f(1) is 2`, `example f(1) fails` or, for what an `effect` function prints, `example f(1) shows \"2\"`")
                    want = self.expr()
                if self.t[self.p][:2] == ("name", "shows"):
                    self.next()
                    shown = self.expr()
            if self.t[self.p][:2] == ("name", "with"):
                self.next()
                given = self.expr()
            self.eol()
            (self.loose if self.examples is None else self.examples).append((line, call, want, shown, given))
            return ("skip", line)
        if self.t[self.p][:2] == ("name", "shape") and self.t[self.p + 1][0] == "name":
            self.next()
            name = self.next()[1]
            if not top:
                raise Problem("syntax", "`shape` belongs at the top of the file, not inside a block", line)
            if not name[:1].isupper() or name in KIND_WORDS:
                raise Problem("syntax", f"`{name}` cannot name a shape", line, "begin it with a capital letter: `shape Row = {...}`")
            if name in self.shapes:
                raise Problem("syntax", f"the shape `{name}` is already defined", line, "rename one of them")
            self.need("=", f"after `shape {name}`", f"write `shape {name} = {{name: text, age: int 0..}}`")
            shape = self.shapes[name] = self.kind()
            if self.t[self.p][:2] == ("name", "where"):
                raise Problem("syntax", "`where` compares the parts of a map", line, "write `shape Trip = {start: date, end: date} where start <= end`")
            self.eol()
            return ("skip", line)
        if self.take("ensures"):
            if self.promises is None:
                raise Problem("syntax", "`ensures` belongs inside a function", line)
            self.promises.append((line, self.expr()))
            self.eol()
            return ("skip", line)
        e = self.expr()
        if self.at("+=", "-=", "*=", "/="):
            op = self.next()[1][0]
            if e[0] not in ("name", "index", "field"):
                raise Problem("syntax", "cannot assign to this expression", line)
            value = ("bin", line, op, e, self.expr())
            self.eol()
            return ("set", line, e, self.kept(e, value))
        if self.at("="):
            self.next()
            if e[0] not in ("name", "index", "field"):
                raise Problem("syntax", "cannot assign to this expression", line)
            value = self.expr()
            self.eol()
            return ("set", line, e, self.kept(e, value))
        self.eol()
        return ("expr", line, e)

    def kept(self, e, value):
        spec = self.kinds.get(e[2]) if e[0] == "name" else None
        return ("check", e[1], value, spec, e[2]) if spec else value

    def bound(self):
        sign = -1 if self.take("-") else 1
        k, v, line = self.next()
        if k != "num":
            self.p -= 1
            raise Problem("syntax", f"expected a number in a range, found {self.found()}", line, "write `number 0..100`, `number 0..` or `number ..100`")
        return sign * v

    def kind(self):
        """`text`, `number? 0..5`, `[text]`, `{name: text, age: int 0..}`, `"yes" | "no"` or the name of a shape."""
        k, v, line = self.next()
        if v == "[" and k == "op":
            inside, self.key = self.key, None
            out = Kind("list", item=self.kind())
            out.key, self.key = self.key, inside
            if out.key:
                self.keyed.append((out, line))
            elif self.take("by"):
                out.key = self.name("after `by`")
                self.keyed.append((out, line))
            self.also(out.item)
            self.need("]", "to close the kind of a list")
            self.also(out.item)
        elif v == "{" and k == "op":
            if self.at("*") and self.t[self.p + 1][:2] == ("op", ":"):
                self.p += 2
                self.inner.append(None)
                out = Kind("map", item=self.kind())
                self.inner.pop()
                self.need("}", "to close the kind of a map", "write `{*: number 0..100}` when every value has the same kind, whatever the keys are")
                out.optional = bool(self.take("?"))
                return out
            outer, self.rules = self.rules, []
            self.inner.append(())
            out = Kind("map", fields=dict(self.items("}", self.part, "by" if self.t[self.p - 2][:2] == ("op", "[") else None)))
            out.rules, self.rules = self.rules, outer
            moved = self.inner.pop()
            if moved and moved[1] == len(out.fields):
                out.cut = moved[0]
            elif moved:
                raise Problem("syntax", f"the pattern has {moved[1]} groups for {len(out.fields)} parts", line, "write one `( )` for each part, in the same order: `{name: text, age: int} '(\\S+) is (\\d+)'`")
            self.cut(out)
            if self.t[self.p][:2] == ("name", "where"):
                out.rules.append(self.rule(out.fields))
            if out.rules:
                self.ruled.append(out)
        elif k in ("str", "raw"):
            self.p -= 1
            choices = []
            while True:
                k, v, line = self.next()
                if k not in ("str", "raw") or k == "str" and (len(v) > 1 or v and not isinstance(v[0], str)):
                    self.p -= 1
                    raise Problem("syntax", f"expected one of the allowed texts, found {self.found()}", line, 'write `"yes" | "no"`')
                choices.append(v if k == "raw" else v[0] if v else "")
                if not self.take("|"):
                    break
            out = Kind("text", choices=choices)
        elif k == "name" and v in KINDS:
            base = {"int": "number", "date": "text", "time": "text"}.get(v, v)
            out = Kind(base, form=v if base != v else None)
            if v == "text" and self.t[self.p][0] == "raw":  # text '\\d+ kg': the whole text has this form
                out.form = f"'{self.next()[1]}'"
        elif k == "name" and v[:1].isupper() and v not in KIND_WORDS:
            out = Kind("any", name=v)  # filled in when the whole file is known
            self.named.append((out, line))
        else:
            self.p -= 1
            raise Problem("syntax", f"expected a kind, found {self.found()}", line, f"write `{KIND_WORDS[v]}`" if v in KIND_WORDS else "the kinds are " + ", ".join(KINDS) + ', also [text] for a list of texts, text? for text or none, {name: text} for a map, "a" | "b" for certain texts, and shapes you name with `shape Row = {...}`')
        out.optional = bool(self.take("?"))
        self.cut(out)
        if out.base == "number" and (self.at("..", "-") or self.t[self.p][0] == "num"):
            out.low = None if self.at("..") else self.bound()
            self.need("..", "in a range", f"write `{v} 0..100`, `{v} 0..` or `{v} ..100`")
            out.high = self.bound() if self.at("-") or self.t[self.p][0] == "num" else None
            if out.low is not None and out.high is not None and out.low > out.high:
                raise Problem("syntax", f"the range {out.low}..{out.high} is empty", line, "put the smaller number first")
            out.optional = bool(self.take("?")) or out.optional
        self.cut(out)
        return out

    def cut(self, kind):
        """The pattern behind a number or a map: `number 0.. '(\\S+) kg'`, `{name: text, used: int} '(\\S+) used (\\d+)%'`."""
        k, v, line = self.t[self.p]
        if kind.base != "number" and kind.fields is None or kind.cut or k != "raw" and not (k == "str" and len(v) == 1 and isinstance(v[0], str)):
            return
        import re
        self.next()
        kind.cut = v if k == "raw" else v[0]
        try:
            n = re.compile(kind.cut).groups
        except re.error as e:
            raise Problem("syntax", f"the pattern {kind.cut!r} is not a regular expression: {e}", line) from None
        if kind.fields is None and n > 1:
            if self.at("}") and self.inner and self.inner[-1] is not None:  # `{name: text, cm: number '(.+) (.+) cm'}`: meant for the whole map
                self.inner[-1], kind.cut = (kind.cut, n), None
                return
            raise Problem("syntax", f"the pattern of one number has {n} groups", line, "put `( )` only around the number")
        if kind.fields is not None and n != len(kind.fields):
            raise Problem("syntax", f"the pattern has {n} groups for {len(kind.fields)} parts", line, "write one `( )` for each part, in the same order: `{name: text, age: int} '(\\S+) is (\\d+)'`")

    def also(self, item):
        """`where` may also stand behind `by name` or behind the `]`; it is about each item all the same."""
        if self.t[self.p][:2] == ("name", "where"):
            if item.fields is None:
                raise Problem("syntax", "`where` needs items whose parts are written here", self.t[self.p][2], "write `[{a: number, b: number} where a <= b]`, or put `where` in the shape")
            if not item.rules:
                self.ruled.append(item)
            item.rules.append(self.rule(item.fields))

    def part(self):
        k, v, line = self.next()
        if k == "str" and len(v) == 1 and isinstance(v[0], str):
            v = v[0]
        elif k not in ("name", "kw", "raw"):
            raise Problem("syntax", "expected the name of a part of the map", line, "write `{name: text, age: int 0..}`")
        optional = self.take("?")
        self.need(":", "after the name of a part", "write `{name: text, age: int 0..}`")
        kind = self.kind()
        kind.optional = kind.optional or bool(optional)
        if self.t[self.p][:2] == ("name", "where"):
            self.rules.append(self.rule({v}))
        return v, kind

    def rule(self, parts):
        """The condition after `where`. In it, a part may have the name of a keyword, such as `return`."""
        line = self.next()[2]
        for i in range(self.p, len(self.t)):
            k, v = self.t[i][:2]
            if k == "nl":
                break
            if k == "kw" and v in parts and v not in ("and", "or", "not", "in", "matches", "if", "then", "else", "true", "false", "none"):
                self.t[i] = ("name", *self.t[i][1:])
        return [line, self.binary(0), None, ""]

    def as_kind(self, e):
        while self.at("as"):
            line = self.next()[2]
            e = ("as", line, e, self.kind())
        return e

    # -- expressions, loosest first
    def expr(self):
        k, v, line = self.t[self.p]
        if self.at("if"):
            self.next()
            cond = self.expr()
            self.need("then", "in an `if` expression", "write `if cond then a else b`")
            a = self.expr()
            self.need("else", "in an `if` expression", "an `if` expression needs both branches")
            return ("ifx", line, cond, a, self.expr())
        if self.take("guess"):
            value = self.fallback()
            self.need("because", "after a guess", 'say why it is unverified: `guess 8080 because "typical default"`')
            return ("guess", line, value, self.fallback())
        if self.take("settle"):
            value = self.fallback()
            self.need("by", "after `settle`", "name the evidence: `settle port by config_text`")
            return ("settle", line, value, self.fallback())
        lam = self.lambda_params()
        if lam is not None:
            return ("lambda", line, lam, self.expr())
        a = self.pipe()
        if self.at("if"):  # Python's order: `a if c else b`
            self.next()
            cond = self.pipe()
            self.need("else", "in `a if c else b`", "an `if` expression needs both branches")
            return ("ifx", line, cond, a, self.expr())
        if self.take("?"):  # that of C and JavaScript: `c ? a : b`
            b = self.expr()
            self.need(":", "in `c ? a : b`", "write `if c then a else b`")
            return ("ifx", line, a, b, self.expr())
        return a

    def map_or_loop(self, line):
        """`{a: 1}`, or Python's `{k: v for x in xs if c}`, in which k is worked out for each x."""
        deep, i = 0, self.p
        while True:
            k, v = self.t[i][:2]
            if k == "eof" or deep == 0 and (k, v) in (("op", ","), ("op", "}")):
                return ("map", line, self.items("}", self.pair))
            if deep == 0 and (k, v) == ("kw", "for"):
                break
            deep += (v in ("(", "[", "{")) - (v in (")", "]", "}")) if k == "op" else 0
            i += 1
        self.skip_nl()
        key = self.pipe()
        self.need(":", "after a map key", "for the different values write `unique(list)`")
        name, seq, one = self.loop(line, self.expr(), "}")
        return ("call", line, ("name", line, "pairs\u00b7"), [("call", line, ("name", line, "map"), [seq, ("lambda", line, [name], ("list", line, [key, one]))])])

    def loop(self, line, one, closer):
        """`for x in xs if c` behind the first part of a list or map."""
        self.skip_nl()
        self.need("for", "in a list or map that is made by a loop")
        k, name, at = self.next()
        if k != "name" or not self.at("in"):
            raise Problem("syntax", f"`{'[' if closer == ']' else '{'}... for x in list{closer}` takes one name", at, "use a `for` statement for more than one")
        self.next()
        seq = self.pipe()
        self.skip_nl()
        if self.take("if") or self.t[self.p][:2] == ("name", "where") and self.next():
            seq = ("call", line, ("name", line, "filter"), [seq, ("lambda", line, [name], self.pipe())])
            self.skip_nl()
        self.need(closer, "to close the list")
        return name, seq, one

    def list_or_loop(self, line):
        """`[a, b]`, or Python's `[f(x) for x in xs if c]`, which is `map` and `filter`."""
        self.skip_nl()
        start = self.p
        if not self.at("]"):
            one = self.expr()
            self.skip_nl()
            if self.at("for"):
                name, seq, one = self.loop(line, one, "]")
                return ("call", line, ("name", line, "map"), [seq, ("lambda", line, [name], one)])
        self.p = start
        return ("list", line, self.items("]", self.expr))

    def lambda_params(self):
        t, p = self.t, self.p
        if t[p][0] == "name" and t[p + 1][:2] == ("op", "->"):
            self.p += 2
            return [t[p][1]]
        if t[p][:2] == ("op", "("):
            q, names = p + 1, []
            while t[q][0] == "name":
                names.append(t[q][1])
                q += 1
                if t[q][:2] == ("op", ","):
                    q += 1
                else:
                    break
            if t[q][:2] == ("op", ")") and t[q + 1][:2] == ("op", "->"):
                self.p = q + 2
                return names
        return None

    def pipe(self):
        left = self.fallback()
        while self.at("|>"):
            line = self.next()[2]
            right = self.fallback()
            if right[0] == "call":
                left = ("call", line, right[2], [left] + right[3])
            else:
                left = ("call", line, right, [left])
        return left

    def fallback(self):
        left = self.binary(0)
        if self.at("??"):
            line = self.next()[2]
            return ("fallback", line, left, self.expr() if self.at("guess", "settle") else self.fallback())
        return left

    LEVELS = [("or",), ("and",), None, ("==", "!=", "<", "<=", ">", ">=", "in", "matches"), ("+", "-"), ("*", "/", "//", "%")]

    def binary(self, level):
        if level == 2:
            if self.at("not"):
                line = self.next()[2]
                return ("not", line, self.binary(2))
            return self.binary(3)
        if level == len(self.LEVELS):
            return self.unary()
        ops = self.LEVELS[level]
        left = self.binary(level + 1)
        while True:
            line = self.line()
            if level == 3 and self.at("not") and self.t[self.p + 1][:2] in (("kw", "in"), ("kw", "matches")):
                self.next()
                op = self.next()[1]
                left = ("not", line, ("bin", line, op, left, self.binary(level + 1)))
            elif self.at(*ops):
                op = self.next()[1]
                right = self.binary(level + 1)
                if op in ("==", "!=") and right[0] == "lit" and right[2] is None and left[0] == "call" and left[2][0] == "name" and left[2][2] == "match" and len(left[3]) == 2:
                    # `match` never gives none, it fails. Python's `match(..) == none` can only ask whether the pattern is there.
                    left = ("bin", line, "matches", *left[3])
                    left = left if op == "!=" else ("not", line, left)
                else:
                    left = ("logic" if level < 2 else "bin", line, op, left, right)
            else:
                return self.as_kind(left) if level == 4 else left
            if level == 3:
                if self.at(*ops):
                    raise Problem("syntax", "comparisons cannot be chained", self.line(), "write `a < b and b < c`")
                return left

    def unary(self):
        if self.at("-"):
            line = self.next()[2]
            return ("bin", line, "-", ("lit", line, 0), self.unary())
        if self.at("try"):
            line = self.next()[2]
            return ("try", line, self.as_kind(self.unary()))
        return self.postfix()

    def postfix(self):
        e = self.atom()
        while True:
            line = self.line()
            if self.take("("):
                args = self.items(")", self.argument)
                word = e[2] if e[0] == "name" and len(args) == 1 and args[0][0] != "named" and e[2] not in self.own else None
                kept = groups_of(e[2]) if e[0] == "field" else None
                if kept and e[3] == "groups" and not args:
                    pass  # `match(...).groups()`, as in Python
                elif kept and e[3] == "group" and (not args or len(args) == 1 and args[0][0] == "lit" and args[0][2].__class__ is int):
                    n = args[0][2] if args else 0
                    e = ("index", line, ("field", line, e[2], "groups"), ("lit", line, n - 1)) if n > 0 else ("field", line, e[2], "text")
                elif word == "int":  # Python's names. This `int` never cuts anything off: 3.7 is a failure
                    e = ("as", line, args[0], Kind("number", form="int"))
                else:
                    e = ("call", line, ("name", line, {"float": "number", "str": "text"}[word]) if word in ("float", "str") else e, args)
            elif self.take("["):
                start = ("lit", line, 0) if self.at(":") else self.expr()
                if self.take(":"):
                    e = ("call", line, ("name", line, "slice"), [e, start] + ([] if self.at("]") else [self.expr()]))
                else:
                    e = ("index", line, e, start)
                self.need("]", "after an index")
            elif self.take("."):
                k, v, _ = self.next()
                if k not in ("name", "kw"):
                    raise Problem("syntax", "expected a field name after `.`", line)
                if self.at("("):  # Python's names for the same thing
                    v = {"startswith": "starts", "endswith": "ends"}.get(v, "trim" if v == "strip" and self.t[self.p + 1][:2] == ("op", ")") else v)
                e = ("field", line, e, v)
            else:
                return e

    def argument(self):
        if self.t[self.p][0] == "name" and self.t[self.p + 1][:2] == ("op", ":"):
            _, name, line = self.next()
            self.next()
            return ("named", line, name, self.expr())
        return self.expr()

    def items(self, closer, one, last=None):
        out = []
        self.skip_nl()
        while not self.at(closer):
            out.append(one())
            self.skip_nl()
            if not self.take(","):
                break
            self.skip_nl()
        if last and self.take(last):  # `[{name: text by name}]` for `[{name: text} by name]`
            self.key = self.name("after `by`")
            self.skip_nl()
        self.need(closer, "to close the list")
        return out

    def pair(self):
        k, v, line = self.next()
        if k in ("name", "kw", "raw", "num"):
            key = ("lit", line, v)
        elif k == "str":
            key = self.string(v, line)
        else:
            raise Problem("syntax", "map keys are names or strings", line, "write `{name: value, \"other key\": value}`")
        self.need(":", "after a map key")
        return (key, self.expr())

    def string(self, parts, line):
        if len(parts) == 1 and isinstance(parts[0], str):
            return ("lit", line, parts[0])
        out = []
        for part in parts:
            if isinstance(part, str):
                out.append(part)
            else:
                sub = Parser(soften(part, False))
                sub.named, sub.ruled, sub.keyed = self.named, self.ruled, self.keyed
                out.append(sub.expr())
                sub.skip_nl()
                if sub.t[sub.p][0] != "eof":
                    raise Problem("syntax", f"unexpected {sub.found()} inside a string's {{...}}", line)
        return ("text", line, out)

    def atom(self):
        k, v, line = self.next()
        if k in ("num", "raw"):
            return ("lit", line, v)
        if k == "str":
            return self.string(v, line)
        if k == "name" and v in ("True", "False", "None"):
            return ("lit", line, {"True": True, "False": False, "None": None}[v])
        if k == "name":
            return ("name", line, v)
        if k == "kw" and v in ("true", "false", "none"):
            return ("lit", line, {"true": True, "false": False, "none": None}[v])
        if k == "op" and v == "(":
            e = self.expr()
            self.need(")", "to close `(`")
            return e
        if k == "op" and v == "[":
            return self.list_or_loop(line)
        if k == "op" and v == "{":
            return self.map_or_loop(line)
        self.p -= 1
        if v == "*" and self.t[self.p - 1][:2] == ("op", "*"):
            raise Problem("syntax", "there is no `**`", line, 'write `x * x`, or `python("math.pow")(x, n)`')
        fix = "`if`, `guess` and `settle` inside a larger expression need parentheses" if v in ("if", "guess", "settle") else None
        raise Problem("syntax", f"expected a value, found {self.found()}", line, fix)


def soften(toks, line_start=True):
    """`end`, `example`, `use` and `ensures` only mean something at the start of a line. Elsewhere they are names."""
    for i, t in enumerate(toks):
        if t[0] == "kw" and t[1] in ("end", "example", "use", "ensures"):
            first = toks[i - 1][0] == "nl" if i else line_start
            if not first or t[1] == "end" and toks[i + 1][0] == "op" and toks[i + 1][1] in ("=", "+=", "-=", "*=", "/=", ".", "["):
                toks[i] = ("name", *t[1:])
        elif t[0] == "kw" and t[1] == "by" and (not i or toks[i - 1][0] in ("nl", "op", "kw") and toks[i - 1][1] not in (")", "]", "}", "true", "false", "none", "end", "..", "?")):
            toks[i] = ("name", *t[1:])  # `by` joins two things in `settle x by y`; where nothing stands before it, it is a name
    return toks


def groups_of(e):
    """The pattern and its number of groups when e is `match(x, 'pattern')`, else None."""
    if e[0] != "call" or not e[3] or not (e[2][0] == "name" and e[2][2] == "match" and len(e[3]) == 2 or e[2][0] == "field" and e[2][3] == "match" and len(e[3]) == 1):
        return None
    if e[3][-1][0] != "lit" or e[3][-1][2].__class__ is not str:
        return None
    import re
    try:
        return e[3][-1][2], re.compile(e[3][-1][2]).groups
    except re.error:
        return None


def counted(body):
    """`.groups[1]` for the only group, as with Python's `m.group(1)`: groups count from 0, so with that number the program
    can only fail. When a pattern's last number is one too high and 0 is never used, all numbers of that pattern are one too high."""
    used = {}

    def look(e):
        if isinstance(e, (tuple, list)) and e:
            if e[0] == "index" and len(e) == 4 and e[3].__class__ is tuple and e[3][0] == "lit" and e[3][2].__class__ is int and e[2][0] == "field" and e[2][3] == "groups":
                known = groups_of(e[2][2])
                if known:
                    used.setdefault(known, set()).add(e[3][2])
            for x in e:
                look(x)

    def shift(e):
        if isinstance(e, list):
            return [shift(x) for x in e]
        if not isinstance(e, tuple) or not e:
            return e
        if e[0] == "index" and len(e) == 4 and e[2][0] == "field" and e[2][3] == "groups" and (groups_of(e[2][2]) in wrong or e[3][2:] == (1,) and (groups_of(e[2][2]) or (0, 0))[1] == 1):
            return (*e[:2], shift(e[2]), (*e[3][:2], e[3][2] - 1))
        return tuple(shift(x) for x in e)
    look(body)
    wrong = {known for known, at in used.items() if known[1] and max(at) == known[1] and min(at) > 0}
    return shift(body) if wrong or any(known[1] == 1 and 1 in at for known, at in used.items()) else body


def parse(src):
    p = Parser(soften(tokenize(src)))
    body = p.program()
    return counted(body) if ".groups[" in src else body, p
