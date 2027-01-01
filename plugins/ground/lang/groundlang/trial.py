"""Tries to break the `ensures` promises of pure functions. This is testing, not proof: it can find a
counterexample, and says how much it tried when it finds none. Small ranges of whole numbers are tried completely."""
import copy
import itertools
import random
import time

from .builtin import Failure, allowed, kind, text
from .check import OWN, returns
from .machine import strip
from .syntax import Kind, Problem

TRIES, SECONDS, ALL = 300, 1.0, 5000


def numbers(spec, r):
    low, high = spec.low, spec.high
    a, b = (low if low is not None else (high or 0) - 1000), (high if high is not None else (low or 0) + 1000)
    pool = [x for x in (0, 1, 2, -1, 3, 10, 100, 0.5, -2.5, 99.99, a, b, (a + b) / 2) if a <= x <= b]
    return r.choice(pool) if r.random() < 0.6 else r.randint(int(a), int(b)) if int(b) >= int(a) >= a and r.random() < 0.8 else min(b, max(a, round(r.uniform(a, b), 2)))


def value(spec, seen, r, depth=0):
    """A value of the declared kind, or one like those the examples use. Raises LookupError when there is nothing to go by."""
    if spec is not None and spec.optional and r.random() < 0.15:
        return None
    if spec is not None and spec.fields is not None and depth < 6:
        maps = [x for x in seen if isinstance(x, dict)]
        for _ in range(20):
            made = {k: value(f, [m[k] for m in maps if k in m], r, depth + 1) for k, f in spec.fields.items()}
            if all(rule[2](made) is True for rule in spec.rules):
                break
        return made
    if spec is not None and spec.choices:
        return r.choice(spec.choices)
    if spec is not None and spec.form == "date":
        return r.choice(["2024-02-29", "2026-12-31", "1999-01-01"] + [x for x in seen if isinstance(x, str)])
    if spec is not None and spec.form and spec.form[0] == "'":
        fits = [x for x in seen if isinstance(x, str) and allowed(x, spec)]
        if not fits:
            raise LookupError
        return r.choice(fits)
    if spec is not None and spec.form == "time":
        return r.choice(["00:00", "23:59", "09:05"] + [x for x in seen if isinstance(x, str)])
    if spec is None or spec.base in ("any", "map", "function") or spec.base == "list" and not spec.item:
        if not seen:
            raise LookupError
        like = copy.deepcopy(r.choice(seen)) if kind(seen[0]) != "function" else r.choice(seen)
        if spec is None and kind(like) in ("number", "text"):
            return value(Kind(kind(like)), seen, r, depth)
        if isinstance(like, list) and like and r.random() < 0.7:
            return [copy.deepcopy(r.choice(like)) for _ in range(r.randint(0, 6))]
        return like
    if spec.base == "number":
        n = numbers(spec, r)
        return n if spec.form != "int" else max(int(-(-spec.low // 1)) if spec.low is not None else int(n), int(n))
    if spec.base == "bool":
        return r.random() < 0.5
    if spec.base == "text":
        known = [x for x in seen if isinstance(x, str)] or ["a"]
        s = r.choice(known)
        return r.choice(["", " ", "a", "0", "-1", "é", s, s, s + s, s[1:], s[:-1], " " + s, s.upper(), "".join(r.sample(s, len(s)))])
    inner = [y for x in seen if isinstance(x, list) for y in x]
    items = [value(spec.item, inner, r, depth + 1) for _ in range(r.choice([0, 1, 1, 2, 2, 3, 5, 8]))]
    if spec.key:
        return list({text(x[spec.key]): x for x in items}.values())
    return items + items[:1] if items and r.random() < 0.3 else items


def exact(spec):
    """Are inputs of this kind completely described, so that breaking on one is a fault?"""
    return spec is not None and (spec.base in ("number", "text", "bool") or spec.base == "list" and exact(spec.item) or spec.fields is not None and all(map(exact, spec.fields.values())))


def whole(specs):
    """Every combination of whole numbers when all parameters are small ranges, else None."""
    size = 1
    for s in specs:
        if s is None or s.base != "number" or s.optional or s.low is None or s.high is None:
            return None
        size *= int(s.high) - int(-(-s.low // 1)) + 1
    return itertools.product(*(range(int(-(-s.low // 1)), int(s.high) + 1) for s in specs)) if 0 < size <= ALL else None


def smaller(v, spec=None):
    """Simpler values of the same kind, the simplest first. Those outside the limits are refused when they are tried."""
    if v.__class__ is bool:
        return [False] if v else []
    if isinstance(v, (int, float)):
        low = spec.low if spec is not None and spec.low is not None else 0
        gap = int(v - low)
        near = [low, 0, 1, *(v - int(gap / 2 ** n) for n in range(1, abs(gap).bit_length() + 1)), int(v)]  # half the way, a quarter, down to one step
        return [x for i, x in enumerate(near) if (abs(x - low), x < 0, x != int(x)) < (abs(v - low), v < 0, v != int(v)) and x not in near[:i]]
    if isinstance(v, str):
        return list(dict.fromkeys(["", v[:len(v) // 2], v[len(v) // 2:], *(v[:i] + v[i + 1:] for i in range(min(len(v), 20)))])) if v else []
    if isinstance(v, list):
        item = spec.item if spec is not None else None
        return [[], v[:len(v) // 2], v[len(v) // 2:]][:3 if len(v) > 1 else len(v)] + [v[:i] + v[i + 1:] for i in range(min(len(v), 20))] + [v[:i] + [x] + v[i + 1:] for i in range(min(len(v), 20)) for x in smaller(v[i], item)]
    if isinstance(v, dict):
        fields = (spec.fields if spec is not None else None) or {}
        return [{**v, k: x} for k in v for x in smaller(v[k], fields.get(k))]
    return []


def shrink(args, specs, broken):
    """Make a failing input as small as it gets: try simpler ones as long as they fail too."""
    until, going = time.monotonic() + 0.5, True
    found = broken(args)
    while going:
        going = False
        for i, v in enumerate(args):
            for x in smaller(v, specs[i]):
                if time.monotonic() > until:
                    return args, found
                new = args[:i] + [x] + args[i + 1:]
                p = broken(new)
                if p:
                    args, found, going = new, p, True
                    break
            if going:
                break
    return args, found


def attack(f, unit, machine):
    """(tries, inputs refused, complete?, Problem or None); None when the function promises nothing or cannot be tried."""
    if f.effect or not f.specs or not any(len(s) > 3 for s in returns(f.body)):
        return None
    seen = [[] for _ in f.specs]
    for _, call, *_ in f.examples:
        if call[0] == "call" and call[2][0] == "name" and call[2][2] == f.name:
            for i, a in enumerate(call[3][:len(seen)]):
                try:
                    if a[0] != "named":
                        seen[i].append(strip(machine.expr(a, unit)(dict(unit.globals)))[0])
                except Problem:
                    pass
    specs, r = [s for _, s, _ in f.specs], random.Random(f.name)
    every = whole(specs)

    def some():
        for _ in range(TRIES):
            yield [value(s, v, r) for s, v in zip(specs, seen)]
    tried = refused = 0

    def breaks(args):
        """The problem that these arguments cause, if it is one that counts."""
        try:
            machine.call(f, copy.deepcopy(list(args)))
        except Failure:
            raise
        except Problem as p:
            if p.code == "ensures" or p.code != "limit" and all(map(exact, specs)):
                return p
        return None

    def again(args):
        try:
            return breaks(args)
        except Failure:
            return None
    worst, until = None, time.monotonic() + SECONDS
    try:
        for args in every or some():
            tried += 1
            try:
                p = breaks(args)
                if p and (worst is None or len(repr(args)) < len(repr(worst[0]))):
                    worst = list(args), p
            except Failure:
                refused += 1
            if time.monotonic() > until:
                every = None
                break
    except LookupError:
        return None
    if worst:
        name = f.name.replace(OWN, "")
        args, p = shrink(worst[0], specs, again)
        p = p or worst[1]
        shown = ", ".join(text(a) if not isinstance(a, str) else '"' + a.replace("\n", "\\n") + '"' for a in args)
        return tried, refused, False, Problem(p.code, f"`{name}({shown})`: {p.message}", p.line or f.line, p.fix, p.file or unit)
    return tried, refused, every is not None, None
