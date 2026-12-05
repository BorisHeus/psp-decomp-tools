#!/usr/bin/env python3
"""J23 (the front fast-lane and the import fix, decomp-vibe-optics.patch) tests, cut from a
measured problem, not a guess: the J10 rank term COALESCE((SELECT key FROM json_each(:front)
WHERE value = f.id)) re-scanned the whole ranked front array for every candidate row, and on
a live-sized loopback bench (49,000 open rows x 7,418 fronted ids, 222 checks + 48 suggestions)
one automatic claim measured 38.2 s — the fleet's most common call. The patch ships the same
ranked set as an indexed temp table probed in place (the query drops to ~65 ms on the same
bench, a ~590x claim-query speedup), folds identical spans in _front_ids, and fixes the one
whole-tree defect an unbound-name audit found since the J19 waves: compiler_cleanup.py loaded
re at module scope without importing it, so both compiler routes (cleanup, test-default) and
their two test modules 500'd on a real install while every marker-counting suite stayed green.

Run: python3 tests/test_j23_optics.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j23_optics.py   # explicit source tree"""
import json
import re as _re
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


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
    import types  # noqa: E402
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
    print("J23 (the front fast-lane and the import fix)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.engine", "decompnet.app.tools",
                    "decompnet.app.patchset", "decompnet.scoring", "decompnet.app.cli",
                    "decompnet.app.compiler_cleanup", "decompnet.app.compiler_default_test"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    stub_third_party()  # BEFORE the engine imports (j8's lesson: elftools needs the finder first)
    sys.path.insert(0, str(src))

    import decompnet.app.compiler_cleanup as cc  # noqa: E402
    from decompnet import network as netmod  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    # -- 1. the import fix is real: the module loads, its re is the module, no local import survives --
    print(".. check 1", flush=True)
    ccsrc = (Path(cc.__file__)).read_text(encoding="utf-8")
    check("compiler_cleanup imports clean and its re is the real module (the J19 hoist once "
          "loaded re at module scope with nothing importing it: both compiler routes and their "
          "two test modules 500'd on a real install)",
          cc.re is _re and "    import re" not in ccsrc,
          "leftover local import in commit_config" if "    import re" in ccsrc else "")

    # -- 2. the unbound-name canary: the whole patched package loads every name it uses --
    print(".. check 2", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    # -- 3. the front fast-lane wiring: an indexed temp table, json_each(:front) retired --
    print(".. check 3", flush=True)
    nsrc = Path(netmod.__file__).read_text(encoding="utf-8")
    a = nsrc.index("COALESCE((SELECT key FROM front_rank WHERE value = f.id),")
    q = nsrc[a:nsrc.index("LIMIT 1", a)]
    check("the ranked front rides an indexed temp table (json_each has no index: the old "
          "per-row array re-scan measured 38.2 s per automatic claim on the 49k-row bench), "
          "ranked ids newest-last, filled under the claim's own transaction",
          "CREATE TEMP TABLE IF NOT EXISTS front_rank (value INTEGER PRIMARY KEY, key INTEGER)" in nsrc
          and "COALESCE((SELECT key FROM front_rank WHERE value = f.id)," in nsrc
          and "1000000000) ASC" in q
          and "json_each(:front)" not in nsrc
          and '"front": json.dumps' not in nsrc
          and "front = self._front_cached(proj, db)" in nsrc)  # J36 rides the front line: the cache holds the ranked ids

    CFG = json.dumps({"platform": "psp", "rom": {"title": "TF2", "game_code": "ULJS-00127", "region": "JPN",
                                                "size": 1, "sha1": "", "byte_order": "", "compiler_guess": ""},
                      "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    now = time.time()
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    workers: list = []

    def fresh_worker():
        workers.append(net.authenticate(net.register_agent(f"w{len(workers)}", "Boris")))
        return workers[-1]

    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('board','board','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='board'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        for name, vram, n in (("OLD_FN", 0x08808000, 30), ("SPAN_FN", 0x0880A100, 40),
                              ("NEW_FN", 0x08809000, 20), ("SPAN2_FN", 0x08812000, 25),
                              ("PLAIN_FN", 0x08810000, 60)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,?,112,'',0)", (pid, name, vram, n))

    def suggestion(sid, fn, t):
        return {"id": sid, "text": f"{fn} built with another setup", "toolchain": None, "flags": [],
                "ranges": [], "agents": [], "check": None, "status": "open", "function": fn, "t": t}

    def check_row(cid, spans, t):
        return {"id": cid, "suggestion": None, "toolchain": "mwccpsp-3.0.1-b192",
                "flags": ["-O0"], "origin": None, "spans": spans, "tasks": [], "status": "checking",
                "evidence": {}, "given_up": [], "range": None, "t": t}

    net._update_cfg("board", lambda cfg: cfg.update({
        "suggestions": [suggestion(3, "OLD_FN", now - 1000), suggestion(4, "NEW_FN", now - 10)],
        "range_checks": [check_row(15, [[0x0880A000, 0x0880B000]], now - 500),
                         check_row(16, [[0x08812000, 0x08813000]], now - 900),
                         check_row(17, [[0x08812000, 0x08813000]], now - 50)]}))

    def fnid(name):
        return net._function(name, "board")["id"]

    # -- 4. the queue's ORDER is what it was: oldest lead first, then the next rank, plain last --
    print(".. check 4", flush=True)
    seq = [net.claim_row(fresh_worker(), "board")["name"] for _ in range(4)]
    # PLAIN_FN stays free: the front's ranks all outrank it by design, and the fifth claim
    # would take it (the plain queue) — the refill's fourth pass proved everything already
    check("the ranked front hands out the oldest lead first through the temp table (the J10 "
          "order, byte-for-byte of meaning): OLD_FN (filed 1000s ago), SPAN2_FN (its twin "
          "checks fold to 900s), SPAN_FN (its check weighs 500s), NEW_FN (filed 10s ago)",
          seq == ["OLD_FN", "SPAN2_FN", "SPAN_FN", "NEW_FN"], ", ".join(seq))

    # -- 5. the same table serves the next claims: four refills, four claims, nothing left behind --
    print(".. check 5", flush=True)
    with net.store.tx() as db:
        left = db.execute("SELECT COUNT(*) AS n FROM claims").fetchone()["n"]
    check("four claims banked four rows and the repeated CREATE IF NOT EXISTS + DELETE + fill "
          "left the connection healthy (the temp table is per-connection, refilled under the "
          "claim's own transaction)",
          left == 4,
          f"claims={left}")

    # -- 6. identical spans fold to their earliest age: twin checks rank their span once --
    print(".. check 6", flush=True)
    with net.store.tx() as db:
        proj = net._project("board")
        ids = net._front_ids(proj, db)
    check("duplicate spans merged (checks 16/17 weigh the same span: its earliest age wins and "
          "the id list carries no duplicate entries) and the rank order is OLD_FN (1000s) < "
          "SPAN2_FN (900s, the folded twin) < SPAN_FN (500s) < NEW_FN (10s)",
          ids == [fnid("OLD_FN"), fnid("SPAN2_FN"), fnid("SPAN_FN"), fnid("NEW_FN")]
          and len(ids) == len(set(ids)),
          f"ids={[i for i in ids]}")

    # -- 7. the badge: PATCH_LEVEL 101, the corner reads it everywhere --
    print(".. check 7", flush=True)
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 groups, nothing else moved",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 8. the J23 marks sit exactly where they belong: 3 network, 1 cleanup, 0 patchset --
    print(".. check 8", flush=True)
    n_m = len(_re.findall("# J23", nsrc))
    c_m = len(_re.findall("# J23", ccsrc))
    psrc = Path(src, "decompnet", "app", "patchset.py").read_text(encoding="utf-8")
    p_m = len(_re.findall("# J23", psrc))
    # the badge line's inline marker names the patch that last bumped it (J23 pinned 1 at level 66, J24
    # carried it at 67, J25 at 68; J28 carries the badge now, so patchset.py's J23 count stays 0, its J25 count
    # moved out, and its J28 count is pinned in the J28 suite)
    check("J23 marks: network.py 3 (the temp table lane), compiler_cleanup.py 1 (the import), "
          "patchset.py 0 (the badge line's marker rides the current patch: J28 carries it now)",
          n_m == 3 and c_m == 1 and p_m == 0, f"net={n_m} cleanup={c_m} patchset={p_m}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
