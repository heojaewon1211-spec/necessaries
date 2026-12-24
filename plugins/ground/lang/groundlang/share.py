"""Work that several processors do at once.

Python runs one thing at a time, so the program is copied (`fork`): each copy takes the next piece until none is left,
and sends back what it found. What a copy cannot send, or where it fails, is worked out again here, in order: so the
result is always the one of a single processor. GROUND_CORES=1 switches it off."""
import marshal
import os
import sys

from . import builtin as B

PLAIN = {int, float, str, bool, type(None)}
busy = False


def cores():
    said = os.environ.get("GROUND_CORES", "")
    if busy or B.FOREIGN or not hasattr(os, "fork") or sys.platform == "darwin" or said and not said.isdigit():
        return 1  # Python code from elsewhere may have threads, which a copy would lose
    here = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    return min(int(said), 64) if said else min(here, 64)


def held(xs):
    """How often the most used list or map inside xs is held. One that is held elsewhere too is not only a value."""
    most = 0
    for x in xs.values() if xs.__class__ is dict else xs:
        if x.__class__ not in PLAIN:
            if x.__class__ is not list and x.__class__ is not dict:
                raise ValueError
            most = max(most, sys.getrefcount(x), held(x))
    return most


ONCE = held([[]])


def alone(values):
    """Are these only values, so that a copy of them is as good as they are?"""
    try:
        return set(map(type, values)) <= PLAIN or held(values) <= ONCE
    except ValueError:
        return False


def piece(work, xs):
    """(values, notes) of one piece."""
    before, out = dict(B.DOUBTS), None
    B.DOUBTS.clear()
    try:
        out = work(xs)
        return out, dict(B.DOUBTS)
    finally:
        B.DOUBTS.clear()
        B.DOUBTS.update(before)


def copy(work, parts, tickets, back):
    """What a copy does. It never returns."""
    try:
        done = {}
        while True:
            i = os.read(tickets, 1)
            if not i:
                break
            try:
                values, notes = piece(work, parts[i[0]])
                if not alone(values):
                    raise ValueError
                done[i[0]] = marshal.dumps((values, notes))
            except Exception:  # the first process does this piece again, and says what is wrong
                os.read(tickets, 250)  # nobody needs what comes after it
                break
        with open(back, "wb") as f:
            marshal.dump(done, f)
    finally:
        os._exit(0)


def share(work, xs, before):
    """work(xs). `before` is what it gave for the items that came earlier."""
    global busy
    hands = cores()
    if hands < 2 or not alone(before):
        return work(xs)
    count = min(len(xs), hands * 8, 250)
    parts = [xs[len(xs) * i // count:len(xs) * (i + 1) // count] for i in range(count)]
    tickets, put = os.pipe()
    os.write(put, bytes(range(count)))
    os.close(put)
    copies, done, busy = [], {}, True
    try:
        for _ in range(hands - 1):
            back, there = os.pipe()
            try:
                child = os.fork()
            except OSError:  # no room for more
                os.close(back)
                os.close(there)
                break
            if not child:
                copy(work, parts, tickets, there)
            os.close(there)
            copies.append((child, back))
        while True:
            i = os.read(tickets, 1)
            if not i:
                break
            try:
                done[i[0]] = piece(work, parts[i[0]])
            except Exception:
                os.read(tickets, 250)
                break
        for _, back in copies:
            with open(back, "rb", closefd=False) as f:
                try:
                    done.update((i, marshal.loads(d)) for i, d in marshal.load(f).items())
                except (EOFError, ValueError, TypeError):  # it was stopped from outside
                    pass
        out = []
        for i, part in enumerate(parts):
            if i in done:
                out += done[i][0]
                for place, note in done[i][1].items():
                    if len(B.DOUBTS) < 5:
                        B.DOUBTS.setdefault(place, note)
            else:
                out += work(part)
        return out
    finally:
        busy = False
        os.close(tickets)
        for child, back in copies:
            os.close(back)
            try:
                os.kill(child, 9)  # normally it has ended already
            except OSError:
                pass
            os.waitpid(child, 0)
