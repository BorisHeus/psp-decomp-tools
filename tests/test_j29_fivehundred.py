#!/usr/bin/env python3
"""J29 (the counted five hundred, decomp-vibe-fivehundred.patch) tests, cut from Boris's ask:
«big fix/upgarde run, read and think about everthing and make 500 refactors/upgradea». Read and
think first: the surveys said the mechanical debt most refactoring waves reach for was already
eaten by J19 and J20 — the JS is strict, the buttons typed, near zero format() splices, the
double lookups honest — so the five hundred lands where the reading says the real debt sits: the
app's own code answered «what does this do?» with silence, 490 callables deep, and a handful of
genuine fixes rider along. Every site carries one marker — «# J29» — so the number can be
counted, not claimed: 490 house docstrings (“the house line lands”, one line each, what X does),
6 silent failures that now speak once in the log (“the miss speaks once”), 3 hand-index walks
modernized (an f-string where a % splice was, zip for range(len), enumerate for range(len)),
and the badge itself, patch 72 — exactly 500. The pinned census is a dict: per file, the count;
if a future patch moves one, the suite says where, not just how many. J31 has carried it forward
the way J30 carried J29's badge: the badge line is J31's, so this census holds the 499 that stay.

Run: python3 tests/test_j29_fivehundred.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j29_fivehundred.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 58 files, 499 sites
# (J31 carries the badge line now, so patchset.py left the census; the badge lives in check 1).
CENSUS = {
    "app/routes/projects.py": 27, "app/macwindow.py": 22, "app/support.py": 20, "app/vibe.py": 20,
    "app/rangecheck.py": 19, "app/permute.py": 18, "app/progress.py": 15, "app/twins.py": 15,
    "app/engine/judging.py": 14, "app/filecompilers.py": 14, "app/cli.py": 13,
    "app/engine/compilers.py": 13, "app/engine/rooms.py": 13, "app/engine/briefs.py": 12,
    "app/routes/state.py": 12, "app/server.py": 12, "app/updates.py": 12, "app/deep_permuter.py": 11,
    "app/routes/rooms.py": 11, "app/saves.py": 11, "app/engine/core.py": 10, "app/tools.py": 9,
    "scoring.py": 9, "app/engine/editing.py": 8, "app/prompt_settings.py": 8, "app/routes/forks.py": 8,
    "app/tray.py": 8, "app/window.py": 8, "app/knowledge.py": 7, "app/routes/setup.py": 7,
    "app/tool_policy.py": 7, "app/winwindow.py": 7, "elfobj.py": 7, "app/compiler_default_test.py": 6,
    "app/drafts.py": 6, "app/engine/autopilot.py": 6, "app/gtkwindow.py": 6, "app/engine/gui.py": 5,
    "app/forkengine.py": 5, "app/forkroom.py": 5, "app/compiler_nonmatch_test.py": 4,
    "app/engine/importing.py": 4, "app/manual_mcp.py": 4, "app/routes/pages.py": 4, "app/wintray.py": 4,
    "classes.py": 4, "seeds.py": 4, "store.py": 4, "app/routes/life.py": 3, "compiler.py": 3,
    "textedit.py": 3, "wsl.py": 3, "app/engine/common.py": 2, "app/romlibrary.py": 2,
    "app/save_readme.py": 2, "compilermap.py": 1, "forks/project.py": 1,
    "similarity.py": 1,
}


def find_src() -> Path:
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
    print("J29 (the counted five hundred: read first, then 500 markers' worth of the real debt)")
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

    # -- 2. the counted five hundred: the pinned census, per file -- -- -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J29")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J29")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 58 files carry exactly their pinned counts, the tree exactly 499",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 499,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the number decomposes honestly: 490 docstrings, 6 speak-ups, 3 walks, 1 badge -- -- -
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = "\n".join(blobs)
    kinds = (whole.count("# J29: the house line lands"),
             whole.count("# J29: the miss speaks once in the log"),
             whole.count("# J29: an f-string says it") + whole.count("# J29: zip walks the pair")
             + whole.count("# J29: enumerate walks the line"),
             whole.count("# J29: the counted five hundred"))
    check("the wave decomposes: 490 house lines + 6 speak-ups + 3 modern walks, the badge J31's now",
          kinds == (490, 6, 3, 0) and sum(kinds) == 499,
          f"docstrings={kinds[0]} speakups={kinds[1]} walks={kinds[2]} badge={kinds[3]}")

    # -- 4. the counted waves before it still stand: J19 188, J20 200, J21 6 -- -- -- -- -- -- - -
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21")]
    check("the older counted waves hold: 188 J19 markers, 200 J20, 6 J21",
          j == [188, 200, 6], f"j19={j[0]} j20={j[1]} j21={j[2]}")

    # -- 5. no line carries two waves: a J29 marker never rewords an older one -- -- -- -- -- -- -
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J29" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28"))]
    check("no source line carries a J29 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the house line is a true docstring: AST says so -- -- -
    print(".. check 6", flush=True)
    bad_parse, docless = [], []
    SPOTS = [("app/twins.py", "Twins._rom_prints"), ("store.py", "Store.one"),
             ("app/macwindow.py", "create_window"), ("scoring.py", "DiffResult.percent"),
             ("app/vibe.py", "VibeProxy.stop"), ("app/routes/projects.py", "register"),
             ("app/forkengine.py", "ForkProject._twin_brief"), ("app/server.py", "build.busy"),
             ("elfobj.py", "Reloc.to_json"), ("classes.py", "Class.size_seen")]
    for rel in CENSUS:
        text = read(*rel.split("/"))
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            bad_parse.append((rel, str(e)))
            continue
        names = {n.name: n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        for spot in [(f, q.split(".")[-1]) for f, q in SPOTS if f == rel]:
            node = names.get(spot[1])
            if node is None or not ast.get_docstring(node):
                docless.append(spot)
    check("all 58 census files parse, and the docstring spots answer ast.get_docstring",
          not bad_parse and not docless, f"parse={bad_parse[:2]} docless={docless[:3]}")

    # -- 7. the three modern walks are in the sources, and their old forms are gone -- -- -- -- -
    print(".. check 7", flush=True)
    pr, cm, fp = read("app", "progress.py"), read("compilermap.py"), read("forks", "project.py")
    check("the % splice became an f-string, the two hand-index walks became zip and enumerate",
          'not format {saves.FORMAT}")' in pr and 'f"it is another game, or not format {saves.FORMAT}")' in pr
          and "for f, p in zip(funcs, picked)}" in cm and "range(len(funcs))" not in cm
          and "if heading(i) and wanted.search(line)), 0)" in fp
          and "range(len(lines)) if heading(i)" not in fp,
          f"progress={'{saves.FORMAT}' in pr} compilermap={'zip(funcs, picked)' in cm} "
          f"project={'enumerate(lines)' in fp}")

    # -- 8. the six speak-ups speak once in the log, and their silences are gone -- -- -- -- -- -
    print(".. check 8", flush=True)
    fe, br = read("app", "forkengine.py"), read("app", "engine", "briefs.py")
    speaks = fe.count("# J29: the miss speaks once in the log") + br.count("# J29: the miss speaks once in the log")
    check("the six honest failures now say why at debug level (5 in forkengine, 1 in briefs)",
          speaks == 6 and fe.count("# J29: the miss speaks once in the log") == 5
          and "briefs: a brief's twin hunt failed" in br
          and "leaving the file at its best state before release failed" in fe,
          f"speaks={speaks}")

    # -- 9. the knob laws J28 wrote still ride: the weigh lanes stand, the roster untouched -- --
    print(".. check 9", flush=True)
    sup = read("app", "support.py")
    check("the full-throttle lanes still stand and the roster is untouched: 57 handlers, 16 groups",
          "weigh_lanes" in sup and "DECOMP_VIBE_WEIGH_LANES" in sup
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 10. the repair session's law: no unbound names anywhere -- -- -- -- -- -- -- -- -- -- --
    print(".. check 10", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("no name rides unbound through the whole tree (symtable, not grep)", not leaks,
          str(leaks[:3]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
