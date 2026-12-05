#!/usr/bin/env python3
"""J2 (the teaching refusal) tests, cut from the fleet's own evidence: four workers across four
sessions were refused by share_knowledge's compiler-attribution guard and each burned turns
finding out what it caught — one retried with the compiler word hidden, another found by trial
that even a "-O0" deep in a header trips it. The flat line named neither the fragment nor the
class nor the way out. The patch keeps the guard exactly as it was (attribution is settled by the
compiler map's evidence, not by two models agreeing) and makes the refusal teach in one turn:
it quotes the fragment the guard caught, names its class (compiler wording, a toolchain name, a
flag), gives the source-shape rephrasing, points the build question at try_compiler /
compiler_map / suggest(...), and hands function-level observations to set_fact. The suite drives
the REAL share through the REAL invoke path (a P4-style sqlite fixture on a real Network; only
third-party imports are stubbed) and proves: each class is named with its fragment, all three
roads appear, the error surface a built-in worker reads carries the teaching, a clean
source-shape proposal still lands as a proposal, the wiring tokens sit in the shipped source,
and the roster is untouched. HANDLERS 57, PATCH_GROUPS 16.

Run: python3 tests/test_j2_refusal.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j2_refusal.py   # roster check"""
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


def find_src() -> Path:
    if v := __import__("os").environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((Path(__file__).resolve().parent.parent / "build").glob("decompdecomp-*/src")):
        return found
    tree = Path(__file__).resolve().parent.parent / "src"  # the tree these tests run in
    if (tree / "decompnet").is_dir():
        return tree
    return Path("/nonexistent")  # the roster check will say so honestly


sys.path.insert(0, str(find_src()))

from decompnet.app import patchset, tools  # noqa: E402
from decompnet.app.knowledge import Knowledge  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"kind": "rom", "compiler": {"toolchain": "mwccpsp-3.0.1-b219"}})


class _Sentinel:
    """A counting Progress: every sync lands as (slug, forced) — the stat storm never runs."""

    def __init__(self):
        self.calls = []

    def sync(self, slug, force=False, **kw):
        self.calls.append((slug, bool(force)))
        return False


KNOWN = {"builds", "variables"}


def roster_counts() -> tuple[int, int]:
    return len(tools.HANDLERS), len(patchset.PATCH_GROUPS)


class RefusalCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.apple = net.authenticate(net.register_agent("apple-1", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            self.pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                        "VALUES(?,1,'',NULL,'',0)", (self.pid,))
        net.knowledge = Knowledge(net)
        net.progress = _Sentinel()
        self._saved_tools = tools.project_tools
        tools.project_tools = lambda net, slug, agent=None, include_disabled=False: list(tools.HANDLERS)
        self.addCleanup(self._restore)

    def _restore(self):
        tools.project_tools = self._saved_tools
        self.tmp.cleanup()

    def _refused(self, text) -> str:
        with self.assertRaises(NetworkError) as raised:
            tools._invoke(self.net, self.apple, "tf2", "share_knowledge", {"text": text})
        return str(raised.exception)

    # --------------------------------------------------- the refusal names what it caught

    def test_a_toolchain_name_is_named_with_its_fragment(self):
        msg = self._refused("the snc headers at the ROM's top say it: built by snc, all of it")
        self.assertIn('a toolchain name ("snc")', msg)
        self.assertIn("compiler map settles it with evidence", msg)

    def test_a_flag_buried_in_a_header_is_named_too(self):
        msg = self._refused("the header ends with a magic -O0 stamp before the entry point")
        self.assertIn('a compiler flag ("-O0")', msg)

    def test_plain_wording_is_named_as_wording(self):
        msg = self._refused("the compiled blob smells of handwritten assembly")
        self.assertIn('compiler wording ("compiled")', msg)

    def test_the_three_honest_roads_appear_in_order(self):
        msg = self._refused("this whole file matches gcc scheduling exactly")
        self.assertIn("Say what the SOURCE does instead", msg)
        self.assertIn("try_compiler, compiler_map or suggest(...)", msg)
        self.assertIn("set_fact(function, fact, value)", msg)
        self.assertIn("attribution agreed by two models is still not evidence", msg)

    def test_the_error_surface_a_worker_reads_carries_the_teaching(self):
        out = tools.call(self.net, self.apple, "tf2", "share_knowledge",
                         {"text": "matches MWCC scheduling, every one of them"})
        self.assertTrue(out.startswith("error: which compiler built what"), out)
        self.assertIn('a toolchain name ("MWCC")', out)

    # --------------------------------------------------- the guard never widened

    def test_a_source_shape_proposal_lands_normally(self):
        out = tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                            {"text": "every case arm takes its target from the jump table at the unit's base"})
        self.assertIn("Proposed as #1", out)

    def test_wiring_tokens_sit_in_the_shipped_source(self):
        src = (find_src() / "decompnet" / "app" / "knowledge.py").read_text()
        self.assertIn("def _compiler_refusal(text: str) -> str:", src)
        self.assertIn("raise NetworkError(_compiler_refusal(text))", src)
        self.assertIn("four workers each burned turns", src)  # the docstring keeps the evidence

    def test_roster_untouched(self):
        src = find_src()
        if not (src / "decompnet" / "app" / "tools.py").exists():
            self.skipTest("run ./build-vibe.sh or set DECOMP_SRC first")
        self.assertEqual(roster_counts(), (57, 16))


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(RefusalCase)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print(f"{result.testsRun} ran, {len(result.failures) + len(result.errors)} failed")
    return 1 if result.failures or result.errors else 0


if __name__ == "__main__":
    sys.exit(main())
