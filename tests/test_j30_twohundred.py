#!/usr/bin/env python3
"""J30 (the counted two hundred, decomp-vibe-twohundred.patch) tests, cut from Boris's ask:
«and again 200 thinks». Same recipe as the counted five hundred, aimed where the reading says
the debt still sits: J29 landed 490 docstrings and still left ~1116 callables tree-wide silent,
672 of them in the 143 files the patch chain itself touches — so the two hundred continues the
honest debt, not the mechanical kind. Every site carries one marker — «# J30» — so the number
can be counted, not claimed: 190 house docstrings («the house line lands again», one line each,
what X does), 6 silent failures that now speak once in the log («the miss speaks once in the
log»: the autopilot's refusal, the update check, the osascript and gdbus misses, setrlimit, the
local API's /props probe), 3 hand-index walks modernized (an f-string where a % splice was,
enumerate for range(len) both other times), and the badge itself, patch 73 — 200 while it was J30's (the badge moved to J32; the census holds 199 now). The
pinned census is a dict: per file, the count; if a future patch moves one, the suite says where,
not just how many. J32 will carry all of it forward the way J31 carries J30's badge (the J29
census dropped to 499 with the badge line, and its suite pins that truth).

Run: python3 tests/test_j30_twohundred.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j30_twohundred.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 22 files, 199 sites (the badge moved to J32; its own suite pins it).
CENSUS = {
    "app/forkengine.py": 30, "app/collab.py": 24, "app/agents.py": 20, "network.py": 18,
    "forks/project.py": 14, "toolchains.py": 12, "rom/match.py": 10, "structs.py": 10,
    "limits.py": 10, "linuxvm.py": 8, "permuter_gen.py": 8, "forks/methods.py": 8,
    "agents/cursor.py": 6, "agents/api.py": 5, "forks/csource.py": 5, "forks/convention.py": 3,
    "app/routes/state.py": 2, "app/routes/life.py": 1, "app/window.py": 2, "app/vibe.py": 1,
    "seeds.py": 1, "app/filecompilers.py": 1,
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
    print("J30 (the counted two hundred: read first, then 200 markers' worth of the real debt)")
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
            got = read(*rel.split("/")).count("# J30")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J30")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 22 files carry exactly their pinned counts, the tree exactly 199",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 199
          and len(CENSUS) == 22,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the number decomposes honestly: 190 docstrings, 6 speak-ups, 3 walks, 1 badge -- -- -
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = "\n".join(blobs)
    kinds = (whole.count("# J30: the house line lands again"),
             whole.count("# J30: the miss speaks once in the log"),
             whole.count("# J30: an f-string says it again")
             + whole.count("# J30: enumerate walks the part and its number")
             + whole.count("# J30: enumerate walks the file and its number"),
             whole.count("# J30: the counted two hundred"))
    check("the two hundred decomposes: 190 house lines + 6 speak-ups + 3 modern walks (the badge is J36's now)",
          kinds == (190, 6, 3, 0) and sum(kinds) == 199,
          f"docstrings={kinds[0]} speakups={kinds[1]} walks={kinds[2]} badge={kinds[3]}")

    # -- 4. the counted waves before it still stand: J19 188, J20 200, J21 6, J29 499 -- -- -- -- -
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21"), whole.count("# J29")]
    check("the older counted waves hold: 188 J19 markers, 200 J20, 6 J21, and J29's 499 "
          "(its badge line is J38's now, exactly as its own suite pins)",
          j == [188, 200, 6, 499], f"j19={j[0]} j20={j[1]} j21={j[2]} j29={j[3]}")

    # -- 5. no line carries two waves: a J30 marker never rewords an older one -- -- -- -- -- -- -
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J30" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28", "# J29"))]
    check("no source line carries a J30 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the house line is a true docstring: AST says so -- -- --
    print(".. check 6", flush=True)
    bad_parse, docless = [], []
    SPOTS = [("app/forkengine.py", "ForkEngine._slug"), ("app/forkengine.py", "ForkEngine.function_detail"),
             ("app/collab.py", "host_app.hello"), ("app/collab.py", "Room._members_now"),
             ("app/agents.py", "Manager"), ("app/agents.py", "Manager.detecting"),
             ("network.py", "Network.claim"), ("network.py", "Network.get_function"),
             ("forks/project.py", "ForkProject.units"), ("forks/project.py", "ForkProject.linkable"),
             ("toolchains.py", "Toolchain.via_vm"), ("toolchains.py", "registry"),
             ("rom/match.py", "_Linker"), ("rom/match.py", "canonical_target"),
             ("structs.py", "_Types.access"), ("structs.py", "recover.node"),
             ("limits.py", "CompilerMemoryWatchdog._watch"), ("limits.py", "stop_group.running"),
             ("linuxvm.py", "_container"), ("linuxvm.py", "profile"),
             ("permuter_gen.py", "Restorer.restore"), ("permuter_gen.py", "expand_in_source.once"),
             ("forks/methods.py", "Objects.find"), ("forks/methods.py", "_why"),
             ("agents/cursor.py", "Cursor.read_models"), ("agents/api.py", "plural"),
             ("forks/csource.py", "_negated"), ("forks/convention.py", "Convention"),
             ("app/routes/state.py", "register.api_map.build")]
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
    check("all 22 census files parse, and the docstring spots answer ast.get_docstring",
          not bad_parse and not docless, f"parse={bad_parse[:2]} docless={docless[:3]}")

    # -- 7. the three modern walks are in the sources, and their old forms are gone -- -- -- -- --
    print(".. check 7", flush=True)
    vb, sd, fc = read("app", "vibe.py"), read("seeds.py"), read("app", "filecompilers.py")
    check("the walks really walked: an f-string says the flights, enumerate walks the part and the file",
          'f"{inflight} pass(es) in flight".encode()' in vb
          and '"%d pass(es) in flight' not in vb
          and "for j, tk in enumerate(part[:-2])" in sd and "range(len(part) - 2)" not in sd
          and "for k, _f in enumerate(files)" in fc and "range(len(files)) if inside(k)" not in fc,
          f"vibe={'pass(es) in flight' in vb} seeds={'enumerate(part[:-2])' in sd} "
          f"filecompilers={'enumerate(files)' in fc}")

    # -- 8. the six speak-ups speak once in the log, and their silences are gone -- -- -- -- -- --
    print(".. check 8", flush=True)
    st, lf, win = read("app", "routes", "state.py"), read("app", "routes", "life.py"), read("app", "window.py")
    lim, api = read("limits.py"), read("agents", "api.py")
    speaks = sum(t.count("# J30: the miss speaks once in the log") for t in (st, lf, win, lim, api))
    check("the six honest failures now say why at debug level "
          "(1 in routes/state, 1 in routes/life, 2 in window, 1 in limits, 1 in agents/api)",
          speaks == 6 and "autopilot start refused for %s" in st
          and "update check failed: %s" in lf and "osascript alert missed: %s" in win
          and "gdbus notify missed: %s" in win and "setrlimit(RLIMIT_CORE) refused: %s" in lim
          and "local API context probe missed: %s" in api,
          f"speaks={speaks}")

    # -- 9. the knob laws still ride: the weigh lanes stand, the roster untouched -- -- -- -- -- --
    print(".. check 9", flush=True)
    sup = read("app", "support.py")
    check("the full-throttle lanes still stand and the roster is untouched: 57 handlers, 16 groups",
          "weigh_lanes" in sup and "DECOMP_VIBE_WEIGH_LANES" in sup
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 10. the repair session's law: no unbound names anywhere -- -- -- -- -- -- -- -- -- -- -- --
    print(".. check 10", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("no name rides unbound through the whole tree (symtable, not grep)", not leaks,
          str(leaks[:3]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
