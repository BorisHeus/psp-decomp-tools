"""S3 (context economy) tests: the read surfaces answer bounded and honestly — list_functions lists a
page and says exactly how many more there are whatever limit is asked for, search_notes and facts() say
what they don't show, facts walls are never cut, lookup_twin's whole map caps with the TRUE count in its
header and a tail that says how many pairs live off-page, and nothing about the tool surface changed:
no new tools, the read surfaces stay read-only, the docstring the roster parses is the same one line.
The code under test is the app's own; only third-party imports are stubbed (_stubs, plus mcp/anyio
for tools' wiring).

Run: python3 test_s3_context.py"""
import ast
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
# The engine (RomNetwork) additionally imports pc/scratch → ps2/symtab and ps2/debuginfo, which read more
# pyelftools submodules than _stubs pre-creates (elftools.elf.constants, elftools.common, ...). A meta-path
# finder fakes any elftools.* submodule the same _stubs way, after the real path finders, so a machine with
# real pyelftools still uses it and the shared stub file keeps its established surface.
import importlib.abc  # noqa: E402
import importlib.machinery  # noqa: E402

import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)


class _ElfStubLoader(importlib.abc.Loader):
    def create_module(self, spec):
        mod = _stubs._StubModule(spec.name)
        mod.__path__ = []
        return mod

    def exec_module(self, module):
        pass


class _ElfStubFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "elftools" or fullname.startswith("elftools."):
            return importlib.machinery.ModuleSpec(fullname, _ElfStubLoader())
        return None


sys.meta_path.append(_ElfStubFinder())
# ForkEngine (constructed by the engine core) imports forks/dtksplits, which imports yaml: stubbed the same
# _stubs way when the real one is absent.
_stubs._ensure("yaml")
sys.modules["yaml"].__path__ = []

for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                    ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                    ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)

from decompnet.app import patchset, tools  # noqa: E402
from decompnet.app.engine import RomNetwork  # noqa: E402  (list_functions lives on the engine's BriefMixin)
from decompnet.app.engine.briefs import LIST_MAX  # noqa: E402
from decompnet.network import FACTS_FOUND, NOTES_FOUND, TWIN_MAP_MAX  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})

N_FNS = 250  # more than any page the caps allow, so every tail in these tests is the real one


class ContextCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.net = net = RomNetwork(self.dir / "t.db", self.dir)
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                        "VALUES(?,1,'',NULL,'',0)", (pid,))
            for i in range(N_FNS):  # vram order is the listing order: fn_000 first, fn_249 last
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,'open',?,28,112,'',0)", (pid, f"fn_{i:03d}", 0x08800000 + 4 * i))
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('small','Small','mips','/tmp',?)", (CFG,))
            spid = db.execute("SELECT id FROM projects WHERE slug='small'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (spid,))
            for i in range(3):  # a second project under every cap: no tail is honest there
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,'open',?,28,112,'',0)", (spid, f"sm_{i:03d}", 0x08810000 + 4 * i))

    def tearDown(self):
        self.tmp.cleanup()

    def _fn_lines(self, text):
        return sum(1 for line in text.splitlines() if line.startswith("- "))

    # ------------------------------------------------------- list_functions: a page, honestly

    def test_list_functions_pages_with_honest_tail(self):
        net = self.net
        out = net.list_functions("tf2")  # the default is 40 of 250
        self.assertEqual(self._fn_lines(out), 40)
        self.assertIn(f"... and {N_FNS - 40} more functions in vram order beyond these 40 (open)", out)
        self.assertIn("(open): find_similar starts near one you know, get_function reads a single one, "
                      "claim_function picks work for you", out)
        five = net.list_functions("tf2", "open", 5)
        self.assertEqual(self._fn_lines(five), 5)
        self.assertIn(f"... and {N_FNS - 5} more functions in vram order beyond these 5 (open)", five)
        whole = net.list_functions("small")  # a page that fits: no tail, nothing said
        self.assertEqual(self._fn_lines(whole), 3)
        self.assertNotIn("... and", whole)
        self.assertIn("No matched functions.", net.list_functions("tf2", "matched"))

    def test_list_functions_lists_a_function_with_no_address(self):
        """A PC project's objects and a fork's files carry a function in a section or a source file, so `vram` is
        NULL: the listing says nothing about where it sits instead of failing on the format string."""
        with self.net.store.tx() as db:
            db.execute("UPDATE functions SET vram=NULL WHERE name='sm_001'")
        out = self.net.list_functions("small")
        self.assertEqual(self._fn_lines(out), 3)
        self.assertIn("- sm_001: 28 insns, open", out)
        self.assertIn("- sm_000 @0x08810000: 28 insns, open", out)

    def test_list_functions_output_capped_at_the_constant(self):
        out = self.net.list_functions("tf2", "open", 1_000_000)  # an absurd ask gets LIST_MAX, whole pages honest
        self.assertEqual(self._fn_lines(out), LIST_MAX)
        self.assertIn(f"... and {N_FNS - LIST_MAX} more functions in vram order beyond these {LIST_MAX} (open)", out)
        under = self.net.list_functions("small")  # a project under every cap is unchanged: no tail
        self.assertNotIn("... and", under)

    # ------------------------------------------------------- search_notes: says what it skips

    def test_search_notes_tail_counts_the_rest(self):
        net = self.net
        with net.store.tx() as db:
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            for i in range(NOTES_FOUND + 5):  # 25 notes hit, 20 shown: the 5 off-page are counted
                db.execute("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) "
                           "VALUES(?,NULL,NULL,?,?)", (pid, f"note {i}: needle in it", 1000.0 + i))
        out = net.search_notes("tf2", "needle")
        self.assertEqual(self._fn_lines(out), NOTES_FOUND)
        self.assertIn("... and 5 more notes older than these match 'needle'", out)
        narrow = net.search_notes("tf2", "note 3:")  # exactly one of the 25 hits
        self.assertEqual(self._fn_lines(narrow), 1)
        self.assertNotIn("... and", narrow)
        self.assertIn("No notes matching 'nofix'.", net.search_notes("tf2", "nofix"))

    # ------------------------------------------------------- facts: capped, walls never cut

    def test_facts_tail_and_walls_always_whole(self):
        net = self.net
        with net.store.tx() as db:
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            fns = db.execute("SELECT id FROM functions WHERE project_id=? ORDER BY vram", (pid,)).fetchall()
            for i, row in enumerate(fns[:FACTS_FOUND + 5]):  # 55 recipes: 50 shown, 5 counted off-page
                db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                           "VALUES(?,?,'recipe body',NULL,?)", (row["id"], f"recipe{i:02d}", 1000.0 - i))
            for row in fns[FACTS_FOUND + 5:]:  # 195 walls: never cut, every one listed
                db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) "
                           "VALUES(?,'wall','regalloc: parked',NULL,1.0)", (row["id"],))
        out = net.facts("tf2")
        self.assertIn("(walls never cut - they come in full)", out)
        self.assertGreaterEqual(self._fn_lines(out), 195 + FACTS_FOUND - 5)
        self.assertIn(f"... and 5 more facts beyond the newest {FACTS_FOUND}", out)
        self.assertTrue(out.splitlines()[0].startswith("- ["))  # the leading wall lines read like before
        self.assertIn("wall: regalloc: parked", out)
        narrow = net.facts("tf2", query="recipe body")
        self.assertEqual(self._fn_lines(narrow), FACTS_FOUND)  # narrowing caps what matched, tail honest
        self.assertIn(f"... and 5 more facts beyond the newest {FACTS_FOUND}", narrow)

    # ------------------------------------------------------- the twin map's whole map, capped

    def test_twin_whole_map_caps_with_true_count(self):
        net = self.net
        with net.store.tx() as db:
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            fns = db.execute("SELECT id FROM functions WHERE project_id=? ORDER BY vram", (pid,)).fetchall()
            for i, row in enumerate(fns[:TWIN_MAP_MAX + 5]):  # 105 pairs: 100 lines, header says 105
                db.execute("INSERT INTO project_twins(function_id,reference,ref_addr,spot,delta,verification,"
                           "agent_id,created_at) VALUES(?,NULL,?,'',NULL,'verified rows',NULL,?)",
                           (row["id"], f"BOOT_f_0899{i:04x}", 1000.0 + i))
        out = net.lookup_twin("tf2")
        self.assertIn(f"### Cross-game twins of tf2 ({TWIN_MAP_MAX + 5} recorded)", out)  # the TRUE count
        self.assertEqual(self._fn_lines(out), TWIN_MAP_MAX)
        self.assertIn(f"... and 5 more pairs in vram order beyond the first {TWIN_MAP_MAX}", out)
        small = net.lookup_twin("small")
        self.assertIn("No cross-game twins in small yet", small)  # under the cap: the E3 wording, no tail

    # ------------------------------------------------------- wiring: nothing moved, nothing added

    def test_roster_and_read_only_unchanged(self):
        net, alice = self.net, self.alice
        self.assertEqual(len(tools.HANDLERS), 57)  # S3 bounds answers, it adds no tool: 53 at its landing;
        # W2's near-miss funnel later made the surface 54, W3's fleet meter made it 55
        for t in ("list_functions", "search_notes", "facts", "lookup_twin", "history", "twin_candidates"):
            self.assertIn(t, tools.READ_ONLY)  # the bounded surfaces stay read-only
        self.assertNotIn("set_fact", tools.READ_ONLY)
        self.assertEqual(tools.HANDLERS["list_functions"](net, alice, "tf2", "open", 5),
                         net.list_functions("tf2", "open", 5))  # the limit kwarg passes through as before
        self.assertEqual(patchset.PATCH_GROUPS["the twin map"],
                         ("record_twin", "lookup_twin", "twin_candidates"))
        self.assertIn("the event feed", patchset.PATCH_GROUPS)  # every older group still in the roster

    def test_constants_and_the_docstring_the_roster_parses(self):
        self.assertEqual((LIST_MAX, FACTS_FOUND, TWIN_MAP_MAX, NOTES_FOUND), (200, 50, 100, 20))
        docs = {}
        for node in ast.walk(ast.parse(Path(tools.__file__).read_text(encoding="utf-8"))):
            if isinstance(node, ast.AsyncFunctionDef) and isinstance(node.body[0], ast.Expr) \
                    and isinstance(node.body[0].value, ast.Constant):
                docs[node.name] = node.body[0].value.value
        self.assertEqual(docs["list_functions"], "List functions by status: open, matched or all.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
