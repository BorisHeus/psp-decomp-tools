"""E1 (tool-side memory) tests: facts, walls, the attempt ledger, and the wall warning, against the real
Network/store code. Third-party imports (httpx, capstone, pyelftools, rabbitizer) are stubbed by _stubs, which
is the only concession to the sandbox: the code under test is the app's own.

Run: python3 test_e1_memory.py"""
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import _stubs  # noqa: F401  (installs the third-party stubs before decompnet imports)

from decompnet import scoring  # noqa: E402
from decompnet.app.engine.compilers import CompilerMixin  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})


class MemoryCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                       ("tf2", "TF2", "mips", "/tmp", CFG))
            proj = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (proj,))
            for name, status in (("CE54", "open"), ("C24C", "open"), ("empty_fn", "open"), ("done_fn", "matched")):
                db.execute("INSERT INTO functions(project_id,name,status,n_insns,size,asm,attempts) "
                           "VALUES(?,?,?,28,112,'',3)", (proj, name, status))
            db.execute("UPDATE functions SET matched_source='int M(){return 0;}', matched_at=? WHERE name='done_fn'",
                       (time.time(),))
        # the brief disassembles asm through capstone; with the stub, keep it out of the way of the wall check
        scoring.compact_asm = lambda text, **kw: (text or "")[-6:]
        self._real_compact = None

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ walls

    def test_mark_wall_marked_briefed_and_cleared(self):
        out = self.net.mark_wall(self.alice, "tf2", "CE54", "range",
                                 "the judge compiles this range with MWCC whose frame mismatches the ROM's psp-gcc "
                                 "style", "range suggestion #47 applying psp-gcc-1.3.1 -O2 -G0")
        self.assertIn("Walled", out)
        self.assertIn("resolved=true", out)   # the return text names the only way out
        wall = self.net.wall_line(self.net._function("CE54", "tf2"))
        self.assertIn("❗ WALL", wall)
        self.assertIn("range:", wall)
        self.assertIn("unlock:", wall)
        self.assertEqual(self.net.wall_line(self.net._function("C24C", "tf2")), "")  # no wall by default

        brief = self.net.get_function("CE54", "tf2")         # briefs carry it (VIEW header == get_function)
        self.assertIn("❗ WALL", brief)
        self.assertIn("range suggestion #47", brief)

        facts_text = self.net.facts("tf2", "CE54")
        self.assertIn("wall:", facts_text)
        self.assertIn("range:", facts_text)
        self.assertIn("(by alice", facts_text)

        # next agent sees the same wall under a different spelling of the name
        facts2 = self.net.facts("tf2", function="CE54")
        self.assertIn("wall:", facts2)

        cleared = self.net.mark_wall(self.alice, "tf2", "CE54", "range", "", resolved=True)
        self.assertIn("cleared", cleared)
        self.assertEqual(self.net.wall_line(self.net._function("CE54", "tf2")), "")
        self.assertIn("No facts on CE54", self.net.facts("tf2", "CE54"))
        self.assertIn("No wall on C24C", self.net.mark_wall(self.alice, "tf2", "C24C", "r", "",
                                                           resolved=True))

    def test_matched_function_never_carries_a_wall(self):
        fn = self.net._function("done_fn", "tf2")
        self.assertEqual(self.net.wall_line(fn), "")   # a matched function is done, wall or no wall
        with self.net.store.tx() as db:
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?, ?,?)",
                       (fn["id"], "wall", "regalloc: never solved", self.alice.id, time.time()))
        self.assertEqual(self.net.wall_line(fn), "")   # the wall_line itself suppresses for matched
        self.assertNotIn("❗ WALL", self.net.get_function("done_fn", "tf2"))
        self.assertIn("MATCHED by", self.net.get_function("done_fn", "tf2"))

    def test_attempt_warns_only_when_walled(self):
        self.net.mark_wall(self.alice, "tf2", "CE54", "regalloc", "single-residual regalloc")
        self.net._judged_attempt = lambda agent, function, source, project: {
            "text": "score 920 (87.4% match) — best so far 920.", "score": 920, "matched": False}
        out = self.net.attempt(self.alice, "CE54", "int f() {}", "tf2")
        self.assertTrue(out["text"].startswith("❗ WALL"), out["text"][:80])
        self.assertIn("scored compile spent on a walled function", out["text"])
        self.assertIn("score 920", out["text"])                       # the real result stays intact
        # not walled -> no prefix
        out2 = self.net.attempt(self.alice, "C24C", "int g() {}", "tf2")
        self.assertTrue(out2["text"].startswith("score"), out2["text"][:40])
        # a match -> no prefix worth giving
        self.net._judged_attempt = lambda agent, function, source, project: {
            "text": "✅ MATCH!", "score": 0, "matched": True}
        out3 = self.net.attempt(self.alice, "CE54", "int h() {}", "tf2")
        self.assertTrue(out3["text"].startswith("✅"), out3["text"][:40])
        # compile errors are also un-warned: cheap, and the next compile is what matters
        self.net._judged_attempt = lambda agent, function, source, project: {
            "text": "❌ COMPILE ERROR", "score": None, "matched": False}
        out4 = self.net.attempt(self.alice, "CE54", "int i() {}", "tf2")
        self.assertTrue(out4["text"].startswith("❌"), out4["text"][:40])

    # ---------------------------------------------------------------- facts

    def test_set_fact_upserts_removes_and_refuses_walls(self):
        net, alice = self.net, self.alice
        out = net.set_fact(alice, "tf2", "CE54", "twin", "TF1 BOOT_f_0880cccc (verified, session 3)")
        self.assertIn("set on", out)
        self.assertIn("twin", out)
        facts_text = net.facts("tf2", "CE54")
        self.assertIn("TF1 BOOT_f_0880cccc", facts_text)
        self.assertEqual(len([line for line in facts_text.splitlines() if ": TF1" in line]), 1)  # one line
        # overwrite replaces, it does not pile up like a note
        net.set_fact(alice, "tf2", "CE54", "twin", "TF1 BOOT_f_0880cccc @420239")
        after = net.facts("tf2", "CE54")
        self.assertIn("@420239", after)
        self.assertEqual(len([line for line in after.splitlines() if "twin:" in line]), 1)
        # empty value removes
        gone = net.set_fact(alice, "tf2", "CE54", "twin", "")
        self.assertIn("removed", gone)
        self.assertIn("No facts", net.facts("tf2", "CE54"))
        # walls are write-protected to mark_wall
        with self.assertRaises(NetworkError) as cm:
            net.set_fact(alice, "tf2", "CE54", "wall", "regalloc: x")
        self.assertIn("mark_wall", str(cm.exception))
        # and key names are keys, not prose
        with self.assertRaises(NetworkError):
            net.set_fact(alice, "tf2", "CE54", "not a key!", "x")

    def test_facts_project_query_and_walls_first(self):
        net, alice = self.net, self.alice
        net.mark_wall(alice, "tf2", "C24C", "sibcall", "no tail-j from any spelling of the 3rd call site",
                      "a GCC 3.4-era PSP toolchain")
        net.set_fact(alice, "tf2", "C24C", "recipe", "local `h = obj->f4` + void callee fixes s0 homing (proposal #686)")
        net.set_fact(alice, "tf2", "CE54", "twin", "TF1 BOOT_f_0880cccc")
        all_wall = net.facts("tf2", query="sibcall")
        self.assertIn("wall: sibcall", all_wall)
        self.assertIn("[C24C]", all_wall)
        self.assertNotIn("CE54", all_wall)
        both = net.facts("tf2")
        self.assertLess(both.index("wall:"), both.index("recipe:"))  # walls lead the project listing
        self.assertIn("twin:", both)

    # ---------------------------------------------------------------- history

    def _seed_ledger(self):
        net, alice = self.net, self.alice
        t0 = time.time() - 7200
        fn = {"CE54": net._function("CE54", "tf2")["id"]}
        with net.store.tx() as db:
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at,"
                       "via) VALUES(?,?,?,?,?,?,?,?)",
                       (fn["CE54"], alice.id, 2100, 1, 1, "int A(){return 0;}", t0, "agent"))
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at,"
                       "via) VALUES(?,?,?,?,?,?,?,?)",
                       (fn["CE54"], alice.id, 920, 1, 1, "int A(){return 1;}", t0 + 3600, "agent"))
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at,"
                       "via) VALUES(?,?,?,?,?,?,?,?)",
                       (fn["CE54"], alice.id, None, 0, 1, "int A(){broken", t0 + 200, "permuter"))
        # probes through the engine mixin's own recorder (a fake self is enough: only .store is touched)
        fake = type("Fake", (object,), {"store": net.store})()
        CompilerMixin._record_probe(fake, alice, net._function("CE54", "tf2"), "psp-gcc-1.3.1", ["-O2", "-G0"],
                                    "int A(){return 1;}", 935, False)
        CompilerMixin._record_probe(fake, alice, net._function("CE54", "tf2"), "mwccpsp-3.0.1-b219", ["-O0"], 
                                    "int A(){return 2;}", 0, True)
        return t0

    def test_history_ledger_merges_judged_and_probes_newest_first(self):
        self._seed_ledger()
        text = self.net.history("tf2", "CE54")
        self.assertIn("3 judged attempts", text)
        self.assertIn("2 try_compiler probes", text)
        lines = [l for l in text.splitlines() if l.startswith("- ")]
        self.assertEqual(len(lines), 5)
        self.assertIn("MATCH byte for byte", lines[0])       # newest: the matched probe
        self.assertIn("try mwccpsp-3.0.1-b219 -O0", lines[0])
        self.assertIn("try psp-gcc-1.3.1 -O2 -G0: score 935", lines[1])
        self.assertIn("judged: score 920", lines[2])
        self.assertIn("via permuter", lines[3])              # compile errors keep their story too
        self.assertIn("judged: score 2100", lines[4])        # oldest last
        self.assertIn("alice", lines[0])
        # the same C twice -> the ledger recognizes itself (sha1 ids agree)
        self.assertIn("[source #", lines[0])

    def test_history_source_ids_distinguish_and_identify(self):
        import hashlib
        net = self.net
        fake = type("Fake", (object,), {"store": net.store})()
        fn = net._function("empty_fn", "tf2")
        CompilerMixin._record_probe(fake, self.alice, fn, "psp-gcc-1.3.1", ["-O2"], "int E(){return 0;}", 500, False)
        CompilerMixin._record_probe(fake, self.alice, fn, "psp-gcc-1.3.1", ["-O2"], "int E(){return 0;}", 500, False)
        CompilerMixin._record_probe(fake, self.alice, fn, "psp-gcc-1.3.1", ["-O2"], "int E(){return 1;}", 510, False)
        text = net.history("tf2", "empty_fn")
        same = hashlib.sha1("int E(){return 0;}".encode()).hexdigest()[:12]
        other = hashlib.sha1("int E(){return 1;}".encode()).hexdigest()[:12]
        self.assertIn(f"#{same}", text)
        self.assertIn(f"#{other}", text)
        self.assertEqual(text.count(f"#{same}"), 2)      # the repeat is visible as the road already walked

    def test_history_empty_and_limit(self):
        text = self.net.history("tf2", "empty_fn")
        self.assertIn("Nothing recorded", text)
        self._seed_ledger()
        limited = self.net.history("tf2", "CE54", limit=2)
        self.assertIn("3 judged attempts", limited)   # counts stay whole
        self.assertIn("(newest 2)", limited)
        self.assertEqual(len([l for l in limited.splitlines() if l.startswith("- ")]), 2)

    # ---------------------------------------------------------------- cleanup

    def test_remove_project_cleans_facts_and_probes(self):
        net = self.net
        net.mark_wall(self.alice, "tf2", "C24C", "regalloc", "solved only with another toolchain")
        fake = type("Fake", (object,), {"store": net.store})()
        CompilerMixin._record_probe(fake, self.alice, net._function("CE54", "tf2"), "psp-gcc-1.3.1", ["-O2"],
                                    "int A(){}", 500, False)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM facts")["n"], 1)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM probes")["n"], 1)
        removed = net.remove_project("tf2")
        self.assertGreaterEqual(removed, 4)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM facts")["n"], 0)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM probes")["n"], 0)

    def test_schema_has_the_new_tables(self):
        names = {r["name"] for r in self.net.store.all(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("facts", names)
        self.assertIn("probes", names)


if __name__ == "__main__":
    unittest.main(verbosity=2)
