#!/usr/bin/env python3
"""J7 (suggestions and range checks first, decomp-vibe-suggestfirst.patch) tests, cut from the TF2
board itself: the project's Overview page sat on rows #162-#182 of OPEN SUGGESTIONS — "(setup):
<text> 1 agent(s) agree (opencode-vibe-XX)" — filed week after week by the fleet's own suggest()
calls, while the claim queue underneath handed the same workers the strategy's plain order and
they walked straight past the functions their own leads pointed at; range checks fought the same
drift (RANGE CHECK #1000 sat "checking" over 0x0CFFF41C while workers claimed anything but its
span). The patch puts the board IN the queue: an automatic claim takes first the functions named
by open suggestions (the function suggest() stored with it, the names its text carries, the
functions inside its ranges) and the functions an in-flight range check still weighs (its spans,
its origin, its starred neighbour tasks) — BETWEEN the release rules and READY/WANTED: nothing a
worker gave up on comes straight back to it, but the board outranks strategy and escalation.
Workers read it off the claim: a 🎯 line names the suggestion (its text is the lead to work
first) or the check (what its evidence is, and what a starred task asks), suggest() answers that
the function now rides the head of the queue, and the worker contract (guide fleet) teaches the
whole move. Suggestions and checks are settings the app itself writes; these tests write the same
shapes and drive the REAL paths: a real engine, real queue claims (a fresh worker each, the
fleet's one-claim-per-worker law), real briefs, real suggest(). Every queue check is sharp: the
fronted function is BIGGER than the strategy's own pick, so the queue hands it out only if the
patch's term is doing the choosing.

Run: python3 tests/test_j7_suggestfirst.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j7_suggestfirst.py   # explicit source tree"""
import json
import sys
import tempfile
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
            if fullname == "elftools" or fullname.startswith("elftools."):
                return importlib.machinery.ModuleSpec(fullname, _ElfStubLoader())
            return None

    sys.meta_path.append(_ElfStubFinder())
    _stubs._ensure("yaml")  # ForkEngine (the engine core builds it) reads forks/dtksplits, which reads yaml
    sys.modules["yaml"].__path__ = []
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def main() -> int:
    print("J7 (open suggestions and range checks ride the head of the claim queue)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.engine", "decompnet.app.tools", "decompnet.app.patchset"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    sys.path.insert(0, str(src))
    stub_third_party()

    import decompnet  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
        return ok

    CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    workers = 0

    def fresh_worker():        # the fleet's law: one claim per worker, so a fresh one each time
        nonlocal workers
        workers += 1
        return net.authenticate(net.register_agent(f"w{workers}", "Boris"))

    def next_claim():          # the queue's own move: no name — the patch's exact surface
        return net.claim_row(fresh_worker(), "board", None, "easiest")["name"]

    def board_suggestion(**over):     # a settings suggestion, the shape suggest()/_save write
        s = {"id": 1, "text": "(setup): a setup lead", "toolchain": None, "flags": [], "ranges": [],
             "agents": [], "check": None, "status": "open", "t": 1.0}
        s.update(over)
        return s

    def board_check(**over):           # a settings range check, the shape rangecheck.py writes
        c = {"id": 1, "suggestion": None, "toolchain": "mwccpsp-3.0.1-b192", "flags": ["-O0"], "origin": None,
             "spans": [], "tasks": [], "status": "checking", "evidence": {}, "given_up": [], "range": None, "t": 2.0}
        c.update(over)
        return c

    def put(sugg=None, checks=None):
        def change(cfg):
            if sugg is not None:
                cfg["suggestions"] = sugg
            if checks is not None:
                cfg["range_checks"] = checks
        net._update_cfg("board", change)

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                    "VALUES(?,1,'',NULL,'',0)", (pid,))
        # easiest's order is instruction count, so every fronted function below carries MORE instructions than
        # the queue's own pick sitting next to it — the front wins only if the patch's term is doing the choosing
        for name, vram, n in (("WAITY", 0x08800400, 5), ("EASY", 0x08800000, 10), ("NEEDY", 0x08800800, 40),
                              ("SPANNED", 0x08803000, 12), ("SPAN_A", 0x08805000, 13), ("RANGED1", 0x08806000, 14),
                              ("SUG", 0x0880F000, 20), ("TASK_FN", 0x0880F100, 25), ("STARED2", 0x08807000, 17),
                              ("LONER", 0x08890000, 15), ("QUIET", 0x08891000, 18)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                        "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))
        # WAITY waits for NEEDY: fronting it must not jump the queue's waiting rule
        w = db.execute("SELECT id FROM functions WHERE name='WAITY'").fetchone()["id"]
        n = db.execute("SELECT id FROM functions WHERE name='NEEDY'").fetchone()["id"]
        db.execute("INSERT INTO waits(function_id,needs_id) VALUES(?,?)", (w, n))

    # -- 1. an empty board changes nothing: the queue follows its own rules --
    print(".. check 1", flush=True)
    check("an empty board queues by its own rules: WAITY waits for NEEDY, so the queue hands out NEEDY",
          next_claim() == "NEEDY", "the baseline queue must not move (WAITY is WAITING, NEEDY is its WANTED need)")

    # -- 2. a suggestion names its function in text: the queue hands it out first --
    print(".. check 2", flush=True)
    put(sugg=[board_suggestion(id=7, text="SUG and its neighbours were built with another setup")])
    sug_claim = next_claim()
    out = net.get_function("SUG", "board", fresh_worker())
    check("an open suggestion's text names SUG, and the queue hands it out over EASY-sized work",
          sug_claim == "SUG"
          # J10 files the lead's age next to its number, so the pin cuts before the "filed" clause
          and "🎯 open suggestion #7 (setup), filed " in out
          and " names this function, and the claim queue hands its functions out first" in out
          and "work its lead before spelling-hunting: SUG and its neighbours were built with another setup "
              "(decisions() shows the board)" in out,
          f"claim={sug_claim!r}")

    # -- 3. suggest() stores its function and says so; the stored function fronts the queue --
    print(".. check 3", flush=True)
    put()  # an empty board again
    ans = net.suggest(fresh_worker(), "board", "(setup): the stack is 0x40 everywhere here",
                      function="TASK_FN")
    stored = json.loads(net._project("board")["config"])["suggestions"]
    check("suggest(function=...) keeps the function with the suggestion and answers with the queue head",
          ans.endswith("Its function rides the head of the claim queue. Suggestion #8 is on the board; "
                       "decisions() shows where it stands.")
          and stored[-1].get("function") == "TASK_FN" and stored[-1]["status"] == "open"
          and next_claim() == "TASK_FN",      # 25 insns: only the board front beats LONER's 15
          f"ans={ans!r}")

    # -- 4. no function, no front; a dismissed suggestion fronts nothing --
    print(".. check 4", flush=True)
    plain = net.suggest(fresh_worker(), "board", "a project-wide lead with no function in it")
    put(sugg=[board_suggestion(id=8, text="a project-wide lead with no function in it"),
              board_suggestion(id=9, text="the dismissed lead", status="dismissed", function="LONER")])
    claim4 = next_claim()
    check("without a function the answer has no queue head, and a dismissed lead fronts nothing "
          "(EASY, the strategy's pick, is what the queue hands out)",
          "queue" not in plain and claim4 == "EASY",
          f"ans={plain!r} claim={claim4!r}")

    # -- 5. a suggestion's ranges front the functions inside them --
    print(".. check 5", flush=True)
    put(sugg=[board_suggestion(id=10, text="(setup): this range was built by another compiler",
                               toolchain="mwccpsp-3.0.1-b192", flags=["-O0"],
                               ranges=[[0x08805F00, 0x08806100]])])
    ranged = next_claim()                     # RANGED1 is 14 insns, SPAN_A next to it is 13: the range wins
    out5 = net.get_function("RANGED1", "board", fresh_worker())
    check("a suggestion's ranges front the functions inside them, and the brief carries the ranges",
          ranged == "RANGED1" and "0x8805F00-0x8806100" in out5 and "names this function" in out5,
          f"claim={ranged!r}")

    # -- 6. an in-flight range check fronts its span; a settled check fronts nothing --
    print(".. check 6", flush=True)
    put(checks=[board_check(id=1, status="checking", spans=[[0x0888FF00, 0x08890100]]),           # over LONER
                board_check(id=2, status="confirmed", spans=[[0x08804F00, 0x08805100]])])         # settled, over SPAN_A
    spanned = next_claim()                     # checking fronts LONER (15); settled must not front SPAN_A (13)
    out6 = net.get_function("LONER", "board", fresh_worker())
    check("a checking range check's span fronts LONER and its brief says what the evidence is; "
          "a settled check fronts nothing (SPAN_A, smaller, is left for the strategy)",
          spanned == "LONER"
          and "still weighing this range, and every compile_and_diff here is its evidence" in out6
          and "a match with mwccpsp-3.0.1-b192 -O0 confirms it" in out6,
          f"claim={spanned!r}")

    # -- 7. a check's starred task fronts its function (whichever worker asks next) --
    print(".. check 7", flush=True)
    put(checks=[board_check(id=3, status="waiting", spans=[], tasks=[0x08807000], origin=0x08807000)])
    starred = next_claim()                     # STARED2 is 17 insns, SPAN_A is 13: the star wins
    out7 = net.get_function("STARED2", "board", fresh_worker())
    check("a waiting check's starred task (and its origin) front the queue, and the brief says what it asks",
          starred == "STARED2"
          # J10 weighs-in clauses ride the star note now: the age cuts between "test" and "match"
          and "starred this function as its next test, weighing since " in out7
          and "match it as usual, then try_compiler with mwccpsp-3.0.1-b192 -O0" in out7,
          f"claim={starred!r}")

    # -- 8. the front never jumps the waiting rule: WAITY stays behind the match it needs --
    print(".. check 8", flush=True)
    put(sugg=[board_suggestion(id=11, text="WAITY is the one to do now (a lead)", function="WAITY")])
    got = next_claim()
    check("a fronted function that waits for an unmatched function still waits (WAITY is left behind; "
          "SPANNED, the strategy's pick, is handed out instead; had the front jumped the waiting rule, "
          "WAITY - five instructions - would have won)", got == "SPANNED", f"claim={got!r}")

    # -- 9. silence: a function no open lead names reads with no board line --
    print(".. check 9", flush=True)
    put()  # the board is clean again
    quiet = net.claim(fresh_worker(), "board", "QUIET", "easiest")
    check("a clean board gives QUIET no 🎯 line: leads ride the claims they name, not all of them",
          "🎯" not in quiet, quiet[:200])

    # -- 10. the worker contract teaches the move --
    print(".. check 10", flush=True)
    fleet = tools.guide_text("fleet")
    check("guide(fleet) carries the suggestions-and-checks-first section, still platform-neutral",
          "## Open suggestions and range checks come first" in fleet
          and "claim_function with no name takes a suggestion's function" in fleet
          and "every compile here is the check's evidence" in fleet
          and "<!-- only" not in fleet and tools.guide_text("fleet", "mips") == fleet,
          fleet[-400:])

    # -- 11. wiring and roster: the front term sits between the release rules and READY/WANTED --
    print(".. check 11", flush=True)
    nsrc = (Path(decompnet.__file__).parent / "network.py").read_text(encoding="utf-8")
    a = nsrc.index("ORDER BY f.id IN ({WAITING})")
    q = nsrc[a:nsrc.index("LIMIT 1", a)]
    csrc = (Path(decompnet.__file__).parent / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    check("wiring: the cached front feeds the front_rank temp table after the release rules and before READY, "
          "suggest stores its function; roster untouched (no new tools)",
          "def _front_ids" in nsrc and "front = self._front_cached(proj, db)" in nsrc
          # J36 rides the front line: the ranked ids now go through the cache (its J23 build and
          # fill are this suite's own doing, _front_ids still builds them, pinned above)
          # J23: J10 ranks the front by board age, now through the indexed front_rank temp table
          # (the ranked slot key, 0 = oldest, sorts ASC; the old array re-scan is gone)
          and "COALESCE((SELECT key FROM front_rank WHERE value = f.id)," in q
          and "1000000000) ASC" in q
          and q.index("front_rank") > q.index(":cooled")
          and q.index("front_rank") < q.index("{READY}")
          and 'same["function"] = function' in csrc
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
