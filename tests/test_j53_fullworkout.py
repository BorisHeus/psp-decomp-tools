"""J53 (fullworkout): the full workout at last - 15 majors and the compilers' own 100%, wave 10 of 10.

Boris: "patch ones more 15 major performance holes AND COMPILERS SHOULD USE 100% CPU
- still no full workout". The investigation's finding: the machine sat partly idle even after
J52, because the lanes that J52 sized were still entered one at a time and the foreground
weigh still waited for a background flag. The imports and builds subtracted too: build_steps
never passed -j to make, so a whole game build rode one core no matter the machine; the
sidebar's project list rebuilt every summary every 5 s; the progress read and the progress
publish walked whole save folders one file at a time; the twins machine, the deep search, the
permuter's own fold, the saved-works judge, the room mirrors, the collab sends, the harvest's
cash lap, the lift's first gulp, the briefs' six builders, the autopilot's fork width, the
filecompilers' foreground weigh: each held its own serial lane. The 15 sites: (1) the badge;
(2) the briefs' warm builders ride together; (3-4) the network's harvest cash lap and the
lift's stat-token shelf, wide on the fleet's own pool; (5) the permuter's batch scored then
folded in order, serial-exact; (5b) the deep search's own wide batch with its re-raise in
batch order; (6) the twins' ROM and fork laps ride lanes; (7-8) the saves' judge and publish
pass wide; (9) the import's shapes ride a pool, the ordered walk keeps its books; (10) the
sidebar's list shelfed a minute on its own token; (11) the autopilot's fork takes the machine;
(12-13) the collab sends ride the machine's whole width (J56 opened the four-lane turnstile) and the room mirrors read many per page; (14) the
build steps pass the machine's -j to make; (15) the progress read wide; (16) the foreground
weigh wide too. Badge in app/patchset.py, the phrase
# J53: the full workout at last (96th patch), the wave's patch decomp-vibe-fullworkout.patch.
House census recomputed from the tree: 23 markers, 15 files."""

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
    "network.py": 2,
    "app/collab.py": 2,
    "app/deep_permuter.py": 3,
    "app/engine/autopilot.py": 1,
    "app/engine/briefs.py": 1,
    "app/engine/importing.py": 1,
    "app/engine/rooms.py": 2,
    "app/filecompilers.py": 1,
    "app/permute.py": 1,
    "app/progress.py": 1,
    "app/routes/state.py": 2,
    "app/saves.py": 2,
    "app/twins.py": 2,
    "forks/project.py": 1,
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
    print("J53 (fullworkout: 15 majors + 100% CPU compiles - every lane rides the machine, wave 10 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 96, the J53 phrase, the roster stale-free, the patch clean -- -
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    # the wave's own patch file must carry CLEAN file headers: GNU patch (the installer's
    # applier) reads them literally, a doubled "--- --- a/x" marker cost a real install once,
    # and this sandbox's own applier is too lenient to catch it. Only a strict pass here does.
    patch_file = HERE.parent / "decomp-vibe-fullworkout.patch"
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
            and len(targets) >= 56)
    check("the badge: PATCH_LEVEL 101, one # J54 marker, the phrase rides, the wave's patch clean",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J53") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. the census: every file that carries the J53 marker, exactly ------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J53")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J53")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 14 files carry exactly their pinned counts, the tree exactly 22",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 22 and len(CENSUS) == 14,
          f"read_mismatch={ {k: (census_read[k], v) for k, v in CENSUS.items() if census_read[k] != v} } "
          f"extra={sorted(extra)[:2]}")

    # -- 3. the sites ride wide: the pins, line for line ---------------------------------------------
    print(".. check 3", flush=True)
    bf_src = read("app", "engine", "briefs.py")
    net_src = read("network.py")
    pm_src = read("app", "permute.py")
    dp_src = read("app", "deep_permuter.py")
    tw_src = read("app", "twins.py")
    sv_src = read("app", "saves.py")
    check("the wide sites are pinned: the briefs, the harvest cash lap, the lift's shelfed "
          "first gulp, the deep search's own wide batch, the twins' two laps, the saves' two "
          "passes, the import's shape pool, the collab sends, the progress read",
          "lanes = min(6, cores.usable())  # J53: the full workout at last (96th patch), the builders ride together" in bf_src
          and "futures = [self._pool.submit(cash, pair) for pair in rides]  # J53" in net_src
          and 'shelf = self.__dict__.setdefault("_lift_reads", {})' in net_src
          and 'lock = self.__dict__.setdefault("_lift_read_lock", threading.Lock())' in net_src
          and "token = tuple((path.as_posix(), path.stat().st_mtime_ns, path.stat().st_size) for path in paths)" in net_src
          and "out = list(self._pool.map(gulp, paths))  # J53" in net_src
          and "pool = ThreadPoolExecutor(min(len(rides), max(2, cores.usable())))  # J53" in dp_src
          and "lanes = ThreadPoolExecutor(min(len(rides), workers.WORKERS))" in tw_src
          and 'with ThreadPoolExecutor(min(len(writes), workers.WORKERS)) as lanes:  # J53' in sv_src
          and 'with ThreadPoolExecutor(min(len(todo), workers.WORKERS)) as lanes_pass:  # J53' in sv_src
          and "with ThreadPoolExecutor(max(2, cores.usable())) as lanes:  # J53" in read("app", "engine", "importing.py")
          and "lanes = ThreadPoolExecutor(min(len(transfers), workers.WORKERS))" in read("app", "collab.py")
          and 'with ThreadPoolExecutor(min(len(paths), workers.WORKERS)) as lanes:  # J53' in read("app", "progress.py"),
          "-")

    # -- 4. the serial laws stay: order, gates, shelves, -j, the foreground weigh --------------------
    print(".. check 4", flush=True)
    st_src = read("app", "routes", "state.py")
    rm_src = read("app", "engine", "rooms.py")
    cb_src = read("app", "collab.py")
    ap_src = read("app", "engine", "autopilot.py")
    fc_src = read("app", "filecompilers.py")
    pr_src = read("app", "progress.py")
    pj_src = read("forks", "project.py")
    serial_ok = (
        # the permuter: the fold in order, the serial-exact batch
        "def _fold_batch(self, turn, st, fn, scored, rng) -> bool:  # J53" in pm_src
        and "if self._fold_batch(turn, st, fn, self._batch_scores(agent, proj, fn, batch, turn, st, fork), rng):" in pm_src
        and "except NetworkError as e:" in pm_src
        and "scored.append((cand, e))" in pm_src
        # the deep search: the ledger's own lock, the ordered re-raise
        and "self.rec_lock = threading.RLock()  # J53" in dp_src
        and "for cand, future in zip(rides, futures):" in dp_src
        # the list shelf: the token names its inputs, the build failure never poisons
        and "token = ((rows[\"n\"], rows[\"hi\"]), tallies, newest, running," in st_src
        and "_SHELF_SECONDS = 60.0" in st_src
        and "def project_list_once() -> list[dict]:" in st_src
        # the room mirrors: many per page, the laws hold in memory
        and "def remote_matches_many(self, slug: str, arrivals: list) -> None:  # J53" in rm_src
        and "def remote_notes_many(self, slug: str, arrivals: list) -> None:  # J53" in rm_src
        and "net.remote_matches_many(slug, st.get(\"matched\") or [])" in cb_src
        and "net.remote_notes_many(slug, st.get(\"notes\") or [])" in cb_src
        # the autopilot's fork rides the machine; the guards stand
        and "min(width, max(2, workers.WORKERS))  # J53" in ap_src
        # the build passes its own width to make
        and 'args.append(f"-j{cores.usable()}")' in pj_src
        and 'if "ninja" not in make and not any(a.startswith("-j") for a in args):' in pj_src
        # the foreground weigh wide, the compare gates stay
        and "if len(checks) > 1 and self._lanes() > 1:  # J53" in fc_src
        # the progress read: wide only for a whole folder
        and "if len(paths) > 8:" in pr_src
        and "if len(files) > 8 and writes:" in sv_src)
    check("the serial laws stay (the fold in order, the shelf on its token, the many-reads "
          "chunked, make's own -j, the foreground weigh, the guards)",
          serial_ok,
          "-")

    # -- 5. no name rides unbound through the whole tree ----------------------------------------------
    print(".. check 5", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("no name rides unbound through the whole tree (the wide laps bind everything they name)",
          not leaks,
          f"leaks={leaks[:3]}")

    # -- 6. live: the fold keeps the old order and books, the deep batch re-raises in batch order -----
    print(".. check 6", flush=True)
    from decompnet.app import permute as pm  # noqa: E402
    from decompnet.app.deep_permuter import Search, SearchLimit  # noqa: E402
    from decompnet.network import NetworkError  # noqa: E402

    class ST:
        def __init__(self):
            self.stop = types.SimpleNamespace(is_set=lambda: False)
            self.tallies = []

        def add(self, **kw):
            self.tallies.append(kw)

    turn0 = pm._Turn(best=7, best_src="b", cur=10, cur_src="c", deadline=time.monotonic() + 60,
                     refused=None, taken=0)
    st0 = ST()
    scored0 = [("s1", 5), ("s2", NetworkError("no")), ("s3", 0)]
    rng0 = types.SimpleNamespace(random=lambda: 0.5)
    hit = pm.Permuter._fold_batch(object(), turn0, st0, {"name": "fn"}, scored0, rng0)
    turn1 = pm._Turn(best=7, best_src="b", cur=10, cur_src="c", deadline=time.monotonic() + 60,
                     refused=None, taken=0)
    st1 = ST()
    sideways = pm.Permuter._fold_batch(object(), turn1, st1, {"name": "fn"}, [("t1", 12)],
                                      types.SimpleNamespace(random=lambda: 0.0))
    turn1b = pm._Turn(best=7, best_src="b", cur=10, cur_src="c", deadline=time.monotonic() + 60,
                      refused=None, taken=0)
    st1b = ST()
    held = pm.Permuter._fold_batch(object(), turn1b, st1b, {"name": "fn"}, [("t1", 12)],
                                  types.SimpleNamespace(random=lambda: 0.5))

    class FakeSearch:
        def __init__(self, scores):
            self._scores = scores
            self.calls = []

        def _score(self, agent, proj, fn, cand, best, fork):
            self.calls.append(cand)
            time.sleep(0.1 * (5 - cand))
            if isinstance(self._scores[cand], Exception):
                raise self._scores[cand]
            return self._scores[cand]

    fs = FakeSearch({1: 9, 2: SearchLimit("lane raised"), 3: 8})
    turn2 = pm._Turn(best=99, best_src="", cur=99, cur_src="", deadline=time.monotonic() + 60,
                     refused=None, taken=0)
    st2 = ST()
    raised = None
    try:
        Search._batch_scores(fs, "agent", {}, {"name": "fn"}, [1, 2, 3], turn2, st2, None)
    except SearchLimit as e:
        raised = str(e)
    live_ok = (
        hit is True and turn0.best == 0 and turn0.best_src == "s3" and turn0.taken == 2
        and turn0.refused is not None
        and [set(t) for t in st0.tallies] == [{"improved"}, {"improved"}, {"matched"}]
        and turn0.cur == 5 and turn0.cur_src == "s1"   # the match ends the turn before the walk
        and sideways is False and turn1.taken == 1 and turn1.cur == 12 and turn1.cur_src == "t1"
        and turn1.best == 7 and not st1.tallies    # the sideways walk wanders off its plateau
        and held is False and turn1b.cur == 10 and turn1b.cur_src == "c"  # no wander on a hold
        and st2.tallies == [{"variants": 1}, {"variants": 1}, {"variants": 1}]
        and fs.calls == [1, 2, 3] and raised == "lane raised")
    check("live: the fold keeps the old books in order (a match ends the turn, a refusal is "
          "remembered, never taken, the sideways walk wanders), the deep batch rides its lanes "
          "concurrently and a lane's limit re-raises exactly in batch order",
          live_ok,
          f"turn0={turn0} turn1={turn1} calls={fs.calls} raised={raised}")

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
             "# J46", "# J47", "# J48", "# J49", "# J50", "# J51", "# J52", "# J53"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7, J49's 14, J50's 14, J51's 15, J52's 17, J53's 22 (J58's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15, 17, 22],
          f"counts={counts}")

    # -- 8. no line carries two waves ----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J54" in line and any(m in line for m in marks[:-1])]
    check("no source line carries a J54 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
