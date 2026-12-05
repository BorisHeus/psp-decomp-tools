"""E3 (cross-game twin map) tests: record_twin, lookup_twin (function / reverse / whole map),
twin_candidates (neighbourhood delta inference), the twin line on briefs, and cleanup. The code under
test is the app's own; only third-party imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_e3_twins.py"""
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

from decompnet.network import Network, NetworkError, _parse_delta  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})


class TwinCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = net = Network(Path(self.tmp.name) / "t.db")
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                       ("tf2", "TF2", "mips", "/tmp", CFG))
            proj = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            self.proj_id = proj
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (proj,))
            for name, status, vram in (("CE54", "open", 0x0880CE54), ("C24C", "open", 0x0880C24C),
                                       ("empty_fn", "open", 0x0880CEA0), ("done_fn", "matched", 0x0880CE90),
                                       ("novram_fn", "open", None)):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,?,?,28,112,'',3)", (proj, name, status, vram))
        # compact_asm keeps out of the way of the brief checks (as in test_e1_memory)
        from decompnet import scoring
        scoring.compact_asm = lambda text, **kw: (text or "")[-6:]

    def tearDown(self):
        self.tmp.cleanup()

    def _twins_row(self, fn_name, tf1_addr, delta=None, verification="22/22 insn semantic match",
                   agent_id=None):
        fn = self.net._function(fn_name, "tf2")
        with self.net.store.tx() as db:
            db.execute("INSERT INTO project_twins(function_id,reference,ref_addr,spot,delta,verification,agent_id,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?)",
                       (fn["id"], None, tf1_addr, "BOOT.c ~390933", delta, verification, agent_id, time.time()))

    # ------------------------------------------------------------------ record

    def test_record_twin_upserts_and_stamps_one_note(self):
        net = self.net
        out = net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c",
                              "22/22 insn semantic match incl. registers", "BOOT.c ~390933", "+0x40")
        self.assertIn("Twin recorded on CE54", out)
        self.assertIn("BOOT_f_0880c13c", out)
        self.assertIn("delta +0x40", out)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        notes = net.store.all("SELECT text FROM notes JOIN functions f ON f.id=notes.function_id "
                              "WHERE f.name='CE54'")
        self.assertEqual(len(notes), 1)
        self.assertIn("TF2 = TF1 BOOT_f_0880c13c (@BOOT.c ~390933), delta +0x40", notes[0]["text"])
        self.assertIn("verified: 22/22", notes[0]["text"])
        # re-record: verification replaces, the note is not stamped twice
        out2 = net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", "re-verified by call targets",
                               "BOOT.c ~390933", 0x40)
        self.assertIn("Twin recorded", out2)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        self.assertEqual(len(net.store.all("SELECT text FROM notes JOIN functions f ON f.id=notes.function_id "
                                           "WHERE f.name='CE54'")), 1)
        self.assertIn("re-verified by call targets", net.lookup_twin("tf2", "CE54"))
        # a merged body: a second twin on the same function adds a row, not a replacement
        net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c888", "same family, different inner call")
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 2)

    def test_record_twin_requires_a_verification(self):
        net = self.net
        with self.assertRaises(NetworkError) as cm:
            net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", " ")
        self.assertIn("verification", str(cm.exception))
        with self.assertRaises(NetworkError):
            net.record_twin(self.alice, "tf2", "CE54", "", "verified well")

    def test_delta_parsing(self):
        self.assertEqual(_parse_delta("+0x38"), 0x38)
        self.assertEqual(_parse_delta("-0x394"), -0x394)
        self.assertEqual(_parse_delta(0x38), 0x38)
        self.assertEqual(_parse_delta("56"), 56)
        self.assertIsNone(_parse_delta(""))
        self.assertIsNone(_parse_delta(None))
        with self.assertRaises(NetworkError):
            _parse_delta("twin runs ahead")
        with self.assertRaises(NetworkError):
            _parse_delta(True)

    # ------------------------------------------------------------------ lookup

    def test_lookup_twin_all_three_directions(self):
        net = self.net
        self.assertIn("No cross-game twins in tf2 yet", net.lookup_twin("tf2"))
        net.record_twin(self.alice, "tf2", "C24C", "BOOT_f_0880c208", "list scanner, same init family",
                        delta="-0x3C")
        self._twins_row("CE54", "BOOT_f_0880c13c", 0x40)
        one = net.lookup_twin("tf2", "CE54")
        self.assertIn("### Twins of CE54", one)
        self.assertIn("= BOOT_f_0880c13c @BOOT.c ~390933, delta +0x40", one)
        self.assertIn("22/22 insn semantic match", one)
        rev = net.lookup_twin("tf2", twin="c208")
        self.assertIn("C24C = BOOT_f_0880c208 (delta -0x3c)", rev)
        whole = net.lookup_twin("tf2")
        self.assertIn("### Cross-game twins of tf2 (2 recorded)", whole)
        self.assertLess(whole.index("C24C"), whole.index("CE54"))       # address order
        self.assertIn("No twin on record for empty_fn", net.lookup_twin("tf2", "empty_fn"))
        self.assertIn("twin_candidates", net.lookup_twin("tf2", "empty_fn"))  # the pointer to the next step

    # ------------------------------------------------------------------ candidates

    def test_twin_candidates_infers_from_neighbours(self):
        net = self.net
        self._twins_row("C24C", "BOOT_f_0880c208", 0x38)
        self._twins_row("done_fn", "BOOT_f_0880ce50", 0x40 - 8)   # vram 0x880CE90 - twin 0x880CE54... use +0x3C
        out = net.twin_candidates("tf2", "CE54")
        self.assertIn("### Twin candidates for CE54", out)
        self.assertIn("delta +0x38", out)
        self.assertIn("(0x880CE54 - (+0x38))", out)
        self.assertNotIn("disagree", out)                             # deltas within the slop
        self.assertIn("record_twin", out)                             # the next step is named

    def test_twin_candidates_flags_disagreeing_deltas(self):
        net = self.net
        self._twins_row("C24C", "BOOT_f_0880c208", 0x38)
        self._twins_row("empty_fn", "BOOT_f_0880950c", -0x394)
        out = net.twin_candidates("tf2", "CE54")
        self.assertIn("disagree", out)
        self.assertIn("Verify by content", out)

    def test_twin_candidates_without_evidence(self):
        net = self.net
        out = net.twin_candidates("tf2", "CE54")
        self.assertIn("no usable address delta yet", out)
        self.assertIn("by content", out)
        self.assertIn("never the address", out)
        self.assertIn("novram_fn has no vram", net.twin_candidates("tf2", "novram_fn"))

    # ------------------------------------------------------------------ brief + cleanup + wiring

    def test_twin_line_rides_the_brief(self):
        net = self.net
        self.assertNotIn("CROSS-GAME TWIN", net.get_function("CE54", "tf2"))
        net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", "22/22 rows match", delta=0x40)
        brief = net.get_function("CE54", "tf2")
        self.assertIn("🔁 CROSS-GAME TWIN: CE54 = BOOT_f_0880c13c (delta +0x40)", brief)
        self.assertIn("read-and-diff", brief)
        # the wall and the twin each keep their line
        net.mark_wall(self.alice, "tf2", "CE54", "sibcall", "the tail call is a wall under psp-gcc")
        both = net.get_function("CE54", "tf2")
        self.assertIn("CROSS-GAME TWIN", both)
        self.assertIn("❗ WALL", both)

    def test_remove_project_cleans_twins_and_wiring(self):
        net = self.net
        net.record_twin(self.alice, "tf2", "CE54", "BOOT_f_0880c13c", "verified")
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 1)
        removed = net.remove_project("tf2")
        self.assertGreaterEqual(removed, 5)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM project_twins")["n"], 0)
        # wiring: registered, read-only set as agreed
        from decompnet.app import tools
        for name in ("lookup_twin", "twin_candidates", "record_twin"):
            self.assertIn(name, tools.HANDLERS)
        self.assertIn("lookup_twin", tools.READ_ONLY)
        self.assertIn("twin_candidates", tools.READ_ONLY)
        self.assertNotIn("record_twin", tools.READ_ONLY)


class FingerprintCase(unittest.TestCase):
    """A relocation's third field is an address in a split ROM and the symbol's name in a PC project's object: one
    row read as the wrong one used to end the whole project's twin map (int("g_player"))."""

    def test_a_relocation_that_names_its_symbol_prints_and_renames(self):
        from decompnet.app.twins import renames, rom_print

        def fn(relocs):
            return {"target": bytes(8), "relocs": json.dumps(relocs)}

        mine = rom_print(fn([[0, 2, "g_player", 32], [4, 2, "g_score", 0]]), "x86_64", False, lambda a: "")
        self.assertEqual(mine.refs, ["g_player", "g_score"])
        self.assertEqual(mine.addrs, [None, None])
        theirs = rom_print(fn([[0, 2, "g_player", 32], [4, 2, "g_wave", 0]]), "x86_64", False, lambda a: "")
        self.assertEqual(mine.key, theirs.key)  # the code is the same once the relocations are masked
        self.assertEqual(renames(mine, theirs, "spawn", "wave_spawn"),
                         {"spawn": "wave_spawn", "g_score": "g_wave"})

    def test_an_address_relocation_still_reads_as_an_address(self):
        from decompnet.app.twins import rom_print

        p = rom_print({"target": bytes(8), "relocs": json.dumps([[0, 2, 0x08800010, 0]])}, "mips", True,
                      lambda a: f"D_{a:08X}")
        self.assertEqual(p.refs, ["D_08800010"])
        self.assertEqual(p.addrs, [0x08800010])


if __name__ == "__main__":
    unittest.main(verbosity=2)
