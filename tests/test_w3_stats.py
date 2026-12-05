"""W3 (the fleet meter) tests: fleet_stats() counts the rows every worker already left - attempts
(judged compiles), probes (W1's grids one row per candidate), matches credited, banked bests, walls
up, releases, the never-renewed leases the sweep expired, claims held with their nearest lease -
plus the idle clock (the newest of any of that worker's rows) and the machine share (autopilot,
the permuters), per project, one read, no writes: the meter answers fleet size, lane mix and idle
capacity instead of the deck hand-counting events windows. The wiring: one new tool, READ_ONLY,
HANDLERS now counting 55 and the roster gaining its group; the honest-empty board, scoping that
never leaks a neighbouring project's rows, and source-level ensures. The code under test is the
app's own; only third-party imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_w3_stats.py"""

import json
import sys
import tempfile
import time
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
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})


class MeterCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        self.bob = net.authenticate(net.register_agent("bob", "Boris"))
        self.bot = net.authenticate(net.register_agent("autopilot", "app"))
        self.carol = net.authenticate(net.register_agent("carol", "Boris"))
        t = time.time()

        def fn(db, pid, name, vram, insns=30):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm) "
                       "VALUES(? ,?, 'open', ?, ?, 120, '')", (pid, name, vram, insns))

        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
            for i, name in enumerate(("CE00", "CE54", "CE99", "CE10")):
                fn(db, pid, name, 0x0880CE00 + i)
            db.execute("UPDATE functions SET status='matched', matched_agent_id=?, matched_at=? "
                       "WHERE project_id=? AND name='CE99'", (self.alice.id, t - 300, pid))
            db.execute("UPDATE functions SET best_score=30, best_agent_id=?, best_source='void x(void){}' "
                       "WHERE project_id=? AND name='CE10'", (self.bob.id, pid))
            # alice: three judged compiles, one banked as a match, a live claim and a release
            for i in range(3):
                db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,created_at) "
                           "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE54'),?,?,1,?)",
                           (pid, self.alice.id, 40 + i, t - 557 + i))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE54'),?,?,?)",
                       (pid, self.alice.id, t - 600, t + 700))
            db.execute("INSERT INTO events(project_id,agent_id,kind,detail,created_at) "
                       "VALUES(? ,?,'release','CE54',?)", (pid, self.alice.id, t - 700))
            # bob: a free probe, a wall, a banked best, a swept lease, and a dead one it never renewed
            db.execute("INSERT INTO probes(function_id,agent_id,compiler,flags,created_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE54'),?,?,?,?)",
                       (pid, self.bob.id, "mwccpsp", "-O3", t - 3000))
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE54'),'wall',"
                       "'regalloc: dead rotation',?,?)", (pid, self.bob.id, t - 3000))
            db.execute("INSERT INTO events(project_id,agent_id,kind,detail,created_at) "
                       "VALUES(? ,?,'expired','CE99',?)", (pid, self.bob.id, t - 3000))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE10'),?,?,?)",
                       (pid, self.bob.id, t - 3600, t - 121))
            # the machine: one compile and a live claim of its own
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,created_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE00'),?,?,1,?)",
                       (pid, self.bot.id, 12, t - 30))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='CE00'),?,?,?)",
                       (pid, self.bot.id, t - 30, t + 700))
            # a second project: its rows must never leak into tf2's meter
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('gba','GBA','arm','/tmp',?)", (CFG,))
            gba = db.execute("SELECT id FROM projects WHERE slug='gba'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (gba,))
            fn(db, gba, "GA01", 0x08010000, 20)
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,created_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='GA01'),?,?,1,?)",
                       (gba, self.alice.id, 50, t - 30))
            db.execute("INSERT INTO probes(function_id,agent_id,compiler,flags,created_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name='GA01'),?,?,?,?)",
                       (gba, self.carol.id, "agbcc", "-O2", t - 10))
            # an empty project for the honest-empty wording
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('fresh','F','mips','/tmp',?)", (CFG,))

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the lines

    def test_every_counter_lands_on_its_worker(self):
        out = self.net.fleet_stats("tf2")
        self.assertIn("### Fleet meter of tf2: 2 worker(s), 3 claim(s) held (1 by machines), active first", out)
        self.assertIn("- alice: 3 judged compile(s), 0 free probe(s), 1 match(es) credited, 0 banked best(s), "
                      "0 wall(s) up, 1 release(s), 0 lease(s) swept, holds 1 claim(s), nearest lease in 11 min, "
                      "last row 9m ago", out)
        self.assertIn("- bob: 0 judged compile(s), 1 free probe(s), 0 match(es) credited, 1 banked best(s), "
                      "1 wall(s) up, 0 release(s), 1 lease(s) swept, holds 1 claim(s), "
                      "nearest lease expired 2 min ago (unrenewed), last row 50m ago", out)

    def test_active_first_idle_clock_moves_the_order(self):
        out = self.net.fleet_stats("tf2")
        self.assertLess(out.index("- alice:"), out.index("- bob:"))   # alice's 9m-ago row beats bob's 50m

    def test_machine_share_counts_and_says_its_claim(self):
        out = self.net.fleet_stats("tf2")
        self.assertIn("### Machine share (autopilot)", out)
        self.assertIn("- autopilot: 1 judged compile(s), 0 free probe(s), 0 match(es) credited, "
                      "holds 1 claim(s), nearest lease in 11 min", out)

    def test_neighbouring_project_rows_never_leak(self):
        out = self.net.fleet_stats("tf2")
        self.assertNotIn("carol", out)                    # carol only ever worked gba
        self.assertIn("3 judged compile(s)", out)        # alice's gba compile does not pad her tf2 count
        gba = self.net.fleet_stats("gba")
        self.assertIn("carol", gba)                      # ...but gba's meter shows its own worker
        self.assertIn("1 judged compile(s)", gba)
        self.assertNotIn("### Machine share", gba)       # and no machine ever touched it

    def test_empty_board_reads_clean(self):
        out = self.net.fleet_stats("fresh")
        self.assertIn("No worker has a row in fresh yet", out)
        self.assertIn("The meter fills as the fleet works", out)

    def test_reads_change_nothing(self):
        def fingerprint():
            with self.net.store.tx() as db:
                tables = [r["name"] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
                return {t: db.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in tables}
        before = fingerprint()
        first = self.net.fleet_stats("tf2")
        second = self.net.fleet_stats("tf2")
        self.assertEqual(first, second)                 # a read is deterministic: two meter reads agree
        self.assertEqual(before, fingerprint())         # and a read writes nothing anywhere

    # ------------------------------------------------------------------ the wiring

    def test_handler_roster_and_source(self):
        out = self.net.fleet_stats("tf2")
        self.assertEqual(tools.HANDLERS["fleet_stats"](self.net, self.alice, "tf2"), out)  # threads the slug
        self.assertIn("fleet_stats", tools.READ_ONLY)
        self.assertEqual(len(tools.HANDLERS), 57)       # W3 adds the one tool the meter needs
        self.assertEqual(patchset.PATCH_GROUPS["the fleet meter"], ("fleet_stats",))
        full = patchset.patch_line(patchset.ALL_TOOLS)  # the roster line gains its group, at the funnel's end
        self.assertIn("the fleet meter (fleet_stats)", full)
        self.assertIn("the near-miss funnel (near_misses)", full)    # the older groups still ride it
        self.assertTrue(full.endswith("present."))
        net_src = Path(decompnet.__file__).parent / "network.py"
        src = net_src.read_text(encoding="utf-8")
        self.assertIn("def fleet_stats", src)
        self.assertIn("MACHINE_AGENTS", src)            # the share splits on the app's own constants
        self.assertIn("GROUP BY a.agent_id", src)       # and counts per worker, never baked into one row
        self.assertIn("kind='expired'", src)            # never-renewed leases come from the sweep's own rows
        tools_src = (Path(decompnet.__file__).parent / "app" / "tools.py").read_text(encoding="utf-8")
        self.assertIn("async def fleet_stats", tools_src)
        self.assertIn("one line per worker", tools_src)             # the docstring says what the tool is


if __name__ == "__main__":
    unittest.main(verbosity=2)
