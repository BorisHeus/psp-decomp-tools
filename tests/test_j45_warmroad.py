"""J45 (warmroad): the hot road runs warm - 20 anti-wall and performance upgrades, wave 2 of 10.

Patch 88 banks the second scheduled wave. The leads came from wave 1's banked measurements and a
fresh tree survey; every count below is recomputed from the tree, never from memory. The twenty:

  scoring.py (4) the target's warm side (_TARGET_MEMO + _reloc_sig + _target_view, reader-keyed) and
    diff() wired to it; network.py (5) the ROM judge's _target_obj memo, the base _target_obj memo,
    _self_scorecard in one statement, events() "more" by existence; store.py (1) temp_store=MEMORY;
    app/engine/judging.py (4) two target-obj memo sites and the autopilot's graduated backoff;
    app/rangecheck.py (6) the quiet-window drain, its wake re-arm, _cash_walls with the store's own
    lock; app/twins.py (2) the after-match wake Event; app/collab.py (3) the graduated let-in retry;
    compiler.py (1) the 30 ms poll; app/deep_permuter.py (1) the 100 ms lease look; app/saves.py (1)
    the 50 ms clone poll; app/patchset.py (1) the badge. House census recomputed from the tree:
    29 markers, 11 files."""

import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
for _name, _attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                      ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                      ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                      ("mcp.server.streamable_http", {"MCPServer": object}),
                      ("mcp.server.streamable_http_manager", {}), ("anyio", {})):
    _mod = types.ModuleType(_name)
    for _k, _v in _attrs.items():
        setattr(_mod, _k, _v)
    sys.modules.setdefault(_name, _mod)

PASS = 0
FAIL = 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + (1 if ok else 0), FAIL + (0 if ok else 1)
    return ok


def read(*parts) -> str:
    return find_src().joinpath("decompnet", *parts).read_text(encoding="utf-8")


CENSUS = {
    "scoring.py": 4,
    "network.py": 5,
    "store.py": 1,
    "app/engine/judging.py": 4,
    "app/rangecheck.py": 6,
    "app/twins.py": 2,
    "app/collab.py": 3,
    "compiler.py": 1,
    "app/deep_permuter.py": 1,
    "app/saves.py": 1,
}  # J46's badge roll moved patchset.py's marker out of J45's census (28 across 10 files now)


def main() -> int:
    print("J45 (warmroad: the hot road runs warm - 20 upgrades, wave 2 of 10)")
    src = find_src()
    sys.path.insert(0, str(src))
    from decompnet import (
        network,  # noqa: E402
        scoring,  # noqa: E402
    )
    from decompnet.app import patchset, tools  # noqa: E402
    from decompnet.app.engine import judging  # noqa: E402

    # -- 1. the badge and the roster: PATCH_LEVEL 101, the J45 phrase, nothing else moved --------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J45 marker, exactly ------------------------------
    print(".. check 2", flush=True)
    census_read = {}
    for rel, want in CENSUS.items():
        census_read[rel] = read(*rel.split("/")).count("# J45")
    extra = {}
    for p in sorted(src.joinpath("decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J45")
        rel = str(p.relative_to(src.joinpath("decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 10 files carry exactly their pinned counts, the tree exactly 28",
          census_read == CENSUS and not extra and sum(CENSUS.values()) == 28 and len(CENSUS) == 10,
          f"read={census_read} extra={sorted(extra)[:2]}")

    # -- 3. every named site's shape is pinned in the patched source ----------------------------------
    print(".. check 3", flush=True)
    sc = read("scoring.py")
    st = read("store.py")
    nw = read("network.py")
    jg = read("app", "engine", "judging.py")
    rc = read("app", "rangecheck.py")
    tw = read("app", "twins.py")
    co = read("app", "collab.py")
    cp = read("compiler.py")
    dp = read("app", "deep_permuter.py")
    sv = read("app", "saves.py")
    pins = {
        "scoring: the warm memo": "_TARGET_MEMO: dict = {}" in sc and "_TARGET_MEMO_MAX = 96" in sc,
        "scoring: the reloc signature": "def _reloc_sig(relocs) -> tuple | None:" in sc
        and "tuple(r.key() for r in relocs)" in sc,
        "scoring: the target view": "def _target_view(fn, reader)" in sc
        and "hashlib.sha256(fn.code).hexdigest()" in sc,
        "scoring: diff rides the warm side": "dasm = disassemble" in sc
        and "_target_view(target, dasm)" in sc and "t_ins, t_mn, t_fp = warm" in sc,
        "store: the rank tables stay off the disk": 'self.conn.execute("PRAGMA temp_store=MEMORY")' in st,
        "network: the base target memo": 'self.__dict__.setdefault("_ntarget_memo", {})' in nw
        and 'hashlib.sha256(fn["target"]).hexdigest()' in nw,
        "network: the scorecard in one round trip":
            "(SELECT COUNT(*) FROM functions WHERE project_id=? AND matched_agent_id=?) AS m" in nw
            and "AS w\"," in nw and nw.count("def _self_scorecard") == 1,
        "network: events' more is an existence look":
            'SELECT 1 AS x FROM events WHERE project_id=? AND id>? LIMIT 1' in nw
            and 'ORDER BY id DESC LIMIT 1 OFFSET ?' in nw,
        "judging: the ROM judge's target memo": 'self.__dict__.setdefault("_jtarget_memo", {})' in jg
        and '(fn["id"], fn["name"], hashlib.sha256(fn["target"]).hexdigest(), fn["relocs"] or "")' in jg,
        "judging: the autopilot's graduated backoff": "backoff = 0.2" in jg
        and "backoff = min(0.8, backoff * 2)" in jg
        and "_bell_wait(bell, backoff)" in jg
        and "def _bell_wait(bell, backoff):" in jg,
        "rangecheck: the quiet window": "_RECHECK_QUIET_SECONDS = 0.05" in rc
        and "wake.wait(min(_RECHECK_QUIET_SECONDS, RECHECK_DEBOUNCE_SECONDS))" in rc,
        "rangecheck: the ask wakes the drain":
            'self._wake.setdefault(slug, threading.Event()).set()' in rc,
        "rangecheck: _cash_walls takes the store's lock":
            "def _cash_walls(self, proj, thread_name: str) -> None:" in rc
            and "self.net.store.lock.acquire()" in rc
            and 'self._cash_walls(proj, "harvest-applyall")' in rc
            and 'self._cash_walls(proj, f"harvest-{c[\'id\']}")' in rc
            and '"time.sleep(2.0)"' not in rc,
        "twins: the after-match wake": 'self._wake.setdefault(proj["id"], threading.Event()).set()' in tw
        and 'wake = self._wake.setdefault(proj["id"], wake)' in tw
        and "wake.wait(2.0)" in tw,
        "collab: the graduated let-in retry": "_LET_IN_FIRST = 0.5" in co
        and "next_look = _LET_IN_FIRST" in co and "next_look = min(LET_IN_EVERY, next_look * 2)" in co,
        "compiler: the 30 ms poll": "proc.communicate(timeout=0.03)" in cp,
        "deep_permuter: the 100 ms lease look": "time.sleep(min(0.1, max(0, search.deadline - time.monotonic())))" in dp,
        "saves: the 50 ms clone poll": "proc.communicate(timeout=0.05)" in sv,
    }
    check("every named upgrade site's shape rides the patched source exactly",
          all(pins.values()) and len(pins) == 18,
          f"off={[k for k, v in pins.items() if not v][:3]}")

    # -- 4. the warm side answers from the memo, a stub stays cold -------------------------------------
    print(".. check 4", flush=True)
    class FakeTarget:
        name = "f"
        arch = "m"
        big_endian = False
        cpu = None
        code = b"code"
        relocs = ()
        calls = 0
        def fingerprint(self):
            return "fp"

    class Counter:
        def __init__(self):
            self.n = 0
        def __call__(self, fn):
            self.n += 1
            fn.calls += 1
            class I:
                mnemonic = "nop"
                text = "nop"
            return [I(), I()]

    r1 = Counter()
    fn = FakeTarget()
    a1 = scoring._target_view(fn, r1)
    a2 = scoring._target_view(fn, r1)
    r2 = Counter()
    a3 = scoring._target_view(fn, r2)
    stub = scoring._target_view(object(), r1)  # not a real target's shape
    check("the warm side: a second read never pays the walk again, a different reader never "
          "cross-caches, a stub answers None and stays cold",
          a1 is a2 and r1.n == 1 and fn.calls == 2 and a3 is not a1 and r2.n == 1 and stub is None
          and len(scoring._TARGET_MEMO) >= 2,
          f"r1={r1.n} r2={r2.n} calls={fn.calls} memo={len(scoring._TARGET_MEMO)}")

    # -- 5. the judge's target memo: same row, same object; a hand-built row stays uncached -------------
    print(".. check 5", flush=True)
    net = network.Network.__new__(network.Network)
    row = {"id": 9, "name": "f", "target": b"bytes", "relocs": "[]"}
    proj = {"arch": "m", "big_endian": 0}
    o1 = network.Network._target_obj(net, row, proj)
    o2 = network.Network._target_obj(net, row, proj)
    second = dict(row)
    second["target"] = b"other bytes"  # an edited target: its own key, its own object
    o3 = network.Network._target_obj(net, second, proj)
    memo = net.__dict__.get("_ntarget_memo", {})
    check("the judge's target memo: an unchanged row answers the same object, "
          "an edited target never reads a stale one",
          o1 is o2 and o3 is not o1 and len(memo) == 2,
          f"memo_keys={len(memo)}")

    # -- 6. the autopilot's wait: graduated backoff, the lease and the cap hold ------------------------
    print(".. check 6", flush=True)
    class FakeStore:
        def __init__(self, row):
            self.row = row
        def one(self, q, *a):
            return self.row
    class FakeLease:
        def _function(self, fn, proj):
            return {"id": 9}
    seq = []
    waits = {}
    real_bell_wait = judging._bell_wait
    for label, row in (("lease", {"name": "autopilot", "expires_at": 1003.0}),
                       ("cap", {"name": "autopilot", "expires_at": 1099.0}),
                       ("free", {"name": "b_agent", "expires_at": 1099.0})):
        class Clock:
            def __init__(self):
                self.t = 1000.0
                self.sleeps = 0
            def time(self):
                return self.t
            def sleep(self, d):
                self.t += d
                self.sleeps += 1
                seq.append(round(d, 3))
        c = Clock()
        judging.time = c
        judging._bell_wait = lambda bell, d, _c=c: _c.sleep(d)
        FakeLease.store = property(lambda s, row=row: FakeStore(row))
        judging.JudgeMixin._yield_autopilot(FakeLease(), "f", "p")
        waits[label] = (c.sleeps, c.t)
    import decompnet.app.engine.judging as _j
    _j.time = time
    _j._bell_wait = real_bell_wait
    check("the autopilot's wait: it waits to the claim's end in graduated steps (0.2 doubling to 0.8), "
          "a longer lease meets the cap at the same rate, a claim held by anyone else frees at once",
          waits["lease"][0] == 6 and abs(waits["lease"][1] - 1003.8) < 1e-6
          and waits["cap"][0] == 27 and abs(waits["cap"][1] - 1020.6) < 1e-6
          and waits["free"] == (0, 1000.0) and seq[0] == 0.2 and max(seq) == 0.8,
          f"waits={waits} seq[:6]={seq[:6]}")

    # -- 7. recount: the older counted waves hold, the badge lines moved --------------------------------
    print(".. check 7", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, "
          "J24's 6, J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, "
          "J32's 199, J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, "
          "J40's 9, J41's 10, J42's 79, J43's 11, J44's 24 (the badge lines are J45's now, "
          "exactly as each wave's own suite pins)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199,
                     16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 8. no line carries two waves ----------------------------------------------------------------------
    print(".. check 8", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          f"collisions={collisions[:3]}")

    # -- 9. the unbound-name canary: the whole patched package loads every name it uses -----------------
    print(".. check 9", flush=True)
    import builtins
    import symtable
    allowed = set(dir(builtins)) | {
        "__name__", "__file__", "__doc__", "__builtins__", "__package__", "__spec__", "__debug__",
        "__dict__", "__class__", "__module__", "__qualname__", "__annotations__", "__path__",
        "__cached__", "__all__", "__loader__", "__warningregistry__", "__init__", "__new__",
        "__post_init__", "__set_name__", "__init_subclass__", "__subclasshook__", "__args__",
        "__wrapped__", "__orig_class__", "__orig_bases__", "__parameters__", "__mro_entries__",
    }

    def walk(st):
        yield st
        for ch in st.get_children():
            yield from walk(ch)

    found = []
    for p in sorted((src / "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        try:
            top = symtable.symtable(p.read_text(encoding="utf-8"), str(p), "exec")
        except Exception:
            found.append((p.name, "top", "PARSE-FAIL"))
            continue
        bound = {s.get_name() for s in top.get_symbols()
                 if s.is_assigned() or s.is_imported() or s.is_parameter() or s.is_local()}
        for scope in walk(top):
            for s in scope.get_symbols():
                if s.is_global() and s.get_name() not in bound and s.get_name() not in allowed:
                    found.append((Path(scope.get_name()).name or p.name, s.get_name(), scope.get_name()))
    check(f"the whole package has zero unbound names ({found[0][2] if found else 'clean sweep'})",
          not found, "; ".join(f"{a}[{b}] -> {c}" for a, b, c in found[:5]))

    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
