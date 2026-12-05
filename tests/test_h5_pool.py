#!/usr/bin/env python3
"""H5 (the bridge connection pool, decomp-vibe-pool.patch) tests: one banked upstream connection
per worker, checkout-pinged through the app's /health. The sketch's goal was that a worker's
calls stop costing a fresh TCP dial each — H4 made the client side persistent, H5 makes the
upstream side persistent too. Every borrow pops the worker's most recently banked connection
(LIFO: the least likely to be dead) and proves it with a /health ping BEFORE the real request is
sent, so a request is never sent twice; a banked connection whose ping fails, whose port no
longer matches server.json, or whose age exceeds POOL_IDLE_S is closed without a word and
replaced, and the caller never knew. The shelf is capped at POOL_PER_WORKER, a departing
worker's shelf is drained (its token's removal, or the bridge stopping), and the failure
semantics stay exactly today's: a failed fresh dial is still the 503 the bridge always answered.

Run:  python3 tests/test_h5_pool.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_h5_pool.py   # explicit source tree"""
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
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
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class PoolApp(BaseHTTPRequestHandler):
    """The app's shapes: HTTP/1.1 keep-alive answers (length-framed), /health for the checkout
    ping, a close-on-demand answer (X-Close), and a slow answer (X-Slow) for the parallel burst.
    setup() counts TCP connections — the pool's whole observable — and every request records
    which port served it (server.json moves must never dial the dead port again)."""
    log_message = lambda self, fmt, *a: None  # noqa: E731
    protocol_version = "HTTP/1.1"
    setup_calls = 0
    health_hits = 0
    reqs = []  # (port, command) per request: the stale-bank and move checks read it

    def setup(self):
        super().setup()
        PoolApp.setup_calls += 1  # one per TCP connection: the pool's whole observable

    def do_GET(self):
        PoolApp.reqs.append((self.server.server_address[1], "GET"))
        if self.path == "/health":
            PoolApp.health_hits += 1
            body = b'{"ok": true}'
        else:
            body = b'{"stream": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        PoolApp.reqs.append((self.server.server_address[1], "POST"))
        body_in = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.headers.get("X-Slow", "").lower() == "yes":  # the parallel burst stretches the borrow
            time.sleep(0.4)
        if self.headers.get("X-Close", "").lower() == "yes":  # the app closes its side after answering
            self.close_connection = True
        who = (self.headers.get("Authorization") or "?")[-4:]
        body = json.dumps({"answered": who, "got": len(body_in)}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def serve(handler):
    srv = ThreadingHTTPServer(("127.0.0.1", free_port()), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def main():
    src = find_src()
    print(f"patched source: {src}", flush=True)
    vibe_py = src / "decompnet" / "app" / "vibe.py"
    spec = importlib.util.spec_from_file_location("vibe_h5", vibe_py)
    vibe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vibe)

    app = serve(PoolApp)
    tmp = Path(tempfile.mkdtemp(prefix="vibe-pool-test-"))
    server_json = tmp / "server.json"
    server_json.write_text(json.dumps({"port": app.server_address[1]}))
    proxy = vibe.VibeProxy(server_json, port=free_port(), log=lambda line: None)
    port = proxy.start()
    token = proxy.add("h5-app-token")
    low_port = app.server_address[1]

    def post(payload=b"{}", extra=None, tok=None):
        hdr = {"Content-Type": "application/json", "Authorization": f"Bearer {tok or token}"}
        if extra:
            hdr.update(extra)
        conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("POST", "/mcp", payload, hdr)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        return r, raw

    def setups():
        return PoolApp.setup_calls

    # -- 1. banking: four calls, ONE upstream connection; every answer intact --
    print(".. check 1", flush=True)
    PoolApp.setup_calls = 0
    rs = [post() for _ in range(4)]
    one_conn = setups() == 1
    all_ok = all(r.status == 200 and json.loads(raw)["answered"] == "oken"
                 for r, raw in rs)
    check("banking: four calls answer on ONE upstream connection, answers intact",
          one_conn and all_ok,
          f"conns={setups()} statuses={[r.status for r, _ in rs]}")

    # -- 2. the ping rode the banked socket: /health answered per borrow, no extra connection --
    pings = PoolApp.health_hits
    check("the checkout ping rides the banked socket: no extra connection for any ping",
          pings >= 3 and setups() == 1,
          f"health_hits={pings} conns={setups()}")

    # -- 3. dead bank: the app closed its side; the borrow replaces it without the caller knowing --
    print(".. check 3", flush=True)
    post(b"{}", {"X-Close": "yes"})  # served on the banked conn; the app closes it after
    PoolApp.setup_calls = 0
    r, raw = post()
    check("dead bank recycled: the next call answers, on a fresh connection, intact",
          r.status == 200 and json.loads(raw)["answered"] == "oken" and setups() == 1,
          f"status={r.status} conns={setups()}")

    # -- 4. the recycler banked again: the call after reuses --
    before = setups()  # the recycle's one fresh dial; a reuse adds none
    r, raw = post()
    check("the recycler banked again: the call after reuses",
          r.status == 200 and setups() == before,
          f"status={r.status} conns={setups()} (before {before})")

    # -- 5. port move: the app restarts elsewhere; the bank is never dialed at the dead port --
    print(".. check 5", flush=True)
    app2 = serve(PoolApp)
    app2_port = app2.server_address[1]
    served_old_before = [rq for rq in PoolApp.reqs if rq[0] == low_port]
    server_json.write_text(json.dumps({"port": app2_port}))
    PoolApp.setup_calls = 0
    r, raw = post()
    served_old_after = [rq for rq in PoolApp.reqs if rq[0] == low_port]
    check("app moved in server.json: fresh dial, no 503, no stale bank dialed",
          r.status == 200 and setups() == 1 and served_old_after == served_old_before,
          f"status={r.status} conns={setups()} oldreqs {len(served_old_before)}->{len(served_old_after)}")

    # -- 6. the old app never sees another request: shut it down, the proxy must still answer --
    app.shutdown()
    app.server_close()
    before = setups()  # the move pass's one dial; the next call adds none
    r, raw = post()
    check("the dead old app stays dead: the bank always follows server.json",
          r.status == 200 and setups() == before,
          f"status={r.status} conns={setups()} (before {before})")

    # -- 7. failure semantics unchanged: nothing listening -> today's 503 --
    server_json.write_text(json.dumps({"port": free_port()}))  # a port with nothing on it
    r, raw = post()
    check("app down: today's 503 body",
          r.status == 503 and json.loads(raw)["error"]["code"] == 503,
          f"status={r.status} raw={raw[:80]!r}")

    # -- 8. per-worker shelves: worker B dials its own; worker A re-dials its own (the 503 pass
    #       spent its bank); each worker's second call reuses ITS OWN bank, never the other's --
    print(".. check 8", flush=True)
    server_json.write_text(json.dumps({"port": app2_port}))
    token_b = proxy.add("h5-app-token-b")
    before = setups()  # A's bank was spent by the 503 pass; both workers now dial their own
    r_b, raw_b = post(tok=token_b)   # B dials its own
    b_dialed = setups() == before + 1
    r_a, raw_a = post(tok=token)    # A re-dials its own, never B's
    a_dialed = setups() == before + 2
    r_b2, raw_b2 = post(tok=token_b)  # B reuses its own bank now
    r_a2, raw_a2 = post(tok=token)    # A reuses its own bank; neither added a connection
    check("per-worker shelves: each worker dials its own, then reuses ITS OWN bank",
          b_dialed and a_dialed and setups() == before + 2
          and all(rr.status == 200 for rr in (r_b, r_a, r_b2, r_a2))
          and json.loads(raw_b)["answered"] == "en-b" and json.loads(raw_b2)["answered"] == "en-b"
          and json.loads(raw_a)["answered"] == "oken" and json.loads(raw_a2)["answered"] == "oken",
          f"b={r_b.status},{r_b2.status} a={r_a.status},{r_a2.status} conns {before}->{setups()}")

    # -- 9. bounded shelf: a fresh worker's three parallel calls borrow three; only
    #       POOL_PER_WORKER bank back, and the next call reuses the capped bank --
    token_c = proxy.add("h5-app-token-c")
    PoolApp.setup_calls = 0
    threads = []
    for _ in range(3):
        t = threading.Thread(target=post, kwargs={"tok": token_c, "extra": {"X-Slow": "yes"}})
        t.start()
        threads.append(t)
    for t in threads:
        t.join(10)
    burst = setups()  # three borrowed in parallel, an empty shelf dialed three
    r, raw = post(tok=token_c)  # served from the bank (up to POOL_PER_WORKER kept)
    check("parallel burst borrows three, the next call reuses the capped bank",
          burst == 3 and r.status == 200 and setups() == burst,
          f"burst={burst} conns={setups()} status={r.status}")

    # -- 10. idle eviction: a banked connection past POOL_IDLE_S is closed, not pinged --
    print(".. check 10", flush=True)
    post()  # A reuses its bank: the banked timestamp is NOW, the age test starts from zero
    vibe.POOL_IDLE_S = 0.3  # the production value is 120; the age is what is under test
    PoolApp.setup_calls = 0
    time.sleep(0.5)
    r, raw = post()
    vibe.POOL_IDLE_S = 120.0
    check("idle bank evicted: a fresh dial after the idle age",
          r.status == 200 and setups() == 1,
          f"status={r.status} conns={setups()}")

    proxy.stop()

    # -- 11. wiring: the pool is in vibe.py, single-line tokens; roster unchanged, no new tools --
    print(".. check 11", flush=True)
    text = vibe_py.read_text()
    tokens = [
        'self._pool: dict[str, list[tuple]] = {}',
        'POOL_PER_WORKER = 2',
        'POOL_IDLE_S = 120.0',
        'conn = self.proxy._borrow(finger, port)',
        'self.proxy._shelve(finger, conn, port, reusable)',
        'self._drain_shelf(token[:FORENSICS_FINGER])',
        'conn.request("GET", "/health", headers={"Host": f"127.0.0.1:{port}", "Accept-Encoding": "identity"})',
        'if cand[1] != port or time.monotonic() - cand[2] > POOL_IDLE_S:',
        'if len(shelf) >= POOL_PER_WORKER:',
    ]
    missing = [t for t in tokens if t not in text]
    reuse_n = text.count('reusable = not response.will_close')
    drain_n = text.count('def _drain_shelf(')
    roster = roster_counts(src)
    check("wiring: pool tokens single-line in vibe.py, three honest-verdict lines, roster unchanged",
          not missing and reuse_n == 3 and drain_n == 1 and roster == (57, 16),  # W8's deep permuter and W10's export meter later moved both; J18's carriage adds the third verdict line
          f"missing={missing} reuse_n={reuse_n} drain_n={drain_n} roster={roster}")

    return finish()


def roster_counts(src: Path) -> tuple[int, int]:
    """HANDLERS and PATCH_GROUPS straight from the patched tree (third-party imports stubbed)."""
    sys.path.insert(0, str(Path(__file__).parent))
    import types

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
