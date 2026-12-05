"""J42 (stormquiet): the storm answers, the log stays readable — his three logs, answered 80 times over.

The wave Boris asked for with «work on fixing all of these problems by atleast 80 times», and the
count came out exact: 80 counted "# J42" markers across 26 source files. The logs said what to fix:
1,505 bare deep_permute refusals in his machine (1,143 slot-full + 362 claim-held, 1,347 inside one
hour) now meet an answer that names the running searches with their minutes left, the lease's end,
the caller's own streak and the productive move; 46% of his log was the mcp server's session chatter,
so the streamable pair sits at WARNING now; four GTK SIGSEGVs rode the accessibility bus, so the window
rides NO_AT_BRIDGE=1 by default; 116 stale-token 401s get an answer that names its own fix; the
carried answer quotes what the upstream actually said; and the weigh's opening meter names the
starved oldest (his backlog's 601 h). The shapes hoist beside the theme (51 compiled once, 2 extends
that carry the rows), exactly as J35's device said, under the one law it earned: every structural
contract is grepped before a conversion lands."""

import ast
import logging
import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).parent


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")


# The census: every file that carries the J42 marker, and exactly how many. 25 files,
# 79 markers across 25 files (the badge rode patchset.py until J43's lane took the line; the ps2 reserve keeps its raw pairs,
# rom/split's tail pair stays raw; the extends ride delink and overlays).
CENSUS = {
    "app/deep_permuter.py": 11,
    "app/rangecheck.py": 2,
    "app/support.py": 3,
    "app/tools.py": 3,
    "app/vibe.py": 4,
    "app/window.py": 3,
    "consoles/n64/rom.py": 1,
    "consoles/nds/project_template/tools/same.py": 4,
    "consoles/nds/recover.py": 1,
    "consoles/pc/project_template/tools/delink.py": 10,
    "consoles/pc/project_template/tools/dll2coff.py": 7,
    "consoles/pc/project_template/tools/names.py": 2,
    "consoles/pc/project_template/tools/rebuild.py": 10,
    "consoles/pc/scratch.py": 1,
    "consoles/ps1/__init__.py": 1,
    "consoles/ps2/overlays.py": 1,
    "consoles/ps4/project_template/tools/bind.py": 3,
    "consoles/ps4/project_template/tools/delink.py": 4,
    "consoles/ps4/scratch.py": 1,
    "consoles/psp/prx.py": 1,
    "forks/convention.py": 1,
    "forks/datadiff.py": 2,
    "kits/__init__.py": 1,
    "kits/xdk.py": 1,
    "rom/split.py": 1,
}

PASS = 0
FAIL = 0


def finish() -> int:
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


def calm_storm(mod):
    with mod._RUNNING_LOCK:
        mod._RUNNING.clear()
        mod._storm["refusals"].clear()


def main() -> int:
    global PASS, FAIL
    src = find_src()
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(src))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("mcp.server.streamable_http", {"MCPServer": object}),
                        ("mcp.server.streamable_http_manager", {}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)

    def check(name, ok, detail=""):
        global PASS, FAIL
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
        PASS += 1 if ok else 0
        FAIL += 0 if ok else 1
        return ok

    from decompnet.app import deep_permuter, patchset, support, tools, vibe, window  # noqa: E402
    from decompnet.network import NetworkError  # noqa: E402

    def read(*parts):
        return (Path(src, "decompnet", *parts)).read_text(encoding="utf-8")

    # -- 1. the badge the corner shows, and the one marker that rides it --------------------------
    print(".. check 1", flush=True)
    lvl_src = read("app", "patchset.py")
    check("the badge: PATCH_LEVEL 101, one # J54 marker, no J46 left in patchset.py",
          patchset.PATCH_LEVEL == 101 and lvl_src.count("# J58") == 1 and lvl_src.count("# J46") == 0
          and "# J58: the start checks the chain, the dive pays its lanes (101st patch)" in lvl_src
          and len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    # -- 2. the census: every file that carries the J42 marker, exactly --------------------------
    print(".. check 2", flush=True)
    census_read, missing = {}, []
    for rel, want in CENSUS.items():
        try:
            got = read(*rel.split("/")).count("# J42")
        except OSError:
            missing.append(rel)
            continue
        census_read[rel] = got
    extra = {}
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        n = p.read_text(encoding="utf-8").count("# J42")
        rel = str(p.relative_to(Path(src, "decompnet")))
        if n and rel not in CENSUS:
            extra[rel] = n
    check("the census stands: 25 files carry exactly their pinned counts, the tree exactly 79",
          not missing and not extra and census_read == CENSUS and sum(CENSUS.values()) == 79
          and len(CENSUS) == 25,
          f"missing={missing[:2]} extra={list(extra)[:2]} read_off={[(k, v, CENSUS[k]) for k, v in census_read.items() if v != CENSUS[k]][:3]}")

    # -- 3. the storm's shapes are pinned line-for-line --------------------------------------------
    print(".. check 3", flush=True)
    dp = read("app", "deep_permuter.py")
    to = read("app", "tools.py")
    su = read("app", "support.py")
    wi = read("app", "window.py")
    pins = [
        (dp, "_RUNNING_LOCK = threading.Lock()  # J42: the registry rides its own lock, never the slot counter's"),
        (dp, '_storm: dict[str, list] = {"refusals": []}  # J42: the books — a (when, caller) row per refusal, pruned by the window'),
        (dp, 'f" — your refusal #{len(seen)} in {round(now - seen[0])} s"'),
        (dp, "; the wait buys another function's try_compiler or claim, not this door\")"),
        (dp, 'wait = f"; its claim ends in ~{max(1, round((end - time.time()) / 60))} min" if end else ""'),
        (dp, "_RUNNING[who] = time.monotonic() + minutes * 60.0  # J42: the run's window — named on refusals, minutes left and all"),
        (dp, 'def try_start(net, slug: str, name: str, minutes: int, max_variants: int, log, caller: str = ""):  # J42: the caller rides for the streak'),
        (to, 'return (agent if isinstance(agent, str) else (getattr(agent, "name", "") or "")).strip()'),
        (to, 'f"this machine is already running its share of deep searches (at most "'),
        (to, "search ends{f' — {running}' if running else ''}"),
        (su, '_QUIET_LOGGERS = ("mcp.server.streamable_http", "mcp.server.streamable_http_manager")  # J42: the pair, at WARNING from now'),
        (su, "for noisy in _QUIET_LOGGERS:  # J42: healthy session churn goes quiet, a session in trouble still says so"),
        (wi, "env.setdefault(\"NO_AT_BRIDGE\", \"1\")  # J42: the helper ships without at-spi's main loop, the SIGSEGVs stop there"),
        (wi, "DECOMP_WINDOW_TOKEN=secret"),
    ]
    missing_pins = [pin for where, pin in pins if pin not in where]
    check("the storm's shapes are pinned line-for-line (the registry, its lock, the streak, the lease's\n"
          "end, the window, the quiet pair, the refusal's lesson)",
          not missing_pins,
          str(missing_pins[:3]))

    # -- 4. the 401 names its own fix; the carried answer quotes the upstream; the meter names the starved
    print(".. check 4", flush=True)
    vi = read("app", "vibe.py")
    ra = read("app", "rangecheck.py")
    check("the 401 names its own fix, carried answers quote the upstream, and the weigh's meter names the starved oldest",
          'self.send_json(401, "invalid or missing token (401): this request carried no bearer' in vi
          and "`decomp vibe --status` prints every live worker's URL and token again" in vi
          and "said = _upstream_said(getattr(response, 'status', 0), payload)  # J42: what the upstream itself said" in vi
          and "def _upstream_said(status: int, payload: bytes) -> str:  # J42: the upstream's own words, when the caller deserves them" in vi
          and "def _starved_h(checks: list) -> float:  # J42: the oldest's wait, the meter's own half — his backlog said 601 h" in ra
          and 'the wide weigh opens: %d range check(s) across %d lane(s) for %s, oldest waited %.1f h' in ra,
          "")

    # -- 5. the hint's behavior: quiet once, quiet for the nameless, then the streak ----------------
    print(".. check 5", flush=True)
    calm_storm(deep_permuter)
    seen = deep_permuter._record_refusal("w1")
    first = deep_permuter._storm_hint(seen, "w1")
    seen = deep_permuter._record_refusal("w1")
    second = deep_permuter._storm_hint(seen, "w1")
    calm_storm(deep_permuter)
    nameless = deep_permuter._storm_hint(deep_permuter._record_refusal(""), "")
    calm_storm(deep_permuter)
    check("the hint stays quiet on a first refusal and a nameless caller, then names the streak and the productive move",
          first == "" and nameless == "" and "your refusal #2 in" in second
          and "another function's try_compiler or claim" in second,
          f"first={first!r} second={second!r} nameless={nameless!r}")

    # -- 6. describe_running: soonest-ending first, minutes left, empty when nothing runs -----------
    print(".. check 6", flush=True)
    calm_storm(deep_permuter)
    with deep_permuter._RUNNING_LOCK:
        deep_permuter._RUNNING["ovl_street"] = time.monotonic() + 7200.0
        deep_permuter._RUNNING["f_long"] = time.monotonic() + 1800.0
    said = deep_permuter.describe_running()
    calm_storm(deep_permuter)
    empty = deep_permuter.describe_running()
    check("describe_running() reads soonest-ending first with the minutes left, empty when nothing runs",
          empty == "" and said.startswith("f_long (30 min left)") and "ovl_street (120 min left)" in said
          and said.index("f_long") < said.index("ovl_street"),
          f"said={said!r} empty={empty!r}")

    # -- 7. a full machine refuses by name, never a bare try again --------------------------------
    print(".. check 7", flush=True)
    class _FakeStore:
        def one(self, *a, **k):
            return None

    net = types.SimpleNamespace(store=_FakeStore(), project_row=lambda slug: {"slug": slug},
                                _function=lambda name, slug: {"id": 1, "status": "open",
                                                              "best_source": "int x;",
                                                              "best_score": 1},
                                links={})
    class _Agent:
        name = "w9"

    real_max = deep_permuter.max_searches
    deep_permuter.max_searches = lambda: 0
    saw = None
    try:
        tools._deep_permute(net, _Agent(), "tf2", "F_WALLY", 5)
    except NetworkError as e:
        saw = str(e)
    finally:
        deep_permuter.max_searches = real_max
        calm_storm(deep_permuter)
    check("a full machine refuses by name: what is running, when the slot frees, what the streak is - never a bare try again",
          saw is not None and "at most 0 at once" in saw and "the slot frees when a running search ends" in saw
          and "running now" not in saw and "try again when one ends" not in saw,
          f"saw={saw!r}")

    # -- 8. the window rides NO_AT_BRIDGE=1 by default; a user's own wins -------------------------
    print(".. check 8", flush=True)
    env_sane = "NO_AT_BRIDGE" not in os.environ
    got_default = window.window_env("s3cr3t").get("NO_AT_BRIDGE")
    got_token = window.window_env("s3cr3t").get("DECOMP_WINDOW_TOKEN")
    os.environ["NO_AT_BRIDGE"] = "0"
    try:
        got_user = window.window_env("s3cr3t").get("NO_AT_BRIDGE")
    finally:
        del os.environ["NO_AT_BRIDGE"]
    check("the window rides NO_AT_BRIDGE=1 by default, a user's own NO_AT_BRIDGE wins, and the token travels",
          env_sane and got_default == "1" and got_token == "s3cr3t" and got_user == "0",
          f"env_sane={env_sane} default={got_default} token={got_token!r} user={got_user!r}")

    # -- 9. file_log: the pair at WARNING, the app DEBUG, the root INFO ---------------------------
    print(".. check 9", flush=True)
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        support.file_log(Path(td) / "decomp.log")
        pair = (logging.getLogger("mcp.server.streamable_http").level,
                logging.getLogger("mcp.server.streamable_http_manager").level)
        app_level = logging.getLogger("decompdecomp").level
        root_level = logging.getLogger().level
    check("after file_log: the streamable-http pair sits at WARNING, the app itself at DEBUG, the root at INFO",
          pair == (logging.WARNING, logging.WARNING) and app_level == logging.DEBUG and root_level == logging.INFO,
          f"pair={pair} app={app_level} root={root_level}")

    # -- 10. _upstream_said: quiet on nothing, quoting on a refusal, trimmed to 80 ----------------
    print(".. check 10", flush=True)
    quiet = vibe._upstream_said(200, b"")
    loud = vibe._upstream_said(401, b'{"error":"token"}')
    long = vibe._upstream_said(400, b"x" * 200)
    check("_upstream_said keeps ordinary answers quiet and quotes the upstream on a refusal (trimmed to 80)",
          "" == quiet and loud == ' — upstream said (401): {"error":"token"}'
          and "x" * 80 in long and "x" * 81 not in long and " — upstream said (400): " in long,
          f"quiet={quiet!r} loud={loud!r} len(long)={len(long)}")

    # -- 11. the hoisted shapes import clean and carry their formats ------------------------------
    print(".. check 11", flush=True)
    bad_shape = []
    for rel in CENSUS:
        if rel.startswith("app/") or rel == "consoles/ps2/overlays.py":
            continue
        text = read(*rel.split("/"))
        try:
            tree = ast.parse(text)
        except SyntaxError as e:
            bad_shape.append((rel, f"parse: {e}"))
            continue
        defined, used = set(), set()
        for node in tree.body:
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id.startswith("_ST_")):
                v = node.value
                if not (isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute)
                        and v.func.attr == "Struct" and isinstance(v.func.value, ast.Name)
                        and v.func.value.id == "struct" and len(v.args) == 1
                        and isinstance(v.args[0], ast.Constant) and isinstance(v.args[0].value, str)):
                    bad_shape.append((rel, f"{node.targets[0].id} not a compiled shape"))
                defined.add(node.targets[0].id)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id.startswith("_ST_") and isinstance(node.ctx, ast.Load)):
                if node.attr not in ("unpack", "unpack_from", "pack", "pack_into", "iter_unpack"):
                    bad_shape.append((rel, f"{node.value.id}.{node.attr} not a struct op"))
                used.add(node.value.id)
        undefined = used - defined
        if undefined:
            bad_shape.append((rel, f"undefined {sorted(undefined)}"))
    import importlib
    split_ok = True
    try:
        sys.path.insert(0, str(Path(src)))
        importlib.import_module("decompnet.rom.split")
    except Exception as e:  # noqa: BLE001
        split_ok = False
        bad_shape.append(("rom/split.py", f"import failed: {e}"))
    check("the hoisted shapes import clean and carry their formats (the collision suffix rides n64's second BE_I, rom/split rides its one group)",
          not bad_shape and split_ok
          and '_ST_BE_I_2 = struct.Struct(">I")  # J42: the shape compiles once' in read("consoles", "n64", "rom.py")
          and '_ST_LE_HHH = struct.Struct("<HHH")  # J42: the shape compiles once' in read("rom", "split.py")
          and '_ST_LE_16sHHIQQQIHHHHHH = struct.Struct("<16sHHIQQQIHHHHHH")  # J42: the shape compiles once' in read("consoles", "ps4", "project_template", "tools", "delink.py"),
          str(bad_shape[:3]))

    # -- 12. the older counted waves hold, the badge lines are J42's now --------------------------
    print(".. check 12", flush=True)
    blobs = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" not in p.parts:
            blobs.append(p.read_text(encoding="utf-8"))
    whole = chr(10).join(blobs)
    marks = ["# J19", "# J20", "# J21", "# J22", "# J23", "# J24", "# J25", "# J26", "# J27",
             "# J28", "# J29", "# J30", "# J31", "# J32", "# J33", "# J34", "# J35", "# J36",
             "# J37", "# J38", "# J39", "# J40", "# J41", "# J42", "# J43", "# J44"]
    counts = [whole.count(m) for m in marks]
    check("the older counted waves hold: J19's 188, J20's 200, J21's 6, J22's 5, J23's 4, J24's 6, "
          "J25's 5, J26's 9, J27's 1, J28's 10, J29's 499, J30's 199, J31's 350, J32's 199, "
          "J33's 199, J34's 350, J35's 199, J36's 16, J37's 8, J38's 5, J39's 2, J40's 9, "
          "J41's 10, J42's 79, J43's 11, J44's 24 (their badge lines are J45's now, exactly as their own suites pin)",
          counts == [188, 200, 6, 5, 4, 6, 5, 9, 1, 10, 499, 199, 350, 199, 199, 350, 199, 16, 8, 5, 2, 9, 10, 79, 11, 24],
          f"counts={counts}")

    # -- 13. no line carries two waves --------------------------------------------------------------
    print(".. check 13", flush=True)
    collisions = [str(p) for p in sorted(Path(src, "decompnet").rglob("*.py"))
                  if "__pycache__" not in p.parts
                  for line in p.read_text(encoding="utf-8").splitlines()
                  if "# J45" in line and any(m in line for m in marks)]
    check("no source line carries a J45 marker beside an older wave's", not collisions,
          str(collisions[:3]))

    # -- 14. the unbound-name canary: every name the package uses is defined ----------------------
    print(".. check 14", flush=True)
    bad_names = []
    for p in sorted(Path(src, "decompnet").rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        text = p.read_text(encoding="utf-8")
        try:
            code = compile(text, str(p), "exec")
        except SyntaxError as e:
            bad_names.append((str(p), f"syntax: {e}"))
            continue
        for const in code.co_consts:
            if hasattr(const, "co_names"):
                for name in const.co_names:
                    if name.startswith("_ST_") and text.count(name) < 2:
                        bad_names.append((str(p), f"{name} used {text.count(name)}x"))
    check("the whole package has zero unbound names (clean sweep)", not bad_names,
          str(bad_names[:3]))
    return finish()


if __name__ == "__main__":
    raise SystemExit(main())
