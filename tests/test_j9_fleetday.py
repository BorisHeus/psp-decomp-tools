#!/usr/bin/env python3
"""J9 (the fleet day counts itself, decomp-vibe-fleetday.patch) tests, cut from the fleet's own
200-task kickoff: the workers were already running whole days — suggestions filed, checks
weighed, matches credited, leases renewed — but every answer they got back stayed silent about
HOW the day was going, so a worker never knew its own score without pausing to read the whole
meter (and a fleet leaning on 8 connectors at once reads it a hundred times an hour). The patch
makes the day countable at every joint: project_info opens with the board's own count (N open
suggestions, M range checks in flight, their functions fronting the claim queue), a claim
answer closes with the agent's own line (matches credited, releases, walls — counted exactly
the way fleet_stats counts), the match answer carries the seat's running match number,
decisions() says how long a suggestion has been filed and how long a check has been in flight
with its banked verdicts counted, suggest() names the suggestion's board id, my_claims shows
each lease's countdown, the release closer names the queue's next fronted lead when one fronts
it, and the heavy lanes stand where the fleet ran them all along (heavy_lanes 32, the proven
count, now stock instead of a settings override). One more thing the fleet taught us the hard
way: the bridge's connection pool pinged its banked connections but caught only OSError, so a
banked upstream the app had cleanly hung up on (a bare FIN — BadStatusLine, not an OSError)
crashed the bridge thread answering a worker's tool call mid-flight; H5's law said a failed
ping must close the bank and take the next lap, and now every hang-up does exactly that (the
same honesty covers an upstream that dies mid-send: today's 503, never a dropped thread).
These tests drive the REAL engine — fresh workers each (the one-claim-per-worker law), real
claims and releases through the push-back law, a real suggest(), a real decisions() read, and
the real verdict path of compile_and_diff with its collaborators stubbed E2-style (j1's recipe,
a real _record: the match numbers come from the same rows fleet_stats counts).

Run: python3 tests/test_j9_fleetday.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j9_fleetday.py   # explicit source tree"""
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
    print("J9 (the fleet day counts itself, and the bridge survives a clean hang-up)")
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

    def fresh_worker():        # the fleet's law: one claim per worker, so a fresh one each time
        nonlocal workers
        workers += 1
        return net.authenticate(net.register_agent(f"w{workers}", "Boris"))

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
        for name, vram, n in (("FRONT_FN", 0x08808000, 60), ("WORK_FN", 0x08809000, 50),
                              ("OTHER_FN", 0x0880A000, 55), ("QUIET_FN", 0x0880B000, 45),
                              ("MATCH_A", 0x0880C000, 60), ("MATCH_B", 0x0880D000, 60)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))
        lpid = db.execute("SELECT id FROM projects WHERE slug='loan'").fetchone()["id"]
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                   "VALUES(?,?,'open',?,40,112,'',0)", (lpid, "LOAN_FN", 0x08810000))

    # -- 1. suggest() names its suggestion's board id in every Suggested answer --
    print(".. check 1", flush=True)
    a1 = net.suggest(fresh_worker(), "board", "the stack is 0x40 everywhere here", function="FRONT_FN")
    a2 = net.suggest(fresh_worker(), "board", "a project-wide lead")
    stored1 = json.loads(net._project("board")["config"])["suggestions"]
    check("suggest() closes with the board id: the filed one rides the queue head and says its number, "
          "a plain one says its own (both pointing at decisions())",
          a1.endswith("Its function rides the head of the claim queue. "
                      "Suggestion #1 is on the board; decisions() shows where it stands.")
          and a2.endswith("Suggested: the user sees it on the project page and can apply it. "
                          "Suggestion #2 is on the board; decisions() shows where it stands. "
                          "A note the whole fleet should read rides add_note or facts() instead; "
                          "the user reads this board.")
          and len(stored1) == 2 and stored1[0]["function"] == "FRONT_FN",
          f"a1={a1!r} a2={a2!r} stored={[s.get('id') for s in stored1]}")

    # -- 2. project_info opens with the board's own count; an empty board says nothing --
    print(".. check 2", flush=True)
    info = tools.project_info(net, "board")
    loan_info = tools.project_info(net, "loan")
    check("project_info counts the board out loud (open suggestions and in-flight checks, their "
          "functions fronting the claim queue) and stays silent when nothing waits on the user",
          "The ask-the-user board holds 2 open suggestion(s) and 0 range check(s) in flight right now: "
          "decisions() lays each one out, and their functions front the claim queue until each one settles." in info
          and "The ask-the-user board holds" not in loan_info,
          f"info-tail={info[-260:]!r} loan has board line: {'The ask-the-user board holds' in loan_info}")

    # -- 3. decisions() says how long everything has waited, and what a check banked --
    print(".. check 3", flush=True)
    net._update_cfg("board", lambda cfg: cfg.__setitem__("range_checks", [
        {"id": 47, "suggestion": None, "toolchain": "mwccpsp-3.0.1-b192", "flags": ["-O0"], "origin": None,
         "spans": [[0x08807F00, 0x08808000]], "tasks": [], "status": "checking",
         "evidence": {str(0x0880A000): "confirmed"}, "given_up": [], "range": None, "t": time.time() - 3}]))
    d3b = net.decisions("board")
    row = next((l for l in d3b.splitlines() if l.startswith("- range check #47:")), "")
    check("each suggestion says how long ago it was filed and each check how long it has been in flight "
          "with its banked verdicts counted (the pre-patch meta shape keeps its old line when there is "
          "nothing new to say)",
          any(l.startswith("- suggestion #1:") and "1 agent(s) agree (w1); filed " in l and "ago" in l
              for l in d3b.splitlines())
          and "since 3s ago" in row and "1 verdict(s) banked so far" in row,
          f"row={row!r} suggestion lines={[l for l in d3b.splitlines() if l.startswith('- suggestion')][:2]}")

    # -- 4. the release closer names the queue's next fronted lead when one fronts it --
    print(".. check 4", flush=True)
    w4 = fresh_worker()
    net.claim(w4, "board", "WORK_FN", "easiest")
    fnw = net._function("WORK_FN", "board")
    net._record(fnw, w4, 800, "int w1;", 1)      # one compile on the claim: the release can go through
    net.release_function(w4, "WORK_FN", "tried, no closer", "board")       # pushed back once (the law)
    said4 = net.release_function(w4, "WORK_FN", "tried, no closer, asking again", "board")
    check("a release that goes through names the queue's next fronted lead (the board filed it, "
          "decisions() rides the name) instead of pointing at a queue that hides it",
          "Released WORK_FN." in said4
          # J10: the closer names the board's OLDEST lead now, not just any filed one
          and "the queue fronts FRONT_FN — the board's oldest lead (its suggestion or range check rides "
              "decisions()) — and the functions left are the hard ones" in said4,
          f"said={said4[-360:]!r}")

    # -- 5. an empty board is answered honestly: the closer keeps today's plain line --
    print(".. check 5", flush=True)
    def dismisall(cfg):
        for s in cfg.get("suggestions") or []:
            s["status"] = "dismissed"
        cfg["range_checks"] = []
    net._update_cfg("board", dismisall)
    w5 = fresh_worker()
    net.claim(w5, "board", "OTHER_FN", "easiest")
    fn5 = net._function("OTHER_FN", "board")
    net._record(fn5, w5, 800, "int w5;", 1)
    net.release_function(w5, "OTHER_FN", "no lead anywhere", "board")
    said5 = net.release_function(w5, "OTHER_FN", "no lead anywhere, asking again", "board")
    check("with the board empty the closer says only today's line (no invented lead, no phantom id)",
          "Released OTHER_FN." in said5
          and "the functions left are the hard ones, and that's no reason to stop early." in said5
          and "the queue fronts" not in said5,
          f"said={said5[-260:]!r}")

    # -- 6. a claim answer closes with the worker's own line, counted like fleet_stats --
    print(".. check 6", flush=True)
    w6 = fresh_worker()
    first6 = net.claim(w6, "board", "QUIET_FN", "easiest")
    fnq = net._function("QUIET_FN", "board")
    net._record(fnq, w6, 900, "int w6;", 1)
    net.release_function(w6, "QUIET_FN", "moving on", "board")
    net.release_function(w6, "QUIET_FN", "moving on, asking again", "board")
    again6 = net.claim(w6, "board", "OTHER_FN", "easiest")
    check("a first claim carries no scorecard (a newcomer's brief is the whole answer); once the "
          "worker has rows, every claim closes with its own line — matches, releases, walls — "
          "in fleet_stats' own wording",
          "Your line here so far" not in first6
          and again6.endswith("Your line here so far: 0 match(es) credited, 1 release(s), 0 wall(s) "
                              "(fleet_stats counts the whole fleet the same way)."),
          f"first has line: {'Your line here so far' in first6} again-tail={again6[-140:]!r}")

    # -- 7. my_claims shows each held claim's lease to the second, and what renews it --
    print(".. check 7", flush=True)
    mine7 = net.my_claims(w6, "board")
    check("each held claim reads its lease countdown (minutes and seconds) and says what renews it",
          any(l.startswith("- OTHER_FN (55 insns, open): lease ")
              and "s left, every scored compile renews it (claimed" in l for l in mine7.splitlines()),
          f"mine={mine7!r}")

    # -- 8. the match answer carries the seat's running match number --
    print(".. check 8", flush=True)
    class _Obj:
        ok = True
        obj = b""
        log = ""
    from decompnet import scoring  # noqa: E402  (j1's recipe: the verdict path, collaborators pinned)
    net._compile = lambda proj, header, source, fn: _Obj()
    net._target_obj = lambda fn, proj: object()
    net.repeat_of = lambda key, agent, fn: None
    net.ledger_repeat_of = lambda agent, fn, ctx, source: None
    net.keep_diff = lambda agent_id, function_id, rows: None
    net.same_score_note = lambda function_id, agent_id, score, source, st=None: ""
    net.stall_note = lambda function_id, agent_id, st=None: ""
    net.remember_compile = lambda key, agent, fn, text, score: None
    net._evaluate = lambda fn, proj, obj: (object(), True, [])   # _record stays REAL: the seat's row lands
    scoring.diff = lambda target, candidate: scoring.DiffResult(0, 100, [], False)  # noqa: F841 (rows empty)
    w8 = fresh_worker()
    m1 = net.attempt(w8, "MATCH_A", "int a;", "board")
    a8 = net.attempt(w8, "MATCH_B", "int b;", "board")
    check("a match names its number on the worker's line (the first credit and the second, counted "
          "from the very rows fleet_stats reads)",
          "✅ MATCH! MATCH_A is byte-identical to the target" in m1["text"]
          and "match #1 on your line in this project" in m1["text"]
          and "match #2 on your line in this project" in a8["text"],
          f"m1={m1['text'][:200]!r} m2={a8['text'][:200]!r}")

    # -- 9. the worker contract teaches the countable day --
    print(".. check 9", flush=True)
    fleet = tools.guide_text("fleet")
    flat = " ".join(fleet.split())
    check("guide(fleet) keeps the loop countable: what a finished task is, where the day's numbers "
          "read back, and the end-of-day report with the count in hand (earlier sections intact)",
          "Keep the loop countable, because your day is" in flat
          and "a settled range check, a proven or honestly-refuted suggestion, or a byte-exact matched "
              "function - nothing else counts" in flat
          and "report how many tasks you truly finished" in flat
          and "## Open suggestions and range checks come first" in fleet
          and "The checks answer back" in fleet
          and tools.guide_text("fleet", "mips") == fleet,
          fleet[-400:])

    # -- 10. wiring and roster: every feed has its call site, the lanes stand at 32, the pool survives --
    print(".. check 10", flush=True)
    root = Path(decompnet.__file__).parent
    cli_src = (root / "app" / "cli.py").read_text(encoding="utf-8")
    tools_src = (root / "app" / "tools.py").read_text(encoding="utf-8")
    net_src = Path(netmod.__file__).read_text(encoding="utf-8")
    csrc = (root / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    vsrc = (root / "app" / "vibe.py").read_text(encoding="utf-8")
    check("wiring: heavy_lanes 32 at both sizing sites, the board line in project_info, the scorecard "
          "under the claim brief with the match number on the match answer, the digest ages and evidence, "
          "the suggest board id, the lease countdown, the fronted lead in the closer, and the pool ping "
          "catching the clean FIN; roster untouched",
          'heavy_lanes = lanes(boot_settings, "heavy_lanes", 32)' in cli_src
          and 'heavy_limiter = anyio.CapacityLimiter(lanes(settings, "heavy_lanes", 32))' in tools_src
          and "The ask-the-user board holds" in tools_src
          and "def _self_scorecard(self, project_id: int, agent: Agent) -> str:" in net_src
          and 'self._self_scorecard(fn["project_id"], agent)' in net_src
          and "match #{mine} on your line in this project" in net_src
          and "verdict(s) banked so far" in net_src and 'meta.append(f"filed {_ago(s[\'t\'])}")' in net_src
          and "s left, every scored compile renews it " in net_src
          and "Suggestion #{s['id']} is on the board; decisions() shows where it stands." in csrc
          and "That was suggestion #{s['id']}, closed the moment it agreed." in csrc
          and "def _fronted_lead(self, fn)" in jsrc and "the queue fronts {lead['name']}" in jsrc
          and vsrc.count("except (OSError, httpclient.HTTPException):") == 3  # J18's carriage adds the third
          and "an HTTPException, not an OSError: the pool never crashes a pass over a FIN (H5+)" in vsrc
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
