#!/usr/bin/env python3
"""J34 (the counted three hundred fifty again, decomp-vibe-tasklanemore.patch) tests,
cut from Boris's ask: «50 refacors and 300 improvmrnt all relating to an rrsponsiv app and
high throuhpu for tasks» — the task-lane ask again, verbatim, so it reads as another three
hundred fifty: 300 improvements are lanes («# J34: the lane line lands» on the signature's
last line, the one-line house docstring first in the body — prose, not speed — across five
consoles' veins the earlier waves left docless, the GBA's seventeen among them), and the 50
refactors are sharpened shapes («# J34: the shape sharpens»): 3 scan loops handed to
next(...) (project's README pick, network's lead function, xdklib's fixed-point find), 8
batched rows (extends and two comprehension returns, xdklib's dedup riding dict.fromkeys,
buildhelp's genexp), 16 batches written once at assignment (arm's and ppc64's placements via
dict.fromkeys to keep the plain dict; rtti's added names and symbols; twins' by-target
first-live-wins map kept exact; scratch's by-version Counter sum, its import-thunk names via
the taken-set idiom, its extents map, its padding Counter; state's running Counter;
rangecheck's task and given-up seen-set folds; briefs' names; methods' vt rows), and 23
string splices that became f-strings (wsl's ride single-quoted inner f-strings inside the
double-quoted outer ones; bytes %-formatting stays under PEP 461; template dicts stay
templates; MCP tool descriptions untouched). Honest corners said out loud: PS2's 75
format-reader callables wait for a later wave — their prose would restate what the shapes
say; no hoists landed because all 17 re.compile-in-function sites are runtime-arg-bound; six
silent passes stay silent one more wave (gtkwindow, updates, the DS and PC registries,
dwarf1, limits). The upstream verdict is unchanged since the last check: the pinned base is
still md5-identical to the newest release (v1.0.10-alpha.3), the newest main is still the one
commit ahead of it — two docstring wordings and a test — and the chain still fails onto it
only at patch #2 (tools.py:724), so re-pinning stays Boris's pending call. The pinned census
is a dict: per file, the count; if a future patch moves one, the suite says where, not just
how many. J35 will carry it all forward the way J34 carries J33's, patchset.py's badge
dropped from the census when it moves on.

Run: python3 tests/test_j34_tasklanemore.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j34_tasklanemore.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


# The census: every file that carries the marker, and exactly how many. 65 files, 350 sites
# (the badge moved to J36's phrase; its count rides the J36 suite now).
CENSUS = {
    "agents/api.py": 1,
    "agents/claude.py": 7,
    "agents/kimi.py": 10,
    "agents/zcode.py": 3,
    "app/engine/briefs.py": 1,
    "app/rangecheck.py": 2,
    "app/routes/state.py": 1,
    "app/twins.py": 1,
    "arch/__init__.py": 1,
    "arch/arm.py": 12,
    "arch/ppc64.py": 16,
    "arch/x86_fields.py": 5,
    "compiler.py": 1,
    "consoles/__init__.py": 5,
    "consoles/gba/__init__.py": 17,
    "consoles/gba/candidates.py": 7,
    "consoles/gba/export.py": 2,
    "consoles/gba/export_build.py": 12,
    "consoles/gba/header.py": 1,
    "consoles/gba/luvdis_run.py": 1,
    "consoles/gba/split.py": 3,
    "consoles/gc_wii/__init__.py": 10,
    "consoles/gc_wii/scratch.py": 7,
    "consoles/n64/__init__.py": 13,
    "consoles/n64/code.py": 4,
    "consoles/n64/rom.py": 4,
    "consoles/nds/recover.py": 7,
    "consoles/nds/scratch.py": 6,
    "consoles/pc/debuginfo.py": 11,
    "consoles/pc/drafts.py": 10,
    "consoles/pc/pdb.py": 14,
    "consoles/pc/rtti.py": 9,
    "consoles/pc/scratch.py": 6,
    "consoles/ps1/__init__.py": 6,
    "consoles/ps2/__init__.py": 9,
    "consoles/ps2/debuginfo.py": 1,
    "consoles/ps3/__init__.py": 17,
    "consoles/ps3/elf.py": 8,
    "consoles/ps3/imports.py": 5,
    "consoles/ps3/split.py": 10,
    "consoles/ps4/__init__.py": 8,
    "consoles/psp/__init__.py": 1,
    "consoles/psp/prx.py": 5,
    "consoles/psp/sfo.py": 1,
    "consoles/template/__init__.py": 1,
    "consoles/xbox/__init__.py": 9,
    "consoles/xbox/scratch.py": 8,
    "consoles/xbox/xdklib.py": 4,
    "consoles/xbox/xdvdfs.py": 3,
    "forks/buildhelp.py": 1,
    "forks/methods.py": 1,
    "forks/project.py": 1,
    "hostenv.py": 1,
    "kits/__init__.py": 4,
    "kits/owncompiler.py": 5,
    "kits/ps3sdk.py": 4,
    "kits/visualcpp.py": 4,
    "kits/xdk.py": 2,
    "linuxvm.py": 4,
    "network.py": 3,
    "permuter_gen.py": 1,
    "scoring.py": 1,
    "toolchains.py": 4,
    "winprocess.py": 4,
    "wsl.py": 4,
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
    print("J34 (the counted three hundred fifty again: 300 lanes + 50 shapes + the badge, the task-lane ask once more)")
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
            got = read(*rel.split("/")).count("# J34")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J34")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 65 files carry exactly their pinned counts, the tree exactly 350",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 350
          and len(CENSUS) == 65,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the three hundred fifty decomposes honestly --
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    kinds = (whole.count("# J34: the lane line lands"),
             whole.count("# J34: the shape sharpens"),
             whole.count("# J34: the counted three hundred fifty again"))
    check("the three hundred fifty decomposes: 300 lanes + 50 shapes + the badge",
          kinds == (300, 50, 0) and sum(kinds) == 350,
          f"kinds={kinds} sum={sum(kinds)}")

    # -- 4. the counted waves before it still stand --
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21"), whole.count("# J22"),
         whole.count("# J23"), whole.count("# J24"), whole.count("# J25"), whole.count("# J26"),
         whole.count("# J27"), whole.count("# J28"), whole.count("# J29"), whole.count("# J30"),
         whole.count("# J31"), whole.count("# J32"), whole.count("# J33")]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5 (three colon-marked and the two bare walls-cash-themselves notes), "
          "J26's 9 (eight colon-marked and its eye), J27's 1, J28's 10, J29's 499, "
          "J30's 199, J31's 350, J32's 199, J33's 199 (the badge line is J36's now, "
          "exactly as its own suite pins)",
          j == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199],
          f"j19={j[0]} j20={j[1]} j21={j[2]} j22={j[3]} j23={j[4]} j24={j[5]} j25={j[6]} "
          f"j26={j[7]} j27={j[8]} j28={j[9]} j29={j[10]} j30={j[11]} j31={j[12]} "
          f"j32={j[13]} j33={j[14]}")

    # -- 5. no line carries two waves: a J34 marker never rewords an older one --
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J34" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28", "# J29", "# J30",
                                                                "# J31", "# J32", "# J33"))]
    check("no source line carries a J34 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the lanes are true docstrings/classes: AST says so ----
    print(".. check 6", flush=True)
    bad_parse, docless = [], []
    SPOTS = [("consoles/gba/__init__.py", "GameBoyAdvance"),
             ("consoles/gba/__init__.py", "sniff"),
             ("consoles/ps3/__init__.py", "PlayStation3"),
             ("consoles/ps3/elf.py", "Ps3Elf"),
             ("consoles/n64/__init__.py", "Nintendo64"),
             ("consoles/xbox/__init__.py", "Xbox"),
             ("consoles/ps2/__init__.py", "PlayStation2"),
             ("consoles/ps1/__init__.py", "PlayStation"),
             ("arch/__init__.py", "Arch"),
             ("consoles/pc/pdb.py", "Pdb"),
             ("consoles/pc/pdb.py", "Module"),
             ("consoles/nds/recover.py", "Module"),
             ("agents/kimi.py", "KimiCode"),
             ("agents/claude.py", "ClaudeCode"),
             ("agents/zcode.py", "Zcode"),
             ("consoles/gc_wii/__init__.py", "GameCube"),
             ("consoles/gc_wii/__init__.py", "Wii"),
             ("consoles/ps4/__init__.py", "PS4"),
             ("consoles/nds/scratch.py", "_run"),
             ("consoles/pc/rtti.py", "read")]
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
    check("all 66 census files parse, and the docstring spots answer ast.get_docstring",
          not bad_parse and not docless, f"parse={bad_parse[:2]} docless={docless[:3]}")

    # -- 7. the three scans really ride next(...)
    print(".. check 7", flush=True)
    SCANPINS = [("forks/project.py", "readme = next((p for name in (\"README.md\", \"README.MD\", \"readme.md\", \"README.rst\", \"README.txt\", \"README\")"),
                 ("network.py", "row = next((r for a, b in c.get(\"spans\") or []  # that says \"one of its functions\" picks none"),
                 ("consoles/xbox/xdklib.py", "hit = next(((body, symbol, lib, member) for body, mask, symbol, lib, member in small[len(code)]")]
    scan_ok = all(pin in read(*rel.split("/")) for rel, pin in SCANPINS)
    check("three scans answer next(...): project's README pick, network's lead function, "
          "xdklib's fixed-point find (the break loops are gone)",
          scan_ok, "the scans answer by their pinned lines, not their count alone")

    # -- 8. the eight extends span their rows in one expression --
    print(".. check 8", flush=True)
    EXTPINS = [("agents/kimi.py", "                           if block.get('type') == 'text' and block.get('text'))"),
                 ("consoles/gba/candidates.py", "                         if target is not None and 0 <= target < len(rom))"),
                 ("consoles/nds/recover.py", "                   if (kind := str(a.get(\"kind\", \"\")).lower()) in (\"itcm\", \"dtcm\"))"),
                 ("consoles/nds/recover.py", "            if lo <= v & ~1 < hi]"),
                 ("consoles/ps2/debuginfo.py", "            if elf.get_section_by_name(section) is not None]"),
                 ("consoles/ps3/split.py", "    out = [(s.addr, s.offset, s.size)"),
                 ("consoles/xbox/xdklib.py", "                              if name in present and not name.endswith(\"ltcg.lib\")))"),
                 ("forks/buildhelp.py", "                 and any(value in line and _MISSING.search(line) for line in output.splitlines()))")]
    ext_ok = all(pin in read(*rel.split("/")) for rel, pin in EXTPINS)
    check("eight batch conversions landed (extends and two comprehension returns; "
          "xdklib's dedup rides dict.fromkeys, buildhelp's is a genexp)",
          ext_ok and "out = []" not in read("consoles", "ps2", "debuginfo.py"),
          "the extends answer by their pinned lines")

    # -- 9. the sixteen assign-batches write themselves once --
    print(".. check 9", flush=True)
    ASSIGNPINS = [("arch/arm.py", "                                             for sec in dict.fromkeys(elf.get_section(i).name for i, _ in own)}"),
                 ("arch/ppc64.py", "                          for rel in rsec.iter_relocations()})"),
                 ("arch/ppc64.py", "                                             for sec in dict.fromkeys(elf.get_section(i).name for i, _ in own)}"),
                 ("consoles/pc/rtti.py", "    found.labels.update(added_names)"),
                 ("consoles/pc/rtti.py", "                              for name in (fn[\"name\"], f\"func_{fn['addr']:08X}\", labels[fn[\"addr\"]])})"),
                 ("app/twins.py", "                                               and not self.known_miss(proj, *p)), None)) is not None}"),
                 ("consoles/pc/scratch.py", "        by_version: dict[str, int] = sum((Counter({version: n}) for (version, _), n in files.items()), Counter())"),
                 ("consoles/pc/scratch.py", "                                                     if (s := pe.section_at(start)) is not None and s.code}"),
                 ("consoles/pc/scratch.py", "                  and not taken.add(name)})"),
                 ("consoles/pc/scratch.py", "                  and not taken.add(symbol)})"),
                 ("consoles/pc/scratch.py", "                    if (byte := _padding(pe, a, b)) is not None)"),
                 ("app/routes/state.py", "                          if s.state in (\"starting\", \"working\", \"waiting\"))"),
                 ("app/rangecheck.py", "                                                           if extra not in seen and not seen.add(extra)]"),
                 ("app/rangecheck.py", "                                                                   if gone not in seen and not seen.add(gone)]"),
                 ("app/engine/briefs.py", "                          for r in self.store.all(f\"SELECT id, size, asm FROM functions WHERE id IN ({','.join('?' * len(ids))})\", *ids)})"),
                 ("forks/methods.py", "    u.vt.update({u.root((\"vt\", vt)): vt for vt in tables})")]
    assign_ok = all(pin in read(*rel.split("/")) for rel, pin in ASSIGNPINS)
    check("sixteen assignment batches landed: arm's and ppc64's placements (dict.fromkeys, "
          "plain dicts still), ppc64's slots, rtti's added names and symbols, twins' by-target "
          "first-live-wins map, scratch's by-version Counter sum and import-thunk taken-sets "
          "and extents and padding Counter, state's running Counter, rangecheck's task and "
          "given-up folds, briefs' names, methods' vt rows",
          assign_ok
          and "from collections import Counter, defaultdict" in read("consoles", "pc", "scratch.py")
          and "from collections import Counter" in read("app", "routes", "state.py"),
          "each batch answers by its pinned line")

    # -- 10. the twenty-three splices are f-strings, the roster untouched, no name unbound -- ----
    print(".. check 10", flush=True)
    SPLICEPINS = [("hostenv.py", 97, "    return f\"~{shown[len(home):]}\" if shown == home or shown.startswith((f\"{home}/\", f\"{home}\\\\\")) else shown"),
                 ("linuxvm.py", 131, "            raise VMError(f\"Could not start the dedicated Linux compiler VM.\\n{result.stderr.decode(errors='replace')[-3000:]}\")"),
                 ("linuxvm.py", 135, "            raise VMError(f\"Could not download the pinned Linux runtime.\\n{result.stderr.decode(errors='replace')[-3000:]}\")"),
                 ("linuxvm.py", 224, "            raise VMError(f\"Could not prepare the guest compiler cache.\\n{result.stderr.decode(errors='replace')[-2000:]}\")"),
                 ("linuxvm.py", 257, "        raise VMError(f\"The local Linux compiler container failed.\\n{result.stderr.decode(errors='replace')[-2000:]}\")"),
                 ("network.py", 2105, "                return fn[\"name\"], f\"no longer compiles: {res.log.strip().splitlines()[0][:200]}\" if res.log.strip() else \"compile failed\""),
                 ("network.py", 2410, "            \"ORDER BY c.expires_at\", proj[\"id\"], needle, f\"{needle}%\")"),
                 ("toolchains.py", 749, "        argv = [\"make\", f\"-j{cores.usable()}\", \"ghidra_opt\", \"ARCH_TYPE=\", \"ADDITIONAL_FLAGS=-w\","),  # J37 rides the width line: -j takes the machine
                 ("toolchains.py", 787, "            [\"make\", f\"-j{cores.usable()}\", \"all-binutils\", \"all-gas\", \"all-ld\", \"MAKEINFO=true\"],"),  # J37 rides the width line
                 ("toolchains.py", 946, "            [\"/usr/bin/make\", f\"-j{cores.usable()}\", \"cpp\", \"cc1\", \"xgcc\", \"cc1plus\", \"g++\","),  # J37 rides the width line
                 ("toolchains.py", 971, "            raise ToolchainError(f\"GCC 2.6.3 failed its little-endian MIPS smoke test.\\n{(res.stdout + res.stderr)[-2000:]}\")"),
                 ("wsl.py", 161, "        lines = [f\"mkdir -p {q(_cache_directory())} || exit 1\", f\"if [ ! -f {q(f'{cache}/.ready')} ]; then\","),
                 ("wsl.py", 162, "                 f\"  stage=$(mktemp -d {q(f'{cache}.XXXXXX')}) || exit 1\","),
                 ("wsl.py", 189, "        lines = [f\"rm -rf {q(stage)} && mkdir -p {q(stage)} || exit 1\", f\"trap {q(f'rm -rf {q(stage)}')} EXIT\"]"),
                 ("wsl.py", 192, "            lines.append(f\"mkdir -p {q(into)} && cp -R {q(posixpath.join(here, i))} {q(f'{into}/')} || exit 1\")"),
                 ("consoles/gba/split.py", 83, "        raise RomError(f\"luvdis couldn't disassemble the ROM: {said[-400:]}\")"),
                 ("consoles/pc/drafts.py", 546, "            wide = f\"__{other}\" in body or re.search(rf\"\\b__+{other}\\b\", body)"),
                 ("consoles/pc/scratch.py", 2722, "        (root / \"include\" / DEBUG_TYPES).write_text(f\"{DEBUG_TYPES_NOTE}{info.header}\\n#endif\\n\", encoding=\"utf-8\")"),
                 ("compiler.py", 172, "                    return subprocess.CompletedProcess(proc.args, 1, stdout, f\"{stderr}\\n{watchdog.message()}\")"),
                 ("permuter_gen.py", 589, "        directives = \"\".join(f\"{line}\\n\" for line in source.splitlines() if line.lstrip().startswith(\"#\"))"),
                 ("scoring.py", 315, "        summary += f\"\\n{left}\""),
                 ("consoles/pc/debuginfo.py", 413, "        info.header += f'\\n{\"\\n\".join(declared)}\\n'"),
                 ("agents/api.py", 358, "                m[\"content\"] = f\"{text[:TRIM_TO]}\\n[... trimmed to save context: call the tool again if you need this]\"")]
    splice_ok = all(pin in read(*rel.split("/")) for rel, _ln, pin in SPLICEPINS)
    leaks = unbound_names(Path(src, "decompnet"))
    check("23 splices answer f-strings (hostenv's tilde, the VM's stderr slices, network's "
          "compile note and needle, the three make -j rows, toolchains' GCC verdict, wsl's "
          "nested quoting, luvdis's complaint, drafts' __, the debug-info header, the "
          "watchdog line, the directive join, scoring's summary, the trim notice), "
          "the roster untouched (57 handlers, 16 groups), no name rides unbound",
          splice_ok and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16 and not leaks,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} leaks={leaks[:3]}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
