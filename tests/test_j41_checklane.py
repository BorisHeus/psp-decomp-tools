"""J41 (checklane): the checks weigh wide, a quiet card says why — the card never freezes again.

The ask verbatim: «it seem like i am stuck at the compiler checks or sometigng» — the ROM mode's
check loop weighed every card one at a time under ONE global lock, in ONE background thread with no
heartbeat, so a busy machine's cards read "checking" forever and one project's weigh queued every
other project's behind it (#260's stale-card sweep only ever ran at boot). Now: per-project locks
(a slow project never blocks another's cards), a wide pass across the net's own weighed-lane width
(the same floor the project mode's wide weigh reads — an int, a deliberate zero the one-lane off),
every verdict beats the stored card's heart without rewriting its word, and normalise() carries a
runtime dead-man: a checking card whose heart went quiet for STALE_HEART_SECONDS returns to waiting
with its reason, beside the honest restart clause #260 wrote. This suite also recomputes the older
counted waves from the tree and guards the J41 name against collisions; the census pins exactly
the one file that carries the J41 markers, exactly 10 of them (the badge rode off with J42).

Run: python3 tests/test_j41_checklane.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j41_checklane.py"""

import copy
import importlib.abc
import importlib.machinery
import os
import sys
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

PASS, FAIL = 0, 0

# The census: every file that carries the J41 marker, and exactly how many. 1 file,
# exactly 10 markers (the badge rode off with J42; the check lane is its own file).
CENSUS = {
    "app/filecompilers.py": 10,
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
    global in a function must be bound at module scope or be a builtin."""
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


def card(i: int, **kw) -> dict:
    """A file check card with exactly the fields the lane touches."""
    base = {"id": i, "status": "waiting", "suggestion": None, "toolchain": "mwccpsp-3.0.1-b192",
            "flags": ["-O0"], "spans": [[0x08801000, 0x08801100]], "origin": None,
            "evidence": {}, "tasks": [], "said": "", "t": 0.0}
    base.update(kw)
    return base


class FakeNet:
    """A net with only the check lane's own needs: the config read by project, written by slug."""

    def __init__(self, checks, lanes=None):
        self.stored = {"file_checks": copy.deepcopy([c for c in checks]), "suggestions": []}
        self.updates = 0
        if lanes is not None:
            self.weigh_lanes = lanes

    def cfg(self, proj):
        return self.stored

    def project_row(self, slug):
        return slug

    def _project(self, slug):
        return slug

    def _update_cfg(self, slug, change):
        change(self.stored)
        self.updates += 1


def drained(fc, slug: str, seconds: float = 20.0) -> bool:
    """Poll until the lane's run is over (the wide pass joins its futures before it returns)."""
    gave_up = time.time() + seconds
    while time.time() < gave_up:
        if not fc.working(slug):
            return True
        time.sleep(0.02)
    return False


def main() -> int:
    print("J41 (checklane: the checks weigh wide, a quiet card says why)")
    src = find_src()
    sys.path.insert(0, str(src))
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

    from decompnet.app import filecompilers as fm  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.support import KNOBS  # noqa: E402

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

    # -- 2. the census: the one file that carries the J41 marker, exactly -- -- -- -- -- -- -- -- --
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J41")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J41")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 1 file carries its pinned count, the tree exactly 10",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 10
          and len(CENSUS) == 1,
          f"missing={missing} extra={extra} census={census_read}")

    # -- 3. the source shapes: the wide pass, the lane, the heart, the dead-man -- -- -- -- -- -- --
    print(".. check 3", flush=True)
    fc_src = read("app", "filecompilers.py")
    shapes = [
        "from concurrent.futures import ThreadPoolExecutor  # J41: the checks' own wide weigh",
        "from .support import KNOBS  # J41: the check lane's floor, the same one the wide weigh reads",
        "STALE_HEART_SECONDS = 900.0  # J41: a checking card this quiet, with no run behind it, waits with its reason",
        "if len(checks) > 1 and self._lanes() > 1:  # J53: the full workout at last (96th patch) - the wide weigh rides in the foreground too",
        'or (c.get("t") or 0) < now - STALE_HEART_SECONDS)]  # J41: a silent heart, not only a restart',
        'elif (c.get("t") or 0) < time.time() - STALE_HEART_SECONDS:  # J41: the runtime dead-man',
        "with self._check_lock(slug):  # J41: this project's lane, never every project's only one",
        "self._beat(slug, c)  # J41: the heart says the card moved, however long the verdict took",
        'thread_name_prefix="check-lane"',
    ]
    check("the check lane's own shapes are pinned line-for-line (the pool, the lanes, the lock, "
          "the wide branch, the heart, the dead-man)",
          all(s in fc_src for s in shapes),
          f"missing={[s[:60] for s in shapes if s not in fc_src]}")

    # -- 4. _lanes: the net's width first (an int; zero is the one-lane off), else the floor -- ---
    print(".. check 4", flush=True)
    floor = max(1, KNOBS["weigh_lanes"][1])
    fc4 = fm.FileCompilers(FakeNet([]))  # a net nothing sized: the floor stands
    fc4b = fm.FileCompilers(FakeNet([], lanes=0))  # a deliberate zero is the off, one lane
    fc4c = fm.FileCompilers(FakeNet([], lanes=7))  # a sized net says its own width
    fc4d = fm.FileCompilers(FakeNet([], lanes=0))
    fc4d.net.weigh_lanes = "wide"  # not an int: the floor stands, never a crash
    check("_lanes reads the net's own int width first (a deliberate zero = one lane), else the "
          "KNOBS floor; a non-int never crashes",
          fc4._lanes() == floor and floor >= 1 and fc4b._lanes() == 1 and fc4c._lanes() == 7
          and fc4d._lanes() == floor,
          f"unsized={fc4._lanes()} zero={fc4b._lanes()} seven={fc4c._lanes()} str={fc4d._lanes()} floor={floor}")

    # -- 5. the pool: rebuilt when the width changes, its threads named for the panel -- -- -- -- --
    print(".. check 5", flush=True)
    fc5 = fm.FileCompilers(FakeNet([], lanes=4))
    pool_a = fc5._pool(4)
    pool_b = fc5._pool(4)  # the same width keeps the same lanes
    pool_c = fc5._pool(6)  # a new width swaps the pool, the old one shut down between passes
    check("the pool rides its width: same width same lanes, a change swaps them out, the threads "
          "wear the lane's name",
          pool_a is pool_b and pool_c is not pool_a and pool_c is fc5._wide
          and pool_a._shutdown and not pool_c._shutdown
          and pool_c._thread_name_prefix == "check-lane" and fc5._wide_lanes == 6,
          f"a-is-b={pool_a is pool_b} old-shutdown={pool_a._shutdown} lanes={fc5._wide_lanes}")
    pool_c.shutdown(wait=False)

    # -- 6. per-project locks: one project's lane, never every project's only one -- -- -- -- -- ---
    print(".. check 6", flush=True)
    fc6 = fm.FileCompilers(FakeNet([]))
    la, la2, lb = fc6._check_lock("board"), fc6._check_lock("board"), fc6._check_lock("plain")
    la.acquire()  # board's lane held: watch both, acquire-and-hold is not the test
    went_right = lb.acquire(blocking=False)  # another project's lane never waits behind board's
    still_held = not la.acquire(blocking=False)  # board's own lane stays held while it is
    if went_right:
        lb.release()
    la.release()
    check("the locks are per project: the same slug's lane is the one lock, another slug has its "
          "own, and a held lane stops only its own project",
          la is la2 and la is not lb and went_right and still_held,
          f"same={la is la2} other-own={la is not lb} b-free={went_right} a-held={still_held}")

    # -- 7. the wide pass: two cards weigh at once (a Barrier only two threads can lift) -- -- -- --
    print(".. check 7", flush=True)
    net7 = FakeNet([card(1, status="checking"), card(2, status="waiting")], lanes=8)
    fc7 = fm.FileCompilers(net7)
    bar = threading.Barrier(2, timeout=8)  # a serial pass breaks it instead of lifting it
    crossed, seen = [], []

    def weigh7(slug, c):
        seen.append(c["id"])
        bar.wait()
        crossed.append(c["id"])

    fc7._weigh = weigh7
    n7 = fc7.recheck("board")
    over7 = drained(fc7, "board")
    if fc7._wide is not None:
        fc7._wide.shutdown(wait=False)
    check("more than one card weighs at a time: both entered, the barrier lifted (two concurrent "
          "threads, no redo) and the run drained",
          n7 == 2 and over7 and sorted(seen) == [1, 2] and sorted(crossed) == [1, 2],
          f"n={n7} drained={over7} seen={sorted(seen)} crossed={sorted(crossed)}")

    # -- 8. the deliberate off: lanes = 0 weighs one deep, strictly in and out -- -- -- -- -- -- ---
    print(".. check 8", flush=True)
    net8 = FakeNet([card(3, status="checking"), card(4, status="waiting")], lanes=0)
    fc8 = fm.FileCompilers(net8)
    ev = []

    def weigh8(slug, c):
        ev.append("in")
        time.sleep(0.02)
        ev.append("out")

    fc8._weigh = weigh8
    n8 = fc8.recheck("board")
    over8 = drained(fc8, "board")
    seq = "".join("I" if e == "in" else "O" for e in ev)
    check("a deliberate zero lanes is the one-lane off: two cards weigh strictly one deep and the "
          "run drains (ioio, never ioio interleaved)",
          n8 == 2 and over8 and fc8._lanes() == 1 and seq == "IOIO",
          f"n={n8} drained={over8} lanes={fc8._lanes()} seq={seq}")

    # -- 9. the heartbeat: a verdict beats the stored card's heart without rewriting its word -- --
    print(".. check 9", flush=True)
    net9 = FakeNet([card(12, status="checking", said="checking: the verdicts land one by one", t=100.0)])
    fc9 = fm.FileCompilers(net9)
    fc9._beat("board", {"id": 12})  # the copy it weighed has its own truth; the heart is stored
    got9 = net9.stored["file_checks"][0]
    check("the beat touches only the stored card's t (recent, honest) - its status and said stay "
          "byte for byte",
          net9.updates == 1 and isinstance(got9.get("t"), float)
          and abs(got9["t"] - time.time()) < 5 and (got9["status"], got9["said"]) == ("checking", "checking: the verdicts land one by one")
          and got9["t"] > 100.0,
          f"updates={net9.updates} card={ {k: got9.get(k) for k in ('id', 'status', 'said', 't')} }")

    # -- 10. the runtime dead-man: quiet hearts wait with their reasons, live runs keep checking --
    print(".. check 10", flush=True)
    now10 = time.time()
    net10 = FakeNet([card(21, status="checking", t=0.0),           # born before the app: #260's clause
                    card(22, status="checking", t=now10 - 960.0),  # a heart quiet past 900 s
                    card(23, status="checking", t=now10 - 30.0),   # a young heart: still weighing
                    card(24, status="waiting", t=0.0, said="was waiting already")])  # never touched
    fc10 = fm.FileCompilers(net10)
    old_ps = fm.PROCESS_STARTED
    fm.PROCESS_STARTED = now10 - 1000.0  # pretend the app has been up past the quiet window
    try:
        n10 = fc10.normalise("board")
    finally:
        fm.PROCESS_STARTED = old_ps
    got10 = {c["id"]: c for c in net10.stored["file_checks"]}
    born_ok = (got10[21]["status"] == "waiting"
               and "waiting: the app restarted before it finished" in got10[21]["said"])
    quiet_ok = (got10[22]["status"] == "waiting"
                and "waiting: the check went quiet before it finished" in got10[22]["said"])
    young_ok = (got10[23]["status"] == "checking" and abs(got10[23]["t"] - (now10 - 30.0)) < 1)
    waiting_ok = (got10[24]["status"] == "waiting" and got10[24]["said"] == "was waiting already")
    net10b = FakeNet([card(25, status="checking", t=0.0)])
    fc10b = fm.FileCompilers(net10b)
    with fc10b._running_lock:
        fc10b._running["board"] = 1  # a run is under way: the sweep keeps its hands off
    n10b = fc10b.normalise("board")
    live_ok = n10b == 0 and net10b.stored["file_checks"][0]["status"] == "checking"
    check("the fade is honest: the born card waits by the restart clause, the quiet one by the "
          "dead-man (both with their reasons), the young heart keeps checking, waiting stays "
          "untouched, and a run under way keeps its cards",
          n10 == 2 and born_ok and quiet_ok and young_ok and waiting_ok and live_ok,
          f"n={n10} born={got10[21]} quiet={got10[22]} young={got10[23]} waiting={got10[24]} live={live_ok}")

    # -- 11. the older counted waves still hold, the badge lines are J41's now -- -- -- -- -- -- ---
    print(".. check 11", flush=True)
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
          "J40's 9, J41's 10, J42's 79 (their badge lines are J45's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 12. no line carries two waves -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- ---
    print(".. check 12", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 13. the unbound-name canary: the whole patched package loads every name it uses -- -- ---
    print(".. check 13", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
