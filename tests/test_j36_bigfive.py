#!/usr/bin/env python3
"""J36 (the big five unlock, decomp-vibe-bigfive.patch) tests, cut from Boris's ask:
«big patch -> more performance 5 major points -> experimental unlock and all settings»
— a major-function wave like J13's preset and J28's full throttle, not a counted one:
one big patch, five measured performance points, an experimental unlock, and the
whole settings contract applied at install.

The five, each measured:
1. «the verdict rides once» — two lanes asking the same verdict at the same moment
   share one compile (the J28 wide weigh's accepted caveat, closed: its probe
   measured 79 judge calls wide against 64 serial; the share holds the line, a
   failing weigh is never shared as a false answer).
2. «the verdict survives the restart» — under the unlock, verdict memos persist in
   the store's verdict_memos table (bounded like the memory, VERDICT_MEMOS_KEPT
   4096, aged VERDICT_MEMOS_DAYS 30, pruned on VERDICT_MEMOS_PRUNE 256 banks), so
   the boot's sweep and every re-weigh stop re-buying verdicts an earlier run
   already paid for; the gate is honest: unlock off, nothing persists.
3. «the front stays set» — claim's queue-front now goes through a config-keyed
   cache (J23 measured the front's own build at 185-308 ms and the temp-table
   refill at ~65 ms per automatic claim; the cache builds once per config and
   validates by count + first id, ~0 ms; a config-text change rebuilds honestly,
   and a fresh connection re-materializes the cached ids without re-ranking).
4. «the disk stops waiting on every write» — the unlock sets the store's commits
   to synchronous=NORMAL under WAL (measured 567 -> 4872 commits/s on the write
   bench, 8.6x; the honest trade: a power loss rolls the last few commits back,
   never the database — which is why it rides the unlock and not the default).
5. «the ledger's signposts» — two indices each named by a query the 200k-event
   bench measured homeless: a release's own count (project, agent, kind) walked
   the project's releases (27.2 ms -> 0.055), and the agents' room GROUP BY
   sorted a whole project's feed (187 ms -> 11.8). The first cut tried four:
   the per-second poll's (project_id, created_at) and the notes' (project_id) are
   prefixes chain-78 already ships (the poll measured 0.006 ms as-is), and no
   query in the tree reads an events id slice — both duplicates and the id index
   were dropped, because every index on this table is paid on every insert.

The unlock itself (support.experimentalp) is the exact fastp shape: default OFF,
DECOMP_VIBE_EXPERIMENTAL wins when set (0 = deliberate off), the settings key
second, mangled or absent stays off; cli reads it at boot (the store follows it)
and build_mcp sizes the net's own flag with it, idempotently. And "all settings":
the installer (tools/set_fleet_settings.py) writes the WHOLE contract at last —
sixteen keys, the nine it already wrote plus eager, stuck, keepalive, the named
tunnel token (the one string), the wall harvest, the machine-derived weigh lanes
and the unlock's own key. The upstream verdict is unchanged since the
upgrade-check wave: the pinned base is still md5-identical to the newest release
(v1.0.10-alpha.3), the newest main still one wording-commit ahead, and the chain
still fails onto it only at patch #2 (tools.py:724) — re-pinning stays Boris's
call. J37 will carry the badge forward; this suite recomputes its census from
the tree, never from memory.

Run: python3 tests/test_j36_bigfive.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j36_bigfive.py"""
import os
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 6 files,
# 16 markers (J37 moved the badge to its own phrase; patchset.py's marker left with it).
CENSUS = {
    "app/cli.py": 2,
    # J37 moved the badge to its own phrase; patchset.py's '# J36' left with it (6 files, 16 markers)
    "app/rangecheck.py": 6,
    "app/support.py": 1,
    "app/tools.py": 2,
    "network.py": 4,
    "store.py": 1,
}


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def finish() -> int:
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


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
    print("J36 (the big five unlock: the five measured points, the unlock, all settings)")
    src = find_src()
    sys.path.insert(0, str(src))
    import importlib.machinery  # noqa: F401

    import _stubs  # noqa: F401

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

    sys.meta_path.append(_ElfStubFinder())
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

    global PASS, FAIL

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    from decompnet.app import (  # noqa: E402
        patchset,
        support,  # noqa: E402
        tools,
    )
    from decompnet.store import Store  # noqa: E402

    def read(*parts):
        return (Path(src, "decompnet", *parts)).read_text(encoding="utf-8")

    # -- 1. the badge the corner shows, and the one marker that rides it -- -- -- -- -- -- -- -- -
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: the seven files that carry the marker, exactly -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J36")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J36")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 6 files carry exactly their pinned counts, the tree exactly 16",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 16
          and len(CENSUS) == 6,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the verdict rides once + survives the restart: wiring and live -- -- -- -- -- -- -- -
    print(".. check 3", flush=True)
    from decompnet.app.rangecheck import (  # noqa: E402
        VERDICT_MEMOS_DAYS,
        VERDICT_MEMOS_KEPT,
        VERDICT_MEMOS_PRUNE,
        RangeChecks,
    )
    rc_src = read("app", "rangecheck.py")
    wiring = ("_memo_lock" in rc_src and "_inflight" in rc_src and "_memo_banks" in rc_src
              and VERDICT_MEMOS_KEPT == 4096 and VERDICT_MEMOS_PRUNE == 256 and VERDICT_MEMOS_DAYS == 30)

    class CountNet:
        def __init__(self, store, verdict, experimental):
            self.store, self.verdict, self.experimental = store, verdict, experimental
            self.calls = 0

        def _context(self, pid, unit):
            return None

        def _judge_with(self, proj, fn, tool, flags, source):
            self.calls += 1
            time.sleep(0.25)
            return (self.verdict,)

    tmp = tempfile.TemporaryDirectory()
    store = Store(Path(tmp.name) / "rc36.db")
    proj = {"id": 1, "config": "{}"}
    fn = {"id": 7, "size": 64, "unit": 4}
    label = ("mwccpsp-3.0.1-b219", ("-O3",))
    test_source = "int probe(void) { return 1; }"
    n1 = CountNet(store, True, False)
    rc1 = RangeChecks(n1)
    outs = []

    def lane():
        outs.append(rc1._judged(proj, fn, label, test_source))

    lanes = [threading.Thread(target=lane) for _ in range(2)]
    [t.start() for t in lanes]
    [t.join() for t in lanes]
    check("P1 two lanes ask the same verdict and one compile answers (wiring + live: 1 judge "
          "call for 2 lanes, the J28 caveat closed)",
          wiring and n1.calls == 1 and outs == [True, True],
          f"wiring={wiring} calls={n1.calls} outs={outs}")

    # -- 4. the verdict survives the restart: persisted, gated, honest -- -- -- -- -- -- -- -- -- -
    print(".. check 4", flush=True)
    rc2 = RangeChecks(CountNet(store, True, True))
    rc2._judged(proj, fn, label, test_source)
    row = store.one("SELECT v FROM verdict_memos")
    memo_read = RangeChecks(CountNet(store, False, True))  # the restart: a fresh instance, the store the same
    back = memo_read._judged(proj, fn, label, test_source)
    gate_off = RangeChecks(CountNet(store, False, False))
    back_off = gate_off._judged(proj, fn, label, test_source)
    check("P2 the memo banks under the unlock, reads before the judge across a restart, and "
          "the gate is honest (off: the judge is asked again)",
          row is not None and row["v"] == 1
          and back is True
          and gate_off.net.calls == 1 and back_off is False,
          f"row={dict(row) if row else None} back={back} back_off={back_off} calls={gate_off.net.calls}")
    scHEMA_src = read("store.py")
    check("P2 the store carries the memo's table beside it, and the unlock's lines wire "
          "(verdict_memos in SCHEMA, unlock_disk gated, cli reads experimentalp at boot)",
          "verdict_memos(k TEXT PRIMARY KEY, v INTEGER NOT NULL, at REAL NOT NULL)" in scHEMA_src
          and "def unlock_disk" in scHEMA_src
          and "experimentalp" in read("app", "cli.py")
          and "net.experimental = experimentalp(settings)" in read("app", "tools.py"),
          "-")

    # -- 5. the front stays set: the cache, the validation, the honest rebuild -- -- -- -- -- -- -
    print(".. check 5", flush=True)
    net_src = read("network.py")
    import json  # noqa: E402

    from decompnet.app.engine import RomNetwork  # noqa: E402
    CFG = json.dumps({"platform": "psp",
                      "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN", "size": 1,
                              "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
                      "suggestions": [{"status": "open", "t": 50.0, "function": "OLD_FN",
                                       "text": "a lead the fleet filed long ago"},
                                      {"status": "open", "t": 100.0, "function": "SPAN_FN"},
                                      {"status": "open", "t": 300.0, "function": "NEW_FN"}]})
    net = RomNetwork(Path(tmp.name) / "t36.db", Path(tmp.name))
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) VALUES(?,1,'',NULL,'',0)", (pid,))
        for nm in ("OLD_FN", "SPAN_FN", "NEW_FN"):
            db.execute("INSERT INTO functions(project_id,name,size,status,attempts,abandons) VALUES(?,?,64,'open',0,0)", (pid, nm,))
    real_front_ids = net._front_ids
    calls = {"n": 0}

    def counting_front_ids(proj, db):
        calls["n"] += 1
        return real_front_ids(proj, db)

    net._front_ids = counting_front_ids
    pj = net._project("board")
    with net.store.tx() as db:
        front1 = net._front_cached(pj, db)
        held = db.execute("SELECT COUNT(*) AS c FROM front_rank").fetchone()["c"]
        net._front_cached(pj, db)  # the hit
        db.execute("DELETE FROM front_rank")  # a fresh connection's empty table
        net._front_cached(pj, db)  # refill from the cache, not a rebuild
    check("P3 the front builds once per config, hits, and refills from the cache without "
          "re-ranking (1 _front_ids call for 3 asks, J23's 185-308 ms build paid once)",
          calls["n"] == 1 and len(front1) == 3 and held == 3
          and "front = self._front_cached(proj, db)" in net_src
          and "def _front_cached" in net_src,
          f"calls={calls['n']} front={front1} held={held}")
    with net.store.tx() as db:
        db.execute("UPDATE projects SET config=? WHERE id=?", (CFG + " ", pid))
    pj = net._project("board")
    with net.store.tx() as db:
        net._front_cached(pj, db)
    check("P3 a config-text change forces the honest rebuild (2nd _front_ids call) — any change "
          "at all rebuilds, never a stale front",
          calls["n"] == 2, f"calls={calls['n']}")

    # -- 6. the disk stops waiting on every write + the gate's truth table -- -- -- -- -- -- -- --
    print(".. check 6", flush=True)
    wob = Store(Path(tmp.name) / "w36.db")
    with wob.tx() as db:
        before = db.execute("PRAGMA synchronous").fetchone()[0]
    wob.unlock_disk()
    with wob.tx() as db:
        after = db.execute("PRAGMA synchronous").fetchone()[0]
    check("P4 unlock_disk sets synchronous=NORMAL under WAL (measured 567 -> 4872 commits/s; "
          "the power-loss trade is the unlock's, not the default's)",
          before == 2 and after == 1 and "PRAGMA synchronous=NORMAL" in read("store.py"),
          f"before={before} after={after}")
    os.environ.pop("DECOMP_VIBE_EXPERIMENTAL", None)
    off_default = support.experimentalp(types.SimpleNamespace(data={}))
    os.environ["DECOMP_VIBE_EXPERIMENTAL"] = "1"
    env_on = support.experimentalp(types.SimpleNamespace(data={}))
    os.environ["DECOMP_VIBE_EXPERIMENTAL"] = "0"
    env_off = support.experimentalp(types.SimpleNamespace(data={"experimental": True}))
    del os.environ["DECOMP_VIBE_EXPERIMENTAL"]
    key_on = support.experimentalp(types.SimpleNamespace(data={"experimental": True}))
    mangled = support.experimentalp(types.SimpleNamespace(data={"experimental": "yes please"}))
    check("the unlock's truth table (J55's full burst): default ON — a fresh install runs the "
          "experimental surface with nothing set — env first (0 = deliberate off), the settings "
          "key second, mangled rides the full-burst ON",
          off_default is True and env_on is True and env_off is False and key_on is True
          and mangled is True and "DECOMP_VIBE_EXPERIMENTAL" in read("app", "support.py"),
          f"default={off_default} env_on={env_on} env_off={env_off} key={key_on} mangled={mangled}")

    # -- 7. the ledger's signposts: the two measured indices and the three dropped -- -- -- -- --
    print(".. check 7", flush=True)
    names = {r["name"] for r in store.all("SELECT name FROM sqlite_master WHERE type='index'")}
    with store.tx() as db:
        plan2 = " ".join(r["detail"] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM events WHERE project_id=1 AND agent_id=1 AND kind='release'").fetchall())
        plan3 = " ".join(r["detail"] for r in db.execute(
            "EXPLAIN QUERY PLAN SELECT agent_id, MAX(created_at) FROM events WHERE project_id=1 GROUP BY agent_id").fetchall())
    check("P5 two signposts exist (release count, agents' room), the duplicates do not, and the "
          "planner rides them (27.2 ms -> 0.055 and 187 ms -> 11.8 on the 200k bench)",
          "idx_events_agent_kind_time" in names and "idx_events_agent_time" in names
          and "idx_events_agent" not in names
          and not ({"idx_events_project", "idx_events_room", "idx_notes_project"} & names)
          and "idx_events_detail " in plan2 + " " and "idx_events_agent_time" in plan3
          and "idx_events_agent " not in plan2 + " "
          and "idx_events_agent_kind_time ON events(agent_id, kind, created_at)" in scHEMA_src
          and "idx_events_agent ON events" not in scHEMA_src
          and "idx_events_agent_time ON events(project_id, agent_id, created_at)" in scHEMA_src
          and "idx_events_project ON events" not in scHEMA_src,
          f"have={sorted(n for n in names if n.startswith('idx_events'))} plan1={plan2!r}")

    # -- 8. all settings: the installer writes the whole sixteen-key contract -- -- -- -- -- -- --
    print(".. check 8", flush=True)
    helper = (HERE.parent / "tools" / "set_fleet_settings.py").read_text(encoding="utf-8")
    import subprocess  # noqa: E402
    with tempfile.TemporaryDirectory() as ihome:
        r = subprocess.run([sys.executable, str(HERE.parent / "tools" / "set_fleet_settings.py"),
                            "--home", ihome, "--report"], capture_output=True, text=True, timeout=60)
        report = r.stdout + r.stderr
    check("the installer's contract is sixteen keys and the unlock is pinned on (report says all "
          "of them; the token is the honest '')",
          r.returncode == 0 and "cf_token ''" in report and "experimental 1" in report
          and "wall_harvest 1" in report and "eager 2" in report and "stuck 900" in report
          and "keepalive 20" in report
          and "(os.cpu_count() or 2)" in helper and '"experimental": 1' in helper
          and 'STRINGS = {"cf_token"}' in helper and "not a usable string" in helper,
          f"rc={r.returncode} report={report[:120]!r}")

    # -- 9. the older counted waves still stand, and the badge rides alone -- -- -- -- -- -- -- --
    print(".. check 9", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
           "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36", "# J37",
             "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, J40's 9, J41's 10, J42's 79 (their badge lines "
          "are J43's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 10. no line carries two waves -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 10", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 11. the unbound-name canary: the whole patched package loads every name it uses -- -- --
    print(".. check 11", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
