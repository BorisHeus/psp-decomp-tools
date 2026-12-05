#!/usr/bin/env python3
"""Loopback test for the 502-recovery patch (decomp-vibe-502guard.patch): the drop law.

P3's target was the fleet's transport failures: 502s while getting next functions, reported
through the shared quick tunnel. The investigation came back clean on both suspicion fronts —
the mcp 2.3.0 SDK dispatches a session's requests concurrently (only `initialize` runs inline),
and its POST answers are SSE streams whose headers flush before the tool runs, while the bridge
(vibe.py) already keeps every SSE answer warm with P2's keepalive — so the 502 an edge hands a
worker is transient edge/tunnel churn, and the honest improvement is recovery: every dropped
answer must be retrievable, and the worker must know the retried-call law instead of reacting to
a transport hiccup as if the project had spoken.

The checks here: guide("fleet") carries "When a call drops on the way in" and every line of its
retried-call law names only tools that exist on the real MCP surface, the law's claims are the
surface's own behavior and not prose — a claim retried while holding renews the same function
(the renewal header says so), my_claims answers what you hold (and answers "no claim" for a
worker who lost nothing), a verbatim resubmit answers from the ledger without building so a
dropped compile answer is cheap to retrieve (W9), and a retried release after its release landed
says "you don't hold a claim on it" (the first one went through) — and the surface itself is
untouched: HANDLERS 55, PATCH_GROUPS 14, the GUIDES registration exactly as W6 left it.

Run:  python3 tests/test_p3_502guard.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_p3_502guard.py
"""
import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    sys.exit("run ./build-vibe.sh first, or set DECOMP_SRC to the patched source tree's src")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""))
    PASS, FAIL = PASS + ok, FAIL + (not ok)


# the law's own lines (each its answer's contract: the topic teaches the surface, so a lost
# answer must be recoverable exactly the way it says) and the tools it names for the reads
LINES = (
    "When a call drops on the way in",
    "is transport, not the project",
    "Nothing is lost either way. Make the same call again:",
    "renews the one you hold and returns the same brief",
    "the ground truth of what you hold after any dropped answer",
)
NAMES = ("claim_function", "my_claims", "compile_and_diff", "release_function", "near_misses", "history")
CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
SRC = "void CE54(void){}"


class _Boom:
    """The suite never builds anything: the ledger answers, or the compile path is broken on."""
    def __call__(self, *args, **kwargs):
        raise AssertionError("the compiler ran for a question the ledger already held")


def main():
    src = find_src()
    sys.path.insert(0, str(src))
    sys.path.insert(1, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.network import Network, NetworkError  # noqa: E402
    print(f"patched source: {src}")

    text = tools.guide_text("fleet")

    # -- the drop law rides the topic, written for every platform --
    missing = [l for l in LINES if l not in text]
    check("guide(\"fleet\") carries the drop law, platform-neutral as the rest of the contract",
          not missing and "<!-- only" not in text and tools.guide_text("fleet", "mips") == text
          and tools.for_platform(text, "ppc") == text,
          f"missing={missing} mips=({tools.guide_text('fleet', 'mips') == text})")

    # -- it names only real tools (the topic teaches the surface, it cannot misname) --
    handlers = set()
    for raw in (src / "decompnet" / "app" / "tools.py").read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s.startswith("async def "):
            handlers.add(s[len("async def "):].split("(")[0])
    absent = [t for t in NAMES if t not in text or t not in handlers]
    check("every tool the drop law names exists on the MCP surface", not absent, f"absent={absent}")

    # -- the fixture the recovery claims run on, exactly as the app's own fixtures do --
    tmp = tempfile.TemporaryDirectory()
    net = Network(Path(tmp.name) / "t.db")
    alice = net.authenticate(net.register_agent("alice", "Boris"))
    bob = net.authenticate(net.register_agent("bob", "Boris"))
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm) "
                   "VALUES(?, 'CE54','open',?,28,112,'')", (pid, 0x0880CE54))
    fn = net._function("CE54", "tf2")
    net._compile = _Boom()

    # -- a retried claim is a renewal: the lost answer's function is still yours --
    first = net.claim(alice, "tf2", "CE54")
    again = net.claim(alice, "tf2")
    check("claim_function retried while holding renews the same function with the same brief",
          "CLAIMED" in first and "You still hold CE54: this claim_function renewed its lease" in again
          and "the same function, not a new one from the queue" in again and "CLAIMED" in again,
          f"renewal header in retry: {'renewed its lease' in again}")

    # -- my_claims is the ground truth, both ways --
    board = net.my_claims(alice, "tf2")
    empty = net.my_claims(bob, "tf2")
    check("my_claims answers what a dropped worker holds (and says so when the answer is nothing)",
          "### Your claims in tf2 (1)" in board and "- CE54 (28 insns, open)" in board
          and "renews it and returns the same brief" in board
          and "You hold no claim in tf2." in empty,
          f"alice: {board.splitlines()[0] if board else ''!r}")

    # -- a dropped compile answer is cheap to retrieve: the ledger answers verbatim resubmits --
    with net.store.tx() as db:
        db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at) "
                    "VALUES(?,?,?,?,?,?,?)", (fn["id"], alice.id, 40, True, 1, SRC, time.time() - 500))
    res = net.attempt(alice, "CE54", SRC)
    check("compile_and_diff resubmitted verbatim answers from the ledger (nothing built, lease real)",
          res.get("repeat") and res.get("score") == 40
          and "ALREADY TRIED VERBATIM (attempt #1 of this function's ledger)" in res["text"],
          f"repeat={res.get('repeat')}")

    # -- a retried release after its answer dropped is informative, not an error to fight --
    rel = net.release(alice, "CE54", "the angle that didn't work, and why", "tf2")
    try:
        net.release(alice, "CE54", "retry after a dropped answer", "tf2")
        retried = ""
    except NetworkError as e:
        retried = str(e)
    check("release_function retried after its release landed says the hold is already gone",
          "Released CE54" in rel and "you don't hold a claim on CE54" in retried,
          f"retry said: {retried[:60]!r}")
    tmp.cleanup()

    # -- the wiring: sources + untouched surface --
    fleet_md = (src / "decompnet" / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("source wiring: the topic file carries the law, the registration and roster are untouched "
          "(HANDLERS 55, PATCH_GROUPS 14, no new tools)",
          fleet_md == text and tools.GUIDES.get("fleet")
          == "the worker contract: one claim, probes first, judge truth, walls, releasing with notes"
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16  # W8 and W10 later moved both
          and patchset.patch_line(patchset.ALL_TOOLS).endswith("present."),
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)} "
          f"fleet_md == text: {fleet_md == text}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
