"""X1 (the project stack) tests: compare_projects pairs this project's functions with the reference's by
address and reads them in buckets (byte-identical with immediates masked, matched-in-reference replay
candidates, matched-here reverse hands, parked bests, no counterpart), the reference is chosen at call
time or by the project's config key, the delta is this-project-minus-reference like record_twin's. Covered
too: the read really is read-only (no sweep, no events), and the wiring (handler, READ_ONLY, roster, the
tool's docstring).

Run: python3 test_x1_stack.py"""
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

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [], "range_checks": []})


def add(net, slug, fn, status="open", asm="", **cols):
    """Register a project function straight into the store (the fixture boards never touch the engine)."""
    with net.store.tx() as db:
        pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
        db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,best_source,"
                   "matched_source) VALUES(?,?,?,?,28,112,?,0,?,?)",
                   (pid, fn, status, cols.get("vram"), asm, cols.get("best_source", ""),
                   cols.get("matched_source", "")))


class StackCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = Network(Path(self.tmp.name) / "t.db")
        with self.net.store.tx() as db:
            for slug in ("tf2", "tf2us", "tf2jp"):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?, 'P', 'mips', '/tmp', ?)",
                           (slug, CFG))
        # the shapes a stacked pair takes: identical streams (immediates AND branch labels differ),
        # matched there, matched here, parked on one side, and the SceCcc-region block far away
        add(self.net, "tf2", "func_a", asm="lui $v0, 0x880\naddiu $v0, $v0, 0x1234", vram=0x08801000)
        add(self.net, "tf2us", "func_a", asm="lui $v0, 0x880\naddiu $v0, $v0, 0x5678", vram=0x08801000)
        add(self.net, "tf2", "func_b", asm="lw $s0, 4($sp)\njr $ra", vram=0x08801100)
        add(self.net, "tf2us", "us_func_b", status="matched", asm="jr $ra\nnop",
            vram=0x08801100, matched_source="int f(void){return 0;}")
        add(self.net, "tf2", "func_c", status="matched", asm="jr $ra\nnop",
            vram=0x08801200, matched_source="int g(void){return 1;}")
        add(self.net, "tf2us", "func_c", asm="lw $s0, 4($sp)\njr $ra", vram=0x08801200)
        add(self.net, "tf2", "func_d", asm="lw $s0, 8($sp)\naddiu $s0, $s0, 1", vram=0x08801300,
            best_source="int h(void){return 2;}")
        add(self.net, "tf2us", "func_d", asm="", vram=0x08801300)          # no asm on record: never identical
        add(self.net, "tf2", "func_e", asm="jr $ra\nnop", vram=0x08801400)  # no counterpart over there
        add(self.net, "tf2", "func_f", asm="beq $s0, $s1, L_0880cdb4", vram=0x0E041000)
        add(self.net, "tf2us", "func_f", asm="beq $s0, $s1, L_0880ce54", vram=0x0E041000)
        add(self.net, "tf2", "fork_h", asm="jr $ra\nnop", vram=None)       # no vram: no address arithmetic
        add(self.net, "tf2jp", "func_a", asm="lui $v0, 0x880\naddiu $v0, $v0, 0x1234", vram=0x08801400)

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- the five buckets
    def test_identical_counts_mask_immediates_and_labels(self):
        text = self.net.compare_projects("tf2", "tf2us")
        self.assertIn("### tf2 against tf2us (delta +0x0)", text)
        self.assertIn("- 2 of 6 byte-identical by address: instruction streams equal, immediates masked", text)

    def test_replay_names_the_feedstock_and_the_other_side(self):
        text = self.net.compare_projects("tf2", "tf2us")
        self.assertIn("- 1 matched in tf2us but not here: their matched C replays against your functions", text)
        self.assertIn("  - func_b (28 insns) (there: us_func_b)", text)

    def test_reverse_parked_alone_and_vramless_buckets(self):
        text = self.net.compare_projects("tf2", "tf2us")
        self.assertIn("- 1 matched here that tf2us lacks (the reverse hand", text)
        self.assertIn("- 1 paired with a parked best on one side", text)
        self.assertIn("- 1 with no counterpart at this delta", text)
        self.assertIn("- 1 without vram (no address arithmetic", text)

    def test_region_lines_group_by_block(self):
        text = self.net.compare_projects("tf2", "tf2us")
        self.assertIn("0x8800000 block: 1 identical, 1 replay candidates, 1 no counterpart", text)
        self.assertIn("0xE040000 block: 1 identical", text)

    # ------------------------------------------------------------------- the delta
    def test_delta_pairs_shifted_builds(self):
        zero = self.net.compare_projects("tf2", "tf2jp")            # tf2jp sits +0x400 over
        self.assertIn("- 0 of 6 byte-identical by address", zero)
        # func_e's address picks up tf2jp's shifted func_a at delta 0: a PAIR, just not identical
        self.assertIn("- 5 with no counterpart at this delta", zero)
        shifted = self.net.compare_projects("tf2", "tf2jp", "-0x400")   # this vram minus the reference's
        self.assertIn("(delta -0x400)", shifted)
        self.assertIn("- 1 of 6 byte-identical by address", shifted)

    # -------------------------------------------------------------------- the errors
    def test_errors_self_unknown_and_defaultless(self):
        with self.assertRaises(NetworkError) as hit:
            self.net.compare_projects("tf2", "tf2")              # itself: not a comparison
        self.assertIn("itself: the stack needs a DIFFERENT project", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.compare_projects("tf2", "nowhere")           # unknown reference
        self.assertIn("no project 'nowhere'", str(hit.exception))
        with self.assertRaises(NetworkError) as hit:
            self.net.compare_projects("tf2")                      # no default either
        self.assertIn('config key "reference" to make one the default', str(hit.exception))

    def test_config_key_makes_the_default_reference(self):
        with self.net.store.tx() as db:                           # the project's own config carries it
            cfg = json.loads(CFG)
            cfg["reference"] = "tf2us"
            db.execute("UPDATE projects SET config=? WHERE slug='tf2'", (json.dumps(cfg),))
        text = self.net.compare_projects("tf2")                  # no reference named at call time
        self.assertIn("### tf2 against tf2us (delta +0x0)", text)

    # ----------------------------------------------------------------- read-only really
    def test_reads_sweep_nothing_and_write_nothing(self):
        with self.net.store.tx() as db:                           # a lease long past its time
            fid = db.execute("SELECT id FROM functions WHERE name='func_a' AND project_id=("
                             "SELECT id FROM projects WHERE slug='tf2')").fetchone()["id"]
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fid, 1, 100.0, 200.0))
        one = self.net.compare_projects("tf2", "tf2us")
        two = self.net.compare_projects("tf2", "tf2us")
        self.assertEqual(one, two)                                 # a pure read answers the same twice
        left = self.net.store.one("SELECT COUNT(*) AS n FROM claims")["n"]
        self.assertEqual(left, 1)                                  # the sweep never ran: the lease survives
        self.assertFalse(self.net.store.one("SELECT COUNT(*) AS n FROM events WHERE kind='expired'")["n"])

    def test_empty_reference_answers_honestly(self):
        with self.net.store.tx() as db:                           # a project with no functions at all
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('bare', 'P', 'mips', '/tmp', ?)",
                       (CFG,))
        text = self.net.compare_projects("tf2", "bare")
        self.assertIn("Nothing to stack against: no functions on record in bare.", text)

    # ------------------------------------------------------------------------ wiring
    def test_handler_read_only_roster_and_route(self):
        agent = self.net.authenticate(self.net.register_agent("alice", "Boris"))
        out = tools.HANDLERS["compare_projects"](self.net, agent, "tf2", "tf2us")
        self.assertIn("### tf2 against tf2us", out)              # the same read, through the handler
        self.assertIn("compare_projects", tools.READ_ONLY)
        self.assertEqual(patchset.PATCH_GROUPS["the project stack"], ("compare_projects",))

    def test_the_tool_docstring_teaches_the_stack(self):
        tree = ast.parse(Path(tools.__file__).read_text())
        doc = ast.get_docstring(next(n for n in ast.walk(tree)
                                     if isinstance(n, ast.AsyncFunctionDef) and n.name == "compare_projects"))
        self.assertIn("replays against yours", doc)
        self.assertIn("through this project's own symbols", doc)
        self.assertIn("Nothing is claimed, changed or written", doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
