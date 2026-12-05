"""J46 (widroads): the wide roads batch - 5 major pipeline upgrades, wave 3 of 10.

Patch 89 banks the third wave, Boris's mandate: five majors, not twenty smalls. Every count
below is recomputed from the tree, never from memory. The five:

  app/collab.py (2) the roster in three rides (Room._members_now: per-member agents scan +
    two functions-table laps -> one whole-origin helpers read, one GROUP BY matched counts,
    one claims join, grouped in hand); network.py (3) the repeat ledger's live order read once
    and ranked (per-verbatim-hit COUNT(*) attempts lap -> one per-pass ORDER BY id ranks map)
    and the batched events insert (_events_many) the claim lane rides; app/engine/judging.py
    (1) the claim lane writes its batch once (_batch_more: db.executemany + _events_many,
    the WHERE text the j-suite pins intact); app/twins.py (4) the twin lane walks with its
    list in hand (across_games + _across_projects: one IN(...) prefetch per other game and a
    live re-read gate before the attempt, the stale hand never rides it); app/knowledge.py
    (3) the proposal desk counts first (_word_counts/_may_reach multiset-overlap prefilter,
    the matcher stays the decider for every pair that can even reach it);
    app/patchset.py (1) the badge. House census recomputed from the tree: 14 markers, 6 files."""

import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
for _name, _attrs in (("starlette.applications", {"Starlette": object}),
                      ("starlette.requests", {"Request": object}),
                      ("starlette.responses", {"HTMLResponse": object, "JSONResponse": object, "Response": object}),
                      ("starlette.routing", {"Route": object})):
    _mod = types.ModuleType(_name)
    for _k, _v in _attrs.items():
        setattr(_mod, _k, _v)
    sys.modules.setdefault(_name, _mod)
sys.modules.setdefault("starlette", types.ModuleType("starlette"))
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
    "app/collab.py": 2,
    "app/engine/judging.py": 1,
    "app/knowledge.py": 3,
    "app/twins.py": 4,
    "network.py": 3,
}  # J52's badge roll moved patchset.py's marker out of J46's census (13 across 5 files now)


def main() -> int:
    print("J46 (widroads: the wide roads batch - 5 majors, wave 3 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet import network  # noqa: E402
    from decompnet.app import collab as collab_mod  # noqa: E402
    from decompnet.app import knowledge as knowledge_mod  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 101, the J46 phrase, nothing else moved --------------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J46 marker, exactly ----------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J46")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J46")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 5 files carry exactly their pinned counts, the tree exactly 13",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 13 and len(CENSUS) == 5,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named site's shape is pinned in the patched source --------------------------------------
    print(".. check 3", flush=True)
    co = read("app", "collab.py")
    jg = read("app", "engine", "judging.py")
    nw = read("network.py")
    tw = read("app", "twins.py")
    kn = read("app", "knowledge.py")
    pins = {
        "collab: the helpers read spans the origin":
            "SELECT id, name, owner FROM agents WHERE origin=? AND owner IS NOT NULL" in co,
        "collab: the matched counts grouped, not per member": "GROUP BY matched_agent_id" in co
        and 'f"SELECT COUNT(*) AS n FROM functions WHERE matched_agent_id IN' not in co,
        "collab: the working names from one join": "working_of.setdefault(c[\"aid\"], []).append(c[\"name\"])" in co
        and 'self.net.store.one(\n                f"SELECT COUNT(*) AS n FROM functions' not in co,
        "collab: the roster sums its matched counts in hand":
            'matched = sum(matched_of.get(a["id"], 0) for a in agents)' in co,
        "judging: the batch written once": 'db.executemany("INSERT INTO claims VALUES(?,?,?,?)"' in jg
        and 'self._events_many(db, proj["id"], agent.id, "claim", [r["name"] for r in rows])' in jg,
        "judging: the per-row claim lap is gone":
            'for r in rows:\n                db.execute("INSERT INTO claims VALUES(?,?,?,?)"' not in jg,
        "network: the batched events insert": 'def _events_many(self, db, project_id, agent_id, kind, details)' in nw
        and 'db.executemany("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,?,?)"' in nw,
        "network: the ledger ranked once": "ranks = None" in nw
        and "SELECT id FROM attempts WHERE function_id=? ORDER BY id" in nw,
        "network: the per-hit count lap is gone":
            'SELECT COUNT(*) AS n FROM attempts WHERE function_id=? AND id<=?' not in nw,
        "twins: the wanted list read once into hand":
            tw.count("wanted_ids = sorted({b for ids in wanted.values() for b in ids})") == 2
            and tw.count("','.join('?' * len(wanted_ids))") == 2,
        "twins: the live gate before the attempt":
            len([ln for ln in tw.splitlines()
                 if 'SELECT * FROM functions WHERE id=?", b_id' in ln and "J46" in ln]) == 2,
        "twins: the per-pair candidate lap is gone":
            'self.net.store.one("SELECT * FROM functions WHERE id=? AND ' + "status='open'" + '", b_id)' not in tw,
        "knowledge: the desk counts first":
            "def _may_reach(mine: dict[str, int], n_mine: int, theirs: list[str], ratio: float) -> bool:" in kn
            and "def _word_counts(words: list[str]) -> dict[str, int]:" in kn
            and '_may_reach(mine_counts, len(mine), _words(row["text"]), SAME_IDEA_RATIO)' in kn
            and 'and difflib.SequenceMatcher(None, mine, _words(row["text"])).ratio() >= SAME_IDEA_RATIO' in kn,
    }
    check("every named site's shape rides the patched source exactly",
          all(pins.values()) and len(pins) == 13,
          f"off={[k for k, v in pins.items() if not v][:3]}")

    # -- 4. the proposal desk: cheap counts first, the matcher decides only the reachable pairs ---------
    print(".. check 4", flush=True)
    import difflib
    opened = ["the compiler writes the flag twice when the guard inverts",
               "a room's host hands every helper the same header each lap",
               "the tool refuses to answer once the deadline has passed"]
    mine_text = "the compiler writes the flag twice when the guard inverts"
    seen = []
    real = difflib.SequenceMatcher
    class Guard:
        def __init__(self, *a, **k):
            seen.append(1)
            self._m = real(*a, **k)
        def ratio(self):
            return self._m.ratio()
    mine_w = knowledge_mod._words(mine_text)
    mine_c = knowledge_mod._word_counts(mine_w)
    difflib.SequenceMatcher = Guard
    try:
        hits_new = [row for row in opened
                    if knowledge_mod._may_reach(mine_c, len(mine_w), knowledge_mod._words(row),
                                                knowledge_mod.SAME_IDEA_RATIO)
                    and difflib.SequenceMatcher(None, mine_w, knowledge_mod._words(row)).ratio()
                    >= knowledge_mod.SAME_IDEA_RATIO]
    finally:
        difflib.SequenceMatcher = real
    hits_old = [row for row in opened
                if difflib.SequenceMatcher(None, mine_w, knowledge_mod._words(row)).ratio()
                >= knowledge_mod.SAME_IDEA_RATIO]
    check("the desk: cheap counts turn away every unrelated pair before the matcher, "
          "the verdicts the old full walk gave stay identical",
          hits_new == hits_old and len(seen) < len(opened) and hits_new,
          f"hits={len(hits_new)} matcher_runs={len(seen)}")
    sure = (knowledge_mod._may_reach({"a": 3, "b": 1}, 4, ["a"] * 1, 0.6) is False
            and knowledge_mod._may_reach({"a": 4}, 4, ["a", "a", "a", "a"], 0.6) is True)
    check("the bound is sound at both ends: an overlap under the ratio says no, an identical "
          "multiset says yes",
          sure, "")

    # -- 5. _events_many: one ride, the bump law unchanged ------------------------------------------------
    print(".. check 5", flush=True)
    class FakeDB:
        rows = []
        executes = []
        def executemany(self, q, rows):
            self.rows = rows
            self.executes.append(q)
        def execute(self, *a):
            raise AssertionError("the batched insert must not ride single-row execute")
    net = network.Network.__new__(network.Network)
    net._generation = {}
    db = FakeDB()
    network.Network._events_many(net, db, 7, 3, "claim", ["f1", "f2", "f3"])
    at = [r[4] for r in db.rows]
    check("the batched events insert: every row rides one executemany, one timestamp, "
          "'claim' bumps nothing",
          len(db.executes) == 1 and len(db.rows) == 3 and at[0] == at[2]
          and [r[3] for r in db.rows] == ["f1", "f2", "f3"]
          and all(r[0] == 7 and r[1] == 3 and r[2] == "claim" for r in db.rows)
          and net._generation == {},
          f"rows={db.rows} gen={net._generation}")
    network.Network._events_many(net, db, 7, 3, "context", ["a header changed"])
    check("the generation law rides unchanged: a kind that bumps, bumps once, a kind that "
          "doesn't, doesn't",
          net._generation == {7: 1}, f"gen={net._generation}")

    # -- 6. the ledger: one ranked read per pass ----------------------------------------------------------
    print(".. check 6", flush=True)
    from decompnet.network import source_hash  # J44's banked hash, the ledger's own key
    the_hash = source_hash("def x(): pass")
    ledger_reads = []
    class LedgerStore:
        def one(self, q, *a):
            if "judge-changed" in q:
                return None
            if "source FROM attempts" in q:
                return {"source": "def x(): pass"}
            raise AssertionError("no other store.one in this road: " + q[:60])
        def all(self, q, *a):
            if "ORDER BY a.id DESC" in q:
                return [{"id": 9, "score": 92, "at": 100.0, "agent_id": 4, "h": the_hash, "who": "her"}]
            if "ORDER BY id" in q and "SELECT id FROM attempts" in q:
                ledger_reads.append(1)
                return [(5,), (9,), (11,)]
            raise AssertionError("no other store.all in this road: " + q[:60])
    net2 = network.Network.__new__(network.Network)
    net2._generation = {}
    net2.store = LedgerStore()
    net2.stall_note = lambda fid, aid: ""
    agent = types.SimpleNamespace(id=4)
    fn = {"id": 44, "project_id": 7, "name": "x"}
    ctx = {"version": 1}
    out = network.Network.ledger_repeat_of(net2, agent, fn, ctx, "def x(): pass")
    check("the ledger: attempt numbers come from one ranked read (attempt #2 of the three-row "
          "ledger, one ORDER BY id pass, no count lap)",
          bool(out) and "attempt #2" in out["text"] and out["score"] == 92 and len(ledger_reads) == 1,
          f"reads={len(ledger_reads)} out={(out or {}).get('text', '')[:60]}")

    # -- 7. the roster: three rides, the same answer the per-member walk gave -----------------------------
    print(".. check 7", flush=True)
    class RosterStore:
        def __init__(mo):
            mo.rides = []
        def all(mo, q, *a):
            mo.rides.append(q.split("FROM")[1].split()[0])
            if "agents WHERE origin=? AND owner IS NULL" in q:
                return [{"id": 1, "name": "m1", "created_at": 5.0, "last_seen": None},
                        {"id": 2, "name": "m2", "created_at": 6.0, "last_seen": time.time()}]
            if "owner IS NOT NULL" in q:
                return [{"id": 11, "name": "m1.kate", "owner": "m1"},
                        {"id": 12, "name": "m1.sam", "owner": "m1"},
                        {"id": 21, "name": "m2.kim", "owner": "m2"}]
            if "GROUP BY matched_agent_id" in q:
                return [{"aid": 11, "n": 7}, {"aid": 12, "n": 9}, {"aid": 21, "n": 2}]
            if "FROM claims c JOIN functions f" in q:
                return [{"aid": 11, "name": "func_a"}, {"aid": 21, "name": "func_b"}]
            raise AssertionError("no other road in the roster: " + q[:60])
    room = collab_mod.Room.__new__(collab_mod.Room)
    room.net = types.SimpleNamespace(store=RosterStore())
    room.__dict__["slug"] = "netroom"  # the origin property answers collab:<slug>, no init needed
    out = collab_mod.Room._members_now(room)
    want = [
        {"name": "m1", "online": False, "agents": ["kate", "sam"], "matched": 16, "working": ["func_a"]},
        {"name": "m2", "online": True, "agents": ["kim"], "matched": 2, "working": ["func_b"]},
    ]
    got = [{k: m[k] for k in ("name", "online", "agents", "matched", "working")} for m in out]
    check("the roster: three rides over the store, the per-member answer rides whole "
          "(members ordered, counts summed, work listed, split names)",
          got == want and out[0]["joined"] == 5.0,
          f"got={got}")

    # -- 8. recount: the older counted waves hold, the badge lines moved -----------------------------------
    print(".. check 8", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11 (its badge lines are J46's now, exactly as "
          "each wave's own suite pins), J44's 24, J45's 28 (its badge line is J46's)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28],
          f"counts={counts}")

    # -- 9. no line carries two waves ----------------------------------------------------------------------
    print(".. check 9", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J46" in line and any(m in line for m in marks)]
    check("no source line carries a J46 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 10. the unbound-name canary: the whole patched package loads every name it uses ------------------
    print(".. check 10", flush=True)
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
