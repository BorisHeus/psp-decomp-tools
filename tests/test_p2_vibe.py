#!/usr/bin/env python3
"""Loopback test for the keepalive patch (decomp-vibe-keepalive.patch): two levers against tunnel drops.

Quick tunnels drop an idle stream, and a tunnel restart loses the paste. Lever 1 (app/vibe.py): a
": keepalive" SSE comment after KEEPALIVE_S idle seconds on an event-stream answer, so the
streamable-HTTP notifications channel between tool calls stays warm; JSON answers are never touched
(the gate is strictly the upstream Content-Type). Lever 2 (cli.py): `decomp vibe --status`, a
read-only re-print of every worker's URL and token for re-pasting after a restart.

Everything here is loopback (a stalling fake upstream + the real proxy + mock_app.py); no internet.

Run:  python3 tests/test_p2_vibe.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_p2_vibe.py   # explicit source tree
"""
import importlib.util
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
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


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def run_cli(src, home, *args):
    env = dict(os.environ, PYTHONPATH=str(src), DECOMP_HOME=str(home), PYTHONUNBUFFERED="1")
    return subprocess.Popen([sys.executable, "-m", "decompnet.app.cli", "vibe", *args],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)


def call_cli(src, home, *args, timeout=60):
    proc = run_cli(src, home, *args)
    out, _ = proc.communicate(timeout=timeout)
    return proc.returncode, out


def wait_file(path: Path, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return True
        time.sleep(0.05)
    return False


class StallHandler(BaseHTTPRequestHandler):
    """A fake app: an SSE answer that stalls between events, and a JSON answer that stalls mid-body."""
    log_message = lambda self, fmt, *a: None  # noqa: E731

    def do_GET(self):  # SSE: headers, a beat, event, a long stall, another event, then close
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.flush()
        time.sleep(0.2)  # headers and the first event arrive as separate bursts, as they can in the app
        self.wfile.write(b"data: first\n\n")
        self.wfile.flush()
        time.sleep(1.2)  # ~4x the test's KEEPALIVE_S: the idle gap the keepalive covers
        self.wfile.write(b"data: second\n\n")
        self.wfile.flush()

    def do_POST(self):  # JSON: half the body, a stall, the rest, then close
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"half": true,')
        self.wfile.flush()
        time.sleep(1.0)
        self.wfile.write(b' "rest": true}')
        self.wfile.flush()


def read_all(r):
    raw = b""
    while True:
        data = r.read1(4096)
        if not data:
            break
        raw += data
    return raw


def main():
    src = find_src()
    vibe_py = src / "decompnet" / "app" / "vibe.py"
    cli_py = src / "decompnet" / "app" / "cli.py"
    print(f"patched source: {src}")

    # ---- part A: the proxy's keepalive against a stalling upstream ----
    spec = importlib.util.spec_from_file_location("vibe", vibe_py)
    vibe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vibe)
    vibe.KEEPALIVE_S = 0.3  # the production value is 20; the shape is what is under test

    stall = ThreadingHTTPServer(("127.0.0.1", free_port()), StallHandler)
    import threading
    threading.Thread(target=stall.serve_forever, daemon=True).start()
    tmp = Path(tempfile.mkdtemp(prefix="vibe-keepalive-test-"))
    server_json = tmp / ".decomp" / "server.json"
    server_json.parent.mkdir(parents=True)
    server_json.write_text(json.dumps({"port": stall.server_address[1]}))

    proxy = vibe.VibeProxy(server_json, port=free_port())
    port = proxy.start()
    token = proxy.add("stall-app-token")

    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=8)
    conn.request("GET", "/mcp", headers={"Authorization": f"Bearer {token}", "Accept": "text/event-stream"})
    raw = read_all(conn.getresponse())
    conn.close()
    first, keep, second = raw.find(b"data: first"), raw.find(b": keepalive\n\n"), raw.find(b"data: second")
    check("SSE stall: keepalive comments appear between the events",
          first != -1 and second != -1 and first < keep < second and raw.count(b": keepalive\n\n") >= 2,
          f"n={raw.count(b': keepalive')} first={first} keep={keep} second={second} raw={raw[:80]!r}")
    noise = [ln for ln in raw.split(b"\n\n") if ln and not (ln.startswith(b":") or ln.startswith(b"data:"))]
    check("SSE stall: the comments are client-invisible (every frame is ':'-comment or data)",
          not noise, str(noise))

    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=8)
    conn.request("POST", "/mcp", b"{}", {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    raw = read_all(conn.getresponse())
    conn.close()
    check("JSON stall: the answer arrives byte-identical, no comment injected",
          raw == b'{"half": true, "rest": true}' and b": keepalive" not in raw,
          f"raw={raw!r}")

    proxy.stop()
    stall.shutdown()
    stall.server_close()

    # ---- part B: `decomp vibe --status`, the read-only re-paste (against mock_app) ----
    empty_home = Path(tempfile.mkdtemp(prefix="vibe-status-home-"))
    rc, out = call_cli(src, empty_home, "--status", timeout=30)
    check("--status with the app down: refuses like every vibe verb",
          rc == 1 and "isn't running" in out, f"rc={rc} out={out.strip()!r}")

    home = Path(tempfile.mkdtemp(prefix="vibe-status-app-"))
    mock = subprocess.Popen([sys.executable, str(HERE / "mock_app.py"), "--port", str(free_port()),
                             "--home", str(home), "--vibe-py", str(vibe_py)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ok = wait_file(home / ".decomp" / "server.json")
    check("mock app up", ok)
    if not ok:
        mock.terminate(); mock.wait()
        return finish()

    rc, out = call_cli(src, home, "--status", timeout=30)
    check("--status with no workers: says so and touches nothing",
          rc == 0 and "No Vibe workers" in out and "Server URL:" not in out,
          f"rc={rc} out={out.strip()!r}")

    rc, out = call_cli(src, home, "--no-tunnel", "--name", "Twinscout 2!", timeout=60)
    start_token = next((re.search(r"Bearer token: (\S+)", ln).group(1) for ln in out.splitlines()
                        if "Bearer token:" in ln), None)
    start_url = next((re.search(r"Server URL: (\S+)", ln).group(1) for ln in out.splitlines()
                      if "Server URL:" in ln), None)
    rc2, out2 = call_cli(src, home, "--status", timeout=30)
    status_token = next((re.search(r"Bearer token: (\S+)", ln).group(1) for ln in out2.splitlines()
                         if "Bearer token:" in ln), None)
    check("--status re-prints the worker's own URL and token, starting nothing",
          rc == 0 and rc2 == 0 and status_token == start_token
          and f"Server URL: {start_url}" in out2 and "Worker #1" in out2 and "#2" not in out2,
          f"rc={rc} rc2={rc2} start_token={start_token!r} status_token={status_token!r} out2={out2.strip()!r}")

    proxy_port = httpclient.urlsplit(start_url or "http://127.0.0.1:1/mcp").port
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode()
    conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=5)
    conn.request("POST", "/mcp", body, {"Authorization": f"Bearer {start_token}",
                                        "Content-Type": "application/json"})
    r = conn.getresponse()
    raw = r.read()
    conn.close()
    payload = json.loads(raw.decode().split("data:", 1)[1]) if r.status == 200 else {}
    check("the status-printed token still answers MCP (status is read-only)",
          r.status == 200 and payload.get("result", {}).get("serverInfo", {}).get("name") == "mock-decomp",
          f"status={r.status}")

    mock.terminate(); mock.wait()

    # ---- part C: the wiring is in the sources the installer copies ----
    vt, ct = vibe_py.read_text(encoding="utf-8"), cli_py.read_text(encoding="utf-8")
    frame_ok = 'b": keepalive\\n\\n"' in vt
    check("source wiring: the keepalive constant and the status verb are in the shipped files",
          'KEEPALIVE_S = 20.0' in vt and frame_ok
          and '.split(";", 1)[0].strip().lower() == "text/event-stream"' in vt
          and 'vibe.add_argument("--status", action="store_true"' in ct
          and 'if args.status:' in ct and "read-only" in ct,
          f"constant={'KEEPALIVE_S = 20.0' in vt} frame={frame_ok}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
