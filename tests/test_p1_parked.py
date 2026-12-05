"""P1 (the parked queue) tests: a wall parks a function out of the hands-free queue — claim_function
with no name never hands back a function mark_wall parked (the fleet evidence: a worker walling and
releasing one got the same function re-handed, release again with the wall reference; the queue kept
re-handing parked no-go zones) — while a claim BY NAME still takes it (the finisher that carries its
unlock), a resolved wall returns the function to the queue, the batch of small neighbours takes no
walled ones, and nothing_to_claim says the parked truth instead of a bare "nothing left". Covered
too: the wiring (handler, READ_ONLY absence, roster, count unchanged, the docstrings).

Run: python3 test_p1_parked.py"""
import contextlib
import inspect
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
from decompnet.app.engine.judging import JudgeMixin  # noqa: E402
from decompnet.network import Network  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [], "range_checks": []})


class Queue(JudgeMixin, Network):
    """The app's own claim/claim_many (JudgeMixin) over the fixture Network: the stubbed-out pieces are
    everything a room or a fork brings (links, range checks, name resolution across forks)."""


def make_net(path):
    net = Queue(path)
    net._link = lambda project: None            # no room hands functions out here
    net.fork_slug = lambda project: None        # not a demo fork: briefs come from Network
    net.rangechecks = types.SimpleNamespace(gave_up=lambda *a, **k: None)
    net.resolve_function = lambda agent, project, name: name
    net.cfg = lambda proj: {}                  # no starred functions: the queue rules
    net.progress = types.SimpleNamespace(judging=lambda slug: contextlib.nullcontext())
    return net


class ParkedCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = make_net(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        self.bob = net.authenticate(net.register_agent("bob", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('tf2','TF2','mips','/tmp',?)",
                       (CFG,))
            pid = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (pid,))
            for i in range(4):  # the plain queue's four: 12 insns each, one vram row apiece
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,'open',?,12,48,'',0)", (pid, f"func_{i:03d}", 0x08801000 + 0x10 * i))
            for i in range(3):  # a small batch family: same unit, 8 insns (the queue's smallest)
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,unit) "
                           "VALUES(?,?,'open',?,8,32,'',0,'u9')", (pid, f"bt_{i:03d}", 0x08803000 + 0x10 * i))
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def fid(self, name):
        return self.net.store.one("SELECT id FROM functions WHERE name=?", name)["id"]

    def unclaim(self, agent):
        with self.net.store.tx() as db:
            db.execute("DELETE FROM claims WHERE agent_id=?", (agent.id,))

    def claim_raw(self, name, agent):
        with self.net.store.tx() as db:
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (self.fid(name), agent.id, self.now, self.now + 3000))
            db.execute("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES "
                       "((SELECT project_id FROM functions WHERE id=?),?,'claim',?,?)",
                       (self.fid(name), agent.id, name, self.now))

    # ------------------------------------------------- the queue passes parked functions by

    def test_the_queue_never_hands_a_walled_function(self):
        for i in range(3):                                  # the batch family: another worker's hand
            self.claim_raw(f"bt_{i:03d}", self.bob)
        self.net.mark_wall(self.alice, "tf2", "func_000", "regalloc", "two reload-scratch picks, parked",
                           unlock="#12")
        out = self.net.claim(self.alice, "tf2")             # no name: the queue's pick
        self.assertIn("## CLAIMED: tf2/func_001", out)      # not func_000: the smallest, but parked
        self.not_after(out, "func_000")
        self.unclaim(self.alice)
        self.net.mark_wall(self.alice, "tf2", "func_001", "range", "the split counts its own pool",
                           unlock="#13")
        out = self.net.claim(self.alice, "tf2")
        self.assertIn("## CLAIMED: tf2/func_002", out)       # 000 and 001 both parked: the next free one
        self.not_after(out, "func_001")

    def not_after(self, out, parked):
        """A parked name may appear only in walls/claim history talk, never as the CLAIMED brief."""
        header = out.split("## CLAIMED", 1)[1][:120]
        self.assertNotIn(parked, header)

    def test_a_claim_by_name_still_takes_it(self):
        mark = self.net.mark_wall(self.alice, "tf2", "func_000", "regalloc", "parked", unlock="#12")
        self.assertIn("Walled func_000", mark)
        out = self.net.claim(self.alice, "tf2", "func_000")  # the finisher's path: by name, wall or no wall
        self.assertIn("## CLAIMED: tf2/func_000", out)
        self.assertIn("❗ WALL", out)                          # the brief still says why it's parked

    def test_a_resolved_wall_returns_it_to_the_queue(self):
        for i in range(3):                                  # the batch family: another worker's hand
            self.claim_raw(f"bt_{i:03d}", self.bob)
        self.net.mark_wall(self.alice, "tf2", "func_000", "regalloc", "parked", unlock="#12")
        out = self.net.claim(self.alice, "tf2")
        self.assertIn("## CLAIMED: tf2/func_001", out)        # parked 000 skipped
        self.unclaim(self.alice)
        gone = self.net.mark_wall(self.alice, "tf2", "func_000", "regalloc", "", resolved=True)
        self.assertIn("Wall cleared on func_000", gone)
        out = self.net.claim(self.alice, "tf2")
        self.assertIn("## CLAIMED: tf2/func_000", out)        # un-parked: first in line again

    # ------------------------------------------------- the honest "nothing left"

    def test_nothing_to_claim_names_the_parked(self):
        for i in range(3):                                  # the batch family: another worker's hand
            self.claim_raw(f"bt_{i:03d}", self.bob)
        for i in range(3):
            self.net.mark_wall(self.alice, "tf2", f"func_{i:03d}", "regalloc", f"parked {i}", unlock="#1" + str(i))
        self.claim_raw("func_003", self.bob)                 # the last open one: held by another
        out = self.net.claim(self.alice, "tf2")             # nothing free for alice but parked ones
        self.assertIn("3 open but parked behind a wall (the queue doesn't hand them out): "
                      "func_000, func_001, func_002", out)
        self.assertIn("walls() groups them by what unlocks each; claim one by name only if you carry "
                      "its unlock", out)
        self.assertIn('claim_function(function="...")', out)
        self.assertIn("Nothing to claim in tf2 right now", out)
        self.unclaim(self.bob)                               # one free unwalled function: no parked talk
        out = self.net.claim(self.alice, "tf2")
        self.assertIn("## CLAIMED: tf2/bt_000", out)          # the smallest free one, handed again
        self.assertNotIn("parked behind a wall", out)

    # ------------------------------------------------- the batch takes no walled neighbour

    def test_batches_skip_walled_neighbours(self):
        self.net.mark_wall(self.alice, "tf2", "bt_001", "regalloc", "parked mid-batch")
        text = self.net.claim_many(self.bob, "tf2", 3)       # asks 3, the parked neighbour makes it 2
        self.assertIn("## CLAIMED 2 small functions: bt_000, bt_002", text)
        self.assertNotIn("bt_001", text)                     # parked: the batch passes it by
        with self.net.store.tx() as db:
            rows = db.execute("SELECT f.name AS name FROM claims c JOIN functions f ON f.id=c.function_id "
                              "WHERE c.agent_id=? ORDER BY f.name", (self.bob.id,)).fetchall()
        self.assertEqual([r["name"] for r in rows], ["bt_000", "bt_002"])  # bt_001 never claimed

    # ------------------------------------------------- wiring, roster, docstrings

    def test_wiring_roster_and_docstrings(self):
        self.assertIn("claim_function", tools.HANDLERS)
        self.assertNotIn("claim_function", tools.READ_ONLY)   # claiming is a write
        self.assertEqual(len(tools.HANDLERS), 57)             # P1 added no tool (53 at its landing);
        # W2's near-miss funnel later made the surface 54, W3's fleet meter 55, W8's deep permuter 56, W10's export meter 57
        self.assertEqual(patchset.PATCH_GROUPS["shared memory"],
                         ("history", "facts", "set_fact", "mark_wall"))
        self.assertIn("AND f.id NOT IN (SELECT function_id FROM facts WHERE key='wall')",
                      inspect.getsource(Network.claim_row))
        self.assertIn("AND f.id NOT IN (SELECT function_id FROM facts WHERE key='wall')",
                      inspect.getsource(JudgeMixin._batch_more))
        self.assertIn("The next function is never one parked behind a wall",
                      Path(tools.__file__).read_text())       # claim_function's docstring
        mark = inspect.getsource(Network.mark_wall)
        self.assertIn("The hands-free queue passes a walled function by", mark)
        nc = inspect.getsource(Network.nothing_to_claim)
        self.assertIn("open but parked behind a wall", nc)


if __name__ == "__main__":
    unittest.main()
