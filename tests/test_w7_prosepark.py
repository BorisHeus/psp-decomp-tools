#!/usr/bin/env python3
"""W7 (the prose-park detector) tests: d4-4's registry gap — functions parked only in note prose
kept being re-handed by the queue, because for the app parking is a WALL FACT and the prose lived
nowhere it could read. The detector is honest at both ends: the count comes from the app's OWN
stored attempts column (never note-prose parsing), HEAVY_ATTEMPTS (30) is the working floor, and
the result is a WARNING plus a LISTING, never a silent exclusion — the function stays open, the
hands-free queue keeps handing it (P1's rule: only a wall parks), and a finisher claiming by name
is never blocked. The brief of a heavily-attempted unwalled function carries the gate-compile-
once-then-mark_wall-or-improve line (via Network.park_warning), and nothing_to_claim lists such
functions as self-park candidates with their attempt counts, walled, claimed and held ones excluded.
No new tools; the surface and roster unchanged.

Run: python3 tests/test_w7_prosepark.py"""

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
from decompnet.network import HEAVY_ATTEMPTS, Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
FUNCS = (("F0", 0, "open"), ("F29", 29, "open"), ("F30", 30, "open"), ("F31", 31, "open"),
         ("F_WALL", 30, "open"), ("F_CLAIM", 30, "open"), ("F_MATCH", 30, "matched"), ("F_HELD", 30, "open"))


class ParkCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = Network(Path(self.tmp.name) / "t.db")
        self.alice = self.net.authenticate(self.net.register_agent("alice", "Boris"))
        # bob holds nothing: the claim tests need a free agent (alice's F_CLAIM lease blocks hers)
        self.bob = self.net.authenticate(self.net.register_agent("bob", "Boris"))
        with self.net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
            for name, attempts, status in FUNCS:
                db.execute("INSERT INTO functions(project_id,name,status,n_insns,size,asm,attempts) "
                           "VALUES(?, ?, ?, 10, 40, '', ?)", (pid, name, status, attempts))
            db.execute("UPDATE functions SET matched_source='void m(void){}', best_source='void f30(void){}' "
                       "WHERE project_id=? AND name='F_MATCH'", (pid,))
            db.execute("INSERT INTO facts(function_id,key,value) SELECT id,'wall','range: needs the overlay' "
                       "FROM functions WHERE project_id=? AND name='F_WALL'", (pid,))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "SELECT id, ?, 0, 9999999999 FROM functions WHERE project_id=? AND name='F_CLAIM'",
                       (self.alice.id, pid))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "SELECT id, ?, 0, 9999999999 FROM functions WHERE project_id=? AND name='F_HELD'",
                       (self.alice.id, pid))
        self.pid = pid

    def fn(self, name):
        return self.net.store.one("SELECT * FROM functions WHERE project_id=? AND name=?", self.pid, name)

    def proj(self):
        return self.net.store.one("SELECT * FROM projects WHERE id=?", self.pid)

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- park_warning itself

    def test_fresh_and_below_floor_stay_silent(self):
        self.assertEqual(HEAVY_ATTEMPTS, 30)
        self.assertEqual(self.net.park_warning(self.fn("F0")), "")
        self.assertEqual(self.net.park_warning(self.fn("F29")), "")

    def test_floor_carries_the_honest_warning(self):
        out = self.net.park_warning(self.fn("F30"))
        self.assertIn("heavily attempted: 30 stored attempts and no wall fact on record", out)
        self.assertIn("Gate-compile once", out)
        self.assertIn("mark_wall", out)

    def test_wall_matched_and_claimed_shapes(self):
        # a wall fact closes the gap the honest way: the function is parked, nothing nags it
        self.assertEqual(self.net.park_warning(self.fn("F_WALL")), "")
        self.assertEqual(self.net.park_warning(self.fn("F_MATCH")), "")
        # a claimed function can still be heavily attempted: the warning rides its brief too
        self.assertIn("heavily attempted: 30 stored attempts", self.net.park_warning(self.fn("F_CLAIM")))

    # ------------------------------------------------------------- the brief carries it

    def test_claim_brief_carries_the_warning(self):
        out = self.net.claim(self.bob, "tf2", "F30", "easiest")
        self.assertIn("heavily attempted: 30 stored attempts and no wall fact on record", out)
        self.assertIn("Gate-compile once", out)

    def test_claim_brief_stays_silent_below_the_floor(self):
        out = self.net.claim(self.bob, "tf2", "F29", "easiest")
        self.assertNotIn("heavily attempted", out)
        self.assertNotIn("self-park", out)

    # ------------------------------------------------------------- nothing_to_claim lists them

    def test_nothing_to_claim_lists_self_park_candidates_honestly(self):
        out = self.net.nothing_to_claim(self.alice, self.proj())
        cand = next(l for l in out.split("\n") if "self-park candidates" in l)
        self.assertIn("F31 (31 attempts)", cand)  # attempts DESC first
        self.assertIn("F30 (30 attempts)", cand)
        self.assertIn("Claim one by name only if you mean to finish it.", cand)
        # walled, claimed and held ones are NOT candidates (the walled one sits in the parked listing instead)
        for bad in ("F_WALL", "F_CLAIM", "F_HELD", "F29", "F0", "F_MATCH"):
            self.assertNotIn(bad, cand)

    def test_nothing_to_claim_silent_with_no_candidates(self):
        with self.net.store.tx() as db:
            db.execute("UPDATE functions SET attempts=5 WHERE project_id=? AND status='open'", (self.pid,))
        out = self.net.nothing_to_claim(self.alice, self.proj())
        self.assertNotIn("self-park candidates", out)

    # ------------------------------------------------------------- wiring and roster

    def test_wiring_tokens_and_roster(self):
        text = (Path(decompnet.__file__).parent / "network.py").read_text()
        for token in ("HEAVY_ATTEMPTS = 30",
                      "def park_warning(self, fn) -> str:",
                      "key='wall'",
                      'if fn["status"] != "matched" and (park := self.park_warning(fn)):',
                      "AND f.attempts >= ?",
                      "AND f.id NOT IN (SELECT function_id FROM claims) ",
                      "AND f.id NOT IN (SELECT function_id FROM facts WHERE key='wall') "):
            self.assertIn(token, text)
        # one warning + one listing, nothing else: the def plus exactly one call site
        self.assertEqual(text.count("park_warning"), 2)
        self.assertEqual((len(tools.HANDLERS), len(patchset.PATCH_GROUPS)), (57, 16))  # W8 and W10 moved both

    def test_no_new_tools(self):
        self.assertEqual(len(tools.HANDLERS), 57)  # W8 made it 56, W10's export meter 57


if __name__ == "__main__":
    unittest.main(verbosity=0)
