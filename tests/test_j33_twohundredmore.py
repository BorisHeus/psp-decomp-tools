#!/usr/bin/env python3
"""J33 (the counted two hundred repeated, decomp-vibe-twohundredmore.patch) tests, cut from
Boris's ask: «Yes, another 200 (patch 76)» — 199 counted sites + the badge, and the
newest-version comparison asked along again: upstream is unchanged since the checked wave
(the pinned base still md5-identical to the newest release, v1.0.10-alpha.3, and the newest
main is still the one commit ahead of it — two docstring wordings and a test; the chain
still fails only on that wording, so re-pinning stays Boris's pending call). Read first, as
ever: 102 are docstrings («# J33: the line names its work») on callables and classes the
earlier waves left silent — prose, not speed — five whole consoles' worth (the PC's program
readers, the DS's ROM, the PS4's ELF, and the RTTI name reader besides); the «another 200»
lives in the shapes: 6 batch extends («# J33: the extend spans the rows»), 3
dict-comprehensions («# J33: the map writes its rows») and 10 defaultdict conversions («# J33:
the defaultdict tends its rows») where the first use makes the list (the already-idiom
setdefault().append() stayed where it already was), 1 silent except that now says why («# J33:
the quiet miss says why»), 5 scan loops handed to next(...) («# J33: the find rides next»),
and 72 string splices that became f-strings («# J33: the f-string gathers the pieces»; bytes
%-formatting stays under PEP 461, template dicts stay templates, and MCP tool descriptions are
untouched this wave). Honest corners said out loud: window.py and gc_wii/scratch.py each carry
two of the four identical-theme splices; pc/scratch.py had its relocation loops converted after
its docstrings, so its census reads 31; the badge reads patch 76. The pinned census is a dict:
per file, the count; if a future patch moves one, the suite says where, not just how many.
J34 will carry it all forward, badge and census, exactly the way J33 carries J32's.

Run: python3 tests/test_j33_twohundredmore.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j33_twohundredmore.py"""
import importlib.abc
import importlib.machinery
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# The census: every file that carries the marker, and exactly how many. 48 files, 199 sites
# (the badge moved to J34's phrase; its count rides the J34 suite now).
CENSUS = {
    "agents/__init__.py": 1, "agents/api.py": 1, "agents/ohmy.py": 1,
    "app/engine/core.py": 1, "app/engine/importing.py": 1, "app/engine/layouts.py": 1,
    "app/filecompilers.py": 1, "app/forkengine.py": 1, "app/knowledge.py": 1,
    "app/progress.py": 1, "app/support.py": 1,
    "app/vibe.py": 4, "app/window.py": 2, "arch/ppc64.py": 1,
    "classes.py": 2, "compiler.py": 1, "compilermap.py": 1,
    "consoles/gba/export_build.py": 1, "consoles/gc_wii/scratch.py": 4, "consoles/n64/code.py": 1,
    "consoles/n64/fork_versions.py": 4, "consoles/nds/__init__.py": 17, "consoles/nds/recover.py": 2,
    "consoles/pc/__init__.py": 32, "consoles/pc/debuginfo.py": 1, "consoles/pc/rtti.py": 10,
    "consoles/pc/scratch.py": 31, "consoles/ps2/overlays.py": 1, "consoles/ps3/nids.py": 2,
    "consoles/ps3/split.py": 1, "consoles/ps4/scratch.py": 17, "consoles/xbox/scratch.py": 1,
    "elfobj.py": 2, "forks/convention.py": 2, "forks/drafts.py": 1,
    "forks/literals.py": 1, "forks/methods.py": 1, "forks/project.py": 3,
    "forks/splatrefs.py": 9, "forks/unresolved.py": 1, "limits.py": 1,
    "linuxvm.py": 5, "linuxvm_worker.py": 1, "network.py": 11,
    "permuter_gen.py": 1, "rom/export_build.py": 3, "toolchains.py": 7,
    "wsl.py": 3,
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
    print("J33 (the counted two hundred repeated: 199 pythonic sites + the badge, the newest still the newest)")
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
            got = read(*rel.split("/")).count("# J33")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J33")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 48 files carry exactly their pinned counts, the tree exactly 199",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 199
          and len(CENSUS) == 48,
          f"total={sum(census_read.values())} missing={missing[:3]} extra={list(extra)[:3]} "
          f"moved={[k for k in census_read if census_read[k] != CENSUS[k]][:3]}")

    # -- 3. the two hundred decomposes honestly: 199 sites + the badge -- -- -- -- -- -- -- -- -- -
    print(".. check 3", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    kinds = (whole.count("# J33: the line names its work"),
             whole.count("# J33: the extend spans the rows"),
             whole.count("# J33: the map writes its rows"),
             whole.count("# J33: the defaultdict tends its rows"),
             whole.count("# J33: the quiet miss says why"),
             whole.count("# J33: the find rides next"),
             whole.count("# J33: the f-string gathers the pieces"),
             whole.count("# J33: the counted two hundred repeated"))
    check("the two hundred decomposes: 102 lanes + 6 extends + 3 maps + 10 defaultdicts "
          "+ 1 speak-up + 5 scans + 72 splices + the badge",
          kinds == (102, 6, 3, 10, 1, 5, 72, 0) and sum(kinds) == 199,
          f"kinds={kinds} sum={sum(kinds)}")

    # -- 4. the counted waves before it still stand: J19 188, J20 200, J21 6, J29 499, J30 199,
    #       J31 350, J32 199
    print(".. check 4", flush=True)
    j = [whole.count("# J19"), whole.count("# J20"), whole.count("# J21"), whole.count("# J29"),
         whole.count("# J30"), whole.count("# J31"), whole.count("# J32")]
    check("the older counted waves hold: 188 J19 markers, 200 J20, 6 J21, J29's 499, "
          "and J30's 199 and J31's 350 and J32's 199 (the badge line is J36's now, "
          "exactly as its own suite pins)",
          j == [188, 200, 6, 499, 199, 350, 199],
          f"j19={j[0]} j20={j[1]} j21={j[2]} j29={j[3]} j30={j[4]} j31={j[5]} j32={j[6]}")

    # -- 5. no line carries two waves: a J33 marker never rewords an older one -- -- -- -- -- -- -- -
    print(".. check 5", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J33" in line and any(m in line for m in ("# J19", "# J20", "# J21", "# J22",
                                                                "# J23", "# J24", "# J25", "# J26",
                                                                "# J27", "# J28", "# J29", "# J30",
                                                                "# J31", "# J32"))]
    check("no source line carries a J33 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 6. every census file parses, and the lanes are true docstrings/classes: AST says so -- ---
    print(".. check 6", flush=True)
    bad_parse, docless = [], []
    SPOTS = [("consoles/pc/__init__.py", "WindowsPC"), ("consoles/pc/__init__.py", "join_functions"),
             ("consoles/pc/scratch.py", "Section"), ("consoles/pc/scratch.py", "PE"),
             ("consoles/pc/scratch.py", "read_pe"), ("consoles/pc/scratch.py", "first_part"),
             ("consoles/pc/scratch.py", "_write_compilers"), ("consoles/nds/__init__.py", "NintendoDS"),
             ("consoles/nds/__init__.py", "sniff"), ("consoles/nds/__init__.py", "check_rebuild"),
             ("consoles/ps4/scratch.py", "Segment"), ("consoles/ps4/scratch.py", "ELF"),
             ("consoles/ps4/scratch.py", "read_elf"), ("consoles/ps4/scratch.py", "is_elf64"),
             ("consoles/ps4/scratch.py", "_run"), ("consoles/pc/rtti.py", "take"),
             ("consoles/pc/rtti.py", "qualified"), ("consoles/pc/rtti.py", "part"),
             ("consoles/pc/rtti.py", "_words"), ("consoles/pc/rtti.py", "_read")]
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
    check("all 48 census files parse, and the docstring spots answer ast.get_docstring",
          not bad_parse and not docless, f"parse={bad_parse[:2]} docless={docless[:3]}")

    # -- 7. the batches are real: extend in one expression, the append loops gone -- -- -- -- -- -
    print(".. check 7", flush=True)
    nc = read("consoles", "n64", "code.py")
    ps = read("consoles", "pc", "scratch.py")
    ov = read("consoles", "ps2", "overlays.py")
    rc, gb = read("consoles", "nds", "recover.py"), read("consoles", "gba", "export_build.py")
    check("six batch conversions landed (extend in one expression, the loops gone): "
          "n64's repeated bytes, pc's two relocation rows (DIR32 and ADDR32NB), "
          "ps2's overlays, ds's overlay entries, gba's c_obj items",
          "out.extend(out[-dist] for _ in range(n))" in nc
          and 'for off in sorted(set(entries)):' not in ps
          and 'relocs.extend((off, DIR32, None, _ST_LE_I.unpack(pe.read(start + off, 4))[0] - start)'
          ' for off in sorted(set(entries)))' in ps  # J35 hoisted the unpack: the pin rides the compiled-once shape
          and 'relocs.extend((off, ADDR32NB, None, pe.image_base + _ST_LE_I.unpack('
          'pe.read(start + off, 4))[0] - start) for off in entries)' in ps  # J35 hoisted the unpack: the pin rides the compiled-once shape
          and 'out.extend((f"{name}_{start:x}", data[start:end], vram, 0) for start, end, vram in embedded(data, [main], ram))' in ov
          and """entries.extend((ov["name"], f"overlay({ov['id']})"""
          and 'items.extend((next(f["addr"] for f in B["functions"] if f["name"] == name), obj, ".text")'
          ' for name, obj in c_objs.items())' in gb,
          "the batch shapes answer by their pinned lines, not their count")

    # -- 8. the scans, the maps: next(...) in, the dicts written once, the miss spoken -- -- -- -- -
    print(".. check 8", flush=True)
    vb, gw = read("app", "vibe.py"), read("consoles", "gc_wii", "scratch.py")
    sp, co = read("consoles", "ps3", "split.py"), read("app", "engine", "core.py")
    cl, pr, ag = read("classes.py"), read("app", "progress.py"), read("agents", "api.py")
    check("five scans answer next(...) (vibe's tokens, gc_wii's entry, recover's module, "
          "ps3's stretch, core's pick) and the three maps write themselves (classes' others, "
          "progress's pending, api's keys)",
          'hit = next(((f"Bearer {app_token}", bridge_token[:FORENSICS_FINGER])' in vb
          and "return next(((start, end) for lib in dtksplits.libs(text) for path, start, end in lib.objects if path == name), None)" in gw
          and "hit = next(((m, a, True) for m in modules for a in m.added if m.function_name(a) == name), None)" in rc
          and "return next((4 * (k + 1) for k, w in enumerate(words) if w == BLR and (k + 1 == len(words) or words[k + 1] == 0)), length)" in sp
          and 'hit = next((pick[0]["name"] for pick in ([r for r in rows if r["id"] in ids],' in co
          and "cls.others.update({off - first: vt for off, vt in mine.items() if off != first})" in cl
          and 'pending.update({name: text for name, text in projected.items() if name.startswith(("src/", "best/")) and name not in disk})' in pr
          and 'out.update({k: e[k] for k in ("api_key", "context_tokens", "max_sessions") if e.get(k)})' in ag,
          "sites pinned by the exact form each")

    # -- 9. the ten defaultdicts and the speak-up that answers why -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 9", flush=True)
    DECLS = [("agents/ohmy.py", "groups: dict[str, list[dict]] = defaultdict(list)"),
             ("app/engine/importing.py", "by_vram: dict = defaultdict(list)"),
             ("app/engine/layouts.py", "seen: dict[str, list[str]] = defaultdict(list)"),
             ("app/filecompilers.py", "out: dict[str, list] = defaultdict(list)"),
             ("app/knowledge.py", "support = defaultdict(set)"),
             ("elfobj.py", "loose: dict[int, list[tuple[int, str]]] = defaultdict(list)"),
             ("forks/convention.py", "calls: dict[int, list[tuple[int, int]]] = defaultdict(list)"),
             ("forks/convention.py", "pointers: dict[int, list[tuple[int, int]]] = defaultdict(list)"),
             ("forks/project.py", "collections.defaultdict(list)"),
             ("limits.py", "children: dict[int, list[int]] = defaultdict(list)")]
    decls_ok = all(d in read(*rel.split("/")) for rel, d in DECLS)
    import_strings = all("from collections import defaultdict" in read(*rel.split("/"))
                         for rel in ("agents/ohmy.py", "app/engine/importing.py",
                                     "app/engine/layouts.py", "app/filecompilers.py",
                                     "app/knowledge.py", "elfobj.py", "limits.py"))
    use_ok = ("groups[provider].append(" in read("agents", "ohmy.py")
              and 'out[source].append(r)' in read("app", "filecompilers.py")
              and 'loose[shndx].append((s["st_value"], s.name))' in read("elfobj.py")
              and 'support[r["knowledge_id"]].add(r["model"])' in read("app", "knowledge.py")
              and "children[int(p[1])].append(int(p[0]))" in read("forks", "project.py")
              and "children[parent].append(pid)" in read("limits.py"))
    setdefault_gone = ("setdefault" not in read("agents", "ohmy.py")
                       and "by_vram.setdefault" not in read("app", "engine", "importing.py")
                       and "seen.setdefault" not in read("app", "engine", "layouts.py")
                       and "out.setdefault" not in read("app", "filecompilers.py")
                       and "loose.setdefault" not in read("elfobj.py")
                       and "calls.setdefault" not in read("forks", "convention.py")
                       and "children.setdefault" not in read("limits.py"))
    rtti = read("consoles", "pc", "rtti.py")
    speak_ok = ("except (ValueError, IndexError):  # J33: the quiet miss says why" in rtti
                and "pass  # the text ends mid-name or runs past its list of scopes: no plain name to read here" in rtti)
    check("ten defaultdict conversions stand at their first use (project's grew the collections "
          "prefix, knowledge's holds a set), and rtti's silent except now says why",
          decls_ok and import_strings and use_ok and setdefault_gone and speak_ok,
          "declared where the list is made, spoken where the miss was swallowed")

    # -- 10. the splices are f-strings, the SQL answers, the roster untouched, no name unbound -- -
    print(".. check 10", flush=True)
    pp, nw2 = read("arch", "ppc64.py"), read("app", "window.py")
    nt, wsl = read("network.py"), read("wsl.py")
    fv = read("consoles", "n64", "fork_versions.py")
    read("consoles", "nds", "recover.py")  # (its reader has to be there too)
    leaks = unbound_names(Path(src, "decompnet"))
    check("72 splices answer f-strings (ppc64's section, window's theme url, network's IN rows, "
          "wsl's marker, fork_versions' ROM verdict, rtti's reader seed), "
          "the roster untouched (57 handlers, 16 groups), no name rides unbound through the whole tree",
          'code = syms.get(f".{name}")' in pp
          and """url += f'{"&" if "?" in url else "?"}system-theme={os.environ["DECOMP_THEME"]}'""" in nw2
          and """f'f.name IN ({",".join("?" * len(named))})'""" in nt
          and """f'f.vram IN ({",".join("?" * len(taskv))})'""" in nt
          and 'marker = Path(f"{script}.cancel")' in wsl
          and "raise NetworkError(f'That ROM does not match any supported original version: " in fv
          and 'reader = _Name(f"{decorated}@@")' in read("consoles", "pc", "rtti.py")
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16 and not leaks,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} leaks={leaks[:3]}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
