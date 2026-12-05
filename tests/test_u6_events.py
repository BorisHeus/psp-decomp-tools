"""U6 (the live event surface) tests: events() is the feed every agent polls with its own cursor, and
the judge-change and sweep lines ride the surfaces that already answer questions (list_claims and
the function brief). Covered: the feed's lines and cursors (the latest window oldest-first,
since= stepping, limit windows and the more-note), the generation teaching tail, the empty answers,
this read's sweep naming what it freed, the judge transmutation line on the claims board and the
brief of a claim older than it, and the wiring: handler, READ_ONLY, roster, the tool's docstring.

Run: python3 test_u6_events.py"""
import ast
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

from decompnet.app import patchset, tools  # noqa: E402
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [], "range_checks": []})


class EventsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        self.boris = net.authenticate(net.register_agent("boris", "Boris"))
        with net.store.tx() as db:
            for slug in ("tf2", "quiet"):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?, 'mips', '/tmp', ?)",
                           (slug, "P", CFG if slug == "tf2" else json.dumps(
                               {"compiler": json.loads(CFG)["compiler"], "suggestions": [], "range_checks": []})))
                proj = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (proj,))
                for i in range(6):
                    db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                               "VALUES(?,?, 'open', ?,28,112,'',0)", (proj, f"func_{i:03d}", 0x08801000 + 0x10 * i))
        self.proj = net.store.one("SELECT id FROM projects WHERE slug='tf2'")["id"]
        self.now = time.time()
        with net.store.tx() as db:            # the feed: five events, the compiler one 60m old
            net._event(db, self.proj, self.alice.id, "claim", "func_000")
            net._event(db, self.proj, self.alice.id, "match", "func_000 (95)")
            hour = self.now - 3600
            net._event(db, self.proj, None, "compiler",
                       "range check #48 (psp-gcc-1.3.1 -O1): confirmed by 12 functions (applied)")
            db.execute("UPDATE events SET created_at=? WHERE kind='compiler'", (hour,))
            net._event(db, self.proj, self.boris.id, "expired", "func_004")
            net._event(db, self.proj, self.boris.id, "release", "func_004")
        self.ids = [r["id"] for r in net.store.all(
            "SELECT id FROM events WHERE project_id=? ORDER BY id", self.proj)]
        with net.store.tx() as db:            # the leases: two held, one already past its expiry
            f = lambda n: db.execute("SELECT f.id AS id FROM functions f JOIN projects p ON p.id=f.project_id "
                                     "WHERE p.slug='tf2' AND f.name=?", (n,)).fetchone()["id"]
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) VALUES(?,?,?,?)",
                       (f("func_001"), self.alice.id, self.now - 600, self.now + 3000))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) VALUES(?,?,?,?)",
                       (f("func_003"), self.boris.id, self.now - 7200, self.now + 2000))
            db.execute("INSERT INTO claims(function_id,agent_id,claimed_at,expires_at) VALUES(?,?,?,?)",
                       (f("func_002"), self.boris.id, self.now - 100, self.now - 10))

    def tearDown(self):
        self.tmp.cleanup()

    # ------------------------------------------------------------------ the feed

    def test_feed_lists_events_oldest_first_with_ids_and_ago(self):
        text = self.net.events("tf2")
        self.assertIn("### Events in tf2", text)
        self.assertIn(f"- #{self.ids[0]} claim by alice: func_000 (", text)
        self.assertIn(f"- #{self.ids[1]} match by alice: func_000 (95) (", text)
        self.assertIn(f"- #{self.ids[2]} compiler: range check #48 (psp-gcc-1.3.1 -O1): "
                      "confirmed by 12 functions (applied) (60m ago)", text)
        self.assertIn(f"- #{self.ids[3]} expired by boris: func_004 (", text)
        self.assertIn(f"- #{self.ids[4]} release by boris: func_004 (", text)
        self.assertLess(text.index(f"#{self.ids[0]}"), text.index(f"#{self.ids[4]}"))  # oldest first

    def test_cursor_steps_and_names_the_next_one(self):
        text = self.net.events("tf2", since=self.ids[2])
        self.assertNotIn(f"#{self.ids[0]} ", text)
        self.assertNotIn(f"#{self.ids[1]} ", text)
        self.assertIn(f"#{self.ids[3]}", text)
        self.assertIn(f"Newest is #{self.ids[4]}: pass since={self.ids[4]} next time", text)

    def test_nothing_since_the_newest_event(self):
        self.assertIn(f"Nothing has happened in tf2 since #{self.ids[4]}",
                      self.net.events("tf2", since=self.ids[4]))

    def test_empty_project_gets_an_honest_answer(self):
        text = self.net.events("quiet")
        self.assertIn("Nothing has happened in quiet yet", text)
        self.assertIn("list_claims", text)

    def test_limit_windows_the_latest_slice_with_a_more_note(self):
        text = self.net.events("tf2", limit=2)
        self.assertIn(f"#{self.ids[3]}", text)
        self.assertIn(f"#{self.ids[4]}", text)
        self.assertNotIn(f"#{self.ids[0]} claim", text)
        self.assertIn("(this window stops at 2", text)
        self.assertIn(f"Newest is #{self.ids[4]}", text)

    def test_the_teaching_tail_names_the_generation_kinds(self):
        text = self.net.events("tf2")
        self.assertIn("compiler", text.split("Kinds ")[1])
        self.assertIn("leads, not verdicts", text)
        self.assertIn("history() re-anchors", text)

    def test_events_reads_never_change_the_feed(self):
        before = self.net.store.all("SELECT id, kind, detail FROM events WHERE project_id=? ORDER BY id",
                                    self.proj)
        self.net.events("tf2")
        self.net.events("tf2", since=self.ids[0], limit=3)
        self.assertEqual(self.net.store.all("SELECT id, kind, detail FROM events WHERE project_id=? "
                                            "ORDER BY id", self.proj), before)

    # --------------------------------------------------------------- the tails

    def test_claims_board_carries_this_reads_sweep(self):
        text = self.net.list_claims("tf2")
        self.assertIn("this read's sweep expired 1 lease(s): func_002", text)
        self.assertIn("claimable again", text)
        self.assertNotIn("func_002 (28 insns", text)            # swept: not on the board anymore
        stayed = self.net.store.one("SELECT COUNT(*) AS n FROM claims c JOIN functions f ON "
                                    "f.id=c.function_id WHERE f.name='func_002'")
        self.assertEqual(stayed["n"], 0)

    def test_claims_board_carries_the_last_judge_change(self):
        text = self.net.list_claims("tf2")
        self.assertIn("the judge last transmuted (60m ago)", text)
        self.assertIn("range check #48 (psp-gcc-1.3.1 -O1): confirmed by 12 functions (applied)", text)
        self.assertIn("leads, not verdicts", text)

    def test_brief_warns_when_the_claim_predates_the_judge_change(self):
        text = self.net.get_function("func_003", "tf2", self.boris)
        self.assertIn("claimed by you, lease expires", text)
        self.assertIn("❗ the judge changed since this was claimed (60m ago)", text)
        self.assertIn("judge_info re-anchors", text)

    def test_brief_stays_quiet_when_the_claim_postdates_it(self):
        text = self.net.get_function("func_001", "tf2", self.alice)
        self.assertIn("claimed by you, lease expires", text)
        self.assertNotIn("❗ the judge changed since this was claimed", text)

    # ------------------------------------------------------------------ wiring

    def test_handler_and_read_only_and_roster(self):
        out = tools.HANDLERS["events"](self.net, self.alice, "tf2", self.ids[2], 40)
        self.assertIn(f"#{self.ids[4]}", out)                     # same read as the method, via the table
        self.assertIn("events", tools.READ_ONLY)
        self.assertEqual(patchset.PATCH_GROUPS["the event feed"], ("events",))

    def test_the_tools_docstring_teaches_the_cursor(self):
        tree = ast.parse(Path(tools.__file__).read_text())
        doc = ast.get_docstring(next(n for n in ast.walk(tree)
                                     if isinstance(n, ast.AsyncFunctionDef) and n.name == "events"))
        self.assertIn("Step it with since=", doc)
        self.assertIn("leads, not verdicts", doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
