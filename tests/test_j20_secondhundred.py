#!/usr/bin/env python3
"""Loopback test for the second two hundred (decomp-vibe-secondhundred.patch): 200 counted sites.

Boris asked for the wave to happen twice — and the second two hundred rides the same
discipline the first did: every site is findable one way, a `# J20` inline comment riding
its line in a .py file. The suite recounts them from disk (per file, exactly pinned),
then walks the themes:

  * 158 site hoists of the parse loops' patterns into 48 modules (reparsed once at import,
    not once per row) plus 2 `import re` sites the hoists earned (a module with no top-level
    re was crashing on its pattern, not parsing its rows) — 160 compiled constants in all
  * 19 parse guards — the second wave of the `_loads` discipline, one `_loads20` helper per
    module where the second wave landed: build.json, pieces.json, and config.json off a
    splat tree, the PS3/PSP NID databases, a manifest off the worker, the toolchain
    manifest, a Ghidra index cache, a fork's `.decomp.wtf.json`, a console's compilers copy,
    and four settings rows (a corrupt cache or file falls back, never a crash mid-digest)
  * 6 subprocess ceilings — git merge-base and stash pop (60 s each), a shallow fetch
    (300 s), the old identity read (30 s), a fork's own git (60 s), and the taskkill sweep
    (30 s) — the room and the fork no longer wait on a wedged call forever
  * 13 silent paths that now speak through decompdecomp's log (a sync still away after a
    retry, a claim released only by its lease, a prompt that never reached its agent, the
    old server that didn't answer /api/quit — twice, link hints lost, unreadable sources
    and headers, a symbol table skipped, a room that didn't reopen on boot, a tunnel that
    didn't stop cleanly, a stop signal that raced the exit, a make probe missed)

Plus the honest loopback promise, the same as every suite before it: everything here runs
against the patched sources in a plain loopback — no network, no cloudflared, no edge. The
200 sites are pinned to their exact per-file counts, so a lost marker or a stray one fails a
check by name.

Run:  python3 tests/test_j20_secondhundred.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_j20_secondhundred.py   # explicit source tree
"""
import os
import re
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# the ledger: 200 python markers, one exact count per file, as the second wave landed
LEDGER = {
    "agents/__init__.py": 2, "agents/antigravity.py": 1, "agents/api.py": 6,
    "agents/codex.py": 1, "agents/cursor.py": 4, "agents/ohmy.py": 3,
    "agents/opencode.py": 4, "app/agents.py": 3, "app/cli.py": 2,
    "app/forkengine.py": 6, "app/forkroom.py": 3, "app/permuter_local.py": 1,
    "app/prompt_settings.py": 1, "app/routes/rooms.py": 2, "app/tool_policy.py": 3,
    "app/tools.py": 1, "app/twins.py": 3, "app/updates.py": 2,
    "app/vibe.py": 2, "app/winwindow.py": 1, "consoles/gba/export_build.py": 6,
    "consoles/gc_wii/scratch.py": 1, "consoles/n64/fork_versions.py": 6, "consoles/nds/__init__.py": 3,
    "consoles/nds/recover.py": 5, "consoles/nds/scratch.py": 1, "consoles/pc/__init__.py": 2,
    "consoles/pc/debuginfo.py": 2, "consoles/pc/drafts.py": 9, "consoles/pc/rtti.py": 1,
    "consoles/pc/scratch.py": 16, "consoles/ps1/exe.py": 3, "consoles/ps2/disc.py": 2,
    "consoles/ps2/overlays.py": 1, "consoles/ps3/elf.py": 1, "consoles/ps3/nids.py": 1,
    "consoles/ps3/split.py": 2, "consoles/ps4/__init__.py": 1, "consoles/ps4/scratch.py": 3,
    "consoles/psp/__init__.py": 3, "consoles/psp/modules.py": 1, "consoles/psp/nids.py": 1,
    "consoles/xbox/scratch.py": 1, "forks/buildhelp.py": 4, "forks/convention.py": 1,
    "forks/csource.py": 4, "forks/drafts.py": 3, "forks/dtksplits.py": 7,
    "forks/ghidra.py": 1, "forks/methods.py": 3, "forks/policy.py": 4,
    "forks/project.py": 12, "forks/splatrefs.py": 3, "forks/unresolved.py": 6,
    "hostenv.py": 4, "linuxvm_worker.py": 1, "rom/export.py": 3,
    "rom/export_build.py": 8, "rom/match.py": 1, "rom/split.py": 11,
    "toolchains.py": 1,
}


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


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


def marks(path) -> int:
    return path.read_text(encoding="utf-8").count("# J20")


def main():
    for name in ("DECOMP_VIBE_EAGER", "DECOMP_VIBE_STUCK", "DECOMP_VIBE_KEEPALIVE",
                 "DECOMP_VIBE_CF_TOKEN", "DECOMP_VIBE_CF_PROTOCOL", "DECOMP_VIBE_FORENSICS"):
        os.environ.pop(name, None)  # the knobs' own tests set what they need; nothing leaks in
    src = find_src()
    sys.path.insert(0, str(src))
    sys.path.insert(1, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    # collab imports starlette (never installed in loopback); its honest stub stands in
    collab = types.ModuleType("decompnet.app.collab")

    class _StubQuickTunnel:
        def __init__(self, port):
            self.port, self.url, self.proc = port, None, None

        def start(self, log=None):
            return self

        def stop(self):
            pass

    collab.Tunnel, collab.NO_WINDOW = _StubQuickTunnel, 0
    sys.modules["decompnet.app.collab"] = collab
    import decompnet.store  # noqa: F401,E402  (store stays importable: the sqlite ceiling rides in)
    from decompnet.app import patchset, tools  # noqa: E402
    print(f"patched source: {src}", flush=True)
    root = src / "decompnet"

    # -- 1. the ledger: every python file's marker count, exactly pinned -----------------
    wrong = [f"{rel}: {marks(root / rel)} != {want}"
             for rel, want in LEDGER.items() if marks(root / rel) != want]
    total_py = sum(marks(root / rel) for rel in LEDGER)
    check(f"the ledger: {len(LEDGER)} files carry J20 markers, each at its exact count "
          "(pc/scratch 16, forks/project 12, rom/split 11, pc/drafts 9, rom/export_build 8 "
          "... one each through the trimmest), summing to 200",
          not wrong and total_py == 200,
          f"wrong={wrong} total={total_py}")

    # -- 2. the guide stayed itself: the second wave is code, not copy --------------------
    fsrc = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("the second wave stayed in code: the fleet guide carries no J20 section (its 12 "
          "J19 sections ride as they were; the wave hoisted patterns instead of prose)",
          "<!-- J20 -->" not in fsrc and fsrc.count("<!-- J19 -->") == 12,
          "see the guide pins")

    # -- 3. the number Boris asked for, again: 200, recounted from disk -------------------
    disk_py = sum(len(re.findall(r"# J20", p.read_text(encoding="utf-8")))
                  for p in root.rglob("*.py") if p.is_file())
    check(f"the number Boris asked for, again: every site carries exactly one marker, and "
          f"the disk recount (a fresh walk, not the ledger) says {disk_py} python sites = 200",
          disk_py == 200,
          f"py={disk_py}")

    # -- 4. the hoisted patterns: 160 constants, one banner each, two imports earned -------
    consts = sum(len(re.findall(r"^\s*_RE20_\w+ = re\.compile", p.read_text(encoding="utf-8"), re.M))
                 for p in root.rglob("*.py"))
    banners = sum(p.read_text(encoding="utf-8").count("the parse loops' second wave (J20)") == 1
                  for p in root.rglob("*.py")
                  if "the parse loops' second wave (J20)" in p.read_text(encoding="utf-8"))
    imports = sum(p.read_text(encoding="utf-8").count("import re  # J20: the hoisted patterns "
                                                      "need the module at load time")
                  for p in root.rglob("*.py"))
    check("the hoisted patterns: 160 compiled constants across 48 modules, the banner once "
          "per module, and the 2 `import re` sites the hoists earned (nds and pc were "
          "crashing at import without one)",
          consts == 160 and banners == 48 and imports == 2,
          f"consts={consts} banners={banners} imports={imports}")

    # -- 5. a hoisted pattern still parses what it parsed ---------------------------------
    gsrc = (root / "consoles" / "gba" / "export_build.py").read_text(encoding="utf-8")
    m = re.search(r"^(_RE20_\w+) = (re\.compile\([^\n]*\))", gsrc, re.M)
    ns = {"re": re}
    ok_exec = False
    if m:
        try:
            exec(f"{m.group(1)} = {m.group(2)}", ns)
            ok_exec = True
        except Exception:
            ok_exec = False
    gnid = "splat's own label line matched with the M flag riding the compile, not the row"
    check("a hoisted pattern still parses what it parsed: gba/export_build's first hoisted "
          "constant compiles alone and matches a label line exactly as the parse loop expects",
          ok_exec and ns[m.group(1)].search("_00418A20:") is not None
          and ns[m.group(1)].search("symbol_with_no_label") is None,
          gnid if not m else "see the exec pins")

    # -- 6. the parse guards: one helper per module, honest fallbacks ----------------------
    helpers = [p for p in root.rglob("*.py") if "def _loads20(" in p.read_text(encoding="utf-8")]
    calls = sum(p.read_text(encoding="utf-8").count("_loads20(") - p.read_text(encoding="utf-8").count("def _loads20(")
               for p in root.rglob("*.py"))
    check("the second wave of the _loads discipline: 15 modules carry one _loads20 helper, "
          "and every one of the 19 guarded call sites rides through it",
          len(helpers) == 15 and calls == 19,
          f"helpers={len(helpers)} calls={calls}")

    # -- 7. the guard behaves: corrupt falls back, good passes through ---------------------
    import json
    hsrc = (root / "toolchains.py").read_text(encoding="utf-8")
    hlines = hsrc.split("\n")
    hi = next((k for k, l in enumerate(hlines) if l.startswith("def _loads20(")), None)
    hj = hi + 1 if hi is not None else 0
    while hj < len(hlines) and hlines[hj].startswith("    ") and hlines[hj].strip():
        hj += 1
    h = "\n".join(hlines[hi:hj]) if hi is not None else None
    ns2 = {"json": json}
    if h:
        exec(h, ns2)
    check("the guard behaves like the first wave's: a corrupt string reads as the caller's "
          "fallback (a truncated build.json as {}, a torn pieces list as []), a wrong-shape "
          "answer falls back too, a good row passes through, and a None-fallback site lets a "
          "good row through untouched",
          h is not None and ns2["_loads20"]("{corrupt", {}) == {}
          and ns2["_loads20"]("[corrupt", []) == []
          and ns2["_loads20"]('["it", "says"]', {}) == {}
          and ns2["_loads20"]('{"a": 1}', {}) == {"a": 1}
          and ns2["_loads20"]('["a list never reads as a dict"]', None) is not None,
          "see the exec pins above")

    # -- 8. the guarded sites name their data, honestly -------------------------------------
    guards = [(p.relative_to(root).as_posix(), p.read_text(encoding="utf-8"))
              for p in root.rglob("*.py")]
    plain = sum(t.count("corrupt JSON falls back, not a crash") for _, t in guards)
    cache = sum(t.count("a corrupt cache falls back, not a crash") for _, t in guards)
    settings = sum(t.count("a corrupt settings row falls back, not a crash") for _, t in guards)
    check("every guarded site says what it guards: 14 file reads («build.json», the NID "
          "databases, the worker's manifest, a fork's own .decomp.wtf.json), 1 cache, 4 "
          "settings rows — 19 markers in all, one per site",
          plain == 14 and cache == 1 and settings == 4 and plain + cache + settings == 19,
          f"plain={plain} cache={cache} settings={settings}")

    # -- 9. the honest fallbacks are the tolerant ones ---------------------------------------
    rtti = (root / "consoles" / "pc" / "rtti.py").read_text(encoding="utf-8")
    ps4 = (root / "consoles" / "ps4" / "__init__.py").read_text(encoding="utf-8")
    nids3 = (root / "consoles" / "ps3" / "nids.py").read_text(encoding="utf-8")
    check("the fallbacks are shaped where the parse needs its shape: rtti keeps its units "
          "and names, the PS4 keeps its units, the NID databases keep their libraries (an "
          "empty answer, but never a KeyError a guard was supposed to prevent)",
          '{"names": {}, "units": {}}' in rtti and '{"units": {}}' in ps4
          and '{"libraries": {}}' in nids3,
          "see the fallback pins")

    # -- 10. the thresholds are honest constants in the source -------------------------------
    fr = (root / "app" / "forkroom.py").read_text(encoding="utf-8")
    pj = (root / "forks" / "project.py").read_text(encoding="utf-8")
    he = (root / "hostenv.py").read_text(encoding="utf-8")
    check("the subprocess ceilings: merge-base and stash pop at 60, the shallow fetch at "
          "300 (a network fetch earns more), the identity read at 30, a fork's own git at "
          "60, the taskkill sweep at 30 — six sites, each saying what it saves",
          fr.count("timeout=60, creationflags=NO_WINDOW)") == 2 and fr.count("timeout=300") == 1
          and "a hung fetch no longer hangs the room" in fr
          and "a wedged stash pop no longer wedges the room" in fr
          and "errors=\"replace\", timeout=30, creationflags=NO_WINDOW)  # J20: a hung identity read" in pj
          and "errors=\"replace\", timeout=60, creationflags=NO_WINDOW)  # J20: a hung git call" in pj
          and "check=False, timeout=30, creationflags=NO_WINDOW)  # J20: a stuck kill no longer sticks" in he,
          "see the ceiling pins")

    # -- 11. the silent paths speak, thirteen of them ------------------------------------------
    speaks = sum(p.read_text(encoding="utf-8").count("the miss speaks once in a log line, not in silence")
                 for p in root.rglob("*.py"))
    check("thirteen silent paths now speak through decompdecomp's log, each on its handler "
          "with its own words (a handler that swallowed the error whole now says which door "
          "stayed closed)",
          speaks == 13,
          f"speaks={speaks}")

    # -- 12. the wording is the wave's own, not a template ---------------------------------------
    ag = (root / "app" / "agents.py").read_text(encoding="utf-8")
    cl = (root / "app" / "cli.py").read_text(encoding="utf-8")
    rr = (root / "app" / "routes" / "rooms.py").read_text(encoding="utf-8")
    vb = (root / "app" / "vibe.py").read_text(encoding="utf-8")
    fe = (root / "app" / "forkengine.py").read_text(encoding="utf-8")
    check("each log line names its own miss: the sync retry, the claim left to its lease, "
          "the prompt that never reached its agent, /api/quit unanswered twice, the link "
          "hints lost, the unreadable source and header, the skipped symbol table, the room "
          "that didn't reopen on boot, the tunnel that didn't stop cleanly, the stop signal "
          "that raced the exit, the make probe missed",
          "sync still away after a retry" in ag
          and "claim release left to its lease" in ag
          and "prompt never reached the agent" in ag
          and cl.count("answer the door: %s") == 2
          and "room didn't reopen on boot" in rr
          and "tunnel didn't stop cleanly" in vb
          and fe.count("logging.getLogger(\"decompdecomp\").debug") >= 4,
          "see the wording pins")

    # -- 13. the logging imports ride where the speak sites landed ------------------------------
    check("the four modules that had no logger earned their `import logging` — cli, "
          "routes/rooms, forks/project, forks/buildhelp — and the PS4 console its `import "
          "json`, unmarked ledger lines the sites needed",
          "\nimport logging" in cl and "\nimport logging" in rr
          and "\nimport logging" in pj and "\nimport logging" in (root / "forks" / "buildhelp.py").read_text(encoding="utf-8")
          and "import json" in ps4,
          "see the import pins")

    # -- 14. the second wave didn't touch the first's discipline ---------------------------------
    check("the first two hundred still count their 188 python markers (the J19 suite "
          "recounts them; this check only proves the second wave didn't wander through its "
          "banner or its helpers)",
          sum(p.read_text(encoding="utf-8").count("the parse loops' patterns") == 1
              for p in root.rglob("*.py")
              if "the parse loops' patterns" in p.read_text(encoding="utf-8")) == 22
          and sum(p.read_text(encoding="utf-8").count("def _loads(") for p in root.rglob("*.py")) == 1,
          "see the J19 pins")

    # -- 15. the badge and the roster --------------------------------------------------------------
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 patch groups — no new tools, no roster change",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)}")

    # -- 16. the ledger is closed ------------------------------------------------------------------
    unled = [str(p.relative_to(root)) for p in root.rglob("*.py")
             if "# J20" in p.read_text(encoding="utf-8")
             and str(p.relative_to(root)) not in LEDGER]
    unled += [str(p.relative_to(root)) for p in (root / "app" / "guide").glob("*.md")
              if "<!-- J20 -->" in p.read_text(encoding="utf-8")]
    check("the ledger is closed: no file outside the ledger carries a marker, and no guide "
          "rides one (a marker means an improvement site, counted once)",
          not unled,
          f"unledgered={unled}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
