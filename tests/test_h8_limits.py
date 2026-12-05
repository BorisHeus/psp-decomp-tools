#!/usr/bin/env python3
"""H8 (limiters sized, not guessed, decomp-vibe-limits.patch) tests: the three lane constants
picked before the fleet existed — HEAVY_TOOLS' CapacityLimiter(16), the GUI call limiter's 50,
anyio's default to-thread 40 — become settings-backed with today's defaults IDENTICAL when the
keys are unset (heavy_lanes, gui_lanes, thread_lanes, one key each), and the boot log names the
numbers the app chose with the worker count it remembered. support.lanes() is the one shared
lookup: unset, zero, negative or mangled all fall back to the default honestly (nobody can break
the fleet by typoing settings.json), and the limiters stay sized at build/boot — a change wants
an app restart, which the docstrings say out loud. The GUI's limiter follows gui_lanes, the MCP
build passes its settings into build_mcp so the heavy lanes follow heavy_lanes, and cli.run
wraps the built app in ThreadLanesASGI so thread_lanes retunes anyio's default thread limiter
on the loop that serves it (the tools' light calls ride it; J3/threadfix moved the sizing off the
sync boot scope, where real anyio raised NoEventLoopError). No new tools; roster unchanged.

Run:  python3 tests/test_h8_limits.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h8_limits.py   # explicit source tree"""
import json
import os
import sys
import tempfile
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
    """The suites' stub bank plus the mcp/anyio shape — enough to load the app's light modules."""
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


def write_settings(tmp: Path, data) -> Path:
    p = tmp / "settings.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def main():
    src = find_src()
    print(f"patched source: {src}", flush=True)
    sys.path.insert(0, str(src))
    stub_modules()
    from decompnet.app.support import Settings, lanes  # noqa: E402

    tmp = Path(tempfile.mkdtemp(prefix="vibe-h8-test-"))

    # -- 1. lanes(): today's default when unset, the settings value when usable, never a crash --
    print(".. check 1", flush=True)
    s = Settings(write_settings(tmp, {"heavy_lanes": 4}))
    results = [
        lanes(s, "heavy_lanes", 16) == 4,          # set: the value
        lanes(s, "gui_lanes", 50) == 50,           # unset: the default
        lanes(s, "thread_lanes", 40) == 40,        # unset: the default
        lanes(None, "heavy_lanes", 16) == 16,      # no settings at all: the default
    ]
    check("lanes() follows the key when set, today's default when unset or settings-less",
          all(results), f"results={results}")

    # -- 2. lanes() is typo-proof: zero, negative, mangled, empty all fall back honestly --
    print(".. check 2", flush=True)
    s2 = Settings(write_settings(tmp, {"heavy_lanes": 0, "gui_lanes": -3, "thread_lanes": "many"}))
    safe = [
        lanes(s2, "heavy_lanes", 16) == 16,   # zero: unusable
        lanes(s2, "gui_lanes", 50) == 50,     # negative: unusable
        lanes(s2, "thread_lanes", 40) == 40,  # mangled: unusable
    ]
    s3 = Settings(tmp / "never-written.json")
    check("lanes() never takes a broken value: zero, negative, mangled, missing file all default",
          all(safe) and lanes(s3, "heavy_lanes", 16) == 16, f"safe={safe}")

    # -- 3. a mangled settings.json reads as empty (the Settings contract), so lanes stays honest --
    print(".. check 3", flush=True)
    bad = tmp / "bad.json"
    bad.write_text("{not json at all", encoding="utf-8")
    check("Settings over a mangled file reads as empty-normalized and lanes defaults",
          Settings(bad).data.get("endpoints") == [] and lanes(Settings(bad), "gui_lanes", 50) == 50)

    # -- 4. strings that ARE numbers take effect (the settings file is hand-edited) --
    print(".. check 4", flush=True)
    s4 = Settings(write_settings(tmp, {"heavy_lanes": "24"}))
    check("a hand-edited numeric string retunes the lane",
          lanes(s4, "heavy_lanes", 16) == 24, f"got={lanes(s4, 'heavy_lanes', 16)}")

    # -- 5. tools.py wiring: build_mcp takes the settings, the heavy limiter names its key --
    print(".. check 5", flush=True)
    tools_text = (src / "decompnet" / "app" / "tools.py").read_text()
    t_tokens = [
        'def build_mcp(net: RomNetwork, agent_of: Callable[[Context], tuple[Agent, str]], settings=None) -> MCPServer:',
        'heavy_limiter = anyio.CapacityLimiter(lanes(settings, "heavy_lanes", 32))',
        'from .support import fastp, lanes',  # J13: fastp rides the same import (the fast preset)
    ]
    t_missing = [t for t in t_tokens if t not in tools_text]
    check("tools.py: build_mcp carries the settings and the heavy limiter follows heavy_lanes (default 32, the fleet's lane count)",
          not t_missing, f"missing={t_missing}")

    # -- 6. server.py wiring: the gui limiter names its key, build_mcp gets the settings --
    print(".. check 6", flush=True)
    server_text = (src / "decompnet" / "app" / "server.py").read_text()
    sv_tokens = [
        'gui_limiter = anyio.CapacityLimiter(lanes(settings, "gui_lanes", 50))',
        'mcp = tools.build_mcp(net, agent_of, settings)',
        'from .support import Jobs, Settings, lanes, session_options',
    ]
    sv_missing = [t for t in sv_tokens if t not in server_text]
    check("server.py: the GUI limiter follows gui_lanes (default 50) and build_mcp receives the settings",
          not sv_missing, f"missing={sv_missing}")

    # -- 7. cli.py wiring: the boot block names the three limits, retunes anyio, counts the fleet --
    print(".. check 7", flush=True)
    cli_text = (src / "decompnet" / "app" / "cli.py").read_text()
    c_tokens = [
        'heavy_lanes = lanes(boot_settings, "heavy_lanes", 32)',
        'gui_lanes = lanes(boot_settings, "gui_lanes", 50)',
        'thread_lanes = lanes(boot_settings, "thread_lanes", 40)',
        # J3/threadfix: the sizing moved into ThreadLanesASGI, the loop that serves it (a sync
        # boot call raised real anyio's NoEventLoopError — the install's crash, honestly recorded)
        'app = ThreadLanesASGI(app, thread_lanes)',
        'anyio.to_thread.current_default_thread_limiter().total_tokens = self._lanes',
        # J15 fixed W5's mispathed sidecar read (home/vibe-workers.json -> the app's own folder):
        # the count said zero since W5 because the sidecar never lived where this read looked.
        'workers_known = len(json.loads((internal / "vibe-workers.json").read_text(encoding="utf-8")))',
        'log.info("limits: %s heavy, %s gui, %s thread lanes (%d remembered worker%s)"',
        'except (OSError, ValueError):',
    ]
    c_missing = [t for t in c_tokens if t not in cli_text]
    guard = 'class ThreadLanesASGI:' in cli_text
    check("cli.py: the boot log names all three lanes and the remembered workers, the retune loop-side",
          not c_missing and guard, f"missing={c_missing} guard={guard}")

    # -- 8. defaults are IDENTICAL to today: the three numbers appear exactly as the app ran them --
    print(".. check 8", flush=True)
    check("the lane defaults stand where J9 set them: heavy 32 (the fleet's proven count), gui 50, thread 40",
          'lanes(settings, "heavy_lanes", 32)' in tools_text
          and 'lanes(settings, "gui_lanes", 50)' in server_text
          and '"thread_lanes", 40)' in cli_text)

    # -- 9. roster unchanged, no new tools --
    print(".. check 9", flush=True)
    roster = roster_counts(src)
    check("roster stands at 57 handlers, 16 patch groups (H8 itself changed nothing)",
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
