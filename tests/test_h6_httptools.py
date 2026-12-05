#!/usr/bin/env python3
"""H6 (the fast server pair, decomp-vibe-httptools.patch) tests: the app's uvicorn server is told
its parser and event loop by NAME instead of being left to the silent "auto" — which already
picked the same pair when the wheels were in, but nobody could see that: the app keeps uvicorn's
logger at WARNING, so its naming never printed. server_pair() probes httptools (the C HTTP
parser) and uvloop (the C event loop) — already imported or find_spec-visible — and returns the
honest fallback h11/asyncio otherwise, never a crash. The pair is named to uvicorn.Config, on
the boot log and the boot print (whose tail says exactly which wheels to install when the fast
pair is missing), --check reports it before any install, and the installer adds the wheels as
optional extras in both the uv and pip paths, falling back to the plain install honestly when
they fail. One file in the tree (cli.py) plus the package's build-vibe.sh; no new tools, no
roster change.

Run:  python3 tests/test_h6_httptools.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h6_httptools.py   # explicit source tree"""
import importlib.util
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


def stub_modules():
    """The suites' stub bank plus the mcp/anyio shape — enough to import cli with the tree's real code."""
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


def have(name: str) -> bool:
    return name in sys.modules or importlib.util.find_spec(name) is not None


def main():
    src = find_src()
    print(f"patched source: {src}", flush=True)
    cli_py = src / "decompnet" / "app" / "cli.py"
    sys.path.insert(0, str(src))
    stub_modules()
    from decompnet.app.cli import server_config, server_pair  # noqa: E402

    # -- 1. honest fallback: the pair equals an independent probe; h11 iff httptools missing, asyncio iff uvloop missing --
    print(".. check 1", flush=True)
    probe = ("httptools" if have("httptools") else "h11",
             "uvloop" if have("uvloop") else "asyncio")
    got = server_pair()
    check("honest fallback: the pair matches an independent find_spec probe, never a crash",
          got == probe and got[0] == ("httptools" if have("httptools") else "h11")
          and got[1] == ("uvloop" if have("uvloop") else "asyncio"),
          f"got={got} probe={probe}")

    # -- 2. injected wheels: sys.modules wins, so the fast pair is reported where it is importable --
    print(".. check 2", flush=True)
    sys.modules["httptools"] = types.ModuleType("httptools")
    sys.modules["uvloop"] = types.ModuleType("uvloop")
    try:
        check("injected httptools/uvloop modules make the fast pair",
              server_pair() == ("httptools", "uvloop"), f"got={server_pair()}")

        # -- 3. half pair: one wheel dropped falls back on its own side only --
        print(".. check 3", flush=True)
        del sys.modules["httptools"]
        check("half pair: httptools gone, uvloop kept -> h11 parser, uvloop loop",
              server_pair() == ("h11", "uvloop"), f"got={server_pair()}")
    finally:
        sys.modules.pop("httptools", None)
        sys.modules.pop("uvloop", None)

    # -- 4. server_config names the pair to uvicorn (the old call left http/loop to silent "auto") --
    print(".. check 4", flush=True)
    recorded = []

    class _Config:
        def __init__(self, app, **kw):
            kw["app"] = app
            recorded.append(kw)

    sys.modules["uvicorn"] = types.SimpleNamespace(Config=_Config)
    try:
        server_config("APP-SENTINEL")
        shape = recorded[-1]
        check("server_config passes the named pair: app/log_config/access_log unchanged, http and loop named",
              shape == {"app": "APP-SENTINEL", "log_config": None, "access_log": False,
                        "http": probe[0], "loop": probe[1]},
              f"kwargs={shape}")
        sys.modules["httptools"] = types.ModuleType("httptools")
        sys.modules["uvloop"] = types.ModuleType("uvloop")
        server_config("APP-SENTINEL")
        check("server_config with both wheels importable names httptools/uvloop to uvicorn",
              recorded[-1] == {"app": "APP-SENTINEL", "log_config": None, "access_log": False,
                              "http": "httptools", "loop": "uvloop"},
              f"kwargs={recorded[-1]}")
        del sys.modules["httptools"]
        del sys.modules["uvloop"]
        server_config("APP-SENTINEL")
        check("server_config honest again after the wheels leave scope",
              recorded[-1]["http"] == probe[0] and recorded[-1]["loop"] == probe[1],
              f"kwargs={recorded[-1]}")
    finally:
        sys.modules.pop("uvicorn", None)
        sys.modules.pop("httptools", None)
        sys.modules.pop("uvloop", None)

    # -- 5. wiring: cli.py carries the pair, the boot log line and the boot print with its fallback tail --
    print(".. check 5", flush=True)
    text = cli_py.read_text()
    tokens = [
        'def server_pair() -> tuple[str, str]:',
        'return ("httptools" if have("httptools") else "h11", "uvloop" if have("uvloop") else "asyncio")',
        'http_impl, loop_impl = server_pair()',
        'uvicorn.Config(app, log_config=None, access_log=False, http=http_impl, loop=loop_impl)',
        'log.info("server: %s parser, %s loop", http_impl, loop_impl)',
        'print(f"server: {http_impl} parser, {loop_impl} loop"',
        'the httptools/uvloop wheels are missing: pip install httptools uvloop gives the faster pair',
    ]
    missing = [t for t in tokens if t not in text]
    check("wiring: the pair, the named Config call, the boot log line and the fallback tail are in cli.py",
          not missing and text.count("http_impl, loop_impl = server_pair()") == 2,
          f"missing={missing}")

    # -- 6. the package's build-vibe.sh: --check reports the pair, the installer tries the wheels with a fallback --
    print(".. check 6", flush=True)
    sh = (HERE.parent / "build-vibe.sh").read_text()
    sh_tokens = [
        'import importlib.util',
        'print("   server pair: " + _http + " parser + " + _loop + " loop"',
        '--with httptools --with uvloop',
        'uv tool install --force --python 3.12 "$BUILD"',
        'python3 -m pip install --user "$BUILD" httptools uvloop',
        'the app runs h11/asyncio, the honest fallback',
        'decomp-vibe-pool.patch decomp-vibe-httptools.patch',  # wired directly after pool (later slots append after it)
    ]
    sh_missing = [t for t in sh_tokens if t not in sh]
    check("build-vibe.sh: the --check server-pair line, the uv/pip wheel extras, the honest fallback, the patch wired after pool",
          not sh_missing, f"missing={sh_missing}")

    # -- 7. roster unchanged, no new tools --
    print(".. check 7", flush=True)
    roster = roster_counts(src)
    check("roster stands at 57 handlers, 16 patch groups (H6 itself changed nothing)",
          roster == (57, 16), f"roster={roster}")

    return finish()


def roster_counts(src: Path) -> tuple[int, int]:
    """HANDLERS and PATCH_GROUPS straight from the patched tree (third-party imports stubbed)."""
    sys.path.insert(0, str(Path(__file__).parent))
    import types

    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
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
