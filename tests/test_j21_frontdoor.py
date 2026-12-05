#!/usr/bin/env python3
"""Loopback test for the front door (decomp-vibe-frontdoor.patch): a boot that answers.

Boris's report: «my decomp seems to not answer». The diagnosis lives in the boot's order of
work, and the patch moves every wait off the front door's path:

  * the bridge's tunnel wait (up to 45s on an unfriendly network) used to stand BEFORE the
    first served byte — a boot with remembered workers answered nobody, window included,
    until cloudflared finished or gave up; the bridge now opens on its own thread and the
    door answers first (`vibe-autostart`)
  * re-running `decomp` mid-boot used to see a dead port (server.json is written before the
    server serves) and start a SECOND app beside the first — two doors on two ports, neither
    the one asked; `decomp` now waits a fresh boot out (BOOT_WAIT_SECONDS, the state file's
    own age) and prints «already running» the moment the first one answers
  * the open-window watcher gave up after 20s, so a slow boot opened nothing; it now waits
    as long as the process lives and opens the window the moment the door answers
  * the boot says how long its engine took («boot ready in N.Ns»), and the tunnel's wait
    names its own length instead of sitting in silence

Six counted sites, one `# J21` marker each. Plus the honest loopback promise, the same as
every suite before it: no network, no cloudflared, no edge — the wait-out and the window
watcher run here as extracted, exec'd functions against fakes that answer on a schedule.

Run:  python3 tests/test_j21_frontdoor.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_j21_frontdoor.py   # explicit source tree
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

# the ledger: 6 python markers, one exact count per file, as the front door landed
LEDGER = {"app/cli.py": 5, "app/collab.py": 1}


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


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


def marks(path) -> int:
    return path.read_text(encoding="utf-8").count("# J21")


def grab(source: str, head: str) -> str | None:
    """One function's text from the source: its `def` line through the end of its block."""
    lines = source.split("\n")
    i = next((k for k, l in enumerate(lines) if l.startswith(head)), None)
    if i is None:
        return None
    j = i + 1
    while j < len(lines) and (not lines[j].strip() or lines[j].startswith("        " * 0 + "    ")):
        j += 1
    return "\n".join(lines[i:j])


def main():
    for name in ("DECOMP_VIBE_EAGER", "DECOMP_VIBE_STUCK", "DECOMP_VIBE_KEEPALIVE",
                 "DECOMP_VIBE_CF_TOKEN", "DECOMP_VIBE_CF_PROTOCOL", "DECOMP_VIBE_FORENSICS"):
        os.environ.pop(name, None)  # the knobs' own tests set what they need; nothing leaks in
    src = find_src()
    sys.path.insert(0, str(src))
    sys.path.insert(1, str(HERE))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    # collab imports starlette (never installed in loopback); its honest stub stands in
    collab = types.ModuleType("decompnet.app.collab")

    class _StubQuickTunnel:
        def __init__(self, port):
            self.port, self.url, self.proc = port, None, None

        def start(self, log=None):
            return self

        def stop(self):
            pass

    collab.Tunnel, collab.NO_WINDOW = _StubQuickTunnel, 0
    sys.modules["decompnet.app.collab"] = collab
    from decompnet.app import patchset, tools  # noqa: E402
    print(f"patched source: {src}", flush=True)
    root = src / "decompnet"
    cl = (root / "app" / "cli.py").read_text(encoding="utf-8")
    cb = (root / "app" / "collab.py").read_text(encoding="utf-8")

    # -- 1. the ledger: every python file's marker count, exactly pinned -----------------
    wrong = [f"{rel}: {marks(root / rel)} != {want}" for rel, want in LEDGER.items()
             if marks(root / rel) != want]
    total_py = sum(marks(root / rel) for rel in LEDGER)
    check(f"the ledger: {len(LEDGER)} files carry J21 markers, each at its exact count "
          "(cli 5: the boot's clock, the wait-out, the patient watcher, the chosen constant, "
          "the bridge's own thread; collab 1: the tunnel's named wait), summing to 6",
          not wrong and total_py == 6,
          f"wrong={wrong} total={total_py}")

    # -- 2. the number the diagnosis needed, recounted from disk ---------------------------
    disk_py = sum(len(re.findall(r"# J21", p.read_text(encoding="utf-8")))
                  for p in root.rglob("*.py") if p.is_file())
    check(f"a themed patch says its size honestly: the disk recount (a fresh walk, not the "
          f"ledger) says {disk_py} python sites = 6, one marker per improvement",
          disk_py == 6,
          f"py={disk_py}")

    # -- 3. the second app no longer starts beside the first --------------------------------
    check("the wait-out is wired where the wedge was: BOOT_WAIT_SECONDS = 30 rides the "
          "constants (the window's old 20s ready-cap retired with it), `_state` polls a fresh "
          "boot's port before giving up, and the comment says why — re-running `decomp` used "
          "to start a SECOND app beside a booting one",
          "BOOT_WAIT_SECONDS = 30" in cl and "waiting the newer one out" in cl
          and "two doors on two ports" in cl
          and "for _ in range(max(0, int((BOOT_WAIT_SECONDS - age) / READY_POLL_SECONDS)))" in cl
          and "READY_WAIT_SECONDS" not in cl,
          "see the wiring pins")

    # -- 4. the wait-out behaves: a fresh boot is waited out, a stale one is not -----------
    fn = grab(cl, "def _state(")
    opened = {"n": 0}
    with tempfile.TemporaryDirectory() as td:
        state_file = Path(td) / "server.json"
        state_file.write_text(json.dumps({"port": 7777, "secret": "s", "pid": 123}),
                              encoding="utf-8")

        def alive_soon(port):
            opened["n"] += 1
            return opened["n"] >= 3  # the boot answers on the third knock

        ns = {"json": json, "time": time, "_alive": alive_soon,
              "BOOT_WAIT_SECONDS": 2.0, "READY_POLL_SECONDS": 0.02, "OSError": OSError, "Path": Path}
        exec(fn, ns)
        got = ns["_state"](state_file)
        check("a fresh boot is waited out: `_state`, exec'd against a fake door that answers "
              "on the third knock, returns the booting app's {port, secret} instead of None "
              "(no second app starts beside it)",
              isinstance(got, dict) and got.get("port") == 7777 and opened["n"] >= 3,
              f"got={got} knocks={opened['n']}")

        opened2 = {"n": 0}

        def alive_never(port):
            opened2["n"] += 1
            return False  # a boot that never answers

        ns2 = {"json": json, "time": time, "_alive": alive_never,
               "BOOT_WAIT_SECONDS": 0.1, "READY_POLL_SECONDS": 0.02, "OSError": OSError, "Path": Path}
        exec(fn, ns2)
        check("a boot that never answers is waited out honestly and then given up on "
              "(`_state` returns None after the window, so the next `decomp` starts fresh)",
              ns2["_state"](state_file) is None and opened2["n"] >= 2,
              f"knocks={opened2['n']}")

        os.utime(state_file, (time.time() - 120, time.time() - 120))  # a left-over state file, two minutes old
        opened3 = {"n": 0}

        def alive_stale(port):
            opened3["n"] += 1
            return False

        ns3 = {"json": json, "time": time, "_alive": alive_stale,
               "BOOT_WAIT_SECONDS": 2.0, "READY_POLL_SECONDS": 0.02, "OSError": OSError, "Path": Path}
        exec(fn, ns3)
        check("a STALE state file is not waited on: an app that died two minutes ago (its "
              "server.json left behind) is knocked on once and declared gone at once — "
              "`decomp stop` and a re-run never sit through the boot window for it",
              ns3["_state"](state_file) is None and opened3["n"] == 1,
              f"knocks={opened3['n']}")

    # -- 5. the window watcher waits as long as the boot takes -------------------------------
    fn2 = grab(cl, "def _open_when_ready(")
    shown = []
    fake_window = types.SimpleNamespace(open_app=lambda: shown.append(1))
    knocks = {"n": 0}

    def alive_slow(port):
        knocks["n"] += 1
        return knocks["n"] >= 3  # the door answers late, after the old watcher had given up

    ns4 = {"threading": threading, "time": time, "_alive": alive_slow, "window": fake_window,
           "READY_POLL_SECONDS": 0.02}
    exec(fn2, ns4)
    ns4["_open_when_ready"](7777)
    for _ in range(100):  # the daemon thread's own clock, not ours
        if shown:
            break
        time.sleep(0.02)
    check("the window opens however long the boot takes: `_open_when_ready`, exec'd against "
          "a door that answers on the third knock (the old 20s cap would have walked away "
          "empty), opens the window when the door finally answers, and never before",
          shown == [1] and knocks["n"] >= 3,
          f"shown={len(shown)} knocks={knocks['n']}")

    # -- 6. the bridge rides its own thread, behind the door -----------------------------------
    check("the bridge moved off the boot's critical path: the vibe autostart block runs as "
          "the `vibe-autostart` daemon thread (the tunnel's up-to-45s wait used to stand "
          "before the first served byte), started right where the server is about to serve",
          'name="vibe-autostart"' in cl and "the door answers first now and the bridge lands behind it" in cl
          and "def _vibe_autostart() -> None:" in cl,
          "see the thread pins")

    # -- 7. the strings the older suites pin survived the move --------------------------------
    check("nothing older moved: J15's wiring strings (bridge.rebind, bridge.autostart) and H8's "
          "workers_known line ride in the thread body byte-for-byte as before",
          "bridge.rebind(net, boot_settings)  # what a resurrection mints its connection through" in cl
          and "bridge.autostart()" in cl
          and 'workers_known = len(json.loads((internal / "vibe-workers.json").read_text(encoding="utf-8")))' in cl,
          "see the survivor pins")

    # -- 8. the boot says how long it took -------------------------------------------------------
    check("the boot explains itself in the log: a perf_counter around build(), and the line "
          "«boot ready in N.Ns» says the helpers ride their own threads and the door serves "
          "from there",
          "since = time.perf_counter()" in cl
          and 'log.info("boot ready in %.1fs (the helpers ride their own threads; the server answers from here)"' in cl,
          "see the clock pins")

    # -- 9. the tunnel's wait names its own length -----------------------------------------------
    check("the tunnel's wait speaks: cloudflared's address (up to 45s) is announced in the log "
          "instead of silence, and the bounded `found.wait(timeout)` stands as it was — a "
          "tunnel that fails raises honestly for the watcher to retry",
          'log(f"opening the tunnel (cloudflared takes up to {timeout:.0f} s to hand out an address)")' in cb
          and "found.wait(timeout)" in cb and "couldn't open a tunnel" in cb,
          "see the tunnel pins")

    # -- 10. the wording is the patch's own, not a template ----------------------------------------
    check("each line says what it guards in its own words: the second app («two doors on two "
          "ports, and neither the one asked»), the bridge's own thread, the watcher's "
          "patience («the window opens the moment the door answers»), the clock that "
          "replaces a silent boot",
          "neither the one asked" in cl and "the door answers first now" in cl
          and "the window opens the moment the door answers" in cl
          and "instead of leaving the door silent and unexplained" in cl,
          "see the wording pins")

    # -- 11. the badge and the roster ---------------------------------------------------------------
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 patch groups — no new tools, no roster change",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)}")

    # -- 12. the older waves still count, untouched --------------------------------------------------
    j20 = sum(p.read_text(encoding="utf-8").count("# J20:") for p in root.rglob("*.py") if p.is_file())
    j19 = sum(p.read_text(encoding="utf-8").count("# J19") for p in root.rglob("*.py") if p.is_file())
    check("the front door stepped around the counted waves: the 200 J20 markers and the 188 "
          "J19 ones recount whole from disk (this suite only moved boot-path lines the waves "
          "never pinned)",
          j20 == 200 and j19 == 188,
          f"j20={j20} j19={j19}")

    # -- 13. the ledger is closed ------------------------------------------------------------------------
    unled = [str(p.relative_to(root)) for p in root.rglob("*.py")
             if "# J21" in p.read_text(encoding="utf-8")
             and str(p.relative_to(root)) not in LEDGER]
    check("the ledger is closed: no file outside the ledger carries a marker (a marker means "
          "an improvement site, counted once)",
          not unled,
          f"unledgered={unled}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
