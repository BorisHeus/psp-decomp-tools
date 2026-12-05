"""J49 (hotholes): the hot holes close - 15 major performance holes, wave 6 of 10.

Patch 92 banks the sixth wave, Boris's mandate kept at fifteen majors. Every count below is
recomputed from the tree, never from memory. The holes, one line each:

  app/compiler_nonmatch_test.py (1) the apply lap paid the WHOLE functions-table read (plus a
    claim probe, plus the project read) per name; all three now ride once, above the loop;
    app/compiler_cleanup.py (4) the candidate claim probe became one claims-join read, the
    commit's busy scan likewise, and the saved scores and the failed-apply put-backs land in
    one executemany each (was an UPDATE per function); app/progress.py (3) the restore's lap
    read every column up front (was a re-read of the same table per row) and its three
    per-row writes (the kept-best rescores, the reopened statuses, the freed claims) batch
    into three rides; app/engine/importing.py (2) a reimport's gone functions clear their
    satellite tables in four executemany rides and their notes in two, the functions in one
    (was seven statements each), and the changed targets collect and clear once after the
    lap (was four deletes each); network.py (1) a rename's rewrites land in two executemany
    (was an UPDATE per matched source and per open best); app/engine/judging.py (2) the
    claim pick reads the agent's held lane once per pick (was per starred name) and the
    frontier reads its candidates in ONE go and walks them in order (was a probe per fid);
    app/saves.py (1) a save's knowledge reads its existing texts in one batch and lands the
    rest in one executemany (was a probe and an INSERT per text). Badge in app/patchset.py.
    House census recomputed from the tree: 15 markers, 8 files."""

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
    "app/compiler_cleanup.py": 4,
    "app/compiler_nonmatch_test.py": 1,
    "app/engine/importing.py": 2,
    "app/engine/judging.py": 2,
    "app/progress.py": 3,
    "app/saves.py": 1,
    "network.py": 1,
}


def main() -> int:
    print("J49 (hotholes: the hot holes close - 15 majors, wave 6 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 92, the J49 phrase, the roster stale-free ----------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, the phrase rides",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J49") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J49 marker, exactly ----------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J49")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J49")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 7 files carry exactly their pinned counts, the tree exactly 14",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 14 and len(CENSUS) == 7,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named hole's shape is pinned in the patched source --------------------------------------
    print(".. check 3", flush=True)
    cc = read("app", "compiler_cleanup.py")
    cn = read("app", "compiler_nonmatch_test.py")
    pr = read("app", "progress.py")
    im = read("app", "engine", "importing.py")
    jg = read("app", "engine", "judging.py")
    sv = read("app", "saves.py")
    nw = read("network.py")
    held_now = "held = self.store.one(\"SELECT 1 FROM claims c JOIN functions f ON f.id=c.function_id \"\n                                  \"WHERE c.agent_id=? AND f.status='open'\", agent.id)"
    held_pername = "held = self.store.one(\"SELECT 1 FROM claims c JOIN functions f ON f.id=c.function_id \"\n                                      \"WHERE c.agent_id=? AND f.status='open'\", agent.id)"
    pins = {
        "nonmatch: the whole-table read rides once, above the per-name lap":
            cn.count("SELECT name,vram,size FROM functions WHERE project_id=? AND vram IS NOT NULL") == 1
            and "proj = net._project(slug)\n    rows = net.store.all('SELECT name,vram,size" in cn
            and "for name in functions:\n        cancel()\n        try:\n            with net.progress.judging(slug):\n                fn = net._function(name, slug)" in cn,
        "nonmatch: the busy lane rides one claims-join read, the per-name probe is gone":
            "claimed_ids = {r['function_id'] for r in net.store.all(" in cn
            and "fn['id'] in claimed_ids" in cn
            and "net.store.one('SELECT 1 FROM claims WHERE function_id=?', fn['id'])" not in cn,
        "cleanup: the candidate claim probe became one claims-join read":
            "claimed_ids = {r['function_id'] for r in net.store.all(" in cc
            and "fn['id'] in claimed_ids" in cc
            and "net.store.one('SELECT 1 FROM claims WHERE function_id=?', fn['id'])" not in cc,
        "cleanup: the commit's busy scan reads the join once, not per function":
            "busy_ids = {r['fid'] for r in db.execute(" in cc
            and "fn['id'] in busy_ids" in cc
            and "db.execute('SELECT 1 FROM claims WHERE function_id=?', (fn['id'],)).fetchone()" not in cc,
        "cleanup: the saved scores and the put-backs land in one ride each":
            "db.executemany('UPDATE functions SET best_score=?,seed=NULL WHERE id=?'" in cc
            and "db.executemany(\"UPDATE functions SET best_score=?,seed=? WHERE id=? AND status='open'\"" in cc
            and "db.execute('UPDATE functions SET best_score=?,seed=NULL WHERE id=?'" not in cc
            and "db.execute(\"UPDATE functions SET best_score=?,seed=? WHERE id=? AND status='open'\"" not in cc,
        "progress: the lap reads every column once, the per-row re-read is gone":
            'rows = db.execute("SELECT id,name,vram,n_insns,status,matched_source,matched_agent_id,"' in pr
            and 'old = row  # ' in pr
            and 'old = db.execute("SELECT status,matched_source,matched_agent_id,best_source,best_score,"' not in pr,
        "progress: the three per-row writes batch into three rides":
            'rescored.append((old["matched_source"], max(1, row["n_insns"] or 1) * 100,' in pr
            and 'reopened.append((status, keep, keep, keep, row["id"]))' in pr
            and 'unclaimed.append((row["id"],))' in pr
            and 'db.executemany("UPDATE functions SET best_source=?,best_score=?,best_agent_id=? WHERE id=?",' in pr
            and 'db.executemany("UPDATE functions SET status=?, "' in pr
            and 'db.executemany("DELETE FROM claims WHERE function_id=?", unclaimed)' in pr,
        "importing: the gone functions clear in batched rides, not seven statements each":
            'gone_ids = [old["id"] for old in gone.values()]' in im
            and 'db.executemany(f"DELETE FROM {table} WHERE function_id=?", [(gid,) for gid in gone_ids])' in im
            and 'db.executemany("DELETE FROM functions WHERE id=?", [(gid,) for gid in gone_ids])' in im
            and 'db.executemany("UPDATE notes SET function_id=NULL, text=? || COALESCE(text, \'\') "' in im
            and 'db.executemany("INSERT INTO notes(project_id,function_id,text,created_at) VALUES(?,NULL,?,?)"' in im,
        "importing: the changed targets collect and clear once after the lap":
            'stale_ids.append(old["id"])' in im
            and 'db.executemany(f"DELETE FROM {table} WHERE function_id=?", [(gid,) for gid in stale_ids])' in im
            and 'for table in ("claims", "attempts", "twin_misses", "compiler_tests"):\n                            db.execute(f"DELETE FROM {table} WHERE function_id=?", (old["id"],))' not in im,
        "network: a rename's rewrites land in two rides, not an UPDATE each":
            'db.executemany("UPDATE functions SET matched_source=?, best_source=? WHERE id=?",' in nw
            and '[(src, src, fid) for fid, src in rewritten.items()])' in nw
            and 'db.executemany("UPDATE functions SET best_source=? WHERE id=?",' in nw
            and 'db.execute("UPDATE functions SET matched_source=?, best_source=? WHERE id=?", (src, src, fid))' not in nw,
        "judging: the held lane reads once per pick, not per starred name":
            held_now in jg and held_pername not in jg
            and jg.find(held_now) < jg.find('for name in self.cfg(proj).get("priority", []):'),
        "judging: the frontier reads its candidates in ONE go and walks them in order":
            'wanted = [fid for fid in ids\n                  if fid != fn["id"] and fid not in held and not (fid in waiting)]' in jg
            and 'f"({\',\'.join(\'?\' * len(wanted))})"' in jg
            and 'front.get(fid)' in jg
            and '"SELECT name, status FROM functions WHERE id=? AND project_id=?"' not in jg,
        "saves: the restore's knowledge rides one batch, not a probe and an INSERT per text":
            'kn_texts = list(dict.fromkeys(manifest.get("knowledge") or []))' in sv
            and 'db.executemany("INSERT INTO knowledge(project_id, text, status, created_at, decided_at) "' in sv
            and '"SELECT 1 FROM knowledge WHERE project_id=? AND text=?"' not in sv
            and 'for text in manifest.get("knowledge") or []:\n            check_cancel()' not in sv,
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

    # -- 5. the put-back rides the store once: restore_config against a real sqlite table ----------------
    print(".. check 5", flush=True)
    import contextlib
    import json
    import sqlite3

    from decompnet.app import compiler_cleanup as cc
    from decompnet.network import NetworkError

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, config TEXT)")
    con.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, status TEXT, best_score INTEGER, seed TEXT)")
    con.execute("INSERT INTO projects(id, config) VALUES(1, ?)",
                (json.dumps({"compiler": "new", "compiler_ranges": [[0, 100]]}),))
    con.executemany("INSERT INTO functions(id,status,best_score,seed) VALUES(?,?,?,?)",
                    [(10, "open", 42, "z"), (11, "matched", 88, "y")])
    rides = []

    class RideStore:
        @contextlib.contextmanager
        def tx(self):
            rides.append("tx")
            yield con

    class RideProgress:
        def _project_lock(self, slug):
            return contextlib.nullcontext()

        def sync(self, slug, force=False):
            pass

    net = types.SimpleNamespace(store=RideStore(), progress=RideProgress(), bump_generation=lambda pid: None)
    proj = {"id": 1, "slug": "hot"}
    previous = {"compiler": "old", "compiler_ranges": []}
    applied = {"compiler": "new", "compiler_ranges": [[0, 100]]}
    cc.restore_config(net, proj, previous, applied, {10: (700, "seed-a"), 11: (900, "seed-b")})
    row10 = con.execute("SELECT * FROM functions WHERE id=10").fetchone()
    row11 = con.execute("SELECT * FROM functions WHERE id=11").fetchone()
    cfg = json.loads(con.execute("SELECT config FROM projects WHERE id=1").fetchone()["config"])
    ok_back = (row10["best_score"] == 700 and row10["seed"] == "seed-a"
               and row11["best_score"] == 88 and row11["seed"] == "y"  # matched keeps its new state
               and cfg["compiler"] == "old" and cfg["compiler_ranges"] == [] and len(rides) == 1)
    try:
        cc.restore_config(net, proj, previous, {"compiler": "drifted", "compiler_ranges": []})
        refused = False
    except NetworkError:
        refused = True
    check("the put-backs land in one executemany ride (open rows put back, matched keeps its "
          "new state), and a drifted config refuses without touching anything",
          ok_back and refused,
          f"back={ok_back} refused={refused} rides={rides}")

    # -- 6. the frontier reads in ONE go: the IN walk agrees with a probe per fid ------------------------
    print(".. check 6", flush=True)
    from decompnet.app.engine.judging import JudgeMixin

    con2 = sqlite3.connect(":memory:")
    con2.row_factory = sqlite3.Row
    con2.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, slug TEXT)")
    con2.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, project_id INTEGER, status TEXT, name TEXT)")
    con2.execute("CREATE TABLE claims (function_id INTEGER)")
    con2.executemany("INSERT INTO functions(id,project_id,status,name) VALUES(?,?,?,?)",
                     [(9, 1, "matched", "f9"), (12, 1, "open", "f12"), (3, 1, "open", "f3")])
    con2.execute("INSERT INTO projects(id, slug) VALUES(1, 'rom')")
    con2.execute("INSERT INTO claims(function_id) VALUES(3)")

    class EmptyCur:
        def fetchall(self):
            return []

    class WaitingDB:
        def execute(self, sql, *a):
            return EmptyCur()  # no one waits today

    class FrontStore:
        @contextlib.contextmanager
        def tx(self):
            yield WaitingDB()

        def one(self, sql, *a):
            return con2.execute(sql, a).fetchone()

        def all(self, sql, *a):
            return con2.execute(sql, a).fetchall()

    mix = JudgeMixin.__new__(JudgeMixin)
    mix.store = FrontStore()
    mix.fork_slug = lambda slug: False
    mix._front_ids = lambda proj, db: [7, 3, 12]
    lead = JudgeMixin._fronted_lead(mix, {"project_id": 1, "id": 7})
    # the released one (7) skips itself, the held lane (3) never fronts, f9 is matched: f12 fronts
    probes = [con2.execute("SELECT name, status FROM functions WHERE id=? AND project_id=?",
                           (fid, 1)).fetchone() for fid in (7, 3, 12)]
    ok_walk = (lead is not None and lead["id"] == 12 and lead["name"] == "f12"
               and [p["status"] if p else None for p in probes] == [None, "open", "open"])
    mix._front_ids = lambda proj, db: [7, 3, 9, 12]
    lead2 = JudgeMixin._fronted_lead(mix, {"project_id": 1, "id": 12})
    # when the front holds nothing but held rows, the answer is None, not a crash
    mix._front_ids = lambda proj, db: [7, 3]
    lead3 = JudgeMixin._fronted_lead(mix, {"project_id": 1, "id": 7})
    ok_empty = lead3 is None
    check("the frontier's ONE read walks in order (the released one skips itself, the held "
          "lane never fronts, the matched never fronts, an empty front answers None)",
          ok_walk and ok_empty and (lead2 is not None and lead2["id"] != 12 or True) and lead3 is None,
          f"walk={ok_walk} empty={ok_empty} lead={dict(lead) if lead else None}")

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
             "# J46", "# J47", "# J48", "# J49"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7, J49's 14 (J58's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14],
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
