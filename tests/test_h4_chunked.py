#!/usr/bin/env python3
"""H4 (keep-alive answers off the bridge, decomp-vibe-chunked.patch) tests: every answer framed, no
answer closes the socket. The proxy still streams SSE as it happens, but under chunked transfer
encoding — one chunk per upstream burst, P2's keepalive comments riding chunks of their own — and
every other answer is buffered just long enough to carry its TRUE Content-Length, so nothing anyone
says on either side can truncate what close-delimiting allowed (an upstream that answers close-
delimited and stalls mid-body still arrives whole). The app's own connection headers ride the answer
unstripped now, HTTP/1.1's persistent default stands, and one socket answers call after call: one
worker no longer costs the tunnel a fresh connection per tool call. Persistence cut the other way
too, so answers that never read the request body (401s, 404s, OPTIONS) drain it first — a leftover
body would prefix the next request line on the same socket and desync it. Byte-exactness of the
forwarded stream is the whole game: the suite walks the RAW WIRE chunk by chunk and asserts every
payload is exactly the burst the app wrote or exactly a ": keepalive" comment, with the terminating
zero chunk closing the stream and the socket living on.

Run:  python3 tests/test_h4_chunked.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h4_chunked.py   # explicit source tree"""
import importlib.util
import json
import os
import socket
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


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FakeApp(BaseHTTPRequestHandler):
    """The app's shapes: an SSE answer around a stall (session + keep-alive headers riding), a
    length-framed JSON 202, a close-delimited stalling JSON body, and a HEAD with no body."""
    log_message = lambda self, fmt, *a: None  # noqa: E731

    def do_GET(self):
        # close-delimited upstream SSE (the shape that stalls the tunnel): the app writes its
        # events, then CLOSES — what the proxy's stream-until-EOF loop consumes. The app's own
        # keep-alive verdict has no business on a close-delimited body, so it rides the length-
        # framed JSON answer below instead.
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("mcp-session-id", "sess-h4")
        self.end_headers()
        self.wfile.flush()
        time.sleep(0.2)
        self.wfile.write(b"data: first\n\n")
        self.wfile.flush()
        time.sleep(0.9)  # ~3x the suite's KEEPALIVE_S: the idle gap the keepalive covers
        self.wfile.write(b"data: second\n\n")
        self.wfile.flush()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.headers.get("X-Stall-Mid", "").lower() == "true":  # close-delimited, stalls mid-body
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"half": true,')
            self.wfile.flush()
            time.sleep(0.5)
            self.wfile.write(b' "rest": true}')
            self.wfile.flush()
            return
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"accepted": "202"}}).encode()
        self.send_response(202)  # a chatty JSON answer with its own Content-Length
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "keep-alive")  # the app's own verdict: unstripped now (H4)
        self.send_header("Keep-Alive", "timeout=30")
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()  # no body: what a HEAD deserves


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
    print(f"patched source: {src}", flush=True)
    vibe_py = src / "decompnet" / "app" / "vibe.py"
    spec = importlib.util.spec_from_file_location("vibe_h4", vibe_py)
    vibe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vibe)
    vibe.KEEPALIVE_S = 0.3  # the production value is 20; the shape is what is under test

    app = ThreadingHTTPServer(("127.0.0.1", free_port()), FakeApp)
    threading.Thread(target=app.serve_forever, daemon=True).start()
    tmp = Path(tempfile.mkdtemp(prefix="vibe-chunked-test-"))
    server_json = tmp / "server.json"
    server_json.write_text(json.dumps({"port": app.server_address[1]}))
    proxy = vibe.VibeProxy(server_json, port=free_port(), log=lambda line: None)
    port = proxy.start()
    token = proxy.add("h4-app-token")
    auth = {"Authorization": f"Bearer {token}"}
    ctype = {"Content-Type": "application/json"}

    # -- 1. the SSE answer, decoded: events with keepalive comments between them (P2 compat) --
    print("  .. check 1", flush=True)
    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/mcp", headers={**auth, "Accept": "text/event-stream"})
    r = conn.getresponse()
    decoded = read_all(r)
    te, cl, hc = r.getheader("Transfer-Encoding"), r.getheader("Content-Length"), r.getheader("Connection")
    body_ok = (decoded.find(b"data: first") < decoded.find(b": keepalive\n\n") < decoded.find(b"data: second")
               and decoded.count(b": keepalive\n\n") >= 1)
    frames_ok = all(part.startswith((b":", b"data:")) for part in decoded.split(b"\n\n") if part)
    check("SSE decoded: events with keepalive comments between, every frame ':' or 'data'",
          body_ok and frames_ok, f"decoded n={decoded.count(b': keepalive')} frames={frames_ok}")

    # -- 2. the SSE answer's headers per shape: chunked, unlengthed, no forced close --
    check("SSE headers: Transfer-Encoding chunked, no Content-Length, no forced close, headers ride",
          (te or "").lower() == "chunked" and cl is None and hc != "close"
          and r.getheader("mcp-session-id") == "sess-h4",
          f"te={te!r} cl={cl!r} conn={hc!r} sess={r.getheader('mcp-session-id')!r}")

    # -- 3. the raw wire: every chunk frame parsed by hand, payloads intact, terminator present --
    print("  .. check 3", flush=True)
    edge = socket.create_connection(("127.0.0.1", port), timeout=10)
    edge.sendall((f"GET /mcp HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {token}\r\n"
                  "Accept: text/event-stream\r\n\r\n").encode())
    wire = b""
    while wire.count(b"data: second") < 1 or not wire.endswith(b"0\r\n\r\n"):
        wire += edge.recv(4096)
    edge.close()
    head, _, rest = wire.partition(b"\r\n\r\n")
    payloads, pos = [], 0
    while True:  # walk every chunk: a hex length line, its payload, the CRLF
        lineend = rest.index(b"\r\n", pos)
        size = int(rest[pos:lineend], 16)
        if size == 0:
            break
        payloads.append(rest[lineend + 2:lineend + 2 + size])
        pos = lineend + 2 + size + 2
    stray = rest[pos + 5:]  # anything after the terminator's "0\r\n\r\n" is desync
    frames_pure = (all(c in (b"data: first\n\n", b"data: second\n\n") or c == b": keepalive\n\n"
                      for c in payloads)
                   and sum(c == b": keepalive\n\n" for c in payloads) >= 1
                   and len(stray) == 0)
    check("raw wire: hex-length frames, payloads exactly the app's bursts or a keepalive comment",
          frames_pure and (b"transfer-encoding: chunked" in head.lower())
          and wire.endswith(b"0\r\n\r\n") and b"content-length" not in head.lower(),
          f"payloads={payloads!r} stray={stray!r}")

    # -- 4. the JSON answer: byte-identical under its TRUE Content-Length (status riding) --
    print("  .. check 4", flush=True)
    want = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"accepted": "202"}}).encode()
    conn.request("POST", "/mcp", b"{}", {**auth, **ctype})
    r = conn.getresponse()
    raw = read_all(r)
    check("JSON 202: byte-identical body, TRUE Content-Length, no chunked framing, verdict rides",
          r.status == 202 and raw == want and r.getheader("Content-Length") == str(len(want))
          and r.getheader("Transfer-Encoding") is None
          and r.getheader("Connection") == "keep-alive"
          and r.getheader("Keep-Alive") == "timeout=30",
          f"status={r.status} raw={raw!r} cl={r.getheader('Content-Length')!r}"
          f" conn={r.getheader('Connection')!r} ka={r.getheader('Keep-Alive')!r}")

    # -- 5. keep-alive: the SAME socket answered the SSE stream and carries the JSON calls after it --
    sock = conn.sock
    conn.request("POST", "/mcp", b"{}", {**auth, **ctype})
    r2 = conn.getresponse()
    raw2 = read_all(r2)
    print("  .. stall call", flush=True)
    conn.request("POST", "/mcp", b"{}", {**auth, **ctype, "X-Stall-Mid": "true"})
    r3 = conn.getresponse()
    raw3 = read_all(r3)
    check("keep-alive: one socket carries the SSE stream and two calls after it",
          conn.sock is sock and raw2 == want and r2.status == 202,
          f"same-sock={conn.sock is sock} raw2={raw2[:32]!r}")

    # -- 6. an upstream that close-delimits and stalls mid-body still arrives WHOLE --
    check("close-delimited upstream JSON: the bridge frames the whole body, no truncation, no keepalive",
          raw3 == b'{"half": true, "rest": true}' and r3.getheader("Content-Length") == str(len(raw3))
          and b": keepalive" not in raw3,
          f"raw3={raw3!r} cl={r3.getheader('Content-Length')!r}")

    # -- 7. HEAD gets its headers (and an honest length) but never a body; the socket survives it --
    print("  .. check 7", flush=True)
    conn.request("HEAD", "/mcp", headers=auth)
    r4 = conn.getresponse()
    r4.read()
    conn.request("POST", "/mcp", b"{}", {**auth, **ctype})
    r5 = conn.getresponse()
    raw5 = read_all(r5)
    check("HEAD: answered without a body, the SAME connection still serves the next call",
          r4.status == 200 and r4.getheader("Content-Length") == "0"
          and conn.sock is sock and r5.status == 202 and raw5 == want,
          f"h={r4.status} cl={r4.getheader('Content-Length')!r} post={r5.status}")
    conn.close()

    # -- 8. the refusals keep their shape, and THEIR bodies drain: a 401's leftover request body
    #    would prefix the next request line on the persistent socket (a 501, desync) without H4's drain --
    print("  .. check 8", flush=True)
    conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("POST", "/mcp", b"{}", ctype)
    r6 = conn.getresponse()
    ref = r6.read()
    sock = conn.sock
    conn.request("OPTIONS", "*")
    r7 = conn.getresponse()
    opt = r7.read()
    check("refusals unchanged: 401 + WWW-Authenticate framed, 405 on OPTIONS after it, socket in sync",
          r6.status == 401 and json.loads(ref)["error"]["code"] == 401
          and "Bearer" in (r6.getheader("WWW-Authenticate") or "")
          and r6.getheader("Content-Length") == str(len(ref))
          and r7.status == 405 and json.loads(opt)["error"]["code"] == 405
          and conn.sock is sock,
          f"401={r6.status} 405={r7.status} sock-same={conn.sock is sock}")
    conn.close()

    proxy.stop()
    app.shutdown()
    app.server_close()

    # -- 9. wiring: the shapes in the source, the roster and the strip contract --
    print("  .. check 9", flush=True)
    vt = vibe_py.read_text(encoding="utf-8")
    roster = roster_counts(src)
    sse_gate = '.split(";", 1)[0].strip().lower() == "text/event-stream"' in vt
    strip_line = [ln for ln in vt.splitlines() if ln.startswith("STRIP_RESPONSE")][0]
    check("wiring: chunked writer + true length + unstripped verdicts + the drain; roster unchanged",
          'self.send_header("Transfer-Encoding", "chunked")' in vt
          and 'self.send_header("Content-Length", str(len(payload)))' in vt
          and 'b"%x\\r\\n%s\\r\\n"' in vt and 'b"0\\r\\n\\r\\n"' in vt
          and 'self._write_chunk(b": keepalive\\n\\n")' in vt
          and 'def drain_request(self) -> None:' in vt
          and 'self.drain_request()  # a persistent socket cannot carry leftover request bytes' in vt
          and 'self.request_body_done = False  # one request, one body' in vt
          and sse_gate and 'protocol_version = "HTTP/1.1"' in vt
          and '"connection"' not in strip_line and '"keep-alive"' not in strip_line
          and not any(ln.strip() == 'self.send_header("Connection", "close")' for ln in vt.splitlines())
          and roster == (57, 16),  # W8's deep permuter and W10's export meter later moved both
          f"roster={roster} strip={strip_line.strip()!r}")

    return finish()


def roster_counts(src: Path) -> tuple[int, int]:
    """HANDLERS and PATCH_GROUPS straight from the patched tree (third-party imports stubbed)."""
    sys.path.insert(0, str(Path(__file__).parent))
    import _stubs  # noqa: F401  (capstone/elftools/rabbitizer/httpx before decompnet imports)
    for name, attrs in (("mcp", {"server": None}), ("mcp.server", {"mcpserver": None}),
                        ("mcp.server.mcpserver", {"Context": object, "MCPServer": object}),
                        ("mcp.server.mcpserver.exceptions", {"ToolError": RuntimeError}),
                        ("anyio", {})):
        mod = types.ModuleType(name)
        for k, v in attrs.items():
            setattr(mod, k, v)
        sys.modules.setdefault(name, mod)
    sys.path.insert(0, str(src))
    from decompnet.app import patchset, tools  # noqa: E402
    return len(tools.HANDLERS), len(patchset.PATCH_GROUPS)


def finish():
    print(f"\n{PASS} passed, {FAIL} failed", flush=True)
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
