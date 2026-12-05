"""J52 (fullwork): the whole machine works - 15 major width holes open, wave 9 of 10.

Boris: "patch ones more 15 major performance holes AND COMPILERS SHOULD USE 100% CPU
- still no full workout". The investigation's finding: the machine never filled because
every width subtracted. compiler.py's gate kept minus one (_SLOTS ... cores.usable() - 1),
app/workers.py reserved two cores (RESERVED_CORES = 2), the weigh lanes defaulted to
minus two, the settings helper PINNED that default into settings.json, and above them the
compiler comparison lap judged its candidates STRICTLY SEQUENTIALLY (one _judge_with per
candidate, re-deriving the digest it already carried and re-reading the header each time),
so even a wide machine spent its laps on one core. The 15 sites: (1) the badge;
(2) compiler.py the whole-width slot gate; (3) workers.py the reservation ends; (4) support.py
the weigh lanes take the whole machine; (5) cli.py the boot's numbers and a new meter line;
(6-7) compilers.py the comparison lap judges wide off the digest its tuple carries and the
header hoisted once, (8) the survey's other candidates judge wide with a serial today-confirm;
(9) judging.py _judge_with takes the hoisted header down; (10) the judge pool follows the
width it is handed (a frozen pool idled lanes); (11-12) compiler_cleanup.py the re-gate lap
and the guarded commit's verification judge wide; (13) gui.py the linked claims read once;
(14) network.py the handout's expired set reads once, and the fleet's own judge jobs run wide
over the worker pool; (15) forkengine.py the index thread asks aliveness once per save window;
(16) readable.py the tidy holders read once. Badge in app/patchset.py, the phrase
# J52: the whole machine works (95th patch), the wave's patch decomp-vibe-fullmachine.patch.
House census recomputed from the tree: 17 markers, 11 files (patchset's marker moved on
with J53's badge, exactly as planned)."""

import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent

sys.path.insert(0, str(HERE))
for _name, _attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                      ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                      ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                      ("mcp.server.streamable_http", {"MCPServer": object}),
                      ("mcp.server.streamable_http_manager", {}), ("anyio", {})):
    _mod = types.ModuleType(_name)
    for _k, _v in _attrs.items():
        setattr(_mod, _k, _v)
    sys.modules.setdefault(_name, _mod)

PASS = 0
FAIL = 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")  # the roster check will say so honestly


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
    return ok


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


CENSUS = {
    "compiler.py": 1,
    "network.py": 2,
    "app/cli.py": 3,
    "app/compiler_cleanup.py": 2,
    "app/engine/compilers.py": 2,
    "app/engine/gui.py": 1,
    "app/engine/judging.py": 2,
    "app/forkengine.py": 1,
    "app/readable.py": 1,
    "app/support.py": 1,
    "app/workers.py": 1,
}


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
                if s.is_global() and n not in bound and n not in allowed:
                    found.append((p.name, scope.get_name(), n))
    return found


def main() -> int:
    print("J52 (fullwork: the whole machine works - 15 width holes open, wave 9 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 95, the J52 phrase, the roster stale-free, the patch clean -- -
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    # the wave's own patch file must carry CLEAN file headers: GNU patch (the installer's
    # applier) reads them literally, a doubled "--- --- a/x" marker cost a real install once,
    # and this sandbox's own applier is too lenient to catch it. Only a strict pass here does.
    patch_file = HERE.parent / "decomp-vibe-fullmachine.patch"
    patch_ok = False
    if patch_file.exists():
        plines = patch_file.read_text(encoding="utf-8").splitlines()
        tree_root = src.parent
        targets = [l[4:].strip() for l in plines if l.startswith("--- ")]
        patch_ok = (
            not any(l.startswith("--- ---") or l.startswith("+++ +++") for l in plines)
            and all(plines[i + 1].startswith("+++ ")
                    for i, l in enumerate(plines[:-1]) if l.startswith("--- "))
            and sum(1 for l in plines if l.startswith("+++ ")) == len(targets)
            and all((tree_root / l.split("/", 1)[1]).exists()
                    for l in targets if l.startswith("a/"))
            and "/dev/null" in targets
            and len(targets) >= 52)
    check("the badge: PATCH_LEVEL 101, one # J54 marker, the phrase rides, the wave's patch clean",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J52") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. the census: every file that carries the J52 marker, exactly ------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J52")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J52")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 11 files carry exactly their pinned counts, the tree exactly 17",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 17 and len(CENSUS) == 11,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. the widths stand open: nothing subtracts a lane anywhere ---------------------------------
    print(".. check 3", flush=True)
    comp_src = read("compiler.py")
    wk_src = read("app", "workers.py")
    sup_src = read("app", "support.py")
    cli_src = read("app", "cli.py")
    lv_src = read("linuxvm.py")
    js = read("app", "engine", "judging.py")
    check("no width subtracts: the slot gate whole, the reservation ended, the weigh and the "
          "judge lanes whole-machine, the boot's floor and meter whole, the launcher's own "
          "gate untouched, and the judge lane's J43 laws ride intact",
          "_SLOTS = threading.BoundedSemaphore(max(2, cores.usable()))" in comp_src
          and "RESERVED_CORES = 0  # the whole machine works: the niceness orders the machine, a closed lane never does" in wk_src
          and "WORKERS = max(1, cores.usable() - RESERVED_CORES)" in wk_src
          and '"weigh_lanes": ("DECOMP_VIBE_WEIGH_LANES", cores.usable())' in sup_src
          and "else _cores.usable()  # nothing sized this net (a probe, a test): the floor stands" in cli_src
          and "slots = max(2, _cores.usable())" in cli_src
          and 'log.info("the whole machine works: %d compile slot(s) and %d weigh lane(s) over %d usable "' in cli_src
          and "want = max(2, cores.usable() - 2)" in lv_src
          and 'ThreadPoolExecutor(lanes, thread_name_prefix="judge-lane")' in js
          and 'w = getattr(self, "weigh_lanes", None)  # the same width the weigh and the check lane read' in js
          and "from concurrent.futures import ThreadPoolExecutor" in js,
          "-")

    # -- 4. the laps ride wide together, the old pins ride intact -------------------------------------
    print(".. check 4", flush=True)
    cc_src = read("app", "engine", "compilers.py")
    cc2 = read("app", "compiler_cleanup.py")
    gui_src = read("app", "engine", "gui.py")
    net_src = read("network.py")
    fe_src = read("app", "forkengine.py")
    r_src = read("app", "readable.py")
    old_gone = ("digest = self._compiler_comparison_digest(proj, fn, source, candidates)\n"
                "            baseline") not in cc_src
    wide_ok = (
        # the comparison lap: the J50 pair intact, the wide judge, the hoisted header, no re-derived digest
        'proj = self._project(slug)\n        for index, (fn, source, candidates, digest) in enumerate(pending, 1):' in cc_src
        and old_gone
        and "verdicts = self._judge_wide(\n                candidates, lambda pair: self._judge_with(proj, fn, pair[0], list(pair[1]), source, header=header))" in cc_src
        and 'header = self._context(proj["id"], fn["unit"])["header"]' in cc_src
        and "compilers: %s: %d function(s) compared: %d improved, %d exact, %d applied, %d skipped" in cc_src
        # the survey: the others wide, the hit confirmed serially
        and "others = [pair for pair in candidates if pair != today]" in cc_src
        and "if hit is not None and not self._judge_with(proj, fn, today[0], list(today[1]), source)[0]:" in cc_src
        # judging: the header rides down, the pool follows the width
        and "def _judge_with(self, proj, fn, toolchain: str, flags: list[str], source: str, header: str | None = None):" in js
        and "if header is None:" in js
        and 'if pool is None or getattr(self, "_judge_pool_lanes", 0) != lanes:' in js
        and "pool.shutdown(wait=False)  # the old, narrower pool drains beside the new one" in js
        # cleanup: both laps wide, J49's pins and J51's flog intact
        and "work.append((index, fn, target))" in cc2
        and "net._judge_wide(work, lambda job: net._judge_with(" in cc2
        and "zip(affected, net._judge_wide(affected, _verdict))" in cc2
        and "claimed_ids = {r['function_id'] for r in net.store.all(" in cc2
        and "db.executemany('UPDATE functions SET best_score=?,seed=NULL WHERE id=?'" in cc2
        and "db.executemany(\"UPDATE functions SET best_score=?,seed=? WHERE id=? AND status='open'\"" in cc2
        and "flog.info('cleanup: %s: %d function(s) moved, %d profile(s) in use (was %d)'," in cc2
        # the four probe reads go wide
        and 'f"WHERE project_id=? AND vram IN ({\',\'.join(\'?\' * len(vrams))})"' in gui_src
        and "# J32: the splice becomes the f-string" in gui_src
        and "SELECT detail FROM events WHERE kind='expired' AND agent_id=? AND detail IN (" + '" + qmarks + ") "' in net_src
        and 'def judge_wide(self, jobs: list) -> list:  # J52: the fleet runs wide (95th patch)' in net_src
        and "if n % 50 == 0:" in fe_src
        and "f\"SELECT id, name FROM agents WHERE id IN ({','.join('?' * len(ids))})\"" in r_src
        and "holdernames.get(who), until))" in r_src)
    check("the laps ride wide together (the comparison lap wide off its own tuple's digest, the "
          "survey, both cleanup laps, the four probe reads), the J50/J51/J49/J32 pins and the "
          "fleet's own wide runner all ride intact",
          wide_ok,
          f"old_gone={old_gone}")

    # -- 5. no name rides unbound through the whole tree ----------------------------------------------
    print(".. check 5", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("no name rides unbound through the whole tree (the wide laps bind everything they name)",
          not leaks,
          f"leaks={leaks[:3]}")

    # -- 6. live: the pool follows the width, the wide lap keeps order, the header rides down ---------
    print(".. check 6", flush=True)
    from decompnet.app.engine import judging  # noqa: E402

    class FakeJudge:
        def __init__(self, lanes):
            self._lanes = lanes

        def _judge_lanes(self):
            return self._lanes

    def one(x):
        time.sleep(0.2 * ((7 - x) % 4))
        return x * 3

    width2 = FakeJudge(2)
    got2 = judging.JudgeMixin._judge_wide(width2, [1, 2, 3, 4], one)
    pool2 = width2._judge_pool
    got2b = judging.JudgeMixin._judge_wide(width2, [5, 6], one)
    width6 = FakeJudge(6)
    got6 = judging.JudgeMixin._judge_wide(width6, [1, 2, 3, 4, 5, 6], one)
    serial = FakeJudge(1)
    got_s = judging.JudgeMixin._judge_wide(serial, [7, 8], one)

    class LapHarness(judging.JudgeMixin):
        weigh_lanes = 4

        def __init__(self):
            self.seen = []

        def _judge_with(self, proj, fn, toolchain, flags, source, header=None):
            self.seen.append((toolchain, tuple(flags), header))
            return (toolchain == "hit", None, "")

    lap = LapHarness()
    candidates = [("tc-a", ("-O2",)), ("hit", ("-O1",)), ("tc-c", ())]
    verdicts = judging.JudgeMixin._judge_wide(
        lap, candidates, lambda pair: lap._judge_with(object(), object(), pair[0], list(pair[1]), "", header="#pragma once"))
    live_ok = (got2 == [3, 6, 9, 12] and got2b == [15, 18] and got6 == [3, 6, 9, 12, 15, 18]
               and pool2 is width2._judge_pool  # the same width reuses the pool
               and width6._judge_pool._max_workers == 6  # a new width rebuilds at that width
               and width6._judge_pool_lanes == 6 and pool2._max_workers == 2
               and not hasattr(serial, "_judge_pool") and got_s == [21, 24]
               and [v[0] for v in verdicts] == [False, True, False]
               and [row[2] for row in lap.seen] == ["#pragma once"] * 3
               and [row[0] for row in lap.seen] == ["tc-a", "hit", "tc-c"])
    check("live: the judge pool follows the width it is handed (same width reused, new width "
          "rebuilt, the serial lane exact), and the wide lap keeps the caller's order while "
          "the hoisted header rides down to every candidate",
          live_ok,
          f"got2={got2} got6={got6} pools={(width2._judge_pool._max_workers, width6._judge_pool._max_workers)} "
          f"seen={lap.seen}")

    # -- 7. the older counted waves still stand, and the badge rides alone -------------------------
    print(".. check 7", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45",
             "# J46", "# J47", "# J48", "# J49", "# J50", "# J51", "# J52"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7, J49's 14, J50's 14, J51's 15, J52's 17 (J58's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15, 17],
          f"counts={counts}")

    # -- 8. no line carries two waves ----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J54" in line and any(m in line for m in marks)]
    check("no source line carries a J54 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
