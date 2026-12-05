"""U7 (claim and handout bookkeeping) tests: the claim answer says what you now hold and why (a first
claim, a renewal, a rotation the sweep caused, one caused by the function leaving the open set), the
compile refusal names the held claim instead of a bare error, the handoff chain (release_function
needs=) writes an events row readable through U6's feed naming who released what pointing at which
function, and my_claims is the caller's own row of the board. Covered too: the wiring (handler,
READ_ONLY, roster, the tool's docstring).

Run: python3 test_u7_handouts.py"""
import ast
import contextlib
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
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]},
                  "suggestions": [], "range_checks": []})


class Handoff(JudgeMixin, Network):
    """The app's own release_function (JudgeMixin) over the fixture Network: the stubbed-out pieces are
    everything a room or a fork brings (links, range checks, name resolution across forks)."""


def make_net(path):
    net = Handoff(path)
    net._link = lambda project: None            # no room hands functions out here
    net.fork_slug = lambda project: None       # not a demo fork: briefs come from Network
    net.rangechecks = types.SimpleNamespace(gave_up=lambda *a, **k: [], gave_up_tail=lambda *a, **k: "",
                                            feeds=lambda *a, **k: [])  # J10: my_claims reads feeds now
    net.resolve_function = lambda agent, project, name: name
    net.cfg = lambda proj: {}                     # no starred functions: the queue rules
    net.progress = types.SimpleNamespace(judging=lambda slug: contextlib.nullcontext())
    return net


class HandoutsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        net = make_net(Path(self.tmp.name) / "t.db")
        self.net = net
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            for slug in ("tf2", "other"):
                db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?, 'mips', '/tmp', ?)",
                           (slug, "P", CFG))
                pid = db.execute("SELECT id FROM projects WHERE slug=?", (slug,)).fetchone()["id"]
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                           "VALUES(?,1,'',NULL,'',0)", (pid,))
                for i in range(6):
                    db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                                "VALUES(?,?, 'open', ?,28,112,'',0)", (pid, f"func_{i:03d}", 0x08801000 + 0x10 * i))
        self.now = time.time()

    def tearDown(self):
        self.tmp.cleanup()

    def fid(self, name):
        return self.net.store.one("SELECT id FROM functions WHERE name=?", name)["id"]

    def claim_raw(self, name, agent, claimed_ago=600, expires_in=3000):
        with self.net.store.tx() as db:
            db.execute("INSERT INTO claims VALUES(?,?,?,?)",
                       (self.fid(name), agent.id, self.now - claimed_ago, self.now + expires_in))
            proj = db.execute("SELECT project_id FROM functions WHERE id=?", (self.fid(name),)).fetchone()
            self.net._event(db, proj["project_id"], agent.id, "claim", name)

    # ------------------------------------------------- what you now hold, and why

    def test_first_claim_has_no_handout_noise(self):
        text = self.net.claim(self.alice, "tf2", "func_000")
        self.assertIn("## CLAIMED: tf2/func_000", text)
        self.assertNotIn("Your hand changed", text)
        self.assertNotIn("You still hold", text)

    def test_renewal_says_so(self):
        self.claim_raw("func_000", self.alice)
        text = self.net.claim(self.alice, "tf2")            # no function named: renews the one held
        self.assertIn("You still hold func_000: this claim_function renewed its lease "
                      "(the same function, not a new one from the queue)", text)
        self.assertNotIn("Your hand changed", text)

    def test_sweep_rotation_is_explained(self):
        self.claim_raw("func_001", self.alice, claimed_ago=900, expires_in=-60)
        text = self.net.claim(self.alice, "tf2")            # the sweep inside claim_function takes it first
        self.assertIn("Your hand changed:", text)
        self.assertIn("- func_001: its lease expired unanswered (the sweep: events(since=) shows it)", text)
        self.assertIn("You now hold func_0", text)

    def test_set_aside_rotation_is_explained(self):
        self.claim_raw("func_001", self.alice)
        with self.net.store.tx() as db:                     # #283: it left the open functions while held
            db.execute("UPDATE functions SET status='asm' WHERE name='func_001'")
        text = self.net.claim(self.alice, "tf2")
        self.assertIn("- func_001: it left the open functions (now asm), and a claim on anything but an "
                      "open function drops automatically", text)
        self.assertIn("You now hold func_0", text)

    # ------------------------------------------------- the compile refusal

    def test_refusal_names_the_held_claim(self):
        self.claim_raw("func_000", self.alice, claimed_ago=120)
        with self.assertRaises(NetworkError) as hit:
            self.net.attempt(self.alice, "func_003", "int f(void){return 0;}", "tf2")
        self.assertIn("your claim is on func_000 (claimed 2 min ago): work on that one", str(hit.exception))
        self.assertIn("claim_function with no function named returns the claim you hold with its brief, "
                      "so the refusal needs no diagnosing", str(hit.exception))
        self.assertEqual(self.net.store.one("SELECT COUNT(*) AS n FROM claims WHERE agent_id=?",
                                            self.alice.id)["n"], 1)  # the refusal claimed nothing

    # ------------------------------------------------- the handoff chain

    def test_release_with_needs_writes_the_chain_events(self):
        self.claim_raw("func_000", self.alice)
        text = self.net.release_function(self.alice, "func_000",
                                         "its call to func_002 must exist first: work it as a callee",
                                         "tf2", needs="func_002")
        self.assertIn("func_000 now waits for func_002", text)
        self.assertIn("You hold func_002 now", text)
        feed = self.net.events("tf2")
        waits = self.net.store.one("SELECT id, detail FROM events WHERE kind='waits'")
        self.assertIn("func_000 -> func_002", waits["detail"])
        self.assertIn("alice released it saying it needs that one first: "
                      "it waits until func_002 matches", waits["detail"])
        self.assertIn(f"- #{waits['id']} waits by alice: func_000 -> func_002 (alice released it saying "
                      "it needs that one first: it waits until func_002 matches)", feed)
        receiver = self.net.store.one("SELECT COUNT(*) AS n FROM events WHERE kind='claim' AND detail='func_002'")
        self.assertEqual(receiver["n"], 1)                 # the pivot's claim event: who received it

    # ------------------------------------------------- my_claims

    def test_my_claims_lists_the_callers_row(self):
        self.claim_raw("func_000", self.alice, claimed_ago=600)
        text = self.net.my_claims(self.alice, "tf2")
        self.assertIn("### Your claims in tf2 (1)", text)
        self.assertIn("- func_000 (28 insns, open):", text)
        self.assertIn("(claimed 10m ago)", text)
        self.assertIn("claim_function with no function named renews it and returns the same brief",
                      text)
        self.assertIn("list_claims() shows the whole board", text)

    def test_my_claims_empty_names_the_sweep(self):
        self.claim_raw("func_001", self.alice, claimed_ago=900, expires_in=-60)
        text = self.net.my_claims(self.alice, "tf2")
        self.assertIn("You hold no claim in tf2.", text)
        self.assertIn("Your last one (func_001) was just swept", text)
        self.assertIn("claim_function with no function named gets you one from the queue", text)

    def test_my_claims_is_project_scoped_and_other_agents_are_invisible(self):
        bob = self.net.authenticate(self.net.register_agent("bob", "Boris"))
        self.claim_raw("func_000", self.alice)
        with self.net.store.tx() as db:                     # bob holds one in the other project
            other = self.net.store.one("SELECT f.id AS id FROM functions f JOIN projects p "
                                       "ON p.id=f.project_id WHERE p.slug='other' AND f.name='func_000'")
            db.execute("INSERT INTO claims VALUES(?,?,?,?)",
                       (other["id"], bob.id, self.now - 300, self.now + 2000))
        text = self.net.my_claims(self.alice, "tf2")
        self.assertNotIn("bob", text)
        self.assertEqual(self.net.my_claims(bob, "other").strip().split("\n")[0],
                         "### Your claims in other (1)")

    def test_my_claims_reads_change_nothing_once_no_stale_leases(self):
        self.claim_raw("func_000", self.alice)
        self.net.my_claims(self.alice, "tf2")               # the sweep's first read took what it took
        before = self.net.store.all("SELECT id, kind, detail FROM events ORDER BY id")
        self.net.my_claims(self.alice, "tf2")
        self.assertEqual(self.net.store.all("SELECT id, kind, detail FROM events ORDER BY id"), before)

    # ------------------------------------------------------------------ wiring

    def test_handler_and_read_only_and_roster(self):
        self.claim_raw("func_000", self.alice, claimed_ago=600)
        out = tools.HANDLERS["my_claims"](self.net, self.alice, "tf2")
        self.assertIn("### Your claims in tf2 (1)", out)    # the same read as the method, via the table
        self.assertIn("my_claims", tools.READ_ONLY)
        self.assertEqual(patchset.PATCH_GROUPS["your claims"], ("my_claims",))

    def test_the_tools_docstring_teaches_the_lease(self):
        tree = ast.parse(Path(tools.__file__).read_text())
        doc = ast.get_docstring(next(n for n in ast.walk(tree)
                                     if isinstance(n, ast.AsyncFunctionDef) and n.name == "my_claims"))
        self.assertIn("list_claims' wording", doc)
        self.assertIn("no function named renews your claim", doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
