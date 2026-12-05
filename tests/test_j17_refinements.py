#!/usr/bin/env python3
"""J17 (forty refinements, decomp-vibe-refinements.patch) tests, cut from the live board's own reads:
Boris asked for "a round 40 changes regarding all fields you deem necessary" after patch 59 pushed the
verdicts. The live board that round read: a project_info 53 KB long (its ranges, suggestions and checks
listed unbounded, words cut mid-word — «…psp-», «…d — 1 agent(s) agree»); twin checks over one range
already sitting on the board from before J16's propose() dedupe (#455/#472 over 0x8810400-0x8811400,
five more pairs); near-twin suggestions saying one fix in different words (#82/#86) so no merge fired;
bare "compiler:" events with no detail (the old build's rows); starvations the star event repeated as
sentences around two facts; and waits whose no-task state never reached the board digest. These tests
drive the REAL paths on a real engine (the j8/j16 harness), synchronous weighs, the e-suite's judge
stub, storing checks straight into the board's settings the way the app's own rows read, and pinning
every changed receipt byte-for-byte where it matters.

Run: python3 tests/test_j17_refinements.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j17_refinements.py   # explicit source tree"""
import json
import logging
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
    print("J17 (the forty refinements: bounded reads, twins folded, both tenses told straight)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.engine", "decompnet.app.tools",
                    "decompnet.app.patchset", "decompnet.app.knowledge", "decompnet.app.rangecheck"):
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
    from decompnet.network import _clip, _fast_marker  # noqa: E402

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
                                        ("NEIGH1", 0x0880A600, 0x100, 80), ("NEIGH2", 0x0880A800, 0x100, 80),
                                        ("SPAN_FN", 0x0880C000, 0x100, 60), ("PROBE_FN", 0x0880E000, 0x100, 70)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                        "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, insns))
    R = {r["name"]: r["vram"] for r in net.store.all("SELECT name, vram FROM functions WHERE project_id=?", pid)}

    cfgset = net._update_cfg

    def put(checks):
        cfgset("board", lambda cfg: cfg.__setitem__("range_checks", checks))

    def stored():
        return {c["id"]: c for c in json.loads(net._project("board")["config"])["range_checks"]}

    def put_suggestions(rows):
        cfgset("board", lambda cfg: cfg.__setitem__("suggestions", rows))

    def suggestions():
        return json.loads(net._project("board")["config"])["suggestions"]

    def put_ranges(rows):
        cfgset("board", lambda cfg: cfg.__setitem__("compiler_ranges", rows))

    class D:
        def __init__(self, score, percent):
            self.score, self.percent = score, percent

        def render(self, context=0, max_rows=0):
            return "ROWS"

    compiles: list = []
    _MATCH_LABEL: set = set()   # matches the checked label (and ONLY the label: today's judge refutes it)

    def judge(proj, fn, tc, flags, source):
        compiles.append((fn["name"], tc))
        if fn["name"] in _MATCH_LABEL and tc == B192:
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

    # -- 1. a board row clips at a word, never mid-word; empty reads empty, short reads itself -- -- --
    print(".. check 1", flush=True)
    check("the clip helper cuts at a word boundary with an honest ellipsis, passes short text through "
          "whole, and renders nothing as nothing",
          _clip("alpha beta gamma", 50) == "alpha beta gamma"
          and _clip("alpha beta gamma", 10) == "alpha beta…"
          and _clip("aaaa bbbb cccc", 8) == "aaaa…"
          and _clip(None, 40) == "" and _clip("", 40) == "",
          f"a={_clip('alpha beta gamma', 10)!r} b={_clip('aaaa bbbb cccc', 8)!r}")

    # -- 2. a different wording of the same ground gets named, not twinned -- -- -- -- -- -- -- -- -- --
    print(".. check 2", flush=True)
    put_suggestions([])
    a2 = net.suggest(fresh_worker(), "board",
                     "the duel overlay pack wants tighter sdatathreshold handling in its loader")
    b2 = net.suggest(fresh_worker(), "board",
                     "the duel overlay pack wants tighter sdatathreshold handling in the deck builder")
    rows2 = suggestions()
    check("a near-twin (same first eight words, different wording) never merges — the words differ — "
          "but the receipt names the row that covers the same ground and points both at the board",
          len(rows2) == 2
          and "looks like the same ground in different words: decisions() shows both, and agreeing "
              "with either counts the same" in b2
          and f"Suggestion #{rows2[0]['id']} looks like the same ground" in b2,
          f"a2={a2!r} b2={b2!r} rows={rows2}")

    # -- 3. the digest names the ground on BOTH rows: the newer points at the older, and back -- -- --
    print(".. check 3", flush=True)
    dec3 = net.decisions("board")
    ids3 = [s["id"] for s in rows2]
    check("decisions() carries the same-ground pointer both ways (the newer row names its elder, the "
          "elder says who filed the same ground after it)",
          f"same ground as suggestion #{ids3[0]}: agreeing with either counts the same" in dec3
          and f"suggestion #{ids3[1]} later filed the same ground" in dec3,
          f"dec={dec3[:400]!r}")

    # -- 4. the digest carries its own counts on the title, not only in its rows -- -- -- -- -- -- -- --
    print(".. check 4", flush=True)
    put([row(id=10)])
    d4 = net.decisions_digest("board")
    n_sug = sum(1 for r in d4["rows"] if r["kind"] == "suggestion")
    n_chk = sum(1 for r in d4["rows"] if r["kind"] == "check")
    tail4 = f" — {n_sug} suggestion(s), {n_chk} check(s) in flight"
    check("decisions() opens with how much is on it: the counts ride the title, so a user holding "
          "forty rows reads three and knows the board is bigger",
          tail4 in net.decisions("board"),
          f"tail={tail4!r}")

    # -- 5. the burn list keeps ranking three, and says how long the queue runs behind them -- -- ---
    print(".. check 5", flush=True)
    checks5 = [row(id=i, t=float(i)) for i in range(1, 14)]   # thirteen waiting checks, the pin's board
    checks5[0]["evidence"] = {str(R["CONF1"]): "confirmed", str(R["CONF2"]): "confirmed"}
    checks5[1]["no_task"] = True
    put(checks5)
    dec5 = net.decisions("board")
    check("the burn list ranks its three oldest (the ready one says the next weigh settles it without "
          "compiles), counts the ten behind them, and the wait with no task says so on its row",
          "two banked confirmations settle it on the next weigh, no compiles needed" in dec5
          and "+10 more open range check(s) behind these three, oldest first in the rows above: every "
              "one settles the same two claim-free ways" in dec5
          and "it waits without a task: the user decides it, or a claim inside its span weighs it" in dec5,
          f"dec={[l for l in dec5.splitlines() if 'burn' in l or 'check #2' in l or 'behind' in l]}")

    # -- 6. project_info bounds its board the non-fast way too: rows cap, the pointer counts -- -- --
    print(".. check 6", flush=True)
    sugg6 = [{"id": i, "text": f"distinct hunch number {i} about the code", "toolchain": None,
              "flags": [], "ranges": [], "agents": [f"agent{i}"], "check": None, "status": "open",
              "t": float(i)} for i in range(1, 13)]
    put_suggestions(sugg6)
    info6 = tools.project_info(net, "board")
    sug_rows6 = sum(1 for l in info6.splitlines() if l.startswith("- (setup) "))
    chk_rows6 = sum(1 for l in info6.splitlines() if l.startswith("- #") and " mwccpsp" in l)
    check("the non-fast kickoff caps at ten suggestions and twelve checks with the board's own pointer "
          "counting what it folded (fifty rows made project_info the fleet's biggest read)",
          sug_rows6 == 10 and chk_rows6 == 12
          and "(+2 more: decisions() lays the rest out)" in info6
          and "(+1 more: decisions() lays the rest out)" in info6,
          f"sug={sug_rows6} chk={chk_rows6}")

    # -- 7. project_info bounds the compiler map's listing too, and names the read that lays it out ---
    print(".. check 7", flush=True)
    put_ranges([{"start": R["CONF1"] + i * 0x1000, "end": R["CONF1"] + i * 0x1000 + 0x800,
                 "toolchain": B192, "flags": ["-O0"]} for i in range(13)])
    info7 = tools.project_info(net, "board")
    range_rows7 = sum(1 for l in info7.splitlines() if "mwccpsp-3.0.1-b192 -O0" in l)
    check("a map with more ranges than the eye follows caps at twelve lines, and the pointer names the "
          "call that lays every one out",
          range_rows7 == 12
          and "(+1 more ranges: compiler_map(check_ranges=true) lays every one out)" in info7,
          f"rows={range_rows7}")

    # -- 8. the fast preset keeps the same law at its own sizes (three and five, pointers counting) ---
    print(".. check 8", flush=True)
    net.fast = True
    info8 = tools.project_info(net, "board")
    net.fast = False
    sug_rows8 = sum(1 for l in info8.splitlines() if l.startswith("- (setup) "))
    chk_rows8 = sum(1 for l in info8.splitlines() if l.startswith("- #") and " mwccpsp" in l)
    check("the fast kickoff caps at three suggestions and five checks, its pointers counting the rest",
          sug_rows8 == 3 and chk_rows8 == 5
          and "(+9 more: decisions() lays the rest out)" in info8
          and "(+8 more: decisions() lays the rest out)" in info8,
          f"sug={sug_rows8} chk={chk_rows8}")

    # -- 9. a claim: the lease close to gone reads as expiring, and the fed line carries the check state --
    print(".. check 9", flush=True)
    put_suggestions([])
    put_ranges([])
    put([row(id=40, spans=[[R["CONF1"] - 0x80, R["CONF2"] + 0x80]])])
    w9 = fresh_worker()
    net.claim(w9, "board", "CONF1", "easiest")
    with net.store.tx() as db:
        db.execute("UPDATE claims SET expires_at = strftime('%s','now') + 120 "
                   "WHERE function_id = (SELECT id FROM functions WHERE project_id=? AND name='CONF1')", (pid,))
    mine9 = net.my_claims(w9, "board")
    board9 = net.list_claims("board")
    fed9 = [l for l in mine9.splitlines() if "feeds range check #40" in l]
    check("a lease under three minutes reads expiring on both boards (list_claims teaches the renewal, "
          "my_claims wears the same flag), and a fed line ends with the check's own state",
          "(expiring: a scored compile renews it, idle means let go)" in board9
          and "(expiring)" in mine9 and len(fed9) == 1 and fed9[0].endswith("(waiting)"),
          f"fed={fed9} mine={[l for l in mine9.splitlines() if 'expiring' in l][:2]}")

    # -- 10. the sweep folds the twins the old board already carries before it weighs anything -- ---
    print(".. check 10", flush=True)
    put_suggestions([{"id": 70, "text": "b192 for the loader block", "toolchain": B192, "flags": ["-O0"],
                      "ranges": [[R["CONF1"] - 0x200, R["CONF2"] + 0x100]], "agents": ["w1"], "check":
                      "range check #21: the same proposal from elsewhere", "status": "open", "t": 1.0}])
    t10 = [[R["CONF1"] - 0x200, R["CONF2"] + 0x100]]
    keep10 = row(id=20, suggestion=70, spans=t10, t=1.0, evidence={str(R["CONF1"]): "confirmed"})
    twin10 = row(id=21, suggestion=70, spans=t10, t=2.0, evidence={str(R["CONF2"]): "confirmed"})
    put([keep10, twin10])
    compiles.clear()
    records: list = []

    class _H(logging.Handler):
        def emit(self, r):
            records.append(r.getMessage())

    h = _H(level=logging.INFO)
    lg10 = logging.getLogger("decompdecomp")  # rangecheck.py logs under the app's own root
    lg10.addHandler(h)
    lg10.setLevel(logging.INFO)
    try:
        swept10 = net.rangechecks.sweep("board")
    finally:
        lg10.removeHandler(h)
        lg10.setLevel(logging.NOTSET)
    s10, s21 = stored().get(20, {}), stored().get(21, {})
    log10 = records[-1] if records else ""
    sugg10 = suggestions()[0]
    check("the startup sweep merges twin checks over one range (the live board's #455/#472 shape): the "
          "oldest keeps the twin's banked evidence, the twin turns 'merged' with a said pointing at it, "
          "its suggestion re-points, and the keeper's two confirmations settle without one compile",
          swept10 == 1 and not compiles
          and s10.get("status") == "confirmed"
          and s21.get("status") == "merged"
          and s21.get("said") == "merged into range check #20 (same compiler, same range)"
          and sugg10.get("check") in ("range check #20: its twin folded into the one that weighs it",
                                      f"range check #20: {s10.get('said')}")
          and "1 twin(s) merged into the check that already weighs their range" in log10
          and "1 settle on banked verdicts alone, no compiles" in log10,
          f"swept={swept10} s10={s10} s21={s21} sugg={sugg10} log={log10!r}")

    # -- 11. the hint a blocked-out worker reads counts what settles on banked verdicts alone -- -- --
    print(".. check 11", flush=True)
    put([row(id=60, spans=[[R["NEIGH1"], R["NEIGH2"] + 0x100]],
             evidence={str(R["NEIGH1"]): "confirmed", str(R["NEIGH2"]): "confirmed"}),
         row(id=61, spans=[[R["SPAN_FN"], R["SPAN_FN"] + 0x400]], t=3.0)])
    hint11 = net._backlog_hint(net._project("board"))
    check("the backlog hint says how many of the open checks settle with no compile at all (the sweep's "
          "free wins, named where a blocked-out worker looks)",
          "2 range check(s) still weigh" in hint11
          and "1 of them can settle on banked verdicts alone (the sweep or your probe tips them over)" in hint11,
          f"hint={hint11[:300]!r}")

    # -- 12. the meters carry the tail: fleet_stats counts the background checks -- -- -- -- -- -- -- --
    print(".. check 12", flush=True)
    fs12 = net.fleet_stats("board")
    check("fleet_stats closes with the background's own count (the oldest check's wait included), so "
          "the deck reads one meter and knows what still weighs",
          "2 range check(s) still weigh in the background: the oldest, #60, has waited since" in fs12
          and "decisions() ranks them all by age" in fs12,
          f"fs={[l for l in fs12.splitlines() if 'still weigh' in l]}")

    # -- 13. an already-confirmed range reads in hex, not the tuple's Python repr -- -- -- -- -- -- -- -
    print(".. check 13", flush=True)
    put([row(id=50, status="confirmed", range=[R["SPAN_FN"], R["SPAN_FN"] + 0x400],
             said="confirmed by 2 functions", spans=[[R["SPAN_FN"], R["SPAN_FN"] + 0x400]])])
    put_suggestions([{"id": 71, "text": "b192 again from elsewhere", "toolchain": B192, "flags": ["-O0"],
                      "ranges": [[R["SPAN_FN"], R["SPAN_FN"] + 0x400]], "agents": [], "check": None,
                      "status": "open", "t": 3.0}])
    out13 = net.rangechecks.propose(net._project("board"), suggestions()[0], "CONF1", B192, ["-O0"],
                                    [[R["SPAN_FN"], R["SPAN_FN"] + 0x400]])
    check("the confirmed-twin receipt renders the range as the operator reads it on every other surface",
          f"already confirmed this range (0x{R['SPAN_FN']:X}-0x{R['SPAN_FN'] + 0x400:X}):" in out13
          and "([" not in out13,
          f"out={out13!r}")

    # -- 14. a match inside a check's span names the weigh that runs on it now -- -- -- -- -- -- -- -- -
    print(".. check 14", flush=True)
    put([row(id=51, spans=[[R["SPAN_FN"] - 0x80, R["SPAN_FN"] + 0x180]])])
    _MATCH_LABEL.add("SPAN_FN")
    runs: list = []
    _run, net.rangechecks._run = net.rangechecks._run, (lambda slug, wanted: (runs.append(slug), _run(slug, wanted))[1])
    net._judged_attempt = lambda a, f, s, p: {"text": "MATCH-BASE", "score": 0, "matched": True}
    res14 = net.attempt(fresh_worker(), "SPAN_FN", "int x;", "board")
    del net._judged_attempt
    net.rangechecks._run = _run
    _MATCH_LABEL.discard("SPAN_FN")
    check("the match answer's own promise reads true now (the weigh runs on it, not 'reads it'), and "
          "the trigger still schedules the weigh",
          runs == ["board"]
          and "🎯 this match feeds range check #51" in res14["text"]
          and "the weigh runs on it now" in res14["text"],
          f"runs={runs} text={[l for l in res14['text'].splitlines() if 'feeds range check' in l]}")

    # -- 15. the probe's tail tells the same truth: the weigh runs after the probe -- -- -- -- -- -- --
    print(".. check 15", flush=True)
    _MATCH_LABEL.add("PROBE_FN")
    put([row(id=52, spans=[[R["PROBE_FN"] - 0x80, R["PROBE_FN"] + 0x180]])])
    compiles.clear()
    out15 = net.try_compiler(fresh_worker(), "board", "PROBE_FN", B192, flags="-O0", source="int p;")
    _MATCH_LABEL.discard("PROBE_FN")
    check("the probe answer says the weigh runs on it after the probe (the idempotent evidence banks "
          "back to the same row)",
          "🎯 range check #52" in out15 and "the weigh runs on it after the probe" in out15,
          f"out={[l for l in out15.splitlines() if 'range check #52' in l]}")

    # -- 16. judge_info caps the twins over one function and names the board read -- -- -- -- -- -- ---
    print(".. check 16", flush=True)
    put([row(id=60 + i, spans=[[R["SPAN_FN"] - 0x80, R["SPAN_FN"] + 0x180]], t=float(i)) for i in range(7)])
    put_suggestions([{"id": 80 + i, "text": f"set the loader up differently {i}", "toolchain": B192,
                      "flags": ["-O0"], "ranges": [[R["SPAN_FN"] - 0x80, R["SPAN_FN"] + 0x180]],
                      "agents": [], "check": None, "status": "open", "t": float(i)} for i in range(7)])
    ji16 = net.judge_info("board", "SPAN_FN")
    chk16 = sum(1 for l in ji16.splitlines() if l.startswith("- range check #"))
    sug16 = sum(1 for l in ji16.splitlines() if l.startswith("- open suggestion:"))
    check("judge_info keeps six checks and six suggestions over one function (a span can carry a dozen "
          "twins) and its pointers name decisions() both times",
          chk16 == 6 and sug16 == 6
          and "(+1 more check(s) still weigh over it: decisions() ranks them all)" in ji16
          and "(+1 more open suggestion(s) over it: decisions() shows every one)" in ji16,
          f"ji chk={chk16} sug={sug16}")

    # -- 17. knowledge counts its own hidden tail instead of silently dropping proposals -- -- -- -- -
    print(".. check 17", flush=True)
    with net.store.tx() as db:
        for i in range(10):
            db.execute("INSERT INTO knowledge(project_id,text,status,created_at) VALUES(?,?,'proposed',?)",
                       (pid, f"vibration table {i} reads big-endian", float(i)))
    known17 = net.knowledge.for_prompt("board")
    check("for_prompt counts the proposals it caps (eight shown, the tail counted, and its pointer "
          "teaches the honest read: your own wording names the near-twin instead of twinning it)",
          known17.count("- #") == 8
          and "(+2 more open proposal(s), older: share_knowledge with your own wording names the "
              "near-twin if one exists, instead of twinning it)" in known17,
          f"known={known17[-260:]!r}")

    # -- 18. a bare compiler event renders honestly instead of an empty colon row -- -- -- -- -- -- ---
    print(".. check 18", flush=True)
    with net.store.tx() as db:
        db.execute("INSERT INTO events(project_id,kind,detail,created_at) VALUES(?,?,'',?)",
                   (pid, "compiler", 99.0))
    ev18 = net.events("board")
    net.fast = True
    ev18f = net.events("board")
    net.fast = False
    check("an old build's bare row (the live feed's #93280) reads as what it is on both presets: the "
          "placeholder names it, the marker fold never chokes on it",
          "(no detail: an old build filed this row)" in ev18
          and "(no detail: an old build filed this row)" in ev18f,
          f"slow={'no detail' in ev18} fast={'no detail' in ev18f}")

    # -- 19. the fast fold keeps the star's facts and drops the sentence around them -- -- -- -- -- ---
    print(".. check 19", flush=True)
    star19 = (f"range check #9 stars SPAN_FN as its next test - claiming it (a match inside its lease) "
              f"or a claim-free try_compiler on it settles the check (CodeWarrior PSP 3.0.1 b192 -O0 "
              f"over 0x{R['SPAN_FN']:X}-0x{R['SPAN_FN'] + 0x180:X}), which has waited 441h ago with "
              f"2 verdict(s) banked")
    fold19 = _fast_marker(star19)
    check("the star event's starvation clause folds to its facts (waited, and how many banked), not the "
          "J16 sentence around them",
          fold19.endswith("(waited 441h ago, 2 verdict(s) banked)") and ", which has waited" not in fold19,
          f"fold={fold19!r}")

    # -- 20. the wiring is whole and the badge moved: patch set 101, no new tools or groups -- -- -- -- -
    print(".. check 20", flush=True)
    root = Path(decompnet.__file__).parent
    rsrc = (root / "app" / "rangecheck.py").read_text(encoding="utf-8")
    csrc = (root / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    nsrc = (root / "network.py").read_text(encoding="utf-8")
    tsrc = (root / "app" / "tools.py").read_text(encoding="utf-8")
    ksrc = (root / "app" / "knowledge.py").read_text(encoding="utf-8")
    gsrc = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("the forty refinements are wired whole and the roster stands (badge 73, no new tools or groups)",
          patchset.PATCH_LEVEL == 101
          and "_merge_twins" in rsrc and "twin(s) merged into the check that already weighs" in rsrc
          and "checks.sort(key=lambda c:" in rsrc and "evidence first" in rsrc
          and "the weigh runs on it now" in rsrc and "the weigh runs on it after the probe" in rsrc
          and "looks like the same ground in different words" in csrc
          and "same ground as suggestion" in nsrc and "later filed the same ground" in nsrc
          and "it waits without a task: the user decides it" in nsrc
          and "two banked confirmations settle it on the next weigh" in nsrc
          and "can settle on banked verdicts alone" in nsrc
          and "(no detail: an old build filed this row)" in nsrc
          and "still weigh in the background" in nsrc and "(expiring" in nsrc
          and "compiler_map(check_ranges=true)" in tsrc and "_clip(" in tsrc
          and "more open proposal(s), older" in ksrc
          and "A restart never orphans a check mid-story" in gsrc
          and "announces it one time" in gsrc
          and "a match inside a check's span schedules its weigh" in gsrc
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
