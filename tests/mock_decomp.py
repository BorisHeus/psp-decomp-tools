#!/usr/bin/env python3
"""A tiny stand-in for decompdecomp, stdlib only.

Mimics exactly what the bridge depends on:

  * writes <home>/.decomp/server.json with {"port": <this port>, "secret": ..., "pid": ...}
  * Host allowlist: only "127.0.0.1:<port>" or "localhost:<port>" (the app's
    DNS-rebinding protection)
  * refuses requests with an Origin header
  * requires Authorization: Bearer mock-project-token-123456
  * /health -> 200
  * /mcp: JSON-RPC initialize / tools/list / tools/call, streamed as SSE
  * GET /mcp: a message stream of 10 SSE events, 0.2s apart (so a proxy that
    buffers instead of streaming is exposed by the test)
  * DELETE /mcp: 200

Usage: python3 tests/mock_decomp.py [--port 6543] [--home DIR]
"""

import argparse
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = "mock-project-token-123456"

TOOLS = [
    {"name": "project_info", "description": "Info about the loaded project."},
    {"name": "claim_function", "description": "Claim a function to work on."},
    {"name": "compile_and_diff", "description": "Compile the current candidate and diff it."},
]


def sse(payload: dict) -> bytes:
    return b"data: " + json.dumps(payload).encode() + b"\n\n"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    home: Path
    token_ok: bool = True

    def log_message(self, fmt, *args):
        sys.stderr.write("mock: " + fmt % args + "\n")

    # -- helpers ----------------------------------------------------------

    def send_raw(self, status, ctype, body, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def check(self):
        """(error message or None). Order matters: Host, Origin, then auth."""
        expect = f"127.0.0.1:{self.server.server_address[1]}"
        if self.headers.get("Host") not in (expect, expect.replace("127.0.0.1", "localhost")):
            return f"Host not allowed: {self.headers.get('Host')!r}"
        if self.headers.get("Origin"):
            return "Origin header not allowed"
        auth = self.headers.get("Authorization", "")
        if not auth or not hmac_eq(auth, f"Bearer {TOKEN}"):
            return "missing or wrong bearer token"
        return None

    # -- routes ------------------------------------------------------------

    def do_GET(self):
        if self.path == "/health":
            self.send_raw(200, "application/json", b'{"status": "ok"}')
            return
        if self.path != "/mcp":
            self.send_raw(404, "application/json", b'{"error": "not found"}')
            return
        err = self.check()
        if err:
            self.send_raw(401, "application/json", json.dumps({"error": err}).encode(),
                          {"WWW-Authenticate": 'Bearer realm="mock"'})
            return
        # SSE stream: 10 events, 0.2s apart, no Content-Length (close-delimited)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        for i in range(10):
            self.wfile.write(sse({"jsonrpc": "2.0", "stream": i}))
            self.wfile.flush()
            time.sleep(0.2)

    def do_POST(self):
        if self.path != "/mcp":
            self.send_raw(404, "application/json", b'{"error": "not found"}')
            return
        err = self.check()
        if err:
            self.send_raw(401, "application/json", json.dumps({"error": err}).encode(),
                          {"WWW-Authenticate": 'Bearer realm="mock"'})
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b"{}"
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        method = req.get("method", "")

        if method == "initialize":
            result = {"protocolVersion": "2025-03-26",
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "mock-decomp", "version": "0.1"}}
            resp = sse({"jsonrpc": "2.0", "id": req.get("id"), "result": result})
            self.send_raw(200, "text/event-stream", resp,
                          {"Cache-Control": "no-cache",
                           "Mcp-Session-Id": "mock-session-123"})
            return
        elif method == "notifications/initialized":
            # notification: no response body per JSON-RPC, but MCP servers send
            # 202 Accepted on streamable HTTP
            self.send_raw(202, "application/json", b"")
            return
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            name = (req.get("params") or {}).get("name", "")
            if name == "compile_and_diff":
                result = {"content": [{"type": "text",
                                       "text": "MATCH: 100% (230/230 bytes)"}]}
            else:
                result = {"content": [{"type": "text", "text": f"called {name}"}]}
        else:
            self.send_raw(404, "application/json",
                          json.dumps({"jsonrpc": "2.0", "id": req.get("id"),
                                      "error": {"code": -32601, "message": f"unknown method {method!r}"}}).encode())
            return

        resp = sse({"jsonrpc": "2.0", "id": req.get("id"), "result": result})
        self.send_raw(200, "text/event-stream", resp,
                      {"Cache-Control": "no-cache"})

    def do_DELETE(self):
        if self.path != "/mcp":
            self.send_raw(404, "application/json", b'{"error": "not found"}')
            return
        err = self.check()
        if err:
            self.send_raw(401, "application/json", json.dumps({"error": err}).encode())
            return
        self.send_raw(200, "application/json", b'{"ok": true}')

    def do_OPTIONS(self):
        self.send_raw(405, "application/json", b'{"error": "no CORS"}')


def hmac_eq(a: str, b: str) -> bool:
    import hmac
    return hmac.compare_digest(a, b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=6543)
    ap.add_argument("--home", type=Path, default=Path("/tmp/mock-decomp-home"))
    args = ap.parse_args()

    home = args.home / ".decomp"
    home.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    Handler.home = args.home
    (home / "server.json").write_text(json.dumps(
        {"port": server.server_address[1], "secret": "s" * 32, "pid": os.getpid()}))
    sys.stderr.write(f"mock decompdecomp on http://127.0.0.1:{server.server_address[1]}\n"
                     f"server.json at {home / 'server.json'}\n")
    server.serve_forever()


if __name__ == "__main__":
    main()
