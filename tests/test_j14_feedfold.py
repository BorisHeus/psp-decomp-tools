#!/usr/bin/env python3
"""J14 (the fast preset's second wave: the feed folds, decomp-vibe-feedfold.patch) tests, cut
from the live feed's own arithmetic again: with the fleet actually riding the preset (12 claims
held at 12 workers, give-backs landing every few minutes), the next waste was the repetition
INSIDE one answer — the push-back guard turning every give-back into TWO feed rows, a sweep
freeing a fleet's leases in one pass blinding the events window behind ~270 'expired' rows, judge
markers carrying their whole teaching sentence twice a minute, a my_claims that taught the
feed law on every one of eight feed lines and the renewal law on every row, a list_claims
whose tails repeated the whole marker plus the scoring law again, a 16 KB project_info naming
every open suggestion and every check at kickoff, a claim brief that shipped the whole
best-attempt draft under the asm cap, and a release answer still teaching. The patch ships ten
upgrades behind the one gate the preset already reads (the settings key "fast"): the folded
event rows, the fast marker helper (events, the tails and the brief's judge line all read the
facts), the tails' one-law lines, the my_claims rows and feeds dedup, the waits tag's facts, the
project_info caps (first three suggestions, first five checks, pointers for the rest), the
best-attempt slice (FAST_ASM lines and one get_function pointer), the one-line release confirm —
all render-side, the store keeps every row, and every check below keeps the non-fast form
beside the fast one.

Run: python3 tests/test_j14_feedfold.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j14_feedfold.py   # explicit source tree"""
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
    print("J14 (the fast preset's second wave: the feed folds, one answer teaches its law once)")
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
    from decompnet import network as netmod  # noqa: E402  (FAST_ASM/FAST_MARKER_TAILS live here)
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS = PASS + (1 if ok else 0)
        FAIL = FAIL + (0 if ok else 1)
        return ok

    B192 = "mwccpsp-3.0.1-b192"
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    workers = 0

    def fresh_worker():        # the fleet's law: one claim per worker, so a fresh one each time (w0 first)
        nonlocal workers
        name = f"w{workers}"
        workers += 1
        return net.authenticate(net.register_agent(name, "Boris"))

    CFG = json.dumps({"platform": "psp", "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN",
                                                 "size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    now = time.time()

    # the live feed's own marker sentence, captured word for word from the board's reads
    MARK_WAIT = ("range check #497 waits without a task (its neighbours ran out, PSP GCC 3.3.3 (SDK 1.3.1) -O2 "
                 "-G0 over 0x880B000-0x880E000): its span still fronts the queue's next claim, and a match "
                 "inside it weighs it")
    MARK_STARS = ("range check #970 stars func_0880A7E8 as its next test - claiming it (a match inside its lease) "
                  "or a claim-free try_compiler on it settles the check (CodeWarrior PSP 3.0.1 b219 -O0 "
                  "-sdatathreshold 0 over 0xD00A75C-0xD00A8F8)")

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        names = {"MINE_FN": (0x0880C000, 60), "NEED_FN": (0x0880D000, 30), "WAITER_FN": (0x0880E000, 30),
                 "WAITON_FN": (0x0880F000, 30), "WAITON2_FN": (0x0880F100, 30), "BEST_FN": (0x08810000, 60),
                 "SUG_FN": (0x08811000, 20), "PUSH_FN": (0x08812000, 20), "REL_FN": (0x08813000, 20),
                 "SLOW_FN": (0x08814000, 20)}
        names.update({f"SWEEP_F{i}": (0x08820000 + i * 0x100, 15) for i in range(1, 9)})
        names["SWEEP_SOLO"] = (0x08830000, 15)
        for name, (vram, n) in names.items():
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))
        need = db.execute("SELECT id FROM functions WHERE name='NEED_FN' AND project_id=?", (pid,)).fetchone()["id"]
        wr = db.execute("SELECT id FROM functions WHERE name='WAITER_FN' AND project_id=?", (pid,)).fetchone()["id"]
        won = db.execute("SELECT id FROM functions WHERE name='WAITON_FN' AND project_id=?", (pid,)).fetchone()["id"]
        won2 = db.execute("SELECT id FROM functions WHERE name='WAITON2_FN' AND project_id=?", (pid,)).fetchone()["id"]
        db.execute("INSERT INTO waits(function_id,needs_id) VALUES(?,?)", (wr, need))    # a held waiter
        db.execute("INSERT INTO waits(function_id,needs_id) VALUES(?,?)", (won2, won))  # a held unlock

    def fn(name):
        return net._function(name, "board")

    # the board: five open suggestions and six checks in flight (two of them span MINE_FN)
    def sug(sid, t):
        return {"id": sid, "text": "use another setup", "toolchain": None, "flags": [], "ranges": [],
                "agents": [], "check": None, "status": "open", "function": "SUG_FN", "t": t}

    def rcheck(cid, toolchain, flags, spans, status, evidence, t):
        return {"id": cid, "suggestion": None, "toolchain": toolchain, "flags": flags, "origin": None,
                "spans": spans, "tasks": [], "status": status, "evidence": evidence,
                "given_up": [], "range": None, "t": t}

    net._update_cfg("board", lambda cfg: cfg.update({
        "suggestions": [sug(3, now - 900), sug(4, now - 800), sug(5, now - 700), sug(6, now - 600), sug(7, now - 500)],
        "range_checks": [
            rcheck(15, B192, ["-O0"], [[0x0880C000, 0x0880C100]], "checking", {str(0x0880C123): "confirmed"}, now - 500),
            rcheck(17, B192, ["-O2"], [[0x0880C000, 0x0880C100]], "waiting", {}, now - 400),
            rcheck(21, B192, ["-O0"], [[0x08840000, 0x08841000]], "waiting", {}, now - 300),
            rcheck(22, B192, ["-O0"], [[0x08850000, 0x08851000]], "waiting", {}, now - 200),
            rcheck(23, B192, ["-O0"], [[0x08860000, 0x08861000]], "waiting", {}, now - 100),
            rcheck(24, B192, ["-O0"], [[0x08870000, 0x08871000]], "waiting", {}, now - 50),
        ]}))

    def compile_(w, name, tag):
        with net.store.tx() as db:              # one scored compile inside the lease
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at) "
                        "VALUES(?,?,?,?,1,?,?)", (fn(name)["id"], w.id, 500, 1, tag, time.time()))

    w0 = fresh_worker()
    with net.store.tx() as db:                 # BEST_FN carries a 60-line best attempt (a real one's draft)
        db.execute("UPDATE functions SET best_source=?, best_score=500, best_agent_id=?, attempts=1 "
                   "WHERE id=?", ("\n".join(f"int v{i:02d} = {i};" for i in range(60)) + "\n", w0.id, fn("BEST_FN")["id"]))
    with net.store.tx() as db:                 # the judge marker, exactly as the board stores it
        net._event(db, pid, None, "compiler", MARK_WAIT)
    net.fast = True                            # the whole fixture rides the preset, as a chat seat reads it
    hold = {"MINE_FN": w0}
    net.claim(w0, "board", "MINE_FN")
    for name in ("WAITER_FN", "WAITON_FN", "BEST_FN", "REL_FN", "SLOW_FN"):
        w = fresh_worker()
        hold[name] = w
        net.claim(w, "board", name)

    # -- 1. _fast_marker: the two live marker forms read as their facts, anything else passes through --
    print(".. check 1", flush=True)
    check("the marker helper folds the live wait form to its facts (which check, what compiler, what "
          "span; the teaching tail drops) and the backlog form to its parenthetical, leaving unknown "
          "strings untouched",
          netmod._fast_marker(MARK_WAIT) == ("range check #497 waits without a task (its neighbours ran out, "
                                             "PSP GCC 3.3.3 (SDK 1.3.1) -O2 -G0 over 0x880B000-0x880E000)")
          and netmod._fast_marker(MARK_STARS) == ("range check #970 stars func_0880A7E8 as its next test "
                                                  "(CodeWarrior PSP 3.0.1 b219 -O0 -sdatathreshold 0 "
                                                  "over 0xD00A75C-0xD00A8F8)")
          and netmod._fast_marker("not a marker at all") == "not a marker at all"
          and netmod.FAST_MARKER_TAILS[0].startswith(" - claiming it (a match inside its lease)"),
          f"wait={netmod._fast_marker(MARK_WAIT)!r}")

    # -- 2. the give-back the guard pushed once reads once, tagged with its push --
    print(".. check 2", flush=True)
    w6 = fresh_worker()
    net.claim(w6, "board", "PUSH_FN")
    net.release_function(w6, "PUSH_FN", "no compile yet", "board")   # untried: the guard pushes back (J13's law)
    compile_(w6, "PUSH_FN", "int a;")
    net.release_function(w6, "PUSH_FN", "tried now", "board")        # tried: it goes through (J13's law)
    ev_fast2 = net.events("board", limit=200)
    net.fast = False
    ev_slow2 = net.events("board", limit=200)
    net.fast = True
    check("under the fast preset the push and its release read as ONE tag line (the push row folds, "
          "the release carries '(pushed back first)'), while the non-fast feed keeps both rows exactly "
          "as they happened",
          "PUSH_FN (pushed back first)" in ev_fast2 and "release_pushed by w6" not in ev_fast2
          and ev_fast2.count("PUSH_FN") >= 1
          and "release_pushed by w6" in ev_slow2 and "(pushed back first)" not in ev_slow2
          and ev_slow2.count("PUSH_FN") >= 2,
          f"folded={'(pushed back first)' in ev_fast2} slow_push={'release_pushed by w6' in ev_slow2}")

    # -- 3. a sweep's flood reads as one counted line; a lone expiry stays a row --
    print(".. check 3", flush=True)
    sweepers = [fresh_worker() for _ in range(8)]
    with net.store.tx() as db:
        for i, w in enumerate(sweepers, 1):
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) VALUES(?,?,?,?)",
                       (fn(f"SWEEP_F{i}")["id"], w.id, now - 4000, now - 3000))   # already-expired leases
    board_fast = net.list_claims("board")    # this read's sweep frees all eight (the tails land in check 4)
    ev_fast3 = net.events("board", limit=200)
    wA = fresh_worker()
    net.claim(wA, "board", "SWEEP_SOLO")
    with net.store.tx() as db:
        db.execute("UPDATE claims SET expires_at=? WHERE function_id=?", (now - 5, fn("SWEEP_SOLO")["id"]))
    net.fast = False
    board_slow = net.list_claims("board")     # a non-fast read sweeps the one (its tails land in check 4)
    ev_slow3 = net.events("board", limit=200)
    net.fast = True
    ev_lone = net.events("board", limit=200)
    check("a run of expired rows folds under the fast preset to ONE counted line (eight leases, the "
          "first six named and a count, the fold tagged with its row span), a lone expiry stays its own "
          "row there, and the non-fast feed keeps every lease its own row",
          "the sweep freed 8 lease(s) here" in ev_fast3 and "(+2 more)" in ev_fast3
          and ev_fast3.count(" expired by ") == 0
          and "the sweep freed 1 lease(s) here" not in ev_lone                # a lone row never folds
          and ev_lone.count(" expired by ") == 1                             # only SWEEP_SOLO's row
          and "SWEEP_SOLO" in ev_lone
          and ev_slow3.count(" expired by ") == 9,
          f"fold={'the sweep freed 8 lease(s) here' in ev_fast3} lone={ev_lone.count(' expired by ')} "
          f"slow_rows={ev_slow3.count(' expired by ')}")

    # -- 4. the board's tails carry the facts, not the law again --
    print(".. check 4", flush=True)
    check("the fast list_claims says '(claimable again)' and '(history() re-anchors)' where the "
          "non-fast board repeats the whole sweep sentence and the judge line's scoring law again "
          "(the marker still folds to its facts under the preset)",
          "this read's sweep expired 8 lease(s)" in board_fast and " (claimable again)" in board_fast
          and "expired unanswered" not in board_fast
          and "- the judge last transmuted" in board_fast and "(history() re-anchors)" in board_fast
          and "scores earned before it are leads, not verdicts" not in board_fast
          and "its span still fronts" not in board_fast
          and "this read's sweep expired 1 lease(s)" in board_slow
          and " — expired unanswered, those functions are claimable again" in board_slow
          and "scores earned before it are leads, not verdicts" in board_slow
          and "its span still fronts" in board_slow,
          f"fast_sweep={'(claimable again)' in board_fast} fast_judge={'(history() re-anchors)' in board_fast}")

    # -- 5. the rows lose their per-row renewal law; the rows themselves stay --
    print(".. check 5", flush=True)
    mine_fast = net.my_claims(w0, "board")
    net.fast = False
    mine_slow = net.my_claims(w0, "board")
    net.fast = True
    check("under the fast preset a my_claims row states the fact (lease left, claimed age) without the "
          "renewal law riding every row, while the non-fast read keeps teaching it per row",
          "MINE_FN" in mine_fast and "every scored compile renews it" not in mine_fast
          and "(claimed " in mine_fast
          and "MINE_FN" in mine_slow and "every scored compile renews it" in mine_slow,
          f"fast={mine_fast[:600]!r}")

    # -- 6. the feeds keep their counts, print the law once --
    print(".. check 6", flush=True)
    check("the fast feed lines carry the verdict counts and the weighing age (one parenthetical each), "
          "and ONE shared line under the list carries the law; the non-fast read keeps the law on "
          "every line as it always did",
          "MINE_FN feeds range check #15 (1 verdict(s) banked, weighed" in mine_fast
          and "MINE_FN feeds range check #17" in mine_fast
          and "a match inside your lease weighs it, and try_compiler probes feed it too" in mine_fast
          and mine_fast.count("a match inside your lease weighs it") == 1
          and "a match inside your lease weighs it, and try_compiler probes feed it too" in mine_slow
          and mine_slow.count("a match inside your lease weighs it") >= 2,
          f"fast15={'(1 verdict(s) banked, weighed' in mine_fast} law_count={mine_fast.count('a match inside your lease weighs it')}")

    # -- 7. a waits tag says the fact and the road, no sentence --
    print(".. check 7", flush=True)
    mine_w1 = net.my_claims(hold["WAITER_FN"], "board")
    mine_w2 = net.my_claims(hold["WAITON_FN"], "board")
    net.fast = False
    mine_w1_slow = net.my_claims(hold["WAITER_FN"], "board")
    net.fast = True
    check("the fast waits tag names what it waits for and the road in (one parenthetical), and the "
          "leverage side keeps just the count and the waiter's name, while the non-fast tag teaches "
          "the whole clause as before",
          "waits until NEED_FN matches (claim_function(function=\"NEED_FN\"))" in mine_w1
          and "bank a best here" not in mine_w1
          and "1 function(s) wait on it (WAITON2_FN, ...)" in mine_w2
          and "unblocks them" not in mine_w2
          and "bank a best here or take the real road" in mine_w1_slow,
          f"fast_wait={'claim_function(function=' in mine_w1} fast_lever={'wait on it (WAITON2_FN' in mine_w2}")

    # -- 8. project_info caps the lists and points to decisions(); the counts stay honest --
    print(".. check 8", flush=True)
    info_fast = tools.project_info(net, "board")
    net.fast = False
    info_slow = tools.project_info(net, "board")
    net.fast = True
    check("the fast kickoff names the first three suggestions and the first five checks with a "
          "'(+N more: decisions()...)' pointer each, the board-count paragraph keeps the true totals "
          "both ways, and the non-fast answer lists everything as before",
          "(+2 more: decisions() lays the rest out)" in info_fast
          and "(+1 more: decisions() lays the rest out)" in info_fast
          and "\n- #24" not in info_fast and info_fast.count("\n- (setup)") == 3
          and "holds 5 open suggestion(s) and 6 range check(s) in flight" in info_fast
          and "\n- #24" in info_slow and info_slow.count("\n- (setup)") == 5
          and "(+1 more: decisions" not in info_slow and "(+2 more: decisions" not in info_slow
          and "holds 5 open suggestion(s) and 6 range check(s) in flight" in info_slow,
          f"fast_sug={info_fast.count(chr(10) + '- (setup)')} slow_sug={info_slow.count(chr(10) + '- (setup)')}")

    # -- 9. the best attempt rides the asm slice's law: FAST_ASM lines and one pointer --
    print(".. check 9", flush=True)
    net.fast = True
    brief9 = net.claim(hold["BEST_FN"], "board", "BEST_FN")
    view9 = net.get_function("BEST_FN", "board", hold["BEST_FN"])
    net.fast = False
    brief9_slow = net.claim(hold["BEST_FN"], "board", "BEST_FN")
    net.fast = True
    check("the fast claim brief carries the first 40 lines of the best attempt and one pointer to "
          "get_function (which prints it whole under the preset too), and the non-fast brief ships "
          "the draft in full as always",
          "int v39 " in brief9 and "int v40 " not in brief9
          and "+20 more line(s): the fast preset cuts the draft here" in brief9
          and 'get_function("BEST_FN") prints it whole' in brief9
          and "int v59 " in view9 and "cuts the draft here" not in view9
          and "int v59 " in brief9_slow,
          f"fast_v40={'int v40 ' in brief9} view_v59={'int v59 ' in view9}")

    # -- 10. the give-back confirms in one line under the preset --
    print(".. check 10", flush=True)
    wR = hold["REL_FN"]
    compile_(wR, "REL_FN", "int r;")
    ans_fast = net.release_function(wR, "REL_FN", "done here", "board")
    net.fast = False
    wS = hold["SLOW_FN"]
    compile_(wS, "SLOW_FN", "int s;")
    net.release_function(wS, "SLOW_FN", "done", "board")           # the guard's first ask, as ever off-preset
    ans_slow = net.release_function(wS, "SLOW_FN", "done again", "board")
    net.fast = True
    check("the fast release confirms in one line (what was saved, the next move), while the non-fast "
          "answer still teaches the hand-back and needs its two asks",
          "Released REL_FN; best attempt and notes saved." in ans_fast
          and "claim_function() for a new one." in ans_fast
          and "so the next agent starts where you left off" not in ans_fast
          and "Released SLOW_FN. Your best attempt and notes are saved so the next agent starts where "
          "you left off." in ans_slow,
          f"fast={'Released REL_FN; best attempt and notes saved.' in ans_fast}")

    # -- 11. the cursor line and the roster of pins: everything still wired --
    print(".. check 11", flush=True)
    root = Path(decompnet.__file__).parent
    net_src = Path(netmod.__file__).read_text(encoding="utf-8")
    tools_src = (root / "app" / "tools.py").read_text(encoding="utf-8")
    st_src = (root / "app" / "routes" / "state.py").read_text(encoding="utf-8")
    md_src = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("every fold has its site (the constants, the helper, the folded renderer with its three "
          "folds, the tails, the rows, the feeds footer, the waits tag, the caps, the slice, the "
          "one-liner) and the guide teaches the second wave",
          "FAST_MARKER_TAILS = (" in net_src and "def _fast_marker(" in net_src
          and "def _fast_rows(" in net_src
          and '" (pushed back first)"' in net_src
          and "the sweep freed" in net_src
          and "(history() re-anchors)" in net_src
          and "(each check: a match inside your lease weighs it" in net_src
          and "prints it whole" in net_src
          and "Released {fn['name']}; best attempt and notes saved." in net_src
          and "open_[:3]" in tools_src and "checks[:5]" in tools_src
          and "(+{len(open_) - len(show)} more: decisions() lays the rest out)" in tools_src
          and "(+{len(checks) - len(showc)} more: decisions() lays the rest out)" in tools_src
          and "second wave" in md_src
          and "Newest is #" in net.events("board"),
          "see detail lines; every site checked by substring")

    # -- 12. the badge and the roster: patch set 101, nothing else moved --
    print(".. check 12", flush=True)
    check("the badge Boris reads in the corner now says patch set 101 every way it is served, and the "
          "roster stands at what it was (no new tools, no new groups)",
          patchset.PATCH_LEVEL == 101  # J54 bumps the badge (J46 pinned 89)
          and "Served by patch set 101 of the decomp-vibe package." in info_fast
          and '"patch_set": PATCH_LEVEL' in st_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    print(f"\nJ14: {PASS} passed, {FAIL} failed", flush=True)
    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
