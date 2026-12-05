#!/usr/bin/env python3
"""J13 (the fast preset for Vibe chats, decomp-vibe-preset.patch) tests, cut from the live
feed's own arithmetic: a Vibe chat is stateless and pays by the call, and the d8 read found
the fleet spending its turns on repetition — releases that needed TWO calls to go through
(46 of 49 carried the guard's push-back), claim briefs that re-shipped the whole assembly
dump, polls that re-taught their lesson every single read, and a kickoff that took one call
per surface. The patch ships ten upgrades behind one gate (the settings key "fast",
support.fastp, set by build_mcp from the settings the installer fills): the claim brief's
assembly dump capped at FAST_ASM lines with a pointer to the one call that prints it all,
events() teaching its legend only on a feed's first read, fleet_stats folding workers idle
over an hour out of the meter, a tried release going through on the FIRST ask, a comma
list releasing every named function in ONE call, project_info's kickoff digest (the claims
board and the feed cursor in the answer a chat starts with), the my_claims and list_claims
explainers trimmed to one line, plus the installer's settings key and the fleet guide's
section. The corner badge Boris asked for rides along (patchset.PATCH_LEVEL -> /api/state
-> the window's navVersion): the bottom-left version reads "v<app> · patch 56" (patch set 57 below bumps its number). The gate's
default is the app's honest OFF — nothing a fleet runs today changes until the settings say
so — and every check below keeps the non-fast form alive beside the fast one, so the fleet
that never opts in answers exactly the way it always did.

Run: python3 tests/test_j13_preset.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j13_preset.py   # explicit source tree"""
import json
import os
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
    print("J13 (the fast preset: a stateless chat pays by the call, so the answers shrink to it)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.engine", "decompnet.app.tools",
                    "decompnet.app.support", "decompnet.app.patchset", "decompnet.app.cli"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    stub_third_party()  # BEFORE the engine imports (j8's lesson: elftools needs the finder first)
    sys.path.insert(0, str(src))

    import decompnet  # noqa: E402
    from decompnet import network as netmod  # noqa: E402  (FAST_ASM/FAST_IDLE live here)
    from decompnet.app import patchset, support, tools  # noqa: E402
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

    BIG = "\n".join(f"  ; marker {i:02d}" for i in range(60))  # 60 instruction lines, each findable

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        for name, vram, n, asm in (("BIG_FN", 0x08808000, 60, BIG), ("BIG2_FN", 0x08809000, 60, BIG),
                                   ("REL_FN", 0x0880A000, 40, ""), ("KEEP_FN", 0x0880B000, 40, ""),
                                   ("BATCH_A", 0x0880C000, 30, ""), ("BATCH_B", 0x0880D000, 30, "")):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,?,0)", (pid, name, vram, n, asm))

    def fn(name):
        return net._function(name, "board")

    def held(name):           # the push-back's tell: a pushed release leaves the claim in place
        return net.store.one("SELECT c.agent_id AS a FROM claims c JOIN functions f ON f.id=c.function_id "
                             "WHERE f.name=? AND f.project_id=?", name, fn("BIG_FN")["project_id"]) is not None

    def compile_(w, name, tag):
        with net.store.tx() as db:              # one scored compile inside the lease (stall_status counts it)
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at) "
                       "VALUES(?,?,?,?,1,?,?)", (fn(name)["id"], w.id, 500, 1, tag, time.time()))

    # -- 1. the gate: fastp, the one knob the badge, the tools and the installer all read --
    print(".. check 1", flush=True)

    class _S:                  # the app's Settings shape: .data is the persisted dict
        def __init__(self, d=None):
            self.data = d or {}
    os.environ.pop("DECOMP_VIBE_FAST", None)
    off_default = support.fastp(_S())          # J55: absent key rides the full-burst ON (was the honest OFF)
    on_key = support.fastp(_S({"fast": 1}))
    on_bool = support.fastp(_S({"fast": True}))
    bad_value = support.fastp(_S({"fast": "banana"}))   # a typo can't break a boot: it rides the ON
    os.environ["DECOMP_VIBE_FAST"] = "0"
    env_off = support.fastp(_S({"fast": 1}))   # the documented off beats the settings key
    os.environ["DECOMP_VIBE_FAST"] = "1"
    env_on = support.fastp(_S())
    os.environ.pop("DECOMP_VIBE_FAST", None)
    check("fastp reads the settings key on-on-on, rides ON when the value is mangled or absent "
          "(J55's full burst: a fresh install answers fast with nothing set), and the env var "
          "overrides both ways (DECOMP_VIBE_FAST=0 the deliberate off, =1 an on)",
          off_default is True and on_key is True and on_bool is True and bad_value is True
          and env_off is False and env_on is True,
          f"default={off_default} key={on_key} bool={on_bool} bad={bad_value} env_off={env_off} env_on={env_on}")

    # -- 2. the honest default: nothing changes until the settings say so --
    print(".. check 2", flush=True)
    w0 = fresh_worker()
    brief2 = net.claim(w0, "board", "BIG_FN")
    check("the network's own default is OFF (Network.fast False), so a claim brief without the "
          "preset still ships the WHOLE assembly dump: marker 59 rides and no cut pointer exists",
          net.fast is False and "marker 59" in brief2 and "marker 00" in brief2
          and "more instruction line(s): the fast preset cuts the dump here" not in brief2,
          f"net.fast={getattr(net, 'fast', 'absent')} 59={'marker 59' in brief2}")

    # -- 3. the fast claim brief: the dump capped at FAST_ASM lines, the pointer naming the one call --
    print(".. check 3", flush=True)
    net.fast = True
    w1 = fresh_worker()
    brief3 = net.claim(w1, "board", "BIG2_FN")
    check("under the fast preset a claim brief carries the first 40 instruction lines only, and "
          "the pointer line names the function and the call that prints the whole body",
          "marker 39" in brief3 and "marker 40" not in brief3 and "marker 59" not in brief3
          and "(+20 more instruction line(s): the fast preset cuts the dump here" in brief3
          and 'get_function("BIG2_FN") prints the whole body' in brief3
          and netmod.FAST_ASM == 40,
          f"39={'marker 39' in brief3} 40={'marker 40' in brief3} 59={'marker 59' in brief3}")

    # -- 4. the VIEW stays full: get_function is the one call that shows the whole body --
    print(".. check 4", flush=True)
    view4 = net.get_function("BIG2_FN", "board", w1)
    check("get_function under the fast preset still prints the whole assembly (marker 40 and 59 "
          "both there): the cap rides the claim's slice, never the free read a worker leans on",
          "marker 40" in view4 and "marker 59" in view4
          and "the fast preset cuts the dump here" not in view4,
          f"40={'marker 40' in view4} 59={'marker 59' in view4}")

    # -- 5. a tried release goes through on the FIRST ask under fast; untried still guards --
    print(".. check 5", flush=True)
    w2 = fresh_worker()
    net.claim(w2, "board", "REL_FN")
    compile_(w2, "REL_FN", "int a;")
    net.release_function(w2, "REL_FN", "moving on", "board")
    freed_fast = not held("REL_FN")
    net.fast = False             # the non-fast contrast: the same one compile, the old rule
    w3 = fresh_worker()
    net.claim(w3, "board", "REL_FN")
    compile_(w3, "REL_FN", "int b;")
    net.release_function(w3, "REL_FN", "moving on", "board")
    held_after_first = held("REL_FN")
    net.release_function(w3, "REL_FN", "moving on again", "board")
    freed_second = not held("REL_FN")
    check("a release after a compile goes through on the FIRST ask under the fast preset (the "
          "claim is gone in one call), while the non-fast fleet still pays the guard's second "
          "call (held after the first ask, freed by the second) — the 46-of-49 push-backs in "
          "the live feed were chat turns the stall_note already taught",
          freed_fast and held_after_first and freed_second,
          f"fast freed first ask: {freed_fast} non-fast held after first: {held_after_first} "
          f"freed on second: {freed_second}")

    # -- 6. an untried release stays pushed back under fast: the fraud check survives --
    print(".. check 6", flush=True)
    w4 = fresh_worker()
    net.claim(w4, "board", "KEEP_FN")
    net.release_function(w4, "KEEP_FN", "no compile", "board")
    check("the fast preset does NOT wave an untried release through: a worker that claimed and "
          "released without one compile still meets the push-back (the claim stays held)",
          held("KEEP_FN"),
          f"KEEP_FN held after untried release under fast: {held('KEEP_FN')}")

    # -- 7. a comma list releases the whole hand-back in ONE call --
    print(".. check 7", flush=True)
    net.fast = True
    w5 = fresh_worker()
    net.claim(w5, "board", "BATCH_A")
    with net.store.tx() as db:                  # one worker, two holds (claim_many's batch shape)
        db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) VALUES(?,?,?,?)",
                   (fn("BATCH_B")["id"], w5.id, time.time(), time.time() + 3600))
    compile_(w5, "BATCH_A", "int a;")
    compile_(w5, "BATCH_B", "int b;")
    batch7 = tools._release(net, w5, "board", "BATCH_A,BATCH_B,NOPE_FN", "done with these")
    net.fast = False
    try:
        tools._release(net, w5, "board", "BATCH_A,BATCH_B", "again")
        slow7 = None
    except Exception as e:                       # the non-fast path treats the comma list as one name
        slow7 = type(e).__name__
    net.fast = True
    check("under the fast preset release_function('A,B,...') hands back every named function in "
          "ONE call (both claims freed, the answers joined, a failing member naming itself inline "
          "and never blocking the rest); without the preset the comma list is just a name that "
          "isn't a function",
          "\n\n---\n\n" in batch7 and not held("BATCH_A") and not held("BATCH_B")
          and "(NOPE_FN:" in batch7
          and slow7 is not None,
          f"joined={'---' in batch7} A={held('BATCH_A')} B={held('BATCH_B')} "
          f"err={'(NOPE_FN:' in batch7} slow raises: {slow7}")

    # -- 8. events() teaches its legend on the first read only --
    print(".. check 8", flush=True)
    first8 = net.events("board")
    maxid = net.store.one("SELECT MAX(id) AS m FROM events WHERE project_id=?", fn("BIG_FN")["project_id"])["m"]
    step8 = net.events("board", since=maxid - 1)
    net.fast = False
    slowstep8 = net.events("board", since=net.store.one(
        "SELECT MAX(id) AS m FROM events WHERE project_id=?", fn("BIG_FN")["project_id"])["m"] - 1)
    net.fast = True
    check("the feed's first read keeps the legend (what kinds change a judge's verdicts), a "
          "stepped read (since=) under fast drops it but keeps the cursor line, and the "
          "non-fast stepped read still pays it — the lesson once, the data every poll",
          "Kinds " in first8 and "Kinds " not in step8 and f"Newest is #{maxid}:" in step8
          and "Kinds " in slowstep8,
          f"first={'Kinds ' in first8} step={'Kinds ' in step8} slowstep={'Kinds ' in slowstep8}")

    # -- 9. the meter folds workers idle over an hour out, and names them in the tail --
    print(".. check 9", flush=True)
    w6 = fresh_worker()
    with net.store.tx() as db:                  # a worker whose last row anywhere is two hours old
        db.execute("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,'x',?)",
                   (fn("BIG_FN")["project_id"], w6.id, "release", time.time() - 7200))
    fast9 = net.fleet_stats("board")
    net.fast = False
    slow9 = net.fleet_stats("board")
    net.fast = True
    check("under the fast preset the meter folds the idle-over-an-hour worker out of the line "
          "list and says so in one tail line (with the name), while the non-fast meter keeps "
          "every line — a fresh fleet day reads short, a full audit reads long",
          f"- {w6.name}: " not in fast9 and "folded out of this meter under the fast preset" in fast9
          and w6.name in fast9 and "- w0: " in fast9
          and f"- {w6.name}: " in slow9 and "folded out of this meter" not in slow9,
          f"fast has idle line: {f'- {w6.name}: ' in fast9} slow has it: {f'- {w6.name}: ' in slow9}")

    # -- 10. the polls' explainers shrink to one line, and the rows stay --
    print(".. check 10", flush=True)
    mine10 = net.my_claims(w1, "board")
    board10 = net.list_claims("board")
    net.fast = False
    slow_mine10 = net.my_claims(w1, "board")
    slow_board10 = net.list_claims("board")
    net.fast = True
    check("under the fast preset my_claims drops its renewal lesson (the row is the row) and "
          "list_claims swaps its paragraph for one parenthesized line, while both keep their "
          "data rows and the non-fast forms answer exactly as before",
          "BIG2_FN" in mine10 and "list_claims() shows the whole board." not in mine10
          and "(a lease renews on every scored compile; near-zero rows are idle, not done)" in board10
          and "claim_function never hands out a held function." not in board10
          and "- BIG_FN" in board10
          and "list_claims() shows the whole board." in slow_mine10
          and "claim_function never hands out a held function." in slow_board10,
          f"mine lesson gone: {'list_claims() shows the whole board.' not in mine10} "
          f"board short form: {'near-zero rows are idle, not done' in board10} "
          f"board rows: {'- BIG_FN' in board10}")

    # -- 11. project_info: the badge always, the kickoff digest under fast --
    print(".. check 11", flush=True)
    net.fast = False
    slow11 = tools.project_info(net, "board")
    net.fast = True
    fast11 = tools.project_info(net, "board")
    check("the badge Boris asked for reads on every project_info (patch set 101 of the package, "
          "fast or not), and the fast preset adds the kickoff digest — the claims board's count "
          "and the feed's cursor in the answer a chat starts with — where the non-fast answer "
          "says nothing of it",
          "Served by patch set 101 of the decomp-vibe package." in slow11  # J54 bumps the badge (J46 pinned 89)
          and "Served by patch set 101 of the decomp-vibe package." in fast11
          and "Right now " not in slow11
          and "claim(s) held by 3 worker(s) (list_claims lays them out) and the feed's newest row is #" in fast11
          and "reads only what lands after it." in fast11,
          f"badge in slow: {'Served by patch set 101' in slow11} digest in fast: "
          f"{'(list_claims lays them out)' in fast11}")

    # -- 12. the wiring is complete, and the roster is untouched --
    print(".. check 12", flush=True)
    root = Path(decompnet.__file__).parent
    net_src = Path(netmod.__file__).read_text(encoding="utf-8")
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    bsrc = (root / "app" / "engine" / "briefs.py").read_text(encoding="utf-8")
    tools_src = (root / "app" / "tools.py").read_text(encoding="utf-8")
    sup_src = (root / "app" / "support.py").read_text(encoding="utf-8")
    st_src = (root / "app" / "routes" / "state.py").read_text(encoding="utf-8")
    js_src = (root / "app" / "static" / "js" / "base.js").read_text(encoding="utf-8")
    md_src = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("every surface has its call site (the constants, the class gate, the push-back's fast "
          "half, the mixin threading full, build_mcp reading fastp, the fast digest, the badge's "
          "three wiring points, the guide's section) and the roster stands at what it was",
          "FAST_ASM = 40" in net_src and "FAST_IDLE = 3600.0" in net_src
          and "    fast = False" in net_src
          and 'getattr(self, "fast", False)' in jsrc
          and "full=full)  # J13: VIEW reads pass full through" in bsrc
          and "net.fast = fastp(settings)" in tools_src
          and "from .support import fastp, lanes" in tools_src
          and "def fastp(" in sup_src
          and "from ..patchset import PATCH_LEVEL" in st_src
          and '"patch_set": PATCH_LEVEL' in st_src
          and "· patch ${S.st.patch_set}" in js_src
          and "## The fast preset" in md_src
          and patchset.PATCH_LEVEL == 101  # J45 bumps the badge the corner badge shows (J44 pinned 87)
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} "
          f"level={patchset.PATCH_LEVEL}")

    print(f"\nJ13: {PASS} passed, {FAIL} failed", flush=True)
    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
