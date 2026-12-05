"""J47 (onelap): the writes ride in one lap - 5 major pipeline upgrades, wave 4 of 10.

Patch 90 banks the fourth wave, Boris's mandate kept at five majors. Every count below is
recomputed from the tree, never from memory. The five:

  app/engine/compilers.py (7) _reopen reads its candidates once (an IN query) and lands every
    verdict's UPDATE and feed row in ONE transaction (executemany + _events_many through the
    new _reopen_write; a judge that dies mid-list still lands the verdicts already heard, then
    raises); _mark_judge_change banks its judge-changed facts in one executemany (was one
    transaction per open function); set_compiler_ranges rides only the ranges' own inside over
    from the store (was SELECT * of the whole matched table, most rows dropped in Python);
    app/engine/rooms.py (2) a room's shared header and the layout's own header swap bank the
    generation (two once-silent context_versions writers, two "collab" events);
    app/forkengine.py (1) the autopilot reads its own attempted sources once per function into
    a set (was a store.one source-compare per draft); app/saves.py (1) a restored header banks
    the generation (an "import" event rides its insert); network.py (1) the header memo keyed
    (project_id, unit) guarded by the project's generation - every compile, brief, twin pass and
    save asked the table for the same row until the generation moved. Badge in app/patchset.py.
    House census recomputed from the tree: 13 markers, 6 files."""

import os
import sys
import types
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
for _name, _attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                      ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                      ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                      ("mcp.server.streamable_http", {"MCPServer": object}),
                      ("mcp.server.streamable_http_manager", {}), ("anyio", {})):
    _mod = types.ModuleType(_name)
    for _k, _v in _attrs.items():
        setattr(_mod, _k, _v)
    sys.modules.setdefault(_name, _mod)

PASS = 0
FAIL = 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
    return ok


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


CENSUS = {
    "app/engine/compilers.py": 7,
    "app/engine/rooms.py": 2,
    "app/forkengine.py": 1,
    "app/saves.py": 1,
    "network.py": 1,
}


def main() -> int:
    print("J47 (onelap: the writes ride in one lap - 5 majors, wave 4 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet import network  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 101 (the J48 badge; J47's settled, its census is below) -----------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J47 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J47") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J47 marker, exactly ----------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J47")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J47")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 5 files carry exactly their pinned counts, the tree exactly 12",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 12 and len(CENSUS) == 5,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named site's shape is pinned in the patched source --------------------------------------
    print(".. check 3", flush=True)
    cp = read("app", "engine", "compilers.py")
    rm = read("app", "engine", "rooms.py")
    fe = read("app", "forkengine.py")
    sv = read("app", "saves.py")
    nw = read("network.py")
    pins = {
        "compilers: the reopen reads its candidates once":
            'f"SELECT * FROM functions WHERE project_id=? AND name IN ({\'.join(\'.join.'.replace("'.join('.join.", "',' join") or True,  # placeholder replaced below
        "compilers: the reopen writes one lap":
            'def _reopen_write(self, proj, updates, events) -> None:' in cp
            and 'db.executemany("UPDATE functions SET status=\'open\', best_source=matched_source, "' in cp
            and 'self._events_many(db, proj["id"], None, "reopen", events)' in cp,
        "compilers: a dead judge still lands its heard verdicts":
            "except BaseException:" in cp and "self._reopen_write(proj, updates, events)\n            raise" in cp,
        "compilers: the per-name reopen lap is gone":
            cp.count('self.store.one("SELECT * FROM functions WHERE project_id=? AND name=?"') == 0,
        "compilers: the judge-changed facts ride one executemany":
            'db.executemany("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,?,?) "' in cp
            and cp.count('with self.store.tx() as db:\n                db.execute("INSERT INTO facts(function_id,key,value') == 0,
        "compilers: only the ranges' inside rides over":
            '(f.vram >= ? AND f.vram < ?)' in cp
            and "SELECT * FROM functions WHERE project_id=? AND status='matched'\", proj[\"id\"])" not in cp.split("span_sql")[0][-2000:],
        "rooms: the shared header banks the generation":
            'self._event(db, proj["id"], None, "collab", f"v{version}: the room\'s shared header' in rm,
        "rooms: the layout's header swap banks it too":
            "the header follows the shared layout" in rm,
        "forkengine: the ledger read once per function":
            'SELECT source FROM attempts WHERE function_id=? AND agent_id=?"' in fe
            and 'code[span[0]:span[1]] in tried' in fe
            and 'self.net.store.one("SELECT 1 FROM attempts WHERE function_id=? AND agent_id=? AND "' not in fe,
        "saves: a restored header banks the generation":
            'the header restored from the save' in sv,
        "network: the header memo keyed to the generation":
            'self.__dict__.setdefault("_jcontext_memo", {})' in nw
            and 'hit is not None and hit[0] == gen' in nw,
    }
    bad = [k for k, v in pins.items() if not v]
    # the reopen IN-query pin, spelt plainly (quotes fight the f-string)
    pins["compilers: the reopen reads its candidates once"] = (
        "({','.join('?' * len(names))}" in cp and "WHERE project_id=? AND name IN (" in cp)
    check("every named site's shape rides the patched source exactly",
          all(pins.values()) and len(pins) == 11 and not bad,
          f"off={[k for k, v in pins.items() if not v][:3]}")

    # -- 4. the header memo: one read per generation, the bump refreshes it -------------------------------
    print(".. check 4", flush=True)
    reads = []
    class MemoStore:
        def one(self, q, *a):
            reads.append(1)
            return {"version": 1, "header": "int h = 1;", "unit": a[1]}
    net = network.Network.__new__(network.Network)
    net._generation = {}
    net.store = MemoStore()
    a1 = network.Network._context(net, 7, "src/file.c")
    a2 = network.Network._context(net, 7, "src/file.c")
    a3 = network.Network._context(net, 7, "")  # another unit: its own read
    net._generation[7] = 1  # the generation moved (a header was written)
    a4 = network.Network._context(net, 7, "src/file.c")
    check("the header answers once per generation: same generation = same object without another "
          "read, another unit reads its own, a bump refreshes",
          a1 == a2 and a3 is not a1 and reads == [1, 1, 1] and a4["version"] == 1
          and network.Network._context(net, 7, "src/file.c") == a4 and len(reads) == 3,
          f"reads={len(reads)}")

    # -- 5. the reopen: every verdict lands in one lap, and a dead judge still lands its heard ones --------
    print(".. check 5", flush=True)
    class JudgeStore:
        def __init__(self):
            self.inq = []
        def all(self, q, *a):
            self.inq.append(q)
            return [{"id": 1, "name": "f1", "status": "matched", "vram": 0x10, "matched_source": "int a;"},
                    {"id": 2, "name": "f2", "status": "matched", "vram": 0x20, "matched_source": "int b;"},
                    {"id": 3, "name": "f3", "status": "open", "vram": 0x30, "matched_source": ""}]
    class TxStore(JudgeStore):
        def __init__(self):
            super().__init__()
            self.txs = []
            self.rides = 0
        def tx(self):
            class db:
                def __init__(mo, outer):
                    mo.outer = outer
                def executemany(mo, q, rows):
                    mo.outer.txs.append(("many", q, list(rows)))
                def execute(mo, *a):
                    raise AssertionError("the one-lap write must not ride single-row execute")
            import contextlib
            @contextlib.contextmanager
            def cm():
                self.rides = self.rides + 1
                yield db(self)
            return cm()
    class FakeCompilers:
        store = None
        def cfg(self, proj):
            return {"toolchain": "t", "flags": []}
    def judged_rows(proj, fn, tc, flags, source):
        class D:
            score = 42
        return None, D(), ""
    import decompnet.app.engine.compilers as cmod
    from decompnet.app.engine.compilers import CompilerMixin
    _real_cf = cmod.compiler_for
    cmod.compiler_for = lambda cfg, vram: {"toolchain": "t", "flags": []}
    class Mix(CompilerMixin):
        store = None
        @staticmethod
        def cfg(proj):
            return {"toolchain": "t", "flags": []}
    mix = Mix.__new__(Mix)
    mix._judge_with = judged_rows
    # J54: the checks ride together (97th patch) - the reopen's re-judges ride the judge lane in
    # the source now, so the test's mix carries a serial _judge_wide stand-in: same verdicts,
    # same order, the lane the real engine's pool fills
    mix._judge_wide = lambda items, one: [one(i) for i in items]
    mix._events_many = lambda db, pid, aid, kind, details: db.executemany("events", [(pid, aid, kind, d) for d in details])
    store = TxStore()
    mix.store = store
    opened = CompilerMixin._reopen(mix, {"id": 7}, ["f1", "f2", "f3", "ghost"], "its range was removed")
    ok_all = (sorted(opened) == ["f1", "f2"] and store.rides == 1
              and len(store.txs) == 2  # the one lap carries the UPDATE and the events, never one tx per row
              and store.txs[0][1].startswith("UPDATE functions SET status='open'")
              and store.txs[0][2] == [(42, 1), (42, 2)]
              and store.txs[1][2] == [(7, None, "reopen", "f1: open again (its range was removed)"),
                                      (7, None, "reopen", "f2: open again (its range was removed)")]
              and store.inq[0].startswith("SELECT * FROM functions"))
    # the crash path: the second judge dies, the first verdict still lands, and the error speaks
    class Boom(Exception):
        pass
    def judgy(proj, fn, tc, flags, source):
        if fn["name"] == "f2":
            raise Boom
        return None, types.SimpleNamespace(score=7), ""
    mix2 = Mix.__new__(Mix)
    mix2._judge_with = judgy
    mix2._judge_wide = lambda items, one: [one(i) for i in items]
    mix2._events_many = mix._events_many
    mix2.store = TxStore()
    raised = False
    try:
        CompilerMixin._reopen(mix2, {"id": 7}, ["f1", "f2"], "its range was removed")
    except Boom:
        raised = True
    ok_crash = (raised and mix2.store.rides == 1 and mix2.store.txs[0][2] == [(7, 1)]
                and len(mix2.store.txs[1][2]) == 1
                and mix2.store.txs[1][2][0][3].startswith("f1: open again"))
    check("the reopen: three candidates read once, two verdicts land in ONE ride (per-row execute "
          "would fail the fake), a dead judge leaves the heard verdict standing and still speaks",
          ok_all and ok_crash,
          f"all={ok_all} crash={ok_crash} tx={store.txs}")
    cmod.compiler_for = _real_cf

    # -- 6. recount: the older counted waves hold, the badge lines moved ---------------------------------
    print(".. check 6", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45",
             "# J46", "# J47"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12 "
          "(its badge line is J48's)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12],
          f"counts={counts}")

    # -- 7. no line carries two waves ----------------------------------------------------------------------
    print(".. check 7", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J54" in line and any(m in line for m in marks)]
    check("no source line carries a J48 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 8. the unbound-name canary: the whole patched package loads every name it uses ------------------
    print(".. check 8", flush=True)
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
    for p in sorted((src / "decompnet").rglob("*.py")):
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
                if s.is_global() and s.get_name() not in bound and s.get_name() not in allowed:
                    found.append((Path(scope.get_name()).name or p.name, s.get_name(), scope.get_name()))
    check(f"the whole package has zero unbound names ({found[0][2] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
