"""U3 (the TF1 lift inside the MCP) tests: the lift library served by the app itself -
lift_grep (case-insensitive, hits anchored to their enclosing function, file filter, limit
with a remainder note, the synthesized-constant hint) and lift_read (a whole function by
name or address, merged bodies and one-line wrappers as distinct candidates, file:line
windows), the lift directory resolution (project config key `lift`, the global settings row
`lift_dir`, the <home>/lift default), and the wiring: handler lambdas, READ_ONLY, the
patchset roster group, and the story the whole thing serves - grep, read, then record_twin
with the file:line spot convention. The code under test is the app's own; only third-party
imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_u3_lift.py"""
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

BOOT_C = """/* the other build's lift, fixture */
void PREV_f_0020beef(CPU *c) {
    u32 x = c->r[4];
    c->r[2] = 0x80000021u | x;
    PREV_f_0020c100(c, x, 1, 0, 0);
}

static void PREV_b_0020c100(CPU *c, uint32_t e_) {
    switch (e_) {
    case 0x0020c100: goto L_0020c188;
    default: goto L_0020c104;
    }
L_0020c104:
    c->r[2] = c->r[2] + 4294967294u;
L_0020c188:
    return;
}

void PREV_f_0020c100(CPU *c) { PREV_b_0020c100(c, 0x0020c100); }
"""

LIBTITLE_C = """void PREV_f_0020d000(CPU *c) {
    if (c->r[5] > 0x7D0) { c->r[2] = 1; }
}
"""


def cfg(lift: str | None) -> str:
    return json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                       **({"lift": lift} if lift else {})})


class LiftCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.lift = root / "liftdir"
        self.lift.mkdir()
        (self.lift / "BOOT.c").write_text(BOOT_C, encoding="utf-8")
        (self.lift / "libtitle.c").write_text(LIBTITLE_C, encoding="utf-8")
        net = Network(root / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:                     # two projects: one points config at the lift, one doesn't
            for slug, name, conf in (("tf2", "TF2", cfg(str(self.lift))), ("plain", "Plain", cfg(None))):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                           (slug, name, "mips", "/tmp", conf))
                proj = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (proj,))
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,?,?,28,112,'',3)", (proj, f"func_{slug}", "open", 0x0880CB2F))

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ lift_grep

    def test_grep_hits_are_anchored_to_their_function(self):
        text = self.net.lift_grep("tf2", "80000021")
        self.assertIn("1 hit in BOOT.c", text)
        self.assertIn("BOOT.c:4 in PREV_f_0020beef: c->r[2] = 0x80000021u | x;", text)

    def test_grep_case_insensitive_file_filter_and_limit(self):
        text = self.net.lift_grep("tf2", "PREV_F_0020", file="libt")
        self.assertIn("libtitle.c:1 in PREV_f_0020d000", text)
        self.assertNotIn("BOOT.c", text.splitlines()[1])          # the filter holds
        cut = self.net.lift_grep("tf2", "0020c100", limit=3)
        self.assertIn("(1 more: narrow with file= or a longer pattern)", cut)

    def test_grep_no_hits_says_the_synthesized_constant_hint(self):
        text = self.net.lift_grep("tf2", "frobnicate")
        self.assertIn("No line matching 'frobnicate'", text)
        self.assertIn("synthesized", text)

    def test_grep_bad_file_names_what_the_lift_has(self):
        text = self.net.lift_grep("tf2", "c->r", file="nosuch.c")
        self.assertIn("No lift file matching 'nosuch.c'", text)
        self.assertIn("BOOT.c, libtitle.c", text)

    # ------------------------------------------------------------------ lift_read

    def test_read_whole_function_by_name_and_by_address(self):
        for anchor in ("PREV_f_0020beef", "0x0020BEEF", "0020beef"):
            text = self.net.lift_read("tf2", anchor)
            self.assertIn("BOOT.c:2 (in function PREV_f_0020beef, from its definition)", text.splitlines()[0],
                          msg=anchor)
            self.assertIn("void PREV_f_0020beef(CPU *c) {", text)
            self.assertIn("0x80000021u | x;", text)
            self.assertNotIn("PREV_b_0020c100", text)             # the body ENDS at its closing brace

    def test_read_names_merged_bodies_and_wrappers_as_candidates(self):
        both = self.net.lift_read("tf2", "0020c100")
        self.assertIn("2 lift functions match '0020c100'; name one precisely", both)
        self.assertIn("PREV_b_0020c100", both)
        self.assertIn("PREV_f_0020c100", both)                    # the one-line wrapper is findable too
        body = self.net.lift_read("tf2", "PREV_b_0020c100")
        self.assertIn("case 0x0020c100: goto L_0020c188;", body)
        self.assertIn("L_0020c188:", body)
        self.assertIn("4294967294u", body)

    def test_read_file_from_a_line(self):
        text = self.net.lift_read("tf2", "BOOT.c:8", lines=6)
        self.assertTrue(text.splitlines()[0].startswith("BOOT.c:8-"), text.splitlines()[0])
        self.assertIn("static void PREV_b_0020c100(CPU *c, uint32_t e_) {", text)
        self.assertIn("(the file continues: lift_read(\"BOOT.c:18\")", text)

    def test_read_unknown_anchor_teaches_the_forms(self):
        text = self.net.lift_read("tf2", "fffffffa")
        self.assertIn("No lift function matching 'fffffffa'", text)
        self.assertIn("lift_grep", text)

    # ------------------------------------------------------- where the lift lives

    def test_lift_dir_config_then_setting_then_default(self):
        with self.net.store.tx() as db:                       # without a settings row, plain has no lift
            db.execute("DELETE FROM settings WHERE key='lift_dir'")
        self.assertIn("No lift files in", self.net.lift_grep("plain", "80000021"))
        with self.net.store.tx() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES('lift_dir',?)", (str(self.lift),))
        self.assertIn("PREV_f_0020beef", self.net.lift_grep("plain", "80000021"))     # the settings row serves it
        with self.net.store.tx() as db:
            db.execute("DELETE FROM settings WHERE key='lift_dir'")
        text = self.net.lift_grep("plain", "80000021")                                # the default: <home>/lift
        self.assertIn("No lift files in", text)
        self.assertIn("/lift:", text.splitlines()[0])

    def test_no_lift_files_says_where_to_put_them(self):
        empty = Path(self.tmp.name) / "emptylift"
        empty.mkdir()
        with self.net.store.tx() as db:
            db.execute("UPDATE projects SET config=? WHERE slug='tf2'", (cfg(str(empty)),))
        text = self.net.lift_grep("tf2", "80000021")
        self.assertIn("No lift files in", text)
        self.assertIn("config key 'lift'", text)

    # ---------------------------------------------------- the surface and the story

    def test_wiring_read_only_and_the_doctor_roster(self):
        self.assertIn("lift_grep", tools.HANDLERS)
        self.assertIn("lift_read", tools.HANDLERS)
        self.assertIn("lift_grep", tools.READ_ONLY)
        self.assertIn("lift_read", tools.READ_ONLY)
        self.assertEqual(patchset.PATCH_GROUPS["the lift library"], ("lift_grep", "lift_read"))
        have = patchset.handlers_in_source(Path(decompnet.__file__).parent / "app" / "tools.py")
        missing = [t for ts in patchset.PATCH_GROUPS.values() for t in ts if t not in have]
        self.assertEqual(missing, [])                    # the roster holds against the real source

    def test_grep_read_then_record_twin_with_the_spot_convention(self):
        hit = self.net.lift_grep("tf2", "80000021")
        self.assertIn("BOOT.c:4", hit)
        body = self.net.lift_read("tf2", "PREV_f_0020beef")
        self.assertIn("BOOT.c:2", body)
        out = self.net.record_twin(self.alice, "tf2", "func_tf2", "PREV_f_0020beef",
                                   "identical row shape and the same 0x80000021u store", spot="BOOT.c:2-6",
                                   delta="+0x4F")
        self.assertIn("recorded", out.lower())
        looked = self.net.lookup_twin("tf2", function="func_tf2")
        self.assertIn("PREV_f_0020beef", looked)
        self.assertIn("BOOT.c:2-6", looked)              # the lift citation survives into the twin map


if __name__ == "__main__":
    unittest.main(verbosity=2)
