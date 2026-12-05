"""Stub the third-party packages decompdecomp needs at import time (httpx, capstone, pyelftools), so the E1
network tests run stdlib-only. Constants become unique placeholders; classes/calls become permissive dummies.
Nothing here is ever called in the tests below: only module import has to succeed."""
import sys
import types


class _Anything:
    """A stand-in for any object; every attribute and call yields another."""
    def __init__(self, *a, **kw):
        pass

    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)
        return _anything

    def __call__(self, *a, **kw):
        return _anything

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False

    def __contains__(self, item):
        return False


_anything = _Anything()


class _Const:
    """A named placeholder for library constants (hashable, comparable)."""
    __slots__ = ("name",)

    def __init__(self, name):
        self.name = name

    def __call__(self, *a, **kw):
        return _anything

    def __repr__(self):
        return f"<stub {self.name}>"

    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)
        return _Const(self.name + "." + item)

    def __int__(self):
        return 0

    def __index__(self):
        return 0

    def __eq__(self, other):
        return isinstance(other, _Const) and other.name == self.name

    def __hash__(self):
        return hash(self.name)

    def __or__(self, other):
        return self

    def __ror__(self, other):
        return self

    def __and__(self, other):
        return self

    def __rand__(self, other):
        return self

    def __add__(self, other):
        return self

    def __radd__(self, other):
        return self

    def __sub__(self, other):
        return self

    def __rsub__(self, other):
        return self

    def __lshift__(self, other):
        return self

    def __rlshift__(self, other):
        return self

    def __rshift__(self, other):
        return self

    def __rrshift__(self, other):
        return self


class _StubModule(types.ModuleType):
    def __getattr__(self, item):
        if item.startswith("__"):
            raise AttributeError(item)
        value = _Const(item)
        setattr(self, item, value)
        return value


def _ensure(name: str):
    """Use the real module when it is importable (a machine with decompdecomp's dependencies), and only fall
    back to a stub otherwise (a bare sandbox): the tests exercise the app's own code either way."""
    if name in sys.modules:
        return
    try:
        importlib.import_module(name)
    except Exception:
        mod = _StubModule(name)
        mod.__path__ = []
        sys.modules[name] = mod


import importlib  # noqa: E402  (kept next to its first use)

# (a real package keeps its own __path__: emptying it, or stubbing a submodule the real one already has, broke
# every later import in the same run — a test that read a real ELF after these stubs saw nothing)
for _name in ("httpx", "capstone", "elftools", "elftools.elf", "elftools.elf.elffile",
              "elftools.elf.relocation", "elftools.elf.sections", "rabbitizer"):
    _ensure(_name)
