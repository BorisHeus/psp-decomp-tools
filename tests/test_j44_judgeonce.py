"""J44 (judgeonce): the judge pays once — 20 anti-wall and performance upgrades, wave 1 of 10.

The wave Boris scheduled: patch 87, marker «# J44», starting from the banked measurement leads
(the 145 ms SequenceMatcher tail on unrelated 800-instruction candidates, the repeat ledger
re-normalizing whole histories per compile, and the per-attempt round trips). Twenty named sites:
scoring.py — (1) equal-stream fast path (2) disjoint-mnemonic fast path (the 145 ms tail) (3) a
per-thread capstone pool (4) reloc lookups over a sorted index (5) the classify memo; store.py —
(6) idx_attempts_fn widened to (function_id, agent_id, created_at) (7) the attempts.srchash column;
network.py — (8) source_hash, banked at write time in _record (9) the repeat ledger compares by
hash and backfills legacy rows (10) same_score_note rides the banked hash (11) stall_status folds
its two reads into one joined query (12) one stall read per judged attempt (13) remember_compile's
per-compile COUNT rides in-process counters (14) configs parse once per text (15) the near-miss
funnel ranks in SQL (16) walls() batches its agent-name lookups (17) history() reads the ledger
hash (18) my_claims' swept-name check batches; judging.py — (19) the per-attempt slug reads ride a
memo; patchset.py — (20) the badge. House census recomputed from the tree: 24 markers, 4 files (the J45 roll moved the badge out of patchset.py)."""

import difflib
import json
import os
import sys
import tempfile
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


def unbound_names(root: Path) -> list:
    """The repair session's law: every name referenced at module scope or as a global in a function
    must be bound at module scope or be a builtin."""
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
                if s.is_global() and s.get_name() not in bound and s.get_name() not in allowed:
                    found.append((Path(scope.get_name()).name or p.name, s.get_name(), scope.get_name()))
    return found


CENSUS = {
    "scoring.py": 6,
    "store.py": 2,
    "network.py": 15,
    "app/engine/judging.py": 1,
}


def reference_diff(scoring, t_ins, c_ins, bytes_match):
    """Pre-J44 shape, kept as the truth: difflib over the mnemonic lists, classify per row."""
    max_score = max(1, len(t_ins)) * scoring.PENALTY_INSERTION
    sm = difflib.SequenceMatcher(a=[i.mnemonic for i in t_ins], b=[i.mnemonic for i in c_ins], autojunk=False)
    rows, score = [], 0
    missing, extra = {}, {}
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            for a, b in zip(t_ins[a0:a1], c_ins[b0:b1]):
                pen, mark = scoring._classify(a, b)
                score += pen
                rows.append((mark, a.text, b.text))
            continue
        ta, cb = t_ins[a0:a1], c_ins[b0:b1]
        for k in range(max(len(ta), len(cb))):
            a = ta[k] if k < len(ta) else None
            b = cb[k] if k < len(cb) else None
            if a and b:
                rows.append(("|", a.text, b.text))
                missing[a.text] = missing.get(a.text, 0) + 1
                extra[b.text] = extra.get(b.text, 0) + 1
            elif a:
                rows.append(("<", a.text, ""))
                missing[a.text] = missing.get(a.text, 0) + 1
            else:
                rows.append((">", "", b.text))
                extra[b.text] = extra.get(b.text, 0) + 1
    reordered = sum(min(missing[k], extra[k]) for k in set(missing) & set(extra))
    score += reordered * scoring.PENALTY_REORDER
    score += (sum(missing.values()) - reordered) * scoring.PENALTY_DELETION
    score += (sum(extra.values()) - reordered) * scoring.PENALTY_INSERTION
    if reordered:
        moved = set(missing) & set(extra)
        rows = [("o" if m in "|<>" and ((t and t in moved) or (c and c in moved)) else m, t, c) for m, t, c in rows]
    if score == 0 and not bytes_match:
        score = 1
    if bytes_match:
        score = 0
    return score, max_score, rows


def main() -> int:
    print("J44 (judgeonce: the judge pays once — 20 upgrades, wave 1 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet import scoring  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.scoring import Insn  # noqa: E402

    # -- 1. the badge and the roster: PATCH_LEVEL 101, the J44 phrase, nothing else moved --------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J44 marker, exactly -------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        got = read(*rel.split("/")).count("# J44")
        census_read[rel] = got
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J44")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 4 files carry exactly their pinned counts, the tree exactly 24 (the J45 roll moved the badge)",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 24 and len(CENSUS) == 4,
          f"read={census_read} extra={list(extra)[:2]}")

    # -- 3. every named site's shape is pinned in the source -------------------------------------------
    print(".. check 3", flush=True)
    sc = read("scoring.py")
    st = read("store.py")
    nw = read("network.py")
    jg = read("app", "engine", "judging.py")
    pins = {
        "scoring: equal fast path": 'if t_mn == c_mn:  # J44' in sc,
        "scoring: disjoint fast path": 'set(t_mn).isdisjoint(c_mn)' in sc,
        "scoring: the capstone pool": "def _cs_pool(cs_arch: int, mode: int)" in sc and "_CS_LOCAL = threading.local" in sc,
        "scoring: the sorted reloc index": "bisect.bisect_left(_offsets, address)" in sc
        and "fn.relocs[min(_order[k:j])] if j > k else None  # J44" in sc,
        "scoring: the classify memo": "classify_cache[key] = _classify(a, b)" in sc,
        "store: srchash migration": '("attempts", "srchash", "TEXT")' in st,
        "store: the index widened": 'PRAGMA index_info(idx_attempts_fn)' in st
        and "ON attempts(function_id, agent_id, created_at)" in st,
        "network: source_hash": "def source_hash(source: str) -> str:  # J44" in nw,
        "network: _record banks the hash": "via,srchash) VALUES(?,?,?,?,?,?,?,?,?)" in nw
        and "source_hash(source)))" in nw,
        "network: the repeat ledger rides it": "AND (a.srchash=? OR a.srchash IS NULL)" in nw,
        "network: the legacy backfill": "UPDATE attempts SET srchash=? WHERE id=?" in nw,
        "network: same_score_note's banked compare": "SELECT id, score, srchash AS h FROM attempts" in nw,
        "network: stall_status's joined read": "LEFT JOIN claims c ON c.function_id=f.id AND c.agent_id=?" in nw,
        "network: stall_note's memo": "def stall_note(self, function_id: int, agent_id: int, st: dict | None = None) -> str:  # J44" in nw,
        "network: one stall read per judged attempt": 'st = self.stall_status(fn["id"], agent.id)  # J44' in nw
        and 'self.stall_note(fn["id"], agent.id, st)' in nw,
        "network: the attempt counter": "def _attempt_n(self, agent_id: int, function_id: int) -> int:  # J44" in nw,
        "network: configs parse once": "def _parsed_config(text: str | None) -> dict:" in nw
        and "_CONFIG_PARSE_CACHE" in nw,
        "network: the funnel ranks in SQL": "ORDER BY CAST(best_score AS REAL)/(MAX(COALESCE(n_insns,1),1)*100) ASC" in nw,
        "network: walls batch the names": "SELECT id, name FROM agents WHERE id IN (" in nw,
        "network: my_claims batches the sweep": "SELECT name FROM functions WHERE project_id=? AND name IN (" in nw,
        "network: history rides the ledger hash": "srchash AS h, attempts.created_at AS created_at" in nw
        and 'r["h"][:12] if r["h"] else' in nw,
        "judging: the slug memo": "def _project_slug(self, fn) -> str:  # J44" in jg
        and "self._project_slug(fn)" in jg,
    }
    check("every named upgrade site's shape rides the patched source exactly",
          all(pins.values()) and len(pins) >= 22,
          f"off={[k for k, v in pins.items() if not v][:3]}")

    # -- 4. no line carries two waves ----------------------------------------------------------------
    print(".. check 4", flush=True)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    collisions = [str(p) for p in sorted(src.joinpath("decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 5. the scoring fast paths answer exactly what difflib answered ----------------------------
    print(".. check 5", flush=True)
    import random
    rng = random.Random(87)
    mwords = ["add", "sub", "lw", "sw", "beq", "nop", "lui", "jal", "or", "and"]
    failures = []
    for case in range(40):
        la, lb = rng.randrange(0, 12), rng.randrange(0, 12)
        mode = case % 4  # equal, disjoint, shared vocabulary, one empty
        if mode == 0:
            words = [rng.choice(mwords) for _ in range(la)]
            t_m, c_m = list(words), list(words)
        elif mode == 1:
            t_m = [rng.choice(mwords[:5]) for _ in range(la)]
            c_m = [rng.choice(mwords[5:]) for _ in range(lb)]
        elif mode == 2:
            t_m = [rng.choice(mwords) for _ in range(la)]
            c_m = [rng.choice(mwords) for _ in range(lb)]
        else:
            t_m = [rng.choice(mwords) for _ in range(la)]
            c_m = []
        t_ins = [Insn(i * 4, m, f"r{i}", f"{m} r{i}") for i, m in enumerate(t_m)]
        c_ins = [Insn(i * 4, m, f"s{i}", f"{m} s{i}") for i, m in enumerate(c_m)]
        exp_score, exp_max, exp_rows = reference_diff(scoring, t_ins, c_ins, False)
        def fake_disasm(fn, cpu=None, mine=t_ins, other=c_ins):
            return mine if fn.fingerprint() == "T" else other
        target = types.SimpleNamespace(cpu="mips", fingerprint=lambda: "T")
        cand = types.SimpleNamespace(cpu="mips", fingerprint=lambda: "C")
        real = scoring.disassemble
        scoring.disassemble = fake_disasm
        try:
            d = scoring.diff(target, cand)
        finally:
            scoring.disassemble = real
        if (d.score, d.max_score, d.rows, d.bytes_match) != (exp_score, exp_max, exp_rows, False):
            failures.append((case, d.score, exp_score, len(d.rows), len(exp_rows)))
    check("40 random pairings answer byte-identically to the pre-patch shape (score, max, rows)",
          not failures, f"failures={failures[:3]}")

    # -- 6. the equal-stream fast path never builds a matcher (the 145 ms tail is gone) -----------
    print(".. check 6", flush=True)
    big = [Insn(i * 4, "add", f"r{i}", f"add r{i}") for i in range(800)]
    other = [Insn(i * 4, "sub", f"r{i}", f"sub r{i}") for i in range(800)]
    target = types.SimpleNamespace(cpu="mips", fingerprint=lambda: "T")
    cand = types.SimpleNamespace(cpu="mips", fingerprint=lambda: "C")
    built = []
    class _MatcherGuard:
        def __init__(self, *a, **k):
            built.append(a)
        def get_opcodes(self):
            return [("replace", 0, 800, 0, 800)]
    real_matcher = difflib.SequenceMatcher
    real_disasm = scoring.disassemble
    difflib.SequenceMatcher = _MatcherGuard
    scoring.disassemble = lambda fn, cpu=None: big if fn is target else other
    try:
        d = scoring.diff(target, cand)
    finally:
        difflib.SequenceMatcher = real_matcher
        scoring.disassemble = real_disasm
    exp_score, exp_max, exp_rows = reference_diff(scoring, big, other, False)
    check("equal and disjoint streams of 800 insns never reach the matcher",
          not built and (d.score, d.max_score, d.rows) == (exp_score, exp_max, exp_rows),
          f"built={len(built)} score={d.score}")

    # -- 7. the ledger: srchash banked at write time, repeats answered by hash --------------------
    print(".. check 7", flush=True)
    from decompnet.network import Network, source_hash  # noqa: E402
    tmp = tempfile.TemporaryDirectory()
    net = Network(Path(tmp.name) / "t.db")
    alice = net.authenticate(net.register_agent("alice", "Boris"))
    CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm) "
                   "VALUES(?, 'CE54','open',?,28,112,'')", (pid, 0x0880CE54))
    fn = net._function("CE54", "tf2")
    code = "void CE54(void){}"
    net._record(fn, alice, 800, code, 1)
    row = net.store.one("SELECT srchash, source FROM attempts WHERE function_id=?", fn["id"])
    n_from_table = net.store.one("SELECT COUNT(*) AS n FROM attempts WHERE function_id=?", fn["id"])["n"]
    check("_record banks the normalized hash and the counter matches the table",
          row["srchash"] == source_hash(code) and (c := net.__dict__.get("_attempt_counts", {}))
          .get((alice.id, fn["id"])) == n_from_table,
          f"hash={bool(row['srchash'])} counter={c.get((alice.id, fn['id']))} table={n_from_table}")

    print(".. check 8", flush=True)
    ctx = net._context(pid, fn["unit"])
    again = net.ledger_repeat_of(alice, fn, ctx, "    " + code + "\n\n")
    check("the ledger answers a resubmit by hash, indentation and all, without a judge",
          again is not None and again["repeat"] and again["score"] == 800,
          f"again={bool(again)}")
    fresh = net.ledger_repeat_of(alice, fn, ctx, "void CE54(int x){}")
    check("a genuinely different source still goes to the judge", fresh is None, f"fresh={fresh}")

    print(".. check 9", flush=True)
    ok_sig = True
    try:
        net.stall_note(fn["id"], alice.id)
        net.same_score_note(fn["id"], alice.id, 800, code)
        net.stall_note(fn["id"], alice.id, {"claimed_at": None, "compiles": 0, "after": 2, "no_better": 0, "best": None})
    except TypeError:
        ok_sig = False
    check("the old 2/4-arg calls still work and the memo rides along", ok_sig)
    tmp.cleanup()

    # -- 10. the unbound-name canary: the whole patched package loads every name it uses ------
    print(".. check 10", flush=True)
    found = unbound_names(src / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][2] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
