#!/usr/bin/env python3
"""J26 (the unlock's truth, decomp-vibe-unlocktruth.patch) tests, cut from the fleet's own
release notes: a worker burned a scored compile discovering that «the unlock LANDED -
resubmit» had pointed at a check that died as a quirk, the board held about thirty-five
groups behind confirmed checks whose ranges never applied, five more behind dead quirks,
and decisions() — the user's only ask-me surface — never showed a confirmed-but-unapplied
check at all. The patch makes every surface tell one truth: a confirmation is not an
application (_check_lands reads the project's live compiler_ranges; a confirmed check
whose attribution never went live is an apply waiting, and the harvest never misfires on
it), each settled state says its one sentence on the walls() board (applied, waiting on
the user's apply, dead as a quirk, or merged onto its keeper), decisions() ranks the apply
waiting with the walls behind it, and the worker contract carries the law.

Run: python3 tests/test_j26_unlocktruth.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j26_unlocktruth.py"""
import importlib.abc
import importlib.machinery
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
    _stubs._ensure("yaml")
    sys.modules["yaml"].__path__ = []
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("httpx", {"Client": object, "Timeout": object}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def unbound_names(root: Path) -> list:
    """The repair session's law, made permanent: every name referenced at module scope or as a
    global in a function must be bound at module scope or be a builtin. Grep sees markers inside
    strings too; only symbol tables see executability (forkengine's docstring cost us a day)."""
    import builtins
    import symtable
    allowed = set(dir(builtins)) | {
        "__name__", "__file__", "__doc__", "__builtins__", "__package__", "__spec__", "__debug__",
        "__dict__", "__class__", "__module__", "__qualname__", "__annotations__", "__path__",
        "__cached__", "__all__", "__loader__", "__warningregistry__", "__init__", "__new__",
        "__post_init__", "__set_name__", "__init_subclass__", "__subclasshook__", "__args__",
        "__wrapped__", "__orig_class__", "__orig_bases__", "__parameters__", "__mro_entries__",
    }

    def walk(st):
        yield st
        for ch in st.get_children():
            yield from walk(ch)

    found = []
    for p in sorted(root.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        try:
            top = symtable.symtable(p.read_text(encoding="utf-8"), str(p), "exec")
        except Exception:
            found.append((p.name, "top", "PARSE-FAIL"))
            continue
        bound = {s.get_name() for s in top.get_symbols()
                 if s.is_assigned() or s.is_imported() or s.is_parameter() or s.is_local()}
        for scope in walk(top):
            for s in scope.get_symbols():
                n = s.get_name()
                if not s.is_referenced():
                    continue
                at_top = scope is top
                if (at_top or (not s.is_free() and s.is_global())) and n not in bound and n not in allowed:
                    found.append((p.relative_to(root), "top" if at_top else scope.get_name(), n))
    return found


def main() -> int:
    print("J26 (the unlock's truth)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.app.progress", "decompnet.app.saves", "decompnet.app.engine",
                    "decompnet.app.tools", "decompnet.app.patchset", "decompnet.app.support",
                    "decompnet.network", "decompnet.scoring"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    stub_third_party()  # BEFORE the engine imports (j8's lesson: elftools needs the finder first)
    sys.path.insert(0, str(src))

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    import time as _time  # noqa: F401  (j23's lesson: names the stubs may shadow)

    from decompnet import scoring  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    # -- 1. the wiring: the truth predicate, the four sentences, the digest row, the law -- --
    print(".. check 1", flush=True)
    net_src = (Path(src, "decompnet", "network.py")).read_text(encoding="utf-8")
    fleet_src = (Path(src, "decompnet", "app", "guide", "fleet.md")).read_text(encoding="utf-8")
    check("the truth is wired where it lives: _check_lands beside the landed predicate (both "
          "staticmethods), the merged-keeper regex hoisted at import beside its siblings, four "
          "one-sentence states on the walls() board, the harvest's sits-out tail, the digest's "
          "apply-waiting row, the title counting only what is in flight, the deep_permute hint "
          "aiming only while the wait holds, and the worker contract carrying the law",
          "def _check_lands(cfg: dict, c: dict) -> bool:" in net_src
          and "_RE26_MERGED = re.compile(" in net_src
          and "confirmed and its attribution is applied: the unlock "  # spans a source line break; its halves both pin
          and "LANDED - the harvest cashes (or cashed) these parked bests itself" in net_src
          and "confirmed but its range is NOT applied yet" in net_src
          and "died as a quirk: this unlock never lands through it" in net_src
          and "rides the keeper's state - read the keeper's own row on this board" in net_src
          and "still wait on the user's apply" in net_src
          and '"waiting": "apply"' in net_src
          and 'r.get("waiting") != "apply"' in net_src
          and "not (unlock and self._unlock_landed(cfg, unlock))" in net_src
          and "The unlock's truth: one state, one sentence" in fleet_src
          and "resubmitting the parked best just re-scores it under today's judge" in fleet_src,
          "one of the wiring tokens is missing")

    # -- 2. the badge and the roster: PATCH_LEVEL 101GENERIC, the marker carries, nothing else moved -- --
    print(".. check 2", flush=True)
    lvl_src = Path(src, "decompnet", "app", "patchset.py").read_text(encoding="utf-8")
    check("the badge and the roster: PATCH_LEVEL 101 (J42 carries it), patchset.py's former "
          "badge marker moved out, 57 handlers, 16 groups, no new tools",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} j26={lvl_src.count('# J26')} handlers={len(tools.HANDLERS)}")

    # -- 3. _check_lands: the attribution is live only when the project carries it -- -- -- -- -- --
    print(".. check 3", flush=True)
    base_cfg = {"compiler_ranges": [{"toolchain": "mwcc", "flags": ["b192", "-O0"],
                                     "start": 0x1000, "end": 0x2000}]}
    C = RomNetwork._check_lands
    cases = [
        (C(base_cfg, {"id": 1, "toolchain": "mwcc", "flags": ["-O0", "b192"],
                      "range": [0x1000, 0x2000]}), True,
         "the same toolchain, the same flags (order aside), the extent contained: applied"),
        (C({"compiler_ranges": []}, {"id": 1, "toolchain": "mwcc", "flags": ["b192"],
                                     "range": [0x1000, 0x2000]}), False,
         "no live attribution at all: the confirmation is not an application"),
        (C({}, {"id": 1, "toolchain": "mwcc", "flags": ["b192"], "range": [0x1000, 0x2000]}), False,
         "a config without the live rows names nothing the app can watch"),
        (C(base_cfg, {"id": 1, "toolchain": "mwcc", "flags": ["b192", "-O1"],
                      "range": [0x1000, 0x2000]}), False,
         "other flags, other compiler: the live row is not this check's attribution"),
        (C(base_cfg, {"id": 1, "toolchain": "mwcc", "flags": ["b192", "-O0"],
                      "range": [0x2000, 0x2800]}), False,
         "an extent that overlaps without containing is not applied"),
        (C(base_cfg, {"id": 1, "toolchain": "gcc-3.4", "flags": ["b192", "-O0"],
                      "range": [0x1000, 0x2000]}), False,
         "the live row's toolchain decides, not the check's wish"),
        (C(base_cfg, {"id": 1, "toolchain": "mwcc", "flags": ["b192", "-O0"],
                      "spans": [[0x1000, 0x1400], [0x1800, 0x2000]]}), True,
         "a spans-shaped extent lands when the live row contains all of it"),
        (C(base_cfg, {"id": 1, "toolchain": "mwcc", "flags": ["b192", "-O0"]}), False,
         "no extent named at all: nothing to apply"),
    ]
    check("a confirmation lands only on the live attribution: the same toolchain and flags "
          "(order aside) over a contained extent, in the range or spans shape, and nothing "
          "else does",
          all(ok == want for ok, want, _ in cases),
          "; ".join(f"{why}={ok}" for ok, want, why in cases if ok != want) or f"{len(cases)} cases")

    # -- 4. the harvest's eye reads the truth: confirmed-without-apply waits, never lands -- -- --
    print(".. check 4", flush=True)
    tc_cfg = {"range_checks": [
                  {"id": 41, "status": "confirmed", "toolchain": "mwcc", "flags": ["b192", "-O0"],
                   "range": [0x1000, 0x2000]},
                  {"id": 45, "status": "confirmed", "toolchain": "mwcc", "flags": ["b192", "-O1"],
                   "range": [0x1000, 0x2000]},
                  {"id": 43, "status": "quirk"}, {"id": 42, "status": "checking"}],
              "compiler_ranges": [{"toolchain": "mwcc", "flags": ["b192", "-O0"],
                                   "start": 0x1000, "end": 0x2000}],
              "suggestions": [{"id": 51, "status": "applied"}, {"id": 52, "status": "open"}]}
    L = RomNetwork._unlock_landed
    truths = [
        (L(tc_cfg, "range check #41"), True, "confirmed and attributed live: it lands"),
        (L(tc_cfg, "range check #45"), False, "confirmed but its flags never applied: the user's apply waits"),
        (L(tc_cfg, "range check #42"), False, "a check in flight keeps its group waiting"),
        (L(tc_cfg, "range check #43"), False, "a quirk is dead, not a landing"),
        (L(tc_cfg, "range check #41 (other #45 talk)"), False, "a mix with an unapplied confirmation waits while any id waits"),
        (L(tc_cfg, "suggestion #51"), True, "an applied suggestion still lands (J25's promise kept)"),
        (L(tc_cfg, "suggestion #52"), False, "an open suggestion still waits"),
        (L(tc_cfg, "suggestion #51 after range check #45"), False, "a landed id cannot outvote an apply still owed"),
    ]
    check("the landed predicate keeps J25's suggestion truths and adds the check's: only the "
          "LIVE confirmation lands, the unapplied one keeps its group waiting exactly like an "
          "open suggestion, and no mixed unlock sneaks through",
          all(ok == want for ok, want, _ in truths),
          "; ".join(f"{why}={ok}" for ok, want, why in truths if ok != want) or f"{len(truths)} cases")

    # -- 5. one state, one sentence: the four settled voices on the board -- -- -- -- -- -- -- --
    print(".. check 5", flush=True)
    board_cfg = {"range_checks": [
                     {"id": 61, "status": "confirmed", "toolchain": "mwcc", "flags": ["b192"],
                      "range": [0x1000, 0x2000]},
                     {"id": 62, "status": "confirmed", "toolchain": "mwcc", "flags": ["b192", "-O1"],
                      "range": [0x1000, 0x2000]},
                     {"id": 63, "status": "quirk", "toolchain": "gcc-3.4", "flags": ["-O2"],
                      "spans": [[0x5000, 0x6000]]},
                     {"id": 64, "status": "merged", "said": "twin check merged into range check #61"},
                     {"id": 65, "status": "dismissed"}],
                 "compiler_ranges": [{"toolchain": "mwcc", "flags": ["b192"],
                                       "start": 0x0, "end": 0x8000}]}
    _S = RomNetwork._unlock_status_lines
    a = _S(board_cfg, "range check #61")
    b = _S(board_cfg, "range check #62")
    q = _S(board_cfg, "range check #63")
    m = _S(board_cfg, "range check #64")
    x = _S(board_cfg, "range check #65")
    check("each settled state says its own sentence, once, and only that sentence: applied "
          "(the harvest cashes it), unapplied (the user's apply, decisions() ranks it), "
          "quirk (dead; a NEW lever; a resubmit now is a scored compile for nothing), merged "
          "(the keeper is named, its row decides), and nothing settled claims a landing",
          len(a) == 1 and "confirmed and its attribution is applied: the unlock LANDED" in a[0]
          and len(b) == 1 and "confirmed but its range is NOT applied yet" in b[0]
          and "the moment it applies, the harvest cashes this group by itself" in b[0]
          and len(q) == 1 and "died as a quirk: this unlock never lands through it" in q[0]
          and "wait on a NEW lever" in q[0]
          and len(m) == 1 and "merged into range check #61" in m[0]
          and len(x) == 1 and "no longer in flight (status: dismissed)" in x[0],
          f"a={a} b={b} q={q} m={m} x={x}")

    # -- the board project: a live group, an unapplied confirmation, a dead lever -- -- -- -- -- --
    print(".. check 6", flush=True)
    CFG = json.dumps({"kind": "rom", "platform": "psp",
                      "range_checks": board_cfg["range_checks"],
                      "compiler_ranges": board_cfg["compiler_ranges"],
                      "suggestions": [{"id": 51, "status": "applied"}]})
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('truth','T','mips','',?)",
                         (CFG,)).lastrowid
        db.execute("INSERT INTO context_versions(project_id,version,header,created_at,unit) "
                   "VALUES(?,1,'',0,'')", (pid,))
        parked = {"cand_a": "/*MAGIC*/ int ca(void) { return 1; }\n",
                  "cand_b": "/*MAGIC*/ int cb(void) { return 2; }\n",
                  "wait_c": "/*MAGIC*/ int wc(void) { return 3; }\n",
                  "dead_d": "/*MAGIC*/ int dd(void) { return 4; }\n",
                  "held_e": "int held(void) { return 5; }\n"}
        for name in ("cand_a", "cand_b", "wait_c", "dead_d", "held_e"):
            db.execute("INSERT INTO functions(project_id,name,status,vram,size,n_insns,unit,asm,attempts,"
                       "best_source,best_score) VALUES(?,?,'open',?,32,8,'','',1,?,900)",
                       (pid, name, 0x800 + ord(name[-1]), parked[name]))
    agent_row, _ = net.local_agent("autopilot")
    walls = {"cand_a": "range: parked behind the applied one (unlock: range check #61)",
             "cand_b": "range: parked behind the applied one too (unlock: range check #61)",
             "wait_c": "range: behind a confirmation that never applied (unlock: range check #62)",
             "dead_d": "spelling: behind a dead lever (unlock: range check #63)",
             "held_e": "range: a worker holds it while its range is live (unlock: range check #61)"}
    with net.store.tx() as db:
        for name, value in walls.items():
            fid = db.execute("SELECT id FROM functions WHERE project_id=? AND name=?", (pid, name)).fetchone()["id"]
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?, 'wall', ?, ?, 0)",
                       (fid, value, agent_row.id))
        now = time.time()
        fid_e = db.execute("SELECT id FROM functions WHERE project_id=? AND name='held_e'", (pid,)).fetchone()["id"]
    other, _ = net.local_agent("fleet-9")
    with net.store.tx() as db:
        db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fid_e, other.id, now, now + 300))

    judged = []

    class _Obj:
        def __init__(self, source):
            self.ok = True
            self.obj = source.encode()
            self.log = ""

    net._compile = lambda proj, header, source, fn: (judged.append((fn["name"], source)), _Obj(source))[1]
    net._target_obj = lambda fn, proj: object()
    net._evaluate = lambda fn, proj, res: (res.decode(), None, [])
    net.twins.after_match = lambda proj, fid: None        # keep the suite off the debounced lane
    _real_diff = scoring.diff
    scoring.diff = lambda target, cand: scoring.DiffResult(
        0 if "MAGIC" in cand else 12, 100, [], "MAGIC" in cand)  # j1's recipe: the verdict path, collaborators pinned

    out = net.harvest_walls("truth")
    st = {r["name"]: r["status"] for r in net.store.all(
        "SELECT name, status FROM functions WHERE project_id=?", pid)}
    event = net.store.one("SELECT detail FROM events WHERE kind='wall' AND detail LIKE 'the harvest%'")
    check("the harvest cashes only what truly landed and never misfires on the rest: the live "
          "group's parked bests compile verbatim and match (the claimed one stays walled and "
          "never compiles), the pending group and the dead group sit untouched, and the report "
          "tells both truths by name",
          [j[0] for j in judged] == ["cand_a", "cand_b"]
          and judged[0][1] == parked["cand_a"] and judged[1][1] == parked["cand_b"]
          and out == ("The harvest cashed 2 wall(s) verbatim: cand_a, cand_b. 1 group(s) still "
                      "wait on the user's apply (a confirmed check whose range never went live - "
                      "decisions() ranks them); 1 group(s) are dead (a quirk or a dismissed check "
                      "never lands - walls() names the new lever).")
          and st == {"cand_a": "matched", "cand_b": "matched", "wait_c": "open",
                     "dead_d": "open", "held_e": "open"}
          and event is not None
          and "the harvest cashed 2 landed wall(s) verbatim: cand_a, cand_b" in event["detail"],
          f"judged={[j[0] for j in judged]} out={out!r} event={event['detail'] if event else None!r}")

    # -- 7. decisions() ranks the apply waiting, and the title counts only what is in flight -- --
    print(".. check 7", flush=True)
    d = net.decisions_digest("truth")
    row62 = next((r for r in d["rows"] if r.get("id") == 62), None)
    dec = net.decisions("truth")
    check("the ask-the-user board finally shows the invisible one: the confirmed-but-unapplied "
          "check ranks as its own row (marked as waiting on the apply, not in flight), says the "
          "apply is the only step left, names the walls standing behind it and that its parked "
          "bests cash themselves the moment the apply goes live — and the title's in-flight "
          "count stays honest (it is not in flight, it is owed)",
          row62 is not None and row62.get("waiting") == "apply"
          and "confirmed, but its range has NOT been applied yet: the apply in the app is the only step left" in row62["meta"]
          and "1 walled function(s) stand behind it" in row62["meta"]
          and "1 parked best(s) cash themselves the moment you apply" in row62["meta"]
          and "- range check #62: mwcc b192 -O1" in dec
          and len(d["rows"]) == 1
          and "check(s) in flight" not in dec,
          f"row62={row62!r} dec={[l for l in dec.splitlines() if l.startswith('- ')]}")

    # -- 8. the walls() board: the deep_permute hint aims only while the unlock still waits -- --
    print(".. check 8", flush=True)
    board = net.walls("truth")
    check("the board's own three states read in full: the live group says LANDED (the harvest "
          "already cashed it; its claimed straggler carries no deep_permute aim because "
          "aiming repeats what already goes out), the pending group and the dead group keep "
          "their aim (a bounded search may still find 0 on today's judge), and the header's "
          "counts stand",
          "### Walls of truth: 3 function(s) behind 3 unlock(s), 3 parked best(s) resubmit-ready"
          in board
          and board.count("can aim the app's bounded search") == 2
          and "confirmed and its attribution is applied: the unlock LANDED" in board
          and "confirmed but its range is NOT applied yet" in board
          and "died as a quirk: this unlock never lands through it" in board,
          f"board={[l for l in board.splitlines() if 'Walls of' in l or 'range check #6' in l]}")

    # -- 9. the moment the user applies: the same harvest cashes the waiting group unprompted -- --
    print(".. check 9", flush=True)
    cfg2 = json.loads(net._project("truth")["config"])
    cfg2["compiler_ranges"].append({"toolchain": "mwcc", "flags": ["b192", "-O1"],
                                    "start": 0x0, "end": 0x9000})
    with net.store.tx() as db:
        db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg2), pid))
    out = net.harvest_walls("truth")
    st = {r["name"]: r["status"] for r in net.store.all(
        "SELECT name, status FROM functions WHERE project_id=?", pid)}
    wait_wall = net.store.one("SELECT k.value FROM facts k JOIN functions f ON f.id=k.function_id "
                              "WHERE k.key='wall' AND f.name='wait_c'")
    dead_wall = net.store.one("SELECT k.value FROM facts k JOIN functions f ON f.id=k.function_id "
                              "WHERE k.key='wall' AND f.name='dead_d'")
    check("the apply flips the truth and the harvest follows it alone: wait_c compiles verbatim, "
          "matches, its wall clears the mark_wall way, the quirked group still never moves "
          "(its wall stands, dead is dead), and the report's dead-tail is all that remains",
          [j[0] for j in judged] == ["cand_a", "cand_b", "wait_c"]
          and judged[2][1] == parked["wait_c"]
          and out == ("The harvest cashed 1 wall(s) verbatim: wait_c. 1 group(s) are dead (a quirk "
                      "or a dismissed check never lands - walls() names the new lever).")
          and st["wait_c"] == "matched" and st["dead_d"] == "open"
          and wait_wall is None and dead_wall is not None,
          f"judged={[j[0] for j in judged]} out={out!r}")

    # -- 10. the unbound-name canary: the whole patched package loads every name it uses -- -- --
    print(".. check 10", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    scoring.diff = _real_diff
    tmp.cleanup()
    print(f"\nJ26: {PASS} passed, {FAIL} failed", flush=True)
    return finish()


if __name__ == "__main__":
    sys.exit(main())
