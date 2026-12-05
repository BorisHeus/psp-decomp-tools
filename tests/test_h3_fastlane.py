"""H3 (the claim/read fast lane) tests: READ_ONLY tools and claim_function stop paying the forced
per-call sync pair — both sides go to the throttled non-forced path (the CHECK_SECONDS cadence the
autosave already keeps), because the forced pair's stat-every-file storm, serialized on the
per-project lock, was the fleet's biggest per-call cost; a claim's safety is renewal, not sync
freshness, so it rides with the reads, and a tool that writes keeps the forced pair exactly as
before — except try_compiler (J57, wave 14): the probe grid banks store rows a stale folder cannot
misjudge, so it rides the fast lane too, where its forced pair only serialized every grid behind
the fleet's publishes. The timing wrapper (H2) still rides the whole call, so the before/after this change is, is
measured by the meter itself. The suite proves the discipline with a counting sentinel: a read
syncs once, non-forced and never after; a claim syncs twice, non-forced; a write keeps the forced
pair; correctness and the roster are unchanged. The code under test is the app's own; only
third-party imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_h3_fastlane.py"""

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)

for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                    ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                    ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)

import decompnet  # noqa: E402
from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})


class _Sentinel:
    """A counting Progress: every sync lands as (slug, forced) — the stat storm never runs."""

    def __init__(self):
        self.calls = []

    def sync(self, slug, force=False, **kw):
        self.calls.append((slug, bool(force)))
        return False


class FastLaneCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                        "VALUES(?,1,'',NULL,'',0)", (pid,))
            for i, name in enumerate(("CE54", "CE77")):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm) "
                           "VALUES(?,?,'open',?,30,120,'')", (pid, name, 0x0880CE00 + i))
        net.progress = _Sentinel()
        net.resolve_function = lambda agent, slug, fn: fn
        net.fork_slug = lambda slug: ""
        net.cfg = lambda project: {"platform": "psp"}           # _unoffered names the console it isn't offered in
        net.release_function = lambda agent, function, notes, slug, needs, confirm: "released " + function
        self._saved_tools = tools.project_tools
        tools.project_tools = lambda net, slug, agent=None, include_disabled=False: list(tools.HANDLERS)
        self.addCleanup(self._restore)

    def _restore(self):
        tools.project_tools = self._saved_tools
        self.tmp.cleanup()

    # --------------------------------------------------------------- the discipline

    def test_a_read_syncs_once_and_never_forced(self):
        out = tools._invoke(self.net, self.alice, "tf2", "get_function", {"function": "CE54"})
        self.assertIn("CE54", out)                           # the read still answers the function
        self.assertEqual(self.net.progress.calls, [("tf2", False)])  # one throttled sync, no post

    def test_a_claim_rides_the_throttled_pair(self):
        tools._invoke(self.net, self.alice, "tf2", "claim_function", {"function": "CE54"})
        self.assertEqual(self.net.progress.calls, [("tf2", False), ("tf2", False)])  # both sides, never forced

    def test_a_write_keeps_the_forced_pair(self):
        tools._invoke(self.net, self.alice, "tf2", "release_function", {"function": "CE77", "notes": ""})
        self.assertEqual(self.net.progress.calls, [("tf2", True), ("tf2", True)])  # exactly as before H3

    def test_unoffered_syncs_nothing(self):
        with self.assertRaises(NetworkError):
            tools._invoke(self.net, self.alice, "tf2", "not_a_tool", {})
        self.assertEqual(self.net.progress.calls, [])       # refused before any sync

    def test_failures_pre_sync_and_still_bank_their_time(self):
        with self.assertRaises(NetworkError):
            tools._invoke(self.net, self.alice, "tf2", "get_function", {"function": "NOPE99"})
        self.assertEqual(self.net.progress.calls, [("tf2", False)])   # the throttled pre-sync ran
        rows = self.net._timings["tf2"]                       # H2's ring still banks the failure
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "get_function")

    # --------------------------------------------------------------- the wiring stays

    def test_the_lane_is_named_and_scoped(self):
        # P4 grew the lane by share_knowledge, J57 grew it again by try_compiler (probe banks are
        # store rows the same way): the claim keeps its renewal safety, P4's suite proves the
        # share's rows can't be missed unrendered, J57's suite pins the grid's.
        self.assertEqual(tools.FAST_LANE, frozenset({"claim_function", "share_knowledge", "try_compiler"}))
        self.assertNotIn("get_function", tools.FAST_LANE)     # the lane never swallows a read
        self.assertIn("fleet_stats", tools.READ_ONLY)
        self.assertIn("claim_function", tools.HANDLERS)
        self.assertEqual(len(tools.HANDLERS), 57)            # no new tool, no roster change (W8's deep
                                                       # permuter and W10's export meter later grew the surface to 57; H3 changed nothing)
        self.assertEqual(patchset.PATCH_GROUPS["the fleet meter"], ("fleet_stats",))
        full = patchset.patch_line(patchset.ALL_TOOLS)
        self.assertIn("the fleet meter (fleet_stats)", full)
        self.assertTrue(full.endswith("present."))

    def test_the_branch_lives_in_the_wrapper_and_the_judge_pair_untouched(self):
        tools_src = (Path(decompnet.__file__).parent / "app" / "tools.py").read_text(encoding="utf-8")
        self.assertIn("name not in READ_ONLY and name not in FAST_LANE and name not in SELF_JUDGE",
                   tools_src)  # the branch (J58 adds the dive's own pair)
        self.assertIn("net.record_timing(slug, name", tools_src)      # H2's wrapper still rides it
        self.assertEqual(tools_src.count("def _invoke"), 1)          # one wrapper, not two
        prog_src = (Path(decompnet.__file__).parent / "app" / "progress.py").read_text(encoding="utf-8")
        self.assertIn("def judging", prog_src)                        # the judge's own pair untouched
        self.assertIn("CHECK_SECONDS", prog_src)                      # the cadence the lane borrows


if __name__ == "__main__":
    unittest.main(verbosity=2)
