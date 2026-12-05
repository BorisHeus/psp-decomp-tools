"""The coordination core under the app's engine (app/engine): who works on what, what counts as a match, and what
everyone has learned.

Every public method here is one agent-facing action. They return plain text because the consumer is an LLM reading
a tool result.
"""

from __future__ import annotations

import collections
import copy
import functools
import hashlib
import json
import logging
import math
import os
import re
import secrets
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import agents, scoring
from .app import workers  # the machine's width (imports nothing of decompnet: no cycle)
from .compiler import compile_source
from .elfobj import FunctionObj, Reloc, extract_function
from .project import compiler_config, compiler_for
from .store import Store

# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_MATCH_1 = re.compile('^[A-Za-z_][\\w \\t\\*]*?\\b([A-Za-z_]\\w*)\\s*\\(')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_MATCH_2 = re.compile('^(?:0x|BOOT_[fbe]_)?([0-9a-fA-F]{4,8})$')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_MATCH_3 = re.compile('^[A-Za-z_][\\w \\t\\*]*?\\b([A-Za-z_]\\w*)\\s*\\(')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_FINDALL_4 = re.compile('#(\\d+)')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_FINDALL_5 = re.compile('#(\\d+)')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE26_MERGED = re.compile(r'merged into range check #(\d+)')  # J26: a merged twin names its keeper in its said
_RE19_FINDALL_6 = re.compile('[A-Za-z_][A-Za-z0-9_]{2,}')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_SUB_7 = re.compile('\\d+$')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_MATCH_8 = re.compile('[a-z]+\\d*')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_SUB_9 = re.compile('-+\\d+$')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_SEARCH_10 = re.compile(', which has waited ([^)]+?)(?: with (\\d+) verdict\\(s\\) banked)?$')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_SEARCH_11 = re.compile(', which has waited ([^)]+?)(?: with (\\d+) verdict\\(s\\) banked)?$')  # J19: compiled at import (one shot), not once per row in the parse loops below

log = logging.getLogger("decompdecomp")  # J19: the module's quiet paths speak at last (a swallowed failure nobody
# names is a trap; the logger rides the same name as the rest of the app)

CLAIM_TTL = 30 * 60
TIMINGS_KEPT = 512  # tool-call wall times kept per project, in memory only (H2's ring): an honest p95 without a store write
# A function an agent just released goes to the back of the queue for this long, for every agent: the next one
# starts on something fresh instead of passing the same function back and forth. Asked for by name, it comes at once.
# For agents of the released one's model family it stays at the back until the shared header or the compiler changes
# (see model_family): only 5.5% of released functions ever matched later, and another try by the same model mostly
# fails the same way.
RELEASE_COOLDOWN = 15 * 60
# The family of a helper's model, from its name (app/agents.py helper_name: kind-model-n): its agent's, when the
# agent runs one maker's models (agents.FAMILIES: Claude Code Anthropic's, Codex OpenAI's, Antigravity Google's),
# else the model the name says (opencode and API helpers).
MODEL_FAMILIES = {"opus": "claude", "sonnet": "claude", "haiku": "claude", "fable": "claude", "o3": "gpt", "o4": "gpt"}
# When compile_and_diff tells an agent to move on: after this many compiles in a row that didn't beat its best score,
# by the function's size (the first number of instructions it's under). Functions that match mostly do in the first
# few compiles (up to 20 instructions: 43%, 29%, 17%, 11% of the first four compiles matched, October 2026), so small
# ones get few; big ones get more, as long as the score keeps falling.
STALL_BUDGET = ((32, 3), (64, 4), (128, 6), (256, 8))
STALL_BUDGET_BIGGEST = 10
STALL_LOOKBACK = 16  # compiles stall_note reads back: more than the biggest budget
# The most compiles without a better score one claim gets on a function, as a multiple of its move-on number
# (compile_limit). The move-on number counts them in a row, so one better score now and then started it again, and
# an agent whose own instructions said to keep trying went past it: one spent a 5-hour plan limit on one function
# (#286). This one counts them over the whole claim (_no_gain); a compile that beats the claim's best doesn't count,
# so a big function that keeps getting better is never cut off (STALL_BUDGET stops growing at 256 instructions, and
# a flat count gave a 2000-instruction function as few compiles as a 300-instruction one). Past it, compile_and_diff
# refuses and release_function goes through. Who it doesn't hold: LIMIT_EXEMPT (decompdecomp's own workers, "you").
COMPILE_LIMIT = 2
FAST_ASM = 40  # J13: instruction lines a claim brief's assembly dump carries under the fast preset
# (get_function keeps the whole body; the fleet's live functions are 19-64 insns, so the
# slice only bites the monsters a worker skims first anyway)
FAST_IDLE = 3600.0  # J13: seconds since a worker's last row before the fast meter folds it out
FAST_MARKER_TAILS = (  # J14: rangecheck.py's two marker forms hinge on these constant teaching
    " - claiming it (a match inside its lease) or a claim-free try_compiler on it settles the check (",  # tails;
    ": its span still fronts the queue's next claim, and a match inside it weighs it",  # under the fast
)  # preset the facts stay (which check, what compiler, what span) and the tail folds away


def _fast_marker(detail: str) -> str:
    """J14: a stored judge marker carries its law on every read (the feed's own evidence: the same
    sentence twice a minute around a busy queue); under the fast preset the marker reads as the
    facts, and the lesson stays where the legend teaches it once — a feed's first read."""
    detail = detail or "(no detail: an old build filed this row)"  # J17: a bare row never crashes the fold
    if detail.endswith(FAST_MARKER_TAILS[1]):  # the wait form: nothing follows the span, it drops
        return detail[: -len(FAST_MARKER_TAILS[1])]
    if FAST_MARKER_TAILS[0] in detail:  # the backlog form: the parenthetical keeps label and span
        detail = detail.replace(FAST_MARKER_TAILS[0], " (", 1)  # (the star event carries the teaching
        if m := _RE19_SEARCH_11.search(detail):
            folded = detail[: m.start()] + f" (waited {m.group(1)}"  # J17: and its starvation clause
            return folded + (f", {m.group(2)} verdict(s) banked)" if m.group(2) else ")")  # reads as facts
        return detail
    # J17: the star event's starvation clause is a fact, not a law — the fast feed keeps its age
    # and count and drops the sentence around them
    m = _RE19_SEARCH_10.search(detail)
    if m:
        return detail[: m.start()] + f" (waited {m.group(1)}" + \
            (f", {m.group(2)} verdict(s) banked)" if m.group(2) else ")")
    return detail


def _clip(text, n: int) -> str:
    """J17: a board row clips at a word boundary, never mid-word. The live digest cut «(settings)»
    rows to «…psp-» and «…d — 1 agent(s) agree»: a clipped word reads like a finding it isn't.
    An ellipsis says exactly what it hides: there was more, it was words, not letters."""
    t = str(text or "")
    if len(t) <= n:
        return t
    cut = t[:n + 1]
    for sep in (" ", "-", "(", ":", ",", ";"):
        at = cut.rfind(sep)
        # keep at least half; a hard cut at half is still more honest than a split word
        if at >= n // 2:
            return f'{cut[:at].rstrip(",:; ")}…'  # J33: the f-string gathers the pieces
    return f'{cut[:n].rstrip()}…'  # J33: the f-string gathers the pieces


# The game's own code (an SQL condition on `functions`): not what the project sets aside as library code, middleware
# or the C runtime (config/<version>/set_aside.json, objdiff.game_measures; while its scope is the game's own code).
# (meta's set_aside, as store.py's triggers copy it: the counts' index holds it)
GAME_CODE = "aside_mark IS NULL"
# Set aside, for either reason (an SQL condition on `functions`): no C makes it (status asm: hand-written assembly, a
# piece of a function, agents' verdict) or it isn't the game's own (GAME_CODE). Every count takes it off the total
# and off what matched, so a matched library function doesn't count either.
SET_ASIDE = f"(status = 'asm' OR NOT ({GAME_CODE}))"
# The counts a project's page and the project list show (functions, matched, bytes, set aside), as SQL columns
PROGRESS_COLUMNS = (
    f"COUNT(*) AS total, SUM(status='matched' AND NOT {SET_ASIDE}) AS matched, SUM(size) AS bytes, "
    f"SUM(CASE WHEN status='matched' AND NOT {SET_ASIDE} THEN size ELSE 0 END) AS matched_bytes, SUM({SET_ASIDE}) AS set_aside, "
    f"SUM(CASE WHEN {SET_ASIDE} THEN size ELSE 0 END) AS set_aside_bytes")  # J32: the splice becomes the f-string
# The functions still in the game's build: not one a measure found gone (a piece joined to its function, kept for its
# attempts and notes; ForkEngine.sync marks it), which the map and every count leave out (meta's gone, copied too)
IN_BUILD = "gone_mark IS NULL"
BRIEF_NOTES = 8  # the newest notes on a function its brief shows
REPEATS_KEPT = 4096  # compile results kept in memory for repeat_of
# events after which earlier compile results don't stand for a repeat (bump_generation): a header, a source file, a
# name, the compiler, the project's files changed
GENERATION_EVENTS = frozenset({"context", "source", "rename", "compiler", "split", "files", "sync", "link", "import",
                               "fork", "collab"})
NOTE_CHARS = 4000  # a note longer than this is cut: notes are for findings, not code dumps
NOTES_FOUND = 20  # search_notes' answer at most
FACTS_FOUND = 50  # facts' whole-project answer at most, of function facts and of lessons separately
TWIN_MAP_MAX = 100  # lookup_twin's whole-map answer at most, address order; a function's own twins ride its brief
FUNNEL_FREE = 12  # near_misses' free queue per read: closest first, the tail counts the rest exactly
# The agent that released a function doesn't get it back automatically for this long, or until its run ends (the
# app writes a 'freed' event when one of its helpers stops). It used to be kept off every function it ever
# released: helper identities are reused by name across runs (claude-haiku-1..8), so on a demo fork four Haiku helpers
# found "nothing left to claim" among exactly the ten functions their names gave up on in earlier runs, while a new
# Opus helper claimed at once. After that the function still comes to it last.
SELF_RELEASE_WINDOW = RELEASE_COOLDOWN
MACHINE_AGENTS = ("autopilot", "permuter", "deep-permuter")  # decompdecomp's own workers: their claims never mean "given up on"
# (the deep permuter, the user's long search of one function, is a worker of its own, not "permuter": sharing that
# identity let it renew or let go of the automatic permuter's claim on the same function, and a claim by one looked
# like its own to the other, #244)
# Who the claim's compile limit (COMPILE_LIMIT) doesn't hold: decompdecomp's own workers, and "you", the person trying
# a function by hand in the GUI (its Try button claims the function too). The limit stops an agent spending a plan's
# tokens (#286); a person isn't, and the GUI showed its refusal as a bare "It didn't compile:" telling them to call a
# tool they don't have.
LIMIT_EXEMPT = ("you", *MACHINE_AGENTS)
MACHINE_AGENT_IDS = f"SELECT id FROM agents WHERE name IN ({', '.join('?' * len(MACHINE_AGENTS))})"
# "No C makes this" (release_function's not_c): on a DS game five to seven agents in turn took each piece of another
# function, found it couldn't be C and gave it back, saying so in a note that changed nothing. Once this many agents,
# of this many models (one model's blind spot isn't proof), say so, it's set aside: no one is handed it again, and
# the user can give it back (reopen).
NOT_C_AGENTS, NOT_C_MODELS = 3, 2
HEAVY_ATTEMPTS = 30  # W7: enough stored attempts that a function with no wall fact is a self-park candidate
TOKEN_RE = r"[A-Za-z_][A-Za-z0-9_]{2,}"  # J10: the function-name tokens a suggestion's text can front (J7's)
# The same verdict in agents' notes, from before release_function took one (Network.not_c_from_notes): words that say
# no C at all makes the code. Not a note about compiler flags: "flag-blocked" code may match with other flags.
# On every project of a user (October 2026) no function later matched had three agents' notes saying so.
NOT_C_NOTE = re.compile(
    r"\bany\s+(standalone\s+|plain\s+|valid\s+)?C\b[^.;:]{0,40}?\b(can|could|will|would)\s*(not|n't)\s*"
    r"(produce|emit|express|generate|make|reproduce|compile to|match)"
    r"|\bno\s+(standalone\s+|plain\s+|valid\s+)?C\b[^.;:]{0,40}?\b((can|could|will|would)\s+)?"
    r"(produces?|emits?|express(es)?|generates?|makes?|reproduces?|compiles? to|match(es)?)\b"
    r"|not\s+(expressible|producible|writable|writeable|reproducible|representable|reachable)\s+(in|as|from|with)\s+"
    r"(plain\s+|standalone\s+)?C\b|not\s+C-(expressible|producible|writable|reproducible)"
    r"|cannot\s+be\s+(written|expressed|produced|reproduced|represented)\s+(in|as|from)\s+(plain\s+|standalone\s+)?C\b"
    r"|hand-?written\s+(\w+\s+){0,2}(asm|assembly)|(not|isn't)\s+a\s+(real|standalone|callable)\s+function"
    r"|unmatchable\s+(standalone|in\s+C|from\s+C|as\s+C)", re.I)
# (a CPU's condition flags are no compiler's: "reuses the flags of the cmp" is why some code is hand-written)
FLAG_NOTE = re.compile(r"flag-blocked|\b(compiler|compiler's|project|project's|build|game's|its own|other|different|"
                       r"right|wrong|these|those|default)\s+flags\b|flags?\s+(search|blocked)|-O[0-3s]\b|-framepointer|"
                       r"-mips\d|try_compiler|search_flags|compiler range", re.I)
# Routing between models (claim_row): on an N64 game free models matched 14-25% of the functions they claimed and
# spent 17-31 compiles a match, stronger ones 42-77% and 3-6, and every model was handed the functions the others
# gave up on. A model well behind the strongest one at work leaves functions given up on ESCALATE_AFTER times to it;
# the strongest takes those first. A model's share: its matches over its claims in the project, pulled towards the
# game's overall share while it has made few.
ESCALATE_AFTER = 3
WEAK_SHARE = 0.6  # of the strongest model's share: below it, a model is the weaker one
ROUTE_PRIOR = 10  # claims' worth of the overall share
ROUTE_ACTIVE_SECONDS = 3600  # the models at work: claimed something this recently
ROUTE_MIN_CLAIMS = 20  # claims a model has made in the project before it's judged
# Twins first (see app/twins.py): a function whose code the game has more than once (boost: how many more times)
# and isn't too big or given up on, best value per instruction first; its twins (boost -1) last, as they match for
# free once it does.
TWIN_MAX_INSNS = 400  # a bigger function waits its turn by size, twins or not: one match of it takes long
TWIN_MAX_ABANDONS = 2  # agents gave it back this often: it's hard, twins or not
# value per instruction: the copies a match brings, over the size; SQL divides integers, so it's scaled up, and a few
# instructions are added so a two-instruction twin doesn't beat a real function with many copies
TWIN_VALUE_SCALE, TWIN_SIZE_FLOOR = 64, 16
# The value orders only the twins that come first: one given up on waits by size like any other function. Counted for
# every twin, it put twins given up on ahead of every untried function: overnight on a game, eight agents passed 41
# two-instruction twins no C compiles to around, each one back after every RELEASE_COOLDOWN (1,025 turns, no match).
_TWIN_FIRST = f"(f.boost > 0 AND f.n_insns <= {TWIN_MAX_INSNS} AND f.abandons < {TWIN_MAX_ABANDONS})"
_TWINS = (f"{_TWIN_FIRST} DESC, "
          f"CASE WHEN {_TWIN_FIRST} THEN (f.boost + 1) * {TWIN_VALUE_SCALE} / (f.n_insns + {TWIN_SIZE_FLOOR}) ELSE 0 "
          f"END DESC, f.boost < 0, ")
# Where in the game a function is says much about its chances: on GTA San Andreas small functions matched 19-28% of
# the time in most of the game and 87% in one part of it; on Mario Kart 64 one part 19%, the rest 71-85% (October
# 2026). Mostly another compiler or flags built the bad parts. So among functions of about the same size, the one
# from the part where matches happen comes first (its share of tried functions matched, pulled towards the game's
# overall share while little there is tried), and a part that keeps failing comes after everything else: more
# agents won't fix a wrong compiler, the compiler map and range checks will.
REGION_BYTES = 0x40000  # one part of the game: 256 KB of code
REGION_PRIOR = 8  # tries' worth of the game's overall share, so a part judged on two functions isn't judged yet
FAILING_SHARE, FAILING_TRIED = 0.15, 20
SIZE_STEP = 64  # instructions: functions within one step are "about the same size"
FINISH_SIZE_STEP = 32  # the same for "finish", in finer steps: there the file closest to done decides within one
_REGION = (f"(SELECT vram / {REGION_BYTES} AS region, SUM(status = 'matched') AS won, "
           f"SUM(status = 'matched' OR attempts > 0) AS tried FROM functions WHERE project_id = :pid "
           f"AND status != 'asm' AND vram IS NOT NULL GROUP BY region)")
_SHARE = f"((COALESCE(r.won, 0) + {REGION_PRIOR} * :overall) / (COALESCE(r.tried, 0) + {REGION_PRIOR}))"
_FAILING = f"(COALESCE(r.tried, 0) >= {FAILING_TRIED} AND {_SHARE} < {FAILING_SHARE})"
# Prerequisites (release_function's `needs`, the waits table): a function an agent found needs another one first
# (a callee whose convention or body it depends on, a helper the original inlines) waits, claimed after everything
# else, until that one matches; the one it waits for is claimed first meanwhile; once it matches, the waiting one
# comes first, once (its row goes when it's claimed).
# (two functions waiting for each other don't wait: each one's convention came from the other, a caller and its
# callee in one file, and they match together in one batch compile, so the queue mustn't hold both back for good)
WAITING = ("SELECT w.function_id FROM waits w JOIN functions n ON n.id=w.needs_id WHERE n.status != 'matched' "
           "AND NOT EXISTS (SELECT 1 FROM waits w2 WHERE w2.function_id=w.needs_id AND w2.needs_id=w.function_id)")
READY = "SELECT w.function_id FROM waits w JOIN functions n ON n.id=w.needs_id WHERE n.status = 'matched'"
WANTED = "SELECT w.needs_id FROM waits w JOIN functions b ON b.id=w.function_id WHERE b.status = 'open'"
# (a failing part waits even for its twins: they'd fail the same way)
_EASIEST = (f"{_FAILING}, " + _TWINS + f"f.abandons > 0, (f.n_insns + {SIZE_STEP - 1}) / {SIZE_STEP} ASC, "
            f"{_SHARE} DESC, f.n_insns ASC")
STRATEGIES = {
    "easiest": _EASIEST,
    # what nobody gave up on, small first; among functions of about the same size, the files closest to done (a
    # file is linked into the game once all of it matches). Leftovers agents released again and again come last,
    # or a crowd of agents spends its time passing the hardest functions around.
    "finish": f"{_FAILING}, " + _TWINS + f"f.abandons ASC, (f.n_insns + {FINISH_SIZE_STEP - 1}) / {FINISH_SIZE_STEP} ASC, "
                       "(SELECT COUNT(*) FROM functions g WHERE "
                       "g.project_id=f.project_id AND g.unit=f.unit AND g.status='open') ASC, f.n_insns ASC",
    # near-misses, the ones given up on least first (else every agent resumes the same stuck one)
    "closest": "f.best_score IS NULL, f.abandons ASC, CAST(f.best_score AS REAL) / (f.n_insns * 100) ASC",
    "hardest": "f.n_insns DESC",
    # a first pass over everything before polishing near misses: what nobody compiled yet, then easiest's order
    "untried": f"f.attempts > 0, {_EASIEST}",
    "random": "RANDOM()",
}
# What a project's owner can choose for the order helpers take functions in (its config's "claim_order"): each names
# the strategy it uses and the sentence agents read. Absent (""): the agent's own strategy, as before.
CLAIM_ORDERS = {
    "easiest": "smallest functions first",
    "hardest": "largest functions first",
    "closest": "functions closest to matching first",
    "untried": "functions nobody has tried yet first, then the smallest",
}


class NetworkError(Exception):
    """An error meant to be shown to the agent as-is."""



def _no_better(scores: list[int | None]) -> int:
    """How many of the last compiles in a row (oldest first in `scores`) didn't beat the best before them."""
    best, since = None, 0
    for s in scores:
        if s is not None and (best is None or s < best):
            best, since = s, 0
        else:
            since += 1
    return since


def _no_gain(scores: list[int | None]) -> int:
    """How many compiles (oldest first in `scores`) didn't beat the best before them, in a row or not: the count
    compile_limit caps. A compile that doesn't build counts; the first one with a score doesn't."""
    best, n = None, 0
    for s in scores:
        if s is not None and (best is None or s < best):
            best = s
        else:
            n += 1
    return n


# A note that says the function matches (written while a function that later stopped matching counted as matched,
# its best score 0): agents read it over the brief's real score and stopped
_SAYS_MATCHED = re.compile(r"already\s+(?:at\s+)?100\s*%|already\s+match(?:es|ed)\b|\b(?:is|was|now)\s+(?:100\s*%|"
                           r"matched\b|a\s+match\b)|100(?:\.0+)?\s*%\s*(?:match|identical)|\bscore\s+0(?![\d.])|✅\s*MATCH|"
                           r"byte[- ]identical|"
                           # "Matched 100% with plain C", "Matches 100% via compile_and_diff", "Compiles to 100% every
                           # time ... don't spend compiles on it": on an Xbox game a judge that misread units' objects
                           # gave score 0, and these sent later agents away from functions at 83-98%
                           r"\b(?:match(?:es|ed)?|compiles?\s+to)\s+(?:at\s+)?100\s*%", re.I)
_NEGATED = re.compile(r"\b(?:not|n't|never|no|without)\b[^.;]{0,24}$", re.I)


def says_matched(text: str) -> bool:
    """Whether a note (or a release's reason) says the function matches already."""
    return any(not _NEGATED.search(text[max(0, m.start() - 40):m.start()]) for m in _SAYS_MATCHED.finditer(text))


# A note that says little more than "already matches": on a function that doesn't, the brief leaves it out. Agents
# released 12 big open functions of a DS game, untried, on such notes ("Already 100% match on claim, no work needed"
# from a false 100% objdiff gave before #59), each one's note the next agent's reason.
ONLY_SAYS_MATCHED = 200


def stale_note(text: str, status: str) -> str:
    """A note as a brief shows it: one saying the function matches, on a function that doesn't, is marked out of
    date (the note itself stays as it was), so the brief's score is the number agents go by."""
    if status == "matched" or not says_matched(text):
        return text
    return ("[out of date: written when the function counted as matched; it doesn't match now, so go by the brief's "
            "current state] " + text)


# Notes about the setup rather than the function: a build that broke, an agent that stopped or couldn't sign in.
# In one project they took the brief's few note slots (108 "didn't build", 211 "Released because its agent
# stopped", one brief showing the same "didn't build" note twice) while the function's own findings fell off.
_INFRA_NOTE = re.compile(
    r"Released because its agent stopped|didn't build before this change|has to build again|"
    r"FAILED: build\.ninja|rebuilding 'build\.ninja'|subcommand failed|/bin/sh: \d+: \S+: not found|"
    r"nothing can compile|OAuth|Failed to authenticate|not logged in|session limit|usage limit|hit your \w* ?limit",
    re.I)
# A note saying the function can't get closer: true when it was written, until someone beats it (31 of 296 such
# notes in one project: "plain C plateaus here" at 68.3% on a function another agent took to 95.1%)
_CEILING = re.compile(r"plateau|ceiling|not reachable|unreachable|can'?t (?:get|reach|go|be matched|match)|cannot|"
                      r"impossible|dead[- ]end|capped|stuck at|won'?t match|best possible|no way to|maxed", re.I)
_PERCENT = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d+)?)\s*%")
_SCORE = re.compile(r"\bscore\s*(?:of\s*|=\s*|:\s*)?(\d+)\b", re.I)


def _superseded(text: str, best_score: int | None, best_percent: float | None) -> bool:
    """Whether an older note describes less than the function's best now: it says it can't get closer, or every
    score or match percentage it gives is worse than the best."""
    if _CEILING.search(text):
        return True
    pcts = [float(p) for p in _PERCENT.findall(text)]
    if best_percent is not None and pcts and max(pcts) < best_percent - 0.05:
        return True
    scores = [int(s) for s in _SCORE.findall(text)]
    return best_score is not None and bool(scores) and min(scores) > best_score


def brief_notes(rows, fn, best_at: float | None = None, best_text: str = "", show: int | None = None,
                when: bool = True) -> list[str]:
    """A function's notes as its brief lists them (rows newest first: text, created_at, name). Notes about the
    setup (_INFRA_NOTE) are left out, with a line saying how many; a note given word for word more than once is
    shown once; an older note that said it can't get closer, or described less than the best now (`best_text`,
    reached at `best_at`), is marked superseded and goes after the others, and so does a longer one saying a function
    that doesn't match matches (stale_note): on an Xbox game three of a function's six note slots held such notes
    while the finding that got it to 92% came after them. At most `show` (BRIEF_NOTES)."""
    show = BRIEF_NOTES if show is None else show
    best_score = fn["best_score"] if fn["status"] != "matched" else None
    best_percent = None
    if best_score is not None and fn["n_insns"]:
        best_percent = max(0.0, 100.0 * (1 - best_score / (fn["n_insns"] * 100)))
    infra, wrong, seen, fresh, stale = 0, 0, {}, [], []
    for n in rows:
        text = (n["text"] or "").strip()
        if _INFRA_NOTE.search(text):
            infra += 1
            continue
        if fn["status"] != "matched" and len(text) < ONLY_SAYS_MATCHED and says_matched(text):
            wrong += 1
            continue
        key = " ".join(text.split())
        if key in seen:
            seen[key][1] += 1
            continue
        item = [n, 1, False]
        seen[key] = item
        if fn["status"] != "matched" and says_matched(text):
            stale.append(item)  # stale_note marks it below
        elif (best_at is not None and best_score is not None and (n["created_at"] or 0) < best_at
                and _superseded(text, best_score, best_percent)):
            item[2] = True
            stale.append(item)
        else:
            fresh.append(item)
    lines = []
    for n, count, old in (fresh + stale)[:show]:
        text = stale_note((n["text"] or "").strip(), fn["status"])
        if old:
            text = f"(superseded: best is now {best_text or fn['best_score']}) {text}"
        if count > 1:
            text += f" [noted {count} times]"
        who = f"{n['name']}, {_ago(n['created_at'])}" if when else f"{n['name']}"
        lines.append(f"- ({who}) {text}")
    if infra:
        lines.append(f"- ({infra} note{'s' * (infra != 1)} about builds that broke or agents that stopped left out: "
                     "they say nothing about this function)")
    if wrong:
        lines.append(f"- ({wrong} note{'s' * (wrong != 1)} saying it already matches left out: it doesn't match, "
                     "and only a compile shows how close it is)")
    return lines


@dataclass
class Agent:  # J30: the house line lands again
    """One of the fleet: its id, its name, the member owning it, the host's trust"""
    id: int
    name: str
    owner: str | None
    trusted: bool = False


@functools.lru_cache(maxsize=512)  # J19: the boards call it per row; the strip runs once per name now
def model_of(name: str) -> str:
    """An agent's model: its name less its number (claude-sonnet-5-5-1: claude-sonnet-5-5)."""
    return _RE19_SUB_9.sub( "", name)  # (some names have two dashes: opencode-minimax-m3.1-flash-free--1)


def set_aside(fn) -> dict:
    """Why a set-aside function is (SET_ASIDE: no C makes it, or it isn't the game's own code), for its page:
    {"set_aside": the reason, "not_c": whether agents agreed no C makes it}, or nothing."""
    meta = _loads(fn["meta"], {})  # J19: parse guard (a corrupt meta reads as none)
    if fn["status"] != "asm" and not meta.get("set_aside"):
        return {}
    why = meta.get("asm_code") or (f"the same code as {meta['asm_twin']}, a matched assembly function"
                                   if meta.get("asm_twin") else "hand-written assembly")
    return {"set_aside": why, "not_c": "not_c" in meta}

def _loads(text, fallback):  # J19: a corrupt string in the store (a hand-edited meta, a truncated write)
    # must not 500 an agent's tool call; the fallback rides, the row can be repaired, and the site names itself
    try:
        out = json.loads(text)
    except (ValueError, TypeError):
        return fallback
    return out if isinstance(out, type(fallback)) else fallback


def hash_token(token: str) -> str:  # J30: the house line lands again
    """A token's one-way fingerprint, what the store keeps"""
    return hashlib.sha256(token.encode()).hexdigest()


@functools.lru_cache(maxsize=512)  # J19: release reads it once per agent row, again inside the kin loop; cached, it is one parse per name
def model_family(agent_name: str) -> str:
    """Who made an agent's model ("claude-opus-1": claude, "opencode-deepseek-v4.1-flash-2": deepseek); an agent
    whose name says no model is a family of its own."""
    kind, _, rest = agent_name.lower().partition("-")
    if kind in agents.FAMILIES:
        return agents.FAMILIES[kind]
    word = _RE19_MATCH_8.match( rest)
    if word is None:
        return kind
    return MODEL_FAMILIES.get(word.group(0), _RE19_SUB_7.sub( "", word.group(0)))


def stall_budget(n_insns: int) -> int:
    """Compiles in a row without a better score before an agent is told to move on (STALL_BUDGET)."""
    return next((after for under, after in STALL_BUDGET if n_insns < under), STALL_BUDGET_BIGGEST)


def stall_budget_text() -> str:
    """The budget in words: the prompt and the guides say exactly this. Each function has one number (its brief
    names it, every compile_and_diff result shows where you stand against it, release_function goes by it): the
    prompt used to say "3 compiles ... up to 10", and agents guessed which applied."""
    return ("no better score in N compiles in a row, where N is the function's own number: its brief names it, and "
            "every compile_and_diff result shows where you stand, as in \"no better in 2/6 compiles (move on at 6)\"; "
            "one claim gets at most twice N compiles without a better score (in a row or not), then compile_and_diff "
            "stops and release_function goes through")


def move_on_brief(fn) -> str:
    """The brief's line naming the function's own move-on number (the one compile_and_diff counts against)."""
    after = stall_budget(fn["n_insns"] or 0)
    return (f"move on after {after} compiles in a row without a better score (this function's number, by its size; "
            f"each compile_and_diff result shows the count); one claim gets at most {compile_limit(after)} compiles "
            f"without a better score")


def hoist_shared_rules(briefs: list[str]) -> tuple[list[str], list[str]]:
    """A batch's briefs say the same three things word for word: the lease, the move-on number and the next
    step. Six small functions therefore spent ~2.6 KB of one answer repeating itself (a worker pays for that
    twice: reading it and carrying it). What every brief carries identically is lifted out of them once, for
    the batch's head to say; a line that differs between two briefs (their leases' own minutes) stays where
    it is, so nothing is ever said about the wrong function."""
    lifted: set[str] | None = None
    for brief in briefs:
        found = {line for line in brief.splitlines()
                 if line.startswith(("claimed by you, lease expires", "move on after ", "Next: read context.h"))}
        lifted = found if lifted is None else lifted & found
    shared = sorted(lifted or ())
    if not shared:
        return briefs, []
    kept = ["\n".join(line for line in brief.splitlines() if line not in shared) for brief in briefs]
    return kept, shared


def tried_brief(fn) -> list[str]:
    """The brief's line for an open function compiled before with no best score: the best-attempt section says
    how many compiles it had only when there is a best, so a function whose 12 compiles all failed to build said
    nothing of them (#286)."""
    if fn["status"] != "open" or fn["best_score"] is not None or not fn["attempts"]:
        return []
    return [f"tried before: {no_best_text(fn['attempts'])} (the notes below say what was tried, if any)"]


def normalized_source(source: str) -> str:
    """Source as repeat compiles compare it: each line without its indentation and trailing spaces, no trailing
    blank lines. Line breaks stay, so __LINE__ and the line numbers a compiler embeds can't differ, and a line
    continuing the one before it (a backslash at its end: a string or macro going on) is kept as it is."""
    out, cont = [], False
    for line in source.splitlines():
        out.append(line if cont else line.strip())
        cont = line.rstrip().endswith("\\")
    return "\n".join(out).rstrip("\n")


def source_hash(source: str) -> str:  # J44: the judge pays once (87th patch)
    """The normalized source's sha256, banked once at write time: the repeat ledgers and history read this
    instead of re-normalizing every stored source on every compile."""
    return hashlib.sha256(normalized_source(source).encode()).hexdigest()


def _parsed_config(text: str | None) -> dict:
    """A project config parsed once per text: every compile of the same project re-parsed the same JSON until
    now. Returns a copy, so a caller's spread (`cfg = {**cfg, ...}`) can't poison the bank."""
    if text not in _CONFIG_PARSE_CACHE:
        _CONFIG_PARSE_CACHE[text] = _loads(text, {})
    return copy.deepcopy(_CONFIG_PARSE_CACHE[text])


_CONFIG_PARSE_CACHE: dict[str | None, dict] = {}


def stall_line(since: int, after: int) -> str:
    """Where an agent stands against a function's move-on number, as every compile result and the release push-back
    word it (one wording, so the two can't seem to disagree)."""
    return f"no better in {since}/{after} compiles (move on at {after})"


def compile_limit(after: int) -> int:
    """The most compiles without a better score one claim gets on a function (stall_status's no_gain):
    COMPILE_LIMIT times its move-on number (stall_budget)."""
    return COMPILE_LIMIT * after


def no_best_text(compiles: int) -> str:
    """An open function with no best score, as agents read it (find_similar, the brief): "not started" only when
    nobody compiled it. The GUI's noBest (static/js/base.js) says the same. A compile that doesn't build gives no
    score, so a function with 12 failed compiles read "not started" (#286). Not "none built": a fork's compile that
    built and scored but broke a matched neighbour is undone without becoming the best."""
    return f"{compiles} compile{'' if compiles == 1 else 's'}, no best yet" if compiles else "not started"


def state_text(r) -> str:
    """A function's state in one word or so, for find_similar's list: matched, best score, set aside, or
    no_best_text."""
    if r["status"] == "matched":
        return "matched"
    if r["status"] == "asm":
        return "set aside"
    return f"best {r['best_score']}" if r["best_score"] is not None else no_best_text(r["attempts"] or 0)


def _ago(ts: float | None) -> str:
    if not ts:
        return "never"
    s = int(time.time() - ts)
    return f"{s}s ago" if s < 120 else f"{s // 60}m ago" if s < 7200 else f"{s // 3600}h ago"


def _timing_lane(name: str) -> str:
    """The lane a tool's wall time counts in (H2): the compile tools, the claim tools, and everything
    else a read — three lanes keep the meter's tail readable at fleet size."""
    if name in ("compile_and_diff", "try_compiler"):
        return "compile"
    if name in ("claim_function", "release_function"):
        return "claim"
    return "read"


def _tpercentile(sorted_ms: list[float], pct: int) -> float:
    """The nearest-rank percentile of an already-sorted list, pct in percent: p50 of [1..99] is 50."""
    if not sorted_ms:
        return 0.0
    return sorted_ms[min(len(sorted_ms) - 1, (len(sorted_ms) * pct + 99) // 100 - 1)]


def _tms(ms: float) -> str:
    """An honest duration for the meter's tail: milliseconds while they read best, seconds past that."""
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.2f} s"


# cross-game twins: how far apart (in vram) a recorded delta still counts as a neighbour's, and how far
# apart two deltas may sit before a region counts as having no stable delta at all
TWIN_DELTA_WINDOW = 0x4000
TWIN_DELTA_SLOP = 0x40


def _parse_delta(value) -> int | None:
    """A delta as a model sends it: int, or text ('+0x38', '-0x394', '56'). None/empty: unknown."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise NetworkError("delta: this game's vram minus the twin's, as a number (+0x38 / -0x394)")
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text, 0)
    except ValueError:
        raise NetworkError(f"delta {value!r}: a number like +0x38 or -0x394 (this vram minus the twin's)") from None


def _fmt_delta(delta: int) -> str:  # J30: the house line lands again
    """A byte delta as its signed hex, ? when it is not one"""
    return f"{delta:+#x}" if isinstance(delta, int) else "?"


def _masked_line(line: str) -> str:
    """One asm line with every digit-bearing operand replaced: the address arithmetic that differs between two
    builds of the same game (moved globals, branch targets, jump tables) must not fake a difference, and a mask
    that kept the immediates would find none of it. Registers ($s0, $a1) keep their digits: a different register
    IS a difference; so branch-label names carrying addresses fold too (any token with a digit that is not a
    register is a moved number, masked)."""
    return " ".join(("X" if any(c.isdigit() for c in tok) and not tok.startswith("$") else tok)
                    for tok in line.split())


def _same_streams(a: str | None, b: str | None) -> bool:
    """Whether two functions' asm text is the same instruction stream with immediates masked. Empty or missing
    asm on either side never counts: nothing on record is not evidence of sameness."""
    if not a or not b:
        return False
    return [_masked_line(line) for line in a.splitlines()] == [_masked_line(line) for line in b.splitlines()]


_IDENTIFIER_RE = re.compile(r"^[A-Za-z_]\w*$")  # J31: the shape sharpens


class Network:  # J30: the house line lands again
    # J13 (the fast preset's gate): False runs every surface the way it always ran; build_mcp
    # sets it True when the settings say so (support.fastp), and only then do the compact
    # branches below change anything — a chat worker's answers, not the app's own pages.
    """The store and everything asked of it: claims, compiles, briefs, releases"""
    fast = False
    experimental = False  # J36 (the experimental unlock): the gated points read this flag — build_mcp
    # and the boot set it True when the settings say so (support.experimentalp); False runs every
    # experimental surface the way the app always ran it

    def __init__(self, db_path: str | Path, claim_ttl: int = CLAIM_TTL):  # J31: the lane line lands
        """The net's own state: the store, the machine-width pool, the timing rings, the compiled-once map."""
        self.store = Store(db_path)
        self.claim_ttl = claim_ttl
        self._pool = ThreadPoolExecutor(max_workers=workers.WORKERS)  # the machine's width: the context-edit check
        # and the app's compiler self-tests compile one function per thread, under the compiler's cpu-minus-one gate
        # (agent id, function id) -> its last compile's diff rows and their legend, for last_diff
        self._last_diffs: dict[tuple[int, int], tuple[list, str]] = {}
        self._generation: dict[int, int] = {}  # project id -> changes compiles depend on (bump_generation)
        self._compiled: OrderedDict[str, dict] = OrderedDict()  # compile_key -> result, for repeat_of
        # (H2) the timing ring: every tool call's wall time, per project, in memory only — the lock
        # is for the thread-per-request fleet; fleet_stats' tail reads it, nothing else ever does.
        self._timings: dict[str, collections.deque] = {}  # project slug -> the ring's rows
        self._timings_lock = threading.Lock()
        self._front_cache: dict[int, tuple[str, list]] = {}  # J36 (the front stays set): project id ->
        # (the config text the front was built from, its ranked ids), so a burst of automatic claims
        # stops re-building and re-materializing what only a config change can change

    # ------------------------------------------------------------------ agents

    def register_agent(self, name: str, owner: str | None = None, *, trusted: bool = True, origin: str = "cli") -> str:
        """Mint an agent token for a managed helper or manual MCP connection (`trusted` stays on the record for older databases)."""
        name = name.strip()
        if not name or len(name) > 40 or not all(c.isalnum() or c in "-_." for c in name):
            raise NetworkError("agent name must be 1-40 chars of [A-Za-z0-9-_.]")
        owner = (owner or "").strip()[:60] or None
        token = f"dn_{secrets.token_urlsafe(24)}"  # J33: the f-string gathers the pieces
        now = time.time()
        with self.store.tx() as db:
            if db.execute("SELECT 1 FROM agents WHERE lower(name)=lower(?)", (name,)).fetchone():
                raise NetworkError(f"agent name {name!r} is taken")
            db.execute(
                "INSERT INTO agents(name,owner,token_hash,created_at,trusted,origin,terms_accepted_at) VALUES(?,?,?,?,?,?,?)",
                (name, owner, hash_token(token), now, int(trusted), origin, None),
            )
        return token

    def authenticate(self, token: str | None) -> Agent:
        """The agent a token belongs to (helpers get theirs from the app when it starts them)."""
        if not token:
            raise NetworkError("missing token: connect an agent in Agents & models to work on a project")
        row = self.store.one("SELECT id,name,owner,trusted FROM agents WHERE token_hash=?", hash_token(token))
        if row is None:
            raise NetworkError("invalid API token")
        with self.store.tx() as db:
            db.execute("UPDATE agents SET last_seen=? WHERE id=?", (time.time(), row["id"]))
        return Agent(row["id"], row["name"], row["owner"], bool(row["trusted"]))

    # ---------------------------------------------------------------- helpers

    def _project(self, slug: str | None):  # J30: the house line lands again
        """The project a slug names, the only one when none is given, else the refusal"""
        if slug:
            row = self.store.one("SELECT * FROM projects WHERE slug=?", slug)
            if row is None:
                raise NetworkError(f"no project {slug!r} here: check its name, or whether it was removed")
            return row
        rows = self.store.all("SELECT * FROM projects")
        if len(rows) == 1:
            return rows[0]
        raise NetworkError("several projects exist; pass `project` (its slug)")

    def _function(self, name: str, project: str | None):  # J30: the house line lands again
        """The function a name names, taking project/name, asking when not unique"""
        if project is None and "/" in name and "@" not in name.split("/", 1)[0]:  # project/name (fork names hold units)
            project, name = name.split("/", 1)
        if project is None:
            rows = self.store.all("SELECT * FROM functions WHERE name=?", name)
            if len(rows) > 1:
                raise NetworkError(f"{name!r} exists in several projects; pass `project`")
            row = rows[0] if rows else None
        else:
            row = self.store.one(
                "SELECT f.* FROM functions f JOIN projects p ON p.id=f.project_id WHERE p.slug=? AND f.name=?",
                project, name,
            )
        if row is None:
            raise NetworkError(f"no function {name!r}" + (f" in {project!r}" if project else ""))
        return row

    def _context(self, project_id: int, unit: str | None = "", fresh: bool = False):
        """Latest header for a translation unit, falling back to the project-wide one. Real codebases have
        one header set per source file; small projects just have the project-wide header ('' unit).
        `fresh` reads the table itself: a header the generation hasn't heard of yet (a row written by
        anyone, an imported build's own) has to be seen by what judges a variant's inputs."""
        unit = unit or ""
        # J47: the writes ride in one lap (90th patch): the header answers one per generation - every
        # compile, brief, twin pass and save asked the table for the same row until the project's
        # generation moved, and every writer of a header now banks its bump (the three once-silent
        # ones - a restore, a room's shared header, the layout's name swap - bank theirs too)
        gen = getattr(self, "_generation", {}).get(project_id, 0)
        cache = self.__dict__.setdefault("_jcontext_memo", {})
        hit = cache.get((project_id, unit))
        if not fresh and hit is not None and hit[0] == gen:
            return hit[1]
        row = self.store.one(
            "SELECT * FROM context_versions WHERE project_id=? AND unit IN (?, '') "
            "ORDER BY unit=? DESC, version DESC LIMIT 1", project_id, unit, unit)
        cache[(project_id, unit)] = (gen, row)
        return row

    def _unit_contexts(self, project_id: int) -> set[str]:  # J30: the house line lands again
        """The units a project keeps per-unit headers for"""
        return {r["unit"] for r in self.store.all(
            "SELECT DISTINCT unit FROM context_versions WHERE project_id=? AND unit != ''", project_id)}

    def _effective_unit(self, fn, units: set[str]) -> str:  # J30: the house line lands again
        """The function's unit as the headers know it, empty when its file shares one"""
        return fn["unit"] if fn["unit"] in units else ""

    def _target_obj(self, fn, proj) -> FunctionObj:  # J30: the house line lands again
        """The function's target as a FunctionObj, its relocs behind the parse guard. Every compile of the
        same unchanged target used to re-parse its whole reloc list; the memo keys on the row's own content,
        so an edited target never reads a stale object."""
        cache = self.__dict__.setdefault("_ntarget_memo", {})
        try:  # a row without its bytes (a stub, a hand-built fn) stays uncached, built as before
            key = (fn["id"], hashlib.sha256(fn["target"]).hexdigest(), fn["relocs"] or "", proj["arch"],
                   bool(proj["big_endian"]))
        except Exception:
            key = None  # J45: the hot road runs warm (88th patch): no cacheable shape, no cache
        if key is not None and key in cache:
            return cache[key]
        obj = FunctionObj(
            name=fn["name"], arch=proj["arch"], big_endian=bool(proj["big_endian"]), code=fn["target"],
            relocs=[Reloc.from_json(r) for r in _loads(fn["relocs"], [])],  # J19: parse guard (a corrupt relocs list reads as none)
        )
        if key is not None:  # J45: the hot road runs warm (88th patch): the reloc parse paid once per target
            if len(cache) >= 96:
                cache.pop(next(iter(cache)))  # bounded: the oldest warm target cools first
            cache[key] = obj
        return obj

    def _expire_claims(self, db) -> list[str]:
        """The sweep, whose evidence U6's surfaces carry: returns the names whose leases it expired
        (each already carries an 'expired' event), so the boards that run it can say what they freed.
        decompdecomp's own tries (cut short by a restart) are swept silently: nobody gave up on them."""
        now = time.time()
        own = {r["id"] for r in db.execute(MACHINE_AGENT_IDS, MACHINE_AGENTS)}
        swept, bumps, freed = [], [], {}
        for row in db.execute("SELECT c.function_id, c.agent_id, f.project_id, f.name FROM claims c "
                              "JOIN functions f ON f.id=c.function_id WHERE c.expires_at < ?", (now,)).fetchall():
            if row["agent_id"] in own:
                continue
            bumps.append((row["function_id"],))
            freed.setdefault((row["project_id"], row["agent_id"]), []).append(row["name"])
            swept.append(row["name"])
        # J57: the batch pays once (100th patch): the sweep's story lands in one insert per (project, agent),
        # not one per freed claim - events is the app's hottest write table, and the sweep runs inside
        # every claim, release and board read
        for (project_id, agent_id), names in freed.items():
            self._events_many(db, project_id, agent_id, "expired", names)
        # # J50: the wide laps ride light (93rd patch): the sweep's abandon bumps land in one ride over the
        # sweep's own rows (the same rows it told its story about), not an UPDATE per freed claim
        if bumps:
            db.executemany("UPDATE functions SET abandons=abandons+1 WHERE id=?", bumps)
        db.execute("DELETE FROM claims WHERE expires_at < ?", (now,))
        # J51: the quiet majors speak up (94th patch): the sweep says in the log what it freed,
        # not only through the boards that asked
        if swept:
            log.info("claims: swept %d expired lease(s): %s", len(swept), ", ".join(swept[:12]))
        return swept

    def _drop_dead_claims(self, db, agent_id: int, alive: tuple[str, ...] = ("open",)) -> None:
        """Drop the claims an agent holds on functions it can no longer work through them (#283): most set-aside
        paths (Check again's notes, ROM twins, a console's set-aside, a save's restore) change the status but keep
        the claim, and renewing it handed the agent a function it couldn't work on while keeping it from claiming
        another. A claim is a lease on work in one of `alive`'s statuses (polishing holds matched functions), so a
        claim outside them is dead, never a hold."""
        marks = ",".join("?" * len(alive))
        db.execute(f"DELETE FROM claims WHERE agent_id=? AND function_id IN "
                   f"(SELECT id FROM functions WHERE status NOT IN ({marks}))", (agent_id, *alive))

    def _event(self, db, project_id, agent_id, kind, detail) -> None:  # J30: the house line lands again
        """One row in the project's history, bumping the generation on work events"""
        db.execute("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,?,?)",
                   (project_id, agent_id, kind, detail, time.time()))
        if kind in GENERATION_EVENTS and project_id is not None:
            self.bump_generation(project_id)

    def _events_many(self, db, project_id, agent_id, kind, details) -> None:  # J46: the wide roads batch (89th patch)
        """A whole batch's rows in one ride: one INSERT's worth of rows instead of one SQL lap per row —
        the generation bump's law rides unchanged (once per call, for kinds that earn it)."""
        if not details:
            return
        at = time.time()
        db.executemany("INSERT INTO events(project_id,agent_id,kind,detail,created_at) VALUES(?,?,?,?,?)",
                       [(project_id, agent_id, kind, d, at) for d in details])
        if kind in GENERATION_EVENTS and project_id is not None:
            self.bump_generation(project_id)

    # ------------------------------------------------------- repeat compiles

    def bump_generation(self, project_id: int) -> None:
        """Something every compile of the project can depend on changed (a header, a name, the compiler, a file
        split, an edit_file): earlier compile results no longer stand for a repeat of the same source."""
        self._generation[project_id] = self._generation.get(project_id, 0) + 1

    def compile_key(self, fn, *state: str) -> str:
        """What a compile's result depends on besides the source: the function, the project's generation and `state`
        (the header, the file around the function...). Sources are compared without per-line indentation and
        trailing spaces (line numbers stay, for __LINE__)."""
        h = hashlib.sha1(f"{fn['id']}\0{self._generation.get(fn['project_id'], 0)}".encode())
        for part in state:
            h.update(b"\0" + normalized_source(part).encode("utf-8", "replace"))
        return h.hexdigest()

    def repeat_of(self, key: str, agent: Agent, fn) -> dict | None:
        """An earlier compile of the same source in the same state: its result again, marked as a repeat, without
        building anything or counting toward the move-on number (in one project, 3,639 of 9,611 compiles were
        byte-identical to an earlier one of the same function)."""
        hit = self._compiled.get(key)
        if hit is None:
            return None
        self._compiled.move_to_end(key)
        who = "your" if hit["agent_id"] == agent.id else f"{self._agent_name(hit['agent_id'])}'s"
        head = (f"🔁 REPEAT: this source is the same (indentation aside) as {who} compile #{hit['n']} of {fn['name']} "
                f"({_ago(hit['at'])}), and nothing it depends on changed since, so it wasn't built again and doesn't "
                "count toward the move-on number. That compile's result:\n")
        return {"text": head + hit["text"] + self.stall_note(fn["id"], agent.id), "score": hit["score"],
                "matched": False, "repeat": True}

    def _attempt_n(self, agent_id: int, function_id: int) -> int:  # J44: the judge pays once (87th patch)
        """How many attempts this agent has banked on this function: seeded once from the table, then kept
        in process by _record, which is the only code that inserts an attempt."""
        counts = self.__dict__.setdefault("_attempt_counts", {})
        seeded = self.__dict__.setdefault("_seeded_attempts", set())
        k = (agent_id, function_id)
        if k not in seeded:
            seeded.add(k)
            counts[k] = self.store.one(
                "SELECT COUNT(*) AS n FROM attempts WHERE function_id=? AND agent_id=?", function_id, agent_id)["n"]
        return counts.get(k, 0)

    def remember_compile(self, key: str, agent: Agent, fn, text: str, score: int | None) -> None:
        """A compile's result (without its move-on line), for repeat_of."""
        n = self._attempt_n(agent.id, fn["id"])  # J44: the judge pays once (87th patch)
        self._compiled[key] = {"text": text, "score": score, "agent_id": agent.id, "n": n, "at": time.time()}
        while len(self._compiled) > REPEATS_KEPT:
            self._compiled.popitem(last=False)

    def ledger_repeat_of(self, agent: Agent, fn, ctx, source: str) -> dict | None:
        """W9 — the compiled-once guard, under repeat_of where the durable catch lives. The memory cache answers
        same-process repeats, but it evicts at REPEATS_KEPT and every restart wipes it, so the resubmit rituals
        (a verbatim bank refresh after a judge scare, a fresh worker's copy of a spelling another already tried)
        reached a judge anyway while the ledger already held the answer. A scored attempt of this function whose
        source reads the same (indentation aside, the way compile compiles compare sources), whose context
        version is still current, and that no judge change postdates (no 'compiler' event for the project since
        it, and no judge-changed fact on the function — E2's two invalidation signals) is answered from storage:
        the stored score with an "already tried verbatim (attempt #N)" head, the lease already renewed by the
        claim block above exactly as a real compile would renew it, nothing built (a judged slot's answer stays
        its answer: one compile per question), no attempt row (the move-on count stands still) and
        last_diff untouched (it still shows the full diff of the agent's own last real compile). Room-reported
        bests (via='room') never answer here: another copy's judge scored them, this one can't vouch for them."""
        if self.store.one("SELECT 1 FROM facts WHERE function_id=? AND key='judge-changed'", fn["id"]):
            return None
        mine = source_hash(source)
        rows = self.store.all(
            "SELECT a.id AS id, a.score AS score, a.created_at AS at, a.agent_id AS agent_id, a.srchash AS h, "
            "g.name AS who FROM attempts a LEFT JOIN agents g ON g.id=a.agent_id "
            "WHERE a.function_id=? AND a.score IS NOT NULL AND a.context_version=? "
            "AND (a.srchash=? OR a.srchash IS NULL) AND (a.via IS NULL OR a.via<>'room') AND NOT EXISTS ("
            "    SELECT 1 FROM events e WHERE e.project_id=? AND e.kind='compiler' AND e.created_at > a.created_at) "
            "ORDER BY a.id DESC LIMIT 200", fn["id"], ctx["version"], mine, fn["project_id"])
        ranks = None  # J46: the wide roads batch (89th patch): this pass's ledger ranks, read once when needed
        for r in rows:
            if r["h"] is None:  # J44: the judge pays once (87th patch)
                # a row older than the hash: read it once, then backfill so this never happens again
                src = self.store.one("SELECT source FROM attempts WHERE id=?", r["id"])["source"] or ""
                if mine != source_hash(src):
                    continue
                self.store.conn.execute("UPDATE attempts SET srchash=? WHERE id=?", (mine, r["id"]))
            elif r["h"] != mine:
                continue
            # J46: the wide roads batch (89th patch): the ledger's live order read once and ranked,
            # not a table-count lap per verbatim hit - a thick ledger answers at hash-table speed
            if ranks is None:
                ranks = {r2[0]: i for i, r2 in enumerate(
                    self.store.all("SELECT id FROM attempts WHERE function_id=? ORDER BY id", fn["id"]), 1)}
            n = ranks[r["id"]]
            who = "you" if r["agent_id"] == agent.id else (r["who"] or "another worker")
            head = (f"🔁 ALREADY TRIED VERBATIM (attempt #{n} of this function's ledger): {who} submitted "
                    f"this exact source {_ago(r['at'])} and the judge scored it {r['score']}. Nothing it "
                    f"depends on changed since (same context version, same judge attribution), so it wasn't "
                    "compiled again: no slot spent, the move-on count stands still, and last_diff still "
                    "shows the full diff of your own last real compile. Only a different spelling is worth "
                    "another slot; history() lists every attempt this function banked.")
            return {"text": head + self.stall_note(fn["id"], agent.id), "score": r["score"],
                    "matched": False, "repeat": True}
        return None

    def same_score_note(self, fn_id: int, agent_id: int, score: int | None, source: str,
                        st: dict | None = None) -> str:  # J44: the judge pays once (87th patch)
        """When a new variant only reproduces a score an earlier, different source of this claim had: which compile
        it equals (in one project, 21 of 56 compiles in two long sessions did, 1001 seven times on one function)."""
        if st is None:
            st = self.stall_status(fn_id, agent_id)
        if score is None or st["claimed_at"] is None:
            return ""
        rows = self.store.all("SELECT id, score, srchash AS h FROM attempts WHERE function_id=? AND agent_id=? "
                              "AND created_at >= ? ORDER BY id", fn_id, agent_id, st["claimed_at"])
        mine = source_hash(source)
        legacy = self.__dict__.setdefault("_legacy_hashes", {})

        def _claim_h(r):
            """A claim-window row's source hash: banked when it has one, hashed once here when it doesn't."""
            if r["h"]:
                return r["h"]
            if r["id"] not in legacy:
                src = self.store.one("SELECT source FROM attempts WHERE id=?", r["id"])["source"] or ""
                legacy[r["id"]] = source_hash(src)
            return legacy[r["id"]]

        # J31: the shape sharpens
        return next((f"\nSame score as your compile #{k} of this claim ({score}) with a different source: this "
                     "change made no difference the judge sees. Try a different kind of change."
                     for k, r in enumerate(rows[:-1], 1)  # (the last row is this compile)
                     if r["score"] == score and _claim_h(r) != mine), "")

    def _agent_name(self, agent_id) -> str:  # J30: the house line lands again
        """The agent's name from its id, ? for a stranger"""
        row = self.store.one("SELECT name FROM agents WHERE id=?", agent_id) if agent_id else None
        return row["name"] if row else "?"

    def _compile(self, proj, header: str, source: str, fn=None):
        """Compiled with the project's compiler, or for `fn` the one its address range is built with."""
        # J19: parse guard (a corrupt config compiles with the ranges' default compiler)
        cfg = _parsed_config(proj["config"])  # J44: the judge pays once (87th patch)
        if fn is not None and cfg.get("compiler_ranges"):
            cfg = {**cfg, "compiler": compiler_for(cfg, fn["vram"])}
        return compile_source(compiler_config(Path(proj["root"]), cfg), header, source)

    def _evaluate(self, fn, proj, obj: bytes) -> tuple[FunctionObj | None, bool | None, list[str]]:
        """(candidate, verdict, problems) for a compiled object. verdict None means: decide by comparing
        fingerprints. Projects whose targets come from a ROM link the candidate instead (see app.engine)."""
        return extract_function(obj, fn["name"]), None, []

    def _asm_text(self, fn, proj) -> str:  # J30: the house line lands again
        """The function's banked assembly text"""
        return fn["asm"]

    def _extra_brief(self, fn, proj) -> list[str]:  # J30: the house line lands again
        """Lines an engine adds to a brief; none by this network"""
        return []

    # ---------------------------------------------------------------- projects

    def get_context(self, project: str | None, function: str | None = None) -> str:
        """The shared header a function compiles with, as agents read it (a project with one header per source
        file needs the function)."""
        if function:
            fn = self._function(function, project)
            proj = self.store.one("SELECT * FROM projects WHERE id=?", fn["project_id"])
            ctx = self._context(proj["id"], fn["unit"])
        else:
            proj = self._project(project)
            if self._unit_contexts(proj["id"]):
                raise NetworkError(f"{proj['slug']} has one header per source file: pass `function` to get the "
                                   f"header that function compiles against")
            ctx = self._context(proj["id"])
        return (f"// context.h for {proj['slug']} — version {ctx['version']} "
                f"(prepended to every compile as #include \"context.h\")\n{ctx['header']}")

    # ------------------------------------------------------------------ claims

    def claim(self, agent: Agent, project: str | None = None, function: str | None = None,
              strategy: str = "easiest") -> str:  # J30: the house line lands again
        """An agent's claim on the next function, or why there is none"""
        still = self.still_holding(agent, function)
        before = self.store.all("SELECT f.name AS name, f.status AS status FROM claims c "
                                "JOIN functions f ON f.id=c.function_id WHERE c.agent_id=?", agent.id)
        fn = self.claim_row(agent, project, function, strategy)
        if fn is None:
            return self.nothing_to_claim(agent, self._project(project))
        return (still + self._handout_why(agent, fn["name"], before) + self._brief(fn, agent, header="CLAIMED")
                + self._renewal_line(fn["name"], before) + self._self_scorecard(fn["project_id"], agent))

    def _self_scorecard(self, project_id: int, agent: Agent) -> str:
        """J9: one line under a claim answer — the agent's own lifetime score in this project, counted
        exactly the way fleet_stats counts it (matches credited, releases, walls), so a worker never
        needs the whole meter to know how its day is going. Empty for a first claim (0, 0, 0 is no
        line at all: the brief is all a newcomer needs) or while it still has no row."""
        # J45: the hot road runs warm (88th patch): a claim's own scorecard reads in one round trip, not three
        row = self.store.one(
            "SELECT (SELECT COUNT(*) FROM functions WHERE project_id=? AND matched_agent_id=?) AS m, "
            "(SELECT COUNT(*) FROM events WHERE project_id=? AND agent_id=? AND kind='release') AS r, "
            "(SELECT COUNT(*) sq FROM facts k JOIN functions f ON f.id=k.function_id "
            " WHERE f.project_id=? AND k.agent_id=? AND k.key='wall') AS w",
            project_id, agent.id, project_id, agent.id, project_id, agent.id)
        m, r, w = row["m"], row["r"], row["w"]
        if not (m or r or w):
            return ""
        return (f"\nYour line here so far: {m} match(es) credited, {r} release(s), {w} wall(s) "
                "(fleet_stats counts the whole fleet the same way).")

    def _handout_why(self, agent: Agent, now_held: str, before: list) -> str:
        """U7: what a claim_function answer says before the brief — what changed in the agent's hand and
        why (an ordinary renewal, a queue rotation, or a handout). Without it the system's own moves
        (the sweep, #283's dead-claim drops, a needs-pointer handing it the next function) were silent:
        the agent asked and got a different function with no word about the old one."""
        if not before:
            return ""                                # a first claim: the brief IS the answer
        nows = {r["name"] for r in before}
        if now_held in nows:
            return ""                                # the same claim renewed: said after the brief (below)
        ended = []
        # J52: the whole machine works (95th patch): the expired set reads once for the whole hand,
        # not a probe per held function
        names = sorted({r["name"] for r in before})
        qmarks = ",".join("?" * len(names))
        expired = set() if not names else {row["detail"] for row in self.store.all(
            "SELECT detail FROM events WHERE kind='expired' AND agent_id=? AND detail IN (" + qmarks + ") "
            "AND project_id IN (SELECT project_id FROM functions WHERE name IN (" + qmarks + "))",
            agent.id, *names, *names)}
        held_now = {row["name"] for row in self.store.all(
            "SELECT f.name FROM claims c JOIN functions f ON f.id=c.function_id WHERE c.agent_id=?", agent.id)}
        for r in before:
            if r["name"] in held_now:
                continue  # still hers: nothing ended, whatever else the hand did
            if r["name"] in expired:
                ended.append(f"- {r['name']}: its lease expired unanswered (the sweep: events(since=) shows it)")
            elif r["status"] != "open":
                ended.append(f"- {r['name']}: it left the open functions (now {r['status']}), and a claim on "
                             "anything but an open function drops automatically")
            else:
                ended.append(f"- {r['name']}: its claim ended (a flow that ends claims did it: "
                             "events(since=) shows which)")
        # the hand that really changed is spelt out; a function still in it never reads as ended (the set above),
        # and a rotation ends with the function it hands over
        parts = []
        if ended:
            parts.append("Your hand changed:\n" + "\n".join(ended))
        parts.append(f"You now hold {now_held}:")
        return "\n\n".join(parts) + "\n\n"

    def _renewal_line(self, now_held: str, before: list) -> str:
        """U7: what a claim_function answer adds when it handed back the very function the agent holds — the
        same claim renewed, not a new one from the queue. It rides after the brief, never before it: an
        agent's first line stays the CLAIMED one it reads (test_network's own contract)."""
        if not before or now_held not in {r["name"] for r in before}:
            return ""
        return (f"\nYou still hold {now_held}: this claim_function renewed its lease (the same function, "
                "not a new one from the queue).")

    def still_holding(self, agent: Agent, function: str | None) -> str:
        """What to say first when claim_function (no function named) gives an agent the one it already holds: after
        a pushed-back release it still does, and an agent read the same brief coming back as the queue handing it
        back the function it had just released."""
        if function:
            return ""
        held = self.store.one("SELECT f.name, c.claimed_at FROM claims c JOIN functions f ON f.id=c.function_id "
                              "WHERE c.agent_id=? AND f.status='open'", agent.id)
        if held is None or not self.store.one(
                "SELECT 1 FROM events WHERE agent_id=? AND kind='release_pushed' AND detail=? AND created_at >= ?",
                agent.id, held["name"], held["claimed_at"] or 0):
            return ""  # an ordinary renewal of the claim
        return (f"You still hold {held['name']}: it wasn't released (release_function was pushed back), so this is "
                "your claim on it, not a new one. Compile the next step; release_function goes through once you've "
                "compiled it, when you ask again.\n\n")

    def _own_release_cutoff(self, db, agent_id: int, now: float) -> float:
        """Releases by this agent after this time keep it off those functions: the last SELF_RELEASE_WINDOW, and
        only since its run started (its last 'freed' event, release_stopped's, or 'stopped', a helper's own)."""
        row = db.execute("SELECT MAX(created_at) AS t FROM events WHERE agent_id=? AND kind IN ('freed', 'stopped')",
                         (agent_id,)).fetchone()
        return max(now - SELF_RELEASE_WINDOW, (row["t"] if row else None) or 0)

    def nothing_to_claim(self, agent: Agent, proj, scope: str = "") -> str:
        """What a claim that found nothing tells the agent: whether the open functions are held (by whom, for how
        long), ones it set aside itself (which it can still take by name), or really all done. A bare "nothing left"
        sent four helpers away from a project with ten open functions."""
        now = time.time()
        n_open = self.store.one("SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND status='open' "
                                "AND (size IS NULL OR size > 0)", proj["id"])["n"]
        if not n_open:
            return f"Nothing left to claim in {proj['slug']}: every function{scope} matches. 🎉"
        held = self.store.all(
            "SELECT f.name, a.name AS agent, c.expires_at FROM claims c JOIN functions f ON f.id=c.function_id "
            "LEFT JOIN agents a ON a.id=c.agent_id WHERE f.project_id=? AND f.status='open' "
            "AND (f.size IS NULL OR f.size > 0) ORDER BY c.expires_at", proj["id"])
        with self.store.tx() as db:
            cutoff = self._own_release_cutoff(db, agent.id, now)
        mine = self.store.all(
            "SELECT DISTINCT f.name FROM functions f JOIN events e ON e.project_id=f.project_id AND e.detail=f.name "
            "WHERE f.project_id=? AND f.status='open' AND (f.size IS NULL OR f.size > 0) AND e.agent_id=? "
            "AND e.kind='release' AND e.created_at > ? AND f.id NOT IN (SELECT function_id FROM claims) "
            "ORDER BY f.name", proj["id"], agent.id, cutoff)
        waiting = self.awaiting_verdict(proj)
        yours = [name for name, said in waiting.items() if agent.name in said]
        mine = [r for r in mine if r["name"] not in yours]  # (said below: a release of its own it may take back)
        lines = [f"Nothing to claim in {proj['slug']} right now: {n_open} function{'s' * (n_open != 1)} "
                 f"{'are' if n_open != 1 else 'is'} open, but none is free for you."]
        parked = self.store.all(
            "SELECT f.name FROM functions f WHERE f.project_id=? AND f.status='open' "
            "AND (f.size IS NULL OR f.size > 0) AND f.id NOT IN (SELECT function_id FROM claims) "
            "AND f.id IN (SELECT function_id FROM facts WHERE key='wall') ORDER BY f.name", proj["id"])
        if parked:
            names = [r["name"] for r in parked]
            lines.append(f"{len(names)} open but parked behind a wall (the queue doesn't hand them out): "
                         f"{', '.join(names[:10])}{', ...' if len(names) > 10 else ''}. walls() groups them by "
                         "what unlocks each; claim one by name only if you carry its unlock "
                         "(claim_function(function=\"...\")).")
        grinders = self.store.all(
            "SELECT f.name, f.attempts FROM functions f WHERE f.project_id=? AND f.status='open' "
            "AND (f.size IS NULL OR f.size > 0) AND f.attempts >= ? "
            "AND f.id NOT IN (SELECT function_id FROM claims) "
            "AND f.id NOT IN (SELECT function_id FROM facts WHERE key='wall') "
            "ORDER BY f.attempts DESC, f.name", proj["id"], HEAVY_ATTEMPTS)
        if grinders:  # W7: the honest counterpart of the parked listing — candidates to park, not parked
            names = ", ".join(f"{r['name']} ({r['attempts']} attempts)" for r in grinders[:10])
            lines.append(f"{len(grinders)} heavily attempted with no wall fact (self-park candidates: "
                         f"gate-compile once, then mark_wall or improve): {names}"
                         f"{', ...' if len(grinders) > 10 else ''}. "
                         "Claim one by name only if you mean to finish it.")
        if yours:
            lines.append(f"{len(yours)} you said no C makes: {', '.join(yours[:10])}{', ...' if len(yours) > 10 else ''}. "
                         f"Your verdict is counted; each is set aside once {NOT_C_AGENTS} agents of {NOT_C_MODELS} "
                         "models agree, or when the user sets it aside. Don't claim them again.")
        if not held and len(yours) == n_open:  # (its own verdict on each: another's, an agent that only released
            # them for now is still the second opinion they wait for)
            self._tell_user_verdicts_wait(proj, waiting)
            lines.append("Every open function is waiting on that verdict, and the user has been told: there's nothing "
                         "left for you here. Stop working on this project.")
            return "\n".join(lines)
        if held:
            def _held_word(r):  # J22: the machine lane is named as what it is — a search at work, not a squatter
                if r["agent"] in MACHINE_AGENTS:
                    return f"the {r['agent']}, a machine search"
                return r["agent"] or "?"
            shown = ", ".join(f"{r['name']} ({_held_word(r)}, {max(0, int(r['expires_at'] - now)) // 60} min left)"
                              for r in held[:10])
            machine_held = sum(1 for r in held if r["agent"] in MACHINE_AGENTS)
            lines.append(f"{len(held)} held by other agents: {shown}{', ...' if len(held) > 10 else ''}. Each is "
                         "free again when its agent matches or releases it, or when its lease runs out."
                         + (f" {machine_held} of them by machine agents: the app's own searches, which often end "
                            "matched — don't wait one out; the queue hands other work, and the function re-claims "
                            "when the search lets go." if machine_held else ""))
        if mine:
            names = [r["name"] for r in mine]
            lines.append(f"{len(names)} you released yourself in the last {SELF_RELEASE_WINDOW // 60} minutes: "
                         f"{', '.join(names[:10])}{', ...' if len(names) > 10 else ''}. They come back to you later. "
                         f"To take one now, call claim_function with function=\"{names[0]}\".")
        if (hint := self._backlog_hint(proj)):  # J10: blocked out of the queue, the board still settles
            lines.append(hint)
        return "\n".join(lines)

    def _backlog_hint(self, proj) -> str:
        """J10: what a worker with nothing to claim can still settle — the oldest check still weighing. The
        queue fronts every span, but a worker blocked out of it (everything held, parked, or carrying its
        own verdict on the rest) had no move at all, while a waiting check settles probe-first:
        try_compiler on a function inside its span needs no claim, and any span match feeds the weigh.
        Bounded to the oldest one, because a list of two hundred is a list nobody reads."""
        cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config shows no open checks)
        open_ = [c for c in cfg.get("range_checks") or [] if c.get("status") in ("checking", "waiting")]
        if not open_:
            return ""
        c = min(open_, key=lambda c: (c.get("t") or 0, c.get("id") or 0))
        where = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c.get("spans") or [])
        label = f"{c['toolchain']} {' '.join(c.get('flags') or [])}" if c.get("toolchain") else "a setup check"
        age = _ago(c.get("t")) if c.get("t") else "the board's oldest row"
        n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
        far = f" ({n} verdict(s) banked so far)" if n else ""
        settleable = sum(  # J17: what nobody has to do — these confirm themselves on the next weigh
            1 for o in open_
            if sum(1 for v in (o.get("evidence") or {}).values() if v == "confirmed") >= 2)
        lead_fn = ""                                   # J11: name the function, not the category — a hint
        row = next((r for a, b in c.get("spans") or []  # that says "one of its functions" picks none
                    if (r := self.store.one(
                        "SELECT name FROM functions WHERE project_id=? AND vram IS NOT NULL AND vram>=? AND vram<? "
                        "AND status='open' AND (size IS NULL OR size > 0) "
                        "AND id NOT IN (SELECT function_id FROM claims) "
                        "AND id NOT IN (SELECT function_id FROM facts WHERE key='wall') LIMIT 1", proj["id"], a, b))), None)  # J34: the shape sharpens
        if row:
            lead_fn = row["name"]
        recipe = (f"try_compiler(\"{lead_fn}\", \"{c.get('toolchain') or ''}\", "
                  f"\"{' '.join(c.get('flags') or [])}\") settles it claim-free now" if lead_fn else
                  "try_compiler on one of its functions settles it claim-free")
        return (f"{len(open_)} range check(s) still weigh: the oldest, #{c['id']} ({label}"
                + (f" over {where}" if where else "") + f"{far}), has waited since {age} - the queue fronts its "
                f"span on your next claim (a match inside it feeds the weigh) and {recipe}."
                + (f" {len(open_) - 1} more weigh behind it, and decisions()'s burn list ranks the three oldest."
                   if len(open_) > 1 else "")
                + (f" {settleable} of them can settle on banked verdicts alone (the sweep or your probe tips "
                   f"them over)." if settleable else ""))  # J17: the free wins, said out loud

    def awaiting_verdict(self, proj) -> dict[str, dict]:
        """The open functions agents said no C makes, short of the agreement that sets them aside (NOT_C_AGENTS of
        NOT_C_MODELS): name -> their verdicts by agent."""
        out = {}
        for r in self.store.all("SELECT name, meta FROM functions WHERE project_id=? AND status='open' "
                                "AND (size IS NULL OR size > 0) "
                                "AND json_extract(meta, '$.not_c') IS NOT NULL", proj["id"]):
            out[r["name"]] = _loads(r["meta"], {}).get("not_c")  # J19: parse guard (a corrupt meta counts no verdict)
        return out

    def _tell_user_verdicts_wait(self, proj, waiting: dict[str, dict]) -> None:
        """Tell the user (a notification, once per function) that agents have nothing left but functions they said no
        C makes, which wait for the user's Set aside or another model's agreement. Agents of one model never reach
        NOT_C_MODELS, and two such agents claimed an x86 demo's last function, a hand-written float-to-int helper, a
        dozen times between them, each time writing the same note."""
        with self.store.tx() as db:
            # J55: the unoptimized function rides once (98th patch) - the tell asked its "already
            # told?" question one LIKE scan per waiting function; the not_c row count is small but
            # every claim on a stuck board paid this, and the one query reads it exactly as well
            told = {r["detail"].split(":", 1)[0] for r in db.execute(
                "SELECT detail FROM events WHERE project_id=? AND kind='not_c' AND detail LIKE ?",
                (proj["id"], "%: waiting for you%")).fetchall()}
            for name, said in waiting.items():
                if name in told:
                    continue
                models = sorted({v.get("model", "?") for v in said.values()})
                self._event(db, proj["id"], None, "not_c",
                            f"{name}: waiting for you. {len(said)} agent{'s' * (len(said) != 1)} "
                            f"({', '.join(models)}) found no C makes it and nothing else is left: set it aside in its "
                            f"panel, or let an agent of another model look")

    def _front_cached(self, proj, db) -> list[int]:  # J36 (the front stays set): the ranked ids a
        """claim's queue order reads, built once per config and materialized only when it changed.

        J23 measured the front's own build at 185-308 ms and its temp-table refill at ~65 ms on a
        live-sized board, and every automatic claim paid both — while the front depends only on the
        project's own config (the open suggestions and in-flight checks, ranked by age), which changes
        only when somebody files, settles or applies one. Keyed by the config's exact text: any change
        at all rebuilds. The temp table stays per-connection; a hit validates what it holds by the count
        and the first-ranked id (a function id belongs to one project, so another project's front can
        never satisfy both), and a fresh connection re-materializes the cached ids without rebuilding."""
        text = proj["config"] or ""
        hit = self._front_cache.get(proj["id"])
        if hit is not None and hit[0] == text:
            rows = hit[1]
            db.execute("CREATE TEMP TABLE IF NOT EXISTS front_rank (value INTEGER PRIMARY KEY, key INTEGER)")
            held = db.execute("SELECT COUNT(*) AS c, "  # what the connection holds, one look
                              "(SELECT value FROM front_rank WHERE key = 0) AS first "
                              "FROM front_rank").fetchone()
            if held["c"] == len(rows) and (not rows or held["first"] == rows[0]):
                return rows  # the front stands set: neither rebuild nor refill, the claim reads on
            db.execute("DELETE FROM front_rank")  # a fresh connection: the ids are cached, the table is not
            db.executemany("INSERT INTO front_rank (value, key) VALUES (?, ?)",
                           ((fid, i) for i, fid in enumerate(rows)))
            return rows
        rows = self._front_ids(proj, db)  # the config itself changed: the honest rebuild (J10's order)
        self._front_cache[proj["id"]] = (text, rows)
        db.execute("CREATE TEMP TABLE IF NOT EXISTS front_rank (value INTEGER PRIMARY KEY, key INTEGER)")
        db.execute("DELETE FROM front_rank")
        db.executemany("INSERT INTO front_rank (value, key) VALUES (?, ?)",
                       ((fid, i) for i, fid in enumerate(rows)))
        return rows

    def _front_ids(self, proj, db) -> list[int]:
        """The ids the claim queue hands out first (J7), ranked by the board's own age (J10): the functions
        named by open suggestions — the function suggest() filed the suggestion under, the function names
        inside its text, and the functions inside its suggested ranges — and the functions an in-flight
        range check still weighs (its spans' functions, its origin, and the neighbour tasks it starred).
        Suggestions are leads the fleet itself collected and a check cannot settle until its neighbours'
        evidence exists, yet the queue they queue into ordered by strategy left them anywhere in the
        thousands: an open suggestion rode the project page until the user happened to look, and workers
        read past the very functions that would settle the board. This opens the settings the app keeps
        them in once per automatic claim, one bounded read, and hands the board to the fleet. J10 ranks
        them: the lead filed earliest hands out first (a row without its age is older than every row that
        has one, so the years-old backlog rows front everything), because a board that hands out its
        newest first burns its own head and grows a tail — the 200-check backlogs were exactly that tail."""
        cfg = json.loads(proj["config"] or "{}")
        rank: dict[int, float] = {}
        names: dict[str, float] = {}
        spans: list[tuple[int, int, float]] = []
        vrams: dict[int, float] = {}
        merged: dict[tuple, float] = {}  # J23: identical spans fold to their earliest age (twin checks file twins)
        for s in cfg.get("suggestions") or []:
            if s.get("status") != "open":
                continue
            t = s.get("t") or 0.0
            if s.get("function"):
                names[s["function"]] = min(names.get(s["function"], t), t)
            for tok in re.findall(TOKEN_RE, s.get("text") or ""):
                names[tok] = min(names.get(tok, t), t)
            for a, b in (sp for sp in s.get("ranges") or [] if len(sp) == 2):
                merged[(a, b)] = min(merged.get((a, b), t), t)
        for c in cfg.get("range_checks") or []:
            if c.get("status") not in ("checking", "waiting"):
                continue
            t = c.get("t") or 0.0
            for a, b in (sp for sp in c.get("spans") or [] if len(sp) == 2):
                merged[(a, b)] = min(merged.get((a, b), t), t)
            if c.get("origin") is not None:
                vrams[c["origin"]] = min(vrams.get(c["origin"], t), t)
            for v in c.get("tasks") or []:
                vrams[v] = min(vrams.get(v, t), t)
        spans = [(a, b, st) for (a, b), st in sorted(merged.items())]
        conds, args = [], []
        named = sorted(names)
        if named:
            conds.append(f'f.name IN ({",".join("?" * len(named))})')  # J33: the f-string gathers the pieces
            args += named
        if spans:
            conds.append("f.vram IS NOT NULL AND (" +
                         " OR ".join("(f.vram >= ? AND f.vram < ?)" for _ in spans) + ")")
            for a, b, _t in spans:
                args += [a, b]
        taskv = sorted(vrams)
        if taskv:
            conds.append(f'f.vram IN ({",".join("?" * len(taskv))})')  # J33: the f-string gathers the pieces
            args += taskv
        if not conds:
            return []
        rows = db.execute("SELECT f.id, f.name, f.vram FROM functions f WHERE f.project_id=? AND ("
                          + " OR ".join(conds) + ")", (proj["id"], *args)).fetchall()
        for r in rows:
            t = names.get(r["name"], math.inf)   # every way this function is fronted, earliest first
            if r["vram"] is not None:
                for a, b, st in spans:
                    if a <= r["vram"] < b:
                        t = min(t, st)
                t = min(t, vrams.get(r["vram"], math.inf))
            rank[r["id"]] = t
        return [fid for fid, _t in sorted(rank.items(), key=lambda kv: (kv[1], kv[0]))]

    def claim_row(self, agent: Agent, project: str | None = None, function: str | None = None,
                  strategy: str = "easiest"):
        """Claim (or renew) a function and return its row, or None when nothing is left."""
        proj = self._project(project) if (project or not function) else None
        if not function:  # the owner's order wins over the agent's, but a function asked for by name still comes
            order = _loads(proj["config"], {}).get("claim_order") or ""  # J19: parse guard (a corrupt config claims in the default order)
            strategy = order if order in CLAIM_ORDERS else strategy
        if strategy not in STRATEGIES:
            raise NetworkError(f"strategy must be one of {', '.join(STRATEGIES)}")
        now = time.time()
        with self.store.tx() as db:  # its own transaction: a claim by name of the set-aside function still drops it
            self._drop_dead_claims(db, agent.id)  # #283: a function set aside while it held it isn't a hold
        with self.store.tx() as db:
            self._expire_claims(db)
            held = db.execute("SELECT f.* FROM claims c JOIN functions f ON f.id=c.function_id WHERE c.agent_id=?",
                              (agent.id,)).fetchone()
            if held is not None and held["size"] is not None and held["size"] <= 0:
                # #297: a claim from before the fix on a function a split gave no bytes must not keep the agent
                # stuck on it; let it go and choose another below (or say so when it asks for this one by name).
                db.execute("DELETE FROM claims WHERE function_id=?", (held["id"],))
                held = None
            if held is not None:
                if function and held["id"] != self._function(function, proj["slug"] if proj else None)["id"]:
                    want = self._function(function, proj["slug"] if proj else None)["name"]
                    raise NetworkError(f"you already hold {held['name']}; match it or release_function it first (if "
                                       f"{held['name']} needs {want} done first, release_function with "
                                       f"needs=\"{want}\": that records it and hands you {want})")
                fn = held
                db.execute("UPDATE claims SET expires_at=? WHERE function_id=?", (now + self.claim_ttl, fn["id"]))
            elif function:
                fn = self._function(function, proj["slug"] if proj else None)
                if fn["status"] == "matched":
                    raise NetworkError(f"{fn['name']} is already matched; use get_function to read its source")
                if fn["status"] == "asm":
                    raise NetworkError(f"{fn['name']} is set aside ({set_aside(fn)['set_aside']}): claim another")
                if fn["size"] is not None and fn["size"] <= 0:
                    # #297: nothing to compile or judge. An old split created these; never hand one to an agent.
                    raise NetworkError(f"{fn['name']} has no bytes to decompile (its size is 0): the split gave it "
                                       "no code. Claim another function; the project owner can set it aside or "
                                       "reimport the game.")
                other = db.execute("SELECT agent_id, expires_at FROM claims WHERE function_id=?", (fn["id"],)).fetchone()
                if other is not None:
                    holder = self._agent_name(other["agent_id"])
                    if holder in MACHINE_AGENTS:  # J22: a machine agent's hold is a running search, never a worker's ownership to wait on politely
                        raise NetworkError(f"{fn['name']} is held by the {holder} (a decompdecomp machine agent, "
                                           f"not a fleet worker): the app's own search is working it and can match "
                                           f"it while you wait — claim another from the queue; re-claim this one "
                                           f"when its lease ends ({int(other['expires_at'] - now) // 60} min)")
                    raise NetworkError(f"{fn['name']} is claimed by {holder} "
                                       f"for another {int(other['expires_at'] - now) // 60} min")
                db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn["id"], agent.id, now, now + self.claim_ttl))
                self._event(db, fn["project_id"], agent.id, "claim", fn["name"])
            else:
                route = self._route(db, proj["id"], agent, now)
                family = model_family(agent.name)
                kin = [r["id"] for r in db.execute("SELECT id, name FROM agents") if model_family(r["name"]) == family]
                tried = db.execute("SELECT SUM(status = 'matched') AS won, SUM(status = 'matched' OR attempts > 0) "
                                   "AS tried FROM functions WHERE project_id=? AND status != 'asm'", (proj["id"],)).fetchone()
                overall = (tried["won"] or 0) / tried["tried"] if tried["tried"] else 0.5
                # not what this agent released lately (see SELF_RELEASE_WINDOW), nor what it said no C makes (its
                # verdict is counted: the same agent again only says it again); what it released before that last
                # functions waiting for another to match come last (WAITING); the ones they wait for, and those whose
                # wait is over, first (after what the release rules put back, before model routing's escalations);
                # between the release rules and the escalations sit the project's own leads (J7's front: the open
                # suggestions and the in-flight range checks, the functions nobody else will settle the board on),
                # and J10 ranks them by the board's own age: the key of their id in the ranked front array,
                # so the oldest lead hands out first and the backlog burns from its tail;
                # and never one parked behind a wall (mark_wall's): the queue hands free work, a walled function
                # comes by name — the finisher carrying its unlock claims it, nobody re-hands a lost cause
                # J23: the front rides an indexed temp table, not a json_each array. json_each has no index: the
                # old array-key rank term (COALESCE over the :front array's own key) re-scanned the whole
                # ranked array for every candidate row, and on a live-sized board (thousands of fronted ids,
                # tens of thousands of open rows) that product measured at 38 s per automatic claim (49k open
                # rows x 7.4k fronted ids on the loopback bench); the same ranked set as a temp table probes
                # in place, and the whole claim runs in milliseconds. The table is TEMP: per connection,
                # refilled under the claim's own transaction, invisible to every other reader.
                self._front_cached(proj, db)  # J36: the front stays set (the temp table it fills is what the
                # query below probes); the ranked ids,
                # oldest lead first (J10's order, J23's table), materialized once per config
                # J23: the ranked ids, oldest lead first (J10's order) — the marker the cache
                # ride keeps where it moved: the cache only builds once, the ranking is still
                # instead of re-built and re-filled by every claim in the fleet's burst
                query = (
                    f"""SELECT f.* FROM functions f LEFT JOIN {_REGION} r ON r.region = f.vram / {REGION_BYTES}
                        WHERE f.project_id=:pid AND f.status='open' AND (f.size IS NULL OR f.size > 0)
                        AND (:weak = 0 OR f.abandons < :escalate)
                        AND f.id NOT IN (SELECT function_id FROM claims)
                        AND f.id NOT IN (SELECT function_id FROM facts WHERE key='wall')
                        AND f.name NOT IN (SELECT detail FROM events WHERE project_id=:pid AND agent_id=:agent
                                           AND kind='release' AND created_at > :mine)
                        AND json_extract(f.meta, '$.not_c.' || json_quote(:name)) IS NULL
                        ORDER BY f.id IN ({WAITING}),
                                 f.name IN (SELECT detail FROM events WHERE project_id=:pid AND agent_id=:agent
                                            AND kind='release'),
                                 f.name IN (SELECT detail FROM events WHERE project_id=:pid AND kind='release'
                                            AND agent_id IN (SELECT value FROM json_each(:kin)) AND created_at >
                                            COALESCE((SELECT MAX(created_at) FROM events WHERE project_id=:pid
                                                      AND kind IN ('context', 'compiler')), 0)),
                                 f.name IN (SELECT detail FROM events WHERE project_id=:pid AND kind='release'
                                            AND created_at > :cooled),
                                 COALESCE((SELECT key FROM front_rank WHERE value = f.id),
                                          1000000000) ASC,
                                 f.id IN ({READY}) DESC, f.id IN ({WANTED}) DESC,
                                 :strong AND f.abandons >= :escalate DESC, {STRATEGIES[strategy]} LIMIT 1""")
                escalate = self._escalation(db, proj["id"]) if route else ESCALATE_AFTER
                args = {"pid": proj["id"], "agent": agent.id, "name": agent.name, "kin": json.dumps(kin),
                        "cooled": now - RELEASE_COOLDOWN,
                        "overall": overall, "escalate": escalate, "weak": route == "weak", "strong": route == "strong",
                        "mine": self._own_release_cutoff(db, agent.id, now)}
                fn = db.execute(query, args).fetchone()
                if fn is None and route == "weak":  # only what stronger models are for is left: better tried than idle
                    fn = db.execute(query, args | {"weak": False}).fetchone()
                if fn is None:
                    return None
                db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn["id"], agent.id, now, now + self.claim_ttl))
                self._event(db, fn["project_id"], agent.id, "claim", fn["name"])
            # a wait that's over has had its turn at the front once it's claimed
            db.execute("DELETE FROM waits WHERE function_id=? AND needs_id IN (SELECT id FROM functions "
                       "WHERE status='matched')", (fn["id"],))
        return fn

    @staticmethod
    def _escalation(db, project_id: int) -> int:
        """How many give-ups make an open function the strongest model's (model routing): ESCALATE_AFTER, until every
        open function has had that many; then more than the median open function has, so a weak model keeps the
        less tried half. On an Xbox game whose 1,146 open functions had all been given up on 5 or more times, the
        weak model fell back to the whole queue: 3,183 claims and $138 for 10 matches in a night, while the strong
        model matched 27 of its 138."""
        given_up = sorted(r[0] for r in db.execute("SELECT abandons FROM functions WHERE project_id=? AND "
                                                   "status='open' AND (size IS NULL OR size > 0)", (project_id,)))
        if not given_up or given_up[0] < ESCALATE_AFTER:
            return ESCALATE_AFTER
        return given_up[(len(given_up) - 1) // 2] + 1

    def _route(self, db, project_id: int, agent: Agent, now: float) -> str | None:
        """"weak" for a model at work in the project well behind the strongest one at work, "strong" for that one
        while a weak one works too (see ESCALATE_AFTER), None otherwise: no routing until both are told apart by
        ROUTE_MIN_CLAIMS claims each."""
        names = {r["id"]: r["name"] for r in db.execute("SELECT id, name FROM agents")}
        claims, won, busy = collections.Counter(), collections.Counter(), {model_of(agent.name)}
        for r in db.execute("SELECT agent_id, COUNT(*) AS n, MAX(created_at) AS last FROM events WHERE project_id=? "
                            "AND kind='claim' GROUP BY agent_id", (project_id,)):
            if names.get(r["agent_id"], MACHINE_AGENTS[0]) not in MACHINE_AGENTS:
                claims[model_of(names[r["agent_id"]])] += r["n"]
                if r["last"] > now - ROUTE_ACTIVE_SECONDS:
                    busy.add(model_of(names[r["agent_id"]]))
        for r in db.execute("SELECT matched_agent_id AS id, COUNT(*) AS n FROM functions WHERE project_id=? "
                            "AND status='matched' GROUP BY matched_agent_id", (project_id,)):
            if names.get(r["id"], MACHINE_AGENTS[0]) not in MACHINE_AGENTS:
                won[model_of(names[r["id"]])] += r["n"]
        overall = sum(won.values()) / sum(claims.values()) if sum(claims.values()) else 0.5
        share = {m: (won[m] + ROUTE_PRIOR * overall) / (claims[m] + ROUTE_PRIOR) for m in busy
                 if claims[m] >= ROUTE_MIN_CLAIMS}
        mine = model_of(agent.name)
        if mine not in share or len(share) < 2:
            return None
        best = max(share.values())
        if share[mine] < WEAK_SHARE * best:
            return "weak"
        weak = any(s < WEAK_SHARE * best for s in share.values())
        return "strong" if share[mine] == best and weak else None

    def release(self, agent: Agent, function: str, notes: str, project: str | None = None, not_c: bool = False) -> str:
        """An agent gives a function back: its claim ends, its notes stay for the next agent, and the function
        counts one more give-up (the claim order puts those later). `not_c`: the agent found no C makes its code
        (NOT_C_AGENTS)."""
        fn = self._function(function, project)
        if not_c and not notes.strip():
            raise NetworkError("say in notes why no C makes it: the next agents and the user read it")
        with self.store.tx() as db:
            row = db.execute("SELECT agent_id FROM claims WHERE function_id=?", (fn["id"],)).fetchone()
            if row is None or row["agent_id"] != agent.id:
                raise NetworkError(f"you don't hold a claim on {fn['name']}")
            db.execute("DELETE FROM claims WHERE function_id=?", (fn["id"],))
            db.execute("UPDATE functions SET abandons=abandons+1 WHERE id=?", (fn["id"],))
            if notes.strip():
                db.execute("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) VALUES(?,?,?,?,?)",
                           (fn["project_id"], fn["id"], agent.id, notes.strip(), time.time()))
            self._event(db, fn["project_id"], agent.id, "release", fn["name"])
            said = self._not_c(db, fn, agent, notes.strip()) if not_c else ""
        if self.fast:  # J14: the fast preset confirms the give-back in one line — the short form
            return (f"Released {fn['name']}; best attempt and notes saved.{said} "
                    f"claim_function() for a new one.")
        return (f"Released {fn['name']}. Your best attempt and notes are saved so the next agent starts "
                f"where you left off.{said} Call claim_function for a new one.")

    def _not_c(self, db, fn, agent: Agent, why: str) -> str:
        """An agent's verdict that no C makes fn's code; with NOT_C_AGENTS agents of NOT_C_MODELS models agreeing, fn
        is set aside (status asm). Returns what to tell the agent."""
        meta = _loads(db.execute("SELECT meta FROM functions WHERE id=?", (fn["id"],)).fetchone()["meta"], {})  # J19: parse guard (a corrupt meta starts its verbatim copy)
        said = meta.setdefault("not_c", {})
        said[agent.name] = {"model": model_of(agent.name), "why": why[:NOTE_CHARS], "t": time.time()}
        models = sorted({v["model"] for v in said.values()})
        if len(said) < NOT_C_AGENTS or len(models) < NOT_C_MODELS:
            db.execute("UPDATE functions SET meta=? WHERE id=?", (json.dumps(meta), fn["id"]))
            return (f" Your verdict that no C makes it is counted ({len(said)} of {NOT_C_AGENTS} agents, "
                    f"{len(models)} of {NOT_C_MODELS} models): it's set aside once enough agree.")
        meta["asm_code"] = f"{len(said)} agents ({', '.join(models)}) found no C makes it: {why}"
        db.execute("UPDATE functions SET status='asm', meta=? WHERE id=? AND status='open'", (json.dumps(meta), fn["id"]))
        self._event(db, fn["project_id"], agent.id, "not_c",
                    f"{fn['name']}: set aside, {len(said)} agents of {len(models)} models found no C makes it")
        return f" With yours, {len(said)} agents of {len(models)} models agree no C makes it: it's set aside now."

    def not_c_from_notes(self, slug: str) -> int:
        """Open functions agents' notes agree no C makes (NOT_C_NOTE: NOT_C_AGENTS agents of NOT_C_MODELS models) set
        aside as the verdict would: a project whose agents said so before release_function took a verdict (a DS game:
        26 functions, each confirmed by six agents in turn) gets them out of the way when it's checked again. Never a
        function the user gave back. Returns how many."""
        pid = self._project(slug)["id"]
        said: dict[int, dict] = collections.defaultdict(dict)
        # notes from before pieces were joined to a function were about a piece, not about it (decompdecomp's note
        # on a join says so): they don't count
        joined = {r["function_id"]: r["t"] for r in self.store.all(
            "SELECT n.function_id, MAX(n.created_at) AS t FROM notes n JOIN agents a ON a.id=n.agent_id WHERE "
            "n.project_id=? AND a.name='decompdecomp' AND n.text LIKE '%joined%' GROUP BY n.function_id", pid)}
        for r in self.store.all("SELECT n.function_id, n.text, n.created_at, a.name FROM notes n JOIN agents a "
                                "ON a.id=n.agent_id JOIN functions f ON f.id=n.function_id WHERE f.project_id=? AND "
                                "f.status='open' AND (f.meta IS NULL OR f.meta NOT LIKE '%\"reopened\"%') ORDER BY n.id",
                                pid):
            if r["name"] in ("you", "decompdecomp", *MACHINE_AGENTS) or r["created_at"] <= joined.get(r["function_id"], float("-inf")) \
                    or not NOT_C_NOTE.search(r["text"]) or FLAG_NOTE.search(r["text"]):
                continue
            said[r["function_id"]][r["name"]] = {"model": model_of(r["name"]), "why": r["text"][:NOTE_CHARS],
                                                 "t": r["created_at"], "from": "note"}
        n = 0
        # # J50: the wide laps ride light (93rd patch): the qualified verdicts read their rows in ONE pass
        # (name and meta together), not a probe-pair per function behind an
        # UPDATE each; the set-asides land in one ride
        judged = {r["id"]: r for r in self.store.all(
            f"SELECT id, name, meta FROM functions WHERE id IN ({','.join('?' * len(said))})",
            *said.keys())} if said else {}
        aside_rows = []
        with self.store.tx() as db:
            for fid, verdicts in said.items():
                models = sorted({v["model"] for v in verdicts.values()})
                if len(verdicts) < NOT_C_AGENTS or len(models) < NOT_C_MODELS:
                    continue
                row = judged.get(fid)
                if row is None:  # its note outlived it: nothing to set aside
                    continue
                meta = _loads(row["meta"], {})  # J19: parse guard (a corrupt meta releases nothing)
                why = max(verdicts.values(), key=lambda v: v["t"])["why"].split("\n")[0][:300]
                meta["not_c"] = {**meta.get("not_c", {}), **verdicts}
                meta["asm_code"] = f"{len(verdicts)} agents ({', '.join(models)}) said in their notes that no C makes it: {why}"
                aside_rows.append((json.dumps(meta), fid))
                self._event(db, pid, None, "not_c", f"{row['name']}: set aside, {len(verdicts)} agents of {len(models)} models "
                                                    "said in their notes that no C makes it")
                n += 1
            if aside_rows:
                db.executemany("UPDATE functions SET status='asm', meta=? WHERE id=? AND status='open'", aside_rows)
        # J51: the quiet majors speak up (94th patch): the notes' verdict says in the log how
        # much it set aside, not only in the rows it changed
        if n:
            log.info("verdicts: %d function(s) set aside from agents' notes (no C makes it)", n)
        return n

    def set_aside_by_you(self, function: str, project: str | None = None, why: str = "") -> None:
        """The user sets a function aside: no C makes it (hand-written assembly, a piece of another function). Their
        word needs no agents agreeing (theirs is the project); "Give it back to the agents" undoes it. Never
        "matched": only the judge says that."""
        fn = self._function(function, project)
        if fn["status"] != "open":
            raise NetworkError(f"{fn['name']} isn't open (it's {fn['status']}): only an open function can be set aside")
        why = why.strip() or "no C makes it"
        meta = {k: v for k, v in _loads(fn["meta"], {}).items() if k != "reopened"}  # J19: parse guard (a corrupt meta reads as none)
        meta["not_c"] = {**meta.get("not_c", {}), "you": {"model": "you", "why": why[:NOTE_CHARS], "t": time.time()}}
        meta["asm_code"] = f"you set it aside: {why}"
        with self.store.tx() as db:
            db.execute("DELETE FROM claims WHERE function_id=?", (fn["id"],))
            db.execute("UPDATE functions SET status='asm', meta=? WHERE id=? AND status='open'", (json.dumps(meta), fn["id"]))
            self._event(db, fn["project_id"], None, "not_c", f"{fn['name']}: set aside by you ({why[:120]})")

    def joined(self, function: str, project: str | None = None) -> None:
        """Pieces were joined to `function`: what set it aside (its shape, agents' verdicts) was about a piece of it,
        so it's open again, and the shape rules and notes written after the join (not_c_from_notes) decide anew. On a
        DS game an 8-byte piece agents agreed no C makes took seven more pieces, became a 276-byte function, and
        stayed set aside. Library code stays where the project put it (#52's set_aside)."""
        try:
            fn = self._function(function, project)
        except NetworkError:
            return  # J19: a join naming a function nobody knows is quietly ignored at the call site; the events feed names the join attempt below
        meta = _loads(fn["meta"], {})  # J19: parse guard (a corrupt meta reads as none)
        if fn["status"] != "asm" or meta.get("set_aside"):
            return
        meta = {k: v for k, v in meta.items() if k not in ("asm_code", "asm_twin", "not_c")}
        with self.store.tx() as db:
            db.execute("UPDATE functions SET status='open', meta=? WHERE id=? AND status='asm'", (json.dumps(meta), fn["id"]))
            self._event(db, fn["project_id"], None, "reopen", f"{fn['name']}: open again (pieces were joined to it)")

    def reopen(self, function: str, project: str | None = None) -> None:
        """The user gives a set-aside function back to the agents (they think C makes it after all): the agents'
        verdicts on it are forgotten, and no check sets it aside again."""
        fn = self._function(function, project)
        meta = {k: v for k, v in _loads(fn["meta"], {}).items() if k not in ("not_c", "asm_code", "asm_twin")}  # J19: parse guard (a corrupt meta clears nothing it doesn't have)
        with self.store.tx() as db:
            db.execute("UPDATE functions SET status='open', meta=? WHERE id=? AND status='asm'",
                       (json.dumps({**meta, "reopened": True}), fn["id"]))
            self._event(db, fn["project_id"], None, "reopen", f"{fn['name']}: open again (you gave it back to the agents)")

    def release_stopped(self, agent_ids, why: str) -> list[str]:
        """The claims of agents whose process is gone, released at once with a note (`why`), instead of holding their
        functions until CLAIM_TTL runs out: after an update or a restart of the app, every open function looked held
        by helpers that had died with it. Not counted as giving up. Each function freed gets a 'freed' event (one
        without a function when the agent held none), which ends the agent's run: what it released before no longer
        keeps it off those functions (SELF_RELEASE_WINDOW). Returns the functions released."""
        now, freed = time.time(), []
        with self.store.tx() as db:
            own = {r["id"] for r in db.execute(MACHINE_AGENT_IDS, MACHINE_AGENTS)}
            # # J50: the wide laps ride light (93rd patch): every gone agent's claims read in ONE join (their
            # ids named up front), the leases drop in one ride, the notes in one
            rows = db.execute("SELECT f.id, f.project_id, f.name, c.agent_id AS agent_id FROM claims c "
                              "JOIN functions f ON f.id=c.function_id WHERE c.agent_id IN "
                              f"({','.join('?' * len(agent_ids))})", tuple(agent_ids)).fetchall() if agent_ids else []
            freed_rows = collections.defaultdict(list)
            for r in rows:
                freed_rows[r["agent_id"]].append(r)
            if agent_ids:
                db.executemany("DELETE FROM claims WHERE agent_id=?", [(aid,) for aid in agent_ids])
                db.executemany("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) VALUES(?,?,?,?,?)",
                               [(r["project_id"], r["id"], aid, f"Released because its agent stopped ({why}); its "
                                 "attempts are kept.", now)
                                for aid in agent_ids for r in freed_rows[aid] if aid not in own])
            for aid in agent_ids:
                for r in freed_rows[aid]:  # decompdecomp's own tries leave no notes
                    self._event(db, r["project_id"], aid, "freed", r["name"])
                    freed.append(r["name"])
                if not freed_rows[aid]:
                    self._event(db, None, aid, "freed", "")
        # J51: the quiet majors speak up (94th patch): a gone agent's release names its counts
        # in the log, so a restart's silent un-holding is visible after the fact
        if freed:
            log.info("claims: released %d function(s) from %d gone agent(s) (%s): %s", len(freed),
                     len(agent_ids), why, ", ".join(sorted(set(freed))[:12]))
        return freed

    def release_local_claims(self, why: str) -> list[str]:
        """When the app starts: none of its own helpers (origin 'local') is running yet, so whatever they hold is left
        over from the last run. Agents that run elsewhere (a room's members, an agent using the MCP server) may still
        be working: theirs keep the CLAIM_TTL rule; so do the user's own claims and decompdecomp's workers'."""
        ids = [r["id"] for r in self.store.all("SELECT id FROM agents WHERE origin='local' AND name NOT IN "
                                               f"({', '.join('?' * (1 + len(MACHINE_AGENTS)))})",
                                               "you", *MACHINE_AGENTS)]
        return self.release_stopped(ids, why)

    def get_function(self, function: str, project: str | None = None, agent: Agent | None = None) -> str:  # J30: the house line lands again
        # J13: VIEW reads keep the whole target assembly even under the fast preset — a claim
        # hands out the first slice (FAST_ASM lines) and this is the one call that shows it all.
        """A function's brief for viewing: the whole assembly, even under the fast preset"""
        return self._brief(self._function(function, project), agent, header="VIEW", full=True)

    def _brief(self, fn, agent: Agent | None, header: str, full: bool = False) -> str:  # J31: the lane line lands
        """A function's brief for an agent: project, context version, compiler and range, the honest state around it."""
        proj = self.store.one("SELECT * FROM projects WHERE id=?", fn["project_id"])
        ctx = self._context(proj["id"], fn["unit"])
        claim = self.store.one("SELECT * FROM claims WHERE function_id=?", fn["id"])
        # a project whose first header row isn't there yet (an import that hasn't made one) still briefs: the line
        # says so instead of raising on a missing row, which reached the chat as a bare TypeError
        context_line = (f"context.h v{ctx['version']} ({len(ctx['header'].splitlines())} lines)" if ctx
                        else "context.h: none yet (get_context makes the first one)")
        lines = [f"## {header}: {proj['slug']}/{fn['name']}",
                 f"size {fn['size']} bytes, {fn['n_insns']} instructions, arch {proj['arch']}, {context_line}"]
        cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config still names the range's own compiler)
        try:
            own = compiler_for(cfg, fn["vram"])
        except (KeyError, TypeError):  # a project with no compiler set: the briefs say so instead of raising
            own = None
        if own is not None and own is not cfg.get("compiler"):  # a range built by another compiler than the game's
            lines.append(f"compiled with {own['toolchain']} {' '.join(own['flags'])}: this address range's compiler, "
                         f"not the project's")
        if claim:
            who = "you" if agent and claim["agent_id"] == agent.id else self._agent_name(claim["agent_id"])
            lines.append(f"claimed by {who}, lease expires in {int(claim['expires_at'] - time.time()) // 60} min "
                         f"(each compile_and_diff renews it)")
            if who in MACHINE_AGENTS:  # J22: the machine lane speaks — a search owns this lease, not a worker
                lines.append(f"  the {who} is one of decompdecomp's own machine agents: its bounded search can land "
                             f"a match while it holds this lease (a machine claim never means the fleet gave up "
                             f"on the function) — take other work from the queue, and history() shows what the "
                             f"search changed once its claim ends")
            if fn["status"] != "matched":       # U6: the claim predates a judge change, its scores are leads
                moved = self.store.one(
                    "SELECT detail, created_at FROM events WHERE project_id=? AND kind='compiler' "
                    "AND created_at > ? ORDER BY id DESC", proj["id"], claim["claimed_at"] or 0)
                if moved is not None:
                    detail = _fast_marker(moved["detail"]) if self.fast else moved["detail"]  # J14:
                    if self.fast:  # the fast preset folds the marker's tail — the ❗ and the
                        lines.append(f"❗ the judge changed since this was claimed ({_ago(moved['created_at'])}): "  # call that
                                     f"{detail} (judge_info re-anchors)")  # anchors stay
                    else:
                        lines.append(f"❗ the judge changed since this was claimed ({_ago(moved['created_at'])}): "
                                     f"{detail} — scores earned before it are leads, not verdicts; "
                                     "judge_info re-anchors before spelling-hunting")
        if twin := self.twin_line(fn):
            lines += ["", twin]
        if fn["status"] != "matched" and (lead := self.suggestion_lines(fn, proj)):
            lines += ["", *lead]
        if fn["status"] != "matched":  # J12: the waits ride with the board lines, not buried after the
            lines += self.dependency_brief(fn)    # assembly dump (the churn evidence: last block, first miss)
        if fn["status"] != "matched" and (wall := self.wall_line(fn)):
            lines += ["", wall]
        if fn["status"] != "matched":
            lines += self._state_block(fn, proj)  # W4: one claim carries what the function already knows
        if fn["status"] != "matched" and (park := self.park_warning(fn)):  # W7: the registry gap says itself at the read
            lines += ["", park]
        if fn["status"] != "matched":
            lines.append(move_on_brief(fn))
            lines += tried_brief(fn)
        if fn["status"] == "matched":
            matched_by = self._agent_name(fn["matched_agent_id"])
            if matched_by in MACHINE_AGENTS:  # J22: a machine search's match is evidence, not a worker's lesson
                lines += [f"MATCHED by the {matched_by} (a machine agent's search found this: read its source as "
                           f"machine output — the shape is real evidence, its spellings earned no worker lesson) "
                           f"{_ago(fn['matched_at'])}:", "```c", fn["matched_source"].strip(), "```"]
            else:
                lines += [f"MATCHED by {matched_by} {_ago(fn['matched_at'])}:",
                          "```c", fn["matched_source"].strip(), "```"]
        asm = scoring.compact_asm(self._asm_text(fn, proj))
        if self.fast and not full:  # J13: a stateless chat's claim answer carries the first
            rows = asm.splitlines()  # slice and one pointer, not the whole dump — get_function
            if len(rows) > FAST_ASM:  # prints the full body when the worker truly needs it all
                lines += ["", "### Target assembly", "```asm", *rows[:FAST_ASM], "```",
                          f"(+{len(rows) - FAST_ASM} more instruction line(s): the fast preset cuts the "
                          f"dump here — get_function(\"{fn['name']}\") prints the whole body)"]
            else:
                lines += ["", "### Target assembly", "```asm", asm, "```"]
        else:
            lines += ["", "### Target assembly", "```asm", asm, "```"]
        lines += self._extra_brief(fn, proj)
        if fn["status"] != "matched":
            if fn["best_source"]:
                best_by = self._agent_name(fn["best_agent_id"])
                if best_by in MACHINE_AGENTS:  # J22: the deep permuter's best is shape evidence, not spelling law
                    head = (f"### Best attempt so far: score {fn['best_score']} by the {best_by} (a machine "
                            f"search's best — the shape is real, its spellings earned no worker lesson; "
                            f"judge_info before trusting its lane) ({fn['attempts']} attempts total) — "
                            f"start from this")
                else:
                    head = (f"### Best attempt so far: score {fn['best_score']} by "
                            f"{best_by} ({fn['attempts']} attempts total) — "
                            f"start from this")
                src = fn["best_source"].strip()
                crows = src.splitlines()
                if self.fast and not full and len(crows) > FAST_ASM:  # J14: the best attempt is a
                    lines += ["", head, "```c", *crows[:FAST_ASM], "```",  # chat seat's biggest
                              f"(+{len(crows) - FAST_ASM} more line(s): the fast preset cuts the draft "  # block; the
                              f"here — get_function(\"{fn['name']}\") prints it whole)"]  # asm slice's law
                else:
                    lines += ["", head, "```c", src, "```"]
            elif fn["seed"]:
                lines += ["", "### Machine draft (m2c): its control flow and arithmetic are usually right, its types "
                              "and names usually wrong. Start from it and fix those", "```c", fn["seed"].strip(), "```"]
        notes = self.notes_for_brief(fn)
        if notes:
            lines += ["", "### Notes from previous agents on this function", *notes]
        if fn["unit"] and fn["unit"] in self._unit_contexts(proj["id"]):
            lines.insert(2, f"source unit {fn['unit']}: call get_context with function=\"{fn['name']}\" for its header")
        if header == "CLAIMED":
            lines += ["", self._next_step(proj, ctx)]
        return "\n".join(lines)

    def suggestion_lines(self, fn, proj) -> list[str]:
        """The claim answer's board lines (J7): the open suggestions that name this function and the in-flight
        range checks that still weigh it, so a lead the fleet filed itself rides the claim and not only the
        project page and judge_info. A suggestion that names the function means the queue sent the worker here
        on purpose (its text is the evidence to work first); a range check reads every attempt and try_compiler
        result on the functions in its span as evidence either way, and its starred task functions carry a note
        saying what to test. Silence when no open suggestion names it and no check weighs it: lines that show on
        every claim are lines nobody reads."""
        cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config weighs an empty list)
        vram = fn["vram"]
        out = []
        for s in cfg.get("suggestions") or []:
            if s.get("status") != "open":
                continue
            named = fn["name"] == s.get("function") or \
                fn["name"] in _RE19_FINDALL_6.findall( s.get("text") or "")
            inside = vram is not None and any(a <= vram < b for a, b in s.get("ranges") or [])
            if not (named or inside):
                continue
            short = (s["toolchain"] + (f" {' '.join(s['flags'])}" if s.get("flags") else "")) \
                if s.get("toolchain") else "setup"
            where = "".join(f" 0x{a:X}-0x{b:X}" for a, b in s.get("ranges") or [])
            t = _clip(" ".join((s.get("text") or "").split()), 150)  # J17: never cuts a word in half
            out.append(f"🎯 open suggestion #{s['id']} ({short}{where})"
                       + (f", filed {_ago(s['t'])}" if s.get("t") else "")  # J10: how long it has waited
                       + f", names this function, and the claim queue "
                       f"hands its functions out first - work its lead before spelling-hunting: {t} "
                       f"(decisions() shows the board)")
        for c in cfg.get("range_checks") or []:
            if c.get("status") not in ("checking", "waiting"):
                continue
            spanned = vram is not None and any(a <= vram < b for a, b in c.get("spans") or [])
            starred = vram is not None and vram in (c.get("tasks") or [])
            if not (spanned or starred):
                continue
            short = c["toolchain"] + (f" {' '.join(c['flags'])}" if c.get("flags") else "")
            n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
            if starred:
                out.append(f"🎯 range check #{c['id']} starred this function as its next test"
                           + (f", weighing since {_ago(c['t'])}" if c.get("t") else "")  # J10: its age
                           + (f" ({n} verdict(s) banked)" if n else "")
                           + ", match it as usual, "
                           f"then try_compiler with {short} as its range-check note says: matching with either "
                           f"compiler settles the check")
            else:
                out.append(f"🎯 range check #{c['id']} ({short})"
                           + (f", weighing since {_ago(c['t'])}" if c.get("t") else "")
                           + (f" ({n} verdict(s) banked)" if n else "")
                           + ", is still weighing this range, and every "
                           f"compile_and_diff here is its evidence - a match with {short} confirms it, a match "
                           f"with the project's own compiler only refutes it; judge_info says more")
        return out

    def _state_block(self, fn, proj) -> list[str]:
        """The function's compact state, so one claim (or one get_function) carries what it already knows about
        itself: the recipe:* bank's hints read where the target is read (the finisher's spelling menu), a pointer
        to the project's protocol:* law blocks (their text stays facts()'s read), and the attempt ledger's count.
        The judge headers it: judge_tail's attribution one-liner leads the block (the judge that scores this
        function right now, not the one history happened to be), and the function's judge-changed marker rides
        as its warning line. Attribution proved volatile in the field — a resubmit of a banked best scored 1838
        against its recorded 1558, another 4805 against 3595, both pure judge drift hunted as regressions — so
        a block that banks scores never lets them pass for verdicts without naming the judge that scores now.
        Walls and twins already ride the brief; silence for a fresh function with nothing banked and no marker."""
        recipes = self.store.all(
            "SELECT key, value FROM facts WHERE function_id=? AND key LIKE 'recipe:%' ORDER BY key", fn["id"])
        laws = self.store.one("SELECT COUNT(*) AS n FROM project_facts WHERE project_id=? "
                              "AND key LIKE 'protocol:%'", proj["id"])["n"]
        att = fn["attempts"] or 0
        stale = self.store.one("SELECT value FROM facts WHERE function_id=? AND key='judge-changed'", fn["id"])
        if not recipes and not laws and not att and stale is None:
            return []  # a fresh function of a project without laws: nothing to save a round trip on
        out = ["", "### What this function already knows"]
        judge = self.judge_tail(fn)
        if judge:                          # J6: the block's own header — the judge that scores it right now
            out.append(f"- {judge}")
        if att or recipes:               # something function-specific: the ledger line leads
            if fn["best_source"]:
                state = f"- {att} attempts recorded (its best sits below)"
            else:
                state = f"- {att} attempts recorded (none banked a best yet: a first spelling that " \
                        "scores moves the funnel)"
            out.append(state)
        out += [f"- {r['key']}: {r['value']}" for r in recipes]
        if laws:
            out.append(f"- protocol: this project carries {laws} law block(s) (protocol:* lessons): facts() "
                       "shows them - a claim's first read")
        if stale is not None:             # the marker the drift-hunt answer teaches, riding where the scores ride
            out.append(f"❗ {stale['value']} - treat every banked score on it as a lead until a compile "
                       "under the new judge re-verifies it")
        out.append("")
        return out

    def notes_for_brief(self, fn, best_text: str = "", show: int | None = None, when: bool = True) -> list[str]:
        """A function's notes for its brief (brief_notes), with when its best score was first reached."""
        rows = self.store.all("SELECT n.text, n.created_at, a.name FROM notes n LEFT JOIN agents a ON a.id=n.agent_id "
                              f"WHERE n.function_id=? ORDER BY n.id DESC LIMIT {BRIEF_NOTES * 8}", fn["id"])
        best_at = None
        if fn["status"] != "matched" and fn["best_score"] is not None:
            row = self.store.one("SELECT MIN(created_at) AS t FROM attempts WHERE function_id=? AND score=?",
                                 fn["id"], fn["best_score"])
            best_at = row["t"] if row else None
        return brief_notes(rows, fn, best_at, best_text, show, when)

    def _next_step(self, proj, ctx) -> str:
        """The brief's last line for the agent that claimed the function."""
        return ("Next: read context.h with get_context, write C for this function, and iterate with "
                "compile_and_diff until score is 0. Submit only the function body (plus any helper "
                "declarations); context.h is included automatically.")

    # --------------------------------------------------------- compile & diff

    def compile_and_diff(self, agent: Agent, function: str, source: str, project: str | None = None) -> str:  # J30: the house line lands again
        """An attempt's answering text: compile, judge, say"""
        return self.attempt(agent, function, source, project)["text"]

    def attempt(self, agent: Agent, function: str, source: str, project: str | None = None) -> dict:
        """compile_and_diff's half that the engine composes on (its batch path iterates this), with the wall warning
        turned into a prefix: a scored compile spent on a walled function carries the wall's text with it, so no
        agent has to remember which functions the fleet wrote off. A scored compile that didn't match also names
        the judge that scored it (the attribution's; agents keep confusing try_compiler's comparisons with it) and
        clears the function's judge-changed marker: the compile WAS the re-verification that marker asked for.
        A verbatim repeat (W9: from memory or from the ledger) carries the same prefix wrongly worded were it
        not adjusted - a repeat spends nothing on a walled function, and its prefix says so."""
        res = self._judged_attempt(agent, function, source, project)
        if res["score"] is not None and not res["matched"]:
            fn = self._function(function, project)
            if fn["status"] != "matched":  # (scratch compiles of matched ones don't clear markers)
                with self.store.tx() as db:
                    db.execute("DELETE FROM facts WHERE function_id=? AND key='judge-changed'", (fn["id"],))
            tail = self.judge_tail(fn)
            if wall := self.wall_line(fn):
                spent = ("nothing spent: a verbatim repeat of a walled function" if res.get("repeat")
                         else "scored compile spent on a walled function")
                prefix = f"{wall}\n({spent}) "
                text = prefix + res["text"] + (f"\n{tail}" if tail else "")
            else:
                text = res["text"] + (f"\n{tail}" if tail else "")
            if tail or wall:
                res = {**res, "text": text}
        return res

    def judge_tail(self, fn) -> str:
        """One line naming the judge that just scored this function: the attribution's toolchain and flags, and
        where it comes from. Empty when an attribution can't be named (no compiler configured or vram unknown)."""
        row = self.store.one("SELECT p.config AS config FROM projects p WHERE p.id=?", fn["project_id"])
        if row is None:
            return ""
        try:
            cfg = _parsed_config(row["config"])  # J57: the batch pays once (100th patch): the tail reads the banked parse
            own = compiler_for(cfg, fn["vram"])
            ranges = cfg.get("compiler_ranges") or []
            where = ("its applied range" if any(r["start"] <= fn["vram"] < r["end"] for r in ranges
                                                if fn["vram"] is not None) else "the project's default attribution")
            return (f"judged with {own['toolchain']} {' '.join(own['flags'])} ({where}: try_compiler only compares, "
                    f"suggest(compiler=...) is how that judge changes; judge_info explains it in full)")
        except Exception:  # J19: the silent retreat now names itself in the log (the tail itself stays empty)
            log.exception("judge_tail: the attribution could not be named")
            return ""

    def _judged_attempt(self, agent: Agent, function: str, source: str, project: str | None = None) -> dict:
        """Compile, score and record one attempt. Returns {"text", "score", "matched"} (score None: didn't compile)."""
        fn = self._function(function, project)
        proj = self.store.one("SELECT * FROM projects WHERE id=?", fn["project_id"])
        now = time.time()

        # Claim bookkeeping first: you can't score (or get credit) on someone else's function.
        with self.store.tx() as db:
            self._expire_claims(db)
            claim = db.execute("SELECT agent_id FROM claims WHERE function_id=?", (fn["id"],)).fetchone()
            scratch = fn["status"] == "matched"
            if not scratch:
                if claim is None:
                    # #283: a claim left on a set-aside function isn't a hold (a polishing claim on a matched one is)
                    self._drop_dead_claims(db, agent.id, ("open", "matched"))
                    held = db.execute("SELECT f.name AS name, c.claimed_at AS claimed FROM claims c "
                                      "JOIN functions f ON f.id=c.function_id WHERE c.agent_id=?", (agent.id,)).fetchall()
                    if held:
                        said = ", ".join(f"{r['name']} (claimed {int((now - (r['claimed'] or now)) / 60)} min ago)"
                                         for r in held)
                        raise NetworkError(f"your claim is on {said}: work on that one, or release_function it "
                                           "(with notes) first; claim_function with no function named returns the "
                                           "claim you hold with its brief, so the refusal needs no diagnosing")
                    db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn["id"], agent.id, now, now + self.claim_ttl))
                    self._event(db, fn["project_id"], agent.id, "claim", fn["name"])
                elif claim["agent_id"] != agent.id:
                    raise NetworkError(f"{fn['name']} is claimed by {self._agent_name(claim['agent_id'])}")
                else:
                    db.execute("UPDATE claims SET expires_at=? WHERE function_id=?", (now + self.claim_ttl, fn["id"]))

        ctx = self._context(proj["id"], fn["unit"])
        key = self.compile_key(fn, ctx["header"], str(ctx["version"]), proj["config"] or "", source)
        if not scratch and (again := self.repeat_of(key, agent, fn)) is not None:
            return again
        if not scratch and (ledger := self.ledger_repeat_of(agent, fn, ctx, source)) is not None:
            return ledger
        result = self._compile(proj, ctx["header"], source, fn)

        if not result.ok:
            self._record(fn, agent, None, source, ctx["version"])
            text = f"❌ COMPILE ERROR (context v{ctx['version']})\n{result.log.strip()}"
            self.remember_compile(key, agent, fn, text, None)
            # it counts against the move-on number and the claim's compile limit, so it says where it stands too
            # (#286); repeat_of adds it to the remembered text the same way
            return {"text": text + self.stall_note(fn["id"], agent.id), "score": None, "matched": False}

        cand, verdict, problems = self._evaluate(fn, proj, result.obj)
        # J1 (the jumptable truth): data the judge could not read back rides separately from problems —
        # nothing the agent's code got wrong, so it never prints under "when linking your code", and it
        # speaks only on a match, where its words decide whether "byte-identical" is proven on them.
        unverified = [p[len("unverified "):] for p in problems if p.startswith("unverified ")]
        problems = [p for p in problems if not p.startswith("unverified ")]
        if cand is None:
            self._record(fn, agent, None, source, ctx["version"])
            text = (f"❌ Compiled, but the object has no function named `{fn['name']}`. "
                    f"Define it with exactly that name (non-static).")
            self.remember_compile(key, agent, fn, text, None)
            return {"text": text + self.stall_note(fn["id"], agent.id), "score": None, "matched": False}
        d = scoring.diff(self._target_obj(fn, proj), cand)
        if verdict is not None:
            d = scoring.DiffResult(0 if verdict else max(1, d.score), d.max_score, d.rows, verdict)
        matched_now = d.bytes_match and not scratch
        last = self.store.one("SELECT score FROM attempts WHERE function_id=? AND agent_id=? AND score IS NOT NULL "
                              "ORDER BY id DESC LIMIT 1", fn["id"], agent.id)
        self._record(fn, agent, d.score, source, ctx["version"], matched=matched_now)
        self.keep_diff(agent.id, fn["id"], d.rows)

        if scratch:
            head = f"(scratch — {fn['name']} was already matched) score {d.score}"
        elif d.bytes_match:
            truth = ""
            if unverified:
                jtbls = [u for u in unverified if u.startswith("jtbl_")]
                if jtbls:
                    truth = (f"\n⚠️ The code is byte-identical, but the judge could not read where "
                             f"{', '.join(jtbls)} sits, so the table's entries were never compared. "
                             "Instruction-identical code can still carry wrong table entries: read_data the "
                             "jtbl symbols and confirm the switch's case arms before calling this switch solved.")
                else:
                    truth = (f"\n⚠️ The code is byte-identical, but the judge could not read where "
                             f"{', '.join(unverified)}, so those bytes were never compared. read_data them "
                             "by hand before trusting this match.")
            mine = self.store.one("SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND matched_agent_id=?",
                                  fn["project_id"], agent.id)["n"]  # _record ran: this match is in it
            return {"text": f"✅ MATCH! {fn['name']} is byte-identical to the target ({fn['n_insns']} instructions). "
                            f"Credited to {agent.name}; match #{mine} on your line in this project. Your claim "
                            "is released. Call claim_function for the next one."
                            f"{truth}{self.dependents_note(fn['id'])}",
                    "score": 0, "matched": True}
        else:
            best = self.store.one("SELECT best_score FROM functions WHERE id=?", fn["id"])["best_score"]
            head = (f"score {d.score} ({scoring.percent_text(d.percent)} match) — best so far {best}. "
                    f"Target {len([r for r in d.rows if r[1]])} insns, yours {len([r for r in d.rows if r[2]])}.")
            head += self._what_changed(d, last["score"] if last else None)
            if d.rows and all(m == " " for m, _, _ in d.rows):
                head += ("\nNOT A MATCH YET: every instruction reads the same, but the bytes differ"
                         + (" because of the linking notes at the end: fix those." if problems else
                            ": an encoding the listing doesn't show (branch form, an immediate, a relocation)."))
        warn = f"\ncompiler output:\n{result.log.strip()}" if result.log.strip() else ""
        if problems:
            warn += "\nwhen linking your code at the function's address:\n" + "\n".join(f"- {p}" for p in problems)
        text = f"{head}\n{d.render()}{warn}"
        st = self.stall_status(fn["id"], agent.id)  # J44: the judge pays once (87th patch)
        if not scratch:
            self.remember_compile(key, agent, fn, text, d.score)
            text += self.same_score_note(fn["id"], agent.id, d.score, source, st)
        return {"text": text + self.stall_note(fn["id"], agent.id, st), "score": d.score, "matched": False}

    @staticmethod
    def _what_changed(d: scoring.DiffResult, last: int | None) -> str:
        """What the agent's last change did, and where the first difference is now: one small change per compile
        works best, and an agent that sees which way the score moved knows whether to keep or undo it."""
        said = ""
        if last is not None:
            said = ("\nYour last change: no effect on the score." if d.score == last else
                    f"\nYour last change made it better ({last} → {d.score}): keep it." if d.score < last else
                    f"\nYour last change made it worse ({last} → {d.score}): undo it, or it fixed one thing and broke another.")
        same, total, row = scoring.first_mismatch(d.rows)
        if row is not None:
            mark, target, yours = row
            said += (f"\nThe first {same} of {total} target instructions match; the first difference "
                     f"({scoring.MARKERS.get(mark, mark)}): target `{target or '-'}`, yours `{yours or '-'}`.")
        return said

    def keep_diff(self, agent_id: int, function_id: int, rows: list, legend: str = scoring.LEGEND) -> None:
        """A compile's diff rows, kept for last_diff (memory only: the next compile replaces them)."""
        self._last_diffs[(agent_id, function_id)] = (list(rows), legend)

    def last_diff(self, agent: Agent, function: str, project: str | None = None, context: int = 2) -> str:
        """The full diff of this agent's last compile of a function, every differing row: compile_and_diff shows the
        first 60 rows and cut the rest (27 to 181 rows in one project), and the only way to see them was another
        compile. Costs no compile."""
        fn = self._function(function, project)
        kept = self._last_diffs.get((agent.id, fn["id"]))
        if kept is None:
            raise NetworkError(f"no compile of {fn['name']} by you since the app started: compile_and_diff first")
        rows, legend = kept
        context = max(0, min(int(context or 0), 10))
        return (f"Full diff of your last compile of {fn['name']} ({len(rows)} rows; not a new compile):\n"
                + scoring.render_rows(rows, context, max_rows=len(rows) * (2 * context + 2) + 10, run=len(rows) + 1,
                                      legend=legend, more_hint=False))

    def stall_status(self, function_id: int, agent_id: int) -> dict:
        """Where an agent stands against a function's move-on number: one count for compile_and_diff's results,
        the brief and release_function. The compiles of its current claim (with no claim, its last
        STALL_LOOKBACK). Compile results once counted the agent's last compiles across claims while release_function
        counted the claim's and said "no better in 8 compiles in a row" whatever the count was: in one project a
        release was refused with the last 4 of 7 no better, then let through after exactly one more compile, so
        agents spent a compile to get past the check (446 push-backs, 36 of them improved after it)."""
        row = self.store.one("SELECT f.n_insns AS n_insns, c.claimed_at AS claimed_at FROM functions f "
                             "LEFT JOIN claims c ON c.function_id=f.id AND c.agent_id=? "
                             "WHERE f.id=?", agent_id, function_id)  # J44: the judge pays once (87th patch)
        after = stall_budget((row["n_insns"] if row else 0) or 0)
        if row is not None and row["claimed_at"] is not None:
            start = row["claimed_at"] or 0
            rows = self.store.all("SELECT score FROM attempts WHERE function_id=? AND agent_id=? AND created_at >= ? "
                                  "ORDER BY id", function_id, agent_id, start)
            scores = [r["score"] for r in rows]
        else:
            start = None
            rows = self.store.all(f"SELECT score FROM attempts WHERE function_id=? AND agent_id=? ORDER BY id DESC "
                                  f"LIMIT {STALL_LOOKBACK}", function_id, agent_id)
            scores = [r["score"] for r in reversed(rows)]
        return {"claimed_at": start, "compiles": len(scores), "no_better": _no_better(scores),
                "no_gain": _no_gain(scores), "after": after,
                "best": min((s for s in scores if s is not None), default=None)}

    def stall_note(self, function_id: int, agent_id: int, st: dict | None = None) -> str:  # J44: the judge pays once (87th patch)
        """Every compile result's last line: where the agent stands against the function's move-on number and, once
        it's reached, the nudge to release: functions that match mostly do in the first few tries, and the agent's
        time is better spent on the next one. Big functions get longer (a quarter of Mario Party 6's agent matches
        over 64 instructions took more than 4 compiles, and those functions hold most of the code left):
        STALL_BUDGET. release_function lets a release through exactly when this says to move on."""
        if st is None:
            st = self.stall_status(function_id, agent_id)
        if not st["compiles"]:
            return ""
        since, after = st["no_better"], st["after"]
        limited = st["claimed_at"] is not None and self._agent_name(agent_id) not in LIMIT_EXEMPT
        left = compile_limit(after) - st["no_gain"] if limited else None
        if left is not None and left <= 0:
            return (f"\n\n⏭ Move on: that was the last compile without a better score this claim gets "
                    f"({compile_limit(after)}, twice the move-on number). release_function with notes (what you tried, "
                    "what's left) now; then claim the next one.")
        limit = (f"\nCompiles without a better score left on this claim: {left} (then compile_and_diff stops and "
                 "release_function goes through; a better score doesn't use one up)."
                 if left is not None and left <= after else "")
        if since < after:
            return f"\n\nMove-on count: {stall_line(since, after)}.{limit}"
        return (f"\n\n⏭ Move on: {stall_line(since, after)}. release_function with notes (what you tried, what's "
                "left) goes through now; then claim the next one: functions that match mostly do in the first few "
                f"tries, and this one keeps your best attempt for whoever comes next.{limit}")

    def claim_progress(self, agent: Agent, fn) -> dict | None:
        """This agent's claim on `fn` as release_function judges it: stall_status, the same count compile_and_diff
        shows. None: no claim."""
        st = self.stall_status(fn["id"], agent.id)
        return None if st["claimed_at"] is None else st

    # ---------------------------------------------------------- prerequisites

    def wait_for(self, agent: Agent, fn, needs) -> None:
        """Record that `fn` needs `needs` done first (see WAITING)."""
        with self.store.tx() as db:
            db.execute("INSERT OR REPLACE INTO waits(function_id, needs_id, agent_id, created_at) VALUES(?,?,?,?)",
                       (fn["id"], needs["id"], agent.id, time.time()))
            # U7: the handoff chain readable after the fact: who released what pointing at which function
            # (the receiver's own claim event follows this line in events(), naming who got it)
            self._event(db, fn["project_id"], agent.id, "waits",
                        f"{fn['name']} -> {needs['name']} ({agent.name} released it saying it needs that one "
                        f"first: it waits until {needs['name']} matches)")

    def dependency_brief(self, fn) -> list[str]:
        """For a brief: what this function waits for, and what waits for it. J12: both halves carry the
        evidence a churning fleet needs — a waiter's line says who filed the wait and when, how many
        claims churned on the function since without a match, and the two honest roads (take the
        unlock, or hold only to bank a parkable best); an unlock's line counts what its match
        unblocks and how long the oldest waiter has asked. The live fleet danced exactly here: one
        waiter was claimed by three workers who each told the app it needs the unlock, and this was
        the last block on the brief."""
        out = []
        row = self.store.one("SELECT n.name AS name, n.status AS status, a.name AS agent, w.created_at AS at, "
                             "nk.agent_id AS need_holder FROM waits w JOIN functions n ON n.id=w.needs_id "
                             "LEFT JOIN agents a ON a.id=w.agent_id "
                             "LEFT JOIN claims nk ON nk.function_id=n.id WHERE w.function_id=?", fn["id"])
        if row is not None and fn["status"] != "matched":
            if row["status"] == "matched":
                out += ["", f"### {row['name']} matches now: {row['agent'] or 'an agent'} found this function needs it "
                            f"first (a callee or an inlined helper): read its code (get_function) and use it here."]
            elif self.store.one("SELECT 1 FROM waits WHERE function_id=(SELECT id FROM functions WHERE name=? AND "
                                "project_id=?) AND needs_id=?", row["name"], fn["project_id"], fn["id"]):
                out += ["", f"### Needs {row['name']}, which needs this one: they depend on each other (a caller and its "
                            "callee, each one's convention coming from the other), so work on them together: "
                            f"compile_and_diff(function=\"{fn['name']}, {row['name']}\", source=both definitions)."]
            else:
                churn = self.store.one("SELECT COUNT(*) AS n FROM events WHERE project_id=? AND kind='claim' "
                                       "AND detail=? AND created_at >= ?",
                                       fn["project_id"], fn["name"], row["at"] or 0)["n"]
                held_by = self._agent_name(row["need_holder"]) if row["need_holder"] else None
                out += ["", f"### Waits for {row['name']}: {row['agent'] or 'an agent'} released it saying so"
                            + (f" {_ago(row['at'])}" if row["at"] else "")
                            + (f", and {churn} claim(s) have come here since without a match" if churn > 1 else "")
                            + f", so it sits at the back of the queue until {row['name']} matches. Two honest roads: "
                              f"claim_function(function=\"{row['name']}\") takes the unlock"
                            + (f" (it is held by {held_by} right now, and its brief says what this one waits for)"
                               if held_by else " (it is free)")
                            + f", and matching it moves this one to the front; or hold here only to bank a best - "
                              f"it parks until {row['name']} lands. Releasing with needs=\"{row['name']}\" "
                              "says the same again to whoever reads this next."]
        waiting = self.store.all("SELECT b.name AS name, w.created_at AS at FROM waits w JOIN functions b "
                                 "ON b.id=w.function_id WHERE w.needs_id=? AND b.status='open' "
                                 "ORDER BY w.created_at LIMIT 8", fn["id"])
        total = self.store.one("SELECT COUNT(*) AS n FROM waits w JOIN functions b ON b.id=w.function_id "
                               "WHERE w.needs_id=? AND b.status='open'", fn["id"])["n"]
        if waiting and fn["status"] != "matched":
            out += ["", f"### Waited for by {', '.join(r['name'] for r in waiting)}"
                        + (f" (+{total - len(waiting)} more)" if total > len(waiting) else "")
                        + ": they were released saying they need this one first, so they sit at the back of the "
                          "queue until it matches - your match here unblocks them all"
                        + (f" (the oldest asked {_ago(waiting[0]['at'])})" if waiting[0]["at"] else "")
                        + ". This is the fleet's highest-leverage claim: if you move on, release_function says "
                          "what they wait for, and the queue hands this one out first meanwhile."]
        return out

    def dependents_note(self, function_id: int) -> str:
        """For a match: the functions that were waiting for it."""
        rows = self.store.all("SELECT b.name FROM waits w JOIN functions b ON b.id=w.function_id WHERE w.needs_id=? "
                              "AND b.status='open' ORDER BY b.name LIMIT 6", function_id)
        if not rows:
            return ""
        return (f"\nWaiting for this one: {', '.join(r['name'] for r in rows)}. They come first in the queue now; "
                f"claim_function(function=\"{rows[0]['name']}\") takes one next.")

    def _record(self, fn, agent: Agent, score: int | None, source: str, ctx_version: int, matched: bool = False,
                compiled: bool | None = None, via: str = "agent", best: bool = True):
        """An attempt. `best`: False for one whose code can't stay in the source (it breaks matched neighbours), so
        it never becomes the best that briefs offer and a release puts back."""
        now = time.time()
        compiled = score is not None if compiled is None else compiled
        with self.store.tx() as db:
            db.execute("INSERT INTO attempts(function_id,agent_id,score,compiled,context_version,source,created_at,"
                       "via,srchash) VALUES(?,?,?,?,?,?,?,?,?)",  # J44: the judge pays once (87th patch)
                       (fn["id"], agent.id, score, compiled, ctx_version, source, now, via, source_hash(source)))
            counts = self.__dict__.setdefault("_attempt_counts", {})
            counts[(agent.id, fn["id"])] = counts.get((agent.id, fn["id"]), 0) + 1
            db.execute("UPDATE functions SET attempts=attempts+1,last_checked=? WHERE id=?", (now, fn["id"]))
            if score is not None and best:
                db.execute("UPDATE functions SET best_score=?, best_source=?, best_agent_id=?, "
                           "last_improved=CASE WHEN ? < COALESCE(n_insns,0)*100 THEN ? ELSE last_improved END "
                           "WHERE id=? AND status='open' AND (best_score IS NULL OR best_score > ?)",
                           (score, source, agent.id, score, now, fn["id"], score))
            if matched:
                db.execute("UPDATE functions SET status='matched', matched_source=?, matched_agent_id=?, "
                           "matched_at=?, best_score=0, best_source=? WHERE id=?",
                           (source, agent.id, now, source, fn["id"]))
                db.execute("DELETE FROM claims WHERE function_id=?", (fn["id"],))
                self._event(db, fn["project_id"], agent.id, "match", fn["name"])
        if matched:
            self.on_match(self.store.one("SELECT * FROM projects WHERE id=?", fn["project_id"]), fn["id"], agent)

    def on_match(self, proj, function_id: int, agent: Agent | None = None) -> None:
        """A function just matched (subclasses try its code on its twins)."""

    # -------------------------------------------------------- shared context

    def edit_context(self, agent: Agent, project: str | None, old: str, new: str, message: str,
                     function: str | None = None) -> str:
        """Exact-string edit of a header. Accepted only if every already-matched function compiled against
        that header still matches with the new one — that's the project's test suite."""
        if function:
            fn = self._function(function, project)
            proj = self.store.one("SELECT * FROM projects WHERE id=?", fn["project_id"])
            unit = self._effective_unit(fn, self._unit_contexts(proj["id"]))
        else:
            proj = self._project(project)
            if self._unit_contexts(proj["id"]):
                raise NetworkError(f"{proj['slug']} has one header per source file: pass `function` to edit the "
                                   f"header that function compiles against")
            unit = ""
        if not message.strip():
            raise NetworkError("give a short commit message explaining the change")
        for _ in range(3):
            ctx = self._context(proj["id"], unit)
            header = ctx["header"]
            if old:
                from .textedit import replace_once

                new_header = replace_once(header, old, new, "the header")
            else:
                new_header = header.rstrip("\n") + "\n\n" + new.strip("\n") + "\n"
            members = self._matched_using(proj, unit)
            broken = self.regression_test(proj, new_header, only=members)
            if broken:
                listing = "\n".join(f"- {name}: {why}" for name, why in broken[:10])
                return (f"❌ REJECTED: the edit breaks {len(broken)} already-matched function(s), so the header "
                        f"stays at v{ctx['version']}.\n{listing}")
            with self.store.tx() as db:
                if self._latest_version(db, proj["id"], unit) != ctx["version"]:
                    continue  # someone else committed meanwhile: re-apply on top and re-test
                version = self._next_version(db, proj["id"])
                db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at,unit) "
                           "VALUES(?,?,?,?,?,?,?)", (proj["id"], version, new_header, agent.id, message.strip(), time.time(), unit))
                self._event(db, proj["id"], agent.id, "context", f"v{version}{f' ({unit})' if unit else ''}: {message.strip()}")
            return f"✅ header is now v{version} (all {len(members)} matched functions that use it still match)."
        raise NetworkError("the header is being edited heavily right now; re-read it and retry")

    def rename_symbol(self, agent: Agent, project: str | None, old: str, new: str, message: str = "") -> str:
        """Project-wide refactor: rename an identifier (field, type, global, function param...) in every
        header *and* in every matched source / best attempt, then regression-test the result.
        The rename is textual (whole words), so it is meant for unique names like `unk_1C` or `func_80012345`."""
        proj = self._project(project)
        ident = _IDENTIFIER_RE
        if not (ident.match(old) and ident.match(new)):
            raise NetworkError("old and new must be C identifiers")
        word = re.compile(rf"\b{re.escape(old)}\b")
        for _ in range(3):
            units = self._unit_contexts(proj["id"])
            current = {u: self._context(proj["id"], u) for u in ({""} | units)}
            changed = {u: word.sub(new, c["header"]) for u, c in current.items() if word.search(c["header"])}
            if not changed:
                raise NetworkError(f"`{old}` does not occur in any header")
            matched = self.store.all("SELECT * FROM functions WHERE project_id=? AND status='matched'", proj["id"])
            rewritten = {r["id"]: word.sub(new, r["matched_source"]) for r in matched}
            header_for = lambda fn: changed.get(self._effective_unit(fn, units), current[self._effective_unit(fn, units)]["header"])  # noqa: B023  called within this pass of the loop
            broken = self.regression_test(proj, None, sources=rewritten, only=matched, header_for=header_for)
            if broken:
                listing = "\n".join(f"- {name}: {why}" for name, why in broken[:10])
                return f"❌ REJECTED: renaming breaks {len(broken)} matched function(s).\n{listing}"
            msg = message.strip() or f"rename {old} -> {new}"
            with self.store.tx() as db:
                n_matched = db.execute("SELECT COUNT(*) AS n FROM functions WHERE project_id=? AND status='matched'",
                                       (proj["id"],)).fetchone()["n"]
                if n_matched != len(matched) or any(self._latest_version(db, proj["id"], u) != current[u]["version"]
                                                    for u in changed):
                    continue
                for u, header in changed.items():
                    version = self._next_version(db, proj["id"])
                    db.execute("INSERT INTO context_versions(project_id,version,header,agent_id,message,created_at,unit) "
                               "VALUES(?,?,?,?,?,?,?)", (proj["id"], version, header, agent.id, msg, time.time(), u))
                # # J49: the hot holes close (92nd patch): both rewrite laps land in one executemany
                # each, not an UPDATE per matched source and per open best
                db.executemany("UPDATE functions SET matched_source=?, best_source=? WHERE id=?",
                               [(src, src, fid) for fid, src in rewritten.items()])
                db.executemany("UPDATE functions SET best_source=? WHERE id=?",
                               [(word.sub(new, r["best_source"]), r["id"]) for r in db.execute(
                                   "SELECT id, best_source FROM functions WHERE project_id=? AND status='open' "
                                   "AND best_source IS NOT NULL", (proj["id"],)).fetchall()])
                self._event(db, proj["id"], agent.id, "context", f"{msg} ({len(changed)} header(s))")
            return (f"✅ renamed `{old}` -> `{new}` in {len(changed)} header(s) and in {len(rewritten)} matched "
                    f"sources; all still match.")
        raise NetworkError("headers are being edited heavily right now; retry")

    def _latest_version(self, db, project_id: int, unit: str) -> int | None:  # J30: the house line lands again
        """The unit's newest header version, None with none yet"""
        row = db.execute("SELECT MAX(version) AS v FROM context_versions WHERE project_id=? AND unit=?",
                         (project_id, unit)).fetchone()
        return row["v"]

    def _next_version(self, db, project_id: int) -> int:  # J31: the lane line lands
        """The next context version number, one past the highest written."""
        return (db.execute("SELECT MAX(version) AS v FROM context_versions WHERE project_id=?",
                           (project_id,)).fetchone()["v"] or 0) + 1

    def _matched_using(self, proj, unit: str) -> list:  # J31: the lane line lands
        """The matched functions a unit owns, their effective units already resolved."""
        units = self._unit_contexts(proj["id"])
        return [f for f in self.store.all("SELECT * FROM functions WHERE project_id=? AND status='matched'", proj["id"])
                if self._effective_unit(f, units) == unit]

    def judge_wide(self, jobs: list) -> list:  # J52: the fleet runs wide (95th patch)
        """Independent judge jobs run across the machine, answered in the order they were asked. The
        permuter's batches, the compiler lap's candidates and the walls harvest ran their compile laps
        one candidate at a time, so a fleet's workout lit one core and idled the rest; now every
        independent candidate rides at once over the pool below (the compile slot gate still paces the
        compiles themselves, so the machine fills but never overbooks). A single job runs in place:
        no pool, no tickets, the same answer in the same order."""
        if len(jobs) <= 1:
            return [job() for job in jobs]
        futures = [self._pool.submit(job) for job in jobs]
        # J55: the wait stops waiting (98th patch) - a lane that never answered (a stuck compile, a
        # hung subprocess) once pinned the whole batch forever: the 30-min lease walk frees the
        # board, but the thread that called this sits dead until the process dies with it. Every
        # answer now rides with a generous shared ceiling; the batch that hits it says so honestly
        # instead of hanging. DECOMP_VIBE_LANE_WAIT overrides it (900 s the default; a sum like
        # "0.05" is the diagnostic fast path, a typo'd value falls back to the default).
        try:
            stop_at = time.monotonic() + max(0.0, float(os.environ.get("DECOMP_VIBE_LANE_WAIT") or 900))
        except ValueError:
            stop_at = time.monotonic() + 900.0
        out = []
        for job, f in zip(jobs, futures):
            left = stop_at - time.monotonic()
            if left <= 0:
                raise NetworkError("the judge lanes stopped answering: the batch hit its wait ceiling "
                                   "(DECOMP_VIBE_LANE_WAIT, default 900 s) - the jobs behind it are "
                                   "freed by the lease walk the way every death is; lower the ceiling "
                                   "or find the stuck lane in the logs")
            try:
                out.append(f.result(timeout=left))
            except TimeoutError:  # a lane that answered nothing in the window left: said, not hung
                raise NetworkError("the judge lanes stopped answering: a job hit the wait ceiling "
                                   "(DECOMP_VIBE_LANE_WAIT, default 900 s)") from None
        return out

    def regression_test(self, proj, header: str | None, sources: dict[int, str] | None = None,
                        only: list | None = None, header_for=None) -> list[tuple[str, str]]:
        """Every matched function (or `only`) built again with a changed header or sources: (name, why) of each
        that no longer matches, so a header edit that breaks matches is refused."""
        matched = only if only is not None else self.store.all(
            "SELECT * FROM functions WHERE project_id=? AND status='matched'", proj["id"])

        def check(fn) -> tuple[str, str] | None:  # J31: the lane line lands
            """One function rebuilt against the change: (name, why) when it no longer matches, else None."""
            res = self._compile(proj, header_for(fn) if header_for else header,
                                (sources or {}).get(fn["id"], fn["matched_source"]), fn)
            if not res.ok:
                return fn["name"], f"no longer compiles: {res.log.strip().splitlines()[0][:200]}" if res.log.strip() else "compile failed"  # J34: the shape sharpens
            cand, verdict, _ = self._evaluate(fn, proj, res.obj)
            if verdict is None and cand is not None:
                want = self._target_obj(fn, proj).fingerprint()
                verdict = cand.fingerprint() == want
            if cand is None or not verdict:
                return fn["name"], "compiles but no longer matches"
            return None

        if not matched:  # nothing to protect, but the header must at least parse
            if header is None:
                return []
            res = self._compile(proj, header, "")
            return [] if res.ok else [("<header>", res.log.strip()[:300])]
        return [b for b in self._pool.map(check, matched) if b]

    # ------------------------------------------------------------------ notes

    def add_note(self, agent: Agent, project: str | None, text: str, function: str | None = None) -> str:
        """A note for the agents after this one, on a function or on the whole project."""
        proj = self._project(project)
        fn = self._function(function, proj["slug"]) if function else None
        if not text.strip():
            raise NetworkError("empty note")
        with self.store.tx() as db:
            db.execute("INSERT INTO notes(project_id,function_id,agent_id,text,created_at) VALUES(?,?,?,?,?)",
                       (proj["id"], fn["id"] if fn else None, agent.id, text.strip()[:NOTE_CHARS], time.time()))
        return "Noted. Other agents will see it" + (f" when they open {fn['name']}." if fn else " in their briefings.")

    def search_notes(self, project: str | None, query: str) -> str:
        """Notes on the project that contain `query`, newest first."""
        proj = self._project(project)
        rows = self.store.all(
            "SELECT n.text, n.created_at, a.name AS agent, f.name AS fn, COUNT(*) OVER () AS total "
            "FROM notes n "
            "LEFT JOIN agents a ON a.id=n.agent_id LEFT JOIN functions f ON f.id=n.function_id "
            f"WHERE n.project_id=? AND n.text LIKE ? ORDER BY n.id DESC LIMIT {NOTES_FOUND}", proj["id"], f"%{query}%")  # J56: every lane rides (99th patch): the whole ask rides ONE scan
        if not rows:
            return f"No notes matching {query!r}."
        out = [f"- [{r['fn'] or 'project'}] ({r['agent']}, {_ago(r['created_at'])}) {r['text']}" for r in rows]
        total = rows[0]["total"]   # the window counts the whole match while the LIMIT caps the page
        if total > len(rows):
            out += [f"... and {total - len(rows)} more notes older than these match {query!r}: narrow the query "
                    f"(search_notes says what matched, a function's brief carries its own newest {BRIEF_NOTES})"]
        return "\n".join(out)

    # ------------------------------------------- facts, walls and the attempt ledger

    def set_fact(self, agent: Agent, project: str | None, function: str = "", fact: str = "", value: str = "") -> str:
        """A structured note: one key:value per function, replacing itself instead of piling up like notes. `value`
        empty removes the key. What a fact is for, unlike a note, is being read back by the tools: facts(function)
        lists them, and the tools that warn start with key 'wall'. No `function`: the fact is the project's own —
        a lesson of the bank every agent reads with facts(): the laws that hold for the whole game, not one
        function; it goes with the project, so every worker from any chat sees it."""
        fact = fact.strip()
        # The colon namespaces a key (recipe:<shape>, protocol:<name>): the fleet's reserved conventions
        # (the recipe bank's per-residual spelling menus, the kickoff protocol's law blocks) ride it.
        if not fact or len(fact) > 32 or not all(c.isalnum() or c in "-_:" for c in fact):
            raise NetworkError("fact name must be 1-32 chars of [A-Za-z0-9_-:] (a note is prose; a fact has a "
                               "key; the colon namespaces one: recipe:<shape>, protocol:<name>)")
        value = value.strip()[:500]
        if fact == "wall":
            raise NetworkError("mark_wall is the only way in and out for walls (set via mark_wall, cleared with "
                               "mark_wall(resolved=true)): the wall is what the compile warning and the briefs read")
        if not function:
            proj = self._project(project)
            with self.store.tx() as db:
                if value:
                    db.execute("INSERT INTO project_facts(project_id,key,value,agent_id,created_at) VALUES(?,?,?,?,?)"
                               " ON CONFLICT(project_id,key) DO UPDATE SET value=excluded.value,"
                               " agent_id=excluded.agent_id, created_at=excluded.created_at",
                               (proj["id"], fact, value, agent.id, time.time()))
                else:
                    db.execute("DELETE FROM project_facts WHERE project_id=? AND key=?", (proj["id"], fact))
            if not value:
                return f"Lesson {fact!r} removed from {proj['slug']}."
            return (f"Lesson {fact!r} banked on {proj['slug']}: {value}. Every agent reads it with facts() - "
                    f"set_fact(function=\"\", fact=\"{fact}\", value=\"\") removes it.")
        fn = self._function(function, project)
        with self.store.tx() as db:
            if value:
                db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,?,?) "
                           "ON CONFLICT(function_id,key) DO UPDATE SET value=excluded.value, agent_id=excluded.agent_id,"
                           " created_at=excluded.created_at", (fn["id"], fact, value, agent.id, time.time()))
            else:
                db.execute("DELETE FROM facts WHERE function_id=? AND key=?", (fn["id"], fact))
        if not value:
            return f"Fact {fact!r} removed from {fn['name']}."
        return f"Fact {fact!r} set on {fn['name']}: {value}. facts(function=\"{fn['name']}\") lists them."

    def mark_wall(self, agent: Agent, project: str | None, function: str, kind: str, why: str,
                  unlock: str = "", resolved: bool = False) -> str:
        """Declare (or, resolved=True, clear) that no C can reach 0 on a function yet: why, and what would unlock it
        (a toolchain, a range attribution the user must apply). A wall follows the function: its briefs say it and
        every scored compile there carries the warning, so nobody burns the budget on a lost cause — while a wall
        never blocks anything: it says what's needed (and 'verified C-floor' walls even hold the code to resubmit).
        The hands-free queue passes a walled function by (claim_function with no name never hands it back); the
        worker that carries its unlock claims it by name. walls() groups the project's walls by unlock: the board
        says what parks what."""
        fn = self._function(function, project)
        if resolved:
            with self.store.tx() as db:
                gone = db.execute("DELETE FROM facts WHERE function_id=? AND key='wall' RETURNING value",
                                  (fn["id"],)).fetchall()
            if not gone:
                return f"No wall on {fn['name']} (facts(function=\"{fn['name']}\") shows its facts)."
            return f"Wall cleared on {fn['name']}: {gone[0]['value']}. Its briefs and compiles no longer carry the warning."
        kind = kind.strip()[:32]
        why = why.strip()[:400]
        unlock = unlock.strip()[:300]
        if not kind or not why:
            raise NetworkError("a wall needs `kind` (regalloc, toolchain, range, ...) and `why` (one line a new "
                               "agent can act on); `unlock` says what removes it")
        value = f"{kind}: {why}" + (f" (unlock: {unlock})" if unlock else "")
        with self.store.tx() as db:
            db.execute("INSERT INTO facts(function_id,key,value,agent_id,created_at) VALUES(?,?,?,?,?) "
                       "ON CONFLICT(function_id,key) DO UPDATE SET value=excluded.value, agent_id=excluded.agent_id,"
                       " created_at=excluded.created_at", (fn["id"], "wall", value, agent.id, time.time()))
        return (f"Walled {fn['name']}: {value}. Every brief and scored compile of it now carries this until someone "
                f"passes resolved=true. Keep the best C banked: when the unlock lands, it resubmits as-is"
                + (" — walls() shows the to-do list this unlock joins." if unlock else "; walls() lists the "
                   "project's walls once they name their unlocks."))

    def record_twin(self, agent: Agent, project: str | None, function: str, twin: str, verification: str,
                    spot: str = "", delta: int | str | None = None, reference: str = "") -> str:
        """Record a cross-game twin: this function's near-identical counterpart in a reference game's lift
        (a TF2 function = the counterpart it was verified against), the decode-by-lift lever that turns
        instruction-stream reading into a read-and-diff. `reference` names which project's gate the twin
        lives in — empty (or 'tf1') is the legacy TF1 pair the map started as; any other string is that
        project's own family of pairs, kept separate right down to the delta inference. One twin per row:
        a function merged from several bodies there gets several rows; re-recording the same twin updates
        it (verification and spot replace, they don't pile up). A NEW twin also stamps the function's note,
        so the brief keeps it even beyond this table."""
        fn = self._function(function, project)
        twin = twin.strip()
        reference = str(reference or "").strip()
        ref_key = None if reference.lower() in ("", "tf1") else reference
        fam = "TF1" if ref_key is None else ref_key
        verification = verification.strip()
        if not twin:
            raise NetworkError("twin: the other game's function (an address like 0x0880c040, or its lift's name)")
        if not verification:
            raise NetworkError("verification: how you checked it (counts, register rows, call targets); a guess "
                               "is not a twin, it's the thing this table exists to prevent")
        spot = spot.strip()[:200]
        delta = _parse_delta(delta)
        slug = self.store.one("SELECT slug FROM projects WHERE id=?", fn["project_id"])["slug"]
        with self.store.tx() as db:
            known = db.execute("SELECT id FROM project_twins WHERE function_id=? AND ref_addr=? "
                               "AND reference IS ?", (fn["id"], twin, ref_key)).fetchone()
            if known is None:  # NULL never conflicts in a UNIQUE: the upsert is manual, so legacy rows update too
                db.execute("INSERT INTO project_twins(function_id,reference,ref_addr,spot,delta,verification,"
                           "agent_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
                           (fn["id"], ref_key, twin, spot, delta, verification, agent.id, time.time()))
            else:
                db.execute("UPDATE project_twins SET spot=?, delta=?, verification=?, agent_id=?, created_at=? "
                           "WHERE id=?", (spot, delta, verification, agent.id, time.time(), known["id"]))
        if known is None:  # a first sighting stamps the note; updates ride the table alone
            self.add_note(agent, slug,
                           f"{slug.upper()} = {fam} {twin}" + (f" (@{spot})" if spot else "") +
                           (f", delta {_fmt_delta(delta)}" if delta is not None else "") +
                           f"; verified: {verification}", fn["name"])
        return (f"Twin recorded on {fn['name']}: {twin}" + (f" (@{spot})" if spot else "")
                + (f", delta {_fmt_delta(delta)}" if delta is not None else "")
                + (f" [{fam}]" if ref_key is not None else "")
                + f". lookup_twin(function=\"{fn['name']}\") reads it back on every brief; twin_candidates() "
                  "spreads its delta to unmapped neighbours.")

    def lookup_twin(self, project: str | None, function: str = "", twin: str = "",
                     reference: str = "") -> str:
        """The cross-game twin map, one family of pairs per reference project. `function`: its twins (what
        the brief shows too). `twin`: the reverse lookup, which of this project's functions claim that
        other-game function. Neither: the whole map, address order, every family tagged but the legacy one.
        `reference` narrows to one project's pairs — '' or 'tf1' is the legacy pair the map started as;
        empty with no filter given shows all families at once. Twins come verified (record_twin refuses a
        guess); unverified candidates stay in notes while they're being checked."""
        proj = self._project(project)
        ref = str(reference or "").strip()
        filtr, fargs = "", []
        if ref:
            if ref.lower() == "tf1":
                filtr, fargs = " AND t.reference IS NULL", []
            else:
                filtr, fargs = " AND t.reference=?", [ref]
        if function:
            fn = self._function(function, proj["slug"])
            rows = self.store.all(
                "SELECT t.reference AS reference, t.ref_addr AS ref_addr, t.spot AS spot, t.delta AS delta, "
                "t.verification AS verification, t.created_at AS created_at, a.name AS agent "
                f"FROM project_twins t LEFT JOIN agents a ON a.id=t.agent_id WHERE t.function_id=?{filtr} "
                "ORDER BY t.created_at DESC", fn["id"], *fargs)
            if not rows:
                return (f"No twin on record for {fn['name']}. twin_candidates(function=\"{fn['name']}\") infers "
                        "one from neighbours' deltas; without recorded twins nearby this region has none "
                        "that hold, and the lift is searched by content, never by address.")
            out = [f"### Twins of {fn['name']}"]
            out.extend(f"- = {r['ref_addr']}" + (f" [{r['reference']}]" if r["reference"] else "")
                       + (f" @{r['spot']}" if r["spot"] else "")
                       + (f", delta {_fmt_delta(r['delta'])}" if r["delta"] is not None else "")
                       + f" ({r['verification'][:200]}, by {r['agent'] or '?'}, {_ago(r['created_at'])})" for r in rows)  # J31: the shape sharpens
            out.append("Decode from the twin's lift, don't rescan disassembly; note this game's own deltas when renaming.")
            return "\n".join(out)
        if twin:
            like = f"%{twin.strip()}%"
            rows = self.store.all(
                "SELECT f.name AS fn, t.ref_addr AS ref_addr, t.delta AS delta, t.reference AS reference "
                f"FROM project_twins t JOIN functions f ON f.id=t.function_id "
                f"WHERE f.project_id=? AND t.ref_addr LIKE ?{filtr} ORDER BY f.vram",
                proj["id"], like, *fargs)
            if not rows:
                return f"No function here claims a twin matching {twin!r}."
            return "\n".join(f"- {r['fn']} = {r['ref_addr']}" + (f" [{r['reference']}]" if r["reference"] else "")
                             + (f" (delta {_fmt_delta(r['delta'])})" if r["delta"] is not None else "")
                             for r in rows)
        rows = self.store.all(
            "SELECT f.name AS fn, f.vram AS vram, t.ref_addr AS ref_addr, t.delta AS delta, "
            "t.verification AS verification, t.reference AS reference, a.name AS agent "
            f"FROM project_twins t JOIN functions f ON f.id=t.function_id LEFT JOIN agents a ON a.id=t.agent_id "
            f"WHERE f.project_id=?{filtr} ORDER BY f.vram", proj["id"], *fargs)
        if not rows:
            return (f"No cross-game twins in {proj['slug']} yet. record_twin(function, twin, verification) "
                    "banks the first one; its delta then spreads to neighbours via twin_candidates().")
        out = [f"### Cross-game twins of {proj['slug']} ({len(rows)} recorded)"]
        out.extend(f"- {r['fn']}" + (f" @0x{r['vram']:X}" if r["vram"] is not None else "")
                   + f" = {r['ref_addr']}" + (f" [{r['reference']}]" if r["reference"] else "")
                   + (f", delta {_fmt_delta(r['delta'])}" if r["delta"] is not None else "")
                   + f": {r['verification'][:120]}" for r in rows[:TWIN_MAP_MAX])  # J32: one extend carries the rows
        if len(rows) > TWIN_MAP_MAX:
            out.append(f"... and {len(rows) - TWIN_MAP_MAX} more pairs in vram order beyond the first "
                       f"{TWIN_MAP_MAX}: reference= narrows one family's, a function's own ride its brief")
        return "\n".join(out)

    def twin_candidates(self, project: str | None, function: str, reference: str = "") -> str:
        """Infer this function's likely cross-game twin address from its neighbours' recorded twins: regions
        keep a stable delta against the reference project's build (C078 vs c040: +0x38), and the map spreads
        itself as more twins land, one family of deltas per reference project — `reference` picks the family
        ('' or 'tf1' the legacy pair); families never mix, so each is inferred alone. The one thing this
        can't do is invent content: it only names candidate ADDRESSES to check against the other game's
        lift, and a region whose recorded deltas disagree has no usable delta at all (search by register
        shape instead)."""
        proj = self._project(project)
        fn = self._function(function, proj["slug"])
        if fn["vram"] is None:
            return (f"{fn['name']} has no vram, so no address arithmetic is possible; search the lift by content "
                    "(register shape, error constants, stride math).")
        ref = str(reference or "").strip()
        filtr = " AND t.reference IS NULL" if ref.lower() in ("", "tf1") else " AND t.reference=?"
        fargs = [] if ref.lower() in ("", "tf1") else [ref]
        rows = self.store.all(
            "SELECT f.name AS fn, f.vram AS vram, t.ref_addr, t.delta FROM project_twins t "
            "JOIN functions f ON f.id=t.function_id WHERE f.project_id=? AND t.delta IS NOT NULL "
            "AND f.vram IS NOT NULL AND f.id != ? AND abs(f.vram - ?) <= ?" + filtr,
            proj["id"], fn["id"], fn["vram"], TWIN_DELTA_WINDOW, *fargs)
        if not rows:
            return (f"No recorded twins within 0x{TWIN_DELTA_WINDOW:X} of {fn['name']}: this region has no usable "
                    "address delta yet. Search the other game's lift by content (the shape grep, never the "
                    "address), and record_twin the find; its delta then serves this whole neighbourhood.")
        by_delta = collections.defaultdict(list)
        for r in rows:
            by_delta[r["delta"]].append(r)
        ranked = sorted(by_delta.items(), key=lambda kv: (-len(kv[1]), min(abs(r["vram"] - fn["vram"])
                                                                          for r in kv[1])))
        deltas = [d for d, _ in ranked]
        consistent = len(deltas) == 1 or (max(deltas) - min(deltas) <= TWIN_DELTA_SLOP)
        out = [f"### Twin candidates for {fn['name']} (from {len(rows)} recorded twin(s) within 0x{TWIN_DELTA_WINDOW:X})"]
        for d, group in ranked[:3]:
            near = min(group, key=lambda r: abs(r["vram"] - fn["vram"]))
            guess = fn["vram"] - d
            out.append(f"- delta {_fmt_delta(d)} ({len(group)} twin{'s' if len(group) > 1 else ''}: "
                       f"{near['fn']} = {near['ref_addr']}) -> check its lift around "
                       f"{hex(guess & 0xFFFFFFF0)} (0x{fn['vram']:X} - ({d:+#x}))")
        if not consistent:
            out.append(f"⚠ the deltas disagree (spread across 0x{max(deltas):X}-0x{min(deltas):X} shifted by "
                       "more than the slop): no address arithmetic in this region. Verify by content, never "
                       "by address.")
        out.append("A candidate is a lead until verified: grep the lift at that address, diff the register rows, "
                   "then record_twin(function, ..., verification) or leave a note if it misses.")
        return "\n".join(out)

    def twin_line(self, fn) -> str:
        """A function's twins, as the one line its brief carries (empty: none recorded)."""
        rows = self.store.all("SELECT ref_addr, delta, reference FROM project_twins WHERE function_id=? ORDER BY id",
                              fn["id"])
        if not rows:
            return ""
        twins = ", ".join(r["ref_addr"] + (f" [{r['reference']}]" if r["reference"] else "")
                          + (f" (delta {_fmt_delta(r['delta'])})" if r["delta"] is not None else "")
                          for r in rows)
        return (f"🔁 CROSS-GAME TWIN: {fn['name']} = {twins}. Decode it from that lift (read-and-diff, not from "
                "disassembly); lookup_twin(function=...) prints the verification and where in the lift it is.")

    def list_claims(self, project: str | None, worker: str = "") -> str:
        """The fleet's board: every claim in the project with its lease age, soonest-expiring first; `worker`
        (a worker's label, what it named itself) narrows to that chat's own. The claim flow already says who
        holds what when nothing is free; this reads the board any time, so agents stop probing functions
        someone is already aboard and fleets split work on purpose. A lease renews on every scored compile:
        close to expiring means idle, not done."""
        proj = self._project(project)
        needle = worker.strip()
        with self.store.tx() as db:  # the sweep a claim runs, at read time too: an expired lease is
            swept = self._expire_claims(db)  # nobody's hold, and this board only shows held functions
        rows = self.store.all(
            "SELECT f.name AS fn, f.status AS status, f.n_insns AS insns, a.name AS agent, c.claimed_at AS claimed, "
            "c.expires_at AS expires FROM claims c JOIN functions f ON f.id=c.function_id "
            "LEFT JOIN agents a ON a.id=c.agent_id WHERE f.project_id=? AND (?='' OR a.name LIKE ?) "
            "ORDER BY c.expires_at", proj["id"], needle, f"{needle}%")  # J34: the shape sharpens
        tails = self._feed_tails(proj["id"], swept)     # what the sweep freed and the last judge change
        if not rows:
            out = [f"No claims held by {needle!r}" if needle
                   else f"No claims held in {proj['slug']} right now: the board is clear, claim_function away."]
            if swept:
                out.append(f"Every lease it had was just swept: {', '.join(swept[:6])}" +
                           (" ..." if len(swept) > 6 else "") + " are claimable again.")
            return "\n".join(out + tails)
        out = [f"### Claims in {proj['slug']}" + (f" held by {needle!r}" if needle else "") + f" ({len(rows)})"]
        now = time.time()
        for r in rows:
            left = max(0, int(r["expires"] - now))
            out.append(f"- {r['fn']} ({r['insns']} insns, {r['status']}): {r['agent'] or '?'}, "
                       f"{left // 60} min left (claimed {_ago(r['claimed'])})"
                       + (" (expiring: a scored compile renews it, idle means let go)"  # J17: a
                          if left < 180 else ""))  # 2-minute row looked like any other
        if self.fast:  # J13: the fast preset trims the board's explainer (guide("fleet") keeps
            out.append("(a lease renews on every scored compile; near-zero rows are idle, not done)")  # the whole
        else:  # lesson) — the sweep's and judge's tails below ride every read either way
            out.append("A lease renews on every scored compile of the claim: soonest-expiring first above, and "
                       "the ones near zero are idle, not done. claim_function never hands out a held function.")
        return "\n".join(out + ([""] + tails if tails else []))

    def _waits_tag(self, r) -> str:
        """J12: a held claim's waits tag, one clause on the my_claims row: what it waits for (and the
        road out — the unlock by name), or what waits on it (the leverage — a match unblocks them
        all). Empty for a plain claim. The churn evidence: a worker could hold a waiter or the
        unlock itself and never see which side of the wait it was on; the row it reads every
        claim-loop is where that belongs."""
        waiter = self.store.one(
            "SELECT n.name AS need FROM waits w JOIN functions n ON n.id = w.needs_id "
            "WHERE w.function_id=? AND n.status != 'matched'", r["fid"])
        if waiter is not None:
            if self.fast:  # J14: the tag is the fact (what it waits for, the road in)
                return f" - waits until {waiter['need']} matches (claim_function(function=\"{waiter['need']}\"))"
            return (f" - waits until {waiter['need']} matches (bank a best here or take the real road: "
                    f"claim_function(function=\"{waiter['need']}\"))")
        wk = self.store.one(
            "SELECT COUNT(*) AS n, MIN(b.name) AS one FROM waits w JOIN functions b ON b.id = w.function_id "
            "WHERE w.needs_id=? AND b.status = 'open'", r["fid"])
        if wk and wk["n"]:
            if self.fast:  # the leverage without its sentence
                return f" - {wk['n']} function(s) wait on it ({wk['one']}, ...)"
            return (f" - {wk['n']} function(s) wait on it ({wk['one']}, ...): a match here unblocks them, "
                    "and it sits at the queue's front until it lands")
        return ""

    def my_claims(self, agent: Agent, project: str | None = None) -> str:
        """Your row of the fleet's board (U7): what THIS agent holds, in list_claims' wording, so a worker
        asking "what do I hold" gets it in fleet terms without knowing its own label (agents' names carry
        model suffixes; a worker label narrows the board, this needs none). The sweep runs at read time
        exactly as the board's does: an expired lease is nobody's hold before it answers here too."""
        proj = self._project(project)
        with self.store.tx() as db:  # the same read-time sweep the board runs: nobody's hold shows here
            swept = self._expire_claims(db)
        swept_here = []
        if swept:  # J44: the judge pays once (87th patch)
            _names_here = {r["name"] for r in self.store.all(
                "SELECT name FROM functions WHERE project_id=? AND name IN (" + ",".join("?" * len(swept)) + ")",
                proj["id"], *swept)}
            swept_here = [n for n in swept if n in _names_here]
        rows = self.store.all(
            "SELECT f.id AS fid, f.name AS fn, f.status AS status, f.n_insns AS insns, c.claimed_at AS claimed, "
            "c.expires_at AS expires, f.vram AS vram FROM claims c JOIN functions f ON f.id=c.function_id "
            "WHERE c.agent_id=? AND f.project_id=? ORDER BY c.expires_at", agent.id, proj["id"])
        now = time.time()
        if not rows:
            out = [f"You hold no claim in {proj['slug']}."]
            if swept_here:
                out.append(f"Your last one ({', '.join(swept_here[:6])}) was just swept: its lease expired "
                           "unanswered, that function is claimable again (you or anyone).")
            out.append("claim_function with no function named gets you one from the queue; "
                       "list_claims() shows the whole board with the sweep's and the judge's latest lines.")
            return "\n".join(out)
        out = [f"### Your claims in {proj['slug']} ({len(rows)})"]
        for r in rows:
            left = max(0, int(r["expires"] - now))
            if self.fast:  # J14: five claims taught the renewal law five times — the fact stays
                out.append(f"- {r['fn']} ({r['insns']} insns, {r['status']}): lease "
                           f"{left // 60} min {left % 60} s left (claimed {_ago(r['claimed'])})"
                           + (" (expiring)" if left < 180 else "")  # J17: the same flag
                           + self._waits_tag(r))
            else:
                out.append(f"- {r['fn']} ({r['insns']} insns, {r['status']}): lease "
                           f"{left // 60} min {left % 60} s left, every scored compile renews it "
                           f"(claimed {_ago(r['claimed'])})"
                           + (" (expiring)" if left < 180 else "")  # J17: the same flag the board wears
                           + self._waits_tag(r))
        fed = []                                   # J10: what the claims feed on the board, one line each
        rc = getattr(self, "rangechecks", None)
        if rc is not None:
            for r in rows:
                for c in rc.feeds(proj, {"name": r["fn"], "vram": r["vram"]}) if r["vram"] is not None else []:
                    n = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
                    if self.fast:  # J14: the fast preset keeps the counts, drops the same law
                        bits = [f"{n} verdict(s) banked"] if n else []  # it printed per line —
                        bits += [f"weighed {_ago(c['t'])} ago"] if c.get("t") else []  # a worker with
                        bits += [f"{c['status']}"]  # J17: and its state: tasks out or truly idle
                        fed.append(f"- {r['fn']} feeds range check #{c['id']}"   # eight feeds read
                                   + (f" ({', '.join(bits)})" if bits else ""))  # it eight times
                    else:
                        fed.append(f"- {r['fn']} feeds range check #{c['id']}"
                                   + (f" ({n} verdict(s) banked)" if n else "")
                                   + ": a match inside your lease weighs it, and try_compiler probes feed it too"
                                   + (f" - it has weighed since {_ago(c.get('t'))}" if c.get("t") else "")
                                   + f" ({c['status']})")  # J17: its state: tasks out, or truly idle
        if fed:
            out.append("What your claims feed on the board (the checks your matches move):")
            out.extend(fed)
            if self.fast:  # the law once, under the list it governs
                out.append("(each check: a match inside your lease weighs it, and try_compiler probes feed it too)")
        if not self.fast:  # J13: the fast preset's row is the row, not the lesson again — my_claims
            out.append("The lease renews on every scored compile of the claim; claim_function with no function "  # is the loop's
                       "named renews it and returns the same brief. list_claims() shows the whole board.")  # every-turn read
        return "\n".join(out)

    def compare_projects(self, project: str | None, reference: str = "", delta: str = "0") -> str:
        """One project checked against another: the stack (X1). This project's functions against the reference's,
        paired by address (this vram minus the reference's, the same delta convention record_twin stores) and
        read in five buckets: byte-identical instruction streams (the strongest twins there are), matched in the
        reference but not here (their matched C is the feedstock: it replays against your functions, the compiler
        resolving the moved addresses through this project's own symbols), matched here but not there (the reverse
        hand), pairs with a parked best on one side, and functions with no counterpart at this delta. Read-only:
        claims nothing, writes no events, the board and the feed are untouched. The reference is chosen here,
        per call: `reference` names the project, or the project's config key "reference" makes one the default."""
        proj = self._project(project)
        if not reference:
            cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config compares against nothing named)
            reference = str(cfg.get("reference") or "").strip()
            if not reference:
                raise NetworkError(f"pass `reference` (the project to stack against), or set {proj['slug']}'s config "
                                   f"key \"reference\" to make one the default")
        if reference == proj["slug"]:
            raise NetworkError(f"that is {proj['slug']} itself: the stack needs a DIFFERENT project to compare against")
        ref = self._project(reference)
        d = _parse_delta(delta if str(delta).strip() else "0")
        if d is None:
            d = 0
        mine = self.store.all("SELECT name, status, vram, n_insns, asm, best_source, matched_source "
                              "FROM functions WHERE project_id=?", proj["id"])
        theirs = {t["vram"]: t for t in self.store.all(
            "SELECT name, status, vram, n_insns, asm, best_source, matched_source "
            "FROM functions WHERE project_id=? AND vram IS NOT NULL", ref["id"])}
        identical, replay, reverse, parked, alone, paired_other = [], [], [], [], [], 0
        blocks = collections.defaultdict(lambda: [0, 0, 0])
        for m in sorted((f for f in mine if f["vram"] is not None), key=lambda f: f["vram"]):
            t = theirs.get(m["vram"] - d)
            blk = m["vram"] & ~0xFFFF
            if t is None:
                alone.append(m)
                blocks[blk][2] += 1
                continue
            if _same_streams(m["asm"], t["asm"]):
                identical.append((m, t))
                blocks[blk][0] += 1
            elif t["status"] == "matched" and m["status"] != "matched":
                replay.append((m, t))
                blocks[blk][1] += 1
            elif m["status"] == "matched" and t["status"] != "matched":
                reverse.append((m, t))
            elif m["best_source"] or t["best_source"]:
                parked.append((m, t))
            else:
                paired_other += 1
        novram = sum(1 for f in mine if f["vram"] is None)
        n_addr = len(identical) + len(replay) + len(reverse) + len(parked) + len(alone) + paired_other
        out = [f"### {proj['slug']} against {ref['slug']} (delta {_fmt_delta(d)})"]
        if not theirs or not mine:
            empty = ref["slug"] if not theirs else proj["slug"]
            return "\n".join(out + [f"Nothing to stack against: no functions on record in {empty}."])
        out.append(f"- {len(identical)} of {n_addr} byte-identical by address: instruction streams equal, "
                   "immediates masked (the strongest twins two builds can share)")
        out.append(f"- {len(replay)} matched in {ref['slug']} but not here: their matched C replays against "
                   "your functions (it is the feedstock; the compiler resolves the moved addresses through "
                   "this project's own symbols)")
        out.extend(f"  - {m['name']} ({m['n_insns']} insns)" +
                   (f" (there: {t['name']})" if t["name"] != m["name"] else "")
                   for m, t in replay[:12])  # J32: one extend carries the rows
        if len(replay) > 12:
            out.append(f"  ... plus {len(replay) - 12} more in vram order")
        out.append(f"- {len(reverse)} matched here that {ref['slug']} lacks (the reverse hand: it can stack "
                   "this project the same way)")
        out.append(f"- {len(parked)} paired with a parked best on one side (resubmit candidates, not matches)")
        out.append(f"- {len(alone)} with no counterpart at this delta: not every address lines up between two "
                   "builds, and the identical count above is what says which do")
        if novram:
            out.append(f"- {novram} without vram (no address arithmetic: fork functions; not comparable this way)")
        for blk in sorted(blocks):
            i, r, a = blocks[blk]
            detail = ", ".join(f"{n} {label}" for label, n in
                               (("identical", i), ("replay candidates", r), ("no counterpart", a)) if n)
            if detail:
                out.append(f"0x{blk:X} block: {detail}")
        out.append("compare_projects(delta=...) re-runs the stack at another offset (the two builds' base "
                   "difference, this vram minus the reference's). Reading changed nothing: no claims, no events, "
                   "the board and the feed are exactly as they were.")
        return "\n".join(out)

    def replay_from(self, agent: Agent, project: str | None, function: str, reference: str,
                    ref_function: str = "", delta: str = "0") -> dict:
        """The stack's feedstock in one call (X2): the reference project's matched (or parked-best) C for this
        function's counterpart, compiled and scored under THIS project's judge — a judged attempt in every
        bookkeeping sense: the claim discipline names the function it took a lease on, a score renews that lease,
        a match is recorded with its event exactly as own-grown work. It is never confused with try_compiler
        (that only COMPARES): this spends the compile, and says where the source came from. The counterpart
        resolves by address (this vram minus the reference's, the stack's delta) or by ref_function when the
        two builds name it differently; a replay never invents source: the reference either holds one, or the
        answer says so."""
        proj = self._project(project)
        if reference == proj["slug"]:
            raise NetworkError(f"that is {proj['slug']} itself: a replay needs a DIFFERENT project's source")
        ref = self._project(reference)
        d = _parse_delta(delta if str(delta).strip() else "0")
        if d is None:
            d = 0
        fn = self._function(function, proj["slug"])
        row = None
        if fn["vram"] is not None:
            row = self.store.one("SELECT name, status, matched_source, best_source, matched_agent_id "
                                 "FROM functions WHERE project_id=? AND vram=?", ref["id"], fn["vram"] - d)
        if ref_function:
            row = self.store.one("SELECT f.name AS name, f.status AS status, f.matched_source AS matched_source, "
                                 "f.best_source AS best_source, f.matched_agent_id AS matched_agent_id "
                                 "FROM functions f JOIN projects p ON p.id=f.project_id "
                                 "WHERE p.slug=? AND f.name=?", ref["slug"], ref_function)
            if row is None:
                raise NetworkError(f"no function {ref_function!r} in {ref['slug']}: check its name")
        elif row is None:
            raise NetworkError(f"no counterpart for {fn['name']} in {ref['slug']} at this delta: "
                               f"compare_projects(reference=\"{ref['slug']}\") shows the whole stack, "
                               "or name one with ref_function")
        source = row["matched_source"] or row["best_source"]
        if not source:
            raise NetworkError(f"{ref['slug']}'s {row['name']} holds no matched or best source: nothing to "
                               f"replay (compare_projects shows the pairs that have one; this counterpart may "
                               "simply not be done over there)")
        if row["matched_source"]:
            head = (f"The replay: {ref['slug']}'s {row['name']}, matched there"
                    + (f" by {self._agent_name(row['matched_agent_id'])}" if row["matched_agent_id"] else "")
                    + ", compiled against this project's own symbols:\n\n")
        else:
            head = (f"The replay: {ref['slug']}'s {row['name']}, its parked best there (not a final match "
                    "there either: score it here before it counts), compiled against this project's own "
                    "symbols:\n\n")
        res = self.attempt(agent, fn["name"], source, proj["slug"])
        text = head + res["text"]
        if res["score"] is not None and not res["matched"]:
            text += ("\nA near-miss on a replay usually means the two builds move an address differently: "
                     "last_diff shows the differing rows, and try_compiler probes a spelling for free "
                     "(it only compares).")
        return {**res, "text": text}

    def replay_sweep(self, agent: Agent, project: str | None, reference: str, start: str = "",
                     limit: str = "", delta: str = "0") -> str:
        """The replay at fleet scale (X3): every open function here, in vram order, replayed from the reference —
        one judged compile per candidate, one digest for the whole run. Each spent compile is everything
        replay_from is (self.attempt: claim, lease, bests, events, the E2 tail), and nothing else: the sweep
        releases each lease the app's own way (straight release: one compile is a probe, not a claim to hold)
        so the run never pins the fleet's board. The walk classifies the whole rest of the board for free —
        no counterpart at this delta, reference holds no source, another agent's claim stood — and lists rather
        than guesses; near-misses get a "replay" fact saying the wording, and their C parks as the function's
        best where it improved (the digest's park count). Cursor: the digest names where the run's compiles
        stopped (start= resumes after it), the spend is reported up front, and the ISO-onboarding run is the
        recipe in the knowledge docs, never app code."""
        proj = self._project(project)
        if reference == proj["slug"]:
            raise NetworkError(f"that is {proj['slug']} itself: a replay needs a DIFFERENT project's source")
        ref = self._project(reference)
        d = _parse_delta(delta if str(delta).strip() else "0")
        if d is None:
            d = 0
        try:
            cap = int(str(limit).strip() or "10")
        except ValueError:
            raise NetworkError("limit: a number of judged compiles per run (empty is the default 10)") from None
        if cap < 1:
            raise NetworkError("limit: at least one judged compile per run (empty is the default 10)")
        past = -(1 << 62)
        if str(start).strip():
            s = self._function(str(start).strip(), proj["slug"])
            if s["vram"] is None:
                raise NetworkError(f"start: {s['name']} has no vram; the sweep walks addresses in vram order")
            past = s["vram"]
        now = time.time()
        with self.store.tx() as db:
            self._expire_claims(db)
            held = db.execute("SELECT f.name AS name, c.claimed_at AS claimed FROM claims c "
                              "JOIN functions f ON f.id=c.function_id WHERE c.agent_id=?",
                              (agent.id,)).fetchall()
        if held:
            said = ", ".join(f"{r['name']} (claimed {int((now - (r['claimed'] or now)) / 60)} min ago)"
                             for r in held)
            raise NetworkError(f"your claim is on {said}: the sweep leases each function it replays "
                               "(and releases it after), so work on that one first — release_function it "
                               f"(with notes), or replay_from(function=\"{held[0]['name']}\") scores just that "
                               "one; claim_function with no function named returns the claim you hold with "
                               "its brief, so the refusal needs no diagnosing")
        theirs = {t["vram"]: t for t in self.store.all(
            "SELECT name, vram, matched_source, best_source FROM functions "
            "WHERE project_id=? AND vram IS NOT NULL", ref["id"])}
        claims = {c["function_id"]: c["agent_id"] for c in self.store.all(
            "SELECT c.function_id AS function_id, c.agent_id AS agent_id FROM claims c "
            "JOIN functions f ON f.id=c.function_id WHERE f.project_id=?", proj["id"])}
        matched, near, missed, unstart, skipped = [], [], [], [], []
        no_twin, no_src, spent, parked, remaining, cursor = 0, 0, 0, 0, 0, ""
        judge = ""
        rides = []  # (fn, source, before, counterpart): the batch's judged compiles, vram order, up to the cap
        for fn in self.store.all("SELECT id, name, vram, project_id, best_source FROM functions "
                                 "WHERE project_id=? AND status='open' AND vram IS NOT NULL ORDER BY vram",
                                 proj["id"]):
            if fn["vram"] <= past:
                continue
            holder = claims.get(fn["id"])
            if holder is not None and holder != agent.id:
                skipped.append(f"{fn['name']} (claimed by {self._agent_name(holder)})")
                continue
            t = theirs.get(fn["vram"] - d)
            if t is None:
                unstart.append(f"{fn['name']} (no counterpart at this delta)")
                no_twin += 1
                continue
            source = t["matched_source"] or t["best_source"]
            if not source:
                unstart.append(f"{fn['name']} ({ref['slug']}'s {t['name']} holds no source)")
                no_src += 1
                continue
            if len(rides) >= cap:
                remaining += 1
                continue
            rides.append((fn, source, fn["best_source"], t))  # J55: the ride reads the row it already
            # walked (the outer SELECT carries best_source) - one lease loop once paid a store.one
            # round trip PER RIDE, forty lookups on a forty-ride sweep for bytes already in hand
        # J54: the checks ride together (97th patch) - a fleet-sized sweep leases its whole batch up
        # front (one claim walk, the agent's one-claim law kept: each attempt finds its own lease
        # waiting) and the judged compiles ride the judge lanes together, the fold back in vram
        # order keeping every book the serial walk kept; a small sweep (a handful of candidates)
        # stays exactly the one-at-a-time road it always was. A lane that dies hands back every
        # lease the fold never reached, so the batch never pins the fleet's board.
        results = None
        leased = len(rides) > 3  # J55: the walk knows which batch holds leases (the serial road pre-leases nothing)
        folded = 0
        try:
            if len(rides) > 3:
                with self.store.tx() as db:
                    now = time.time()
                    for fn, _, _, _ in rides:
                        db.execute("INSERT INTO claims VALUES(?,?,?,?)", (fn["id"], agent.id, now, now + self.claim_ttl))
                        self._event(db, proj["id"], agent.id, "claim", fn["name"])
                results = self.judge_wide([lambda fn=fn, source=source: self.attempt(agent, fn["name"], source,
                                                                                     proj["slug"])
                                           for fn, source, _, _ in rides])
            for (fn, source, before, t), res in zip(rides, results if results is not None else [None] * len(rides)):
                if res is None:
                    res = self.attempt(agent, fn["name"], source, proj["slug"])
                spent += 1
                cursor = fn["name"]
                if not judge:
                    judge = self.judge_tail(fn)
                if res["matched"]:
                    matched.append(f"{fn['name']} ✅ ({ref['slug']}'s {t['name']})")
                elif res["score"] is None:
                    missed.append(f"{fn['name']} ({ref['slug']}'s {t['name']} didn't compile here)")
                    self._sweep_release(agent, proj, fn,
                                        f"replay sweep: {ref['slug']}'s {t['name']} doesn't compile against this "
                                        "project's symbols (the log is in its attempt history)")
                else:
                    near.append(f"{fn['name']}: score {res['score']} — {ref['slug']}'s {t['name']}")
                    self.set_fact(agent, proj["slug"], fn["name"], "replay",
                                  f"{ref['slug']}'s {t['name']} replayed: score {res['score']}, not a match. "
                                  "A near-miss on a replay usually means the two builds move an address "
                                  "differently: last_diff shows the differing rows, and try_compiler probes a "
                                  "spelling for free (it only compares).")
                    self._sweep_release(agent, proj, fn,
                                        f"replay sweep: {ref['slug']}'s {t['name']} scored {res['score']} here (a "
                                        "near-miss; the fact \"replay\" says what to look at)")
                    after = self.store.one("SELECT best_source FROM functions WHERE id=?", fn["id"])["best_source"]
                    if after == source and before != source:
                        parked += 1
                    folded += 1
        except BaseException:
            if results is not None:  # the leased batch: every lease the fold never reached goes back now
                for fn, _, _, _ in rides[folded:]:
                    try:
                        self._sweep_release(agent, proj, fn, "replay sweep: the run stopped, its lease goes back")
                    except Exception:  # noqa: BLE001  the cleanup never masks the death that caused it
                        log.info("replay sweep: a lease of %s could not be released", fn["name"])
            elif leased:  # J55: the judge lanes themselves died (results never landed, the fold reached
                # nothing) - the whole pre-leased batch goes back NOW, not at the 30-min lease walk:
                # a 40-ride sweep once pinned 40 functions for half an hour because one compile raised
                for fn, _, _, _ in rides:
                    try:
                        self._sweep_release(agent, proj, fn, "replay sweep: the judge lanes died, its lease goes back")
                    except Exception:  # noqa: BLE001  the cleanup never masks the death that caused it
                        log.info("replay sweep: a lease of %s could not be released", fn["name"])
            raise
        one, many = ("" if n == 1 else "s" for n in (spent, parked))
        out = [f"### The replay sweep: {proj['slug']} from {ref['slug']} (delta {_fmt_delta(d)})",
               f"- {spent} judged compile{one} spent (limit {cap})"]
        out.append(f"- matched straight off: {len(matched)} (the reference's C landed byte-identical here; "
                   "each recorded on the feed)")
        out += [f"  - {line}" for line in matched[:12]]
        out.append(f"- near-missed: {len(near)} — {parked} new best{many} parked, each with a \"replay\" "
                   "fact (last_diff shows the rows, try_compiler probes a spelling for free)")
        out += [f"  - {line}" for line in near[:12]]
        if missed:
            out.append(f"- didn't compile here: {len(missed)} (the donor C doesn't build against this "
                       "project's symbols; each log is in its attempt history)")
            out += [f"  - {line}" for line in missed[:12]]
        out.append(f"- unstartable: {no_twin} with no counterpart at this delta, {no_src} where {ref['slug']} "
                   "holds no source (listed, not guessed)")
        out += [f"  - {line}" for line in unstart[:12]]
        if skipped:
            out.append(f"- skipped, another agent's claim stood: {len(skipped)} (never fought)")
            out += [f"  - {line}" for line in skipped[:12]]
        if judge:
            out.append(f"- each score {judge}")
        if cursor and remaining:
            out.append(f"continue with replay_sweep(reference=\"{ref['slug']}\", start=\"{cursor}\", "
                       f"delta=\"{_fmt_delta(d)}\") — {remaining} more candidate"
                       + ("s" if remaining != 1 else "") + " in vram order")
        else:
            out.append(f"the run reached the end of {proj['slug']}'s open functions: nothing more to replay "
                       f"from {ref['slug']} at this delta")
        return "\n".join(out)

    def _sweep_release(self, agent: Agent, proj, function, notes: str) -> None:
        """Release the swept function the app's own way (the room host's straight-to-release path): the sweep's
        lease is one compile, a probe, not a claim to hold — so the next agent's claim_function finds the
        function free, with the sweep's notes and its parked best."""
        row = self.store.one("SELECT agent_id FROM claims WHERE function_id=?", function["id"])
        if row is not None and row["agent_id"] == agent.id:
            self.release(agent, function["name"], notes, proj["slug"])

    def park_warning(self, fn) -> str:
        """W7: the prose-park gap, closed honestly — a function heavily attempted by the app's OWN stored
        attempt count (never note-prose parsing) with no wall fact on record is the shape the fleet kept
        regrinding: parking is a fact, d4-4's prose lived only in notes, and the queue kept re-handing what
        three workers had given up on. A warning, never a silent exclusion: the function stays open, the
        hands-free queue keeps handing it (P1's rule: only a wall parks), and a finisher claiming by name is
        never blocked — the line says what the next worker owes it: one honest gate-compile, then a wall
        with its why and unlock, or a real improvement on the banked best."""
        if fn["status"] == "matched":
            return ""
        walled = self.store.one("SELECT value FROM facts WHERE function_id=? AND key='wall'", fn["id"])
        n = fn["attempts"] or 0
        if walled is not None or n < HEAVY_ATTEMPTS:
            return ""
        return (f"❗ heavily attempted: {n} stored attempts and no wall fact on record. Gate-compile once (a "
                "verbatim resubmit costs nothing), then either mark_wall with why and unlock, or improve on the "
                "banked best — the queue keeps re-handing this one until somebody parks it honestly.")

    def wall_line(self, fn) -> str:
        """The function's wall, as one line its briefs and compile results carry (empty: none)."""
        row = self.store.one("SELECT value FROM facts WHERE function_id=? AND key='wall'", fn["id"])
        if row is None or fn["status"] == "matched":
            return ""
        return (f"❗ WALL — {row['value']}. 0 is not reachable in C under this judge until it lifts: don't burn "
                f"judged compiles here, record the wall's recipe instead and resubmit when it clears "
                f"(mark_wall(resolved=true) then).")

    def judge_info(self, project: str | None, function: str) -> str:
        """What judges this function's compiles, in one place: the attribution's toolchain and flags (its applied
        range's, or the project's default), the range checks still weighing spans over it, the open suggestions
        that would change it, and whether its best attempt is marked stale by a judge change. The preflight read
        before spelling-hunting under a foreign range."""
        proj = self._project(project)
        fn = self._function(function, proj["slug"])
        cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config weighs an empty list)
        vram = fn["vram"]
        own = compiler_for(cfg, vram)
        rng = next((r for r in (cfg.get("compiler_ranges") or []) if vram is not None and r["start"] <= vram < r["end"]),
                   None)
        checks = [c for c in (cfg.get("range_checks") or []) if c.get("status") in ("checking", "waiting")
                  and any(sp[0] <= vram < sp[1] for sp in c.get("spans", []) if vram is not None)]
        sugg = [s for s in (cfg.get("suggestions") or []) if s.get("status") == "open"
                and (not s.get("ranges") or any(a <= vram < b for a, b in s["ranges"] if vram is not None))]
        lines = [f"### Judge of {fn['name']}",
                 f"every compile_and_diff of it is built and scored with {own['toolchain']} {' '.join(own['flags'])}, "
                 + (f"its applied range 0x{rng['start']:X}-0x{rng['end']:X}" if rng
                    else "the project's default attribution (no applied range covers it)"
                    + ("; it has no vram, so ranges never apply to it" if vram is None else "")),
                 "try_compiler only COMPARES with another compiler; suggest(compiler=..., flags=..., "
                 "source=<the C that matched with it>, ranges=[[start, end], ...]) is how this judge changes"]
        for c in checks[:6]:                  # J17: a span can carry a dozen twins; the read stays
            over = (f"over 0x{c['spans'][0][0]:X}-0x{c['spans'][-1][1]:X} " if c.get("spans") else "")
            bank = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
            lines.append(f"- range check #{c['id']} is weighing {c['toolchain']} {' '.join(c['flags'])} {over}"
                         f"({c['status']}"
                         + (f", weighing since {_ago(c['t'])}" if c.get("t") else "")  # J11: its age
                         + (f", {bank} verdict(s) banked" if bank else "")  # J11: its distance
                         + "): apply nothing yet, "
                         "it confirms or rejects the range before anything is judged with it")
        if len(checks) > 6:
            lines.append(f"(+{len(checks) - 6} more check(s) still weigh over it: decisions() ranks them all)")
        for s in sugg[:6]:                    # J17: same law, same reason, the board is decisions()
            lines.append(f"- open suggestion: {s.get('toolchain') or '(setup)'} {' '.join(s.get('flags') or [])}"
                         + "".join(f" 0x{a:X}-0x{b:X}" for a, b in s.get("ranges", []))
                         + f": {_clip(s.get('text', ''), 150)} (the user applies or dismisses it in the app)")
        if len(sugg) > 6:
            lines.append(f"(+{len(sugg) - 6} more open suggestion(s) over it: decisions() shows every one)")
        row = self.store.one("SELECT value FROM facts WHERE function_id=? AND key='judge-changed'", fn["id"])
        if row is not None and fn["status"] != "matched":
            lines.append(f"❗ {row['value']}. Its banked best and scores were judged with the old one: treat them "
                         "as a lead, not a verdict; history() re-anchors as the new judge's compiles land")
        if not checks and not sugg and row is None:
            lines.append("nothing is in flight or stale: this judge holds until a suggestion or range check changes it")
        return "\n".join(lines)

    def export_status(self, project: str | None = None) -> str:
        """W10: the export tree's dry-run census — how ready this decompilation is as the rebuildable source tree
        export.py writes, without writing one or building anything. The endgame read: the matched fraction overall,
        per module (the unit column the map and briefs already group by), naming coverage (the auto labels the
        export would carry as-is: the rename_symbol queue), and the last export's verify state when the project's
        save has one. All of it from the store the pages already show — a fork's truth stays its source tree; this
        census says the same numbers for what it banks."""
        from .rom.symbols import AUTO_NAME
        proj = self._project(project)
        rows = self.store.all(
            f"SELECT unit AS unit, COUNT(*) AS total, SUM(status='matched' AND NOT {SET_ASIDE}) AS matched, "
            f"SUM(CASE WHEN status='matched' AND NOT {SET_ASIDE} THEN size ELSE 0 END) AS mbytes, "
            f"SUM(size) AS bytes FROM functions WHERE project_id=? AND {IN_BUILD} AND NOT {SET_ASIDE} "
            "AND (size IS NULL OR size > 0) GROUP BY unit ORDER BY bytes DESC, unit", proj["id"])
        if not rows:
            return (f"No function in {proj['slug']} yet: the census reads the store the export would build from, "
                    "and it's empty.")
        total = sum(r["total"] for r in rows)
        matched = sum(r["matched"] for r in rows)
        tbytes = sum(r["bytes"] or 0 for r in rows)
        mbytes = sum(r["mbytes"] or 0 for r in rows)
        aside = self.store.one(f"SELECT {PROGRESS_COLUMNS} FROM functions WHERE project_id=? AND {IN_BUILD}",
                               proj["id"])["set_aside"] or 0
        names = self.store.all(f"SELECT name FROM functions WHERE project_id=? AND {IN_BUILD}", proj["id"])
        auto_fn = [r["name"] for r in names if AUTO_NAME.match(r["name"])]
        data_syms = self.store.all("SELECT name FROM symbols WHERE project_id=?", proj["id"])
        auto_data = [r["name"] for r in data_syms if AUTO_NAME.match(r["name"]) and not r["name"].startswith("loc_")]
        lines = [f"### Export readiness of {proj['slug']}: the dry-run census (nothing written, nothing built)",
                 f"{matched} of {total} functions matched ({matched * 100.0 / total:.1f}%), "
                 f"{mbytes} of {tbytes} bytes of the game's own code"
                 f" ({(mbytes * 100.0 / tbytes):.1f}%); {aside} set aside (out of the census like out of the pages)."]
        if auto_fn:
            lines.append(f"Naming: {len(auto_fn)} function(s) still carry auto labels "
                         f"({', '.join(auto_fn[:3])}{'...' if len(auto_fn) > 3 else ''}), exported as-is — "
                         f"rename_symbol retires each; {len(auto_data)} data symbol(s) are auto-named "
                         "(D_088..-style, exported as-is).")
        elif auto_data:
            lines.append(f"Naming: every function carries its real name; {len(auto_data)} data symbol(s) are "
                         "auto-named (D_088..-style, exported as-is; rename_symbol retires each).")
        else:
            lines.append("Naming: every function and data symbol carries its real name.")
        lines.append("By module (unit: matched/total, matched bytes of total):")
        lines.extend(f"- {(r['unit'] or '(no unit named)')}: {r['matched']}/{r['total']}, "
                     f"{(r['mbytes'] or 0)} of {(r['bytes'] or 0)} bytes" for r in rows)  # J32: one extend carries the rows
        cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config exports the last remembered build)
        last = cfg.get("export") or {}
        if last:
            when = _ago(last["t"]) if last.get("t") else "?"
            verified = ("rebuilds byte-identical" if last.get("identical")
                        else "did NOT rebuild identical" if last.get("identical") is False
                        else f"verify state: {last.get('identical')}")
            lines.append(f"Last export: {verified}, matched then: {last.get('matched')} ({when}, at "
                         f"{last.get('path')}).")
        else:
            lines.append("No export yet: export from the app writes the tree, and this line carries its verify "
                         "state after.")
        return "\n".join(lines)

    def walls(self, project: str | None = None) -> str:
        """The wall-to-unlock ledger: every walled function grouped by the unlock its wall names, the waits that
        used to live in prose as one to-do list. Each group counts its parked bests (the banked C that resubmits
        verbatim once the unlock lands, then mark_wall(resolved=true) on what clears); an unlock naming "#NN" is
        cross-referenced against the project's live suggestions and range checks, so a group whose unlock already
        settled says so. project_info points here with the totals."""
        proj = self._project(project)
        rows = self.store.all(
            "SELECT f.name AS fn, f.best_score AS best_score, f.best_source AS best_source, "
            "f.attempts AS attempts, k.value AS wall, k.agent_id AS agent_id, k.created_at AS created_at "
            "FROM facts k JOIN functions f ON f.id=k.function_id "
            "WHERE k.key='wall' AND f.project_id=? AND f.status!='matched' ORDER BY f.name", proj["id"])
        if not rows:
            return (f"No walls in {proj['slug']}: nothing is parked. mark_wall(function, kind, why, unlock=...) "
                    f"declares what no C can reach 0 on yet (walls never block anything); this board is the "
                    f"to-do list those walls make together.")
        # J19: parse guard (a corrupt config groups nothing)
        cfg = _parsed_config(proj["config"])  # J44: the judge pays once (87th patch)
        ids = sorted({r["agent_id"] for r in rows if r["agent_id"] is not None})
        names = {a["id"]: a["name"] for a in self.store.all(
            "SELECT id, name FROM agents WHERE id IN (" + ",".join("?" * len(ids)) + ")", *ids)} if ids else {}
        groups: dict[str, dict] = {}
        for r in rows:
            head, unlock = r["wall"], ""
            if " (unlock: " in r["wall"]:
                head, unlock = r["wall"].rsplit(" (unlock: ", 1)
                if unlock.endswith(")"):               # mark_wall wraps it in (unlock: ...) exactly once
                    unlock = unlock[:-1]
            key = unlock.strip() or "\0"               # sort key: no-unlock groups last
            g = groups.setdefault(key, {"unlock": unlock.strip(), "fns": []})
            g["fns"].append((r, head))
        parked_total = sum(1 for r in rows if r["best_source"])
        ordered = sorted(groups.values(),
                         key=lambda g: (g["unlock"] == "", -sum(1 for r, _ in g["fns"] if r["best_source"]),
                                        -len(g["fns"]), g["unlock"].lower()))
        lines = [f"### Walls of {proj['slug']}: {len(rows)} function(s) behind {len(groups)} unlock(s), "
                 f"{parked_total} parked best(s) resubmit-ready",
                 "when an unlock lands: compile_and_diff each parked best verbatim, mark_wall(resolved=true) "
                 "on what clears, re-wall what doesn't",
                 "harvest_walls() cashes this itself now: at every boot and the moment a range check confirms, "
                 "the app resubmits every landed group's parked bests (wall_harvest's zero is its documented off)"]
        for g in ordered:
            unlock, fns = g["unlock"], g["fns"]
            parked = sum(1 for r, _ in fns if r["best_source"])
            if not unlock:
                lines += ["", f"(no unlock named yet) — {len(fns)} function(s): re-mark these with an unlock "
                               '(mark_wall unlocks read "suggestion #28", "range check #47", '
                               '"toolchain gcc-3.4") so they join a to-do list:']
            else:
                lines += ["", f"{unlock} — {len(fns)} function(s), {parked} parked best(s) resubmit-ready:"]
            lines.extend(self._unlock_status_lines(cfg, unlock))
            if parked and not (unlock and self._unlock_landed(cfg, unlock)):  # W8: a parked best is aimable while the unlock waits; J26: once it lands the harvest cashes it — deep_permute would re-aim what already goes out
                lines.append(f"  deep_permute('{fns[0][0]['fn']}', budget) can aim the app's bounded search at "
                             "that parked best while this unlock waits (its own claim, refused while another "
                             "holds the function; a 0 it finds is a match through the judge)")
            for r, head in fns:
                by = (f"by {names.get(r['agent_id'], '?')}, {_ago(r['created_at'])}"
                      if r["agent_id"] is not None else "?")  # J44: the judge pays once (87th patch)
                if r["best_source"]:
                    tail = f"best {r['best_score']} parked ({r['attempts']} attempts): its banked C resubmits verbatim"
                elif r["attempts"]:
                    tail = f"{r['attempts']} attempts, no best banked: re-derive from the recipe when it clears"
                else:
                    tail = "no compile burned here yet: decode per the recipe when the unlock lands"
                lines.append(f"- {r['fn']}: {head} — {tail} ({by})")
        return "\n".join(lines)

    @staticmethod
    def _unlock_status_lines(cfg: dict, unlock: str) -> list[str]:
        """What the app knows right now about an unlock its walls name: "#NN" is matched against the project's
        suggestions and range checks (still open, in flight, or settled); anything else is a user-side step the
        app cannot watch. J26 (the unlock's truth): one state, one sentence - the walls-harvest fleet's workers
        resubmitted parked bests behind unlocks that never landed (a check confirmed without its range ever
        applied, or dead as a quirk) and each learned it with a scored compile; a check's confirmation and its
        application are two facts, a quirk never lands, and a merged check rides its keeper's row."""
        ids = _RE19_FINDALL_5.findall( unlock)
        if not ids:
            return []
        low = unlock.lower()
        out = []
        for sid in dict.fromkeys(ids):                  # each id once, in order
            line = None
            if "range" in low:
                c = next((c for c in (cfg.get("range_checks") or []) if str(c.get("id")) == sid), None)
                if c is not None and c.get("status") in ("checking", "waiting"):
                    line = (f"- range check #{sid} is in flight ({c['status']}): its ranges apply only when it "
                            "confirms, these walls wait on it")
                elif c is not None and c.get("status") == "confirmed":
                    if Network._check_lands(cfg, c):  # J26: the attribution it promised is live - a real landing
                        line = (f"- range check #{sid} confirmed and its attribution is applied: the unlock "
                                "LANDED - the harvest cashes (or cashed) these parked bests itself, and a hand "
                                "resubmit only repeats what the app already did (a repeat costs nothing)")
                    else:  # the verdict is in, the range never went live: the apply is the user's, say so
                        line = (f"- range check #{sid} confirmed but its range is NOT applied yet: the user "
                                "applies it in the app (decisions() ranks it with the walls behind it), and "
                                "resubmitting a parked best before that apply just re-scores it under today's "
                                "judge - the moment it applies, the harvest cashes this group by itself")
                elif c is not None and c.get("status") == "quirk":
                    short = f"{c.get('toolchain') or 'the checked compiler'} {' '.join(c.get('flags') or [])}".strip()
                    line = (f"- range check #{sid} died as a quirk: this unlock never lands through it. The "
                            f"parked bests here wait on a NEW lever - a byte-matching function under {short} "
                            "re-files the attribution, or the user can re-open the range by hand - and a "
                            "verbatim resubmit now is a scored compile for nothing")
                elif c is not None and c.get("status") == "merged":
                    m = _RE26_MERGED.search(c.get("said") or "")
                    keep = f" into range check #{m.group(1)}" if m else ""
                    line = (f"- range check #{sid} merged{keep} (a twin check, same compiler and range): this "
                            "group rides the keeper's state - read the keeper's own row on this board")
                elif c is not None:
                    line = (f"- range check #{sid} is no longer in flight (status: {c.get('status')}): the "
                            "app cannot watch this one from here - walls() says what it can")
            if line is None and ("suggest" in low or "range" not in low):
                s = next((s for s in (cfg.get("suggestions") or []) if str(s.get("id")) == sid), None)
                st = s.get("status") if s is not None else None
                if st == "open":
                    line = f"- suggestion #{sid} is open: the user applies or dismisses it in the app (suggest() votes)"
                elif st == "applied":
                    line = (f"- suggestion #{sid} shows applied: the unlock LANDED - resubmit these parked bests "
                            "verbatim, then mark_wall(resolved=true) on what matches")
                elif st == "dismissed":
                    line = (f"- suggestion #{sid} was dismissed: the wall stands until new evidence lands a new unlock"
                            f"{' (its check went with it)' if any(c.get('suggestion') == s['id'] for c in (cfg.get('range_checks') or [])) else ''}")
                elif s is not None:
                    line = f"- suggestion #{sid}: status {st}"
            if line is None:
                line = (f"- no suggestion or range check #{sid} in this project's settings: a user-side step the "
                        "app cannot watch; the parked bests go out when the user says it landed")
            out.append(line)
        return out

    @staticmethod
    def _check_lands(cfg: dict, c: dict) -> bool:
        """J26 (the unlock's truth): a confirmed check lands its walls only when the attribution it promised is
        LIVE — the project's compiler_ranges carry the same toolchain and flags over the extent it confirmed
        (auto-adjust writes the row the moment the check confirms; the user's apply writes it any time after).
        The fleet's own board parked bests behind thirty-odd confirmed checks whose ranges never applied: a
        confirmation without the live attribution is a decision waiting on the user, and resubmitting under
        today's judge just re-scores the parked best."""
        rng = c.get("range")
        extent = [list(rng)] if isinstance(rng, (list, tuple)) and len(rng) == 2 else \
            [list(s) for s in (c.get("spans") or [])]
        if not extent or not c.get("toolchain"):
            return False
        live = [r for r in (cfg.get("compiler_ranges") or [])
                if r.get("toolchain") == c.get("toolchain")
                and sorted(r.get("flags") or []) == sorted(c.get("flags") or [])]
        return all(any(r["start"] <= a and b <= r["end"] for r in live) for a, b in extent)

    @staticmethod
    def _unlock_landed(cfg: dict, unlock: str) -> bool:
        """J25 (the harvest's eye), J26 (the truth): the strict landed predicate the walls() prose reads. An
        unlock that names "#NN" answers against the project's live suggestions and range checks exactly the
        way _unlock_status_lines reads them: a check still in flight keeps its group waiting, an applied
        suggestion lands it, a range check only when its confirmed attribution is LIVE in the project's
        compiler_ranges (a confirmation alone is the user's apply still waiting), and what the app cannot
        watch ("toolchain ..." names no #NN) never gets harvested by a guess. A mixed unlock lands only
        when one of its ids LANDED and none of them still waits."""
        ids = _RE19_FINDALL_5.findall(unlock)
        if not ids:
            return False
        low = unlock.lower()
        landed = waiting = False
        for sid in dict.fromkeys(ids):                  # each id once, in order
            if "range" in low:
                c = next((c for c in (cfg.get("range_checks") or []) if str(c.get("id")) == sid), None)
                if c is not None:
                    if c.get("status") in ("checking", "waiting"):
                        waiting = True
                    elif c.get("status") == "confirmed":
                        if Network._check_lands(cfg, c):
                            landed = True
                        else:  # J26: confirmed but never applied — the user owes its apply, nothing lands yet
                            waiting = True
                    continue        # a quirk or a dismissed check is not a landing and never blocked a mix
            if "suggest" in low or "range" not in low:
                s = next((s for s in (cfg.get("suggestions") or []) if str(s.get("id")) == sid), None)
                st = s.get("status") if s is not None else None
                if st == "open":
                    waiting = True
                elif st == "applied":
                    landed = True
        return landed and not waiting

    def harvest_walls(self, project: str | None = None, limit: int = 60) -> str:
        """J25 (the walls cash themselves): resubmit every parked best whose unlock has LANDED — the machine
        lane the walls() board always implied but nobody had (a landed group waited on fleet availability to
        cash it; now the app itself is that fleet). Each landed group's parked best goes out verbatim through
        the autopilot's quiet judge (its own claim while it compiles, its attempt recorded, a better score
        banked even where the match doesn't come); a match flips the function and clears its wall exactly the
        way mark_wall(resolved=True) would, and one event tells the story. Functions held by a worker are
        skipped (the quiet judge refuses a claimed function); nothing landed harvests nothing and says so.
        Runs at every boot (app/server.py) and the moment a range check confirms (app/rangecheck.py), in its
        own lanes, and never twice on one project at once (the claims table backstops the guard anyway).
        DECOMP_VIBE_WALL_HARVEST=0 — or settings wall_harvest 0/false, filled by support.harvest_on — is its
        documented off."""
        if "wall_harvest" in self.__dict__:     # build_mcp's sized read (settings first, the env overrides) when it ran
            on = self.__dict__["wall_harvest"]
        else:                                   # a boot harvest can lead build_mcp: the env's verbatim read holds
            from .app.support import harvest_on  # the lane (at call time, H8's no-cycle rule)
            on = harvest_on(None)
        if not on:
            return "the wall harvest is off (wall_harvest): its knob's zero quieted it"
        proj = self._project(project)
        busy = set(getattr(self, "_harvesting", ()) or ())   # boot harvest and a just-confirmed check never race
        if proj["id"] in busy:
            return ""
        busy.add(proj["id"])
        self._harvesting = busy
        try:
            cfg = _loads(proj["config"], {})        # parse guard: a corrupt config harvests nothing (walls() reads it the same)
            rows = self.store.all(
                "SELECT f.id AS id, f.name AS name, f.best_score AS best_score, f.best_source AS best_source, "
                "k.value AS wall FROM facts k JOIN functions f ON f.id=k.function_id "
                "WHERE k.key='wall' AND f.project_id=? AND f.status='open' AND f.best_source IS NOT NULL "
                "ORDER BY f.name", proj["id"])
            cands = []
            held = {"apply": 0, "dead": 0}   # J26: what sat this harvest out, by why (one unlock counts once)
            told: set[str] = set()
            for r in rows:
                head, unlock = r["wall"], ""
                if " (unlock: " in r["wall"]:
                    head, unlock = r["wall"].rsplit(" (unlock: ", 1)
                    if unlock.endswith(")"):         # mark_wall wraps it in (unlock: ...) exactly once
                        unlock = unlock[:-1]
                if self._unlock_landed(cfg, unlock):
                    cands.append((r, head))
                elif unlock and unlock not in told:   # J26: its check's state names why it sat out
                    told.add(unlock)
                    if "range" in unlock.lower():
                        for sid in dict.fromkeys(_RE19_FINDALL_5.findall(unlock)):
                            c = next((c for c in (cfg.get("range_checks") or []) if str(c.get("id")) == sid), None)
                            if c is None:
                                continue
                            if c.get("status") == "confirmed":              # never went live: the apply waits
                                held["apply"] += 1
                            elif c.get("status") in ("quirk", "dismissed"):  # a dead lever never lands
                                held["dead"] += 1
            truth = ""   # J26: the fleet's evidence earned this tail — it rides only when a group sat out
            bits = []
            if held["apply"]:
                bits.append(f"{held['apply']} group(s) still wait on the user's apply (a confirmed check "
                            f"whose range never went live - decisions() ranks them)")
            if held["dead"]:
                bits.append(f"{held['dead']} group(s) are dead (a quirk or a dismissed check never lands - "
                            f"walls() names the new lever)")
            if bits:
                truth = f' {"; ".join(bits)}.'  # J33: the f-string gathers the pieces
            if not cands:
                return (f"No walls to harvest in {proj['slug']}: no parked best waits on an unlock the app "
                        f"can see landed (walls() keeps the ledger; better scores bank silently there too)." + truth)
            agent, _ = self.local_agent("autopilot")
            cashed = []

            def cash(pair):   # one landed group's own try, verbatim, on the fleet's own pool
                r, _head = pair
                return self.try_quietly(agent, proj, r, r["best_source"])

            rides = cands[:max(1, limit)]
            futures = [self._pool.submit(cash, pair) for pair in rides]  # J53: the full workout at last (96th patch) - the landed groups cash together
            stop_at = time.monotonic() + max(0.0, float(os.environ.get("DECOMP_VIBE_LANE_WAIT") or 900))  # J56: every lane rides (99th patch) - the harvest's walk stops waiting too
            for (r, _head), future in zip(rides, futures):
                left = stop_at - time.monotonic()
                try:
                    res = future.result(timeout=left) if left > 0 else None   # the ledger order keeps the books: what cashed, in wall order
                except TimeoutError:   # a cash that never answered: never a hung harvest, the wall stays
                    continue
                except NetworkError:
                    continue          # a worker holds it or it is no longer open: its regular lane keeps it
                if res is None:       # the wait window closed on this ledger line: the same honesty continues
                    continue
                if res.get("matched"):
                    with self.store.tx() as db:                  # mark_wall(resolved=True)'s exact clear
                        db.execute("DELETE FROM facts WHERE function_id=? AND key='wall'", (r["id"],))
                    cashed.append(r["name"])
            if cashed:
                with self.store.tx() as db:
                    self._event(db, proj["id"], agent.id, "wall",
                                f"the harvest cashed {len(cashed)} landed wall(s) verbatim: {', '.join(cashed)}")
            return ((f"The harvest cashed {len(cashed)} wall(s) verbatim: {', '.join(cashed)}."
                     if cashed else
                     f"Harvest of {proj['slug']}: none of its {len(cands[:max(1, limit)])} landed wall(s) "
                     f"matched this pass, so the walls stand (better scores banked where its tries improved "
                     f"them; claimed functions keep their claims).") + truth)  # J26: the sits-out tail rides here too
        finally:
            busy.discard(proj["id"])
            self._harvesting = busy

    def walls_brief(self, project: str | None = None) -> str:
        """project_info's one line on the walls() ledger (empty: nothing walled to report)."""
        proj = self._project(project)
        row = self.store.one("SELECT COUNT(*) AS n FROM facts k JOIN functions f ON f.id=k.function_id "
                             "WHERE k.key='wall' AND f.project_id=? AND f.status!='matched'", proj["id"])
        if row is None or not row["n"]:
            return ""
        return (f"Walls: {row['n']} walled function(s) wait on what removes them; walls() lists the ledger "
                "(grouped by unlock, with the parked bests to resubmit when one lands).")

    def near_misses(self, project: str | None = None) -> str:
        """The near-miss funnel: every open function that already banked a best, ranked by closeness — the
        finisher queue as one read instead of orchestrator hand-work (new workers guess "smallest open
        function" because no surface ranks what is closest to 0). The free ones lead, worked top-down; a
        walled close one never hides behind the free queue's cap — it sits in its unlock's group with its
        banked best and resubmits when the unlock lands; recipe:* facts ride both as one-line hints."""
        proj = self._project(project)
        rows = self.store.all(
            "SELECT id, name AS fn, best_score AS best_score, n_insns AS n_insns, attempts AS attempts "
            "FROM functions WHERE project_id=? AND status='open' AND best_score IS NOT NULL "
            "ORDER BY CAST(best_score AS REAL)/(MAX(COALESCE(n_insns,1),1)*100) ASC, best_score ASC, name ASC",
            proj["id"])  # J44: the judge pays once (87th patch)
        if not rows:
            return (f"No near misses in {proj['slug']}: no open function has a banked best yet. compile_and_diff banks "
                    "the closest C it judges as a function's best_score, so this board fills as the fleet "
                    "works; claim from it smallest-first until then.")  # J31: the shape sharpens
        wall_of, recipes = {}, {}
        for k in self.store.all(
                "SELECT k.function_id AS fid, k.key AS key, k.value AS value FROM facts k "
                "JOIN functions f ON f.id=k.function_id WHERE f.project_id=? "
                "AND (k.key='wall' OR k.key LIKE 'recipe:%')", proj["id"]):
            if k["key"] == "wall":
                wall_of[k["fid"]] = k["value"]
            else:
                recipes.setdefault(k["fid"], []).append(f'{k["key"]}: {k["value"]}')
        def closeness(r):   # score over the function's own size (list_functions' "closest" convention)  # J31: the lane line lands
            """A row's closeness key: its best score over the function's own size, the score itself beside."""
            return (r["best_score"] / ((r["n_insns"] or 1) * 100), r["best_score"])
        def row(r, tail):   # one function's funnel line (hint: its recipe:* facts, if any are banked)  # J31: the lane line lands
            """One function's funnel line, its banked recipe hints along, the tail last."""
            pct = max(0.0, 100.0 * (1 - closeness(r)[0]))
            hint = f'; {"; ".join(sorted(recipes.get(r["id"], [])))}' if r["id"] in recipes else ""  # J33: the f-string gathers the pieces
            return (f'- {r["fn"]}: best {r["best_score"]}, {pct:.1f}% close ({r["attempts"]} attempts)'
                    f'{hint} — {tail}')
        ranked = rows  # SQL ordered the funnel: closeness, then score, then name
        free = [r for r in ranked if r["id"] not in wall_of]
        walled = [r for r in ranked if r["id"] in wall_of]
        lines = [f"### Near-miss funnel of {proj['slug']}: {len(rows)} open function(s) with a banked best "
                 f"({len(free)} free, {len(walled)} walled), closest first",
                 "finish from the top: get_function paints a target, claim_function takes it; the walled "
                 "ones resubmit their banked C when their unlock lands"]
        if free:
            lines += ["", f"{len(free)} free to finish (nothing walls them) — the finisher queue, top-down:"]
            lines.extend(row(r, f'get_function("{r["fn"]}")') for r in free[:FUNNEL_FREE])  # J31: the shape sharpens
            if len(free) > FUNNEL_FREE:   # honest tail: exact count, next name; the cap cuts only free rows
                nxt = free[FUNNEL_FREE]
                lines.append(f'- ... and {len(free) - FUNNEL_FREE} more free beyond the first {FUNNEL_FREE} '
                             f'(closest next: {nxt["fn"]}); work it with get_function("{nxt["fn"]}"), '
                             "walls() keeps every parked story")
        else:
            lines += ["", "0 free to finish: every banked best below sits behind a wall; the queue unblocks "
                           "per unlock (walls() keeps the ledger)"]
        if walled:
            groups: dict[str, dict] = {}
            for r in walled:
                head, unlock = wall_of[r["id"]], ""
                if " (unlock: " in head:  # mark_wall wraps it in (unlock: ...) exactly once
                    head, unlock = head.rsplit(" (unlock: ", 1)
                    if unlock.endswith(")"):
                        unlock = unlock[:-1]
                key = unlock.strip() or "\0"  # sort key: no-unlock groups last
                groups.setdefault(key, {"unlock": unlock.strip(), "fns": []})["fns"].append((r, head))
            cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config orders the groups it found)
            ordered = sorted(groups.values(), key=lambda g: (g["unlock"] == "", g["unlock"].lower()))
            for g in ordered:
                unlock, fns = g["unlock"], g["fns"]
                if not unlock:
                    lines += ["", "(no unlock named yet) — the walled near misses without a to-do list; "
                                     "re-mark them with an unlock (mark_wall) so they join one:"]
                else:
                    lines += ["", f"{unlock} — {len(fns)} walled near miss(es) with banked bests (they "
                                    "resubmit verbatim when it lands):"]
                lines.extend(self._unlock_status_lines(cfg, unlock))
                lines.extend(f'{row(r, "resubmits verbatim when the unlock lands")} [{head}]' for r, head in fns)  # J31: the shape sharpens
        return "\n".join(lines)

    def record_timing(self, slug: str, name: str, ms: float, function: str = "") -> None:
        """One tool call's wall time into the ring (tools._invoke's timing wrapper banks every call,
        failures included — a call the fleet waited on is a call worth timing): the tool's name, its
        lane, its milliseconds, the function it named. In memory only, lock-guarded, the last
        TIMINGS_KEPT rows per project; a restart wipes the ring, and the store never sees it."""
        with self._timings_lock:
            ring = self._timings.get(slug)
            if ring is None:
                ring = self._timings[slug] = collections.deque(maxlen=TIMINGS_KEPT)
            ring.append((_timing_lane(name), name, ms, function, time.time()))

    def _timing_lines(self, slug: str) -> list[str]:
        """(H2) the meter's response-times tail: p50/p95 per lane and the slowest recent call with its
        function, read off the in-memory ring — measured through the real call path (the forced sync
        pair rides the number on purpose: it is the cost H3 wants before/after evidence for), honest
        about being this-process-only, and absent a lane it says nothing rather than a zero."""
        with self._timings_lock:
            rows = list(self._timings.get(slug, ()))
        lines = [f"### Response times (the last {len(rows)} call(s) through this process, memory only)"]
        if not rows:
            lines.append("no tool call has passed through this process yet: the lanes fill as tools run, "
                         "and the counts above stay the ground truth either way. Restart wipes this tail "
                         "(nothing here is ever written to the store).")
            return lines
        for lane in ("claim", "read", "compile"):
            lane_ms = sorted(r[2] for r in rows if r[0] == lane)
            if not lane_ms:
                continue
            lines.append(f"- {lane} lane: {len(lane_ms)} call(s), p50 {_tms(_tpercentile(lane_ms, 50))}, "
                         f"p95 {_tms(_tpercentile(lane_ms, 95))}")
        worst = max(rows, key=lambda r: r[2])
        lines.append(f"- slowest recent call: {worst[1]}{f' {worst[3]}' if worst[3] else ''}, "
                     f"{_tms(worst[2])}, {_ago(worst[4])}")
        return lines

    def fleet_stats(self, project: str | None = None) -> str:
        """The fleet's meter (W3): every worker's share of the board in one read — judged compiles,
        free probes (W1's grids bank one row per candidate, so batch probing shows up here too),
        matches credited, banked bests held, walls up, releases, the never-renewed leases the sweep
        expired, the claims each holds with its nearest lease, and its idle clock (how long since its
        last row anywhere in the project); the machine share says where the app's own workers
        (autopilot, the permuters) ended, so "fleet size, lane mix, where machines end" is one call
        instead of deck hand-counts over events windows. READ_ONLY and deterministic: this counts
        existing rows, claims nothing and writes no events."""
        proj = self._project(project)
        pid = proj["id"]
        c, lease_of, last = collections.defaultdict(dict), {}, {}
        now = time.time()

        def add(rows, field):           # a GROUP BY over agent ids -> one counter each  # J31: the lane line lands
            """Fold agent-id groupings into the counters, one field at a time."""
            for r in rows:
                if r["a"] is not None:
                    c[r["a"]][field] = r["n"]

        def touch(rows):                 # same shape, but the row's MAX(created_at) feeds the idle clock  # J31: the lane line lands
            """Fold the newest created_at per agent into the idle clock."""
            for r in rows:
                if r["a"] is not None:
                    last[r["a"]] = max(last.get(r["a"], 0.0), r["t"] or 0.0)

        add(self.store.all("SELECT a.agent_id AS a, COUNT(*) AS n FROM attempts a "
                           "JOIN functions f ON f.id=a.function_id WHERE f.project_id=? "
                           "GROUP BY a.agent_id", pid), "compiles")
        add(self.store.all("SELECT p.agent_id AS a, COUNT(*) AS n FROM probes p "
                           "JOIN functions f ON f.id=p.function_id WHERE f.project_id=? "
                           "GROUP BY p.agent_id", pid), "probes")
        add(self.store.all("SELECT matched_agent_id AS a, COUNT(*) AS n FROM functions "
                           "WHERE project_id=? AND matched_agent_id IS NOT NULL GROUP BY matched_agent_id", pid),
            "matches")
        add(self.store.all("SELECT best_agent_id AS a, COUNT(*) AS n FROM functions "
                           "WHERE project_id=? AND best_agent_id IS NOT NULL GROUP BY best_agent_id", pid), "bests")
        add(self.store.all("SELECT k.agent_id AS a, COUNT(*) AS n FROM facts k "
                           "JOIN functions f ON f.id=k.function_id WHERE f.project_id=? AND k.key='wall' "
                           "GROUP BY k.agent_id", pid), "walls")
        add(self.store.all("SELECT agent_id AS a, COUNT(*) AS n FROM events "
                           "WHERE project_id=? AND kind='release' GROUP BY agent_id", pid), "releases")
        add(self.store.all("SELECT agent_id AS a, COUNT(*) AS n FROM events "
                           "WHERE project_id=? AND kind='expired' GROUP BY agent_id", pid), "swept")
        for r in self.store.all("SELECT cl.agent_id AS a, COUNT(*) AS n, MIN(cl.expires_at) AS lease "
                                "FROM claims cl JOIN functions f ON f.id=cl.function_id "
                                "WHERE f.project_id=? GROUP BY cl.agent_id", pid):
            if r["a"] is not None:      # claims held now, with the lease the renewals chase
                c[r["a"]]["claims"] = r["n"]
                lease_of[r["a"]] = r["lease"] or 0.0
        touch(self.store.all("SELECT a.agent_id AS a, MAX(a.created_at) AS t FROM attempts a "
                             "JOIN functions f ON f.id=a.function_id WHERE f.project_id=? "
                             "GROUP BY a.agent_id", pid))
        touch(self.store.all("SELECT p.agent_id AS a, MAX(p.created_at) AS t FROM probes p "
                             "JOIN functions f ON f.id=p.function_id WHERE f.project_id=? "
                             "GROUP BY p.agent_id", pid))
        touch(self.store.all("SELECT agent_id AS a, MAX(created_at) AS t FROM events "
                             "WHERE project_id=? GROUP BY agent_id", pid))
        touch(self.store.all("SELECT cl.agent_id AS a, MAX(cl.claimed_at) AS t FROM claims cl "
                             "JOIN functions f ON f.id=cl.function_id WHERE f.project_id=? "
                             "GROUP BY cl.agent_id", pid))
        touch(self.store.all("SELECT k.agent_id AS a, MAX(k.created_at) AS t FROM facts k "
                             "JOIN functions f ON f.id=k.function_id WHERE f.project_id=? "
                             "GROUP BY k.agent_id", pid))
        if not c:
            return (f"No worker has a row in {proj['slug']} yet: nothing claimed, compiled, probed or "
                    f"banked. The meter fills as the fleet works - every claim, compile, probe, release "
                    f"and wall lands here; the deck's digest and the lane mix ride it.\n"
                    + "\n".join(self._timing_lines(proj["slug"])))
        names = {r["id"]: r["name"] for r in self.store.all("SELECT id, name FROM agents")}
        machines = sorted((a for a in c if names.get(a) in MACHINE_AGENTS), key=lambda a: names.get(a, ""))
        workers = sorted((a for a in c if names.get(a) not in MACHINE_AGENTS),
                         key=lambda a: (-last.get(a, 0.0), names.get(a, "")))

        def line(a):                    # one worker's share: lifetime counters, then the live state  # J31: the lane line lands
            """One worker's share: lifetime counters, then the live claims and the lease clock."""
            k = c[a]
            bits = [f"{k.get('compiles', 0)} judged compile(s), {k.get('probes', 0)} free probe(s), "
                    f"{k.get('matches', 0)} match(es) credited, {k.get('bests', 0)} banked best(s), "
                    f"{k.get('walls', 0)} wall(s) up, {k.get('releases', 0)} release(s), "
                    f"{k.get('swept', 0)} lease(s) swept"]
            if a in lease_of and k.get("claims"):
                left = lease_of[a] - now
                bits.append(f"holds {k['claims']} claim(s), nearest lease "
                            + (f"in {int(left) // 60} min" if left > 0
                               else f"expired {int(-left) // 60} min ago (unrenewed)"))
            else:
                bits.append("holds no claim")
            bits.append(f"last row {_ago(last.get(a))}")
            return f"- {names.get(a, '?')}: " + ", ".join(bits)

        claims_held = sum(k.get("claims", 0) for k in c.values())
        machine_claims = sum(c[a].get("claims", 0) for a in machines)
        # J13: under the fast preset workers idle over an hour fold out of the meter (a stateless
        # chat pays by the line; the live board is list_claims, and a returned worker's next row
        # puts its line right back) — a fresh fleet day's read still shows every active seat
        idle = [a for a in workers if last.get(a, 0.0) < now - FAST_IDLE] if self.fast else []
        shown = [a for a in workers if a not in idle] if self.fast else workers
        lines = [f"### Fleet meter of {proj['slug']}: {len(workers)} worker(s), {claims_held} claim(s) held "
                 f"({machine_claims} by machines), active first",
                 "one line per worker: its lifetime share of this project, the claims it holds, and its "
                 "idle clock (minutes since its last row anywhere: compile, probe, event, claim or wall)"]
        lines.extend(line(a) for a in shown)  # J31: the shape sharpens
        if idle:
            names_of_idle = [names.get(a, "?") for a in idle]
            lines.append(f"(+{len(idle)} idle worker(s) folded out of this meter under the fast preset, each "
                         f"last seen over an hour ago: {', '.join(names_of_idle[:6])}"
                         f"{' ...' if len(names_of_idle) > 6 else ''} — fleet_stats without the fast preset, "
                         "or list_claims() for who holds what, reads them all)")
        if machines:
            lines += ["", f"### Machine share ({', '.join(names.get(a, '?') for a in machines)})"]
            for a in machines:
                k = c[a]
                m = (f"- {names.get(a, '?')}: {k.get('compiles', 0)} judged compile(s), "
                     f"{k.get('probes', 0)} free probe(s), {k.get('matches', 0)} match(es) credited, ")
                if a in lease_of and k.get("claims"):
                    left = lease_of[a] - now
                    m += (f"holds {k['claims']} claim(s), nearest lease "
                          + (f"in {int(left) // 60} min" if left > 0
                             else f"expired {int(-left) // 60} min ago (unrenewed)"))
                else:
                    m += "holds no claim"
                lines.append(m)
        checks_open = [c for c in (_loads(proj["config"], {}).get("range_checks") or [])  # J19: parse guard (the meter's tail stays honest on a corrupt config)
                       if c.get("status") in ("checking", "waiting")]   # J17: the meter has a tail
        if checks_open:
            oc = min(checks_open, key=lambda c: (c.get("t") or 0, c.get("id") or 0))
            oldest = (_ago(oc.get("t")) if oc.get("t") else "as long as the board has kept them")
            lines += ["", f"{len(checks_open)} range check(s) still weigh in the background: the oldest, "
                          f"#{oc['id']}, has waited since {oldest} - "
                          "decisions() ranks them all by age, and each verdict is what unlocks or kills "
                          "the range it covers"]
        lines += ["", "READ_ONLY: counts rows, claims nothing, writes no events. The lane mix reads "
                  "straight off the counters (more probes than compiles = a shoveler; matches with few "
                  "probes = a finisher riding banked recipes); a holds-no-claim worker with high idle "
                  "minutes is free capacity, and one whose nearest lease expired never renewed it - "
                  "the board sweeps it on its next read."]
        lines += [""] + self._timing_lines(proj["slug"])  # (H2) what the calls cost, this process
        return "\n".join(lines)

    def decisions_digest(self, project: str | None = None) -> dict:
        """Every decision waiting on the user, in the one dict both surfaces render (the Agents page's block
        over /api/decisions and the decisions() text): open suggestions with each one's votes and check state,
        the range/file checks in flight, what each would unlock (counted from the walls ledger's unlock strings),
        the latest judge transmutations and unanswered expiries from the events feed, and the parked totals."""
        proj = self._project(project)
        cfg = _loads(proj["config"], {})  # J19: parse guard (a corrupt config walls nothing)
        walled = self.store.all(
            "SELECT f.best_source AS best_source, k.value AS wall FROM facts k "
            "JOIN functions f ON f.id=k.function_id "
            "WHERE k.key='wall' AND f.project_id=? AND f.status!='matched'", proj["id"])
        unlocks: dict[str, dict] = {}
        for r in walled:                                  # U4's ledger: what each "#NN" parks, counted once
            if " (unlock: " not in r["wall"]:
                continue
            unlock = r["wall"].rsplit(" (unlock: ", 1)[1]
            if unlock.endswith(")"):
                unlock = unlock[:-1]
            for tok in set(_RE19_FINDALL_4.findall( unlock)):
                u = unlocks.setdefault(tok, {"walls": 0, "parked": 0})
                u["walls"] += 1
                u["parked"] += 1 if r["best_source"] else 0
        rows = []
        srows = []                                # J11: open suggestions rank oldest-first, like the checks
        twin_of: dict = {}                        # J17: near-twins — the first 8 words name the same ground
        pair_of: dict = {}                         # and the older row gets the pointer back, both rows say it
        sig_of: dict = {}                         # (exact twins merged at suggest() already; these are the
        for s in (cfg.get("suggestions") or []):  # different-wording rows the live board kept filing)
            if s.get("status") != "open" or not (s.get("text") or "").strip():
                continue
            sig = " ".join(s["text"].split()[:8]).lower()
            if not sig:
                continue
            if sig in sig_of:
                twin_of[s.get("id")] = sig_of[sig]
                pair_of.setdefault(sig_of[sig], []).append(s.get("id"))
            else:
                sig_of[sig] = s.get("id")
        for s in (cfg.get("suggestions") or []):           # open suggestions: the user applies or dismisses
            if s.get("status") != "open":
                continue
            ranges = "".join(f" 0x{a:X}-0x{b:X}" for a, b in s.get("ranges") or [])
            what = (f"{s.get('toolchain') or '(setup)'} {' '.join(s.get('flags') or [])}{ranges}: "
                    f"{_clip(s.get('text'), 150)}")  # J17: the clip never cuts a word in half
            meta = []
            if s.get("agents"):
                shown = s["agents"][:6]  # J17: the names the row shows stay named, the rest counted
                meta.append(f"{len(s['agents'])} agent(s) agree ({', '.join(shown)}"
                            + (f" +{len(s['agents']) - len(shown)} more" if len(s["agents"]) > len(shown)
                               else "") + ")")
            if s.get("check"):
                meta.append(_clip(s["check"], 200))  # J17: word boundary, same clip everywhere
            u = unlocks.get(str(s.get("id")))
            if u:
                meta.append(f"unlocks {u['walls']} walled function(s)"
                            + (f", {u['parked']} with a parked best to resubmit" if u["parked"] else ""))
            if s.get("t"):                             # J9: how long the user has been holding it
                meta.append(f"filed {_ago(s['t'])}")
            twin = twin_of.get(s.get("id"))            # J17: its near-twin, named on the row
            if twin is not None and twin != s.get("id"):
                meta.append(f"same ground as suggestion #{twin}: agreeing with either counts the same")
            meta.extend(f"suggestion #{pair} later filed the same ground"
                        for pair in pair_of.get(s.get("id"), []))  # and the older row points back: both rows say it  # J31: the shape sharpens
            if not meta:                               # open but no vote, no check, nothing parked on it
                meta.append("no vote yet")
            srows.append(((s.get("t") or 0, s.get("id") or 0),
                         {"kind": "suggestion", "id": s.get("id"), "label": f"suggestion #{s.get('id')}",
                          "what": what.strip(), "meta": "; ".join(meta)}))
        rows.extend(row for _age, row in sorted(srows, key=lambda sr: sr[0]))
        for label, key in (("range check", "range_checks"), ("file check", "file_checks")):
            for c in sorted(cfg.get(key) or [], key=lambda c: (c.get("t") or 0, c.get("id") or 0)):
                if c.get("status") not in ("checking", "waiting"):  # J10: oldest first, the order to burn in
                    continue
                spans = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c.get("spans") or [])
                what = f"{c.get('toolchain')} {' '.join(c.get('flags') or [])}" + (f" over {spans}" if spans else "")
                u = unlocks.get(str(c.get("id")))
                meta = c["status"]
                bits = []                               # J9: what only the live state can say
                if c.get("no_task"):                    # J17: the J16 row-flag rides the digest too —
                    bits.append("it waits without a task: the user decides it, or a claim inside its span weighs it")
                if c.get("t"):
                    bits.append(f"since {_ago(c['t'])}")
                confirmed = sum(1 for v in (c.get("evidence") or {}).values() if v in ("confirmed", "refuted"))
                if confirmed:
                    bits.append(f"{confirmed} verdict(s) banked so far")
                if u:
                    bits.append(f"{u['walls']} walled function(s) wait on its verdict"
                                 + (f", {u['parked']} parked best(s) resubmit when it confirms" if u["parked"] else ""))
                if bits:
                    meta += f': {"; ".join(bits)}'  # J33: the f-string gathers the pieces
                rows.append({"kind": "check", "id": c.get("id"), "label": f"{label} #{c.get('id')}",
                             "what": what.strip(), "meta": meta})
        for c in sorted((c for c in (cfg.get("range_checks") or [])  # J26: the apply waiting — a confirmed check whose range never went live is a decision too, and it was invisible here while dozens of groups parked behind one
                         if c.get("status") == "confirmed" and not Network._check_lands(cfg, c)),
                        key=lambda c: (c.get("t") or 0, c.get("id") or 0)):
            spans = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c.get("spans") or [])
            what = f"{c.get('toolchain')} {' '.join(c.get('flags') or [])}".strip() + (f" over {spans}" if spans else "")
            u = unlocks.get(str(c.get("id")))
            meta = "confirmed, but its range has NOT been applied yet: the apply in the app is the only step left"
            if u:
                meta += (f"; {u['walls']} walled function(s) stand behind it"
                         + (f", {u['parked']} parked best(s) cash themselves the moment you apply" if u["parked"] else ""))
            rows.append({"kind": "check", "id": c.get("id"), "label": f"range check #{c.get('id')}",
                         "what": what.strip(), "meta": meta, "waiting": "apply"})
        evs = self.store.all("SELECT kind, detail, created_at FROM events WHERE project_id=? "
                             "AND kind IN ('compiler', 'expired') ORDER BY id DESC LIMIT 8", proj["id"])
        burn = []                                           # J10: the worker-settleable backlog, oldest first
        for c in sorted((c for c in (cfg.get("range_checks") or [])
                         if c.get("status") in ("checking", "waiting")),
                        key=lambda c: (c.get("t") or 0, c.get("id") or 0))[:3]:
            spans = ", ".join(f"0x{a:X}-0x{b:X}" for a, b in c.get("spans") or [])
            what = f"{c.get('toolchain')} {' '.join(c.get('flags') or [])}".strip()
            burn.append({"id": c.get("id"),
                         "what": what + (f" over {spans}" if spans else ""),
                         "ago": _ago(c.get("t")) if c.get("t") else "the board's oldest row",
                         "banked": sum(1 for v in (c.get("evidence") or {}).values()
                                       if v in ("confirmed", "refuted")),
                         "ready": sum(  # J17: what the next weigh settles without one compile —
                             1 for v in (c.get("evidence") or {}).values() if v == "confirmed") >= 2})
        wait_rows = self.store.all(
            "SELECT b.name AS fn, n.name AS need, a.name AS who, w.created_at AS at, "
            "(SELECT COUNT(*) FROM events e WHERE e.project_id = b.project_id AND e.kind='claim' "
            " AND e.detail = b.name AND e.created_at >= w.created_at) AS claims "
            "FROM waits w JOIN functions b ON b.id = w.function_id JOIN functions n ON n.id = w.needs_id "
            "LEFT JOIN agents a ON a.id = w.agent_id "
            "WHERE b.project_id = ? AND b.status = 'open' AND n.status != 'matched' "
            "AND NOT EXISTS (SELECT 1 FROM waits w2 WHERE w2.function_id = w.needs_id "
            "AND w2.needs_id = w.function_id) ORDER BY w.created_at LIMIT 12", proj["id"])
        waits = [{"fn": r["fn"], "need": r["need"], "who": r["who"] or "an agent",
                  "ago": _ago(r["at"]) if r["at"] else "the board's oldest wait",
                  "claims": r["claims"]} for r in wait_rows]
        return {"slug": proj["slug"], "rows": rows, "burn": burn, "waits": waits,
                "events": [{"text": _clip(e["detail"], 200), "ago": _ago(e["created_at"])} for e in evs],  # J17:
                "walls": len(walled), "parked": sum(1 for r in walled if r["best_source"])}  # the lately-window
    # clips at a word, like the board's own rows do

    def waits_count(self, slug: str) -> int:
        """J12: how many open functions wait on an unmatched need — the hand-offs the fleet itself
        filed with release_function(needs=...). Mutual pairs don't count (they match together in
        one batch). project_info says the count; decisions_digest lays out the rows."""
        proj = self._project(slug)
        if proj is None:
            return 0
        return self.store.one(
            "SELECT COUNT(*) AS n FROM waits w JOIN functions b ON b.id=w.function_id "
            "JOIN functions n ON n.id=w.needs_id WHERE b.project_id=? AND b.status='open' "
            "AND n.status != 'matched' AND NOT EXISTS (SELECT 1 FROM waits w2 WHERE "
            "w2.function_id=w.needs_id AND w2.needs_id=w.function_id)", proj["id"])["n"]

    def decisions(self, project: str | None = None) -> str:
        """The ask-the-user channel's one address: every decision waiting on the user (open suggestions and their
        votes, the checks in flight, what each one unlocks from the walls ledger), plus what transmuted the judge
        and what expired unanswered lately, so no one carries #NN references around in notes. The same digest is
        rendered as one block on the app's Agents page; applying or dismissing always happens in the app."""
        d = self.decisions_digest(project)
        n_sug = sum(1 for r in d["rows"] if r["kind"] == "suggestion")
        n_chk = sum(1 for r in d["rows"] if r["kind"] == "check" and r.get("waiting") != "apply")  # J17: the backlog's size rides; J26: an apply waiting ranks, but it is not in flight
        if not d["rows"] and not d["events"]:                      # the title, not only its rows —
            return (f"No decision is waiting on you in {d['slug']}: nothing suggested, no check in flight, nothing "
                    f"transmuted or expired lately. walls() keeps the parked no-go zones if there are any; claims "
                    f"and releases are not decisions, they never reach this digest.")
        lines = [f"### Decisions waiting on you in {d['slug']} (the app's Agents page shows this block too)"
                 + (f" — {n_sug} suggestion(s), {n_chk} check(s) in flight"  # a user holding forty
                    if n_sug + n_chk else "")]                        # reads three, and thinks done
        if d["rows"]:
            lines.append("")
            lines.extend(f"- {r['label']}: {r['what']} — {r['meta']}" for r in d["rows"])
        if d.get("burn"):
            lines.append("")
            lines.append("The backlog burns first (what settles without the user):")
            lines.extend(f"- range check #{b['id']} ({b['what']}), waiting since {b['ago']}"
                         + (f", {b['banked']} verdict(s) banked" if b.get("banked") else "")  # J11
                         + (" - two banked confirmations settle it on the next weigh, no compiles needed"
                            if b.get("ready") else "")  # J17: the free wins, said where they're ranked
                         + ": its span fronts your next claim, and try_compiler on a span function settles "
                           "it claim-free"
                         for b in d["burn"])
            behind = n_chk - len(d["burn"])  # J17: three rows rank, the count says how long the queue
            if behind > 0:                   # behind them really is — the live board held 222
                lines.append(f"(+{behind} more open range check(s) behind these three, oldest first in the "
                             "rows above: every one settles the same two claim-free ways)")
        if d.get("waits"):
            lines.append("")
            lines.append("The fleet waits for its own unlocks (claim-side, nothing for the user to apply):")
            lines.extend(f"- {w['fn']} waits until {w['need']} matches ({w['who']} said so {w['ago']}"
                         + (f", {w['claims']} claim(s) there since" if w.get("claims") else "")
                         + "): claim the unlock, and its match moves this one off the queue's tail"
                         for w in d["waits"])
        if d["events"]:
            lines.append("")
            lines.append("Lately (what transmuted the judge, what expired unanswered):")
            lines.extend(f"- {e['text']} ({e['ago']})" for e in d["events"])
        lines.append("")
        lines.append("Apply or dismiss on the project's page in the app; walls() lists the parked bests each unlock "
                     "holds, and a landed unlock goes out with the parked bests resubmitted verbatim.")
        return "\n".join(lines)

    def _fast_rows(self, rows: list) -> list[str]:
        """J14: the fast preset's feed reads one line per BEAT, not one per whisper. Three folds,
        all render-side (every row still happened, the store keeps its evidence): the give-back
        the push-back guard turns into TWO rows reads once, tagged with its push; a sweep that
        frees a fleet's leases in one pass reads as one counted line (the live feed's own window
        went blind behind ~270 of them); a judge marker reads as its facts via _fast_marker."""
        folded: set[int] = set()     # pushed rows whose release rides this same window too
        foldrel: dict[int, str] = {}  # the release row -> its fold note
        pending: dict[tuple[str, str], list[int]] = {}
        for i, r in enumerate(rows):
            key = (r["agent"] or "", r["detail"])  # the guard's push and its release name the same fn
            if r["kind"] == "release_pushed":
                pending.setdefault(key, []).append(i)
            elif r["kind"] == "release" and pending.get(key):
                folded.add(pending[key].pop(0))   # first-in buys the first release out
                foldrel[i] = " (pushed back first)"
        out: list[str] = []
        i = 0
        while i < len(rows):
            r = rows[i]
            if i in folded:
                i += 1
                continue
            base = f"- #{r['id']} {r['kind']}" + (f" by {r['agent']}" if r["agent"] else "")
            if r["kind"] == "expired" and i + 1 < len(rows) and rows[i + 1]["kind"] == "expired":
                run, names = 1, [r["detail"]]
                while i + run < len(rows) and rows[i + run]["kind"] == "expired":
                    names.append(rows[i + run]["detail"])
                    run += 1
                out.append(f"- #{r['id']}–#{rows[i + run - 1]['id']} expired: the sweep freed {run} "
                           f"lease(s) here: " + ", ".join(names[:6]) +
                           (f" (+{run - 6} more)" if run > 6 else "") + f" ({_ago(r['created_at'])})")
                i += run
                continue
            if r["kind"] == "compiler":
                out.append(f"{base}: {_fast_marker(r['detail'] or '(no detail: an old build filed this row)')} "
                           f"({_ago(r['created_at'])})")  # J17: a bare row reads honestly, both presets
            else:
                out.append(f"{base}: {r['detail'] or '(no detail: an old build filed this row)'}"
                           f"{foldrel.get(i, '')} ({_ago(r['created_at'])})")
            i += 1
        return out

    def events(self, project: str | None = None, since: int = 0, limit: int = 40) -> str:
        """The live feed under every surface: what happened in the project, one line per event (claims,
        releases, matches, the sweep's expiries, judge changes), newest last, each stamped with _ago().
        The cursor is the feed's own ids: pass since=<the newest id you saw> for everything newer, or the
        latest window when the project is new to you, so a fleet never learns a judge changed by watching
        scores drift. Kinds in GENERATION_EVENTS change what every compile depends on: scores earned
        before one are leads, not verdicts."""
        proj = self._project(project)
        limit = max(1, min(200, int(limit) or 40))
        cols = ("SELECT e.id AS id, e.kind AS kind, e.detail AS detail, e.created_at AS created_at, "
                "a.name AS agent FROM events e LEFT JOIN agents a ON a.id=e.agent_id "
                "WHERE e.project_id=?")
        if since > 0:                     # stepping: everything newer than the cursor, oldest first
            rows = self.store.all(f'{cols} AND e.id>? ORDER BY e.id LIMIT ?', proj["id"], since, limit)  # J33: the f-string gathers the pieces
            # J45: the hot road runs warm (88th patch): whether more exists is one indexed look, not a tail COUNT
            more = self.store.one("SELECT 1 AS x FROM events WHERE project_id=? AND id>? LIMIT 1",
                                  proj["id"], rows[-1]["id"] if rows else since) is not None
        else:                             # first read: the latest window, reversed into oldest-first
            rows = list(reversed(self.store.all(f'{cols} ORDER BY e.id DESC LIMIT ?', proj["id"], limit)))  # J33: the f-string gathers the pieces
            # J45: the hot road runs warm (88th patch): the first read asks "is there anything older", once
            more = self.store.one("SELECT 1 AS x FROM events WHERE project_id=? ORDER BY id DESC LIMIT 1 OFFSET ?",
                                  proj["id"], len(rows)) is not None
        if not rows:
            return (f"Nothing has happened in {proj['slug']} since #{since}: step back or drop the cursor; "
                    f"events() with none shows the latest window." if since else
                    f"Nothing has happened in {proj['slug']} yet: no claims, releases, sweeps, matches or "
                    f"judge changes. The feed fills as agents work; list_claims rides the sweep's lines and "
                    f"decisions() the judge's.")
        lines = [f"### Events in {proj['slug']}" + (f" since #{since}" if since else " (the latest window, oldest first)")]
        if self.fast:  # J14: the second wave folds the feed's own chatter (a give-back the guard
            lines += self._fast_rows(rows)  # pushed once, a sweep's expiry flood, marker tails)
        else:
            for r in rows:
                what = r["detail"] or "(no detail: an old build filed this row)"  # J17: the live feed
                lines.append(f"- #{r['id']} {r['kind']}" + (f" by {r['agent']}" if r["agent"] else "") +  # carried bare
                             f": {what} ({_ago(r['created_at'])})")  # "compiler:" rows — rendered honestly
        lines.append("")
        if more:
            lines.append(f"(this window stops at {len(rows)} of the events" +
                         (f" since #{since}" if since else " in the project") +
                         "; raise limit or step through with since=)")
        lines.append(f"Newest is #{rows[-1]['id']}: pass since={rows[-1]['id']} next time to see only what "
                     "lands after it.")
        if not (self.fast and since > 0):  # J13: under the fast preset the teaching tail rides
            lines.append("Kinds " + ", ".join(sorted(GENERATION_EVENTS)) + " change what every compile depends on: "  # only a feed's first
                         "scores earned before one are leads, not verdicts (history() re-anchors as new compiles "  # read — a stepped
                         "land); 'expired' lines are the sweep freeing a lease, and claims and releases never change "  # poll pays the
                         "scoring.")  # data, not the lesson again
        return "\n".join(lines)

    def _feed_tails(self, project_id: int, swept: list[str]) -> list[str]:
        """The news lines the U6 surfaces ride (list_claims and the briefs already answer questions; these
        keep the latest judge change and the sweep's evidence from hiding between events() reads)."""
        out = []
        if swept:
            lead = f"- this read's sweep expired {len(swept)} lease(s): " + \
                ", ".join(swept[:6]) + (" ..." if len(swept) > 6 else "")
            out.append(lead + " (claimable again)" if self.fast else   # J14: the fast preset's
                       f"{lead} — expired unanswered, those functions are claimable again")  # news is facts  # J33: the f-string gathers the pieces
        row = self.store.one("SELECT detail, created_at FROM events WHERE project_id=? AND kind='compiler' "
                             "ORDER BY id DESC", project_id)
        if row is not None:
            detail = row["detail"] or "(no detail: an old build filed this row)"  # J17: a bare judge row
            detail = _fast_marker(detail) if self.fast else detail  # renders honestly here too
            out.append(f"- the judge last transmuted ({_ago(row['created_at'])}): {detail} — scores "  # read pays the
                       "earned before it are leads, not verdicts; events(since=) shows the feed since your "
                       "last read" if not self.fast else
                       f"- the judge last transmuted ({_ago(row['created_at'])}): {detail} "
                       "(history() re-anchors)")
        return out


    def facts(self, project: str | None, function: str = "", query: str = "") -> str:
        """A function's facts, or with `query` every fact of the project matching it (walls first)."""
        if function:
            fn = self._function(function, project)
            rows = self.store.all(
                "SELECT key, value, facts.created_at AS created_at, a.name AS agent FROM facts LEFT JOIN agents a ON a.id=agent_id "
                "WHERE function_id=? ORDER BY key='wall' DESC, created_at DESC", fn["id"])
            if not rows:
                return (f"No facts on {fn['name']}. mark_wall marks what no C can pass; set_fact keeps "
                        f"a value (twin, recipe, best cultural flags); add_note is prose.")
            return f"### Facts on {fn['name']}\n" + "\n".join(
                f"- {r['key']}: {r['value']} (by {r['agent'] or '?'}, {_ago(r['created_at'])})" for r in rows)
        proj = self._project(project)
        like = f"%{query}%"
        lessons = self.store.all(
            "SELECT key, value, project_facts.created_at AS created_at, a.name AS agent FROM project_facts "
            "LEFT JOIN agents a ON a.id=agent_id "
            "WHERE project_id=? AND (?='' OR value LIKE ? OR key LIKE ?) "
            f"ORDER BY project_facts.created_at DESC LIMIT {FACTS_FOUND}", proj["id"], query, like, like)
        rows = self.store.all(
            "SELECT f.name AS fn, k.key, k.value, k.created_at AS created_at, a.name AS agent FROM facts k "
            "JOIN functions f ON f.id=k.function_id LEFT JOIN agents a ON a.id=k.agent_id "
            "WHERE k.function_id IN (SELECT id FROM functions WHERE project_id=? AND (?='' OR k.value LIKE ? OR "
            "k.key LIKE ?)) AND k.key='wall' ORDER BY k.created_at DESC",
            proj["id"], query, like, like)
        others = self.store.all(
            "SELECT f.name AS fn, k.key, k.value, k.created_at AS created_at, a.name AS agent FROM facts k "
            "JOIN functions f ON f.id=k.function_id LEFT JOIN agents a ON a.id=k.agent_id "
            "WHERE k.function_id IN (SELECT id FROM functions WHERE project_id=? AND (?='' OR k.value LIKE ? OR "
            f"k.key LIKE ?)) AND k.key!='wall' ORDER BY k.created_at DESC LIMIT {FACTS_FOUND}",
            proj["id"], query, like, like)
        out = [f"- [project] {r['key']}: {r['value']} (by {r['agent'] or '?'}, {_ago(r['created_at'])})"
               for r in lessons]
        out += [f"- [{r['fn']}] {r['key']}: {r['value']} (by {r['agent'] or '?'}, {_ago(r['created_at'])})"
                for r in rows + others]
        if not out:
            return f"No facts{f' matching {query!r}' if query else ''} in {proj['slug']}."
        tot = self.store.one(
            "SELECT (SELECT COUNT(*) FROM project_facts WHERE project_id=? AND (?='' OR value LIKE ? OR key LIKE ?)) "
            "AS l, (SELECT COUNT(*) FROM facts k JOIN functions f ON f.id=k.function_id "
            "WHERE f.project_id=? AND (?='' OR k.value LIKE ? OR k.key LIKE ?)) AS f",
            proj["id"], query, like, like, proj["id"], query, like, like)
        more = max(0, tot["l"] - len(lessons)) + max(0, tot["f"] - len(rows) - len(others))
        if more:
            out += [f"... and {more} more facts beyond the newest {FACTS_FOUND} (walls never cut - they come in "
                    f"full): facts(query=...) narrows them, a function's own facts ride its brief"]
        return "\n".join(out)

    def history(self, project: str | None, function: str, limit: int = 30) -> str:
        """The ledger of one function: every scored compile on record and every recorded try_compiler probe, newest
        first. Cross-agent dead ends live here before anyone re-runs them."""
        limit = max(1, min(int(limit or 30), 100))
        fn = self._function(function, project)
        counts = self.store.one(
            "SELECT (SELECT COUNT(*) FROM attempts WHERE function_id=?) AS judged, "
            "(SELECT COUNT(*) FROM probes WHERE function_id=?) AS probed", fn["id"], fn["id"])
        attempts = self.store.all(
            "SELECT attempts.id AS id, score, compiled, via, srchash AS h, attempts.created_at AS created_at, a.name AS agent "
            f"FROM attempts LEFT JOIN agents a ON a.id=agent_id WHERE function_id=? "
            f"ORDER BY attempts.id DESC LIMIT {limit}", fn["id"])  # J44: the judge pays once (87th patch)
        _legacy_ids = [r["id"] for r in attempts if not r["h"]]
        _old_src = {r["id"]: r["source"] for r in self.store.all(
            "SELECT id, source FROM attempts WHERE id IN (" + ",".join("?" * len(_legacy_ids))
            + ") ORDER BY id DESC", *_legacy_ids)} if _legacy_ids else {}
        probes = self.store.all(
            "SELECT compiler, flags, score, matched, source_id, label, probes.created_at AS created_at, a.name AS agent FROM probes "
            f"LEFT JOIN agents a ON a.id=agent_id WHERE function_id=? ORDER BY probes.id DESC LIMIT {limit}",
            fn["id"])
        rows = [({"kind": "judged",
                  "text": (f"score {r['score']}" if r["compiled"] and r["score"] is not None else "compile error")
                          + (f" via {r['via']}" if r["via"] and r["via"] != "agent" else ""),
                  "source_id": (r["h"][:12] if r["h"] else
                                hashlib.sha1((_old_src.get(r["id"]) or "").strip().encode()).hexdigest()[:12]),
                  "created_at": r["created_at"], "agent": r["agent"]}) for r in attempts]
        rows += [{"kind": "try " + r["compiler"] + (f" {' '.join(r['flags'].split())}" if r["flags"] else "")
                          + (f"  [{r['label']}]" if r["label"] else ""),
                  "text": "MATCH byte for byte" if r["matched"] else (f"score {r['score']}"
                          if r["score"] is not None else "didn't compile"),
                  "source_id": r["source_id"], "created_at": r["created_at"], "agent": r["agent"]} for r in probes]
        if counts["judged"] == 0 and counts["probed"] == 0:
            return (f"Nothing recorded on {fn['name']} yet: no judged attempt, no probe. Claim it and start; the "
                    f"ledger fills itself from compiles and try_compiler probes.")
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        head = (f"### History of {fn['name']}: {counts['judged']} judged attempts, {counts['probed']} try_compiler "
                f"probes{'' if len(rows) <= limit else f' (newest {limit})'}\n")
        return head + "\n".join(
            f"- {_ago(r['created_at'])} {r['agent'] or '?'}: [source #{r['source_id']}] {r['kind']}: {r['text']}"
            for r in rows[:limit])

    # ------------------------------------------------ the lift library (another build's lifted C)

    def _lift_dir(self, project: str | None) -> Path:
        """Where this project's lift lives: the other build's lifted C, copied in as plain .c/.h files the
        app serves read-only. Resolution order: the project's own config key `lift`, the global settings
        row `lift_dir`, then `<app home>/lift` (the default under the app's home directory)."""
        proj = self._project(project)
        cfg = _loads(proj["config"], {})  # J19: parse guard (one helper lifts the house pattern)
        if isinstance(cfg, dict) and str(cfg.get("lift") or "").strip():
            return Path(str(cfg["lift"]).strip()).expanduser()
        row = self.store.one("SELECT value FROM settings WHERE key='lift_dir'")
        if row and row["value"].strip():
            return Path(row["value"].strip()).expanduser()
        return Path(getattr(self, "workspace", None) or Path.home()) / "lift"

    def _lift_files(self, dir_path: Path) -> list[tuple[str, list[str]]]:
        """The lift's files: every .c/.h under the directory, hidden paths skipped, name-sorted. One
        gulp each: the lift is a working copy, so reading it is a local read, never a connector call.
        The gulp is shelfed by its stat token (every file's mtime and size): an unchanged lift answers
        from the shelf, only a changed one re-reads, and the first gulp rides the machine wide."""
        if not dir_path.is_dir():
            return []
        paths = []
        for path in sorted(dir_path.rglob("*")):
            rel = path.relative_to(dir_path)
            if path.suffix.lower() not in (".c", ".h") or path.name.startswith("."):
                continue
            if any(part.startswith(".") for part in rel.parts[:-1]):
                continue
            paths.append(path)
        token = tuple((path.as_posix(), path.stat().st_mtime_ns, path.stat().st_size) for path in paths)
        shelf = self.__dict__.setdefault("_lift_reads", {})      # the shelf lives on the net, not the module:
        lock = self.__dict__.setdefault("_lift_read_lock", threading.Lock())  # one lift per project, any caller
        with lock:
            hit = shelf.get(dir_path.as_posix())
            if hit is not None and hit[0] == token:
                return hit[1]

        def gulp(path):   # one file's own read, no shared state: safe to ride beside its neighbours
            return (path.name, path.read_text(encoding="utf-8", errors="replace").split("\n"))

        out = list(self._pool.map(gulp, paths))  # J53: the full workout at last (96th patch) - the first gulp rides wide
        with lock:
            shelf[dir_path.as_posix()] = (token, out)
        return out

    def _lift_no_files(self, dir_path: Path) -> str:  # J31: the lane line lands
        """The honest answer when a lift directory sits empty: what to copy and where the config points."""
        return (f"No lift files in {dir_path}: copy this project's lift (the other build's lifted .c/.h) "
                f"there, or point the project's config key 'lift' at its directory.")

    @staticmethod
    def _lift_def_head(line: str) -> str | None:
        """The function a column-0 definition line opens, when it opens one: a line that starts a C
        definition (an identifier at column 0, a name, its parameter list) and ends with '{' on the same
        line. The lift's style is `void BOOT_f_0880c040(CPU *c) {`, so this anchors every hit to the
        function it sits in; prototypes end with ';' and never match."""
        if not line or not (line[0].isalpha() or line[0] == "_") or not line.rstrip().endswith("{"):
            return None
        m = _RE19_MATCH_3.match( line)
        return m.group(1) if m else None

    def _lift_heads(self, lines: list[str]) -> dict[int, tuple[int, str]]:
        """Per line number (1-based): the definition line and name of the function the line sits in."""
        heads, cur = {}, None
        for i, line in enumerate(lines, 1):
            head = self._lift_def_head(line)
            if head:
                cur = (i, head)
            heads[i] = cur
        return heads

    def lift_grep(self, project: str | None, pattern: str, file: str = "", limit: int = 50) -> str:
        """Find lines in the project's lift (the other build's lifted C): a constant, a callee's name, an
        address, any fragment, case-insensitive. Every hit is anchored to the function it sits in, with
        file and line, so a twin hunt starts here instead of at the disassembly. This mirrors the
        read-and-diff workflow of the twin map: a 288-instruction decode becomes grep, read, diff."""
        pattern = pattern.strip()
        if not pattern:
            raise NetworkError("pattern: what to search the lift for (a constant like 80000021, a callee's "
                               "name, a twin address like 0880c888)")
        limit = max(1, min(int(limit or 50), 200))
        lift_dir = self._lift_dir(project)
        files = self._lift_files(lift_dir)
        if not files:
            return self._lift_no_files(lift_dir)
        wanted = [(name, lines) for name, lines in files if not file or file.lower() in name.lower()]
        if not wanted:
            names = ", ".join(name for name, _ in files)
            return f"No lift file matching {file!r} (the lift has: {names})."
        needle, hits, matched_in = pattern.lower(), [], []
        for name, lines in wanted:
            heads, struck = self._lift_heads(lines), False
            for i, line in enumerate(lines, 1):
                if needle in line.lower():
                    struck = True
                    head = heads.get(i) or (i, "?")
                    hits.append((name, i, head[1], line.strip()[:300]))
            if struck:
                matched_in.append(name)
        if not hits:
            return (f"No line matching {pattern!r} in the lift{f' file {file!r}' if file else ''}. Constants "
                    "arrive synthesized (| 0x21u, not 0x80000021u); search the fragment, not the whole word.")
        shown = hits[:limit]
        out = [f"### Lift grep {pattern!r}: {len(hits)} hit{'s' if len(hits) > 1 else ''}"
               + (f" in {', '.join(matched_in)}" if not file else "")]
        out += [f"- {name}:{i} in {head}: {text}" for name, i, head, text in shown]
        if len(hits) > limit:
            out.append(f"({len(hits) - limit} more: narrow with file= or a longer pattern)")
        return "\n".join(out)

    def lift_read(self, project: str | None, anchor: str, lines: int = 200) -> str:
        """Read the project's lift: a function's whole body (by name or address: BOOT_f_0880c888,
        0x0880c888, 0880c888), or a file from a line (`BOOT.c:388308`). Line numbers are shown, so what
        a twin was verified against cites as file:line: record_twin's `spot` is exactly that, and the
        twin itself is the function's lift name; `delta` stays this game's vram minus the lift's."""
        anchor = anchor.strip()
        if not anchor:
            raise NetworkError("anchor: the lift function to read (a name like BOOT_f_0880c888 or its "
                               "address), or a file at a line (BOOT.c:388308)")
        limit = max(10, min(int(lines or 200), 800))
        lift_dir = self._lift_dir(project)
        files = self._lift_files(lift_dir)
        if not files:
            return self._lift_no_files(lift_dir)
        by_name = {name.lower(): (name, flines) for name, flines in files}
        m = re.match(r"^(.*\.[ch])(?::(\d+))?$", anchor, re.I)
        if m and m.group(1).lower() in by_name:
            name, flines = by_name[m.group(1).lower()]
            return self._lift_slice(name, flines, max(1, int(m.group(2) or 1)), limit)
        am = _RE19_MATCH_2.match( anchor)
        needle = am.group(1).lower() if am else anchor.lower()
        cands = []
        for name, flines in files:
            for i, line in enumerate(flines, 1):
                candidate = None
                if line[:1].isalpha() or line[:1] == "_":
                    m = _RE19_MATCH_1.match( line)
                    if m and "{" in line:          # a definition, one-line wrappers included
                        candidate = m.group(1)
                if candidate and needle in candidate.lower():
                    cands.append((name, i, candidate))
        if not cands:
            return (f"No lift function matching {anchor!r} (try lift_grep for the constant or callee you "
                    "have; an address alone needs the whole hex run, 0880c888 not c888).")
        if len(cands) > 1:
            listed = ", ".join(f"{name}:{i} ({head})" for name, i, head in cands[:16])
            return (f"{len(cands)} lift functions match {anchor!r}; name one precisely:\n- " + listed)
        name, start, head = cands[0]
        flines = next(l for n, l in files if n == name)
        end, depth = start, 0
        for i in range(start - 1, len(flines)):
            depth += flines[i].count("{") - flines[i].count("}")
            end = i + 1
            if i > start - 1 and depth <= 0:
                end = i + 1
                break
            if end - start + 1 >= limit and depth > 0:
                break
        body = [f"{name}:{start} (in function {head}, from its definition)"]
        body += [f"{i:>7}  {flines[i - 1].rstrip()}" for i in range(start, end + 1)]
        if depth > 0 or end >= len(flines) and end - start + 1 >= limit:
            body.append(f"(the body continues past line {end}: lift_read(\"{name}:{end + 1}\") goes on)")
        return "\n".join(body)

    def _lift_slice(self, name: str, flines: list[str], start: int, limit: int) -> str:
        """A window into one lift file, from `start` (1-based), numbered so file:line citations survive."""
        end = min(len(flines), start - 1 + limit)
        out = [f"{name}:{start}" + (f"-{end}" if end > start else "") + f" ({len(flines)} lines in the file)"]
        out += [f"{i:>7}  {flines[i - 1].rstrip()}" for i in range(start, end + 1)]
        if end < len(flines):
            out.append(f"(the file continues: lift_read(\"{name}:{end + 1}\") goes on)")
        return "\n".join(out)

    # ------------------------------------------------------------- the project as a whole

    def remove_project(self, slug: str) -> int:
        """Delete a project and everything recorded for it. Returns how many functions it had."""
        proj = self._project(slug)
        with self.store.tx() as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM functions WHERE project_id=?", (proj["id"],))]
            # compiler_tests too: function ids are reused, so a later project would show this one's comparison;
            # tf1_twins only exists on a migrated DB (X4 keeps it as evidence), so delete it when present
            legacy = [r["name"] for r in db.execute("SELECT name FROM sqlite_master WHERE name='tf1_twins'")]
            for table in (["claims", "attempts", "compiler_tests", "facts", "probes", "project_twins"] + legacy):
                db.executemany(f"DELETE FROM {table} WHERE function_id=?", [(i,) for i in ids])
            for table in ("notes", "events", "context_versions", "functions", "symbols", "twin_misses", "project_facts"):
                db.execute(f"DELETE FROM {table} WHERE project_id=?", (proj["id"],))
            db.execute("DELETE FROM projects WHERE id=?", (proj["id"],))
        if progress := getattr(self, "progress", None):
            progress.forget(slug, proj["id"])
        return len(ids)

