"""U4 (the wall-to-unlock ledger) tests: walls() is the board that groups every walled function by the
unlock its wall names - parked bests counted ("resubmit verbatim when it lands"), each "#NN" unlock
cross-referenced against the project's live suggestions and range checks (open, in flight, already
settled: a landed unlock says so, a dismissed one says the wall stands), no-unlock walls gathered with
the re-mark hint, matched functions left out, mark_wall's answer pointing at the board, walls_brief()
riding project_info, and the wiring: handler, READ_ONLY, roster, source. The code under test is the
app's own; only third-party imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_u4_walls.py"""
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

# the project's live ask-the-user state, exactly as judge_info reads it: three suggestions in
# different states and two range checks (one in flight, one long settled)
CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [
                      {"id": 28, "status": "open", "toolchain": "psp-gcc-1.3.1", "flags": ["-O1"],
                       "ranges": [[524316, 524416]], "text": "the Allegrex-toolchain range"},
                      {"id": 29, "status": "applied", "toolchain": "psp-gcc-1.3.1", "flags": ["-O1"],
                       "ranges": [[8912896, 8921088]], "text": "applied a while ago"},
                      {"id": 30, "status": "dismissed", "toolchain": "psp-gcc-2.0", "flags": [],
                       "ranges": [], "text": "refuted"}],
                  "range_checks": [
                      {"id": 47, "status": "checking", "suggestion": 28, "toolchain": "psp-gcc-1.3.1",
                       "flags": ["-O1"], "spans": [[524316, 524416]]},
                      {"id": 48, "status": "confirmed", "suggestion": 29, "toolchain": "psp-gcc-1.3.1",
                       "flags": ["-O1"], "spans": [[8912896, 8921088]]}]})


class WallsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        fns = [f"func_{i:03d}" for i in range(11)]
        with net.store.tx() as db:
            for slug, conf in (("tf2", CFG),
                                ("plain", json.dumps({"compiler": json.loads(CFG)["compiler"],
                                                      "suggestions": [], "range_checks": []}))):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                           (slug, "P", "mips", "/tmp", conf))
                proj = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (proj,))
                for i, fn in enumerate(fns):
                    db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                               "VALUES(?,?,?,?,28,112,'',0)",
                               (proj, fn, "matched" if fn == "func_009" else "open", 0x08801000 + 0x10 * i))
        ids = {r["name"]: r["id"] for r in net.store.all(
            "SELECT f.id, f.name FROM functions f JOIN projects p ON p.id=f.project_id WHERE p.slug='tf2'")}
        with net.store.tx() as db:  # the parked best: banked C that resubmits verbatim once the unlock lands
            db.execute("UPDATE functions SET best_score=305, best_source='void f(void){parked C}', attempts=11 "
                       "WHERE id=?", (ids["func_000"],))
            db.execute("UPDATE functions SET attempts=4 WHERE id=?", (ids["func_002"],))
        self._wall = lambda fn, kind, why, *a, **k: net.mark_wall(self.alice, "tf2", fn, kind, why, *a, **k)
        self._wall("func_000", "range", "the applied range must cover it first", "range check #47")
        self._wall("func_002", "regalloc", "dead $v0 rotation under every spelling", "range check #47")
        self._wall("func_003", "toolchain", "needs the Allegrex ext/ins emitter", "suggestion #28")
        self._wall("func_004", "toolchain", "same emitter story on an applied range", "suggestion #29")
        self._wall("func_005", "toolchain", "gcc-2.0 was refuted", "suggestion #30")
        self._wall("func_006", "toolchain", "GCC 3.4-era emission of ins on copy", "toolchain gcc-3.4")
        self._wall("func_007", "toolchain", "nothing tried yet", "toolchain gcc-3.4")
        self._wall("func_008", "regalloc", "legacy wall recorded before unlock", "")   # old-style: no unlock
        self._wall("func_010", "range", "a settled check's ranges must cover it", "range check #48")
        self._wall("func_009", "regalloc", "matched anyway; the wall is moot")          # matched: excluded

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the board

    def test_empty_project_points_at_mark_wall(self):
        self.assertIn("No walls in plain", self.net.walls("plain"))
        self.assertIn("mark_wall", self.net.walls("plain"))
        self.assertEqual(self.net.walls_brief("plain"), "")

    def test_board_counts_functions_unlocks_and_parked_bests(self):
        text = self.net.walls("tf2")
        self.assertIn("### Walls of tf2: 9 function(s) behind 7 unlock(s), 1 parked best(s) resubmit-ready", text)
        self.assertIn("when an unlock lands: compile_and_diff each parked best verbatim", text)
        self.assertNotIn("func_009", text)            # matched: the wall is moot, the board leaves it out

    def test_range_check_unlock_in_flight(self):
        text = self.net.walls("tf2")
        self.assertIn("range check #47 — 2 function(s), 1 parked best(s) resubmit-ready:", text)
        self.assertIn("- range check #47 is in flight (checking): its ranges apply only when it confirms, "
                      "these walls wait on it", text)

    def test_parked_best_lines(self):
        text = self.net.walls("tf2")
        self.assertIn("- func_000: range: the applied range must cover it first — best 305 parked (11 attempts): "
                      "its banked C resubmits verbatim (by alice,", text)
        self.assertIn("— 4 attempts, no best banked: re-derive from the recipe when it clears", text)
        self.assertIn("- func_007: toolchain: nothing tried yet — no compile burned here yet: decode per the "
                      "recipe when the unlock lands", text)

    def test_suggestion_unlocks_open_applied_dismissed(self):
        text = self.net.walls("tf2")
        self.assertIn("- suggestion #28 is open: the user applies or dismisses it in the app (suggest() votes)",
                      text)
        self.assertIn("- suggestion #29 shows applied: the unlock LANDED - resubmit these parked bests verbatim, "
                      "then mark_wall(resolved=true) on what matches", text)
        self.assertIn("- suggestion #30 was dismissed: the wall stands until new evidence lands a new unlock",
                      text)

    def test_settled_range_check_says_its_truth(self):
        # J26: this fixture's #48 is confirmed WITHOUT a live attribution (no compiler_ranges
        # row), so its honest state is the apply waiting — the landed prose belongs to a check
        # whose attribution went live, which is exactly why this pin moved.
        text = self.net.walls("tf2")
        self.assertIn("- range check #48 confirmed but its range is NOT applied yet: the user "
                      "applies it in the app (decisions() ranks it with the walls behind it), and "
                      "resubmitting a parked best before that apply just re-scores it under today's "
                      "judge - the moment it applies, the harvest cashes this group by itself", text)

    def test_unknown_unlock_id_is_a_user_step(self):
        with self.net.store.tx() as db:  # a wall naming an id nothing tracks
            row = self.net.store.one("SELECT id FROM functions WHERE name='func_003'")
            db.execute("UPDATE facts SET value=REPLACE(value, 'suggestion #28', 'manual step #99') "
                       "WHERE function_id=? AND key='wall'", (row["id"],))
        text = self.net.walls("tf2")
        self.assertIn("- no suggestion or range check #99 in this project's settings: a user-side step the "
                      "app cannot watch; the parked bests go out when the user says it landed", text)
        self.assertNotIn("- suggestion #28 is open", text)

    def test_no_unlock_group_gathers_and_teaches_remarking(self):
        text = self.net.walls("tf2")
        hint = ("(no unlock named yet) — 1 function(s): re-mark these with an unlock (mark_wall unlocks read "
                '"suggestion #28", "range check #47", "toolchain gcc-3.4") so they join a to-do list:')
        self.assertIn(hint, text)
        lines = text.splitlines()
        self.assertGreater(lines.index(hint),
                           lines.index("toolchain gcc-3.4 — 2 function(s), 0 parked best(s) resubmit-ready:"))

    def test_mark_wall_answer_points_at_the_board_and_resolved_clears(self):
        out = self._wall("func_001", "range", "attribution first", "range check #47")
        self.assertIn("walls() shows the to-do list this unlock joins", out)
        old_style = self.net.mark_wall(self.alice, "plain", "func_003", "regalloc", "spelling gap")
        self.assertIn("walls() lists the project's walls once they name their unlocks", old_style)
        cleared = self.net.mark_wall(self.alice, "tf2", "func_001", "", "", resolved=True)
        self.assertIn("Wall cleared on func_001", cleared)
        self.assertIn("### Walls of tf2: 9 function(s)", self.net.walls("tf2"))   # back where it was

    def test_walls_brief_rides_project_info(self):
        brief = self.net.walls_brief("tf2")
        self.assertIn("Walls: 9 walled function(s) wait on what removes them", brief)
        self.assertIn("walls() lists the ledger", brief)

    def test_wiring_read_only_roster_and_source(self):
        self.assertIn("walls", tools.HANDLERS)
        self.assertIn("walls", tools.READ_ONLY)
        self.assertEqual(patchset.PATCH_GROUPS["the wall ledger"], ("walls",))
        have = patchset.handlers_in_source(Path(decompnet.__file__).parent / "app" / "tools.py")
        self.assertEqual([t for ts in patchset.PATCH_GROUPS.values() for t in ts if t not in have], [])
        source = (Path(decompnet.__file__).parent / "app" / "tools.py").read_text()
        self.assertIn("net.walls_brief(slug)", source)      # project_info carries the totals line

    def test_handler_lambda_returns_the_board(self):
        self.assertEqual(tools.HANDLERS["walls"](self.net, self.alice, "tf2"), self.net.walls("tf2"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
