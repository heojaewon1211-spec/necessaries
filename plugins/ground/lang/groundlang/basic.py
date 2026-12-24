"""The few things that every other file needs. Small, because every start loads it."""


class Lazy:
    """A module that is loaded when first used. Most programs need none of these, and they double the start time."""

    def __init__(self, name):
        self.__dict__["_name"] = name

    def __getattr__(self, attr):
        import importlib
        value = getattr(importlib.import_module(self._name), attr)
        self.__dict__[attr] = value
        return value


class Kind:
    """A declared kind: `[text]`, `text?`, `number 0..100`. Not a tuple, so that nothing mistakes it for a piece of program."""
    __slots__ = ("base", "optional", "item", "low", "high", "form", "choices", "fields", "name", "rules", "quick", "key", "cut")

    def __init__(self, base, optional=False, item=None, low=None, high=None, form=None, choices=None, fields=None, name=None):
        self.base, self.optional, self.item, self.low, self.high = base, optional, item, low, high
        self.form, self.choices, self.fields, self.name = form, choices, fields, name
        self.quick = None  # see `quick` in builtin.py
        self.rules = []   # [line, condition, function, its text]: what must hold between the parts of a map
        self.key = None   # the part that no two items of a list may share
        self.cut = None   # the pattern of the text that the value, or the parts of the map, are read from

    def become(self, other):
        """Take the meaning of a shape, but keep the own `?`."""
        for part in ("base", "item", "low", "high", "form", "choices", "fields", "rules", "key", "cut"):
            setattr(self, part, getattr(other, part))
        self.optional = self.optional or other.optional

    def plain(self):
        """Does the base say everything?"""
        return not (self.optional or self.item or self.form or self.choices or self.fields is not None or self.low is not None or self.high is not None or self.cut)

    def known(self):
        """The kind every value has, or None when it can vary."""
        return None if self.optional or self.base == "any" else self.base


class Problem(Exception):
    """An error with a location and, where possible, the way to fix it."""

    def __init__(self, code, message, line=None, fix=None, file=None):
        super().__init__(message)
        self.code, self.words, self.line, self.help, self.file = code, message, line, fix, file
        self.values = None

    # Both may be functions: most failures are handled by `??`, and then nobody reads what they say.
    @property
    def message(self):
        return self.words() if callable(self.words) else self.words

    @property
    def fix(self):
        return self.help() if callable(self.help) else self.help
