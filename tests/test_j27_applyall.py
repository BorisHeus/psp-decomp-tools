#!/usr/bin/env python3
"""J27 (the apply-all button, decomp-vibe-applyall.patch) tests, cut from Boris's own ask: the
board held confirmed range checks whose ranges never went live — J26's truth put each one on
the decisions digest as its own row, but draining them still meant one click per check (the
project page's «Apply proven changes by themselves.» checkbox only applies confirmations that
arrive after it is ticked; it never reaches the backlog). «i need a button reaply all of these
checks to be set» — this is that button: one click in the Agents page's Decisions panel header
applies every confirmed check whose range never went live, exactly as its own confirming moment
would have («(applied)» on the check — or «(applied by the apply-all)» when the moment never
said it — the linked suggestion resolved, the judge's change marks through set_compiler_ranges).
Already-live confirmations are skipped with a count, a range that cannot apply says so and lets
the rest go (the same honesty _finish's auto lane keeps), one wall-harvest daemon rides the whole
batch, and an empty backlog says the one sentence that leaves nothing pretending.

Run: python3 tests/test_j27_applyall.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j27_applyall.py"""
import importlib.abc
import importlib.machinery
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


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
    print("J27 (the apply-all button)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.app.progress", "decompnet.app.saves", "decompnet.app.engine",
                    "decompnet.app.tools", "decompnet.app.patchset", "decompnet.app.support",
                    "decompnet.network", "decompnet.scoring"):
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

    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    # -- 1. the wiring: the button's backstage, its route, its panel seat, its click -- -- -- -- -
    print(".. check 1", flush=True)
    rc_src = (Path(src, "decompnet", "app", "rangecheck.py")).read_text(encoding="utf-8")
    routes_src = (Path(src, "decompnet", "app", "routes", "projects.py")).read_text(encoding="utf-8")
    html_src = (Path(src, "decompnet", "app", "static", "index.html")).read_text(encoding="utf-8")
    js_src = (Path(src, "decompnet", "app", "static", "js", "agents.js")).read_text(encoding="utf-8")
    check("the button is wired whole: apply_confirmed backstage (the honest skip list, the failure "
          "trim, the two-applied notes, one harvest daemon, the batch's compiler event, the empty "
          "sentence), the POST route beside its digest, the button in the panel header, the count "
          "in its label, and the click that toasts the answer and re-ranks the panel",
          "def apply_confirmed(self, proj) -> str:" in rc_src
          and '"(applied)" in said else " (applied by the apply-all)"' in rc_src
          and "except (NetworkError, ToolchainError) as e:" in rc_src
          and 'self._cash_walls(proj, "harvest-applyall")' in rc_src  # J45: the apply-all cashes through the same helper
          and '"apply-all: {len(done)} confirmed range(s) applied"' in rc_src
          and "already live (nothing to apply)" in rc_src
          and "could not apply: " in rc_src
          and 'nothing to apply: no confirmed check is waiting on one' in rc_src
          and "the wall harvest is cashing the parked bests behind them now" in rc_src
          and "def p_decisions(" in routes_src
          and 'data.get("action") == "apply_all"' in routes_src
          and "net.rangechecks.apply_confirmed(net._project(slug))" in routes_src
          and '"/api/decisions": (p_decisions, ["GET", "POST"])' in routes_src
          and 'id="applyAllChecks"' in html_src
          and "$(\"applyAllChecks\").hidden = !apply.length;" in js_src
          and "Apply all ${apply.length} confirmed" in js_src
          and "$(\"applyAllChecks\").onclick" in js_src
          and 'action: "apply_all"' in js_src,
          "one of the wiring tokens is missing")

    # -- 2. the badge and the roster: PATCH_LEVEL 101GENERIC, the marker carries, nothing else moved -- --
    print(".. check 2", flush=True)
    lvl_src = Path(src, "decompnet", "app", "patchset.py").read_text(encoding="utf-8")
    check("the badge and the roster: PATCH_LEVEL 101 (J42 carries it), patchset.py's former "
          "badge marker moved out, 57 handlers, 16 groups, no new tools",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} j27={lvl_src.count('# J27')} handlers={len(tools.HANDLERS)}")

    # -- 3. the real flow: the backlog confirms, the button drains it exactly like its moment -- --
    print(".. check 3", flush=True)
    CFG = json.dumps({"kind": "rom", "platform": "psp",
                      "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": []},
                      "compiler_ranges": [{"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O0"],
                                           "start": 0x1000, "end": 0x2000}],
                      "range_checks": [
                          {"id": 101, "status": "confirmed", "toolchain": "psp-gcc-1.3.1",
                           "flags": ["-O2", "-G0"], "range": [0x2000, 0x2800],
                           "said": "confirmed by 2 functions", "t": 100, "suggestion": 51},
                          {"id": 102, "status": "confirmed", "toolchain": "mwccpsp-3.0.1-b219",
                           "flags": ["-O0"], "range": [0x1000, 0x2000],
                           "said": "confirmed by 2 functions (applied)", "t": 90},
                          {"id": 103, "status": "checking", "toolchain": "x", "flags": [],
                           "spans": [[5, 9]], "t": 80},
                          {"id": 104, "status": "quirk", "toolchain": "x", "flags": [], "t": 70},
                          {"id": 105, "status": "confirmed", "toolchain": "nope", "flags": ["-O2"],
                           "range": [0x3000, 0x3800], "said": "confirmed", "t": 60}],
                      "suggestions": [{"id": 51, "status": "open", "toolchain": "psp-gcc-1.3.1",
                                       "flags": ["-O2", "-G0"], "ranges": [[0x2000, 0x2800]],
                                       "text": "GCC built this span", "agents": [], "check": ""}]})
    tmp = tempfile.TemporaryDirectory()
    net = RomNetwork(Path(tmp.name) / "t.db", Path(tmp.name))
    with net.store.tx() as db:
        pid = db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('sl','S','mips','',?)",
                         (CFG,)).lastrowid
        db.execute("INSERT INTO context_versions(project_id,version,header,created_at,unit) "
                   "VALUES(?,1,'',0,'')", (pid,))
    before = [r["label"] for r in net.decisions_digest("sl")["rows"] if r.get("waiting") == "apply"]
    fired = []
    net.harvest_walls = lambda slug: fired.append(slug)   # the daemon's 2 s lane, caught here
    answer = net.rangechecks.apply_confirmed(net._project("sl"))
    cfg2 = net.cfg(net._project("sl"))
    c_by = {c["id"]: c for c in cfg2["range_checks"]}
    s51 = next(s for s in cfg2.get("suggestions", []) if s["id"] == 51)
    check("one click applies the backlog check exactly as its confirming moment would have: the "
          "answer names it with its range, toolchain and flags, the live row lands, the linked "
          "suggestion resolves to applied with the check's own words, the check says it was "
          "the apply-all, the already-live one is skipped with a count, the one whose toolchain "
          "does not exist fails honestly without stopping the rest, and the in-flight and dead "
          "checks are untouched",
          sorted(before) == ["range check #101", "range check #105"]
          and answer == "applied 1 confirmed range(s): #101 0x2000-0x2800 with PSP GCC 3.3.3 "
                        "(SDK 1.3.1) -O2 -G0. 1 already live (nothing to apply). 1 could not "
                        "apply: #105: unknown toolchain 'nope'. the wall harvest is cashing the "
                        "parked bests behind them now"
          and any(r == {"start": 0x2000, "end": 0x2800, "toolchain": "psp-gcc-1.3.1",
                        "flags": ["-O2", "-G0"]} for r in cfg2["compiler_ranges"])
          and RomNetwork._check_lands(cfg2, c_by[101])
          and c_by[101]["said"] == "confirmed by 2 functions (applied by the apply-all)"
          and c_by[101]["suggestion"] == 51
          and s51["status"] == "applied"
          and s51["check"] == "range check #101: confirmed by 2 functions (applied by the apply-all)"
          and c_by[102]["said"] == "confirmed by 2 functions (applied)"
          and c_by[103]["status"] == "checking" and c_by[104]["status"] == "quirk"
          and c_by[105]["status"] == "confirmed" and "unknown toolchain" not in (c_by[105].get("said") or ""),
          f"answer={answer!r} before={before}")

    # -- 4. the harvest rides the batch once, as a confirmation's own moment rides one check -- --
    print(".. check 4", flush=True)
    deadline = time.time() + 6
    while not fired and time.time() < deadline:
        time.sleep(0.2)
    check("one wall-harvest daemon rides the whole batch: it fires once, aimed at the project, "
          "and nothing else fires", fired == ["sl"], f"fired={fired}")

    # -- 5. the digest empties with the backlog: only the failed row keeps waiting -- -- -- -- --
    print(".. check 5", flush=True)
    after = [r for r in net.decisions_digest("sl")["rows"] if r.get("waiting") == "apply"]
    check("the applied check leaves the digest's waiting list and the failed one stays on it "
          "honestly: one row, the range check the button could not apply, still ranked for "
          "the user's decision",
          [r["label"] for r in after] == ["range check #105"] and len(after) == 1,
          f"after={[r['label'] for r in after]}")

    # -- 6. idempotence: clicking again changes nothing, says so, and fires nothing -- -- -- -- -
    print(".. check 6", flush=True)
    answer2 = net.rangechecks.apply_confirmed(net._project("sl"))
    deadline = time.time() + 3
    while time.time() < deadline:
        time.sleep(0.2)
    cfg3 = net.cfg(net._project("sl"))
    c3 = {c["id"]: c for c in cfg3["range_checks"]}
    check("a second click is a no-op that says its truth: the applied pair reads as two already "
          "live, the bogus one fails the same honest way, no harvest fires again, and the "
          "check's own words did not double their note",
          answer2 == "2 already live (nothing to apply). 1 could not apply: #105: unknown "
                     "toolchain 'nope'"
          and fired == ["sl"]
          and c3[101]["said"] == "confirmed by 2 functions (applied by the apply-all)",
          f"answer2={answer2!r} fired={fired}")

    # -- 7. an empty backlog says the one sentence that leaves nothing pretending -- -- -- -- - -
    print(".. check 7", flush=True)
    CFG_E = json.dumps({"kind": "rom", "platform": "psp",
                        "range_checks": [{"id": 202, "status": "checking", "toolchain": "x",
                                          "flags": [], "spans": [[5, 9]], "t": 80},
                                         {"id": 204, "status": "quirk", "toolchain": "x",
                                          "flags": [], "t": 70},
                                         {"id": 205, "status": "waiting", "toolchain": "x",
                                          "flags": [], "t": 60}]})
    net2 = RomNetwork(Path(tmp.name) / "e.db", Path(tmp.name))
    with net2.store.tx() as db:
        pid2 = db.execute("INSERT INTO projects(slug,name,arch,root,config) "
                          "VALUES('empty','E','mips','',?)", (CFG_E,)).lastrowid
        db.execute("INSERT INTO context_versions(project_id,version,header,created_at,unit) "
                   "VALUES(?,1,'',0,'')", (pid2,))
    fired2 = []
    net2.harvest_walls = lambda slug: fired2.append(slug)
    empty_answer = net2.rangechecks.apply_confirmed(net2._project("empty"))
    check("a project with no confirmed check waiting on one applies nothing, fires no daemon, "
          "and the button's answer is the one honest sentence",
          empty_answer == "nothing to apply: no confirmed check is waiting on one"
          and not fired2,
          f"answer={empty_answer!r} fired={fired2}")
    tmp.cleanup()

    # -- 8. the UI parses: the click lane and the panel re-rank survive node's own eye -- -- -- -
    print(".. check 8", flush=True)
    node = shutil.which("node")
    node_ok = True
    if node:
        r = subprocess.run([node, "--check", str(Path(src, "decompnet", "app", "static",
                                                      "js", "agents.js"))],
                            capture_output=True, text=True)
        node_ok = r.returncode == 0
    check("the click lane survives node's own eye (node --check on agents.js)", node_ok,
          "node --check failed" if node else "node absent: skipped")

    # -- 9. the canary: no name runs unbound anywhere in the patched tree -- -- -- -- -- -- -- -
    print(".. check 9", flush=True)
    bad = unbound_names(Path(src))
    check("every name referenced at module scope or as a global is bound somewhere (the "
          "unbound-name canary over the whole tree)", not bad, f"unbound: {bad[:6]}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
