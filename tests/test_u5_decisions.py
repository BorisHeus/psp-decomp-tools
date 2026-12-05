"""U5 (the decision digest) tests: decisions() is the ask-the-user channel's one address, rendered from
decisions_digest() - the dict its two surfaces share (the app Agents page's block over /api/decisions
and the MCP text). Covered: open suggestions with votes and check state (applied/dismissed ones stay
out), range and file checks in flight, what each unlocks counted from the walls ledger's unlock
strings, the events tail (what transmuted the judge, what expired unanswered - newest first, claims
excluded), the empty and walls-only projects' answers, and the wiring: handler, READ_ONLY, roster,
the route, the page block's markup and its renderer.

Run: python3 test_u5_decisions.py"""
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

import decompnet  # noqa: E402
from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network  # noqa: E402

# the project's ask-the-user state: two open suggestions (one with votes and a check weighing it,
# one with no vote yet), one applied and one dismissed (both out), a checking and a waiting range
# check, a file check in flight (a fork's), and the events tail waiting to be read
CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [
                      {"id": 28, "status": "open", "toolchain": "psp-gcc-1.3.1", "flags": ["-O1"],
                       "ranges": [[0x0880B000, 0x0880E000]], "text": "the Allegrex-toolchain range",
                       "agents": ["alice", "bob"], "check": "range check #47 is weighing it"},
                      {"id": 29, "status": "open", "toolchain": "psp-gcc-2.0", "flags": [], "ranges": [],
                       "text": "try the older base", "agents": [], "check": None},
                      {"id": 30, "status": "applied", "toolchain": "psp-gcc-1.3.1", "flags": ["-O2"],
                       "ranges": [], "text": "lands long ago", "agents": ["alice"], "check": None},
                      {"id": 31, "status": "dismissed", "toolchain": "psp-gcc-2.0", "flags": [], "ranges": [],
                       "text": "refuted", "agents": [], "check": None}],
                  "range_checks": [
                      {"id": 47, "status": "checking", "suggestion": 28, "toolchain": "psp-gcc-1.3.1",
                       "flags": ["-O1"], "spans": [[0x0880B000, 0x0880E000]]},
                      {"id": 48, "status": "waiting", "suggestion": 28, "toolchain": "psp-gcc-1.3.1",
                       "flags": ["-O1"], "spans": [[0x08801000, 0x08802000]]}],
                  "file_checks": [
                      {"id": 12, "status": "checking", "suggestion": None, "toolchain": "mwccpsp-3.0.1-b219",
                       "flags": ["-O4,p"], "spans": []}]})


class DecisionsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        fns = [f"func_{i:03d}" for i in range(5)]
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
                               "VALUES(?,?,?,?,28,112,'',0)", (proj, fn, "open", 0x08801000 + 0x10 * i))
                if slug == "tf2":            # the tail every ask-the-user read ends with
                    hour = time.time() - 3600
                    net._event(db, proj, None, "claim", "func_000 claimed (not a decision: stays out)")
                    net._event(db, proj, None, "compiler",
                               "range check #48 (psp-gcc-1.3.1 -O1): confirmed by 12 functions (applied)")
                    net._event(db, proj, None, "expired", "func_001's claim expired unanswered")
                    db.execute("UPDATE events SET created_at=? WHERE kind='expired'", (hour,))
                    net._event(db, proj, None, "compiler", "psp-gcc-1.3.1 -O2 over 0x880C000-0x880D000: dismissed")
        ids = {r["name"]: r["id"] for r in net.store.all(
            "SELECT f.id, f.name FROM functions f JOIN projects p ON p.id=f.project_id WHERE p.slug='tf2'")}
        with net.store.tx() as db:  # parked bests: the banked C a landed unlock resubmits
            db.execute("UPDATE functions SET best_score=305, best_source='void f(void){parked C}', attempts=11 "
                       "WHERE id=?", (ids["func_000"],))
            db.execute("UPDATE functions SET best_score=902, best_source='void g(void){parked D}', attempts=4 "
                       "WHERE id=?", (ids["func_002"],))
        net.mark_wall(self.alice, "tf2", "func_000", "range", "attribution must cover it", "suggestion #28")
        net.mark_wall(self.alice, "tf2", "func_001", "toolchain", "needs the ext/ins emitter", "suggestion #28")
        net.mark_wall(self.alice, "tf2", "func_002", "range", "over the checking spans", "range check #47")
        net.mark_wall(self.alice, "tf2", "func_003", "toolchain", "no linkage", "toolchain gcc-3.4")

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the digest

    def test_empty_digest_says_no_decision(self):
        self.assertIn("No decision is waiting on you in plain", self.net.decisions("plain"))
        self.assertIn("walls() keeps the parked no-go zones", self.net.decisions("plain"))
        d = self.net.decisions_digest("plain")
        self.assertEqual(d["rows"], [])
        self.assertEqual(d["events"], [])

    def test_text_header_rows_and_closing_pointer(self):
        text = self.net.decisions("tf2")
        self.assertIn("### Decisions waiting on you in tf2", text)
        self.assertIn("Lately (what transmuted the judge, what expired unanswered):", text)
        self.assertIn("walls() lists the parked bests each unlock holds", text)
        rows_at = text.index("- suggestion #28:")
        self.assertLess(rows_at, text.index("Lately"))            # deciding rows come before the tail

    def test_suggestions_carry_votes_and_check_state(self):
        text = self.net.decisions("tf2")
        self.assertIn("- suggestion #28: psp-gcc-1.3.1 -O1 0x880B000-0x880E000: the Allegrex-toolchain range — "
                      "2 agent(s) agree (alice, bob)", text)
        self.assertIn("range check #47 is weighing it", text)
        self.assertIn("- suggestion #29: psp-gcc-2.0 : try the older base — no vote yet", text)
        self.assertNotIn("suggestion #30", text)                   # applied and dismissed stay out
        self.assertNotIn("suggestion #31", text)

    def test_unlock_linkage_counts_from_the_walls_ledger(self):
        text = self.net.decisions("tf2")
        self.assertIn("unlocks 2 walled function(s), 1 with a parked best to resubmit", text)

    def test_checks_in_flight_and_the_file_check_label(self):
        text = self.net.decisions("tf2")
        self.assertIn("- range check #47: psp-gcc-1.3.1 -O1 over 0x880B000-0x880E000 — checking: "
                      "1 walled function(s) wait on its verdict, 1 parked best(s) resubmit when it confirms",
                      text)
        self.assertIn("- range check #48:", text)                 # waiting counts as in flight
        self.assertIn("- file check #12: mwccpsp-3.0.1-b219 -O4,p", text)
        self.assertLess(text.index("- suggestion #29:"), text.index("- range check #47:"))  # votes first

    def test_events_tail_newest_first_claims_excluded(self):
        text = self.net.decisions("tf2")
        self.assertLess(text.index("0x880C000-0x880D000: dismissed"),                 # the newer compiler event
                        text.index("func_001's claim expired unanswered"))
        self.assertIn("(60m ago)", text)                           # the expired one is an hour old
        self.assertNotIn("not a decision", text)                   # a claim is not a decision

    def test_digest_dict_contract_for_the_two_surfaces(self):
        d = self.net.decisions_digest("tf2")
        self.assertEqual(d["slug"], "tf2")
        for r in d["rows"]:
            self.assertEqual(set(r), {"kind", "id", "label", "what", "meta"})
            self.assertTrue(r["label"].endswith(str(r["id"])))
        self.assertEqual(d["rows"][0]["label"], "suggestion #28")
        self.assertTrue(any(r["label"] == "file check #12" for r in d["rows"]))
        for e in d["events"]:
            self.assertEqual(set(e), {"text", "ago"})
        self.assertEqual(d["walls"], 4)
        self.assertEqual(d["parked"], 2)

    def test_walls_without_decisions_keep_the_pointer(self):
        self.net.mark_wall(self.alice, "plain", "func_000", "regalloc", "spelling gap", "toolchain gcc-3.4")
        self.assertIn("No decision is waiting on you in plain", self.net.decisions("plain"))
        self.assertEqual(self.net.decisions_digest("plain")["walls"], 1)

    def test_handler_lambda_returns_the_text(self):
        self.assertEqual(tools.HANDLERS["decisions"](self.net, self.alice, "tf2"), self.net.decisions("tf2"))

    def test_wiring_read_only_roster_route_and_page(self):
        self.assertIn("decisions", tools.HANDLERS)
        self.assertIn("decisions", tools.READ_ONLY)
        self.assertEqual(patchset.PATCH_GROUPS["the decision digest"], ("decisions",))
        have = patchset.handlers_in_source(Path(decompnet.__file__).parent / "app" / "tools.py")
        self.assertEqual([t for ts in patchset.PATCH_GROUPS.values() for t in ts if t not in have], [])
        app = Path(decompnet.__file__).parent / "app"
        self.assertIn("decisions_digest", (app / "routes" / "projects.py").read_text())      # /api/decisions
        self.assertIn("decisionsPanel", (app / "static" / "index.html").read_text())        # the page block
        self.assertIn("renderDecisions", (app / "static" / "js" / "agents.js").read_text())  # its renderer

    def test_tool_docstring_teaches_the_address(self):
        import ast
        tree = ast.parse((Path(decompnet.__file__).parent / "app" / "tools.py").read_text())
        doc = ast.get_docstring(next(n for n in ast.walk(tree)
                                     if isinstance(n, ast.AsyncFunctionDef) and n.name == "decisions"))
        self.assertIn("one address", doc)

    def test_decisions_read_only_never_touches_state(self):
        before = self.net.decisions_digest("tf2")
        self.net.decisions("tf2")
        self.assertEqual(self.net.decisions_digest("tf2"), before)   # a read, not a write


if __name__ == "__main__":
    unittest.main(verbosity=2)
