#!/usr/bin/env python3
"""W8 (the deep search exposed) tests: the bounded search that solves the permuter-unlock wall
class — a precise single-edit residue, the recorded "one cond-field edit" walls — existed GUI-only
(deep_permuter.py), so an MCP-only fleet could never aim it. deep_permute(function, budget) is that
search as a HEAVY tool: it runs the GUI's own run() through a new try_start() slot (the GUI counts
its job rows; a fleet call has none, so deep_permuter owns the at-most-2 rule's counter), the claim
it holds while searching carries the deep-permuter's own identity, never a worker's, and the answer
carries the search's log lines plus its result — variants tested, the best score now banked, and a
0 means MATCHED through the same judge a compile goes through (nothing is claimed the judge didn't
score). The walls board names the executor where it applies: an unlock group with a parked best.
Roster: HANDLERS 56, PATCH_GROUPS 15 (W8 moved both, the surface's first new group since W3).

Run: python3 tests/test_w8_deeppermute.py"""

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

import json  # noqa: E402

import decompnet  # noqa: E402
from decompnet.app import deep_permuter, patchset, tools  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
SOME_C = "void f30(void) {\n    return;\n}\n"


class Deeppermute(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = Network(Path(self.tmp.name) / "t.db")
        self.alice = self.net.authenticate(self.net.register_agent("alice", "Boris"))
        with self.net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
            wall_of = {"F_WALLY": "NaN-bit twin (unlock: suggestion #28)",
                      "F_BARE": "overlay data stuck (unlock: range check #9)"}
            for name, parked in (("F_WALLY", True), ("F_BARE", False)):
                db.execute("INSERT INTO functions(project_id,name,status,n_insns,size,asm,attempts,best_score,"
                           "best_source) VALUES(?, ?, 'open', 10, 40, '', 30, ?, ?)",
                           (pid, name, 7 if parked else None, SOME_C if parked else None))
            db.execute("INSERT INTO facts(function_id,key,value) SELECT id,'wall',? FROM functions "
                       "WHERE project_id=? AND name='F_WALLY'",
                       (wall_of["F_WALLY"], pid))
            db.execute("INSERT INTO facts(function_id,key,value) SELECT id,'wall',? FROM functions "
                       "WHERE project_id=? AND name='F_BARE'",
                       (wall_of["F_BARE"], pid))
        self.pid = pid
        # the search itself is the GUI's (proven there); these tests aim the tool: the fake run is the seam
        self.calls = []

        def fake_run(net, slug, name, minutes, max_variants, log):
            self.calls.append({"name": name, "minutes": minutes, "max_variants": max_variants, "slug": slug})
            self.seen_running = deep_permuter.running()  # the slot is held for the whole call
            log("Deep permuter is testing this function with the project's compiler and byte comparison.")
            for i in range(50):
                log(f"line-{i}")
            return self.result

        self.real_run = deep_permuter.run
        deep_permuter.run = fake_run
        self.addCleanup(setattr, deep_permuter, "run", self.real_run)
        self.result = {"function": "F_WALLY", "reason": "Time limit reached", "tested": 42,
                       "matched": False, "best_score": 3}

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- the roster move

    def test_roster_and_offered_surface(self):
        self.assertEqual(len(tools.HANDLERS), 57)          # W8's deep_permute made it 56; W10's export meter 57
        self.assertEqual(len(patchset.PATCH_GROUPS), 16)   # its group made it 15; W10's "the export meter" 16
        self.assertEqual(patchset.PATCH_GROUPS["the deep permuter"], ("deep_permute",))
        self.assertIn("deep_permute", tools.HEAVY_TOOLS)   # the heaviest call on the surface
        self.assertNotIn("deep_permute", tools.READ_ONLY)
        self.assertIn("deep_permute", tools.tool_names(False))
        self.assertIn("deep_permute", patchset.ALL_TOOLS)
        self.assertTrue(patchset.patch_line(tools.HANDLERS).endswith(
            "the deep permuter (deep_permute), the export meter (export_status) present."))

    # ------------------------------------------------------------- budget honesty

    def test_budget_bounds(self):
        for bad in (0, 121, True, "5", 2.5):
            with self.assertRaises(NetworkError):
                tools._deep_permute(self.net, self.alice, "tf2", "F_WALLY", bad)
        self.assertEqual(self.calls, [])  # nothing started on a refusal

    # ------------------------------------------------------------- the happy path

    def test_answer_carries_result_and_log_tail(self):
        out = tools._deep_permute(self.net, self.alice, "tf2", "F_WALLY", 5)
        self.assertEqual(self.calls[0]["name"], "F_WALLY")
        self.assertEqual(self.calls[0]["minutes"], 5)   # the budget is the search's minutes
        self.assertEqual(self.calls[0]["slug"], "tf2")
        self.assertEqual(self.calls[0]["max_variants"], 5 * 5_000)  # the cap sized to the budget
        self.assertIn("### Deep search of F_WALLY (5 min): Time limit reached", out)
        self.assertIn("42 variant(s) tested; best score now 3", out)
        self.assertNotIn("MATCHED", out)
        self.assertIn("line-49", out)   # the answer carries the log's TAIL,
        self.assertNotIn("line-0", out)  # not the whole search radio: the head line has the summary
        self.assertEqual(self.seen_running, 1)  # the slot held for the whole call

    def test_matched_says_so_through_the_judge(self):
        self.result = {"function": "F_WALLY", "reason": "Matched", "tested": 12,
                       "matched": True, "best_score": 0}
        out = tools._deep_permute(self.net, self.alice, "tf2", "F_WALLY", 5)
        self.assertIn("best score now 0", out)
        self.assertIn("MATCHED through the judge", out)

    # ------------------------------------------------------------- the slot rule

    def test_slot_refusal_and_release(self):
        real_max = deep_permuter.max_searches
        deep_permuter.max_searches = lambda: 0  # the machine's share already full: refuse, never queue
        self.addCleanup(setattr, deep_permuter, "max_searches", real_max)
        with self.assertRaises(NetworkError) as refused:
            tools._deep_permute(self.net, self.alice, "tf2", "F_WALLY", 5)
        self.assertIn("already running its share of deep searches", str(refused.exception))
        self.assertIn("the slot frees when a running search ends", str(refused.exception))
        self.assertEqual(deep_permuter.running(), 0)
        deep_permuter.max_searches = lambda: 2
        tools._deep_permute(self.net, self.alice, "tf2", "F_WALLY", 5)
        self.assertEqual(deep_permuter.running(), 0)  # released on every exit

        def boom(*a, **k):
            raise RuntimeError("search died")

        deep_permuter.run = boom
        with self.assertRaises(RuntimeError):
            deep_permuter.try_start(self.net, "tf2", "F_WALLY", 5, 25_000, lambda text: None)
        self.assertEqual(deep_permuter.running(), 0)  # released even on a crash

    def test_try_start_is_the_guis_run(self):
        # the tool aims the GUI's own machinery: run() itself (not a copy), behind the slot
        import inspect
        self.assertTrue(inspect.isfunction(deep_permuter.run))
        self.assertTrue(callable(deep_permuter.validate))  # the claims-collision refusals stay the GUI's
        src = Path(deep_permuter.__file__).read_text()
        self.assertIn("return run(net, slug, name, minutes, max_variants, log)", src)

    # ------------------------------------------------------------- the walls board names it

    def test_walls_board_names_the_executor(self):
        out = self.net.walls("tf2")
        self.assertIn("deep_permute('F_WALLY', budget) can aim the app's bounded search", out)
        self.assertNotIn("deep_permute('F_BARE'", out)  # no parked best there: nothing to aim yet

    # ------------------------------------------------------------- wiring tokens

    def test_wiring_tokens(self):
        tp = (Path(tools.__file__)).read_text()
        for token in ('def _deep_permute(net, agent, slug, function, budget):',
                      '"deep_permute": lambda net, agent, slug, function, budget=5:',
                      'async def deep_permute(ctx: Context, function: str, budget: int = 5) -> str:',
                      '"edit_file", "split_file", "join_functions", "deep_permute"',
                      'from . import deep_permuter',
                      'try_start(net, slug, function, budget, min(1_000_000, budget * 5_000)'):
            self.assertIn(token, tp)
        dp = Path(deep_permuter.__file__).read_text()
        for token in ('import threading',
                      '_running_lock = threading.Lock()',
                      'def running() -> int:',
                      'def try_start(net, slug: str, name: str, minutes: int, max_variants: int, log, caller: str = ""):',
                      'if _running >= max_searches()',
                      '_running = max(0, _running - 1)'):
            self.assertIn(token, dp)
        ps = (Path(patchset.__file__)).read_text()
        self.assertIn('"the deep permuter": ("deep_permute",),', ps)
        np = (Path(decompnet.__file__).parent / "network.py").read_text()
        self.assertIn("deep_permute('{fns[0][0]['fn']}', budget) can aim the app's bounded search at ", np)


if __name__ == "__main__":
    unittest.main(verbosity=0)
