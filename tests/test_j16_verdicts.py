#!/usr/bin/env python3
"""J16 (the verdicts move, decomp-vibe-verdicts.patch) tests, cut from the live board's own reads: Boris
asked why verdicts sat banked on checks that read "waiting; since 421h" — he wanted them pushed or
dismissed immediately. Three findings drove the patch. One: nothing ran a weigh at boot, and a check
whose only weigh-triggers (probe, give-up, proposal) never fire again after a restart waits forever
with its evidence uncounted — a startup sweep now weighs every open check, free evidence first.
Two: the check's own rule is "a second function's word", yet a check holding TWO banked confirming
verdicts still compiled neighbours before confirming — a pure-evidence fast path pushes them without
a compile, and a quirk never swallows banked confirmations (the module's law: a quirk is what nothing
else confirms). Three: the feed repeated one wait line fourteen times in twenty-five minutes, because
a probe set the check "checking" again and the transition gate read the status, not the wait it had
already announced — the announcement state now lives on the check's own row. Around them: the match
answer promised "its weigh reads it" but nothing scheduled the weigh; twin checks over one range
banked the same verdicts twice; plain-text suggestion twins minted one-agree rows nobody voted on;
a project-default judge change read as a bare "compiler:" line nobody could attribute; and neither
the map nor the board carried the banked-verdict distance the probe answers already carried. These
tests drive the REAL paths on a real engine (the j8/j9 harness), synchronous weighs, the e-suite's
judge stub made to say what each section needs, storing checks straight into the board's settings
the way the app's own rows read. Flags in fixtures follow the engine's token split ('-sdatathreshold
0' is two tokens). Every changed receipt is pinned; every unchanged one rides byte-for-byte.

Run: python3 tests/test_j16_verdicts.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j16_verdicts.py   # explicit source tree"""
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
    print("J16 (the verdicts move: banked verdicts push, waits announce once, the sweep runs at boot)")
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
    from decompnet.app import rangecheck as rcmod  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS, FAIL = PASS + 1 if ok else PASS, FAIL + (0 if ok else 1)
        return ok

    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    net.rangechecks.background = False  # the tests weigh in place: a probe's verdict is read at once
    workers = 0

    def fresh_worker():
        nonlocal workers
        workers += 1
        return net.authenticate(net.register_agent(f"w{workers}", "Boris"))

    B192, B219 = "mwccpsp-3.0.1-b192", "mwccpsp-3.0.1-b219"
    CFG = json.dumps({"platform": "psp", "auto_compiler": True,
                      "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN",
                              "size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": B219, "flags": ["-O3"]}})

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                    "VALUES(?,1,'',NULL,'',0)", (pid,))
        for name, vram, size, insns in (("CONF1", 0x0880A200, 0x100, 80), ("CONF2", 0x0880A400, 0x100, 80),
                                        ("REFLOW", 0x0880A000, 0x100, 80), ("REFHIGH", 0x0880A500, 0x100, 60),
                                        ("SHORTY", 0x0880B000, 0x100, 5), ("NEIGH1", 0x0880A600, 0x100, 80),
                                        ("SPAN_FN", 0x0880C000, 0x100, 60), ("PROBE_FN", 0x0880E000, 0x100, 70),
                                        ("QUIRK_FN", 0x08811000, 0x100, 80), ("NEXTA", 0x08810E00, 0x100, 60),
                                        ("NEXTB", 0x08811200, 0x100, 60), ("ORIGIN", 0x0880D000, 0x100, 80)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                        "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, insns))
    R = {r["name"]: r["vram"] for r in net.store.all("SELECT name, vram FROM functions WHERE project_id=?", pid)}
    SIZE = 112  # the functions' size column (the fixture's own constant)

    cfgset = net._update_cfg

    def put(checks):
        cfgset("board", lambda cfg: cfg.__setitem__("range_checks", checks))

    def stored():
        return {c["id"]: c for c in json.loads(net._project("board")["config"])["range_checks"]}

    def put_suggestions(rows):
        cfgset("board", lambda cfg: cfg.__setitem__("suggestions", rows))

    def suggestions():
        return json.loads(net._project("board")["config"])["suggestions"]

    class D:
        def __init__(self, score, percent):
            self.score, self.percent = score, percent

        def render(self, context=0, max_rows=0):
            return "ROWS"

    compiles: list = []
    _MATCH_LABEL: set = set()   # matches the checked label (and ONLY the label: today's judge refutes it)
    _MATCH_BOTH: set = {"QUIRK_FN"}  # matches today's compiler too: its verdict is "neutral"

    def judge(proj, fn, tc, flags, source):
        compiles.append((fn["name"], tc))
        if fn["name"] in _MATCH_LABEL and tc == B192:
            return True, D(0, 100.0), ""
        if fn["name"] in _MATCH_BOTH:
            return True, D(0, 100.0), ""
        return False, D(500, 50.0), ""

    net._judge_with = judge

    def row(**over):  # a board's range check, the shape rangecheck.py writes (with J16's no_task)
        c = {"id": 1, "suggestion": 50, "toolchain": B192, "flags": ["-O0"], "origin": None,
             "origin_source": None, "spans": [[R["CONF1"] - 0x200, R["CONF2"] + 0x100]], "tasks": [],
             "given_up": [], "status": "waiting", "evidence": {}, "range": None, "t": 2.0, "said": "",
             "no_task": False}
        c.update(over)
        return c

    def wait_events():
        return [l for l in net.events("board").splitlines() if "waits without a task" in l]

    # -- 1. the sweep: two banked confirmations push the range without one compile -- --
    print(".. check 1", flush=True)
    put_suggestions([{"id": 50, "text": "use b192 over the duel block", "toolchain": None, "flags": [],
                      "ranges": [], "agents": ["w1"], "check": None, "status": "open", "t": 1.0}])
    put([row(id=1, suggestion=50, evidence={str(R["CONF1"]): "confirmed", str(R["CONF2"]): "confirmed"})])
    compiles.clear()
    swept = net.rangechecks.sweep("board")
    s1 = stored().get(1, {})
    ranges = json.loads(net._project("board")["config"]).get("compiler_ranges", [])
    sugg = suggestions()
    check("the startup sweep returns the board's open checks and pushes a check holding two banked "
          "confirming verdicts: confirmed, applied, no compile spent, and its suggestion closed",
          swept == 1 and not compiles
          and s1.get("status") == "confirmed"
          and f"confirmed by 2 functions: 0x{R['CONF1'] - 0x200:X}-0x{R['CONF2'] + 0x100:X} is built by "
               "CodeWarrior PSP 3.0.1 b192 -O0 (applied)" == s1.get("said")
          and len(ranges) == 1 and ranges[0]["start"] == R["CONF1"] - 0x200
          and ranges[0]["end"] == R["CONF2"] + 0x100 and ranges[0]["toolchain"] == B192
          and sugg[0]["status"] == "applied"
          and f"range check #1: {s1.get('said')}" == sugg[0]["check"],
          f"swept={swept} compiles={compiles} said={s1.get('said')!r} ranges={ranges} sugg={sugg}")

    # -- 2. refuted rows clip the pushed range; a settled board sweeps nothing; no double-weigh -- --
    print(".. check 2", flush=True)
    put([row(id=2, spans=[[R["CONF1"] - 0xA00, R["CONF2"] + 0x400]],
             evidence={str(R["CONF1"]): "confirmed", str(R["CONF2"]): "confirmed",
                       str(R["REFLOW"]): "refuted", str(R["REFHIGH"]): "refuted"})])
    compiles.clear()
    net.rangechecks.sweep("board")
    s2 = stored().get(2, {})
    ranges2 = json.loads(net._project("board")["config"])["compiler_ranges"]
    check("refuted verdicts clip what the push applies (never past a refuted one, the module's own law), "
          "and nothing compiles on the way",
          s2.get("status") == "confirmed" and not compiles
          and any(r["start"] == R["REFLOW"] + SIZE and r["end"] == R["REFHIGH"] for r in ranges2),
          f"s2={s2} ranges={ranges2}")
    check("a board whose checks all settled sweeps nothing, and a project already weighing keeps its "
          "turn: the sweep never double-weighs",
          net.rangechecks.sweep("board") == 0
          and (net.rangechecks._draining.add("board"), net.rangechecks.sweep("board"))[1] == 0,
          "sweep on an open-less board or while working")
    net.rangechecks._draining.discard("board")

    # -- 3. a quirk never swallows banked confirmations; with nothing confirming it still says quirk -- --
    print(".. check 3", flush=True)
    put([row(id=3, origin=R["QUIRK_FN"], origin_source="int ox;",
             spans=[[R["QUIRK_FN"], R["QUIRK_FN"] + SIZE],
                    [R["QUIRK_FN"] + SIZE, R["QUIRK_FN"] + 0x400]],
             evidence={str(R["NEIGH1"]): "confirmed"})])
    net.rangechecks.sweep("board")
    s3 = stored().get(3, {})
    check("a check whose origin matches today's compiler too is NOT dismissed while a banked verdict "
          "confirms its range (the quirk falls through to the real walk)",
          s3.get("status") == "waiting"
          and "matches the game with today's compiler too" not in (s3.get("said") or ""),
          f"s3={s3}")
    put([row(id=3, origin=R["QUIRK_FN"], origin_source="int ox;",
             spans=[[R["QUIRK_FN"], R["QUIRK_FN"] + SIZE]], evidence={})])
    net.rangechecks._verdicts.clear()  # part 1 judged this very C: the memo would answer for free
    compiles.clear()
    net.rangechecks.sweep("board")
    s3b = stored().get(3, {})
    check("with nothing else confirming it, the same neutral origin still says quirk with the text "
          "users know (and pays its compile)",
          s3b.get("status") == "quirk"
          and "a quirk: QUIRK_FN's C matches the game with today's compiler too: it says nothing about "
              "the compiler" == s3b.get("said") and compiles,
          f"s3b={s3b} compiles={compiles}")

    # -- 4. a match inside a check's span triggers the weigh it always promised (the missing trigger) -- --
    print(".. check 4", flush=True)
    put([row(id=4, spans=[[R["SPAN_FN"] - 0x80, R["SPAN_FN"] + 0x180]], evidence={})])
    runs: list = []
    _run, net.rangechecks._run = net.rangechecks._run, (lambda slug, wanted: (runs.append(slug), _run(slug, wanted))[1])
    net._judged_attempt = lambda a, f, s, p: {"text": "MATCH-BASE", "score": 0, "matched": True}
    res4 = net.attempt(fresh_worker(), "SPAN_FN", "int x;", "board")
    del net._judged_attempt
    net.rangechecks._run = _run
    check("a match inside a check's span schedules the weigh (the answer's promise got its own trigger; "
          "before, only probes, give-ups, proposals and the autopilot ever ran one)",
          runs == ["board"] and "🎯 this match feeds range check #4" in res4["text"],
          f"runs={runs} text={res4['text'][:120]!r}")

    # -- 5. the wait announcement lives on the row: a probe between weighs no longer re-announces it -- --
    print(".. check 5", flush=True)
    put([row(id=5, tasks=[1, 2, 3, 4], given_up=["1", "2", "3", "4"],
             evidence={str(R["CONF1"]): "refuted", str(R["CONF2"]): "refuted"})])
    proj = net._project("board")
    rows_ = net.rangechecks._rows(proj)
    at_ = {r["vram"]: i for i, r in enumerate(rows_)}
    net.rangechecks._task(proj, json.loads(json.dumps(stored()[5])), None, rows_, at_)  # runs out: announces
    first = wait_events()
    c5b = json.loads(json.dumps(stored()[5]))
    c5b["status"] = "checking"                        # a probe set it checking, as tried() does
    c5b["evidence"][str(R["NEIGH1"])] = "confirmed"  # and banked a fresh verdict
    net.rangechecks._task(proj, c5b, None, rows_, at_)    # re-weighed: it waits again — silently
    second = wait_events()
    check("the out-of-neighbours wait announces once per entry into the state: the probe that flipped "
          "the status to checking does not re-announce an unchanged wait (the 14-repeats flood)",
          len(first) == 1 and len(second) == 1
          and "range check #5 waits without a task (its neighbours ran out, CodeWarrior PSP 3.0.1 b192 "
              "-O0 over " in second[0]
          and stored()[5].get("no_task") is True,
          f"first={len(first)} second={len(second)} stored={stored().get('5', {}).get('no_task')}")

    # -- 6. starring a task resets the reminder: its next exhaustion is news again -- --
    print(".. check 6", flush=True)
    c6 = json.loads(json.dumps(stored()[5]))
    c6["tasks"] = [1, 2]  # room for the star the check gives its nearest unknown
    nxt = rcmod.Step(vram=R["NEIGH1"], end=R["NEIGH1"] + SIZE, verdict="unknown")
    net.rangechecks._task(proj, c6, nxt, rows_, at_)
    c6b = json.loads(json.dumps(stored()[5]))
    c6b["tasks"] = [1, 2, 3, R["NEIGH1"]]  # full again: the next run-out is news
    net.rangechecks._task(proj, c6b, None, rows_, at_)
    third = wait_events()
    check("a starred task clears the wait reminder on the row, so the check's next exhaustion announces "
          "again (once more, not twice)",
          stored()[5].get("no_task") is True and R["NEIGH1"] in stored()[5]["tasks"]
          and len(first) == 1 and len(third) == len(second) + 1,
          f"third={len(third)} second={len(second)} stored={stored().get(5)}")

    # -- 7. a second suggestion over the same range reuses the one check that tests it -- --
    print(".. check 7", flush=True)
    put([row(id=7, suggestion=60, origin=R["ORIGIN"], spans=[[R["ORIGIN"], R["ORIGIN"] + 0x400]],
             status="checking")])
    put_suggestions([{"id": 60, "text": "b192 for the ORIGIN file", "toolchain": B192, "flags": ["-O0"],
                      "ranges": [[R["ORIGIN"], R["ORIGIN"] + 0x400]], "agents": ["w1"], "check": None,
                      "status": "open", "t": 1.0},
                     {"id": 61, "text": "b192 for the same file, said from CONF1", "toolchain": B192,
                      "flags": ["-O0"], "ranges": [[R["ORIGIN"], R["ORIGIN"] + 0x400]], "agents": [],
                      "check": None, "status": "open", "t": 2.0}])
    out7 = net.rangechecks.propose(net._project("board"), suggestions()[1], "CONF1", B192, ["-O0"],
                                   [[R["ORIGIN"], R["ORIGIN"] + 0x400]])
    check("a second suggestion over the same range reuses the open check (one weigh, no twin row "
          "banking the same verdicts twice), and both suggestions ride it",
          "Range check #7 already tests this range (same compiler, same spans): suggestion #61 rides "
          "its verdict with the one that started it" in out7
          and [c for c in stored().values() if c["id"] == 7] and len(stored()) == 1
          and "range check #7: same compiler, same range; its verdict settles both" == suggestions()[1]["check"],
          f"out={out7!r} suggestions={suggestions()} checks={sorted(stored())}")

    # -- 8. a range the evidence already confirmed never reopens as a dead twin -- --
    print(".. check 8", flush=True)
    put([row(id=8, status="confirmed", range=[R["ORIGIN"], R["ORIGIN"] + 0x400],
             said="confirmed by 2 functions", spans=[[R["ORIGIN"], R["ORIGIN"] + 0x400]])])
    put_suggestions([{"id": 62, "text": "b192 again from elsewhere", "toolchain": B192, "flags": ["-O0"],
                      "ranges": [[R["ORIGIN"], R["ORIGIN"] + 0x400]], "agents": [], "check": None,
                      "status": "open", "t": 3.0}])
    out8 = net.rangechecks.propose(net._project("board"), suggestions()[0], "SPAN_FN", B192, ["-O0"],
                                   [[R["ORIGIN"], R["ORIGIN"] + 0x400]])
    check("a proposal whose range an already-confirmed check covers answers 'already confirmed' and "
          "closes the suggestion applied (no dead twin row minted)",
          "Range check #8 already confirmed this range" in out8
          and suggestions()[0]["status"] == "applied"
          and suggestions()[0]["check"].startswith("range check #8:") and list(stored()) == [8],
          f"out={out8!r} sugg={suggestions()} checks={sorted(stored())}")

    # -- 9. a plain-text suggestion twin backs the open row instead of minting a one-agree twin -- --
    print(".. check 9", flush=True)
    put_suggestions([])
    text9 = "the overlay pack wants new flags somewhere"
    a9 = net.suggest(fresh_worker(), "board", text9)
    b9 = net.suggest(fresh_worker(), "board", text9)
    rows9 = [s for s in suggestions() if s["text"] == text9]
    check("the same wording from a second worker backs the open row (one receipt, two agents), and the "
          "answer teaches it instead of minting the one-agree twin",
          "already rides" not in a9
          and b9.startswith("Suggested: suggestion #") and "'s wording already rides the board" in b9
          and "2 agent(s) backing it now" in b9
          and "a one-line twin would only split the count and bury the board" in b9
          and len(rows9) == 1 and rows9[0]["agents"] == [f"w{workers - 1}", f"w{workers}"],
          f"a9={a9!r} b9={b9!r} rows={suggestions()}")

    # -- 10. a note-like suggestion teaches where fleet notes belong (board hygiene) -- --
    print(".. check 10", flush=True)
    a10 = net.suggest(fresh_worker(), "board", "prefer an identical-code twin on your next claim")
    check("a no-compiler, no-range, no-function suggestion answers with the routing hint (add_note or "
          "facts(), while decisions() still reaches the user)",
          a10.startswith("Suggested: the user sees it on the project page and can apply it.")
          and "Suggestion #" in a10 and "decisions() shows where it stands." in a10
          and "A note the whole fleet should read rides add_note or facts() instead" in a10,
          f"a10={a10!r}")

    # -- 11. the restart wait names the sweep (a restart never reads as a dead end) -- --
    print(".. check 11", flush=True)
    put([row(id=11, status="checking", t=1000.0)])  # saved before this process started: #260's stale row
    net.rangechecks.normalise("board")
    s11 = stored().get(11, {})
    check("a stale checking row from before the restart waits with the sweep's promise in its said",
          s11.get("status") == "waiting"
          and "waiting: the app restarted before it finished; the startup sweep weighs it again in a "
              "moment" == s11.get("said"),
          f"s11={s11}")

    # -- 12. the project-default judge change says who it is (no bare "compiler:" line) -- --
    print(".. check 12", flush=True)
    net.set_compiler("board", B192, ["-O1"])
    feed12 = net.events("board")
    net.set_compiler("board", B219, ["-O3"])
    check("the project's own compiler change lands in the feed with its subject",
          "the project's compiler is now CodeWarrior" in feed12,
          f"feed={[l for l in feed12.splitlines() if 'compiler' in l][:3]}")

    # -- 13. the map and the board both carry the banked-verdict distance -- --
    print(".. check 13", flush=True)
    put([row(id=13, evidence={str(R["CONF1"]): "confirmed", str(R["CONF2"]): "confirmed"})])
    cm = [l for l in net.rangechecks.text(net._project("board")) if l.startswith("- #13")]
    info = tools.project_info(net, "board")
    check("compiler_map()'s check lines carry the banked count, and the board's own rows carry the "
          "count and the age the probe answers already carried",
          len(cm) == 1 and " (2 verdict(s) banked)" in cm[0]
          and any(l.startswith("- #13 mwccpsp-3.0.1-b192 -O0 waiting over ") for l in info.splitlines())
          and " (2 verdict(s) banked), weighing since " in info,
          f"cm={cm} info={[l for l in info.splitlines() if '- #13' in l]}")

    # -- 14. a re-probe of an already-banked verdict saves nothing; the answer still names the check -- --
    print(".. check 14", flush=True)
    put([row(id=14, spans=[[R["PROBE_FN"] - 0x80, R["PROBE_FN"] + 0x180]])])
    _MATCH_LABEL.add("PROBE_FN")
    out14a = net.try_compiler(fresh_worker(), "board", "PROBE_FN", B192, flags="-O0", source="int p;")
    before = json.loads(json.dumps(stored()[14]))
    out14b = net.try_compiler(fresh_worker(), "board", "PROBE_FN", B192, flags="-O0", source="int p;")
    check("the probe that banks the confirming verdict saves it and the row moves on its weigh; the "
          "same probe again leaves the row untouched (idempotent evidence, no churn) yet still names "
          "the check in the answer",
          before["evidence"].get(str(R["PROBE_FN"])) == "confirmed"
          and before["status"] == "waiting" and "is next" in before["said"]
          and stored()[14] == before and "🎯 range check #14" in out14a and "🎯 range check #14" in out14b,
          f"before={before} after={stored().get(14)}")

    # -- 15. the wiring is whole and the roster stands: badge bumped to 63, nothing else moved -- --
    print(".. check 15", flush=True)
    root = Path(decompnet.__file__).parent
    rsrc = (root / "app" / "rangecheck.py").read_text(encoding="utf-8")
    csrc = (root / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    ssrc = (root / "app" / "server.py").read_text(encoding="utf-8")
    tsrc = (root / "app" / "tools.py").read_text(encoding="utf-8")
    check("the wiring is whole and the roster stands (badge bumped to 84 by J41's check-lane, "
          "no new tools or groups)",
          patchset.PATCH_LEVEL == 101
          and 'net.rangechecks.sweep(row["slug"])' in ssrc
          and 'self.rangechecks.recheck(proj["slug"], None)' in jsrc
          and 'res["text"] += self.rangechecks.match_tail(proj, matched_fn)' in jsrc
          and "no_task" in rsrc and "the startup sweep weighs" in rsrc
          and "already tests this range" in rsrc and "already confirmed this range" in rsrc
          and "wording already rides the board" in csrc
          and "the project's compiler is now" in csrc
          and "verdict(s) banked" in tsrc
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
