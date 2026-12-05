#!/usr/bin/env python3
"""Loopback test for the carriage patch (decomp-vibe-carriage.patch): the slow answer rides home.

The evidence was Boris's live tunnel (2026-11-22): `POST /mcp` to the quick tunnel answered
nothing for 25+ s, the edge gave a 502 ("origin returned an invalid or incomplete response"),
and the tunnel then went dark (CF 530, Error 1033). The bridge's own forensic log named the
class: the proxy buffered the app's whole answer (`response.read()`) before a byte reached the
client, and a compile that runs minutes meant the edge saw a silent origin until it stopped
believing, while a wedged upstream hung the client forever with no ceiling. The patch answers
with the carriage and its ten upgrades:

  * the carriage: the client's answer OPENS when the eager window (2 s) lapses — 200, an
    event-stream, a keepalive watchdog — and the app's late answer rides home as one MCP
    message frame (an upstream SSE answer streams through raw). CF never learns the app was slow
  * the stuck ceiling: a silent upstream past STUCK_S (900 s) answers instead of hanging; carried
    or plain, the wedge is named as an honest error frame / 504, retriable
  * the wedge is visible: inflight counts and the oldest pass's age ride /healthz, the root page
    and status() (`decomp vibe --status` prints them) — a wedged app shows up as a number
    climbing, instead of as a tunnel that went dark with nothing said
  * the named tunnel: `decomp vibe --cf-token TOKEN` stores a Cloudflare named-tunnel token, and
    the bridge serves the stable dashboard address forever after (no re-pastes, rotations included)
  * the verified rotation: a reopened tunnel is pinged before its rotation is announced
  * the silent miss named: a resurrection hook that raises logs instead of passing silently
  * the knobs' home: eager / stuck / keepalive / cf_token — env first, then settings.json, the
    module constants as floors, exactly as H10's contract reads

Plus the honest loopback promise: everything here runs against the real VibeSession, the real
proxy and a fake upstream with honest timing — no cloudflared, no Cloudflare edge, no internet.
The live edge's 502/530 behaviour is diagnosed and answered by design; only Boris's next live
run can prove the carriage to the edge itself, and the same is said in the README.

Run:  python3 tests/test_j18_carriage.py
      DECOMP_SRC=path/to/patched/src python3 tests/test_j18_carriage.py   # explicit source tree
"""
import json
import logging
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
APP_TOKEN = "mock-project-token-123456"
PASS, FAIL = 0, 0

# the fake upstream's behaviour, swapped per check (echo | never | hold | sse | truncate)
MODE = {"mode": "echo", "delay": 0.0}
NEVER_S = 3.0  # the wedge a "never" answer sleeps for: longer than every ceiling in this file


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


class SlowApp(BaseHTTPRequestHandler):
    """A fake upstream with honest timing: instant, slow-but-answered, wedged (never), SSE or a
    mid-answer death. GET /health ALWAYS answers instantly — the pool's ping and healthz depend
    on it, and a wedge upstream still owes its health pings (the flake this guard was born from)."""
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.path.split("?", 1)[0] == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")
            return
        self._wedge()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self._wedge()

    def _wedge(self):
        try:
            if MODE["mode"] == "never":
                time.sleep(NEVER_S)
                return
            if MODE.get("delay"):
                time.sleep(MODE["delay"])
            if MODE["mode"] == "sse":
                body = b"data: sse-one\n\ndata: sse-two\n\n"  # SSE with NO event: lines — a raw
                # pass-through survives byte-for-byte, a reframe would add "event: message"
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if MODE["mode"] == "truncate":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", "200")
                self.end_headers()
                self.wfile.write(b"x" * 10)  # 10 of the promised 200 bytes, then it dies
                self.close_connection = True
                return
            body = json.dumps({"echo": self.headers.get("Authorization", "")}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass  # the client had moved on (the ceiling fired first): that is the point

    def log_message(self, fmt, *args):
        pass


class FakeTunnel:
    """A quick tunnel's honest shape (j15's): a minted URL and a proc whose poll() flips with
    `dead` — which is how the watchdog's tick stays honest here, without the internet."""
    def __init__(self, port):
        self.port, self.stopped, self.dead = port, False, False
        self.url = f"https://fake-{port}.trycloudflare.com"
        self.proc = types.SimpleNamespace(poll=lambda: 0 if self.dead else None)

    def start(self, log=None):
        return self

    def stop(self):
        self.stopped = True


class LogSink(logging.Handler):
    """Every forensic line the bridge leaves in decompdecomp's log, captured for the checks."""
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


def logs_wait(sink, needle, timeout=2.0):
    """Poll the log instead of sleeping a fixed gap: the watcher's thread writes when it writes."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if any(needle in line for line in sink.lines):
            return True
        time.sleep(0.02)
    return False


def flights_wait(proxy, timeout=2.0):
    """The flight list drains after the last byte of the answer: poll, never sleep a fixed gap."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proxy.flights() == (0, 0.0):
            return True
        time.sleep(0.02)
    return False


def post(url, token, accept="text/event-stream", timeout=10):
    """One POST /mcp through the bridge: (status, headers, body, seconds until its headers)."""
    conn = httpclient.HTTPConnection("127.0.0.1", httpclient.urlsplit(url).port, timeout=timeout)
    try:
        t0 = time.monotonic()
        conn.request("POST", "/mcp", b"{}",
                     {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                      "Accept": accept})
        r = conn.getresponse()
        t_hdr = time.monotonic() - t0
        headers = {k.lower(): v for k, v in r.getheaders()}
        return r.status, headers, r.read(), t_hdr
    finally:
        conn.close()


def get(url, token, path="/mcp", timeout=10):
    conn = httpclient.HTTPConnection("127.0.0.1", httpclient.urlsplit(url).port, timeout=timeout)
    try:
        conn.request("GET", path, headers={"Authorization": f"Bearer {token}"} if token else {})
        r = conn.getresponse()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    finally:
        conn.close()


def main():
    for name in ("DECOMP_VIBE_EAGER", "DECOMP_VIBE_STUCK", "DECOMP_VIBE_KEEPALIVE",
                 "DECOMP_VIBE_CF_TOKEN", "DECOMP_VIBE_FORENSICS"):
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
    # collab imports starlette (never installed in loopback): the quick-tunnel stub is its honest
    # shape — the named tunnel needs nothing from it until start(), which no check ever calls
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
    from decompnet.app import patchset, tools, vibe  # noqa: E402
    print(f"patched source: {src}", flush=True)

    # the floors stand in the source (the badge these pins ride); the suite moves the module
    # constants after reading them, so every later bridge runs on fast, honest windows
    orig_eager, orig_stuck, orig_keepalive = vibe.EAGER_S, vibe.STUCK_S, vibe.KEEPALIVE_S
    vibe.EAGER_S, vibe.STUCK_S, vibe.KEEPALIVE_S, vibe.WATCH_S = 0.25, 0.6, 0.12, 0.15

    sink = LogSink()
    logger = logging.getLogger("decompdecomp")
    logger.addHandler(sink)
    logger.setLevel(logging.INFO)  # the bridge logs INFO; the app process's file_log usually does

    class Session(vibe.VibeSession):
        """The real session, the real proxy — only the tunnel is faked (never the internet)."""
        def __init__(self, server_json, log=None):
            super().__init__(server_json, log=log or (lambda line: None))
            self.tunnels = []

        def open_tunnel(self, port, log):
            t = FakeTunnel(port)
            self.tunnels.append(t)
            return t

    # -- 1. the knobs' home: floors, settings, env — in that order -----------------------
    home = Path(tempfile.mkdtemp(prefix="j18-knobs-"))
    (home / "server.json").write_text(json.dumps({"port": 1}))
    p_none = vibe.VibeProxy(home / "server.json")  # no settings.json: neither home speaks
    home2 = Path(tempfile.mkdtemp(prefix="j18-knobs-"))
    (home2 / "server.json").write_text(json.dumps({"port": 1}))
    (home2 / "settings.json").write_text(json.dumps({"eager": 0.5, "stuck": 30, "keepalive": 5}))
    p_set = vibe.VibeProxy(home2 / "server.json")  # the settings home speaks
    home3 = Path(tempfile.mkdtemp(prefix="j18-knobs-"))
    (home3 / "server.json").write_text(json.dumps({"port": 1}))
    (home3 / "settings.json").write_text(json.dumps({"eager": 0.5, "stuck": 30, "keepalive": 5}))
    os.environ["DECOMP_VIBE_EAGER"] = "0.75"
    p_env = vibe.VibeProxy(home3 / "server.json")  # the env var outranks the settings home
    os.environ.pop("DECOMP_VIBE_EAGER", None)
    check("the knob home: the module floors are J18's (2.0 s eager, 900 s stuck, 20 s keepalive); "
          "left alone they stand (here: moved, for fast windows); settings.json outrank them; "
          "the env var outranks both",
          orig_eager == 2.0 and orig_stuck == 900.0 and orig_keepalive == 20.0
          and p_none.eager == 0.25 and p_none.stuck == 0.6 and p_none.keepalive == 0.12
          and p_set.eager == 0.5 and p_set.stuck == 30 and p_set.keepalive == 5
          and p_env.eager == 0.75 and p_env.stuck == 30,
          f"orig={orig_eager}/{orig_stuck}/{orig_keepalive} "
          f"none: {p_none.eager}/{p_none.stuck}/{p_none.keepalive} "
          f"set: {p_set.eager}/{p_set.stuck}/{p_set.keepalive} env: {p_env.eager}/{p_env.stuck}")

    # -- the shared fake upstream ---------------------------------------------------------
    app = ThreadingHTTPServer(("127.0.0.1", 0), SlowApp)
    threading.Thread(target=app.serve_forever, daemon=True).start()

    def fresh_home(settings=None):
        h = Path(tempfile.mkdtemp(prefix="j18-carriage-"))
        (h / "server.json").write_text(json.dumps({"port": app.server_address[1]}))
        if settings is not None:
            (h / "settings.json").write_text(json.dumps(settings))
        return h

    # -- 2. the named tunnel comes from the home (open_tunnel is REAL here) --------------
    s2 = vibe.VibeSession(fresh_home({"cf_token": "tok-named-9"}) / "server.json")
    t_named = s2.open_tunnel(0, lambda line: None)
    os.environ["DECOMP_VIBE_CF_TOKEN"] = "tok-env-1"
    t_env = s2.open_tunnel(0, lambda line: None)
    os.environ.pop("DECOMP_VIBE_CF_TOKEN", None)
    s2b = vibe.VibeSession(fresh_home(settings={}) / "server.json")
    t_quick = s2b.open_tunnel(0, lambda line: None)
    check("the named tunnel: a stored cf_token (or DECOMP_VIBE_CF_TOKEN, which outranks it) opens "
          "NamedTunnel; an empty home keeps the quick tunnel (the free bridge never leaves)",
          isinstance(t_named, vibe.NamedTunnel) and t_named.token == "tok-named-9"
          and getattr(t_named, "named", False) is True
          and isinstance(t_env, vibe.NamedTunnel) and t_env.token == "tok-env-1"
          and not isinstance(t_quick, vibe.NamedTunnel),
          f"named={type(t_named).__name__}/{getattr(t_named, 'token', '?')} "
          f"env={type(t_env).__name__}/{getattr(t_env, 'token', '?')} "
          f"quick={type(t_quick).__name__}")

    # -- the shared bridge (real proxy, real three-click wiring; the tunnel stays faked) --
    s3 = Session(fresh_home() / "server.json")
    st3 = s3.add_worker(APP_TOKEN, "tf2", 42, port=0, tunnel=False)
    tok3, url3 = st3["workers"][0]["token"], st3["local"]
    MODE["mode"], MODE["delay"] = "echo", 0.0

    # -- 3. an instant answer rides exactly as before ------------------------------------
    s, h, body, t = post(url3, tok3, accept="text/event-stream")
    check("an instant answer rides exactly as before: 200, application/json, no framing added",
          s == 200 and h.get("content-type") == "application/json"
          and "transfer-encoding" not in h and t < 0.5
          and b"event: message" not in body and json.loads(body)["echo"] == f"Bearer {APP_TOKEN}",
          f"status={s} ctype={h.get('content-type')} t={t:.2f}")

    # -- 4. the carriage: a slow answer rides home as one frame -------------------------
    MODE["mode"], MODE["delay"] = "hold", 0.8
    s, h, body, t = post(url3, tok3, accept="text/event-stream")
    check("the carriage: headers open at the eager window (< 0.7 s, not at the app's 0.8 s), an "
          "event-stream, keepalives held the edge, one message frame carries the echo",
          s == 200 and h.get("content-type") == "text/event-stream"
          and h.get("transfer-encoding") == "chunked" and 0.1 <= t < 0.7
          and body.count(b"event: message\ndata: ") == 1
          and body.count(b": keepalive") >= 1
          and json.loads(body[body.index(b"data: ") + 6:].strip())["echo"] == f"Bearer {APP_TOKEN}",
          f"status={s} t={t:.2f} frames={body.count(b'event: message')} "
          f"keepalives={body.count(b': keepalive')}")

    # -- 5. an upstream SSE answer streams through raw ----------------------------------
    MODE["mode"], MODE["delay"] = "sse", 0.4
    s, h, body, t = post(url3, tok3, accept="text/event-stream")
    check("an upstream event-stream streams through RAW: no reframe (no event: written by the "
          "bridge), every upstream byte exact, keepalives riding alongside",
          s == 200 and h.get("content-type") == "text/event-stream"
          and b"event:" not in body and b"data: sse-one\n\ndata: sse-two" in body
          and body.count(b": keepalive") >= 1,
          f"status={s} reframed={b'event:' in body} raw={b'data: sse-one' in body}")

    # -- 6. the carriage's forensic line, and the flight list ---------------------------
    MODE["mode"], MODE["delay"] = "echo", 0.0
    carried_lines = [ln for ln in sink.lines if "carried: upstream status 200" in ln]
    check("the carriage leaves its forensic line (carried: upstream status ... keepalives) and the "
          "flight list drains after every answer",
          len(carried_lines) >= 2 and all("keepalives" in ln for ln in carried_lines)
          and flights_wait(s3._proxy),
          f"carried_lines={len(carried_lines)} flights={s3._proxy.flights()}")

    # -- 7. a json-only client never hangs past the ceiling ------------------------------
    MODE["mode"], MODE["delay"] = "hold", 0.8
    s, h, body, _ = post(url3, tok3, accept="application/json", timeout=8)
    check("a json-only client (no event-stream Accept) never hangs: the stuck ceiling answers a "
          "504 that names the wedge, and the pass is retriable",
          s == 504 and b"has not started answering" in body
          and logs_wait(sink, "stuck pass (504 after") and flights_wait(s3._proxy),
          f"status={s} body={body[:60]!r}")

    # -- 8. the 504 pool verdict: nothing dead re-banks ----------------------------------
    MODE["mode"], MODE["delay"] = "echo", 0.0
    s, _, body, _ = post(url3, tok3, accept="application/json")  # a healthy pass banks a connection
    finger = tok3[:vibe.FORENSICS_FINGER]
    deadline = time.monotonic() + 2.0  # banking races the client's own read(): poll, never assume
    while time.monotonic() < deadline and len(s3._proxy._pool.get(finger, [])) < 1:
        time.sleep(0.02)
    banked = len(s3._proxy._pool.get(finger, []))
    MODE["mode"], MODE["delay"] = "never", 0.0
    s, _, body, _ = post(url3, tok3, accept="application/json", timeout=8)  # the wedge fires 504
    check("the wedge's 504 drains the bank: one healthy connection banked first, the wedge fired, "
          "and the shelf came back empty",
          banked >= 1 and s == 504 and len(s3._proxy._pool.get(finger, [])) == 0
          and flights_wait(s3._proxy) and json.loads(body)["error"]["code"] == 504,
          f"banked={banked} status={s} left={len(s3._proxy._pool.get(finger, []))}")
    MODE["mode"], MODE["delay"] = "echo", 0.0

    # -- 9. carried and wedged: the honest error frame -----------------------------------
    MODE["mode"], MODE["delay"] = "hold", 2.5
    s, h, body, t = post(url3, tok3, accept="text/event-stream", timeout=8)
    frame = body[body.index(b"data: ") + 6:].strip()
    err = json.loads(frame)["error"] if frame else {}
    check("carried and wedged: 200 at the eager window, keepalives held the edge, then the honest "
          "-32001 frame names the wedge and says retry",
          s == 200 and t < 0.7 and body.count(b": keepalive") >= 1
          and err.get("code") == -32001 and "wedge is named" in err.get("message", "")
          and logs_wait(sink, "carriage stuck") and flights_wait(s3._proxy),
          f"status={s} code={err.get('code')} keepalives={body.count(b': keepalive')}")

    # -- 10. the app dying mid-answer ----------------------------------------------------
    MODE["mode"], MODE["delay"] = "truncate", 0.45
    s, h, body, t = post(url3, tok3, accept="text/event-stream", timeout=8)
    frame = body[body.index(b"data: ") + 6:].strip()
    err = json.loads(frame)["error"] if frame else {}
    check("the app dying mid-answer: the -32002 frame says so and asks for a retry, nothing banks, "
          "and the forensic line says carriage lost upstream",
          s == 200 and err.get("code") == -32002
          and "closed the connection mid-answer" in err.get("message", "")
          and logs_wait(sink, "carriage lost upstream")
          and len(s3._proxy._pool.get(finger, [])) == 0 and flights_wait(s3._proxy),
          f"code={err.get('code')} pool={len(s3._proxy._pool.get(finger, []))}")
    MODE["mode"], MODE["delay"] = "echo", 0.0

    # -- 11. the wedge is visible while it flies -----------------------------------------
    s11 = Session(fresh_home({"stuck": 1.5}) / "server.json")
    st11 = s11.add_worker(APP_TOKEN, "tf2", 43, port=0, tunnel=False)
    tok11, url11 = st11["workers"][0]["token"], st11["local"]
    MODE["mode"], MODE["delay"] = "never", 0.0
    box = {}

    def wedge():
        conn = httpclient.HTTPConnection("127.0.0.1", httpclient.urlsplit(url11).port, timeout=10)
        try:
            conn.request("GET", "/mcp", headers={"Authorization": f"Bearer {tok11}"})
            box["status"] = conn.getresponse().status  # the wedge: the stuck ceiling answers 504
        except OSError as e:
            box["status"] = repr(e)
        finally:
            conn.close()

    th = threading.Thread(target=wedge, daemon=True)
    th.start()
    time.sleep(0.35)  # inside the stuck ceiling (1.5 s): the wedge is in flight and visible
    h_status, _, h_body = get(url11, "", path="/healthz")
    h_root_status, _, root_body = get(url11, "", path="/")
    live = s11.status()
    th.join(10)
    after = s11.status()
    MODE["mode"], MODE["delay"] = "echo", 0.0
    health = json.loads(h_body)
    check("the wedge is visible while it flies: /healthz counts it, the root page says it, "
          "status() carries it, and the 504 (not a hang) closes the flight",
          h_status == 200 and h_root_status == 200
          and health.get("inflight") == 1 and (health.get("oldest_s") or 0) > 0
          and b"1 pass(es) in flight" in root_body
          and live.get("inflight") == 1 and (live.get("oldest_pass_s") or 0) > 0
          and box.get("status") == 504 and after.get("inflight") == 0,
          f"healthz={health.get('inflight')}/{health.get('oldest_s')} "
          f"root={b'1 pass(es) in flight' in root_body} "
          f"status={live.get('inflight')}/{live.get('oldest_pass_s')} "
          f"wedge={box.get('status')} after={after.get('inflight')}")

    # -- 12. a named tunnel's status ------------------------------------------------------
    s3._tunnel = vibe.NamedTunnel(12345, "tok-dashboard")
    s3._tunnelled = True
    named = s3.status()
    s3._tunnel, s3._tunnelled = None, False
    check("a named tunnel's status: public is True and the URL is the honest dashboard pointer "
          "(the stable address a quick tunnel never gives)",
          named.get("public") is True
          and named.get("url") == "the stable address your Cloudflare dashboard names (named tunnel)"
          and named.get("inflight") == 0 and named.get("oldest_pass_s") == 0.0,
          f"public={named.get('public')} url={named.get('url')}")

    # -- 13/14. the verified rotation, and failures that name themselves ------------------
    class MiniHealth(BaseHTTPRequestHandler):
        """The fake tunnel target the rotation check pings: /healthz with a fast 200."""
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, fmt, *args):
            pass

    mini = ThreadingHTTPServer(("127.0.0.1", 0), MiniHealth)
    threading.Thread(target=mini.serve_forever, daemon=True).start()

    class FakeNamedTunnel:
        named = True

        def __init__(self, port):
            self.port, self.url, self.proc, self.stopped, self.dead = port, None, None, False, False

        def start(self, log=None):
            self.url = f"http://127.0.0.1:{mini.server_address[1]}"
            return self.url

        def stop(self):
            self.stopped = True

    class VerifySession(vibe.VibeSession):
        def open_tunnel(self, port, log):
            return FakeNamedTunnel(port)

    s13 = VerifySession(fresh_home() / "server.json", log=lambda line: sink.lines.append(line))
    s13.add_worker(APP_TOKEN, "tf2", 44, port=0, tunnel=False)
    s13._tunnelled = True
    s13._start_watch(lambda line: sink.lines.append(line))
    verified = logs_wait(sink, "the reopened tunnel answers (", timeout=6)
    s13._stop_watch()
    check("the verified rotation: a reopened tunnel is pinged before its rotation is announced "
          "(the reopened tunnel answers, with its round-trip in ms), and no failure counted",
          verified and s13._reopen_fails == 0, f"verified={verified} fails={s13._reopen_fails}")

    def boom(port, log):
        raise RuntimeError("the network is gone")

    s13._tunnel = FakeTunnel(0)  # a dead QUICK tunnel (named ones stay true to their dashboard)
    s13._tunnel.dead = True
    s13.open_tunnel = boom
    s13._start_watch(lambda line: sink.lines.append(line))
    deadline = time.monotonic() + 6
    fails = []
    while time.monotonic() < deadline and len(fails) < 2:
        fails = [ln for ln in sink.lines if "reopen failed" in ln]
        time.sleep(0.05)
    s13._stop_watch()
    MODE["mode"], MODE["delay"] = "echo", 0.0
    check("reopen failures name themselves: the first is quiet, the second says '2 in a row (is "
          "cloudflared or the network alive?)'",
          len(fails) >= 2 and "in a row" not in fails[0]
          and "2 in a row (is cloudflared or the network alive?)" in fails[1]
          and s13._reopen_fails >= 2,
          f"first_marks_row={'in a row' in fails[0]} "
          f"second_marks_row={'in a row' in fails[1]} fails={s13._reopen_fails}")

    # -- 15. a resurrection hook that raises never speaks silently again ------------------
    s15 = Session(fresh_home() / "server.json")
    st15 = s15.add_worker(APP_TOKEN, "tf2", 45, port=0, tunnel=False)

    def raising(token):
        raise RuntimeError("the hook tripped")

    s15._proxy.resurrect = raising
    refused_conn = httpclient.HTTPConnection("127.0.0.1", httpclient.urlsplit(st15["local"]).port, timeout=5)
    try:
        refused_conn.request("POST", "/mcp", b"{}",
                             {"Authorization": "Bearer ghost-token-never-registers",
                              "Content-Type": "application/json"})
        refused_status = refused_conn.getresponse().status
    finally:
        refused_conn.close()
    check("a resurrection hook that raises says so (J18's silent miss is named: 'the resurrection "
          "hook raised (401)') and still answers the same honest 401",
          refused_status == 401 and logs_wait(sink, "the resurrection hook raised (401)"),
          f"status={refused_status}")

    # -- 16. the cli and settings surfaces ----------------------------------------------
    csrc = (src / "decompnet" / "app" / "cli.py").read_text(encoding="utf-8")
    ssrc = (src / "decompnet" / "app" / "support.py").read_text(encoding="utf-8")
    check("the cli and settings surfaces: --cf-token stored where the bridge reads it, --status "
          "carries the pass count, and the four knobs sit in the home",
          '"--cf-token"' in csrc
          and 'settings.data["cf_token"] = args.cf_token' in csrc
          and "Named-tunnel token stored:" in csrc
          and "The bridge carries {info.get('inflight')} pass(es) right now" in csrc
          and "the oldest {info.get('oldest_pass_s', 0):.0f} s in" in csrc
          and '"eager": ("DECOMP_VIBE_EAGER", 2)' in ssrc
          and '"stuck": ("DECOMP_VIBE_STUCK", 900)' in ssrc
          and '"keepalive": ("DECOMP_VIBE_KEEPALIVE", 20)' in ssrc
          and '"cf_token": ("DECOMP_VIBE_CF_TOKEN", "")' in ssrc,
          "see the missing pins above")

    # -- 17. the badge and the roster ----------------------------------------------------
    check("the badge and the roster: PATCH_LEVEL 101 (the corner badge rides it), 57 handlers, "
          "16 patch groups, no new tools",
          patchset.PATCH_LEVEL == 101 and len(tools.HANDLERS) == 57
          and len(patchset.PATCH_GROUPS) == 16,
          f"level={patchset.PATCH_LEVEL} handlers={len(tools.HANDLERS)} "
          f"groups={len(patchset.PATCH_GROUPS)}")

    # -- 18. the wiring is whole: the carriage's every line pinned in vibe.py -------------
    vsrc = (src / "decompnet" / "app" / "vibe.py").read_text(encoding="utf-8")
    pins = ["EAGER_S = 2.0", "STUCK_S = 900.0", "def _knob_f(", "def begin_flight",
            "def end_flight", "def flights", '"text/event-stream" in self.headers.get("Accept", "")',
            'send_header("Content-Type", "text/event-stream")', "carried: upstream status",
            "stuck pass (504 after", "carriage stuck", "carriage lost upstream",
            'code": -32001', 'code": -32002', 'f"{inflight} pass(es) in flight"', '"inflight": inflight',
            '"oldest_pass_s"', "class NamedTunnel", "Registered tunnel connection",
            "the resurrection hook raised (401)", "the reopened tunnel answers",
            "in a row (is cloudflared or the network alive?)",
            "the stable address your Cloudflare dashboard names (named tunnel)"]
    missing = [p for p in pins if p not in vsrc]
    frames = vsrc.count('frame = b"event: message\\n"')
    check("the wiring is whole: every carriage line pinned in vibe.py, the message frame written "
          "exactly three ways (carried, stuck, lost), and no fourth",
          not missing and frames == 3,
          f"missing={missing} frames={frames}")

    return finish()


if __name__ == "__main__":
    sys.exit(main())
