"""Starts a program. A program that was checked and translated before, and has not changed since, runs at once
from its stored form; everything else goes to cli.py.

The stored form lives in the user's own cache folder. It holds the full source of every file, which must be equal
to what is on the disk now, and what the program needs permission for, which is asked again at every start.
GROUND_CACHE=off switches it off."""
import gc
import marshal
import sys
from zlib import crc32

from . import __version__
from .basic import Lazy

try:
    import posix as system  # what `os` is made of, without the time that `os` takes
except ImportError:  # Windows
    import os as system

os = Lazy("os")
WINDOWS = system.__name__ == "os"
KEEP = 300  # programs


def absolute(path):
    """os.path.abspath, which is needed only for unusual paths."""
    if WINDOWS or "//" in path or "/." in path or path[:1] == ".":
        return os.path.abspath(path)
    return path if path[:1] == "/" else f"{system.getcwd().rstrip('/')}/{path}"


def setting(name):
    """An environment variable."""
    if WINDOWS:
        return os.environ.get(name)
    value = system.environ.get(name.encode())
    return None if value is None else value.decode(sys.getfilesystemencoding(), "surrogateescape")


def stamp():
    """Changes whenever Ground or Python does."""
    here = absolute(__file__)[:-len("start.py")]
    out = [__version__, sys.version]
    for name in ("basic", "syntax", "check", "compiler", "facts", "runtime", "builtin", "permit", "doubt", "native", "fast"):
        try:
            s = system.stat(f"{here}{name}.py")
            out.append((s.st_mtime_ns, s.st_size))
        except OSError:  # inside the stand-alone program
            pass
    return tuple(out)


def folder():
    """The cache folder, or None. Nobody else may be able to write there, because what it holds is run."""
    if setting("GROUND_CACHE") == "off":
        return None
    base = setting("LOCALAPPDATA") if WINDOWS else setting("XDG_CACHE_HOME") or f"{setting('HOME') or os.path.expanduser('~')}/.cache"
    if not base or not (os.path.isabs(base) if WINDOWS else base[0] == "/"):
        return None
    path = f"{base}/ground"
    try:
        s = system.stat(path)
        if not WINDOWS and (s.st_uid != system.getuid() or s.st_mode & 0o022):
            return None
    except FileNotFoundError:
        try:
            os.makedirs(path, 0o700)
        except OSError:
            return None
    except OSError:
        return None
    return path


def slot(room, path):
    """Two copies of Ground, or two versions of Python, on one computer must not overwrite each other's work."""
    name = "\0".join((path, __file__, sys.version)).encode("utf-8", "surrogateescape")
    return f"{room}/{crc32(name):08x}{len(name)}.run"


class Source:
    """What a message needs to know about a file."""

    def __init__(self, path, src):
        self.path, self.src = path, src

    @property
    def lines(self):
        return self.src.splitlines()


def machinery():
    """(where Blood is, where its libraries go). Blood only makes things faster, see native.py. GROUND_BLOOD names it; "off" means to do without."""
    given, room = setting("GROUND_BLOOD"), folder()
    if WINDOWS or given == "off":
        return None, room
    for place in [absolute(given)] if given else [f"{p}/blood" for p in (setting("PATH") or "").split(":") if p[:1] == "/"]:
        try:
            s = system.stat(place)
            if s.st_mode & 0o111 and s.st_mode & 0o170000 == 0o100000:
                return place, room
        except OSError:
            pass
    return None, room


def keep(units, compiled, found, fast=False):
    """Store a translated program. `found` is what permit.needs says about it, `fast` what fast.Parts needs, or whether there was Blood."""
    room = folder()
    if not room:
        return
    kinds, numbers, rules = [], {}, [(rule[0], rule[3], name, fields) for rule, name, fields in compiled.ruled]
    place = {id(rule): i for i, (rule, _, _) in enumerate(compiled.ruled)}

    def number(k):
        if k is None:
            return None
        if id(k) not in numbers:
            numbers[id(k)] = i = len(kinds)
            kinds.append(None)
            kinds[i] = (k.base, k.optional, number(k.item), k.low, k.high, k.form, k.choices, None if k.fields is None else [(n, number(f)) for n, f in k.fields.items()],
                        k.name, [place[id(r)] for r in k.rules], k.key, k.cut)
        return numbers[id(k)]
    try:
        consts = [(n, (v.source, v.many) if hasattr(v, "source") else number(v)) for n, v in compiled.consts.items()]
        lines = [(units.index(u), line) for u, line in compiled.lines]
        data = marshal.dumps((stamp(), [(u.path, u.src) for u in units], (compiled.binary, compiled.risky), lines, consts, kinds, rules,
                              [(f"f{f.unit.id}_{f.name}", f.arity) for f in compiled.built], [f"main{u.id}" for u in compiled.units],
                              [(kind, value, units.index(u), line) for kind, value, u, line in found], fast))
        old = sorted((f for f in os.scandir(room) if f.name.endswith((".run", ".so", ".no"))), key=lambda f: f.stat().st_mtime)
        for f in old[:max(0, len(old) - KEEP)]:
            os.unlink(f.path)
        temporary = os.path.join(room, f"{os.getpid()}.new")
        with open(temporary, "wb") as f:
            f.write(data)
        os.replace(temporary, slot(room, units[-1].path))
    except (OSError, ValueError, AttributeError, KeyError):
        pass  # it only would have been faster


def stored(path):
    room = folder()
    if not room:
        return None
    try:
        with open(slot(room, path), "rb") as f:
            data = marshal.loads(f.read())
        if data[0] != stamp() or data[1][-1][0] != path:
            return None
        for name, src in data[1]:
            with open(name, encoding="utf-8") as f:
                if f.read() != src:
                    return None
        return data
    except (OSError, ValueError, EOFError, TypeError, IndexError):
        return None


def wake(data):
    """The stored form as something that runs: (space, names of the main functions, lines, needs)."""
    from .runtime import RUNTIME, Pattern, give_rule
    from .basic import Kind
    from . import builtin as B
    _, files, binary, lines, consts, kinds, rules, arities, mains, found, _ = data
    units = [Source(*f) for f in files]
    made = [Kind(k[0], k[1], None, *k[3:7], None, k[8]) for k in kinds]
    ruled = [[line, None, None, said] for line, said, _, _ in rules]
    for kind, k in zip(made, kinds):
        kind.item = None if k[2] is None else made[k[2]]
        kind.fields = None if k[7] is None else {n: made[i] for n, i in k[7]}
        kind.rules, kind.key, kind.cut = [ruled[i] for i in k[9]], k[10], k[11]
    space = dict(RUNTIME)
    for table in (B.PURE, B.EFFECT):
        for n, f in table.items():
            space["b_" + n] = f
    for n, v in consts:
        space[n] = Pattern(*v) if v.__class__ is tuple else made[v]
    space["_risky"] = binary[1]
    exec(binary[0], space)
    for rule, (_, _, name, fields) in zip(ruled, rules):
        give_rule(rule, space[name], fields)
    for name, arity in arities:
        space[name].arity = arity
    return space, mains, [(units[u], line) for u, line in lines], [(kind, value, units[u], line) for kind, value, u, line in found]


def quickly(argv):
    """Run FILE.gnd from its stored form. None when that is not possible."""
    at = 1 if argv[:1] == ["run"] else 0
    while at < len(argv) and argv[at].startswith("--allow-"):
        at += 1
    if at >= len(argv) or not argv[at].endswith(".gnd"):
        return None
    data = stored(absolute(argv[at]))
    if not data:
        return None
    from . import permit
    permit.reset()
    if not all(permit.allow(a) for a in argv[argv[0] == "run":at]):
        return None
    parts = None
    if data[-1] is False and machinery()[0]:
        return None  # Blood was installed since then
    if data[-1].__class__ is tuple:
        tool, room = machinery()
        if not tool:
            return None
        from .fast import Parts
        parts = Parts(tool, room, *data[-1])
    space, mains, lines, found = wake(data)
    if found and permit.refused(None, found):
        return None  # cli.py words the refusal
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    from . import builtin as B
    B.ARGS[:] = argv[at + 1:]
    sys.setrecursionlimit(5000)
    if parts:
        parts.place(space)
    try:
        return started(space, mains, lines)
    finally:
        if parts:
            parts.end()
        B.say_doubts()


def started(space, mains, lines):
    try:
        for name in mains:
            space[name]()
    except SystemExit as e:
        return e.code or 0
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        raise
    except Exception as e:
        from .cli import report
        from .runtime import explain
        sys.stdout.flush()
        print(report(explain(e, lines)), file=sys.stderr)
        return 1
    return 0


def entry():
    gc.set_threshold(200000, 20, 50)  # Ground values rarely form circles, so look for them less often
    try:
        code = quickly(sys.argv[1:])
        if code is None:
            from .cli import main
            code = main()
        sys.stdout.flush()
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        code = 1
    builtin = sys.modules.get("groundlang.builtin")
    if code.__class__ is int and 0 <= code < 256 and builtin and not builtin.FOREIGN:
        sys.stderr.flush()
        system._exit(code)  # everything is written; taking the memory apart piece by piece would only cost time
    sys.exit(code)
