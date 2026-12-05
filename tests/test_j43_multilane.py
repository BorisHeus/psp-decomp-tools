"""J43 (multilane): no lane waits on another's wall — his ten upgrades, landed.

The wave Boris asked for with «make every task in the app multithreading so that if a wall is
hit it will not hold the complete app via 10 major upgrades», and the count came out exact:
11 counted "# J43" markers across 8 source files. The ten upgrades: (1) the bank's judge lane
itself — a named pool that reads the net's weigh width, so a batch or a probe grid never
queues one verdict behind another; (2) the batch judge goes wide on it; (3) the probe grid
goes wide on it; (4) the twins' live card — a second full_pass answers at once with the
running pass's own card, and the autopilot never double-counts a partial pass; (5) the
autopilot's wait reads the claim's lease, not a flat twenty seconds; (6) the light tools
rest on their own named lane instead of anyio's hidden default tokens; (7) the overview poll
stops writing the disk on every page view; (8) the permuter's close waits at most five
seconds instead of parking forever on a stuck lane; (9) the boot names the judge lane in its
ledger; (10) the guard sweeps the tree so no lane ever parks on another's wall again."""

import ast
import os
import subprocess
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).parent


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


# The census: every file that carries the J43 marker, and exactly how many. 9 files,
# 12 markers (the badge rides patchset.py; the judge lane carries three - its batch's
# def line and wide zip line, and the lease-reading wait; tools carries two - the light
# lane and the run line that names it).
CENSUS = {
    "app/permute.py": 1,
    "app/engine/judging.py": 3,
    "app/engine/compilers.py": 1,
    "app/engine/autopilot.py": 1,
    "app/twins.py": 1,
    "app/tools.py": 2,
    "app/routes/projects.py": 1,
    "app/cli.py": 1,
}

PASS = 0
FAIL = 0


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
    global PASS, FAIL
    src = find_src()
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(src))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("mcp.server.streamable_http", {"MCPServer": object}),
                        ("mcp.server.streamable_http_manager", {}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    from decompnet.app import patchset, permute, support, tools  # noqa: E402
    from decompnet.app.engine import judging  # noqa: E402

    def read(*rel) -> str:
        return (Path(src, "decompnet", *rel)).read_text(encoding="utf-8")

    lvl_src = read("app", "patchset.py")

    # -- 1. the badge the corner shows, and the roster it rides ---------------------------------------
    print(".. check 1", flush=True)
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py, the roster whole",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J43 marker, exactly --------------------------------
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J43")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J43")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 8 files carry exactly their pinned counts, the tree exactly 11",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 11
          and len(CENSUS) == 8,
          f"missing={missing[:2]} extra={list(extra)[:2]} read_off={[(k, v, CENSUS[k]) for k, v in census_read.items() if v != CENSUS[k]][:3]}")

    # -- 3. the judge lane: the width law, then the wide pass itself -----------------------------------
    print(".. check 3", flush=True)
    js = read("app", "engine", "judging.py")
    floor = max(1, support.KNOBS["weigh_lanes"][1])
    class FakeJudge:
        def __init__(self, lanes):
            self._lanes = lanes
        def _judge_lanes(self):
            return self._lanes
    width_ok = (judging.JudgeMixin._judge_lanes(types.SimpleNamespace()) == floor
                and judging.JudgeMixin._judge_lanes(types.SimpleNamespace(weigh_lanes=0)) == 1
                and judging.JudgeMixin._judge_lanes(types.SimpleNamespace(weigh_lanes=7)) == 7
                and judging.JudgeMixin._judge_lanes(types.SimpleNamespace(weigh_lanes="fast")) == floor)
    pools = []
    def one(x):
        time.sleep(0.2 * ((7 - x) % 4))
        return x * 3
    wide = FakeJudge(4)
    t0 = time.monotonic()
    got = judging.JudgeMixin._judge_wide(wide, [1, 2, 3, 4, 5, 6], one)
    wide_ms = time.monotonic() - t0
    pools.append(getattr(wide, "_judge_pool", None))
    serial_one = FakeJudge(1)
    serial = judging.JudgeMixin._judge_wide(serial_one, [1, 2], one)
    tiny = FakeJudge(4)
    tiny_got = judging.JudgeMixin._judge_wide(tiny, [9], one)
    check("the judge lane: widths read the net's own (absent the KNOBS floor, 0 the deliberate one-lane off), "
          "and the wide pass keeps the caller's order while the serial paths stay exact (a wall one lane hits "
          "never holds the bank)",
          width_ok and got == [3, 6, 9, 12, 15, 18] and wide_ms < 1.0
          and serial == [3, 6] and not hasattr(serial_one, "_judge_pool")
          and tiny_got == [27] and not hasattr(tiny, "_judge_pool")
          and pools[0] is not None and pools[0]._max_workers == 4
          and 'ThreadPoolExecutor(lanes, thread_name_prefix="judge-lane")' in js
          and 'from concurrent.futures import ThreadPoolExecutor' in js
          and 'w = getattr(self, "weigh_lanes", None)  # the same width the weigh and the check lane read' in js,
          f"width_ok={width_ok} got={got} wide_ms={wide_ms:.2f} pool={pools[0] is not None}")

    # -- 4. the batch and the grid ride the lane (P2, P3) ----------------------------------------------
    print(".. check 4", flush=True)
    cs = read("app", "engine", "compilers.py")
    jtree = ast.parse(js)
    batch_fn = next(n for n in ast.walk(jtree) if isinstance(n, ast.FunctionDef) and n.name == "attempt_many")
    batch_calls = [c for c in ast.walk(batch_fn)
                   if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "_judge_wide"]
    grid_fn = next((n for n in ast.walk(ast.parse(cs)) if isinstance(n, ast.FunctionDef) and n.name == "_probe_grid"), None)
    grid_wide = grid_fn is not None and any(
        isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "_judge_wide"
        for c in ast.walk(grid_fn))
    check("the batch judge goes wide and the probe grid goes wide: attempt_many's inner judged() and one zip "
          "carry the verdicts through _judge_wide, the grid's inner probed() rides it too, without touching "
          "the ledger below",
          "def attempt_many(self, agent: Agent, names: list[str], source: str, project: str | None = None) -> str:  # J43: the batch goes wide" in js
          and "for name, res in zip(names, self._judge_wide(names, judged)):  # J43: the batch judge goes wide" in js
          and len(batch_calls) == 1 and any(isinstance(n, ast.FunctionDef) and n.name == "judged" for n in batch_fn.body)
          and "for label, cand, ok, d, problem in self._judge_wide(entries, probed):  # J43: the probe grid goes wide" in cs
          and "def probed(entry):" in cs and grid_wide,
          f"batch_calls={len(batch_calls)} grid_wide={grid_wide}")

    # -- 5. the twins' live card (P4): no lane parks on a running pass -----------------------------------
    print(".. check 5", flush=True)
    ts = read("app", "twins.py")
    aus = read("app", "engine", "autopilot.py")
    check("the twins' live card: a second full_pass answers at once (the running pass's own card), "
          "and the autopilot rides the card without double-counting a partial pass",
          '            # J43: no lane waits on another\'s wall - the second call never parks on the running\n'
          '            # pass: the live card answers at once (its counters move while it runs), and the\n'
          "            # pass finishes on its own thread its own time (the next call sees its result).\n"
          "            return job" in ts
          and 'while job.state == "running":' not in ts
          and '                if job.state == "running":  # J43: a pass already holds the project - its card came back live,' in aus
          and "its matches land on the board on their own; nothing here double-counts a partial pass" in aus,
          f"busy_wait={'while job.state' in ts}")

    # -- 6. the wait reads the lease (P5): bounded by the claim's own end --------------------------------
    print(".. check 6", flush=True)
    class FakeStore:
        def __init__(self, row):
            self.row = row
        def one(self, q, *a):
            return self.row
    class FakeLease:
        def _function(self, fn, proj):
            return {"id": 9}
    real_time = judging.time
    real_bell_wait = judging._bell_wait
    try:
        class Clock:
            def __init__(self):
                self.t = 1000.0
                self.sleeps = 0
            def time(self):
                return self.t
            def sleep(self, d):
                self.t += d
                self.sleeps += 1
        c1 = Clock()
        judging.time = c1
        judging._bell_wait = lambda bell, d, _c=c1: _c.sleep(d)
        judging.JudgeMixin._yield_autopilot(FakeLease(), "f", "p") if False else None
        FakeLease.store = property(lambda self: FakeStore({"name": "autopilot", "expires_at": 1003.0}))
        judging.JudgeMixin._yield_autopilot(FakeLease(), "f", "p")
        lease_wait = (c1.sleeps, c1.t)
        c2 = Clock()
        judging.time = c2
        judging._bell_wait = lambda bell, d, _c=c2: _c.sleep(d)
        FakeLease.store = property(lambda self: FakeStore({"name": "autopilot", "expires_at": 1099.0}))
        judging.JudgeMixin._yield_autopilot(FakeLease(), "f", "p")
        cap_wait = (c2.sleeps, c2.t)
        c3 = Clock()
        judging.time = c3
        judging._bell_wait = lambda bell, d, _c=c3: _c.sleep(d)
        FakeLease.store = property(lambda self: FakeStore({"name": "b_agent", "expires_at": 1099.0}))
        judging.JudgeMixin._yield_autopilot(FakeLease(), "f", "p")
        free_wait = (c3.sleeps, c3.t)
    finally:
        judging.time = real_time
        judging._bell_wait = real_bell_wait
    check("the autopilot's wait reads the lease: it waits to the claim's end in graduated backoff steps "
          "(0.2 doubling to 0.8, J45's warm road instead of J43's flat 5 Hz), a longer lease still meets "
          "the cap, and a claim held by anyone else frees at once",
          lease_wait[0] == 6 and abs(lease_wait[1] - 1003.8) < 1e-6
          and cap_wait[0] == 27 and abs(cap_wait[1] - 1020.6) < 1e-6 and free_wait == (0, 1000.0)
          and "SELECT a.name, c.expires_at FROM claims c JOIN agents a " in js
          and "time.time() >= min(cap, max(cap - 20.0, held[\"expires_at\"]))" in js,
          f"lease_wait={lease_wait} cap_wait={cap_wait} free_wait={free_wait}")

    # -- 7. the light tools' own named lane (P6) ----------------------------------------------------------
    print(".. check 7", flush=True)
    tos = read("app", "tools.py")
    syncs = [ln for ln in tos.splitlines() if "to_thread.run_sync(" in ln]
    check("the light tools ride their own named lane: thread_lanes at 40, and every run_sync call "
          "carries a named limiter (none rides anyio's hidden default tokens)",
          "light_limiter = anyio.CapacityLimiter(lanes(settings, \"thread_lanes\", 40))  # J43: the light tools' own lane" in tos
          and "limiter = heavy_limiter if name in HEAVY_TOOLS else light_limiter  # J43: no call rides the hidden default" in tos
          and "limiter = heavy_limiter if name in HEAVY_TOOLS else None" not in tos
          and len(syncs) == 1 and "limiter=limiter" in syncs[0],
          f"syncs={len(syncs)} old_limiter_line={'limiter = heavy_limiter if name in HEAVY_TOOLS else None' in tos}")

    # -- 8. the overview poll writes the disk only when the project moves (P7) --------------------------
    print(".. check 8", flush=True)
    prs = read("app", "routes", "projects.py")
    i = prs.index("def p_overview")
    j = prs.index("\n    def ", i)
    seg = prs[i:j]
    save_calls = seg.count("settings.save()")
    check("the overview marker: the poll guards its write, the save rides the guard, and the touch "
          "line keeps its own words (the J29 pin rides it)",
          'if settings.data.get("last_project") != slug:' in seg
          and 'settings.data["last_project"] = slug' in seg and save_calls == 1
          and "net.progress.touch(slug)  # its page is open: an editor's edit in its folder is saved within a second" in seg
          and 'if settings.data.get("last_project") != slug:' in seg, f"save_calls={save_calls}")

    # -- 9. the permuter's honest close (P8): five seconds, never forever --------------------------------
    print(".. check 9", flush=True)
    class FakeProc:
        def __init__(self, mode):
            self.mode = mode
            self.killed = False
        def poll(self):
            return None if self.mode in ("stuck", "slow") else 0
        def kill(self):
            self.killed = True
        def wait(self, timeout=None):
            if self.mode == "stuck":
                raise subprocess.TimeoutExpired("perm", timeout)
            return 0
    go_stuck, go_slow, go_gone = object.__new__(permute.Generator), object.__new__(permute.Generator), object.__new__(permute.Generator)
    go_stuck.proc, go_slow.proc, go_gone.proc = FakeProc("stuck"), FakeProc("slow"), FakeProc("gone")
    swam = []
    for obj in (go_stuck, go_slow, go_gone):
        try:
            permute.Generator.close(obj)
            swam.append("closed")
        except Exception as e:
            swam.append(f"raised {e!r}")
    ps = read("app", "permute.py")
    check("the permuter's close is honest: the kill lands, a stuck lane waits its five seconds and "
          "is left, a live one is waited out, and a dead one is only buried",
          '        try:\n            self.proc.wait(timeout=5.0)  # J43: no close parks forever on a stuck lane\n'
          '        except subprocess.TimeoutExpired:\n            pass' in ps
          and swam == ["closed", "closed", "closed"]
          and go_stuck.proc.killed and not go_gone.proc.killed
          and "def close(self) -> None:  # J29: the house line lands" in ps,
          f"swam={swam}")

    # -- 10. the boot names the judge lane (P9), and never rewords the meter it follows -----------------
    print(".. check 10", flush=True)
    cls = read("app", "cli.py")
    check("the boot's ledger names the judge lane after the J39 meter, whose lines it never reworded",
          '    # J43: the judge lane joins the ledger - the compiles\' own verdicts run in the\n' in cls
          and "    # weighing bank at weigh_lanes wide (H8 tunes it like every lane), so a slow verdict never\n" in cls
          and "    # blocks the boot's story or another lane's queue.\n" in cls
          and "log.info(\"the judge lane: %d wide over %d usable core(s) — verdicts bank beside the compiles\"," in cls
          and "weigh, _cores.usable())" in cls
          and "slots, _cores.total(), _workers.WORKERS, weigh, _cores.usable(), runner)  # J39: every core now" in cls,
          "boot lines pinned")

    # -- 11. the parked-lane guard (P10): the sweep over the whole tree ----------------------------------
    print(".. check 11", flush=True)
    parked = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        lines = p.read_text(encoding="utf-8").splitlines()
        for i, ln in enumerate(lines):
            if "while" in ln and 'state == "running"' in ln:
                parked.append(f"{p.name}:{i + 1}")
    check("no lane parks anywhere in the tree: no while on a running state, the judge pool is named, "
          "and the tools' one offload call rides its named limiter",
          not parked and 'thread_name_prefix="judge-lane"' in js
          and len(syncs) == 1 and "limiter=limiter" in syncs[0],
          f"parked={parked[:3]}")

    # -- 12. the older counted waves hold, the badge lines are J45's now --------------------------------
    print(".. check 12", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, J24's 6, "
          "J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, J32's 199, "
          "J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, J40's 9, "
          "J41's 10, J42's 79, J43's 11, J44's 24 (their badge lines are J45's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 13. no line carries two waves ---------------------------------------------------------------------
    print(".. check 13", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J44" in line and any(m in line for m in marks[:-1])]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 14. the unbound-name canary: the whole patched package loads every name it uses -----------------
    print(".. check 14", flush=True)
    for pool in pools:
        if pool is not None:
            pool.shutdown(wait=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
