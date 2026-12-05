#!/usr/bin/env python3
"""Loopback test for the reconnect patch (decomp-vibe-reconnect.patch): the bridge endures its restart.

The evidence was Boris's live fleet: worker chats dying in droves to "401 http errors" and
"connection refused", eight of eighteen kicked connectors gone from the chat side in a day, and
the banked session endings all telling the same two-step story ("...then 502, then 401"). The
sources held three failure modes, and the patch answers each:

  * FM1, the 401s: VibeProxy.tokens is memory-only, and a bridge restart (an app relaunch, the
    patch-landing `decomp stop && decomp`, a crash) emptied it with nothing to refill it but a
    hand re-add per worker — every request answered 401 and the chat's SDK gave up. The fix is
    resurrection: authorize() consults the sidecar on a token miss, and the remembered worker
    re-registers itself on the spot (a fresh manual MCP connection minted with its remembered
    name and project, injected behind the very bearer its chat already holds; its number returns
    too, taken ids going to the next fresh one instead of doubling a twin's)
  * FM2, the refuses: a quick tunnel's URL is only ever minted fresh, and its cloudflared can die
    alone. The watcher reopens a dead tunnel within one tick (a FakeTunnel here; the rotation is
    logged loudly, because the new URL still owes every connector a re-paste)
  * FM3, the silence: after a restart nothing said which workers were known but offline. The
    graveyard does: status() names the remembered-but-offline workers (their number, project and
    token), on both exits, and `decomp vibe --status` prints them.

Plus the honest negatives, each checked below: a session that never saw net and settings answers
the same 401 as before; a pre-J15 sidecar row without a slug stays unresurrectable (it upgrades
on its name's next live add); a LIVE token never even reaches the hook; a deliberate stop still
retires identity and the last worker out still closes the bridge (W5's laws stand); an autostart
on an empty sidecar opens nothing. The wiring: no new tools (HANDLERS 57, PATCH_GROUPS 16), the
roster untouched.

Everything here is loopback: the real VibeSession and the real proxy, a fake echo app behind it,
a fake tunnel in front of it, fake net and settings for the connection mint. No internet, no
mock processes, no Personal Knowledge writes.

Run:  python3 tests/test_j15_reconnect.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_j15_reconnect.py   # explicit source tree
"""
import json
import os
import sys
import tempfile
import threading
import time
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
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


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


class FakeTunnel:
    """A quick tunnel's honest shape: a minted URL (never the internet) and a proc whose poll()
    says whether it is alive. `dead` flips it, which is how the watchdog's tick is proven."""
    def __init__(self, port):
        self.port, self.stopped, self.dead = port, False, False
        self.url = f"https://fake-{port}.trycloudflare.com"
        self.proc = types.SimpleNamespace(poll=lambda: 0 if self.dead else None)

    def start(self, log=None):
        return self

    def stop(self):
        self.stopped = True


class FakeNet:
    """The app's registry exactly as far as manual_mcp.create reads it: register returns a token,
    authenticate returns the agent it belongs to, an unknown project refuses like the real one."""
    def __init__(self, projects=("tf2",), first=100):
        self.projects, self.ids = set(projects), first
        self.tokens, self.registered = {}, []

    def project_row(self, slug):
        if slug not in self.projects:
            from decompnet.network import NetworkError
            raise NetworkError(f"no such project: {slug}")
        return {"slug": slug}

    def register_agent(self, name, _key="you", origin=""):
        self.ids += 1
        token = f"manual-token-{self.ids}"
        self.tokens[token] = (self.ids, name)
        self.registered.append(name)
        return token

    def authenticate(self, token):
        i, name = self.tokens[token]
        return types.SimpleNamespace(id=i, name=name)


class FakeSettings:
    """What manual_mcp.create appends to and saves: settings.data['manual_mcp'] and save()."""
    def __init__(self):
        self.data = {"manual_mcp": []}
        self.saved = 0

    def save(self):
        self.saved += 1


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


def refused(url, token):
    """The status alone (a 401 answers with the proxy's own refusal body, not the app's echo)."""
    conn = httpclient.HTTPConnection("127.0.0.1", httpclient.urlsplit(url).port, timeout=5)
    try:
        conn.request("POST", "/mcp", b"{}",
                     {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        return conn.getresponse().status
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
        vibe,
    )
    print(f"patched source: {src}", flush=True)

    class Session(vibe.VibeSession):
        """The real session, the real proxy — only the tunnel is faked (never the internet)."""
        def __init__(self, server_json, log=None):
            super().__init__(server_json, log=log or (lambda line: None))
            self.tunnels = []

        def open_tunnel(self, port, log):
            t = FakeTunnel(port)
            self.tunnels.append(t)
            return t

    # the fake upstream every bridge token is injected toward
    app = ThreadingHTTPServer(("127.0.0.1", 0), EchoApp)
    threading.Thread(target=app.serve_forever, daemon=True).start()

    def fresh_home():
        home = Path(tempfile.mkdtemp(prefix="j15-reconnect-"))
        (home / "server.json").write_text(json.dumps({"port": app.server_address[1]}))
        return home

    def row(home, label, wid, token, slug="tf2"):
        sidecar = home / "vibe-workers.json"
        saved = json.loads(sidecar.read_text()) if sidecar.is_file() else {}
        saved[label] = {"id": wid, "token": token, "slug": slug} if slug else {"id": wid, "token": token}
        sidecar.write_text(json.dumps(saved))

    label = "Ghost 7!"
    cleaned = "Ghost-7"  # manual_mcp._clean's spelling of the label

    # -- 1. the 401 class dies at its own door: a remembered token resurrects through a bridge a
    #       live worker opened, injecting the connection minted on the spot --
    home = fresh_home()
    row(home, label, 5, "tk-ghost")  # the fleet's worker 5, remembered; the bridge-opener took 1
    net, settings = FakeNet(), FakeSettings()
    s2 = Session(home / "server.json")
    s2.rebind(net, settings)
    s2.add_worker("app-token-B", "tf2", 202, port=0, tunnel=False)  # opens the bridge, unnamed, number 1
    check("the graveyard names the remembered worker before its first request (it is not live yet)",
          s2.status()["bridge"] is True
          and s2.status()["known"] == [{"id": 5, "name": label, "slug": "tf2", "token": "tk-ghost"}]
          and all(w["name"] != label for w in s2.status()["workers"]),
          f"status={s2.status()}")
    status, echo = rpc(s2.status()["local"], "tk-ghost")
    workers = {w["id"]: w for w in s2.status()["workers"]}
    check("a remembered token resurrects on its first request (the new connection's app token injected)",
          status == 200 and echo == "Bearer manual-token-101",
          f"status={status} echo={echo!r}")
    check("the resurrected worker returns under its remembered name and number, its sidecar token live",
          workers.get(5, {}).get("name") == label and workers.get(5, {}).get("token") == "tk-ghost"
          and workers.get(5, {}).get("slug") == "tf2"
          and workers.get(5, {}).get("connection") == 101,
          f"workers={workers}")
    check("the resurrected worker is gone from the graveyard (its token is live now)",
          s2.status()["known"] == [], f"known={s2.status()['known']}")
    check("the connection was minted through manual_mcp.create: the remembered name, the remembered project",
          net.registered == [cleaned] and settings.data["manual_mcp"]
          == [{"id": 101, "name": cleaned, "slug": "tf2"}] and settings.saved == 1,
          f"registered={net.registered} data={settings.data['manual_mcp']} saved={settings.saved}")
    status, echo = rpc(s2.status()["local"], "tk-ghost")
    check("the second request rides the live table now (no second connection minted)",
          status == 200 and echo == "Bearer manual-token-101" and net.ids == 101,
          f"status={status} net.ids={net.ids}")
    s2.stop()

    # -- 2. the honest 401s: nothing rebinded, a pre-J15 slugless row, an unknown bearer --
    home = fresh_home()
    row(home, label, 1, "tk-ghost")
    row(home, "Old One", 2, "tk-old", slug=None)  # a pre-J15 leftover: no slug, no resurrection
    s3 = Session(home / "server.json")
    s3.add_worker("app-token-C", "tf2", 303, port=0, tunnel=False)
    s3.rebind(FakeNet(), FakeSettings())
    status = refused(s3.status()["local"], "tk-ghost-wrong")
    check("an unknown bearer answers the same honest 401", status == 401, f"status={status}")
    status = refused(s3.status()["local"], "tk-old")
    check("a sidecar row without a slug stays unresurrectable (nothing minted, a 401, no crash)",
          status == 401, f"status={status}")
    known = {w["name"]: w for w in s3.status()["known"]}
    check("the graveyard still NAMES the slugless row (offline and shown, just not resurrectable)",
          known.get("Old One", {}).get("slug") == "" and known.get("Old One", {}).get("token") == "tk-old",
          f"known={s3.status()['known']}")
    s3b = Session(home / "server.json")
    s3b.add_worker("app-token-D", "tf2", 304, port=0, tunnel=False)  # opened, but never rebinded
    status = refused(s3b.status()["local"], "tk-ghost")
    check("a session that never saw net and settings answers the same honest 401 (no resurrection)",
          status == 401, f"status={status}")
    s3.stop(); s3b.stop()

    # -- 3. a live token never reaches the hook --
    home = fresh_home()
    s4 = Session(home / "server.json")
    st4 = s4.add_worker("app-token-E", "tf2", 404, port=0, tunnel=False, name=label)
    t4 = st4["worker"]["token"]
    calls = []

    def counting(presented):
        calls.append(presented)
        return None
    s4._proxy.resurrect = counting
    status, echo = rpc(s4.status()["local"], t4)
    check("a live token answers on the fast path (the resurrection hook never consulted)",
          status == 200 and echo == "Bearer app-token-E" and calls == [],
          f"status={status} calls={calls}")
    status = refused(s4.status()["local"], "tk-unknown")
    check("an unknown bearer DOES consult the hook (one last chance) and still 401s",
          status == 401 and calls == ["tk-unknown"], f"status={status} calls={calls}")
    s4.stop()

    # -- 4. the save shape, and the taken number goes to the next fresh one --
    home = fresh_home()
    s5 = Session(home / "server.json")
    st5 = s5.add_worker("app-token-F", "tf2", 505, port=0, tunnel=False, name=label)
    sidecar = json.loads((home / "vibe-workers.json").read_text())
    check("the sidecar row now carries the slug (id, token, slug — the resurrection's three needs)",
          sidecar == {label: {"id": 1, "token": st5["worker"]["token"], "slug": "tf2"}},
          f"sidecar={sidecar}")
    s5.stop()
    home = fresh_home()
    row(home, label, 1, "tk-ghost")
    net5, settings5 = FakeNet(), FakeSettings()
    s6 = Session(home / "server.json")
    s6.rebind(net5, settings5)
    anon = s6.add_worker("app-token-G", "tf2", 606, port=0, tunnel=False)["worker"]
    check("an unnamed first worker takes number 1 (fresh ids never read the sidecar)",
          anon["id"] == 1, f"anon={anon}")
    status, echo = rpc(s6.status()["local"], "tk-ghost")
    workers = sorted(w["id"] for w in s6.status()["workers"])
    check("a remembered number already taken belongs to its live holder; the ghost takes a fresh one",
          status == 200 and echo == "Bearer manual-token-101" and workers == [1, 2],
          f"status={status} echo={echo!r} workers={workers}")
    gone1, gone2 = s6.remove_worker(1), s6.remove_worker(2)
    check("both live workers are removable (both numbers honest, two distinct connections)",
          gone1 == 606 and gone2 == 101 and not s6.running(), f"gone1={gone1} gone2={gone2}")
    s6.stop()

    # -- 5. autostart: a boot that finds the sidecar re-opens the bridge with none live yet --
    home = fresh_home()
    row(home, label, 3, "tk-a")
    row(home, "Wraith 5", 7, "tk-b")
    logs = []
    s7 = Session(home / "server.json", log=logs.append)
    net7, settings7 = FakeNet(first=700), FakeSettings()
    s7.rebind(net7, settings7)
    started = s7.autostart(port=0)
    st7 = s7.status()
    check("autostart opens the bridge with zero live workers (a tunnel too, a fake one here)",
          started is True and st7["bridge"] is True and st7["running"] is False
          and len(s7.tunnels) == 1 and st7["url"] == f"{s7.tunnels[0].url}/mcp",
          f"started={started} status={st7} tunnels={len(s7.tunnels)}")
    check("the graveyard lists every known-but-offline worker: number, project, token",
          sorted(st7["known"], key=lambda w: w["id"])
          == [{"id": 3, "name": label, "slug": "tf2", "token": "tk-a"},
              {"id": 7, "name": "Wraith 5", "slug": "tf2", "token": "tk-b"}],
          f"known={st7['known']}")
    status, echo = rpc(st7["local"], "tk-a")
    workers = {w["id"]: w for w in s7.status()["workers"]}
    known = s7.status()["known"]
    check("through the autostarted bridge a remembered chat resurrects on its first request",
          status == 200 and echo == "Bearer manual-token-701"
          and workers.get(3, {}).get("name") == label and workers.get(3, {}).get("connection") == 701,
          f"status={status} echo={echo!r} workers={workers}")
    check("the still-offline twin stays known (one resurrection, one graveyard row fewer)",
          [w["name"] for w in known] == ["Wraith 5"], f"known={known}")
    s7.remove_worker(3)
    check("a deliberate stop still retires identity, and the last worker out still closes the bridge",
          not s7.running() and s7.status()["bridge"] is False
          and json.loads((home / "vibe-workers.json").read_text())
          == {"Wraith 5": {"id": 7, "token": "tk-b", "slug": "tf2"}},
          f"status={s7.status()}")
    s7.stop()
    s8 = Session(fresh_home() / "server.json")
    check("autostart on an empty sidecar opens nothing (no bridge, no tunnel, honest)",
          s8.autostart(port=0) is False and s8.status()["bridge"] is False
          and not s8.tunnels and s8.status()["known"] == [],
          f"status={s8.status()} tunnels={len(s8.tunnels)}")
    s8.stop()

    # -- 6. the watchdog: a dead tunnel is replaced within one (patched-fast) watch tick --
    home = fresh_home()
    logs = []
    old = vibe.WATCH_S
    vibe.WATCH_S = 0.05  # patched BEFORE the watcher thread starts: its first wait already runs fast
    s9 = Session(home / "server.json", log=logs.append)
    s9.add_worker("app-token-H", "tf2", 909, port=0, tunnel=True, name="Hollow 9")
    s9.tunnels[0].dead = True  # the quick tunnel's cloudflared dies on its own
    check("a dead tunnel is honestly not public (the bridge itself stays up, loopback)",
          not s9.status()["public"] and s9.status()["running"], f"status={s9.status()}")
    try:
        deadline, replaced = time.time() + 8.0, False
        while time.time() < deadline:
            if len(s9.tunnels) >= 2:
                replaced = True
                break
            time.sleep(0.02)
        st9 = s9.status()
        check("the watcher replaces a dead tunnel (the old one stopped, a fresh one opened, public again)",
              replaced and s9.tunnels[0].stopped and st9["public"]
              and st9["url"] == f"{s9.tunnels[1].url}/mcp",
              f"replaced={replaced} tunnels={len(s9.tunnels)} status={st9}")
        check("the rotation is said loudly (the log names the death and the new URL to re-paste)",
              any("tunnel is down" in ln for ln in logs) and any("reopened" in ln for ln in logs),
              f"logs={logs}")
    finally:
        vibe.WATCH_S = old
    s9.stop()

    # -- 7. the wiring: the four legs in the shipped files, the roster untouched --
    vt = (src / "decompnet" / "app" / "vibe.py").read_text(encoding="utf-8")
    rt = (src / "decompnet" / "app" / "routes" / "state.py").read_text(encoding="utf-8")
    ct = (src / "decompnet" / "app" / "cli.py").read_text(encoding="utf-8")
    wiring = all(t in vt for t in ("def resurrect", "def autostart", "vibe worker", "re-registered itself",
                                   "self._proxy.resurrect = self.resurrect", "WATCH_S")) \
        and "bridge.rebind(net, settings)" in rt \
        and all(t in ct for t in ("bridge.rebind(net, boot_settings)", "bridge.autostart()",
                                  'internal / "vibe-workers.json"', "Remembered but offline",
                                  "resurrect on their first request"))
    check("source wiring: resurrection, rebind, autostart, the watcher and the graveyard in the shipped files",
          wiring, f"wiring={wiring}")
    check("the roster stands untouched: 57 handlers, 16 patch groups, no reconnect tool",
          len(tools.HANDLERS) == 57 and len(patchset.PATCH_GROUPS) == 16
          and "stable_bridge" not in tools.HANDLERS and "reconnect" not in tools.HANDLERS
          and patchset.PATCH_GROUPS["the near-miss funnel"] == ("near_misses",),
          f"handlers={len(tools.HANDLERS)} groups={len(patchset.PATCH_GROUPS)}")
    check("the corner badge moves with the package: PATCH_LEVEL 101, served everywhere it rides",
          patchset.PATCH_LEVEL == 101
          and "Served by patch set {PATCH_LEVEL} of the decomp-vibe package."
          in (src / "decompnet" / "app" / "tools.py").read_text(encoding="utf-8"),
          f"level={patchset.PATCH_LEVEL}")

    app.shutdown()
    return finish()


if __name__ == "__main__":
    sys.exit(main())
