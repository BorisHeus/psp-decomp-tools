"""Range checks: an agent's "this address range was built by another compiler" is a hypothesis, and decompdecomp tests
it on the functions next to it before the range applies.

GTA San Andreas gathered 72 compiler ranges in a day, many applied as soon as one function's C matched with another
compiler: CodeWarrior and GCC 2.9 ranges alternated within a few hundred bytes. One function proves little: a few
instructions often come out the same from two compilers, and C that isn't the original's can happen to match with
the wrong one (a quirk). The linker lays out one object file after another, and an object file is one compiler, so a
real range shows on its neighbours too.

A check walks out from the function that started it, on both sides, and gives each neighbour a verdict:
- confirmed: its C matches the game with the range's compiler and not with today's (the judge, both compilers);
- refuted: it's matched with today's compiler and its C doesn't match with the range's, or its code shows a habit
  the range's compiler never has (compilermap: -G0 code never reads through $gp, ...), or the judge's survey
  confirmed another compiler for it;
- neutral: its C matches with both (too little code to tell), or it's too short to test;
- unknown: no C that matches yet.
Free evidence first (matches, attempts agents already made, the survey, habits); where none settles it, the nearest
unknown neighbour becomes a task: it's put first in line for the next agent, with a note saying what to test. An
agent that gives up on it says nothing about the compiler (inconclusive, not a quirk): the next neighbour is tried.

The verdict: confirmed when a second function confirms it (the range then covers the confirmed functions and what
lies between them, never past a refuted one, and applies itself if the user lets proven compiler changes apply);
a quirk when the nearest testable neighbours on both sides are refuted and nothing else confirms it (the suggestion
is dismissed and the function gets a note: find C that matches with the game's compiler); waiting when the tasks
ran out without an answer.
"""

from __future__ import annotations

import bisect
import copy
import hashlib
import logging
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor  # J28: the wide weigh's own bounded lane
from dataclasses import dataclass

from .. import compilermap
from ..network import NetworkError, _ago
from ..project import compiler_for
from ..toolchains import ToolchainError
from . import workers  # J58: the checks follow the machine (101st patch) - a task gate that said 4 on every box
from .support import KNOBS  # J28: the wide weigh's lane floor, when nothing on the net sized it

MIN_INSNS = 12  # a shorter function comes out the same from several compilers: it can't confirm or refute anything
REACH = 3  # testable neighbours looked at on each side, beyond the suggested ranges
MAX_TASKS = max(4, min(12, workers.WORKERS))  # J58: the checks follow the machine (101st patch) - neighbours given before a wait
OPEN = ("checking", "waiting")  # a check's states while it can still change
# GTA San Andreas: every match started a recheck of its 62 open checks, 17 s each, and matches came faster than that
# (92 rechecks queued at once). Now a project's rechecks wait this long after the last request and run as one.
RECHECK_DEBOUNCE_SECONDS = 2.0
_RECHECK_QUIET_SECONDS = 0.05  # J45: the hot road runs warm (88th patch): how long a drain waits for the next ask
VERDICTS_KEPT = 4096  # judge verdicts remembered: the same C with the same compiler gives the same answer
VERDICT_MEMOS_KEPT = 4096  # J36 (the verdict survives the restart): the persisted memo's own bound
VERDICT_MEMOS_PRUNE = 256  # every N banks the persisted memo trims to its bound and ages
VERDICT_MEMOS_DAYS = 30  # a persisted verdict's honest age: past it, the judge is asked again
# #260 review: only a check saved before this process started can say the app restarted. propose() saves a new check
# as "checking" a moment before recheck() marks its project working, and normalise() must not catch it in between.
PROCESS_STARTED = time.time()
# What a check reads of every function, once per run. Never the assembly: GTA San Andreas's is 73 MB, and reading
# every column (`SELECT *`) for each of the 62 checks was 14 of the 17 seconds.
ROW_COLUMNS = "id, name, vram, size, n_insns, status"
# what the judge needs, read only for the few neighbours a check gives a verdict
JUDGE_COLUMNS = "id, project_id, name, unit, vram, rom_offset, size, n_insns, status, target, relocs, matched_source, best_source"
# why checks were dismissed when the suggested compiler's flags didn't count (RangeChecks.reopen)
WRONG_QUIRK = "matches the game with today's compiler too"
log = logging.getLogger("decompdecomp")


def _starved_h(checks: list) -> float:  # J42: the oldest's wait, the meter's own half — his backlog said 601 h
    """The oldest-started check's wait in hours (0.0 for an empty pass): the starved one says its
    age where the operator reads the meter, not only in the board's SQL."""
    now = time.time()
    return max(0.0, (now - min((c.get("t") or now) for c in checks)) / 3600.0) if checks else 0.0


@dataclass
class Step:  # J31: the lane line lands
    """One step of the range walk: its span in VRAM, its verdict."""
    vram: int
    end: int
    verdict: str  # confirmed | refuted | neutral | unknown | origin


def evaluate(left: list[Step], origin: Step, right: list[Step]) -> tuple[str, int, int, Step | None]:
    """(status, start, end, next to test) from the verdicts walking out from the origin (left: nearest first).
    status: confirmed | quirk | checking. start-end: the range the evidence supports (confirmed functions and what
    lies between them, up to the first refuted one on each side)."""
    start, end, confirmed, walls = origin.vram, origin.end, 1 if origin.verdict in ("origin", "confirmed") else 0, 0
    unknown: list[tuple[int, int, Step]] = []  # (distance, side, step): the nearest one is tested next
    for n, side in enumerate((left, right)):
        reach = None
        for i, step in enumerate(side):
            if step.verdict == "refuted":
                walls += step is next((s for s in side if s.verdict != "neutral"), None)
                break
            if step.verdict == "unknown":
                unknown.append((i, n, step))
                break
            if step.verdict == "confirmed":
                confirmed += 1
                reach = step
        if reach is not None:
            start, end = min(start, reach.vram), max(end, reach.end)
    if confirmed >= 2:
        return "confirmed", start, end, None
    if walls == 2 and confirmed <= 1:
        return "quirk", origin.vram, origin.end, None
    return "checking", origin.vram, origin.end, min(unknown, key=lambda u: u[:2])[2] if unknown else None


def _memo_key(key) -> str:
    """The five-part verdict key as one stable text the store can hold (J36): the same parts _judged
    assembles, hashed once — the persisted memo's only shape, never shown anywhere else."""
    return hashlib.sha1(repr(key).encode("utf-8", "replace")).hexdigest()


class RangeChecks:
    """The checks of every project, kept in its settings (cfg["range_checks"]), worked on in the background."""

    background = True  # checks compile: in a thread of their own (tests run them in place)

    def __init__(self, net):  # J29: the house line lands
        """The re-weigh board: one run at a time, a debounced queue per project, verdict memos, and the wide weigh's pool."""
        self.net = net
        self._lock = threading.Lock()  # one run at a time
        self._queue_lock = threading.Lock()
        self._pending: dict[str, set] = {}  # slug -> ids of the checks to weigh again (None: every open one)
        self._draining: set[str] = set()  # projects with a run waiting or running
        self._wake: dict[str, threading.Event] = {}  # a weigh ask wakes its drain thread
        self._verdicts: dict[tuple, bool] = {}  # see _judged
        self._wide_lock = threading.Lock()  # J28: the wide weigh's pool, one width at a time
        self._memo_lock = threading.Lock()  # J36 (the verdict rides once): the memo and its in-flight
        # map stay consistent across the wide weigh's lanes — two lanes asking the same verdict
        # share one compile instead of each paying for it
        self._inflight: dict[tuple, threading.Event] = {}  # J36: the verdict compiling right now
        self._memo_banks = 0  # J36: the persisted memo's bank counter, its prune's own clock
        self._wide = None  # its lanes: built at the first wide pass, rebuilt when the width changes
        self._wide_lanes = 0

    # ------------------------------------------------------------------ starting one

    def propose(self, proj, suggestion: dict, function: str | None, toolchain: str, flags: list[str],
                spans: list[list[int]], source: str = "") -> str:
        """An agent suggested ranges for another compiler: test them before they apply. Returns what the agent is told."""
        fn = self.net._function(function, proj["slug"]) if function else None
        check = {"id": 0, "suggestion": suggestion["id"], "toolchain": toolchain, "flags": list(flags),
                 "origin": fn["vram"] if fn else None, "origin_source": source or None, "spans": spans,
                 "status": "checking", "evidence": {}, "tasks": [], "given_up": [], "range": None, "t": time.time(),
                 "no_task": False}  # J16: a second suggestion over the same range reuses the check that tests it,
        my_spans = sorted(tuple(s) for s in spans)  # and no_task remembers an announced wait (see _task)

        def add(cfg):  # J29: the house line lands
            """Fold a proposed check into the config beside its twin — one row per range, both suggestions ride it."""
            items = cfg.setdefault("range_checks", [])
            same = next((c for c in items if c["status"] in ("checking", "waiting") and c["toolchain"] == toolchain
                         and c["flags"] == check["flags"] and c["origin"] == check["origin"]), None)
            if same is None:  # J16: the live board ran twin rows over one range (its fleet proposed it from
                same = next((c for c in items  # several functions): one check weighs it, both suggestions ride it
                             if c["status"] in ("checking", "waiting") and c["toolchain"] == toolchain
                             and c["flags"] == check["flags"]
                             and sorted(tuple(s) for s in c.get("spans") or []) == my_spans), None)
                if same is not None:
                    reuse.append(same)
                    for kk, vv in (check["evidence"] or {}).items():  # anything the twin carried banks into it
                        same["evidence"].setdefault(kk, vv)
                    for s in cfg.get("suggestions", []):
                        if s["id"] == suggestion["id"]:
                            s["check"] = f"range check #{same['id']}: same compiler, same range; its verdict settles both"
                else:  # J16: and a range the evidence already confirmed never reopens as a dead twin
                    done = next((c for c in items if c["status"] == "confirmed" and c["toolchain"] == toolchain
                                 and c["flags"] == check["flags"]
                                 and sorted(tuple(s) for s in c.get("spans") or []) == my_spans), None)
                    if done is not None:
                        reuse.append(done)
                        won.append(done)
                        for s in cfg.get("suggestions", []):
                            if s["id"] == suggestion["id"]:
                                s["check"] = f"range check #{done['id']}: {done.get('said') or 'confirmed'}"
                                if s["status"] == "open":
                                    s["status"] = "applied"
            if same is None and not won:
                check["id"] = max((c["id"] for c in items), default=0) + 1
                items.append(check)
            found.append(same or (won[0] if won else check))
        found: list[dict] = []
        reuse: list[dict] = []
        won: list[dict] = []
        self.net._update_cfg(proj["slug"], add)
        c = found[0]
        if won:
            a, b = c["range"]                       # J17: hex, not the tuple's Python repr — the operator
            return (f"Range check #{c['id']} already confirmed this range (0x{a:X}-0x{b:X}): the suggested "  # reads spans
                    f"compiler applies over it, so no new check needed. Suggestion #{suggestion['id']} rides "
                    f"its verdict; compiler_map() shows the range it landed.")
        if reuse:
            self.recheck(proj["slug"], c["id"])  # a re-proposal re-weighs: evidence may have arrived since
            return (f"Range check #{c['id']} already tests this range (same compiler, same spans): suggestion "
                    f"#{suggestion['id']} rides its verdict with the one that started it - one weigh settles "
                    f"both, and no second row banks the same verdicts twice. compiler_map() shows how it "
                    f"goes; a neighbour may come to an agent as a task.")
        self.recheck(proj["slug"], c["id"])
        return (f"Range check #{c['id']} started: decompdecomp tests the functions next to it with the judge before the "
                f"range applies (one function proves little: C can match with the wrong compiler by chance). "
                f"compiler_map() shows how it goes; a neighbour may come to an agent as a task.")

    # ------------------------------------------------------------------ evidence

    def _rows(self, proj) -> list:  # J29: the house line lands
        """The project's functions by address: the ground every walk steps across."""
        return self.net.store.all(f"SELECT {ROW_COLUMNS} FROM functions WHERE project_id=? AND vram IS NOT NULL "
                                  "ORDER BY vram", proj["id"])

    @staticmethod
    def _at(rows, vram: int):  # J29: the house line lands
        """The row at one address, or None when no function sits there."""
        return next((r for r in rows if r["vram"] == vram), None)

    def _open(self, proj) -> list[dict]:
        """The open checks, each a copy of its own to change (the settings they're read from are shared)."""
        return [copy.deepcopy(c) for c in self.net.cfg(proj).get("range_checks", []) if c["status"] in OPEN]

    def active(self, proj) -> list[dict]:
        """`_open` for prompts (the project_info page): the checks still weighing, oldest-started first."""
        return sorted(self._open(proj), key=lambda c: c.get("t") or 0)

    def working(self, slug: str) -> bool:
        """Whether this project's checks are being weighed now, or wait on the recheck debounce."""
        with self._queue_lock:
            return slug in self._draining

    def normalise(self, slug: str) -> int:
        """A check saved as "checking" with no run behind it (an older version, or the app stopped mid-weigh) is
        waiting, with a reason: #260, the Settings panel said "checking…" forever after a restart. A run under way
        keeps its checks."""
        if self.working(slug):
            return 0
        try:
            proj = self.net._project(slug)
        except NetworkError:
            return 0
        stale = [c for c in self.net.cfg(proj).get("range_checks", [])
                 if c["status"] == "checking" and (c.get("t") or 0) < PROCESS_STARTED]
        if not stale:
            return 0

        def change(cfg):  # J29: the house line lands
            """Demote every checking row the restart orphaned back to waiting, saying why once."""
            for c in cfg.get("range_checks", []):
                if c["status"] == "checking" and (c.get("t") or 0) < PROCESS_STARTED:
                    c["status"] = "waiting"
                    c["said"] = ("waiting: the app restarted before it finished; the startup sweep weighs it "
                                 "again in a moment")
        self.net._update_cfg(slug, change)
        return len(stale)

    def _merge_twins(self, proj, open_: list[dict]) -> int:
        """J17: the live board's own twins — checks filed over one range by several workers proposing it
        from several functions (#455/#472 over 0x8810400-0x8811400, five more pairs beside them): J16's
        propose() stopped minting NEW twins, but the rows already sitting on the board stayed, each banked
        the same verdicts twice and each answered to a different suggestion. The sweep folds them before
        it weighs: the oldest check of a (compiler, flags, spans) group keeps everything, its twins turn
        "merged" with a said pointing at it, and each twin's suggestion re-points to the keeper — one
        weigh settles the range for all of them. Never on settled rows: a confirmed twin stays evidence."""
        groups: dict[tuple, list[dict]] = defaultdict(list)
        for c in open_:
            groups[(c["toolchain"], tuple(c.get("flags") or []),
                   tuple(sorted(tuple(s) for s in c.get("spans") or [])))].append(c)  # J32: the dict's first use makes its list
        twins = [(sorted(g, key=lambda c: (c.get("t") or 0, c.get("id") or 0))[0], g)
                 for g in groups.values() if len(g) > 1]
        if not twins:
            return 0
        counted = [0]

        def change(cfg):  # J29: the house line lands
            """Fold twin rows into their keepers: evidence and tasks banked, the copies dropped."""
            by_id = {c.get("id"): c for c in cfg.get("range_checks") or []}
            for keep, group in twins:
                k = by_id.get(keep["id"])
                if not k or k.get("status") not in ("checking", "waiting"):
                    continue  # a weigh settled it between the read and the merge: its twins re-read
                for d in group:
                    if d["id"] == k["id"]:
                        continue
                    dd = by_id.get(d["id"])
                    if not dd or dd.get("status") not in ("checking", "waiting"):
                        continue
                    for kk, vv in (dd.get("evidence") or {}).items():  # what the twin banked rides the keeper
                        k.setdefault("evidence", {}).setdefault(kk, vv)
                    seen = set(k.get("tasks") or [])
                    k["tasks"] = (k.get("tasks") or []) + [extra for extra in (dd.get("tasks") or [])
                                                           if extra not in seen and not seen.add(extra)]  # J34: the shape sharpens
                    seen = set(k.get("given_up") or [])
                    k["given_up"] = (k.get("given_up") or []) + [gone for gone in (dd.get("given_up") or [])
                                                                   if gone not in seen and not seen.add(gone)]  # J34: the shape sharpens
                    dd["status"] = "merged"
                    dd["said"] = f"merged into range check #{k['id']} (same compiler, same range)"
                    for s in cfg.get("suggestions") or []:
                        if (s.get("check") or "").startswith(f"range check #{d['id']}:"):
                            s["check"] = f"range check #{k['id']}: its twin folded into the one that weighs it"
                    counted[0] += 1
        self.net._update_cfg(proj["slug"], change)
        return counted[0]

    def sweep(self, slug: str) -> int:
        """J16 (the verdicts move): on startup, every open check is weighed again in the background. The
        live board's oldest had waited 569 hours with confirming verdicts already banked, because nothing
        but a probe, a give-up or a proposal ever ran a weigh — a restart orphans a check mid-story, and
        the fleet pays for its verdicts again on every answer. The sweep reads the same evidence the
        weigh reads, free verdicts first: what two banked confirmations settle settles without a compile.
        Returns how many open checks it queued, 0 when the project keeps none or is already weighing."""
        try:
            if self.working(slug):
                return 0  # never double-weigh: a project whose checks are running or queued keeps its turn
            proj = self.net._project(slug)
        except NetworkError:
            return 0
        open_ = self._open(proj)
        if not open_:
            return 0
        merged = self._merge_twins(proj, open_)  # J17: the board's own twins fold before the weigh
        if merged:
            proj = self.net._project(proj["slug"])
            open_ = self._open(proj)
            if not open_:
                return 0  # nothing but twins: their one keeper now carries every verdict they banked
        settleable = sum(                       # J17: what the sweep settles without one compile —
            1 for c in open_                    # the free wins, said in the line the operator reads first
            if sum(1 for v in (c.get("evidence") or {}).values() if v == "confirmed") >= 2)
        oldest = min((c.get("t") or 0 for c in open_ if c.get("t")), default=0)
        log.info("the startup sweep weighs %d open range check(s) for %s again "
                 "(%d settle on banked verdicts alone, no compiles%s%s)",
                 len(open_), slug, settleable,
                 f"; the oldest has waited {_ago(oldest)}" if oldest else "",
                 f"; {merged} twin(s) merged into the check that already weighs their range" if merged else "")
        self.recheck(slug, None)
        return len(open_)

    def _judged(self, proj, fn, label, source: str) -> bool:
        """The judge's verdict on C built with a compiler, remembered by the C's hash: a recheck after every match
        asked the same questions again, two compiles for each neighbour. A new header version asks again.

        J36 (the verdict rides once): two lanes asking the same verdict at the same moment now share
        one compile — the J28 wide-weigh's own accepted caveat, closed. J36 (the verdict survives the
        restart): under the experimental unlock the memo also banks into the store, so the boot's
        sweep and every re-weigh stop re-buying verdicts an earlier run already paid for — the same
        five-part key, read through before a compile is spent."""
        ctx = self.net._context(proj["id"], fn["unit"])
        # shortcut: a renamed symbol can change what C links to, and a remembered verdict doesn't see it until the
        # app restarts; key verdicts by the symbols' version too if a check ever goes wrong that way.
        # (The unlock's persisted half widens exactly this window — a restart no longer re-asks —
        # which is why it rides a gate and its verdicts age: VERDICT_MEMOS_DAYS.)
        key = (fn["id"], fn["size"], label, hashlib.sha1(source.encode("utf-8", "replace")).hexdigest(),
               (ctx["unit"], ctx["version"]) if ctx else None)
        memo = self._verdicts.get(key)
        if memo is not None:
            return memo
        memo = self._memo_stored(key)  # J36: the verdict survives the restart (the unlock's gate)
        if memo is not None:
            self._bank(key, memo)
            return memo
        while True:  # J36: the in-flight share — one lane compiles, every other lane attends
            with self._memo_lock:
                ev = self._inflight.get(key)
                if ev is None:
                    ev = threading.Event()  # this lane owns the compile and owes the others its answer
                    self._inflight[key] = ev
                    mine = True
                else:
                    mine = False
            if not mine:
                ev.wait()
                verdict = self._verdicts.get(key)  # the compiling lane banked it — or it failed:
                if verdict is not None:  # banked, the answer stands
                    return verdict
                continue  # the compiling lane failed its weigh: take the verdict yourself
            try:
                verdict = self.net._judge_with(proj, fn, label[0], list(label[1]), source)[0]
            finally:
                with self._memo_lock:
                    self._inflight.pop(key, None)  # gone before the signal: no lane parks on a ghost
                ev.set()
            self._bank(key, verdict)
            return verdict

    def _bank(self, key, verdict) -> None:
        """J36 (the verdict rides once): one place banks a verdict — the in-memory memo the app has
        always kept, and, under the experimental unlock, the store's persisted half."""
        with self._memo_lock:
            if len(self._verdicts) >= VERDICTS_KEPT:
                self._verdicts.pop(next(iter(self._verdicts)))  # the oldest
            self._verdicts[key] = verdict
        if getattr(self.net, "experimental", False):  # the unlock's gate, read per bank
            self._bank_stored(key, verdict)

    def _memo_stored(self, key) -> bool | None:
        """Whether the store's persisted memo already holds this verdict (J36, the experimental
        unlock's own half): None when the unlock is off or the verdict never banked."""
        if not getattr(self.net, "experimental", False):
            return None
        row = self.net.store.one("SELECT v FROM verdict_memos WHERE k=?", _memo_key(key))
        return bool(row["v"]) if row is not None else None

    def _bank_stored(self, key, verdict) -> None:
        """The unlock's own half (J36): the verdict banks beside its memory, bounded like the memory
        (VERDICT_MEMOS_KEPT) and aged (VERDICT_MEMOS_DAYS), trimmed on the bank counter's clock."""
        with self.net.store.tx() as db:
            db.execute("INSERT OR REPLACE INTO verdict_memos(k, v, at) VALUES(?, ?, ?)",
                       (_memo_key(key), 1 if verdict else 0, time.time()))
            self._memo_banks += 1
            if self._memo_banks % VERDICT_MEMOS_PRUNE == 0:  # the bound and the age, one pass
                db.execute("DELETE FROM verdict_memos WHERE k IN (SELECT k FROM verdict_memos "
                           "ORDER BY at DESC LIMIT -1 OFFSET ?)", (VERDICT_MEMOS_KEPT,))
                db.execute("DELETE FROM verdict_memos WHERE at < ?",
                           (time.time() - VERDICT_MEMOS_DAYS * 86400,))

    def _classify(self, proj, cfg, fn, label, cmap, survey: dict, source: str | None = None) -> str:
        """One function's verdict on "built by `label`" (see the module's docstring)."""
        if (fn["n_insns"] or 0) < MIN_INSNS:
            return "neutral"
        own = compiler_for(cfg, fn["vram"])
        built = (own["toolchain"], tuple(own["flags"]))  # what it's built with now (and matched with, if it is)
        kind = compilermap.kind(label)
        # the other side of the question: today's compiler, or the game's own where the range already applies. Whole
        # labels, flags and all: by kind, IDO -O1 or -framepointer was the same as an IDO -O2 game's compiler, and 85
        # suggestions on an N64 game were dismissed without a compile, functions that match only with them included
        other = built if built != label else (cfg["compiler"]["toolchain"], tuple(cfg["compiler"]["flags"]))
        if other == label:
            return "neutral"  # the range's compiler is the game's: nothing to tell apart
        fn = self.net.store.one(f"SELECT {JUDGE_COLUMNS} FROM functions WHERE id=?", fn["id"]) or fn
        if cmap is not None and fn["target"] and cmap.never.get(kind) and (
                set(cmap.never[kind]) & set(compilermap.quirks(fn["target"], bool(cfg.get("big_endian", True))))):
            return "refuted"
        said = survey.get(str(fn["vram"]))
        if said:
            return "confirmed" if (said[0], tuple(said[1])) == label else "refuted"
        judge = lambda lab, src: self._judged(proj, fn, lab, src)  # noqa: E731
        if fn["status"] == "matched" and fn["matched_source"]:  # it matches with what it's built with: try the other
            src = fn["matched_source"]
            if built == label:
                return "neutral" if judge(other, src) else "confirmed"
            return "neutral" if judge(label, src) else "refuted"
        src = source or self.net._source_of(fn)
        if not src or not judge(label, src):
            return "unknown"
        return "neutral" if judge(other, src) else "confirmed"

    def recheck(self, slug: str, cid: int | None = None, background: bool = True) -> None:
        """Weigh the evidence of a check (or all open ones) again: after it starts, a match, a try_compiler, a give-up.
        In the background, one run per project: it starts a moment after the last request, so a burst of matches is
        one run, and requests made while it runs make one more run after it."""
        if not (background and self.background):
            self._run(slug, {cid})
            return
        with self._queue_lock:
            self._pending.setdefault(slug, set()).add(cid)
            self._wake.setdefault(slug, threading.Event()).set()  # J45: the hot road runs warm (88th patch): the ask wakes the drain, the drain stops sleeping blind
            if slug in self._draining:
                return
            self._draining.add(slug)
        try:
            threading.Thread(target=self._drain, args=(slug,), daemon=True, name=f"range-check-{slug}").start()
        except RuntimeError:  # #260 review: "can't start new thread": _drain never runs, nor its finally
            with self._queue_lock:
                wanted = self._pending.pop(slug, set())
                self._draining.discard(slug)
            log.exception("the range check for %s could not start", slug)
            try:
                proj = self.net._project(slug)
                for c in self._open(proj):
                    if c["status"] != "checking" or not (None in wanted or c["id"] in wanted):
                        continue  # (a check already waiting keeps the reason it waits for)
                    self._wait_stored(proj, c["id"], "waiting: the app could not start the check; the next match "
                                                     "tries again")
            except Exception:  # noqa: BLE001  the failure to start is the one to report
                log.exception("the range checks for %s could not be marked waiting", slug)

    def _drain(self, slug: str) -> None:  # J29: the house line lands
        """The drain thread: debounce, then weigh, until its project's queue is empty."""
        try:
            while True:
                # J45: the hot road runs warm (88th patch): the wait is a quiet window — each new ask re-arms
                # a short settle, the debounce stays the ceiling for a storm — so one matching burst weighs
                # in a fraction of a second instead of the fixed two seconds the blind sleep cost
                wake = self._wake.setdefault(slug, threading.Event())
                wake.clear()
                started = time.monotonic()
                while True:
                    if wake.wait(min(_RECHECK_QUIET_SECONDS, RECHECK_DEBOUNCE_SECONDS)):
                        wake.clear()  # a newer ask joined the burst: re-arm the quiet window
                        if time.monotonic() - started >= RECHECK_DEBOUNCE_SECONDS:
                            break  # a storm runs at the debounce ceiling, exactly as before
                        continue
                    break
                with self._queue_lock:
                    wanted = self._pending.pop(slug, set())
                    if not wanted:
                        self._draining.discard(slug)
                        return
                self._run(slug, wanted)
        finally:
            with self._queue_lock:
                self._draining.discard(slug)

    def _lanes(self) -> int:
        """J28 (the wide weigh): how many lanes one pass may weigh across. The boot's own sweep used to run
        its verdicts one at a time and the machine sat idle around each compile it waited on — the compiler's
        slot gate was always the machine's whole width, the queue just never offered it two. build_mcp sizes
        the net's width like it sizes the harvest's flag (the env var first, the settings key next); a net
        nothing sized (a probe, a test) keeps the floor: workers.py's own law, the machine minus the app."""
        w = getattr(self.net, "weigh_lanes", None)
        if not isinstance(w, int):  # nothing sized this net (a probe, a test): the floor stands
            return max(1, KNOBS["weigh_lanes"][1])
        return max(1, w)  # a deliberate zero is the off, the harvest flag's own law: one lane

    def _pool(self, width: int) -> ThreadPoolExecutor:
        """The pass's own bounded lane (J28), rebuilt when its width changes. A pass joins every future it
        opened before it returns, so a swap lands between passes and never strands a weigh."""
        with self._wide_lock:
            if self._wide is None or self._wide_lanes != width:
                if self._wide is not None:
                    self._wide.shutdown(wait=False)
                self._wide = ThreadPoolExecutor(max_workers=width, thread_name_prefix="weigh-lane")
                self._wide_lanes = width
            return self._wide

    def _one(self, proj, c: dict, rows, at, cmap) -> None:
        """One check weighed, either lane: its failure is its own wait, never a pass-wide stall (#260)."""
        try:
            self._weigh(proj, c, rows, at, cmap)
        except Exception:  # noqa: BLE001  #260: a check that failed waits, it doesn't say "checking"
            log.exception("range check #%s failed", c["id"])
            self._wait_stored(proj, c["id"], "waiting: weighing it failed; the next match tries again")

    def _wide_pass(self, proj, checks: list[dict], rows, at, cmap, width: int) -> None:
        """J28 (the wide weigh): the same pass _run always ran, across its own bounded lanes. The evidence-first
        order still queues (the futures submit in it), every check keeps its own verdicts and its own failure
        wait, and the compiles still queue on the compiler's slot gate — the one CPU the lanes can't crowd.
        The meter speaks at both ends, so a boot never reads as hung: one line says the work opened, one says
        what it settled and how long it took."""
        t0 = time.time()
        log.info("the wide weigh opens: %d range check(s) across %d lane(s) for %s, oldest waited %.1f h",
                 len(checks), width, proj["slug"], _starved_h(checks))  # J42: the starved oldest rides the meter
        with self.net.store.tx() as db:
            self.net._event(db, proj["id"], None, "compiler",
                            f"the full-throttle weigh opens: {len(checks)} range check(s) across {width} lane(s)")
        try:
            pool = self._pool(width)
        except RuntimeError:  # #260: not one thread more — the pass keeps its one lane and still weighs
            log.exception("the wide weigh could not open its lanes; weighing one deep for %s", proj["slug"])
            for c in checks:
                self._one(proj, c, rows, at, cmap)
            return
        futures = []
        try:
            futures.extend(pool.submit(self._one, proj, c, rows, at, cmap) for c in checks)  # J31: the shape sharpens
        except RuntimeError:  # a thread refused mid-queue: the unsubmitted ones keep the drain's own lane
            log.exception("the wide weigh lost a lane mid-queue; the rest weigh one deep for %s", proj["slug"])
            for c in checks[len(futures):]:  # the submit that raised queued nothing
                self._one(proj, c, rows, at, cmap)
        for f in futures:
            f.result()  # _one never raises: a check's failure stays its own wait, the pass never dies on it
        confirmed = sum(1 for c in checks if c.get("status") == "confirmed")
        quirks = sum(1 for c in checks if c.get("status") == "quirk")
        rest = len(checks) - confirmed - quirks
        secs = time.time() - t0
        log.info("the wide weigh done in %.1f s: %d confirmed, %d quirk(s), %d waiting",
                 secs, confirmed, quirks, rest)
        with self.net.store.tx() as db:
            self.net._event(db, proj["id"], None, "compiler",
                            f"the full-throttle weigh is done in {secs:.1f} s: {confirmed} confirmed, "
                            f"{quirks} quirk(s), {rest} waiting — the lanes stand free for the next pass")

    def _run(self, slug: str, wanted: set) -> None:
        """Weigh the wanted checks (None: every open one), reading every function's address and size, and the
        compiler map, once for all of them."""
        with self._lock:
            proj = None
            checks: list[dict] = []
            try:
                proj = self.net._project(slug)
                checks = [c for c in self._open(proj) if None in wanted or c["id"] in wanted]
                if not checks:
                    return
                checks.sort(key=lambda c: (          # J17: evidence first — the check one verdict from
                    -sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted")),
                    c.get("t") or 0, c.get("id") or 0))  # settling weighs before the untouched one
                rows = self._rows(proj)
                at = {r["vram"]: i for i, r in enumerate(rows)}
                cmap = self.net.compiler_map(proj)
                with self._queue_lock:  # J28: only the queue's own thread (the drain: the boot's sweep,
                    drawn = slug in self._draining  # and every match's debounced recheck) opens the wide
                width = 1 if len(checks) < 2 or not self.background or not drawn else max(1, self._lanes())
                if width > 1:  # J28: the wide weigh — the pass that used to hold every verdict behind the
                    self._wide_pass(proj, checks, rows, at, cmap, width)  # one compile it waited on now
                else:  # hands the machine's whole slot gate its checks, evidence first, one a lane
                    for c in checks:
                        self._one(proj, c, rows, at, cmap)
            except Exception:  # noqa: BLE001  a check never stands between an agent and its work: it waits
                log.exception("range check failed")
                for c in checks:  # (#260: no check this run was to weigh stays "checking" with no work behind it)
                    try:
                        self._wait_stored(proj, c["id"], "waiting: weighing it failed; the next match tries again")
                    except Exception:  # noqa: BLE001  the run's own failure is the one to report
                        log.exception("range check #%s could not be marked waiting", c["id"])

    def _weigh(self, proj, c: dict, rows: list, at: dict[int, int], cmap) -> None:
        """One check, from its functions in address order (`at`: address -> index) and the compiler map."""
        cfg = self.net.cfg(proj)
        label = (c["toolchain"], tuple(c["flags"]))
        survey = (cfg.get("compiler_survey") or {}).get("confirmed", {})
        if not rows:
            self._wait(proj, c, "waiting: this project has no functions to test the range on yet")
            return
        inside = lambda r: any(a <= r["vram"] < b for a, b in c["spans"])  # noqa: E731
        if c["origin"] in at:
            o = at[c["origin"]]
        else:  # no function of its own (ranges alone, or an audit): the first function in the ranges stands for them
            firsts = [i for a, b in c["spans"] if (i := bisect.bisect_left(rows, a, key=lambda r: r["vram"])) < len(rows)
                      and rows[i]["vram"] < b]
            if not firsts:
                self._wait(proj, c, "waiting: the suggested range no longer holds a function")
                return
            o = min(firsts)
        evidence = dict(c["evidence"])
        # J16: verdicts already banked settle the check before anything compiles (the fleet's live read:
        # checks sat "waiting" for hundreds of hours with two confirming matches banked, because nothing
        # re-weighed them). Two banked confirmations are the check's own rule (a second function's word),
        # and the quirk branch below never runs past them: the module's law says a quirk is what nothing
        # else confirms. The range covers what the banked verdicts support, never past a refuted one.
        banked = [k for k, v in evidence.items() if v == "confirmed"]
        if len(banked) >= 2:
            rows_b = [r for k in banked if (r := self._at(rows, int(k)))]
            conf_lo = min(r["vram"] for r in rows_b)  # the confirmed functions make up the range's own extent;
            conf_hi = max(r["vram"] + r["size"] for r in rows_b)  # a refuted one outside it clips it (the
            start = min([conf_lo] + [a for a, _ in c["spans"]])  # same clip the walked verdict applies: never
            end = max([conf_hi] + [b for _, b in c["spans"]])  # past a refuted one)
            for k, v in evidence.items():
                if v != "refuted" or not (r := self._at(rows, int(k))):
                    continue
                if r["vram"] + r["size"] <= conf_lo:  # below the confirmed extent: the range never reaches past
                    start = max(start, r["vram"] + r["size"])
                if r["vram"] >= conf_hi:  # above it: likewise
                    end = min(end, r["vram"])
            return self._finish(proj, c, rows, "confirmed", start, end, evidence,
                                f"{len(banked)} banked verdicts confirm it, two functions' word or more")

        def verdict(r) -> str:  # J29: the house line lands
            """One row's verdict, memoed: the walk asks, the evidence remembers."""
            key = str(r["vram"])
            if evidence.get(key) in ("confirmed", "refuted"):
                return evidence[key]
            evidence[key] = self._classify(proj, cfg, r, label, cmap, survey)
            if evidence[key] == "unknown" and key in c["given_up"]:
                return "neutral"  # an agent gave up on it: no evidence either way, the walk goes past it
            return evidence[key]
        origin = rows[o]
        if c["origin"] in at:
            v = self._classify(proj, cfg, origin, label, cmap, survey, c.get("origin_source"))
            short = (origin["n_insns"] or 0) < MIN_INSNS  # too short to tell anything: its neighbours decide
            if v == "neutral" and not short and not any(e == "confirmed" for e in evidence.values()):
                # its own C matches with today's compiler too: no evidence at all — but only when nothing
                # else the check holds confirms its range (J16: a quirk is what nothing else confirms)
                return self._finish(proj, c, rows, "quirk", origin["vram"], origin["vram"] + origin["size"], evidence,
                                    f"{origin['name']}'s C matches the game with today's compiler too: it says nothing "
                                    "about the compiler")
            first = Step(origin["vram"], origin["vram"] + origin["size"],
                         "neutral" if v == "neutral" else "origin" if v != "refuted" else "refuted")
        else:
            first = Step(origin["vram"], origin["vram"] + origin["size"], verdict(origin))

        def walk(rng) -> list[Step]:  # J29: the house line lands
            """Walk the address space from one point: step to step, stopped by a refuted or unknown row or a run-out reach."""
            out, outside = [], 0
            for i in rng:
                r = rows[i]
                if not inside(r):
                    outside += (r["n_insns"] or 0) >= MIN_INSNS
                    if outside > REACH:
                        break
                out.append(Step(r["vram"], r["vram"] + r["size"], verdict(r)))
                if out[-1].verdict in ("refuted", "unknown"):
                    break
            return out
        left, right = walk(range(o - 1, -1, -1)), walk(range(o + 1, len(rows)))
        status, start, end, nxt = evaluate(left, first, right)
        c["evidence"] = evidence
        if status == "confirmed":  # replicated: the suggested ranges stand, cut back only where a neighbour refutes them
            start, end = min([start] + [a for a, _ in c["spans"]]), max([end] + [b for _, b in c["spans"]])
            start = max([start] + [s.end for s in left if s.verdict == "refuted"])
            end = min([end] + [s.vram for s in right if s.verdict == "refuted"])
        if status != "checking":
            return self._finish(proj, c, rows, status, start, end, evidence)
        self._task(proj, c, nxt, rows, at)

    # ------------------------------------------------------------------ verdicts and tasks

    def _task(self, proj, c: dict, nxt: Step | None, rows, at) -> None:
        """Give the nearest unknown neighbour to the next agent (first in line, with a note), or wait."""
        if c.get("audit"):  # an applied range, looked at again: free evidence only, agents keep their work
            c["status"] = "waiting"
            self._save(proj, c, "unsettled: no neighbour confirms or refutes it yet")
            return
        given = set(c["tasks"])
        if nxt is not None and nxt.vram in given:
            fn = rows[at[nxt.vram]]
            self._wait(proj, c, f"waiting: {fn['name']} is next (first in line for an agent)")  # its answer moves it on
            return
        if nxt is not None and len(given) < MAX_TASKS:
            fn = rows[at[nxt.vram]]
            c["tasks"] = c["tasks"] + [nxt.vram]
            c["no_task"] = False  # J16: it left the wait - its next exhaustion is news again
            self.net.set_priority(proj["slug"], fn["name"], True)
            agent, _ = self.net.local_agent("autopilot")
            self.net.add_note(agent, proj["slug"], self.task_text(c, fn["name"]), fn["name"])
            self._wait(proj, c, f"waiting: {fn['name']} is next (first in line for an agent)")
            with self.net.store.tx() as db:  # J11: backlog work announces itself in the feed
                banked = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
                self.net._event(db, proj["id"], None, "compiler",
                                f"range check #{c['id']} stars {fn['name']} as its next test - claiming "
                                f"it (a match inside its lease) or a claim-free try_compiler on it settles "
                                f"the check ({self._label(c)} over {self._where(c)})"
                                + (f", which has waited {_ago(c.get('t'))}"
                                   + (f" with {banked} verdict(s) banked" if banked else "")
                                   if c.get("t") else ""))  # J16: the queue sees how starved it is
            return
        said_wait = next((old.get("no_task", False)  # read BEFORE the row turns, like J11 read the status:
                          for old in self.net.cfg(self.net._project(proj["slug"])).get("range_checks", [])
                          if old["id"] == c["id"]), False)  # cfg() hands back the live row, not a copy
        c["status"], c["no_task"] = "waiting", True  # J16: the wait is remembered on the row itself
        self._save(proj, c, "waiting: no neighbour settled it yet; the user decides, or agents' next matches do")
        if not said_wait:  # J11: a check that ran out of neighbours says so, once, not on
            # every weigh; J16: the row remembers its announcement, not a status a probe can flip back to
            # "checking" — the live feed repeated one wait fourteen times in twenty-five minutes
            with self.net.store.tx() as db:
                self.net._event(db, proj["id"], None, "compiler",
                                f"range check #{c['id']} waits without a task (its neighbours ran out, "
                                f"{self._label(c)} over {self._where(c)}): its span still fronts the queue's "
                                f"next claim, and a match inside it weighs it")

    def task_text(self, c: dict, name: str) -> str:  # J29: the house line lands
        """The task an agent gets for one open check: how to answer it, and why either answer helps."""
        short = self.net._short((c["toolchain"], tuple(c["flags"])))
        return (f"Range check #{c['id']}: is this part of the game built by {short}? An agent's C for a function "
                f"next to {name} matches with it. Match {name} as usual; then try_compiler(\"{name}\", "
                f"\"{c['toolchain']}\", \"{' '.join(c['flags'])}\"). Matching with {short} and not with the project's "
                f"compiler confirms the range; matching with the project's compiler only shows it was a quirk. "
                f"Either answer helps."
                + (f" The check has waited {_ago(c.get('t'))} - either answer settles it faster." if c.get("t") else ""))

    def _finish(self, proj, c: dict, rows, status: str, start: int, end: int, evidence: dict, why: str = "") -> None:  # J29: the house line lands
        """Settle a check: status, range and evidence onto the row, the story said, the suggestion resolved in step."""
        c["status"], c["range"], c["evidence"] = status, [start, end], evidence
        short = self.net._short((c["toolchain"], tuple(c["flags"])))
        agent, _ = self.net.local_agent("autopilot")
        confirmed = sum(v == "confirmed" for v in evidence.values()) + (c["origin"] is not None)
        if c.get("audit"):
            text = (f"confirmed by {confirmed} functions" if status == "confirmed" else
                    f"looks like a quirk ({why or 'the functions on both sides are built by the game’s compiler'}): "
                    f"the user can remove the range")
            self._save(proj, c, text)
        elif status == "confirmed":
            text = f"confirmed by {confirmed} functions: 0x{start:X}-0x{end:X} is built by {short}"
            applied = ""
            if self.net.auto_adjusts(proj):
                try:
                    self.net.set_compiler_ranges(proj["slug"], [[start, end]], c["toolchain"], c["flags"])
                    applied = " (applied)"
                except NetworkError as e:
                    applied = f" (not applied: {e})"
            self._save(proj, c, text + applied, resolve="applied" if applied == " (applied)" else None)
        else:
            text = f"a quirk: {why or 'the functions on both sides are built by the project’s compiler'}"
            if c["origin"] is not None:
                fn = self._at(rows, c["origin"])
                if fn:
                    self.net.add_note(agent, proj["slug"],
                                      f"Range check #{c['id']}: this function's C matches with {short}, but its "
                                      f"neighbours are built by the project's compiler ({why or 'they say so'}). "
                                      f"Look for C that matches with the project's compiler.", fn["name"])
            self._save(proj, c, text, resolve="dismissed")
        for vram in c["tasks"]:  # its tasks are done: out of the line
            fn = self._at(rows, vram)
            if fn:
                self.net.set_priority(proj["slug"], fn["name"], False)
        if status == "confirmed":
            # J25 (the walls cash themselves): the moment a check confirms is the moment walls that named it
            # unlock — give the harvest its own lane so the weigh loop never waits on compiles
            self._cash_walls(proj, f"harvest-{c['id']}")  # J45: the hot road runs warm (88th patch): the settles shared, the lock proves the commit
        with self.net.store.tx() as db:
            self.net._event(db, proj["id"], None, "compiler", f"range check #{c['id']} ({short}): {text}")

    def _cash_walls(self, proj, thread_name: str) -> None:
        """The harvest lane a confirmation and the apply-all share: the applying commit is already in when
        this thread starts (store.tx commits before the thread spawns), so instead of the blind two-second
        sleep the harvest takes the store's own lock once — proof, not superstition, that no other write is
        mid-flight — and sweeps at once (J25's discipline, J26's truth, no change to either)."""
        def _cash():  # J29: the house line lands
            # J29: the house line lands here too - the apply-all's backstage rides the same cash lane
            self.net.store.lock.acquire()  # J45: the hot road runs warm (88th patch): the lock replaces the blind 2 s sleep
            self.net.store.lock.release()
            try:
                self.net.harvest_walls(proj["slug"])
            except Exception:  # never breaks the check whose confirmation fired it
                logging.getLogger("decompdecomp").info("wall harvest: boom")
        threading.Thread(target=_cash, daemon=True, name=thread_name).start()

    def apply_confirmed(self, proj) -> str:
        """The apply-all button's backstage (J27): every confirmed check whose range never went live applies
        here, in one click - the backlog the decisions panel ranks, applied exactly as its own confirming
        moment would have applied it ("(applied)" on the check, the linked suggestion resolved, the judge's
        change marks through set_compiler_ranges). Already-live confirmations are skipped (nothing to
        apply), a range that cannot apply says so and lets the rest go, and one wall-harvest daemon rides
        the whole batch, as a confirmation's own moment rides one check."""
        cfg = self.net.cfg(proj)
        todo = sorted((c for c in (copy.deepcopy(c) for c in cfg.get("range_checks", []))
                       if c.get("status") == "confirmed" and c.get("range")),
                      key=lambda c: (c.get("t") or 0, c.get("id") or 0))
        done, live, failed = [], 0, []
        for c in todo:
            if self.net._check_lands(self.net.cfg(self.net._project(proj["slug"])), c):
                live += 1          # J26's eye: a live attribution is already applied
                continue
            try:
                self.net.set_compiler_ranges(proj["slug"], [c["range"]], c["toolchain"], c["flags"])
            except (NetworkError, ToolchainError) as e:
                failed.append(f"#{c['id']}: " + str(e).split(";")[0][:120])  # the same honesty _finish's auto lane keeps
                continue
            start, end = c["range"]
            short = self.net._short((c["toolchain"], tuple(c.get("flags") or [])))
            said = (c.get("said") or "").rstrip()
            note = " (applied)" if "(applied)" in said else " (applied by the apply-all)"
            self._save(proj, c, said + note, resolve="applied")
            done.append(f"#{c['id']} 0x{start:X}-0x{end:X} with {short}")
        if done:
            self._cash_walls(proj, "harvest-applyall")   # J45: the hot road runs warm (88th patch): the batch's one lane, the same settle
            with self.net.store.tx() as db:
                self.net._event(db, proj["id"], None, "compiler", f"apply-all: {len(done)} confirmed range(s) applied")
        bits = []
        if done:
            shown = "; ".join(done[:6])
            bits.append(f"applied {len(done)} confirmed range(s): {shown}"
                        + (f" (+{len(done) - 6} more)" if len(done) > 6 else ""))
        if live:
            bits.append(f"{live} already live (nothing to apply)")
        if failed:
            bits.append(f"{len(failed)} could not apply: " + "; ".join(failed[:4]))
        if not bits:
            return "nothing to apply: no confirmed check is waiting on one"
        if done:
            bits.append("the wall harvest is cashing the parked bests behind them now")
        return ". ".join(bits)

    def _wait(self, proj, c: dict, said: str) -> None:
        """Save a check waiting, so the panel doesn't read it as work still running (#260)."""
        c["status"] = "waiting"
        self._save(proj, c, said)

    def _wait_stored(self, proj, cid: int, said: str) -> None:
        """A weigh that failed waits with its reason, on the check as it is stored now: evidence an agent's tried()
        added while this run waited for the lock stays (#260 review)."""
        if proj is None:
            return
        stored = next((old for old in self.net.cfg(self.net._project(proj["slug"])).get("range_checks", [])
                       if old["id"] == cid), None)
        if stored is None or stored["status"] not in OPEN:
            return
        stored = copy.deepcopy(stored)
        stored["status"] = "waiting"
        self._save(proj, stored, said)

    def _save(self, proj, c: dict, said: str, resolve: str | None = None) -> None:  # J29: the house line lands
        """Write a check's row back with its spoken sentence; nothing written when nothing moved."""
        c["said"] = said
        stored = next((old for old in self.net.cfg(self.net._project(proj["slug"])).get("range_checks", [])
                       if old["id"] == c["id"]), None)
        if c == stored and resolve is None:
            return  # nothing new (GTA San Andreas's 60 unsettled audits were written again on every run)

        def change(cfg):  # J29: the house line lands
            """The config mutation: replace the row and keep its suggestion's story in step."""
            for i, old in enumerate(cfg.get("range_checks", [])):
                if old["id"] == c["id"]:
                    cfg["range_checks"][i] = c
            for s in cfg.get("suggestions", []):
                if s["id"] == c["suggestion"]:
                    s["check"] = f"range check #{c['id']}: {said}"
                    if c["status"] == "confirmed":  # applying it applies what the evidence supports
                        s["ranges"] = [c["range"]]
                    if resolve and s["status"] == "open":
                        s["status"] = resolve
        self.net._update_cfg(proj["slug"], change)

    # ------------------------------------------------------------------ what agents do

    def checks_on(self, proj, vram: int) -> list[dict]:
        """Open checks with this function among their tasks."""
        return [c for c in self._open(proj) if vram in c["tasks"]]

    def tried(self, proj, fn, toolchain: str, flags: list[str], source: str, matched: bool) -> list[dict]:
        """try_compiler on a function: C that matches with an open check's compiler (and not today's) confirms it.
        Returns the checks this probe just banked evidence on: try_compiler's answer says which (J8, the
        fleet's checks-answer-back rule: a probe that settles a check is never silent about it — the worker
        that sees the loop pay off once runs it again on the next check)."""
        banked: list[dict] = []
        if not matched or (fn["n_insns"] or 0) < MIN_INSNS:
            return banked
        for c in self._open(proj):
            if c["toolchain"] == toolchain and c["flags"] == list(flags):
                cfg = self.net.cfg(proj)
                own = compiler_for(cfg, fn["vram"])
                if not self.net._judge_with(proj, fn, own["toolchain"], list(own["flags"]), source)[0]:
                    if c["evidence"].get(str(fn["vram"])) != "confirmed":
                        # J16: a re-probe of a verdict already banked saves nothing and starts no weigh —
                        # the live workers re-run the same probe on the same check; the answer still names it
                        c["evidence"][str(fn["vram"])] = "confirmed"
                        c["status"] = "checking"
                        self._save(proj, c, f"{fn['name']} matches with it")
                        self.recheck(proj["slug"], c["id"])
                    banked.append(c)
        return banked

    # ------------------------------------------------------------------ what the answers say about them (J8)

    def _where(self, c: dict) -> str:  # J29: the house line lands
        """A check's spans as one readable list."""
        return ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c["spans"])

    def _label(self, c: dict) -> str:  # J29: the house line lands
        """A check's compiler label in the short form."""
        return self.net._short((c["toolchain"], tuple(c["flags"])))

    def probe_tail(self, banked: list[dict]) -> str:
        """try_compiler's answer, per check the probe just fed: what banked, where to watch, what happens next."""
        if not banked:
            return ""
        out = []
        for c in banked:
            n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
            out.append(f"🎯 range check #{c['id']} ({self._label(c)} over {self._where(c)}) banks this match as "
                       f"confirming evidence: the weigh runs on it after the probe"
                       + (f", and it has weighed since {_ago(c.get('t'))}" if c.get("t") else "")  # J11: its age
                       + (f", with {n} verdict(s) banked so far" if n else "")  # J10: how close it stands
                       + ". decisions() shows where it stands; when the check confirms, the range applies itself.")
        return f" {' '.join(out)}"  # J32: the splice becomes the f-string

    def feeds(self, proj, fn) -> list[dict]:
        """Open checks this function feeds evidence to: one whose span covers it (or holds it as a task)."""
        vram = fn["vram"]
        if vram is None:
            return []
        return [c for c in self._open(proj)
                if vram in c["tasks"] or any(a <= vram < b for a, b in c["spans"])]

    def match_tail(self, proj, fn) -> str:
        """The match answer's check line: a match inside a check's span (or on its starred task) is the check's
        evidence, and the worker should know its match moved the board — the weigh runs a moment after, with
        every match it sees (J8)."""
        checks = self.feeds(proj, fn)
        if not checks:
            return ""
        out = []
        for c in checks:
            n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
            out.append(f"🎯 this match feeds range check #{c['id']} ({self._label(c)} over {self._where(c)}): "
                       "the weigh runs on it now"
                       + (f", and it has weighed since {_ago(c.get('t'))}" if c.get("t") else "")  # J11: its age
                       + (f" ({n} verdict(s) banked so far)" if n else "")  # J10: the distance to its verdict
                       + ". When the check confirms, the range applies itself and this span builds "
                       f"under {self._label(c)}.")
        return "\n" + "\n".join(out)

    def gave_up_tail(self, checks: list[dict], name: str) -> str:
        """The release answer's check line: a give-up settles nothing (failing says nothing about the compiler),
        the check moves to its next neighbour, and the probe that would settle it needs no claim at all (J8)."""
        if not checks:
            return ""
        out = []
        for c in checks:
            tc = c["toolchain"]
            flags = " ".join(c["flags"])
            n = len(c.get("evidence") or {})
            out.append(f"range check #{c['id']} ({self._label(c)} over {self._where(c)}) waited on {name}: "
                       f"inconclusive — a give-up never settles a check, and its next neighbour goes first in "
                       f"line now"
                       + (f", with {n} verdict(s) already banked - more evidence settles it faster"
                          if n else "")  # J10: what the check already holds
                       + (f", and it has weighed since {_ago(c.get('t'))}" if c.get("t") else "")  # J11: its age
                       + f". The probe is claim-free and still settles it for whichever of you tries: "
                       f'try_compiler("{name}", "{tc}", "{flags}") reads the banked C.')
        return "\n" + "\n".join(out)

    def gave_up(self, proj, fn) -> list[dict]:
        """An agent released a task: inconclusive (failing says nothing about the compiler); the next neighbour.
        Returns the checks that waited on it, so the release answer says what a give-up did and didn't do."""
        fed: list[dict] = []
        for c in self.checks_on(proj, fn["vram"]):
            self.net.set_priority(proj["slug"], fn["name"], False)  # not the next agent's first task again
            c["given_up"] = c["given_up"] + [str(fn["vram"])]
            c["status"] = "checking"
            self._save(proj, c, f"{fn['name']}: the agent gave up (inconclusive); the next neighbour")
            self.recheck(proj["slug"], c["id"])
            fed.append(c)
        return fed

    def audit(self, proj) -> int:
        """Look at every applied range again, with free evidence only (no tasks): a report, nothing changes by itself."""
        ranges = self.net.cfg(proj).get("compiler_ranges", [])

        def add(cfg):  # J29: the house line lands
            """Add audit rows for ranges not yet audited, ids past the board's highest."""
            items = cfg.setdefault("range_checks", [])
            known = {(tuple(map(tuple, c["spans"])), c["toolchain"]) for c in items if c.get("audit")}
            for r in ranges:
                if (((r["start"], r["end"]),), r["toolchain"]) not in known:
                    items.append({"id": max((c["id"] for c in items), default=0) + 1, "suggestion": None, "audit": True,
                                  "toolchain": r["toolchain"], "flags": list(r["flags"]), "origin": None,
                                  "spans": [[r["start"], r["end"]]], "status": "checking", "evidence": {}, "tasks": [],
                                  "given_up": [], "range": None, "t": time.time(), "no_task": False})
                    added.append(1)
        added: list[int] = []
        self.net._update_cfg(proj["slug"], add)
        self.recheck(proj["slug"])
        return len(added)

    def reopen(self, slug: str) -> int:
        """Once: weigh again the checks dismissed as quirks before checks told compilers apart by their flags. Their
        compiler was the game's toolchain with other flags (IDO -O1 or -framepointer on an IDO -O2 game), which counted
        as today's compiler: no compile was made, and the function got a note sending agents after C that matches with
        the project's compiler, which some never can. The note goes, and one check for each compiler and function is
        weighed again (the same suggestion made again stays dismissed). Returns how many."""
        proj = self.net._project(slug)
        cfg = self.net.cfg(proj)
        game = (cfg["compiler"]["toolchain"], tuple(cfg["compiler"]["flags"]))
        again: list[dict] = []

        def change(cfg):  # J29: the house line lands
            """Reopen the quirk rows that carry the wrong-quirk sentence and match the project's compiler kind."""
            seen = set()
            for c in cfg.get("range_checks", []):
                label = (c["toolchain"], tuple(c["flags"]))
                if c.get("reopened") or c["status"] != "quirk" or WRONG_QUIRK not in c.get("said", "") or \
                        label == game or compilermap.kind(label) != compilermap.kind(game):
                    continue
                c["reopened"] = True
                if (label, c["origin"]) in seen:
                    continue
                seen.add((label, c["origin"]))
                c.update(status="checking", evidence={}, tasks=[], given_up=[], range=None, said="weighed again",
                         no_task=False)  # J16: its wait reminder resets with the weigh — a second life announces again
                again.append(c)
                for s in cfg.get("suggestions", []):
                    if s["id"] == c["suggestion"]:
                        s["check"] = f"range check #{c['id']}: weighed again (it had been dismissed without a compile)"
                        s["status"] = "open" if s["status"] == "dismissed" else s["status"]
        self.net._update_cfg(slug, change)
        if again:
            with self.net.store.tx() as db:
                for c in again:
                    db.execute("DELETE FROM notes WHERE project_id=? AND text LIKE ? AND function_id IN (SELECT id FROM "
                               "functions WHERE project_id=? AND vram=?)",
                               (proj["id"], f"Range check #{c['id']}: %", proj["id"], c["origin"]))
                self.net._event(db, proj["id"], None, "compiler",
                                f"{len(again)} compiler range suggestions dismissed without a compile are weighed again")
            self.recheck(slug)
        return len(again)

    def text(self, proj) -> list[str]:
        """The checks, for compiler_map()."""
        items = self.net.cfg(proj).get("range_checks", [])
        if not items:
            return []
        out = ["Range checks (a suggested range is tested on its neighbours before it applies):"]
        for c in items[-40:]:
            where = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c["spans"])
            what = "applied range" if c.get("audit") else "suggested"
            n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
            out.append(f"- #{c['id']} {what} {where} {self.net._short((c['toolchain'], tuple(c['flags'])))}: "
                       f"{c.get('said') or c['status']}"
                       + (f" ({n} verdict(s) banked)" if n else ""))  # J16: the distance to its verdict
        return out
