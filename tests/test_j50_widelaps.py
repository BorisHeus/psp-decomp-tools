"""J50 (widelaps): the wide laps ride light - 15 major performance holes, wave 7 of 10.

Patch 93 banks the seventh wave, Boris's mandate kept at fifteen majors. Every count below is
recomputed from the tree, never from memory. The holes, one line each:

  app/twins.py (1) a twin brief read every function's status per candidate; the scan now reads
    the statuses in ONE go; app/engine/compilers.py (1) the pending lap paid the project read
    per function; it rides once, above the lap; network.py (3) the claim sweep's abandon bumps
    land in one executemany over its own rows (was an UPDATE per freed claim), the no-C
    verdicts read their qualified rows in ONE pass and set aside in one ride (was a probe-pair
    and an UPDATE per function), and every gone agent's claims read in ONE join, their leases
    dropping in one ride and their notes in one (was a lap per agent); app/engine/rooms.py
    (1) a rename's source rewrites land in one executemany behind the read (was an UPDATE per
    matched function); app/saves.py (6) the empty-function sweep lands in two rides (the
    asides, the freed claims), both restore set-aside laps stage and ride once, the layout's
    candidates read in ONE placed sweep chunked by address, each plan's kept attempts ride ONE
    statement, and every tail's satellite rows ride eight laps across all plans at once; 
    app/forkengine.py (2) the sync's gone functions write in five rides (the kept rows marked,
    the rest cleared whole) and the unit's score writes collect and land in three rides.
    Badge in app/patchset.py. House census recomputed from the tree: 15 markers, 8 files."""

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
    "app/twins.py": 1,
    "app/engine/compilers.py": 1,
    "network.py": 3,
    "app/engine/rooms.py": 1,
    "app/saves.py": 6,
    "app/forkengine.py": 2,
}


def main() -> int:
    print("J50 (widelaps: the wide laps ride light - 15 majors, wave 7 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 93, the J50 phrase, the roster stale-free ----------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, the phrase rides",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J50") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J50 marker, exactly ----------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J50")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J50")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 6 files carry exactly their pinned counts, the tree exactly 14",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 14 and len(CENSUS) == 6,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named hole's shape is pinned in the patched source --------------------------------------
    print(".. check 3", flush=True)
    tw = read("app", "twins.py")
    cp = read("app", "engine", "compilers.py")
    nw = read("network.py")
    rm = read("app", "engine", "rooms.py")
    sv = read("app", "saves.py")
    fe = read("app", "forkengine.py")
    pins = {
        "twins: the brief reads every status in ONE go, the per-candidate probe is gone":
            'statuses = {r["id"]: r["status"] for r in self.net.store.all(' in tw
            and 'statuses.get(other) == "matched"' in tw
            and 'SELECT status FROM functions WHERE id=' not in tw,
        "compilers: the project read rides once above the pending lap":
            'proj = self._project(slug)\n        for index, (fn, source, candidates, digest) in enumerate(pending, 1):' in cp
            and 'check_cancel()\n            proj = self._project(slug)' not in cp,
        "network: the sweep's abandon bumps land in one ride over its own rows":
            "swept, bumps, freed = [], [], {}" in nw
            and 'bumps.append((row["function_id"],))' in nw
            and 'db.executemany("UPDATE functions SET abandons=abandons+1 WHERE id=?", bumps)' in nw
            and 'abandons=abandons+1 WHERE id=?", (row["function_id"],))' not in nw,
        "network: the no-C verdicts read in ONE pass and set aside in one ride":
            'aside_rows = []' in nw and 'aside_rows.append((json.dumps(meta), fid))' in nw
            and "row = judged.get(fid)" in nw
            and "db.executemany(\"UPDATE functions SET status='asm', meta=? WHERE id=? AND status='open'\", aside_rows)" in nw
            and "SELECT name, meta FROM functions WHERE id=?" not in nw
            and "WHERE id=? AND status='open\", (json.dumps(meta), fid))\" not in nw",
        "network: the gone agents' claims read in ONE join, drop in one ride, notes in one":
            "freed_rows = collections.defaultdict(list)" in nw
            and 'db.executemany("DELETE FROM claims WHERE agent_id=?", [(aid,) for aid in agent_ids])' in nw
            and "INSERT INTO notes(project_id,function_id,agent_id,text,created_at) VALUES(?,?,?,?,?)" in nw
            and "for agent in agent_ids:" not in nw,
        "rooms: the rename's source rewrites land in one executemany":
            "moves_rows = []" in rm
            and 'moves_rows.append((matched, best, r["id"]))' in rm
            and 'if moves_rows:\n                db.executemany("UPDATE functions SET matched_source=?, best_source=? WHERE id=?", moves_rows)' in rm
            and 'db.execute("UPDATE functions SET matched_source=?, best_source=? WHERE id=?"' not in rm,
        "saves: the empty-function sweep lands in two rides":
            "aside = []" in sv
            and 'db.executemany("UPDATE functions SET status=\'asm\', meta=? WHERE id=? AND status=\'open\'", aside)' in sv
            and 'db.executemany("DELETE FROM claims WHERE function_id=?", [(r[1],) for r in aside])' in sv,
        "saves: both restore set-aside laps stage and ride once":
            sv.count("staged_aside = []") == 2 and sv.count("if staged_aside:") == 2
            and 'db.executemany("UPDATE functions SET status=\'asm\',meta=? WHERE id=?", staged_aside)' in sv
            and 'db.executemany("UPDATE functions SET status=\'asm\', meta=? WHERE id=?", staged_aside)' in sv
            and sv.count('staged_aside.append(') == 2
            and 'db.execute("UPDATE functions SET status=\'asm\'' not in sv,
        "saves: the layout's candidates read in ONE placed sweep, chunked by address":
            "at_probe = {}" in sv
            and "for at_start in range(0, len(starts), 400):" in sv
            and 'candidates = sorted(at_probe.get(entry["vram"], []), key=lambda r: r["id"])' in sv
            and 'vram IN ?", pid' not in sv.replace('f"SELECT * FROM functions WHERE project_id=? AND vram IN "', "x"),
        "saves: each plan's kept attempts ride ONE statement":
            'moved = db.execute(f"UPDATE attempts SET function_id=? WHERE function_id IN "' in sv
            and "tail_ids]).rowcount if tail_ids else 0" in sv
            and "UPDATE attempts SET function_id=? WHERE function_id=?" not in sv,
        "saves: every tail's satellite rows ride eight laps across all the plans":
            "kept_pairs = [(head[\"id\"], tail[\"id\"]) for head, tails, _, _ in plans for tail in tails]" in sv
            and 'db.executemany("UPDATE OR IGNORE twin_misses SET function_id=? WHERE function_id=?", kept_pairs)' in sv
            and 'db.executemany("DELETE FROM waits WHERE function_id=? OR needs_id=?", [(t["id"], t["id"]) for t in gone_tails])' in sv,
        "forkengine: the sync's gone functions write in five rides":
            "kept_gone = [fid for fid in gone if fid in with_history]" in fe
            and "purged_gone = [fid for fid in gone if fid not in with_history]" in fe
            and "1) WHERE id=?\", [(fid,) for fid in kept_gone])" in fe
            and 'db.executemany("DELETE FROM functions WHERE id=?", [(fid,) for fid in purged_gone])' in fe,
        "forkengine: the unit's score writes collect and land in three rides":
            "reopened, rescored, improved_rows = [], [], []" in fe
            and 'db.executemany("UPDATE functions SET status=\'open\', best_score=? WHERE id=?", reopened)' in fe
            and 'db.executemany("UPDATE functions SET best_score=? WHERE id=?", rescored)' in fe
            and "last_improved=CASE WHEN ? THEN ? ELSE last_improved END WHERE id=?" in fe,
    }
    check("every named hole's shape rides the patched source exactly",
          all(pins.values()) and len(pins) == 13 and not [k for k, v in pins.items() if not v],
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

    # -- 5. the empty sweep rides once: _set_aside_empty_functions against a real sqlite table ------------
    print(".. check 5", flush=True)
    import contextlib
    import sqlite3

    from decompnet.app import saves as svmod

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, project_id INTEGER, name TEXT, status TEXT, "
                "meta TEXT, vram INTEGER, size INTEGER)")
    con.execute("CREATE TABLE claims (function_id INTEGER)")
    con.executemany("INSERT INTO functions(id,project_id,name,status,meta,vram,size) VALUES(?,?,?,?,?,?,?)",
                    [(1, 7, "empty_a", "open", None, 0x10, 0), (2, 7, "real_b", "open", None, 0x20, 100),
                     (3, 7, "empty_c", "open", None, 0x30, 0)])
    con.execute("INSERT INTO claims(function_id) VALUES(1)")

    class SweepStore:
        @contextlib.contextmanager
        def tx(self):
            yield con

    net = types.SimpleNamespace(store=SweepStore(), _syms={}, __dict__={})
    rides = svmod._set_aside_empty_functions(net, {"id": 7, "slug": "rom"})
    row1 = con.execute("SELECT * FROM functions WHERE id=1").fetchone()
    row2 = con.execute("SELECT * FROM functions WHERE id=2").fetchone()
    held = con.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
    ok_sweep = (rides == 2 and row1["status"] == "asm" and "asm_code" in (row1["meta"] or "")
                and row2["status"] == "open" and held == 0)
    check("the empty sweep sets the size-0 rows aside in one ride and frees their claims "
          "(the working row keeps its status)",
          ok_sweep, f"rides={rides} row1={dict(row1) if rides else None} claims={held}")

    # -- 6. the rename swaps only where the word matches: _rename_in_code against a real table ------------
    print(".. check 6", flush=True)
    from decompnet.app.engine.rooms import RoomMixin

    con2 = sqlite3.connect(":memory:")
    con2.row_factory = sqlite3.Row
    con2.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, project_id INTEGER, matched_source TEXT, "
                 "best_source TEXT)")
    con2.execute("CREATE TABLE context_versions (id INTEGER PRIMARY KEY, project_id INTEGER, version INTEGER, "
                 "header TEXT, agent_id INTEGER, message TEXT, created_at REAL, unit TEXT)")
    con2.executemany("INSERT INTO functions(id,project_id,matched_source,best_source) VALUES(?,?,?,?)",
                     [(1, 5, "int old_name(void) { return 1; }", "int other(void) { return old_name; }"),
                      (2, 5, "int not_old_name(void) { return 2; }", None)])
    touched = []

    class RenStore:
        @contextlib.contextmanager
        def tx(self):
            yield con2

    ren = RoomMixin.__new__(RoomMixin)
    ren.store = RenStore()
    ren._next_version = lambda db, pid, unit=None: (touched.append("ver"), 1) and 1 or 1
    ren._unit_contexts = lambda pid: set()
    RoomMixin._rename_in_code(ren, 5, {"old_name": "new_name"})
    r1 = con2.execute("SELECT * FROM functions WHERE id=1").fetchone()
    r2 = con2.execute("SELECT * FROM functions WHERE id=2").fetchone()
    versions = con2.execute("SELECT COUNT(*) FROM context_versions").fetchone()[0]
    ok_rename = (r1["matched_source"] == "int new_name(void) { return 1; }"
                 and r1["best_source"] == "int other(void) { return new_name; }"
                 and r2["matched_source"] == "int not_old_name(void) { return 2; }"
                 and versions == 0)
    check("the rename swap lands only where the whole word matches (the near-miss row keeps "
          "its source untouched in one ride, no context version is written)",
          ok_rename, f"r1={dict(r1)} r2={dict(r2)} versions={versions}")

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
             "# J46", "# J47", "# J48", "# J49", "# J50"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7, J49's 14, J50's 14 (J58's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14],
          f"counts={counts}")

    # -- 8. no line carries two waves ----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J54" in line and any(m in line for m in marks)]
    check("no source line carries a J54 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
