#!/usr/bin/env python3
"""J24 (the click lane, decomp-vibe-clicklane.patch) tests, cut from a measured problem, not a
guess: every POST route ran progress.sync(slug, force=True) after its handler, and a forced
check stats every file of the folder — on a live-sized project (2,600 matched functions, 2,604
files in progress/) that is one 5,300-stat walk per click, and on a real disk that is the many-
second wait after every press. The patch gives Progress a walk memo (the last fresh deep walk,
WALK_REUSE_SECONDS = 0.9, under the autosave's one-second interval) that ONLY a route's click
may answer from, and only when the database did not change: judging, tools, saves and the
autosave keep their fresh walks, so an editor's in-place edit is never missed. Measured on the
2,604-file board: 10.33 ms and one deep walk per no-op click before, 0.36 ms and zero after.

Run: python3 tests/test_j24_responsive.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j24_responsive.py"""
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
    print("J24 (the click lane)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.app.progress", "decompnet.app.saves", "decompnet.app.engine",
                    "decompnet.app.tools", "decompnet.app.patchset", "decompnet.network",
                    "decompnet.scoring"):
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

    from decompnet.app import patchset, saves, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402
    from decompnet.app.progress import WALK_REUSE_SECONDS, Progress  # noqa: E402

    # -- 1. the click lane's wiring: the memo, the opt-in, and the interval it must never reach --
    print(".. check 1", flush=True)
    prog_src = Path(src, "decompnet", "app", "progress.py").read_text(encoding="utf-8")
    routes_src = Path(src, "decompnet", "app", "routes", "projects.py").read_text(encoding="utf-8")
    check("the route wrapper's post-handler check opts into the walk memo, and nothing else in "
          "the app passes reuse (the pin that keeps judging, tools and the autosave on fresh "
          "walks), while the memo's window stays under the autosave's one-second interval",
          "net.progress.sync(slug, force=True, reuse=True)" in routes_src
          and routes_src.count("reuse") == 1
          and "reuse: bool = False" in prog_src  # sync's signature, the one opt-in knob
          and "WALK_REUSE_SECONDS = 0.9" in prog_src
          and WALK_REUSE_SECONDS < 1.0
          and "self.walks: dict[str, tuple] = {}" in prog_src
          and "def _walk_folder" in prog_src
          and "self.stamps, self.walks," in prog_src  # forget drops it with the other caches
          and "self.walks.pop(slug, None)" in prog_src,  # an unacknowledged folder drops it
          f"window={WALK_REUSE_SECONDS}")

    # -- 2. the unbound-name canary: the whole patched package loads every name it uses --
    print(".. check 2", flush=True)
    found = unbound_names(Path(src) / "decompnet")
    check(f"the whole package has zero unbound names ({found[0][0] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    # -- the board: a live-shaped project whose folder a first sync adopts --
    n = 300  # 600 code files + manifest + header: every walk is a real folder walk
    cfg = {"kind": "rom", "platform": "n64", "rom": {"sha1": "demo"}, "instructions": "old"}
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,arch,root,config) "
                         "VALUES('game','Game','',?,?)",
                         (str(Path(tmp.name) / "game"), json.dumps(cfg))).lastrowid
        db.execute("INSERT INTO context_versions(project_id,version,header,created_at,unit) "
                   "VALUES(?,1,'',0,'')", (pid,))
        db.executemany("INSERT INTO functions(project_id,name,status,vram,size,n_insns,unit,asm,attempts,"
                       "best_source,matched_source,best_score) VALUES(?,?,'matched',?,?,12,'','',0,?,?,8)",
                       [(pid, f"FUNC_{i:04d}", 0x08000000 + i * 16, 16,
                         f"int good_{i:04d}(void) {{ return {i}; }}\n",
                         f"int good_{i:04d}(void) {{ return {i}; }}\n") for i in range(n)])
    net.apply_remote_layout = lambda *args: None
    judged = []

    def attempt(agent, name, source, slug):
        judged.append((name, source))
        return {"matched": "good" in source}
    net.attempt = attempt
    net.progress.sync("game", force=True)  # adopts the folder and publishes it
    folder = Path(saves.default_folder(net, "game"))
    files = sum(1 for p in folder.rglob("*") if p.is_file())
    deep = [0]

    def counting(folder_arg, *, deep_walk=True, _orig=Progress._signature):
        deep[0] += 1
        return _orig(folder_arg, deep=deep_walk)
    net.progress._signature = staticmethod(counting)

    # -- 3. the click lane at folder scale: a session's clicks pay zero deep walks --
    print(".. check 3", flush=True)
    deep[0] = 0
    for _ in range(5):  # five presses on a warmed project, the board stays quiet
        net.progress.sync("game", force=True, reuse=True)
    first_spree = deep[0]
    memo = net.progress.walks["game"]
    net.progress.walks["game"] = (memo[0], memo[1], time.monotonic() - (WALK_REUSE_SECONDS + 1))
    deep[0] = 0
    net.progress.sync("game", force=True, reuse=True)  # the expired memo: one honest re-anchoring walk
    expired = deep[0]
    deep[0] = 0
    net.progress.sync("game", force=True, reuse=True)  # and the fresh memo serves the next click
    check(f"a quiet session's five route clicks on the {files}-file folder paid {first_spree} deep "
          f"walks (before J24 every click paid one: the 2,604-file bench measured 10.33 ms tmpfs, "
          "seconds on a scanned NTFS disk), and an expired memo costs exactly one re-anchoring "
          f"walk ({expired}), the next click zero again",
          first_spree == 0 and expired == 1 and deep[0] == 0,
          f"warm={first_spree} expired={expired} next={deep[0]}")

    # -- 4. the autosave never reuses: an editor's in-place edit is walked fresh within the second --
    print(".. check 4", flush=True)
    deep[0] = 0
    net.progress.sync("game", force=True, background=True)  # the autosave pass, one second per tick
    bg_walks = deep[0]
    memo = net.progress.walks["game"]
    net.progress.walks["game"] = ((("not-a-real-stamp",),), memo[1], time.monotonic())
    deep[0] = 0
    net.progress.sync("game", force=True, reuse=True)  # a folder whose cheap stamp moved: git or a pull
    stamp_moved = deep[0]
    check(f"a background (autosave) pass always pays its fresh walk ({bg_walks}) even a moment "
          f"after a click anchored the memo — that walk is the one-second in-place-edit promise — "
          f"and a route click whose cheap stamp no longer matches the memo walks fresh too "
          f"({stamp_moved})",
          bg_walks == 1 and stamp_moved == 1,
          f"background={bg_walks} stamp_moved={stamp_moved}")

    # -- 5. an in-place edit: the reuse lane may answer quietly, nothing ever misses it --
    print(".. check 5", flush=True)
    src_file = next((folder / "src").glob("*.c"))
    src_file.write_text("// an editor typed this\n" + src_file.read_text(encoding="utf-8"),
                        encoding="utf-8")
    deep[0] = 0
    quiet = net.progress.sync("game", force=True, reuse=True)
    deep[0] = 0
    seen = net.progress.sync("game", force=True)  # the judging/tools/saves class: no reuse lane
    fresh_walks = deep[0]
    check(f"an in-place edit the cheap stamp cannot see (a rewritten {src_file.name}) is picked up "
          f"by the next fresh pass ({seen}, {fresh_walks} deep walks) even when the route lane "
          f"right before it answered from the memo ({quiet}) — an edit is never acknowledged unseen",
          seen is True and fresh_walks >= 1,
          f"reuse-lane={quiet} fresh={seen}/{fresh_walks}")

    # -- 6. a click that changed the database publishes with a real walk, never from the memo --
    print(".. check 6", flush=True)
    cfg["instructions"] = "new instructions (a cosmetic click)"
    with net.store.tx() as db:
        db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg), pid))
    deep[0] = 0
    published = net.progress.sync("game", force=True, reuse=True)
    manifest = json.loads((folder / "decompdecomp.json").read_text(encoding="utf-8"))
    check(f"a cosmetic click (its handler changed the config digest before the tail ran) still "
          f"publishes ({published}, {deep[0]} deep walks: config keys fall through to the real "
          f"sync, the reuse lane is only for the unchanged-database early return) and the folder's "
          "manifest carries the new instructions",
          published is True and deep[0] >= 1
          and manifest.get("instructions") == "new instructions (a cosmetic click)",
          f"published={published} walks={deep[0]} manifest={manifest.get('instructions')!r}")

    # -- 7. the badge: PATCH_LEVEL 101, the corner reads it everywhere --
    print(".. check 7", flush=True)
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 groups, nothing else moved",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 8. the J24 marks sit exactly where they belong: 5 progress, 1 routes, 1 patchset --
    print(".. check 8", flush=True)
    p_m = len(_re.findall("# J24", prog_src))
    r_m = len(_re.findall("# J24", routes_src))
    lvl_src = Path(src, "decompnet", "app", "patchset.py").read_text(encoding="utf-8")
    l_m = len(_re.findall("# J24", lvl_src))
    check("J24 marks: progress.py 5 (the constant, the memo, the reuse pick, the two anchoring "
          "walks), routes/projects.py 1 (the opt-in), patchset.py 0 (the badge line's marker rides "
          "the current patch: J28 carries it now, so J24's moved out)",
          p_m == 5 and r_m == 1 and l_m == 0, f"progress={p_m} routes={r_m} patchset={l_m}")

    tmp.cleanup()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
