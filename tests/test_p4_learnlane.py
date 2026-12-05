"""P4 (the learn lane) tests, the session Boris steered with his own app's evidence: a screenshot of
the "What agents learned" panel full of proposals, and "the performance seems to be slow -> my
decompdecomp app is not responsive". Both halves of share_knowledge's cost were unfounded: the forced
per-call sync pair (the stat-every-file storm on the per-project lock the app's own pages queue
behind), and the knowledge triggers that dirty-marked the folder on EVERY insert or update — so each
proposal and even each backing opened a render window for a manifest that cannot change (progress.py
renders only accepted knowledge). The patch rides share_knowledge in the fast lane with the claim
(H3's throttled pair: a proposal is a store row the GUI and agents read directly, and accepting still
dirty-marks), refines the triggers to fire only when an accepted row appears or goes, and DROPs the
old triggers first — CREATE IF NOT EXISTS would leave a database running the old schema untouched.
The suite proves the discipline with a counting sentinel and the dirty token: a share/back moves
nothing, accept and take-back do, a never-accepted reject doesn't, auto-agree renders at once, and
the migration really replaces an existing database's old triggers. The code under test is the app's
own; only third-party imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 tests/test_p4_learnlane.py"""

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
from decompnet.app.knowledge import ACCEPTED, REJECTED, Knowledge  # noqa: E402
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"kind": "rom", "compiler": {"toolchain": "mwccpsp-3.0.1-b219"}})  # kind=rom: triggers apply


class _Sentinel:
    """A counting Progress: every sync lands as (slug, forced) — the stat storm never runs."""

    def __init__(self):
        self.calls = []

    def sync(self, slug, force=False, **kw):
        self.calls.append((slug, bool(force)))
        return False


class LearnLaneCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = Network(Path(self.tmp.name) / "t.db")
        self.net = net
        self.apple = net.authenticate(net.register_agent("apple-1", "Boris"))   # number-stripped: model "apple"
        self.banana = net.authenticate(net.register_agent("banana-1", "Boris"))  # a different model, no helpers table
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)", (CFG,))
            self.pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                        "VALUES(?,1,'',NULL,'',0)", (self.pid,))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm) "
                        "VALUES(?,?,'open',?,30,120,'')", (self.pid, "CE54", 0x0880CE00))
        net.knowledge = Knowledge(net)
        net.progress = _Sentinel()
        net.resolve_function = lambda agent, slug, fn: fn
        net.fork_slug = lambda slug: ""
        net.cfg = lambda project: {"platform": "psp"}
        net.release_function = lambda agent, function, notes, slug, needs, confirm: "released " + function
        self._saved_tools = tools.project_tools
        tools.project_tools = lambda net, slug, agent=None, include_disabled=False: list(tools.HANDLERS)
        self.addCleanup(self._restore)

    def _restore(self):
        tools.project_tools = self._saved_tools
        self.tmp.cleanup()

    def _row(self):
        return self.net.store.one("SELECT * FROM progress_dirty WHERE project_id=?", self.pid)

    def _token(self):
        row = self._row()
        return row["token"] if row else None

    # --------------------------------------------------------------- the throttled pair

    def test_a_share_rides_the_throttled_pair(self):
        out = tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                            {"text": "the door at CE54 opens once the timer at 0x08891234 hits zero"})
        self.assertIn("Proposed as #1", out)
        self.assertEqual(self.net.progress.calls, [("tf2", False), ("tf2", False)])  # both sides, never forced

    def test_a_manifest_write_keeps_the_forced_pair(self):
        tools._invoke(self.net, self.apple, "tf2", "release_function",
                     {"function": "CE54", "notes": ""})
        self.assertEqual(self.net.progress.calls, [("tf2", True), ("tf2", True)])  # exactly as before P4

    # --------------------------------------------------------------- the triggers: render only on accepted

    def test_proposals_and_backings_never_wake_a_render(self):
        base = self._token()  # setUp's context insert already dirty-marked: only movement counts
        self.assertEqual(base is not None, True)
        tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                      {"text": "the door at CE54 opens once the timer at 0x08891234 hits zero"})
        self.assertEqual(self._token(), base)            # a proposal renders nothing
        out = tools._invoke(self.net, self.banana, "tf2", "share_knowledge", {"supports": 1})
        self.assertIn("#1 is agreed by 2 different models", out)
        self.assertIn("the user decides now", out)
        self.assertEqual(self._token(), base)            # an agreed proposal still renders nothing
        listing = self.net.knowledge.listing("tf2")
        self.assertEqual(listing["items"][0]["status"], "agreed")
        self.assertEqual(sorted(listing["items"][0]["models"]), ["apple", "banana"])
        self.assertEqual(self.net.knowledge.for_prompt("tf2"), "")  # agreed is not accepted: no prompt text
        items = self.net.knowledge.listing("tf2")["items"]  # the GUI still lists the proposal to back
        self.assertEqual(items[0]["text"], "the door at CE54 opens once the timer at 0x08891234 hits zero")

    def test_accept_and_take_back_move_the_dirty_token(self):
        tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                      {"text": "the door at CE54 opens once the timer at 0x08891234 hits zero"})
        base = self._token()
        self.net.knowledge.decide("tf2", 1, accept=True)  # the manifest WILL change: dirty-mark
        row = self._row()
        self.assertNotEqual(row["token"], base)
        self.assertEqual(row["metadata"], 1)
        self.assertIn("the door at CE54", self.net.knowledge.for_prompt("tf2"))  # accepted reaches agents
        moved = row["token"]
        self.net.knowledge.decide("tf2", 1, accept=False)  # taking it back: the manifest changes again
        self.assertNotEqual(self._token(), moved)
        self.assertNotIn("the door at CE54", self.net.knowledge.for_prompt("tf2"))
        self.assertEqual(self.net.store.one("SELECT status FROM knowledge WHERE id=1")["status"], REJECTED)

    def test_a_never_accepted_reject_does_not_dirty(self):
        tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                      {"text": "the elevator in room B only moves after the cutscene ends"})
        base = self._token()
        self.net.knowledge.decide("tf2", 1, accept=False)   # rejected before any model agreed, nothing renders
        self.assertEqual(self._token(), base)

    def test_auto_agree_accepts_and_dirties_at_once(self):
        self.net.cfg = lambda project: {"platform": "psp", "knowledge_auto": True}
        tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                      {"text": "the shop menu recalculates prices only on reopen"})
        base = self._token()
        out = self.net.knowledge.share(self.banana, "tf2", supports=1)
        self.assertIn("agreed by 2 different models", out)
        self.assertIn("every agent gets it from now on", out)                    # status accepted, not agreed
        self.assertEqual(self.net.store.one("SELECT status FROM knowledge WHERE id=1")["status"], ACCEPTED)
        self.assertNotEqual(self._token(), base)              # auto-agree renders: dirty-mark immediately
        self.assertIn("the shop menu", self.net.knowledge.for_prompt("tf2"))

    # --------------------------------------------------------------- the migration really replaces old triggers

    def test_an_old_database_gets_the_refined_triggers_on_boot(self):
        with self.net.store.tx() as db:  # the OLD shape: dirty on every insert, no status guard
            db.execute("DROP TRIGGER IF EXISTS progress_dirty_knowledge_insert")
            db.execute("""CREATE TRIGGER progress_dirty_knowledge_insert AFTER INSERT ON knowledge
            WHEN EXISTS (SELECT 1 FROM projects WHERE id=NEW.project_id AND CASE WHEN json_valid(config)
            THEN json_extract(config,'$.kind') END='rom')
            BEGIN
              INSERT OR IGNORE INTO progress_dirty(project_id) VALUES(NEW.project_id);
              UPDATE progress_dirty SET token=lower(hex(randomblob(16))), metadata=1
              WHERE project_id=NEW.project_id;
            END""")
        Knowledge(self.net)  # the next boot re-runs SCHEMA: DROP the old, CREATE the refined
        sql = self.net.store.one("SELECT sql FROM sqlite_master WHERE name='progress_dirty_knowledge_insert'")["sql"]
        self.assertIn("NEW.status='accepted'", sql)
        fresh = Knowledge(self.net)  # and it is idempotent: a second boot changes nothing
        del fresh

    def test_dedupe_and_wording_stay_honest(self):
        first = tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                              {"text": "the door at CE54 opens once the timer at 0x08891234 hits zero"})
        self.assertIn("Proposed as #1", first)
        again = tools._invoke(self.net, self.apple, "tf2", "share_knowledge",
                              {"text": "the door at CE54 opens once the timer at 0x08891234 hits zero!"})
        self.assertIn("A proposal like it is open already", again[:40])   # single-line token
        self.assertIn("back it: share_knowledge(supports=1)", again)
        cherry = self.net.authenticate(self.net.register_agent("apple-2", "Boris"))  # apple's second session:
        back = tools._invoke(self.net, cherry, "tf2", "share_knowledge", {"supports": 1})
        self.assertIn("Backed #1", back)                                  # one model is one opinion, no agree
        self.assertIn("It still needs a helper running a model other than apple", back)

    # --------------------------------------------------------------- the wiring stays

    def test_the_lane_and_the_roster(self):
        self.assertEqual(tools.FAST_LANE, frozenset({"claim_function", "share_knowledge", "try_compiler"}))
        self.assertNotIn("share_knowledge", tools.READ_ONLY)
        self.assertIn("share_knowledge", tools.HANDLERS)
        self.assertEqual(len(tools.HANDLERS), 57)            # no new tool, no roster change (W8's deep
                                                       # permuter and W10's export meter later grew the surface to 57; P4 changed nothing)
        self.assertEqual(patchset.PATCH_GROUPS["the fleet meter"], ("fleet_stats",))
        full = patchset.patch_line(patchset.ALL_TOOLS)
        self.assertIn("the fleet meter (fleet_stats)", full)
        self.assertTrue(full.endswith("present."))
        tools_src = (Path(decompnet.__file__).parent / "app" / "tools.py").read_text(encoding="utf-8")
        self.assertIn("name not in READ_ONLY and name not in FAST_LANE and name not in SELF_JUDGE",
                   tools_src)  # the branch (J58 adds the dive's own pair)
        ksrc = (Path(decompnet.__file__).parent / "app" / "knowledge.py").read_text(encoding="utf-8")
        self.assertEqual(ksrc.count("DROP TRIGGER IF EXISTS"), 3)     # the migration: old triggers really go
        self.assertIn("NEW.status='accepted'", ksrc)                  # the insert guard
        self.assertIn("OLD.status='accepted' OR NEW.status='accepted'", ksrc)      # the update guard
        self.assertIn("OLD.status='accepted'", ksrc)                  # the delete guard


if __name__ == "__main__":
    unittest.main(verbosity=2)
