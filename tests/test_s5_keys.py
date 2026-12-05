"""S5/S2 keys tests: the fault-key colon — `recipe:<shape>` on a function (the recipe bank's
per-residual spelling menus) and `protocol:<name>` on the project (the kickoff's reserved law
blocks) bank, read back, upsert and remove exactly like their bare-key siblings; every other
validation rule still stands (spaces and punctuation refused, 32 chars max, walls still only
through mark_wall); the roster is unchanged, and the docstring the roster parses says the
convention on one line. The code under test is the app's own; only third-party imports are
stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_s5_keys.py"""
import ast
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

from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})


class KeyCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.net = net = Network(self.dir / "t.db")
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        _populate(net)

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------- recipe:<shape>, on a function

    def test_recipe_key_banks_reads_upserts_removes(self):
        net, alice = self.net, self.alice
        out = net.set_fact(alice, "tf2", "CE54", "recipe:load-reorder",
                           "u32 address vars beat pointer vars for the adds operand order (evidence CE54 -> 920)")
        self.assertIn("set on CE54", out)  # banked exactly like a bare key, no special case
        self.assertIn("recipe:load-reorder: u32 address vars", net.facts("tf2", "CE54"))
        hit = net.facts("tf2", query="recipe:")
        self.assertIn("[CE54] recipe:load-reorder", hit)  # query=recipe: finds every recipe on the project
        # a re-record of the same key replaces, it never piles: one row in the facts table
        net.set_fact(alice, "tf2", "CE54", "recipe:load-reorder", "V2: the whole spelling menu, second edge")
        rows = net.store.all("SELECT value FROM facts k JOIN functions f ON f.id=k.function_id "
                             "WHERE f.name='CE54' AND k.key='recipe:load-reorder'")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["value"], "V2: the whole spelling menu, second edge")
        gone = net.set_fact(alice, "tf2", "CE54", "recipe:load-reorder", "")
        self.assertIn("removed", gone)
        self.assertNotIn("recipe:load-reorder", net.facts("tf2", "CE54"))

    # ------------------------------------------------------- protocol:<name>, on the project

    def test_protocol_keys_are_project_lessons(self):
        net, alice = self.net, self.alice
        net.set_fact(alice, "tf2", function="", fact="protocol:core",
                     value="probe-free-first, facts-before-grind, one claim at a time, release with notes")
        net.set_fact(alice, "tf2", function="", fact="protocol:on-end", value="my_claims empty before you finish")
        bank = net.facts("tf2")
        self.assertIn("[project] protocol:core: probe-free-first", bank)
        self.assertIn("[project] protocol:on-end: my_claims empty", bank)
        # the S3 caps stay honest with the new keys: narrowing by query= keeps working
        self.assertNotIn("protocol:on-end", net.facts("tf2", query="protocol:core"))
        removed = net.set_fact(alice, "tf2", function="", fact="protocol:on-end", value="")
        self.assertIn("removed", removed)
        self.assertNotIn("protocol:on-end", net.facts("tf2"))

    # ------------------------------------------------------- every other rule still stands

    def test_bad_keys_still_refused(self):
        net, alice = self.net, self.alice
        for bad in ("not a key!", "recipe with spaces", "x" * 33, ""):
            with self.assertRaises(NetworkError):
                net.set_fact(alice, "tf2", "CE54", bad, "v")
        # walls stay mark_wall's alone, colon or not
        with self.assertRaises(NetworkError):
            net.set_fact(alice, "tf2", "CE54", "wall", "regalloc: x")
        # and the walls-first ordering of the project read is untouched by namespaced keys
        net.mark_wall(alice, "tf2", "CE54", "regalloc", "two reload-scratch picks left")
        net.set_fact(alice, "tf2", "CE54", "recipe:shift-mask", "temp-held mask t=0xFFFFF01F loads first")
        listing = net.facts("tf2", "CE54")
        self.assertIn("wall:", listing)
        self.assertIn("recipe:shift-mask", listing)
        indexed = net.facts("tf2")
        self.assertLess(indexed.index("wall:"), indexed.index("recipe:"))  # walls still lead the project listing

    # ------------------------------------------------------- wiring and the docstrings

    def test_wiring_roster_and_docstrings(self):
        net, alice = self.net, self.alice
        self.assertEqual(tools.HANDLERS["set_fact"](net, alice, "tf2", "CE54", "recipe:load-reorder", "menu"),
                         net.set_fact(alice, "tf2", "CE54", "recipe:load-reorder", "menu"))
        self.assertIn("set_fact", tools.HANDLERS)
        self.assertNotIn("set_fact", tools.READ_ONLY)  # a write stays a write
        self.assertEqual(len(tools.HANDLERS), 57)  # no tool added: the convention rides set_fact as it is;
        # W2's near-miss funnel later made the surface 54, W3's fleet meter made it 55
        self.assertEqual(patchset.PATCH_GROUPS["shared memory"], ("history", "facts", "set_fact", "mark_wall"))
        docs = {}
        for node in ast.walk(ast.parse(Path(tools.__file__).read_text(encoding="utf-8"))):
            if isinstance(node, ast.AsyncFunctionDef) and isinstance(node.body[0], ast.Expr) \
                    and isinstance(node.body[0].value, ast.Constant):
                docs[node.name] = node.body[0].value.value
        self.assertIn("recipe:<shape>", docs["set_fact"])  # the convention said on one line
        self.assertIn("[A-Za-z0-9_-:]", docs["set_fact"])
        # the refusal names the charset it enforces, colon included
        try:
            net.set_fact(alice, "tf2", "CE54", "not a key!", "v")
            self.fail("refused")
        except NetworkError as e:
            self.assertIn("[A-Za-z0-9_-:]", str(e))


def _populate(net):
    """A tf2 project with the fixture functions (hand-made, no game data in app code)."""
    with net.store.tx() as db:
        db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
        pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
        db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                    "VALUES(?,1,'',NULL,'',0)", (pid,))
        for name, vram in (("CE54", 0x0880CE54), ("C24C", 0x0880C24C)):
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,'open',?,28,112,'',0)", (pid, name, vram))
    from decompnet import scoring
    scoring.compact_asm = lambda text, **kw: (text or "")[-6:]


if __name__ == "__main__":
    unittest.main(verbosity=2)
