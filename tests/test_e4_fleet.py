"""E4 (fleet coordination / bridge UX) tests: the list_claims board (lease ages, soonest-first order,
worker filter, lazy expiry that bumps abandons and stamps an 'expired' event), the worker labels
manual_mcp sanctions (sanitize, dedupe -2..-99, random fallback), VibeSession worker bookkeeping
(labels carried in status, per-worker removal by connection id, last one out closes the bridge),
and the loopback VibeProxy binding port 0. The code under test is the app's own; only third-party
imports are stubbed (_stubs, plus mcp/anyio for tools' wiring).

Run: python3 test_e4_fleet.py"""
import importlib.util
import json
import sys
import tempfile
import time
import types
import unittest
from http import client as httpclient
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
from decompnet.app.manual_mcp import _clean, create  # noqa: E402
from decompnet.network import Network, NetworkError  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3", "-sdatathreshold 0"]}})


def load_vibe():
    """app/vibe.py the way mock_app loads it: straight from its file, stdlib-only either way."""
    path = Path(decompnet.__file__).parent / "app" / "vibe.py"
    spec = importlib.util.spec_from_file_location("vibe_e4", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeSettings:
    def __init__(self):
        self.data = {"manual_mcp": []}
        self.saves = 0

    def save(self):
        self.saves += 1


class FleetCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = net = Network(Path(self.tmp.name) / "t.db")
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                       ("tf2", "TF2", "mips", "/tmp", CFG))
            proj = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (proj,))
            for name in ("CE54", "C24C", "empty_fn"):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                           "VALUES(?,?,'open',?,28,112,'',3)", (proj, name, 0x0880CE54))
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        self.alice2 = net.authenticate(net.register_agent("alice-2", "Boris"))
        self.bob = net.authenticate(net.register_agent("bob", "Boris"))

    def tearDown(self):
        self.tmp.cleanup()

    def _claim(self, fn_name, agent, claimed_ago, expires_in):
        fn = self.net._function(fn_name, "tf2")
        now = time.time()
        with self.net.store.tx() as db:
            db.execute("INSERT OR REPLACE INTO claims(function_id, agent_id, claimed_at, expires_at) "
                       "VALUES(?,?,?,?)",
                       (fn["id"], agent.id, now - claimed_ago, now + expires_in))

    # ------------------------------------------------------------------ list_claims

    def test_board_lists_ages_orders_and_filters(self):
        net = self.net
        self.assertIn("board is clear", net.list_claims("tf2"))            # nothing held yet
        self._claim("CE54", self.alice, claimed_ago=600, expires_in=3000)   # 50 min left
        self._claim("empty_fn", self.alice2, claimed_ago=120, expires_in=1800)
        self._claim("C24C", self.bob, claimed_ago=60, expires_in=300)       # soonest first
        out = net.list_claims("tf2")
        self.assertIn("### Claims in tf2 (3)", out)
        self.assertLess(out.index("C24C"), out.index("empty_fn"))          # ORDER BY expires_at
        self.assertLess(out.index("empty_fn"), out.index("CE54"))
        self.assertIn("- CE54 (28 insns, open): alice", out)
        self.assertIn("claimed 10m ago", out)
        self.assertRegex(out, r"\d+ min left")
        self.assertIn("A lease renews on every scored compile", out)
        # the worker filter: a label narrows the board to that chat's own (alice-2 is alice's too)
        mine = net.list_claims("tf2", worker="alice")
        self.assertIn("held by 'alice' (2)", mine)
        self.assertIn("alice-2", mine)
        self.assertNotIn("C24C", mine)
        self.assertIn("No claims held by 'nobody'", net.list_claims("tf2", worker="nobody"))

    def test_the_sweep_runs_at_read_time(self):
        net = self.net
        self._claim("CE54", self.alice, claimed_ago=600, expires_in=3000)   # still fresh
        self._claim("C24C", self.bob, claimed_ago=900, expires_in=-60)     # long gone
        self.assertEqual(net.store.one("SELECT abandons AS n FROM functions WHERE name='C24C'")["n"], 0)
        out = net.list_claims("tf2")
        self.assertIn("### Claims in tf2 (1)", out)                         # the expired lease is nobody's hold
        self.assertNotIn("- C24C (", out)                                   # not a board row (U6's sweep tail names it)
        self.assertIn("this read's sweep expired 1 lease(s): C24C", out)    # ...as what freed it, U6
        self.assertEqual(net.store.one("SELECT abandons AS n FROM functions WHERE name='C24C'")["n"], 1)
        self.assertEqual(net.store.one("SELECT COUNT(*) AS n FROM events WHERE kind='expired' "
                                       "AND detail='C24C'")["n"], 1)
        # and once the last lease lapses, the board says so outright
        self._claim("CE54", self.alice, claimed_ago=600, expires_in=-30)
        self.assertIn("board is clear", net.list_claims("tf2"))

    def test_tools_wiring(self):
        from decompnet.app import tools
        self.assertIn("list_claims", tools.HANDLERS)
        self.assertIn("list_claims", tools.READ_ONLY)
        self.assertIn("judge_info", tools.READ_ONLY)                       # the E2 set stays put

    # ------------------------------------------------------------------ worker labels

    def test_manual_mcp_sanitizes_dedupes_and_falls_back(self):
        net, settings = self.net, FakeSettings()

        def project_row(slug):
            row = net.store.one("SELECT * FROM projects WHERE slug=?", slug)
            if row is None:
                raise NetworkError("no project")
            return row
        net.project_row = project_row

        self.assertEqual(_clean("the twin hunter!"), "the-twin-hunter")
        first = create(net, settings, "tf2", "the twin hunter!")
        self.assertEqual(first["name"], "the-twin-hunter")
        self.assertEqual(net.store.one("SELECT name FROM agents WHERE id=?", first["id"])["name"],
                         "the-twin-hunter")
        second = create(net, settings, "tf2", "the twin hunter!")
        self.assertEqual(second["name"], "the-twin-hunter-2")             # a fleet shares labels
        third = create(net, settings, "tf2", "!!!")                        # sanitizes to nothing
        self.assertTrue(third["name"].startswith("manual-"))
        self.assertEqual(len(settings.data["manual_mcp"]), 3)
        self.assertEqual(settings.saves, 3)
        with self.assertRaises(NetworkError):
            create(net, settings, "bogus", "label")

    # ------------------------------------------------------------------ the bridge's workers

    def test_vibe_session_labels_removal_and_loopback_proxy(self):
        vibe = load_vibe()
        session = vibe.VibeSession(Path(self.tmp.name) / "server.json", log=lambda line: None)
        # J15 grew status() with the bridge flag and the known-but-offline graveyard: pin the old keys.
        self.assertEqual({k: session.status()[k] for k in ("running", "workers")},
                         {"running": False, "workers": []})
        st = session.add_worker("app-token-1", "tf2", 7, port=0, tunnel=False, name="Twinscout 2!")
        self.assertEqual(st["worker"]["id"], 1)
        self.assertEqual(st["worker"]["name"], "Twinscout 2!")          # the label rides along verbatim
        self.assertIn("Twinscout 2!", session.status()["workers"][0]["name"])
        url = st["url"]
        self.assertRegex(url, r"^http://127\.0\.0\.1:\d+/mcp$")           # loopback, a free port
        session.add_worker("app-token-2", "tf2", 8, tunnel=False)         # unnamed: keeps the default
        self.assertEqual(session.status()["workers"][1]["name"], "")
        conn = httpclient.HTTPConnection("127.0.0.1", url.rsplit(":", 1)[1].split("/")[0], timeout=5)
        conn.request("GET", "/healthz")
        r = conn.getresponse()
        body = r.read()
        conn.close()
        self.assertEqual(r.status, 200)                                   # the loopback proxy answers
        self.assertIn(b'"proxy": "ok"', body)
        # one worker out: its connection id comes back, the bridge and the others stay
        self.assertEqual(session.remove_worker(1), 7)
        self.assertIsNone(session.remove_worker(99))
        self.assertTrue(session.status()["running"])
        self.assertEqual([w["id"] for w in session.status()["workers"]], [2])
        # the last one out closes the bridge
        self.assertEqual(session.remove_worker(2), 8)
        # J15 grew status() with the bridge flag and the known-but-offline graveyard: pin the old keys.
        self.assertEqual({k: session.status()[k] for k in ("running", "workers")},
                         {"running": False, "workers": []})
        self.assertEqual(session.stop(), [])                              # idempotent, nothing left


if __name__ == "__main__":
    unittest.main(verbosity=2)
