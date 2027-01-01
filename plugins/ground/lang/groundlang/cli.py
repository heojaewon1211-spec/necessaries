"""ground run|check|test|fmt FILE, ground -c CODE, ground repl, ground guide"""
import os
import sys

from . import __version__
from . import builtin as B
from . import permit
from .builtin import Failure, kind, text
from .check import UNITS, Function, load, problems
from .check import OWN, Unit, separate
from .compiler import Compiler, names_in
from .machine import Machine, strip
from .syntax import Lazy, Problem

json = Lazy("json")

HELP = """Ground {v}, a language for code written by an AI

  ground run FILE [ARGS]     check, then run          --strict  exit 3 when the result rests on a guess
  ground check FILE...       find every problem       --json    problems as JSON, for tools
  ground test FILE...        run the examples         --strong  also find examples that prove too little
  ground fmt FILE...         fix indentation          --check   only report, change nothing
  ground -c 'CODE'           run a piece of code
  ground python FILE         show the program as Python    ground python FILE OUT.py   a file that runs with Python alone
  ground build FILE [OUT]    a small program of machine code that needs neither Ground nor Python (numbers and lists only; uses Blood)
  ground needs FILE          list the files, programs and Python functions it would use
  ground learn               small exercises for beginners
  ground repl                try things line by line
  ground guide               the whole language on one page

A program may not write files, run programs, use the network or call Python (except math) unless you say so.
These go before the file name, and work with run, test, repl and -c:

  --allow-write=DIR,FILE     --allow-run=git,"npm test"     --allow-python=statistics
  --allow-net=api.example.com
  --allow-read=DIR           read only there; without it, reading is free
  --allow-all                no limits
"""


def where(p):
    if not p.file:
        return "ground"
    path = p.file.path
    near = os.path.relpath(path)
    return path if near.startswith("..") else near


def report(p):
    rows = [f"{where(p)}:{p.line or 1}: {p.code}: {p.message}"]
    if p.file and p.line and p.line <= len(p.file.lines):
        rows.append(f"    {p.line} | {p.file.lines[p.line - 1].strip()}")
    if p.fix:
        rows.append(f"    fix: {p.fix}")
    vals = [f"{k}={json.dumps(v[:60], ensure_ascii=False) if isinstance(v, str) else text(v)[:60]}" for k, v in list((p.values or {}).items())[-8:]
            if not callable(v) and not isinstance(v, Function)]
    if vals:
        rows.append(f"    values here: {', '.join(vals)}")
    return "\n".join(rows).replace(OWN, "")


def as_json(found):
    return json.dumps([{"file": where(p), "line": p.line or 1, "code": p.code, "message": p.message, "fix": p.fix} for p in found], ensure_ascii=False)


def uses_guess(node):
    if isinstance(node, tuple) and node and node[0] == "guess":
        return True
    return isinstance(node, (tuple, list)) and any(uses_guess(x) for x in node)


def family(unit):
    out = []
    for lib in unit.libs:
        out += [u for u in family(lib) if u not in out]
    return out + [unit]


def interpret(unit, machine):
    """Run through the reference interpreter."""
    for u in family(unit):
        u.globals = {None: frozenset()}
        for f in u.own:
            f.code = None
        machine.block(u.body, u)(u.globals)


def execute(unit, strict=False, reference=False, found=None):
    """Run a checked program. Returns the exit code. With `found`, what it needs, its translation is kept for the next start."""
    code, machine, compiled = 0, None, None
    try:
        if reference or any(uses_guess(u.body) for u in family(unit)):
            sys.setrecursionlimit(20000)
            machine = Machine(strict, None if reference else unit)
            interpret(unit, machine)
        else:
            sys.setrecursionlimit(5000)
            from .start import keep, machinery
            parts = None
            tool, room = machinery() if found is not None else (None, None)
            if tool and room:
                from .native import Native
                compiled = Native(unit)
                parts = compiled.parted(tool, room)
            else:
                compiled = Compiler(unit)
            compiled.load()
            if found is not None:
                keep(family(unit), compiled, found, parts and (parts.name, parts.source, parts.pieces) or bool(tool))
            if parts:
                parts.place(compiled.space)
            try:
                compiled.run()
            finally:
                if parts:
                    parts.end()
    except SystemExit as e:
        code = e.code or 0
    except KeyboardInterrupt:
        code = 130
    except BrokenPipeError:
        raise
    except Exception as e:
        if compiled:
            e = compiled.explain(e)
        elif isinstance(e, RecursionError):
            e = Problem("depth", "a function calls itself without end")
        elif not isinstance(e, Problem):
            e = Problem("type", f"{e.__class__.__name__}: {e}")
        sys.stdout.flush()
        print(report(e), file=sys.stderr)
        code = 1
    B.say_doubts()
    if machine and machine.rested:
        print("\nThis output rests on guesses:")
        for (place, value, reason), n in machine.rested.items():
            print(f"  [guess {n}] {value} at {place}: {reason}")
        if strict and not code:
            code = 3
    return code


# ---------------------------------------------------------------- test

def run_examples(units, main):
    """Run every example through the engine that would run the program."""
    failed, passed = [], 0

    def judge(u, f, line, got, want, shown, given):
        nonlocal passed
        printed = None
        try:
            if f.effect:
                from .world import inside
                with inside(given() if given else {}) as out:
                    g = got()
                printed = out.getvalue()
            else:
                g = got()
        except Exception as e:
            if isinstance(e, Failure) and not want and not shown:
                passed += 1
                return
            e = compiled.explain(e) if compiled else e if isinstance(e, Problem) else Problem("type", str(e))
            inner = f" (line {e.line})" if e.line and e.line != line else ""
            failed.append(Problem("example", f"{'failed' if isinstance(e, Failure) else 'error'}: {e.message}{inner}", line, e.fix, u))
            return
        if not want and not shown:
            failed.append(Problem("example", f"expected `{f.name}` to fail, got {text(g)}", line, None, u))
            return
        if want:
            w = want()
            if kind(g) != kind(w) or g != w:
                failed.append(Problem("example", f"got {text(g)}, expected {text(w)}", line, None, u))
                return
        if shown:
            w = text(shown())
            if printed.strip() != w.strip():
                failed.append(Problem("example", f"it showed {B.sample(printed.strip())}, expected {B.sample(w.strip())}", line, None, u))
                return
        passed += 1

    compiled = None
    if any(uses_guess(u.body) for u in units):
        sys.setrecursionlimit(20000)
        machine = Machine(main=main)
        constants(units, machine)

        def later(e, u):
            return e and (lambda: strip(machine.expr(e, u)(dict(u.globals)))[0])
        for u in units:
            for f in u.own:
                for line, *parts in f.examples:
                    judge(u, f, line, *(later(e, u) for e in parts))
    else:
        sys.setrecursionlimit(5000)
        compiled = Compiler(main, examples=True)
        compiled.load()
        compiled.run()
        for n, (u, f, line, *has) in enumerate(compiled.tests, 1):
            judge(u, f, line, compiled.space[f"got{n}"], *(compiled.space[f"{w}{n}"] if h else None for w, h in zip(("want", "shown", "given"), has)))
    return passed, failed


def constants(units, machine):
    """The top-level `let`s that need no effects, so that examples can use them."""
    for u in units:
        u.globals = {None: frozenset()}
        for f in u.own:
            f.code = None
        for s in u.body:
            if s[0] == "let":
                used = names_in(s[3], set())
                if not any(n in B.EFFECT or (n in u.fns and u.fns[n].effect) for n in used):
                    try:
                        machine.block([s], u)(u.globals)
                    except Problem:
                        pass  # it depends on something that needs effects


SWAPS = {"==": "!=", "!=": "==", "<": "<=", "<=": "<", ">": ">=", ">=": ">", "+": "-", "-": "+", "*": "/", "/": "*", "//": "*", "and": "or", "or": "and"}


def variants(node):
    """Every copy of `node` with one small mistake put in, as (line, what changed, copy)."""
    if isinstance(node, list):
        for i, x in enumerate(node):
            for line, what, new in variants(x):
                yield line, what, node[:i] + [new] + node[i + 1:]
        return
    if not isinstance(node, tuple) or not node:
        return
    k = node[0]
    if k == "return" and len(node) > 3:  # the promises are the test, not the thing tested
        for line, what, new in variants(node[:3]):
            yield line, what, new + node[3:]
        return
    if k in ("bin", "logic") and len(node) == 5 and node[2] in SWAPS:
        yield node[1], f"`{node[2]}` became `{SWAPS[node[2]]}`", node[:2] + (SWAPS[node[2]],) + node[3:]
    elif k == "lit" and len(node) == 3 and node[2].__class__ is int:
        yield node[1], f"{node[2]} became {node[2] + 1}", node[:2] + (node[2] + 1,)
    elif k == "lit" and len(node) == 3 and node[2].__class__ is bool:
        yield node[1], f"{text(node[2])} became {text(not node[2])}", node[:2] + (not node[2],)
    elif k == "not" and len(node) == 3:
        yield node[1], "`not` was removed", node[2]
    for i, x in enumerate(node):
        if isinstance(x, (tuple, list)):
            for line, what, new in variants(x):
                yield line, what, node[:i] + (new,) + node[i + 1:]


def weak_examples(units):
    """Mistakes that no example of the function notices."""
    sys.setrecursionlimit(20000)
    machine, out, tried = Machine(), [], 0
    constants(units, machine)

    def holds(u, f):
        for line, call, want, _, _ in f.examples:
            try:
                got = strip(machine.expr(call, u)(dict(u.globals)))[0]
                if want is None:
                    return False
                exp = strip(machine.expr(want, u)(dict(u.globals)))[0]
                if kind(got) != kind(exp) or got != exp:
                    return False
            except Failure:
                if want is not None:
                    return False
            except Exception:
                return False
        return True
    for u in units:
        for f in u.own:
            original = f.body
            if f.effect or not f.examples or not holds(u, f):
                continue
            for line, what, body in variants(original):
                tried += 1
                f.body, f.code = body, None
                if holds(u, f):
                    out.append(Problem("weak", f"{what}, and every example of `{f.name}` still passes", line, "add an example that would notice, unless the two really are the same", u))
            f.body, f.code = original, None
    return tried, out


def promises(main):
    """Look for inputs that break an `ensures`. Prints what was tried and returns the counterexamples."""
    from .trial import attack
    sys.setrecursionlimit(20000)
    machine, broken = Machine(), []
    constants(family(main), machine)
    for f in main.own:
        found = attack(f, main, machine)
        if not found:
            continue
        tried, refused, complete, problem = found
        if problem:
            broken.append(problem)
        else:
            print(f"{where(Problem('', '', file=main))}: `{f.name}` kept its promises for {'every one of' if complete else 'all of'} {tried} {'whole-number ' if complete else ''}inputs"
                  + (f" ({refused} of them refused)" if refused else "") + ("" if complete else "; tested, not proved"))
    return broken


def test(paths, strong):
    code = 0
    for path in paths:
        UNITS.clear()
        main = prepare(path)
        units = family(main)
        passed, failed = run_examples(units, main)
        broken = [] if failed else promises(main)
        for p in broken:
            print(report(p))
        for p in failed:
            print(report(p))
        if strong and not failed and not broken:
            tried, weak = weak_examples([main])
            for p in weak:
                print(report(p))
            print(f"{path}: {tried - len(weak)} of {tried} small mistakes would be noticed")
            code = code or (1 if weak else 0)
        print(f"{path}: {passed} example(s) passed, {len(failed)} failed" + (f", {len(broken)} promise(s) broken" if broken else ""))
        code = 1 if failed or broken else code
    return code


# ---------------------------------------------------------------- the rest

class Stop(Exception):
    def __init__(self, found):
        self.found = found


def prepare(path, src=None):
    try:
        if src is None:
            unit = load(path)
        else:
            unit = UNITS[path] = Unit(path, src=src)
    except Problem as p:
        raise Stop([p]) from None
    found = problems()
    if found:
        raise Stop(found)
    from .doubt import mark
    for u in family(unit):
        mark(u)
    return unit


def permitted(unit, needed=None):
    found = permit.refused(unit, needed)
    if found and any(a.startswith("--allow-") for a in B.ARGS):
        raise Stop([Problem("option", "the --allow- options go before the file name; after it they belong to the program", None, "ground run --allow-... FILE")])
    if found:
        raise Stop(found)
    return unit


def needs(path, as_data):
    rows, flags = permit.summary(permit.needs(prepare(path)))
    if as_data:
        print(json.dumps({"needs": [{"kind": k, "what": w, "at": at} for k, w, at in rows], "options": flags}, ensure_ascii=False))
        return 0
    for k, w, at in rows:
        print(f"{k:<7} {w}   ({', '.join(at[:5])}{', ...' if len(at) > 5 else ''})")
    import shlex
    print(("\n" if rows else "") + (f"To allow all of it: ground run {' '.join(map(shlex.quote, flags))} {shlex.quote(path)}" if flags else "It needs no permission."))
    return 0


class Session:
    """Runs statements one after another, keeping what they define."""

    def __init__(self):
        from .check import Checker
        self.unit = Unit("repl", src="")
        self.machine, self.checker, self.buffer = Machine(), Checker(self.unit), ""
        self.unit.globals = {None: frozenset()}
        sys.setrecursionlimit(20000)

    def feed(self, line):
        """Take one line. Returns True while a block is still open."""
        from .syntax import parse
        self.buffer += line + "\n"
        try:
            nodes, parsed = parse(self.buffer)
            self.unit.shapes.update(parsed.shapes)
            self.unit.settle_kinds(parsed)
            nodes = separate(nodes)
        except Problem as p:
            if line.strip() and ("never closed" in p.message or "end of file" in p.message):
                return True
            p.file, self.buffer = None, ""
            print(report(p))
            return False
        unit, checker = self.unit, self.checker
        unit.lines, self.buffer, unit.problems = self.buffer.splitlines(), "", []
        for s in nodes:
            if s[0] == "use":
                print("`use` works in files, not here")
                continue
            if s[0] == "fn":
                f = Function(s, unit)
                old = unit.fns.get(s[2])
                if old:
                    old.__dict__.update(f.__dict__)
                    f = old
                unit.fns[s[2]], unit.own = f, [f]
                checker.run_functions()
            else:
                if s[0] == "let":
                    checker.scopes[0].pop(s[2], None)
                if s[0] == "expr" and s[2][0] != "call":
                    checker.expr(s[2])
                else:
                    checker.stmt(s)
            if unit.problems:
                print("\n".join(report(p) for p in unit.problems))
                break
            try:
                if s[0] == "expr":
                    v = self.machine.expr(s[2], unit)(unit.globals)
                    if strip(v)[0] is not None:
                        self.machine.show(v, 40)
                elif s[0] != "fn":
                    self.machine.block([s], unit)(unit.globals)
            except Problem as p:
                p.values = None
                print(report(p))
        return False


def ask(more):
    try:
        return input("... " if more else "> ")
    except (EOFError, KeyboardInterrupt):
        print()
        return None


def repl():
    print(f"Ground {__version__}. Type an expression or a statement; empty line or Ctrl-D to leave. New here? Type learn.")
    session, more = Session(), False
    while True:
        line = ask(more)
        if line is None or not more and not line.strip():
            return 0
        if line.strip() == "learn" and not more:
            return learn()
        try:
            more = session.feed(line)
        except SystemExit:
            return 0


def learn():
    import contextlib
    import io
    import locale
    from .lessons import EN, KO, LESSONS
    spoken = " ".join(str(x) for x in (os.environ.get("LC_ALL"), os.environ.get("LANG"), locale.getlocale()[0])).lower()
    korean = "ko" in spoken.replace("_", " ").replace(".", " ").split() or "korean" in spoken
    say = KO if korean else EN
    print(say["hello"])
    for n, (ko, en, answer, wanted) in enumerate(LESSONS, 1):
        title, know, task = ko if korean else en
        print(f"\n[{n}/{len(LESSONS)}] {title}\n{know}\n\n=> {task}")
        session, shown, more = Session(), "", False
        while True:
            line = ask(more)
            if line is None or line.strip() in say["quit"]:
                return 0
            if line.strip() in say["next"]:
                break
            if line.strip() in say["answer"]:
                print(answer)
                continue
            if not line.strip() and not more:
                continue
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                try:
                    more = session.feed(line)
                except SystemExit:
                    pass
            new = out.getvalue()
            if more or (not new and not line.strip().startswith("show")):
                continue  # a definition, or a block that is still open
            shown = new.strip()
            if shown == wanted:
                print(f"{shown}\n{say['right']}")
                break
            print(f"{say['wrong']}\n{shown or say['nothing']}\n{say['wanted']}\n{wanted}")
            session = Session()
    print("\n" + say["done"])
    return 0


def build(path, out):
    """A program of machine code, by way of Blood."""
    from .native import standalone
    from .start import machinery
    unit, tool = prepare(path), machinery()[0]
    if not tool:
        raise Stop([Problem("build", "this needs Blood, which is not here", None, "get it from https://github.com/anomalyco/blood and put it on the PATH, or name it: GROUND_BLOOD=/path/to/blood; `ground python FILE OUT.py` needs nothing")])
    sys.setrecursionlimit(5000)
    if os.path.isdir(out):
        raise Stop([Problem("build", f"{out} is a folder", None, f"name the file: ground build {path} OUT")])
    done, said = standalone(unit, tool, out)
    if not done:
        raise Stop([Problem("build", f"this program cannot become machine code, because of: {said}", None, "only numbers, true/false, lists of them and `show` can; `ground python FILE OUT.py` takes every program")])
    print(f"{out}: {said // 1000} KB")
    return 0


def options(argv, known):
    """Split leading options from the rest."""
    chosen = set()
    while argv and argv[0].startswith("--"):
        if argv[0].startswith("--allow-") and "--allow-" in known:
            if not permit.allow(argv[0]):
                raise Stop([Problem("option", f"cannot use {argv[0]}", None, "write --allow-write=FOLDER, --allow-run=PROGRAM, --allow-python=MODULE, --allow-read=FOLDER or --allow-all")])
            argv.pop(0)
            continue
        if argv[0] not in known:
            raise Stop([Problem("option", f"unknown option {argv[0]}", None, f"this command takes {', '.join(k + '...' if k.endswith('-') else k for k in known) or 'no options'}")])
        chosen.add(argv.pop(0))
    return chosen


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not argv and sys.stdin and sys.stdin.isatty():  # also what a double click on the program does
        argv = ["repl"]
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(HELP.format(v=__version__))
        return 0
    permit.reset()
    early = []
    while argv and argv[0].startswith("--allow-"):
        early.append(argv.pop(0))
    verb = argv.pop(0) if argv else "help"
    chosen = set()
    try:
        if verb in ("--version", "version"):
            print(__version__)
            return 0
        if verb == "guide":
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "GUIDE.md" if argv[:1] == ["all"] else "SHORT.md"), encoding="utf-8") as f:
                print(f.read().rstrip())
            return 0
        if verb == "learn":
            return learn()
        if verb == "repl":
            options(early + argv, ["--allow-"])
            return repl()
        if verb == "-c":
            argv[:0] = early
            options(argv, ["--allow-"])
            if not argv:
                raise Stop([Problem("option", "-c needs code", None, "ground -c 'show 1 + 1'")])
            src = argv.pop(0)
            B.ARGS[:] = argv
            return execute(permitted(prepare("command", src)))
        if verb.endswith(".gnd"):  # `ground file.gnd` means run
            argv.insert(0, verb)
            verb = "run"
        flags = {"run": ["--allow-", "--strict", "--json", "--reference"], "check": ["--json"], "test": ["--allow-", "--strong", "--json"], "needs": ["--json"], "python": [], "build": [], "fmt": ["--check"]}
        if verb not in flags:
            raise Stop([Problem("option", f"unknown command {verb}", None, "see `ground help`")])
        argv[:0] = early
        chosen = options(argv, flags[verb])
        if not argv:
            raise Stop([Problem("option", f"{verb} needs a file", None, f"ground {verb} FILE.gnd")])
        if verb == "run":
            path = argv.pop(0)
            B.ARGS[:] = argv
            unit = prepare(path)
            needed = permit.needs(unit)
            return execute(permitted(unit, needed), "--strict" in chosen, "--reference" in chosen, needed)
        if verb == "python":
            from .python import show, write
            unit = prepare(argv[0])
            return write(unit, argv[1]) if len(argv) > 1 else show(unit)
        if verb == "build":
            return build(argv[0], argv[1] if len(argv) > 1 else os.path.splitext(argv[0])[0])
        if verb == "needs":
            return needs(argv[0], "--json" in chosen)
        if verb == "check":
            for path in argv:
                prepare(path)
            print("[]" if "--json" in chosen else "ok")
            return 0
        if verb == "fmt":
            from .format import fmt
            return fmt(argv, "--check" in chosen)
        return test(argv, "--strong" in chosen)
    except Stop as stop:
        sys.stdout.flush()
        if "--json" in chosen:
            print(as_json(stop.found))
        else:
            print("\n".join(report(p) for p in stop.found), file=sys.stderr)
            print(f"{len(stop.found)} problem(s); nothing was run", file=sys.stderr)
        return 2
