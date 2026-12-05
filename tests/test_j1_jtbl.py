#!/usr/bin/env python3
"""J1 (the jumptable truth) tests: the judge's data comparison reads the ROM bytes a candidate's
own data stands for — but where the read finds no bytes backed (a segment the read cannot reach,
.bss), verify_data returned SILENTLY, and the match line then claimed "byte-identical" over a
jump table nobody had compared. The d5-3 law (project fact law:jumptable-nesting-check) says
exactly what that silence hides: instruction-identical code with a structurally wrong switch
writes wrong table ENTRIES, five of them once. J1 makes the silence speak: match.py records every
datum verification could not read (LinkResult.unverified, named for the ROM symbol), the judge
carries them into the verdict with their own prefix (exact stays what the linked bytes prove), and
the match text says which words "byte-identical" never covered — for a jtbl, with the law's
advice: read_data the table symbols and confirm the case arms before calling the switch solved.
They are not problems with the agent's code, so they never print under "when linking your code",
and they speak only on a match. No new tools; roster unchanged (HANDLERS 57, PATCH_GROUPS 16).

Run:  python3 tests/test_j1_jtbl.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_j1_jtbl.py   # explicit source tree"""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import os as _os  # noqa: E402

import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)

_src = _os.environ.get("DECOMP_SRC")
if not _src:
    for _found in sorted((Path(__file__).resolve().parent.parent / "build").glob("decompdecomp-*/src")):
        _src = str(_found)
        break
if _src:
    sys.path.insert(0, _src)

for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                    ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                    ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}), ("anyio", {})):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    sys.modules.setdefault(name, mod)

import decompnet  # noqa: E402
import decompnet.scoring as scoring  # noqa: E402
from decompnet.network import Network  # noqa: E402

BASE_CFG = {"compiler": {"toolchain": "mwccpsp-3.0.1-b192", "flags": ["-O3"]}}
CAND = object()  # the canonical form scoring.diff would have built from the linked bytes
UV_JTBL = "unverified jtbl_0880CE54 at 0x880CE54, 28 bytes (no ROM bytes there)"
UV_OTHER = "unverified D_08801200 at 0x8801200, 16 bytes (no ROM bytes there)"


class _Obj:  # the compile result stub
    ok = True
    obj = b""
    log = ""


class JtblTruth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.net = net = Network(Path(self.tmp.name) / "t.db")
        self.alice = net.authenticate(net.register_agent("alice", "Boris"))
        with net.store.tx() as db:
            db.execute("INSERT INTO projects(slug,name,arch,root,config) VALUES(?,?,?,?,?)",
                       ("tf2", "TF2", "mips", "/tmp", json.dumps(BASE_CFG)))
            proj = db.execute("SELECT id FROM projects WHERE slug='tf2'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at) "
                       "VALUES(?,1,'',NULL,'',0)", (proj,))
            db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts) "
                       "VALUES(?,?,?,?,28,112,'',0)", (proj, "CE54", "open", 0x0880CE54))
        # collaborators outside J1's behavior, stubbed the E2 way: the code under test is the verdict text
        self.net._compile = lambda proj, header, source, fn: _Obj()
        self.net._target_obj = lambda fn, proj: object()
        self.net.repeat_of = lambda key, agent, fn: None
        self.net.ledger_repeat_of = lambda agent, fn, ctx, source: None
        self.net._record = lambda fn, agent, score, source, version, matched=False: None
        self.net.remember_compile = lambda key, agent, fn, text, score: None
        self.net.keep_diff = lambda agent_id, function_id, rows: None
        self.net.same_score_note = lambda function_id, agent_id, score, source, st=None: ""
        self.net.stall_note = lambda function_id, agent_id, st=None: ""
        self.net.scoring = scoring  # route scoring.diff through the real module, patched per test
        self.real_diff = scoring.diff  # (put back in tearDown: the module outlives this test, the run needs it)
        self.net.scoring.diff = lambda target, candidate: scoring.DiffResult(0, 100, [], False)
        self.net._evaluate = lambda fn, proj, obj: (CAND, False, [])

    def tearDown(self):
        scoring.diff = self.real_diff
        self.tmp.cleanup()

    def _drive(self, verdict, problems):
        """One attempt through the real _judged_attempt with the collaborators pinned."""
        self.net._evaluate = lambda fn, proj, obj: (CAND, verdict, list(problems))
        return self.net.attempt(self.alice, "CE54", "int CE54(void) { return 0; }", "tf2")

    # ------------------------------------------------- the match text speaks the truth

    def test_match_with_unverified_jtbl_names_the_law(self):
        out = self._drive(True, [UV_JTBL])
        self.assertTrue(out["matched"])
        self.assertIn("✅ MATCH!", out["text"])
        self.assertIn("⚠️", out["text"])
        self.assertIn("jtbl_0880CE54 at 0x880CE54, 28 bytes (no ROM bytes there)", out["text"])
        self.assertIn("the table's entries were never compared", out["text"])
        self.assertIn("read_data the jtbl symbols", out["text"])
        self.assertIn("before calling this switch solved", out["text"])

    def test_match_with_unverified_data_names_it_honestly(self):
        out = self._drive(True, [UV_OTHER])
        self.assertTrue(out["matched"])
        self.assertIn("⚠️", out["text"])
        self.assertIn("D_08801200 at 0x8801200, 16 bytes (no ROM bytes there)", out["text"])
        self.assertIn("read_data them by hand before trusting this match", out["text"])
        self.assertNotIn("switch solved", out["text"])  # the law's advice is a jumptable's alone

    def test_clean_match_says_nothing_new(self):
        out = self._drive(True, [])
        self.assertTrue(out["matched"])
        self.assertIn("✅ MATCH! CE54 is byte-identical to the target (28 instructions).", out["text"])
        self.assertNotIn("⚠️", out["text"])
        self.assertNotIn("never compared", out["text"])

    # -------------------------------------- the non-match path keeps them out of the noise

    def test_nonmatch_filters_unverified_from_linking_notes(self):
        out = self._drive(False, [UV_JTBL, "a datum differs problem"])
        self.assertFalse(out["matched"])
        self.assertIn("a datum differs problem", out["text"])   # the real problem still prints
        self.assertNotIn("no ROM bytes there", out["text"])      # the unverified stay silent here
        self.assertNotIn("⚠️", out["text"])

    def test_nonmatch_with_only_unverified_prints_no_linking_section(self):
        out = self._drive(False, [UV_OTHER])
        self.assertFalse(out["matched"])
        self.assertNotIn("when linking your code", out["text"])
        self.assertNotIn("no ROM bytes there", out["text"])

    # ------------------------------------------------------------------ wiring tokens

    def test_wiring_tokens(self):
        root = Path(decompnet.__file__).parent
        match = (root / "rom" / "match.py").read_text(encoding="utf-8")
        for token in ('self.unverified: list[str] = []',
                      'self.unverified.append(f"{self.symbols.label(addr)} at 0x{addr:X}, {n} bytes '
                      '(no ROM bytes there)")',
                      'placements, self.unverified)'):
            self.assertIn(token, match)
        link = (root / "rom" / "link.py").read_text(encoding="utf-8")
        self.assertIn("unverified: list[str] = field(default_factory=list)", link)
        judging = (root / "app" / "engine" / "judging.py").read_text(encoding="utf-8")
        self.assertIn("res.problems.extend(f'unverified {u}' for u in res.unverified)", judging)
        network = (root / "network.py").read_text(encoding="utf-8")
        self.assertIn('[p[len("unverified "):] for p in problems if p.startswith("unverified ")]', network)
        self.assertIn('jtbls = [u for u in unverified if u.startswith("jtbl_")]', network)

    def test_roster_untouched(self):
        from decompnet.app import patchset, tools  # noqa: E402  (HANDLERS / PATCH_GROUPS, third-party stubbed)
        self.assertEqual((len(tools.HANDLERS), len(patchset.PATCH_GROUPS)), (57, 16))


if __name__ == "__main__":
    unittest.main(verbosity=0)
