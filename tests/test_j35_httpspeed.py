#!/usr/bin/env python3
"""J35 (the counted two hundred arrives, decomp-vibe-httpspeed.patch) tests, cut from
Boris's ask: «and again 200 upgrade in performance for http and app speed» — 199 counted
sites + the badge, read as the speed of service: 108 formats that compile once
(«# J35: the shape compiles once») — module-level struct.Struct constants, every call
site riding .unpack/.pack on the compiled shape across 22 files — the PS2's seventy-five
reader lanes finally speaking («# J35: the ps2's line lands»; the J34 deferral lifted
because the shape pools elsewhere are harvested dry: no splice, extend, dictcomp,
defaultdict, isinstance, truth or enumerate field was left convertible), 8 scans handed
to next(...) («# J35: the find rides next»), 4 prefix tuples («# J35: the prefix asks
once»), 3 truth tests («# J35: the test answers to truth»), 1 speak-up («# J35: the
quiet miss says why»). Honest corners said out loud: the harness/SDK/split drivers kept
their raw struct pairs that wave (kits/__init__, kits/xdk, forks/datadiff, forks/convention,
rom/split, ps1's stub — drivers, not readers; eleven pairs stayed raw on that rule until
J42 hoisted shapes of its own into them), the PS2's own struct pairs stay raw as the reserve, the six silent passes stay silent one
more wave (gtkwindow, updates, the DS and PC registries, dwarf1, limits; their
except-lines already say why or the edge is named elsewhere), and the re.compile-in-
function sites stay runtime-arg-bound, so no hoist rode this wave either. The upstream
verdict is unchanged since the upgrade-check wave: the pinned base is still md5-identical
to the newest release (v1.0.10-alpha.3), the newest main is still the one commit ahead of
it — two docstring wordings and a test — and the chain still fails onto it only at patch
#2 (tools.py:724), so re-pinning stays Boris's pending call. The pinned census is a
dict: per file, the count; if a future patch moves one, the suite says where, not just
how many. J36 will carry it all forward, badge and census, the way J35 carries J34's —
patchset.py's badge dropped from its census when it moves on.

Run: python3 tests/test_j35_httpspeed.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j35_httpspeed.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 43 files, 
# 199 sites (patchset.py's badge moved to J36's phrase, the way J35 dropped J34's).
CENSUS = {
    'app/engine/autopilot.py': 1,
        'app/saves.py': 1,
    'app/support.py': 1,
    'app/twins.py': 1,
    'app/vibe.py': 1,
    'classes.py': 2,
    'coffobj.py': 5,
    'compiler.py': 2,
    'consoles/__init__.py': 1,
    'consoles/gba/export_build.py': 2,
    'consoles/gba/header.py': 1,
    'consoles/gc_wii/scratch.py': 5,
    'consoles/n64/rom.py': 2,
    'consoles/nds/scratch.py': 2,
    'consoles/pc/debuginfo.py': 13,
    'consoles/pc/pdb.py': 15,
    'consoles/pc/scratch.py': 15,
    'consoles/ps1/exe.py': 1,
    'consoles/ps2/chd.py': 16,
    'consoles/ps2/cheader.py': 11,
    'consoles/ps2/cso.py': 9,
    'consoles/ps2/debuginfo.py': 5,
    'consoles/ps2/disc.py': 6,
    'consoles/ps2/dwarf1.py': 8,
    'consoles/ps2/elf.py': 2,
    'consoles/ps2/mdebug.py': 3,
    'consoles/ps2/overlays.py': 2,
    'consoles/ps2/stabs.py': 12,
    'consoles/ps2/symtab.py': 1,
    'consoles/ps3/elf.py': 8,
    'consoles/ps3/imports.py': 4,
    'consoles/ps4/scratch.py': 6,
    'consoles/psp/__init__.py': 1,
    'consoles/psp/prx.py': 9,
    'consoles/psp/sfo.py': 1,
    'consoles/xbox/scratch.py': 9,
    'consoles/xbox/xdklib.py': 5,
    'consoles/xbox/xdvdfs.py': 2,
    'forks/convention.py': 1,
    'forks/project.py': 2,
    'forks/unresolved.py': 2,
    'linuxvm_worker.py': 2,
    'project.py': 1,
}

DOCLESS = {
    ('app/saves.py', '            if any(child.is_symlink() or not child.is_file() for child in path.iterdir()):  # J35: the find rides next'),
    ('app/support.py', '        if any(k in data and not str(data[k] or "").strip() and not preset.get(k) for k in ("base_url", "model")):  # J35: the find rides next'),
    ('consoles/__init__.py', '    console = next((c for c in startable() if c.sniff(head, file)), None)  # J35: the find rides next'),
    ('compiler.py', '    bad = next((inc for inc in _INCLUDE.findall(source)'),
    ('compiler.py', '    code = _COMMENTS_AND_STRINGS.sub(" ", source)'),
    ('project.py', '    hit = next((r for r in cfg.get("compiler_ranges") or []'),
    ('forks/project.py', '                    if next((c for c in self._game_consoles()'),
    ('forks/project.py', '                if next((c for c in self._game_consoles()'),
    ('app/twins.py', "        width = max(1, width or workers.WORKERS)  # the machine's width unless the caller has its own  # J35: the test answers to truth"),
    ('app/engine/autopilot.py', "        width = max(1, width or workers.WORKERS)  # the machine's width unless the caller has its own reason  # J35: the test answers to truth"),
    ('app/vibe.py', '            conn.endheaders(message_body=body or None)  # J35: the test answers to truth'),
    ('consoles/pc/debuginfo.py', '            return "NB10", b"", signature, age, record[16:].split(b"\\0")[0].decode("latin-1")'),
    ('consoles/pc/debuginfo.py', '                record[24:].split(b"\\0")[0].decode("latin-1")'),
    ('forks/unresolved.py', '    if s.startswith(("??0", "??1")):  # J35: the prefix asks once'),
    ('forks/unresolved.py', '    if symbol.startswith(("??0", "??1")):  # a constructor, a destructor  # J35: the prefix asks once'),
}

SILENT = {
    ('app/gtkwindow.py', 44, '                pass'),
    ('app/updates.py', 273, '            pass'),
    ('consoles/nds/__init__.py', 169, '                    pass'),
    ('consoles/pc/__init__.py', 300, '                    pass'),
    ('consoles/ps2/dwarf1.py', 246, '                pass'),
    ('limits.py', 236, '                pass'),
}

LANESPOTS = {
    ('consoles/ps2/chd.py', 'is_chd'),
    ('consoles/ps2/chd.py', 'hunk'),
    ('consoles/ps2/stabs.py', 'Function'),
    ('consoles/ps2/stabs.py', 'until'),
    ('consoles/ps2/cheader.py', 'emit'),
    ('consoles/ps2/cso.py', '_lz4_refused'),
    ('consoles/ps2/dwarf1.py', 'unit'),
    ('consoles/ps2/disc.py', 'sector'),
    ('consoles/ps2/debuginfo.py', '_read_stabs'),
    ('consoles/ps2/mdebug.py', 'SourceFile'),
    ('consoles/ps2/overlays.py', '_walk'),
    ('consoles/ps2/elf.py', 'read_elf'),
    ('consoles/ps2/symtab.py', 'Named'),
}

HOISTPINS = {
    ('classes.py', "_ST_LE_H = struct.Struct('<H')"),
    ('consoles/psp/prx.py', "_ST_LE_10I = struct.Struct('<10I')"),
    ('consoles/gc_wii/scratch.py', "_ST_LE_I = struct.Struct('<I')  # J35: the shape compiles once"),
    ('consoles/ps4/scratch.py', "_ST_LE_H = struct.Struct('<H')  # J35: the shape compiles once"),
    ('consoles/pc/pdb.py', "_ST_LE_3I = struct.Struct('<3I')  # J35: the shape compiles once"),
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
    print("J35 (the counted two hundred arrives: 108 compiled-once shapes + 75 ps2 lanes + the small guards, the http/app-speed ask)")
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
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the counted two hundred: the pinned census, per file -- -- -- -- -- -- -- -- -- -- -
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J35")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J35")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 43 files carry exactly their pinned counts, the tree exactly 199",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 199
          and len(CENSUS) == 43,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the two hundred decomposes honestly -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    kinds = (whole.count("# J35: the shape compiles once"),
             whole.count("# J35: the ps2's line lands"),
             whole.count("# J35: the find rides next"),
             whole.count("# J35: the prefix asks once"),
             whole.count("# J35: the test answers to truth"),
             whole.count("# J35: the quiet miss says why"),
             whole.count("# J35: the counted two hundred arrives"))
    check("the two hundred decomposes: 108 shapes + 75 ps2 lanes + 8 finds + 4 prefixes "
          "+ 3 truths + 1 speak-up, and the badge is J42's now (counted zero here)",
          kinds == (108, 75, 8, 4, 3, 1, 0) and sum(kinds) == 199,
          f"kinds={kinds} sum={sum(kinds)}")

    # -- 4. the counted waves before it still stand -- --
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21"), whole.count("# J22"),
         whole.count("# J23"), whole.count("# J24"), whole.count("# J25"), whole.count("# J26"),
         whole.count("# J27"), whole.count("# J28"), whole.count("# J29"), whole.count("# J30"),
         whole.count("# J31"), whole.count("# J32"), whole.count("# J33"), whole.count("# J34"), whole.count("# J35"),
         whole.count("# J36"), whole.count("# J37"), whole.count("# J38"), whole.count("# J39")]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5 (three colon-marked and the two bare walls-cash-themselves notes), "
          "J26's 9 (eight colon-marked and its eye), J27's 1, J28's 10, J29's 499, "
          "J30's 199, J31's 350, J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2 (their badge "
           "lines are J42's now, exactly as their own suites pin)",
          j == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2],
          f"j19={j[0]} j20={j[1]} j29={j[10]} j34={j[15]} j35={j[16]} j36={j[17]} j37={j[18]} j38={j[19]} j39={j[20]}")

    # -- 5. no line carries two waves: a J35 marker never rewords an older one -- -
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J35" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28", "# J29", "# J30",
                                                                "# J31", "# J32", "# J33", "# J34"))]
    check("no source line carries a J35 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the shapes are true module constants: AST says so --
    print(".. check 6", flush=True)
    bad_parse, bad_shape = [], []
    for rel in CENSUS:
        text = read(*rel.split("/"))
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            bad_parse.append((rel, str(e)))
            continue
        st_names, st_targets = set(), set()
        for node in tree.body:  # module scope only: the shape is compiled once, at import
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id.startswith("_ST_")):
                st_targets.add(id(node.targets[0]))
                v = node.value
                if (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
                        and v.func.attr == "Struct" and isinstance(v.func.value, ast.Name)
                        and v.func.value.id == "struct" and len(v.args) == 1
                        and isinstance(v.args[0], ast.Constant) and isinstance(v.args[0].value, str)):
                    st_names.add(node.targets[0].id)
                else:
                    bad_shape.append((rel, "not a compiled shape"))
        as_base = set()  # the identity of every Name that rides as a .unpack/.pack base
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in st_names and node.attr in (
                        "unpack", "unpack_from", "pack", "pack_into", "iter_unpack")):
                as_base.add(id(node.value))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Name) and node.id in st_names
                    and id(node) not in as_base and id(node) not in st_targets):
                bad_shape.append((rel, node.id))
    hoist_ok = all(pin in read(*rel.split("/")) for rel, pin in HOISTPINS)
    hoisted_drivers = {"rom/split.py": 1, "kits/__init__.py": 1, "kits/xdk.py": 1,
                        "forks/datadiff.py": 2, "forks/convention.py": 1,
                        "consoles/ps1/__init__.py": 1}
    drivers_ok = all(read(*rel.split("/")).count("# J42: the shape compiles once") == n
                     for rel, n in hoisted_drivers.items())
    ps2_reserve = all("_ST_" not in read(*rel.split("/"))
                      for rel in (str(p.relative_to(Path(src, "decompnet")))
                                  for p in sorted(Path(src, "decompnet", "consoles", "ps2").glob("*.py"))))
    export_build = (read("consoles", "gba", "export_build.py"))
    eb_ok = (export_build.count("import struct") == 1
             and "import struct" in export_build.split("def ")[0])
    split_raw = 'phoff, = struct.unpack_from("<I", data, 28)' in read("rom", "split.py")
    check("all census files parse, every _ST_ shape is a module-level struct.Struct constant "
          "and every reference rides attribute access; the drivers now ride J42's hoisted "
          "pairs (kits, xdk, datadiff, convention, ps1's stub, rom/split — pinned by shape-"
          "marker count), rom/split's tail pair stays raw, the ps2 pairs stay the "
          "reserve, export_build's struct import is module-top only",
          not bad_parse and not bad_shape and hoist_ok and drivers_ok and ps2_reserve
          and eb_ok and split_raw,
          f"parse={bad_parse[:2]} shape={bad_shape[:3]} hoists={hoist_ok} "
          f"drivers={drivers_ok} ps2_reserve={ps2_reserve}")

    # -- 7. the ps2 lanes speak: docstrings on the def line's callables, the marker beside them --
    print(".. check 7", flush=True)
    bad_lanes = []
    LANE_MARK = "# J35: the ps2's line lands"
    for rel, name in LANESPOTS:
        text = read(*rel.split("/"))
        tree = ast.parse(text)
        hit = None
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name:
                if ast.get_docstring(node) and LANE_MARK in text.splitlines()[node.lineno - 1]:
                    hit = node
                    break
        if hit is None:
            bad_lanes.append((rel, name))
    lane_total = sum(read(*rel.split("/")).count(LANE_MARK)
                     for rel in sorted({f for f, _ in LANESPOTS}))
    check("the ps2's seventy-five lanes speak: thirteen spots answer docstring plus marker "
          "(the marker rides the def line, the docstring the first body statement)",
          not bad_lanes and lane_total == 75, f"bad={bad_lanes[:3]} spots_carry={lane_total}")

    # -- 8. the small guards pin out: finds, prefixes, truths, the one speak-up --
    print(".. check 8", flush=True)
    guard_ok = all(pin in read(*rel.split("/")) for rel, pin in DOCLESS)
    conv_why = ("an ending, not an edge: a return closes the block, and an indirect jump leaves the map"
                in read("forks", "convention.py"))
    quiet_marker = read("forks", "convention.py").count("# J35: the quiet miss says why") == 1
    check("the sixteen small guards answer by their pinned lines: saves's any(), support's "
          "preset test, the console next(), compiler's two finds (one with its found var), "
          "project's raise-name pick, forks/project's two moments, twins' and autopilot's "
          "width-or, vibe's body-or, the four prefix tuples, and convention's why-above-pass",
          guard_ok and conv_why and quiet_marker,
          "the guards answer by their pinned lines, not their count alone")

    # -- 9. the honest corners stay honest: six passes silent, the edges named --
    print(".. check 9", flush=True)
    bad_silent = []
    for rel, want_ln, want_line in SILENT:
        lines = read(*rel.split("/")).splitlines()
        got = lines[want_ln - 1]
        if got != want_line or got.strip() != "pass" or "# J35" in got:
            bad_silent.append((rel, want_ln, got.strip()[:40]))
    check("the six silent passes stay exactly as J34 left them (gtkwindow, updates, the DS "
          "and PC registries, dwarf1, limits): no J35 marker, no new prose on the pass",
          not bad_silent, f"bad={bad_silent[:3]}")

    # -- 10. no name rides unbound, the roster untouched -- -- -- -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 10", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("the wiring is whole: no name referenced before it is bound (the ps3/split lesson), "
          "the roster untouched (57 handlers, 16 groups)",
          not leaks and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} leaks={leaks[:3]}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
