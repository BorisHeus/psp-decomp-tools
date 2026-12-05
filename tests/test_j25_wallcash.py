#!/usr/bin/env python3
"""J25 (the walls cash themselves, decomp-vibe-wallcash.patch) tests, cut from the fleet's own
ledger: 56 unlock groups had LANDED (67 confirmed range checks, 5 applied suggestions) while
their 60 parked bests sat waiting for a worker to notice — walls() told the story, but nobody
owed the cashing. The patch gives the app its own machine lane: harvest_walls() resubmits
every parked best whose unlock the app can see landed (a strict _unlock_landed predicate that
reads the same suggestions/range_checks walls() prose reads), at every boot and the moment a
range check confirms, in its own lanes, with forensics()' exact flag rule for its off.

Run: python3 tests/test_j25_wallcash.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j25_wallcash.py"""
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
    print("J25 (the walls cash themselves)")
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
    from decompnet.app import patchset, support, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    # -- 1. the wiring: two call sites, a knob with two homes, and the board that tells the story --
    print(".. check 1", flush=True)
    net_src = (Path(src, "decompnet", "network.py")).read_text(encoding="utf-8")
    srv_src = (Path(src, "decompnet", "app", "server.py")).read_text(encoding="utf-8")
    rc_src = (Path(src, "decompnet", "app", "rangecheck.py")).read_text(encoding="utf-8")
    tools_src = (Path(src, "decompnet", "app", "tools.py")).read_text(encoding="utf-8")
    sup_src = (Path(src, "decompnet", "app", "support.py")).read_text(encoding="utf-8")
    check("the harvest is wired where it lives: boot (server.py, its own lane), the moment a "
          "range check confirms (rangecheck.py, its own lane after a 2 s settle), build_mcp "
          "sizing the knob, its KNOBS home + forensics-shaped flag rule, and walls() telling "
          "the board the app cashes it itself",
          "def harvest_walls(self, project: str | None = None" in net_src
          and "def _unlock_landed(cfg: dict, unlock: str) -> bool:" in net_src
          and "harvest_walls() cashes this itself now" in net_src
          and 'target=net.harvest_walls, args=(row["slug"],), daemon=True' in srv_src
          and 'self.net.harvest_walls(proj["slug"])' in rc_src
          and "def _cash_walls(self, proj, thread_name: str) -> None:" in rc_src  # J45 moved the sleep's proof into the helper
          and "self.net.store.lock.acquire()" in rc_src  # J45: the store's own lock replaces the blind 2 s sleep
          and 'self._cash_walls(proj, f"harvest-{c[\'id\']}")' in rc_src
          and "net.wall_harvest = harvest_on(settings)" in tools_src
          and '"wall_harvest": ("DECOMP_VIBE_WALL_HARVEST", 1)' in sup_src
          and "def harvest_on(settings) -> bool:" in sup_src,
          "one of the wiring tokens is missing")

    # -- 2. the badge and the roster: PATCH_LEVEL 101GENERIC, the J39 marker, nothing else moved --
    print(".. check 2", flush=True)
    lvl_src = Path(src, "decompnet", "app", "patchset.py").read_text(encoding="utf-8")
    check("the badge and the roster: PATCH_LEVEL 101 (J44 carries it now, patchset.py's J43 "
          "marker moved out the badge line, its count lives in the J36 suite), 57 handlers, "
          "16 groups, no new tools",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and "harvest_walls" not in tools.HANDLERS,
          f"level={patchset.PATCH_LEVEL} j25={lvl_src.count('# J25')} j24={lvl_src.count('# J24')} "
          f"handlers={len(tools.HANDLERS)}")

    # -- 3. _unlock_landed: the strict predicate walls()'s prose only implied --
    print(".. check 3", flush=True)
    cfg = {"range_checks": [{"id": 41, "status": "confirmed", "toolchain": "mwcc", "flags": ["b192", "-O0"],
                             "range": [0x1000, 0x2000]},   # J26: confirmed AND attributed live over an extent
                            {"id": 42, "status": "checking"},
                            {"id": 43, "status": "quirk"}, {"id": 45, "status": "waiting"},
                            {"id": 46, "status": "confirmed", "toolchain": "mwcc", "flags": ["b192", "-O1"],
                             "range": [0x1000, 0x2000]},   # confirmed but its flags never applied
                            {"id": 47, "status": "confirmed"}],   # a bare confirmation names no attribution
           "compiler_ranges": [{"toolchain": "mwcc", "flags": ["-O0", "b192"],
                                "start": 0x800, "end": 0x3000}],
           "suggestions": [{"id": 51, "status": "applied"}, {"id": 52, "status": "open"},
                           {"id": 53, "status": "dismissed"}]}
    L = RomNetwork._unlock_landed
    truths = [
        (L(cfg, "range check #41"), True, "a confirmed check with its attribution applied lands its walls"),
        (L(cfg, "range check #46"), False, "a confirmed check whose flags never applied is an apply waiting, not a landing"),
        (L(cfg, "range check #47"), False, "a bare confirmation names no attribution the app can watch"),
        (L(cfg, "range check #42"), False, "a check in flight keeps its group waiting"),
        (L(cfg, "range check #45"), False, "a waiting check keeps its group waiting"),
        (L(cfg, "range check #43"), False, "a quirk is not a landing (the prose says 'if it confirmed')"),
        (L(cfg, "range check #44"), False, "a check the project never had is nothing the app can watch"),
        (L(cfg, "suggestion #51"), True, "an applied suggestion lands its walls"),
        (L(cfg, "suggestion #52"), False, "an open suggestion keeps its group waiting"),
        (L(cfg, "suggestion #53"), False, "a dismissed suggestion never lands anything"),
        (L(cfg, "suggestion #54"), False, "a suggestion the project never had is nothing the app can watch"),
        (L(cfg, "toolchain gcc-3.4"), False, "a user-side unlock names no #NN: never harvested by a guess"),
        (L(cfg, "range check #42 and suggestion #51"), False, "a mixed unlock waits while any id waits"),
        (L(cfg, "suggestion #51 (toolchain gcc-3.4 after)"), True, "a LANDED id lands the mix when none waits"),
        (L(cfg, ""), False, "no unlock at all: nothing to read"),
    ]
    check("the landed predicate reads suggestions and range checks exactly the way the walls() "
          "prose reads them (landed on applied and a live-confirmed check, waiting on open/checking "
          "and every confirmed check whose range never applied, neutral on the rest, nothing landed "
          "by a guess: ids in, oscillation never)",
          all(ok == want for ok, want, _ in truths),
          "; ".join(f"{why}={ok}" for ok, want, why in truths if ok != want) or f"{len(truths)} cases")

    # -- the board: a landed group, an open group, a claimed function, a wall with nothing parked --
    print(".. check 4", flush=True)
    CFG = json.dumps({"kind": "rom", "platform": "psp",
                      "range_checks": cfg["range_checks"], "suggestions": cfg["suggestions"],
                      "compiler_ranges": cfg["compiler_ranges"]})
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('game','G','mips','',?)",
                         (CFG,)).lastrowid
        db.execute("INSERT INTO context_versions(project_id,version,header,created_at,unit) "
                   "VALUES(?,1,'',0,'')", (pid,))
        parked = {"fn_a": "/*MAGIC*/ int a(void) { return 1; }\n",
                  "fn_b": "/*MAGIC*/ int b(void) { return 2; }\n",
                  "fn_d": "int d(void) { return 4; }\n",   # landed but held: must never compile
                  "fn_e": ""}                              # landed but nothing parked
        for name in ("fn_a", "fn_b", "fn_c", "fn_d", "fn_e"):
            db.execute("INSERT INTO functions(project_id,name,status,vram,size,n_insns,unit,asm,attempts,"
                       "best_source,best_score) VALUES(?,?,'open',?,32,8,'','',1,?,900)",
                       (pid, name, 0x800 + ord(name[-1]), parked.get(name) or None))
    agent_row, _ = net.local_agent("autopilot")
    walls = {"fn_a": "range: its floor moves with the range (unlock: range check #41)",
             "fn_b": "spelling: the flag pair orders wrong (unlock: suggestion #51)",
             "fn_c": "spelling: the open one still waits (unlock: suggestion #52)",
             "fn_d": "range: held by a worker while its range landed (unlock: range check #41)",
             "fn_e": "range: landed but nothing banked to resubmit (unlock: range check #41)"}
    with net.store.tx() as db:
        for name, value in walls.items():
            fid = db.execute("SELECT id FROM functions WHERE project_id=? AND name=?", (pid, name)).fetchone()["id"]
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?, 'wall', ?, ?, 0)",
                       (fid, value, agent_row.id))
        now = time.time()
        fid_d = db.execute("SELECT id FROM functions WHERE project_id=? AND name='fn_d'", (pid,)).fetchone()["id"]
    other, _ = net.local_agent("fleet-7")
    with net.store.tx() as db:
        db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fid_d, other.id, now, now + 300))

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

    out = net.harvest_walls("game")
    rows = {r["name"]: r for r in net.store.all(
        "SELECT name, status, best_score FROM functions WHERE project_id=?", pid)}
    judged_names = [j[0] for j in judged]
    check("the harvest cashes a landed group for real: both landed parked bests compile "
          "(fn_a, fn_b, verbatim: exactly their banked C) and match (status flipped, best 0), "
          "their wall facts clear the mark_wall way, and one event tells the story",
          out == "The harvest cashed 2 wall(s) verbatim: fn_a, fn_b."
          and judged_names == ["fn_a", "fn_b"]
          and judged[0][1] == parked["fn_a"] and judged[1][1] == parked["fn_b"]
          and rows["fn_a"]["status"] == "matched" and rows["fn_a"]["best_score"] == 0
          and rows["fn_b"]["status"] == "matched" and rows["fn_b"]["best_score"] == 0
          and (net.store.one("SELECT k.value FROM facts k JOIN functions f ON f.id=k.function_id "
                             "WHERE k.key='wall' AND f.name='fn_a'") is None)
          and (net.store.one("SELECT k.value FROM facts k JOIN functions f ON f.id=k.function_id "
                             "WHERE k.key='wall' AND f.name='fn_b'") is None),
          f"out={out[:60]!r} judged={judged_names}")

    print(".. check 5", flush=True)
    cashed_wall_rows = net.store.all(
        "SELECT f.name AS name FROM facts k JOIN functions f ON f.id=k.function_id "
        "WHERE k.key='wall' AND f.project_id=? AND f.status!='matched' ORDER BY f.name", pid)
    event = net.store.one("SELECT detail FROM events WHERE kind='wall' AND detail LIKE 'the harvest%'")
    check("and what is not the harvest's never moves: the waiting group (fn_c) keeps its wall "
          "and its open status, the landed function a worker holds (fn_d) is never compiled and "
          "keeps both its wall and its claim, the landed wall with nothing parked (fn_e) sits "
          "untouched, and no harvest event overclaims",
          [r["name"] for r in cashed_wall_rows] == ["fn_c", "fn_d", "fn_e"]
          and rows["fn_c"]["status"] == "open" and rows["fn_d"]["status"] == "open"
          and "fn_d" not in judged_names and "fn_e" not in judged_names
          and net.store.one("SELECT 1 FROM claims WHERE function_id=?", fid_d) is not None
          and event is not None
          and "the harvest cashed 2 landed wall(s) verbatim: fn_a, fn_b" in event["detail"],
          f"walls={[r['name'] for r in cashed_wall_rows]} event={event['detail'] if event else None!r}")

    # -- 6. a no-match try banks its better score and the wall stands: honest both ways --
    print(".. check 6", flush=True)
    with net.store.tx() as db:
        pid2 = db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('late','L','mips','',?)",
                          (CFG,)).lastrowid
        db.execute("INSERT INTO context_versions(project_id,version,header,created_at,unit) "
                   "VALUES(?,1,'',0,'')", (pid2,))
        db.executemany("INSERT INTO functions(project_id,name,status,vram,size,n_insns,unit,asm,attempts,"
                       "best_source,best_score) VALUES(?,?,'open',?,32,8,'','',1,?,900)",
                       [(pid2, name, 0x1000 + i, src) for i, (name, src) in enumerate((
                           ("lan_a", "/*MAGIC*/ int la(void) { return 1; }\n"),
                           ("lan_b", "/*MAGIC*/ int lb(void) { return 2; }\n"),
                           ("lan_c", "/*MAGIC*/ int lc(void) { return 3; }\n"),
                           ("f_banke", "int fbank(void) { return 9; }\n")))])
        for name in ("lan_a", "lan_b", "lan_c", "f_banke"):
            fid = db.execute("SELECT id FROM functions WHERE project_id=? AND name=?", (pid2, name)).fetchone()["id"]
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                       "VALUES(?, 'wall', ?, ?, 0)", (fid,
                       "range: parked while it landed (unlock: range check #41)", agent_row.id))
    guard = net._project("late")["id"]
    net._harvesting = {guard}                                    # a boot harvest and a confirm never race
    quiet = net.harvest_walls("late")
    check("the reentrancy guard returns silence and compiles nothing (the guard the boot lane "
          "and the confirm lane share), and the set self-cleans after a run",
          quiet == "" and len(judged) == 2 and net._harvesting == {guard},
          f"out={quiet!r} judged={len(judged)}")
    net._harvesting = set()
    out = net.harvest_walls("late", limit=1)
    check("limit caps the lane: one landed parked best per call, the first name first (f_banke "
          " sorts before the lan_*), and its no-match try stays honest",
          [j[0] for j in judged] == ["fn_a", "fn_b", "f_banke"]
          and out == "Harvest of late: none of its 1 landed wall(s) matched this pass, so "
                     "the walls stand (better scores banked where its tries improved them; "
                     "claimed functions keep their claims).",
          f"judged={[j[0] for j in judged]} out={out[:50]!r}")
    out = net.harvest_walls("late")
    late = {r["name"]: r for r in net.store.all(
        "SELECT name, status, best_score FROM functions WHERE project_id=?", pid2)}
    check("a no-match try stays honest: the wall stands, the function stays open, its better "
          "score banks silently (900 -> 12 via the same _record every attempt rides), and the "
          "event only names what actually cashed",
          late["f_banke"]["status"] == "open" and late["f_banke"]["best_score"] == 12
          and late["lan_b"]["status"] == "matched" and late["lan_c"]["status"] == "matched"
          and net.store.one("SELECT detail FROM events WHERE kind='wall' AND detail LIKE "
                            "'the harvest cashed 3 landed wall(s) verbatim: lan_a, lan_b, lan_c'") is not None
          and out == "The harvest cashed 3 wall(s) verbatim: lan_a, lan_b, lan_c.",
          f"{ {k: (v['status'], v['best_score']) for k, v in late.items()} }")

    # -- 7. the knob: forensics()' exact flag rule, on its own settings home --
    print(".. check 7", flush=True)
    env_saved = os.environ.pop("DECOMP_VIBE_WALL_HARVEST", None)
    S = lambda data: types.SimpleNamespace(data=data)
    onoff = [
        (support.harvest_on(S({"wall_harvest": 0})), False, "a settings 0 is the deliberate off"),
        (support.harvest_on(S({"wall_harvest": "0"})), False, 'a settings "0" is the same off'),
        (support.harvest_on(S({"wall_harvest": False})), False, "a settings false is the off too"),
        (support.harvest_on(S({"wall_harvest": 1})), True, "a settings 1 keeps it running"),
        (support.harvest_on(S({})), True, "an absent key changes nothing at boot (the honest default ON)"),
        (support.harvest_on(S({"wall_harvest": "junk"})), True, "a mangled value stays honest-on"),
        (support.harvest_on(None), True, "no settings object at all stays the default"),
        (os.environ.__setitem__("DECOMP_VIBE_WALL_HARVEST", "0") or
         support.harvest_on(S({"wall_harvest": 1})), False, "the env var keeps its verbatim override (H10)"),
        (os.environ.__setitem__("DECOMP_VIBE_WALL_HARVEST", "1") or
         support.harvest_on(S({"wall_harvest": 0})), True, "env on beats a turned-off key"),
    ]
    os.environ.pop("DECOMP_VIBE_WALL_HARVEST", None)
    if env_saved is not None:
        os.environ["DECOMP_VIBE_WALL_HARVEST"] = env_saved
    check("the flag rule is forensics()' exact shape: only a zero quiets it, and the env var "
          "stays the documented override over the settings key",
          all(ok == want for ok, want, _ in onoff),
          "; ".join(f"{why}={ok}" for ok, want, why in onoff if ok != want) or f"{len(onoff)} cases")

    # -- 8. the off actually stops the lane, and build_mcp is its only filler --
    print(".. check 8", flush=True)
    before = len(judged)
    os.environ["DECOMP_VIBE_WALL_HARVEST"] = "0"
    out = net.harvest_walls("late")
    os.environ.pop("DECOMP_VIBE_WALL_HARVEST", None)
    if env_saved is not None:
        os.environ["DECOMP_VIBE_WALL_HARVEST"] = env_saved
    check("DECOMP_VIBE_WALL_HARVEST=0 quiets the whole lane (the off message names its knob, "
          "nothing compiles), and with no filler ever run the default ON is what all the "
          "checks above already exercised",
          out == "the wall harvest is off (wall_harvest): its knob's zero quieted it"
          and len(judged) == before
          and 'if "wall_harvest" in self.__dict__:' in net_src
          and "harvest_on(None)" in net_src,
          f"out={out[:50]!r} judged={len(judged) - before}")

    # -- 9. the walls() board carries its new line while walls stand --
    print(".. check 9", flush=True)
    text = net.walls("game")
    check("walls() tells the fleet the app cashes this itself now (line 3 of the header, after "
          "the two lines U4 pinned), and walls_brief still answers the way it always did",
          "### Walls of game: 3 function(s) behind 2 unlock(s)" in text
          and "when an unlock lands: compile_and_diff each parked best verbatim" in text
          and "harvest_walls() cashes this itself now" in text
          and net.walls_brief("game").startswith("Walls: 3 walled"),
          text.split("\n")[0] if not text else "header ok")

    # -- 10. the unbound-name canary: the whole patched package loads every name it uses --
    print(".. check 10", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    scoring.diff = _real_diff
    tmp.cleanup()
    print(f"\nJ25: {PASS} passed, {FAIL} failed", flush=True)
    return finish()


if __name__ == "__main__":
    sys.exit(main())
