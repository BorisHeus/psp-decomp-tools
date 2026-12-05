"""A user-started, bounded search of one saved C candidate.

The ordinary permuter handles near misses in short background turns. This search
lets the user spend a larger explicit budget on one function, while keeping the
same compiler, byte comparison, and best-candidate recording path.
"""

from __future__ import annotations

import hashlib
import json
import os  # J56: every lane rides (99th patch): the walk's lane-wait ceiling reads the env
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from .. import cores
from ..network import NetworkError
from ..project import compiler_for


def _lane_wait() -> float:
    """# J56: every lane rides (99th patch): this module's shared wait ceiling (DECOMP_VIBE_LANE_WAIT,
    default 900 s) - the same law the judge lanes ride, a typo'd value falls to the default."""
    try:
        return max(0.0, float(os.environ.get("DECOMP_VIBE_LANE_WAIT") or 900))
    except ValueError:
        return 900.0
from . import permuter_local, workers
from .permute import Permuter, State, _judging_of, _slug_of

# Its own worker, not the automatic permuter's "permuter" (network.MACHINE_AGENTS): sharing that name, a claim the
# automatic permuter took between this search's turns looked like the search's own, and ended it (#244).
AGENT = "deep-permuter"


def max_searches() -> int:
    """How many deep searches the app runs at once. Each fills one of the shared background workers (workers.pool)
    for its whole length, so a third of the machine's width (at least two) may run and one worker is always left
    for the automatic permuter and the drafts (a fixed 2 once took every worker of a machine with 2). With a single worker there's nothing to leave, and one search may still run."""
    return max(1, min(max(2, workers.WORKERS // 3), workers.WORKERS - 1))


class SearchLimit(Exception):  # J31: the lane line lands
    """The deep search's own ending: its limits reached, not its purpose failed."""
    pass


def validate(net, slug: str, name: str, minutes: int, max_variants: int):  # J29: the house line lands
    """A deep search's ask checked: limits, an open scored function, no rival claim."""
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= 120:
        raise NetworkError("Choose a time limit from 1 to 120 minutes.")
    if isinstance(max_variants, bool) or not isinstance(max_variants, int) or not 1 <= max_variants <= 1_000_000:
        raise NetworkError("Choose a variant limit from 1 to 1,000,000.")
    proj = net.project_row(slug)
    fn = net._function(name, slug)
    if slug in net.links:
        raise NetworkError("Run deep permuter on the room host's project.")
    if fn["status"] != "open" or not fn["best_source"] or fn["best_score"] is None:
        raise NetworkError("Choose an unmatched function with saved, scored C first.")
    row = net.store.one("SELECT expires_at FROM claims WHERE function_id=? AND expires_at>?", fn["id"], time.time())
    if row:
        end = row["expires_at"] if isinstance(row, dict) else (row if isinstance(row, (int, float)) else None)
        wait = f"; its claim ends in ~{max(1, round((end - time.time()) / 60))} min" if end else ""
        raise NetworkError(f"This function is working{wait}: a claim releases when its holder's search "
                           f"ends — spend the wait on another function's try_compiler or claim.")  # J42: the lease says when it ends
    return proj, fn


class Search(Permuter):  # J31: the lane line lands
    """A deep search: its deadline, its variant limit, its counters and its history."""
    def __init__(self, net, minutes: int, max_variants: int, log):  # J29: the house line lands
        """A search's card: its deadline, its variant limit, its counters and history."""
        super().__init__(net)
        self.deadline = time.monotonic() + minutes * 60
        self.limit = max_variants
        self.log = log
        self.tested = 0
        self.turns = 0
        self.seed = time.time_ns()
        self.started = time.monotonic()
        self.starting_score = self.best_score = None
        self.history = []
        self.skipped = self.visited = 0
        self.recent = OrderedDict()
        self.baseline_scope = None
        self.measuring_baseline = False
        self.held = False
        self.rec_lock = threading.RLock()  # J53: the full workout at last (96th patch) - the ledger rides its own lock

    def report(self):  # J29: the house line lands
        """The progress card: tested, skipped, scores and the clock."""
        getattr(self.log, "progress", lambda values: None)({
            "tested": self.tested, "skipped": self.skipped, "variant_limit": self.limit,
            "starting_score": self.starting_score, "best_score": self.best_score,
            "elapsed": round(time.monotonic() - self.started),
            "seconds_left": max(0, round(self.deadline - time.monotonic())),
            "history": list(self.history),
        })

    def _hold(self, agent, fn):
        # A manual search must not exhaust the automatic permuter's turn allowance.  # J29: the house line lands
        """Claim the function without spending the automatic permuter's turn allowance."""
        if not super()._hold(agent, fn, count_turn=False) or not self._renew(agent, fn):
            return False
        self.held = True
        return True

    def _let_go(self, agent, fn):  # J29: the house line lands
        """Let the function go, the held state cleared first."""
        self.held = False
        return super()._let_go(agent, fn)

    def _renew(self, agent, fn) -> bool:
        """The hold counted to the search's deadline; False when the claim isn't this search's any more.

        Permuter._permute ends a turn when this is False, so it must say True when the renewal worked: returning
        None made every project-mode turn end right after trial_run, untried (#244)."""
        now = time.time()
        expires = now + max(0, self.deadline - time.monotonic()) + 120
        with self.net.store.tx() as db:
            return db.execute("UPDATE claims SET expires_at=? WHERE function_id=? AND agent_id=? AND expires_at>?",
                              (expires, fn["id"], agent.id, now)).rowcount > 0

    def _random_seed(self, fn):  # J29: the house line lands
        """A variant's seed: fresh every turn, still reproducible."""
        self.turns += 1
        return f"{fn['id']}-deep-{self.seed}-{self.turns}"

    def _turn_deadline(self):  # J29: the house line lands
        """The turn's deadline, the search's own first."""
        return min(super()._turn_deadline(), self.deadline)

    def input_scope(self, proj, fn, fork):
        # Imported builds can change headers/build dependencies outside this database.
        # They always go through their build judge; do not reuse their old trials here.  # J29: the house line lands
        """The inputs a variant is judged under, None on a fork: old trials never reused."""
        if fork:
            return None
        fresh_proj = self.net.project_row(proj["slug"])
        fresh_fn = self.net._function(fn["name"], proj["slug"])
        ctx = self.net._context(proj["id"], fresh_fn["unit"], fresh=True)  # (the memo can be a generation behind)
        if ctx is None:
            raise NetworkError("This project has no compiler header yet. Finish its setup before searching.")
        # Publishing this search's own improvement advances the save counter. It is
        # bookkeeping, not a compiler input: including it stopped the search after a win.
        config = json.loads(fresh_proj["config"])
        compiler = compiler_for(config, fresh_fn["vram"]) if config.get("compiler") else {}
        inputs = (json.dumps({"compiler": compiler, "gp": config.get("gp"),
                              "big_endian": config.get("big_endian"), "platform": config.get("platform")},
                             sort_keys=True), ctx["header"], ctx["version"],
                  tuple(fresh_fn[k] for k in ("id", "target", "relocs", "vram", "unit", "n_insns")))
        return hashlib.sha256(repr(inputs).encode()).digest()

    def baseline(self, agent, proj, fn, fork):  # J29: the house line lands
        """The saved C's own score measured, any scope change told honestly."""
        self.baseline_scope = self.input_scope(proj, fn, fork)
        self.measuring_baseline = True
        try:   # J57: the batch pays once (100th patch): the baseline is its own batch of one, the pair rides here
            with _judging_of(getattr(self, "net", None), proj):
                score = self._score(agent, proj, fn, fn["best_source"], float("inf"), fork)
        finally:
            self.measuring_baseline = False
        if score is None:
            raise NetworkError("The saved C no longer compiles or cannot be judged. Fix it in Edit before searching.")
        if self.input_scope(proj, fn, fork) != self.baseline_scope:
            raise NetworkError("Compiler, header or target changed while checking the baseline. Run the search again.")
        # A header/compiler change can make the saved scalar score obsolete. Rebase
        # only this unchanged source; a concurrent improvement must never be overwritten.
        with self.net.store.tx() as db:
            current = self.net._function(fn["name"], proj["slug"])
            if current["status"] == "open" and current["best_score"] != score:
                if current["best_source"] != fn["best_source"] or current["best_score"] != fn["best_score"]:
                    raise NetworkError("The saved candidate changed while checking its baseline. Run the search again.")
                db.execute("UPDATE functions SET best_score=? WHERE id=?", (score, fn["id"]))
        self.starting_score = self.best_score = score
        self.history = [{"tested": 0, "score": score}]
        self.report()
        return score

    def _score(self, agent, proj, fn, source, best, fork):  # J29: the house line lands
        """One variant judged against the best, its limits and cancel honoured. The ledger rides
        its own lock in two phases (J53: a whole batch scores side by side now, one candidate per
        lane), and the compile between them runs unlocked: the lanes overlap where the work is."""
        self.log.check_cancel()
        if time.monotonic() >= self.deadline:
            raise SearchLimit("Time limit reached")
        with self.rec_lock:  # ledger phase one: the visit, the gate, the cache's say, the variant's seat
            self.visited += 1
            if self.visited > max(100, self.limit * 20):
                raise SearchLimit("No new candidates available")
            scope = self.input_scope(proj, fn, fork)
            if self.baseline_scope is not None and scope != self.baseline_scope:
                raise SearchLimit("Compiler, header or target changed; run the search again")
            key = (scope, hashlib.sha256(source.encode()).digest())
            if not self.measuring_baseline and scope is not None and key in self.recent:
                previous = self.recent[key]
                if previous is None or previous >= best:
                    self.skipped += 1
                    self.report()
                    return previous
            if self.tested >= self.limit:
                raise SearchLimit("Variant limit reached")
            self.tested += 1
            if self.held and not self._renew(agent, fn):  # (another worker may have it by now: record nothing for it)
                raise SearchLimit("The function is no longer held by this search")
        score = super()._score(agent, proj, fn, source, best, fork)   # J53: the compile unlocks, the lanes overlap
        with self.rec_lock:  # ledger phase two: the scope recheck, the cache's write, the history, the report
            if self.input_scope(proj, fn, fork) != scope:
                raise SearchLimit("Compiler, header or target changed; run the search again")
            if scope is not None:
                self.recent[key] = score
                self.recent.move_to_end(key)
                if len(self.recent) > 1024:
                    self.recent.popitem(last=False)
            if self.measuring_baseline:
                return score
            if self.starting_score is None:
                self.starting_score = self.best_score = best
                self.history = [{"tested": 0, "score": best}]
            if score is not None and score < self.best_score:
                self.best_score = score
                self.history.append({"tested": self.tested, "score": score})
                if len(self.history) > 200:
                    self.history = self.history[:1] + self.history[2:-1:2] + self.history[-1:]
            self.report()
            if self.tested == 1 or self.tested % 25 == 0:
                self.log(f"Tested {self.tested} candidates; best score {min(best, score) if score is not None else best}.")
        return score

    def _batch_scores(self, agent, proj, fn, batch, turn, st, fork):
        """The deep search's whole batch scored at once, one candidate per lane: the machine this
        search bought rides the machine it has (the serial fold in permute.py still banks the
        verdicts in batch order). None candidates never ride; a candidate the project refuses rides
        out as its own NetworkError verdict; a limit that a lane raised re-raises in the ordered
        walk, in batch order, exactly where the serial loop would have raised it."""
        candidates = [cand for cand in batch if cand is not None]
        rides = []
        for cand in candidates:   # the same gates the serial lane kept: deadline, stop, each variant counted
            if time.monotonic() >= turn.deadline or st.stop.is_set():
                break
            st.add(variants=1)
            rides.append(cand)
        if not rides:
            return []
        progress = getattr(getattr(self, "net", None), "progress", None)
        dslug = _slug_of(proj) if progress is not None else None

        def _lane(cand):   # J57: the batch pays once (100th patch): the lane carries the batch's own pin
            local = getattr(progress, "local", None) if dslug else None
            if local is not None:
                local.judging = (dslug, (getattr(progress, "revisions", None) or {}).get(dslug, 0))
            try:
                return self._score(agent, proj, fn, cand, turn.best, fork)
            finally:
                if local is not None:
                    local.judging = None

        with _judging_of(getattr(self, "net", None), proj):  # J57: the batch pays once (100th patch)
            pool = ThreadPoolExecutor(min(len(rides), max(2, cores.usable())))  # J53: the full workout at last (96th patch)
            try:
                futures = [pool.submit(_lane, cand) for cand in rides]
            finally:
                pool.shutdown(wait=True)
            scored = []
            stop_at = time.monotonic() + _lane_wait()  # J56: every lane rides (99th patch) - the walk stops waiting
            for cand, future in zip(rides, futures):   # ordered: the first limit in batch order ends the walk
                left = stop_at - time.monotonic()
                try:
                    if left <= 0:
                        raise TimeoutError
                    scored.append((cand, future.result(timeout=left)))
                except TimeoutError:   # a lane that never answered: the variant carries the honest ceiling verdict
                    scored.append((cand, NetworkError("the deep permuter's lanes stopped answering: a variant hit "
                                                      "the wait ceiling (DECOMP_VIBE_LANE_WAIT, default 900 s)")))
                except NetworkError as e:
                    scored.append((cand, e))
        return scored


def run(net, slug: str, name: str, minutes: int, max_variants: int, log):
    """Use the same limited, lower-priority worker pool as automatic permutation."""
    return workers.pool().submit(_run, net, slug, name, minutes, max_variants, log).result()


def _run(net, slug: str, name: str, minutes: int, max_variants: int, log):  # J29: the house line lands
    """The deep search's whole run: held, searched, findings kept, claim released."""
    proj, fn = validate(net, slug, name, minutes, max_variants)
    search = Search(net, minutes, max_variants, log)
    search.report()
    state = State()
    agent, _ = net.local_agent(AGENT)
    reason = "Search ended"
    log("Deep permuter is testing this function with the project's compiler and byte comparison.")
    try:
        if not search._hold(agent, fn):
            raise NetworkError("This function was claimed meanwhile. Try again after it is released.")
        try:
            log("Checking the saved C against the current compiler, header and target.")
            best = search.baseline(agent, proj, fn, net.fork_slug(slug))
            if best > 0:
                current = net._function(name, slug)
                for family, candidate in permuter_local.variants(current["best_source"], name):
                    log.check_cancel()
                    score = search._score(agent, proj, current, candidate, best, net.fork_slug(slug))
                    if score is not None and score < best:
                        best = score
                        log(f"Local rewrite {family} improved the saved candidate.")
                    if score == 0:
                        break
        finally:
            search._let_go(agent, fn)
        while time.monotonic() < search.deadline and search.tested < search.limit:
            log.check_cancel()
            current = net._function(name, slug)
            if current["status"] == "matched":
                reason = "Matched"
                break
            before = state.variants
            search._permute(agent, proj, current, state)
            if state.variants == before:
                # A turn that couldn't hold the function: another worker has it between this search's turns (the
                # automatic permuter, an agent). Wait for it rather than end the search as if nothing was left. This
                # search's own claim is let go at the end of each turn, so a claim still there is someone else's.
                if net.store.one("SELECT 1 FROM claims WHERE function_id=? AND expires_at>?",
                                 current["id"], time.time()):
                    log("Another worker holds this function; waiting for its claim to end.")
                    # J45: the hot road runs warm (88th patch): a 100 ms look at the other's lease,
                    # so the slot frees the moment the hold ends instead of up to a quarter second late
                    time.sleep(min(0.1, max(0, search.deadline - time.monotonic())))
                    continue
                reason = "No further variants available"
                break
        else:
            reason = "Variant limit reached" if search.tested >= search.limit else "Time limit reached"
    except SearchLimit as error:
        reason = str(error)
    finally:
        search.report()
    current = net._function(name, slug)
    if current["status"] == "matched":
        reason = "Matched"
    log(f"{reason}: {search.tested} candidates tested; verified improvements were saved immediately.")
    return {"function": name, "reason": reason, "tested": search.tested,
            "matched": current["status"] == "matched", "best_score": current["best_score"]}


# W8: the MCP lane's own accounting for the at-most-2 rule (max_searches, above): the GUI counts its job
# rows in routes/projects.py, a fleet call has none, so this counter is what keeps a whole fleet from filling
# the machine with deep searches behind the same rule the GUI already ships. Refused calls never queue: an
# agent gets its refusal answer instead of a silently-stale connection waiting behind a stranger's search. The
# search itself is the GUI's own run(): its claim carries the deep-permuter's identity (network.MACHINE_AGENTS),
# renewed while it searches and let go when it ends, so it never collides with a worker's claim — validate()
# refuses a function another claim holds, and a 0 it finds is a match through the same judge a compile goes
# through.
_running = 0
_running_lock = threading.Lock()
# J42 (the storm): every running search also rides the registry, so a refusal can say WHAT runs and
# WHEN it ends — his logs held 1,143 hammerings of a bare "try again" in one hour and 362 more that
# asked the claim without its end; workers burned whole sessions on a door that said nothing else.
# The registry rides its own lock, never the slot counter's: its rows are read on every refusal,
# written once a search, and never wait on the slot's accounting to say their one line.
_RUNNING: dict[str, float] = {}  # J42: this run's row — its name -> the monotonic second its window ends
_RUNNING_LOCK = threading.Lock()  # J42: the registry rides its own lock, never the slot counter's
_STORM_WINDOW_S = 1800.0  # the storm's own memory: refusals older than this stop counting the streak
_storm: dict[str, list] = {"refusals": []}  # J42: the books — a (when, caller) row per refusal, pruned by the window


def describe_running() -> str:  # J42: the storm's first half — the runs, with the minutes left
    """Every running agent search in one line, soonest-ending first, minutes left each ("" when none):
    the piece a bare refusal never carried, on every refusal from now on."""
    now = time.monotonic()
    with _RUNNING_LOCK:
        rows = sorted(((end - now, who) for who, end in _RUNNING.items()), key=lambda row: row[0])
    return ", ".join(f"{who} ({max(0.0, left) / 60.0:.0f} min left)" for left, who in rows)


def _record_refusal(caller: str) -> list[float]:  # J42: one more refusal onto the storm's books
    """The caller's own refusal whens inside the window: stale rows pruned, the new one booked, the
    streak handed back (a row: (when as monotonic seconds, the caller it counts for))."""
    now = time.monotonic()
    with _RUNNING_LOCK:
        rows = [row for row in _storm["refusals"] if now - row[0] <= _STORM_WINDOW_S]
        rows.append((now, caller))
        _storm["refusals"][:] = rows
    return [when for when, who in rows if who == caller]


def _storm_hint(seen: list[float], caller: str) -> str:  # J42: the refusal's lesson, the streak said out loud
    """Quiet the first time and quiet for a nameless caller (the GUI's rows never counted); from the
    second refusal inside the window it owns the streak, the running searches' minutes left, and the
    productive place the wait buys — another function's try_compiler or claim, not this same door."""
    if not caller or len(seen) < 2:
        return ""
    now = time.monotonic()
    running = describe_running()
    return (f" — your refusal #{len(seen)} in {round(now - seen[0])} s"
            + (f": {running}" if running else "")
            + "; the wait buys another function's try_compiler or claim, not this door")


def storm_answer(caller: str) -> str:  # J42: the tools' refusal calls this; the storm says its piece
    """The refusal's second half: the caller's streak booked, the hint said — quiet once, quiet for
    the nameless, the lesson from the second refusal on."""
    return _storm_hint(_record_refusal(caller), caller)


def running() -> int:
    """How many agent-started deep searches are in flight (W8's slot count; the GUI's job rows apart)."""
    with _running_lock:
        return _running


def try_start(net, slug: str, name: str, minutes: int, max_variants: int, log, caller: str = ""):  # J42: the caller rides for the streak
    """W8's slot and the storm's answers (J42): one slot of max_searches() for the whole call, taken before
    anything compiles (None when the machine's share is full), released on every exit — and the run rides
    the registry, so every refusal names what runs and when the slot frees. `caller` is the asking side's
    own name (an agent's; the GUI's own or "" when nobody says): the storm's streak counts by it."""
    global _running
    who = name + (f"@{caller}" if caller else "")  # the registry's row name: the function, with its caller when one said
    with _running_lock:
        if _running >= max_searches():
            return None
        _running += 1
    with _RUNNING_LOCK:
        _RUNNING[who] = time.monotonic() + minutes * 60.0  # J42: the run's window — named on refusals, minutes left and all
    try:
        return run(net, slug, name, minutes, max_variants, log)
    finally:
        with _RUNNING_LOCK:
            _RUNNING.pop(who, None)
        with _running_lock:
            _running = max(0, _running - 1)
