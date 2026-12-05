#!/usr/bin/env python3
"""J3 (the loop-side thread lanes) tests, cut from a REAL crash on Boris's machine: the first
install that write the lane settings (thread_lanes 40, the installer's fleet settings) died at
boot with anyio's NoEventLoopError — cli.run called
anyio.to_thread.current_default_thread_limiter().total_tokens at SYNC boot scope, but on real
anyio the default to-thread limiter is a PER-EVENT-LOOP object that only exists inside a running
loop; the loopback suites stubbed anyio, so the shape was never provable before a real install
ran it. The patch (decomp-vibe-threadfix.patch, ONE file: src/decompnet/app/cli.py) keeps the
setting and its meaning exactly — thread_lanes sizes anyio's default to-thread limiter, the
limiter every to_thread call without its own rides — and moves the sizing into
ThreadLanesASGI, a thin ASGI wrapper around the built app: uvicorn's lifespan probe runs inside
the loop and before the first request, the wrapper sizes the limiter exactly once there, then
steps out of the way. The suite drives the REAL ThreadLanesASGI (the class imported from the
patched cli.py, not a copy) under a fake anyio that enforces the exact guard real anyio raised
(current_default_thread_limiter() outside a running task = RuntimeError), proving: the sync-scope
sizing is gone from the boot block, the sizing really happens inside the loop and exactly once,
the inner app receives scope/receive/send verbatim, an anyio without the knob still forwards
unguarded, the fake's own sync-scope raise is shown (fidelity: it reproduces the install's crash
class), and the roster is untouched. HANDLERS 57, PATCH_GROUPS 16.

Run: python3 tests/test_j3_threadfix.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j3_threadfix.py   # explicit source tree"""
import asyncio
import os
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    sys.exit("run ./build-vibe.sh first, or set DECOMP_SRC to the patched source tree's src")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


class _Limiter:
    def __init__(self):
        self.total_tokens = 40


class _FakeAnyIO:
    """The guard real anyio raised on the install, kept honest: the limiter only exists for a
    running task. The wrapper is sized on the loop exactly because of this shape."""

    def __init__(self):
        self.limiter, self.sizes = _Limiter(), 0

    def install(self):
        mod = types.ModuleType("anyio")
        fake = self
        to_thread = types.ModuleType("anyio.to_thread")

        def current_default_thread_limiter():
            if asyncio.current_task() is None:
                raise RuntimeError("Not currently running on any asynchronous event loop")
            fake.sizes += 1
            return fake.limiter

        to_thread.current_default_thread_limiter = current_default_thread_limiter
        mod.to_thread = to_thread
        sys.modules["anyio"] = mod
        sys.modules["anyio.to_thread"] = to_thread


class _Inner:
    """The app the wrapper must never change: it records exactly what reached it."""

    def __init__(self):
        self.calls = []

    async def __call__(self, scope, receive, send):
        self.calls.append((scope, receive, send))


def stub_modules():
    sys.path.insert(0, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def main() -> int:
    src = find_src()
    sys.path.insert(0, str(src))
    stub_modules()
    from decompnet.app import cli  # the real module: the class under test is the shipped one

    # -- 1. the boot block no longer sizes at sync scope; the wrap is the single wiring line --
    cli_text = (src / "decompnet" / "app" / "cli.py").read_text()
    check("the sync-scope sizing is gone from cli.py, the wrap token sits in its place",
          "anyio.to_thread.current_default_thread_limiter().total_tokens = thread_lanes" not in cli_text
          and "app = ThreadLanesASGI(app, thread_lanes)" in cli_text
          and "lanes(boot_settings, \"thread_lanes\", 40)" in cli_text)

    # -- 2. the real wrapper sizes the limiter INSIDE the loop, exactly once, forwarding verbatim --
    fake = _FakeAnyIO()
    fake.install()
    inner = _Inner()
    wrap = cli.ThreadLanesASGI(inner, 7)
    scope, recv, send = {"type": "lifespan"}, object(), object()
    asyncio.run(wrap(scope, recv, send))
    asyncio.run(wrap({"type": "http"}, recv, send))
    check("inside the running loop the limiter is sized to thread_lanes once, second call untouched",
          fake.limiter.total_tokens == 7 and fake.sizes == 1, f"tokens={fake.limiter.total_tokens} sizes={fake.sizes}")
    check("the inner app receives scope/receive/send verbatim, one forward per call",
          inner.calls == [(scope, recv, send), ({"type": "http"}, recv, send)],
          f"calls={[c[0] for c in inner.calls]}")

    # -- 3. the crash class the fix exists for: the same call outside a loop still raises --
    fake2 = _FakeAnyIO()
    fake2.install()
    try:
        sys.modules["anyio"].to_thread.current_default_thread_limiter()
        raised = ""
    except RuntimeError as e:
        raised = str(e)
    check("the fake keeps the real guard: the call at sync scope raises the install's crash class",
          bool(raised) and "event loop" in raised, f"raised={raised!r}")  # the exact family real anyio raised

    # -- 4. an anyio without the knob: never a crash, the app still forwards --
    bare = types.ModuleType("anyio")
    bare.to_thread = types.ModuleType("anyio.to_thread")  # no current_default_thread_limiter at all
    sys.modules["anyio"] = bare
    inner2 = _Inner()
    wrap2 = cli.ThreadLanesASGI(inner2, 9)
    asyncio.run(wrap2({"type": "lifespan"}, "r", "s"))
    check("an anyio without the knob stays honest: no crash, the forward happens",
          inner2.calls == [({"type": "lifespan"}, "r", "s")])

    # -- 5. the class carries the evidence in itself --
    check("ThreadLanesASGI's docstring names the crash and the per-loop shape",
          "NoEventLoopError" in cli.ThreadLanesASGI.__doc__ and "PER-EVENT-LOOP" in cli.ThreadLanesASGI.__doc__)

    # -- 6. roster unchanged: a bugfix, not a tool --
    roster = roster_counts(src)
    check("roster stands at 57 handlers, 16 patch groups", roster == (57, 16), f"roster={roster}")
    return finish()


def roster_counts(src: Path) -> tuple[int, int]:
    sys.path.insert(0, str(Path(__file__).parent))
    import _stubs  # noqa: F401
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402
    return len(tools.HANDLERS), len(patchset.PATCH_GROUPS)


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
