#!/usr/bin/env python3
"""Loopback test for the worker-contract patch (decomp-vibe-contract.patch): guide("fleet").

W6's target was seeding: the protocol:* law blocks a short kickoff needs had to be seeded per
project, and the tool gotchas (release_function's required notes and its zero-compile refusal,
add_note's single text, try_compiler's free probes, share_knowledge's compiler-attribution
refusal, judge-header truth, the wall gate, one-claim-at-a-time, the my_claims end check) cost
real sessions to learn — yet every one of them is app behavior, not project state. Now
guide(topic="fleet") banks the whole worker contract as an app topic: one read, any project,
zero seeds, and kickoff prompts stay three lines.

The checks here: the topic surfaces through the real guide machinery (registered in the topic
table, listed with its description, delivered for the exact topic name), it is platform-neutral
(no only: blocks, so a MIPS worker and a PPC worker read the same text), every gotcha line it
teaches is asserted in its source, the tools it names exist on the real MCP surface (the topic
teaches, it cannot misname), and the surface itself is untouched: no new tools, HANDLERS 55 and
PATCH_GROUPS 14 exactly as W3 left them.

Run:  python3 tests/test_w6_fleet.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_w6_fleet.py
"""
import os
import sys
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


# the app tools the topic names: it teaches the surface, so a name it got wrong is a bug
TAUGHT = ("claim_function", "compile_and_diff", "judge_info", "facts", "try_compiler",
          "search_flags", "fleet_stats", "history", "share_knowledge", "suggest",
          "mark_wall", "set_fact", "walls", "near_misses", "release_function",
          "add_note", "my_claims")
SYNTAX = ("grid=", "needs=")  # argument spellings, not tool names: they must ride the text too

# the gotcha lines the topic must carry (each cost a real session before this patch)
GOTCHAS = (
    "ONE function at a time",                      # one-claim-at-a-time
    "records nothing",                            # probes are free
    "compiled-with line",                         # judge-header truth
    "refuses compiler-attribution wording",       # share_knowledge's refusal
    "compiler map's job",                         #   ...and why
    "is not reachable until its unlock lands",    # don't burn the wall
    "a release with no compile since claiming is not taken",  # release gotcha
    "Notes are required",                          # release notes
    "takes one text",                             # add_note's shape
    "it must read that you hold no claim",        # the my_claims end protocol
    "finisher queue",                              # the funnel as self-queue
)


def main():
    src = find_src()
    sys.path.insert(0, str(src))
    sys.path.insert(1, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    from decompnet.app import patchset, tools  # noqa: E402
    print(f"patched source: {src}")

    text = tools.guide_text("fleet")
    listing = tools.guide_text("zz-unknown-topic")

    # -- the topic surfaces --
    check("guide(\"fleet\") delivers the topic, title first (not the listing)",
          text.startswith("# The worker contract") and "call guide with one of these topics" not in text,
          f"head={text.splitlines()[0]!r}")
    check("the topic table registers it, and an unknown topic lists it with its description",
          tools.GUIDES.get("fleet")
          == "the worker contract: one claim, probes first, judge truth, walls, releasing with notes"
          and "- fleet: the worker contract:" in listing
          and "- similarity: finding similar functions" in listing,
          f"guides={tools.GUIDES.get('fleet')!r} listing has fleet: {'- fleet:' in listing}")

    # -- platform neutrality --
    check("no only: blocks — every platform worker reads the same contract",
          "<!-- only" not in text and tools.guide_text("fleet", "mips") == text
          and tools.for_platform(text, "ppc") == text,
          f"text == mips: {tools.guide_text('fleet', 'mips') == text}")

    # -- the gotcha lines, asserted in the source --
    missing = [g for g in GOTCHAS if g not in text]
    check("every recorded gotcha line rides the topic", not missing, f"missing={missing}")

    # -- it names only real tools: the topic teaches the actual surface --
    handlers = set()
    for raw in (src / "decompnet" / "app" / "tools.py").read_text(encoding="utf-8").splitlines():
        s = raw.strip()
        if s.startswith("async def "):
            handlers.add(s[len("async def "):].split("(")[0])
    wrongly_named = [t for t in TAUGHT if t not in handlers]
    absent = [t for t in TAUGHT + SYNTAX if t not in text]
    check("every tool the topic names exists on the MCP surface (no misnamed guidance)",
          not wrongly_named and not absent,
          f"wrongly_named={wrongly_named} absent_from_topic={absent}")

    # -- the wiring: sources + untouched surface --
    vt = (src / "decompnet" / "app" / "tools.py").read_text(encoding="utf-8")
    fleet_md = (src / "decompnet" / "app" / "guide" / "fleet.md").read_text(encoding="utf-8")
    check("source wiring: fleet.md sits with the guides, the table names it, the roster untouched "
          "(W6 added no tools; W8 and W10 later grew the surface to 57 handlers, 16 patch groups)",
          fleet_md == text and '"fleet":' in vt and len(tools.HANDLERS) == 57
          and "fleet_stats" in tools.HANDLERS and "guide" in tools.HANDLERS
          and len(patchset.PATCH_GROUPS) == 16
          and patchset.PATCH_GROUPS["the fleet meter"] == ("fleet_stats",),
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}"
          f" fleet_md == text: {fleet_md == text}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
