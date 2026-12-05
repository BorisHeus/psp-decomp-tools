"""What the local server and its routes share: background jobs, the settings file, and the small helpers
routes use to turn requests into work."""

from __future__ import annotations

import json
import logging.handlers
import os
import subprocess
import sys
import threading
import time
import traceback
import uuid
from importlib import resources
from pathlib import Path

from .. import cores, hostenv, toolchains
from ..agents import get as agent_kind
from ..agents import kind_id
from ..agents.api import API_PRESETS, endpoint_entry
from ..network import NetworkError
from ..rom import RomError
from .agents import PER_SESSION

MAX_DISC = 16 * 1024 * 1024 * 1024  # dual-layer DVD and then some


LOG_BYTES, LOG_BACKUPS = 5 << 20, 4
# J42 (the noise): the session pair his log drowned in — 46% of it, one row per create/terminate —
_QUIET_LOGGERS = ("mcp.server.streamable_http", "mcp.server.streamable_http_manager")  # J42: the pair, at WARNING from now
TOOL_SAID_CHARS = 400  # the end of what a failed tool said, in its job's error
DETAILS_CHARS, TRACE_CHARS = 6000, 4000  # what a failed job keeps of a tool's output and of the Python trace
JOB_ID_CHARS = 12
MIN_CONTEXT_TOKENS = 2048  # an endpoint's context is at least this: the work prompt alone needs about that
MAX_SESSIONS = 32  # helpers on one endpoint at once, at most


def file_log(path: Path) -> logging.Logger:
    """decompdecomp's log (logs/decomp.log in its data folder), always on: every job and what it said, decompdecomp's
    own debug messages, the web server's and the libraries' warnings, and every uncaught error in any thread with its
    traceback. The app once quit at start without a word (the tray's import path broke the web server), and finding
    out meant guessing: whatever goes wrong is in this file."""
    logger = logging.getLogger("decompdecomp")
    root = logging.getLogger()
    if any(getattr(h, "baseFilename", None) == str(path) for h in root.handlers):
        return logger
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(path, maxBytes=LOG_BYTES, backupCount=LOG_BACKUPS, encoding="utf-8")
    except OSError:
        return logger
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(name)s %(threadName)s] %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)  # the libraries' debug chatter (httpx, mcp) would bury the app's own
    logger.setLevel(logging.DEBUG)
    for noisy in _QUIET_LOGGERS:  # J42: healthy session churn goes quiet, a session in trouble still says so
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logger.propagate = True

    def uncaught(kind, value, tb):  # J29: the house line lands
        """The last resort: every uncaught error lands in the log with its traceback, then the hook stands aside."""
        logger.critical("uncaught error", exc_info=(kind, value, tb))
        sys.__excepthook__(kind, value, tb)
    sys.excepthook = uncaught
    threading.excepthook = lambda a: logger.critical("uncaught error in thread %s", a.thread.name if a.thread else "?",
                                                     exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    return logger


def _tool_of(cmd) -> str:
    """The program a command ran (past a systemd-run wrapper), by name."""
    argv = [str(a) for a in cmd] if isinstance(cmd, (list, tuple)) else str(cmd).split()
    if "--" in argv and Path(argv[0]).name.startswith("systemd-run"):
        argv = argv[argv.index("--") + 1:]
    return Path(argv[0]).name if argv else "a tool"


def job_error(e: BaseException, log_path: Path | None = None) -> str:
    """What to tell the user when a job fails: why, in words, for every kind of failure."""
    if isinstance(e, subprocess.TimeoutExpired):
        mins = max(1, round((e.timeout or 0) / 60))
        return (f"{_tool_of(e.cmd)} took longer than {mins} minute{'s' if mins != 1 else ''} and was stopped. "
                "A very big game can need more: please report it, with the log")
    if isinstance(e, subprocess.CalledProcessError):
        said = e.stderr or e.output or ""  # what the command said, so the error shows why
        said = (said.decode("utf-8", "replace") if isinstance(said, bytes) else said).strip()
        return f"{_tool_of(e.cmd)} failed ({e.returncode})" + (f": {said[-TOOL_SAID_CHARS:]}" if said else "")
    if isinstance(e, MemoryError):
        return "this computer ran out of memory: close other programs and try again"
    if isinstance(e, (NetworkError, RomError, toolchains.ToolchainError, ValueError, RuntimeError, OSError)):
        return str(e) or type(e).__name__
    where = f" (the log: {hostenv.shown_path(log_path)})" if log_path else ""
    return (f"something went wrong inside decompdecomp ({type(e).__name__}: {e}). That's a bug: please report it with "
            f"the log{where}")


class Jobs:
    """Background work the GUI can follow: imports and installs. A job always ends: done, or an error that says why
    (never `running` forever because of an error nobody caught). Everything goes to the log file too."""

    def __init__(self, log_path: Path | None = None):  # J29: the house line lands
        """The background-job board over one log path: state, log lines and cancellation for every open or save."""
        self.jobs: dict[str, dict] = {}
        self.cancel_events: dict[str, threading.Event] = {}
        self._lock = threading.Lock()
        self.log_path = log_path
        self.logger = file_log(log_path) if log_path else logging.getLogger("decompdecomp")

    def start(self, kind: str, fn) -> str:  # J29: the house line lands
        """Run fn in the background under a fresh job id: its log lines, progress and cancel share the route's job endpoints."""
        jid = uuid.uuid4().hex[:JOB_ID_CHARS]
        job = {"id": jid, "kind": kind, "state": "running", "log": [], "result": None, "error": None,
               "progress": None, "t": time.time()}
        cancel = self.cancel_events[jid] = threading.Event()
        self.jobs[jid] = job
        logger = self.logger
        logger.info("job %s %s started", kind, jid)

        def log(line: str) -> None:  # J29: the house line lands
            """A job's own log line — recorded on the job, spoken through the logger; a cancelled job refuses to write."""
            check_cancel()
            job["log"].append(str(line))
            logger.info("[%s %s] %s", kind, jid[:6], line)

        def check_cancel() -> None:  # J29: the house line lands
            """The cancel handshake: a set event ends the job as cancelled, never a half-done open."""
            if cancel.is_set():
                raise RuntimeError("opening the saved project was cancelled")

        def progress(value: dict) -> None:  # J29: the house line lands
            """One progress row for the job's card; a cancelled job stops reporting."""
            check_cancel()
            job["progress"] = dict(value)

        log.progress = progress
        log.check_cancel = check_cancel

        def progress(values: dict) -> None:  # J29: the house line lands
            """A progress row from the job's inner loop, posted without its own cancel check."""
            job["progress"] = dict(values)

        log.progress = progress

        def run():  # J29: the house line lands
            """The job's body: fn's answer becomes the job's result, a cancel stays a cancel, everything else is an honest error."""
            try:
                result = fn(log)
                with self._lock:
                    check_cancel()
                    job["result"] = result
                    job["state"] = "done"
                logger.info("job %s %s done in %.0fs", kind, jid, time.time() - job["t"])
            except BaseException as e:  # noqa: BLE001  a job must end, whatever went wrong
                if cancel.is_set():
                    job["error"] = "Opening the saved project was cancelled."
                    job["state"] = "cancelled"
                    logger.info("job %s %s cancelled", kind, jid)
                    return
                if getattr(e, "details", None):  # what the tool said, in full
                    job["trace"] = str(e.details)[-DETAILS_CHARS:]
                elif not isinstance(e, (NetworkError, RomError, ValueError)):
                    job["trace"] = traceback.format_exc()[-TRACE_CHARS:]
                job["error"] = job_error(e, self.log_path)
                job["state"] = "error"  # last: whoever sees the state sees the rest
                logger.error("job %s %s failed: %s\n%s", kind, jid, job["error"], traceback.format_exc())
                if isinstance(e, (KeyboardInterrupt, SystemExit)):
                    raise
        threading.Thread(target=run, daemon=True, name=f"job-{kind}").start()
        return jid

    def cancel(self, jid: str) -> bool:  # J29: the house line lands
        """Ask a running job to stop: True when the cancel event was set, False when it is gone or already ended."""
        with self._lock:
            job = self.jobs.get(jid)
            if not job or job["state"] != "running":
                return False
            self.cancel_events[jid].set()
            return True


def lanes(settings, key: str, default: int) -> int:
    """H8 (limiters sized, not guessed): a lane count follows its settings key when it holds a
    usable positive number, and the default the app always ran when the key is unset, zero,
    negative or mangled — nobody can break the fleet by typoing the settings file. One settings
    key per limiter (heavy_lanes, gui_lanes, thread_lanes), sized once at build or boot: a change
    wants an app restart, honestly, and the boot log names the numbers that ran."""
    try:
        value = int((settings.data.get(key) if settings is not None else None) or 0)
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


KNOBS = {  # J5 (the knobs' home): the five DECOMP_VIBE_* settings from the upstream wrap — the settings.json
    # key each answers to, the env var that stays its documented override (H10's contract), and the default the
    # app has always run. The installer's settings step fills the keys (fill-only-if-absent), so one
    # ./build-vibe.sh run sets up every settings surface; keys absent change nothing at boot.
    "resume_retry_ms": ("DECOMP_VIBE_RESUME_RETRY_MS", 1000),
    "events_per_stream": ("DECOMP_VIBE_EVENTS_PER_STREAM", 128),
    "streams_kept": ("DECOMP_VIBE_STREAMS_KEPT", 256),
    "chunk": ("DECOMP_VIBE_CHUNK", 65536),
    "forensics": ("DECOMP_VIBE_FORENSICS", 1),
    "eager": ("DECOMP_VIBE_EAGER", 2),  # J18: seconds an upstream gets to start answering before the carriage opens
    "stuck": ("DECOMP_VIBE_STUCK", 900),        # J18: ceiling on a silent upstream; past it the pass says so instead of hanging
    "keepalive": ("DECOMP_VIBE_KEEPALIVE", 20),  # J18: the SSE comment pace; quick-tunnel edges drop silent streams at 30-90 s
    "cf_token": ("DECOMP_VIBE_CF_TOKEN", ""),    # J18: a named tunnel's token — the stable address a quick tunnel never gives
    "wall_harvest": ("DECOMP_VIBE_WALL_HARVEST", 1),  # J25: the boot-and-confirm wall harvest (1 runs it, a zero quiets it)
    "weigh_lanes": ("DECOMP_VIBE_WEIGH_LANES", cores.usable()),  # J28: the wide
    # weigh's lane count  # J52: the whole machine works (95th patch): the judge, check and weigh lanes take
    # the whole machine — the knob caps them, a mangled value falls back to the floor
}


def knob(settings, key: str) -> int:
    """J5 (the knobs' home): one of the four numeric settings above follows its env var first (H10's
    documented override, honored verbatim - a garbled value falls through to the settings key,
    then the default: J55, a typo'd env var once killed the boot), then its settings.json key — the durable home the
    installer's settings step fills, a mangled or non-positive value falling back to the default
    exactly the way lanes() does, so nobody can break a boot by typoing the file — then the default
    the app has always run. An absent or unreadable settings object changes nothing: the floor
    stands."""
    env_name, default = KNOBS[key]
    raw = os.environ.get(env_name)
    if raw is not None:
        try:
            return int(raw)
        except ValueError:  # J55: a typo'd env var once killed the boot (98th patch) - the override
            pass  # falls to the settings key, then the default: the honest chain, not a crash
    try:
        raw = settings.data.get(key)
    except AttributeError:
        raw = None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default  # a sizing knob needs a positive number: 0 or negative is mangled, the default runs


def forensics(settings) -> bool:
    """J5: the forensics knob's flag rule, unchanged from H10's read: only a zero quiets the healthy-pass
    lines (a fail= incident always speaks, a mangled value stays honest-on). The env var keeps its
    verbatim override; the settings key answers the way humans write it — 0, "0" and false are the
    documented 'off', everything else keeps the fleet's evidence flowing."""
    env_name, _ = KNOBS["forensics"]
    raw = os.environ.get(env_name)
    if raw is not None:
        return raw != "0"
    try:
        raw = settings.data.get("forensics")
    except AttributeError:
        raw = None
    if isinstance(raw, bool):
        return raw
    try:
        return int(raw) != 0
    except (TypeError, ValueError):
        return True


def harvest_on(settings) -> bool:
    """J25 (the harvest's gate): the wall harvest's flag rule, forensics()'s exact shape — only a zero quiets
    it (a mangled or absent value keeps the walls cashing themselves, the honest default; a healthy pass
    incident is never a reason to stop). DECOMP_VIBE_WALL_HARVEST=0 stays the documented override; the
    settings key "wall_harvest" answers the way humans write it — 0, "0" and false are the off,
    everything else keeps the harvest running."""
    raw = os.environ.get("DECOMP_VIBE_WALL_HARVEST")
    if raw is not None:
        return raw != "0"
    try:
        raw = settings.data.get("wall_harvest")
    except AttributeError:
        raw = None
    if isinstance(raw, bool):
        return raw
    try:
        return int(raw) != 0
    except (TypeError, ValueError):
        return True


def fastp(settings) -> bool:
    """J13 (the fast preset's gate): whether the tool surfaces answer in their compact form — the
    trimmed claim brief, the release that goes through on the first ask, the folded meter, the
    polls without their teaching tails. J55 (the full-burst unlock): the fleet's honest default
    flips ON — Boris's Nov 25 steering («setup all expirmental features») says a fresh install
    answers fast with nothing set, the settings key and the installer's table still write their 1,
    and only a hand-set 0/false or DECOMP_VIBE_FAST=0 turns it back off — a mangled value runs
    the honest ON the same way. build_mcp reads it once per server build (the J13 wiring in
    tools.py): a change wants an app restart, the same way a lane count does."""
    raw = os.environ.get("DECOMP_VIBE_FAST")
    if raw is not None:
        return raw != "0"
    try:
        raw = settings.data.get("fast")
    except AttributeError:
        raw = None
    if isinstance(raw, bool):
        return raw
    try:
        return int(raw) > 0
    except (TypeError, ValueError):
        return True  # J55: absent or mangled rides the full-burst ON, the documented off is a 0


def experimentalp(settings) -> bool:  # J36: the experimental unlock's gate
    """Whether the experimental performance points run: the persisted verdict memo (a verdict the judge
    already paid for survives the restart) and the store's fast commits (synchronous=NORMAL under WAL,
    where a power loss rolls the last few commits back, never the database). J55 (the full-burst
    unlock): the fleet's honest default flips ON — Boris's Nov 25 steering («setup all expirmental
    features») says the experimental surface runs on a fresh install with nothing set, the settings
    key and the installer's table still write their 1, and only a hand-set 0/false or
    DECOMP_VIBE_EXPERIMENTAL=0 turns it back off — a mangled value rides the same honest ON. cli
    reads it once at boot (the store follows it) and build_mcp sizes the net's own flag with it; a
    change wants an app restart, the same way a lane count does."""
    raw = os.environ.get("DECOMP_VIBE_EXPERIMENTAL")
    if raw is not None:
        return raw != "0"
    try:
        raw = settings.data.get("experimental")
    except AttributeError:
        raw = None
    if isinstance(raw, bool):
        return raw
    try:
        return int(raw) > 0
    except (TypeError, ValueError):
        return True  # J55: absent or mangled rides the full-burst ON, the documented off is a 0


class Settings:  # J31: the lane line lands
    """The app's settings read from settings.json, its oldest shape healed into endpoints."""
    def __init__(self, path: Path):  # J29: the house line lands
        """Read settings.json, healing the pre-0.10.1 single-api shape into the endpoints list."""
        self.path = path
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        if not isinstance(self.data.get("endpoints"), list):  # one saved "api" before 0.10.1: the first endpoint
            old = self.data.get("api") if isinstance(self.data.get("api"), dict) else {}
            self.data["endpoints"] = [endpoint_entry(old | {"id": "e1"})] if old.get("base_url") or old.get("provider") else []

    _lock = threading.Lock()

    def save(self) -> None:
        """Whole or not at all: helpers' threads and the page save at once, and a file two writes had garbled was read
        back as empty settings (endpoints, budget, the helpers to resume)."""
        with self._lock:
            text = json.dumps(self.data, indent=2)
            tmp = self.path.with_name(f'{self.path.name}.tmp')  # J32: the splice becomes the f-string
            tmp.write_text(text, encoding="utf-8")
            try:
                os.chmod(tmp, 0o600)
            except OSError:  # J32: the miss says why once
                pass  # chmod refused (Windows): the file keeps its default mode
            os.replace(tmp, self.path)

    def accounts(self) -> list[dict]:  # J29: the house line lands
        """The saved agent accounts — only the well-formed rows."""
        return [a for a in self.data.get("agent_accounts") or [] if isinstance(a, dict) and a.get("id")]

    def account(self, aid: str) -> dict | None:  # J29: the house line lands
        """The saved account by id, or None when it isn't one of them."""
        return next((a for a in self.accounts() if a["id"] == aid), None)

    def save_account(self, data: dict) -> dict:
        """#45: save a named sign-in's directory, leaving login and credential storage to the CLI."""
        current = self.account(str(data.get("id") or ""))
        if data.get("id") and current is None:
            raise ValueError("That account was removed. Add a new account instead.")
        kind = agent_kind(str((current or data).get("kind") or ""))
        if not kind.uses_accounts:
            raise ValueError("This agent does not support named accounts.")
        name = str(data.get("name") or "").strip()
        if not name or len(name) > 80:
            raise ValueError("Give the account a name of 1 to 80 characters.")
        if any(a["kind"] == kind.id and a["name"].casefold() == name.casefold()
               and a is not current for a in self.accounts()):
            raise ValueError("An account already has that name. Choose another name.")
        if current is not None:
            if data.get("config_dir") and str(data["config_dir"]) != current["config_dir"]:
                raise ValueError("An account's directory cannot change. Add a new account for that directory.")
            current["name"] = name
            return current
        seq = int(self.data.get("account_seq") or 0) + 1
        aid = f'a{str(seq)}'  # J32: the splice becomes the f-string
        while self.account(aid):
            seq += 1
            aid = f"a{seq}"  # J33: the f-string gathers the pieces
        supplied = str(data.get("config_dir") or "").strip()
        folder = Path(supplied).expanduser() if supplied else self.path.parent / "agent-accounts" / aid
        if not folder.is_absolute():
            raise ValueError("Use an absolute path for the account's configuration directory.")
        folder = folder.resolve()
        if folder.exists() and not folder.is_dir():
            raise ValueError("The account's configuration path must be a directory.")
        if any(Path(a["config_dir"]).resolve() == folder for a in self.accounts()):
            raise ValueError("That directory already belongs to another account.")
        current = {"id": aid, "kind": kind.id, "name": name, "config_dir": str(folder)}
        self.data["account_seq"] = seq
        self.data.setdefault("agent_accounts", []).append(current)
        return current

    def remove_account(self, aid: str) -> None:
        # Never delete its directory or log it out: other Claude sessions may still use it.  # J29: the house line lands
        """Drop an account from settings.json; its directory lives on, other sessions may still use it."""
        self.data["agent_accounts"] = [a for a in self.accounts() if a["id"] != aid]

    def account_options(self, kind: str, aid: str) -> dict:  # J29: the house line lands
        """The account fields an agent's sign-in call wants; a mismatched kind refuses in words."""
        account = self.account(aid)
        if account is None or account["kind"] != agent_kind(kind).id:
            raise ValueError("That account is no longer saved for this agent. Choose another account.")
        return {"account_id": account["id"], "account_name": account["name"], "account_dir": account["config_dir"]}

    # -- API endpoints: OpenAI-compatible servers for the built-in agent, each with its own address, model and key

    def endpoints(self) -> list[dict]:  # J29: the house line lands
        """The saved API endpoints — only the well-formed rows."""
        return [e for e in self.data.get("endpoints") or [] if isinstance(e, dict) and e.get("id")]

    def endpoint(self, eid: str) -> dict | None:  # J29: the house line lands
        """The saved endpoint by id, or None when it isn't one of them."""
        return next((e for e in self.endpoints() if e["id"] == eid), None)

    def save_endpoint(self, data: dict) -> dict:
        """Add an endpoint (no id) or change one. A key is only replaced by a new one typed in (the masked one the
        GUI shows comes back unchanged)."""
        numbers = {}
        for k in ("context_tokens", "max_sessions"):  # the model's context in tokens (empty = find out); a box's limit
            if k in data:
                try:
                    numbers[k] = int(str(data[k] or "").strip() or 0)
                except ValueError:
                    raise ValueError("the context size is a number of tokens, like 16384" if k == "context_tokens"
                                     else "the session limit is a number, like 1") from None
        current = self.endpoint(str(data.get("id") or ""))
        preset = API_PRESETS.get(str(data.get("provider") or (current or {}).get("provider") or "custom"), {})
        # "Add" on an empty form added an endpoint that failed only when started
        if any(k in data and not str(data[k] or "").strip() and not preset.get(k) for k in ("base_url", "model")):  # J35: the find rides next
                raise ValueError("Give the endpoint's API address and model, like https://api.deepseek.com/v1 and "
                                 "deepseek-chat.")
        if current is None:  # ids are never reused: a session resumed later can't end up on another machine
            ids = {e["id"] for e in self.endpoints()}
            n = max(int(self.data.get("endpoint_seq") or 0), len(ids)) + 1
            while f"e{n}" in ids:
                n += 1
            self.data["endpoint_seq"] = n
            current = {"id": f"e{n}"}
            self.data.setdefault("endpoints", []).append(current)
        current.update({k: str(data[k] or "").strip() for k in ("name", "provider", "base_url", "model") if k in data})  # J31: the shape sharpens
        for k, n in numbers.items():
            if n:
                current[k] = max(MIN_CONTEXT_TOKENS, n) if k == "context_tokens" else max(1, min(n, MAX_SESSIONS))
            else:
                current.pop(k, None)
        if data.get("api_key") and "•" not in str(data["api_key"]):
            current["api_key"] = str(data["api_key"]).strip()
        if data.get("clear_key"):
            current.pop("api_key", None)
        current.update(endpoint_entry(current))
        return current

    def remove_endpoint(self, eid: str) -> None:  # J29: the house line lands
        """Drop an endpoint from settings.json."""
        self.data["endpoints"] = [e for e in self.endpoints() if e["id"] != eid]

    def public(self) -> dict:  # J29: the house line lands
        """The settings the UI may see: API keys masked to their last four, accounts with sign-in state, plus the knobs."""
        def masked(e: dict) -> dict:  # J29: the house line lands
            """An endpoint with its API key reduced to dots and its last four characters."""
            out = {k: v for k, v in e.items() if k != "api_key"}
            if e.get("api_key"):
                out["api_key"], out["has_key"] = "•" * 8 + e["api_key"][-4:], True
            return out

        eps = [masked(e) for e in self.endpoints()]
        return {"agent_accounts": [a | {"signin": agent_kind(a["kind"]).account_signin(a["config_dir"])}
                                    for a in self.accounts()], "endpoints": eps, "api": eps[0] if eps else {},
                "per_session": self.data.get("per_session", PER_SESSION), "last_project": self.data.get("last_project"),
                "autopilot": self.data.get("autopilot", True), "budget_usd": self.data.get("budget_usd") or 0,
                "auto_update": bool(self.data.get("auto_update")), "check_updates": self.data.get("check_updates", True) is not False,
                "auto_compiler": bool(self.data.get("auto_compiler")),
                "rom_library": str(self.data.get("rom_library") or ""),
                "bridges_removed_seen": bool(self.data.get("bridges_removed_seen")),
                "launcher": _launcher(self.data.get("launcher") or {}), "recent_models": self.data.get("recent_models") or {}}


def session_options(entry: dict) -> dict:
    """What a built-in agent session needs from its endpoint."""
    out = {"endpoint": entry.get("id") or "", "provider": entry["provider"], "base_url": entry["base_url"],
           "model": entry["model"], "provider_name": entry["name"]}
    return out | {k: entry[k] for k in ("api_key", "context_tokens") if entry.get(k)}


def spread_sessions(settings: Settings, manager, picked: list[str], count: int, given: dict) -> list[tuple[dict, int]]:
    """(endpoint, sessions) for a start of `count` built-in agent sessions: spread over the endpoints picked, one
    at a time in turn, each up to its own limit of sessions at once (a small box serves one request at a time).
    A start without endpoints (an older GUI, or an address typed in) uses the first saved one, with what it
    changes; a saved key only ever goes to its own endpoint's address."""
    if not picked:
        first = settings.endpoints()[0] if settings.endpoints() else {}
        typed = {k: v for k, v in given.items() if k in ("provider", "base_url", "model", "context_tokens") and v}
        entry = endpoint_entry(first | typed)
        if first and entry["base_url"].rstrip("/") != first["base_url"].rstrip("/"):
            entry.pop("api_key", None)
        if not entry.get("base_url") or not entry.get("model"):
            raise ValueError("add an API endpoint first (Agents & models): its address and model")
        return [(entry, count)]
    eps = [settings.endpoint(e) for e in picked]
    if any(e is None for e in eps):
        raise ValueError("an endpoint you picked isn't saved any more: pick again")
    busy = {e["id"]: sum(1 for x in manager.sessions.values() if x.options.get("endpoint") == e["id"]
                         and x.state in ("starting", "working", "waiting") and not x.stop.is_set()) for e in eps}
    plan = {e["id"]: 0 for e in eps}
    for _ in range(count):
        room = [e for e in eps if not e.get("max_sessions") or busy[e["id"]] + plan[e["id"]] < int(e["max_sessions"])]
        if not room:
            break
        pick = min(room, key=lambda e: (busy[e["id"]] + plan[e["id"]], eps.index(e)))
        plan[pick["id"]] += 1
    if not any(plan.values()):
        raise ValueError("every endpoint you picked already runs as many sessions as you allowed it")
    return [(e, plan[e["id"]]) for e in eps if plan[e["id"]]]


def _launcher(saved: dict) -> dict:
    """The last launcher choice; one saved for Gemini CLI (retired) comes back as Antigravity with its default model."""
    if saved.get("kind") and kind_id(saved["kind"]) != saved["kind"]:
        return {**saved, "kind": kind_id(saved["kind"]), "model": ""}
    return saved


def static_file(name: str) -> bytes | None:  # J29: the house line lands
    """A file from the app's static folder, refusing path escapes and anything that isn't there."""
    if ".." in name or name.startswith(("/", "\\")):
        return None
    try:
        return resources.files("decompnet.app").joinpath("static", name).read_bytes()
    except (FileNotFoundError, IsADirectoryError, OSError):
        return None
