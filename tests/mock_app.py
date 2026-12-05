#!/usr/bin/env python3
"""A stand-in for the running decompdecomp app, for testing the real `decomp vibe` command.

Serves exactly what cli.vibe_cmd touches, with the app's own guards:

  * GET  /health          -> {"app": "decomp-wtf", "version": ...}   (what cli._alive checks)
  * GET  /api/projects    -> the project list (guarded: window secret in the User-Agent, X-Decomp: 1)
  * POST /api/manual-mcp  -> {"action": "create", "slug": ...} -> the connection + its token
  * GET/POST /api/vibe    -> the Vibe bridge (thin-client flow): every start adds one worker (its
                             own bearer token) to a real VibeProxy (loaded from --vibe-py); stop
                             with {id} removes one worker, stop without ends the whole bridge
  * /mcp: JSON-RPC initialize / tools/list with Bearer <app token>, like the app's MCP endpoint

Writes {port, secret, pid} to <home>/.decomp/server.json, as the app does. With --vibe-py, the
bridge it fakes is the real one: only the tunnel is left out (this mock never touches the internet).
"""
import argparse
import importlib.util
import json
import os
import re
import secrets as pysecrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

APP_TOKEN = "app-token-abc123"
SECRET = pysecrets.token_urlsafe(24)
PROJECTS = [{"slug": "tag-force-2", "title": "Yu-Gi-Oh! Tag Force 2"}]
VIBE = {"proxy": None, "module": None, "workers": {}, "ids": 0, "server_json": None}


def load_vibe(path):
    spec = importlib.util.spec_from_file_location("vibe_module", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    VIBE["module"] = module


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    port: int

    def log_message(self, fmt, *args):
        pass

    def send_json(self, status, payload, extra=None):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def guard(self, write=False):
        if self.headers.get("Host") not in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            return f"bad host {self.headers.get('Host')!r}"
        if not self.headers.get("User-Agent", "").endswith(SECRET):
            return "not the app's own window"
        if write and self.headers.get("X-Decomp") != "1":
            return "missing header"
        return None

    def vibe_state(self):
        proxy = VIBE["proxy"]
        if proxy is None:
            return {"running": False, "workers": []}
        url = proxy.url()
        return {"running": True, "url": url, "local": url, "public": False, "instructions": "",
                "workers": [{"id": w["id"], "slug": w["slug"], "connection": w["id"],
                             "name": w.get("name") or "", "token": t}
                            for t, w in VIBE["workers"].items()]}

    def vibe_status(self):
        self.send_json(200, self.vibe_state())

    def do_GET(self):
        if self.path == "/health":
            self.send_json(200, {"app": "decomp-wtf", "version": "9.9.9-mock"})
            return
        if self.path == "/api/projects":
            if (bad := self.guard()):
                self.send_json(403, {"error": bad})
                return
            self.send_json(200, {"projects": PROJECTS})
            return
        if self.path.split("?")[0] == "/api/vibe":
            if (bad := self.guard()):
                self.send_json(403, {"error": bad})
                return
            self.vibe_status()
            return
        if self.path.split("?")[0] == "/mcp":
            self.mcp("GET")
            return
        self.send_json(404, {"error": "not found"})

    def do_POST(self):
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        data = json.loads(self.rfile.read(length) or b"{}")
        if path == "/api/vibe":
            if (bad := self.guard(write=True)):
                self.send_json(403, {"error": bad})
                return
            if data.get("action") == "stop":
                if data.get("id") is None:  # all of them, the bridge with them
                    if VIBE["proxy"] is not None:
                        VIBE["proxy"].stop()
                        VIBE["proxy"], VIBE["workers"] = None, {}
                    self.send_json(200, self.vibe_state())
                    return
                token = next((t for t, w in VIBE["workers"].items() if w["id"] == data["id"]), None)
                if token is None:
                    self.send_json(400, {"error": "That worker no longer exists. Refresh the bridge."})
                    return
                del VIBE["workers"][token]
                VIBE["proxy"].remove(token)
                if not VIBE["workers"]:  # the last one out closes the bridge
                    VIBE["proxy"].stop()
                    VIBE["proxy"] = None
                self.send_json(200, self.vibe_state())
                return
            if data.get("action") != "start":
                self.send_json(400, {"error": "choose start or stop"})
                return
            if VIBE["module"] is None:
                self.send_json(500, {"error": "mock app started without --vibe-py"})
                return
            if data.get("slug") not in {p["slug"] for p in PROJECTS}:
                self.send_json(400, {"error": "choose a project"})
                return
            # like routes/state.py: a fresh manual MCP connection whose token the proxy injects
            if VIBE["proxy"] is None:
                VIBE["proxy"] = VIBE["module"].VibeProxy(VIBE["server_json"],
                                                         port=int(data.get("port") or 7790), log=lambda line: None)
                VIBE["proxy"].start()
            VIBE["ids"] += 1
            token = VIBE["proxy"].add(APP_TOKEN)
            # the label, sanitized the way the real manual_mcp.create does (routes/state.py passes its name)
            label = re.sub(r"[^A-Za-z0-9-_.]+", '-', str(data.get("name") or "")).strip('-.')[:40]
            VIBE["workers"][token] = {"id": VIBE["ids"], "slug": data["slug"], "name": label}
            state = self.vibe_state()
            state["worker"] = next(w for w in state["workers"] if w["token"] == token)
            self.send_json(200, state)
            return
        if path == "/api/manual-mcp":
            if (bad := self.guard(write=True)):
                self.send_json(403, {"error": bad})
                return
            if data.get("action") == "create" and data.get("slug") in {p["slug"] for p in PROJECTS}:
                self.send_json(200, {"id": 7, "name": "manual-abc", "slug": data["slug"],
                                     "token": APP_TOKEN, "url": f"http://127.0.0.1:{self.port}/mcp",
                                     "instructions": ""})
            else:
                self.send_json(400, {"error": "choose a project"})
            return
        if path == "/mcp":
            self.mcp("POST", data)
            return
        self.send_json(404, {"error": "not found"})

    def mcp(self, method, data=None):
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {APP_TOKEN}":
            self.send_json(401, {"error": "bad token"}, {"WWW-Authenticate": 'Bearer realm="mock"'})
            return
        if method == "POST":
            if data.get("method") == "initialize":
                result = {"serverInfo": {"name": "mock-decomp", "version": "9.9.9"}}
            elif data.get("method") == "tools/list":
                result = {"tools": [{"name": "project_info"}, {"name": "compile_and_diff"}]}
            else:
                result = {}
            payload = json.dumps({"jsonrpc": "2.0", "id": data.get("id"), "result": result}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(payload) + 6))
            self.send_header("Mcp-Session-Id", "mock-session-1")
            self.end_headers()
            self.wfile.write(b"data: " + payload + b"\n\n")
        else:
            self.send_json(200, {"ok": True})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--home", type=Path, required=True)
    ap.add_argument("--vibe-py", type=Path, default=None,
                    help="the patched src/decompnet/app/vibe.py: enables the /api/vibe bridge (loopback only)")
    args = ap.parse_args()
    if args.vibe_py:
        load_vibe(args.vibe_py)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    Handler.port = server.server_address[1]
    decomp = args.home / ".decomp"
    decomp.mkdir(parents=True, exist_ok=True)
    VIBE["server_json"] = decomp / "server.json"
    VIBE["server_json"].write_text(json.dumps(
        {"port": Handler.port, "secret": SECRET, "pid": os.getpid()}))
    print(f"mock app on :{Handler.port}, home {args.home}", file=sys.stderr)
    server.serve_forever()


if __name__ == "__main__":
    main()
