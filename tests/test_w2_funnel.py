"""W2 (the near-miss funnel) tests: near_misses() is the finisher queue as one read — every open
function with a banked best ranked by closeness (score over the function's own size, not raw score:
a 59 on a 50-insn function is farther than a 60 on a 100-insn one), the free ones worked top-down with
recipe:* hints riding, the walled ones in their unlock's groups (never hidden behind the free queue's
cap, their banked bests resubmit-ready, each "#NN" cross-checked like walls() does), the exact honest
tail, matched and never-banked functions left out, no side effects on repeated reads, and the wiring:
HANDLERS threads the slug, READ_ONLY membership, the roster's new group, source-level ensures, and
HANDLERS now counting 55 (the funnel needed one; W3's fleet meter later added another, 54 at the
funnel's own landing). The code under test is the app's own; only third-party imports are stubbed
(_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_w2_funnel.py   (DECOMP_SRC=<patched>/src PYTHONPATH=<patched>/src works too)"""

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

# the project's live ask-the-user state, for the funnel's wall groups: one open suggestion, one landed
# (applied), one range check in flight — the same status lines walls() renders (U4's habit).
CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
                  "suggestions": [
                      {"id": 28, "status": "open", "toolchain": "psp-gcc-1.3.1", "flags": ["-O1"],
                       "text": "the Allegrex-toolchain range"},
                      {"id": 29, "status": "applied", "toolchain": "psp-gcc-1.3.1", "flags": ["-O1"],
                       "text": "applied a while ago"}],
                  "range_checks": [
                      {"id": 47, "status": "checking", "suggestion": 28, "toolchain": "psp-gcc-1.3.1",
                       "flags": ["-O1"], "spans": [[524316, 524416]]}]})


class FunnelCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            for slug in ("tf2", "big", "plain"):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                           (slug, "P", "mips", "/tmp", CFG if slug != "plain" else json.dumps(
                               {"compiler": json.loads(CFG)["compiler"]})))
                pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (pid,))
                names = []
                if slug == "tf2":   # the ranked read: closeness beats raw score; a match and a never-banked
                    names = ["fn_a", "fn_b", "fn_c", "fn_w1", "fn_w2", "fn_w3", "fn_w4",
                             "fn_nobest", "fn_matched"]
                if slug == "big":   # the cap's honest tail: 15 free banked over FUNNEL_FREE, one walled
                    names = [f"func_f{i:02d}" for i in range(15)] + ["func_wlock"]
                for i, fn in enumerate(names):
                    db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                               "VALUES(?,?,'open',?,100,400,'',0)", (pid, fn, 0x08801000 + 16 * i))
                if slug == "tf2":
                    for fn, fin in (("fn_a", 100), ("fn_b", 100), ("fn_c", 50),
                                    ("fn_w1", 100), ("fn_w2", 100), ("fn_w3", 100), ("fn_w4", 100)):
                        db.execute("UPDATE functions SET n_insns=? WHERE project_id=? AND name=?", (fin, pid, fn))
        with net.store.tx() as db:  # the banked bests (and the two decoys)
            for slug, bests in (("tf2", {"fn_a": 120, "fn_b": 60, "fn_c": 59, "fn_w1": 80, "fn_w2": 90,
                                         "fn_w3": 70, "fn_w4": 85, "fn_matched": 0}),
                                ("big", {f"func_f{i:02d}": 10 + 10 * i for i in range(15)} |
                                 {"func_wlock": 200})):
                pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                for fn, score in bests.items():
                    att = 7 if fn in ("fn_a", "fn_w1", "func_f05") else 3
                    db.execute("UPDATE functions SET best_score=?, best_source='void parked(void){}', attempts=? "
                               "WHERE project_id=? AND name=?", (score, att, pid, fn))
            db.execute("UPDATE functions SET status='matched', best_source='void m(void){}' "
                       "WHERE name='fn_matched'")   # a match's 0 never rides a queue
        self._wall = lambda fn, kind, why, unlock: net.mark_wall(self.alice, "tf2", fn, kind, why, unlock)
        self._wall("fn_w1", "toolchain", "needs the Allegrex ext/ins emitter", "suggestion #28")
        self._wall("fn_w2", "range", "the checking range must cover it first", "range check #47")
        self._wall("fn_w3", "toolchain", "same emitter story on an applied range", "suggestion #29")
        self._wall("fn_w4", "regalloc", "legacy wall recorded before unlocks", "")           # no unlock
        net.set_fact(self.alice, "tf2", "fn_b", "recipe:loop-unroll", "u32 loop counter in $v0")
        net.mark_wall(self.alice, "big", "func_wlock", "toolchain",
                      "needs the Allegrex ext/ins emitter", "suggestion #28")

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the queue

    def test_ranking_is_closeness_not_raw_score(self):
        out = self.net.near_misses("tf2")
        b, c, a = out.index("fn_b"), out.index("fn_c"), out.index("fn_a")
        self.assertLess(b, c)  # fn_c's raw 59 beats fn_b's 60: closeness (score over the function's own
        self.assertLess(c, a)  # size) ranks first, not the raw score
        self.assertIn("fn_b: best 60, 99.4% close (3 attempts)", out)
        self.assertIn("fn_c: best 59, 98.8% close (3 attempts)", out)
        self.assertIn("fn_a: best 120, 98.8% close (7 attempts)", out)
        self.assertIn("the finisher queue, top-down", out)

    def test_only_open_banked_bests_listed(self):
        out = self.net.near_misses("tf2")
        self.assertIn("(3 free, 4 walled)", out)        # fn_a, fn_b, fn_c free; fn_w1..w4 walled
        self.assertIn("7 open function(s) with a banked best", out)
        self.assertNotIn("fn_nobest", out)             # never banked: no funnel row (it still has claims etc.)
        self.assertNotIn("fn_matched", out)             # a 0 is a match, not a near miss

    def test_recipe_hints_ride_rows(self):
        out = self.net.near_misses("tf2")
        self.assertIn('fn_b: best 60, 99.4% close (3 attempts); recipe:loop-unroll: '
                      'u32 loop counter in $v0 — get_function("fn_b")', out)   # the hint rides fn_b's row
        lone = [ln for ln in out.splitlines() if ln.startswith("- fn_") and "recipe:" in ln]
        self.assertEqual(lone, ['- fn_b: best 60, 99.4% close (3 attempts); recipe:loop-unroll: '
                                'u32 loop counter in $v0 — get_function("fn_b")'])   # only fn_b got one

    def test_walled_groups_carry_unlock_state_like_walls(self):
        out = self.net.near_misses("tf2")
        self.assertIn("suggestion #28", out)
        self.assertIn("suggestion #28 is open: the user applies or dismisses it", out)   # fn_w1's group
        self.assertIn("range check #47 is in flight", out)                               # fn_w2's group
        self.assertIn("the unlock LANDED", out)                                          # fn_w3 on applied #29
        self.assertIn("(no unlock named yet)", out)                                      # fn_w4's old-style wall
        self.assertIn("resubmit verbatim when it lands", out)
        self.assertIn("resubmits verbatim when the unlock lands", out)

    def test_cap_tail_exact_and_no_wall_hidden_behind_it(self):
        out = self.net.near_misses("big")
        self.assertIn("(15 free, 1 walled)", out)
        self.assertIn("and 3 more free beyond the first 12", out)
        self.assertIn("closest next: func_f12", out)
        self.assertNotIn("func_f13", out)               # cut free rows leave the board (the tail counts them)
        self.assertIn("func_wlock", out)                # the cap cuts only free rows: the walled one shows
        self.assertIn("suggestion #28", out)

    def test_empty_project_says_what_fills_it(self):
        out = self.net.near_misses("plain")
        self.assertIn("No near misses in plain", out)
        self.assertIn("compile_and_diff", out)
        self.assertIn("best_score", out)

    def test_reads_change_nothing(self):
        def fingerprint():
            with self.net.store.tx() as db:
                tables = [r["name"] for r in db.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
                return {t: db.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in tables}
        before = fingerprint()
        first = self.net.near_misses("tf2")
        second = self.net.near_misses("tf2")
        self.assertEqual(first, second)                 # a read is deterministic: two funnel reads agree
        self.assertEqual(before, fingerprint())         # and a read writes nothing anywhere

    # ------------------------------------------------------------------ the wiring

    def test_handler_roster_and_source(self):
        out = self.net.near_misses("tf2")
        self.assertEqual(tools.HANDLERS["near_misses"](self.net, self.alice, "tf2"), out)  # threads the slug
        self.assertIn("near_misses", tools.READ_ONLY)
        self.assertEqual(len(tools.HANDLERS), 57)       # W2 adds the one tool the funnel needs;
        # W3's fleet meter later made the surface 55
        self.assertEqual(patchset.PATCH_GROUPS["the near-miss funnel"], ("near_misses",))
        full = patchset.patch_line(patchset.ALL_TOOLS)  # the roster line gains its group, at rest's end
        self.assertIn("the near-miss funnel (near_misses)", full)
        self.assertTrue(full.endswith("present."))
        net_src = Path(decompnet.__file__).parent / "network.py"
        src = net_src.read_text(encoding="utf-8")
        self.assertIn("FUNNEL_FREE = 12", src)          # the cap is a named constant with its honest tail
        self.assertIn("def near_misses", src)
        tools_src = (Path(decompnet.__file__).parent / "app" / "tools.py").read_text(encoding="utf-8")
        self.assertIn("async def near_misses", tools_src)
        self.assertIn("finisher queue as one read", tools_src)      # the docstring says what the tool is


if __name__ == "__main__":
    unittest.main(verbosity=2)
