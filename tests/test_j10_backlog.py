#!/usr/bin/env python3
"""J10 (the backlog burns first, decomp-vibe-backlog.patch) tests, cut from the board itself —
48 open suggestions (most of them one-agree plain-text twins, because a no-compiler suggestion
NEVER merges as a vote) and 230 waiting range checks (the oldest from a far range nobody
visits) while the workers kept being handed the newest head of the queue. The patch makes the
backlog the queue's own first citizen: _front_ids ranks every lead by the board's age (a row
without its age is older than every row that has one, so the years-old rows front everything)
and the claim queue hands the OLDEST lead out first; a worker with nothing to claim is handed
the oldest waiting check with the claim-free probe recipe; every answer carries its settle-
distance (verdicts banked, since when it weighed, votes on its receipt); suggest() teaches the
fleet to vote receipts instead of filing twins (the actual twin-accretion fix) and counts its
backers out loud; decisions() ends with the burn list (the oldest three, one line each);
my_claims names which checks each held claim feeds; the release closer names the board's
oldest lead; and the guide teaches the whole law. These tests drive the REAL engine — fresh
workers each (the one-claim-per-worker law), real ranked claims, a real decisions() read, the
real verdict paths of try_compiler and attempt with their collaborators stubbed E2-style
(j8's judge and j1's recipe, a real _record), and a real suggest() for the twin-and-votes law.

Run: python3 tests/test_j10_backlog.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j10_backlog.py   # explicit source tree"""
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
    print("J10 (the backlog burns first: oldest lead, settle-distance, votes-not-twins)")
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

    def next_claim():          # the queue's own move: no name — the patch's exact surface
        w = fresh_worker()
        return net.claim_row(w, "board", None, "easiest")["name"], w

    claim_workers: list = []   # check 7 re-claims with SPAN_A's owner (you can't score someone else's claim)

    def board_suggestion(sid, fn, t):
        return {"id": sid, "text": f"{fn} built with another setup", "toolchain": None, "flags": [], "ranges": [],
                "agents": [], "check": None, "status": "open", "function": fn, "t": t}

    def board_check(cid, toolchain, flags, spans, tasks, status, evidence, t):
        return {"id": cid, "suggestion": None, "toolchain": toolchain, "flags": flags, "origin": None,
                "spans": spans, "tasks": tasks, "status": status, "evidence": evidence,
                "given_up": [], "range": None, "t": t}

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('loan','loan','mips','/tmp',?)", (CFG,))
        for slug in ("board", "loan"):
            pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        # ids are this order: the front's rank ties break by it, and the closer's lead rides it
        for name, vram, n in (("SPAN_A", 0x0880A000, 50), ("SPAN_B", 0x0880A100, 40),
                              ("OLD_FN", 0x08808000, 30), ("PROBE_FN", 0x0880C000, 15),
                              ("FEED_FN", 0x0880E000, 28), ("RELEASE_FN", 0x0880D000, 25),
                              ("NEW_FN", 0x08809000, 20), ("SUG_FN", 0x0880F000, 50),
                              ("PLAIN1", 0x08810000, 60), ("PLAIN2", 0x08811000, 70)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))
        lpid = db.execute("SELECT id FROM projects WHERE slug='loan'").fetchone()["id"]
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                   "VALUES(?,?,'open',?,40,112,'',0)", (lpid, "LOAN_FN", 0x08810000))

    # the board itself: two suggestions ranked by their own ages (#3 older, both fronted),
    # five checks — #15 checking with one banked verdict and a real span, #16 the oldest row
    # of all (its span holds nothing: nothing here can settle it), #17 waiting over the same
    # span with nothing banked, #20 checking with a starred probe function, #21 waiting on
    # RELEASE_FN as its task with one verdict banked
    net._update_cfg("board", lambda cfg: cfg.update({
        "suggestions": [board_suggestion(3, "OLD_FN", now - 100), board_suggestion(4, "NEW_FN", now - 3)],
        "range_checks": [
            {"id": 15, "suggestion": None, "toolchain": B192,
             "flags": ["-O0", "-sdatathreshold", "0"], "origin": None,
             "spans": [[0x0880A000, 0x0880B000]], "tasks": [], "status": "checking",
             "evidence": {str(0x0880A000): "confirmed"}, "given_up": [], "range": None, "t": now - 500},
            {"id": 16, "suggestion": None, "toolchain": B219, "flags": ["-O2"], "origin": None,
             "spans": [[0x08813000, 0x08814000]], "tasks": [], "status": "waiting",
             "evidence": {str(0x08812999): "confirmed"}, "given_up": [], "range": None, "t": now - 700},
            {"id": 17, "suggestion": None, "toolchain": B219, "flags": ["-O2"], "origin": None,
             "spans": [[0x0880A000, 0x0880B000]], "tasks": [], "status": "waiting",
             "evidence": {}, "given_up": [], "range": None, "t": now - 200},
            {"id": 20, "suggestion": None, "toolchain": B192,
             "flags": ["-O0", "-sdatathreshold", "0"], "origin": None,
             "spans": [[0x0880C000, 0x0880F000]], "tasks": [0x0880C000], "status": "checking",
             "evidence": {str(0x0880B123): "refuted"}, "given_up": [], "range": None, "t": now - 90},
            {"id": 21, "suggestion": None, "toolchain": B192, "flags": ["-O0"], "origin": None,
             "spans": [[0x08815000, 0x08816000]], "tasks": [0x0880D000], "status": "waiting",
             "evidence": {str(0x08815000): "confirmed"}, "given_up": [], "range": None, "t": now - 40},
        ]}))

    # -- 1. the ranked front hands out the OLDEST lead first, age before size --
    print(".. check 1", flush=True)
    pairs = [next_claim() for _ in range(4)]
    seq = [nm for nm, _w in pairs]
    claim_workers += pairs
    check("the claim queue hands out the board's oldest lead first (the oldest check's span over "
          "everything, and an older suggestion's function before a smaller span function)",
          seq == ["SPAN_A", "SPAN_B", "OLD_FN", "PROBE_FN"],
          f"seq={seq}")

    # -- 2. the 🎯 brief lines carry their ages and their banked verdicts --
    print(".. check 2", flush=True)
    out_old = net.get_function("OLD_FN", "board", fresh_worker())
    out_span = net.get_function("SPAN_B", "board", fresh_worker())
    line17 = next((l for l in out_span.splitlines() if l.startswith("🎯 range check #17")), "")
    check("a suggestion lead says how long ago it was filed, a weighing check says since when it "
          "has weighed, and its banked verdicts ride both branches (a check with none says nothing)",
          "🎯 open suggestion #3 (setup), filed " in out_old
          and ", names this function, and the claim queue hands its functions out first" in out_old
          and any(l.startswith("🎯 range check #15 (mwccpsp-3.0.1-b192 -O0 -sdatathreshold 0), "
                               "weighing since ") and "(1 verdict(s) banked), is still weighing this range" in l
                 for l in out_span.splitlines())
          and line17.startswith("🎯 range check #17 (mwccpsp-3.0.1-b219 -O2), weighing since ")
          and "banked" not in line17,
          f"old={out_old[-200:]!r} span={[l[:120] for l in out_span.splitlines() if l.startswith('🎯')]}")

    # -- 3. project_info's board line names the oldest check and its age --
    print(".. check 3", flush=True)
    info = tools.project_info(net, "board")
    loan_info = tools.project_info(net, "loan")
    check("project_info counts the board and says how long its oldest check has waited (and stays "
          "silent where nothing waits on the user)",
          "The ask-the-user board holds 2 open suggestion(s) and 5 range check(s) in flight right now:" in info
          and "The oldest, range check #16, has waited " in info
          and "claiming inside its span and claim-free try_compiler probes on it both settle it." in info
          and "The ask-the-user board holds" not in loan_info,
          f"info-tail={info[-300:]!r}")

    # -- 4. decisions() ends with the burn list: the oldest three, oldest first --
    print(".. check 4", flush=True)
    d4 = net.decisions("board").splitlines()
    bi = next((i for i, l in enumerate(d4) if l.startswith("The backlog burns first")), -1)
    burn = [l for l in d4[bi + 1:bi + 5] if l.startswith("- range check #")] if bi >= 0 else []
    check("the digest's burn list names the oldest three still-weighing checks oldest-first, each "
          "with the claim-free recipe, and an empty board burns nothing",
          bi >= 0 and len(burn) == 3
          and burn[0].startswith("- range check #16 (") and "waiting since" in burn[0] and "ago" in burn[0]
          and burn[1].startswith("- range check #15 (") and burn[2].startswith("- range check #17 (")
          and "its span fronts your next claim, and try_compiler on a span function settles it claim-free" in burn[0]
          and "The backlog burns first" not in net.decisions("loan"),
          f"burn={burn}")

    # -- 5. a probe's answer carries its settle-distance: what banked, including this one --
    print(".. check 5", flush=True)
    class D5:
        def __init__(self, score, percent):
            self.score, self.percent = score, percent
        def render(self, context=0, max_rows=0):
            return "ROWS"

    def judge5(proj, fn, tc, flags, source):
        return (True, D5(0, 100.0), "") if tc == B192 else (False, D5(500, 50.0), "")

    net._judge_with = judge5
    out5 = net.try_compiler(fresh_worker(), "board", "PROBE_FN", B192, flags="-O0 -sdatathreshold 0",
                            source="int p5;")
    check("try_compiler with a weighing check's compiler banks its evidence and the answer says "
          "how many verdicts the check now holds (the planted refuted one plus this match)",
          "🎯 range check #20 (CodeWarrior PSP 3.0.1 b192 -O0 -sdatathreshold 0 over "
          "0x880C000-0x880F000)" in out5
          and "banks this match as confirming evidence: the weigh runs on it after the probe, and it has " \
              "weighed since " in out5  # J11: the check's age rides the probe answer too
          and ", with 2 verdict(s) banked so far." in out5,
          f"out5-tail={out5[-300:]!r}")

    # -- 6. a give-up release answers with what the check already holds, and the closer names --
    #       the queue's next lead: the oldest fronted function nobody holds --
    print(".. check 6", flush=True)
    w6 = fresh_worker()
    net.claim(w6, "board", "RELEASE_FN", "easiest")
    fnw = net._function("RELEASE_FN", "board")
    net._record(fnw, w6, 800, "int r6;", 1)      # one compile on the claim: the release can go through
    net.release_function(w6, "RELEASE_FN", "tried, no closer", "board")       # pushed back once (the law)
    said6 = net.release_function(w6, "RELEASE_FN", "tried, no closer, asking again", "board")
    check("a completed release says what the waiting check already banked (a give-up never settles "
          "it, more evidence settles it faster) and fronts the board's oldest unheld lead",
          "Released RELEASE_FN." in said6
          and "range check #21 (CodeWarrior PSP 3.0.1 b192 -O0 over 0x8815000-0x8816000) waited on "
              "RELEASE_FN: inconclusive" in said6
          and ", with 1 verdict(s) already banked - more evidence settles it faster" in said6
          and "the queue fronts FEED_FN — the board's oldest lead (its suggestion or range check rides "
              "decisions()) — and the functions left are the hard ones" in said6,
          f"said6={said6[-320:]!r}")

    # -- 7. a span match's answer carries the check's distance too (E2: real _record, j1's recipe) --
    print(".. check 7", flush=True)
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
    net._evaluate = lambda fn, proj, obj: (object(), True, [])   # _record stays REAL: the match lands
    scoring.diff = lambda target, candidate: scoring.DiffResult(0, 100, [], False)  # noqa: F841 (rows empty)
    span_a_worker = next(w for nm, w in claim_workers if nm == "SPAN_A")
    res7 = net.attempt(span_a_worker, "SPAN_A", "int s7a;", "board")
    check("a match inside a check's span feeds its weigh, and the match answer counts the check's "
          "banked verdicts including the one this very match banks (a check with none banked keeps "
          "its old clean line)",
          "🎯 this match feeds range check #15 (CodeWarrior PSP 3.0.1 b192 -O0 -sdatathreshold 0 "
          "over 0x880A000-0x880B000): the weigh runs on it now, and it has weighed since " in res7["text"]
          and " (2 verdict(s) banked so far). When the check confirms" in res7["text"]
          and "🎯 this match feeds range check #17 (CodeWarrior PSP 3.0.1 b219 -O2 over "
          "0x880A000-0x880B000): the weigh runs on it now, and it has weighed since " in res7["text"]
          and ". When the check confirms" in res7["text"],
          f"text={[l for l in res7['text'].splitlines() if l.startswith('🎯')] if 'text' in res7 else res7}")

    # -- 8. my_claims names what each held claim feeds, with the check's banked count --
    print(".. check 8", flush=True)
    w8 = fresh_worker()
    net.claim(w8, "board", "FEED_FN", "easiest")
    mine8 = net.my_claims(w8, "board")
    check("my_claims lists the checks each held claim feeds evidence to, with their verdict count",
          "What your claims feed on the board (the checks your matches move):" in mine8
          and "- FEED_FN feeds range check #20 (2 verdict(s) banked): a match inside your lease "
          "weighs it, and try_compiler probes feed it too" in mine8,
          f"mine8={[l for l in mine8.splitlines() if 'feeds' in l or 'What your claims' in l]}")

    # -- 9. suggest() teaches votes, not twins, and counts its backers --
    print(".. check 9", flush=True)
    a9 = net.suggest(fresh_worker(), "board", "this area builds under b192", function="SUG_FN")
    b9 = net.suggest(fresh_worker(), "board", "same area, another voice", function="SUG_FN")
    net.suggest(fresh_worker(), "board", "the whole rom builds under b192 at -O2",
                compiler=B192, flags="-O2")
    d9 = net.suggest(fresh_worker(), "board", "seconding: b192 -O2 everywhere", compiler=B192, flags="-O2")
    check("a second suggestion on a function already riding an open receipt is filed with the "
          "twin-hint pointing at the receipt (filed when it was), and re-suggesting the same "
          "compiler and flags merges as a vote that names its count",
          a9.endswith("Its function rides the head of the claim queue. Suggestion #5 is on the board; "
                      "decisions() shows where it stands.")
          and "Suggestion #5 already rides SUG_FN" in b9 and " (filed " in b9
          and b9.endswith("counts your agreement on its receipt - a second one-line twin only splits "
                          "the count and buries the board.")
          and d9.endswith("2 agent(s) now back it"),
          f"a9={a9[-120:]!r} b9={b9[-200:]!r} d9={d9[-120:]!r}")

    # -- 10. a worker with nothing to claim is handed the oldest check, claim-free --
    print(".. check 10", flush=True)
    leftover = [next_claim()[0] for _ in range(5)]   # everything still open: the loop takes it all
    out10 = net.claim(fresh_worker(), "board", None, "easiest")
    check("once nothing is left to claim, the answer hands over the oldest waiting check with the "
          "claim-free probe recipe (and the queue kept burning oldest-first to the very end — a "
          "check's given-up task is demoted behind the plain queue, not handed straight back out)",
          leftover == ["NEW_FN", "SUG_FN", "PLAIN1", "PLAIN2", "RELEASE_FN"]
          and "range check(s) still weigh: the oldest, #16 (" in out10
          and "1 verdict(s) banked so far)" in out10
          and "has waited since" in out10
          and "the queue fronts its span on your next claim (a match inside it feeds the weigh) and "
              "try_compiler on one of its functions settles it claim-free." in out10,
          f"leftover={leftover} out10-tail={out10[-260:]!r}")

    # -- 11. the worker contract teaches the backlog law --
    print(".. check 11", flush=True)
    fleet = tools.guide_text("fleet")
    flat = " ".join(fleet.split())
    check("guide(fleet) carries the backlog-burns-first section, the oldest-lead queue, the "
          "claim-free probes, the vote-not-twin law and the burn list (earlier sections intact)",
          "## The backlog burns first, oldest row first" in fleet
          and "takes the backlog's tail, not its newest head" in flat
          and "`try_compiler` on a function inside a waiting check's span needs no claim at all" in flat
          and "a third can let it apply by itself" in flat
          and "## When a call drops on the way in" in fleet
          and tools.guide_text("fleet", "mips") == fleet,
          fleet[-520:])

    # -- 12. wiring and roster: every feed has its call site; roster untouched --
    print(".. check 12", flush=True)
    root = Path(decompnet.__file__).parent
    net_src = Path(netmod.__file__).read_text(encoding="utf-8")
    tools_src = (root / "app" / "tools.py").read_text(encoding="utf-8")
    rsrc = (root / "app" / "rangecheck.py").read_text(encoding="utf-8")
    csrc = (root / "app" / "engine" / "compilers.py").read_text(encoding="utf-8")
    jsrc = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
    fleet_src = (root / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("wiring: the ranked front feeds a COALESCE-key term over the front_rank temp table, the backlog hint hangs off "
          "nothing_to_claim, the briefs carry ages and banked counts, the digest sorts oldest-first "
          "and ends with the burn list, suggest carries the twin-hint and the votes, the closer "
          "names the oldest lead, my_claims reads feeds; roster untouched",
          'TOKEN_RE = r"[A-Za-z_][A-Za-z0-9_]{2,}"' in net_src and "import math" in net_src
          and "COALESCE((SELECT key FROM front_rank WHERE value = f.id)," in net_src
          and "def _backlog_hint" in net_src and "(hint := self._backlog_hint(proj))" in net_src
          and 'f", filed {_ago(s[\'t\'])}"' in net_src and 'f", weighing since {_ago(c[\'t\'])}"' in net_src
          and 'f" ({n} verdict(s) banked)"' in net_src and 'f" ({n} verdict(s) banked so far)"' in rsrc
          and "f\", with {n} verdict(s) banked so far\"" in rsrc
          and "verdict(s) already banked - more evidence settles it faster" in rsrc
          and "The oldest, range check #{checks[0]['id']}, has waited {_ago(checks[0]['t'])} - " in tools_src
          and "from ..network import CLAIM_ORDERS, Agent, NetworkError, _ago" in tools_src
          and "already rides {function or 'the same wording'}" in csrc and "agent(s) now back it" in csrc
          and "the board's oldest lead" in jsrc
          and 'key=lambda c: (c.get("t") or 0, c.get("id") or 0)):' in net_src
          and '"The backlog burns first (what settles without the user):"' in net_src
          and "What your claims feed on the board (the checks your matches move):" in net_src
          and "## The backlog burns first, oldest row first" in fleet_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
