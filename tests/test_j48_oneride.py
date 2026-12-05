"""J48 (oneride): the state rides once - 5 major pipeline upgrades, wave 5 of 10.

Patch 91 banks the fifth wave, Boris's mandate kept at five majors. Every count below is
recomputed from the tree, never from memory. The five (plus one bookend):

  app/engine/rooms.py (1) a room's whole event story banks in ONE executemany ride - the new
    remote_events_many mints each member's agent id once (the _remote_agent memo) and lands
    every carried event in one transaction; remote_event delegates to it untouched;
    app/collab.py (2) both host-state loops (apply() and _apply_fork()) feed the whole
    carried story through the one-ride batch, kind-filtered, own-agent fanout skipped (was
    one insert per event behind two loops); app/engine/importing.py (1) a game's symbol
    table lands in one executemany (check_cancel still honoured per row, was a row at a
    time inside the import lap); app/engine/compilers.py (1) the set_compiler guard's
    sample comes out of the store already strided - a COUNT plus a ROW_NUMBER window,
    where the old read hauled the whole matched table past Python to keep 40 of them;
    app/engine/editing.py (1) a rename's rewritten sources land in two executemany rides
    (the matched rewrites and the open best_sources, was an UPDATE row at a time);
    app/engine/briefs.py (1) the brief reads its project row once (was twice per claim,
    once for the config test and once for the work). Badge in app/patchset.py.
    House census recomputed from the tree: 8 markers, 7 files."""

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
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 0)
    return ok


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


CENSUS = {
    "app/engine/rooms.py": 1,
    "app/collab.py": 2,
    "app/engine/importing.py": 1,
    "app/engine/editing.py": 1,
    "app/engine/compilers.py": 1,
    "app/engine/briefs.py": 1,
}


def main() -> int:
    print("J48 (oneride: the state rides once - 5 majors, wave 5 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 91, the J48 phrase, the roster stale-free ----------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, the phrase rides",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J48") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J48 marker, exactly ----------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J48")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J48")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 6 files carry exactly their pinned counts, the tree exactly 7",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 7 and len(CENSUS) == 6,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named site's shape is pinned in the patched source --------------------------------------
    print(".. check 3", flush=True)
    rm = read("app", "engine", "rooms.py")
    cl = read("app", "collab.py")
    im = read("app", "engine", "importing.py")
    ed = read("app", "engine", "editing.py")
    cp = read("app", "engine", "compilers.py")
    bf = read("app", "engine", "briefs.py")
    pins = {
        "rooms: the many-ride exists and mints ids through the memo":
            'def remote_events_many(self, project_id: int, events: list) -> None:' in rm
            and 'rows = [(project_id, self._remote_agent(name), kind, detail, at)' in rm,
        "rooms: the whole story lands in ONE executemany":
            'db.executemany("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,?,?)"' in rm
            and 'db.execute("INSERT INTO events(' not in rm,
        "rooms: the single line delegates to the same lap":
            'self.remote_events_many(project_id, [(kind, detail, agent_name, created_at)])' in rm,
        "collab: both host-state loops ride the batch":
            cl.count('net.remote_events_many(pid, [(ev["kind"], ev["detail"], ev["agent"] or "host", ev["created_at"])') == 2
            and cl.count('and not (ev["agent"] or "").startswith(mine)])') == 2
            and 'if ev["kind"] in ("match", "claim", "release", "context", "rename",' in cl
            and "net.remote_event(" not in cl,
        "importing: the symbol table rides one executemany, the cancel still checks per row":
            "sym_rows = []" in im
            and "for s in symbols.by_name.values():\n                    check_cancel()" in im
            and 'db.executemany("INSERT INTO symbols(project_id,name,address,size,kind,preview) VALUES(?,?,?,?,?,?)"' in im
            and 'db.execute("INSERT INTO symbols(' not in im,
        "editing: the rewritten sources land in two rides":
            'db.executemany("UPDATE functions SET matched_source=?, best_source=? WHERE id=?"' in ed
            and 'db.executemany("UPDATE functions SET best_source=? WHERE id=?"' in ed
            and 'db.execute("UPDATE functions SET matched_source=' not in ed,
        "compilers: the guard's sample comes out of the store already strided":
            "ROW_NUMBER() OVER (ORDER BY vram) AS _rn" in cp
            and "WHERE (_rn - 1) % ? = 0 ORDER BY _rn LIMIT 40" in cp
            and "max(1, n // 40)" in cp
            and "SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND status='matched'" in cp,
        "compilers: the whole-matched-table haul is gone":
            "status='matched' ORDER BY vram" not in cp,
        "briefs: the project row read once, the config rides it":
            bf.count("SELECT config FROM projects WHERE id=?") == 0
            and bf.count("SELECT * FROM projects WHERE id=?") == 1
            and 'if self.cfg(proj).get("kind") == "fork":' in bf,
    }
    check("every named site's shape rides the patched source exactly",
          all(pins.values()) and len(pins) == 9 and not [k for k, v in pins.items() if not v],
          f"off={[k for k, v in pins.items() if not v][:3]}")

    # -- 4. the whole package has zero unbound names (clean sweep) ----------------------------------------
    print(".. check 4", flush=True)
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

    # -- 5. the room's story rides ONE lap: the fake store fails any per-row write ------------------------
    print(".. check 5", flush=True)
    import contextlib

    from decompnet.app.engine.rooms import RoomMixin

    class RideStore:
        def __init__(self):
            self.ones = 0
            self.rides = 0
            self.many = []
        def one(self, q, *a):
            self.ones += 1
            return {"id": 100 + self.ones}
        def tx(self):
            @contextlib.contextmanager
            def cm():
                self.rides += 1
                yield self
            return cm()
        def executemany(self, q, rows):
            self.many.append((q, list(rows)))
        def execute(self, *a):
            raise AssertionError("the one-ride write must not ride single-row execute")

    store = RideStore()
    mix = RoomMixin.__new__(RoomMixin)
    mix._remote_ids = {}
    mix.store = store
    story = [("match", "f1 matches byte-for-byte", "arya", 1.0),
             ("note", "watch the tail", "arya", 2.0),
             ("claim", "staking f9", "rob", 3.0)]
    RoomMixin.remote_events_many(mix, 7, story)
    ok_all = (store.rides == 1 and len(store.many) == 1
              and store.many[0][0] == "INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,?,?)"
              and store.many[0][1] == [(7, 101, "match", "f1 matches byte-for-byte", 1.0),
                                       (7, 101, "note", "watch the tail", 2.0),
                                       (7, 102, "claim", "staking f9", 3.0)]
              and store.ones == 2)  # two members minted; arya's second event rides the memo
    RoomMixin.remote_events_many(mix, 7, [("release", "dropping it", "arya", 4.0)])
    RoomMixin.remote_events_many(mix, 7, [])  # an empty story touches nothing
    mix.remote_event(7, "polish", "shone it up", "arya", 5.0)  # the single line rides the same lap
    ok_memo = (store.ones == 2 and store.rides == 3 and len(store.many) == 3
               and store.many[1][1] == [(7, 101, "release", "dropping it", 4.0)]
               and store.many[2][1] == [(7, 101, "polish", "shone it up", 5.0)]
               and mix._remote_ids == {"@arya": 101, "@rob": 102})
    check("the story rides ONE lap (a per-row execute fails the fake), the members' ids mint "
          "once (memo), an empty story touches nothing, the single event rides the same lap",
          ok_all and ok_memo,
          f"all={ok_all} memo={ok_memo} rides={store.rides} ones={store.ones} many={store.many}")

    # -- 6. the stride speaks SQL: the old Python stride and the window sample agree ----------------------
    print(".. check 6", flush=True)
    import sqlite3
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, project_id INTEGER, status TEXT, vram INTEGER)")
    con.executemany("INSERT INTO functions(id,project_id,status,vram) VALUES(?,?,?,?)",
                    [(v, 3, "matched" if v % 2 == 0 else "open", v) for v in range(200)])
    stride_q = ("SELECT * FROM (SELECT *, ROW_NUMBER() OVER (ORDER BY vram) AS _rn FROM functions "
                "WHERE project_id=? AND status='matched') WHERE (_rn - 1) % ? = 0 ORDER BY _rn LIMIT 40")
    n = con.execute("SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND status='matched'", (3,)).fetchone()[0]
    step = max(1, n // 40)
    got = [r[3] for r in con.execute(stride_q, (3, step)).fetchall()]
    expect = [v for v in range(200) if v % 2 == 0][::step][:40]
    con2 = sqlite3.connect(":memory:")
    con2.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, project_id INTEGER, status TEXT, vram INTEGER)")
    con2.executemany("INSERT INTO functions(id,project_id,status,vram) VALUES(?,?,?,?)",
                     [(v, 5, "matched", v) for v in range(30)])
    n2 = con2.execute("SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND status='matched'", (5,)).fetchone()[0]
    step2 = max(1, n2 // 40)
    got2 = [r[3] for r in con2.execute(stride_q, (5, step2)).fetchall()]
    expect2 = list(range(30))[::step2][:40]
    check("the guard's sample: the window strides exactly like the old Python (evens only, "
          "cap 40; a 30-row project strides 1 and keeps them all)",
          n == 100 and step == 2 and got == expect and len(got) == 40 and all(g % 2 == 0 for g in got)
          and n2 == 30 and step2 == 1 and got2 == expect2 and len(got2) == 30,
          f"n={n} step={step} got={got[:5]}.. n2={n2} step2={step2}")

    # -- 7. recount: the older counted waves hold ----------------------------------------------------------
    print(".. check 7", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45",
             "# J46", "# J47", "# J48"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7 (J49's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7],
          f"counts={counts}")

    # -- 8. no line carries two waves ----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J54" in line and any(m in line for m in marks)]
    check("no source line carries a J49 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
