"""ground python: the program as Python. To read, or as one file that runs wherever Python 3.9 is."""
import base64
import io
import os
import sys
import zipfile

from .basic import Problem

LOADER = '''
# How to run it: python {name} [--allow-...] [ARGS]      Nothing else has to be installed.
import base64, io, os, sys, tempfile, zipfile

PROGRAM = {main!r}
LIBRARY = """
{library}
"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="ground-") as room:
        zipfile.ZipFile(io.BytesIO(base64.b64decode(LIBRARY))).extractall(room)
        sys.path.insert(0, room)
        os.environ["GROUND_CACHE"] = "off"
        from groundlang.cli import main
        allowed = [a for a in sys.argv[1:] if a.startswith("--allow-")]
        code = main(["run", *allowed, os.path.join(room, "program", PROGRAM), *[a for a in sys.argv[1:] if a not in allowed]])
        sys.stdout.flush()
    sys.exit(code)
'''


def show(unit):
    """The Python that Ground really runs, under the lines it comes from."""
    from .cli import family, uses_guess
    from .compiler import Compiler
    if any(uses_guess(u.body) for u in family(unit)):
        raise_(Problem("option", "a program with `guess` is followed step by step and has no Python form", None, "ground python FILE OUT.py still makes a file that runs"))
    compiled = Compiler(unit)
    compiled.load()
    last = None
    for n, (code, (u, line)) in enumerate(zip(compiled.code, compiled.lines)):
        if code.strip() == "pass" and compiled.code[n + 1:][:1] and compiled.code[n + 1].startswith(code.replace("pass", "for ")):
            continue  # a place that the compiler kept free
        if (u, line) != last and line and line <= len(u.lines):
            print(f"{' ' * (len(code) - len(code.lstrip()))}# {u.lines[line - 1].strip()}")
        last = u, line
        print(code)
    return 0


def raise_(problem):
    from .cli import Stop
    raise Stop([problem])


def write(unit, out):
    from .cli import family
    if not out.endswith(".py"):
        raise_(Problem("option", f"the file to write must end in .py, got {out}", None, "ground python FILE.gnd OUT.py"))
    if os.path.exists(out):
        with open(out, encoding="utf-8", errors="replace") as f:
            if not f.readline().startswith("# Made by Ground"):
                raise_(Problem("option", f"{out} is there already and was not made by Ground", None, "choose another name"))
    here, units = os.path.dirname(os.path.abspath(__file__)), family(unit)
    top = os.path.commonpath([os.path.dirname(os.path.abspath(u.path)) for u in units])
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(os.listdir(here)):
            if name.endswith(".py"):
                with open(os.path.join(here, name), encoding="utf-8") as f:
                    z.writestr(zipfile.ZipInfo("groundlang/" + name), f.read(), zipfile.ZIP_DEFLATED)
        for u in units:
            z.writestr(zipfile.ZipInfo("program/" + os.path.relpath(os.path.abspath(u.path), top).replace(os.sep, "/")), u.src, zipfile.ZIP_DEFLATED)
    text = "# Made by Ground from this program. Change the program and make the file again, rather than changing this.\n#\n"
    text += "".join(f"#   {line}".rstrip() + "\n" for u in units for line in u.lines)
    text += LOADER.format(name=os.path.basename(out), main=os.path.relpath(os.path.abspath(unit.path), top).replace(os.sep, "/"), library=base64.encodebytes(data.getvalue()).decode().strip())
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    print(f"{out}: {len(text) // 1024} KB, run it with: python {out}")
    return 0
