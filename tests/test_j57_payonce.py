"""J57 (payonce): the batch pays once, the wait wakes on time - the audit's recovery
order, wave 14. Boris's standing steering stays (the full machine working); the chain-99
speed audit's honest findings drove this one: the width caps were already gone, what
still serialized the fleet was the pay-per-variant shape. The 10 majors: (1) the claims
sweep rides the index it always walked without; (2) the sweep's story lands in one
insert per (project, agent) on the app's hottest write table; (3) judge_tail reads the
banked parse; (4) the probe grid (try_compiler, the fleet's hottest free lane) rides
FAST_LANE - a probe verdict is a store row a stale folder cannot misjudge, the claim's
own H3 argument, while its forced pair only serialized every grid behind the fleet's
publishes; (5) the published-write acknowledgment keeps its walk but the stability look
reads the ack walk's own stamp (the second full walk retired); (6) the permuter's whole
batch rides ONE judging pair - one fresh progress in, one publish out, a mid-batch
contribution raises the variants it crossed instead of overwriting them; (7) the deep
search's lanes score under the batch's own pin, the wide batch pays the pair once, the
baseline is its own batch of one; (8) the autopilot's lease wait steps on a bell the
draft's release rings - the poll keeps the truth, the bell buys the speed, and the step
itself is a seam (_bell_wait) so the warm road's fake clock keeps its law; (9) both
draft release sites ring it; (10) MAX_RUNNING scales with the machine (floor 2, cap 6).
Badge in app/patchset.py, the phrase
# J58: the start checks the chain, the dive pays its lanes (101st patch), the wave's patch
decomp-vibe-preflight.patch (wave 15's cut). Wave census recounted from the tree: 20 markers across 8 files,
J59's own count banks next wave."""

import os
import sys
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


CENSUS = {  # J57's own markers, recounted from the tree at wave 15 (the badge rides # J58 now)
    "store.py": 1,
    "network.py": 2,
    "app/tools.py": 1,
    "app/progress.py": 1,
    "app/permute.py": 2,
    "app/deep_permuter.py": 3,
    "app/engine/judging.py": 7,
    "app/engine/autopilot.py": 3,
}


def main() -> int:
    print("J57 (payonce: the batch pays once, the wait wakes on time - the audit's recovery order, wave 14)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 101, the J58 phrase, the wave's patch clean ------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    patch_file = HERE.parent / "decomp-vibe-preflight.patch"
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
            and len(targets) == 53)  # the wave's exact cut: 7 src + 45 rolled suites + this new suite
    check("the badge: PATCH_LEVEL 101, one # J58 marker, the phrase rides, the wave's patch clean "
          "(54 floors of chain, RAW labels, every target real)",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J57") == 0 and lvl_src.count("# J56") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patchset.PATCH_GROUPS["the replay sweep"] == ("replay_sweep",)
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. the sweep rides an index and pays its story once per (project, agent) --------------------
    print(".. check 2", flush=True)
    st_src = read("store.py")
    nw_src = read("network.py")
    sweep_ok = (
        "CREATE INDEX IF NOT EXISTS idx_claims_expires ON claims(expires_at);" in st_src
        and 'self._event(db, row["project_id"], row["agent_id"], "expired", row["name"])' not in nw_src
        and "swept, bumps, freed = [], [], {}" in nw_src
        and 'freed.setdefault((row["project_id"], row["agent_id"]), []).append(row["name"])' in nw_src
        and 'self._events_many(db, project_id, agent_id, "expired", names)' in nw_src
        and 'db.executemany("UPDATE functions SET abandons=abandons+1 WHERE id=?", bumps)' in nw_src)
    check("the sweep rides the claims(expires_at) index, its story lands in one insert per "
          "(project, agent) on the hottest write table, the abandon bumps keep J50's one ride",
          sweep_ok, f"sweep_ok={sweep_ok}")

    # -- 3. judge_tail reads the banked parse ----------------------------------------------------------
    print(".. check 3", flush=True)
    tail_ok = (
        'cfg = _parsed_config(row["config"])  # J57' in nw_src
        and 'json.loads(row["config"] or "{}")' not in nw_src
        and "def _parsed_config(text: str | None) -> dict:" in nw_src)
    check("judge_tail reads the banked parse (_parsed_config), the tail's own json.loads retired",
          tail_ok, f"tail_ok={tail_ok}")

    # -- 4. the probe grid rides the fast lane ---------------------------------------------------------
    print(".. check 4", flush=True)
    tl_src = read("app", "tools.py")
    lane_ok = (
        'FAST_LANE = frozenset({"claim_function", "share_knowledge", "try_compiler"})' in tl_src
        and "forced = name not in READ_ONLY and name not in FAST_LANE and name not in SELF_JUDGE" in tl_src
        and 'SELF_JUDGE = frozenset({"compile_and_diff", "deep_permute"})' in tl_src
        and "try_compiler" in tools.HANDLERS)
    check("try_compiler rides FAST_LANE (its banks are store rows a stale folder cannot misjudge), "
          "the dive (J58) pays its own judging pair now, the roster unchanged",
          lane_ok, f"lane_ok={lane_ok}")

    # -- 5. the acknowledged write pays ONE walk-pair of stamps ---------------------------------------
    print(".. check 5", flush=True)
    pr_src = read("app", "progress.py")
    ack_ok = (
        "ack_stamp = self._stamp(folder)  # J57" in pr_src
        and "stable = self._stamp(folder) == ack_stamp  # J24: the last look, and the memo's" in pr_src
        and "stable = signature == self._walk_folder(folder, slug)" not in pr_src
        and "signature = self._walk_folder(folder, slug)  # J24: the acknowledgment walk anchors the memo" in pr_src)
    check("the stability look reads the ack walk's own stamp (the second full walk retired), "
          "the acknowledgment walk itself and the memo's J24 anchor kept",
          ack_ok, f"ack_ok={ack_ok}")

    # -- 6. the permuter's batch pays the pair once ----------------------------------------------------
    print(".. check 6", flush=True)
    from decompnet.app import permute as pm  # noqa: E402

    entered = []

    class _FakeJudging:
        def __init__(self, slug):
            self.slug = slug

        def __enter__(self):
            entered.append(self.slug)

        def __exit__(self, *exc):
            entered.append(None)

    class _FakeProgress:
        local = types.SimpleNamespace(judging=None)

        def judging(self, slug):
            return _FakeJudging(slug)

    class _FakeNet:
        progress = _FakeProgress()

    pm_src = read("app", "permute.py")
    with_null = pm._judging_of(None, {"slug": "tf2"})
    with_fake = pm._judging_of(_FakeNet(), {"slug": "tf2"})
    with_fake.__enter__()
    with_fake.__exit__(None, None, None)
    fold_ok = (
        "def _judging_of(net, proj):  # J57: the batch pays once (100th patch)" in pm_src
        and "with _judging_of(getattr(self, \"net\", None), proj):  # J57: the batch pays once (100th patch)" in pm_src
        and "with self.net.progress.judging(proj[\"slug\"]):" not in pm_src
        and with_null.__class__.__name__ == "nullcontext"
        and entered == ["tf2", None])
    check("one judging pair per batch in the fold (the per-variant pairs retired), the stub drives "
          "a bare lane, a net with a progress rides its own judging once",
          fold_ok, f"fold_ok={fold_ok} entered={entered} null={with_null.__class__.__name__}")

    # -- 7. the deep search's whole wide batch pays the pair once, under the batch's own pin ---------
    print(".. check 7", flush=True)
    from decompnet.app.deep_permuter import Search  # noqa: E402

    dp_src = read("app", "deep_permuter.py")

    class ST:
        def __init__(self):
            self.stop = __import__("threading").Event()

        def add(self, **kw):
            return None

    class _RecordSearch:
        def __init__(self):
            self.calls = []

        def _score(self, agent, proj, fn, cand, best, fork):
            self.calls.append(cand)
            return cand * 10

    rs = _RecordSearch()
    turn = types.SimpleNamespace(best=99, deadline=__import__("time").monotonic() + 30)
    scored = Search._batch_scores(rs, "agent", {}, {"name": "fn"}, [1, 2, 3], turn, ST(), None)
    deep_ok = (
        "def _lane(cand):   # J57: the batch pays once (100th patch): the lane carries the batch's own pin" in dp_src
        and "local.judging = (dslug" in dp_src
        and "futures = [pool.submit(_lane, cand) for cand in rides]" in dp_src
        and "with _judging_of(getattr(self, \"net\", None), proj):  # J57: the batch pays once (100th patch)" in dp_src
        and "try:   # J57: the batch pays once (100th patch): the baseline is its own batch of one" in dp_src
        and "pool = ThreadPoolExecutor(min(len(rides), max(2, cores.usable())))  # J53: the full workout at last (96th patch)" in dp_src
        and "for cand, future in zip(rides, futures):" in dp_src
        and scored == [(1, 10), (2, 20), (3, 30)]
        and sorted(rs.calls) == [1, 2, 3])
    check("the deep batch's lanes ride the batch's own pin, the pair pays once, J53's pool and "
          "ordered walk stay byte-honest, the baseline wraps its own pair, the stub walks bare",
          deep_ok, f"deep_ok={deep_ok} scored={scored}")

    # -- 8. the bell, the wide drafts, and the wave's own census ---------------------------------------
    print(".. check 8", flush=True)
    from decompnet.app import workers  # noqa: E402
    from decompnet.app.engine import autopilot as ap  # noqa: E402
    from decompnet.app.engine import judging as jd

    ap_src = read("app", "engine", "autopilot.py")
    jd_src = read("app", "engine", "judging.py")
    import threading
    bell = threading.Event()
    with jd._draft_wakes_lock:
        jd._draft_wakes[424242] = [bell]
    jd.draft_released(424242)
    with jd._draft_wakes_lock:
        jd._draft_wakes.pop(424242, None)
    bell_ok = (
        "_draft_wakes: dict[int, list[threading.Event]] = {}  # J57" in jd_src
        and "def draft_released(fid: int) -> None:  # J57: the wait wakes on time (100th patch)" in jd_src
        and "_bell_wait(bell, backoff)  # J57: the wait wakes on time (100th patch): the sleep waits on its bell now" in jd_src
        and "def _bell_wait(bell, backoff):  # J57: the wait wakes on time (100th patch): the step is the bell's own bounded wait" in jd_src
        and "time.sleep(backoff)" not in jd_src
        and "backoff = min(0.8, backoff * 2)  # J45: the hot road runs warm (88th patch): a long hold polls less, frees at once" in jd_src
        and bell.is_set())
    ring_ok = (
        ap_src.count("from . import judging as _judging  # J57: the wait wakes on time (100th patch): the release rings the bell") == 2
        and "_judging.draft_released(fn[\"id\"])" in ap_src
        and "_judging.draft_released(fid)" in ap_src
        and "MAX_RUNNING = max(2, min(6, workers.WORKERS // 4))  # J57: the wide machine drafts more projects at once (100th patch)" in ap_src
        and ap.MAX_RUNNING == max(2, min(6, workers.WORKERS // 4))
        and 2 <= ap.MAX_RUNNING <= 6)
    census_read = {}
    extra = []
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        blobs.append(text)
        n = text.count("# J57")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n:
            census_read[rel] = n
        if n and rel not in CENSUS:
            extra.append(rel)
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45",
             "# J46", "# J47", "# J48", "# J49", "# J50", "# J51", "# J52", "# J53", "# J54",
             "# J55", "# J56", "# J57"]
    live = [whole.count(m) for m in marks]
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                 if "__pycache__" not in p.parts
                 for line in p.read_text(encoding="utf-8").splitlines()
                 if "# J57" in line and any(m in line for m in marks[:-1])]
    check("the bell rings on release (the poll keeps the truth, the step rides the _bell_wait "
          "seam so the warm road's fake clock keeps its law), both release sites ring it, "
          "MAX_RUNNING scales with the machine, the wave's census stands (20 markers across "
          "8 files) and the counted waves hold through J56's 18 (recounted: the badge moved "
          "to J58) with J57's live 20 on top, the collision walk clean, J59's own count banks next wave",
          bell_ok and ring_ok
          and census_read == CENSUS and not extra and sum(CENSUS.values()) == 20 and len(CENSUS) == 8
          and live == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                       16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15, 17, 22, 10, 10, 18, 20]
          and not collisions,
          f"bell={bell_ok} ring={ring_ok} census={census_read} extra={extra[:3]} "
          f"live={live[-3:]} collisions={collisions[:2]}")

    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
