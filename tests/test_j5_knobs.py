#!/usr/bin/env python3
"""J5 (the knobs' home, decomp-vibe-knobs.patch) tests, cut from Boris's Nov 21 steering \"set up
all settings automatically\": the H10 upstream wrap had made the five performance knobs env vars
on the recorded grade that \"the bridge boots before any project is chosen\" — true of the
per-project settings store, but the app's GLOBAL settings.json loads at boot with no project in
play, so the knobs had a durable home available all along and nobody could tune one without
editing a shell profile: the settings surface was the ONLY one the installer did not set up. The
patch gives the five knobs (resume_retry_ms, events_per_stream, streams_kept, chunk, forensics)
their settings home (support.KNOBS + support.knob/support.forensics): the env var keeps H10's
documented override verbatim (J55: a garbled value falls through to the settings key, then the
default, instead of crashing the boot), the settings.json key follows (mangled or non-positive falls back
to the default exactly the way lanes() does — a sizing value of zero can never bank an empty ring),
and the default the app has always run stands when neither speaks. The server reads them through
the boot's one Settings load (cli.run: ResumeStore(boot_settings), retry_interval=knob(...));
the bridge reads them once per proxy (VibeProxy.settings beside server.json — W5's sidecar's own
trust domain — then self.chunk/self.forensics, threaded to the two call sites the module floors
used to serve alone). The installer's settings step filled the five keys at install, so one
./build-vibe.sh run now sets up every settings surface. This suite drives the REAL surfaces: the
real knob reads in support, the real ResumeStore sized by real settings, the real VibeProxy (with
its real settings.json) and the gate _probe honours, and the source wiring — the class-split
canary from J4 extended to the new code (KNOBS at module scope, its methods IN the class). Roster
unchanged: no new tools — HANDLERS 57, PATCH_GROUPS 16.

Run: python3 tests/test_j5_knobs.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j5_knobs.py   # explicit source tree"""
import ast
import asyncio
import json
import logging
import os
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

THE_KNOBS = ["resume_retry_ms", "events_per_stream", "streams_kept", "chunk", "forensics"]
THE_ENVS = ["DECOMP_VIBE_RESUME_RETRY_MS", "DECOMP_VIBE_EVENTS_PER_STREAM",
            "DECOMP_VIBE_STREAMS_KEPT", "DECOMP_VIBE_CHUNK", "DECOMP_VIBE_FORENSICS"]

SAVED_ENV = {}


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def stub_third_party():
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


class Sink(logging.Handler):
    lines: list[str] = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def main() -> int:
    print("J5 (the knobs' home: the five settings read like the lanes)")
    for name in THE_ENVS:
        SAVED_ENV.setdefault(name, os.environ.get(name))
        os.environ.pop(name, None)
    src = find_src()
    try:
        return really(src)
    finally:
        for name, value in SAVED_ENV.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        import importlib
        for mod in ("decompnet.app.support", "decompnet.app.cli", "decompnet.app.vibe"):
            sys.modules.pop(mod, None)
        importlib.invalidate_caches()


def really(src) -> int:
    sys.path.insert(0, str(src))
    stub_third_party()

    # -- 1. support.knob: env verbatim, then settings, then default; mangled falls back --
    print(".. check 1", flush=True)
    from decompnet.app import support
    with tempfile.TemporaryDirectory() as tmp:
        s = support.Settings(Path(tmp) / "settings.json")

        def fresh(mapping):
            s.data = dict(mapping)
            return s

        check("knob: settings beat the default, for every key of the five",
              support.knob(fresh({"resume_retry_ms": 500}), "resume_retry_ms") == 500
              and support.knob(fresh({"events_per_stream": 64}), "events_per_stream") == 64
              and support.knob(fresh({"streams_kept": 128}), "streams_kept") == 128
              and support.knob(fresh({"chunk": 4096}), "chunk") == 4096)
        try:
            os.environ["DECOMP_VIBE_CHUNK"] = "2048"
            os.environ["DECOMP_VIBE_RESUME_RETRY_MS"] = "2000"
            check("knob: the env var overrides the settings verbatim (H10's documented contract)",
                  support.knob(fresh({"chunk": 4096}), "chunk") == 2048
                  and support.knob(support.Settings(Path(tmp) / "none.json"), "resume_retry_ms") == 2000)
        finally:
            os.environ.pop("DECOMP_VIBE_CHUNK", None)
            os.environ.pop("DECOMP_VIBE_RESUME_RETRY_MS", None)
        check("knob: mangled and non-positive settings fall back like lanes (a ring of zero can never bank)",
              support.knob(fresh({"chunk": "banana"}), "chunk") == 65536
              and support.knob(fresh({"events_per_stream": 0}), "events_per_stream") == 128
              and support.knob(fresh({"streams_kept": -4}), "streams_kept") == 256
              and support.knob(fresh({"resume_retry_ms": []}), "resume_retry_ms") == 1000
              and support.knob(None, "chunk") == 65536)
        try:
            os.environ["DECOMP_VIBE_CHUNK"] = "banana"
            try:
                garbled = support.knob(fresh({"chunk": 4096}), "chunk")
                bare = support.knob(None, "chunk")
            except ValueError:
                raised = True
            else:
                raised = False
        finally:
            os.environ.pop("DECOMP_VIBE_CHUNK", None)
        check("knob: a garbled env var falls to the settings key, then the default - never a dead "
              "boot (J55's law: the typo'd override once crashed the import, H10's verbatim read)",
              (not raised) and garbled == 4096 and bare == 65536)

    # -- 2. support.forensics: only a zero quiets, everything else stays honest-on --
    print(".. check 2", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        s = support.Settings(Path(tmp) / "settings.json")

        def fresh(mapping):
            s.data = dict(mapping)
            return s

        check("forensics: 0, \"0\" and false are the documented off; the rest stays on",
              support.forensics(fresh({"forensics": 0})) is False
              and support.forensics(fresh({"forensics": "0"})) is False
              and support.forensics(fresh({"forensics": False})) is False
              and support.forensics(fresh({"forensics": 1})) is True
              and support.forensics(fresh({"forensics": "banana"})) is True
              and support.forensics(None) is True)
        try:
            os.environ["DECOMP_VIBE_FORENSICS"] = "0"
            env_off = support.forensics(fresh({"forensics": 1})) is False
            os.environ["DECOMP_VIBE_FORENSICS"] = "1"
            env_on = support.forensics(fresh({"forensics": 0})) is True
        finally:
            os.environ.pop("DECOMP_VIBE_FORENSICS", None)
        check("forensics: the env var overrides the settings verbatim, both directions", env_off and env_on)

    # -- 3. the real ResumeStore, sized by real settings; H7's bare read unchanged --
    print(".. check 3", flush=True)
    from decompnet.app.cli import ResumeStore
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "settings.json"
        path.write_text(json.dumps({"events_per_stream": 8, "streams_kept": 4}), encoding="utf-8")
        boot = support.Settings(path)
        store = ResumeStore(boot)
        check("ResumeStore: the class floors stand untouched (H7/H10's pins), the instance follows settings",
              ResumeStore.EVENTS_PER_STREAM == 128 and ResumeStore.STREAMS_KEPT == 256
              and store.EVENTS_PER_STREAM == 8 and store.STREAMS_KEPT == 4)
        recorder = []

        async def rec(event):
            recorder.append(event)

        for stream in "cde":  # three quiet streams: with ring, the ring bound (4) is exactly met
            asyncio.run(store.store_event(stream, {"n": 1}))
        first = [asyncio.run(store.store_event("ring", {"i": i})) for i in range(12)]
        gone = asyncio.run(store.replay_events_after(first[0], rec))
        catchup = asyncio.run(store.replay_events_after(first[4], rec))
        check("ResumeStore: a settings-sized ring evicts its evicted anchors exactly like H7's rule",
              gone is None and catchup == "ring" and len(store._streams["ring"]) == 8
              and first[0] not in store._index and first[4] in store._index
              and len(recorder) == 8 - 1,  # the ring kept 8: after its oldest held anchor, 7 follow
              f"gone={gone} catchup={catchup} replayed={len(recorder)}")
        bare = ResumeStore()
        check("ResumeStore: a bare construction is exactly H7's read (no settings, no import)",
              bare.EVENTS_PER_STREAM == 128 and bare.STREAMS_KEPT == 256)

    # -- 4. the real VibeProxy: settings beside server.json, env override, garbled never crashes --
    print(".. check 4", flush=True)
    from decompnet.app import vibe
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "server.json").write_text("{}", encoding="utf-8")
        (home / "settings.json").write_text(json.dumps({"chunk": 4096, "forensics": 0}), encoding="utf-8")
        proxy = vibe.VibeProxy(home / "server.json")
        check("VibeProxy: the knobs follow the settings home (W5's sidecar trust domain)",
              proxy.chunk == 4096 and proxy.forensics is False
              and isinstance(proxy.settings, support.Settings))
        try:
            os.environ["DECOMP_VIBE_CHUNK"] = "2048"
            os.environ["DECOMP_VIBE_FORENSICS"] = "1"
            proxy = vibe.VibeProxy(home / "server.json")
            env_wins = proxy.chunk == 2048 and proxy.forensics is True
        finally:
            os.environ.pop("DECOMP_VIBE_CHUNK", None)
            os.environ.pop("DECOMP_VIBE_FORENSICS", None)
        check("VibeProxy: the env var overrides the settings verbatim", env_wins)
        (home / "settings.json").write_text("garbled { the crash left", encoding="utf-8")
        proxy = vibe.VibeProxy(home / "server.json")
        check("VibeProxy: a garbled settings.json changes nothing at all (no crash, the floors stand)",
              proxy.chunk == 65536 and proxy.forensics is True)

    # -- 5. the gate: _probe hushes per-proxy when the settings say so, incidents always speak --
    print(".. check 5", flush=True)
    take = logging.getLogger("decompdecomp")
    take.setLevel(logging.INFO)
    sink = Sink()
    take.addHandler(sink)
    try:
        vibe._probe("GET", "abc123", "pass: the settings say quiet", forensics=False)
        quiet = len(sink.lines) == 0
        vibe._probe("GET", "abc123", "pass: the settings say loud", forensics=True)
        loud = len(sink.lines) == 1 and "loud" in sink.lines[0]
        vibe._probe("GET", "abc123", "an incident speaks", fail=True, forensics=False)
        incident = len(sink.lines) == 2 and "incident" in sink.lines[1]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "server.json").write_text("{}", encoding="utf-8")
            (home / "settings.json").write_text(json.dumps({"forensics": 0}), encoding="utf-8")
            vibe.VibeProxy(home / "server.json")
        bare = vibe._probe("GET", "abc123", "pass: the module floor decides")
        module_floor = len(sink.lines) == 3  # no kwarg: H10's module line stands the floor
    finally:
        take.removeHandler(sink)
    check("_probe: the per-proxy flag hushes and admits healthy lines, a fail= incident always speaks, "
          "the bare call keeps H10's module floor", quiet and loud and incident and module_floor)

    # -- 6. wiring: one Settings load at boot, both call sites threaded, the floors pinned --
    print(".. check 6", flush=True)
    cli_py = (src / "decompnet/app/cli.py").read_text()
    vibe_py = (src / "decompnet/app/vibe.py").read_text()
    support_py = (src / "decompnet/app/support.py").read_text()
    tokens_cli = [
        'from .support import Settings, knob, lanes',
        'boot_settings = Settings(home / "settings.json")',
        'event_store=ResumeStore(boot_settings),',
        'retry_interval=knob(boot_settings, "resume_retry_ms")',
        'RESUME_RETRY_MS = int(os.environ.get("DECOMP_VIBE_RESUME_RETRY_MS", "1000"))',
    ]
    tokens_vibe = [
        'self.chunk, self.forensics = _knob_values(self.settings)',
        'response.read1(self.proxy.chunk)',
        'forensics=self.proxy.forensics',
        'CHUNK = int(os.environ.get("DECOMP_VIBE_CHUNK", "65536"))',
        'FORENSICS = os.environ.get("DECOMP_VIBE_FORENSICS", "1") != "0"',
    ]
    missing = [t for t in tokens_cli if t not in cli_py] + [t for t in tokens_vibe if t not in vibe_py]
    check("wiring: one Settings load feeds the store, the retry, and both bridge call sites; "
          "the five H10 floor lines stand untouched", not missing, f"missing={missing}")
    check("wiring: the KNOBS table names all five keys with H10's defaults in support.py",
          all(f'"{k}"' in support_py for k in THE_KNOBS)
          and '"resume_retry_ms": ("DECOMP_VIBE_RESUME_RETRY_MS", 1000)' in support_py
          and '"chunk": ("DECOMP_VIBE_CHUNK", 65536)' in support_py)

    # -- 7. the J4 canary, extended: KNOBS/knob/forensics at module scope, no split classes --
    print(".. check 7", flush=True)
    tree = ast.parse(support_py)
    classes = {n.name: [m.name for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
               for n in tree.body if isinstance(n, ast.ClassDef)}
    module_fns = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    ok_scope = {"knob", "forensics", "lanes"} <= module_fns and not any(
        m in fns for fns in classes.values() for m in ("knob", "forensics"))
    knob_fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "knob")
    nested = [m.name for m in knob_fn.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
    forest = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Settings"), None)
    settings_methods = [m.name for m in forest.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
    want_methods = ['__init__', 'save', 'accounts', 'account', 'save_account', 'remove_account',
                    'account_options', 'endpoints', 'endpoint', 'save_endpoint', 'remove_endpoint', 'public']
    check("canary: knob/forensics/lanes module-scope, KNOBS splits no class, Settings keeps all twelve",
          ok_scope and not nested and settings_methods == want_methods,
          f"scope={ok_scope} nested={nested} methods={settings_methods}")

    # -- 8. roster unchanged: no new tools, no new groups --
    print(".. check 8", flush=True)
    from decompnet.app import patchset, tools
    check("roster untouched: HANDLERS 57, PATCH_GROUPS 16",
          len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
