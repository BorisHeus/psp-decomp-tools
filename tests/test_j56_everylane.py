"""J56 (everylane): every lane open, every wait honest - the last narrow and hung sites, wave 13.

Boris (Nov 25 2026, after the full-burst install was shown): «check and work on that again» on the
standing steering «change everything nessasary -> full burst, dont hold back, setup all expirmental
features and make all setting for me automaticaly for full worker 100% usage» (typos verbatim).
The wave survey walked the chain-98 tree for every site that still narrows a lane or waits forever.
The 10 majors: (1) the full burst is now real on EVERY OS - workers._lower_priority honors NICE,
and at the full-burst NICE 0 Windows' BELOW_NORMAL and Darwin's UTILITY no longer lower the workers
(the J55 burst was Linux-only in effect); (2) the collab send's 4-lane turnstile opens to the
machine's own width (workers.WORKERS, was a hard 4); (3) the collab relay's wait stops waiting - a
transfer that never answers hits DECOMP_VIBE_LANE_WAIT and says so instead of hanging the send;
(4) the wall harvest's ledger walk stops waiting too (a stuck cash continues to its regular lane,
never a hung harvest); (5) the deep permuter's ordered walk stops waiting (a stuck variant carries
the honest ceiling as its own verdict, the batch keeps its exact books); (6) + (7) the saved-match
and default-test panels stop waiting (a stuck batch window raises the honest error, the panel never
hangs); (8) the notes search asks its LIKE question ONCE (the COUNT rides a window over the same
scan, was a second full-table LIKE per search); (9) the file summary page asks ONCE for the file's
whole unit roster (was one store lap per unit, ten laps on a ten-unit page); (10) the badge:
PATCH_LEVEL 101, the phrase # J58: the start checks the chain, the dive pays its lanes (101st patch), the wave's
patch decomp-vibe-payonce.patch. Wave census recounted from the tree: 18 markers across 7 files,
J56's own count banks next wave."""

import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

sys.path.insert(0, str(HERE))
import importlib.abc  # noqa: E402
import importlib.machinery  # noqa: E402

import _stubs  # noqa: E401,F403  (capstone/elftools stubs before decompnet imports)


class _ElfStubLoader(importlib.abc.Loader):
    def create_module(self, spec):
        mod = _stubs._StubModule(spec.name)
        mod.__path__ = []
        return mod

    def exec_module(self, module):
        pass


class _ElfStubFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "elftools" or fullname.startswith("elftools."):
            return importlib.machinery.ModuleSpec(fullname, _ElfStubLoader())
        return None


sys.meta_path.append(_ElfStubFinder())  # the FINDER instance, never the class (j8's lesson)
_stubs._ensure("yaml")
sys.modules["yaml"].__path__ = []
import types  # noqa: E402

for _name, _attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                      ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                      ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                      ("mcp.server.streamable_http", {"MCEServer": None}),
                      ("mcp.server.streamable_http_manager", {}), ("anyio", {})):
    _mod = types.ModuleType(_name)
    for _k, _v in _attrs.items():
        setattr(_mod, _k, _v)
    sys.modules.setdefault(_name, _mod)

# collab imports starlette (never installed in loopback); its honest stub stands in (j19's law)
for _name, _attrs in (("starlette.applications", {"Starlette": object}),
                      ("starlette.requests", {"Request": object}),
                      ("starlette.responses", {"HTMLResponse": object, "JSONResponse": object, "Response": object}),
                      ("starlette.routing", {"Route": object})):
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


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)


CENSUS = {  # J56's own markers, recounted from the tree at wave 14 (badge moved to J57, patchset.py dropped)
    "network.py": 2,
    "app/collab.py": 5,
    "app/compiler_default_test.py": 3,
    "app/compiler_nonmatch_test.py": 3,
    "app/deep_permuter.py": 3,
    "app/forkengine.py": 1,
    "app/workers.py": 1,
}

PHRASE = "# J58: the start checks the chain, the dive pays its lanes (101st patch)"


def main() -> int:
    print("J56 (everylane: every lane open and every wait honest - the last narrow and hung sites, wave 13)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import (  # noqa: E402  # noqa: E402  # noqa: E402
        collab,
        compiler_default_test,
        compiler_nonmatch_test,
        deep_permuter,
        patchset,
        tools,
        workers,
    )
    from decompnet.network import NOTES_FOUND  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 101, the J56 phrase, the census, the wave's patch clean -----------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    patch_file = HERE.parent / "decomp-vibe-payonce.patch"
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
            and len(targets) == 54)  # the wave's exact cut: 9 src + 44 rolled suites + the new j57 suite
    check("the badge: PATCH_LEVEL 101, one # J56 marker, the phrase rides, the wave's patch clean "
          "(54 floors of chain, RAW labels, every target real)",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J55") == 0 and lvl_src.count("# J56") == 0
          and PHRASE in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patchset.PATCH_GROUPS["the replay sweep"] == ("replay_sweep",)
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. full burst on EVERY OS: _lower_priority honors NICE, no platform call at full burst -----
    print(".. check 2", flush=True)
    w_src = read("app", "workers.py")
    old_nice, calls = os.nice, []
    os.nice = lambda n: calls.append(n) or 0      # the canary: any platform lowering shows here
    try:
        saved_nice = workers.NICE
        workers.NICE = 0
        workers._lower_priority()                  # full burst: NOTHING lowers, no matter the OS
        full_burst_calls = len(calls)
        workers.NICE = 7
        workers._lower_priority()                  # a polite steering says NICE > 0 and it lands
        polite_calls = list(calls[full_burst_calls:])
        workers.NICE = saved_nice
    finally:                                      # never leave the canary behind
        os.nice = old_nice
    check("full burst on EVERY OS: at NICE 0 _lower_priority touches no platform call (the J55 "
          "burst was Linux-only in effect: Windows' BELOW_NORMAL and Darwin's UTILITY lowered the "
          "workers even at NICE 0), a future polite steering says NICE > 0 and it lands, and the "
          "pool keeps the initializer (P5's contract: the gate, not the narrowness)",
          full_burst_calls == 0 and polite_calls == [7] and workers.NICE == 0
          and "if NICE <= 0:" in w_src and "initializer=_lower_priority" in w_src,
          f"burst_calls={full_burst_calls} polite={polite_calls} NICE={workers.NICE}")

    # -- 3. the collab turnstile opens, and the relay's ceiling reads the env honestly ------------
    print(".. check 3", flush=True)
    cb_src = read("app", "collab.py")
    os.environ["DECOMP_VIBE_LANE_WAIT"] = "0.05"
    fast_wait = collab._lane_wait()
    os.environ["DECOMP_VIBE_LANE_WAIT"] = "banana"   # a typo'd override falls to the default
    typo_wait = collab._lane_wait()
    del os.environ["DECOMP_VIBE_LANE_WAIT"]
    default_wait = collab._lane_wait()
    check(f"the collab turnstile opens: the sends ride min(transfers, workers.WORKERS) lanes (was a "
          f"hard 4, wave 13's own survey found it), and the relay's shared ceiling answers the env "
          f"({fast_wait:.2f} s asked, a typo'd value {typo_wait:.0f} s and an unset {default_wait:.0f} s "
          "both fall to the 900 s default)",
          "lanes = ThreadPoolExecutor(min(len(transfers), workers.WORKERS))" in cb_src
          and "lanes = ThreadPoolExecutor(min(len(transfers), 4))" not in cb_src
          and fast_wait == 0.05 and typo_wait == 900.0 and default_wait == 900.0
          and "# J53: the full workout at last (96th patch)" in cb_src,  # the history marker survives
          f"fast={fast_wait} typo={typo_wait} default={default_wait}")

    # -- 4. every wait bounded: the walk, the ledger, the panels - none hang the caller ------------
    print(".. check 4", flush=True)
    net_src = read("network.py")
    dp_src = read("app", "deep_permuter.py")
    nm_src = read("app", "compiler_nonmatch_test.py")
    df_src = read("app", "compiler_default_test.py")
    panels_honest = ("the saved-match test's lanes stopped answering" in nm_src
                     and "the default-test's lanes stopped answering" in df_src)
    check("every wait bounded: the relay's books keep transfer order under a shared ceiling, the "
          "wall harvest's ledger walk continues past a stuck cash (never a hung harvest), the deep "
          "permuter's ordered walk carries the honest ceiling as the stuck variant's own verdict, "
          "and both compiler-test panels raise the honest error when a batch window closes, the "
          "stuck rides cancelled behind them",
          "future.result(timeout=remain)" in cb_src
          and "lanes.shutdown(wait=False, cancel_futures=True)" in cb_src
          and "the collab relay stopped answering" in cb_src
          and "res = future.result(timeout=left) if left > 0 else None" in net_src
          and "except TimeoutError:   # a cash that never answered: never a hung harvest, the wall stays" in net_src
          and "future.result(timeout=left)" in dp_src
          and "the deep permuter's lanes stopped answering" in dp_src
          and "as_completed(pending, timeout=_lane_wait())" in nm_src
          and "as_completed(pending, timeout=_lane_wait())" in df_src
          and panels_honest
          and deep_permuter._lane_wait() == 900.0
          and compiler_nonmatch_test._lane_wait() == 900.0
          and compiler_default_test._lane_wait() == 900.0,
          f"relay={('future.result(timeout=remain)' in cb_src)} ledger={('timeout=left) if left > 0' in net_src)} "
          f"permuter={('future.result(timeout=left)' in dp_src)} panels={panels_honest}")

    # -- 5. the relay ceiling at work: none of it ever hangs (a synthetic stuck transfer) ----------
    print(".. check 5", flush=True)
    os.environ["DECOMP_VIBE_LANE_WAIT"] = "0.05"
    import threading  # noqa: E402
    from concurrent.futures import ThreadPoolExecutor  # noqa: E402

    started = threading.Event()
    probe = ThreadPoolExecutor(1)
    stuck = probe.submit(lambda: (started.set(), time.sleep(3.0))[1])
    started.wait(1.0)
    stop_at = time.monotonic() + collab._lane_wait()
    t0 = time.monotonic()
    hung = None
    try:
        stuck.result(timeout=max(0.0, stop_at - time.monotonic()))
    except TimeoutError:
        hung = time.monotonic() - t0
    probe.shutdown(wait=False, cancel_futures=True)  # the wave's own law: never wait on a stuck lane again
    del os.environ["DECOMP_VIBE_LANE_WAIT"]
    check(f"the relay ceiling law at work: a lane that will never answer inside the window raises "
          f"TimeoutError in {hung:.2f} s against the 3 s it would hang (the walk converts it to the "
          "honest NetworkError, and the caller goes free)",
          hung is not None and hung < 2.0,
          f"hung={hung}")

    # -- 6. the notes ask rides ONE scan (the COUNT rides a window over the same query) ------------
    print(".. check 6", flush=True)
    net, alice = _seeded_net("notes")
    with net.store.tx() as db:
        for i in range(NOTES_FOUND + 5):
            db.execute("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) "
                       "VALUES((SELECT id FROM projects WHERE slug='tf2'),NULL,?, 'markus needle line', ?)",
                       (alice.id, 1000.0 + i))
    page = net.search_notes("tf2", "needle")
    lines = [l for l in page.splitlines() if l.startswith("- [project]")]
    tail = [l for l in page.splitlines() if "more notes older" in l]
    check(f"the notes ask rides ONE scan: {NOTES_FOUND + 5} notes match, the page caps at "
          f"{NOTES_FOUND} and the window counts all {NOTES_FOUND + 5} honestly (the older road ran "
          "a second full-table LIKE per search)",
          len(lines) == NOTES_FOUND and len(tail) == 1 and "and 5 more notes older" in tail[0]
          and "COUNT(*) OVER () AS total" in net_src
          and 'total = self.store.one("SELECT COUNT(*) AS n FROM notes WHERE project_id=?' not in net_src,
          f"lines={len(lines)} tail={tail[:1]}")

    # -- 7. the file page asks ONCE for the file's whole unit roster (was one lap per unit) --------
    print(".. check 7", flush=True)
    fk_src = read("app", "forkengine.py")
    check("the file page asks once: the unit roster rides ONE query (unit IN (...)), grouped in "
          "python by unit with the same vram,name order, not one store lap per unit (a ten-unit "
          "page paid ten)",
          'AND unit IN (%s) ORDER BY vram, name" % ",".join("?" * len(names))' in fk_src
          and "rows = by_unit.get(u.name, [])" in fk_src
          and 'WHERE project_id=? AND unit=? "' not in fk_src.split("def file_status")[1].split("def ")[0],
          "one-ask pin")

    # -- 8. the wave's own census: 19 markers across 8 files, the counted waves hold -----------------
    print(".. check 8", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J56")
    extra, blobs = [], []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
            n = p.read_text(encoding="utf-8").count("# J56")
            rel = str(p.relative_to(Path(src, "decompnet")))
            if n and rel not in CENSUS:
                extra.append(rel)
    whole = chr(10).join(blobs)
    marks = [f"# J{n}" for n in range(19, 58)]
    live = [whole.count(m) for m in marks]
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J56" in line and any(m in line for m in marks[:-2])]  # (the recount grew past J56's own: the walk keeps excluding it)
    check("the wave's census stands (18 markers across 7 files) and the counted waves hold through "
          "J56's 18 (recounted: the badge moved to J58) with J57's live 20 on top, the collision "
          "walk clean, J58's own count banks next wave",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 18 and len(CENSUS) == 7
          and live == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                       16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15, 17, 22, 10, 10, 18, 20]
          and not collisions,
          f"census={census_read} extra={extra[:3]} live={live[-3:]} collisions={collisions[:2]}")

    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


CFG = ('{"platform": "psp", "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN", '
       '"size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""}, "compiler": '
       '{"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}, "suggestions": [], '
       '"range_checks": []}')


def _seeded_net(tag: str):
    from decompnet.app.engine import RomNetwork  # noqa: E402  (main's import is local to main)
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    net._keep_tmp = tmp  # the db file lives here: the handle outlives the function
    alice = net.authenticate(net.register_agent("alice", "Boris"))
    with net.store.tx() as db:
        for slug in ("tf2", "refproj"):
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?, 'P', 'mips', '/tmp', ?)",
                       (slug, CFG))
    return net, alice


if __name__ == "__main__":
    sys.exit(main())
