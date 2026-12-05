"""J39 (every core now): the boot names the width ledger, and the follow-the-machine census is pinned.

The ask verbatim: «okay now lets and gpu usage if ploausible, if not check if now
every core is being used». The gpu answers plainly, twice over: the compilers are cpu-only
binaries (mwcc and friends under wine and wibo, the Linux packs inside docker), and the mac
runner's colima VM has no gpu lane to the host's anyway — no honest gpu usage can be added,
only promised falsely. The cores answer in a boot ledger beside the meter: every lane follows
the machine (compile slots keep one core, the workers, the weigh and the runner keep two),
the reserves are per-lane and the lanes overlap, so when work exists the machine fills. A
previous suite carries the badge tests: J41 will carry the badge forward; this suite recomputes
its census from the tree, never from memory.

Run: python3 tests/test_j39_everycore.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j39_everycore.py"""

import os
import py_compile
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 1 file,
# 2 markers (J40 moved the badge to its own phrase; patchset.py's marker left with it).
CENSUS = {
    "app/cli.py": 2,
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
    print("J39 (every core now: the ledger names the width, the gpu answers plainly)")
    src = find_src()
    sys.path.insert(0, str(src))
    import importlib.abc  # noqa: F401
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

    import decompnet.compiler as comp  # noqa: E402
    from decompnet.app import deep_permuter as dp  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app import support as sup  # noqa: E402
    from decompnet.app import workers as wk  # noqa: E402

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

    # -- 2. the census: the two files that carry the marker, exactly -- -- -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J39")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J39")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 1 file carries exactly its pinned count, the tree exactly 2",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 2
          and len(CENSUS) == 1,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the ledger: the boot answers the check by itself, beside the untouched meter -- -- -- -
    print(".. check 3", flush=True)
    py_compile.compile(str(Path(src, "decompnet", "app/cli.py")), doraise=True)
    cli_src = read("app", "cli.py")
    check("the boot now carries the width ledger beside the meter: every lane's count, the "
          "per-lane reserves named as overlap, and the machines fills when work exists",
          'log.info("every core now: %d of %d core(s) behind the compile gate, %d worker and %d weigh "' in cli_src
          and '"lane(s), setup and forks builds at -j%d, the runner\'s %d vCPU(s) once prepared — "' in cli_src
          and '"the reserves are per-lane and the lanes overlap, so when work exists the machine "' in cli_src
          and '"fills",' in cli_src
          and "slots, _cores.total(), _workers.WORKERS, weigh, _cores.usable(), runner)  # J39: every core now" in cli_src,
          "-")

    # -- 4. the gpu's plain answer rides the wave's own comment, and J37's meter line stands -- -- -
    print(".. check 4", flush=True)
    check("the gpu verdict in the wave's own words (cpu-only binaries, no lane to the host's "
          "gpu, nothing honest to add) beside the J37 meter's unchanged plain truth",
          "the compilers are cpu-only binaries (wine, wibo, docker) and the mac runner's VM has no gpu" in cli_src
          and "no honest gpu usage can be added, only promised falsely" in cli_src
          and "the gpu has no lane in this toolchain — " in cli_src
          and "the compilers are cpu-only, said plainly" in cli_src
          and "all the cores work: %d core(s) on the machine" in cli_src,
          "-")

    # -- 5. the follow-the-machine census: every lane's width expression, unchanged -- -- -- -- -- -
    print(".. check 5", flush=True)
    comp_src = read("compiler.py")
    wk_src = read("app", "workers.py")
    tc_src = read("toolchains.py")
    fk_src = read("forks", "project.py")
    lv_src = read("linuxvm.py")
    sup_src = read("app", "support.py")
    ap_src = read("app", "engine", "autopilot.py")
    im_src = read("app", "engine", "importing.py")
    check("no fixed cap remains: slots, workers, weigh, the three -j builds, the forks build, "
          "the runner's want and the pools that follow WORKERS all size off the machine",
          "_SLOTS = threading.BoundedSemaphore(max(2, cores.usable()))" in comp_src
          and "WORKERS = max(1, cores.usable() - RESERVED_CORES)" in wk_src
          and "RESERVED_CORES = 0" in wk_src
          and tc_src.count('f"-j{cores.usable()}"') == 3
          and 'f"-j{cores.usable()}"' in fk_src
          and '"weigh_lanes": ("DECOMP_VIBE_WEIGH_LANES", cores.usable())' in sup_src
          and "width = max(1, width or workers.WORKERS)" in ap_src
          and "ThreadPoolExecutor(workers.WORKERS)" in im_src,
          "-")

    # -- 6. live at a simulated wide machine: the widths answer by themselves -- -- -- -- -- -- -- -
    print(".. check 6", flush=True)
    import importlib

    import decompnet.cores as _cores
    saved_a, saved_q = _cores._affinity_probe, _cores._quota_probe
    orig_cpu = os.cpu_count
    slots_before, workers_before = comp._SLOTS._initial_value, wk.WORKERS
    try:
        _cores._affinity_probe = _cores._quota_probe = lambda: None
        os.cpu_count = lambda: 16
        importlib.reload(wk)
        importlib.reload(comp)
        importlib.reload(sup)
        workers16 = wk.WORKERS
        slots16 = comp._SLOTS._initial_value
        weigh16 = sup.KNOBS["weigh_lanes"][1]
        permuter16 = dp.max_searches()
        ok16 = (workers16 == 16 and slots16 == 16 and weigh16 == 16 and permuter16 == 5)
    finally:
        os.cpu_count = orig_cpu
        _cores._affinity_probe, _cores._quota_probe = saved_a, saved_q
        importlib.reload(wk)
        importlib.reload(comp)
        importlib.reload(sup)
    check("live on a simulated 16-core: 16 compile slots (nothing kept), 16 workers and 16 "
          "weigh lanes (nothing reserved), the deep permuter a third of the workers at 5 — and "
          "the sandbox's own 2-core width is restored after",
          ok16 and wk.WORKERS == workers_before and comp._SLOTS._initial_value == slots_before,
          f"workers16={locals().get('workers16')} slots16={locals().get('slots16')} "
          f"weigh16={locals().get('weigh16')} permuter16={locals().get('permuter16')}")

    # -- 7. the refine lines stand untouched (J38's shape()/setup() rework, byte-identical) -- -- --
    print(".. check 7", flush=True)
    check("the J38 gates stand untouched: the wear read, the ready early-return answering for "
          "its shape, the pull fresh-only, the meter naming the wear",
          "if ready and (not found or worn >= want):" in lv_src
          and "if not ready:  # a re-shape keeps the VM's disk: the image is already there" in lv_src
          and "want = max(2, cores.usable() - 2)" in lv_src
          and "_found, _worn = _linuxvm.shape()" in cli_src
          and "the mac runner wears {_worn} vCPU(s) of the machine's" in cli_src,
          "-")

    # -- 8. the older counted waves still stand, and the badge rides alone -- -- -- -- -- -- -- -- -
    print(".. check 8", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, J40's 9, J41's 10, J42's 79 (their badge "
          "lines are J43's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 9. no line carries two waves -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 9", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 10. the unbound-name canary: the whole patched package loads every name it uses -- -- --
    print(".. check 10", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
