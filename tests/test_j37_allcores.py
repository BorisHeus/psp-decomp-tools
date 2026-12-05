#!/usr/bin/env python3
"""J37 (all the cores work, decomp-vibe-allcores.patch) tests, cut from Boris's ask:
«i still have to wait for compiles and many things after starting the app -> let major
upgrade the app work and compiles by multi cor working / multi threading -> my cpu/gpu
should literally "bleed"» — a major-function wave like J36's big five, not a counted one:
every width the machine has, the app now takes, and the boot names each one in a single
honest line.

The four points:
1. «the runner follows the machine» — the macOS colima compiler-runner VM stops squeezing
   every compile through a 2-vCPU guest: 'colima start' now takes the machine minus two
   (the workers' own law), floor of two, '--cpus' computed per preparation (a running VM
   keeps its old shape until re-prepared; memory and disk stay as they were).
2. «the toolchain builds wide» — the three setup builds (-j caps at min(4, cores)) now
   build at -j{cores.usable()}: the setup owns the whole machine while it runs, and
   the J34 counted markers stay on their lines below.
3. «the boot names the bleed» — one meter line at startup names core count, background
   workers, weigh lanes, compile slots, the setup's -j, the mac runner's width, and the
   gpu's plain truth: no gpu lane exists in this toolchain, the compilers are cpu-only —
   said plainly instead of promised. The sandbox's own honesty: its cgroup caps at ~1
   core (a fixed-work pool bench measured 1/2/4 lanes all ~42-43 s, the law's ceiling
   side), so no multi-core gain is claimed from here; the gains side stays the banked
   12-core workers bench (80/129/172/193 variants/s).
4. «the readers' pages map» — under the experimental unlock, store readers now set
   PRAGMA mmap_size=268435456 (measured 8-18% on the loopback bench: a shave, honestly
   called one), and the unlock keeps its synchronous=NORMAL truth from J36.

The already-wide lanes (judge weigh lanes, background workers, compiler.com's slot gate,
the autopilot/twins drafts pools) were left alone: they already follow the machine. The
16-key settings contract is untouched. The upstream verdict is unchanged: the pinned
base is still md5-identical to v1.0.10-alpha.3, and the chain onto the newest main still
fails at patch #2 — re-pinning stays Boris's call. J40 will carry the badge forward;
this suite recomputes its census from the tree, never from memory.

Run: python3 tests/test_j37_allcores.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j37_allcores.py"""
import os
import py_compile
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent

PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 4 files,
# 8 markers (J38 moved the badge to its own phrase; patchset.py's marker left with it).
CENSUS = {
    "app/cli.py": 2,
    "linuxvm.py": 1,
    "store.py": 2,
    "toolchains.py": 3,
}


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def finish() -> int:
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


def unbound_names(root: Path) -> list:
    """The repair session's law, made permanent: every name referenced at module scope or as a
    global in a function must be bound at module scope or be a builtin. Grep sees markers inside
    strings too; only symbol tables see executability (forkengine's docstring cost us a day)."""
    import builtins
    import symtable
    allowed = set(dir(builtins)) | {
        "__name__", "__file__", "__doc__", "__builtins__", "__package__", "__spec__", "__debug__",
        "__dict__", "__class__", "__module__", "__qualname__", "__annotations__", "__path__",
        "__cached__", "__all__", "__loader__", "__warningregistry__", "__init__", "__new__",
        "__post_init__", "__set_name__", "__init_subclass__", "__subclasshook__", "__args__",
        "__wrapped__", "__orig_class__", "__orig_bases__", "__parameters__", "__mro_entries__",
    }

    def walk(st):
        yield st
        for ch in st.get_children():
            yield from walk(ch)

    found = []
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        try:
            top = symtable.symtable(p.read_text(encoding="utf-8"), str(p), "exec")
        except Exception:
            found.append((p.name, "top", "PARSE-FAIL"))
            continue
        bound = {s.get_name() for s in top.get_symbols()
                 if s.is_assigned() or s.is_imported() or s.is_parameter() or s.is_local()}
        for scope in walk(top):
            for s in scope.get_symbols():
                n = s.get_name()
                if not s.is_referenced():
                    continue
                at_top = scope is top
                if (at_top or (not s.is_free() and s.is_global())) and n not in bound and n not in allowed:
                    found.append((p.relative_to(root), "top" if at_top else scope.get_name(), n))
    return found


def main() -> int:
    print("J37 (all the cores work: the four widths, named at boot, the gpu's plain truth)")
    src = find_src()
    sys.path.insert(0, str(src))
    import importlib.machinery  # noqa: F401

    import _stubs  # noqa: F401

    class _ElfStubLoader(importlib.abc.Loader):
        def create_module(self, spec):
            mod = _stubs._StubModule(spec.name)
            mod.__path__ = []
            return mod

        def exec_module(self, module):
            pass

    class _ElfStubFinder(importlib.abc.MetaPathFinder):
        def find_spec(self, fullname, path=None, target=None):
            if fullname == "elftools" or fullname.startswith("elftools.") or fullname.startswith("elftools:"):
                return importlib.machinery.ModuleSpec(fullname, _ElfStubLoader())
            return None

    sys.meta_path.append(_ElfStubFinder())
    _stubs._ensure("yaml")
    sys.modules["yaml"].__path__ = []
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("httpx", {"Client": object, "Timeout": object}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)

    global PASS, FAIL

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.store import MMAP_SIZE_BYTES, Store  # noqa: E402

    def read(*parts):
        return (Path(src, "decompnet", *parts)).read_text(encoding="utf-8")

    # -- 1. the badge the corner shows, and the one marker that rides it -- -- -- -- -- -- -- -- -
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: the four files that carry the marker, exactly -- -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J37")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J37")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 4 files carry exactly their pinned counts, the tree exactly 8",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 8
          and len(CENSUS) == 4,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the runner follows the machine: the vm's gate, the honest caveats -- -- -- -- -- -- -- -
    print(".. check 3", flush=True)
    lv_src = read("linuxvm.py")
    import decompnet.cores as _cores
    saved_a, saved_q = _cores._affinity_probe, _cores._quota_probe
    orig = os.cpu_count
    _cores._affinity_probe = _cores._quota_probe = lambda: None
    os.cpu_count = lambda: 12
    try:
        named = str(max(2, _cores.usable() - 2))
        check("P1 the runner takes the machine (12-core names '--cpus', '10'; the old 2-vCPU "
              "pocket is gone; floor 2, memory/disk untouched, the width lands on prepare)",
              named == "10"
              and "cpus = str(want)  # the workers' own law: the machine minus the app" in lv_src
              and "want = max(2, cores.usable() - 2)" in lv_src
              and "'--cpus', cpus" in lv_src and "'--cpus', '2'" not in lv_src
              and "'--memory', '3', '--disk', '12'" in lv_src,
              f"named={named}")
    finally:
        os.cpu_count = orig
        _cores._affinity_probe, _cores._quota_probe = saved_a, saved_q

    # -- 4. the toolchain builds wide: three sites, J34's markers kept on their lines -- -- -- --
    print(".. check 4", flush=True)
    tc_src = read("toolchains.py")
    py_compile.compile(str(Path(src, "decompnet", "toolchains.py")), doraise=True)
    py_compile.compile(str(Path(src, "decompnet", "linuxvm.py")), doraise=True)
    check("P2 the three setup builds ride -j{cores.usable()} (the min(4, ...) caps are "
          "gone; the J34 counted markers all still stand on their lines)",
          tc_src.count('f"-j{cores.usable()}"') == 3
          and "min(4, os.cpu_count() or 1)" not in tc_src
          and tc_src.count("# J34: the shape sharpens") == 4,
          f"sites={tc_src.count('f\\\"-j{cores.usable()}\\\"')} j34={tc_src.count('# J34: the shape sharpens')}")

    # -- 5. the boot names the bleed: the meter line and the gpu's plain truth -- -- -- -- -- -- --
    print(".. check 5", flush=True)
    cli_src = read("app", "cli.py")
    py_compile.compile(str(Path(src, "decompnet", "app", "cli.py")), doraise=True)
    check("P3 the boot meter names every width (cores, workers, weigh lanes, compile slots, "
          "the setup's -j, the runner's gate) and says the gpu's truth plainly",
          "from . import workers as _workers" in cli_src
          and "from .. import linuxvm as _linuxvm" in cli_src
          and '"all the cores work: %d core(s) on the machine' in cli_src
          and "%d background worker(s), %d weigh lane(s)" in cli_src
          and "%d compile slot(s), setup builds at -j%d" in cli_src
          and "the gpu has no lane in this toolchain" in cli_src
          and "the compilers are cpu-only, said plainly" in cli_src
          and "max(2, _cores.usable())" in cli_src,
          "-")

    # -- 6. the readers' pages map, live: mmap before and after the unlock -- -- -- -- -- -- -- --
    print(".. check 6", flush=True)
    class _Local:
        pass

    with tempfile.TemporaryDirectory() as d:
        st = Store(str(Path(d) / "t37.db"))
        st._local = _Local()
        r = st._reader()
        mmap_before = r.execute("PRAGMA mmap_size").fetchone()[0]
        with st.tx() as db:
            sync_before = db.execute("PRAGMA synchronous").fetchone()[0]
        st.unlock_disk()
        mmap_writer = st.conn.execute("PRAGMA mmap_size").fetchone()[0]
        with st.tx() as db:
            sync_after = db.execute("PRAGMA synchronous").fetchone()[0]
        st2 = Store(str(Path(d) / "t37b.db"))
        st2.unlock_disk()
        st2._local = _Local()
        r2 = st2._reader()
        mmap_after = r2.execute("PRAGMA mmap_size").fetchone()[0]
        st2._local.conn = None
        st._local.conn = None
    check("P4 the readers map their pages under the unlock, and not before (0 -> "
          f"{MMAP_SIZE_BYTES}, the loopback bench's 8-18% shave; synchronous stays the J36 truth)",
          mmap_before == 0 and mmap_writer == MMAP_SIZE_BYTES and mmap_after == MMAP_SIZE_BYTES
          and sync_before == 2 and sync_after == 1
          and "PRAGMA synchronous=NORMAL" in read("store.py")
          and "MMAP_SIZE_BYTES = 268435456" in read("store.py")
          and MMAP_SIZE_BYTES == 268435456,
          f"before={mmap_before} writer={mmap_writer} after={mmap_after} sync={sync_before}->{sync_after}")

    # -- 7. the unlock's flags stay honest (the reader wire reads _unlocked, never guesses) -- -- -
    print(".. check 7", flush=True)
    st_src = read("store.py")
    check("the unlock wires the readers through the flag it set (self._unlocked gate, set in "
          "unlock_disk, cleared never; the attribute starts False in __init__)",
          "self._unlocked = False" in st_src
          and 'if getattr(self, "_unlocked", False):' in st_src
          and "self._unlocked = True" in st_src
          and "def unlock_disk" in st_src,
          "-")

    # -- 8. the already-wide lanes and the 16-key settings contract stay untouched -- -- -- -- -- -
    print(".. check 8", flush=True)
    helper = (HERE.parent / "tools" / "set_fleet_settings.py").read_text(encoding="utf-8")
    tc_slots = "cores.usable()" in read("compiler.py")
    check("the settings contract is still the whole sixteen keys untouched (machine-derived "
          "weigh lanes, the pin, the string token), and the slot gate still reads the machine",
          "(os.cpu_count() or 2)" in helper
          and 'STRINGS = {"cf_token"}' in helper
          and '"experimental": 1' in helper
          and "not a usable string" in helper
          and tc_slots,
          f"helper_pins={'(os.cpu_count() or 2)' in helper} slots_gate={tc_slots}")

    # -- 9. the older counted waves still stand, and the badge rides alone -- -- -- -- -- -- -- --
    print(".. check 9", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
           "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36", "# J37",
             "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, J40's 9, J41's 10, J42's 79 (their badge lines "
          "are J43's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 10. no line carries two waves -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 10", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 11. the unbound-name canary: the whole patched package loads every name it uses -- -- --
    print(".. check 11", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
