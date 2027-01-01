"""The small made-up computer in which the examples of `effect` functions run:

    example report() shows "free: 2" with {"seats.csv": "row,state\\n1,free\\n2,free", "$ git status": "clean", today: "2026-05-01"}

Files are real ones in a new folder that is the only place the function may touch. Commands, addresses, the clock,
the environment and the input exist only as far as the example names them."""
import contextlib
import io
import json
import os
import shutil
import tempfile

from . import builtin as B, permit
from .basic import Problem
from .builtin import Failure, bug, kind, text

WORDS = ("today", "now", "stdin", "args")
HOW = '`with {"data.csv": "a,b\\n1,2", "$ git status": "clean", "$TOKEN": "x", "https://example.com/a": "hi", today: "2026-05-01"}`'


class World:
    def __init__(self, given):
        if kind(given) != "map":
            raise bug(f"`with` needs a map, got {kind(given)}", f"write {HOW}")
        self.files, self.commands, self.env, self.pages, self.words = {}, {}, {}, {}, {}
        for k, v in given.items():
            if k in WORDS:
                self.words[k] = v
            elif k.startswith("$ "):
                self.commands[" ".join(k[2:].split())] = v if kind(v) == "map" else {"out": said(v)}
            elif k.startswith("$"):
                self.env[k[1:]] = said(v)
            elif k.startswith(("http://", "https://")):
                self.pages[k] = said(v)
            else:
                if os.path.isabs(k) or ".." in k.replace("\\", "/").split("/") or not k.strip():
                    raise bug(f"`with`: `{k}` is not a file inside the folder of the example", "use a name such as `data/a.csv`, and give the function the path as a parameter")
                self.files[k] = said(v)

    def run(self, cmd):
        name = " ".join(cmd)
        if name not in self.commands:
            raise Problem("example", f"the example does not say what `{name[:80]}` prints", None, f'add `with {{"$ {name[:80]}": "what it prints"}}`; `{{code: 1, err: "why"}}` in place of the text is a command that fails')
        r = self.commands[name]
        return {"code": r.get("code", 0), "out": said(r.get("out", "")), "err": said(r.get("err", ""))}

    def fetch(self, url):
        if url not in self.pages:
            raise Problem("example", f"the example does not say what is at `{url[:80]}`", None, f'add `with {{"{url[:80]}": "the answer"}}`')
        return self.pages[url]

    def word(self, name):
        if name in self.words:
            return self.words[name]
        if name == "args":
            return []
        raise Problem("example", f"the example does not say what `{name}()` is", None, f"add `with {{{name}: {dict(today=chr(34) + '2026-05-01' + chr(34), now='1767225600', stdin=chr(34) + 'typed text' + chr(34))[name]}}}`")


def said(v):
    """A list or map stands for its JSON."""
    return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) if kind(v) in ("list", "map") else text(v)


@contextlib.contextmanager
def inside(given):
    """Run something in the world of an example. Gives the stream that takes what it shows."""
    world, back, allowed, out = World(given), os.getcwd(), dict(permit.ALLOWED), io.StringIO()
    folder = os.path.realpath(tempfile.mkdtemp(prefix="ground-example-"))
    try:
        for name, body in world.files.items():
            path = os.path.join(folder, name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
                f.write(body)
        os.chdir(folder)
        permit.reset()
        permit.ALLOWED.update(read=[folder], write=[folder])
        B.WORLD = world
        with contextlib.redirect_stdout(out):
            yield out
    except SystemExit as e:
        raise Failure(f"it ended with exit({e.code})") from None
    except Problem as p:
        if p.code == "permission":
            raise Problem("example", f"{p.message} in an example: it may only touch its own folder", None, "give the function the path as a parameter, and put the file behind `with`") from None
        raise
    finally:
        B.WORLD = None
        permit.ALLOWED.clear()
        permit.ALLOWED.update(allowed)
        os.chdir(back)
        shutil.rmtree(folder, ignore_errors=True)
