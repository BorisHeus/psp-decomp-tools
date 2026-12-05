"""X4 (generalized project twins) tests: project_twins families — the legacy TF1 pair (reference NULL,
'' or 'tf1' recording into it), other reference projects' own families (tagged), per-family delta
inference that never mixes, the tf1_twins → project_twins migration on store open, and the tools'
reference plumbing. The code under test is the app's own; only third-party imports are stubbed
(_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_x4_pairs.py"""
import ast
import json
import sqlite3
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

from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})

OLD_TF1_TWINS_DDL = ("CREATE TABLE tf1_twins(id INTEGER PRIMARY KEY, function_id INTEGER, tf1_addr TEXT, "
                     "spot TEXT, delta INTEGER, verification TEXT, agent_id INTEGER, created_at REAL)")


class PairCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.net = net = Network(self.dir / "t.db")
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        _populate_alt(net)

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------- the legacy family stays one map

    def test_legacy_record_normalizes_and_upserts(self):
        net = self.net
        net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", "22/22 rows match",
                        "BOOT.c ~390933", "+0x40")
        row = net.store.one("SELECT reference, ref_addr FROM project_twins WHERE function_id="
                            "(SELECT id FROM functions WHERE name='CE54' AND project_id="
                            "(SELECT id FROM projects WHERE slug='tf2'))")
        self.assertIsNone(row["reference"])  # '' recorded = the legacy TF1 family
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        # 'tf1' names the SAME family: the re-record updates the row instead of adding one
        out = net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", "re-verified by call targets",
                              reference="tf1")
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        self.assertIn("re-verified by call targets", net.lookup_twin("tf2", "CE54"))
        self.assertNotIn("[tf1]", out)  # the legacy family is never tagged, new or legacy alike

    # ------------------------------------------------------- a second family, kept separate

    def test_reference_family_records_and_reads_back(self):
        net = self.net
        out = net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c999", "register rows identical",
                              spot="BOOT2.c ~12", delta="-0x100", reference="tf2eu")
        self.assertIn(" [tf2eu]", out)
        row = net.store.one("SELECT reference FROM project_twins p JOIN functions f ON f.id=p.function_id "
                            "WHERE f.name='CE54' AND p.ref_addr='BOOT_f_0880c999'")
        self.assertEqual(row["reference"], "tf2eu")
        self.assertIn("BOOT_f_0880c999 [tf2eu]", net.lookup_twin("tf2", "CE54"))
        self.assertNotIn("[tf1]", net.lookup_twin("tf2", "CE54"))

    def test_candidates_families_never_mix(self):
        net = self.net
        # one function carrying two families' deltas: legacy +0x38 (C24C's E3-style delta) and tf2eu -0x100
        net.record_twin(self.alice, "tf2", "C24C", "BOOT_f_0880c208", "22/22 rows match", delta="+0x38")
        net.record_twin(self.alice, "tf2", "C24C", "FOO_f_0880c34c", "src-level identity",
                        delta="-0x100", reference="tf2eu")
        out = net.twin_candidates("tf2", "CE54")
        self.assertIn("(0x880CE54 - (+0x38))", out)   # the legacy delta is what CE54's default family infers
        self.assertNotIn("-0x100", out)
        eu = net.twin_candidates("tf2", "CE54", reference="tf2eu")
        self.assertIn("(0x880CE54 - (-0x100))", eu)   # the tf2eu family infers ITS delta, alone
        self.assertNotIn("+0x38", eu)
        # both rows sit in the same window (0x1A08 apart < 0x4000), so it really is the family filter
        self.assertIn("no usable address delta yet",
                      net.twin_candidates("tf2", "CE54", reference="tf3jp"))

    def test_lookup_filters_by_family(self):
        net = self.net
        net.record_twin(self.alice, "tf2", "C24C", "BOOT_f_0880c208", "22/22 rows match", delta="+0x38")
        net.record_twin(self.alice, "tf2", "CE54", "FOO_f_0880ce44", "src-level identity",
                        reference="tf2eu")
        whole = net.lookup_twin("tf2")
        self.assertIn("### Cross-game twins of tf2 (2 recorded)", whole)
        self.assertIn("C24C = BOOT_f_0880c208, delta +0x38", whole)      # legacy: untagged
        self.assertIn("CE54 = FOO_f_0880ce44 [tf2eu]", whole)            # the other family: tagged
        self.assertIn("FOO_f_0880ce44", net.lookup_twin("tf2", twin="FOO_f_0880ce44", reference="tf2eu"))
        # an empty family reports no reverse hits (honest, not an exception)
        self.assertIn("No function here claims a twin matching",
                      net.lookup_twin("tf2", twin="FOO_f_0880ce44", reference="tf2xx"))
        self.assertIn("BOOT_f_0880c208", net.lookup_twin("tf2", twin="0c2", reference="tf1"))
        self.assertNotIn("tf2eu", net.lookup_twin("tf2", twin="0c2", reference="tf1"))

    def test_twin_line_tags_the_family_on_briefs(self):
        net = self.net
        net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", "22/22 rows match", delta=0x40)
        brief = net.get_function("CE54", "tf2")
        self.assertIn("🔁 CROSS-GAME TWIN: CE54 = BOOT_f_0880c13c (delta +0x40)", brief)  # legacy: untagged
        self.assertNotIn("[", brief.split("CROSS-GAME TWIN")[1].splitlines()[0])
        net.record_twin(self.alice, "tf2", "CE54", "FOO_f_0880ce44", "src-level identity",
                        reference="tf2eu")
        both = net.get_function("CE54", "tf2")
        self.assertIn("FOO_f_0880ce44 [tf2eu]", both)
        self.assertIn("BOOT_f_0880c13c (delta +0x40)", both)

    # ------------------------------------------------------- the migration, on store open

    def test_tf1_twins_migrate_free_and_idempotently(self):
        legacy_db = self.dir / "legacy.db"
        # 1. a live database as an older build left it: the app's full schema PLUS tf1_twins rows
        db = sqlite3.connect(legacy_db)
        db.execute(OLD_TF1_TWINS_DDL)
        db.commit()
        db.close()
        boot = Network(legacy_db)             # the app's schema lands around the old table
        boot.store.conn.close()
        db = sqlite3.connect(legacy_db)
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()[0]
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                   "VALUES(?,'CE54','open',286229076,28,112,'',3)", (pid,))
        fid = db.execute("SELECT id FROM functions WHERE name='CE54' AND project_id=?", (pid,)).fetchone()[0]
        db.execute("INSERT INTO tf1_twins(function_id,tf1_addr,spot,delta,verification,agent_id,created_at) "
                   "VALUES(?,'BOOT_f_0880c13c','BOOT.c ~390933',64,'22/22 rows match',NULL,1234.5)", (fid,))
        db.commit()
        db.close()
        # 2. the app opens it again: the migration moves the rows over, free and reference-NULL
        net = Network(legacy_db)
        rows = net.store.all("SELECT reference, ref_addr, spot, delta, verification FROM project_twins")
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["reference"])  # migrated rows are the legacy family
        self.assertEqual(rows[0]["ref_addr"], "BOOT_f_0880c13c")
        self.assertEqual(rows[0]["delta"], 64)
        self.assertIn("BOOT_f_0880c13c", net.lookup_twin("tf2", "CE54"))
        alice = net.authenticate(net.register_agent("alice", "Boris"))
        net.record_twin(alice, "tf2", "CE54", "BOOT_f_0880c13c", "re-verified by call targets")  # upserts, not dupes
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        # reopen: the migration is idempotent and the old table is left as evidence
        net.store.conn.close()
        net2 = Network(legacy_db)
        self.assertEqual(net2.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        self.assertEqual(net2.store.one("SELECT COUNT(*) AS n FROM tf1_twins")["n"], 1)
        net2.store.conn.close()

    # ------------------------------------------------------- the tools' plumbing

    def test_tools_reference_wiring_and_docstrings(self):
        from decompnet.app import tools
        from decompnet.app.patchset import PATCH_GROUPS
        # the same three tools, now with a reference kwarg plumbed through; no roster change
        net = self.net
        self.assertEqual(tools.HANDLERS["twin_candidates"](net, self.alice, "tf2", "CE54", reference="tf2eu"),
                         net.twin_candidates("tf2", "CE54", reference="tf2eu"))
        self.assertEqual(tools.HANDLERS["lookup_twin"](net, self.alice, "tf2", "C24C", "", reference="tf2eu"),
                         net.lookup_twin("tf2", "C24C", "", "tf2eu"))
        out = tools.HANDLERS["record_twin"](net, self.alice, "tf2", "C24C", "FOO_f_0880c34c",
                                            "src-level identity", delta="-0x100", reference="tf2eu")
        self.assertIn(" [tf2eu]", out)
        self.assertIn("record_twin", tools.HANDLERS)
        self.assertIn("lookup_twin", tools.READ_ONLY)      # read-only set unchanged: twins read, records write
        self.assertIn("twin_candidates", tools.READ_ONLY)
        self.assertNotIn("record_twin", tools.READ_ONLY)
        self.assertEqual(PATCH_GROUPS["the twin map"],
                         ("record_twin", "lookup_twin", "twin_candidates"))  # no new group: same three tools
        # the docstrings say "reference project" where they used to say TF1: chosen substrings, one line each
        docs = {}
        for node in ast.walk(ast.parse(Path(tools.__file__).read_text(encoding="utf-8"))):
            if isinstance(node, ast.AsyncFunctionDef) and isinstance(node.body[0], ast.Expr) \
                    and isinstance(node.body[0].value, ast.Constant):
                docs[node.name] = node.body[0].value.value
        self.assertIn("one family of pairs per reference project", docs["lookup_twin"])
        self.assertIn("families never mixed", docs["twin_candidates"])
        self.assertIn("records the legacy pair", docs["record_twin"])
        self.assertNotIn("TF1 BOOT_f_0880c040", docs["lookup_twin"])  # the hardcoded example is gone


def _populate_alt(net):
    """A tf2 project with the fixture functions (hand-made, no game data in app code)."""
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                   "VALUES(?,1,'',NULL,'',0)", (pid,))
        for name, vram in (("CE54", 0x0880CE54), ("C24C", 0x0880C24C), ("done_fn", 0x0880CE90)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,28,112,'',3)", (pid, name, vram))
    from decompnet import scoring
    scoring.compact_asm = lambda text, **kw: (text or "")[-6:]


if __name__ == "__main__":
    unittest.main(verbosity=2)
