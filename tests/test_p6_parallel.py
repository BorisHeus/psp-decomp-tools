"""P6 (the autopilot's parallel project) tests, Boris's steer: "maybe we can program the autopilot to be
referencing the parallel project in decompdecomp". The autopilot's run gains the parallel-project pass
between its twins and its drafts: when the project's config key "reference" names another project here
(X1's own default key, the one compare_projects reads), that project's matched (or parked-best) C for
an open function's counterpart is tried under this project's judge first — the X2 replay and X3 sweep
pattern as free machine work. Counterparts resolve the honest way only: a twin recorded for that
reference names the pair outright (delta first, label second); otherwise the neighbourhood's recorded
deltas pair by address (twin_candidates' ranking, window and family — families never mix); the config
key "delta" is the last resort; and a function with nothing on record simply keeps waiting for its
draft. The twins' own discipline rides every try (a claim held only while it compiles, claimed ones
refused as skips, provenance in the source), the state counters (parallel, parallel_matched) land in
the autopilot's status and its persisted summary, and no tool surface changes: this suite proves the
counterpart resolution, the refusals, the real-path claim skip, the full work run's phases and
events, and the wiring — all with only third-party imports stubbed.

Run: python3 tests/test_p6_parallel.py"""

import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
# RomNetwork imports more elftools submodules than _stubs pre-creates: S3's meta-path finder fakes any
# elftools.* the same _stubs way, and yaml rides the shared stub file too.
import importlib.abc  # noqa: E402
import importlib.machinery  # noqa: E402

import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)


class _ElfStubLoader(importlib.abc.Loader):
    def create_module(self, spec):
        mod = _stubs._StubModule(spec.name)
        mod.__path__ = []
        return mod

    def exec_module(self, module):
        pass


class _ElfStubFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname == "elftools" or fullname.startswith("elftools."):
            return importlib.machinery.ModuleSpec(fullname, _ElfStubLoader())
        return None


sys.meta_path.append(_ElfStubFinder())
_stubs._ensure("yaml")
sys.modules["yaml"].__path__ = []

for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                    ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                    ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)

from decompnet.app import patchset, tools  # noqa: E402
from decompnet.app.engine import RomNetwork  # noqa: E402

CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
REF_CFG = json.dumps({"compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})


class ParallelCase(unittest.TestCase):
    """Two projects in one store: 'a' (the working board, config reference 'b') and 'b' (the parallel
    project with matched sources). one() in the pass calls try_quietly, which the tests stub per case —
    except the real-path claim skip, where an instance-scoped _compile proves nothing ever compiles."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        net = RomNetwork(self.dir / "t.db", self.dir)
        self.net = net
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('a','A','mips','/tmp',?)", (CFG,))
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES('b','B','mips','/tmp',?)", (REF_CFG,))
            a = db.execute("SELECT id FROM projects WHERE slug='a'").fetchone()["id"]
            b = db.execute("SELECT id FROM projects WHERE slug='b'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (a,))
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (b,))
            for name, vram in (("f1", 0x100), ("f2", 0x1040), ("f3", 0x8000), ("f4", 0x9000), ("done", 0x108)):
                db.execute("INSERT INTO functions(project_id,name,status,n_insns,size,asm,attempts,vram) "
                           "VALUES(?,?,'open',28,112,'',3,?)", (a, name, vram))
            db.execute("UPDATE functions SET matched_source='int A(){return 1;}', status='matched' "
                       "WHERE name='done'")
            for name, vram, src in (("b_one", 0xE0, "int b_one(){return 2;}"),
                                    ("b_parked", 0x140, ""), ("b_two", 0x1020, "int b_two(){return 3;}"),
                                    ("b_far", 0x8400, "int b_far(){return 4;}"),
                                    ("b_lonely", 0x4000, "int b_lonely(){return 5;}")):
                db.execute("INSERT INTO functions(project_id,name,status,n_insns,size,asm,attempts,vram) "
                           "VALUES(?,?,'matched',28,112,'',3,?)", (b, name, vram))
                db.execute("UPDATE functions SET matched_source=?, best_source=? WHERE name=?",
                           (src, src + " /*best*/", name))
        self._set_config("a", {"reference": "b"})
        self.agent, _ = net.local_agent("autopilot")
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def _set_config(self, slug, extra):
        with self.net.store.tx() as db:
            cfg = json.loads(db.execute("SELECT config FROM projects WHERE slug=?", (slug,)).fetchone()["config"])
            cfg.update(extra)
            db.execute("UPDATE projects SET config=? WHERE slug=?", (json.dumps(cfg), slug))

    def _fn_id(self, name, slug="a"):
        return self.net.store.one("SELECT id FROM functions WHERE name=? AND project_id="
                                 "(SELECT id FROM projects WHERE slug=?)", name, slug)["id"]

    def _record_twin(self, fn, ref_addr, delta, family_key="b"):
        with self.net.store.tx() as db:
            db.execute("INSERT INTO project_twins(function_id,reference,ref_addr,spot,delta,"
                       "verification,agent_id,created_at) VALUES(?,?,?,'',?,'x',1,0)",
                       (self._fn_id(fn), family_key, ref_addr, delta))

    def _stub_try(self, matched=True):
        def try_quietly(agent, proj, fn, source):
            self.calls.append((proj["slug"], fn["name"], source))
            return {"matched": matched, "score": 10 if matched else 900}
        self.net.try_quietly = try_quietly  # instance stub (the real one's discipline has its own tests)

    def _state(self):
        return {"state": "running", "total": 0, "tried": 0, "matched": 0, "near": 0, "twins": 0,
                "parallel": 0, "parallel_matched": 0, "no_drafts": "", "phase": "queued",
                "started_at": time.time(), "stop": threading.Event()}

    def _run(self, state=None):
        state = state or self._state()
        self.net._autopilot_parallel(self.agent, self.net._project("a"), state, 4)
        return state

    def _wait(self, cond, label):
        for _ in range(50):
            if cond():
                return
            time.sleep(0.02)
        raise AssertionError(label)

    # ---------------------------------------- counterpart resolution: the three honest routes

    def test_twin_row_names_the_counterpart_both_ways(self):
        self._record_twin("f1", "b_one", 0x20)                       # delta first: 0x100-0x20 = 0xE0
        self._record_twin("f2", "b_two", None)  # no delta: the label itself names the counterpart
        self._stub_try(matched=True)
        state = self._run()
        by_name = {c[1]: c for c in self.calls}
        self._wait(lambda: len(self.calls) >= 2, "both recordings tried")
        self.assertIn("/* replayed from b's b_one by autopilot (the parallel project) */", by_name["f1"][2])
        self.assertIn("int b_one(){return 2;}", by_name["f1"][2])
        self.assertIn("replayed from b's b_two", by_name["f2"][2])
        self.assertEqual(state["parallel"], 2)
        self.assertEqual(state["parallel_matched"], 2)
        self.assertEqual(state["matched"], 2)

    def test_neighbourhood_delta_pairs_but_families_never_mix(self):
        # f2's own twin row with delta 0x20 says nothing about f4; f4 lives one window away with a
        # DIFFERENT family recorded nearby — its inference must stay empty (no invention, no leaking).
        self._record_twin("f1", "b_one", 0x20)
        with self.net.store.tx() as db:
            db.execute("INSERT INTO project_twins(function_id,reference,ref_addr,spot,delta,"
                       "verification,agent_id,created_at) VALUES(?, 'other', 'x_other', '', 0x1000, "
                       "'x', 1, 0)", (self._fn_id("f2"),))
        self._stub_try(matched=False)
        state = self._run()
        by_name = {c[1]: c for c in self.calls}
        self.assertIn("f1", by_name)          # recorded outright
        self.assertIn("f2", by_name)          # 0x1040-0x20 = 0x1020, via f1's family delta in the window
        self.assertIn("replayed from b's b_two", by_name["f2"][2])
        self.assertNotIn("f3", by_name)      # far from every twin, no config delta: waiting for its draft
        self.assertNotIn("f4", by_name)      # 'other' family's delta must not leak into b's inference
        self.assertNotIn("b_lonely", "".join(c[2] for c in self.calls))  # never paired without a link
        self.assertEqual(state["parallel"], 2)

    def test_config_delta_is_the_last_resort_and_honesty_skips(self):
        self._set_config("a", {"reference": "b", "delta": "-0x400"})   # f3: 0x8000+0x400 = 0x8400
        self._stub_try(matched=True)
        state = self._run()
        by_name = {c[1]: c for c in self.calls}
        self.assertIn("f3", by_name)
        self.assertIn("replayed from b's b_far", by_name["f3"][2])
        self.assertNotIn("done", by_name)     # matched here already: never re-tried
        self.assertEqual(state["parallel_matched"], 1)
        # f4 has a yes-source counterpart at 0x4000-0x80 but nothing on record: never paired

    def test_unknown_reference_is_a_honest_no_op(self):
        self._set_config("a", {"reference": "nope"})
        self._stub_try()
        state = self._run()
        self.assertEqual(self.calls, [])
        self.assertEqual(state["parallel"], 0)
        self._set_config("a", {})            # no reference at all: same quiet result
        state = self._run()
        self.assertEqual(self.calls, [])
        self._set_config("a", {"reference": "a"})
        state = self._run()                 # self-named: refused, not looped
        self.assertEqual(self.calls, [])

    # ------------------------------------------- the discipline: the real claim path

    def test_live_claim_refused_on_the_real_path(self):
        self._record_twin("f1", "b_one", 0x20)
        with self.net.store.tx() as db:  # f1 alone on the open board: no neighbour may compile either
            db.execute("UPDATE functions SET status='matched' WHERE project_id=? AND name IN ('f2','f3','f4')",
                       (self.net._project("a")["id"],))
        with self.net.store.tx() as db:
            now = time.time()
            db.execute("INSERT INTO claims VALUES(?,?,?,?)", (self._fn_id("f1"), self.agent.id, now, now + 300))
        compiled = []

        def no_compile(*a, **k):
            compiled.append(1)
            raise AssertionError("the parallel pass must not compile a function someone holds")

        self.assertNotEqual(self.net.store.all("SELECT * FROM claims"), [],
                            "fixture bug: the claim never landed")
        self.net._compile = no_compile       # the REAL try_quietly/_try_quietly runs; _compile is the seam
        state = self._run()
        self.assertEqual(compiled, [])
        self.assertEqual(state["parallel"], 0)
        with self.net.store.tx() as db:
            db.execute("DELETE FROM claims WHERE function_id=?", (self._fn_id("f1"),))

    # ------------------------------------------- the whole run: phases, events, persistence

    def test_work_run_phases_parallel_between_twins_and_drafts(self):
        self._record_twin("f1", "b_one", 0x20)
        self._stub_try(matched=True)
        self.net.twins.full_pass = lambda slug: types.SimpleNamespace(matched=1, state="done")  # one same-ROM twin matches, its card done (J43)
        state = self._state()
        self.net._autopilot_work("a", [], state, 4)   # no drafts: ids empty, the m2c gate is upstream
        self.assertEqual(state["state"], "done")   # the phase label keeps the last phase ("drafts")
        self.assertEqual(state["twins"], 1)
        self.assertEqual(state["parallel"], 2)            # f1 by its twin row, f2 by the neighbourhood
        self.assertEqual(state["parallel_matched"], 2)
        self.assertEqual(state["matched"], 3)             # the twin and both parallel replays
        rows = self.net.store.all("SELECT kind, detail FROM events WHERE kind='autopilot' ORDER BY id")
        texts = [r["detail"] for r in rows]
        self.assertTrue(any("matched from b's replays (the parallel-project pass)" in t for t in texts),
                        texts)
        self.assertTrue(all("machine drafts" not in t for t in texts),
                        "a parallel match must not be announced as a machine draft")
        cfg = json.loads(self.net.store.one("SELECT config FROM projects WHERE slug='a'")["config"])
        self.assertEqual(cfg["autopilot"]["parallel"], 2)
        self.assertEqual(cfg["autopilot"]["parallel_matched"], 2)
        self.assertEqual(cfg["autopilot"]["twins"], 1)

    # ------------------------------------------- wiring: the roster is the fleet's contract

    def test_wiring_and_roster_unchanged(self):
        import decompnet
        ap = (Path(decompnet.__file__).parent / "app" / "engine" / "autopilot.py").read_text(encoding="utf-8")
        for token in ('state["phase"] = "parallel"',
                      'self._autopilot_parallel(agent, proj, state, workers)',
                      '"parallel": 0, "parallel_matched": 0,',
                      '"parallel_matched", "started_at"',
                      'state.get("twins", 0) - state.get("parallel_matched", 0)',
                      'from ...network import TWIN_DELTA_WINDOW, Agent, NetworkError, _parse_delta'):
            self.assertIn(token, ap)
        self.assertEqual(len(tools.HANDLERS), 57)  # 55 here; W8 made it 56, W10's export meter 57
        self.assertEqual(len(patchset.PATCH_GROUPS), 16)  # 14 here; W8's deep permuter and W10's export meter made it 16
        self.assertNotIn("parallel", tools.HANDLERS)
        self.assertIn("reference", self.net.start_autopilot.__doc__)


if __name__ == "__main__":
    unittest.main()
