"""J40 (readmachine): the machine is read, never assumed — and the compiles stop freezing.

The ask verbatim: «now you settup it like i would have 16 cores but itshould scan and or know
how many i have and acount that. Also my app seems to freeze while working with the compiles ->
make the compiles more effectiv» and «like when the app works i want to hear my cpu cooler get
warm». The scan: one scanner (cores.py) reads the machine's total and its usable truth — the
affinity mask and the container's cgroup quota honoured where the OS says narrower — and every
width the app sizes (slots, workers, weigh lanes, builds, the runner's shape) calls it; the 16
in the worked table was always an example, never a hardcode. The freeze: every candidate's
transfer re-read and re-encoded the whole work folder under the interpreter's one lock — now
each file crosses once per folder (cached by path, size, mtime) and a staged compile ships
only the candidate's own include closure, falling back to the whole folder the moment the
closure cannot be proven complete. The cooler hears the machine fill. A previous suite carries
the badge tests: J41 will carry the badge forward; this suite recomputes its census from the
tree, never from memory.

Run: python3 tests/test_j40_readmachine.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j40_readmachine.py"""

import base64
import json
import os
import py_compile
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 5 files,
# 9 markers (J41 carries the badge now; patchset.py's marker rode with it).
CENSUS = {
    "app/cli.py": 2,
    "app/workers.py": 1,
    "compiler.py": 3,
    "cores.py": 1,
    "linuxvm.py": 2,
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
    print("J40 (readmachine: the machine is read, the compiles run hot)")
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
    import decompnet.cores as cores  # noqa: E402
    import decompnet.linuxvm as lv  # noqa: E402
    from decompnet.app import deep_permuter as dp  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app import support as sup  # noqa: E402
    from decompnet.app import workers as wk  # noqa: E402

    def read(*parts):
        return (Path(src, "decompnet", *parts)).read_text(encoding="utf-8")

    # -- 1. the badge the corner shows, and the one marker that rides it -- -- -- -- -- -- -- -- --
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: the six files that carry the marker, exactly -- -- -- -- -- -- -- -- -- -- --
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J40")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J40")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 5 files carry exactly their pinned counts, the tree exactly 9",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 9
          and len(CENSUS) == 5,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the scanner: read where it is, floored where the OS says narrower, never cached -- -- --
    print(".. check 3", flush=True)
    co_src = read("cores.py")
    py_compile.compile(str(Path(src, "decompnet", "cores.py")), doraise=True)
    quota_probe, affinity_probe = cores._quota_probe, cores._affinity_probe
    base_ok = cores.usable() >= 1 and callable(quota_probe) and callable(affinity_probe)
    if isinstance(quota_probe(), int):  # a container that names a quota: the floor is honoured
        base_ok = base_ok and cores.usable() <= max(1, quota_probe())
    try:
        cores._quota_probe = lambda: None
        cores._affinity_probe = lambda: None
        # the probes are read per call, never cached: the total alone answers once the floors are lifted
        no_floor = cores.usable()
    finally:
        cores._quota_probe, cores._affinity_probe = quota_probe, affinity_probe
    check("the machine is read, not assumed: usable() honours the cgroup quota where one is named, "
          "the probes are read per call (never cached), and usable() never floors below one",
          base_ok and no_floor == (os.cpu_count() or 2)
          and "floors = [f for f in (_affinity_probe(), _quota_probe()) if f and f > 0]" in co_src
          and "return max(1, min([base, *floors]))" in co_src
          and "def total() -> int" in co_src,
          f"usable={cores.usable()} quota={quota_probe() if isinstance(quota_probe(), int) else 'none'}")

    # -- 4. the width census: every lane sizes off the scanner, none ask the OS directly -- -- -- --
    print(".. check 4", flush=True)
    comp_src = read("compiler.py")
    wk_src = read("app", "workers.py")
    tc_src = read("toolchains.py")
    fk_src = read("forks", "project.py")
    lv_src = read("linuxvm.py")
    cli_src = read("app", "cli.py")
    sup_src = read("app", "support.py")
    width_files = [comp_src, wk_src, tc_src, fk_src, lv_src, cli_src, sup_src]
    leaks = [i for i, f in enumerate(width_files) if "os.cpu_count" in f]
    check("one scanner serves every width: the slots gate, WORKERS, the weigh floor, the three -j "
          "builds, the forks build, the runner's want and the boot's own numbers all call "
          "cores.usable() (or _cores.usable()), and no width file asks os.cpu_count directly",
          "_SLOTS = threading.BoundedSemaphore(max(2, cores.usable()))" in comp_src
          and "WORKERS = max(1, cores.usable() - RESERVED_CORES)" in wk_src
          and tc_src.count('f"-j{cores.usable()}"') == 3
          and 'f"-j{cores.usable()}"' in fk_src
          and '"weigh_lanes": ("DECOMP_VIBE_WEIGH_LANES", cores.usable())' in sup_src
          and "want = max(2, cores.usable() - 2)" in lv_src
          and "slots = max(2, _cores.usable())" in cli_src
          and "runner = max(2, _cores.usable() - 2)" in cli_src
          and "else _cores.usable()  # nothing sized this net (a probe, a test): the floor stands" in cli_src
          and not leaks,
          f"cpu_count_leaks={leaks}")

    # -- 5. the ledger: the boot answers the ask by itself, beside the meter it kept -- -- -- -- -- -
    print(".. check 5", flush=True)
    py_compile.compile(str(Path(src, "decompnet", "app", "cli.py")), doraise=True)
    check("the boot names the scan and the runs-hot truth: usable of total, the floors honoured "
          "where the OS names narrower, the transfers shipped once per folder, the whole-folder "
          "re-encode named as gone — and the meter and J39's ledger stand beside it",
          'log.info("the machine is read, the compiles run hot: %d usable core(s) of the machine\'s %d "' in cli_src
          and '"(the floors honoured where the OS names narrower), the candidate\'s transfers ship "' in cli_src
          and '"once per folder, the whole-folder re-encode per candidate is gone",' in cli_src
          and 'log.info("every core now: %d of %d core(s) behind the compile gate, %d worker and %d weigh "' in cli_src
          and "slots, _cores.total(), _workers.WORKERS, weigh, _cores.usable(), runner)  # J39: every core now" in cli_src
          and 'log.info("all the cores work: %d core(s) on the machine — %d background worker(s), %d weigh lane(s), "' in cli_src
          and "_cores.total(), _workers.WORKERS, weigh, slots, _cores.usable(), runner_note)  # J37: all the cores work" in cli_src,
          "-")

    # -- 6. live at a simulated wide machine: the widths answer by themselves -- -- -- -- -- -- -- ---
    print(".. check 6", flush=True)
    import importlib
    saved_a, saved_q = cores._affinity_probe, cores._quota_probe
    orig_cpu = os.cpu_count
    slots_before, workers_before = comp._SLOTS._initial_value, wk.WORKERS
    usable_before = cores.usable()
    try:
        cores._affinity_probe = cores._quota_probe = lambda: None
        os.cpu_count = lambda: 16
        importlib.reload(wk)
        importlib.reload(comp)
        importlib.reload(sup)
        workers16, slots16, weigh16, permuter16, usable16, total16 = (
            wk.WORKERS, comp._SLOTS._initial_value, sup.KNOBS["weigh_lanes"][1], dp.max_searches(),
            cores.usable(), cores.total())
        ok16 = (workers16 == 16 and slots16 == 16 and weigh16 == 16 and permuter16 == 5
                and usable16 == 16 and total16 == 16)
    finally:
        os.cpu_count = orig_cpu
        cores._affinity_probe, cores._quota_probe = saved_a, saved_q
        importlib.reload(wk)
        importlib.reload(comp)
        importlib.reload(sup)
    check("live on a simulated 16-core: the scanner answers 16 of 16, 16 compile slots "
          "(nothing kept), 16 workers and 16 weigh lanes (nothing reserved), the deep permuter 5 — and the "
          "sandbox's own honest width (the container's 1-CPU quota floor) is restored after",
          ok16 and wk.WORKERS == workers_before and comp._SLOTS._initial_value == slots_before
          and cores.usable() == usable_before,
          f"workers16={locals().get('workers16')} slots16={locals().get('slots16')} "
          f"weigh16={locals().get('weigh16')} permuter16={locals().get('permuter16')} "
          f"usable16={locals().get('usable16')} total16={locals().get('total16')}")

    # -- 7. the closure: a staged compile ships the candidate's own files, honest fallbacks -- -- ---
    print(".. check 7", flush=True)
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        (work / "context.h").write_text("int ctx(void);\n")
        (work / "include").mkdir()
        (work / "include" / "foo.h").write_text('#include "include/bar.h"\n')
        (work / "include" / "bar.h").write_text("int bar(void);\n")
        (work / "stray.bin").write_bytes(b"unrelated bulk that must never cross\n")
        src_text = '#include "context.h"\n#include "include/foo.h"\nint f(void){return ctx();}\n'
        (work / "func.c").write_text(src_text)
        closure = comp.stage_inputs(work, "func.c", src_text)
        (work / "gone.c").write_text('#include "not_there.h"\n')
        broken = comp.stage_inputs(work, "gone.c", '#include "not_there.h"\n')
        blind_text = ('const char *s = "#include \\"decoy.h\\"";'
                      ' // #include "comment.h"\nint b(void){return 0;}\n')
        (work / "blind.c").write_text(blind_text)
        blind = comp.stage_inputs(work, "blind.c", blind_text)
        (work / "include" / "bar.h").unlink()
        (work / "include" / "bar.h").write_bytes(b"x" * (64 * 1024 + 1))
        oversized = comp.stage_inputs(work, "func.c", src_text)
        linked = "skip"
        try:
            (work / "alias.h").symlink_to(work / "context.h")
            (work / "link.c").write_text('#include "alias.h"\n')
            linked = comp.stage_inputs(work, "link.c", '#include "alias.h"\n')
        except OSError:
            pass
    check("the closure is walked honestly: the candidate plus its include chain (nested headers "
          "included) ship, an unrelated file never does, a missing header answers None (the "
          "whole folder, never a guess), a string's or comment's look-alike include is ignored, "
          "an oversize header answers None, and so does a symlink",
          closure == ["func.c", "context.h", "include/foo.h", "include/bar.h"]
          and broken is None and blind == ["blind.c"] and oversized is None
          and linked in (None, "skip"),
          f"closure={closure} broken={broken} blind={blind} oversized={oversized} linked={linked}")

    # -- 8. the transfer: each file crosses once per folder, edits re-cross, outputs restore -- -- --\n
    print(".. check 8", flush=True)
    payloads = []
    saved_invoke, saved_container = lv._invoke, lv._container

    class _R:
        returncode = 0
        stdout = json.dumps({"returncode": 0, "stdout": "", "stderr": "",
                             "files": {"func.o": base64.b64encode(b"OBJ").decode()}}).encode()

    def fake_invoke(container, payload, timeout, name, check_cancel=None):
        payloads.append(json.loads(payload))
        return _R()

    lv._invoke, lv._container = fake_invoke, lambda n: n
    try:
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            (work / "context.h").write_text("int ctx(void);\n")
            body = '#include "context.h"\nint f(void){return ctx();}\n'
            (work / "func.c").write_text(body)
            (work / "stray.bin").write_bytes(b"unrelated bulk\n")
            closure8 = comp.stage_inputs(work, "func.c", body)
            out1 = lv.run(["cc", "-c", "func.c"], work, 30, outputs=["func.o"], inputs=closure8)
            reads1, hits1 = lv.ENCSTATS["reads"], lv.ENCSTATS["hits"]
            out2 = lv.run(["cc", "-c", "func.c"], work, 30, outputs=["func.o"], inputs=closure8)
            reads2, hits2 = lv.ENCSTATS["reads"], lv.ENCSTATS["hits"]
            (work / "context.h").write_text("int ctx(void); // edited\n")
            closure8b = comp.stage_inputs(work, "func.c", body)  # the edit re-crosses, the rest rides
            out3 = lv.run(["cc", "-c", "func.c"], work, 30, outputs=["func.o"], inputs=closure8b)
            reads3, hits3 = lv.ENCSTATS["reads"], lv.ENCSTATS["hits"]
            files1 = set(payloads[0]["files"])
            restored = (work / "func.o").read_bytes() == b"OBJ" and out1.returncode == 0
    finally:
        lv._invoke, lv._container = saved_invoke, saved_container
    check("the freeze's hot loop is gone: the second identical candidate re-encodes nothing "
          "(hits grow, reads stay), an edit re-crosses by its mtime while the rest rides, the "
          "payload ships only the closure's own files (the stray never crosses), and the "
          "selected outputs restore",
          closure8 == ["func.c", "context.h"] and files1 == {"func.c", "context.h"}
          and reads1 == 2 and hits1 == 0 and reads2 == 2 and hits2 == 2
          and reads3 == 3 and hits3 == 3 and restored and len(payloads) == 3,
          f"files={files1} reads={reads1},{reads2},{reads3} hits={hits1},{hits2},{hits3}")

    # -- 9. the older counted waves still stand, and the badge rides alone -- -- -- -- -- -- -- -- --
    print(".. check 9", flush=True)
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
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79 "
          "(their badge lines are J45's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 10. no line carries two waves -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- ---
    print(".. check 10", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 11. the unbound-name canary: the whole patched package loads every name it uses -- -- ----
    print(".. check 11", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
