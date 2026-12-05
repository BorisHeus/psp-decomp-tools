"""U2 (lessons become tool surface) tests: the project-scope lesson bank (set_fact with no
function: bank, replace, remove; per-project keys; walls and garbage keys refused; facts() shows
the bank first, marked [project], queryable; remove_project cleans it) and labelled probes
(try_compiler's label lands in the ledger and history() renders it, plain rows stay plain, the
MIGRATIONS ALTER adds the column to old databases, and the tool wiring threads label and the
functionless set_fact through). The code under test is the app's own; only third-party imports
are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_u2_lessons.py"""
import json
import sqlite3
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

from decompnet.app.engine.compilers import CompilerMixin  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})


class LessonsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            for slug, name in (("tf2", "TF2"), ("tf1", "TF1")):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                           (slug, name, "mips", "/tmp", CFG))
                proj = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (proj,))
                for fn, status in (("CE54", "open"), ("C24C", "open")):
                    db.execute("INSERT INTO functions(project_id,name,status,n_insns,size,asm,attempts) "
                               "VALUES(?,?,?,28,112,'',3)", (proj, fn, status))

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- the lesson bank

    def test_lessons_bank_replace_remove(self):
        out = self.net.set_fact(self.alice, "tf2", fact="volatile-second-arg",
                                value="the judge's second arg flips a0/a1: rank prueba test says meter")
        self.assertIn("Lesson 'volatile-second-arg' banked on tf2", out)
        self.assertIn("facts()", out)
        rows = self.net.store.all("SELECT key, value FROM project_facts")
        self.assertEqual([("volatile-second-arg", "the judge's second arg flips a0/a1: rank prueba test says meter")],
                         [(r["key"], r["value"]) for r in rows])
        # a lesson replaces itself instead of piling up, like any fact
        self.net.set_fact(self.alice, "tf2", fact="volatile-second-arg", value="a flip")
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM project_facts")["n"], 1)
        self.assertEqual(self.net.store.one("SELECT value FROM project_facts")["value"], "a flip")
        # and empty value removes it
        gone = self.net.set_fact(self.alice, "tf2", fact="volatile-second-arg", value="")
        self.assertIn("removed from tf2", gone)
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM project_facts")["n"], 0)

    def test_lessons_hold_per_project_same_key(self):
        self.net.set_fact(self.alice, "tf2", fact="gt0-shape", value="x > -1, never x >= 0")
        self.net.set_fact(self.alice, "tf1", fact="gt0-shape", value="the twin's own law")
        both = self.net.store.all("SELECT project_id, key, value FROM project_facts ORDER BY project_id")
        self.assertEqual(len(both), 2)
        self.assertNotEqual(both[0]["value"], both[1]["value"])   # the PK is the project's, no cross-talk
        self.assertIn("x > -1", self.net.facts("tf2"))
        self.assertIn("the twin's own law", self.net.facts("tf1"))

    def test_facts_listing_lessons_first_and_queryable(self):
        self.net.set_fact(self.alice, "tf2", fact="keep-inc-shape", value="keep the *p++ shape")
        self.net.set_fact(self.alice, "tf2", "CE54", "recipe", "the loop spelling that reached 920")
        text = self.net.facts("tf2")
        first = text.splitlines()[0]
        self.assertIn("[project]", first)                                   # the bank leads the project listing
        self.assertIn("keep the *p++ shape", first)
        self.assertIn("[CE54] recipe: the loop spelling that reached 920", text)
        self.assertLess(text.index("[project]"), text.index("[CE54]"))
        # query matches lessons too, on key or value
        hit = self.net.facts("tf2", query="p++")
        self.assertIn("keep-inc-shape", hit)
        self.assertNotIn("[CE54]", hit)
        # a function's own listing stays untouched by the bank
        perfn = self.net.facts("tf2", "CE54")
        self.assertIn("recipe", perfn)
        self.assertNotIn("[project]", perfn)

    def test_lesson_key_rules_reject_walls_and_garbage(self):
        with self.assertRaises(NetworkError):
            self.net.set_fact(self.alice, "tf2", fact="has space", value="x")
        with self.assertRaises(NetworkError):
            self.net.set_fact(self.alice, "tf2", fact="x" * 33, value="x")
        with self.assertRaises(NetworkError):   # walls stay mark_wall's per-function business
            self.net.set_fact(self.alice, "tf2", fact="wall", value="not this way")
        with self.assertRaises(NetworkError):   # and the bank needs a project that exists
            self.net.set_fact(self.alice, "nope", fact="k", value="v")

    def test_remove_project_cleans_lessons_and_labelled_probes(self):
        self.net.set_fact(self.alice, "tf2", fact="sched2-orientation", value="-fno-schedule-insns parks it")
        fake = type("Fake", (object,), {"store": self.net.store})()
        CompilerMixin._record_probe(fake, self.alice, self.net._function("CE54", "tf2"),
                                    "psp-gcc-1.3.1", ["-O2"], "int A(){return 1;}", 935, False, "fresh spelling")
        self.net.remove_project("tf2")
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM project_facts")["n"], 0)
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM probes")["n"], 0)
        # while the other project's bank survives
        self.net.set_fact(self.alice, "tf1", fact="gt0-shape", value="the twin's own law")
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM project_facts")["n"], 1)

    # ------------------------------------------------------------- labelled probes

    def test_labelled_probe_renders_in_history(self):
        fake = type("Fake", (object,), {"store": self.net.store})()
        fn = self.net._function("CE54", "tf2")
        CompilerMixin._record_probe(fake, self.alice, fn, "psp-gcc-1.3.1", ["-O2", "-G0"],
                                    "int A(){return 1;}", 935, False, "a0/a1 flipped")
        CompilerMixin._record_probe(fake, self.alice, fn, "mwccpsp-3.0.1-b219", ["-O3"],
                                    "int A(){return 1;}", 0, True, "  sched2 no-orient  ")  # stripped, kept to 80
        text = self.net.history("tf2", "CE54")
        self.assertIn("a0/a1 flipped", text)
        self.assertIn("sched2 no-orient", text)
        row = self.net.store.one("SELECT label FROM probes WHERE compiler=? AND flags=?",  # it lives in the row
                                 "mwccpsp-3.0.1-b219", "-O3")
        self.assertEqual(row["label"], "sched2 no-orient")

    def test_unlabelled_probe_and_legacy_row_stay_plain(self):
        fake = type("Fake", (object,), {"store": self.net.store})()
        fn = self.net._function("CE54", "tf2")
        CompilerMixin._record_probe(fake, self.alice, fn, "psp-gcc-1.3.1", ["-O2"], "int A(){return 0;}", 500, False)
        with self.net.store.tx() as db:   # a row from before the column: NULL label, history must not trip
            db.execute("INSERT INTO probes(function_id,agent_id,compiler,flags,score,matched,source_id,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?)", (fn["id"], self.alice.id, "psp-gcc-1.3.1", "-G0", 600, 0, "deadbeef1234", time.time()))
        for r in self.net.store.all("SELECT label FROM probes"):
            self.assertFalse(r["label"])
        text = self.net.history("tf2", "CE54")
        self.assertIn("try psp-gcc-1.3.1 -O2: score 500", text)
        self.assertNotIn("[", text.split("try psp-gcc-1.3.1 -O2")[1].split("\n")[0])   # no stray "  [" marker

    def test_migration_adds_label_to_old_databases(self):
        raw_path = Path(self.tmp.name) / "old.db"
        raw = sqlite3.connect(raw_path)
        raw.executescript("CREATE TABLE probes(id INTEGER PRIMARY KEY, function_id INTEGER NOT NULL, agent_id INTEGER,"
                          " compiler TEXT, flags TEXT, score INTEGER, matched INTEGER, source_id TEXT,"
                          " created_at REAL);")
        raw.close()
        from decompnet.store import Store
        st = Store(raw_path)
        cols = {r["name"] for r in st.all("PRAGMA table_info(probes)")}
        self.assertIn("label", cols)

    def test_schema_has_project_facts(self):
        names = {r["name"] for r in self.net.store.all("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("project_facts", names)

    # ------------------------------------------------------------- the tool wiring

    def test_mcp_wiring_threads_label_and_functionless_set_fact(self):
        from decompnet.app import tools
        self.assertIn("set_fact", tools.HANDLERS)
        self.assertIn("try_compiler", tools.HANDLERS)
        self.assertIn("facts", tools.READ_ONLY)            # the read surface stays read-only
        self.assertNotIn("set_fact", tools.READ_ONLY)
        calls = {}
        fake = types.SimpleNamespace(
            try_compiler=lambda agent, slug, function, compiler, flags, source, label, grid="":
                calls.update(tryy=(function, compiler, flags, source, label)),
            set_fact=lambda agent, slug, function, fact, value:
                calls.update(sett=(function, fact, value)))
        tools.HANDLERS["try_compiler"](net=fake, agent=self.alice, slug="tf2", function="CE54",
                                       compiler="psp-gcc-1.3.1", source="int A(){return 0;}", label="fresh spelling")
        self.assertEqual(calls["tryy"], ("CE54", "psp-gcc-1.3.1", "", "int A(){return 0;}", "fresh spelling"))
        tools.HANDLERS["set_fact"](net=fake, agent=self.alice, slug="tf2", fact="law", value="keep *p++")
        self.assertEqual(calls["sett"], ("", "law", "keep *p++"))   # no function passed: the project's own


if __name__ == "__main__":
    unittest.main(verbosity=2)
