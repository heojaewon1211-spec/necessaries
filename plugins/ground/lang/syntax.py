"""Tokenizer and parser for Ground. Nodes are tuples: (kind, line, ...fields)."""

KEYWORDS = {
    "fn", "effect", "example", "is", "fails", "end", "let", "var", "if", "then", "elif", "else",
    "for", "in", "while", "upto", "return", "break", "continue", "show", "require", "use",
    "and", "or", "not", "matches", "guess", "because", "settle", "by", "try", "true", "false", "none",
}
OPS = ["|>", "->", "??", "==", "!=", "<=", ">=", "<", ">", "=", "+", "-", "*", "/", "%",
       "(", ")", "[", "]", "{", "}", ",", ":", "."]
# A line ending in one of these continues on the next line.
CONTINUES = {"|>", "->", "??", "==", "!=", "<=", ">=", "<", ">", "=", "+", "-", "*", "/", "%", ",", "and", "or", "not"}
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"', "{": "{", "}": "}"}


class Problem(Exception):
    """An error with a location and, where possible, the way to fix it."""

    def __init__(self, code, message, line=None, fix=None, file=None):
        super().__init__(message)
        self.code, self.message, self.line, self.fix, self.file = code, message, line, fix, file
        self.values = None


def tokenize(src, first_line=1):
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
                elif c == "{":
                    j, d, quote = i + 1, 1, None
                    while j < n and d:
                        ch = src[j]
                        if quote:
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
                    if buf:
                        parts.append("".join(buf))
                        buf = []
                    parts.append(tokenize(src[i + 1:j - 1], line))
                    i = j
                else:
                    if c == "\n":
                        line += 1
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
            text = src[i:j].replace("_", "")
            toks.append(("num", float(text) if "." in text else int(text), line))
            i = j
        elif c.isalpha() or c == "_":
            j = i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            toks.append(("kw" if word in KEYWORDS else "name", word, line))
            i = j
        else:
            op = next((o for o in OPS if src.startswith(o, i)), None)
            if op is None:
                hints = {"&": "use `and`", "!": "use `not`", "|": "use `or`, or `|>` to pipe a value", ";": "put each statement on its own line"}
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


class Parser:
    def __init__(self, toks):
        self.t, self.p = toks, 0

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
            if self.at("="):
                fix = "to compare use `==`; to define a new name use `let` or `var`"
            elif self.at("then"):
                fix = "an `if` statement has no `then`: put the body on the next lines and close with `end if`"
            elif self.at(":", "{"):
                fix = "blocks have no `:` or `{`; the body starts on the next line and closes with `end ...`"
            raise Problem("syntax", f"expected end of line, found {self.found()}", self.line(), fix)
        self.p += 1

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
            body.append(self.stmt(top=True))
            self.skip_nl()
        return body

    def block(self, opened, label, stops=("end",)):
        body = []
        self.skip_nl()
        while not self.at(*stops):
            if self.t[self.p][0] == "eof":
                raise Problem("syntax", f"`{label}` opened on line {opened} is never closed", opened, f"add `end {label}`")
            body.append(self.stmt())
            self.skip_nl()
        return body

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
                params.append(self.name("for a parameter"))
                if not self.take(","):
                    break
            self.need(")", "after the parameters")
            effect = bool(self.take("effect"))
            self.eol()
            examples = []
            self.skip_nl()
            while self.at("example"):
                eline = self.next()[2]
                call = self.expr()
                if self.take("fails"):
                    examples.append((eline, call, None))
                else:
                    self.need("is", "in an example", "write `example f(1) is 2` or `example f(1) fails`")
                    examples.append((eline, call, self.expr()))
                self.eol()
                self.skip_nl()
            body = self.block(line, name)
            self.close(name, line)
            return ("fn", line, name, params, effect, examples, body)
        if self.at("let", "var"):
            kind = self.next()[1]
            name = self.name(f"after `{kind}`")
            self.need("=", f"after `{kind} {name}`")
            value = self.expr()
            self.eol()
            return ("let", line, name, value, kind == "var")
        if self.take("if"):
            arms, other = [], []
            cond = self.expr()
            self.eol()
            body = self.block(line, "if", ("end", "elif", "else"))
            arms.append((cond, body))
            while self.at("elif"):
                self.next()
                cond = self.expr()
                self.eol()
                arms.append((cond, self.block(line, "if", ("end", "elif", "else"))))
            if self.take("else"):
                if self.at("if"):
                    raise Problem("syntax", "`else if` is not a keyword", self.line(), "write `elif`")
                self.eol()
                other = self.block(line, "if")
            self.close("if", line)
            return ("if", line, arms, other)
        if self.take("for"):
            names = [self.name("after `for`")]
            if self.take(","):
                names.append(self.name("after `,`"))
            self.need("in", "in a `for`")
            seq = self.expr()
            self.eol()
            body = self.block(line, "for")
            self.close("for", line)
            return ("for", line, names, seq, body)
        if self.take("while"):
            cond = self.expr()
            self.need("upto", "after a `while` condition", "every `while` states its limit: `while cond upto 1000`")
            limit = self.expr()
            self.eol()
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
            self.need(",", "after the `require` condition", 'say what went wrong: `require n > 0, "n must be positive"`')
            msg = self.expr()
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
        if self.at("example"):
            raise Problem("syntax", "`example` must come first in a function, before its body", line)
        e = self.expr()
        if self.at("="):
            self.next()
            if e[0] not in ("name", "index", "field"):
                raise Problem("syntax", "cannot assign to this expression", line)
            value = self.expr()
            self.eol()
            return ("set", line, e, value)
        self.eol()
        return ("expr", line, e)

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
        return self.pipe()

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
            return ("fallback", line, left, self.fallback())
        return left

    LEVELS = [("or",), ("and",), None, ("==", "!=", "<", "<=", ">", ">=", "in", "matches"), ("+", "-"), ("*", "/", "%")]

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
                left = ("logic" if level < 2 else "bin", line, op, left, right)
            else:
                return left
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
            return ("try", line, self.unary())
        return self.postfix()

    def postfix(self):
        e = self.atom()
        while True:
            line = self.line()
            if self.take("("):
                args = self.items(")", self.expr)
                e = ("call", line, e, args)
            elif self.take("["):
                i = self.expr()
                self.need("]", "after an index", "for a range use `slice(x, from, to)`")
                e = ("index", line, e, i)
            elif self.take("."):
                k, v, _ = self.next()
                if k not in ("name", "kw"):
                    raise Problem("syntax", "expected a field name after `.`", line)
                e = ("field", line, e, v)
            else:
                return e

    def items(self, closer, one):
        out = []
        self.skip_nl()
        while not self.at(closer):
            out.append(one())
            self.skip_nl()
            if not self.take(","):
                break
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
                sub = Parser(part)
                if part[0][0] == "eof":
                    raise Problem("syntax", '"{}" in a string is empty', line, 'write "\\{\\}" for literal braces')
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
        if k == "name":
            return ("name", line, v)
        if k == "kw" and v in ("true", "false", "none"):
            return ("lit", line, {"true": True, "false": False, "none": None}[v])
        if k == "op" and v == "(":
            e = self.expr()
            self.need(")", "to close `(`")
            return e
        if k == "op" and v == "[":
            return ("list", line, self.items("]", self.expr))
        if k == "op" and v == "{":
            return ("map", line, self.items("}", self.pair))
        self.p -= 1
        fix = "`if`, `guess` and `settle` inside a larger expression need parentheses" if v in ("if", "guess", "settle") else None
        raise Problem("syntax", f"expected a value, found {self.found()}", line, fix)


def parse(src):
    return Parser(tokenize(src)).program()
