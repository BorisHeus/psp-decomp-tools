"""J58 (preflight): the start checks the chain, the dive pays its lanes - Boris's own
ask, wave 15: «decompdecomp should before starting test each of the patches if they
are applied and working with also some minor stress tests so that we see if something
holds major workforce». Five majors plus the ask itself: (1) THE PRECHECK, a new
app/precheck.py that walks the house census (every patch's markers over this own
install) against an EXPECTED banked one row per wave, checks the badge against the
census (offset 43: marker n + 43 = patch n), and runs minor live stress - store
integrity, one live lap, the events agent road in the plan, the judge lanes echoing;
the boot copy informs and never blocks (the red line is the point), `decomp check`
makes the verdict the exit code, env DECOMP_VIBE_PRECHECK=0 or settings precheck off
skips it; the file composes its marker text (a literal would count itself into its
own census - that burned twice); (2) the dive pays its lanes: compile_and_diff and
deep_permute leave the forced pair _invoke used to add (SELF_JUDGE - their inner pair
brackets the whole handler, the freshness kept, the double walk not); (3) the
matcher's quarantine: TRIED and WITHDRAWN before shipping - a diagonal trim can
lose a longer cross-boundary block (j44's randomized pin caught one: the score
agreed, the rows shifted; byte-identical is the law, and autojunk had been
rejected the same way), so the general case keeps the plain matcher and the
wave banks no scoring marker; (4) the export dives in a pool (one matched function's whole
dive is _export_one, pool.map keeps the order); (5) the store's second diet cut:
idx_events_agent_kind_time (agent, kind, created_at) covers the agent's road and
retires idx_events_agent and idx_events_time, migrations on open; (6) the range
gate follows the machine (MAX_TASKS 4..12). Badge in app/patchset.py, phrase
# J58: the start checks the chain, the dive pays its lanes (101st patch), the wave's
patch decomp-vibe-preflight.patch. Wave census recounted from the tree: 14 markers
across 6 files, J59's own count banks next wave."""

import os
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent

sys.path.insert(0, str(HERE))
import importlib.abc  # noqa: E402
import importlib.machinery  # noqa: E402

import _stubs  # noqa: E401,F403  (capstone/httpx stubs before decompnet imports)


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

for _name, _attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                      ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                      ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                      ("mcp.server.streamable_http", {"MCPServer": object}),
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

import json  # noqa: E402  (after the stubs, like every j-suite)
import tempfile  # noqa: E402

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


CENSUS = {  # J58's own markers, recounted from the tree at wave 15 (the badge rides # J58)
    "app/cli.py": 4,
    "app/tools.py": 2,
    "rom/export.py": 4,
    "app/rangecheck.py": 2,
    "app/patchset.py": 1,
    "store.py": 1,
}


CFG = json.dumps({"platform": "psp",
                  "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN", "size": 1,
                          "sha1": "", "byte_order": "", "compiler_guess": ""},
                  "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [], "range_checks": []})


def _seeded_net(tag: str):
    from decompnet.app.engine import RomNetwork  # noqa: E402  (main's import is local to main)
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    net._keep_tmp = tmp  # the db file lives here: the handle outlives the function
    alice = net.authenticate(net.register_agent("alice", "Boris"))
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?, 'P', 'mips', '/tmp', ?)",
                   ("tf2", CFG))
    return net, alice


class _Boom:
    def __getattr__(self, name):
        raise RuntimeError(f"{name} on a dead thing")


class _Log:
    def __init__(self):
        self.lines = []

    def __call__(self, line):  # at_boot's skip line speaks to the log itself
        self.lines.append(line)

    def info(self, fmt, *args):
        self.lines.append(fmt % args if args else fmt)


class _ProgressProbe:
    def __init__(self, real, counts):
        self._real, self._c = real, counts

    def sync(self, *a, **k):
        self._c[bool(k.get("force"))] += 1
        return self._real.sync(*a, **k)

    def __getattr__(self, name):
        return getattr(self._real, name)


def main() -> int:
    print("J58 (preflight: the start checks the chain, the dive pays its lanes - Boris's own ask, wave 15)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 101, the J58 phrase, the wave's patch clean -----------------------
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
            and sum(1 for l in targets if l.startswith("/dev/null")) == 2
            and any(l == "+++ b/src/decompnet/app/precheck.py" for l in plines
                   if l.startswith("+++ b/src/"))
            and len(targets) == 53)  # the wave's exact cut: 7 src + 45 rolled suites + this new suite
    check("the badge: PATCH_LEVEL 101, one # J58 marker (and its predecessor gone), the phrase rides, "
          "the wave's patch clean (53 floors of chain, RAW labels, every target real, two new files)",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J57") == 0
          and lvl_src.count("# J56") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. the precheck's own laws: composed markers, banked EXPECTED, badge vs census ---------------
    print(".. check 2", flush=True)
    from decompnet.app import precheck as pmod  # noqa: E402
    precheck_src = read("app", "precheck.py")
    literals = [f"# J{n}" for n in range(19, 59) if f"# J{n}" in precheck_src]
    live_default = pmod.census()
    live_rooted = pmod.census(Path(src, "decompnet"))
    check("the start's own check walks the house census without ever writing a marker literal "
          "(a literal would count this file into its own answer), EXPECTED banks one row per "
          "wave (40 rows, first 188, last two the badge's move: 20 then 16), marker + 43 = patch, "
          "and the live walk over THIS tree answers exactly",
          not literals
          and pmod.FIRST_MARKER == 19 and pmod.MARKER_PATCH_OFFSET == 43
          and len(pmod.EXPECTED) == 40 and pmod.EXPECTED[0] == 188
          and pmod.EXPECTED[-2] == 20 and pmod.EXPECTED[-1] == 14
          and patchset.PATCH_LEVEL == pmod.FIRST_MARKER + len(pmod.EXPECTED) - 1 + pmod.MARKER_PATCH_OFFSET
          and live_default == list(pmod.EXPECTED) and live_rooted == list(pmod.EXPECTED),
          f"literals={literals[:3]} rows={len(pmod.EXPECTED)} live_tail={live_default[-3:]}")

    # -- 3. the verdict live: APPLIED and WORKING, the skip gauge, the boot never dies ---------------
    print(".. check 3", flush=True)
    net, alice = _seeded_net("j58verify")
    said, lines_ok = [], False
    ok, lines = pmod.verify(net, say=said.append)
    whole = " ".join(said + lines)
    lines_ok = (ok and said
                and said[0].startswith("patch check: APPLIED and WORKING")
                and "all 40 marker waves live" in whole
                and "badge: PATCH_LEVEL 101" in whole
                and "quick_check ok" in whole
                and "events road: the agent-kind index answers" in whole
                and "echo jobs answered in order" in whole)
    had_env = "DECOMP_VIBE_PRECHECK" in os.environ
    old_env = os.environ.get("DECOMP_VIBE_PRECHECK")
    try:
        os.environ["DECOMP_VIBE_PRECHECK"] = "0"
        env_off = pmod._wanted(None)
        os.environ["DECOMP_VIBE_PRECHECK"] = "1"
        env_on = pmod._wanted(None)
        del os.environ["DECOMP_VIBE_PRECHECK"]
        key_off = pmod._wanted(types.SimpleNamespace(data={"precheck": 0}))
        key_on = pmod._wanted(types.SimpleNamespace(data={"precheck": True}))
        key_quiet = pmod._wanted(types.SimpleNamespace(data={}))
    finally:
        if had_env:
            os.environ["DECOMP_VIBE_PRECHECK"] = old_env
    boot_log = _Log()
    pmod.at_boot(net, types.SimpleNamespace(data={"precheck": 0}), log=boot_log)
    skipped = boot_log.lines == ["patch check: skipped (DECOMP_VIBE_PRECHECK=0 or settings precheck off)"]
    broke_ok = True
    broken_log = _Log()
    try:
        pmod.at_boot(types.SimpleNamespace(store=_Boom(), judge_wide=_Boom()), None, log=broken_log)
    except Exception:  # noqa: BLE001 - the law says NO exception escapes the boot copy
        broke_ok = False
    broke_out = " ".join(broken_log.lines)
    check("verify answers for the whole install (every patch applied, the badge honest, the store's "
          "integrity, the agent road in the plan, the lanes echoing), the skip gauge orders env first "
          "deliberate-off, settings second, ON when neither speaks, the boot copy skips silently when "
          "told, and a dead store is a red LINE, never a dead boot",
          lines_ok and env_off is False and env_on is True and key_off is False
          and key_on is True and key_quiet is True and skipped and broke_ok
          and "PROBLEMS FOUND" in broke_out and "! store" in broke_out,
          f"verify_ok={lines_ok} env={env_off}/{env_on} key={key_off}/{key_on}/{key_quiet} "
          f"skipped={skipped} never_raises={broke_ok} boot_lines={broken_log.lines[:2]}")

    # -- 4. the dive pays its lanes (M1): _invoke asks for zero forced, the inner pair pays -----------
    print(".. check 4", flush=True)
    tl_src = read("app", "tools.py")
    net2, agent2 = _seeded_net("j58lanes")
    counts = {True: 0, False: 0}
    net2.progress = _ProgressProbe(net2.progress, counts)
    save_handler = tools.HANDLERS["compile_and_diff"]

    def _fake_dive(net_, agent, slug, **kw):
        net_.progress.sync(slug, force=True)   # the dive's own pair brackets the handler
        net_.progress.sync(slug, force=True)
        return "dove ok"

    tools.HANDLERS["compile_and_diff"] = _fake_dive
    try:
        out = tools.call(net2, agent2, "tf2", "compile_and_diff", {})
    finally:
        tools.HANDLERS["compile_and_diff"] = save_handler
    check("SELF_JUDGE carves the two dives out of the forced pair (their inner pair brackets the whole "
          "handler), the FAST_LANE itself untouched, and live: a compile_and_diff call pays its own two "
          "syncs (the inner pair) while _invoke asks for ZERO forced - the freshness kept, the double "
          "walk gone",
          'SELF_JUDGE = frozenset({"compile_and_diff", "deep_permute"})' in tl_src
          and 'FAST_LANE = frozenset({"claim_function", "share_knowledge", "try_compiler"})' in tl_src
          and "forced = name not in READ_ONLY and name not in FAST_LANE and name not in SELF_JUDGE  # J58: the dive pays its lanes (101st patch)" in tl_src
          and out == "dove ok" and counts[True] == 2 and counts[False] >= 2,
          f"out={out!r} forced={counts[True]} free={counts[False]}")

    # -- 5. the matcher's truth: the quarantine withdrawn, the fast exits and the plain core held --
    print(".. check 5", flush=True)
    sc_src = read("scoring.py")
    check("the trim-based quarantine was tried and WITHDRAWN (a diagonal suffix trim can lose a "
          "longer cross-boundary block: j44's randomized pin caught the rows shifting while the "
          "score agreed, and byte-identical is the law autojunk flunked too), so scoring banks no "
          "wave marker and the general case rides the plain matcher with autojunk off, J44's equal "
          "and disjoint fast exits kept as the only shortcuts before it",
          "_quarantined_opcodes" not in sc_src
          and "if t_mn == c_mn:  # J44: the judge pays once (87th patch)" in sc_src
          and "elif set(t_mn).isdisjoint(c_mn):  # J44: the judge pays once (87th patch)" in sc_src
          and "opcodes = difflib.SequenceMatcher(a=t_mn, b=c_mn, autojunk=False).get_opcodes()" in sc_src,
          f"quarantine={('_quarantined_opcodes' in sc_src)}")

    # -- 6. the export dives in a pool (M6) and the range gate follows the machine (M5) --------------
    print(".. check 6", flush=True)
    ex_src = read("rom", "export.py")
    rc_src = read("app", "rangecheck.py")
    from decompnet.app import rangecheck as rcmod  # noqa: E402
    from decompnet.app import workers  # noqa: E402
    check("the export pays one lane per matched function (the closure _export_one, pool.map under it "
          "keeps the fold order, the pool sized by the machine), and the range checks hand out "
          "neighbours to a gate that scales with the machine instead of saying 4 on every box",
          "from concurrent.futures import ThreadPoolExecutor  # J58: the dive pays its lanes (101st patch)" in ex_src
          and "from ..app import workers  # J58: the export's lanes follow the machine" in ex_src
          and "def _export_one(f):  # J58: the dive pays its lanes (101st patch)" in ex_src
          and "with ThreadPoolExecutor(min(len(functions), workers.WORKERS)) as pool:  # J58: the dive pays its lanes (101st patch)" in ex_src
          and "pool.map(_export_one, functions)" in ex_src
          and "from . import workers  # J58: the checks follow the machine (101st patch)" in rc_src
          and "MAX_TASKS = max(4, min(12, workers.WORKERS))  # J58: the checks follow the machine (101st patch)" in rc_src
          and rcmod.MAX_TASKS == max(4, min(12, workers.WORKERS)) and 4 <= rcmod.MAX_TASKS <= 12,
          f"MAX_TASKS={rcmod.MAX_TASKS} workers={workers.WORKERS}")

    # -- 7. the store's second diet cut (M7): the agent's own road, the retired pair dropped ---------
    print(".. check 7", flush=True)
    net3, _ = _seeded_net("j58store")
    st_src = read("store.py")
    names = {r["name"] for r in net3.store.all("SELECT name FROM sqlite_master WHERE type='index'")}
    events_idx = {n for n in names if n.startswith("idx_events")}
    with net3.store.tx() as db:
        plan2 = " ".join(r["detail"] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM events WHERE project_id=1 AND "
            "agent_id=1 AND kind='release'").fetchall())
        plan_agent = " ".join(r["detail"] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM events WHERE agent_id=0 AND kind='expired'").fetchall())
    check("idx_events_agent_kind_time (agent, kind, created_at) covers the agent's road and the planner "
          "rides it COVERING on the agent-only sweep, the project-pinned count keeps its measured detail "
          "shape, the retired pair "
          "(idx_events_agent, idx_events_time) is gone from a fresh store and its schema block stays "
          "retired, and the migrations drop both on any inherited open (j36's signposts stay honest)",
          events_idx == {"idx_events_agent_time", "idx_events_agent_kind_time",
                         "idx_events_detail", "idx_events_project_time"}
          and "idx_events_detail " in plan2 + " " and "idx_events_agent_kind_time " in plan_agent + " "
          and "idx_events_agent " not in plan2 + " "
          and "CREATE INDEX IF NOT EXISTS idx_events_agent_kind_time ON events(agent_id, kind, created_at)" in st_src
          and 'self.conn.execute("DROP INDEX IF EXISTS idx_events_agent")' in st_src
          and 'self.conn.execute("DROP INDEX IF EXISTS idx_events_time")' in st_src
          and "idx_events_agent ON events(project_id, agent_id, kind)" not in st_src,
          f"events_idx={sorted(events_idx)} plan2={plan2!r}")

    # -- 8. the wave's census and the counted waves hold ----------------------------------------------
    print(".. check 8", flush=True)
    census_read, extra, blobs = {}, [], []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        blobs.append(text)
        n = text.count("# J58")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n:
            census_read[rel] = n
        if n and rel not in CENSUS:
            extra.append(rel)
    whole = chr(10).join(blobs)
    marks = [f"# J{n}" for n in range(19, 59)]
    live = [whole.count(m) for m in marks]
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J58" in line and any(m in line for m in marks[:-1])]
    check("the wave's census stands (14 markers across 6 files) and the counted waves hold through "
          "J57's 20 (recounted: the badge moved to J58) with J58's live 16 on top, the collision "
          "walk clean, J59's own count banks next wave",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 14 and len(CENSUS) == 6
          and live == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                       16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15, 17, 22, 10, 10, 18, 20, 14]
          and not collisions,
          f"census={census_read} extra={extra[:3]} live={live[-3:]} collisions={collisions[:2]}")

    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
