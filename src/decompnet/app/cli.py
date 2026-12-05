"""`decomp`: open decompdecomp in its window (starting the app, or bringing the running one's window to the front).

That's the one way to run it on a desktop. The other commands act on the app: `decomp stop`, `decomp update`,
`decomp setup` (the free compilers and tools), `decomp shortcut` (the apps menu entry). `decomp serve` is the app
itself with no window, for a machine without a desktop (a server in a colo): everything runs, and the GUI is paired
to a browser through an SSH tunnel (sessions.py). A development copy (run from a git checkout) is a separate app
with its own home, port and wine prefix, and never touches the installed one (edition.py).
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from collections import OrderedDict, deque
from pathlib import Path

from .. import hostenv
from . import edition, sessions, tray, window

PORTS_TO_TRY = 50
OLD_COOKIE = "decomp_live"  # 1.0.2 and older took the secret in this cookie
HEALTH_TIMEOUT_SECONDS = 1.5
QUIT_WAIT_SECONDS = 10
QUIT_POLL_SECONDS = 0.1
SHUTDOWN_GRACE_SECONDS = 3  # a signal's stop gives requests still running this long, then ends them (server_config)
READY_WAIT_SECONDS = 20
READY_POLL_SECONDS = 0.2
REQUEST_BODY_LIMIT = 80 * 1024 * 1024  # a game file sent by the GUI's import


def home_dir() -> Path:
    return edition.home_dir()


def use_own_wine_prefix() -> None:
    """Give a development copy a wine prefix of its own. Both copies share the toolchains folder, so without this
    they would share its `.wine`, and quitting one would run `wineserver -k` in the other's prefix, killing the
    compiles it was running. A release keeps the prefix existing installs have; an explicit
    $DECOMPNET_WINE_PREFIX (tests, a scratch home) stays."""
    if edition.DEV and not os.environ.get("DECOMPNET_WINE_PREFIX"):
        from .. import toolchains

        os.environ["DECOMPNET_WINE_PREFIX"] = str(toolchains.root() / ".wine-dev")


def _alive(port: int) -> bool:
    return _running_version(port) is not None


def _running_version(port: int) -> str | None:
    """The version of the decompdecomp answering on this port ("" when it doesn't say), or None."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=HEALTH_TIMEOUT_SECONDS) as r:
            data = json.loads(r.read())
            return str(data.get("version") or "") if data.get("app") == "decomp-wtf" else None
    except (OSError, ValueError):
        return None


def _version_key(v: str) -> tuple[int, ...]:
    from .updates import version_key  # one rule for which version is newer (pre-releases come before their release)
    return version_key(v)


def _call(info: dict, path: str, body: dict | None = None, timeout: float = 10) -> dict:
    """Call the running app's API as `decomp` itself: its user agent carries the secret from server.json (the
    user's own file, 0600), like the window's (window.token_of). The cookie carries it too, for a running 1.0.2 or
    older, which knew only that: without it, `decomp stop` and the installer couldn't stop the old app."""
    port = info["port"]
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"User-Agent": f"{window.TOKEN_AGENT}{info['secret']}", "X-Decomp": "1",
                                          "Cookie": f"{OLD_COOKIE}={info['secret']}",
                                          "Host": f"127.0.0.1:{port}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def _error_of(e) -> str:  # J19: the HTTP error's honest lines, whatever its body says
    """What a refused API call really said: the app's own error, or HTTP's words on a body that isn't JSON."""
    try:
        return json.loads(e.read() or b"{}").get("error") or str(e)
    except (OSError, ValueError, AttributeError):
        return str(e)


def _state(state_file: Path) -> dict | None:
    """The running app of this home, from its server.json: {port, secret, pid}, or None when none answers."""
    try:
        info = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) and _alive(info.get("port") or 0) else None


def replace_older(state_file: Path, log=print) -> dict | None:
    """The running app's {port, secret} when it's this version or newer. An older one (still running after an
    upgrade) is stopped, so the new version starts in its place: returns None then, and when nothing runs. One
    instance is one per home: a development copy (~/Decomp-dev) never meets the installed app (~/Decomp)."""
    prev = _state(state_file)
    if prev is None:
        return None
    running = _running_version(prev["port"]) or ""
    mine = __import__("decompnet").__version__
    if running == mine or _version_key(running) > _version_key(mine):
        return prev
    log(f"decompdecomp {running} is still running; restarting it as {mine}")
    try:
        _call(prev, "/api/quit", {})
    except OSError:
        pass
    for _ in range(int(QUIT_WAIT_SECONDS / QUIT_POLL_SECONDS)):
        if not _alive(prev["port"]):
            break
        time.sleep(QUIT_POLL_SECONDS)
    return None


def _listen(start: int, exact: bool = False) -> socket.socket:
    """A listening socket on 127.0.0.1, on the first free port from `start`, kept open and handed to the server: two
    instances starting at the same moment can't both pick the same port. `exact`: that port or nothing (a restart
    into an update keeps its port)."""
    for port in range(start, start + (1 if exact else PORTS_TO_TRY)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # the last run's connections linger in TIME_WAIT
        for _attempt in range(PORTS_TO_TRY if exact else 1):
            try:
                sock.bind(("127.0.0.1", port))
                sock.listen(128)
                return sock
            except OSError:
                time.sleep(READY_POLL_SECONDS if exact else 0)
        sock.close()
    raise SystemExit(f"port {start} is taken" if exact else "no free port for decompdecomp")


def _restart_state() -> dict | None:
    """Set by updates.restart: this process just became the new version and keeps the old one's port and secret."""
    raw = os.environ.pop("DECOMP_RESTART", "")
    try:
        data = json.loads(raw) if raw else None
        return data if isinstance(data, dict) and data.get("port") and data.get("secret") else None
    except ValueError:
        return None


def _open_when_ready(port: int) -> None:
    def wait():
        for _ in range(int(READY_WAIT_SECONDS / READY_POLL_SECONDS)):
            if _alive(port):
                window.open_app()
                return
            time.sleep(READY_POLL_SECONDS)
    threading.Thread(target=wait, daemon=True, name="open-window").start()


def _name_the_widths(net, boot_settings, log) -> None:  # J37/J39/J40/J43: the boot's own ledger
    """Every width the machine gives the app, one honest line each: the compile gate, the worker
    pool, the weigh lanes (where the compiles' own verdicts bank), the runner and the whole usable
    width they all size off - the reserves are per-lane and the lanes overlap, so when work exists
    the machine fills. The gpu's answer rides it too, said plainly: no lane runs there, the
    compilers are cpu-only binaries (wine, wibo, docker), so only a false promise could use one."""
    from .. import cores, linuxvm
    from . import workers
    from .support import lanes

    weigh = net.weigh_lanes if isinstance(getattr(net, "weigh_lanes", None), int) else cores.usable()
    slots = max(2, cores.usable())  # compiler.py's own slot gate, restated so the boot tells the truth
    runner = max(2, cores.usable() - 2)  # the runner's vCPUs: the width it takes when prepared
    if linuxvm.wanted():
        found, worn = linuxvm.shape()
        runner_note = (f"the mac runner wears {worn} vCPU(s) of the machine's {cores.total()} - "
                       "Prepare Linux runner re-shapes it (running jobs restart)"
                       if found and worn and worn < runner
                       else (f"the mac runner wears {worn} vCPU(s), matching the machine" if found and worn
                             else f"the mac runner takes {runner} vCPU(s) once prepared"))
    else:
        runner_note = "the mac runner: not this platform (Windows rides WSL, Linux runs native)"
    log.info("all the cores work: %d core(s) on the machine - %d background worker(s), %d weigh lane(s), "
             "%d compile slot(s), setup builds at -j%d; %s; the gpu has no lane in this toolchain - "
             "the compilers are cpu-only, said plainly",
             cores.total(), workers.WORKERS, weigh, slots, cores.usable(), runner_note)
    log.info("every core now: %d of %d core(s) behind the compile gate, %d worker and %d weigh lane(s), "
             "setup and forks builds at -j%d, the runner's %d vCPU(s) once prepared, the app's own "
             "thread lanes %d - the reserves are per-lane and the lanes overlap, so when work exists "
             "the machine fills",
             slots, cores.total(), workers.WORKERS, weigh, cores.usable(), runner,
             lanes(boot_settings, "thread_lanes", 40))  # J39/J40: every core now, the machine is read
    log.info("the judge lane: %d wide over %d usable core(s) - verdicts bank beside the compiles",
             weigh, cores.usable())  # J43


def run(args, serve: bool = False) -> int:
    import uvicorn

    from . import cleanup
    from .engine import RomNetwork
    from .server import build
    from .support import file_log

    use_own_wine_prefix()
    home = home_dir()
    internal = home / ".decomp"
    internal.mkdir(parents=True, exist_ok=True)
    log = file_log(internal / "logs" / "decomp.log")  # from the first line on: whatever stops the app is in it
    log.info("%s %s starting (%s)", edition.NAME, __import__("decompnet").__version__, sys.executable)
    if sys.platform == "win32" and not os.environ.get("DECOMP_HOME"):  # a test or experiment leaves the user's alone
        from .launcher import update_windows_command
        try:
            if updated := update_windows_command():
                log.info("updated the old decomp command: %s", updated)
        except OSError:
            log.exception("couldn't update the old decomp command")
    state_file = internal / "server.json"
    restarted = _restart_state()
    prev = None if restarted else replace_older(state_file)
    if prev and serve:  # one app per home: `decomp serve` again shows a fresh link to the running one
        try:
            code, why = _call(prev, "/api/pair", {}).get("code"), "it gave no code"
        except urllib.error.HTTPError as e:  # (404: the app with its own window, which has no sessions)
            code, why = None, "window" if e.code == 404 else f"it answered {e.code} {e.reason}"
        except (OSError, ValueError) as e:
            code, why = None, f"it didn't answer ({e})"
        if code:
            print(f"{edition.NAME} is already running; a fresh one-time link for the browser:\n"
                  f"  {link(prev['port'], code)}")
            return 0
        if why == "window":
            print(f"{edition.NAME} is already running with a window of its own: it doesn't pair browsers "
                  "(stop it with `decomp stop` to serve instead)")
            return 0
        print(f"{edition.NAME} is already running, but it couldn't make a link: {why}", file=sys.stderr)
        return 1
    if prev:
        try:
            shown = _call(prev, "/api/window", {})
        except (OSError, ValueError):
            shown = {}
        if shown.get("serve"):  # `decomp serve` runs it, with no window to open
            print(f"{edition.NAME} is already running with no window (`decomp serve`): run `decomp serve` again for "
                  "a link that pairs a browser")
        else:
            print(f"{edition.NAME} is already running"
                  + ("" if shown.get("window") else ": its window couldn't open (see above)"))
        return 0
    if not serve and window.wanted() and (why := window.missing()):
        log.error("no window: %s", why)
        print(why, file=sys.stderr)
        window.tell_desktop(f"{edition.NAME} can't open its window", why)
        if not restarted:
            return 1
        # an update from 1.0.2 landed here: quitting would stop the helpers mid-work; they carry on, and `decomp`
        # opens the window once the packages are in (Window.open looks again)

    sock = _listen(restarted["port"] if restarted else args.port, exact=bool(restarted))
    port = sock.getsockname()[1]
    secret = restarted["secret"] if restarted else secrets.token_urlsafe(24)
    state_file.write_text(json.dumps({"port": port, "secret": secret, "pid": os.getpid()}), encoding="utf-8")
    os.chmod(state_file, 0o600)
    cleanup.old_registrations(internal)
    net = RomNetwork(internal / "decomp.db", home)
    # J5 (the knobs' home)/H8: one settings.json read at boot sizes every lane and feeds the check below
    from .support import Settings, experimentalp, knob, lanes

    boot_settings = Settings(home / "settings.json")
    from . import precheck  # J58: the start checks the chain (101st patch)

    precheck.at_boot(net, boot_settings, log=log)  # every patch answers for itself before the server serves
    if experimentalp(boot_settings):  # J36 (the experimental unlock): its gate answers at boot, before the sweep
        net.experimental = True  # the verdict memo persists, and the store's commits stop waiting:
        net.store.unlock_disk()  # synchronous=NORMAL - the disk's flush no longer taxes every write
    pair = sessions.Sessions() if serve else None
    from . import tui  # (no Textual yet: tui/__init__.py imports it only when there's a terminal to show it in)

    # under `decomp serve`, whatever ends the process (Quit in the browser, `decomp stop`, an update's restart) first
    # gives the terminal back from the TUI, or the shell it ran in is left unusable
    mcp, manager, security, quit_app = build(net, internal, port, secret, pair=pair,
                                             on_exit=tui.release if serve else None,
                                             on_stay=tui.stay if serve else None)
    app = mcp.streamable_http_app(transport_security=security, max_request_body_size=REQUEST_BODY_LIMIT, host="127.0.0.1",
                                  event_store=ResumeStore(boot_settings),  # J5: the ring sizes follow the settings home
                                  retry_interval=knob(boot_settings, "resume_retry_ms"))  # H7: resumable streams
    app = ThreadLanesASGI(app, lanes(boot_settings, "thread_lanes", 40))  # H8: sized on the loop that serves
    if serve:
        return _serve(app, sock, port, secret, home, pair, restarted, quit_app)
    # with a tray icon, helpers kept working without the window have a way back to it
    window.IN_TRAY = tray.start(window.open_app, quit_app)
    print(f"{edition.NAME} {__import__('decompnet').__version__}\nyour projects: {hostenv.shown_path(home)}"
          + ("\nupdated and restarted" if restarted else "\nstop with Ctrl-C, or quit it in its window"), flush=True)
    http_impl, loop_impl = server_pair()  # H6: the boot line names the pair the server runs
    log.info("server: %s parser, %s loop", http_impl, loop_impl)
    print(f"server: {http_impl} parser, {loop_impl} loop"
          + ("" if (http_impl, loop_impl) == ("httptools", "uvloop")
             else " (the httptools/uvloop wheels are missing: pip install httptools uvloop gives the faster pair)"),
          flush=True)
    _name_the_widths(net, boot_settings, log)  # J37/J39/J40/J43: every width the machine gives, one honest line
    # (1.0.2 and older restart into a new version without saying: they had a browser tab, which can't follow)
    if not restarted or restarted.get("window", True):
        _open_when_ready(port)
    try:
        uvicorn.Server(server_config(app)).run(sockets=[sock])
    except Exception:  # quit_app ends the process at once: say why first, or the app just vanishes
        log.exception("the server stopped")
        traceback.print_exc()
    finally:
        quit_app()
    return 0


def _wait_for_a_signal() -> None:
    """For ever, a second at a time. Python runs a signal's handler on the main thread between waits; on Windows, a
    wait with no end (threading.Event().wait()) runs none, so Ctrl-C and Ctrl-Break would never stop the app."""
    while True:
        time.sleep(1)


def _serve(app, sock, port: int, secret: str, home: Path, pair, restarted, quit_app, wait=None) -> int:
    """`decomp serve` from here: the server in a background thread, the TUI in this terminal (tui/__init__.py).

    In the TUI, `q` (or Ctrl-C) and its "stop everything?" stop the app. When the TUI ends any other way (a bug in
    it), or this isn't a terminal at all (a service, a pipe), the app keeps serving: it prints the address and a
    browser link and waits for Ctrl-C. A signal from outside — `kill` (SIGTERM), the terminal going away (SIGHUP), an
    interrupt, Windows' Ctrl-Break (SIGBREAK) — stops it gracefully, as Quit does: helpers stopped, progress saved,
    the terminal given back."""
    import logging
    import signal

    import uvicorn

    from . import tui

    log = logging.getLogger("decompdecomp")  # (support.file_log set it up in run)
    stopping = threading.Lock()

    def stop_on(signum, frame) -> None:
        if stopping.acquire(blocking=False):  # (once: a second signal while it stops changes nothing)
            log.info("%s: stopping", signal.Signals(signum).name)
            threading.Thread(target=quit_app, name="stop", daemon=True).start()  # not here: the TUI's loop is

    for name in ("SIGTERM", "SIGHUP", "SIGINT", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop_on)
    server = uvicorn.Server(server_config(app))

    def serving() -> None:
        """The server's thread. If it ends (a failed start or lifespan, a crash), the app ends, as it did when the
        server ran on the main thread: otherwise the TUI would poll a dead server, or the printed link lead nowhere."""
        try:
            server.run(sockets=[sock])
        except BaseException:
            log.exception("the server stopped")
        else:
            log.error("the server stopped")
        if stopping.acquire(blocking=False):
            print("the server stopped (see the log): decompdecomp stops", file=sys.stderr, flush=True)
            quit_app()

    threading.Thread(target=serving, daemon=True, name="server").start()
    try:
        try:
            ended = tui.run(port, secret, pair.new_code, name=edition.NAME, home=hostenv.shown_path(home))
        except Exception:  # the TUI couldn't start: the browser can still reach the app, so it keeps serving
            log.exception("the TUI couldn't start")
            ended = "it couldn't start"
        if ended == "stop":
            return 0  # (the finally below: decompdecomp and its agents stop, as the TUI asked first)
        if ended is not None:
            log.error("the TUI ended (%s); decompdecomp keeps serving the browser", ended)
            print(f"the TUI ended ({ended}: see the log); decompdecomp keeps running", flush=True)
        print(f"{edition.NAME} {__import__('decompnet').__version__}\nyour projects: {hostenv.shown_path(home)}"
              + f"\nserving the GUI to a browser through an SSH tunnel (ssh -L {port}:127.0.0.1:{port});"
              + f" open this link there, once, within {sessions.CODE_SECONDS // 60} minutes:\n  {link(port, pair.new_code())}"
              + "\n(`decomp serve` again, in another shell, shows a fresh one)"
              + ("\nupdated and restarted" if restarted else "\nstop with Ctrl-C"), flush=True)
        (wait or _wait_for_a_signal)()  # the server's thread serves; a signal ends the process (stop_on)
    except Exception:
        log.exception("the server stopped")
        traceback.print_exc()
    finally:
        if stopping.acquire(blocking=False):
            quit_app()
        else:  # a signal's stop, or the server's end, is ending the process already: wait for it, not a second stop
            (wait or _wait_for_a_signal)()
    return 0


class ThreadLanesASGI:
    """H8's thread_lanes, sized where anyio keeps it: the default to-thread limiter is a
    PER-EVENT-LOOP object that only exists inside a running loop. cli boots synchronously, before
    uvicorn's loop does, so sizing it at boot raised NoEventLoopError and the app died on the
    first install that wrote the setting (thread_lanes 40, the installer's fleet settings).
    The wrapper sizes it exactly once on the server's first ASGI call — uvicorn's lifespan probe,
    which runs inside the loop and before the first request, so every to_thread call without its
    own limiter (the tools' light calls) rides the sized one; then it steps out of the way."""

    def __init__(self, app, lanes: int):  # J29: the house line lands
        """An ASGI wrapper sized with the app's own lane count."""
        self._app, self._lanes, self._sized = app, lanes, False

    async def __call__(self, scope, receive, send):  # J29: the house line lands
        """Set the thread limiter once, then serve the app on."""
        if not self._sized:
            self._sized = True
            try:
                import anyio
                anyio.to_thread.current_default_thread_limiter().total_tokens = self._lanes
            except (ImportError, AttributeError):  # J32: the miss says why once
                pass  # an anyio without the knob: its own default stands, honestly
        await self._app(scope, receive, send)


class ResumeStore:
    """H7: resumability on the notifications channel — the SDK transport's own designed hook
    (streamable_http_app(event_store=...), unused until now) instead of bridge surgery. Every
    event a stream answers is banked in a bounded per-stream ring; a dropped GET stream that
    reconnects with Last-Event-ID replays exactly what it missed instead of reconnecting blind,
    and the transport re-attaches the replayed stream live (the SDK does that itself once
    replay_events_after returns the stream id). Bounded twice, honestly: EVENTS_PER_STREAM per
    stream and STREAMS_KEPT streams overall (a quiet worker's old streams age out by touch
    order), and a replay whose anchor was evicted returns None — the SDK's own blind-reconnect
    path, so the worker loses only what the bound honestly dropped. Priming events (None
    messages) bank but never replay. Duck-typed to the SDK's EventStore (store_event -> EventId,
    replay_events_after -> StreamId | None): the transport reads .message/.event_id off what the
    callback gets, an import of the SDK's dataclass would cost the module an mcp import for a
    two-field shape."""

    EVENTS_PER_STREAM = int(os.environ.get("DECOMP_VIBE_EVENTS_PER_STREAM", "128"))  # H7's ring size, now a setting
    STREAMS_KEPT = int(os.environ.get("DECOMP_VIBE_STREAMS_KEPT", "256"))  # H7's bound, now a setting

    def __init__(self, settings=None):
        """J5 (the knobs' home): handed the boot settings, the ring sizes follow their settings keys
        (the env var still overrides, the defaults otherwise); without a settings object the
        shelves are exactly H7's reads — the class attributes stand untouched."""
        self._streams = OrderedDict()  # stream id -> deque[(event id, message)], oldest first
        self._index = {}  # event id -> stream id, so an anchor resolves without a scan
        if settings is not None:
            from .support import knob
            self.EVENTS_PER_STREAM = knob(settings, "events_per_stream")
            self.STREAMS_KEPT = knob(settings, "streams_kept")

    async def store_event(self, stream_id, message):
        """Banks one event (None = the SDK's priming marker) and returns its fresh event id."""
        ring = self._streams.get(stream_id)
        if ring is None:
            ring = deque(maxlen=self.EVENTS_PER_STREAM)
        else:
            self._streams.move_to_end(stream_id)  # touched: the stream ages out last
        self._streams[stream_id] = ring
        if len(ring) == ring.maxlen:  # the ring is about to evict its oldest: forget its anchor too
            self._index.pop(ring[0][0], None)
        event_id = uuid.uuid4().hex
        ring.append((event_id, message))
        self._index[event_id] = stream_id
        while len(self._streams) > self.STREAMS_KEPT:  # the overall bound: whole streams age out
            _, dead = self._streams.popitem(last=False)
            for old_id, _msg in dead:
                self._index.pop(old_id, None)
        return event_id

    async def replay_events_after(self, last_event_id, send_callback):
        """Replays the stream's events strictly after the anchor, in stored order, and returns the
        stream id the transport re-attaches; an evicted or foreign anchor is None (blind reconnect)."""
        stream_id = self._index.get(last_event_id)
        if stream_id is None:
            return None
        self._streams.move_to_end(stream_id)
        seen = False
        for event_id, message in self._streams[stream_id]:  # oldest first: strict storage order
            if seen:
                if message is not None:  # priming markers never replay
                    await send_callback(_ResumedEvent(message, event_id))
            elif event_id == last_event_id:
                seen = True
        return stream_id


class _ResumedEvent:
    """What replay hands the transport: the banked message and the event id it was banked under."""

    __slots__ = ("message", "event_id")

    def __init__(self, message, event_id):  # J29: the house line lands
        """A resumed event's card: its message and its id."""
        self.message, self.event_id = message, event_id


def server_pair() -> tuple[str, str]:  # H6: the named pair (86th patch)
    """The server's HTTP parser and event loop, named rather than left to uvicorn's silent "auto" —
    "auto" already picks the same pair when the wheels are importable, but nobody could see that: the
    app keeps uvicorn's logger at WARNING, so its own naming never printed. httptools (the C HTTP
    parser) and uvloop (the C event loop) when their wheels are there, today's honest h11/asyncio
    otherwise, and the boot line says which pair actually runs. A probe, never a crash."""
    import importlib.util

    def have(name):
        """Whether a module is here, imported or importable."""
        return name in sys.modules or importlib.util.find_spec(name) is not None

    return ("httptools" if have("httptools") else "h11", "uvloop" if have("uvloop") else "asyncio")


def server_config(app):
    """The web server's settings. Its own logging setup gives its loggers a terminal of their own, so an error
    inside it ("Exception in ASGI application") never reached the app's log: none of its own setup, then, and
    its messages go where every other one goes (support.file_log). No line per request: the page asks every second.
    When the server is stopped (Ctrl-C or `kill` to the app with a window, which uvicorn takes itself), the requests
    still running may finish, but only for SHUTDOWN_GRACE_SECONDS: a helper's open MCP stream, or a request that
    hangs, would otherwise keep the app up for good. `decomp stop`, and a signal to `decomp serve` (_serve), don't wait
    at all: quit_app ends the process."""
    import logging

    import uvicorn

    logging.getLogger("uvicorn").setLevel(logging.WARNING)
    http_impl, loop_impl = server_pair()  # H6: the named pair, not uvicorn's silent "auto"
    return uvicorn.Config(app, log_config=None, access_log=False, http=http_impl, loop=loop_impl,
                          timeout_graceful_shutdown=SHUTDOWN_GRACE_SECONDS)


def update_cmd(args) -> int:
    """Look for a newer decompdecomp and install it (the running app restarts into it)."""
    from . import updates

    running = _state(home_dir() / ".decomp" / "server.json")
    found = updates.check()
    cur = found["current"]
    where = f" ({cur['branch']} @ {(cur.get('commit') or '?')[:7]})" if cur["channel"] == "branch" else ""
    if found.get("error"):
        print(found["error"])
        return 1
    if not found["available"]:
        print(f"decompdecomp {cur['version']}{where} is up to date")
        return 0
    latest = found["latest"]
    print(f"update: {latest.get('version') or ''} {('@ ' + latest['commit'][:7]) if latest.get('commit') else ''}".strip())
    for note in found.get("notes") or []:
        print(f"  - {note}")
    if args.check:
        return 0
    if running:  # the app installs it and restarts itself
        try:
            _call(running, "/api/update", {"apply": True}, timeout=120)
        except urllib.error.HTTPError as e:
            raise SystemExit(_error_of(e)) from None
        print("decompdecomp is installing the update and restarts when it's done")
        return 0
    updates.install(found, log=print)
    print("updated")
    return 0


def install_info(args) -> int:
    """Remember how decompdecomp was installed (by the installers): where its updates come from."""
    from . import updates

    print(json.dumps(updates.record(args.channel, args.branch, args.commit, args.repo)))
    return 0


def setup(args) -> int:
    """Install what decompdecomp needs on this computer: the free compilers and the draft decompiler."""
    from .. import toolchains

    use_own_wine_prefix()
    plat = toolchains.current_platform()
    print(f"Setting up decompdecomp tools for {plat}")
    if why := toolchains.unsupported_cpu():
        print(f"  ! {why}: the games can be imported and looked at here, not matched")
    for tid in ("gcc-2.7.2-kmc", "m2c", "decomp-permuter", "objdiff-cli"):
        tc = toolchains.get(tid)
        if not tc.supported:
            print(f"  - {tc.name}: no build for {plat} (projects that need it can't be matched here yet)")
            continue
        try:
            toolchains.install(tid, log=lambda line: print(f"  {line}"))
        except Exception as e:  # keep going: the app shows what's missing
            print(f"  ! {tc.name}: {e}")
    print("  IDO (most first-party games) is proprietary: install it from the app if you accept its license.")
    if why := window.missing():
        print(f"  ! {why}")
    return 0


def stop(args) -> int:
    """Quit the running app of this home, and say so only once it has: it used to say "stopped" to a 1.0.2 app
    that refused the request and kept running."""
    running = _state(home_dir() / ".decomp" / "server.json")
    if running is None:
        print(f"{edition.NAME} is not running")
        return 0
    try:
        _call(running, "/api/quit", {}, timeout=5)
    except OSError:
        pass
    for _ in range(int(QUIT_WAIT_SECONDS / QUIT_POLL_SECONDS)):
        if not _alive(running["port"]):
            print(f"{edition.NAME} stopped")
            return 0
        time.sleep(QUIT_POLL_SECONDS)
    pid = running.get("pid")
    print(f"{edition.NAME} didn't stop" + (f": end it with `kill {pid}`" if pid else ""), file=sys.stderr)
    return 1


def vibe_cmd(args) -> int:
    """Connect an AI chat that speaks MCP (Mistral Vibe's Custom MCP Connector) to this app's agents.

    A thin client of the app's own Vibe bridge (Agents & models -> Connect another AI tool with MCP):
    the app process runs the loopback proxy that injects the project's token (app/vibe.py: the chat only
    ever holds its worker's own token, printed below). The endpoint is loopback alone unless `--tunnel`
    asks for the Cloudflare quick tunnel to it (the app's own pinned cloudflared, like a collab room's:
    free, no account): a chat on this machine reads 127.0.0.1, and a bridge that answers the internet is
    opened on purpose, never by default. This command starts one worker,
    prints its URL and token and returns; the terminal is free to close. Run it again for another
    worker: each is its own bearer and MCP connection (its own agent in the app), sharing the bridge's
    address. `--name <label>` names the worker in the app (claims, notes and matches carry the label);
    stop them all with `decomp vibe --stop`, one with `decomp vibe --stop <worker number>`, one at a
    time on the Agents & models page, or by quitting the app. `--status` prints every worker's URL
    and token (read-only: an app restart keeps its workers, a tunnel restart needs a re-paste), and
    names the remembered-but-offline ones too (J15: they resurrect on their first request, behind the
    very token it prints).
    """
    state_file = home_dir() / ".decomp" / "server.json"
    if args.cf_token:  # J18: the stable-address bridge is a setting, stored where the bridge reads it
        from .support import Settings
        settings = Settings(state_file.parent / "settings.json")
        settings.data["cf_token"] = args.cf_token
        settings.save()
        print("Named-tunnel token stored: the bridge serves it on its next start (the address stays", flush=True)
        print("stable across restarts and rotations; the quick tunnel's re-pastes end there).", flush=True)
        print("Clear it any time with: decomp vibe --cf-token \"\".", flush=True)
        return 0
    running = _state(state_file)
    if running is None:
        print("decompdecomp isn't running. Start it with `decomp`, then connect your AI tool.", flush=True)
        return 1
    if args.status:
        info = _call(running, "/api/vibe")
        workers = info.get("workers") or []
        known = info.get("known") or []  # J15: remembered but offline — absent from an older app's answer
        if not info.get("running") or not workers:
            if info.get("bridge"):
                # the autostarted bridge: no live workers, but the remembered fleet is one request away
                print("The bridge is up with no live workers; the remembered ones resurrect on "
                      "their first request:", flush=True)
                if info.get("url"):
                    print(f"  Server URL: {info.get('url')}", flush=True)
                    if str(info.get("url")).startswith("the stable address"):  # J19: the named tunnel gets its own hint, once
                        print("  (a named tunnel: the address stays across restarts; on a home router that blocks QUIC,\n"
                              "   DECOMP_VIBE_CF_PROTOCOL=http2 makes cloudflared speak it anyway)", flush=True)
                if info.get("inflight"):
                    print(f"The bridge carries {info.get('inflight')} pass(es) right now "
                          f"(the oldest {info.get('oldest_pass_s', 0):.0f} s in).", flush=True)
                for w in known:
                    who = f"Worker #{w.get('id')}" + (f" ({w.get('name')})" if w.get("name") else "")
                    print(f"{who}, project {w.get('slug')}:", flush=True)
                    print(f"  Bearer token: {w.get('token')}", flush=True)
                return 0
            print("No Vibe workers are running. Start one with `decomp vibe`.", flush=True)
            return 0
        print(f"The bridge is running at {info.get('url')}"
              f"{' (a local endpoint)' if not info.get('public') else ''}.", flush=True)
        if info.get("inflight"):
            print(f"The bridge carries {info.get('inflight')} pass(es) right now "
                  f"(the oldest {info.get('oldest_pass_s', 0):.0f} s in).", flush=True)
        for w in workers:
            who = f"Worker #{w.get('id')}" + (f" ({w.get('name')})" if w.get("name") else "")
            print(f"{who}, project {w.get('slug')}:", flush=True)
            print(f"  Server URL: {info.get('url')}", flush=True)
            print(f"  Bearer token: {w.get('token')}", flush=True)
        if known:
            print("Remembered but offline (after a restart, they resurrect on their first request):",
                  flush=True)
            for w in known:
                who = f"Worker #{w.get('id')}" + (f" ({w.get('name')})" if w.get("name") else "")
                print(f"{who}, project {w.get('slug')}: token {w.get('token')}", flush=True)
        print("Paste a worker's URL and token into your AI tool again to reconnect it "
              "(read-only; nothing was started or stopped).", flush=True)
        return 0
    if args.stop is not None:
        if args.stop == "all":
            _call(running, "/api/vibe", {"action": "stop"}, timeout=15)
            print("Every Vibe worker stopped. (The tunnel's address dies with it; a new start makes a "
                  "new one.)", flush=True)
            return 0
        try:
            worker_id = int(args.stop)
        except ValueError:
            print("Worker numbers are numbers: decomp vibe --stop 2 (every worker: decomp vibe --stop).", flush=True)
            return 2
        info = _call(running, "/api/vibe", {"action": "stop", "id": worker_id}, timeout=15)
        left = len(info.get("workers") or [])
        print(f"Worker {worker_id} stopped (its token died with it; the surviving {left} keep the "
              f"bridge and its address)." if left else
              f"Worker {worker_id} stopped; it was the last one, so the bridge and its address are "
              f"gone too (a new start makes a new one).", flush=True)
        return 0
    try:
        listing = _call(running, "/api/projects")  # 1.0.11 answers the list itself; an older app wrapped it
        projects = (listing.get("projects") if isinstance(listing, dict) else listing) or []
        slugs = {str(p["slug"]): str(p.get("title") or p.get("name") or p["slug"]) for p in projects if p.get("slug")}
        slug = str(args.project or "")
        if not slug and len(slugs) == 1:
            slug = next(iter(slugs))
        if not slug or slug not in slugs:
            if slugs:
                print("Choose a project: decomp vibe --project <slug>", flush=True)
                for s, title in slugs.items():
                    print(f"  {s}  ({title})", flush=True)
            else:
                print("No projects yet: import a game first, then connect your AI tool again.", flush=True)
            return 1
        # the bridge (proxy and tunnel) runs inside the app: the first worker can install cloudflared
        info = _call(running, "/api/vibe",
                     {"action": "start", "slug": slug, "tunnel": bool(args.tunnel and not args.no_tunnel),
                      "port": args.port,
                      "name": str(args.name or "")},
                     timeout=600)
    except urllib.error.HTTPError as e:
        raise SystemExit(_error_of(e)) from None  # J19: a corrupt error body falls back to HTTP's own words
    worker = info.get("worker") or {}
    others = len(info.get("workers") or []) - 1
    who = f"Vibe worker #{worker.get('id')}" + (f" ({worker.get('name')})" if worker.get("name") else "")
    print(f"{who} started; the bridge runs inside the app, this terminal is free to close.", flush=True)
    if others > 0:
        print(f"{others} other worker{'s are' if others > 1 else ' is'} already running; each worker is its own chat.", flush=True)
    print("In your AI tool (Mistral Vibe: Connectors -> + Add Connector -> Custom MCP Connector):", flush=True)
    print(f"  Server URL: {info['url']}", flush=True)
    print(f"  Bearer token: {worker['token']}", flush=True)
    print("The connector has to send that token as `Authorization: Bearer <token>` (a field the tool's", flush=True)
    print("connector form offers). One that only takes a URL shows this bridge's tools and then fails", flush=True)
    print("every call with 401: the door here is the bearer, and nothing else opens it.", flush=True)
    print("Run `decomp vibe` again for another worker (its own token and connection).", flush=True)
    if not (args.tunnel and not args.no_tunnel):
        print("That URL is this computer's own loopback endpoint: a chat running somewhere else needs "
              "`decomp vibe --tunnel`.", flush=True)
    print("Stop all with `decomp vibe --stop`, one with `decomp vibe --stop <number>`, or in Agents & models.", flush=True)
    return 0


def check_cmd(args) -> int:  # J58: the start checks the chain (101st patch)
    """`decomp check`: the patch check on demand — the same walk the boot runs (every marker wave
    counted over the installed sources, the badge against the census, the store's integrity, the
    events road, a judge-lane echo ride), without starting the server. Exit 0 whole, 1 a finding;
    the boot copy only ever warns (a studio that opens with a red line tells more than one that
    refuses to start), this one's whole job is the verdict."""
    use_own_wine_prefix()
    home = home_dir()
    internal = home / ".decomp"
    internal.mkdir(parents=True, exist_ok=True)
    from . import precheck
    from .engine import RomNetwork
    net = RomNetwork(internal / "decomp.db", home)
    ok, lines = precheck.verify(net)
    return 0 if ok else 1


def doctor(args) -> int:
    """Report what the INSTALLED build carries, parsed from its own sources (ast only: none of the
    app's dependencies load, so this works even on a broken install): the vibe bridge, the agents'
    tool patches, and whether an app is running (it keeps the code it started with: `decomp stop &&
    decomp` starts the installed build). Returns 0 when the patch set is complete, 1 when an update
    replaced part of it (the fix: re-run ./build-vibe.sh, then decomp stop && decomp)."""
    import decompnet

    from . import patchset
    here = Path(decompnet.__file__).parent
    print(f"decompdecomp {getattr(decompnet, '__version__', '?')} installed at {here}")
    bridge = (here / "app" / "vibe.py").is_file()
    print("  vibe bridge (decomp vibe): " + ("present" if bridge else "MISSING: a build without the bridge"))
    have = patchset.handlers_in_source(here / "app" / "tools.py")
    complete = bridge
    for label, tools in patchset.PATCH_GROUPS.items():
        missing = [tool for tool in tools if tool not in have]
        complete = complete and not missing
        print(f"  {label} ({', '.join(tools)}): "
              + ("present" if not missing else f"MISSING {', '.join(missing)}"))  # J32: the splice becomes the f-string
    running = _state(home_dir() / ".decomp" / "server.json")
    if running:
        print(f"  app: running (port {running.get('port')}); it keeps what it started with: "
              "`decomp stop && decomp` starts this installed build")
    else:
        print("  app: not running; start it with `decomp`")
    if complete:
        print("The patch set is complete. Connect an AI tool with `decomp vibe`.")
        return 0
    print("Part of the patch set is gone: an app update replaced the patched build.")
    print("Fix: re-run ./build-vibe.sh, then `decomp stop && decomp`.")
    return 1


def shortcut(args) -> int:
    from .launcher import install_launcher

    print(install_launcher())
    return 0


def link(port: int, code: str) -> str:
    """`decomp serve`'s one-time link, as it's opened through the tunnel."""
    return f"http://127.0.0.1:{port}/pair?code={code}"


def serve(args) -> int:
    """`decomp serve`: the app itself with no window and no tray icon, for a machine without a desktop (the server,
    the agents, the autopilot). Run it inside `screen` or `tmux` to keep it after logging out; the GUI reaches a
    browser through an SSH tunnel, paired by the one-time link it prints (sessions.py)."""
    return run(args, serve=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="decomp", description="decompdecomp: AI agents decompile the games you own, byte for byte")
    ap.add_argument("--port", type=int, default=edition.FIRST_PORT, help=argparse.SUPPRESS)
    # what 1.0.2 and older pass when they restart into an update: refusing it would end the app mid-update
    ap.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("setup", help="install the compilers and tools this computer needs")
    sub.add_parser("stop", help="quit the running app (and every helper it started)")
    sub.add_parser("shortcut", help="add decompdecomp to your apps menu")
    sub.add_parser("serve", help="run without a window, on a server: the GUI in a browser through an SSH tunnel")
    sub.add_parser("doctor", help="report what the installed build carries: the vibe bridge and the agents' tool patches")
    sub.add_parser("check", help="verify every patch of the chain is applied and working (minor stress included), without booting the app")
    up = sub.add_parser("update", help="install the newest decompdecomp (the running app restarts into it)")
    up.add_argument("--check", action="store_true", help="only say whether there is one")
    vibe = sub.add_parser("vibe", help="connect an AI chat that speaks MCP (Mistral Vibe's Custom MCP Connector) to this app's agents")
    vibe.add_argument("--project", default="", help="the project the chat works on (the only one, by default)")
    vibe.add_argument("--port", type=int, default=7790, help="the loopback port the app's bridge proxy listens on")
    vibe.add_argument("--tunnel", action="store_true",
                      help="serve a public Cloudflare quick tunnel to this computer's bridge (a chat that runs "
                           "somewhere else needs it; one on this machine reads the loopback endpoint)")
    vibe.add_argument("--no-tunnel", action="store_true", help=argparse.SUPPRESS)  # the old spelling, still accepted
    vibe.add_argument("--name", default="", help="the worker's label in the app: claims, notes and matches carry it (default: a random one)")
    vibe.add_argument("--status", action="store_true", help="print every running worker's URL and token, and the remembered-but-offline ones (read-only: for re-pasting after a restart)")
    vibe.add_argument("--cf-token", default="", dest="cf_token", metavar="TOKEN",
                      help="store a Cloudflare named-tunnel token: the bridge then serves a stable address "
                           "(no re-pastes after restarts or rotations; clear it with --cf-token \"\")")
    vibe.add_argument("--stop", nargs="?", const="all", default=None, metavar="N",
                      help="stop worker N (--stop 2), or every worker (--stop); the terminal is never held")
    ii = sub.add_parser("install-info", help=argparse.SUPPRESS)  # the installers: where updates come from
    ii.add_argument("--channel", choices=["release", "branch"], default="release")
    ii.add_argument("--branch", default="")
    ii.add_argument("--commit", default="")
    ii.add_argument("--repo", default="n-delic/decompdecomp")
    args = ap.parse_args(argv)
    __import__("decompnet").utf8_output()
    __import__("decompnet.limits").limits.no_core_dumps()
    return {"setup": setup, "stop": stop, "doctor": doctor, "shortcut": shortcut, "serve": serve,
            "update": update_cmd, "vibe": vibe_cmd, "install-info": install_info,
            "check": check_cmd}.get(args.cmd, run)(args)


if __name__ == "__main__":
    sys.exit(main())
