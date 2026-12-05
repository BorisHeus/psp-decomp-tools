#!/usr/bin/env python3
"""J8 (the checks answer back, decomp-vibe-checkanswers.patch) tests, cut from the fleet's own
sessions: the workers were already running the range-check loop — probes that matched banked
confirming evidence into open checks, matches inside a check's span fed its weigh, give-ups
moved a check to its next neighbour — but the answers came back SILENT about all of it, so the
worker that had just paid the loop couldn't see it pay (and the one that gave up never learned
the claim-free probe settles the check it abandoned). The patch makes every answer say so:
try_compiler (and its spelling grid, and search_flags) names the check the probe banked with
what banked and what happens next; a match inside a check's span (or on its starred task) says
on the match answer that it feeds the weigh; a release of a check's task answers that a give-up
settles nothing and teaches the probe that needs no claim. These tests drive the REAL paths on
a real engine — a real judge stub (the engine's own hook), real try_compiler probes through the
grid, real claims and releases (a fresh worker each, the fleet's one-claim-per-worker law) —
and pin the three sides of the rule: what banks, what stays silent, and what the guide teaches
the fleet. Flags in fixtures follow the engine's token split ('-sdatathreshold 0' is two
tokens), and the know-why cases are pinned too: a probe that also matches today's compiler
banks nothing (a compiler the game already speaks is no evidence), and a function too short to
prove anything banks nothing either (MIN_INSNS: several compilers build it the same).

Run: python3 tests/test_j8_checkanswers.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j8_checkanswers.py   # explicit source tree"""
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
    print("J8 (probes, span matches and give-ups answer about the checks they fed)")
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

    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    workers = 0

    def fresh_worker():        # the fleet's law: one claim per worker, so a fresh one each time
        nonlocal workers
        workers += 1
        return net.authenticate(net.register_agent(f"w{workers}", "Boris"))

    CFG = json.dumps({"platform": "psp", "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    B192 = "mwccpsp-3.0.1-b192"
    B219 = "mwccpsp-3.0.1-b219"

    def check_row(**over):      # a settings range check, the shape rangecheck.py writes
        c = {"id": 1, "suggestion": None, "toolchain": "mwccpsp-3.0.1-b192", "flags": [], "origin": None,
             "spans": [], "tasks": [], "status": "waiting", "evidence": {}, "given_up": [], "range": None, "t": 2.0,
             "said": ""}
        c.update(over)
        return c

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                    "VALUES(?,1,'',NULL,'',0)", (pid,))
        # every fn here clears MIN_INSNS (12: a shorter one proves nothing) except SHORTY, on purpose
        for name, vram, n in (("PROBE_FN", 0x0880A000, 80), ("SHORTY", 0x0880A200, 5),
                              ("SPAN_FN", 0x0880B000, 60), ("TASK_FN", 0x0880E000, 70),
                              ("MATCHES_TODAY", 0x0880C000, 60), ("FLAGFN", 0x0880F000, 70),
                              ("QUIET_FN", 0x08890000, 40)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                        "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))

    PROBE, TASK, TODAY, FLAGFN = 0x0880A000, 0x0880E000, 0x0880C000, 0x0880F000

    def put(checks):
        net._update_cfg("board", lambda cfg: cfg.__setitem__("range_checks", checks))

    # five lead shapes: a span+task check, a span-only check (no task), a task-only check (span away),
    # one over a function today's compiler already matches, and one on today's toolchain
    put([check_row(id=5, toolchain=B192, flags=["-O0", "-sdatathreshold", "0"],
                   spans=[[0x0880A100 - 0x100, 0x0880A100]], tasks=[PROBE]),                                  # covers PROBE_FN
         check_row(id=6, toolchain=B192, flags=["-O0"], spans=[[0x0880AF00, 0x0880B100]], tasks=[]),        # covers SPAN_FN only
         check_row(id=7, toolchain=B192, flags=["-O1"], spans=[[0x0888F000, 0x0888F100]], tasks=[TASK]),    # TASK_FN starred, span away
         check_row(id=9, toolchain=B192, flags=["-O2"], spans=[[0x0880BF00, 0x0880C100]], tasks=[TODAY]),                                         # over MATCHES_TODAY
         check_row(id=10, toolchain=B219, flags=["-O4"], spans=[[0x0880EF00, 0x0880F100]], tasks=[FLAGFN])])  # today's toolchain, over FLAGFN

    def stored():
        return {c["id"]: c for c in json.loads(net._project("board")["config"])["range_checks"]}

    class D:
        def __init__(self, score, percent):
            self.score, self.percent = score, percent
        def render(self, context=0, max_rows=0):
            return "ROWS"

    def judge(proj, fn, tc, flags, source):
        # the game's truth, per compile: a few functions match the checked setup; the -O4 variant of
        # today's flags matches; MATCHES_TODAY matches under today's judge too (the probe is no evidence)
        if fn["name"] == "MATCHES_TODAY" or tc == B192 or list(flags) == ["-O4"]:
            return True, D(0, 100.0), ""
        return False, D(500, 50.0), ""

    net._judge_with = judge

    # -- 1. a matching probe with the check's compiler banks its evidence, and the answer says so --
    print(".. check 1", flush=True)
    out1 = net.try_compiler(fresh_worker(), "board", "PROBE_FN", B192, flags="-O0 -sdatathreshold 0",
                            source="int opt;")
    s1 = stored()[5]
    check("try_compiler with the check's compiler matches and its answer names check #5 with what banked "
          "(and the stored check carries the confirming evidence and turns checking)",
          out1.startswith("CodeWarrior PSP 3.0.1 b192 -O0 -sdatathreshold 0: MATCHES the game byte for byte.")
          and "🎯 range check #5 (CodeWarrior PSP 3.0.1 b192 -O0 -sdatathreshold 0 over 0x880A000-0x880A100) "
              # J10: the probe answer carries its settle-distance — this match is the first banked verdict
              # J11: and how long the check has weighed rides it too, before the count
              "banks this match as confirming evidence: the weigh runs on it after the probe, and it has "
              "weighed since " in out1
          and ", with 1 verdict(s) banked so far. decisions() shows "
              "where it stands; when the check confirms, the range applies itself." in out1
          and s1["status"] == "checking" and s1["evidence"] == {str(PROBE): "confirmed"}
          and s1["said"] == "PROBE_FN matches with it",
          f"out={out1!r} check={s1!r}")

    # -- 2. know-why, said too: too short to prove anything, and today's compiler agreeing, bank nothing --
    print(".. check 2", flush=True)
    out2 = net.try_compiler(fresh_worker(), "board", "SHORTY", B192, flags="-O0 -sdatathreshold 0",
                            source="int tiny;")
    out2b = net.try_compiler(fresh_worker(), "board", "MATCHES_TODAY", B192, flags="-O2",
                             source="int todays;")
    s9 = stored()[9]
    check("a function too short to prove anything banks nothing (no tail), and a probe that ALSO matches "
          "today's judge banks nothing (the evidence would be no evidence): both answers stay clean and "
          "check #9 stays waiting with an empty evidence",
          "🎯" not in out2 and out2.endswith("source=<this C>)")
          and "🎯" not in out2b and out2b.endswith("source=<this C>)")
          and s9["status"] == "waiting" and s9["evidence"] == {},
          f"short={out2!r} today={out2b!r} check9={{'status': {s9['status']}, 'evidence': {s9['evidence']}}}")

    # -- 3. the spelling grid's matched row says so too --
    print(".. check 3", flush=True)
    out3 = net.try_compiler(fresh_worker(), "board", "PROBE_FN", B192, flags="-O0 -sdatathreshold 0",
                            grid="### one\nint opt;\n### two\nint opt2;")
    row = next((l for l in out3.splitlines() if l.startswith("1. one:")), "")
    check("a probe grid's matched row carries the same check line (the answer names the check it banked)",
          "MATCHES the game byte for byte" in row
          and "🎯 range check #5 (CodeWarrior PSP 3.0.1 b192 -O0 -sdatathreshold 0 over 0x880A000-0x880A100) "
              "banks this match as confirming evidence" in row,
          f"row={row!r}")

    # -- 4. search_flags banks the check carrying today's toolchain when its variant matches --
    print(".. check 4", flush=True)
    out4 = net.search_flags(fresh_worker(), "board", "FLAGFN", source="int fl;")
    s10 = stored()[10]
    check("search_flags with a matching flag variant names check #10 (today's toolchain, the variant it banked)",
          "It MATCHES with -O4." in out4
          and "🎯 range check #10 (CodeWarrior PSP 3.0.1 b219 -O4 over 0x880EF00-0x880F100) banks this match "
              "as confirming evidence" in out4
          and s10["status"] == "checking" and s10["evidence"] == {str(FLAGFN): "confirmed"},
          f"out={out4!r} check={s10!r}")

    # -- 5. a match inside a check's span says so on the match answer --
    print(".. check 5", flush=True)
    net._judged_attempt = lambda a, f, s, p: {"text": "MATCH-BASE", "score": 0, "matched": True}
    res5 = net.attempt(fresh_worker(), "SPAN_FN", "int x;", "board")
    check("a match inside a check's span feeds its weigh and the match answer says so (span-only check, no task)",
          res5["text"].startswith("MATCH-BASE\n🎯 this match feeds range check #6 (CodeWarrior PSP 3.0.1 b192 -O0 "
                                  "over 0x880AF00-0x880B100): the weigh runs on it now, and it has weighed since ")  # J11
          and res5["text"].endswith(". When the check confirms, the range applies itself and this span builds "
                                    "under CodeWarrior PSP 3.0.1 b192 -O0."),
          f"text={res5['text']!r}")

    # -- 6. a match on a check's starred task says so too (the task, not the span, is what feeds it) --
    print(".. check 6", flush=True)
    res6 = net.attempt(fresh_worker(), "TASK_FN", "int y;", "board")
    check("a match on a check's starred task feeds its weigh and the match answer names the check "
          "(task-only tie, its span sits elsewhere)",
          res6["text"].startswith("MATCH-BASE\n🎯 this match feeds range check #7 (CodeWarrior PSP 3.0.1 b192 -O1 "
                                  "over 0x888F000-0x888F100): the weigh runs on it now, and it has weighed since ")  # J11
          and res6["text"].endswith(". When the check confirms, the range applies itself and this span builds "
                                    "under CodeWarrior PSP 3.0.1 b192 -O1."),
          f"text={res6['text']!r}")

    # -- 7. no check, no line: both answers stay byte-identical to the pre-patch shape --
    print(".. check 7", flush=True)
    res7 = net.attempt(fresh_worker(), "QUIET_FN", "int q;", "board")
    del net._judged_attempt
    out7 = net.try_compiler(fresh_worker(), "board", "QUIET_FN", B192, flags="-O3",
                            source="int quiet;")
    check("a function no open check names by span or task gets a clean match answer (unchanged), and its "
          "matching probe answer carries no check line",
          res7["text"] == "MATCH-BASE"
          and "🎯" not in out7
          and out7 == f"CodeWarrior PSP 3.0.1 b192 -O3: MATCHES the game byte for byte. " \
                     f"Suggest it: suggest(compiler=\"{B192}\", flags=\"-O3\", " \
                     f"function=\"QUIET_FN\", ranges=<the address range it built>, source=<this C>)",
          f"match={res7['text']!r} probe={out7!r}")

    # -- 8. releasing a check's task answers: inconclusive, the next neighbour, the claim-free probe --
    print(".. check 8", flush=True)
    w8 = fresh_worker()
    net.claim(w8, "board", "TASK_FN", "easiest")
    fnw = net._function("TASK_FN", "board")
    net._record(fnw, w8, 800, "int y2;", 1)      # one compile on the claim: the release can go through
    net.release_function(w8, "TASK_FN", "tried, no closer", "board")   # pushed back once (the law)
    said = net.release_function(w8, "TASK_FN", "tried, no closer, asking again", "board")
    s8 = stored()[7]
    check("a give-up on a check's task is answered: inconclusive, never a refutation; the check's next "
          "neighbour goes first in line; and the claim-free probe that would settle it is taught by name",
          "Released TASK_FN." in said
          and "range check #7 (CodeWarrior PSP 3.0.1 b192 -O1 over 0x888F000-0x888F100) waited on TASK_FN: "
              "inconclusive — a give-up never settles a check, and its next neighbour goes first in line "
              "now, and it has weighed since " in said  # J11: the age rides the give-up tail too
          and ". The probe is claim-free and still settles it for whichever of you tries: "
              'try_compiler("TASK_FN", "mwccpsp-3.0.1-b192", "-O1") reads the banked C.' in said
          and s8["status"] == "checking" and str(TASK) in s8["given_up"]
          and s8["said"] == "TASK_FN: the agent gave up (inconclusive); the next neighbour",
          f"said={said!r} check={s8!r}")

    # -- 9. the worker contract teaches the loop --
    print(".. check 9", flush=True)
    fleet = tools.guide_text("fleet")
    flat = " ".join(fleet.split())
    check("guide(fleet) teaches the checks-answer-back loop, still platform-neutral, earlier sections intact",
          "The checks answer back, so the loop pays where you can see it: a try_compiler probe that "
          "matches feeds the open check carrying that compiler - the probe's answer names the check it "
          "banked" in flat
          and "Releasing a check's task settles nothing (a give-up is inconclusive, never a refutation)" in flat
          and "## Open suggestions and range checks come first" in fleet
          and "<!-- only" not in fleet and tools.guide_text("fleet", "mips") == fleet,
          fleet[-500:])

    # -- 10. wiring and roster: every feed has its tail call, nothing else changed --
    print(".. check 10", flush=True)
    root = Path(decompnet.__file__).parent
    rsrc = (root / "app" / "rangecheck.py").read_text(encoding="utf-8")
    csrc = (root / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    check("wiring: tried/gave_up return what they fed, the tails hang off every feed site "
          "(3 bank sites + 3 probe tails in compilers, match and release tails in judging); roster untouched",
          "Returns the checks this probe just banked" in rsrc
          and "def probe_tail(self, banked" in rsrc and "def feeds(self, proj, fn)" in rsrc
          and "def match_tail(self, proj, fn)" in rsrc
          and "def gave_up_tail(self, checks" in rsrc and "def gave_up(self, proj, fn)" in rsrc
          and csrc.count("self.rangechecks.tried(") == 3
          and "fed_by_label[label] = self.rangechecks.tried(proj, fn, tc, flag_list, cand, True)" in csrc
          and "self.rangechecks.tried(proj, fn, tc, flag_list, source, True)" in csrc
          and "self.rangechecks.tried(proj, fn, tc, best, source, True)" in csrc
          and csrc.count("self.rangechecks.probe_tail(") == 3
          and 'res["text"] += self.rangechecks.match_tail(proj, matched_fn)' in jsrc
          and 'fed = self.rangechecks.gave_up(' in jsrc
          and 'self.rangechecks.gave_up_tail(fed, fn["name"])' in jsrc
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
