#!/usr/bin/env python3
"""H7 (SSE resumability, decomp-vibe-resume.patch) tests: the SDK transport's own resumability
hook — streamable_http_app(event_store=..., retry_interval=...), verified against mcp 2.3.0's
sdist (EventStore.store_event -> EventId, EventStore.replay_events_after -> StreamId | None,
Message = None being the SDK's priming marker, which banks but never replays; a replay's anchor
the store doesn't hold returns None and the SDK falls back to its own blind-reconnect path) —
used by the app for the first time. ResumeStore is bounded twice, honestly: a per-stream ring
(EVENTS_PER_STREAM) and an overall stream bound (STREAMS_KEPT, touch order), so a fleet day's
notification traffic can never grow the store; an anchor evicted by either bound is the honest
None, and the worker loses only what the bound dropped. Duck-typed: the transport reads
.message/.event_id, an import of the SDK's dataclass would cost cli an mcp import for a
two-field shape. One file (cli.py); the call site names the store and the retry; no new tools,
no roster change.

Run:  python3 tests/test_h7_resume.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h7_resume.py   # explicit source tree"""
import asyncio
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
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def stub_modules():
    """The suites' stub bank plus the mcp/anyio shape — enough to import cli with the tree's real code."""
    sys.path.insert(0, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


class Recorder:
    """The transport's send callback: an async function that records (message, event_id) in order."""

    def __init__(self):
        self.seen = []

    async def __call__(self, event):
        self.seen.append((event.message, event.event_id))


def main():
    src = find_src()
    print(f"patched source: {src}", flush=True)
    cli_py = src / "decompnet" / "app" / "cli.py"
    sys.path.insert(0, str(src))
    stub_modules()
    from decompnet.app.cli import RESUME_RETRY_MS, ResumeStore  # noqa: E402

    # -- 1. the banked shape: bounds, the retry constant, the class carrying its own defaults --
    print(".. check 1", flush=True)
    store = ResumeStore()
    check("defaults pinned: 128 per stream, 256 streams, retry one second",
          ResumeStore.EVENTS_PER_STREAM == 128 and ResumeStore.STREAMS_KEPT == 256
          and RESUME_RETRY_MS == 1000 and len(store._streams) == 0,
          f"per={ResumeStore.EVENTS_PER_STREAM} kept={ResumeStore.STREAMS_KEPT} retry={RESUME_RETRY_MS}")

    # -- 2. the store contract: fresh unique ids, banking per stream in touch order --
    print(".. check 2", flush=True)
    ids = [asyncio.run(store.store_event("s1", {"n": i})) for i in range(3)]
    check("store_event returns fresh unique hex ids per event",
          len(set(ids)) == 3 and all(isinstance(i, str) and len(i) == 32 for i in ids),
          f"ids={ids}")
    ids2 = [asyncio.run(store.store_event("s2", {"n": i})) for i in range(2)]
    check("streams are separate rings: s2's events bank under their own ids",
          len(set(ids2) - set(ids)) == 2 and list(store._streams) == ["s1", "s2"],
          f"order={list(store._streams)}")

    # -- 3. replay exactness: strictly after the anchor, in stored order, and the stream returns --
    print(".. check 3", flush=True)
    rec = Recorder()
    back = asyncio.run(store.replay_events_after(ids[0], rec))
    check("replay after the first event returns the tail in stored order, stream id attached",
          back == "s1" and rec.seen == [({"n": 1}, ids[1]), ({"n": 2}, ids[2])],
          f"back={back} seen={rec.seen}")

    # -- 4. priming markers: None banks (its id is real) but never replays --
    print(".. check 4", flush=True)
    asyncio.run(store.store_event("s1", None))  # banks at the tail of s1's ring
    rec4 = Recorder()
    asyncio.run(store.replay_events_after(ids[2], rec4))
    sp = ResumeStore()
    pid = asyncio.run(sp.store_event("p", None))
    px = asyncio.run(sp.store_event("p", {"n": "x"}))
    py = asyncio.run(sp.store_event("p", {"n": "y"}))
    rec4b = Recorder()
    back4 = asyncio.run(sp.replay_events_after(pid, rec4b))
    check("a priming marker (None) banks but never replays, behind or ahead of it",
          rec4.seen == [] and back4 == "p" and rec4b.seen == [({"n": "x"}, px), ({"n": "y"}, py)],
          f"after-id2={rec4.seen} after-prime={rec4b.seen}")

    # -- 5. per-stream isolation: s2's replay carries only s2's events, never s1's --
    print(".. check 5", flush=True)
    rec5 = Recorder()
    back5 = asyncio.run(store.replay_events_after(ids2[0], rec5))
    check("per-stream isolation: s2 replays only its own tail",
          back5 == "s2" and rec5.seen == [({"n": 1}, ids2[1])],
          f"back={back5} seen={rec5.seen}")

    # -- 6. unknown anchor: None, the SDK's own blind-reconnect path --
    print(".. check 6", flush=True)
    check("a foreign anchor returns None, never a crash and never another stream",
          asyncio.run(store.replay_events_after("feed0000beef", Recorder())) is None)

    # -- 7. the ring bound: the oldest event's anchor dies with its eviction, the tail still replays --
    print(".. check 7", flush=True)
    s = ResumeStore()
    s.EVENTS_PER_STREAM = 4
    old = [asyncio.run(s.store_event("r", {"n": i})) for i in range(6)]  # 0,1,2 evicted by the ring
    asyncio.run(s.store_event("r", {"n": 6}))
    rec7 = Recorder()
    after_old = asyncio.run(s.replay_events_after(old[0], rec7))
    after_old2 = asyncio.run(s.replay_events_after(old[2], rec7))
    rec7b = Recorder()
    back7 = asyncio.run(s.replay_events_after(old[3], rec7b))
    check("ring evicted the first three anchors (None) and the kept anchor still returns the exact tail",
          after_old is None and after_old2 is None
          and back7 == "r" and [m for m, _ in rec7b.seen] == [{"n": 4}, {"n": 5}, {"n": 6}]
          and old[0] not in s._index and old[2] not in s._index and len(s._streams["r"]) == 4,
          f"after-old={after_old} after-old2={after_old2} tail={[m for m, _ in rec7b.seen]}")

    # -- 8. the overall stream bound: whole streams age out by touch order, index and all --
    print(".. check 8", flush=True)
    s2 = ResumeStore()
    s2.STREAMS_KEPT = 3
    anchors = {}
    for stream in ("a", "b", "c", "d"):
        anchors[stream] = asyncio.run(s2.store_event(stream, {"stream": stream}))
    rec8 = Recorder()
    gone = asyncio.run(s2.replay_events_after(anchors["a"], rec8))
    back8 = asyncio.run(s2.replay_events_after(anchors["d"], rec8))
    check("STREAMS_KEPT evicts the quietest stream whole (anchors gone too); a live stream replays fine",
          gone is None and back8 == "d" and list(s2._streams) == ["b", "c", "d"]
          and anchors["a"] not in s2._index and anchors["b"] in s2._index,
          f"gone={gone} streams={list(s2._streams)}")

    # -- 9. wiring: the call site names the store and the retry; roster unchanged --
    print(".. check 9", flush=True)
    text = cli_py.read_text()
    tokens = [
        'RESUME_RETRY_MS = int(os.environ.get("DECOMP_VIBE_RESUME_RETRY_MS", "1000"))',  # H10 later made the retry a setting; H7's default stayed
        'event_store=ResumeStore(boot_settings),',  # J5 later gave the ring sizes their settings home (the env var still overrides); the call site still names the store
        'retry_interval=knob(boot_settings, "resume_retry_ms")',  # ... and H7's retry knob its settings read; the RESUME_RETRY_MS floor line above stays H10's
        'class ResumeStore:',
        'EVENTS_PER_STREAM = int(os.environ.get("DECOMP_VIBE_EVENTS_PER_STREAM", "128"))',  # H10 later made the ring a setting; H7's default stayed
        'STREAMS_KEPT = int(os.environ.get("DECOMP_VIBE_STREAMS_KEPT", "256"))',  # H10 later made the bound a setting; H7's default stayed
        'await send_callback(_ResumedEvent(message, event_id))',
        'return None',
    ]
    missing = [t for t in tokens if t not in text]
    roster = roster_counts(src)
    check("wiring: the resume store, its bounds and the named call site are in cli.py; roster unchanged",
          not missing and roster == (57, 16),  # W8's deep permuter and W10's export meter later moved both
          f"missing={missing} roster={roster}")

    return finish()


def roster_counts(src: Path) -> tuple[int, int]:
    """HANDLERS and PATCH_GROUPS straight from the patched tree (third-party imports stubbed)."""
    sys.path.insert(0, str(Path(__file__).parent))
    import types

    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402
    return len(tools.HANDLERS), len(patchset.PATCH_GROUPS)


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
