#!/usr/bin/env python3
"""Loopback test for the stable bridge patch (decomp-vibe-stable.patch): worker identity persists.

The W5 target was the token-churn half of a fleet restore: a bridge restart re-mints the tunnel
URL (inherent to quick tunnels) but had also re-minted every worker's bearer token, so restoring a
fleet was N URL pastes plus N token pastes. Now names and tokens persist app-side (vibe-workers.json
next to the app's own server.json, the same trust domain, never riding the tunnel):

  * a named worker that comes back after a restart returns as itself — same number, same bearer
    token — and the fresh connection's app token is injected behind that same bridge token, so its
    chat needs no re-paste; only the URL changes
  * two chats on one label mint fresh tokens (the remembered pairing stays the first one's), and a
    deliberate stop of one twin keeps the pairing while its label-mate still runs
  * an unnamed worker is never remembered (nothing to key on)
  * a deliberate stop retires identity — `decomp vibe --stop <number>` forgets that label, a full
    `decomp vibe --stop` (routes/state.py passes clear_saved=True) forgets the fleet — and the next
    start mints fresh, while a plain stop or a crash keeps every remembered identity
  * the wiring: no new tools (HANDLERS 55, PATCH_GROUPS 14), the roster untouched, the sidecar and
    the deliberate-stop flag in the shipped sources

Everything here is loopback (the real VibeSession, tunnels left out, plus a fake JSON app behind
the real proxy that echoes the Authorization it received); no internet, no mock processes.

Run:  python3 tests/test_w5_bridge.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_w5_bridge.py
"""
import json
import os
import sys
import tempfile
import threading
import types
from http import client as httpclient
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0


def find_src() -> Path:
    if v := os.environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    sys.exit("run ./build-vibe.sh first, or set DECOMP_SRC to the patched source tree's src")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""))
    PASS, FAIL = PASS + ok, FAIL + (not ok)


class EchoApp(BaseHTTPRequestHandler):
    """A fake upstream: it answers JSON with the Authorization it received, so a call through the
    proxy proves which app token was injected behind the bridge token presented."""
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.dumps({"echo": self.headers.get("Authorization", "")}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


def rpc(url, token):
    """One MCP-style POST through the bridge: (status, the Authorization the app received)."""
    conn = httpclient.HTTPConnection("127.0.0.1", httpclient.urlsplit(url).port, timeout=5)
    try:
        conn.request("POST", "/mcp", b"{}",
                     {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        r = conn.getresponse()
        echo = json.loads(r.read())["echo"]
        return r.status, echo
    finally:
        conn.close()


def main():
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
    from decompnet.app import (  # noqa: E402
        patchset,
        tools,
        vibe,  # noqa: E402
    )
    print(f"patched source: {src}")

    app = ThreadingHTTPServer(("127.0.0.1", 0), EchoApp)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    home = Path(tempfile.mkdtemp(prefix="w5-stable-bridge-"))
    server_json = home / "server.json"
    server_json.write_text(json.dumps({"port": app.server_address[1]}))
    sidecar = home / "vibe-workers.json"
    quiet = lambda line: None  # noqa: E731
    label = "Twinscout 2!"

    # -- a named first start is remembered, verbatim label, number 1 --
    s1 = vibe.VibeSession(server_json, log=quiet)
    st1 = s1.add_worker("app-token-A", "tf2", 101, port=0, tunnel=False, name=label)
    t1 = st1["worker"]["token"]
    check("a first named start is remembered (label verbatim, the sidecar right next to server.json)",
          st1["worker"]["id"] == 1 and st1["worker"]["name"] == label and sidecar.is_file()
          and json.loads(sidecar.read_text()) == {label: {"id": 1, "token": t1, "slug": "tf2"}},  # J15 grew the row's slug: the project a resurrection re-registers on
          f"worker={st1['worker']} sidecar={sidecar.read_text() if sidecar.is_file() else None!r}")
    status1, echo1 = rpc(st1["local"], t1)
    check("the remembered token answers MCP with its connection's app token",
          status1 == 200 and echo1 == "Bearer app-token-A", f"status={status1} echo={echo1!r}")

    # -- the restart: a plain stop (a quit, a crash) keeps the identity; the same name returns as itself --
    s1.stop()
    s2 = vibe.VibeSession(server_json, log=quiet)
    st2 = s2.add_worker("app-token-B", "tf2", 202, tunnel=False, name=label)
    workers2 = {w["id"]: (w["name"], w["token"]) for w in s2.status()["workers"]}
    check("after a restart the same name returns its SAME number and token (no re-paste)",
          st2["worker"]["token"] == t1 and st2["worker"]["id"] == 1 and workers2 == {1: (label, t1)},
          f"worker={st2['worker']} workers={workers2}")
    status2, echo2 = rpc(st2["local"], t1)
    check("the restored token still answers, now with the FRESH connection's app token behind it",
          status2 == 200 and echo2 == "Bearer app-token-B", f"status={status2} echo={echo2!r}")

    # -- two chats, one label: the duplicate mints fresh, the remembered pairing stays --
    dup = s2.add_worker("app-token-C", "tf2", 203, tunnel=False, name=label)["worker"]
    check("a second chat on a live label mints a fresh token; the pairing stays the first one's",
          dup["id"] == 2 and dup["token"] != t1 and len(s2.status()["workers"]) == 2
          and json.loads(sidecar.read_text())[label]["token"] == t1,
          f"dup={dup} sidecar={sidecar.read_text()!r}")

    # -- an unnamed worker is never remembered --
    before = sidecar.read_bytes()
    anon = s2.add_worker("app-token-D", "tf2", 204, tunnel=False)["worker"]
    check("an unnamed worker rides along but is never remembered (nothing to key on)",
          anon["name"] == "" and anon["id"] == 3 and anon["token"] != t1
          and sidecar.read_bytes() == before and "" not in json.loads(sidecar.read_text()),
          f"anon={anon}")

    # -- deliberate stops retire identity, twin-label style --
    s2.remove_worker(dup["id"])  # its label-mate still runs: the pairing survives this twin's stop
    s2.remove_worker(anon["id"])  # unnamed: nothing to forget
    check("stopping one twin of a shared label keeps the remembered pairing",
          s2.running() and json.loads(sidecar.read_text())[label]["token"] == t1,
          f"sidecar={sidecar.read_text()!r}")
    s2.remove_worker(1)  # the label's last chat: a deliberate stop retires the identity
    check("the label's last deliberate stop retires the identity (the sidecar forgets it)",
          not s2.running() and json.loads(sidecar.read_text()) == {},
          f"sidecar={sidecar.read_text()!r}")
    s3 = vibe.VibeSession(server_json, log=quiet)
    st3 = s3.add_worker("app-token-E", "tf2", 303, port=0, tunnel=False, name=label)
    t3 = st3["worker"]["token"]
    check("no reuse after a deliberate stop: the name's next start mints fresh (and is remembered)",
          t3 != t1 and st3["worker"]["id"] == 1
          and json.loads(sidecar.read_text())[label]["token"] == t3,
          f"t3={t3!r} sidecar={sidecar.read_text()!r}")

    # -- the full deliberate stop (routes/state.py passes clear_saved=True) wipes the sidecar --
    s3.stop(True)
    check("a full deliberate stop (clear_saved=True) removes the sidecar entirely",
          not sidecar.is_file() and sorted(s3.stop(True)) == [], f"sidecar={sidecar}")

    # -- a plain stop keeps the file untouched --
    s4 = vibe.VibeSession(server_json, log=quiet)
    st4 = s4.add_worker("app-token-F", "tf2", 404, port=0, tunnel=False, name=label)
    t4 = st4["worker"]["token"]
    before = sidecar.read_bytes()
    ids = s4.stop()  # no flag: a quit or a crash, not a stop — the identity survives
    check("a plain stop (quit, crash) leaves the sidecar byte-identical",
          ids == [404] and sidecar.read_bytes() == before
          and json.loads(sidecar.read_text())[label]["token"] == t4,
          f"ids={ids} sidecar={sidecar.read_text()!r}")

    # -- the wiring: no new tools, the roster untouched, the sources carry the design --
    vt = (src / "decompnet" / "app" / "vibe.py").read_text(encoding="utf-8")
    rt = (src / "decompnet" / "app" / "routes" / "state.py").read_text(encoding="utf-8")
    wiring = (('vibe-workers.json' in vt) and ('def add(self, app_token: str, token: str | None = None)' in vt)
              and ('def stop(self, clear_saved: bool = False)' in vt)
              and ('await call(bridge.stop, True)' in rt))
    check("source wiring: the sidecar, the token-taking proxy add and the deliberate-stop flag are in the shipped files, no tools of W5's own (W8 and W10 later grew the surface to 57 handlers, 16 patch groups)",
          wiring and len(tools.HANDLERS) == 57 and "stable_bridge" not in tools.HANDLERS
          and len(patchset.PATCH_GROUPS) == 16
          and patchset.PATCH_GROUPS["the fleet meter"] == ("fleet_stats",)
          and patchset.PATCH_GROUPS["the near-miss funnel"] == ("near_misses",),
          f"wiring={wiring} handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
