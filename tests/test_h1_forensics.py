#!/usr/bin/env python3
"""Loopback test for the forensics patch (decomp-vibe-forensics.patch): the bridge's evidence channel.

Every /mcp pass leaves one line in the app's own log: method, worker (a six-character finger,
never the token), what the pass cost the fleet (first byte, stream duration, bytes, keepalives).
Falures always log — the app down, an invalid token, a reset mid-stream — while healthy passes
share a token bucket per worker (FORENSICS_PER_MIN a minute), and a line that gets in after the
bucket swallowed some says so. Nothing prints: `decomp vibe`'s console stays as quiet as before.

Everything here is loopback (stalling fake upstreams + the real proxy); no internet.

Run:  python3 tests/test_h1_forensics.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h1_forensics.py   # explicit source tree
"""
import contextlib
import importlib.util
import io
import json
import logging
import os
import re
import socket
import sys
import tempfile
import time
from http import client as httpclient
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

FINGER = 6  # what a worker is called in the log: FORENSICS_FINGER characters, not the token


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


def read_all(r):
    raw = b""
    while True:
        data = r.read1(4096)
        if not data:
            break
        raw += data
    return raw


class Cap(logging.Handler):
    """Every line the bridge writes to the app's logger, captured without touching its file."""

    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class SseStall(BaseHTTPRequestHandler):
    """A fake app: an SSE answer with a long stall (the keepalive gap), then a burst too big for
    any client's socket buffer (so the proxy's write fails once the client is gone)."""

    log_message = lambda self, fmt, *a: None  # noqa: E731

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b"data: first\n\n")
        self.wfile.flush()
        time.sleep(0.6)  # ~3x the test's KEEPALIVE_S: two keepalives should ride the stream
        self.wfile.write(b"data: second\n\n")
        self.wfile.flush()
        self.wfile.write(b"data: flood\n\n" * 20000)  # ~500 KB: a gone client cannot absorb this
        self.wfile.flush()


class FastJson(BaseHTTPRequestHandler):
    """A fake app whose answers are instant: for the burst that must thin out."""

    log_message = lambda self, fmt, *a: None  # noqa: E731

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok": true}')


def main():
    src = find_src()
    vibe_py = src / "decompnet" / "app" / "vibe.py"
    print(f"patched source: {src}")

    spec = importlib.util.spec_from_file_location("vibe", vibe_py)
    vibe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vibe)
    vibe.KEEPALIVE_S = 0.2  # the production value is 20; the shape is what is under test

    logger = logging.getLogger("decompdecomp")
    logger.setLevel(logging.INFO)  # what support.file_log does in the running app
    cap = Cap()
    logger.addHandler(cap)

    tmp = Path(tempfile.mkdtemp(prefix="vibe-forensics-test-"))
    server_json = tmp / ".decomp" / "server.json"
    server_json.parent.mkdir()

    stall = ThreadingHTTPServer(("127.0.0.1", free_port()), SseStall)
    fast = ThreadingHTTPServer(("127.0.0.1", free_port()), FastJson)
    import threading
    for srv in (stall, fast):
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    # ---- part A: a pass's own line, its fields, and the quiet console ----
    server_json.write_text(json.dumps({"port": stall.server_address[1]}))
    proxy = vibe.VibeProxy(server_json, port=free_port(), log=lambda line: None)
    proxy_port = proxy.start()
    token = proxy.add("app-token")
    finger = token[:FINGER]

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}).encode()
        conn = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=15)
        conn.request("POST", "/mcp", body, {"Authorization": f"Bearer {token}",
                                           "Accept": "text/event-stream",
                                           "Content-Type": "application/json"})
        response = conn.getresponse()
        first = read_all(response)
        conn.close()
    seen = first.count(b": keepalive")
    line = next((ln for ln in cap.lines if "POST" in ln and finger in ln), "")
    fields = ("connect ok" in line and "first byte" in line and "stream" in line
              and re.search(r"\d+ bytes", line) and "keepalives" in line)
    check("a pass leaves one line: method, worker finger, first byte, stream, bytes, keepalives",
          bool(fields) and seen >= 1,
          f"line={line!r} keepalives_seen={seen}")
    check("the keepalive count rides the line (what the watchdog sent is what it says)",
          bool(re.search(r"(\d+) keepalives", line))
          and abs(int(re.search(r"(\d+) keepalives", line).group(1)) - seen) <= 1
          and int(re.search(r"(\d+) keepalives", line).group(1)) >= 1, f"line={line!r} seen={seen}")
    check("the token never reaches the log (the finger is a name, not a secret)",
          not any(token in ln for ln in cap.lines), f"finger={finger!r}")
    check("the console stays silent (forensics go to the app's log, not stdout)",
          out.getvalue() == "", f"stdout={out.getvalue()!r}")

    # ---- part B: the bucket, the swallowed count, and the failures that bypass it ----
    server_json.write_text(json.dumps({"port": fast.server_address[1]}))
    before = sum(1 for ln in cap.lines if "GET" in ln and finger in ln)
    with contextlib.redirect_stdout(io.StringIO()):
        for _ in range(30):
            c = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=15)
            c.request("GET", "/mcp", headers={"Authorization": f"Bearer {token}"})
            c.getresponse().read()
            c.close()
    admitted = sum(1 for ln in cap.lines if "GET" in ln and finger in ln) - before
    check("a burst of thirty admits at most the bucket (FORENSICS_PER_MIN plus refills)",
          1 <= admitted <= 12 < 30, f"admitted={admitted}")
    time.sleep(6.2)  # past one refill window (60 / FORENSICS_PER_MIN): the next line gets in
    with contextlib.redirect_stdout(io.StringIO()):
        c = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=15)
        c.request("GET", "/mcp", headers={"Authorization": f"Bearer {token}"})
        c.getresponse().read()
        c.close()
    after = [ln for ln in cap.lines if "GET" in ln and finger in ln][-1]
    check("the next admitted line says how many the bucket swallowed",
          "lines suppressed" in after and bool(re.search(r"\(\d+ lines suppressed\)", after)), f"line={after!r}")

    # failures log no matter how empty the bucket is
    server_json.write_text(json.dumps({"port": free_port()}))  # a port nothing answers on
    with contextlib.redirect_stdout(io.StringIO()):
        c = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=15)
        c.request("GET", "/mcp", headers={"Authorization": f"Bearer {token}"})
        status_dead = c.getresponse().status
        c.close()
        c = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=15)
        c.request("GET", "/mcp", headers={"Authorization": "Bearer not-this-token"})
        status_bad = c.getresponse().status
        c.close()
    server_json.unlink()  # the app itself down
    with contextlib.redirect_stdout(io.StringIO()):
        c = httpclient.HTTPConnection("127.0.0.1", proxy_port, timeout=15)
        c.request("GET", "/mcp", headers={"Authorization": f"Bearer {token}"})
        status_gone = c.getresponse().status
        c.close()
    dead = any("upstream connect failed" in ln and "(503" in ln for ln in cap.lines)
    bad = any("invalid or missing token (401)" in ln for ln in cap.lines)
    gone = any("no port in server.json (503)" in ln for ln in cap.lines)
    check("failures always log: dead upstream, invalid token, the app down (503/401/503)",
          dead and bad and gone and (status_dead, status_bad, status_gone) == (503, 401, 503),
          f"dead={dead} bad={bad} gone={gone} statuses={(status_dead, status_bad, status_gone)}")

    # ---- part C: a client gone mid-stream leaves its failure line too ----
    server_json.write_text(json.dumps({"port": stall.server_address[1]}))
    cap.lines.clear()
    with contextlib.redirect_stdout(io.StringIO()):
        edge = socket.create_connection(("127.0.0.1", proxy_port), timeout=5)
        edge.sendall((f"POST /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {token}\r\n"
                      "Accept: text/event-stream\r\nContent-Type: application/json\r\n"
                      "Content-Length: 2\r\n\r\n{}").encode())
        head = b""
        while b"data: first" not in head:  # the first event, then the client walks away
            head += edge.recv(256)
        # the edge's way of dropping a connection is a hard reset, not a graceful goodbye
        import struct
        edge.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        edge.close()  # mid-stream: the stall's remaining events and the flood are all still coming
    deadline = time.monotonic() + 10
    reset_line = ""
    while time.monotonic() < deadline and not reset_line:
        reset_line = next((ln for ln in cap.lines if "reset mid-stream" in ln), "")
        time.sleep(0.1)
    check("a reset mid-stream (the flood past a gone client) gets its failure line with a full bucket",
          bool(reset_line) and "bytes out" in reset_line and bool(re.search(r"\d+ bytes out", reset_line)),
          f"line={reset_line!r}")

    proxy.stop()
    stall.shutdown(); stall.server_close()
    fast.shutdown(); fast.server_close()
    logger.removeHandler(cap)

    # ---- part D: the wiring is in the source the installer copies ----
    vt = vibe_py.read_text(encoding="utf-8")
    check("source wiring: the bucket, the finger and the probe are in the shipped file",
          "FORENSICS_PER_MIN = 10.0" in vt and "FORENSICS_FINGER = 6" in vt
          and "def _admit" in vt and "def _probe" in vt
          and 'logging.getLogger("decompdecomp")' in vt and "vibe bridge %s" in vt
          and "lines suppressed" in vt and "first byte" in vt,
          f"admit={'def _admit' in vt} probe={'def _probe' in vt}")

    return finish()


def finish():
    print(f"\n{PASS} passed, {FAIL} failed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
