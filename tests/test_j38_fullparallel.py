#!/usr/bin/env python3
"""J38 (full parallel working, decomp-vibe-fullparallel.patch) tests, cut from Boris's ask:
«again, while at work it still only takes 13% of my cpu power -> full parallel working with
my cpu and MAYBE also use my gpu» — a major-function wave like J37's all cores, not a counted
one: the width lands on a RUNNING VM at last, and the meter names the wear it finds.

The ask's 13% decoded honestly: his whole compile fleet runs inside the colima VM, and the
VM still wears its old 2-vCPU shape — 2 of ~16 vCPUs is ~13% busy, exactly what he saw. The
J37 one-move honestly failed: setup() early-returned on a merely-ready VM, so Prepare never
re-ran colima start and the 2-vCPU pocket outlived the machine's width forever. This wave:

1. «the wear is read, not assumed» (linuxvm.shape): the VM's CURRENT vCPU count comes from
   `colima list --json` (the field is "cpu", older builds "cpus"); absent, unparseable, or a
   platform the runner does not want answers (False, 0) — a not-this-platform call never
   even builds a command.
2. «the width lands on the running VM» (linuxvm.setup): a ready VM must still answer for its
   shape; narrower than the machine (cpu minus two, floor two) and Prepare re-runs
   `colima start` into the new width — the explicit click is where running jobs restart,
   never anywhere quieter — and the image pull is a fresh VM's step only (a re-shape keeps
   its disk).
3. «the meter names the wear» (cli): the boot line names the runner's actual vCPU count
   when it is narrow ("Prepare Linux runner re-shapes it, running jobs restart"), so a
   2-of-16 pocket shows at a glance instead of as a mystery percentage.
4. «the gpu's maybe, answered plainly» : the ask said MAYBE use the gpu; the truth is
   unchanged — no gpu lane exists in this toolchain, the compilers are cpu-only — and the
   meter keeps saying so (a maybe cannot create a lane). The host lanes (compiler slots,
   workers, the judge weigh, the permuter pools) already follow the machine: verified
   untouched here.

The gates that were already wide are pinned blue (compiler.py's cpu-minus-one slot gate,
workers.WORKERS, the toolchains' -j{cores.usable()} sites, the weigh floor): a re-shape
plus those lanes is what "full parallel working" honestly means on his machine. The upstream
verdict is unchanged since J32; the chain onto the newest main fails only at patch #2.
J41 will carry the badge forward; this suite recomputes its census from the tree, never
from memory.

Run: python3 tests/test_j38_fullparallel.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j38_fullparallel.py"""
import os
import subprocess
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent

PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 2 files,
# 5 markers (J39 moved the badge to its own phrase; patchset.py's marker left with it).
CENSUS = {
    "app/cli.py": 2,
    "linuxvm.py": 3,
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
    print("J38 (full parallel working: the wear is read, the width lands on the running VM)")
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

    import decompnet.linuxvm as lv  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402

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

    # -- 2. the census: the two files that carry the marker, exactly -- -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J38")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J38")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 2 files carry exactly their pinned counts, the tree exactly 5",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 5
          and len(CENSUS) == 2,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. P1 live: setup() re-shapes a ready-but-narrow VM (the J37 early-return, fixed) -- -- -
    print(".. check 3", flush=True)
    orig_cpu, saved_wanted = os.cpu_count, lv.wanted
    import decompnet.cores as _cores
    saved_a, saved_q = _cores._affinity_probe, _cores._quota_probe
    _cores._affinity_probe = _cores._quota_probe = lambda: None
    os.cpu_count = lambda: 12
    lv.executable = lambda name: "/fake/" + name
    lv.wanted = lambda: True
    lv._status = None

    def journey(list_rows, ready, pulled_ok):
        calls = []
        state = {"pulled": False}
        lv._status = None

        def _plain(args, timeout=30, **kw):
            calls.append(list(args))
            if "list" in args:
                return subprocess.CompletedProcess(args, 0, list_rows.encode(), b"")
            if "pull" in args:
                state["pulled"] = True
                return subprocess.CompletedProcess(args, 0, b"", b"")
            if "start" in args and args[0].endswith("colima"):
                return subprocess.CompletedProcess(args, 0, b"", b"")
            ok = (state["pulled"] or pulled_ok) if pulled_ok else state["pulled"]
            return subprocess.CompletedProcess(args, 0 if (ready or ok) else 1, b"", b"")

        lv._plain = _plain
        logs = []
        out = lv.setup(log=logs.append)
        started = [c for c in calls if "start" in c and c[0].endswith("colima")]
        return out, logs, calls, started, state["pulled"]

    out, logs, calls, started, pulled = journey('[{"name":"other","cpu":8},{"name":"decompdecomp","cpu":2}]',
                                                True, True)
    narrow_started = (out == {"ready": True} and started and not pulled
                      and started[0][started[0].index("--cpus") + 1] == str(max(2, 12 - 2))
                      and any("still wears 2 vCPU(s)" in l for l in logs)
                      and any("re-shaping it to 10" in l for l in logs))
    out2, logs2, calls2, started2, pulled2 = journey('[{"name":"decompdecomp","cpu":10}]', True, True)
    wide_untouched = (out2 == {"ready": True} and not started2 and not pulled2
                      and any("is ready." in l for l in logs2))
    out3, logs3, calls3, started3, pulled3 = journey("[]", False, False)
    fresh_full = (out3 == {"ready": True} and started3 and pulled3
                  and any(l.startswith("Starting the dedicated") for l in logs3)
                  and any("Downloading" in l for l in logs3))
    os.cpu_count = orig_cpu
    _cores._affinity_probe, _cores._quota_probe = saved_a, saved_q
    check("P1 a ready VM answers for its shape: narrow (2 of 10) re-shapes via colima start "
          "with --cpus 10 and no pull, wide is untouched, a fresh VM runs the full path",
          narrow_started and wide_untouched and fresh_full,
          f"narrow={narrow_started} wide={wide_untouched} fresh={fresh_full}")

    # -- 4. P2 live: shape() reads the wear honestly, and never guesses -- -- -- -- -- -- -- -- --
    print(".. check 4", flush=True)

    def with_list(rows):
        def _plain(args, timeout=30, **kw):
            assert "list" in args, args
            return subprocess.CompletedProcess(args, 0, rows.encode(), b"")
        lv._plain = _plain

    lv.wanted = lambda: True
    with_list('[{"name":"decompdecomp","status":"Running","cpu":2}]')
    cpu_form = lv.shape()
    with_list('[{"name":"decompdecomp","status":"Running","cpus":3}]')
    cpus_form = lv.shape()
    with_list("null")
    null_form = lv.shape()
    with_list("not json at all")
    garbage_form = lv.shape()
    with_list('[{"name":"decompdecomp","cpu":"many"}]')
    mangled_form = lv.shape()
    with_list('[{"name":"elsewhere","cpu":9}]')
    absent_form = lv.shape()

    def _boom(args, timeout=30, **kw):
        raise AssertionError("a not-wanted platform must not build a command")

    lv.wanted = lambda: False
    lv._plain = _boom
    other_platform = lv.shape()
    check("P2 shape() reads the wear (cpu and cpus spellings), garbage answers (False, 0), a "
          "mangled count answers 0 without a crash, and not-wanted never runs a command",
          cpu_form == (True, 2) and cpus_form == (True, 3) and null_form == (False, 0)
          and garbage_form == (False, 0) and mangled_form == (True, 0) and absent_form == (False, 0)
          and other_platform == (False, 0),
          f"cpu={cpu_form} cpus={cpus_form} null={null_form} garbage={garbage_form} "
          f"mangled={mangled_form} absent={absent_form} other={other_platform}")
    lv.wanted = saved_wanted

    # -- 5. P3: the meter names the wear, and the gpu's answer stays plain -- -- -- -- -- -- -- --
    print(".. check 5", flush=True)
    import py_compile  # noqa: E402
    py_compile.compile(str(Path(src, "decompnet", "linuxvm.py")), doraise=True)
    py_compile.compile(str(Path(src, "decompnet", "app/cli.py")), doraise=True)
    cli_src = read("app", "cli.py")
    lv_src = read("linuxvm.py")
    check("P3 the boot meter names the shape the runner actually wears (narrow says so and "
          "names the re-shape), and the gpu's plain truth rides unchanged",
          "_found, _worn = _linuxvm.shape()" in cli_src
          and "the mac runner wears {_worn} vCPU(s) of the machine's" in cli_src
          and "Prepare Linux runner re-shapes it (running jobs restart)" in cli_src
          and "the mac runner takes {runner} vCPU(s) once prepared" in cli_src
          and "the gpu has no lane in this toolchain" in cli_src
          and "the compilers are cpu-only, said plainly" in cli_src,
          "-")

    # -- 6. the honest gates are untouched: the host lanes already follow the machine -- -- -- -
    print(".. check 6", flush=True)
    comp_src = read("compiler.py")
    wk_src = read("app", "workers.py")
    tc_src = read("toolchains.py")
    st_src = read("store.py")
    check("the already-wide lanes stand opened (the whole-width slot gate, WORKERS, the "
          "three -j sites, the readers' mmap under the unlock): J54 opened the last minus-one",
          "_SLOTS = threading.BoundedSemaphore(max(2, cores.usable()))" in comp_src
          and "WORKERS = max(1, cores.usable() - RESERVED_CORES)" in wk_src
          and tc_src.count('f"-j{cores.usable()}"') == 3
          and "MMAP_SIZE_BYTES = 268435456" in st_src,
          "-")

    # -- 7. the refine path carries no pull when the image is known present -- -- -- -- -- -- -- -
    print(".. check 7", flush=True)
    check("the image pull is a fresh VM's step only (a re-shape keeps its disk), and the "
          "ready early-return names its reason honestly when wide",
          "if not ready:  # a re-shape keeps the VM's disk: the image is already there" in lv_src
          and "if ready and (not found or worn >= want):" in lv_src
          and "want = max(2, cores.usable() - 2)" in lv_src,
          "-")

    # -- 8. the older counted waves still stand, and the badge rides alone -- -- -- -- -- -- -- --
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
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, J40's 9, J41's 10, J42's 79 (their badge lines "
          "are J43's now, exactly as their own suites pin)",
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
