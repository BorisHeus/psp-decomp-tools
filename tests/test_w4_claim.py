"""W4 (the complete claim package) tests: the function's own state rides its brief, so one claim
(and one get_function) carries everything a worker had to re-read before - the recipe:* spelling
menus as one-line hints (S5's keys, first connected here), a pointer to the project's protocol:*
law blocks (a pointer only: their text stays facts()'s read), and the attempt ledger's count
(banked best or not), the block staying silent when nothing is banked, walls and the move-on
line untouched, and the wiring: no new tools, the surface and roster unchanged at W4's landing
(HANDLERS 54, PATCH_GROUPS 13; W3's fleet meter later moved both),
source-level ensures. The code under test is the app's own; only third-party imports are stubbed
(_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_w4_claim.py"""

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
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})


class ClaimCase(unittest.TestCase):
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
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'CE54', 'open', 0x0880CE54, 28, 112, '', 0)", (pid,))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'CE99', 'open', 0x0880CE99, 30, 120, '', 4)", (pid,))
            db.execute("UPDATE functions SET best_score=210 WHERE project_id=? AND name='CE99'", (pid,))
            db.execute("UPDATE functions SET best_source='void ce99_parked(void){} ' "
                       "WHERE project_id=? AND name='CE99'", (pid,))
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('bare','Bare','mips','/tmp',?)",
                       (CFG,))
            bare = db.execute("SELECT id FROM projects WHERE slug='bare'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (bare,))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'BA01', 'open', 0x0880BA01, 20, 80, '', 0)", (bare,))
        net.set_fact(self.alice, "tf2", "CE54", "recipe:load-reorder",
                     "u32 address vars; second edge = sched2 no-orient")
        net.set_fact(self.alice, "tf2", "CE54", "recipe:thumb-lut", "LUT walk, not the guard spelling")
        net.set_fact(self.alice, "tf2", "", "protocol:kickoff", "walls() first; never re-prove a banked recipe")

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the state block

    def test_claim_carries_recipes_attempts_and_protocol_pointer(self):
        out = self.net.claim(self.alice, "tf2", "CE54", "easiest")
        self.assertIn("### What this function already knows", out)
        self.assertIn("- 0 attempts recorded (none banked a best yet: a first spelling that scores "
                      "moves the funnel)", out)
        self.assertIn("- recipe:load-reorder: u32 address vars; second edge = sched2 no-orient", out)
        self.assertIn("- recipe:thumb-lut: LUT walk, not the guard spelling", out)
        self.assertIn("- protocol: this project carries 1 law block(s) (protocol:* lessons): facts() "
                      "shows them - a claim's first read", out)
        self.assertEqual(out.count("- protocol:"), 1)     # a pointer only, one line
        self.assertNotIn("walls() first; never re-prove", out)   # the law's TEXT stays facts()'s read

    def test_attempt_count_rides_even_without_a_best(self):
        out = self.net.claim(self.alice, "tf2", "CE99", "easiest")   # 4 spent, a banked best C
        self.assertIn("- 4 attempts recorded (its best sits below)", out)
        self.assertIn("Best attempt so far: score 210", out)

    def test_get_function_brief_carries_the_same_block(self):
        out = self.net.get_function("CE54", "tf2", self.alice)      # the other reader of the brief
        self.assertIn("### What this function already knows", out)
        self.assertIn("- recipe:load-reorder:", out)

    def test_fresh_function_keeps_only_the_project_pointer(self):
        with self.net.store.tx() as db:                     # a worker with nothing banked on it,
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "  # tf2 has laws
                        "VALUES((SELECT id FROM projects WHERE slug='tf2'), 'CE01', 'open', "
                        "0x0880CE01, 20, 80, '', 0)")
        out = self.net.claim(self.alice, "tf2", "CE01", "easiest")
        self.assertIn("### What this function already knows", out)  # the pointer still rides: it is the
        self.assertIn("- protocol: this project carries 1 law block(s)", out)  # claim's first read
        self.assertNotIn("attempts recorded", out)                 # but no ledger line: 0 is noise
        bare = self.net.claim(self.net.authenticate(self.net.register_agent("bob", "Boris")),
                              "bare", "BA01", "easiest")    # a project without laws
        self.assertNotIn("What this function already knows", bare)     # says nothing at all

    def test_block_disappears_when_facts_do(self):
        self.net.set_fact(self.alice, "tf2", "", "protocol:kickoff", "")    # both levers pulled back out
        self.net.set_fact(self.alice, "tf2", "CE54", "recipe:load-reorder", "")
        self.net.set_fact(self.alice, "tf2", "CE54", "recipe:thumb-lut", "")
        out = self.net.claim(self.alice, "tf2", "CE54", "easiest")
        self.assertNotIn("What this function already knows", out)   # 0 attempts left: silence again

    def test_walls_still_ride_and_the_block_keeps_to_its_own_lines(self):
        self.net.mark_wall(self.alice, "tf2", "CE54", "regalloc", "dead $v0 rotation under every spelling",
                           "suggestion #28")
        out = self.net.claim(self.alice, "tf2", "CE54", "easiest")
        self.assertIn("WALL — regalloc", out)                 # the wall rides as its own line
        self.assertIn("recipe:load-reorder:", out)            # ...and the block adds the menu

    def test_no_new_tools_roster_and_source_ensure(self):
        self.assertEqual(len(tools.HANDLERS), 57)        # W4 rides the existing claim answer: the same
        # surface (54 at its landing; W3's fleet meter later made it 55)
        self.assertNotIn("claim_package", tools.HANDLERS)
        self.assertEqual(patchset.PATCH_GROUPS["the near-miss funnel"], ("near_misses",))  # untouched by W4
        self.assertEqual(len(patchset.PATCH_GROUPS), 16)          # 13 at W4's landing; W3 added its group
        # (16 now: W8's "the deep permuter" and W10's "the export meter" are the new groups since)
        src = (Path(decompnet.__file__).parent / "network.py").read_text(encoding="utf-8")
        self.assertIn("def _state_block", src)
        self.assertIn("key LIKE 'recipe:%' ORDER BY key", src)
        self.assertIn("key LIKE 'protocol:%'", src)


if __name__ == "__main__":
    unittest.main(verbosity=2)
