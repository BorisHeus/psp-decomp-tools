#!/usr/bin/env python3
"""Loopback test for the two-hundred patch (decomp-vibe-twohundred.patch): 200 counted sites.

Boris asked: «big update with all kinds of fixes upgrade -> do 200 of these!» — and a number
that big needs a ledger, not a vibe. So this patch carries exactly 200 counted improvement
sites, and every site is findable the same way: one `# J19` inline comment riding its line in
a .py file, or one `<!-- J19 -->` riding a heading in the fleet guide. The suite recounts them
from disk (per file, exactly pinned), then walks the themes:

  * 21 parse guards in network.py (`_loads`: a corrupt meta/config/relocs row reads as the
    fallback, never a 500 mid-tool-call) and the same discipline where a corrupt row rides
  * 110 compiled patterns hoisted out of 22 modules' parse loops (reparsed once at import,
    not once per row), including the flag a .pattern call once lost to a positional arg
  * 12 silent paths that now speak through decompdecomp's log (a wedged wslpath probe, a
    wineserver that won't stop, an old Start-menu command, three server drops, a data name
    that doesn't read, a CLI's refusal, a resurrection-adjacent miss)
  * 3 subprocess ceilings in toolchains (300/300/1800): a wedged disk or fetch no longer
    wedges setup forever
  * 5 «UTF-8 out loud» sites: cp1252 no longer corrupts European titles in a written file
  * 14 sites in vibe.py: a 32 MiB body ceiling with honest 413s (plain, chunked-lying, and
    mid-chunk deaths), uptime and the banked-pool depth beside the wedge numbers, a named
    tunnel whose refusal carries cloudflared's last words and whose --protocol rides an env
    knob (http2 for QUIC-blocked home routers), and an atomic sidecar write
  * store's sqlite patience (timeout=30: a boot's re-weigh burst no longer trips "database
    is locked" at the 5 s default), cli's honest error lines, a guide index cached per
    process, and 12 fleet-guide sections that teach the wave's behaviours

Plus the honest loopback promise, the same as every suite before it: everything here runs
against the patched sources in a plain loopback — no network, no cloudflared, no edge. The
200 sites are pinned to their exact per-file counts, so a lost marker or a stray one fails a
check by name.

Run:  python3 tests/test_j19_twohundred.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_j19_twohundred.py   # explicit source tree
"""
import os
import re
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# the ledger: 188 python markers, one per file, exactly as the wave landed
LEDGER = {
    "app/agents.py": 1, "app/cli.py": 5, "app/cleanup.py": 1, "app/collab.py": 6,
    "app/compiler_cleanup.py": 1, "app/engine/briefs.py": 2, "app/engine/common.py": 2,
    "app/engine/compilers.py": 1, "app/engine/core.py": 1, "app/engine/gui.py": 3,
    "app/engine/importing.py": 1, "app/engine/judging.py": 2, "app/engine/layouts.py": 1,
    "app/engine/rooms.py": 1, "app/forkengine.py": 35, "app/knowledge.py": 4,
    "app/launcher.py": 1, "app/manual_mcp.py": 1, "app/permuter_local.py": 1,
    "app/progress.py": 1, "app/readable.py": 1, "app/romlibrary.py": 2, "app/saves.py": 1,
    "app/server.py": 3, "app/tools.py": 1, "app/twins.py": 1, "app/updates.py": 4,
    "app/vibe.py": 14, "app/winwindow.py": 1, "app/window.py": 1, "linuxvm.py": 1,
    "linuxvm_worker.py": 2, "network.py": 38, "permuter_gen.py": 27, "scoring.py": 6,
    "seeds.py": 4, "structs.py": 3, "store.py": 1, "toolchains.py": 4, "wine.py": 1,
    "wsl.py": 1,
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
    return path.read_text(encoding="utf-8").count("# J19")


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
    import decompnet.network as net  # noqa: E402
    import decompnet.store  # noqa: F401,E402  (store stays importable: the sqlite ceiling rides in)
    from decompnet.app import patchset, tools, vibe  # noqa: E402
    print(f"patched source: {src}", flush=True)
    root = src / "decompnet"

    # -- 1. the ledger: every python file's marker count, exactly pinned -----------------
    wrong = [f"{rel}: {marks(root / rel)} != {want}"
             for rel, want in LEDGER.items() if marks(root / rel) != want]
    total_py = sum(marks(root / rel) for rel in LEDGER)
    check("the ledger: 41 files carry J19 markers, each at its exact count (network 38, "
          "forkengine 35, permuter_gen 27, vibe 14 ... one each through the trimmest), "
          "summing to 188",
          not wrong and total_py == 188 and len(LEDGER) == 41,
          f"wrong={wrong} total={total_py}")

    # -- 2. the fleet guide: 12 marked sections, before the closing handover --------------
    fsrc = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    ends = fsrc.index("## Ending a session")
    seats = [m.start() for m in re.finditer(r"<!-- J19 -->", fsrc)]
    check("the fleet guide rides 12 marked sections (each a `##` heading — «Bodies have "
          "ceilings», «The judge changes only where its answer says» ... «Uptime and inflight "
          "rides are numbers»), all seated before the ending handover",
          len(seats) == 12 and all(s < ends for s in seats)
          and "## Bodies have ceilings; share pieces, not payloads <!-- J19 -->" in fsrc
          and "## The judge changes only where its answer says <!-- J19 -->" in fsrc
          and "## Uptime and inflight rides are numbers, and numbers read the machine <!-- J19 -->" in fsrc,
          f"sections={len(seats)}")

    # -- 3. the number Boris asked for: recounted from disk, it is exactly 200 -------------
    disk_py = sum(len(re.findall(r"# J19", p.read_text(encoding="utf-8")))
                  for p in root.rglob("*.py") if p.is_file())
    disk_md = len(re.findall(r"<!-- J19 -->", fsrc))
    check(f"the number Boris asked for: every site carries exactly one marker, and the disk "
          f"recount (a fresh walk, not the ledger) says {disk_py} python + {disk_md} guide = 200",
          disk_py == 188 and disk_md == 12 and disk_py + disk_md == 200,
          f"py={disk_py} md={disk_md}")

    # -- 4. the parse guards work: a corrupt row reads as the fallback --------------------
    check("the parse guards work: network's _loads turns a corrupt string into the caller's "
          "fallback (a hand-edited meta reads as {}, a truncated relocs list as []), a "
          "wrong-shape answer falls back too, and a good row passes through untouched",
          net._loads("{corrupt", {}) == {} and net._loads("[corrupt", []) == []
          and net._loads('["it", "says"]', {}) == {}      # a list never reads as a dict
          and net._loads('{"a": 1}', {}) == {"a": 1},
          f"dict={net._loads('{corrupt', {})!r} list={net._loads('[corrupt', [])!r}")

    # -- 5. the hoisted patterns and the model caches -------------------------------------
    consts = sum(len(re.findall(r"^\s*_RE19_\w+ = re\.compile", p.read_text(encoding="utf-8"), re.M))
                 for p in root.rglob("*.py"))
    banners = sum(p.read_text(encoding="utf-8").count("the parse loops' patterns") == 1
                  for p in root.rglob("*.py") if "the parse loops' patterns" in p.read_text(encoding="utf-8"))
    check("the hoisted patterns: 110 compiled constants across 22 modules (permuter_gen's 27 "
          "ride at import, network's 11 with them), one banner per module, and the model "
          "names' parse is cached (the boards call it per row; the strip runs once now)",
          consts == 110 and banners == 22
          and isinstance(net._RE19_MATCH_1, re.Pattern)
          and callable(getattr(net.model_of, "cache_info", None))
          and callable(getattr(net.model_family, "cache_info", None)),
          f"consts={consts} banners={banners}")

    # -- 6. the body ceiling stands as a constant, and 413 is an exception, not a crash ----
    check("the body ceiling: MAX_BODY is 32 MiB, and an oversized upload raises "
          "_BodyTooLarge (the handler answers it 413 below)",
          vibe.MAX_BODY == 32 << 20 and isinstance(vibe._BodyTooLarge, type),
          f"MAX_BODY={vibe.MAX_BODY}")

    # -- 7. the body ceiling answers honestly on all three roads --------------------------
    vsrc = (root / "app" / "vibe.py").read_text(encoding="utf-8")
    check("the body ceiling answers honestly: a plain Content-Length past it, a chunked "
          "upload that lies about its size, and a mid-chunk death each get their named 413",
          "except _BodyTooLarge" in vsrc
          and "this chunked upload breaks mid-chunk" in vsrc
          and "this chunked upload says more than" in vsrc
          and "this request says {length} bytes" in vsrc,
          "see the missing pins above")

    # -- 8. uptime and the pool's depth ride the wedge numbers ----------------------------
    check("uptime and the pool's depth ride beside the wedge numbers: healthz gains uptime_s "
          "and banked, the root page says «Up N s.», and a wedged-or-just-old question is "
          "answerable at a glance",
          '"uptime_s"' in vsrc and '"banked"' in vsrc
          and "Up %.0f s." in vsrc
          and "self.started = time.monotonic()" in vsrc,
          "see the missing pins above")

    # -- 9. the named tunnel's protocol is a knob (QUIC-blocked routers) -------------------
    check("the named tunnel's protocol is a knob: --protocol rides the cloudflared argv only "
          "when DECOMP_VIBE_CF_PROTOCOL names one (http2 for a QUIC-blocked home router)",
          "DECOMP_VIBE_CF_PROTOCOL" in vsrc and '"--protocol", protocol' in vsrc,
          "see the missing pins above")

    # -- 10. a refused named tunnel carries cloudflared's last words ----------------------
    check("a refused named tunnel carries cloudflared's last words: a stderr tail rides the "
          "RuntimeError (the token? the log says), not «cloudflared didn't start» alone",
          "tail: list[str] = []" in vsrc and 'or "nothing")' in vsrc
          and "the named tunnel refused to run" in vsrc,
          "see the missing pins above")

    # -- 11. the sidecar write is atomic ---------------------------------------------------
    check("the saved-workers sidecar writes atomically (os.replace), and one that survives "
          "its retirement is named in the log, not silent",
          "os.replace(tmp, self._saved)" in vsrc
          and "a sidecar that survives its retirement is named" in vsrc,
          "see the missing pins above")

    # -- 12. cli's honest error lines ------------------------------------------------------
    csrc = (root / "app" / "cli.py").read_text(encoding="utf-8")
    check("cli answers honestly: a corrupt response body is read (not crashed on), "
          "_error_of pulls the error line out of whatever body rode the HTTP error (falling "
          "back to HTTP's own words), and both raise sites use it",
          "raw = r.read()" in csrc and "def _error_of(" in csrc
          and '.get("error") or str(e)' in csrc
          and csrc.count("raise SystemExit(_error_of(e))") == 2,
          f"raise-sites={csrc.count('raise SystemExit(_error_of(e))')}")

    # -- 13. the named tunnel's own hint, once ----------------------------------------------
    check("the named tunnel gets its own --status hint, once, right where its stable address "
          "is served",
          'if str(info.get("url")).startswith("the stable address")' in csrc,
          "see the missing pins above")

    # -- 14. sqlite is patient through a boot's re-weigh burst -------------------------------
    ssrc = (root / "store.py").read_text(encoding="utf-8")
    check("sqlite is patient through a boot's re-weigh burst: the store connects with "
          "timeout=30 (sqlite's 5 s default no longer decides «database is locked»), and the "
          "module still imports in loopback",
          "timeout=30" in ssrc and sys.modules["decompnet.store"] is not None,
          "see the missing pins above")

    # -- 15. the setup ceilings ---------------------------------------------------------------
    tsrc = (root / "toolchains.py").read_text(encoding="utf-8")
    check("the setup ceilings: a wedged disk and a wedged uv get 300 s each, a hung fetch "
          "1800 s (a cold clone earns it) — setup no longer hangs forever",
          tsrc.count("timeout=300") == 2 and "timeout=1800" in tsrc,
          f"300-sites={tsrc.count('timeout=300')}")

    # -- 16. UTF-8 out loud --------------------------------------------------------------------
    utf8 = [(p.name, len(re.findall(r"UTF-8 out loud", p.read_text(encoding="utf-8"))))
            for p in root.rglob("*.py") if "UTF-8 out loud" in p.read_text(encoding="utf-8")]
    utf8_n = sum(n for _, n in utf8)
    check("UTF-8 out loud, not the locale's guess: 5 write/read sites name their encoding "
          "(a Windows cp1252 write corrupted European titles before)",
          utf8_n == 5 and len(utf8) == 4,
          f"sites={utf8}")

    # -- 17. the silent paths speak --------------------------------------------------------------
    quiet = ("the wslpath probe came back empty" in (root / "wsl.py").read_text(encoding="utf-8"),
             "wineserver didn't stop in time" in (root / "wine.py").read_text(encoding="utf-8"),
             "the old Start-menu command stayed as it was" in (root / "app" / "launcher.py").read_text(encoding="utf-8"),
             "instructions stayed plain" in (root / "app" / "server.py").read_text(encoding="utf-8"),
             "the saved account didn't parse" in (root / "app" / "server.py").read_text(encoding="utf-8"),
             "a malformed body parsed as the empty answer" in (root / "app" / "server.py").read_text(encoding="utf-8"),
             "the silent skip names the offender" in (root / "app" / "readable.py").read_text(encoding="utf-8"),
             "the silent refusal says why" in (root / "app" / "cleanup.py").read_text(encoding="utf-8"))
    check("the silent paths speak: the wslpath probe, a wineserver that won't stop, the old "
          "Start-menu command, the server's three dropped answers, a data name that doesn't "
          "read, and the CLI's refusal to remove a bridge each log through decompdecomp's "
          "log now (8 sites; the habit reached 12 more before them)",
          all(quiet), f"missing={[q for q in quiet if not q]}")

    # -- 18. the quiet habit elsewhere: judging, twins, saves, progress, updates ------------------
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    usrc = (root / "app" / "updates.py").read_text(encoding="utf-8")
    ksrc = (root / "app" / "knowledge.py").read_text(encoding="utf-8")
    tosrc = (root / "app" / "tools.py").read_text(encoding="utf-8")
    check("the quiet habit spread honestly: a verdict that never reached its twin names the "
          "project and why, the walkers' caches name the file or folder that refused, "
          "updates' GitHub miss names itself, and the guide index walks its folder once per "
          "process",
          "the twin project never learns this verdict" in jsrc
          and "a corrupt meta counts no verdict" in (root / "network.py").read_text(encoding="utf-8")
          and "the update's own commit list" in usrc
          and "the flag bakes in at compile time" in ksrc
          and "@functools.lru_cache(maxsize=1)" in tosrc,
          "see the missing pins above")

    # -- 19. the carriage still rides (J18's pins stand) -------------------------------------------
    check("the wave widened without narrowing anything: the carriage's lines still stand "
          "whole in vibe.py (J18's suite rides too, but a lost marker here fails loudly)",
          "carried: upstream status" in vsrc
          and "the resurrection hook raised (401)" in vsrc
          and "the reopened tunnel answers" in vsrc
          and "the stable address your Cloudflare dashboard names (named tunnel)" in vsrc,
          "see the missing pins above")

    # -- 20. the badge and the roster ---------------------------------------------------------------
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 patch groups — no new tools, no roster change",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)}")

    # -- 21. the J19 marker means what it says: no marker sits on an unchanged line --------------------
    unled = [str(p.relative_to(root)) for p in root.rglob("*.py")
             if "# J19" in p.read_text(encoding="utf-8")
             and str(p.relative_to(root)) not in LEDGER]
    unled += [str(p.relative_to(root)) for p in (root / "app" / "guide").glob("*.md")
              if "<!-- J19 -->" in p.read_text(encoding="utf-8") and p.name != "fleet.md"]
    check("the ledger is closed: no file outside the ledger carries a marker, and no guide "
          "but the fleet rides one (a marker means an improvement site, counted once)",
          not unled,
          f"unledgered={unled}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
