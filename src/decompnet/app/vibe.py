"""The Vibe bridge: a public AI chat's safe way into the running app's MCP endpoint.

The app serves MCP for AI helper agents on 127.0.0.1 only and allows only its own Host headers
(server.build's guard, and the MCP transport's DNS-rebinding protection), so a tunnel pointed straight
at the app is refused. The proxy below, on another loopback port, is what the tunnel points at:

    AI chat (Mistral Vibe) -> Cloudflare quick tunnel -> this proxy -> the app's /mcp

VibeSession owns a proxy plus its tunnel from inside the app process (started and stopped from the
Agents & models page, or by `decomp vibe`, a thin client that asks the app and exits): no terminal
has to stay open, and quitting the app ends the tunnel with it.

The proxy serves only /mcp (plus / and /healthz), rewrites Host to the app's own form, drops Origin,
and injects the project's MCP token itself: the chat only ever holds the proxy's own token (shown in
the Agents & models page), and stopping the bridge ends it. Missing or wrong tokens are answered with
401 + WWW-Authenticate, which is what a custom MCP connector's Bearer auto-detection expects. Since
J15, a bearer the bridge does not know may still be one the sidecar does: a remembered worker
re-registers itself on the spot, behind the very token its chat already holds — a bridge restart
costs the fleet one URL re-paste, not a re-add per chat. An
event-stream answer streams through as it happens (read1, framed with chunked transfer encoding), and
every other answer is buffered just long enough to carry its TRUE Content-Length: long tool calls
(compile_and_diff can run for minutes) still pass through unbroken, and nothing anyone says on
either side can truncate what close-delimiting used to allow. H4, keep-alive answers: no answer
closes the client's socket anymore, so one worker no longer costs the tunnel a fresh connection per
tool call. Answers that never read the request body (401s, 404s, 405s) drain it first, because a
persistent socket cannot carry leftover bytes into the next request line. H5, the bridge connection
pool: the app side of the bridge is persistent now too — each worker banks its upstream connections
(one for its next call, one spare), the borrow pings a banked one through the app's /health before
trusting it (a stale one is closed and replaced without the caller ever noticing), and the app's
own hints (a moved server.json port, a Connection: close) retire a banked connection for good. The
app's live port is read from server.json
on every request: an app restart on a new port needs no bridge restart. An idle SSE answer gets a
": keepalive" comment every KEEPALIVE_S seconds: quick tunnels drop a stream that stays silent
between tool calls, and a comment is invisible to every SSE reader.

Standard library only, so the proxy works whatever the app's other dependencies are doing.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from http import client as httpclient
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# -- the parse loops' second wave (J20), compiled once where the module loads (one site each) --
_RE20_SEARCH_1 = re.compile(r"https://[a-zA-Z0-9.-]+")  # J20: compiled at import, not once per row in the parse loops below


CONNECT_TIMEOUT = 5.0  # to refuse fast when the app is down; reads never time out (a tool call can run for minutes)
HEALTH_TIMEOUT = 1.5  # the app's own health check's patience
MAX_BODY = 32 << 20  # J19: the ceiling on one request's body (an MCP call carries sources, never gigabytes);

# past it the bridge answers 413 and closes instead of reading forever


KEEPALIVE_S = 20.0  # idle seconds on an SSE answer before a ": keepalive" comment: quick tunnels drop silent streams
EAGER_S = 2.0  # J18 (the carriage): the grace an upstream gets to START answering before the carried event-stream
               # opens (an instant answer forwards unchanged; a silent one rides the carriage)
STUCK_S = 900.0  # J18: the ceiling a silent upstream gets before the pass answers instead of hanging forever — a
                 # wedge says so honestly, it never hangs the client
CHUNK = int(os.environ.get("DECOMP_VIBE_CHUNK", "65536"))  # H10: the streaming buffer is a setting now, H4's size the default
POOL_PER_WORKER = 2  # upstream connections a worker may bank: one for its next call, one for a parallel one
POOL_IDLE_S = 120.0  # a banked connection older than this is closed instead of pinged (this bounds fd count;
                     # the app may drop idle keep-alives first — the checkout ping catches that either way)
FORENSICS_PER_MIN = 10.0  # forensic lines a healthy pass may leave per worker and minute (failures never ask)
FORENSICS_FINGER = 6  # the leading characters that name a worker in the log: a finger, never the token itself
WATCH_S = 15.0  # J15 watchdog: a dead cloudflared is replaced within one tick
FORENSICS = os.environ.get("DECOMP_VIBE_FORENSICS", "1") != "0"  # H10: the healthy-pass forensic lines stay H1's by default; DECOMP_VIBE_FORENSICS=0 quiets them — incident lines (fail) always speak

# Never forwarded in either direction. Host and Origin are decided here; hop-by-hop headers belong to
# each connection; Content-Length is recomputed; Accept-Encoding is forced to identity so the app never
# compresses (this proxy streams raw bytes).
STRIP_REQUEST = {"host", "origin", "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
                 "te", "trailer", "trailers", "transfer-encoding", "upgrade", "content-length", "accept-encoding"}
# Response side: connection and keep-alive pass through UNSTRIPPED now — H4's whole point is that no
# answer closes the socket anymore, so the app's own verdict on its connection (and the HTTP/1.1
# persistent default) reaches the client instead of our forced close. Content-Length and
# Transfer-Encoding are still stripped: the proxy frames every answer itself (the JSON path with the
# body's true length, the SSE path with chunked transfer encoding), never forwarding the app's framing.
STRIP_RESPONSE = {"host", "origin", "te", "trailer", "trailers", "transfer-encoding", "upgrade",
                  "proxy-authenticate", "proxy-authorization", "server", "date", "content-encoding",
                  "content-length"}


# The bridge's own forensics (the 502 hunt's evidence channel): every /mcp pass leaves one line in
# the app's log — method, which worker, whether the app answered, how long until the first byte, how
# long the stream ran, how many bytes and how many keepalives rode it. Failures (the app down, an
# invalid token, a reset mid-stream) always get their line; healthy passes share a token bucket per
# worker so a busy fleet cannot bury the log's other voices. Nothing here prints: `decomp vibe`'s
# console stays as quiet as before, and the log line carries the worker's finger, never its token.
_forensics_lock = threading.Lock()
_forensics_bucket: dict[str, tuple[float, float, int]] = {}  # worker finger -> (bucket, when refilled, suppressed)


def _admit(finger: str) -> tuple[bool, int]:
    """Token-bucket admission for one forensic line: a refill of FORENSICS_PER_MIN lines a minute
    and a full bucket to start, so bursts pass and floods thin out. Returns whether this line may
    be written, and how many lines the bucket already swallowed for this worker (the next line
    that gets in owes them a mention)."""
    with _forensics_lock:
        now = time.monotonic()
        tokens, at, suppressed = _forensics_bucket.get(finger, (FORENSICS_PER_MIN, now, 0))
        tokens = min(FORENSICS_PER_MIN, tokens + (now - at) * FORENSICS_PER_MIN / 60.0)
        if tokens >= 1.0:
            tokens -= 1.0
            admitted, owed = True, suppressed
            suppressed = 0
        else:
            admitted, owed = False, 0
            suppressed += 1
        _forensics_bucket[finger] = (tokens, now, suppressed)
        return admitted, owed


def _probe(method: str, finger: str, what: str, fail: bool = False, forensics: bool | None = None) -> None:
    """One forensic line about a /mcp pass, into the app's own log (decompdecomp's, wherever
    support.file_log put it; never stdout, so the proxy's console stays silent). `fail` bypasses
    the bucket: the line an incident deserves is the one thing the rate limit must never eat."""
    note = ""
    if not fail:
        if not (FORENSICS if forensics is None else forensics):  # H10's flag, J5 adds the settings home (per-proxy); the module line stays the floor
            return
        admitted, owed = _admit(finger)
        if not admitted:
            return
        if owed:
            note = f" ({owed} lines suppressed)"
    logging.getLogger("decompdecomp").info("vibe bridge %s worker %s: %s%s", method, finger, what, note)


def app_port(server_json: Path) -> int | None:
    """The port the running app answers on, from its server.json (re-read per request: a restart may move it)."""
    try:
        info = json.loads(server_json.read_text(encoding="utf-8"))
        return int(info["port"])
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _settings_at(server_json: Path):
    """J5 (the knobs' home): the app's global settings.json that sits next to server.json — the same
    trust domain W5's sidecar lives in — or None when the shape is absent, so a stripped or plain
    environment runs exactly as H10 read it: the env floors stand alone."""
    try:
        from .support import Settings
    except ImportError:
        return None
    return Settings(server_json.parent / "settings.json")


def _knob_values(settings) -> tuple[int, bool]:
    """J5: the bridge's two knobs — the streaming chunk and the forensics flag — follow the settings
    home when it speaks; the env var keeps its override and the defaults the app has always run
    stand when neither does. The module lines stay the floors (H10's reads, reloading exactly)."""
    try:
        from .support import forensics, knob
    except ImportError:
        return CHUNK, FORENSICS
    return knob(settings, "chunk"), forensics(settings)


def _knob_f(settings, key: str, floor: float) -> float:
    """J18: the bridge's three timing knobs (keepalive pace, eager window, stuck ceiling) — the env
    var first, then the settings home, then the module constant floor exactly as H10 read it."""
    try:
        from .support import KNOBS
        env_name = KNOBS[key][0]
    except (ImportError, KeyError):
        env_name = None
    raw = os.environ.get(env_name) if env_name else None
    if raw:
        try:
            return float(raw)
        except ValueError:  # J32: the miss says why once
            pass  # the env var isn't a number: fall through to settings
    try:
        raw = settings.data.get(key)
        value = float(raw)
        if value > 0:
            return value
    except (AttributeError, TypeError, ValueError):  # J32: the miss says why once
        pass  # settings hold no number here: the caller's floor stands
    return floor


def _upstream_said(status: int, payload: bytes) -> str:  # J42: the upstream's own words, when the caller deserves them
    """What the upstream said with its own refusal (" — upstream said (status): text"), quoted to 80
    so a page stays a page; "" when it said nothing worth quoting (the healthy passes never say)."""
    try:
        text = " ".join(payload.decode("utf-8", "replace").split())
    except Exception:  # noqa: BLE001  the quote must never weigh more than the answer
        return ""
    return f" — upstream said ({status}): {text[:80]}" if text else ""


def _cf_token(settings) -> str:
    """J18: the named-tunnel token (`decomp vibe --cf-token`) — env first, then the settings home,
    empty when neither speaks (the quick tunnel stays)."""
    try:
        from .support import KNOBS
        env_name = KNOBS["cf_token"][0]
    except (ImportError, KeyError):
        env_name = "DECOMP_VIBE_CF_TOKEN"
    raw = os.environ.get(env_name)
    if raw:
        return raw.strip()
    try:
        raw = settings.data.get("cf_token")
    except AttributeError:
        raw = None
    return str(raw).strip() if raw else ""


class _BodyTooLarge(Exception):
    """J19: a request that lies about its size or ends mid-chunk; the caller answers with a number
    and closes the connection (an honest refusal beats a hang or a censored read)."""


class NamedTunnel:
    """J18: the stable-address bridge — cloudflared runs the dashboard-configured tunnel
    (`cloudflared tunnel run --token ...`), so the address rotates never: not on a bridge
    restart, not on a rotation, not on the app quitting. The URL cloudflared announces on its
    stderr on connect is best-effort (a remotely-managed tunnel's real home is the dashboard);
    when the bridge cannot read it, the tunnel still runs and logs the honest pointer."""

    named = True

    def __init__(self, port: int, token: str):  # J29: the house line lands
        """A named tunnel's card: the port it fronts, the token it runs under."""
        self.port, self.token, self.proc, self.url = port, token, None, None

    def start(self, log=print, timeout: float = 45) -> str | None:  # J29: the house line lands
        """Run the pinned cloudflared, the tryplane URL read from its own stderr."""
        import subprocess

        from . import collab, toolchains

        if toolchains.installed("cloudflared") is None:
            toolchains.install("cloudflared", log=log)
        exe = toolchains.path("cloudflared") / "cloudflared"
        argv = [str(exe), "tunnel", "--no-autoupdate"]  # J19: --protocol rides only when DECOMP_VIBE_CF_PROTOCOL names one (QUIC-blocked routers: http2)
        protocol = os.environ.get("DECOMP_VIBE_CF_PROTOCOL", "").strip().lower()
        if protocol:
            argv += ["--protocol", protocol]
        argv += ["run", "--token", self.token]
        self.proc = subprocess.Popen(argv,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                     errors="replace", creationflags=collab.NO_WINDOW)
        found = threading.Event()
        tail: list[str] = []  # J19: cloudflared's last words ride the refusal; "the token?" becomes a readable answer

        def read():  # J29: the house line lands
            """Watch the tunnel's stderr, note its URL at first sight, keep the tail."""
            for line in self.proc.stderr:
                if "Registered tunnel connection" in line and not self.url:
                    m = _RE20_SEARCH_1.search(line)
                    if m:
                        self.url = m.group(0)
                        found.set()
                tail[:] = (tail + [line.rstrip()])[-5:]

        threading.Thread(target=read, daemon=True).start()
        if not found.wait(timeout):
            if self.proc.poll() is None:  # running without announcing: the dashboard still names it
                log("vibe named tunnel runs (stable address: whichever URL the Cloudflare dashboard names)")
                return None
            self.stop()
            raise RuntimeError("the named tunnel refused to run (the token? cloudflared's log says: "
                               + (" | ".join(tail) or "nothing") + ")")  # J19: the tail itself rides the refusal
        log(f"vibe named tunnel open: {self.url} (stable: no re-paste after a restart)")
        return self.url

    def stop(self):  # J29: the house line lands
        """End the tunnel's process and forget its URL."""
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
        self.proc, self.url = None, None


class VibeProxy:
    """The loopback bridge between the Cloudflare tunnel and the app's /mcp, with one worker per
    bearer token: each AI chat gets its own token, mapped here to its own connection's app token.
    Since H5 each worker also banks its upstream connections here (the connection pool): passes
    borrow instead of dialing, and bank a fully-read, still-alive connection for the next pass."""

    def __init__(self, server_json: Path, port: int = 0, log: Callable[[str], None] = print):
        """`port` 0 picks a free one."""
        self.server_json = server_json
        self.tokens: dict[str, str] = {}  # the chat's bridge token -> the app token it injects
        self.port = port
        self._log = log
        self._httpd: ThreadingHTTPServer | None = None
        self._pool: dict[str, list[tuple]] = {}  # worker finger -> [(connection, port, shelved_at)]: H5's bank
        self._pool_lock = threading.Lock()  # several client threads may borrow or shelve at once
        # J5 (the knobs' home): the settings read once here, the env var overridable before that —
        self.settings = _settings_at(server_json)
        self.chunk, self.forensics = _knob_values(self.settings)  # H10's floors when neither speaks
        # J18 (the bridge's answer ceiling): the eager window, the stuck ceiling and the keepalive
        # pace follow the same home — env first, then the settings file, and the module constants
        # stand as floors when neither speaks (a test may move them).
        self.keepalive = _knob_f(self.settings, "keepalive", KEEPALIVE_S)
        self.eager = _knob_f(self.settings, "eager", EAGER_S)
        self.stuck = _knob_f(self.settings, "stuck", STUCK_S)
        self._flights: list[float] = []  # J18: monotonic begun-times of in-flight passes; the wedge is visible before it hurts
        self._flights_lock = threading.Lock()
        self.started = time.monotonic()  # J19: uptime joins the wedge numbers; "wedged or just old?" is answerable at a glance
        # J15: asked (guarded) when a presented bearer matches no live token: VibeSession.resurrect
        # hands back the app token of a remembered worker, re-registered on the spot; None refuses.
        self.resurrect: Callable[[str], str | None] | None = None

    def add(self, app_token: str, token: str | None = None) -> str:
        """One more worker: the token its AI chat gets, mapped to the project's MCP token (Agents &
        models; it stays on this computer). A restored worker passes its remembered token in, so the
        chat that holds it needs no re-paste across a bridge restart (VibeSession's sidecar)."""
        token = token or secrets.token_urlsafe(24)
        self.tokens[token] = app_token
        return token

    def remove(self, token: str) -> None:
        """One worker out: its bridge token answers nothing from now on, and nothing of its stays
        banked: the shelf keyed by its finger is drained, every connection in it closed."""
        self.tokens.pop(token, None)
        self._drain_shelf(token[:FORENSICS_FINGER])

    def start(self) -> int:
        """Listen on 127.0.0.1 (a taken port falls back to a free one); the port it took."""
        _Handler.proxy = self
        try:
            self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), _Handler)
        except OSError:
            if self.port:
                self._log(f"port {self.port} is taken; taking a free one")
            self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = self._httpd.server_address[1]
        threading.Thread(target=self._httpd.serve_forever, daemon=True, name="vibe-proxy").start()
        return self.port

    def stop(self) -> None:  # J29: the house line lands
        """Stop the bridge's server and close every banked connection under the pool lock."""
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()  # the listening socket too, or it lingers as a ResourceWarning
            self._httpd = None
        with self._pool_lock:  # the bridge is down: no banked connection outlives it
            for shelf in self._pool.values():
                for conn, _port, _at in shelf:
                    conn.close()
            self._pool.clear()

    def _borrow(self, finger: str, port: int) -> httpclient.HTTPConnection:
        """The upstream connection for one pass (H5): this worker's most recently banked one,
        pinged through the app's /health, or a fresh dial. A banked connection is closed without
        a word when the app has moved to another port (server.json re-read per request) or it has
        sat idle past POOL_IDLE_S; one whose ping fails is closed the same way and the next lap
        takes another banked one or dials fresh. The ping is the whole safety: a connection that
        just answered /health answers the real request, and a failure after a passed ping is the
        app's own failure, forwarded as today's 503 — a request is never sent twice."""
        while True:
            entry = None
            with self._pool_lock:
                shelf = self._pool.setdefault(finger, [])
                while shelf:
                    cand = shelf.pop()  # LIFO: the most recently banked is the least likely to be dead
                    if cand[1] != port or time.monotonic() - cand[2] > POOL_IDLE_S:
                        cand[0].close()  # the app moved, or it sat too long: never dial a stale hint
                        continue
                    entry = cand
                    break
            if entry is None:
                conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=CONNECT_TIMEOUT)
                conn.connect()
                conn.sock.settimeout(None)  # reads never time out: a tool call can run for minutes
                return conn
            conn = entry[0]
            try:
                conn.sock.settimeout(CONNECT_TIMEOUT)  # the ping must answer or the connection is dead
                conn.request("GET", "/health", headers={"Host": f"127.0.0.1:{port}", "Accept-Encoding": "identity"})
                r = conn.getresponse()
                r.read()
                if r.will_close:
                    raise OSError("the app would close this connection")  # its verdict rides unstripped, honor it
                conn.sock.settimeout(None)
                return conn
            except (OSError, httpclient.HTTPException):
                # a dead bank: closed here, replaced on the next lap, the caller never knew —
                # a cleanly closed bank answers the ping with a bare EOF, which is.BadStatusLine,
                # an HTTPException, not an OSError: the pool never crashes a pass over a FIN (H5+)
                conn.close()

    def _shelve(self, finger: str, conn, port: int, reusable: bool) -> None:
        """The end of a pass: bank the connection for the worker's next call, or close it. Only a
        fully-read answer whose framing says the app kept its side open may bank (H4 made the app's
        connection verdict honest; H5 trusts it), the shelf holds at most POOL_PER_WORKER, and a
        stopping bridge banks nothing — in-flight passes that outlive stop() close here instead."""
        if conn is None or not reusable:
            if conn is not None:
                conn.close()
            return
        with self._pool_lock:
            if self._httpd is None:  # the bridge stopped while this pass ran: nothing banks into it
                conn.close()
                return
            shelf = self._pool.setdefault(finger, [])
            if len(shelf) >= POOL_PER_WORKER:
                conn.close()  # bounded: two banked, one held by a long stream, is a fleet day's whole need
                return
            shelf.append((conn, port, time.monotonic()))

    def _drain_shelf(self, finger: str) -> None:
        """Close every banked connection of one worker (its removal, or the bridge stopping)."""
        with self._pool_lock:
            for conn, _port, _at in self._pool.pop(finger, []):
                conn.close()

    def url(self) -> str:
        """The local endpoint the tunnel points at."""
        return f"http://127.0.0.1:{self.port}/mcp"

    # -- J18: the wedge is visible before it hurts --------------------------------

    def begin_flight(self) -> float:
        """A pass begins: its begun-time joins the in-flight list (the count and the oldest age
        ride healthz, the root page and the bridge's status — a wedged app shows up as a number
        climbing, instead of as a tunnel that went dark with nothing said)."""
        began = time.monotonic()
        with self._flights_lock:
            self._flights.append(began)
        return began

    def end_flight(self, began: float) -> None:  # J29: the house line lands
        """Withdraw a pass from the flight ledger, a stray number shrugged off."""
        with self._flights_lock:
            try:
                self._flights.remove(began)
            except ValueError:  # J32: the miss says why once
                pass  # the number wasn't in flight: a stray withdrawal shrugged off

    def flights(self) -> tuple[int, float]:
        """(passes in flight, the oldest one's age in seconds)."""
        with self._flights_lock:
            oldest = (time.monotonic() - min(self._flights)) if self._flights else 0.0
            return len(self._flights), oldest


class _Handler(BaseHTTPRequestHandler):  # J31: the lane line lands
    """The proxy's request handler: quiet per request, the router behind it."""
    protocol_version = "HTTP/1.1"
    server_version = "decompdecomp"
    sys_version = ""
    proxy: VibeProxy  # set by VibeProxy.start()

    def log_message(self, fmt: str, *args) -> None:  # J29: the house line lands
        """A proxy stays quiet per request: its own prints say what matters."""
        pass  # a proxy printing per-request lines would bury what `decomp vibe` says

    def do_GET(self) -> None:  # J29: the house line lands
        """GET into the router."""
        self.route("GET")

    def do_POST(self) -> None:  # J29: the house line lands
        """POST into the router, an oversized body answered with 413."""
        try:
            self.route("POST")
        except _BodyTooLarge as e:  # J19: an oversized upload answers 413 (chunked lies answer themselves above); the connection closes honestly
            self.send_json(413, f"{e}: the bridge carries at most {MAX_BODY} bytes per call, and this one closes; retry smaller")

    def do_DELETE(self) -> None:  # J29: the house line lands
        """DELETE into the router."""
        self.route("DELETE")

    def do_HEAD(self) -> None:  # J29: the house line lands
        """HEAD into the router."""
        self.route("HEAD")

    def do_OPTIONS(self) -> None:  # J29: the house line lands
        """OPTIONS answered plainly: POST, GET or DELETE, one body per request."""
        self.request_body_done = False  # one request, one body: reused handler, fresh request
        self.send_json(405, "use POST, GET or DELETE")

    def route(self, method: str) -> None:  # J29: the house line lands
        """The router: the root card, healthz, and the MCP endpoint behind its token."""
        self.request_body_done = False  # one request, one body: reused handler, fresh request
        path = self.path.split("?", 1)[0].rstrip("/")
        if not path:  # J32: the size test answers to truth
            inflight, oldest = self.proxy.flights()  # J18: the first thing a browser shows names what the bridge carries
            body = (b"decompdecomp vibe proxy.\nMCP endpoint: POST/GET/DELETE /mcp with the token "
                    b"`decomp vibe` printed.\n")
            body += f"{inflight} pass(es) in flight".encode() + (b"" if inflight <= 1 else f" (oldest {oldest:.1f} s)".encode()) + b".\n"  # J30: an f-string says it again
            body += b"Up %.0f s.\n" % (time.monotonic() - self.proxy.started)  # J19: the first thing a browser shows also says how long the bridge has run
            self.send_simple(200, "text/plain; charset=utf-8", body)
        elif path == "/healthz":
            self.healthz()
        elif path == "/mcp":
            self.proxy_request(method)
        else:
            self.send_json(404, "only /mcp is served")

    # -- plumbing ----------------------------------------------------------

    def send_json(self, status: int, message: str, extra_headers: dict[str, str] | None = None) -> None:
        """A JSON-RPC-shaped error body, like an MCP server would send."""
        self.drain_request()  # a persistent socket cannot carry leftover request bytes into the next line
        payload = json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": status, "message": message}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def send_simple(self, status: int, ctype: str, body: bytes) -> None:  # J29: the house line lands
        """A plain answer sent, the request body drained first."""
        self.drain_request()  # same law: no answer leaves the request body unread on the socket
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> bytes:
        """The request body, honoring Content-Length or a chunked upload."""
        self.request_body_done = True  # consumed: later sends' drain_request() calls become no-ops
        if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
            chunks: list[bytes] = []
            total = 0
            while True:
                try:
                    size = int(self.rfile.readline(1024).split(b";")[0].strip() or b"0", 16)
                except ValueError:
                    self.close_connection = True
                    raise _BodyTooLarge("this chunked upload breaks mid-chunk")  # J19: a corrupt chunked upload gets a 400, not a silent hang
                if size == 0:
                    self.rfile.readline(1024)  # the trailing CRLF after the last chunk
                    return b"".join(chunks)
                total += size
                if total > MAX_BODY:
                    self.close_connection = True
                    raise _BodyTooLarge(f"this chunked upload says more than {MAX_BODY} bytes")  # J19: the chunked road carries the same ceiling
                chunks.append(self.rfile.read(size))
                self.rfile.readline(1024)  # the CRLF after each chunk
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            self.close_connection = True
            raise _BodyTooLarge(f"this request says {length} bytes")  # J19: a Content-Length past the ceiling gets its 413 before one byte is read
        return self.rfile.read(length) if length > 0 else b""

    def drain_request(self) -> None:
        """Consume the request body if this route has not (H4: the connection persists now, so an
        unread body would prefix the next request line and desync the socket — a 401's leftover
        `{}` once turned the POST after it into `{}OPTIONS`, a 501). Answers that never read the
        body (refusals, 404s, OPTIONS) and answers after a failed forward both pass through here."""
        if not self.request_body_done:
            self.read_body()

    def authorize(self) -> tuple[str, str] | None:
        """The Authorization header to forward, plus the matched worker's finger, or None to refuse
        (401 + WWW-Authenticate, which a custom MCP connector's Bearer auto-detection expects). Which
        worker's connection token to inject is decided by the bearer token presented: several chats
        share this one bridge. The finger back is the log's name for the worker: the first
        FORENSICS_FINGER characters of its bridge token, never the token itself.

        J15: a bearer that matches no live token is one last chance, not a refusal — the
        resurrection hook may name a remembered worker behind that token (a bridge restart empties
        the live table while the sidecar still remembers; the worker then re-registers itself on
        the spot, injected through exactly like a live one). Nothing answered, or nothing heard,
        falls through to the same 401 as before."""
        presented = self.headers.get("Authorization", "")
        if presented.startswith("Bearer "):
            token = presented[7:]
            hit = next(((f"Bearer {app_token}", bridge_token[:FORENSICS_FINGER])
                        for bridge_token, app_token in self.proxy.tokens.items()
                        if hmac.compare_digest(token, bridge_token)), None)  # J33: the find rides next
            if hit is not None:
                return hit
            if self.proxy.resurrect is not None:
                try:  # an outsider not even a wall token can answer; the hook is ours, not theirs
                    app_token = self.proxy.resurrect(token)
                except Exception:
                    app_token = None
                    _probe("?", token[:FORENSICS_FINGER], "the resurrection hook raised (401)", fail=True)  # J18: it never spoke silently before
                if app_token is not None:
                    return f"Bearer {app_token}", token[:FORENSICS_FINGER]
        return None

    # -- routes ------------------------------------------------------------

    def healthz(self) -> None:
        """Whether this proxy and the app behind it are up."""
        port = app_port(self.proxy.server_json)
        alive = False
        if port:
            try:
                conn = httpclient.HTTPConnection("127.0.0.1", port, timeout=HEALTH_TIMEOUT)
                conn.request("GET", "/health", headers={"Host": f"127.0.0.1:{port}", "Accept-Encoding": "identity"})
                response = conn.getresponse()
                alive = response.status == 200
                response.read()
                conn.close()
            except OSError:
                alive = False
        inflight, oldest = self.proxy.flights()  # J18: the wedge is visible before the tunnel goes dark
        self.send_simple(200, "application/json",
                         json.dumps({"proxy": "ok", "decompdecomp": alive,
                                     "inflight": inflight, "oldest_s": round(oldest, 1),
                                     "uptime_s": round(time.monotonic() - self.proxy.started, 1),  # J19: wedged or just old?
                                     "banked": sum(len(v) for v in getattr(self.proxy, "_shelf", {}).values()),  # J19: the pool's depth, visible without a probe
                                     "upstream": port and f"http://127.0.0.1:{port}/mcp"}).encode())

    def proxy_request(self, method: str) -> None:
        """Forward one /mcp request to the app, framing the answer so the socket survives it: an
        event-stream answer streams through chunked (one chunk per upstream burst), every other
        answer carries its TRUE Content-Length; nothing closes the connection on its way out.
        Every pass leaves one forensic line in the app's log: what the pass was (method), whose
        (the worker's finger), and what it cost the fleet (first byte, stream, bytes, keepalives);
        failures always log, healthy passes share the per-worker bucket. The 502 hunt runs on
        those lines. Since H5 the pass borrows its upstream connection from this worker's bank
        (self.proxy._borrow) instead of dialing, and banks it back at the end (self.proxy._shelve)
        when the answer was fully read and the app kept its side open."""
        begun = time.monotonic()
        port = app_port(self.proxy.server_json)
        if not port:
            _probe(method, "?", "the app is down: no port in server.json (503)", fail=True)
            self.send_json(503, "decompdecomp is not running. Start it with `decomp`, then connect your AI tool again.")
            return
        matched = self.authorize()
        if matched is None:
            presented = self.headers.get("Authorization", "")
            finger = (presented[7:] if presented.startswith("Bearer ") else presented)[:FORENSICS_FINGER]
            _probe(method, finger, "invalid or missing token (401)", fail=True)
            # J42: the 401 names its own fix. Two cases, two fixes: a request that brought no bearer at
            # all (a connector that only takes a URL can never reach this bridge: it shows the tools its
            # registration listed and then fails every call here), and a bearer that matched no live
            # worker (the bridge restarted under it, or the token was rotated).
            if not presented:
                self.send_json(401, "invalid or missing token (401): this request carried no bearer - the "
                                    "chat's MCP connector must send `Authorization: Bearer <token>`, the token "
                                    "`decomp vibe` printed for it. A connector that only takes a URL cannot "
                                    "reach this bridge.",
                                {"WWW-Authenticate": 'Bearer realm="decompdecomp-vibe"'})
                return
            self.send_json(401, "invalid or missing token (401): the bearer presented matches no live worker "
                                "- the bridge died with its tunnel, or the token changed. `decomp vibe --status` "
                                "prints every live worker's URL and token again (read-only); `decomp vibe` starts "
                                "a fresh bridge if the address changed.",
                            {"WWW-Authenticate": 'Bearer realm="decompdecomp-vibe"'})
            return
        auth, finger = matched
        body = self.read_body()
        headers = {name: value for name, value in self.headers.items() if name.lower() not in STRIP_REQUEST}
        headers["Host"] = f"127.0.0.1:{port}"  # the app allows only its own host headers, by design
        headers["Authorization"] = auth
        headers["Accept-Encoding"] = "identity"

        # H5, the bridge connection pool: H4 made the answers persistent, but every pass still
        # dialed the app and hung up — the loopback TCP handshake is small, yet a fleet day pays
        # it once per tool call, and the app pays the accept. Now every worker banks its own
        # upstream connections: the borrow above hands back the banked one (pinged through
        # /health first, so a stale or half-closed bank is replaced without the caller noticing)
        # or dials fresh, and a pass that read its whole answer and found the app willing to keep
        # the connection banks it for the worker's next call. One banked connection may serve a
        # whole session's chatter; a stale one never costs a request twice (the ping decides
        # BEFORE the real request is sent, and a failed fresh dial is today's 503, exactly).
        conn = None  # stays None if _borrow itself fails: the 503 path below must not shelve it
        carried = False  # J18: this pass opened the client's answer early and frames the app's late one
        began_flight = self.proxy.begin_flight()  # J18: in-flight counts climb where a wedge builds
        response = None
        try:
            conn = self.proxy._borrow(finger, port)
            conn.putrequest(method, "/mcp", skip_host=True, skip_accept_encoding=True)
            for name, value in headers.items():
                conn.putheader(name, value)
            conn.putheader("Content-Length", str(len(body)))
            conn.putheader("Accept-Encoding", "identity")
            conn.endheaders(message_body=body or None)  # J35: the test answers to truth
            # J18 (the carriage): the eager window. An instant answer (initialize, a refusal, a small
            # tool) starts speaking within EAGER_S and forwards EXACTLY as before — honest status,
            # today's framing, nothing changes. A silent upstream at the window's end is a long tool
            # call (a compile answers in minutes), and the free tunnel behind this proxy gives up on
            # a silent origin long before that — the whole 502-then-401 class. So the client's answer
            # starts NOW: 200, an event-stream, the keepalive watchdog. The app's late answer rides
            # home as one MCP message frame; the tunnel never learns the app was slow.
            sse_client = "text/event-stream" in self.headers.get("Accept", "")
            # the eager window only for SSE-accepting POSTs (a tool call an SSE reader can carry);
            # every other pass (GETs, HEADs, json-only clients) waits the stuck ceiling
            eager_pass = method == "POST" and sse_client
            conn.sock.settimeout(self.proxy.eager if eager_pass else self.proxy.stuck)
            try:
                response = conn.getresponse()
            except TimeoutError:
                if not eager_pass:
                    raise  # silent past the stuck ceiling: a wedge, answered by the 504 path below
                carried = True  # the eager window lapsed: a long answer, carried from here on
            if not carried and conn.sock is not None:
                conn.sock.settimeout(None)  # from here reads never time out: the answer's body can run long
                # a "Connection: close" answer handed the socket to its response (http.client):
                # there is nothing left to un-time; the body reads through the response itself
        except TimeoutError:  # J18: the stuck ceiling — a silent upstream past STUCK_S is a wedge, and it says so
            if conn is not None:
                conn.close()
            self.proxy._drain_shelf(finger)  # a wedged app's banked connections are suspect: none of them banks again
            _probe(method, finger,
                   f"stuck pass (504 after {(time.monotonic() - began_flight):.1f} s waiting for the app to start answering)",
                   fail=True)
            self.proxy.end_flight(began_flight)
            self.send_json(504, "decompdecomp has not started answering. Its wedge is named in the app's log "
                                "(the forensic lines); when it resumes, this tool call can be retried.")
            return
        except (OSError, httpclient.HTTPException):
            # an upstream that hung up mid-pass — a reset, a timeout, or a bare EOF (BadStatusLine,
            # H5+ again) — answers as today's 503 rather than dropping the pass on the floor: the
            # request is never sent twice, but the caller is told, instead of the thread dying
            if conn is not None:
                conn.close()
            _probe(method, finger, f"upstream connect failed (503, {1000 * (time.monotonic() - begun):.0f} ms in)", fail=True)
            self.proxy.end_flight(began_flight)
            self.send_json(503, "decompdecomp is not answering. Is the app running? Start it with `decomp`.")
            return
        if carried:
            # J18 (the carriage): the client's answer started when the eager window lapsed — the
            # keepalive comments below hold the tunnel open — and the app's late answer rides home
            # as one MCP message frame (or, an SSE answer from the app, streams through raw). CF
            # never learns the app was slow; the pass's forensic line names what it carried.
            reusable = False
            progress = threading.Event()
            stopped = threading.Event()
            wlock = threading.Lock()
            keepalives = [0]
            sent = 0  # payload bytes out, framing excluded

            # the client's answer begins here: 200, an event-stream, chunked framing, flushed at
            # once — the tunnel sees traffic the moment the eager window lapses, never past the
            # edge's patience
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.flush()

            def _beat():  # the same watchdog the chunked branch runs, on the knob's pace  # J29: the house line lands
                """The chunked branch's keepalive watchdog on the knob's pace."""
                while not stopped.is_set():
                    if progress.wait(self.proxy.keepalive):
                        progress.clear()
                        continue
                    with wlock:
                        if stopped.is_set():
                            return
                        try:
                            self._write_chunk(b": keepalive\n\n")
                            self.wfile.flush()
                            keepalives[0] += 1
                        except OSError:
                            return  # the client left; the loop below ends on its own

            threading.Thread(target=_beat, daemon=True).start()
            try:
                conn.sock.settimeout(self.proxy.stuck)  # the ceiling while carried: a wedge ends this carriage, not the client's day
                response = conn.getresponse()
                conn.sock.settimeout(None)  # the answer's body can run long, exactly like every pass
                upstream_sse = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() == "text/event-stream"
                if upstream_sse:
                    while True:
                        chunk = response.read1(self.proxy.chunk)
                        if not chunk:
                            break
                        with wlock:
                            self._write_chunk(chunk)
                        self.wfile.flush()
                        sent += len(chunk)
                        progress.set()
                else:
                    payload = response.read()  # the app's whole answer, framed as one MCP message
                    said = _upstream_said(getattr(response, 'status', 0), payload)  # J42: what the upstream itself said — a bare 4xx is never the caller's only clue
                    if not payload and said:  # J42: a refusal with nothing to frame still says who said it
                        payload = json.dumps({"jsonrpc": "2.0", "id": None,
                                             "error": {"code": -32003,
                                                       "message": f"the app answered "
                                                                  f"{getattr(response, 'status', 0)} with an empty "
                                                                  f"body{said}"}}).encode()
                    if payload:
                        frame = b"event: message\n" + b"".join(b"data: " + line + b"\n" for line in payload.split(b"\n")) + b"\n"
                        with wlock:
                            self._write_chunk(frame)
                        self.wfile.flush()
                        progress.set()
                    sent = len(payload)
                with wlock:
                    self.wfile.write(b"0\r\n\r\n")  # the stream is done; the socket is not
                self.wfile.flush()
                reusable = not response.will_close
                _probe(method, finger,
                       f"carried: upstream status {getattr(response, 'status', 0)} after "
                       f"{time.monotonic() - begun:.1f} s, {sent} bytes, {keepalives[0]} keepalives",
                       forensics=self.proxy.forensics)
            except TimeoutError:
                # silent past the stuck ceiling even carried — the wedge says so as an honest
                # error frame, and the client learns instead of watching comments forever
                error = json.dumps({"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32001,
                                              "message": f"decompdecomp has not started answering in "
                                                         f"{self.proxy.stuck:.0f} s; its wedge is named in the "
                                                         f"app's forensic log. Retry when it resumes."}}).encode()
                frame = b"event: message\n" + b"".join(b"data: " + line + b"\n" for line in error.split(b"\n")) + b"\n"
                with wlock:
                    self._write_chunk(frame)
                    self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
                conn.close()
                self.proxy._drain_shelf(finger)
                _probe(method, finger,
                       f"carriage stuck ({time.monotonic() - begun:.1f} s, no upstream answer; error frame out, "
                       f"{sent} bytes carried first)", fail=True)
            except (BrokenPipeError, ConnectionResetError):
                _probe(method, finger,
                       f"reset mid-carriage: {sent} bytes out, {time.monotonic() - begun:.2f} s in, "
                       f"{keepalives[0]} keepalives", fail=True)
                reusable = False
            except (OSError, httpclient.HTTPException):
                # the app hung up mid-carriage: an honest error frame ends the stream, the pass
                # leaves its forensic line, and nothing banks from a dead pass
                error = json.dumps({"jsonrpc": "2.0", "id": None,
                                    "error": {"code": -32002,
                                              "message": "decompdecomp closed the connection mid-answer. "
                                                         "Retry the call when it resumes."}}).encode()
                frame = b"event: message\n" + b"".join(b"data: " + line + b"\n" for line in error.split(b"\n")) + b"\n"
                with wlock:
                    self._write_chunk(frame)
                    self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
                conn.close()
                _probe(method, finger,
                       f"carriage lost upstream ({1000 * (time.monotonic() - begun):.0f} ms in, {sent} bytes out)",
                       fail=True)
            finally:
                stopped.set()
                progress.set()  # wake the watchdog so it can leave
                self.proxy.end_flight(began_flight)
                self.proxy._shelve(finger, conn, port, reusable)
            return
        first_byte = time.monotonic() - begun  # headers back: the wait a 502 from the edge hides
        reusable = False  # set when the answer was fully read on a connection the app kept open

        # H4, keep-alive answers off the bridge: every answer used to close the socket (a streaming
        # body had no frame, so closing it was the only delimiter), which cost the tunnel a fresh
        # connection per tool call. Two shapes frame the answer instead, and the socket stays open
        # under HTTP/1.1: an event-stream answer keeps streaming as it happens (read1, one chunk per
        # upstream burst, chunked transfer encoding) and every other answer is buffered only long
        # enough to forward its TRUE Content-Length — so nothing the app (or a middlebox) says can
        # truncate what close-delimiting allowed. The persistence cuts both ways, so answers that
        # never read the request body (refusals, 404s, OPTIONS) drain it first — drain_request(),
        # called from send_json and send_simple — because a leftover body would prefix the next
        # request line on the same socket and desync it.

        # An idle stream is a dead stream where quick tunnels are concerned: Cloudflare drops an
        # HTTP connection that stays silent for minutes, and an SSE answer that waits (the
        # streamable-HTTP notifications channel between tool calls) is exactly that. So an
        # event-stream answer gets a heartbeat: a watchdog thread that writes a ": keepalive"
        # comment as its own chunk (a comment starts with ':', so no client parses it; the refresh
        # is for the tunnel) whenever KEEPALIVE_S seconds pass without a chunk. Answers that are
        # framed by length never get one: their bytes must arrive exactly as the app wrote them.
        chunked_answer = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() == "text/event-stream" and method != "HEAD"
        progress = threading.Event()
        stopped = threading.Event()
        wlock = threading.Lock()  # a comment and a chunk never share the wire
        keepalives = [0]  # the watchdog's own count of the comments it sent; the forensic line carries it
        if chunked_answer:
            def beat():  # J29: the house line lands
                """The keepalive watchdog: a comment chunk when real news lags."""
                while not stopped.is_set():
                    if progress.wait(KEEPALIVE_S):
                        progress.clear()
                        continue
                    with wlock:
                        if stopped.is_set():
                            return
                        try:
                            self._write_chunk(b": keepalive\n\n")
                            self.wfile.flush()
                            keepalives[0] += 1  # counted under wlock: never a half-comment
                        except OSError:
                            return  # the client left; the streaming loop ends on its own
            threading.Thread(target=beat, daemon=True).start()

        # A HEAD gets its headers (and the honest length of what a GET would return) but never a
        # body: a persistent connection desyncs on anything written past the headers.
        payload = b"" if chunked_answer else response.read()
        if not chunked_answer:
            reusable = not response.will_close  # H4 made the app's verdict honest; H5 trusts it
        sent = 0  # payload bytes this pass handed the client (framing excluded: H1's line stays comparable)
        try:
            self.send_response(response.status)
            for name, value in response.getheaders():
                if name.lower() not in STRIP_RESPONSE:
                    self.send_header(name, value)
            if chunked_answer:
                self.send_header("Transfer-Encoding", "chunked")
            else:
                self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if chunked_answer:
                while True:
                    # read1: whatever the app has written so far, so SSE events pass through as they happen
                    # (read(n) would wait for n bytes or the end)
                    chunk = response.read1(self.proxy.chunk)  # J5: the settings home sizes the buffer, the env var still overrides
                    if not chunk:
                        break
                    with wlock:
                        self._write_chunk(chunk)
                    self.wfile.flush()
                    sent += len(chunk)
                    progress.set()
                with wlock:
                    self.wfile.write(b"0\r\n\r\n")  # the terminating zero chunk: the stream is done, the socket is not
                self.wfile.flush()
                reusable = not response.will_close  # the upstream read ran to its end; the app decides the rest
            else:
                if method != "HEAD":
                    self.wfile.write(payload)
                    sent = len(payload)
            _probe(method, finger,
                   f"pass: connect ok, first byte {first_byte:.3f} s, stream {time.monotonic() - begun:.3f} s, "
                   f"{sent} bytes, {keepalives[0]} keepalives", forensics=self.proxy.forensics)  # J5: the settings home decides, the env var still overrides
        except (BrokenPipeError, ConnectionResetError):
            _probe(method, finger,
                   f"reset mid-stream: {sent} bytes out, {time.monotonic() - begun:.2f} s in, "
                   f"{keepalives[0]} keepalives", fail=True)
        finally:
            stopped.set()
            progress.set()  # wake the watchdog so it can leave
            self.proxy.end_flight(began_flight)  # J18: this pass is no longer in flight
            self.proxy._shelve(finger, conn, port, reusable)  # bank for the worker's next call, or close

    def _write_chunk(self, data: bytes) -> None:
        """One chunked-transfer chunk: the wire's frame around bytes that must arrive exactly as
        they were written on the other side — SSE events exactly as the app wrote them, a keepalive
        comment exactly as the watchdog writes it. The frame never touches the payload."""
        self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))


class VibeSession:
    """The app's own bridge: a loopback proxy plus one quick tunnel shared by its workers, run inside
    the app process so no terminal has to stay open. Each worker is one AI chat: its own bearer token
    (what the chat holds) and its own manual MCP connection (its agent identity in the app, one
    project each), so several chats can work at once, on the same project or on different ones. The
    first worker opens the tunnel, the last one out closes it, and quitting the app ends everything
    but the named workers' identity: a sidecar next to the app's own server.json remembers each one's
    number and bearer token, so a restart hands them back (a deliberate stop retires them); the
    connections' tokens live only in this object's memory. Since J15, that memory is the only thing
    a restart loses: a boot that finds the sidecar re-opens the bridge by itself, and each remembered
    worker re-registers on its first request (authorize()'s resurrection), behind the very bearer its
    chat already holds — the fleet's restore is one URL re-paste, not twenty re-adds."""

    def __init__(self, server_json: Path, log: Callable[[str], None] = print):  # J29: the house line lands
        """A vibe session's card: the bridge, the shared tunnel, the workers by token."""
        self.server_json, self._log = server_json, log
        self._lock = threading.RLock()
        self._proxy: VibeProxy | None = None
        self._tunnel = None  # a collab.Tunnel (the app's own pinned cloudflared), shared by every worker
        self._workers: dict[str, dict] = {}  # bridge token -> {id, slug, connection}
        self._ids = 0
        self._tunnelled = True  # decided by the first worker (a local-only bridge serves no tunnel)
        # W5 (decomp-vibe-stable.patch): the app-side sidecar, in the app's own trust domain (its
        # tokens never ride the tunnel) — a named worker's identity survives a bridge restart.
        self._saved = server_json.parent / "vibe-workers.json"
        # J15 (decomp-vibe-reconnect.patch): the app pair a resurrecting worker needs (manual_mcp's
        # registry and the settings it appends to), re-stored on every /api/vibe route call; the
        # watcher thread that reopens a dead tunnel.
        self._net: object | None = None
        self._settings: object | None = None
        self._watch: threading.Event | None = None
        self._reopen_fails = 0  # J18: consecutive tunnel reopen failures; two or more name themselves

    def rebind(self, net: object, settings: object) -> None:
        """The app pair a resurrection mints its connection through (routes/state.py re-stores these
        on every /api/vibe route call, so a restarted app rebinds on its first page view)."""
        with self._lock:
            self._net, self._settings = net, settings

    def open_tunnel(self, port: int, log: Callable[[str], None]):
        """The same quick tunnel a collab room opens (collab.Tunnel: free, no account, auto-installed).
        J18: a stored cf_token opens a NAMED tunnel instead (NamedTunnel) — a stable address that
        lives in the Cloudflare dashboard, not its stdout, so rotations and restarts end the
        re-paste ritual for good."""
        from . import collab

        tok = _cf_token(_settings_at(self.server_json))
        if tok:
            return NamedTunnel(port, tok)
        return collab.Tunnel(port)

    def _tunnel_ok(self) -> bool:  # J29: the house line lands
        """Whether the tunnel honestly serves: named and dashboard-known, or quick with a live URL."""
        if getattr(self._tunnel, "named", False):
            return True  # J18: a named tunnel's URL lives in the Cloudflare dashboard, not its stdout
        return self._tunnel is not None and bool(self._tunnel.url) \
            and (self._tunnel.proc is None or self._tunnel.proc.poll() is None)

    # -- J15: the bridge endures its restart --------------------------------

    def autostart(self, port: int = 7790) -> bool:
        """A boot that finds remembered workers re-opens the bridge without any live ones: the
        sidecar's fleet restores itself one request at a time (each remembered chat re-registers on
        its first call, and until then the bridge answers with honest 401s). False (and nothing
        opened) when there is nothing to resurrect; a tunnel that fails to open is logged and left
        to the watcher, which retries — a boot never blocks on the internet."""
        log = self._log
        with self._lock:
            if self._proxy is not None or not self._load_saved():
                return False
            self._proxy = VibeProxy(self.server_json, port=port, log=log)
            self._proxy.resurrect = self.resurrect
            self._proxy.start()
            self._tunnelled = True
            self._start_watch(log)
            try:
                t = self.open_tunnel(self._proxy.port, log)
                t.start(log=log)
                self._tunnel = t
            except BaseException as e:  # the watcher retries; the loopback bridge already serves
                log(f"vibe autostart: tunnel stays down ({e}); the watcher will retry")
            log("vibe bridge autostarted: remembered workers resurrect on their first request")
            return True

    def resurrect(self, presented: str) -> str | None:
        """J15: a bearer that matches no live token, tried against the sidecar. A remembered token
        (one held by an offline known worker on a row that names its project) re-registers that
        worker on the spot: a fresh manual MCP connection is minted with its remembered name,
        injected through the very bridge token its chat already holds, and the worker row returns
        under its remembered number. Returns the new connection's app token, or None when the
        bearer names nothing (the caller answers the same 401 as before)."""
        with self._lock:  # one resurrection at a time: a double presentation is served once
            if self._proxy is None or self._net is None or self._settings is None or not presented:
                return None
            live = set(self._proxy.tokens)
            for label, row in self._load_saved().items():
                if not (isinstance(row, dict) and isinstance(row.get("id"), int)
                        and isinstance(row.get("token"), str) and bool(row["token"])
                        and isinstance(row.get("slug"), str) and bool(row["slug"])):
                    continue  # a mangled or pre-J15 row: unresurrectable, and an honest 401 says so
                if row["token"] in live or not hmac.compare_digest(row["token"], presented):
                    continue
                if any(w.get("name") == label for w in self._workers.values()):
                    continue  # the name is already live: the row waits (a shared label keeps one chat)
                from . import manual_mcp
                item = manual_mcp.create(self._net, self._settings, row["slug"], label)
                self._proxy.add(item["token"], row["token"])
                if any(w["id"] == row["id"] for w in self._workers.values()):
                    self._ids += 1
                    worker_id = self._ids
                else:
                    worker_id = row["id"]
                self._ids = max(self._ids, worker_id)
                self._workers[row["token"]] = {"id": worker_id, "slug": row["slug"],
                                              "connection": item["id"], "name": label}
                self._log(f"vibe worker {worker_id} ({label}) re-registered itself after a restart")
                if self._watch is None:
                    self._start_watch(self._log)  # a session resurrected into a watch-less bridge
                return item["token"]
            return None

    def _start_watch(self, log: Callable[[str], None]) -> None:
        """The one watcher thread per bridge."""
        self._stop_watch()
        self._watch = threading.Event()
        threading.Thread(target=self._watch_loop, args=(self._watch, log),
                         daemon=True, name="vibe-watch").start()

    def _stop_watch(self) -> None:  # J29: the house line lands
        """Stop the session's tunnel watch: set and forget."""
        if self._watch is not None:
            self._watch.set()
            self._watch = None

    def _watch_loop(self, stop: threading.Event, log: Callable[[str], None]) -> None:
        """J15's tunnel watchdog: a quick tunnel's cloudflared can die on its own (a crash, a
        Cloudflare hiccup, the machine's network changing hands), and its URL is only ever minted
        fresh — the bridge stays loopback-alive while the watcher reopens the tunnel a watch tick
        later, autostarted or crewed alike. The URL it prints on a rotation is the one re-paste every
        connector owes."""
        while not stop.wait(WATCH_S):
            with self._lock:
                if self._proxy is None or not self._tunnelled:
                    continue  # no bridge to keep a tunnel behind
                if not self._workers and not self._load_saved():
                    continue  # nothing to serve: a stopped bridge closes the tunnel on its way out
                if self._tunnel is not None and self._tunnel_ok():
                    continue
                log("vibe tunnel is down: reopening (a new URL needs a re-paste in every connector)")
                if self._tunnel is not None:
                    try:
                        self._tunnel.stop()
                    except Exception as e:
                        logging.getLogger("decompdecomp").debug("tunnel didn't stop cleanly: %s", e)  # J20: the miss speaks once in a log line, not in silence
                        pass
                try:
                    t = self.open_tunnel(self._proxy.port, log)
                    t.start(log=log)
                    self._tunnel = t
                    self._reopen_fails = 0
                    log(f"vibe tunnel reopened: {t.url}")
                    # J18: a reopened tunnel is verified, not assumed — the rotation is only
                    # announced once the new URL actually answers, so a re-paste lands on a
                    # tunnel that carries (silent on a failed check: the next watch tries again)
                    url = getattr(t, "url", None) or ""
                    if getattr(t, "named", False) or url.startswith("https://"):
                        begun = time.monotonic()
                        try:
                            import urllib.request
                            with urllib.request.urlopen(f"{url}/healthz", timeout=6) as r:  # J33: the f-string gathers the pieces
                                ok = r.status == 200 and r.read(1) is not None
                        except BaseException:
                            ok = False
                        if ok:
                            log(f"vibe tunnel check: the reopened tunnel answers ({1000 * (time.monotonic() - begun):.0f} ms)")
                except BaseException as e:
                    self._reopen_fails += 1
                    again = f" — {self._reopen_fails} in a row (is cloudflared or the network alive?)" \
                        if self._reopen_fails >= 2 else ""
                    log(f"vibe tunnel reopen failed ({e}); retrying next watch{again}")

    def _load_saved(self) -> dict[str, dict]:
        """The sidecar's content: worker name -> {id, token, slug} (J15 grew the slug: the project a
        resurrection re-registers the worker on; a row without one is a pre-J15 leftover, kept but
        not resurrectable). A missing, unreadable or mangled sidecar reads as empty (identity then
        rebuilds from scratch; a broken file never stops the bridge)."""
        try:
            data = json.loads(self._saved.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save_saved(self, saved: dict[str, dict]) -> None:
        """The whole sidecar, rewritten (it is tiny: a fleet-sized handful of names)."""
        try:
            tmp = self._saved.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(saved, indent=1), encoding="utf-8")
            os.replace(tmp, self._saved)  # J19: atomic — a crash mid-write never leaves a half-written sidecar under a working one's name
        except OSError as e:
            self._log(f"cannot update {self._saved.name}: {e}")  # unreadable next time: fresh identities

    def status(self) -> dict:
        """What the Agents & models page and `decomp vibe` show: the shared URL and, per worker, its
        own bearer token (the connections' tokens never leave this object).

        J15: `bridge` tells a bridge with no live workers from no bridge at all (an autostarted one
        serves the sidecar's remembered fleet, resurrecting each worker on its first request), and
        `known` names the remembered-but-offline workers: their number, project and token, so a
        restarted app says what it still owes instead of answering nothing."""
        with self._lock:
            live = set(self._proxy.tokens) if self._proxy is not None else set()
            known = [{"id": row["id"], "name": label, "slug": row.get("slug") or "", "token": row["token"]}
                     for label, row in self._load_saved().items()
                     if isinstance(row, dict) and isinstance(row.get("id"), int)
                     and isinstance(row.get("token"), str) and bool(row["token"])
                     and row["token"] not in live]
            if not self._workers:
                inflight, oldest = self._proxy.flights() if self._proxy is not None else (0, 0.0)
                out = {"running": False, "workers": [], "bridge": self._proxy is not None, "known": known,
                       "inflight": inflight, "oldest_pass_s": round(oldest, 1)}
                if self._proxy is not None:
                    public = self._tunnel_ok()
                    if public and getattr(self._tunnel, "named", False) and not self._tunnel.url:
                        url = "the stable address your Cloudflare dashboard names (named tunnel)"
                    else:
                        url = f"{self._tunnel.url}/mcp" if public else self._proxy.url()  # J33: the f-string gathers the pieces
                    out["url"] = url
                    out["local"] = self._proxy.url()
                    out["public"] = public
                return out
            inflight, oldest = self._proxy.flights()
            public = self._tunnel_ok()
            if public and getattr(self._tunnel, "named", False) and not self._tunnel.url:
                url = "the stable address your Cloudflare dashboard names (named tunnel)"
            else:
                url = f"{self._tunnel.url}/mcp" if public else self._proxy.url()  # J33: the f-string gathers the pieces
            return {"running": True, "url": url, "local": self._proxy.url(), "public": public,
                    "bridge": True, "known": known,
                    "inflight": inflight, "oldest_pass_s": round(oldest, 1),
                    "workers": [{"id": w["id"], "slug": w["slug"], "connection": w["connection"],
                                 "name": w.get("name") or "", "token": t}
                                for t, w in self._workers.items()]}

    def running(self) -> bool:  # J29: the house line lands
        """Whether any worker rides the bridge."""
        return bool(self._workers)

    def add_worker(self, app_token: str, slug: str, connection_id: int, port: int = 7790,
                   tunnel: bool = True, name: str = "", log: Callable[[str], None] | None = None) -> dict:
        """One more AI chat: a bearer token mapped to a fresh connection's token (routes/state.py
        creates that connection and revokes it if anything here fails), and its label (`name`: what this
        worker is called in the app's claims, notes and matches). A named worker the sidecar remembers
        returns as itself — its number and its token, the fleet restore — unless that name is already
        live in this bridge (two chats, one label: fresh tokens, the first pairing stays remembered).
        Returns the bridge's status, with the new worker in `worker`."""
        log = log or self._log
        with self._lock:
            started_proxy = False
            if self._proxy is None:
                self._proxy = VibeProxy(self.server_json, port=port, log=log)
                self._proxy.resurrect = self.resurrect  # J15: a remembered token re-registers itself
                self._proxy.start()
                self._tunnelled = tunnel
                started_proxy = True
                self._start_watch(log)
            try:
                if self._tunnelled and not self._tunnel_ok():
                    t = self.open_tunnel(self._proxy.port, log)
                    t.start(log=log)  # raises when the internet (or cloudflared) lets us down
                    self._tunnel = t
            except BaseException:
                if started_proxy:  # the bridge was opened for this worker alone: close it again
                    self._stop_watch()
                    self._proxy.stop()
                    self._proxy = None
                raise
            name = (name or "").strip()[:40]
            saved = self._load_saved()
            old = saved.get(name) if name else None
            remembered = isinstance(old, dict) and isinstance(old.get("id"), int) \
                and isinstance(old.get("token"), str) and bool(old["token"]) \
                and old["token"] not in self._proxy.tokens \
                and name not in {w.get("name") for w in self._workers.values()}
            if remembered:
                # the fleet restore: the same worker back after a bridge restart — its number and its
                # token return, so its chat needs no re-paste; the fresh connection's app token is
                # injected behind the same bridge token.
                token = self._proxy.add(app_token, old["token"])
                if any(w["id"] == old["id"] for w in self._workers.values()):
                    # J15: an unnamed worker took the remembered number first (its issue was fresh
                    # ids from a count, not the sidecar's) — the twin keeps it, the ghost takes
                    # the next fresh one rather than two workers sharing a number.
                    self._ids += 1
                    worker_id = self._ids
                else:
                    worker_id = old["id"]
                self._ids = max(self._ids, worker_id)
                if old.get("slug") != slug:  # the remembered spelling now names its own project
                    saved[name] = dict(old, slug=slug)
                    self._save_saved(saved)
            else:
                token = self._proxy.add(app_token)
                self._ids += 1
                worker_id = self._ids
                if name and not isinstance(old, dict):
                    # a first spelling (or a retired identity's fresh start): the sidecar remembers
                    # this pairing for the next restart (J15: with its project, so a resurrection
                    # knows what to re-register; the pairing is per name, not per project).
                    saved[name] = {"id": worker_id, "token": token, "slug": slug}
                    self._save_saved(saved)
            self._workers[token] = {"id": worker_id, "slug": slug, "connection": connection_id,
                                    "name": name}
            status = self.status()
            status["worker"] = next(w for w in status["workers"] if w["token"] == token)
            return status

    def remove_worker(self, worker_id: int) -> int | None:
        """One worker out: returns its connection's id (for revocation), or None when there is no such
        worker. The last one out closes the tunnel and the proxy with it. A stopped named worker is
        also forgotten by the sidecar when its label's last chat is gone — a deliberate stop retires
        the identity, so its next start mints a fresh token (a shared label's surviving twin keeps
        the pairing)."""
        with self._lock:
            for token, w in self._workers.items():
                if w["id"] == worker_id:
                    self._proxy.remove(token)
                    del self._workers[token]
                    if w.get("name") and w["name"] not in {x.get("name") for x in self._workers.values()}:
                        saved = self._load_saved()
                        if saved.pop(w["name"], None) is not None:
                            self._save_saved(saved)
                    if not self._workers:
                        if self._tunnel is not None:
                            self._tunnel.stop()
                        self._stop_watch()
                        self._proxy.stop()
                        self._proxy = self._tunnel = None
                    return w["connection"]
            return None

    def stop(self, clear_saved: bool = False) -> list[int]:
        """Every worker out, the bridge with them. The connections' ids, for their revocation.
        The sidecar survives a plain stop (a quit or a crash only restarts the bridge: named workers
        then come back as themselves) unless the caller retires it — clear_saved=True is the
        deliberate one (`decomp vibe --stop`, via routes/state.py)."""
        with self._lock:
            ids = [w["connection"] for w in self._workers.values()]
            if self._tunnel is not None:
                self._tunnel.stop()
            if self._proxy is not None:
                self._proxy.stop()
            self._stop_watch()
            self._proxy = self._tunnel = None
            self._workers = {}
            if clear_saved:  # every remembered identity goes: the next fleet is a fresh one
                try:
                    self._saved.unlink()
                except OSError as e:  # J19: a sidecar that survives its retirement is named, not silent
                    self._log(f"cannot retire {self._saved.name}: {e} (the next fleet inherits its names)")
            return ids


_SESSION: VibeSession | None = None


def session(server_json: Path, log: Callable[[str], None] = print) -> VibeSession:
    """The process's one VibeSession (the app's bridge outlives the pages and commands that ask for it)."""
    global _SESSION
    if _SESSION is None:
        _SESSION = VibeSession(server_json, log=log)
    return _SESSION


def stop_all() -> None:
    """What quit_app calls: the bridge's cloudflared is a child process and would otherwise outlive it."""
    global _SESSION
    if _SESSION is not None:
        _SESSION.stop()
