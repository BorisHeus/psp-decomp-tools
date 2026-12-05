#!/usr/bin/env python3
"""Functional test for the patched decompdecomp's vibe proxy (src/decompnet/app/vibe.py).

Loads the module standalone (it is stdlib-only) and runs it against mock_decomp.py, which mimics
the app's guards: Host allowlist, Origin refusal, bearer auth, JSON-RPC, and a GET SSE stream
whose event timing exposes any buffering.

Run:  python3 tests/test_vibe.py
      VIBE_PY=path/to/src/decompnet/app/vibe.py python3 tests/test_vibe.py   # explicit location
"""
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from http import client as httpclient
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP_TOKEN = "mock-project-token-123456"
PASS, FAIL = 0, 0


def find_vibe() -> Path:
    if v := os.environ.get("VIBE_PY"):
        return Path(v)
    for pattern in ((HERE.parent / "build").glob("decompdecomp-*/src/decompnet/app/vibe.py"),
                    HERE.parent.glob("*/src/decompnet/app/vibe.py")):
        for found in pattern:
            return found
    sys.exit("run ./build-vibe.sh first, or set VIBE_PY to the patched src/decompnet/app/vibe.py")


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""))
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def wait_http(port, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            c = httpclient.HTTPConnection("127.0.0.1", port, timeout=1)
            c.request("GET", "/health")
            c.getresponse().read()
            c.close()
            return True
        except OSError:
            time.sleep(0.1)
    return False


def rpc(port, token, method, params=None, extra=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    headers.update(extra or {})
    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("POST", "/mcp", body, headers)
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    if r.status != 200:
        return r.status, r.headers, None
    text = raw.decode()
    payload = json.loads(text.split("data:", 1)[1].strip()) if "data:" in text else json.loads(text)
    return r.status, r.headers, payload


def main():
    vibe_path = find_vibe()
    print(f"vibe module: {vibe_path}")
    spec = importlib.util.spec_from_file_location("vibe", vibe_path)
    vibe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vibe)

    tmp = Path(tempfile.mkdtemp(prefix="vibe-test-"))
    mock_port, proxy_port = free_port(), free_port()
    mock = subprocess.Popen([sys.executable, str(HERE / "mock_decomp.py"), "--port", str(mock_port),
                             "--home", str(tmp)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    server_json = tmp / ".decomp" / "server.json"
    ok = wait_http(mock_port)
    check("mock app up", ok)
    if not ok:
        mock.terminate()
        return finish()

    proxy = vibe.VibeProxy(server_json, port=proxy_port)
    port = proxy.start()
    check("proxy starts on the asked port", port == proxy_port, f"{port} != {proxy_port}")
    token = proxy.add(APP_TOKEN)

    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request("GET", "/healthz")
    r = conn.getresponse()
    info = json.loads(r.read())
    conn.close()
    check("healthz shows app up", r.status == 200 and info["decompdecomp"] is True, str(info))

    status, headers, _ = rpc(port, None, "initialize")
    check("401 without token, WWW-Authenticate: Bearer",
          status == 401 and "Bearer" in (headers.get("WWW-Authenticate") or ""),
          f"status={status} wwwa={headers.get('WWW-Authenticate')!r}")
    status, _, _ = rpc(port, "wrong-token", "initialize")
    check("401 with wrong token", status == 401, f"status={status}")

    status, headers, payload = rpc(port, token, "initialize", extra={"Origin": "https://chat.example"})
    check("initialize through proxy (Origin stripped, Host rewritten, token injected)",
          status == 200 and payload and payload["result"]["serverInfo"]["name"] == "mock-decomp",
          f"status={status} payload={payload}")
    check("Mcp-Session-Id passes through", bool(headers.get("Mcp-Session-Id")), str(dict(headers)))

    token2 = proxy.add(APP_TOKEN)  # a second worker: its own bearer, the same bridge
    check("a second worker gets its own token", token2 != token)
    status, _, payload = rpc(port, token2, "initialize")
    check("the second worker's token works too",
          status == 200 and payload and payload["result"]["serverInfo"]["name"] == "mock-decomp",
          f"status={status}")
    token3 = proxy.add("not-the-apps-token")  # its own mapping: forwarded, and refused upstream
    status, _, _ = rpc(port, token3, "initialize")
    check("each worker's token injects its own connection token", status == 401, f"status={status}")
    proxy.remove(token3)
    proxy.remove(token2)
    status, _, _ = rpc(port, token2, "initialize")
    check("a removed worker's token answers 401", status == 401, f"status={status}")

    status, _, payload = rpc(port, token, "tools/list")
    names = [t["name"] for t in payload["result"]["tools"]] if payload else []
    check("tools/list", status == 200 and "compile_and_diff" in names, f"status={status} names={names}")
    status, _, payload = rpc(port, token, "tools/call", {"name": "compile_and_diff", "arguments": {}})
    text = payload["result"]["content"][0]["text"] if payload else ""
    check("tools/call", status == 200 and "MATCH" in text, f"status={status} text={text!r}")

    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request("GET", "/mcp", headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"})
    r = conn.getresponse()
    events, buf = [], b""
    start = time.monotonic()
    r.fp.raw._sock.settimeout(1.6)
    while len(events) < 10:
        try:
            data = r.read1(4096)
        except socket.timeout:
            break
        if not data:
            break
        buf += data
        while b"\n\n" in buf:
            _, buf = buf.split(b"\n\n", 1)
            events.append(time.monotonic() - start)
    conn.close()
    spread = events and len(events) == 10 and events[1] > 0.15 and events[1] < 0.75 and events[-1] > 1.0
    check("SSE streams as it happens (read1)", bool(spread),
          f"n={len(events)} times={[round(t, 2) for t in events[:3]]}")

    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request("GET", "/admin")
    r = conn.getresponse(); r.read(); conn.close()
    check("404 on other paths", r.status == 404, f"status={r.status}")
    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=3)
    conn.request("DELETE", "/mcp", headers={"Authorization": f"Bearer {token}"})
    r = conn.getresponse(); r.read(); conn.close()
    check("DELETE /mcp", r.status == 200, f"status={r.status}")

    mock.terminate(); mock.wait()
    server_json.unlink()
    status, _, _ = rpc(port, token, "initialize")
    check("503 when the app is down", status == 503, f"status={status}")
    mock_port2 = free_port()
    mock2 = subprocess.Popen([sys.executable, str(HERE / "mock_decomp.py"), "--port", str(mock_port2),
                              "--home", str(tmp)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_http(mock_port2)
    status, _, payload = rpc(port, token, "initialize")
    check("recovers and follows the app's new port (server.json re-read)",
          status == 200 and payload and payload["result"]["serverInfo"]["name"] == "mock-decomp",
          f"status={status}")

    proxy.stop()
    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        conn.request("GET", "/healthz")
        r = conn.getresponse(); r.read(); conn.close()
        check("stop() ends the proxy", False, f"still answering, status={r.status}")
    except OSError:
        check("stop() ends the proxy", True)

    # ---- VibeSession: the app-process owner of proxy + tunnel (the tunnel is faked; no internet) ----
    class FakeTunnel:
        def __init__(self, port, fail=False):
            self.port, self.fail, self.url, self.stopped = port, fail, None, False
            self.proc = None  # alive, as far as _tunnel_ok is concerned

        def start(self, log=print, timeout=45):
            if self.fail:
                raise RuntimeError("couldn't open a tunnel (fake failure)")
            self.url = f"https://fake-{self.port}.trycloudflare.com"
            return self.url

        def stop(self):
            self.stopped = True
            self.url = None

    class Session(vibe.VibeSession):
        def __init__(self, fail_tunnel=False):
            super().__init__(server_json, log=lambda line: None)
            self.tunnels = []
            self.fail_tunnel = fail_tunnel

        def open_tunnel(self, port, log):
            t = FakeTunnel(port, fail=self.fail_tunnel)
            self.tunnels.append(t)
            return t

    session = Session()
    check("session starts with no workers",
          session.status() == {"running": False, "workers": [], "bridge": False, "known": [], "inflight": 0, "oldest_pass_s": 0.0}
          and not session.running())  # J15 grew status: the bridge flag and the remembered-offline graveyard
    st = session.add_worker(APP_TOKEN, "tag-force-2", 42, port=0, tunnel=False)
    check("first worker: local status, its own token",
          bool(st["running"]) and not st["public"] and st["url"] == st["local"]
          and st["url"].startswith("http://127.0.0.1:") and st["worker"]["id"] == 1
          and st["worker"]["connection"] == 42 and st["worker"]["token"]
          and len(st["workers"]) == 1, str(st))
    check("token in status matches worker entry",
          st["worker"]["token"] == st["workers"][0]["token"], str(st))
    status, _, payload = rpc(int(httpclient.urlsplit(st["local"]).port), st["worker"]["token"], "initialize")
    check("the session's proxy answers MCP (token injected)", status == 200 and payload is not None,
          f"status={status}")

    st2 = session.add_worker(APP_TOKEN, "tag-force-2", 43, tunnel=False)
    check("second worker: another id, token and connection",
          st2["worker"]["id"] == 2 and st2["worker"]["connection"] == 43
          and st2["worker"]["token"] != st["worker"]["token"] and len(st2["workers"]) == 2
          and st2["url"] == st["url"], str(st2))
    status, _, payload = rpc(int(httpclient.urlsplit(st2["local"]).port), st2["worker"]["token"], "initialize")
    check("both workers' tokens work through the same bridge", status == 200,
          f"status={status}")

    check("remove_worker returns its connection id", session.remove_worker(2) == 43)
    check("the other worker stays",
          session.running() and session.status()["workers"][0]["id"] == 1, str(session.status()))
    status, _, _ = rpc(int(httpclient.urlsplit(session.status()["local"]).port), st2["worker"]["token"], "initialize")
    check("the removed worker's token answers 401", status == 401, f"status={status}")
    check("remove_worker with an unknown id returns None", session.remove_worker(99) is None)

    session = Session()
    st = session.add_worker(APP_TOKEN, "tag-force-2", 7, port=0, tunnel=True)
    check("worker with a tunnel: public status",
          st["public"] and st["url"] == f"https://fake-{session.tunnels[0].port}.trycloudflare.com/mcp"
          and len(session.tunnels) == 1, str(st))
    session.add_worker(APP_TOKEN, "tag-force-2", 8, tunnel=True)
    check("a second worker reuses the same tunnel", len(session.tunnels) == 1
          and session.status()["public"], str(session.status()))
    session.remove_worker(2)
    check("one worker out keeps the tunnel open", not session.tunnels[0].stopped
          and session.running(), str(session.status()))
    session.remove_worker(1)
    check("the last one out closes tunnel and proxy",
          session.tunnels[0].stopped and not session.running()
          and session.status() == {"running": False, "workers": [], "bridge": False, "known": [], "inflight": 0, "oldest_pass_s": 0.0},
          str(session.status()))  # J15 grew status: the bridge flag and the remembered-offline graveyard
    check("remove_worker when off returns None", session.remove_worker(1) is None)

    session = Session()
    session.add_worker(APP_TOKEN, "a", 1, port=0, tunnel=False)
    session.add_worker(APP_TOKEN, "b", 2, tunnel=False)
    check("stop() returns every connection id", sorted(session.stop()) == [1, 2])
    check("stopped session reports no workers", not session.running())
    check("stop() when off returns []", session.stop() == [])

    session = Session(fail_tunnel=True)
    port2 = free_port()
    try:
        session.add_worker(APP_TOKEN, "tag-force-2", 9, port=port2, tunnel=True)
        check("tunnel failure surfaces", False)
    except RuntimeError as e:
        check("tunnel failure surfaces", "couldn't open a tunnel" in str(e), str(e))
    conn = httpclient.HTTPConnection("127.0.0.1", port2, timeout=1)
    try:
        conn.request("GET", "/healthz")
        r = conn.getresponse(); r.read(); conn.close()
        check("failed start cleans the proxy up", False, f"still answering, status={r.status}")
    except OSError:
        check("failed start cleans the proxy up", True)
    check("failed session is not running", not session.running())

    check("session() is the process's one session",
          vibe.session(server_json) is vibe.session(server_json))
    one = vibe.session(server_json)
    one.add_worker(APP_TOKEN, "tag-force-2", 5, port=0, tunnel=False)
    one.add_worker(APP_TOKEN, "tag-force-2", 6, port=0, tunnel=False)
    vibe.stop_all()
    check("stop_all() ends every running bridge", not one.running())

    mock2.terminate(); mock2.wait()
    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
