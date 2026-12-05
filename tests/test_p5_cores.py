"""P5 (the machine-wide app) tests, the session Boris steered: "patch decompdecomp so it can use 100% of
my system if it needs it -> it runs only about 30% of my system". The investigation's finding: the app's
parallel surfaces were width-capped by constants, not by the machine — the shared background pool
(drafts, permuter, deep searches, make_readable) at a fixed 4 threads on a `min()`, and beside it the
autopilot's default 3, the twins machine's 3, the compiler-test pass's 4, the deep-search cap's 2, the
post-context-edit check's 8 — every one of them holds one compiler subprocess at a time, so the whole
app stacked up to about a third of a wide machine while the compilers' own gate (compiler.py,
cpu-minus-one) sat mostly unused. The patch makes every width FOLLOW THE MACHINE
(WORKERS = max(1, cpu - RESERVED_CORES), RESERVED_CORES 0 since J52's wave: the reservation ended,
the workers' lowered CPU priority is what orders the machine, not a closed lane):
start_autopilot and twins.run take the machine's width when the caller brings none (and since
J53's wave a fork rides the machine too: the try-builder still builds one file at a time, but the
lane no longer narrows), the compiler test and the context-edit check follow it too, and deep searches scale to
a third of the width — still leaving a worker for the automatic permuter, and matching the upstream
suite's own small-machine points (1->1, 2->1, 3->2, 4->2) exactly. The suite proves the widths land
where the machine puts them, with a recorded autopilot runner and a retuned WORKERS: no new tools, no
roster change, and the lowered-priority initializer still rides every worker. The code under test is
the app's own; only third-party imports are stubbed (_stubs, plus mcp/anyio for the app's wiring).

Run: python3 tests/test_p5_cores.py"""

import json
import subprocess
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
from decompnet import seeds  # noqa: E402
from decompnet.app import deep_permuter, patchset, tools, workers  # noqa: E402  # noqa: E402
from decompnet.app.engine import autopilot as AP  # noqa: E402
from decompnet.app.engine.autopilot import AutopilotMixin  # noqa: E402
from decompnet.network import Network  # noqa: E402

SRC = Path(decompnet.__file__).parent


class _Recorder:
    """stands in for one autopilot run: records the width start_autopilot resolved"""


class CoresCase(unittest.TestCase):
    def setUp(self):
        self._old_workers = workers.WORKERS
        self._old_available, self._old_target = seeds.available, seeds.m2c_target
        seeds.available = lambda: True
        seeds.m2c_target = lambda tc: "mips"
        self.addCleanup(self._restore)

    def _restore(self):
        workers.WORKERS = self._old_workers
        seeds.available, seeds.m2c_target = self._old_available, self._old_target
        for state in getattr(CoresCase, "autopilots", {}).values():  # never leave a thread thinking it runs
            state.get("stop") and state["stop"].set()

    # --------------------------------------------------------------- the width follows the machine

    def test_the_formula_follows_the_cpu_count(self):
        out = subprocess.run(
            [sys.executable, "-c",
             "import os, sys; sys.path.insert(0, %r); os.cpu_count = lambda: 16\n"
             "import decompnet.cores as c; c._affinity_probe = lambda: None; c._quota_probe = lambda: None\n"
             "import decompnet.app.workers as w\n"
             "first = w.WORKERS\n"  # captured before the narrower machine's reload of the SAME module
             "os.cpu_count = lambda: 1\n"
             "import importlib; importlib.reload(w)\n"
             "print(first, w.WORKERS)" % (str(SRC.parent),)],
            capture_output=True, text=True, env={"PYTHONPATH": str(SRC.parent), "PATH": "/usr/bin:/usr/local/bin"})
        self.assertEqual(out.returncode, 0, out.stderr)
        wide, _narrow = out.stdout.split()  # 16 cpus -> 16 workers: nothing reserved, the niceness orders
        self.assertEqual(int(wide), 16)
        self.assertEqual(workers.RESERVED_CORES, 0)  # J52: the niceness orders the machine

    def test_deep_searches_scale_but_always_leave_a_worker(self):
        for width, want in ((14, 4), (9, 3), (6, 2), (4, 2), (3, 2), (2, 1), (1, 1)):
            workers.WORKERS = width
            self.assertEqual(deep_permuter.max_searches(), want, width)  # #244's points (3->2, 4->2) hold

    def test_start_autopilot_takes_the_machines_width(self):
        seen = []

        class FS:
            def all(self, *a, **k): return [{"id": 5}]

            def one(self, *a, **k): return None

        class Forks:
            autopilot_one = staticmethod(lambda *a, **k: "draft")

            def autopilot_prepare(self, fork): return [1, 2, 3]

        def make(fork=""):
            class Net(AutopilotMixin):
                autopilots = {}

                def project_missing(self, proj): return None

                def _project(self, slug):
                    return {"id": 1, "slug": "tf2",
                            "config": json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219"}})}

                def fork_slug(self, slug): return fork

                def cfg(self, proj): return {"compiler": {"toolchain": "mwccpsp-3.0.1-b219"}}

                def _autopilot_run(self, slug, ids, state, width, try_one):
                    seen.append(width)
            Net.store, Net.forks = FS(), Forks()
            return Net()

        workers.WORKERS = 11
        make().start_autopilot("tf2")                     # no width: the machine's
        self._wait_for(seen, 11, "autonomous width")
        make().start_autopilot("tf2", width=4)            # the caller's reason wins
        self._wait_for(seen, 4, "explicit width")
        make(fork="games/x").start_autopilot("tf2")       # a fork rides the machine too since J53: one file built per try
        self._wait_for(seen, 11, "fork width")  # J53: the lane follows the machine now, not a minus
        self.assertEqual(AP.MAX_RUNNING, 2)  # the import-storm guard stands: two of them already fill a wide machine

    def _wait_for(self, seen, want, label):
        for _ in range(50):
            if seen and seen[-1] == want:
                return
            time.sleep(0.02)
        raise AssertionError(f"{label}: recorded {seen}, wanted {want}")

    def test_networks_transient_pool_follows_the_width(self):
        tmp = tempfile.mkdtemp()
        workers.WORKERS = 3
        net = Network(Path(tmp) / "a.db")
        self.assertEqual(net._pool._max_workers, 3)
        workers.WORKERS = 6  # the read is live: a retuned width shapes the next network, no restart
        net2 = Network(Path(tmp) / "b.db")
        self.assertEqual(net2._pool._max_workers, 6)

    # --------------------------------------------------------------- the wiring stays

    def test_the_wiring_follows_the_machine_and_the_priority_stays(self):
        wsrc = (SRC / "app" / "workers.py").read_text(encoding="utf-8")
        self.assertIn("WORKERS = max(1, cores.usable() - RESERVED_CORES)", wsrc)  # no fixed cap — the scanner reads the machine
        self.assertNotIn("MAX_WORKERS", wsrc)  # the cap of 4 is gone, not bypassed
        self.assertIn("initializer=_lower_priority", wsrc)  # GUI first by PRIORITY, not by narrowness
        self.assertIn("RESERVED_CORES = 0", wsrc)
        tsrc = (SRC / "app" / "twins.py").read_text(encoding="utf-8")
        self.assertIn("width = max(1, width or workers.WORKERS)", tsrc)  # twins follow too  # J35: the test answers to truth
        self.assertIn("ThreadPoolExecutor(max_workers=width)", tsrc)
        isrc = (SRC / "app" / "engine" / "importing.py").read_text(encoding="utf-8")
        self.assertIn("ThreadPoolExecutor(workers.WORKERS)", isrc)  # the compiler test follows too
        dsrc = (SRC / "app" / "deep_permuter.py").read_text(encoding="utf-8")
        self.assertIn("min(max(2, workers.WORKERS // 3), workers.WORKERS - 1)", dsrc)
        nsrc = (SRC / "network.py").read_text(encoding="utf-8")
        self.assertIn("max_workers=workers.WORKERS", nsrc)  # the context-edit check follows too

    def test_no_new_tools_no_roster_change(self):
        self.assertEqual(len(tools.HANDLERS), 57)  # 55 here; W8 made it 56, W10's export meter 57
        self.assertIn("share_knowledge", tools.FAST_LANE)  # P4's lane intact
        self.assertIn("claim_function", tools.FAST_LANE)
        self.assertEqual(patchset.PATCH_GROUPS["the fleet meter"], ("fleet_stats",))
        full = patchset.patch_line(patchset.ALL_TOOLS)
        self.assertIn("the fleet meter (fleet_stats)", full)
        self.assertTrue(full.endswith("present."))


if __name__ == "__main__":
    unittest.main(verbosity=2)
