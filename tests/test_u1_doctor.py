"""U1 (patch survival and self-report) tests: app/patchset.py (the patch set's roster read by ast
from tools.py, no imports), the tool-patches line riding project_info (full vs a build whose
HANDLERS lost tools, i.e. what an app update leaves behind), and `decomp doctor` (the installed
entry point's own report: a complete tree exits 0, a tree missing its bridge or tools exits 1 and
names the fix). build-vibe.sh --check exercises the same parser from bash; verified in the session.

Run: python3 test_u1_doctor.py    (PYTHONPATH=<patched src> for everything; in-process like the E suites)"""
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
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
from decompnet.app import (
    patchset,  # noqa: E402
    tools,  # noqa: E402
)

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
TOOLS_PY = Path(decompnet.__file__).parent / "app" / "tools.py"


class FakeNet:
    """project_info's whole read surface, faked (the E-suite pattern: never the real app)."""

    def __init__(self):
        self.rangechecks = types.SimpleNamespace(active=lambda proj: [])
        self.knowledge = types.SimpleNamespace(for_prompt=lambda slug: "")
        self.ov = {"title": "TF2", "rom": {"game_code": "ULES-00925", "region": "EUR"},
                   "compiler": {"name": "mwccpsp-3.0.1-b219", "flags": ["-O3"]},
                   "compiler_ranges": [], "compilers": ["mwccpsp-3.0.1-b219", "psp-gcc-1.7.1"],
                   "matched": 14, "functions": 59640, "matched_bytes": 10, "bytes": 1000,
                   "attempts": 185866, "context_version": 7}

    def instructions(self, slug): return ""
    def overview(self, slug): return self.ov
    def fork_slug(self, slug): return ""
    def claim_order(self, slug): return ""
    def _project(self, slug): return None
    def walls_brief(self, slug): return ""   # U4: project_info's walls() pointer line (FakeNet stays flat)
    def waits_count(self, slug): return 0    # J12: project_info's hand-off count (flat here too)


class DoctorCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the roster parser

    def test_handlers_in_source_reads_the_real_and_fake_trees(self):
        have = patchset.handlers_in_source(TOOLS_PY)
        for tool in patchset.ALL_TOOLS:                      # the installed tree carries them all
            self.assertIn(tool, have)
        for core in ("project_info", "claim_function", "compile_and_diff"):
            self.assertIn(core, have)
        fx = Path(self.tmp.name)
        # the form our tools.py really uses (an annotated assignment of a dict literal)
        (fx / "ann.py").write_text('HANDLERS: dict[str, Callable[..., str]] = {\n    "a": 1,\n    "b": 2,\n}\n', encoding="utf-8")
        self.assertEqual(patchset.handlers_in_source(fx / "ann.py"), {"a", "b"})
        (fx / "plain.py").write_text('HANDLERS = {"x": 1}\n', encoding="utf-8")
        self.assertEqual(patchset.handlers_in_source(fx / "plain.py"), {"x"})
        (fx / "none.py").write_text('OTHER = {"y": 1}\n', encoding="utf-8")  # an update's unpatched shape
        self.assertEqual(patchset.handlers_in_source(fx / "none.py"), set())

    def test_patch_line_says_present_or_names_the_loss(self):
        full = patchset.patch_line(patchset.ALL_TOOLS)
        for label in patchset.PATCH_GROUPS:
            self.assertIn(label, full)
        self.assertIn("present.", full)
        hurt = patchset.patch_line(["history", "facts", "judge_info", "list_claims"])
        self.assertIn("MISSING from this build", hurt)
        for tool in ("set_fact", "mark_wall", "record_twin", "lookup_twin", "twin_candidates"):
            self.assertIn(tool, hurt)
        self.assertIn("./build-vibe.sh", hurt)               # the fix is named, not just the symptom
        self.assertIn("decomp stop", hurt)

    # ------------------------------------------------------------------ project_info carries it

    def test_project_info_carries_the_surface_line(self):
        net = FakeNet()
        out = tools.project_info(net, "tf2")
        self.assertIn("Tool patches:", out)
        self.assertIn("the claims board (list_claims)", out)
        self.assertIn("present.", out)
        real = dict(tools.HANDLERS)                          # an update that ate the twins patch:
        try:                                                # what the surface looks like afterwards
            for tool in ("record_twin", "lookup_twin", "twin_candidates", "list_claims"):
                tools.HANDLERS.pop(tool)
            hurt = tools.project_info(net, "tf2")
        finally:
            tools.HANDLERS.clear()
            tools.HANDLERS.update(real)
        self.assertIn("MISSING from this build", hurt)
        self.assertIn("record_twin", hurt)
        self.assertNotIn("present.", hurt)

    # ------------------------------------------------------------------ decomp doctor

    def test_doctor_exit_zero_on_the_patched_tree_it_runs_in(self):
        env = dict(os.environ, PYTHONPATH=str(Path(decompnet.__file__).parent.parent),
                   DECOMP_HOME=str(Path(self.tmp.name) / "home"))
        proc = subprocess.run([sys.executable, "-m", "decompnet.app.cli", "doctor"],
                             capture_output=True, text=True, env=env, timeout=60)
        out = proc.stdout
        self.assertEqual(proc.returncode, 0, out or proc.stderr)
        self.assertIn("vibe bridge", out)                     # the bridge is reported, not assumed
        for label in patchset.PATCH_GROUPS:
            self.assertIn(label, out)
        self.assertIn("patch set is complete", out)
        self.assertIn("not running", out)                    # and it says so about the app too

    def test_doctor_exit_one_and_names_the_fix_on_a_partial_tree(self):
        from decompnet.app import cli
        fx = Path(self.tmp.name) / "fakepkg"                 # a build an update left behind: no
        (fx / "app").mkdir(parents=True)                     # vibe.py, no twins patch, no claims tool
        (fx / "app" / "tools.py").write_text(
            'HANDLERS: dict[str, str] = {"project_info": None, "claim_function": None, "history": None}\n',
            encoding="utf-8")
        real_file, real_home = decompnet.__file__, os.environ.get("DECOMP_HOME")
        os.environ["DECOMP_HOME"] = str(Path(self.tmp.name) / "home")
        buf = io.StringIO()
        try:
            decompnet.__file__ = str(fx / "__init__.py")      # doctor reads THIS tree's sources
            with redirect_stdout(buf):
                rc = cli.main(["doctor"])
        finally:
            decompnet.__file__ = real_file
            if real_home is None:
                os.environ.pop("DECOMP_HOME", None)
            else:
                os.environ["DECOMP_HOME"] = real_home
        out = buf.getvalue()
        self.assertEqual(rc, 1)
        self.assertIn("vibe bridge", out)
        self.assertIn("MISSING", out)
        for tool in ("facts", "judge_info", "record_twin", "list_claims"):
            self.assertIn(tool, out)
        self.assertIn("./build-vibe.sh", out)                # the fix, verbatim
        self.assertIn("decomp stop", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
