"""W9 (the compiled-once guard) tests: a judged slot's answer is answerable forever - verbatim
resubmits (a worker's own ritual, a newcomer's copy of a tried spelling) return the stored score
with an "already tried verbatim (attempt #N)" head, the lease renewed exactly as a real compile
renews it, nothing built and no attempt row (the move-on count stands still); the invalidation is
the app's own judge signals (a 'compiler' event for the project that postdates the stored
attempt, the judge-changed fact, a moved context version) and the room-reported rows never answer
(another copy's judge scored them). The wiring: no new tools, HANDLERS still 55, PATCH_GROUPS
still 14, and source-level ensures. The code under test is the app's own; only third-party imports
are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_w9_guard.py"""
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
SRC = "void CE54(void){}"


class _Fail:
    """A compile result for the it-must-compile-as-today checks: the suite never builds anything."""
    ok = False
    obj = None
    log = "stubbed: the toolchain never runs in tests"


class _Boom:
    def __call__(self, *args, **kwargs):
        raise AssertionError("the compiler ran for a question the ledger already held")


class GuardCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice_token = net.register_agent("alice", "Boris")
        self.alice = net.authenticate(self.alice_token)
        self.bob = net.authenticate(net.register_agent("bob", "Boris"))
        self.t = time.time()
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            self.pid = pid
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm) "
                       "VALUES(?, 'CE54','open',?,28,112,'')", (pid, 0x0880CE54))
        self.fn = net._function("CE54", "tf2")
        net._compile = _Boom()

    def tearDown(self):
        self.tmp.cleanup()

    def _seed(self, agent, source, score, at, version=1, via=None, name="CE54"):
        """One stored attempt, straight into the ledger the way the fixture suites record app state."""
        with self.net.store.tx() as db:
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,via,created_at) "
                       "VALUES((SELECT id FROM functions WHERE project_id=? AND name=?),?,?,?,?,?,?,?)",
                       (self.pid, name, agent.id, score, score is not None, version, source, via, at))

    def _fresh_rows(self):
        return self.net.store.one("SELECT COUNT(*) AS n FROM attempts WHERE created_at > ?", self.t)["n"]

    def _scratch(self):
        self.net._compile = lambda *a, **k: _Fail()

    # ------------------------------------------------------------- the short-circuit

    def test_verbatim_resubmit_answers_from_the_ledger(self):
        self._seed(self.alice, "int older;", 27, self.t - 1000)
        self._seed(self.alice, SRC, 40, self.t - 500)
        res = self.net.attempt(self.alice, "CE54", SRC)
        self.assertTrue(res.get("repeat"))
        self.assertEqual(res["score"], 40)
        self.assertIn("🔁 ALREADY TRIED VERBATIM (attempt #2 of this function's ledger): you submitted", res["text"])
        self.assertIn("the judge scored it 40", res["text"])
        self.assertIn("no slot spent, the move-on count stands still", res["text"])
        self.assertIn("last_diff still shows the full diff of your own last real compile", res["text"])
        self.assertEqual(self._fresh_rows(), 0)                       # nothing recorded: no slot spent
        self.assertEqual(self.fn["attempts"], 0)                     # and the deck's count stands still
        net = Network(Path(self.tmp.name) / "t.db")                   # a restart wipes the memory cache; the
        net._compile = _Boom()                                       # ledger still answers (the whole point)
        again = net.attempt(net.authenticate(self.alice_token), "CE54", SRC)
        self.assertTrue(again.get("repeat")); self.assertEqual(again["score"], 40)

    def test_indentation_changes_nothing_neither_does_the_worker(self):
        self._seed(self.alice, SRC, 40, self.t - 400)
        with self.net.store.tx() as db:   # alice walked away; her lease died long ago
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "VALUES(?,?,?,?)", (self.fn["id"], self.alice.id, self.t - 4000, self.t - 2000))
        res = self.net.attempt(self.bob, "CE54", "  void CE54(void){}\n")   # bob's, indented aside
        self.assertTrue(res.get("repeat"))
        self.assertIn("attempt #1 of this function's ledger): alice submitted this exact source", res["text"])
        self.assertEqual(self._fresh_rows(), 0)
        row = self.net.store.one("SELECT c.expires_at AS e, a.name AS n FROM claims c "
                                  "JOIN agents a ON a.id=agent_id WHERE c.function_id=?", self.fn["id"])
        self.assertEqual(row["n"], "bob")                             # the newcomer holds the claim, its lease
        self.assertGreaterEqual(row["e"], time.time() + self.net.claim_ttl - 5)  # renewed like a real compile

    def test_lease_renewal_matches_a_real_compile(self):
        self._seed(self.alice, SRC, 40, self.t - 500)
        with self.net.store.tx() as db:   # a nearly-dead lease: the repeat must push it back out
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) "
                       "VALUES(?,?,?,?)", (self.fn["id"], self.alice.id, self.t - 1790, time.time() + 4))
        before = self.net.store.one("SELECT expires_at FROM claims WHERE function_id=?", self.fn["id"])["expires_at"]
        res = self.net.attempt(self.alice, "CE54", SRC)
        self.assertTrue(res.get("repeat"))                          # answered, not built
        after = self.net.store.one("SELECT expires_at FROM claims WHERE function_id=?", self.fn["id"])["expires_at"]
        self.assertGreater(after, before + self.net.claim_ttl - 30)  # the claim block ran first: full ttl again

    # ------------------------------------------------------------- the invalidation

    def test_judge_changed_since_the_attempt_compiles_as_today(self):
        self._seed(self.alice, SRC, 40, self.t - 500)
        with self.net.store.tx() as db:   # E2's signal: a judge move the app recorded, after the stored row
            db.execute("INSERT INTO events(project_id,agent_id,kind,detail,created_at) "
                       "VALUES(?,NULL,'compiler','psp-gcc for the range',?)", (self.pid, self.t - 100))
        self._scratch()
        res = self.net.attempt(self.alice, "CE54", SRC)
        self.assertFalse(res.get("repeat"))
        self.assertIn("COMPILE ERROR", res["text"])                 # the compile path ran: a slot was spent
        self.assertEqual(self._fresh_rows(), 1)

    def test_judge_changed_marker_compiles_as_today(self):
        self._seed(self.alice, SRC, 40, self.t - 500)
        with self.net.store.tx() as db:   # the fact on the function: its banked answers are the old judge's
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                       "VALUES(?, 'judge-changed', 'judge changed: was mwcc, now gcc', NULL, ?)", (self.fn["id"], self.t - 50))
        self._scratch()
        res = self.net.attempt(self.alice, "CE54", SRC)
        self.assertIn("COMPILE ERROR", res["text"])
        self.assertEqual(self._fresh_rows(), 1)

    def test_moved_context_and_room_rows_never_answer(self):
        self._seed(self.alice, SRC, 40, self.t - 600, version=0)     # judged against an older context.h
        self._seed(self.bob, SRC, 40, self.t - 500, via="room")     # another copy's judge scored it
        self._seed(self.alice, SRC, None, self.t - 400)             # a compile error: no score to return
        self._scratch()
        res = self.net.attempt(self.alice, "CE54", SRC)
        self.assertFalse(res.get("repeat"))
        self.assertIn("COMPILE ERROR", res["text"])                  # nothing above may answer for this one
        self.assertEqual(self._fresh_rows(), 1)

    def test_walled_repeats_say_what_was_actually_spent(self):
        self._seed(self.alice, SRC, 40, self.t - 500)
        with self.net.store.tx() as db:   # W9's honest wording: a repeat spent nothing on the walled function
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                       "VALUES(?, 'wall', 'stack walk needed', ?, ?)", (self.fn["id"], self.alice.id, self.t - 300))
        res = self.net.attempt(self.alice, "CE54", SRC)
        self.assertTrue(res.get("repeat"))
        self.assertIn("(nothing spent: a verbatim repeat of a walled function)", res["text"])
        self.assertNotIn("scored compile spent on a walled function", res["text"])
        self.assertEqual(self._fresh_rows(), 0)

    # ------------------------------------------------------------- wiring: no new tools

    def test_no_new_tools_roster_and_source_ensure(self):
        self.assertEqual(len(tools.HANDLERS), 57)                     # the guard adds no tool (55 here; W8's
        # deep permuter and W10's export meter later made the surface 57); the guard is the
        self.assertNotIn("ledger_repeat_of", tools.HANDLERS)         # compile path answering from its rows
        self.assertEqual(len(patchset.PATCH_GROUPS), 16)  # 14 here; W8's "the deep permuter" and W10's "the export meter" made it 16
        self.assertFalse([g for g in patchset.PATCH_GROUPS if "guard" in g])
        full = patchset.patch_line(patchset.ALL_TOOLS)
        self.assertTrue(full.endswith("present."))                   # the roster line is exactly as W3 left it
        net_src = (Path(decompnet.__file__).parent / "network.py").read_text(encoding="utf-8")
        self.assertIn("def ledger_repeat_of", net_src)
        self.assertIn("ALREADY TRIED VERBATIM", net_src)             # the head names itself
        self.assertIn("e.kind='compiler' AND e.created_at > a.created_at", net_src)  # the judge signal is the
        self.assertIn("a.via<>'room'", net_src)                      # event stream's; room bests never vouch
        self.assertIn("nothing spent: a verbatim repeat of a walled function", net_src)  # honest walled repeats
        self.assertIn("claim block above exactly as a real compile would renew it", net_src)  # the lease is real
        self.assertIn("one compile per question", net_src)                                 # the guard's own law


if __name__ == "__main__":
    unittest.main(verbosity=2)
