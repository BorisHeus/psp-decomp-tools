#!/usr/bin/env python3
"""J22 (the machine lane, decomp-vibe-machinelane.patch) tests, cut from the fleet's own
recorded evidence: the deep permuter took a function out from under d1 mid-grind and the
worker knew nothing of it — a machine agent held the lease, and every surface a worker
reads (the by-name claim refusal, the brief's claim line, the queue's held list) said
only a name; a machine best then rode the brief as "score N by so-and-so", indistinguishable
from a worker's spelling lesson to regrind, and machine matches read like worker matches.
The polarity lock law (c.le+bc1tl: three functions carried it, three workers rediscovered
it one probe grid at a time) and the freed-arg-register regalloc family (d1's walls, new
territory with no reading path) get their fleet-guide topics in the same patch.

Run: python3 tests/test_j22_machinelane.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j22_machinelane.py   # explicit source tree"""
import json
import re
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    import os
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


def stub_third_party():
    sys.path.insert(0, str(HERE))
    import importlib.abc  # noqa: E402
    import importlib.machinery  # noqa: E402

    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)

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

    sys.meta_path.append(_ElfStubFinder())  # the FINDER instance, never the class (j8's lesson)
    _stubs._ensure("yaml")  # ForkEngine reads forks/dtksplits, which reads yaml
    sys.modules["yaml"].__path__ = []
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def main() -> int:
    print("J22 (the machine lane: machine claims, bests and matches say what they are)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.engine", "decompnet.app.tools",
                    "decompnet.app.patchset", "decompnet.scoring", "decompnet.app.cli"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    stub_third_party()  # BEFORE the engine imports (j8's lesson: elftools needs the finder first)
    sys.path.insert(0, str(src))

    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
        return ok

    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    workers = 0

    def fresh_worker():        # the fleet's law: one claim per worker, so a fresh one each time (w0 first)
        nonlocal workers
        name = f"w{workers}"
        workers += 1
        return net.authenticate(net.register_agent(name, "Boris"))

    machine = net.authenticate(net.register_agent("deep-permuter", "decompdecomp"))

    CFG = json.dumps({"platform": "psp", "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN",
                                                "size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        for name, vram in (("MACHINE_FN", 0x08808000), ("HELD_FN", 0x08809000),
                           ("MATCH_M", 0x0880A000), ("MATCH_W", 0x0880B000),
                           ("BEST_M", 0x0880C000), ("BEST_W", 0x0880D000)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,40,112,'',0)", (pid, name, vram))

    def fn(name):
        return net._function(name, "board")

    now = time.time()

    # -- 1. the by-name claim on a machine-held function names the machine lane, not a squatter --
    print(".. check 1", flush=True)
    with net.store.tx() as db:  # the deep permuter's own hold: claimed_at + a living lease
        db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn("MACHINE_FN")["id"], machine.id, now, now + 1800))
    w1 = fresh_worker()
    try:
        net.claim(w1, "board", "MACHINE_FN")
        refused, msg = False, "(no refusal)"
    except Exception as e:
        refused, msg = True, str(e)
    check("the by-name claim on the deep permuter's hold is refused in the machine lane's own words "
          "(a search at work, claim another, re-claim when it lets go)",
          refused and "MACHINE_FN is held by the deep-permuter (a decompdecomp machine agent" in msg
          and "claim another from the queue" in msg
          and "re-claim this one when its lease ends" in msg,
          f"refusal={msg[:300]!r}")

    # -- 2. a worker holder's refusal keeps the old words (no machine clause where none belongs) --
    print(".. check 2", flush=True)
    w2 = fresh_worker()
    with net.store.tx() as db:
        db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn("HELD_FN")["id"], w2.id, now, now + 1800))
    try:
        net.claim(w1, "board", "HELD_FN")
        refused2, msg2 = False, "(no refusal)"
    except Exception as e:
        refused2, msg2 = True, str(e)
    check("a worker's by-name refusal is unchanged: the holder named, the lease counted, no machine clause",
          refused2 and "HELD_FN is claimed by w1 for another" in msg2 and "machine agent" not in msg2,
          f"refusal={msg2[:200]!r}")

    # -- 3. the brief of a machine-held function speaks the lane (and still says whose lease it is) --
    print(".. check 3", flush=True)
    brief = net.get_function("MACHINE_FN", "board", w1)
    check("the machine-held brief keeps the claim line and adds the lane: a machine search owns the "
          "lease, it can match while it runs, never means given up, other work meanwhile",
          "claimed by deep-permuter, lease expires in" in brief
          and "the deep-permuter is one of decompdecomp's own machine agents" in brief
          and "never means the fleet gave up" in brief
          and "take other work from the queue" in brief,
          f"brief head={brief[:400]!r}")

    # -- 4. a worker-held brief carries no machine sentence (the additive law holds) --
    print(".. check 4", flush=True)
    brief_w = net.get_function("HELD_FN", "board", w1)
    check("a worker-held brief is the old shape whole: the claim line, no machine sentence",
          "claimed by w1, lease expires in" in brief_w and "machine agents" not in brief_w,
          f"brief head={brief_w[:300]!r}")

    # -- 5. the queue's held list marks machine holders as searches, and says how to act --
    print(".. check 5", flush=True)
    for name in ("MATCH_M", "MATCH_W", "BEST_M", "BEST_W"):  # hold every open function: the
        holder = fresh_worker()                             # queue must come back empty-handed
        with net.store.tx() as db:
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn(name)["id"], holder.id, now, now + 1800))
    w3 = fresh_worker()
    nothing = net.claim(w3, "board")  # every open function is held: the queue has nothing free
    check("nothing_to_claim names the machine hold as what it is (a machine search at work) and the "
          "road around it",
          "MACHINE_FN (the deep-permuter, a machine search," in nothing
          and "1 of them by machine agents: the app's own searches, which often end matched" in nothing
          and "don't wait one out" in nothing
          and "HELD_FN (w1," in nothing,
          f"nothing={nothing[:500]!r}")

    # -- 6. a machine MATCHED block names machine output: real shapes, no worker lesson --
    print(".. check 6", flush=True)
    with net.store.tx() as db:
        db.execute("UPDATE functions SET status='matched', matched_source='int m;', "
                   "matched_agent_id=?, matched_at=? WHERE name='MATCH_M'", (machine.id, now))
        db.execute("UPDATE functions SET status='matched', matched_source='int w;', "
                   "matched_agent_id=?, matched_at=? WHERE name='MATCH_W'", (w2.id, now))
    brief_mm = net.get_function("MATCH_M", "board", w1)
    brief_mw = net.get_function("MATCH_W", "board", w1)
    check("a machine match names its author as machine output (shape is evidence, spellings earned "
          "no worker lesson); a worker match keeps the old line whole",
          "MATCHED by the deep-permuter (a machine agent's search found this" in brief_mm
          and "earned no worker lesson" in brief_mm
          and "MATCHED by w1 " in brief_mw and "machine agent" not in brief_mw,
          f"machine={brief_mm.find('MATCHED by')} worker={brief_mw.find('MATCHED by')}")

    # -- 7. a machine best marks the lane (judge_info before trusting it); a worker best is unchanged --
    print(".. check 7", flush=True)
    with net.store.tx() as db:
        db.execute("UPDATE functions SET best_source='int b;', best_score=900, best_agent_id=?, "
                   "attempts=3 WHERE name='BEST_M'", (machine.id,))
        db.execute("UPDATE functions SET best_source='int c;', best_score=950, best_agent_id=?, "
                   "attempts=4 WHERE name='BEST_W'", (w2.id,))
    brief_bm = net.get_function("BEST_M", "board", w1)
    brief_bw = net.get_function("BEST_W", "board", w1)
    check("the best-attempt head marks a machine author (a machine search's best; judge_info before "
          "trusting its lane) and a worker's stays the old line byte-for-byte",
          "by the deep-permuter (a machine search's best" in brief_bm
          and "judge_info before trusting its lane" in brief_bm
          and "### Best attempt so far: score 950 by w1 (4 attempts total) — start from this" in brief_bw
          and "machine search" not in brief_bw,
          f"machine head={brief_bm[brief_bm.find('### Best'):][:200]!r}")

    # -- 8. the guide gains its three topics (the lane, the polarity lock, the regalloc wall) --
    print(".. check 8", flush=True)
    fleet = (Path(src) / "decompnet" / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("the fleet guide carries the machine lane, the c.le+bc1tl polarity lock and the "
          "freed-arg-register regalloc reading path, all seated before the session-end topic",
          "## The machine lane: a claim that is a search, not an owner" in fleet
          and "## Float compares carry a polarity lock: read the pair before spelling it" in fleet
          and "## Regalloc walls: when registers cross columns" in fleet
          and fleet.index("## Regalloc walls") < fleet.index("## Ending a session"),
          "guide headings off")

    # -- 9. the wiring is whole: five J22 sites in network.py, additive everywhere; roster stands --
    print(".. check 9", flush=True)
    nsrc = (Path(src) / "decompnet" / "network.py").read_text(encoding="utf-8")
    marks = len(re.findall("# J22", nsrc))
    check(f"network.py carries exactly {marks} J22 marks (the five worker touchpoints), "
          "and the machine clauses ride only where they belong",
          marks == 5,
          f"marks={marks}")
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 groups, nothing else moved",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
