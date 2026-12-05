#!/usr/bin/env python3
"""J6 (the judge header, decomp-vibe-judgehead.patch) tests, cut from the fleet's volatile-judge
week: a banked best resubmitted verbatim scored 1838 against its recorded 1558 (d1,
func_0CFFF41C), another 4805 against 3595 (d3, func_0CDC3438) — pure judge drift, hunted as
regressions — and the session-closing reminders the runs banked said it outright: attribution
is volatile, ALWAYS judge_info on a fresh claim. But judge_info was the ONE surface that named
the judge that scores a function right now, and it had to be asked for fresh every time: the
claim answer (and get_function's brief) banked the scores of a best attempt without ever naming
the judge they were earned under, so a worker could spell-hunt against a judge that no longer
sits. The patch makes the W4 block carry the judge itself: judge_tail's attribution one-liner
leads "What this function already knows" (the judge that scores this function now — exactly the
line a scored attempt already appends), and the function's judge-changed marker (the fact
_mark_judge_change banks when attribution moves, which judge_info and suggest answered but no
brief ever showed) rides as the block's warning, a judge-changed fact alone opening a block
that would otherwise stay silent. Silence holds for a fresh function of a lawless project, the
line disappears cleanly when no compiler can be named, and the ledger/recipe/protocol lines and
the roster are untouched — no new tools: HANDLERS 57, PATCH_GROUPS 16. This suite drives the
REAL answer path: real Network over a real store, real claims by fresh workers (the fleet's
one-claim-per-worker law), real get_function, and the real judge_tail the block reuses.

Run: python3 tests/test_j6_judgehead.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j6_judgehead.py   # explicit source tree"""
import json
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    import os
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
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def main() -> int:
    print("J6 (the judge header rides the claim answer)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.network", "decompnet.app.tools", "decompnet.app.patchset"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    sys.path.insert(0, str(src))
    stub_third_party()

    import decompnet  # noqa: E402
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.network import Network  # noqa: E402

    CFG_FLAT = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
    CFG_RANGED = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
                                 "compiler_ranges": [{"start": 0x08FFFF00, "end": 0x09000000,
                                                     "toolchain": "mwccpsp-3.0.1-b192",
                                                     "flags": ["-O0"]}]})
    CFG_NONE = json.dumps({"compiler": None})   # a broken settings write: the judge can't be named

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
        return ok

    tmp = tempfile.TemporaryDirectory()
    net = Network(Path(tmp.name) / "t.db")
    workers = 0

    def fresh_worker():
        nonlocal workers
        workers += 1
        return net.authenticate(net.register_agent(f"w{workers}", "Boris"))

    def take(slug, fn):        # the fleet's law: one claim per worker, so a fresh one each time
        return net.claim(fresh_worker(), slug, fn, "easiest")

    with net.store.tx() as db:
        for slug, cfg in (("flat", CFG_FLAT), ("ranged", CFG_RANGED), ("none", CFG_NONE),
                          ("bare", CFG_FLAT)):
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,'mips','/tmp',?)",
                       (slug, slug, cfg))
            pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))

        def addfn(slug, name, vram, attempts, best=None):
            pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,28,112,'',?)", (pid, name, vram, attempts))
            if best is not None:
                db.execute("UPDATE functions SET best_score=?, best_source='void f(void){}' "
                           "WHERE project_id=? AND name=?", (best, pid, name))

        addfn("flat", "CE99", 0x0880CE99, 4, 210)   # the banked one: a best under the default judge
        addfn("flat", "CE77", 0x0880CE77, 2, 190)   # gets the judge-changed fact in check 4
        addfn("ranged", "RG01", 0x08FFFF42, 3, 130)  # inside the b192 -O0 range
        addfn("ranged", "RG77", 0x08807000, 3, 140)  # outside it: the default attribution
        addfn("none", "NC01", 0x0880CCC1, 2, 170)    # a project whose config names no judge
        addfn("bare", "BA01", 0x0880BA01, 0)          # fresh, lawless project: silence holds

    # -- 1. the block on a banked claim leads with the judge that scores it now --
    print(".. check 1", flush=True)
    out = take("flat", "CE99")
    check("a banked claim's block names the judge that scores it right now",
          "### What this function already knows" in out
          and "- judged with mwccpsp-3.0.1-b219 -O3 (the project's default attribution: "
              "try_compiler only compares, suggest(compiler=...) is how that judge changes; "
              "judge_info explains it in full" in out
          and "judge_info explains it in full" in out,
          out[:400])

    # -- 2. it is judge_tail's own one-liner, and the ledger still rides beneath it --
    print(".. check 2", flush=True)
    fn99 = net.store.one("SELECT * FROM functions WHERE name='CE99'")
    tail = net.judge_tail(fn99)
    check("the header is the same line a scored attempt appends (judge_tail's), above the ledger",
          tail and f"- {tail}" in out
          and "- 4 attempts recorded (its best sits below)" in out
          and out.index("judged with mwccpsp") < out.index("attempts recorded"),
          f"tail={tail!r}")

    # -- 3. an applied range names the range's judge; outside it, the default --
    print(".. check 3", flush=True)
    r_in, r_out = take("ranged", "RG01"), take("ranged", "RG77")
    check("the header follows the attribution: its applied range inside, the default outside",
          "judged with mwccpsp-3.0.1-b192 -O0 (its applied range" in r_in
          and "judged with mwccpsp-3.0.1-b219 -O3 (the project's default attribution" in r_out,
          f"in={r_in[:200]!r} out={r_out[:200]!r}")

    # -- 4. the function's judge-changed fact rides as the block's warning --
    print(".. check 4", flush=True)
    stale = ("judge changed: was mwccpsp-3.0.1-b219 -O3, now mwccpsp-3.0.1-b192 -O0 "
             "(its banked best and scores were judged with the old one)")
    fid = net.store.one("SELECT id FROM functions WHERE name='CE77'")["id"]
    with net.store.tx() as db:
        db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                   "VALUES(?,'judge-changed',?,NULL,1.0)", (fid, stale))
    out77 = take("flat", "CE77")
    check("a judge-changed function's claim carries its marker as the block's warning",
          f"❗ {stale} - treat every banked score on it as a lead" in out77
          and "- 2 attempts recorded (its best sits below)" in out77,
          out77[:400])

    # -- 5. the marker alone opens the block (nothing else banked, still not silent) --
    print(".. check 5", flush=True)
    pid_flat = net.store.one("SELECT id FROM projects WHERE slug='flat'")["id"]
    with net.store.tx() as db:
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                   "VALUES(?, 'CE55', 'open', 0x0880CE55, 28, 112, '', 0)", (pid_flat,))
        f55 = db.execute("SELECT id FROM functions WHERE name='CE55'").fetchone()["id"]
        db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                   "VALUES(?,'judge-changed',?,NULL,1.0)", (f55, stale))
    out55 = take("flat", "CE55")
    check("the marker alone opens the block: the warning rides, no ledger invented",
          "### What this function already knows" in out55 and f"❗ {stale}" in out55
          and "attempts recorded" not in out55,
          out55[:300])

    # -- 6. silence holds for a fresh function of a lawless project --
    print(".. check 6", flush=True)
    bare = take("bare", "BA01")
    check("a fresh function of a lawless project stays silent (the judge rides the bank, not the void)",
          "What this function already knows" not in bare, bare[:300])

    # -- 7. get_function's brief carries the same header: the other reader, no second call needed --
    print(".. check 7", flush=True)
    brief = net.get_function("CE77", "flat", fresh_worker())
    check("get_function's brief carries the same judge header and warning",
          "### What this function already knows" in brief
          and "judged with mwccpsp-3.0.1-b219 -O3" in brief and f"❗ {stale}" in brief,
          brief[:400])

    # -- 8. no compiler named: the line vanishes cleanly, the block keeps its cargo --
    print(".. check 8", flush=True)
    nc = take("none", "NC01")
    check("an unnameable judge keeps the block working, no invented judge line",
          "- 2 attempts recorded (its best sits below)" in nc and "judged with" not in nc,
          nc[:300])

    # -- 9. wiring and roster: the block reuses judge_tail, reads the fact, surface unchanged --
    print(".. check 9", flush=True)
    nsrc = (Path(decompnet.__file__).parent / "network.py").read_text(encoding="utf-8")
    block = nsrc[nsrc.index("def _state_block"):nsrc.index("def notes_for_brief")]
    check("wiring: _state_block reuses judge_tail and reads the judge-changed fact; roster untouched",
          nsrc.count("def _state_block") == 1 and "self.judge_tail(fn)" in block
          and "key='judge-changed'" in block
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    tmp.cleanup()
    return finish()

if __name__ == "__main__":
    sys.exit(main())
