"""W1 (probe batch) tests: try_compiler's grid — several candidate spellings in ONE call, each probed
exactly like a single call (nothing scored or banked; the probe ledger is all that changes), ONE answer
ranked best first (a match on top with its suggest line, the closest miss's rows, the cap's honest tail),
the single-source path byte-identical to before, honest format errors, the fork refusal, and the wiring
(the MCP signature and HANDLERS thread grid; no new tools; the docstring the roster parses keeps its head).

Run: python3 test_w1_batch.py"""
import ast
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
# The engine (RomNetwork) imports pc/scratch -> ps2/symtab and forks/dtksplits -> yaml: the S3 suite's
# meta-path finder fakes any elftools.* submodule the same _stubs way, so the shared stub file keeps its
# established surface.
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
_stubs._ensure("yaml")
sys.modules["yaml"].__path__ = []

for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                    ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                    ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)

from decompnet.app import tools  # noqa: E402
from decompnet.app.engine import (
    RomNetwork,  # noqa: E402
    compilers,  # noqa: E402
)
from decompnet.app.engine.compilers import GRID_MAX  # noqa: E402
from decompnet.network import NetworkError  # noqa: E402

CFG = json.dumps({"platform": "psp", "compiler": {"toolchain": "mwccpsp-3.0.1-b219",
                                                  "flags": ["-O3", "-sdatathreshold 0"]}})
TC = "mwccpsp-3.0.1-b219"


class D:
    """The judge's scored diff, faked: what _judge_with hands back for a compiling candidate."""

    def __init__(self, score, percent):
        self.score, self.percent = score, percent

    def render(self, context=0, max_rows=0):
        return f"ROWS(context={context}, max_rows={max_rows})"


MATCHED = object()


class GridCase(unittest.TestCase):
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
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?, 'CE54', 'open', 0x0880CE54, 28, 112, '', 0)", (pid,))
        self.table = {}  # candidate C -> D(...) | MATCHED | a compile-fail string
        self.judged = []
        net._judge_with = self.judge

    def tearDown(self):
        self.tmp.cleanup()

    def judge(self, proj, fn, toolchain, flags, source):
        """The judge's stand-in: every argument visible to the test, one row per candidate."""
        self.judged.append(source)
        beh = self.table.get(source, "uncompilable C: this candidate was not tabled")
        if isinstance(beh, str):
            return False, None, beh
        if beh is MATCHED:
            return True, D(0, 100.0), ""
        return False, beh, ""

    def probes(self):
        return self.net.store.all("SELECT label, score, matched FROM probes ORDER BY id")

    # ------------------------------------------------------------------ one call, the whole story

    def test_grid_ranks_match_first_with_its_suggest_line(self):
        missing = self.net.store.one("SELECT best_source FROM functions WHERE name='CE54'")["best_source"]
        self.assertIsNone(missing)
        self.table.update({"int winner;": MATCHED, "int mid;": D(305, 78.9),
                           "int broken;": "E Line 3: syntax error near ';'"})
        out = self.net.try_compiler(self.alice, "tf2", "CE54", TC, grid="""### while-one
int winner;
### goto-head
int mid;
### bad-call
int broken;""")
        self.assertEqual(self.judged, ["int winner;", "int mid;", "int broken;"])  # one call, every candidate
        self.assertIn("### probe grid on CE54: 3 spellings under", out)
        self.assertIn("best first (a match ranks on top with its suggest line; every candidate probed exactly "
                      "like try_compiler, and history() lists each with its label", out)
        self.assertTrue(out.startswith("### probe grid on CE54"), out[:60])
        self.assertIn("1. while-one: MATCHES the game byte for byte. Suggest it: "
                      'suggest(compiler="%s", flags="-O3 -sdatathreshold 0", function="CE54"' % TC, out)
        self.assertLess(out.index("1. while-one"), out.index("2. goto-head: score 305 (78.9%), not a match"))
        self.assertLess(out.index("2. goto-head"), out.index("3. bad-call: doesn't compile: "
                                                             "E Line 3: syntax error near ';'"))
        self.assertNotIn("the closest miss", out)              # a match answers: no miss dump rides
        # scored and banked NOTHING: the probe ledger is all that changed
        self.assertEqual([(r["label"], r["score"], r["matched"]) for r in self.probes()],
                         [("while-one", 0, 1), ("goto-head", 305, 0), ("bad-call", None, 0)])
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM attempts")["n"], 0)
        self.assertIsNone(self.net.store.one("SELECT best_source FROM functions WHERE name='CE54'")["best_source"])

    def test_grid_without_a_match_ranks_by_score_and_shows_the_closest_rows(self):
        self.table.update({"int high;": D(456, 65.1), "int low;": D(122, 92.4),
                           "int bust;": "E Line 1: no semicolon"})
        out = self.net.try_compiler(self.alice, "tf2", "CE54", TC, flags="-O1", grid="""### highbank
int high;
### lowbank
int low;
### busted
int bust;""")
        self.assertIn("### probe grid on CE54: 3 spellings under", out)
        self.assertIn("-O1", out.splitlines()[0])
        self.assertLess(out.index("1. lowbank: score 122 (92.4%), not a match"),
                        out.index("2. highbank: score 456 (65.1%), not a match"))
        self.assertLess(out.index("2. highbank"), out.index("3. busted: doesn't compile"))
        self.assertIn("the closest miss (lowbank)'s rows:", out)
        self.assertIn("ROWS(context=1, max_rows=20)", out)     # the miss dump rides, bounded
        self.assertNotIn("Suggest it", out)                   # nothing matched: no suggest line
        self.assertEqual([r["label"] for r in self.probes()], ["highbank", "lowbank", "busted"])

    def test_single_source_path_is_unchanged(self):
        self.table.update({"int solo;": D(920, 87.4), "int winner;": MATCHED})
        out = self.net.try_compiler(self.alice, "tf2", "CE54", TC, source="int solo;", label="solo-try")
        self.assertNotIn("### probe grid", out)
        self.assertIn("score 920 (87.4%), not a match", out)
        self.assertIn("ROWS(context=1, max_rows=40)", out)     # the single miss keeps its fuller dump
        row = self.probes()[0]
        self.assertEqual((row["label"], row["score"]), ("solo-try", 920))
        out = self.net.try_compiler(self.alice, "tf2", "CE54", TC, source="int winner;", label="w")
        self.assertIn("MATCHES the game byte for byte. Suggest it: suggest(compiler=", out)
        with self.assertRaises(NetworkError) as hit:          # source and grid are alternatives
            self.net.try_compiler(self.alice, "tf2", "CE54", TC, source="int solo;",
                                  grid="### one\nint winner;")
        self.assertIn("pass either source (one spelling) or grid (the many), not both", str(hit.exception))
        self.assertEqual(len(self.probes()), 2)               # the conflict judged nothing

    # ------------------------------------------------------------------ the honest errors and caps

    def test_grid_format_errors(self):
        with self.assertRaises(NetworkError) as hit:          # C before the first name
            self.net.try_compiler(self.alice, "tf2", "CE54", TC, grid="int a;\nint b;")
        self.assertIn('a grid names every candidate first: one "### <label>" line before its C', str(hit.exception))
        with self.assertRaises(NetworkError) as hit:          # a header with no name
            self.net.try_compiler(self.alice, "tf2", "CE54", TC, grid="###\nint a;")
        self.assertIn('a grid names every candidate first', str(hit.exception))
        with self.assertRaises(NetworkError) as hit:          # a candidate without its C
            self.net.try_compiler(self.alice, "tf2", "CE54", TC, grid="### one\nint a;\n### two")
        self.assertIn("a grid candidate has no C: every '### <label>' line needs its spelling after it",
                      str(hit.exception))
        with self.assertRaises(NetworkError) as hit:          # headers, nothing else
            self.net.try_compiler(self.alice, "tf2", "CE54", TC, grid="### only")
        self.assertIn("a grid candidate has no C", str(hit.exception))
        self.assertEqual(self.judged, [])                     # nothing judged on a bad grid

    def test_grid_cap_cuts_honestly(self):
        self.assertEqual(GRID_MAX, 12)
        self.table.update({f"int v{i:02d};": D(100 + i, 90.0) for i in range(15)})
        out = self.net.try_compiler(self.alice, "tf2", "CE54", TC,
                                   grid="\n".join(f"### s{i:02d}\nint v{i:02d};" for i in range(15)))
        self.assertEqual(len(self.judged), GRID_MAX)          # 12 judged, 3 cut
        self.assertIn("### probe grid on CE54: 12 spellings under", out)
        self.assertIn("... and 3 more candidates were cut: 12 max per grid (finish them in a second call)", out)
        self.assertEqual(len(self.probes()), GRID_MAX)

    def test_fork_project_refuses_the_grid_honestly(self):
        self.table.update({"int a;": MATCHED})
        real = self.net.fork_slug
        self.net.fork_slug = lambda slug: "fakefork"          # a fork: each file keeps its own compiler
        try:
            with self.assertRaises(NetworkError) as hit:
                self.net.try_compiler(self.alice, "tf2", "CE54", TC, grid="### one\nint a;")
            self.assertIn("a grid probes spellings under one compiler; a fork's files each keep their own",
                          str(hit.exception))
            self.assertEqual(self.judged, [])
        finally:
            self.net.fork_slug = real

    # ------------------------------------------------------------------------------- wiring

    def test_wiring_threads_grid_and_keeps_the_roster(self):
        seen = {}

        class FakeNet:
            def try_compiler(self, agent, slug, function, compiler, flags, source, label, grid):
                seen.update(grid=grid, label=label, source=source, function=function)
                return "ok"

        out = tools.HANDLERS["try_compiler"](FakeNet(), None, "tf2", "CE54", TC, "-O1", "int s;", "l",
                                             "### one\nint a;")
        self.assertEqual(out, "ok")
        self.assertEqual(seen["grid"], "### one\nint a;")
        self.assertEqual(seen["source"], "int s;")
        tree = ast.parse(Path(tools.__file__).read_text())
        fn = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "try_compiler")
        self.assertIn("grid", [a.arg for a in fn.args.args])
        doc = ast.get_docstring(fn)
        self.assertTrue(doc.startswith("Compile a function's C with another compiler and flags and see the diff, "
                                       "recording nothing"), doc[:80])   # the roster-parsed head unchanged
        self.assertIn('"### <label>" line before each C', doc)
        self.assertIn("grid=grid", ast.unparse(fn))           # the run() call threads the argument
        engine_src = Path(compilers.__file__).read_text()
        self.assertIn("GRID_MAX = 12", engine_src)
        self.assertIn("ranked best first", engine_src)
        self.assertNotIn("try_compiler", tools.READ_ONLY)     # still heavy: the write side makes every compile
        self.assertIn("try_compiler", tools.HEAVY_TOOLS)


if __name__ == "__main__":
    unittest.main(verbosity=2)
