"""H2 (per-tool timing in the meter) tests: _invoke wraps every tool call with a wall-clock
measurement and banks it into an in-memory ring per project (lane, tool, ms, function, when);
fleet_stats grows a compact tail with p50/p95 per lane (compile, claim, read) and the slowest
recent call with its function name. The tail is memory only — nothing is ever written to the
store — so reads stay deterministic and the W3 counts above it stay the ground truth; failures
bank their time too (the finally rides the try), neighbouring projects never leak, the ring
caps at TIMINGS_KEPT, and no roster change rides the patch. The code under test is the app's
own; only third-party imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_h2_timings.py"""

import json
import re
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
import decompnet.network  # noqa: E402
from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})


class TimingCase(unittest.TestCase):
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
            # neighbours: one workerless project for the honest-empty board, one for scoping
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('fresh','F','mips','/tmp',?)", (CFG,))
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('gba','GBA','arm','/tmp',?)", (CFG,))
        # the RomNetwork surfaces _invoke touches on a plain Network: stubbed, restored per test
        net.progress = types.SimpleNamespace(sync=lambda *a, **k: None)
        net.resolve_function = lambda agent, slug, fn: fn
        net.fork_slug = lambda slug: ""
        net.release_function = lambda agent, function, notes, slug, needs, confirm: "released " + function
        self._saved_tools = tools.project_tools
        tools.project_tools = lambda net, slug, agent=None, include_disabled=False: list(tools.HANDLERS)
        self.addCleanup(self._restore)

    def _restore(self):
        tools.project_tools = self._saved_tools
        self.tmp.cleanup()

    # ------------------------------------------------------------- the wrapper banks the call

    def test_wrapper_banks_lanes_and_reads_the_function(self):
        tools._invoke(self.net, self.alice, "tf2", "get_function", {"function": "CE54"})
        rows = self.net._timings["tf2"]
        self.assertEqual(len(rows), 1)                       # one ring row per pass, memory only
        self.assertEqual(rows[0][0], "read")                # get_function counts in the read lane
        self.assertEqual(rows[0][1], "get_function")
        self.assertEqual(rows[0][3], "CE54")                 # the function rides the row
        tools._invoke(self.net, self.alice, "tf2", "claim_function", {"function": "CE77"})
        tools._invoke(self.net, self.alice, "tf2", "release_function", {"function": "CE77", "notes": ""})
        lanes = [r[0] for r in self.net._timings["tf2"]]
        self.assertEqual(lanes, ["read", "claim", "claim"])  # claim and release share the claim lane

    def test_failure_banks_its_time_and_reraises(self):
        with self.assertRaises(decompnet.network.NetworkError):
            tools._invoke(self.net, self.alice, "tf2", "get_function", {"function": "NOPE99"})
        rows = self.net._timings["tf2"]
        self.assertEqual(len(rows), 1)                       # the finally rode the raise
        self.assertEqual(rows[0][1], "get_function")
        self.assertEqual(rows[0][0], "read")

    # ---------------------------------------------------------------- the tail and its maths

    def test_seeded_percentiles_and_slowest_call(self):
        for i in range(1, 100):                              # exactly 99 read-lane calls, ms 1..99
            self.net.record_timing("tf2", "search_code", float(i), "")
        self.net.record_timing("tf2", "compile_and_diff", 4700.0, "CE54")
        tail = "\n".join(self.net._timing_lines("tf2"))
        self.assertIn("### Response times (the last 100 call(s) through this process, memory only)", tail)
        self.assertIn("- read lane: 99 call(s), p50 50 ms, p95 95 ms", tail)  # nearest-rank on 1..99
        self.assertIn("- compile lane: 1 call(s), p50 4.70 s, p95 4.70 s", tail)
        self.assertIn("slowest recent call: compile_and_diff CE54, 4.70 s", tail)
        self.assertNotIn("claim lane", tail)                 # a lane with no rows says nothing

    def test_empty_ring_is_honest(self):
        tail = "\n".join(self.net._timing_lines("tf2"))
        self.assertIn("### Response times (the last 0 call(s) through this process, memory only)", tail)
        self.assertIn("no tool call has passed through this process yet", tail)
        self.assertIn("Restart wipes this tail (nothing here is ever written to the store)", tail)

    def test_tail_rides_both_meter_exits_and_never_leaks(self):
        self.net.record_timing("gba", "search_code", 12.0, "GA01")   # a neighbour's row
        self.net.record_timing("tf2", "search_code", 12.0, "CE54")
        full = self.net.fleet_stats("tf2")                   # the workered board exit
        self.assertIn("### Response times (the last 1 call(s) through this process, memory only)", full)
        self.assertIn("slowest recent call: search_code CE54, 12 ms", full)
        self.assertNotIn("GA01", full)                       # gba's timing never lands in tf2's tail
        gba = self.net.fleet_stats("gba")
        self.assertIn("slowest recent call: search_code GA01, 12 ms", gba)
        fresh = self.net.fleet_stats("fresh")                # the honest-empty board exit rides it too
        self.assertIn("No worker has a row in fresh yet", fresh)
        self.assertIn("### Response times (the last 0 call(s)", fresh)
        self.assertIn("no tool call has passed through this process yet", fresh)

    def test_reads_stay_deterministic_and_write_nothing(self):
        def fingerprint():
            counts = []
            with self.net.store.tx() as db:
                for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
                    counts.append(db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            return counts

        before = fingerprint()
        for i in range(1, 20):
            self.net.record_timing("tf2", "search_code", float(i), "")    # no store writes anywhere
        first = self.net.fleet_stats("tf2")
        second = self.net.fleet_stats("tf2")
        ago = re.compile(r", \d+[smh] ago$")
        self.assertEqual([ago.sub("", l) for l in first.splitlines()],
                        [ago.sub("", l) for l in second.splitlines()])   # the idle clock is the only drift
        self.assertEqual(before, fingerprint())              # banking a time writes no row

    def test_ring_caps_at_kept(self):
        for i in range(600):
            self.net.record_timing("tf2", "search_code", 5.0, "")
        self.assertEqual(len(self.net._timings["tf2"]), decompnet.network.TIMINGS_KEPT)

    # ----------------------------------------------------------- the wiring, the roster stays

    def test_wiring_and_roster_unchanged(self):
        self.assertEqual(len(tools.HANDLERS), 57)            # H2 adds no tool, no roster change (W8's deep
                                                       # permuter and W10's export meter later grew the surface to 57; H2 changed nothing)
        self.assertIn("fleet_stats", tools.READ_ONLY)         # the meter stays a read
        self.assertEqual(patchset.PATCH_GROUPS["the fleet meter"], ("fleet_stats",))
        full = patchset.patch_line(patchset.ALL_TOOLS)
        self.assertIn("the fleet meter (fleet_stats)", full)
        self.assertTrue(full.endswith("present."))
        net_src = (Path(decompnet.__file__).parent / "network.py").read_text(encoding="utf-8")
        self.assertIn("TIMINGS_KEPT", net_src)
        self.assertIn("def _timing_lane", net_src)
        self.assertIn("def record_timing", net_src)
        self.assertIn("p50", net_src)                        # the tail's percentiles live in the source
        self.assertIn("slowest recent call", net_src)
        tools_src = (Path(decompnet.__file__).parent / "app" / "tools.py").read_text(encoding="utf-8")
        self.assertIn("net.record_timing(slug, name", tools_src)  # the wrapper's finally does the banking


if __name__ == "__main__":
    unittest.main(verbosity=2)
