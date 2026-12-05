#!/usr/bin/env python3
"""H10 (the upstream-ready wrap, decomp-vibe-packed.patch) tests: the accepted wins get their
upstream story — the H4/H7 transport knobs become settings with today's behavior the exact
default (five DECOMP_VIBE_* environment variables read once at startup, unset = byte-for-byte
today), H1's healthy-pass forensic lines gain a quiet flag whose incidents still speak (fail=
bypasses the gate AND the bucket, as ever), and the PR story itself ships as
docs/upstream-performance.md — what was measured, what shipped, and what was downgraded with
its reasons (H9's no-go per its own clause). No new tools, no roster change: the whole point
is a diff a reviewer can read without behavior caveats.

Run:  python3 tests/test_h10_packed.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h10_packed.py   # explicit source tree"""
import importlib
import logging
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


class _Sink(logging.Handler):
    """Captures whatever _probe logs into the app's logger, without touching stderr."""

    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def main():
    src = find_src()
    print(f"patched source: {src}", flush=True)
    cli_py = src / "decompnet" / "app" / "cli.py"
    vibe_py = src / "decompnet" / "app" / "vibe.py"
    doc = src.parent / "docs" / "upstream-performance.md"
    sys.path.insert(0, str(src))
    stub_modules()
    for name in ("DECOMP_VIBE_RESUME_RETRY_MS", "DECOMP_VIBE_EVENTS_PER_STREAM",
                 "DECOMP_VIBE_STREAMS_KEPT", "DECOMP_VIBE_CHUNK", "DECOMP_VIBE_FORENSICS"):
        os.environ.pop(name, None)
    from decompnet.app import (
        cli,  # noqa: E402
        vibe,  # noqa: E402  (stdlib-only module: the bridge)
    )

    # -- 1. defaults identical: unset env reproduces H4/H7's exact constants --
    print(".. check 1", flush=True)
    check("defaults pinned: retry 1000, ring 128, bound 256, chunk 65536, forensics on",
          cli.RESUME_RETRY_MS == 1000 and cli.ResumeStore.EVENTS_PER_STREAM == 128
          and cli.ResumeStore.STREAMS_KEPT == 256 and vibe.CHUNK == 65536 and vibe.FORENSICS is True,
          f"retry={cli.RESUME_RETRY_MS} ring={cli.ResumeStore.EVENTS_PER_STREAM} "
          f"bound={cli.ResumeStore.STREAMS_KEPT} chunk={vibe.CHUNK} forensics={vibe.FORENSICS}")

    # -- 2. settings honored: the five knobs read the environment once at startup --
    print(".. check 2", flush=True)
    os.environ.update(DECOMP_VIBE_RESUME_RETRY_MS="250", DECOMP_VIBE_EVENTS_PER_STREAM="8",
                      DECOMP_VIBE_STREAMS_KEPT="4", DECOMP_VIBE_CHUNK="4096",
                      DECOMP_VIBE_FORENSICS="0")
    vibe, cli = importlib.reload(vibe), importlib.reload(cli)
    changed = (cli.RESUME_RETRY_MS == 250 and cli.ResumeStore.EVENTS_PER_STREAM == 8
               and cli.ResumeStore.STREAMS_KEPT == 4 and vibe.CHUNK == 4096 and vibe.FORENSICS is False)
    for name in ("DECOMP_VIBE_RESUME_RETRY_MS", "DECOMP_VIBE_EVENTS_PER_STREAM",
                 "DECOMP_VIBE_STREAMS_KEPT", "DECOMP_VIBE_CHUNK", "DECOMP_VIBE_FORENSICS"):
        os.environ.pop(name, None)
    vibe, cli = importlib.reload(vibe), importlib.reload(cli)
    restored = (cli.RESUME_RETRY_MS == 1000 and cli.ResumeStore.EVENTS_PER_STREAM == 128
                and cli.ResumeStore.STREAMS_KEPT == 256 and vibe.CHUNK == 65536 and vibe.FORENSICS is True)
    check("settings honored on reload, and unset restores the defaults exactly",
          changed and restored,
          f"changed={changed} restored={restored}")

    # -- 3. the quiet flag: healthy lines hush, incident lines always speak --
    print(".. check 3", flush=True)
    take = logging.getLogger("decompdecomp")
    take.setLevel(logging.INFO)
    sink = _Sink()
    take.addHandler(sink)
    try:
        os.environ["DECOMP_VIBE_FORENSICS"] = "0"
        vibe = importlib.reload(vibe)
        vibe._forensics_bucket.clear()
        vibe._probe("GET", "abc123", "pass: the flag is quiet")
        quiet = len(sink.lines) == 0 and "abc123" not in vibe._forensics_bucket
        vibe._probe("GET", "abc123", "the app is down (incident)", fail=True)
        incidents = len(sink.lines) == 1 and "incident" in sink.lines[0]
        os.environ.pop("DECOMP_VIBE_FORENSICS")
        sink.lines.clear()
        vibe = importlib.reload(vibe)
        vibe._forensics_bucket.clear()
        vibe._probe("GET", "abc123", "pass: admitted and logged")
        loud = len(sink.lines) == 1 and "admitted" in sink.lines[0] and "abc123" in vibe._forensics_bucket
    finally:
        take.removeHandler(sink)
        os.environ.pop("DECOMP_VIBE_FORENSICS", None)
        vibe = importlib.reload(vibe)
        vibe._forensics_bucket.clear()
    check("DECOMP_VIBE_FORENSICS=0 hushes healthy lines (bucket untouched) but fail= incidents still speak; default admits them",
          quiet and incidents and loud, f"quiet={quiet} incidents={incidents} loud={loud}")

    # -- 4. source tokens: the settings are single readable lines in cli.py and vibe.py --
    print(".. check 4", flush=True)
    ct, vt = cli_py.read_text(), vibe_py.read_text()
    tokens = [
        ('cli', 'RESUME_RETRY_MS = int(os.environ.get("DECOMP_VIBE_RESUME_RETRY_MS", "1000"))'),
        ('cli', 'EVENTS_PER_STREAM = int(os.environ.get("DECOMP_VIBE_EVENTS_PER_STREAM", "128"))'),
        ('cli', 'STREAMS_KEPT = int(os.environ.get("DECOMP_VIBE_STREAMS_KEPT", "256"))'),
        ('cli', 'event_store=ResumeStore(boot_settings),'),  # J5 later moved the knob reads into the settings home (env still overrides); H10's floor lines stay above
        ('cli', 'retry_interval=knob(boot_settings, "resume_retry_ms")'),
        ('vibe', 'CHUNK = int(os.environ.get("DECOMP_VIBE_CHUNK", "65536"))'),
        ('vibe', 'FORENSICS = os.environ.get("DECOMP_VIBE_FORENSICS", "1") != "0"'),
        ('vibe', 'if not (FORENSICS if forensics is None else forensics):'),  # J5 later added the settings home (per-proxy); the module FORENSICS line above stays the floor
        ('vibe', 'import os'),
        ('vibe', 'if name.lower() not in STRIP_RESPONSE:'),
    ]
    missing = [(f, t) for f, t in tokens
               if t not in (ct if f == "cli" else vt)]
    check("the settings lines, the forensics gate and the unchanged STRIP_RESPONSE guard are all present",
          not missing, f"missing={missing}")

    # -- 5. the PR story ships in-tree: docs/upstream-performance.md --
    print(".. check 5", flush=True)
    doc_ok = doc.is_file()
    dt = doc.read_text() if doc_ok else ""
    doc_tokens = ["DECOMP_VIBE_RESUME_RETRY_MS", "DECOMP_VIBE_EVENTS_PER_STREAM",
                  "DECOMP_VIBE_STREAMS_KEPT", "DECOMP_VIBE_CHUNK", "DECOMP_VIBE_FORENSICS",
                  "What was downgraded, and why (H9)", "_publish_changes", "default-identical"]
    gone = [t for t in doc_tokens if t not in dt]
    check("docs/upstream-performance.md is in the tree with the settings table, the H9 no-go and the evidence story",
          doc_ok and not gone, f"exists={doc_ok} missing={gone}")

    # -- 6. roster untouched: the wrap adds no tools and no patch groups --
    print(".. check 6", flush=True)
    roster = roster_counts(src)
    check("roster unchanged: HANDLERS 57, PATCH_GROUPS 16 (the deep permuter and the export meter, as W8/W10 left them)",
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
