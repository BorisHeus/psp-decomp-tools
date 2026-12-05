"""J51 (speakup): the quiet majors speak up - 15 major silent laps log their say, wave 8 of 10.

Patch 94 banks the eighth wave, Boris's mandate: «fix that and finish the 15 upgrade; also
fundamentally add that more things get logged in the log». The fix rides the install itself
(build-vibe.sh's settings call now finds its tool in BOTH layouts - the repo keeps it under
tools/, the flat install zip keeps it beside the script, and a failed write says so instead
of claiming the contract stood); the fifteen majors are the app's own quiet work, one line each:

  network.py (3) the claim sweep names the leases it expired, a gone agent's release names
  its freed counts, the no-C note verdicts name how much they set aside; app/engine/rooms.py
  (2) the layout mirror and the code rewrite behind it name their functions and headers;
  app/engine/importing.py (2) a reimport's gone functions and its reset targets file-log
  their counts beside the console they answer; app/forkengine.py (2) the sync's gone split
  (kept vs purged) and a unit's score ride (reopened, rescored, improved) say their outcomes;
  app/engine/compilers.py (1) the whole comparison lap says itself after the console line;
  app/compiler_nonmatch_test.py (1) the batch apply says how many kept their word;
  app/compiler_cleanup.py (2) the cleanup's outcome and the guarded commit say themselves
  beyond the window that watched them; app/saves.py (1) a restore's join plans name their
  count; app/progress.py (1) the restore's apply lap says what it decided. Badge in
  app/patchset.py. House census recomputed from the tree: 16 markers, 10 files."""

import os
import sys
import types
from pathlib import Path

HERE = Path(__file__).parent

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
    return Path("/nonexistent")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
    return ok


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


CENSUS = {
    "app/progress.py": 1,
    "app/saves.py": 1,
    "app/compiler_cleanup.py": 2,
    "app/compiler_nonmatch_test.py": 1,
    "app/engine/compilers.py": 1,
    "app/forkengine.py": 2,
    "app/engine/importing.py": 2,
    "app/engine/rooms.py": 2,
    "network.py": 3,
}


def main() -> int:
    print("J51 (speakup: the quiet majors speak up - 15 silent laps log their say, wave 8 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402

    # -- 1. the badge: PATCH_LEVEL 94, the J51 phrase, the roster stale-free ----------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    # the wave's own patch file must carry CLEAN file headers: GNU patch (the installer's
    # applier) reads them literally, a doubled "--- --- a/x" marker cost a real install once,
    # and this sandbox's own applier is too lenient to catch it. Only a strict pass here does.
    patch_file = HERE.parent / "decomp-vibe-speakup.patch"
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
            and len(targets) >= 49)
    check("the badge: PATCH_LEVEL 101, one # J54 marker, the phrase rides, the wave's patch clean",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J51") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and patch_ok,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} patch_ok={patch_ok}")

    # -- 2. the census: every file that carries the J51 marker, exactly ----------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J51")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J51")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 9 files carry exactly their pinned counts, the tree exactly 15",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 15 and len(CENSUS) == 9,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named quiet major now speaks, pinned in the patched source ----------------------------
    print(".. check 3", flush=True)
    nw = read("network.py")
    rm = read("app", "engine", "rooms.py")
    im = read("app", "engine", "importing.py")
    fe = read("app", "forkengine.py")
    cp = read("app", "engine", "compilers.py")
    cn = read("app", "compiler_nonmatch_test.py")
    cc = read("app", "compiler_cleanup.py")
    sv = read("app", "saves.py")
    pr = read("app", "progress.py")
    pins = {
        "network: the sweep, the release and the note verdicts say themselves in the log":
            'log.info("claims: swept %d expired lease(s): %s", len(swept), ", ".join(swept[:12]))' in nw
            and 'log.info("claims: released %d function(s) from %d gone agent(s) (%s): %s"' in nw
            and "log.info(\"verdicts: %d function(s) set aside from agents' notes (no C makes it)\", n)" in nw
            and "if swept:\n            log.info" in nw and "if freed:" in nw and "if n:\n            log.info" in nw,
        "rooms: the mirror and the code rewrite count their work in the log":
            'log = logging.getLogger("decompdecomp")' in rm
            and 'log.info("rooms: mirrored a remote layout over %s: %d function(s), %d rename(s) followed",' in rm
            and "log.info(\"rooms: a layout's renames rewrote %d source(s) and %d header(s)\"" in rm
            and "headers = 0\n            for unit" in rm and "headers += 1" in rm,
        "importing: the reimport's gone and its resets file-log their counts":
            'flog = logging.getLogger("decompdecomp")' in im
            and 'flog.info("reimport: %s: %d function(s) gone, %d matched C kept in notes",' in im
            and 'flog.info("reimport: %s: %d function(s) reset (their target changed in the new split)",' in im,
        "forkengine: the sync's gone split and the unit's scores say their outcomes":
            '"sync: %s: %d function(s) gone from the unit map: %d kept (nosource), %d purged"' in fe
            and '"rescore: %s unit %s: %d reopened, %d rescored identical, %d improved"' in fe
            and "if reopened or rescored or improved_rows:" in fe,
        "compilers: the whole comparison lap says itself after the console's line":
            '"compilers: %s: %d function(s) compared: %d improved, %d exact, %d applied, %d skipped"' in cp
            and "import logging" in cp,
        "nonmatch: the batch apply says how many kept their word":
            "'nonmatch apply: %s: %d/%d function(s) kept on their word, %d failed'" in cn
            and "import logging" in cn,
        "cleanup: the outcome and the guarded commit say themselves in the file log":
            'flog = logging.getLogger("decompdecomp")' in cc
            and "flog.info('cleanup: %s: %d function(s) moved, %d profile(s) in use (was %d)'" in cc
            and "flog.info('cleanup: %s: compiler config committed, %d function(s) affected'" in cc
            and 'import logging' in cc,
        "saves: the layout's join plans say their count":
            'log.info("restore: %s: %d join plan(s) applied", proj["slug"], len(plans))' in sv,
        "progress: the restore's apply lap says what it decided":
            'log.info("restore: %s: lap applied: %d kept their match, %d reopened, %d claims freed",' in pr,
        "the runs stay quiet when nothing ran: every say rides behind its own truth":
            "if swept:" in nw and "if freed:" in nw and "if n:" in nw
            and "if moves_rows or headers:" in rm
            and "if gone_ids:" in im and "if stale_ids:" in im
            and "if reopened or rescored or improved_rows:" in fe,
    }
    check("every named quiet major now speaks in the patched source exactly",
          all(pins.values()) and len(pins) == 10 and not [k for k, v in pins.items() if not v],
          f"off={[k for k, v in pins.items() if not v][:3]}")

    # -- 4. the whole package has zero unbound names (clean sweep) ----------------------------------------
    print(".. check 4", flush=True)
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
    for p in sorted((src / "decompnet").rglob("*.py")):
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
                if s.is_global() and s.get_name() not in bound and s.get_name() not in allowed:
                    found.append((Path(scope.get_name()).name or p.name, s.get_name(), scope.get_name()))
    check(f"the whole package has zero unbound names ({found[0][2] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    # -- 5. the code rewrite speaks: _rename_in_code logs its counts on a real table ---------------------
    print(".. check 5", flush=True)
    import contextlib
    import logging
    import sqlite3

    from decompnet.app.engine.rooms import RoomMixin

    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE functions (id INTEGER PRIMARY KEY, project_id INTEGER, matched_source TEXT, "
                "best_source TEXT)")
    con.execute("CREATE TABLE context_versions (id INTEGER PRIMARY KEY, project_id INTEGER, version INTEGER, "
                "header TEXT, agent_id INTEGER, message TEXT, created_at REAL, unit TEXT)")
    con.executemany("INSERT INTO functions(id,project_id,matched_source,best_source) VALUES(?,?,?,?)",
                    [(1, 5, "int old_name(void) { return 1; }", "int other(void) { return old_name; }"),
                     (2, 5, "int not_old_name(void) { return 2; }", None)])

    class RenStore:
        @contextlib.contextmanager
        def tx(self):
            yield con

    records = []

    class Cap(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    ren = RoomMixin.__new__(RoomMixin)
    ren.store = RenStore()
    ren._next_version = lambda db, pid: 1
    ren._unit_contexts = lambda pid: set()
    lg = logging.getLogger("decompdecomp")
    cap = Cap()
    old_level = lg.level
    lg.setLevel(logging.INFO)
    lg.addHandler(cap)
    try:
        RoomMixin._rename_in_code(ren, 5, {"old_name": "new_name"})
    finally:
        lg.removeHandler(cap)
        lg.setLevel(old_level)
    r1 = con.execute("SELECT * FROM functions WHERE id=1").fetchone()
    r2 = con.execute("SELECT * FROM functions WHERE id=2").fetchone()
    versions = con.execute("SELECT COUNT(*) FROM context_versions").fetchone()[0]
    spoken = [m for m in records if "rewrote" in m]
    ok_say = (r1["matched_source"] == "int new_name(void) { return 1; }"
              and r1["best_source"] == "int other(void) { return new_name; }"
              and r2["matched_source"] == "int not_old_name(void) { return 2; }"
              and versions == 0
              and spoken == ["rooms: a layout's renames rewrote 1 source(s) and 0 header(s)"])
    check("the code rewrite swaps only where the whole word matches AND says its counts in "
          "the log (one line, the near-miss row untouched, no header version)",
          ok_say, f"spoken={spoken} r1={dict(r1)} versions={versions}")

    # -- 6. the install's settings call finds its tool in BOTH layouts ------------------------------------
    print(".. check 6", flush=True)
    import shutil
    import subprocess
    import tempfile
    bv_path = next((d / "build-vibe.sh" for d in (HERE.parent, HERE) if (d / "build-vibe.sh").exists()), None)
    if bv_path is None:
        check("the settings call resolves its tool in the repo layout and in the flat install", False,
              "build-vibe.sh not found beside the suite (run from the repo, not a bare tree)")
    else:
        bv = bv_path.read_text(encoding="utf-8")
        resolve = [l for l in bv.splitlines()
                   if l.startswith("SFS=") or l.strip().startswith('[ - f "$SFS" ]'.replace(" - f ", " -f "))]
        flat = tempfile.mkdtemp()
        tools = tempfile.mkdtemp()
        os.makedirs(os.path.join(tools, "tools"))
        open(os.path.join(flat, "set_fleet_settings.py"), "w").write("# flat install layout\n")
        open(os.path.join(tools, "tools", "set_fleet_settings.py"), "w").write("# repo layout\n")
        script = "\n".join(resolve[:2]) + '\nprintf %s "$SFS"'
        outs = []
        for d in (flat, tools):
            r = subprocess.run(["bash", "-c", f"cd {d!r} && {script}"], capture_output=True, text=True)
            outs.append((r.returncode, r.stdout))
        shutil.rmtree(flat, ignore_errors=True)
        shutil.rmtree(tools, ignore_errors=True)
        ok_locator = (len(resolve) >= 2 and outs[0][1] == "set_fleet_settings.py"
                      and outs[1][1] == "tools/set_fleet_settings.py"
                      and 'python3 "$SFS" --heavy 32 --gui 50 --thread 40 --report' in bv
                      and 'python3 "$SFS" --heavy 32 --gui 50 --thread 40' in bv
                      and "python3 tools/set_fleet_settings.py" not in bv
                      and "the settings contract did not write" in bv)
        check("the settings call resolves its tool in BOTH layouts (flat beside the script, "
              "repo under tools/), and a failed write now says so",
              ok_locator, f"resolve={resolve[:2]} outs={outs}")

    # -- 7. recount: the older counted waves hold ----------------------------------------------------------
    print(".. check 7", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44", "# J45",
             "# J46", "# J47", "# J48", "# J49", "# J50", "# J51"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24, J45's 28, J46's 13, J47's 12, "
          "J48's 7, J49's 14, J50's 14, J51's 15 (J58's own count banks next wave)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24, 28, 13, 12, 7, 14, 14, 15],
          f"counts={counts}")

    # -- 8. no line carries two waves ----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J54" in line and any(m in line for m in marks)]
    check("no source line carries a J54 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
