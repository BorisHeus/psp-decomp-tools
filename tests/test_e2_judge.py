"""E2 (judge transparency) tests: judge_info (attribution preflight), the judged-with tail on scored
non-matches, judge-changed facts (created by the engine when attribution changes, cleared by the next scored
compile of that function), and RangeChecks.active. The code under test is the app's own; only third-party
imports are stubbed (_stubs for decompnet's chain, mcp/anyio stubs for tools' HANDLERS wiring).

Run: python3 test_e2_judge.py"""
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)

# tools.py imports the mcp server package and anyio at module level only to define build_mcp; stub both so
# HANDLERS and READ_ONLY are importable in the sandbox (the decorator bodies never run without build_mcp)
for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                    ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                    ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)

from decompnet.app.engine.compilers import CompilerMixin  # noqa: E402
from decompnet.app.rangecheck import RangeChecks  # noqa: E402
from decompnet.network import Network  # noqa: E402

COMPILER_A = {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}
RANGE_B = {"start": 0x0880CE00, "end": 0x0880CF00, "toolchain": "psp-gcc-1.3.1", "flags": ["-O2", "-G0"]}
RANGE_D = {"start": 0x0880C200, "end": 0x0880C300, "toolchain": "psp-gcc-1.3.1", "flags": ["-O2", "-G0"]}
BASE_CFG = {"compiler": COMPILER_A}


class JudgeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = net = Network(Path(self.tmp.name) / "t.db")
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                       ("tf2", "TF2", "mips", "/tmp", json.dumps(BASE_CFG)))
            proj = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            self.proj_id = proj
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (proj,))
            # vrams let attribution apply: CE54/done_fn inside range B's span, C24C outside it
            for name, status, vram in (("CE54", "open", 0x0880CE54), ("C24C", "open", 0x0880C24C),
                                      ("empty_fn", "open", 0x0880CEA0), ("done_fn", "matched", 0x0880CE90)):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,?,?,28,112,'',3)", (proj, name, status, vram))
            db.execute("UPDATE functions SET matched_source='int M(){return 0;}', matched_at=? WHERE name='done_fn'",
                       (time.time(),))
        self.proj = net.store.one("SELECT * FROM projects WHERE slug='tf2'")

    def tearDown(self):
        self.tmp.cleanup()

    def _set_cfg(self, cfg):
        with self.net.store.tx() as db:
            db.execute("UPDATE projects SET config=? WHERE id=?", (json.dumps(cfg), self.proj_id))

    def _fact(self, name, key):
        return self.net.store.one("SELECT k.value FROM facts k JOIN functions f ON f.id=k.function_id "
                                  "WHERE f.name=? AND k.key=?", name, key)

    # ------------------------------------------------------------------ judge_info

    def test_judge_info_default_attribution(self):
        out = self.net.judge_info("tf2", "CE54")
        self.assertIn("### Judge of CE54", out)
        self.assertIn("mwccpsp-3.0.1-b219 -O3 -sdatathreshold 0", out)
        self.assertIn("the project's default attribution (no applied range covers it)", out)
        self.assertIn("try_compiler only COMPARES", out)
        self.assertIn("suggest(compiler=", out)
        self.assertIn("nothing is in flight or stale", out)   # nothing applies to it yet

    def test_judge_info_range_checks_suggestions_and_stale_marker(self):
        cfg = {**BASE_CFG, "compiler_ranges": [RANGE_B],
               "range_checks": [{"id": 1, "status": "checking", "toolchain": "psp-gcc-1.3.1",
                                 "flags": ["-O2", "-G0"], "spans": [[0x0880CE00, 0x0880CF00]], "t": 100}],
               "suggestions": [{"id": 1, "status": "open", "toolchain": "psp-gcc-1.3.1", "flags": ["-O2", "-G0"],
                                "ranges": [[0x0880CE00, 0x0880CF00]], "text": "GCC built this span", "agents": [],
                                "check": ""}]}
        self._set_cfg(cfg)
        fn = self.net._function("CE54", "tf2")
        with self.net.store.tx() as db:
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,NULL,?)",
                       (fn["id"], "judge-changed", "judge changed: was mwccpsp-3.0.1-b219, now psp-gcc-1.3.1",
                        time.time()))
        out = self.net.judge_info("tf2", "CE54")
        self.assertIn("its applied range 0x880CE00-0x880CF00", out)
        self.assertIn("built and scored with psp-gcc-1.3.1 -O2 -G0", out)
        self.assertIn("range check #1 is weighing psp-gcc-1.3.1 -O2 -G0", out)
        self.assertIn("(checking, weighing since", out)  # J11: the age and banked verdicts ride the row
        self.assertIn("): apply nothing yet", out)
        self.assertIn("open suggestion: psp-gcc-1.3.1 -O2 -G0 0x880CE00-0x880CF00: GCC built this span", out)
        self.assertIn("the user applies or dismisses it in the app", out)
        self.assertIn("❗ judge changed: was mwccpsp-3.0.1-b219, now psp-gcc-1.3.1", out)
        self.assertIn("history() re-anchors", out)
        # a function the span doesn't cover sees none of it
        out2 = self.net.judge_info("tf2", "C24C")
        self.assertIn("the project's default attribution", out2)
        self.assertIn("nothing is in flight or stale", out2)

    # ------------------------------------------------------------------ judge tail on scored compiles

    def test_attempt_appends_judged_with_tail(self):
        net = self.net
        net._judged_attempt = lambda agent, function, source, project: {
            "text": "score 920 (87.4% match) — best so far 920.", "score": 920, "matched": False}
        out = net.attempt(self.alice, "CE54", "int f() {}", "tf2")
        self.assertIn("score 920", out["text"])
        self.assertIn("judged with mwccpsp-3.0.1-b219 -O3 -sdatathreshold 0", out["text"])
        self.assertIn("(the project's default attribution", out["text"])
        self.assertIn("judge_info explains", out["text"])        # points at the full read
        # with an applied range the tail says so
        self._set_cfg({**BASE_CFG, "compiler_ranges": [RANGE_B]})
        out = net.attempt(self.alice, "CE54", "int f() {}", "tf2")
        self.assertIn("judged with psp-gcc-1.3.1 -O2 -G0 (its applied range", out["text"])
        # wall prefix still leads, tail still rides
        net.mark_wall(self.alice, "tf2", "CE54", "regalloc", "single-residual regalloc")
        out = net.attempt(self.alice, "CE54", "int f() {}", "tf2")
        self.assertTrue(out["text"].startswith("❗ WALL"), out["text"][:80])
        self.assertIn("judged with", out["text"])
        self.assertLess(out["text"].index("❗ WALL"), out["text"].index("judged with"))
        # matches and compile errors ride nothing
        net._judged_attempt = lambda a, f, s, p: {"text": "✅ MATCH!", "score": 0, "matched": True}
        self.assertNotIn("judged with", net.attempt(self.alice, "CE54", "int h() {}", "tf2")["text"])
        net._judged_attempt = lambda a, f, s, p: {"text": "❌ COMPILE ERROR", "score": None, "matched": False}
        self.assertNotIn("judged with", net.attempt(self.alice, "CE54", "int i() {}", "tf2")["text"])

    def test_scored_compile_clears_judge_changed_keeps_wall(self):
        net = self.net
        net.mark_wall(self.alice, "tf2", "CE54", "regalloc", "single-residual regalloc")
        fn = net._function("CE54", "tf2")
        with net.store.tx() as db:
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,NULL,?)",
                       (fn["id"], "judge-changed", "judge changed: was mwccpsp, now psp-gcc", time.time()))
        net._judged_attempt = lambda a, f, s, p: {"text": "score 1180 — best so far 1180.", "score": 1180,
                                                  "matched": False}
        out = net.attempt(self.alice, "CE54", "int f() {}", "tf2")
        self.assertIn("score 1180", out["text"])
        self.assertIsNone(self._fact("CE54", "judge-changed"))    # the compile WAS the re-verification
        self.assertIsNotNone(self._fact("CE54", "wall"))          # walls live until their unlock, not a compile
        self.assertIn("❗ WALL", net.get_function("CE54", "tf2"))
        self.assertIn("wall:", net.facts("tf2", "CE54"))
        self.assertNotIn("judge-changed", net.facts("tf2", "CE54"))
        # a matched function's marker survives a scratch compile: matched, it judges nothing new
        dn = net._function("done_fn", "tf2")
        with net.store.tx() as db:
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,NULL,?)",
                       (dn["id"], "judge-changed", "judge changed: was mwccpsp, now psp-gcc", time.time()))
        out = net.attempt(self.alice, "done_fn", "int m() {}", "tf2")
        self.assertIn("judged with", out["text"])
        self.assertIsNotNone(self._fact("done_fn", "judge-changed"))
        # compile errors clear nothing either
        net._judged_attempt = lambda a, f, s, p: {"text": "❌ COMPILE ERROR", "score": None, "matched": False}
        net.attempt(self.alice, "done_fn", "int m() {}", "tf2")
        self.assertIsNotNone(self._fact("done_fn", "judge-changed"))

    # ------------------------------------------------------------------ engine: judge-changed on attribution change

    def _seed_bests(self):
        with self.net.store.tx() as db:
            db.execute("UPDATE functions SET best_source='int F(){return 0;}', best_agent_id=? WHERE name='CE54'",
                       (self.alice.id,))
            db.execute("UPDATE functions SET best_source='int G(){return 0;}', best_agent_id=? WHERE name='C24C'",
                       (self.alice.id,))
            # empty_fn stays best_source NULL: in span and open, but nothing banked -> never marked

    def test_mark_judge_change_marks_only_changed_banked_open(self):
        self._seed_bests()
        fake = type("Fake", (object,), {"store": self.net.store})()
        cfg = {**BASE_CFG, "compiler_ranges": [RANGE_B]}
        marked = CompilerMixin._mark_judge_change(fake, self.proj, [[RANGE_B["start"], RANGE_B["end"]]], [],
                                                  cfg)
        self.assertEqual(marked, ["CE54"])   # C24C outside the span; done_fn matched; empty_fn banked nothing
        fact = self._fact("CE54", "judge-changed")
        self.assertIsNotNone(fact)
        self.assertIn("judge changed: was mwccpsp-3.0.1-b219 -O3 -sdatathreshold 0, now psp-gcc-1.3.1 -O2 -G0",
                       fact["value"])
        self.assertIn("judged with the old one", fact["value"])
        row = self.net.store.one("SELECT a.name AS n FROM facts k LEFT JOIN agents a ON a.id=k.agent_id "
                                 "JOIN functions f ON f.id=k.function_id WHERE f.name='CE54' AND k.key=?",
                                 "judge-changed")
        self.assertIsNone(row["n"])         # system fact: no agent attached, no one to blame

    def test_mark_judge_change_idempotent_and_skips_equal(self):
        self._seed_bests()
        fake = type("Fake", (object,), {"store": self.net.store})()
        spans = [[RANGE_B["start"], RANGE_B["end"]]]
        cfg = {**BASE_CFG, "compiler_ranges": [RANGE_B]}
        first = CompilerMixin._mark_judge_change(fake, self.proj, spans, [], cfg)
        self.assertEqual(first, ["CE54"])
        # re-running with the change already in `before` (double-apply): attribution equal, nothing new
        again = CompilerMixin._mark_judge_change(fake, self.proj, spans, [RANGE_B], cfg)
        self.assertEqual(again, [])
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM facts WHERE key='judge-changed'")["n"], 1)
        # removal (toolchain=None path): before held the range, cfg drops it: marked again, value upserted
        third = CompilerMixin._mark_judge_change(fake, self.proj, spans, [RANGE_B, RANGE_D], BASE_CFG)
        self.assertEqual(third, ["CE54"])
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM facts WHERE key='judge-changed'")["n"], 1)
        self.assertIn("now mwccpsp-3.0.1-b219 -O3 -sdatathreshold 0", self._fact("CE54", "judge-changed")["value"])
        # a span nobody banked touches: nothing
        self.assertEqual(CompilerMixin._mark_judge_change(fake, self.proj, [[0x00100000, 0x00200000]], [],
                                                           cfg), [])

    # ------------------------------------------------------------------ RangeChecks.active

    def test_rangechecks_active_lists_open_sorted_and_copies(self):
        cfg = {"range_checks": [
            {"id": 2, "status": "checking", "t": 200, "spans": [[5, 9]], "toolchain": "x", "flags": ["-O2"]},
            {"id": 1, "status": "waiting", "t": 100, "spans": [[1, 4]], "toolchain": "x", "flags": ["-O1"]},
            {"id": 3, "status": "confirmed", "t": 50, "spans": [[7, 8]], "toolchain": "x", "flags": []},
            {"id": 4, "status": "checking", "t": 50, "spans": [[10, 12]], "toolchain": "y", "flags": []},
        ]}
        fake_net = type("N", (), {"cfg": staticmethod(lambda proj: cfg), "store": self.net.store})()
        checks = RangeChecks(fake_net).active(self.proj)
        self.assertEqual([c["id"] for c in checks], [4, 1, 2])    # oldest-started first, open ones only
        checks[0]["status"] = "mutated"
        self.assertEqual(cfg["range_checks"][3]["status"], "checking")   # copies, not the shared settings

    # ------------------------------------------------------------------ tools wiring

    def test_judge_info_is_a_registered_read_only_tool(self):
        from decompnet.app import tools
        self.assertIn("judge_info", tools.HANDLERS)
        self.assertIn("judge_info", tools.READ_ONLY)
        calls = []

        class FakeNet:
            def judge_info(self, slug, function):
                calls.append((slug, function))
                return f"judge of {function}"
        out = tools.HANDLERS["judge_info"](FakeNet(), None, "tf2", "CE54")
        self.assertEqual(out, "judge of CE54")
        self.assertEqual(calls, [("tf2", "CE54")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
