#!/usr/bin/env python3
"""J4 (the lanes' home, decomp-vibe-lanesfix.patch) tests, cut from a REAL crash on Boris's
machine: clicking the TF2 project showed three "request failed (500)" toasts and bounced back
to the project list, and the app's log named the fault exactly — state.py:55 raised
AttributeError: 'Settings' object has no attribute 'public'. The cause was in the shipped
decomp-vibe-limits.patch itself: it inserted module-level `def lanes(...)` BETWEEN two methods
of the Settings class, and a column-0 def ends the class body there — every method after
save() (accounts, account, save_account, remove_account, account_options, endpoints, endpoint,
save_endpoint, remove_endpoint, public; ten of them) became a nested def inside the lanes
function, reachable as a method never again. The shape was invisible three ways: py_compile
was green (nested defs are legal Python), every loopback battery run was green (no suite drove
the GUI's Settings surface — the exact blind spot J3 taught for anyio, here in the app's own
code; V1 tested the installer's writer, H8 the lanes() lookup), and the app still booted and
listed projects: only the routes the project page needs call the lost methods. /api/state was
the 500 both the home page and the project page's opening Promise.all hit, which is why the
click bounced back. The fix moves lanes to its true module scope (before class Settings), one
file: src/decompnet/app/support.py; lanes' behaviour, docstring and every Settings method are
byte-identical to before, only their HOME moved. This suite drives the REAL patched
support.py: the ast canary proves all twelve methods sit IN the class and lanes carries no
nested defs (a class-split can never pass it again), the real public() answers with masked
keys (the exact call state.py:55 makes), the swallowed account and endpoint methods work as
methods again, save/load keeps its contract, lanes keeps its honesty, and the roster is
untouched. HANDLERS 57, PATCH_GROUPS 16.

Run: python3 tests/test_j4_lanesfix.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_j4_lanesfix.py   # explicit source tree"""
import ast
import json
import os
import sys
import tempfile
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

THE_METHODS = ['__init__', 'save', 'accounts', 'account', 'save_account', 'remove_account',
               'account_options', 'endpoints', 'endpoint', 'save_endpoint', 'remove_endpoint', 'public']


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    sys.exit("run ./build-vibe.sh first, or set DECOMP_SRC to the patched source tree's src")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def stub_modules():
    """The suites' stub bank plus the mcp/anyio shape — enough to load the app's light modules."""
    sys.path.insert(0, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)


def write_settings(tmp: Path, data) -> Path:
    p = tmp / "settings.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def main():
    src = find_src()
    print(f"patched source: {src}", flush=True)
    sys.path.insert(0, str(src))
    stub_modules()
    from decompnet.app.support import Settings, lanes  # noqa: E402

    tmp = Path(tempfile.mkdtemp(prefix="vibe-j4-test-"))
    support_path = src / "decompnet" / "app" / "support.py"
    support_ast = ast.parse(support_path.read_text(encoding="utf-8"))

    # -- 1. the canary: every Settings method sits IN the class, and lanes carries none --
    print(".. check 1", flush=True)
    settings_cls = next(n for n in support_ast.body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    methods = [n.name for n in settings_cls.body if isinstance(n, ast.FunctionDef)]
    lanes_fn = next((n for n in support_ast.body if isinstance(n, ast.FunctionDef) and n.name == "lanes"), None)
    nested = [n.name for n in lanes_fn.body if isinstance(n, ast.FunctionDef)] if lanes_fn else ["lanes missing"]
    check("ast canary: class Settings carries all 12 methods IN the class body, lanes carries none",
          methods == THE_METHODS and lanes_fn is not None and not nested,
          f"methods={methods} nested={nested}")

    # -- 2. lanes is module-level and stands before the class (a def between methods ends it) --
    print(".. check 2", flush=True)
    idx_lanes = support_ast.body.index(lanes_fn) if lanes_fn is not None else -1
    check("lanes lives at module scope and comes before class Settings in the file",
          isinstance(lanes_fn, ast.FunctionDef) and idx_lanes >= 0
          and idx_lanes < support_ast.body.index(settings_cls), f"module index {idx_lanes}")

    # -- 3. the crash's exact call: state.py's settings.public() answers with its shape --
    print(".. check 3", flush=True)
    s = Settings(write_settings(tmp, {"last_project": "tf2", "budget_usd": 3.5}))
    pub = s.public()
    check("public() answers (the state page's call) with its shape, empty accounts honestly",
          isinstance(pub, dict) and pub.get("last_project") == "tf2" and pub.get("budget_usd") == 3.5
          and pub.get("agent_accounts") == [] and isinstance(pub.get("endpoints"), list)
          and pub.get("per_session") is not None, f"pub={pub}")

    # -- 4. the masking public() is for: a stored api_key never leaves whole --
    print(".. check 4", flush=True)
    s.save_endpoint({"provider": "custom", "base_url": "https://api.example/v1", "model": "m1",
                     "api_key": "sk-1234567890abcd"})
    pub2 = s.public()
    eps = pub2["endpoints"]
    check("the endpoint's api_key comes back bullet-masked with its last four, never whole",
          bool(eps) and eps[0].get("api_key", "") == "•" * 8 + "abcd" and eps[0].get("has_key") is True
          and "sk-1234567890abcd" not in json.dumps(pub2), f"eps={eps}")

    # -- 5. the swallowed era's methods: accounts and endpoints work as Settings methods again --
    print(".. check 5", flush=True)
    seeded = Settings(write_settings(tmp / "accounts-home", {"agent_accounts": [
        {"id": "a1", "kind": "mistral", "name": "bridge", "config_dir": "/tmp/one"},
        {"id": "a2", "kind": "mistral", "name": "glove", "config_dir": "/tmp/two"}]}))
    ok5 = seeded.account("a1") is not None and seeded.account("nope") is None \
        and len(seeded.accounts()) == 2 \
        and seeded.endpoints() == [] and seeded.endpoint("e1") is None
    seeded.remove_account("a1")
    ok5 = ok5 and len(seeded.accounts()) == 1 and seeded.account("a1") is None
    check("accounts()/account()/remove_account()/endpoints()/endpoint() work as methods again", ok5)

    # -- 6. save/load keeps its contract across the move (whole or not at all) --
    print(".. check 6", flush=True)
    s.save()
    again = Settings(tmp / "settings.json")
    check("save() then a fresh Settings reads it back: endpoint, masked-able key and last_project survive",
          again.endpoint("e1") is not None and again.endpoint("e1").get("api_key") == "sk-1234567890abcd"
          and again.data.get("last_project") == "tf2")

    # -- 7. lanes keeps its honesty: set, unset, missing file, no settings at all --
    print(".. check 7", flush=True)
    tuned = Settings(write_settings(tmp / "tuned", {"gui_lanes": 7}))
    check("lanes() unchanged by the move: set value, defaults for unset and unwritten, None settings",
          lanes(tuned, "gui_lanes", 50) == 7 and lanes(s, "thread_lanes", 40) == 40
          and lanes(Settings(tmp / "never-written.json"), "heavy_lanes", 16) == 16
          and lanes(None, "gui_lanes", 50) == 50)

    # -- 8. roster unchanged: the tools roster and patch groups are what they were --
    print(".. check 8", flush=True)
    from decompnet.app import patchset, tools  # noqa: E402
    check("roster untouched: HANDLERS 57, PATCH_GROUPS 16",
          len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16,
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
