#!/usr/bin/env python3
"""W10 (the export meter) tests: the export tree's dry-run census — export.py writes a rebuildable
source tree, but the readiness of what it would write lived only on the project page. export_status()
is that endgame as ONE READ: the matched fraction overall and per module (the unit column the map and
briefs already group by), naming coverage (the auto labels the export would carry as-is, the
rename_symbol queue), and the last export's verify state when the project's save has one. A pure store
read — the export itself still runs from the app, nothing is written and nothing is built by the call;
a non-identical state says itself, and an empty project says so instead of dividing by zero.
READ_ONLY, so it rides reads' throttled sync (H3's lane). Roster: HANDLERS 57, PATCH_GROUPS 16
(W8's deep permuter moved 56/15, W10's export meter finished the move).

Run: python3 tests/test_w10_export.py"""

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

import json  # noqa: E402

import decompnet  # noqa: E402
from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
SOME_C = "void f(void) {\n    return;\n}\n"


def add_project(db, slug, config=CFG):
    db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,'mips','/tmp',?)",
               (slug, slug.upper(), config))
    pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
    db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
               "VALUES(?,1,'',NULL,'',0)", (pid,))
    return pid


class Exportmeter(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = Network(Path(self.tmp.name) / "t.db")
        self.alice = self.net.authenticate(self.net.register_agent("alice", "Boris"))
        # tf2: mixed units, an auto-labeled function, auto data, a set-aside ASM stub, a verified export
        exported = json.dumps({"compiler": {"toolchain": "mwccpsp"}, "export": {"t": time.time() - 60,
                            "path": "/games/tf2/source", "identical": True, "matched": 2}})
        broken = json.dumps({"compiler": {"toolchain": "mwccpsp"}, "export": {"t": time.time() - 600,
                            "path": "/other/source", "identical": False, "matched": 1}})
        with self.net.store.tx() as db:
            self.tf2 = add_project(db, "tf2", exported)
            for name, unit, status, size in (("BOOT_main", "BOOT", "matched", 100),
                                             ("BOOT_init", "BOOT", "matched", 50),
                                             ("BOOT_loop", "BOOT", "open", 80),
                                             ("INIT_start", "INIT", "matched", 40),
                                             ("func_08801234", "", "open", 60),
                                             ("asm_stub", "BOOT", "asm", 10)):
                db.execute("INSERT INTO functions(project_id,name,unit,status,n_insns,size,asm,attempts,"
                           "matched_source,best_source) VALUES(?,?,?,?,10,?,'',0,?, '')",
                           (self.tf2, name, unit, status, size,
                            SOME_C if status == "matched" else None))
            db.execute("INSERT INTO symbols(project_id,name,address,size,kind) VALUES(?,?,?,?,?)",
                       (self.tf2, "gPlayer", 0x088EA000, 4, "data"))
            db.execute("INSERT INTO symbols(project_id,name,address,size,kind) VALUES(?,?,?,?,?)",
                       (self.tf2, "D_088EA738", 0x088EA738, 4, "data"))
            db.execute("INSERT INTO symbols(project_id,name,address,size,kind) VALUES(?,?,?,?,?)",
                       (self.tf2, "loc_000012", 0x000012, 4, "code"))  # a local label, not a data gap
            # clean: everything named and matched, no export yet
            self.clean = add_project(db, "clean")
            db.execute("INSERT INTO functions(project_id,name,unit,status,n_insns,size,asm,attempts,"
                       "matched_source,best_source) VALUES(?, 'Game_run', 'GAME', 'matched', 10, 70, "
                       "'', 0, ?, '')", (self.clean, SOME_C))
            # badexp: one matched, an export that did NOT verify identical
            self.badexp = add_project(db, "badexp", broken)
            db.execute("INSERT INTO functions(project_id,name,unit,status,n_insns,size,asm,attempts,"
                       "matched_source,best_source) VALUES(?, 'Hard_one', '', 'matched', 10, 70, "
                       "'', 0, ?, '')", (self.badexp, SOME_C))
            # empty: no functions at all
            self.empty = add_project(db, "empty")

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------- the roster move

    def test_roster_and_read_lane(self):
        self.assertEqual(len(tools.HANDLERS), 57)          # W10's export_status is the new tool
        self.assertEqual(len(patchset.PATCH_GROUPS), 16)   # and "the export meter" the new group
        self.assertEqual(patchset.PATCH_GROUPS["the export meter"], ("export_status",))
        self.assertIn("export_status", tools.READ_ONLY)     # a pure read: nothing written, nothing built
        self.assertNotIn("export_status", tools.HEAVY_TOOLS)
        self.assertIn("export_status", tools.tool_names(False))
        self.assertTrue(patchset.patch_line(tools.HANDLERS).endswith(
            "the deep permuter (deep_permute), the export meter (export_status) present."))

    # ------------------------------------------------------------- the census

    def test_overall_and_module_lines(self):
        out = self.net.export_status("tf2")
        self.assertIn("### Export readiness of tf2: the dry-run census", out)
        # 3 matched of 4 in the build (asm_stub set aside, sized functions only)
        self.assertIn("3 of 5 functions matched (60.0%)", out)
        self.assertIn("190 of 330 bytes of the game's own code", out)
        self.assertIn("1 set aside", out)
        self.assertIn("By module (unit: matched/total, matched bytes of total):", out)
        self.assertIn("- BOOT: 2/3, 150 of 230 bytes", out)   # bytes-first order: BOOT leads
        self.assertIn("- INIT: 1/1, 40 of 40 bytes", out)
        self.assertIn("- (no unit named): 0/1, 0 of 60 bytes", out)

    def test_naming_coverage_names_the_queue(self):
        out = self.net.export_status("tf2")
        self.assertIn("Naming: 1 function(s) still carry auto labels (func_08801234)", out)
        self.assertIn("rename_symbol retires each; 1 data symbol(s) are auto-named", out)
        self.assertNotIn("loc_000012", out)  # a local label is not a data naming gap
        clean = self.net.export_status("clean")
        self.assertIn("Naming: every function and data symbol carries its real name.", clean)

    def test_last_export_verify_state(self):
        out = self.net.export_status("tf2")
        self.assertIn("Last export: rebuilds byte-identical, matched then: 2 ", out)
        self.assertIn("at /games/tf2/source", out)
        bad = self.net.export_status("badexp")
        self.assertIn("Last export: did NOT rebuild identical, matched then: 1 ", bad)
        self.assertIn("at /other/source", bad)
        clean = self.net.export_status("clean")
        self.assertIn("No export yet: export from the app writes the tree, and this line carries its verify", clean)

    def test_empty_project_answers_honestly(self):
        self.assertIn("No function in empty yet: the census reads the store the export would build from, "
                      "and it's empty.", self.net.export_status("empty"))

    # ------------------------------------------------------------- wiring tokens

    def test_wiring_tokens(self):
        np = (Path(decompnet.__file__).parent / "network.py").read_text()
        for token in ('def export_status(self, project: str | None = None) -> str:',
                      'from .rom.symbols import AUTO_NAME',
                      'last = cfg.get("export") or {}',
                      'ORDER BY bytes DESC, unit',
                      "lines.extend(f\"- {(r['unit'] or '(no unit named)')}: {r['matched']}/{r['total']}, \"",
                      'did NOT rebuild identical'):
            self.assertIn(token, np)
        tp = (Path(tools.__file__)).read_text()
        for token in ('"export_status": lambda net, agent, slug: net.export_status(slug),',
                      'async def export_status(ctx: Context) -> str:',
                      '"near_misses", "fleet_stats", "export_status"})  # W10: the census is a read'):
            self.assertIn(token, tp)
        ps = (Path(patchset.__file__)).read_text()
        self.assertIn('"the export meter": ("export_status",),', ps)


if __name__ == "__main__":
    unittest.main(verbosity=0)
