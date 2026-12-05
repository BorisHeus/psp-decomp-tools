#!/usr/bin/env python3
"""J11 (backlog work lands in the feed, decomp-vibe-burnfeed.patch) tests. The live board's twin
accretion was cut in J10 (votes-not-twins, the oldest-lead queue, settle-distance on every answer);
J11 is the next fifteen on the same area: backlog work now announces itself where the fleet reads —
a check that stars its next neighbour writes the starring event (the feed names claimable backlog
work, and the note on the starred function carries the check's age), a check that runs out of
neighbours says so once (not on every weigh), every check answer carries HOW LONG it has weighed
(the probe, match and give-up tails, judge_info, my_claims' feeds, the burn rows now count their
banked verdicts), nothing_to_claim's hint names the free span function to probe instead of a
category, decisions() ranks the open suggestions oldest-first like its checks, and suggest()'s
twin-hint catches plain-text twins (the live board's one-agree rows were mostly exact text repeats
nobody voted on). A try_compiler that MISSES no longer goes quiet about the check its span still
holds: the answer names it, its age, its banked verdicts, and the confirming probe.

Run: python3 tests/test_j11_burnfeed.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j11_burnfeed.py   # explicit source tree"""
import json
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

B192 = "mwccpsp-3.0.1-b192"
B219 = "mwccpsp-3.0.1-b219"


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
    import importlib.abc  # noqa: F401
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
    print("J11 (backlog work lands in the feed: starred tasks, ages everywhere, text-twins)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.engine", "decompnet.app.tools",
                    "decompnet.app.patchset", "decompnet.scoring", "decompnet.app.rangecheck",
                    "decompnet.app.cli"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    stub_third_party()  # BEFORE the engine imports (j8's lesson: elftools needs the finder first)
    sys.path.insert(0, str(src))

    import decompnet  # noqa: E402
    from decompnet import network as netmod  # noqa: E402  (the wiring pins read the module's own source)
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
        return ok

    # project_info's overview needs the rom block and the compiler record (j9's lesson)
    CFG = json.dumps({"platform": "psp", "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN",
                                                 "size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": B219, "flags": ["-O3"]}})
    now = time.time()
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    workers: list = []

    def fresh_worker():        # the fleet's law: one claim per worker, so a fresh one each time
        workers.append(net.authenticate(net.register_agent(f"w{len(workers) + 1}", "Boris")))
        return workers[-1]

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('feed','feed','mips','/tmp',?)", (CFG,))
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('quiet','quiet','mips','/tmp',?)", (CFG,))
        for slug in ("feed", "quiet"):
            pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
        pid = db.execute("SELECT id FROM projects WHERE slug='feed'").fetchone()["id"]
        for name, vram, n in (("FREE_FN", 0x0880A000, 30), ("HELD_FN", 0x0880A100, 40),
                              ("MISS_FN", 0x0880A200, 20), ("TASK_FN", 0x0880E000, 25)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))
        qpid = db.execute("SELECT id FROM projects WHERE slug='quiet'").fetchone()["id"]
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                   "VALUES(?,?,'open',?,40,112,'',0)", (qpid, "QUIET_FN", 0x08810000))

    def board_suggestion(sid, text, t):
        return {"id": sid, "text": text, "toolchain": None, "flags": [], "ranges": [],
                "agents": [], "check": None, "status": "open", "function": None, "t": t}

    def board_check(cid, **over):
        c = {"id": cid, "suggestion": None, "toolchain": B192, "flags": ["-O0"], "origin": None,
             "spans": [], "tasks": [], "status": "checking", "evidence": {}, "given_up": [],
             "range": None, "t": now - 100}
        c.update(over)
        return c

    net._update_cfg("feed", lambda cfg: cfg.update({
        "suggestions": [board_suggestion(31, "the oldest wording on the board", now - 1000),
                       board_suggestion(30, "a fresh wording that filed later", now - 10)],
        "range_checks": [
            board_check(1, toolchain=B192, flags=["-O0"], spans=[[0x0880A000, 0x0880B000]],
                        evidence={str(0x0880A300): "confirmed"}, t=now - 700),
            board_check(2, toolchain=B219, flags=["-O2"], spans=[[0x08813000, 0x08814000]], t=now - 300),
            board_check(3, toolchain=B192, flags=["-O1"], spans=[], tasks=[0x0880E000],
                        evidence={str(0x0880E500): "refuted"}, t=now - 100),
        ]}))

    stored_checks = lambda: net.cfg(net._project("feed"))["range_checks"]  # noqa: E731
    proj = net._project("feed")

    # -- 1. the hint names the free span function and counts what trails it -- --
    print(".. check 1", flush=True)
    hint = net._backlog_hint(proj)
    check("nothing_to_claim's hint names the oldest check, its free span function by name (the probe "
          "to run, not a category), its banked clause, and the count that trails it",
          "3 range check(s) still weigh: the oldest, #1 (mwccpsp-3.0.1-b192 -O0 over "
          "0x880A000-0x880B000 (1 verdict(s) banked so far)), has waited since" in hint
          and 'try_compiler("FREE_FN", "mwccpsp-3.0.1-b192", "-O0") settles it claim-free now' in hint
          and "2 more weigh behind it, and decisions()'s burn list ranks the three oldest." in hint,
          f"hint={hint!r}")

    # -- 2. a check that stars its next neighbour announces it in the feed, note and all -- --
    print(".. check 2", flush=True)
    from decompnet.app import rangecheck as rcmod  # noqa: E402  (Step: the weigh's own currency)
    rows = net.rangechecks._rows(proj)
    at = {r["vram"]: i for i, r in enumerate(rows)}
    c1 = next(c for c in stored_checks() if c["id"] == 1)
    nxt = rcmod.Step(vram=0x0880A000, end=0x0880A100, verdict="unknown")
    net.rangechecks._task(proj, c1, nxt, rows, at)
    stored1 = next(c for c in stored_checks() if c["id"] == 1)
    notes = net.store.all("SELECT n.text FROM notes n JOIN functions f ON f.id=n.function_id "
                          "WHERE f.name='FREE_FN'")
    feed2 = net.events("feed")
    check("handing the next neighbour to an agent writes the starring event, drops the recipe note "
          "(with the check's age) on the function, and saves the check waiting with its task",
          stored1["status"] == "waiting" and stored1["tasks"] == [0x0880A000]
          and "waiting: FREE_FN is next (first in line for an agent)" == stored1["said"]
          and any("The check has waited" in r["text"] and 'try_compiler("FREE_FN"' in r["text"]
                  for r in notes)
          and "stars FREE_FN as its next test - claiming it (a match inside its lease) or a "
              "claim-free try_compiler on it settles the check" in feed2,
          f"stored={stored1} notes={[r['text'][-120:] for r in notes]} feed={[l for l in feed2.splitlines() if 'stars' in l]}")

    # -- 3. a check that runs out of neighbours says so ONCE, not on every weigh -- --
    print(".. check 3", flush=True)
    def wait_events():
        return [l for l in net.events("feed").splitlines() if "waits without a task" in l]
    c2 = next(c for c in stored_checks() if c["id"] == 2)
    net.rangechecks._task(proj, c2, None, rows, at)
    c2b = next(c for c in stored_checks() if c["id"] == 2)
    net.rangechecks._task(proj, c2b, None, rows, at)     # the stored state is waiting now: silence
    feed3 = net.events("feed")
    stored2 = next(c for c in stored_checks() if c["id"] == 2)
    check("the out-of-neighbours transition writes its waiting event once (its span still fronts the "
          "next claim), and a re-weigh of an already-waiting check writes nothing new",
          stored2["status"] == "waiting"
          and stored2["said"] == "waiting: no neighbour settled it yet; the user decides, or agents' next matches do"
          and feed3.count("waits without a task") == 1
          and "range check #2 waits without a task (its neighbours ran out, CodeWarrior PSP 3.0.1 "
              "b219 -O2 over 0x8813000-0x8814000): its span still fronts the queue's next claim, and "
              "a match inside it weighs it" in feed3,
          f"n={feed3.count('waits without a task')} stored={stored2.get('said')!r}")

    # -- 4. my_claims' feeds line carries the check's banked count AND its age -- --
    print(".. check 4", flush=True)
    w4 = fresh_worker()
    net.claim(w4, "feed", "FREE_FN", "easiest")
    mine4 = net.my_claims(w4, "feed")
    check("the feeds line still carries its banked count and now ends with the check's age",
          "- FREE_FN feeds range check #1 (1 verdict(s) banked): a match inside your lease weighs it, "
          "and try_compiler probes feed it too - it has weighed since " in mine4,
          f"mine4={[l for l in mine4.splitlines() if 'feeds' in l]}")

    # -- 5. the burn rows count their banked verdicts, in the digest and the rendered text -- --
    print(".. check 5", flush=True)
    d = net.decisions_digest("feed")
    bullet1 = next((l for l in net.decisions("feed").splitlines()
                    if l.startswith("- range check #1 ")), "")
    bullet2 = next((l for l in net.decisions("feed").splitlines()
                    if l.startswith("- range check #2 ")), "")
    check("the burn list's rows carry their distance: the digest stores the banked count and the "
          "rendered bullet of a banked check counts it out loud (one with none keeps its clean line)",
          d["burn"][0]["id"] == 1 and d["burn"][0]["banked"] == 1
          and ", 1 verdict(s) banked: its span fronts your next claim" in bullet1
          and bullet2.startswith("- range check #2 (") and "verdict(s) banked:" not in bullet2
          and ": its span fronts your next claim, and try_compiler on a span function settles it " \
              "claim-free" in bullet2,
          f"burn={d['burn']} b1={bullet1!r} b2={bullet2!r}")

    # -- 6. decisions() ranks the open suggestions oldest-first, like its checks (J10) -- --
    print(".. check 6", flush=True)
    labels = [r["label"] for r in d["rows"] if r["kind"] == "suggestion"]
    check("the ask-the-user board reads oldest-first: the suggestion filed first (#31, the older row "
          "by its own t) leads even though its id is higher, and no-t rows keep their order",
          labels[:2] == ["suggestion #31", "suggestion #30"],
          f"labels={labels}")

    # -- 7. judge_info's check rows carry the age and the banked verdicts -- --
    print(".. check 7", flush=True)
    ji = net.judge_info("feed", "MISS_FN")
    check("judge_info names the check over the function with its age and banked count (the "
          "attribution read before spelling-hunting carries the settle-distance too)",
          "- range check #1 is weighing mwccpsp-3.0.1-b192 -O0 over 0x880A000-0x880B000 "
          "(waiting, weighing since " in ji
          and ", 1 verdict(s) banked): apply nothing yet" in ji,
          f"ji={[l for l in ji.splitlines() if l.startswith('- range check')]}")

    # -- 8. a plain-text twin is caught too: the wording MERGES into its open row (J16) -- --
    print(".. check 8", flush=True)
    a8 = net.suggest(fresh_worker(), "feed", "the duel engine builds with b192 everywhere")
    b8 = net.suggest(fresh_worker(), "feed", "the duel engine builds with b192 everywhere")
    check("suggesting what an open row already says in your own words backs it (J16: the merge, not "
          "the hint — the live board's one-agree rows were twins): the answer points at the older "
          "receipt, this agent's name rides it, and no second row lands",
          "wording already rides the board" in b8 and "suggestion #32" in b8
          and "2 agent(s) backing it now" in b8
          and "a one-line twin would only split the count and bury the board" in b8
          and "already rides" not in a8,
          f"a8-tail={a8[-80:]!r} b8-tail={b8[-200:]!r}")

    # -- 9. a probe that MISSES names the check its span still holds, with the recipe -- --
    print(".. check 9", flush=True)
    class D9:
        def __init__(self, score, percent):
            self.score, self.percent = score, percent
        def render(self, context=0, max_rows=0):
            return "ROWS"

    net._judge_with = lambda proj, fn, tc, flags, source: (False, D9(700, 30.0), "")
    out9 = net.try_compiler(fresh_worker(), "feed", "MISS_FN", B219, flags="-O2", source="int miss;")
    check("try_compiler on a miss no longer goes quiet about the waiting check its function sits "
          "inside: the answer names it, its age, its banked verdicts, and the probe that confirms it",
          "not a match" in out9
          and "🎯 this probe didn't settle range check #1 (CodeWarrior PSP 3.0.1 b192 -O0 over "
              "0x880A000-0x880B000, weighing since " in out9
          and "), 1 verdict(s) banked: a probe that MATCHES here settles it claim-free — "
              'try_compiler("MISS_FN", "mwccpsp-3.0.1-b192", "-O0") is the one that confirms it' in out9,
          f"out9={out9!r}")

    # -- 10. the starred task's note carries the check's age in its own recipe -- --
    print(".. check 10", flush=True)
    c1now = next(c for c in stored_checks() if c["id"] == 1)
    text10 = net.rangechecks.task_text(c1now, "FREE_FN")
    check("the note the starred function carries says how long its check has waited (either answer "
          "settles it faster)",
          text10.endswith("The check has waited ") is False
          and "Either answer helps. The check has waited " in text10
          and " - either answer settles it faster." in text10
          and 'try_compiler("FREE_FN", "mwccpsp-3.0.1-b192", "-O0")' in text10,
          f"text10={text10!r}")

    # -- 11. project_info points at the burn list after the oldest check's line -- --
    print(".. check 11", flush=True)
    info = tools.project_info(net, "feed")
    quiet_info = tools.project_info(net, "quiet")
    check("project_info's oldest-check line points at decisions()'s burn list (and a project with "
          "nothing waiting stays silent)",
          "The oldest, range check #1, has waited " in info
          and "decisions()'s burn list ranks the three oldest with their banked verdicts, and every "
              "one of them settles the same two claim-free ways." in info
          and "burn list" not in quiet_info,
          f"info-tail={info[-260:]!r}")

    # -- 12. the guide teaches it, the wiring is complete, and the roster is untouched -- --
    print(".. check 12", flush=True)
    fleet = tools.guide_text("fleet")
    flat = " ".join(fleet.split())
    root = Path(decompnet.__file__).parent
    net_src = Path(netmod.__file__).read_text(encoding="utf-8")
    tools_src = (root / "app" / "tools.py").read_text(encoding="utf-8")
    rsrc = (root / "app" / "rangecheck.py").read_text(encoding="utf-8")
    csrc = (root / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    fleet_src = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("guide(fleet) carries the backlog-work-in-the-feed section; every feed has its call site; "
          "roster untouched",
          "## Backlog work lands in the feed" in fleet
          and "`events` carries the starring" in flat
          and "every check answer now says how long it has weighed" in flat
          and "## When a call drops on the way in" in fleet
          and tools.guide_text("fleet", "mips") == fleet
          and "from ..network import NetworkError, _ago" in rsrc
          and 'f", and it has weighed since {_ago(c.get(\'t\'))}"' in rsrc
          and "stars {fn['name']} as its next test" in rsrc
          and "waits without a task" in rsrc
          and "The check has waited {_ago(c.get('t'))} - either answer settles it faster." in rsrc
          and "try_compiler on one of its functions settles it claim-free" in net_src
          and "settles it claim-free now" in net_src
          and "2 more weigh behind it" not in net_src  # the count is computed, never spelled out
          and "more weigh behind it, and decisions()'s burn list ranks the three oldest." in net_src
          and 'f" - it has weighed since {_ago(c.get(\'t\'))}"' in net_src
          and '"banked": sum(1 for v in (c.get("evidence") or {}).values()' in net_src
          and "rows.extend(row for _age, row in sorted(srows, key=lambda sr: sr[0]))" in net_src
          and 'f", weighing since {_ago(c[\'t\'])}"' in net_src and 'f", {bank} verdict(s) banked"' in net_src
          and "this probe didn't settle range check #" in csrc
          and "function or 'the same wording'" in csrc
          and "decisions()'s burn list ranks the three oldest with their banked verdicts" in tools_src
          and "## Backlog work lands in the feed" in fleet_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
