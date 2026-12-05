"""X3 (bulk replay) tests: replay_sweep runs the reference's matched C against every open function here in
vram order, one judged compile per candidate and one digest for the run — matches and near-misses recorded
exactly as replay_from records them (the near-miss with its "replay" fact and its parked best), the
unstartable listed rather than guessed, another agent's claim never fought, the run's cursor continuing the
sweep for a fleet, and the held claim refused on the real path. The judge is the E-suite stub, made to keep
the attempt contract the sweep observes: lease, best, match recording.

Run: python3 test_x3_sweep.py"""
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


class SweepCase(unittest.TestCase):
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
            tf2 = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            for name, vram in (("func_b", 0x08801100), ("func_c", 0x08801200), ("func_d", 0x08801300),
                               ("func_e", 0x08801400), ("func_y", 0x08801600), ("func_f", 0x08801700)):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,'open',?,28,112,'',0)", (tf2, name, vram))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'func_nov', 'open', NULL, 28, 112, '', 0)", (tf2,))          # no vram: not walked
            us = db.execute("SELECT id FROM projects WHERE slug='tf2us'").fetchone()["id"]
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,"
                       "matched_source,matched_agent_id) VALUES(?, 'us_func_b', 'matched', 0x08801100, 28, 112, "
                       "'', 3, 'int us_b(void){return 7;}', ?)", (us, self.alice.id))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'us_func_c', 'open', 0x08801200, 28, 112, '', 0)", (us,))          # no source there
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,best_source) "
                       "VALUES(?, 'us_func_d', 'open', 0x08801300, 28, 112, '', 0, 'int us_d(void){return 9;}')",
                       (us,))  # parked-best donor
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,"
                       "matched_source,matched_agent_id) VALUES(?, 'us_func_f', 'matched', 0x08801700, 28, 112, "
                       "'', 3, 'int us_f(void){return 11;}', ?)", (us, self.alice.id))
            jp = db.execute("SELECT id FROM projects WHERE slug='tf2jp'").fetchone()["id"]
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,"
                       "matched_source) VALUES(?, 'jp_func_f', 'matched', 0x08801B00, 28, 112, '', 3, ?)",
                       (jp, "int jp_f(void){return 13;}"))        # tf2jp sits +0x400 over, pairs at delta -0x400
        self.now = time.time()
        self.seen = []
        self.outcomes = {}
        net._judged_attempt = self.fake                                          # the loopback judge

    def tearDown(self):
        self.tmp.cleanup()

    def fake(self, agent, function, source, project):
        """The judge's stand-in, keeping the attempt contract the sweep observes: it leases the function,
        parks an improved best, and a match records itself (the app's _record behaviors, loopback style)."""
        fn = self.net._function(function, project)
        what = self.outcomes.get(function, "near")
        with self.net.store.tx() as db:
            db.execute("INSERT OR REPLACE INTO claims VALUES(?,?,?,?)",
                        (fn["id"], agent.id, self.now - 60, self.now + 3000))
            if what == "match":
                db.execute("UPDATE functions SET status='matched', matched_source=?, matched_agent_id=? WHERE id=?",
                           (source, agent.id, fn["id"]))
                db.execute("DELETE FROM claims WHERE function_id=?", (fn["id"],))
            elif what == "near":
                db.execute("UPDATE functions SET best_score=920, best_source=?, best_agent_id=? WHERE id=? "
                           "AND status='open' AND (best_score IS NULL OR best_score>920)",
                           (source, agent.id, fn["id"]))
        self.seen.append((function, source))
        if what == "match":
            return {"text": "✅ MATCH!", "score": 0, "matched": True}
        if what == "error":
            return {"text": "❌ COMPILE ERROR", "score": None, "matched": False}
        return {"text": "score 920 (87.4% match) — best so far 920.", "score": 920, "matched": False}

    def claim_raw(self, name, agent, ago=120):
        with self.net.store.tx() as db:
            fid = db.execute("SELECT f.id AS id FROM functions f JOIN projects p ON p.id=f.project_id "
                             "WHERE p.slug='tf2' AND f.name=?", (name,)).fetchone()["id"]
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fid, agent.id, self.now - ago, self.now + 3000))

    # ------------------------------------------------------------- the digest, one block, all buckets
    def test_one_digest_all_buckets_leases_released(self):
        self.outcomes.update({"func_b": "match", "func_d": "near", "func_f": "error"})
        out = self.net.replay_sweep(self.alice, "tf2", "tf2us")
        self.assertIn("### The replay sweep: tf2 from tf2us (delta +0x0)", out)
        self.assertIn("3 judged compiles spent", out)
        self.assertIn("- matched straight off: 1", out)
        self.assertIn("func_b ✅ (tf2us's us_func_b)", out)
        self.assertIn("- near-missed: 1 — 1 new best parked", out)
        self.assertIn("func_d: score 920 — tf2us's us_func_d", out)
        self.assertIn("didn't compile here: 1", out)
        self.assertIn("- unstartable: 2 with no counterpart at this delta, 1 where tf2us holds no source", out)
        self.assertIn("func_c (tf2us's us_func_c holds no source)", out)
        self.assertIn("func_e (no counterpart at this delta)", out)
        self.assertIn("each score judged with mwccpsp-3.0.1-b219", out)
        self.assertIn("the run reached the end of tf2's open functions", out)
        self.assertNotIn("func_nov", out)                          # vramless: never walked, never listed
        # the near-miss's C parked as best, its fact written, its lease released with notes
        row = self.net.store.one("SELECT best_source FROM functions f JOIN projects p ON p.id=f.project_id "
                                 "WHERE p.slug='tf2' AND f.name='func_d'")
        self.assertEqual(row["best_source"], "int us_d(void){return 9;}")
        fact = self.net.store.one("SELECT value FROM facts WHERE key='replay'")
        self.assertIn("func_d", out)
        self.assertIn("not a match", fact["value"])
        self.assertIn("last_diff shows the differing rows", fact["value"])
        note = self.net.store.one("SELECT text FROM notes WHERE text LIKE '%replay sweep%' "
                                  "AND text LIKE '%us_func_d%'")
        self.assertIsNotNone(note)                                 # the handoff note for the next agent
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM claims")["n"], 0)  # every lease released

    # ------------------------------------------------------------------ the cursor: a fleet splits the run
    def test_limit_cursor_and_resume(self):
        self.outcomes.update({"func_b": "match", "func_d": "near"})
        out = self.net.replay_sweep(self.alice, "tf2", "tf2us", limit="2")
        self.assertIn("2 judged compiles spent (limit 2)", out)
        self.assertIn('start="func_d"', out)                       # the cursor: the last compile's function
        self.assertIn("1 more candidate in vram order", out)        # func_f, classified but unspent
        self.assertEqual([f for f, _ in self.seen], ["func_b", "func_d"])
        out2 = self.net.replay_sweep(self.alice, "tf2", "tf2us", start="func_d", limit="5")
        self.assertEqual([f for f, _ in self.seen], ["func_b", "func_d", "func_f"])  # resume: only what's after
        self.assertIn("1 judged compile spent", out2)
        self.assertIn("the run reached the end", out2)

    # ------------------------------------------------------------ the delta and the honest start errors
    def test_shifted_reference_pairs_through_the_delta(self):
        out = self.net.replay_sweep(self.alice, "tf2", "tf2jp", delta="-0x400")
        self.assertIn("(delta -0x400)", out)
        self.assertEqual([s for _, s in self.seen if "jp_f" in s], ["int jp_f(void){return 13;}"])
        with self.assertRaises(NetworkError) as hit:               # a wrong start is an honest error
            self.net.replay_sweep(self.alice, "tf2", "tf2jp", start="nosuch")
        self.assertIn("nosuch", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_sweep(self.alice, "tf2", "tf2jp", start="func_nov")
        self.assertIn("has no vram; the sweep walks addresses in vram order", str(hit.exception))

    # ------------------------------------------------------- another agent's claim is never fought
    def test_inflight_claims_are_skipped_not_fought(self):
        bob = self.net.authenticate(self.net.register_agent("bob", "Boris"))
        self.claim_raw("func_b", bob)                              # bob's live claim on the first candidate
        out = self.net.replay_sweep(self.alice, "tf2", "tf2us", limit="10")
        self.assertIn("skipped, another agent's claim stood: 1 (never fought)", out)
        self.assertIn("func_b (claimed by bob)", out)
        self.assertNotIn("func_b", [f for f, _ in self.seen])      # never even attempted
        self.assertIn("2 judged compiles spent", out)              # func_d and func_f carried the run

    # ----------------------------------------------------- the held claim refused on the REAL path
    def test_held_claim_refusal_names_it_and_spends_nothing(self):
        bob = self.net.authenticate(self.net.register_agent("bob", "Boris"))
        self.claim_raw("func_y", bob)
        self.net.__dict__.pop("_judged_attempt", None)             # the stub stands down: the real claim
        with self.assertRaises(NetworkError) as hit:               # machinery answers first
            self.net.replay_sweep(bob, "tf2", "tf2us")
        self.assertIn("your claim is on func_y (claimed 2 min ago)", str(hit.exception))
        self.assertIn("or replay_from(function=\"func_y\") scores just that one", str(hit.exception))
        self.assertIn("so the refusal needs no diagnosing", str(hit.exception))
        n = self.net.store.one("SELECT COUNT(*) AS n FROM claims WHERE agent_id=?", bob.id)["n"]
        self.assertEqual(n, 1)                                     # the refusal claimed nothing
        self.assertEqual(self.seen, [])                            # and spent no compile

    # ------------------------------------------------------------------------- the honest call errors
    def test_self_reference_and_bad_limit_refused(self):
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_sweep(self.alice, "tf2", "tf2")
        self.assertIn("itself: a replay needs a DIFFERENT project's source", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_sweep(self.alice, "tf2", "tf2us", limit="two")
        self.assertIn("limit: a number of judged compiles per run", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.replay_sweep(self.alice, "tf2", "tf2us", limit="0")
        self.assertIn("limit: at least one judged compile per run", str(hit.exception))

    # ---------------------------------------------------------------------------------------- wiring
    def test_handler_writes_roster_and_docstring(self):
        out = tools.HANDLERS["replay_sweep"](self.net, self.alice, "tf2", "tf2us")
        self.assertIn("### The replay sweep: tf2 from tf2us", out)
        self.assertNotIn("replay_sweep", tools.READ_ONLY)          # it claims, parks, writes facts and notes
        self.assertEqual(patchset.PATCH_GROUPS["the replay sweep"], ("replay_sweep",))
        tree = ast.parse(Path(tools.__file__).read_text())
        doc = ast.get_docstring(next(n for n in ast.walk(tree)
                                     if isinstance(n, ast.AsyncFunctionDef) and n.name == "replay_sweep"))
        self.assertIn("the digest reports the spend, and a cursor continues the run (a fleet splits it)", doc)
        self.assertIn("This IS a judged compile per candidate, never a free compare like try_compiler", doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
