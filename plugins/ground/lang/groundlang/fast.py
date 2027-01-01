"""Runs the parts that native.py translated to Blood: builds the library when a program takes long enough
to deserve it, loads it on the next occasion, and gives every part to whoever is faster, the library or Python."""
import sys
from time import perf_counter as clock

BIG = 2 ** 63
ROOM = 1 << 20    # words for an answer; they take memory only when they are written
GAIN = 15         # machine code is at least this many times as fast as Python
SHORT = 0.02      # seconds; a program that takes less is not worth a library


# -- values as words
def writer(kind):
    """A function that appends a value of this kind to an array of words. It raises when the value is of another kind."""
    if kind == "I":
        def put(out, v):
            if v.__class__ is not int:
                raise TypeError
            out.append(v)
    elif kind == "B":
        def put(out, v):
            if v.__class__ is not bool:
                raise TypeError
            out.append(v)
    elif kind == "F":
        def put(out, v):
            if v.__class__ is not float:
                raise TypeError
            out.frombytes(array("d", (v,)).tobytes())
    else:
        item, plain = kind[1], {"I": int, "B": bool, "F": float}.get(kind[1])
        if plain:
            only = {plain}

            def put(out, v):
                if v.__class__ is not list or v and set(map(type, v)) != only:
                    raise TypeError
                out.append(len(v))
                if plain is float:
                    out.frombytes(array("d", v).tobytes())
                else:
                    out.extend(v)
        else:
            inner = writer(item)

            def put(out, v):
                if v.__class__ is not list:
                    raise TypeError
                out.append(len(v))
                for x in v:
                    inner(out, x)
    return put


def reader(kind):
    """A function (words, position) -> (value, next position)."""
    if kind == "I":
        return lambda w, p: (w[p], p + 1)
    if kind == "B":
        return lambda w, p: (w[p] != 0, p + 1)
    if kind == "F":
        return lambda w, p: (array("d", w[p:p + 1].tobytes())[0], p + 1)
    item = kind[1]
    if item == "I":
        return lambda w, p: (w[p + 1:p + 1 + w[p]].tolist(), p + 1 + w[p])
    if item == "B":
        return lambda w, p: (list(map(bool, w[p + 1:p + 1 + w[p]])), p + 1 + w[p])
    if item == "F":
        return lambda w, p: (array("d", w[p + 1:p + 1 + w[p]].tobytes()).tolist(), p + 1 + w[p])
    inner = reader(item)

    def get(w, p):
        out, n = [], w[p]
        p += 1
        for _ in range(n):
            x, p = inner(w, p)
            out.append(x)
        return out, p
    return get


class Library:
    def __init__(self, path):
        global array
        from array import array
        import _ctypes

        class Whole(_ctypes._SimpleCData):
            _type_ = "q"

        class Real(_ctypes._SimpleCData):
            _type_ = "d"

        class Place(_ctypes._SimpleCData):
            _type_ = "P"
        self.Whole, self.Real, self.Place, self.ctypes = Whole, Real, Place, _ctypes
        self.handle = _ctypes.dlopen(path, 0)
        self.trap = self.find("blood_last_trap_code", [], Whole)
        times = []
        for _ in range(5):
            t = clock()
            self.trap()
            times.append(clock() - t)
        self.base = 2 * min(times)  # what a call costs
        try:
            import _signal
            if _signal.getsignal(_signal.SIGINT) is _signal.default_int_handler:
                _signal.signal(_signal.SIGINT, _signal.SIG_DFL)  # machine code cannot be interrupted by Python
        except (ImportError, ValueError):
            pass

    def find(self, name, takes, gives):
        class Call(self.ctypes.CFuncPtr):
            _flags_, _restype_ = self.ctypes.FUNCFLAG_CDECL, gives
        f = Call(self.ctypes.dlsym(self.handle, name))
        f.argtypes = takes
        return f

    def part(self, number, scalar, ins, outs, statement):
        """The function that stands for a part: (the same in Python, its values...) -> the result.
        For a statement the first argument is None, and None is the answer when Python must do it."""
        trap, base, skip, wait = self.trap, self.base, 0, 1

        def other(slow, args):
            nonlocal skip, wait
            skip = wait
            wait = min(wait * 4, 1 << 20)
            return slow and slow(*args)
        if scalar:
            f = self.find(f"g_{number}", [self.Real if k == "F" else self.Whole for k in ins], self.Real if outs[0] == "F" else self.Whole)
            kinds, truth = [{"I": int, "B": bool, "F": float}[k] for k in ins], outs[0] == "B"

            def run(slow, *args):
                nonlocal skip, wait
                if skip:
                    skip -= 1
                    return slow and slow(*args)
                for a, k in zip(args, kinds):
                    if a.__class__ is not k or k is int and not -BIG <= a < BIG:
                        return other(slow, args)
                t = clock()
                r = f(*args)
                if trap():
                    return other(slow, args)
                if clock() - t < 1.2 * base:
                    skip, wait = wait, min(wait * 4, 1 << 20)
                else:
                    wait = 1
                if truth:
                    r = r != 0
                return (r,) if statement else r
            return run
        f = self.find(f"g_{number}", [self.Place, self.Whole, self.Place, self.Whole], self.Whole)
        puts, gets = list(map(writer, ins)), list(map(reader, outs))

        def run(slow, *args):
            nonlocal skip, wait
            if skip:
                skip -= 1
                return slow and slow(*args)
            start, words, room = clock(), array("q"), ROOM if any(k.__class__ is not str for k in outs) else len(outs)
            try:
                for put, a in zip(puts, args):
                    put(words, a)
            except (TypeError, OverflowError):
                return other(slow, args)
            while True:
                answer = bytearray(8 * room)
                view = memoryview(answer)
                place = (Byte * len(answer)).from_buffer(answer)
                begin = clock()
                n = f(words.buffer_info()[0], len(words), addressof(place), room)
                code, end = trap(), clock()
                del place
                if code:
                    return other(slow, args)
                if n <= room:
                    break
                room = n
            got, out, p = array("q"), [], 0
            got.frombytes(view[:8 * n])
            for get in gets:
                v, p = get(got, p)
                out.append(v)
            work = end - begin - base - 6e-9 * (len(words) + n)  # without reading and writing the lists
            if GAIN * work < clock() - start:
                skip, wait = wait, min(wait * 4, 1 << 20)
            else:
                wait = 1
            return out if statement else out[0]
        Byte, addressof = type("Byte", (self.ctypes._SimpleCData,), {"_type_": "B"}), self.ctypes.addressof
        return run


class Parts:
    """The parts of one program. `space` is where its Python code finds them."""

    def __init__(self, tool, room, name, source, pieces):
        self.tool, self.room, self.name, self.source, self.pieces = tool, room, name, source, pieces
        self.start, self.asked, self.ready = clock(), False, False

    def place(self, space):
        self.space = space
        if not self.load():
            self.next = self.start + SHORT
            for n in range(len(self.pieces)):
                space[f"_n{n}"] = self.early(n)

    def load(self):
        path = f"{self.room}/{self.name}.so"
        try:
            lib = Library(path)
            made = [lib.part(n, *p) for n, p in enumerate(self.pieces)]
        except (OSError, ImportError, ValueError, AttributeError):
            return False
        for n, run in enumerate(made):
            self.space[f"_n{n}"] = run
        self.ready = True
        return True

    def early(self, n):
        """Stands for a part until there is a library."""
        def run(slow, *args):
            now = clock()
            if now > self.next:
                self.next = now + 0.02
                if not self.asked:
                    self.build()
                elif self.load():
                    return self.space[f"_n{n}"](slow, *args)
            return slow and slow(*args)
        return run

    def end(self):
        """After the program: was it slow enough to have a library next time?"""
        if not self.ready and not self.asked and clock() - self.start > SHORT:
            self.build()

    def build(self, wait=False):
        """Blood works beside the program, and the finished library appears in the cache at once."""
        import os
        import subprocess
        self.asked = True
        base = f"{self.room}/{self.name}"
        if os.path.exists(base + ".no") and not wait:
            return None  # it did not work the last time
        folder = f"{base}.{os.getpid()}"
        try:
            os.makedirs(folder, 0o700)
            with open(folder + "/package.blood", "w", encoding="utf-8") as f:
                f.write('Package {\n    name: "ground"\n    version: "0.1.0"\n    ffi: Ffi { symbols: ["g_*"] }\n}\n')
            with open(folder + "/main.blood", "w", encoding="utf-8") as f:
                f.write(self.source)
            script = 'cd "$2" && "$1" build ground --emit cdylib -o "$2/out.so" >"$2/log" 2>&1 && mv "$2/out.so" "$3.so" || cp "$2/log" "$3.no"; cd /; rm -rf "$2"'
            job = subprocess.Popen(["/bin/sh", "-c", script, "sh", self.tool, folder, base], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            job.returncode = None if wait else 0  # nobody waits for it
            return job.wait() if wait else None
        except OSError:
            return None
