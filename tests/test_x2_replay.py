"""X2 (source replay) tests: replay_from takes the reference project's matched (or parked-best) C for the
counterpart function and scores it under this project's judge riding the full claim discipline — the
counterpart resolving by address+delta or by name, the provenance said up front, the near-miss tail
pointing at last_diff/try_compiler, the U7 refusal naming the held claim on the real path, and the wiring
(handler writing — NOT read-only — roster group, the tool's docstring).

Run: python3 test_x2_replay.py"""
import ast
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

from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [], "range_checks": []})


class ReplayCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = net = Network(Path(self.tmp.name) / "t.db")
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            for slug in ("tf2", "tf2us", "tf2jp"):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?, 'P', 'mips', '/tmp', ?)",
                           (slug, CFG))
                pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (pid,))
            # tf2's targets
            for name, vram in (("func_b", 0x08801100), ("func_c", 0x08801200), ("func_d", 0x08801300),
                              ("func_z", 0x08801500), ("func_y", 0x08801600)):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,'open',?,28,112,'',0)",
                           (db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"], name, vram))
            us = db.execute("SELECT id FROM projects WHERE slug='tf2us'").fetchone()["id"]
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,"
                       "matched_source,matched_agent_id) VALUES(?, 'us_func_b', 'matched', 0x08801100, 28, 112, "
                       "'', 3, 'int us_b(void){return 7;}', ?)", (us, self.alice.id))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'us_func_c', 'open', 0x08801200, 28, 112, '', 0)", (us,))   # no source there
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,best_source)"
                       " VALUES(?, 'us_func_best', 'open', 0x08801300, 28, 112, '', 0, 'int us_best(void){return 9;}')",
                       (us,))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,"
                       "matched_source) VALUES(?, 'us_func_z', 'matched', 0x08801500, 28, 112, '', 0, "
                       "'int us_z(void){return 3;}')", (us,))
            jp = db.execute("SELECT id FROM projects WHERE slug='tf2jp'").fetchone()["id"]
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,"
                       "matched_source) VALUES(?, 'jp_func', 'matched', 0x08801900, 28, 112, '', 3, "
                       "'int jp_b(void){return 5;}')", (jp,))                       # tf2jp sits +0x400 over
        self.now = time.time()
        self.seen = {}
        net._judged_attempt = self.capture                       # the loopback judge (E2's precedent)

    def tearDown(self):
        self.tmp.cleanup()

    def capture(self, agent, function, source, project):
        """The judge's stand-in: a scored 87.4% non-match, with every argument visible to the test."""
        self.seen.update(agent=agent, function=function, source=source, project=project)
        return {"text": "score 920 (87.4% match) — best so far 920.", "score": 920, "matched": False}

    def claim_raw(self, name, agent, claimed_ago=120, expires_in=3000):
        with self.net.store.tx() as db:
            fid = db.execute("SELECT f.id AS id FROM functions f JOIN projects p ON p.id=f.project_id "
                             "WHERE p.slug='tf2' AND f.name=?", (name,)).fetchone()["id"]
            db.execute("INSERT INTO claims VALUES(?,?,?,?)",
                       (fid, agent.id, self.now - claimed_ago, self.now + expires_in))

    # ------------------------------------------------------------ the matched-source replay
    def test_replayed_source_scores_under_this_projects_judge(self):
        out = self.net.replay_from(self.alice, "tf2", "func_b", "tf2us")
        self.assertEqual(self.seen["source"], "int us_b(void){return 7;}")
        self.assertEqual(self.seen["function"], "func_b")          # scored against tf2's own function
        self.assertEqual(self.seen["project"], "tf2")
        self.assertIn("The replay: tf2us's us_func_b, matched there by alice, compiled against this project's "
                      "own symbols:", out["text"])
        self.assertIn("score 920", out["text"])
        self.assertIn("judged with mwccpsp-3.0.1-b219 -O3 -sdatathreshold 0", out["text"])  # E2's tail rides
        self.assertIn("A near-miss on a replay usually means the two builds move an address differently",
                      out["text"])

    # ------------------------------------------------------------------- counterpart resolution
    def test_named_ref_function_and_delta_shifted_reference(self):
        out = self.net.replay_from(self.alice, "tf2", "func_z", "tf2jp", "", "-0x400")
        self.assertEqual(self.seen["source"], "int jp_b(void){return 5;}")
        self.assertIn("The replay: tf2jp's jp_func, matched there", out["text"])
        # different delta: no counterpart there (the honest error names the stack)
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_from(self.alice, "tf2", "func_b", "tf2jp", "", "-0x400")
        self.assertIn("no counterpart for func_b in tf2jp at this delta", str(hit.exception))
        self.assertIn('compare_projects(reference="tf2jp")', str(hit.exception))

    def test_parked_best_replays_with_its_own_honest_head(self):
        out = self.net.replay_from(self.alice, "tf2", "func_d", "tf2us", "us_func_best")
        self.assertEqual(self.seen["source"], "int us_best(void){return 9;}")
        self.assertIn("its parked best there (not a final match there either: score it here before it counts)",
                      out["text"])

    # -------------------------------------------------------------------------- the errors
    def test_errors_self_unknown_named_and_sourceless(self):
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_from(self.alice, "tf2", "func_b", "tf2")          # itself
        self.assertIn("itself: a replay needs a DIFFERENT project's source", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_from(self.alice, "tf2", "func_b", "tf2us", "nope_fn")   # unknown name there
        self.assertIn("no function 'nope_fn' in tf2us", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_from(self.alice, "tf2", "func_c", "tf2us", "us_func_c")  # matched nowhere: no source
        self.assertIn("holds no matched or best source: nothing to replay", str(hit.exception))

    # ----------------------------------------------------- the claim discipline rides (the real path)
    def test_the_u7_refusal_names_the_held_claim(self):
        bob = self.net.authenticate(self.net.register_agent("bob", "Boris"))
        self.claim_raw("func_y", bob)                             # bob holds one, scored never
        self.net.__dict__.pop("_judged_attempt", None)            # the capture stub stands down: the real one
        with self.assertRaises(NetworkError) as hit:              # answers, claim machinery first
            self.net.replay_from(bob, "tf2", "func_z", "tf2us")
        self.assertIn("your claim is on func_y (claimed 2 min ago): work on that one", str(hit.exception))
        self.assertIn("so the refusal needs no diagnosing", str(hit.exception))
        n = self.net.store.one("SELECT COUNT(*) AS n FROM claims WHERE agent_id=?", bob.id)["n"]
        self.assertEqual(n, 1)                                    # the refusal claimed nothing

    def test_a_replayed_match_answers_without_the_near_miss_tail(self):
        self.net._judged_attempt = lambda a, f, s, p: {"text": "✅ MATCH!", "score": 0, "matched": True}
        out = self.net.replay_from(self.alice, "tf2", "func_b", "tf2us")
        self.assertTrue(out["text"].endswith("✅ MATCH!"))
        self.assertNotIn("near-miss", out["text"])

    # ------------------------------------------------------------------------------- wiring
    def test_handler_writes_roster_and_docstring(self):
        out = tools.HANDLERS["replay_from"](self.net, self.alice, "tf2", "func_b", "tf2us")
        self.assertIn("The replay: tf2us's us_func_b", out)      # the dict's text, via the table
        self.assertNotIn("replay_from", tools.READ_ONLY)        # a write: nothing refusable as a read
        self.assertEqual(patchset.PATCH_GROUPS["the replay bridge"], ("replay_from",))
        tree = ast.parse(Path(tools.__file__).read_text())
        doc = ast.get_docstring(next(n for n in ast.walk(tree)
                                     if isinstance(n, ast.AsyncFunctionDef) and n.name == "replay_from"))
        self.assertIn("This IS a judged compile", doc)
        self.assertIn("never a free compare like try_compiler", doc)
        self.assertIn("through this project's own symbols", doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
