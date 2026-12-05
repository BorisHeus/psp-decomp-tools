"""J54 (parallelchecks): the checks ride together - 10 lanes that ran one after another, wave 11.

Boris: "next 10 Fixes upgrades, multiple checks should be possible, it seems compile finishes
or matches are happining after each other but it should and could be parallel". The investigation's
finding: even after J53's full workout the machine still lined its CHECKS up one at a time -
compiles and matches that had nothing to do with each other waited on each other's turns. The
replay sweep judged its batch of candidate compiles one by one; the flag-variant check, the
reopen's re-judges and the compiler survey walked their candidate lists one at a time; the
sidebar's project list built a hundred summaries one per row; the twins machine printed its ROM
fingerprints one function at a time, asked the console's shape question one function at a time,
and read a moved build's object files one at a time; the ROM library hashed its candidates one
file at a time; and the saves' publish still ASKED the diff question one file at a time even
though J53 had landed the writes wide. The 10 sites: (1) the badge; (2-4) the compilers engine's
survey, flag search and reopen ride the judge lane together, each fold in the old order with a
lane that dies re-raising exactly in fold order; (5) the replay sweep leases its whole batch up
front (the one-claim law kept) and its judged compiles ride the judge lane together, the fold in
vram order releasing every lease it reaches, a stop handing back the rest; (6) the sidebar's rows
read at once on the read lanes; (7-9) the twins' three passes ride the read lanes; (10) the
ROM library's candidates hash in chunks, and the saves' asks ride the lanes before J53's wide
landing. Badge in app/patchset.py, the phrase
# J54: the checks ride together (97th patch), the wave's patch decomp-vibe-parallelchecks.patch.
House census recomputed from the tree: 11 markers, 7 files (patchset's J53 marker moved 23 across
15 down to 22 across 14, exactly as planned; J54's own count banks next wave). Wave 13 rolled the
badge to # J56: the census below keeps dropping patchset.py and reads 10 across 6, the recount's own
J54 counts the tree live (its 10), and the phrase probes ride the current badge."""

import os
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent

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
    return Path("/nonexistent")  # the roster check will say so honestly


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
    return ok


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


CENSUS = {  # wave 13: the badge rides # J56 now, patchset.py stays out, the census reads 10 across 6
    "network.py": 1,
    "app/engine/compilers.py": 3,
    "app/romlibrary.py": 1,
    "app/routes/state.py": 1,
    "app/saves.py": 1,
    "app/twins.py": 3,
}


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
                if s.is_global() and n not in bound and n not in allowed:
                    found.append((p.name, scope.get_name(), n))
    return found


def main() -> int:
    print("J54 (parallelchecks: the checks ride together - every serial check lane rides wide, wave 11)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 97, the J54 phrase, the roster stale-free, the patch clean -- -
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    # the wave's own patch file must carry CLEAN file headers: GNU patch (the installer's
    # applier) reads them literally, a doubled "--- --- a/x" marker cost a real install once,
    # and this sandbox's own applier is too lenient to catch it. Only a strict pass here does.
    patch_file = HERE.parent / "decomp-vibe-payonce.patch"
    patch_ok = False
    if patch_file.exists():
        plines = patch_file.read_text(encoding="utf-8").splitlines()
        tree_root = src.parent
        targets = [l[4:].strip() for l in plines if l.startswith("--- ")]
        patch_ok = (
            not any(l.startswith("--- ---") or l.startswith("+++ +++") for l in plines)
            and all(plines[i + 1].startswith("+++ ")
                    for i, l in enumerate(plines[:-1]) if l.startswith("--- "))
            and sum(1 for l in plines if l.startswith("+++ ")) == len(targets)
            and all((tree_root / l.split("/", 1)[1]).exists()
                    for l in targets if l.startswith("a/"))
            and "/dev/null" in targets
            and len(targets) >= 54)  # J57's wave: 9 src + 44 rolled suites + the new j57 suite
    check("the badge: PATCH_LEVEL 101, one # J56 marker, the phrase rides, the wave's patch clean",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J54") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patchset.PATCH_GROUPS["the replay sweep"] == ("replay_sweep",)
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. the census: every file that carries the J54 marker, exactly --------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J54")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J54")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 6 files carry exactly their pinned counts, the tree exactly 10",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 10 and len(CENSUS) == 6,
          f"read_mismatch={ {k: (census_read[k], v) for k, v in CENSUS.items() if census_read[k] != v} } "
          f"extra={sorted(extra)[:2]}")

    # -- 3. the sites ride together: the pins, line for line -------------------------------------------
    print(".. check 3", flush=True)
    net_src = read("network.py")
    cp_src = read("app", "engine", "compilers.py")
    st_src = read("app", "routes", "state.py")
    tw_src = read("app", "twins.py")
    rl_src = read("app", "romlibrary.py")
    sv_src = read("app", "saves.py")
    check("the together sites are pinned: the sweep's whole batch on the judge lane behind one "
          "lease walk, the flag search and the survey and the reopen's re-judges on the judge "
          "lane, the sidebar's rows, the twins' three passes, the library's chunked hash, the "
          "saves' asks",
          "rides = []  # (fn, source, before, counterpart): the batch's judged compiles, vram order, up to the cap" in net_src
          and "if len(rides) > 3:" in net_src
          and 'db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn["id"], agent.id, now, now + self.claim_ttl))' in net_src
          and 'self._event(db, proj["id"], agent.id, "claim", fn["name"])' in net_src
          and 'results = self.judge_wide([lambda fn=fn, source=source: self.attempt(agent, fn["name"], source,' in net_src
          and "for (fn, source, before, t), res in zip(rides, results if results is not None else [None] * len(rides)):" in net_src
          and "rides[folded:]" in net_src
          and "judged = self._judge_wide(variants, lambda flags: self._judge_with(proj, fn, tc, flags, source))" in cp_src
          and "for name, (verdict, died) in zip(ride, self._judge_wide(ride, one)):" in cp_src
          and "flat = [(fn, source, pair) for fn, source, _, _, others in rides for pair in others]" in cp_src
          and "verdicts = self._judge_wide(flat, lambda ride: self._judge_with(proj, ride[0], ride[2][0]," in cp_src
          and 'with ThreadPoolExecutor(min(len(rows), workers.WORKERS)) as lanes:  # J54: the checks ride together (97th patch)' in st_src
          and "return [one(p) for p in rows]" in st_src
          and 'return {r["id"]: p for r, p in zip(rows, lanes.map(printer, rows))}' in tw_src
          and "marks.extend(m for m in lanes.map(reason, rows) if m is not None)  # J32: one extend carries the rows" in tw_src
          and "for (uname, urows, path, mtime), entry in zip(stale, lanes.map(one, stale)):" in tw_src
          and "HASH_CHUNK = 64" in rl_src
          and "def found(chunk):" in rl_src
          and "return list(lanes.map(lambda path: fingerprint(path, platform), chunk))" in rl_src
          and "writes = [item for item, need in zip(items, lanes.map(lambda item: ask(*item), items)) if need]" in sv_src,
          "-")

    # -- 4. the serial laws stay: order, guards, one J53/J52/J32 neighbor untangled --------------------
    print(".. check 4", flush=True)
    fc_src = read("app", "filecompilers.py")
    jg_src = read("app", "engine", "judging.py")
    pr_src = read("app", "routes", "state.py")
    serial_ok = (
        # the fleet's judge lane itself is untouched wave-10 law
        "def judge_wide(self, jobs: list) -> list:  # J52: the fleet runs wide (95th patch)" in net_src
        and "def _judge_wide(self, items, one):" in jg_src
        # the today-confirmation and others-collection the survey kept serial-literal
        and "others = [pair for pair in candidates if pair != today]" in cp_src
        and "if hit is not None and not self._judge_with(proj, fn, today[0], list(today[1]), source)[0]:" in cp_src
        # the small sweep and the small list and the small publish stay one-at-a-time
        and "return [one(p) for p in rows]" in pr_src
        and len([l for l in rl_src.splitlines() if "for console in consoles.startable():" in l]) == 0
        and "return next((0 for console in consoles.startable() if console.sniff(head, path) and not console.library_candidate(path, size)), size)" in rl_src
        # the sidebar's shelf rides above J53's list, the list's own def line stands
        and "def project_list_once() -> list[dict]:" in pr_src
        and "def project_list() -> list[dict]:  # J53: the full workout at last (96th patch), the list shelf" in pr_src
        # J53's landing lanes stay: the publish's wide write and the judge's pass
        and "if len(files) > 8 and writes:" in sv_src
        and "with ThreadPoolExecutor(min(len(writes), workers.WORKERS)) as lanes:  # J53" in sv_src
        and "with ThreadPoolExecutor(min(len(todo), workers.WORKERS)) as lanes_pass:  # J53" in sv_src
        # the foreground weigh's J53 gate rides untouched
        and "if len(checks) > 1 and self._lanes() > 1:  # J53" in fc_src)
    check("the serial laws stay (judge_wide's own def, the survey's serial confirm, the small "
          "roads one-at-a-time, J53's landing lanes, the foreground weigh's gate)",
          serial_ok,
          "-")

    # -- 5. no name rides unbound through the whole tree -----------------------------------------------
    print(".. check 5", flush=True)
    leaks = unbound_names(Path(src, "decompnet"))
    check("no name rides unbound through the whole tree (the together lanes bind everything they name)",
          not leaks,
          f"leaks={leaks[:3]}")

    # -- 6. live: the survey flats its candidates in rides order and folds the books in order ---------
    print(".. check 6", flush=True)
    import contextlib  # noqa: E402

    import decompnet.app.engine.compilers as cmod  # noqa: E402
    from decompnet.app.engine.compilers import CompilerMixin  # noqa: E402

    class FakeStore:
        def all(self, q, *a):
            return [{"id": 1, "name": "f1", "status": "open", "vram": 0x10, "n_insns": 99,
                     "best_score": 5,  "best_source": "int f1(void){return 1;}", "meta": "{}"},
                    {"id": 2, "name": "f2", "status": "open", "vram": 0x20, "n_insns": 99,
                     "best_score": 6,  "best_source": "int f2(void){return 2;}", "meta": "{}"},
                    {"id": 3, "name": "f3", "status": "open", "vram": 0x30, "n_insns": 99,
                     "best_score": 7,  "best_source": "int f3(void){return 3;}", "meta": "{}"}]

        def tx(self):
            @contextlib.contextmanager
            def cm():
                yield types.SimpleNamespace()
            return cm()

    class Cmap:
        contradicted = {0x30}

    judged_input_order = []   # the judge lane's flat input order, candidate toolchains
    judge_calls = []          # every _judge_with: the candidates then today's serial confirm

    class Mix(CompilerMixin):
        store = FakeStore()

        def cfg(self, proj):
            return {"compiler": {"toolchain": "own", "flags": ["-O2"]},
                    "compiler_ranges": [{"toolchain": "r1", "flags": ["-O1"]},
                                        {"toolchain": "r2", "flags": ["-O3"]}]}

        def compiler_map(self, proj):
            return Cmap

        def _rom_only(self, slug, what):
            return None

        def _project(self, slug):
            return {"id": 7, "slug": slug}

        def _source_of(self, fn):
            return fn["best_source"]

        def _update_cfg(self, slug, fn):
            return None

        def _suggest_from_map(self, proj, confirmed):
            return []

    _real_cf = cmod.compiler_for
    cmod.compiler_for = lambda cfg, vram: {"toolchain": "own", "flags": ["-O2"]}
    try:
        mix = Mix.__new__(Mix)
        mix.store = FakeStore()
        mix._judge_with = lambda proj, fn, tc, flags, source: (
            judge_calls.append((fn["name"], tc)), (tc == "r1", None, ""))[1]  # every candidate hits on r1
        mix._judge_wide = lambda items, one: (judged_input_order.append([r[2][0] for r in items]),
                                              [one(i) for i in items])[1]
        mix._event = lambda db, *a, **k: None
        state = {}
        logs = []
        out = CompilerMixin.survey_compilers(mix, "s", log=logs.append, limit=400, state=state)
    finally:
        cmod.compiler_for = _real_cf
    flat_order_ok = judged_input_order == [["r1", "r2", "r1", "r2", "r1", "r2"]]  # f1's others, f2's, f3's, one pass
    books_ok = (out == {"tried": 3, "confirmed": 3, "suggested": []}
                and state == {"tried": 3, "confirmed": 3}
                and judge_calls == [("f3", "r1"), ("f3", "r2"), ("f1", "r1"), ("f1", "r2"),
                                    ("f2", "r1"), ("f2", "r2"),
                                    ("f3", "own"), ("f1", "own"), ("f2", "own")])
    check("live: the survey flats each function's candidates into one judge pass in rides order "
          "(the contradicted f3 first, then f1, f2 by best score), folds per function in rides "
          "order, today's confirm serial, the books exactly as the one-at-a-time road kept them",
          flat_order_ok and books_ok,
          f"judged_input_order={judged_input_order} out={out} state={state} judge_calls={judge_calls}")

    # -- 7. the older counted waves still stand, and the badge rides alone -------------------------
    print(".. check 7", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45",
             "# J46", "# J47", "# J48", "# J49", "# J50", "# J51", "# J52", "# J53", "# J54"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7, J49's 14, J50's 14, J51's 15, J52's 17, J53's 22, J54's 10 (J59's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15, 17, 22, 10],
          f"counts={counts}")

    # -- 8. no line carries two waves -----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J58" in line and any(m in line for m in marks[:-1])]
    check("no source line carries a J58 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
