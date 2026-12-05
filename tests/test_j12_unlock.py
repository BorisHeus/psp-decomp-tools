#!/usr/bin/env python3
"""J12 (the unlock fronts the fleet, decomp-vibe-unlock.patch) tests, cut from the live feed's
own evidence: reading the fleet at work found one function claimed SEVEN times by three
workers with six releases, each holder telling the app the same thing — it needs an unlock
that never landed (two workers filed the identical waits note) — and 46 of 49 releases fired
the untried push-back, the unlock handed out by the needs-pivot claimed and dropped again.
The machinery was all there (the waits table, WANTED puts unlocks first, the pivot claims the
need, the brief's dependency block), but nothing closed the loop: the release closer walked
the ranked front and pointed the next worker right back at the waiter (the front's oldest lead
IS the waiter once its board row is old), the dependency block sat last on the brief where a
skimming worker never reached it, no surface said what a claimed function waits for or what
waits on it, and the ask-the-user board never showed the hand-off graph at all. The patch
fixes the loop: the closer skips functions the fleet said wait (a waiter is not a lead), the
release that abandons an unlock names what it leaves waiting, the dependency block rides with
the board lines (first, not last) and carries who filed the wait, when, how many claims
churned since without a match, and the two honest roads, my_claims tags which side of a wait
each held claim is on, decisions() lays out the graph, and project_info counts it.

Run: python3 tests/test_j12_unlock.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j12_unlock.py   # explicit source tree"""
import json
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
    print("J12 (the unlock fronts the fleet: the closer skips waiters, the waits ride first)")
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

    import decompnet  # noqa: E402
    from decompnet import network as netmod  # noqa: E402  (the _ago helper renders the ages)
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

    # project_info reads the overview: the rom block and the compiler record are part of its shape
    CFG = json.dumps({"platform": "psp", "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN",
                                                 "size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    LOAN_CFG = CFG

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('loan','loan','mips','/tmp',?)", (LOAN_CFG,))
        for slug in ("board", "loan"):
            pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        for name, vram, n in (("WAITER_FN", 0x08808000, 60), ("NEED_FN", 0x08809000, 50),
                              ("FREE_FN", 0x0880A000, 55), ("RELEASE_FN", 0x0880B000, 45),
                              ("WAIT_M", 0x0880C000, 40), ("NEED_M", 0x0880D000, 40),
                              ("MUT_A", 0x0880E000, 40), ("MUT_B", 0x0880F000, 40)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))
        lpid = db.execute("SELECT id FROM projects WHERE slug='loan'").fetchone()["id"]
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                   "VALUES(?,?,'open',?,40,112,'',0)", (lpid, "LOAN_FN", 0x08810000))

    def fn(name):
        return net._function(name, "board")

    # the live fleet's evidence, planted: a waiter released saying it needs the unlock, then three
    # claims churn on it without a match (the app's own event rows count them)
    w0 = fresh_worker()
    net.wait_for(w0, fn("WAITER_FN"), fn("NEED_FN"))

    # -- 1. the waiter's brief: the dependency block rides FIRST, with who, the churn and the roads --
    print(".. check 1", flush=True)
    churn = []
    for i in (1, 2):                     # two holders came and went without a match
        wx = fresh_worker()
        net.claim(wx, "board", "WAITER_FN")
        churn.append(wx)
        with net.store.tx() as db:        # their leases end silently; the claim events stay to count
            db.execute("DELETE FROM claims WHERE function_id=(SELECT id FROM functions WHERE name='WAITER_FN')")
    w3 = fresh_worker()
    brief1 = net.claim(w3, "board", "WAITER_FN")
    check("a claimed waiter's brief carries the wait block UP FRONT (before the assembly dump): who "
          "filed it, the claims that churned since, and the two honest roads — the unlock by name or "
          "parking a best until it lands",
          "### Waits for NEED_FN: w0 released it saying so" in brief1
          and ", and 3 claim(s) have come here since without a match" in brief1
          and "so it sits at the back of the queue until NEED_FN matches" in brief1
          and 'claim_function(function="NEED_FN") takes the unlock (it is free)' in brief1
          and "it parks until NEED_FN lands" in brief1
          and brief1.index("### Waits for NEED_FN") < brief1.index("### Target assembly"),
          f"waits block at {brief1.find('### Waits for NEED_FN')}, assembly at {brief1.find('### Target assembly')}")

    # -- 2. the unlock's brief: what its match unblocks, counted, before the assembly dump --
    print(".. check 2", flush=True)
    w4 = fresh_worker()
    brief2 = net.claim(w4, "board", "NEED_FN")
    check("a claimed unlock's brief counts what its match unblocks — the fleet's highest-leverage "
          "claim — and the block rides with the board lines, not buried last",
          "### Waited for by WAITER_FN: they were released saying they need this one first" in brief2
          and "your match here unblocks them all" in brief2
          and "the fleet's highest-leverage claim" in brief2
          and brief2.index("### Waited for by WAITER_FN") < brief2.index("### Target assembly"),
          f"waited block at {brief2.find('### Waited for by WAITER_FN')}, assembly at {brief2.find('### Target assembly')}")

    # -- 3. the matched unlock keeps its old line: read its code and use it here --
    print(".. check 3", flush=True)
    w5b = fresh_worker()
    net.wait_for(w5b, fn("WAIT_M"), fn("NEED_M"))
    with net.store.tx() as db:
        db.execute("UPDATE functions SET status='matched', matched_source='int m;', "
                   "matched_agent_id=?, matched_at=? WHERE name='NEED_M'", (w0.id, time.time()))
    brief3 = net.get_function("WAIT_M", "board", w5b)  # a view: claiming it would clear the
    # wait (claim_row's law: a wait that's over has had its turn at the front), so the
    # waiter's own unlock landing is read the way a worker skims it, without consuming it
    check("a matched unlock's waiter reads what the old block always said (read the unlock's code and "
          "use it here): the rewrite kept the branch",
          "### NEED_M matches now: w5 found this function needs it first"
          " (a callee or an inlined helper): read its code (get_function) and use it here." in brief3,
          f"brief3={brief3[:400]!r}")

    # -- 4. the queue fronts real leads only: the board's oldest lead IS a waiter here --
    print(".. check 4", flush=True)
    net._update_cfg("board", lambda cfg: cfg.__setitem__("suggestions", [
        {"id": 1, "status": "open", "t": 100.0, "function": "WAITER_FN", "text": "the lead nobody can finish",
         "toolchain": None, "flags": [], "check": "", "agents": []},
        {"id": 2, "status": "open", "t": time.time() - 3, "function": "FREE_FN", "text": "a real lead",
         "toolchain": None, "flags": [], "check": "", "agents": []}]))
    with net.store.tx() as db:            # the waiter must be FREE, so only the WAITING skip can pass it
        db.execute("DELETE FROM claims")
    w6 = fresh_worker()
    net.claim(w6, "board", "RELEASE_FN")
    net._record(fn("RELEASE_FN"), w6, 800, "int w6;", 1)
    net.release_function(w6, "RELEASE_FN", "tried, no match", "board")     # pushed back once (the law)
    said4 = net.release_function(w6, "RELEASE_FN", "asking again", "board")
    check("the release closer never points at a function the fleet said waits: the board's oldest lead "
          "is the waiter here, and the closer hands the next one that can actually match",
          "Released RELEASE_FN." in said4
          and "the queue fronts FREE_FN — the board's oldest lead (its suggestion or range check rides "
              "decisions()) — and the functions left are the hard ones" in said4
          and "the queue fronts WAITER_FN" not in said4,
          f"said4-tail={said4[-360:]!r}")

    # -- 5. abandoning the unlock names what it leaves waiting --
    print(".. check 5", flush=True)
    w7 = fresh_worker()
    net.claim(w7, "board", "NEED_FN")
    net._record(fn("NEED_FN"), w7, 700, "int w7;", 1)
    net.release_function(w7, "NEED_FN", "moving on from the unlock", "board")   # pushed back once
    said5 = net.release_function(w7, "NEED_FN", "moving on, asking again", "board")
    check("a release that abandons an unlock says what it leaves waiting: the waiter by name, the "
          "leverage gone idle, the road back",
          "Released NEED_FN." in said5
          and "What this release leaves waiting: WAITER_FN" in said5
          and "the fleet's highest-leverage claim gone idle" in said5
          and 'claim_function(function="NEED_FN") takes it again any time' in said5
          and "a match here unblocks them all (the oldest asked " in said5,
          f"said5-tail={said5[-420:]!r}")

    # -- 6. my_claims tags the waiter: which side of the wait each held claim is on --
    print(".. check 6", flush=True)
    w8 = fresh_worker()
    net.claim(w8, "board", "WAITER_FN")
    mine6 = net.my_claims(w8, "board")
    check("my_claims says a held waiter waits, and gives the road out (the unlock by name)",
          "- WAITER_FN (60 insns, open): lease " in mine6
          and (' - waits until NEED_FN matches (bank a best here or take the real road: '
               'claim_function(function="NEED_FN"))') in mine6,
          f"mine6 rows={[l for l in mine6.splitlines() if l.startswith('- ')][:2]}")

    # -- 7. my_claims tags the unlock: the leverage, counted --
    print(".. check 7", flush=True)
    w9 = fresh_worker()
    net.claim(w9, "board", "NEED_FN")
    mine7 = net.my_claims(w9, "board")
    check("my_claims says how many functions wait on a held unlock and what its match is worth",
          "- NEED_FN (50 insns, open): lease " in mine7
          and " - 1 function(s) wait on it (WAITER_FN, ...): a match here unblocks them, "
              "and it sits at the queue's front until it lands" in mine7,
          f"mine7 rows={[l for l in mine7.splitlines() if l.startswith('- ')][:2]}")

    # -- 8. decisions() lays out the hand-off graph, and the digest carries it --
    print(".. check 8", flush=True)
    dig8 = net.decisions_digest("board")
    d8 = net.decisions("board")
    w8row = next((l for l in d8.splitlines() if l.startswith("- WAITER_FN waits until NEED_FN")), "")
    check("the ask-the-user board shows the fleet's own hand-offs (claim-side, nothing to apply): who "
          "filed the wait, the claims that churned since, and the road out",
          dig8.get("waits") and dig8["waits"][0]["fn"] == "WAITER_FN"
          and dig8["waits"][0]["need"] == "NEED_FN"
          and "The fleet waits for its own unlocks (claim-side, nothing for the user to apply):" in d8
          and w8row.startswith("- WAITER_FN waits until NEED_FN matches (w0 said so")
          and w8row.endswith("): claim the unlock, and its match moves this one off the queue's tail")
          and "claims" not in "" and isinstance(dig8["waits"][0]["claims"], int),
          f"digest first wait {dig8.get('waits', [])[:1]} row={w8row!r}")

    # -- 9. project_info counts the hand-offs; a project without them stays silent --
    print(".. check 9", flush=True)
    info9 = tools.project_info(net, "board")
    loan9 = tools.project_info(net, "loan")
    check("project_info counts how many functions wait on a match and points at the graph; a clean "
          "project hears none of it (waits_count is the same read)",
          " 1 function(s) also wait on a match (each was released saying it needs another one first): " in info9
          and "also wait on a match" not in loan9
          and net.waits_count("board") == 1
          and net.waits_count("loan") == 0,
          f"count line: {'also wait on a match' in info9} waits_count={net.waits_count('board')}")

    # -- 10. mutual pairs don't count: they match together --
    print(".. check 10", flush=True)
    wa = fresh_worker()                  # the planter of the second graph
    net.wait_for(wa, fn("MUT_A"), fn("MUT_B"))
    net.wait_for(wa, fn("MUT_B"), fn("MUT_A"))
    brief10 = net.claim(fresh_worker(), "board", "MUT_A")
    dig10 = net.decisions_digest("board")
    check("a mutual pair still reads as work-on-them-together (the old branch), and neither row "
          "counts as waiting anywhere — the queue mustn't hold them both back for good",
          "### Needs MUT_B, which needs this one: they depend on each other (a caller and its " in brief10
          and "so work on them together" in brief10
          and net.waits_count("board") == 1
          and len(dig10["waits"]) == 1,
          f"mut brief has together line: {'they depend on each other' in brief10} "
          f"counts: waits_count={net.waits_count('board')} rows={len(dig10['waits'])}")

    # -- 11. the guide teaches the loop --
    print(".. check 11", flush=True)
    fleet = tools.guide_text("fleet")
    flat = " ".join(fleet.split())
    check("guide(fleet) carries the unlock section between the feed section and the call-drop section, "
          "and its law reads plainly: claim the unlock, not the waiter",
          "## The unlock fronts the fleet" in fleet
          and fleet.index("## Backlog work lands in the feed") < fleet.index("## The unlock fronts the fleet")
          < fleet.index("## When a call drops on the way in")
          and "Claim the unlock, not the waiter." in flat
          and "`decisions` lays out the whole graph" in flat
          and "`my_claims` tags which side of a wait each held claim is on" in flat
          and tools.guide_text("fleet", "mips") == fleet,
          f"section at {fleet.find('## The unlock fronts the fleet')}")

    # -- 12. the wiring is complete, and the roster is untouched --
    print(".. check 12", flush=True)
    root = Path(decompnet.__file__).parent
    net_src = Path(netmod.__file__).read_text(encoding="utf-8")
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    tools_src = (root / "app" / "tools.py").read_text(encoding="utf-8")
    check("every surface has its call site (the closer's waiting skip, the stake line, the count, the "
          "digest key, the elevated block) and the roster stands at what it was",
          "def waits_count" in net_src
          and "def _waits_tag" in net_src
          and '"waits": waits' in net_src
          and "The fleet waits for its own unlocks (claim-side, nothing for the user to apply):" in net_src
          and "lines += self.dependency_brief(fn)" in net_src
          and "What this release leaves waiting" in jsrc
          and "fid in waiting" in jsrc
          and "from ...network import MACHINE_AGENTS, WAITING, Agent, Network, NetworkError, _ago, stall_line" in jsrc
          and "net.waits_count(slug)" in tools_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    print(f"\nJ12: {PASS} passed, {FAIL} failed", flush=True)
    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
