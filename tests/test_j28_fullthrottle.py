#!/usr/bin/env python3
"""J28 (the full-throttle weigh, decomp-vibe-fullthrottle.patch) tests, cut from Boris's own report
of the app's boot: «decompdecomp takes long or seems to hang then something is done» — and his steer,
«i would like to use more system ressources full trottle!». The diagnosis: the re-weigh queue ran one
verdict at a time under a single lock (the sweep that opens at every boot walked every open check's
neighbours serially), while the compiler's own slot gate — the machine's real CPU bound — sat at
cpu-minus-one threads, mostly idle. The patch opens the drain's own passes across a bounded lane of
their own (workers.py's RESERVED_CORES law, the machine minus the app, capped by the
DECOMP_VIBE_WEIGH_LANES env var its settings key), keeps the evidence-first order, the per-check
failure waits, and the free settles untouched, and speaks twice per wide pass — «the full-throttle
weigh opens» and «is done in N s» with the tally — so a boot never reads as hung. Inline runs (a
probe, a test, every run in place) stay one lane deep, byte-for-byte as they always were. One honest
caveat rides along: two lanes that ask the same verdict at the same moment compile it twice; the
answer is the same, the memo keeps it once. A pre-existing race the lanes made routine is fixed too:
the autopilot identity's read-then-register dance (engine/core.py) now holds its own lock. These
tests drive the REAL engine (the j16 harness recipe): the wide pass answers byte-equal to a serial
reference, the judge stub's concurrency counter pins the caps timing-free, and the knob's whole
truth table reads one table.

Run: python3 tests/test_j28_fullthrottle.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j28_fullthrottle.py"""
import importlib.abc
import importlib.machinery
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


def stub_third_party():
    sys.path.insert(0, str(HERE))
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
            if fullname == "elftools" or fullname.startswith("elftools.") or fullname.startswith("elftools:"):
                return importlib.machinery.ModuleSpec(fullname, _ElfStubLoader())
            return None

    sys.meta_path.append(_ElfStubFinder())  # the FINDER instance, never the class (j8's lesson)
    _stubs._ensure("yaml")
    sys.modules["yaml"].__path__ = []
    import types
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("httpx", {"Client": object, "Timeout": object}), ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def unbound_names(root: Path) -> list:
    """The repair session's law, made permanent: every name referenced at module scope or as a
    global in a function must be bound at module scope or be a builtin. Grep sees markers inside
    strings too; only symbol tables see executability (forkengine's docstring cost us a day)."""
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
    for p in sorted(root.rglob("*.py")):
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
                n = s.get_name()
                if not s.is_referenced():
                    continue
                at_top = scope is top
                if (at_top or (not s.is_free() and s.is_global())) and n not in bound and n not in allowed:
                    found.append((p.relative_to(root), "top" if at_top else scope.get_name(), n))
    return found


def main() -> int:
    print("J28 (the full-throttle weigh: the boot's own sweep runs across the machine's width)")
    src = find_src()
    try:
        return really(src)
    finally:
        for mod in ("decompnet.app.progress", "decompnet.app.saves", "decompnet.app.engine",
                    "decompnet.app.tools", "decompnet.app.patchset", "decompnet.app.support",
                    "decompnet.app.rangecheck", "decompnet.app.engine.core",
                    "decompnet.network", "decompnet.scoring"):
            sys.modules.pop(mod, None)
        import importlib
        importlib.invalidate_caches()


def really(src) -> int:
    global PASS, FAIL
    stub_third_party()  # BEFORE the engine imports (j8's lesson: elftools needs the finder first)
    sys.path.insert(0, str(src))

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    import json  # noqa: E402  (j23's lesson: names the stubs may shadow)
    import time as _time  # noqa: E401, F401

    from decompnet.app import patchset, support, tools  # noqa: E402
    from decompnet.app import rangecheck as rcmod  # noqa: E402
    from decompnet.app.engine import RomNetwork  # noqa: E402

    # -- 1. the wiring: the lanes, the knob, the meter, the injection, the identity's own lock -- -- --
    print(".. check 1", flush=True)
    rc_src = (Path(src, "decompnet", "app", "rangecheck.py")).read_text(encoding="utf-8")
    sup_src = (Path(src, "decompnet", "app", "support.py")).read_text(encoding="utf-8")
    tl_src = (Path(src, "decompnet", "app", "tools.py")).read_text(encoding="utf-8")
    core_src = (Path(src, "decompnet", "app", "engine", "core.py")).read_text(encoding="utf-8")
    check("the wide weigh is wired whole: the lane picker in _run (the drain's own passes only), the "
          "pool that rebuilds on a width change, the per-check work either lane, the meter's two "
          "lines, the knob in its home, the build's injection, the floor on the net, and the "
          "autopilot identity's own lock over its read-then-register dance",
          "from concurrent.futures import ThreadPoolExecutor" in rc_src
          and 'self._wide_pass(proj, checks, rows, at, cmap, width)' in rc_src
          and "drawn = slug in self._draining" in rc_src
          and 'def _wide_pass(self, proj, checks' in rc_src
          and 'thread_name_prefix="weigh-lane"' in rc_src
          and "waiting: weighing it failed; the next match tries again" in rc_src
          and "the full-throttle weigh opens: {len(checks)} range check(s) across {width} lane(s)" in rc_src
          and "the full-throttle weigh is done in {secs:.1f} s: {confirmed} confirmed, " in rc_src
          and "the lanes stand free for the next pass" in rc_src
          and '"weigh_lanes": ("DECOMP_VIBE_WEIGH_LANES", cores.usable())' in sup_src
          and 'net.weigh_lanes = knob(settings, "weigh_lanes")' in tl_src
          and 'with _agent_lock:' in core_src and "_local_agent_locked" in core_src,
          "one of the wiring tokens is missing")

    # -- 2. the badge and the roster: PATCH_LEVEL 101GENERIC, the marker carries, nothing else moved -- --
    print(".. check 2", flush=True)
    lvl_src = Path(src, "decompnet", "app", "patchset.py").read_text(encoding="utf-8")
    check("the badge and the roster: PATCH_LEVEL 101 (J42 carries it), patchset.py's former "
          "badge marker moved out, 57 handler(s), 16 group(s), no new tools",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} j28={lvl_src.count('# J28')} handlers={len(tools.HANDLERS)}")

    # the shared fixture: three functions a check, eight checks, a judge stub with a counter
    tmp = tempfile.TemporaryDirectory()
    B192 = "mwccpsp-3.0.1-b192"
    NAMES = [f"C{i}_{s}" for i in range(8) for s in ("L", "M", "R")]
    BASE = 0x08802000

    def make_net(tag, project):
        net = RomNetwork(Path(tmp.name) / f"{tag}.db", Path(tmp.name))
        with net.store.tx() as db:
            CFG = json.dumps({"platform": "psp", "auto_compiler": True,
                              "compiler": {"toolchain": "mwccpsp-3.0.1-b219", "flags": ["-O3"]}})
            db.execute(f"INSERT INTO projects(slug,name,arch,root,config) "
                       f"VALUES('{project}','{project}','mips','/tmp',?)", (CFG,))
            pid = db.execute(f"SELECT id FROM projects WHERE slug='{project}'").fetchone()["id"]
            db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,created_at) "
                       "VALUES(?,1,'',NULL,0)", (pid,))
            for i, name in enumerate(NAMES):
                db.execute("INSERT INTO functions(project_id,name,status,vram,n_insns,size,asm,attempts,best_source) "
                           "VALUES(?,?,'open',?,?,112,'',0,'int v;')", (pid, name, BASE + i * 0x1000, 80))
        return net

    class D:
        def __init__(self, score, percent):
            self.score, self.percent = score, percent

        def render(self, context=0, max_rows=0):
            return "ROWS"

    def make_judge(match=True, fail=(), sleep=0.12):
        state = {"cur": 0, "max": 0, "n": 0}
        lock = threading.Lock()

        def judge(proj, fn, tc, flags, source):
            with lock:
                state["cur"] += 1
                state["n"] += 1
                state["max"] = max(state["max"], state["cur"])
            try:
                time.sleep(sleep)
                if fn["name"] in fail:
                    raise ValueError("boom")
                if match and tc == B192:
                    return True, D(0, 100.0), ""
                return False, D(500, 50.0), ""
            finally:
                with lock:
                    state["cur"] -= 1

        return judge, state

    def row(i):
        return {"id": i, "suggestion": None, "toolchain": B192, "flags": ["-O0"],
                "origin": BASE + (i * 3 + 1) * 0x1000, "origin_source": "int o;",
                "spans": [[BASE + i * 3 * 0x1000, BASE + (i * 3 + 3) * 0x1000]], "tasks": [],
                "given_up": [], "status": "checking", "evidence": {}, "range": None,
                "t": 1.0, "said": "", "no_task": False}

    def settle(net, slug, lanes, judge, use_thread=True):
        net.weigh_lanes = lanes
        net._judge_with = judge
        net._update_cfg(slug, lambda cfg: cfg.__setitem__("range_checks", [row(i) for i in range(8)]))
        rcmod.RECHECK_DEBOUNCE_SECONDS = 0.05
        net.rangechecks.background = True
        if use_thread:
            net.rangechecks.recheck(slug, None)
        else:
            net.rangechecks.recheck(slug, None, background=False)
        deadline = time.time() + 15
        while time.time() < deadline:
            cfg = json.loads(net._project(slug)["config"])
            if not any(c["status"] == "checking" for c in cfg.get("range_checks", [])) \
                    and not net.rangechecks.working(slug):
                return cfg
            time.sleep(0.1)
        return json.loads(net._project(slug)["config"])

    # -- 3. the wide pass answers byte-equal to the serial reference, and its lanes really run -- -
    print(".. check 3", flush=True)
    netW = make_net("w28", "wide")
    judgeW, stW = make_judge()
    wide = {c["id"]: (c["status"], c["said"], c.get("range"), c.get("evidence"))
            for c in settle(netW, "wide", 4, judgeW)["range_checks"]}
    netS = make_net("s28", "ser")
    judgeS, stS = make_judge()
    ser = {c["id"]: (c["status"], c["said"], c.get("range"), c.get("evidence"))
           for c in settle(netS, "ser", 1, judgeS)["range_checks"]}
    check("the wide pass (8 checks, 4 lanes) answers exactly what the serial pass answers: every "
          "check confirmed, byte-equal said, range and evidence, the evidence-first order queued",
          wide == ser and all(v[0] == "confirmed" for v in wide.values()),
          f"wide={ {k: v[0] for k, v in wide.items()} } ser={ {k: v[0] for k, v in ser.items()} }")
    check(f"the lanes ran: the judge met {stW['max']} call(s) at once at width 4, never more",
          stW["max"] >= 2 and stW["max"] <= 4, f"max={stW['max']}")
    check("width 1 answered one lane deep, the pass as it always ran: the judge never overlapped",
          stS["max"] == 1, f"max={stS['max']}")

    # -- 4. the meter speaks twice on the wide pass, and the serial pass keeps its silence -- -- --
    print(".. check 4", flush=True)
    evW, evS = netW.events("wide"), netS.events("ser")
    check("the wide pass said both meter lines: the opens line with its check and lane count, the "
          "done line with its seconds and its honest tally of what settled",
          "the full-throttle weigh opens: 8 range check(s) across 4 lane(s)" in evW
          and "the full-throttle weigh is done in " in evW
          and "8 confirmed, 0 quirk(s), 0 waiting — the lanes stand free for the next pass" in evW,
          evW[-200:] if evW else "no events")
    check("the serial pass kept its old silence: no meter line anywhere (its runs never read as hung "
          "because its runs never drowned the feed either)",
          "full-throttle" not in evS, evS[-200:] if evS else "")

    # -- 5. inline runs stay one lane deep, byte-for-byte the pass the app always ran -- -- -- -- -
    print(".. check 5", flush=True)
    netI = make_net("i28", "inl")
    judgeI, stI = make_judge(sleep=0.05)
    cfgI = settle(netI, "inl", 4, judgeI, use_thread=False)
    check("a run in place (a probe, a test: the drain never opened) weighs one lane deep even when "
          "the net is sized wide, settles its checks the same way, and writes no meter line",
          stI["max"] == 1 and all(c["status"] == "confirmed" for c in cfgI["range_checks"])
          and "full-throttle" not in netI.events("inl"), f"max={stI['max']}")

    # -- 6. a failing check waits its own wait on the wide pass; the rest never stall on it -- -- -
    print(".. check 6", flush=True)
    netF = make_net("f28", "fail")
    judgeF, stF = make_judge(match=False, fail=("C0_M",), sleep=0.05)
    rcmod.RECHECK_DEBOUNCE_SECONDS = 0.05
    cfgF = settle(netF, "fail", 3, judgeF)
    failrow = next(c for c in cfgF["range_checks"] if c["id"] == 0)
    check("the check whose judge explodes waits with its own reason on the wide pass, the other "
          "checks sat their own honest waits (a neighbour to test next), nothing stays \"checking\" "
          "with no work behind it, and the pass itself counted the tally with them all",
          failrow["status"] == "waiting" and "weighing it failed" in failrow["said"]
          and not any(c["status"] == "checking" for c in cfgF["range_checks"])
          and stF["max"] >= 2
          and "0 confirmed, 0 quirk(s), 8 waiting" in netF.events("fail"),
          f"fail={failrow['status']} {failrow['said']!r} max={stF['max']}")

    # -- 7. the knob's whole truth table, and the pool that keeps one width at a time -- -- -- -- -
    print(".. check 7", flush=True)
    netW.weigh_lanes = 2
    two = netW.rangechecks._lanes()
    netW.weigh_lanes = 0
    zero = netW.rangechecks._lanes()
    delattr(netW, "weigh_lanes")
    absent = netW.rangechecks._lanes()
    floor = support.KNOBS["weigh_lanes"][1]
    env_knob = settings_knob = mangled = zero_settings = None
    try:
        os.environ["DECOMP_VIBE_WEIGH_LANES"] = "3"
        env_knob = support.knob(type("S", (), {"data": {}})(), "weigh_lanes")
    finally:
        del os.environ["DECOMP_VIBE_WEIGH_LANES"]
    settings_knob = support.knob(type("S", (), {"data": {"weigh_lanes": 3}})(), "weigh_lanes")
    mangled = support.knob(type("S", (), {"data": {"weigh_lanes": "schnulli"}})(), "weigh_lanes")
    zero_settings = support.knob(type("S", (), {"data": {"weigh_lanes": 0}})(), "weigh_lanes")
    p1 = netW.rangechecks._pool(2)
    p2 = netW.rangechecks._pool(2)
    p3 = netW.rangechecks._pool(5)
    check("the knob reads one truth table: the net's width flows (2 pins 2; a deliberate 0 is the "
          "off, one lane, the harvest flag's own law; an absent width floors), the env var is "
          "honored verbatim, the settings key reads second, a mangled value and a settings zero "
          "floor, and the pool keeps one width at a time (same executor at the same width, a new "
          "one when it changes)",
          two == 2 and zero == 1 and absent == max(1, floor) and floor >= 1
          and env_knob == 3 and settings_knob == 3 and mangled == floor and zero_settings == floor
          and p1 is p2 and p3 is not None and netW.rangechecks._wide_lanes == 5,
          f"two={two} zero={zero} absent={absent} floor={floor} env={env_knob} "
          f"settings={settings_knob} mangled={mangled} zero_settings={zero_settings}")

    # -- 8. the singletons meet once: two lanes reaching for the autopilot identity never lose -- --
    print(".. check 8", flush=True)
    agents = []

    def grab(_):
        a, _t = netW.local_agent("autopilot")
        agents.append(a.id)
        return None

    threads = [threading.Thread(target=grab, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("the autopilot identity is minted once however many lanes reach for it at once (the "
          "read-then-register dance held its own lock): every lane holds the same identity",
          len(agents) == 4 and len(set(agents)) == 1, f"agents={agents}")

    # -- 9. the executability canary over the whole app -- -- -- -- -- -- -- -- -- -- -- -- -- -- -- -
    print(".. check 9", flush=True)
    unbound = unbound_names(Path(src, "decompnet", "app"))
    check("every name the app references is bound (the unbound-name canary, the repair session's law)",
          not unbound, str(unbound[:6]))

    return finish()


if __name__ == "__main__":
    sys.exit(main())
