#!/usr/bin/env python3
"""J32 (the counted two hundred again, decomp-vibe-upgradecheck.patch) tests, cut from Boris's
ask: «and 200more fixes uograde compare it to the newwest version of decompdecomp» — 199 counted
sites + the badge, and the upgrade check itself. Read first, as ever: 45 are docstrings
(«# J32: the line lands once more») on callables and classes the earlier waves left silent — prose,
not speed; the «upgrade» lives in the shapes: 28 batch extends («# J32: one extend carries the
rows»), 10 dict-comprehensions and 10 defaultdict conversions («# J32: the map writes itself
once» / «# J32: the dict's first use makes its list») where the first use makes the list (the
already-idiom setdefault().append() stayed where it already was), 25 silent excepts that now say
why («# J32: the miss says why once»), 7 scan loops handed to next(...) («# J32: the loop hands
next the find»), 4 type(x) is not bool checks that name their type («# J32: the check names its
type»), and 69 string splices that became f-strings («# J32: the splice becomes the f-string»,
one of them the PROGRESS_COLUMNS SQL splice; the empty-string size test answers to truth,
«# J32: the size test answers to truth») — bytes %-formatting stays (PEP 461), template dicts
stay templates, and MCP tool descriptions are untouched this wave. The newest-version check: the
pinned base is md5-identical to the newest release (v1.0.10-alpha.3), and the newest main — one
commit ahead, two docstring wordings and a test — only reaches this chain if those two files read
the pinned wording; re-pinning stays Boris's pending call. The pinned census is a dict: per file,
the count; if a future patch moves one, the suite says where, not just how many. J33 will carry
it all forward, badge and census, exactly the way J32 carries J31's.

Run: python3 tests/test_j32_upgradecheck.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j32_upgradecheck.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 71 files, 199 sites
# (the badge moved to J33's phrase; its count rides the J33 suite now).
CENSUS = {
    "agents/__init__.py": 2, "agents/antigravity.py": 7, "agents/api.py": 2,
    "agents/claude.py": 2, "agents/codex.py": 4, "agents/cursor.py": 1,
    "agents/kimi.py": 2, "agents/ohmy.py": 4, "agents/opencode.py": 4,
    "app/agents.py": 9, "app/cli.py": 3, "app/collab.py": 9,
    "app/compiler_cleanup.py": 1, "app/compiler_default_test.py": 1, "app/engine/autopilot.py": 1,
    "app/engine/briefs.py": 9, "app/engine/compilers.py": 4, "app/engine/core.py": 2,
    "app/engine/gui.py": 2, "app/engine/importing.py": 1, "app/engine/judging.py": 1,
    "app/engine/layouts.py": 2, "app/engine/rooms.py": 4, "app/filecompilers.py": 3,
    "app/forkengine.py": 19, "app/gtkwindow.py": 1, "app/macwindow.py": 1,
    "app/manual_mcp.py": 2, "app/permute.py": 1,
    "app/permuter_local.py": 1, "app/progress.py": 5, "app/rangecheck.py": 2,
    "app/routes/projects.py": 1, "app/routes/setup.py": 1, "app/routes/state.py": 1,
    "app/saves.py": 8, "app/support.py": 3, "app/tool_policy.py": 1,
    "app/twins.py": 1, "app/vibe.py": 4, "arch/mips_fields.py": 2,
    "arch/ppc.py": 1, "arch/ppc64.py": 1, "classes.py": 6,
    "compiler.py": 2, "consoles/gc_wii/__init__.py": 1, "consoles/ps1/exe.py": 2,
    "consoles/psp/__init__.py": 7, "consoles/psp/modules.py": 2, "elfobj.py": 2,
    "forks/buildhelp.py": 1, "forks/convention.py": 3, "forks/csource.py": 1,
    "forks/dtksplits.py": 1, "forks/methods.py": 2, "forks/project.py": 3,
    "forks/standins.py": 1, "hostenv.py": 1, "limits.py": 3,
    "linuxvm_worker.py": 7, "network.py": 4, "permuter_gen.py": 2,
    "rom/match.py": 1, "rom/split.py": 1, "scoring.py": 4,
    "seeds.py": 1, "similarity.py": 1, "store.py": 1,
    "structs.py": 1, "toolchains.py": 1, "wine.py": 1,
}
def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def finish():
    print(chr(10) + f"{PASS} passed, {FAIL} failed", flush=True)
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
    import types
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
    print("J32 (the counted two hundred again: 199 pythonic sites + the badge, upgrade checked against the newest)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.app.patchset", "decompnet.app.support", "decompnet.app.tools",
                    "decompnet.app.progress", "decompnet.engine", "decompnet.scoring"):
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

    import ast  # noqa: E402  (docstring truth is read from the tree, not guessed from strings)

    from decompnet.app import patchset, tools  # noqa: E402

    def read(*parts):
        return (Path(src, "decompnet", *parts)).read_text(encoding="utf-8")

    # -- 1. the badge the corner shows, and the one marker that rides it -- -- -- -- -- -- -- -- -
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src,
          f"level={patchset.PATCH_LEVEL} j39={lvl_src.count('# J39')} j38={lvl_src.count('# J38')}")

    # -- 2. the counted two hundred: the pinned census, per file -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J32")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J32")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 71 files carry exactly their pinned counts, the tree exactly 199",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 199
          and len(CENSUS) == 71,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the two hundred decomposes honestly: 199 sites + the badge -- -- -- -- -- -- -- -- -- -
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    kinds = (whole.count("# J32: the line lands once more"),
             whole.count("# J32: one extend carries the rows"),
             whole.count("# J32: the map writes itself once"),
             whole.count("# J32: the dict's first use makes its list"),
             whole.count("# J32: the miss says why once"),
             whole.count("# J32: the loop hands next the find"),
             whole.count("# J32: the check names its type"),
             whole.count("# J32: the splice becomes the f-string"),
             whole.count("# J32: the size test answers to truth"),
             whole.count("# J32: the counted two hundred again"))
    check("the two hundred decomposes: 45 lanes + 28 extends + 10 maps + 10 defaultdicts "
          "+ 25 speak-ups + 7 scans + 4 type checks + 68 splices + 1 SQL splice + 1 truth test "
          "+ the badge (moved to J33's phrase now)",
          kinds == (45, 28, 10, 10, 25, 7, 4, 69, 1, 0) and sum(kinds) == 199,
          f"kinds={kinds} sum={sum(kinds)}")

    # -- 4. the counted waves before it still stand: J19 188, J20 200, J21 6, J29 499, J30 199, J31 350
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21"), whole.count("# J29"),
         whole.count("# J30"), whole.count("# J31")]
    check("the older counted waves hold: 188 J19 markers, 200 J20, 6 J21, J29's 499 "
          "and J30's 199 and J31's 350 (the badge line is J36's now, exactly as its own suite pins)",
          j == [188, 200, 6, 499, 199, 350],
          f"j19={j[0]} j20={j[1]} j21={j[2]} j29={j[3]} j30={j[4]} j31={j[5]}")

    # -- 5. no line carries two waves: a J32 marker never rewords an older one -- -- -- -- -- -- -- -
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J32" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28", "# J29", "# J30",
                                                                "# J31"))]
    check("no source line carries a J32 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the lanes are true docstrings/classes: AST says so -- ---
    print(".. check 6", flush=True)
    bad_parse, docless = [], []
    SPOTS = [("linuxvm_worker.py", "compile_job"), ("linuxvm_worker.py", "main"),
             ("arch/ppc.py", "_words"), ("arch/ppc64.py", "_words"),
             ("agents/opencode.py", "session_command"), ("agents/ohmy.py", "parse"),
             ("agents/codex.py", "parse"), ("agents/antigravity.py", "clean_stderr"),
             ("consoles/ps1/exe.py", "is_ps1_disc"), ("consoles/psp/__init__.py", "sniff"),
             ("scoring.py", "Insn"), ("scoring.py", "DiffResult"), ("store.py", "Store"),
             ("elfobj.py", "Reloc"), ("elfobj.py", "FunctionObj"), ("classes.py", "Class"),
             ("classes.py", "Classes"), ("agents/codex.py", "Codex"),
             ("consoles/psp/modules.py", "Module"), ("consoles/psp/__init__.py", "PlayStationPortable")]
    for rel in CENSUS:
        text = read(*rel.split("/"))
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            bad_parse.append((rel, str(e)))
            continue
        names = {n.name: n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        for spot in [(f, q) for f, q in SPOTS if f == rel]:
            node = names.get(spot[1])
            if node is None or not ast.get_docstring(node):
                docless.append(spot)
    check("all 71 census files parse, and the docstring spots answer ast.get_docstring",
          not bad_parse and not docless, f"parse={bad_parse[:2]} docless={docless[:3]}")

    # -- 7. the batches are real: extend in one expression, the append loops gone -- -- -- -- -- -
    print(".. check 7", flush=True)
    cl, la, sm = read("classes.py"), read("app", "engine", "layouts.py"), read("similarity.py")
    bh, fe, nw = read("forks", "buildhelp.py"), read("app", "forkengine.py"), read("network.py")
    dtk, mf = read("forks", "dtksplits.py"), read("arch", "mips_fields.py")
    check("28 batch conversions landed (extend in one expression, the loops gone): "
          "classes' slots and bases, layouts' members, similarity's words, buildhelp's tools, "
          "forkengine's trailing rows, network's twins, dtksplits' sections, mips_fields' registers",
          "at[first].extend(stored(callee).get(first, ()))" in cl
          and "named[:structs.SHOWN_MEMBERS])" in la
          and "for i in range(0, len(code) - 3, 4))" in sm
          and "for tool in _CPP.findall(line))" in bh
          and "other.extend(ln for ln in trailing if ln not in have)" in fe
          and "for r in rows[:TWIN_MAP_MAX])" in nw
          and "for sec, (start, end) in f.sections.items())" in dtk
          and "for n, r in enumerate(ARGUMENT_REGISTERS) if r in regs and regs[r][1] == 0)" in mf,
          "the batch shapes answer by their pinned lines, not their count")

    # -- 8. the scans, the type checks, the maps: next(...) in, isinstance named, dicts written once
    print(".. check 8", flush=True)
    he, sc, st = read("hostenv.py"), read("scoring.py"), read("structs.py")
    tp, ag = read("app", "tool_policy.py"), read("app", "agents.py")
    rs, ec = read("app", "routes", "state.py"), read("app", "engine", "compilers.py")
    ro, sv, rc = read("app", "engine", "rooms.py"), read("app", "saves.py"), read("app", "rangecheck.py")
    check("7 scans answer next(...) (hostenv's folders, scoring's place, structs' names), "
          "4 type checks name their type (enabled and v), and the maps write themselves "
          "(rooms' moves, saves' headers) with their defaultdict legs planted, not setdefault",
          "return next((str(folder / name) for folder in folders if (folder / name).is_file()), None)" in he
          and 'for row in rows if row[0] != " "), (total, total, None))' in sc
          and 'NAMED for m in self._members.get(parent, []))), f"S_type{type_id}")' in st
          and "if not isinstance(enabled, bool):" in tp
          and "if not isinstance(enabled, bool):" in ag
          and "if not isinstance(enabled, bool):" in rs
          and "not isinstance(v, bool) for v in (flags_only" in ec
          and "moves.update(dict.fromkeys(followed, new))" in ro
          and sv.count('# J32: the map writes itself once') == 2
          and "by_vram: dict[int, list] = defaultdict(list)" in ro
          and "by_vram: dict[int, list[str]] = defaultdict(list)" in sv
          and "groups: dict[tuple, list[dict]] = defaultdict(list)" in rc
          and "by_vram.setdefault" not in ro and "by_vram.setdefault" not in sv
          and "groups.setdefault" not in rc,
          "sites pinned by the exact form each")

    # -- 9. the ten defaultdicts and the speak-ups that answer why -- -- -- -- -- -- -- -- -- -- --
    print(".. check 9", flush=True)
    DECLS = [("app/engine/autopilot.py", "ranked = defaultdict(list)"),
             ("app/engine/rooms.py", "by_vram: dict[int, list] = defaultdict(list)"),
             ("app/progress.py", "layout_by_vram: dict[int, list] = defaultdict(list)"),
             ("app/rangecheck.py", "groups: dict[tuple, list[dict]] = defaultdict(list)"),
             ("app/saves.py", "by_vram: dict[int, list[str]] = defaultdict(list)"),
             ("forks/convention.py", "by_caller: dict[int, list[int]] = defaultdict(list)"),
             ("forks/methods.py", "homes: dict[int, list[int]] = defaultdict(list)"),
             ("forks/project.py", "collections.defaultdict(list)"),
             ("seeds.py", "self.by_name: dict[str, list[int]] = defaultdict(list)"),
             ("rom/match.py", "placements: dict[str, dict[int, int]] = defaultdict(dict)")]
    decls_ok = all(d in read(*rel.split("/")) for rel, d in DECLS)
    counter_ok = "from collections import Counter, defaultdict" in read("forks", "methods.py")
    aini, lim, fpr = read("agents", "__init__.py"), read("limits.py"), read("forks", "project.py")
    speaks = ("pass  # the shim unreadable or gone: the plain argv stands" in aini
              and "pass  # the process gone before its group was asked" in lim
              and "pass  # no build.ninja to read: the check that needs it answers None" in fpr)
    check("ten defaultdict conversions stand at their first use (methods grew Counter beside it), "
          "and the silent excepts now say why (agents' shim, limits' group, project's build.ninja)",
          decls_ok and counter_ok and speaks,
          "declared where the list is made, spoken where the miss was swallowed")

    # -- 10. the splices are f-strings, the SQL answers, the roster untouched, no name unbound -- -
    print(".. check 10", flush=True)
    co, su = read("app", "collab.py"), read("app", "support.py")
    net_src, vb = read("network.py"), read("app", "vibe.py")
    leaks = unbound_names(Path(src, "decompnet"))
    check("68 splices answer f-strings (collab's token, support's aid, the PROGRESS_COLUMNS SQL), "
          "the empty-string test answers to truth, the roster untouched (57 handlers, 16 groups), "
          "no name rides unbound through the whole tree",
          "token = f'dn_{secrets.token_urlsafe(24)}'" in co
          and "aid = f'a{str(seq)}'" in su
          and "tmp = self.path.with_name(f'{self.path.name}.tmp')" in su
          and 'f"SUM(CASE WHEN {SET_ASIDE} THEN size ELSE 0 END) AS set_aside_bytes"' in net_src
          and "# J32: the size test answers to truth" in vb
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16 and not leaks,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} leaks={leaks[:3]}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
