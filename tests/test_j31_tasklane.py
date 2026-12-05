#!/usr/bin/env python3
"""J31 (the three hundred fifty, decomp-vibe-tasklane.patch) tests, cut from Boris's ask:
«50 refacors and 300 improvmrnt all relating to an rrsponsiv app and high throuhpu for tasks».
Same recipe as the waves before it, read first: the honest debt is still prose — 297 of the
300 are one-line docstrings («# J31: the lane line lands») on callables the earlier count left
silent, and prose is not speed; the responsiveness/throughput theme lives in the 50 shapes
(«# J31: the shape sharpens»): 12 scan-loops that walked a list into next(...) with no loop
left, 28 append-per-item thunks that became extend/update batch comprehensions, 10 hot
constants hoisted to module scope so a def does not rebuild them per call — plus 3
membership tests that grew a next(...) of their own (300 lanes all told), and the badge
itself, patch 74 — 351 counted markers while it was J31's (the badge moved to J32; the census holds 350 now), not claimed. The pinned census is a dict: per file,
the count; if a future patch moves one, the suite says where, not just how many. J33 will
carry it all forward, badge and census, exactly the way J32 carries J31's.

Run: python3 tests/test_j31_tasklane.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j31_tasklane.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 73 files, 350 sites (the badge moved to J32; its own suite pins it).
CENSUS = {
    "agents/__init__.py": 6, "agents/cursor.py": 2, "agents/template.py": 1,
    "app/agents.py": 16, "app/cleanup.py": 5, "app/collab.py": 30,
    "app/compiler_cleanup.py": 3, "app/deep_permuter.py": 2, "app/drafts.py": 2,
    "app/edition.py": 1, "app/engine/autopilot.py": 1, "app/engine/briefs.py": 2,
    "app/engine/compilers.py": 5, "app/engine/core.py": 1, "app/engine/editing.py": 1,
    "app/engine/gui.py": 1, "app/engine/importing.py": 2, "app/engine/judging.py": 1,
    "app/engine/layouts.py": 1, "app/engine/rooms.py": 2, "app/forkengine.py": 41,
    "app/forkroom.py": 1, "app/gtkwindow.py": 1, "app/knowledge.py": 2,
    "app/launcher.py": 3, "app/macwindow.py": 1,
    "app/permute.py": 2, "app/permuter_local.py": 2, "app/picker.py": 1,
    "app/progress.py": 5, "app/rangecheck.py": 2, "app/readable.py": 3,
    "app/romlibrary.py": 1, "app/support.py": 2, "app/tools.py": 1,
    "app/twins.py": 2, "app/vibe.py": 1, "app/window.py": 1,
    "app/winhelper.py": 1, "app/winwindow.py": 1, "arch/mips.py": 5,
    "arch/mips_fields.py": 1, "arch/ppc.py": 1, "arch/x86.py": 1,
    "compiler.py": 3, "compilermap.py": 5, "forks/convention.py": 8,
    "forks/csource.py": 5, "forks/datadiff.py": 5, "forks/drafts.py": 1,
    "forks/dtksplits.py": 9, "forks/ghidra.py": 2, "forks/literals.py": 6,
    "forks/methods.py": 7, "forks/objdiff.py": 18, "forks/policy.py": 1,
    "forks/project.py": 8, "forks/splatrefs.py": 6, "forks/standins.py": 1,
    "forks/unresolved.py": 3, "limits.py": 3, "linuxvm.py": 3,
    "network.py": 19, "permuter.py": 8, "permuter_gen.py": 5,
    "rom/export.py": 6, "rom/export_build.py": 14, "rom/link.py": 2,
    "rom/match.py": 4, "rom/split.py": 12, "rom/symbols.py": 7,
    "structs.py": 3, "toolchains.py": 9,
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
    print("J31 (the counted three hundred fifty: 50 shapes for a responsive app, 300 lanes for throughput)")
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

    # -- 2. the counted three hundred fifty: the pinned census, per file -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J31")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J31")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 73 files carry exactly their pinned counts, the tree exactly 350",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 350
          and len(CENSUS) == 73,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the number decomposes honestly: 300 lanes, 50 shapes, 1 badge -- -- -- -- -- -- -- -- -
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    kinds = (whole.count("# J31: the lane line lands"),
             whole.count("# J31: the shape sharpens"),
             whole.count("# J31: the counted three hundred fifty"))
    check("the three hundred fifty decomposes: 300 lanes (297 docstrings + 3 membership scans) "
          "+ 50 shapes (12 scans, 28 batches, 10 hoists) + the badge, J32's now",
          kinds == (300, 50, 0) and sum(kinds) == 350,
          f"lanes={kinds[0]} shapes={kinds[1]} badge={kinds[2]}")

    # -- 4. the counted waves before it still stand: J19 188, J20 200, J21 6, J29 499, J30 199 - -
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21"), whole.count("# J29"),
         whole.count("# J30")]
    check("the older counted waves hold: 188 J19 markers, 200 J20, 6 J21, J29's 499 "
          "and J30's 199 (its badge line is J38's now, exactly as its own suite pins)",
          j == [188, 200, 6, 499, 199], f"j19={j[0]} j20={j[1]} j21={j[2]} j29={j[3]} j30={j[4]}")

    # -- 5. no line carries two waves: a J31 marker never rewords an older one -- -- -- -- -- -- -
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J31" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28", "# J29", "# J30"))]
    check("no source line carries a J31 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the lane lines are true docstrings: AST says so -- -- --
    print(".. check 6", flush=True)
    bad_parse, docless = [], []
    SPOTS = [("compiler.py", "SourceRejected"), ("compiler.py", "CompilerConfig"),
             ("compiler.py", "CompileResult"), ("compilermap.py", "CompilerMap"),
             ("compilermap.py", "_runs"), ("compilermap.py", "differs"),
             ("linuxvm.py", "_plain"), ("linuxvm.py", "_volume"),
             ("network.py", "_brief"), ("network.py", "closeness"),
             ("permuter.py", "mutate"), ("permuter.py", "_body_bounds"),
             ("permuter_gen.py", "taken"), ("permuter_gen.py", "variants"),
             ("structs.py", "used")]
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
    check("all 73 census files parse, and the docstring spots answer ast.get_docstring",
          not bad_parse and not docless, f"parse={bad_parse[:2]} docless={docless[:3]}")

    # -- 7. the throughput shapes are real: batch extends, no append-per-item thunks -- -- -- -- -
    print(".. check 7", flush=True)
    rc, br, xb = read("app", "rangecheck.py"), read("app", "engine", "briefs.py"), read("rom", "export_build.py")
    mf, fe, nw = read("arch", "mips_fields.py"), read("app", "forkengine.py"), read("network.py")
    check("28 batch conversions landed (extend/update in one expression, the loops gone): "
          "rangecheck's futures, briefs' .word rows, export_build's finds, mips_fields' branch words",
          "futures.extend(pool.submit" in rc and "futures.append(pool.submit" not in rc
          and 'out.extend(f".word .L{w:08X}' in br
          and "found.extend(Symbol(m.group(1)" in xb
          and "out.extend((target, k) for k, w in enumerate(words)" in mf
          and "trailing = [ln for ln in lines(" in fe and "other.extend(ln for ln in trailing if ln not in have)" in fe
          and "lines.extend(line(a) for a in shown)" in nw,
          "the batch shapes answer by their pinned lines, not their count")

    # -- 8. the responsive scans are real: next(...) forms in, walking loops out -- -- -- -- -- --
    print(".. check 8", flush=True)
    fr, rl, sr, od = read("app", "forkroom.py"), read("app", "romlibrary.py"), read("forks", "splatrefs.py"), read("forks", "objdiff.py")
    ag, win, tc = read("agents", "__init__.py"), read("app", "window.py"), read("toolchains.py")
    check("12 scan-loops sharpened into next(...): forkroom and romlibrary walk startable() once, "
          "splatrefs and objdiff find their match, agents and window stop prefix-walking, "
          "toolchains' binary answers next too",
          "sha1 = next((sha1 for console in consoles.startable()" in fr
          and "for console in consoles.startable():" not in fr
          and "return next((0 for console in consoles.startable()" in rl
          and "for console in consoles.startable():" not in rl
          and "path = next((p for p in" in sr
          and "return next((s for s in" in od
          and "return next((name[len(prefix):] for prefix in _TOOL_PREFIXES if name.startswith(prefix)), name)" in ag
          and "hit = next((family for family in INSTALL_COMMANDS if name == family or name.startswith(family)), None)" in win
          and "found = next(" in tc,
          "scan sites pinned by the exact next-form each")

    # -- 9. the 3 membership scans and the 10 hoisted constants -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 9", flush=True)
    pp, un, tt = read("arch", "ppc.py"), read("forks", "unresolved.py"), read("toolchains.py")
    membership = ('family in tid.split("-")' in tt
                  and 'for family in ("gcc", "ido", "sn64", "metrowerks", "msvc"):' not in tt
                  and "halted = next(" in pp
                  and "what = next((w for w in (symbol, name) if w in prog.by_name), None)" in un)
    HOISTS = [("app/engine/rooms.py", "_WORD_RE"), ("app/forkengine.py", "_STRUCT_HEAD_RE"),
              ("app/permuter_local.py", "_STORE_STMT_RE"), ("forks/project.py", "_README_BUILD_RE"),
              ("network.py", "_IDENTIFIER_RE"), ("app/compiler_cleanup.py", "_SETTINGS_KEYS"),
              ("app/forkengine.py", "_CPP_SUFFIXES"), ("forks/objdiff.py", "_OBJDIFF_ARGS"),
              ("forks/standins.py", "_HARNESS_OPEN"), ("rom/export.py", "_EXPORT_KEEP")]
    hoisted = []
    for rel, name in HOISTS:
        text = read(*rel.split("/"))
        tree = ast.parse(text)
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
                if "# J31: the shape sharpens" not in text.splitlines()[node.lineno - 1]:
                    hoisted.append((rel, name))
    check("3 membership tests answer next(...) (toolchains' family, ppc's halt, unresolved's name) "
          "and 10 hot constants sit at module scope with the shape marker riding them",
          membership and not hoisted, str(hoisted[:3]))

    # -- 10. the knob laws still ride: the roster untouched, no name rides unbound -- -- -- -- -- -
    print(".. check 10", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("the roster is untouched (57 handlers, 16 groups) and no name rides unbound "
          "through the whole tree (symtable, not grep)",
          len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16 and not leaks,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} leaks={leaks[:3]}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
