"""The start's own check: before the app serves a byte, every patch of the chain answers for
itself, and a few small live probes say the machine is sound. Boris asked for exactly this
(wave 15): «decompdecomp should before starting test each of the patches if they are applied
and working with also some minor stress tests so that we see if something holds major workforce».

Two halves, both honest:
- APPLIED: the chain's every patch leaves its own marker text in the source it patched (the house
  census, J19 on), so the count of each wave's markers over THIS install's own decompnet says
  whether each patch is present — an update that replaced a file, or an install that skipped a
  patch, names itself by number (the marker string is COMPOSED below, never written as a literal:
  this file walks the very census it verifies, and a literal would count itself into the answer).
- WORKING: minor stress only, seconds cheap on a real machine — the store's integrity, one live
  lap over its own tables, the network's judge lanes answering together, and the newest store
  road (the events agent index) present in the plan, which also proves an inherited store
  migrated rather than rebuilt.

Laws the wave banked:
- the check INFORMS, it never blocks a boot: a studio that opens with a red line tells more than
  one that refuses to start (the only exception is `decomp check`, whose whole job is the verdict
  and whose exit code is the answer);
- EXPECTED is banked one row per wave a patch adds markers: a wave that forgets its row breaks
  this check the next boot — that is the miss it exists to catch;
- DECOMP_VIBE_PRECHECK=0 (or a settings.json "precheck": 0/false) skips the boot copy; the
  marker walk still runs inside `decomp check` on demand.
"""
from __future__ import annotations

import time
from pathlib import Path


def _marker(n: int) -> str:
    return f"# J{n}"


# first/last marker of the chain's patch series (J19 was the first patch to carry census markers)
FIRST_MARKER = 19
# the marker-to-patch offset: wave 44's marker rode the 87th patch, wave 57's the 100th, wave 58's
# the 101st - one patch per marker wave since, so marker n + 43 = the patch number, and the badge
# (the patch count) answers the census (the marker rows) across the whole series; a wave that ever
# ships two patches breaks this line ON PURPOSE, because that is exactly a census the walk misleads
MARKER_PATCH_OFFSET = 43

# the banked census: each row is ONE wave's expected whole-blob count of its marker across
# decompnet (the same walk the suites recount). Wave 15 banked rows 19..57 for the 1.0.10 base;
# this build is decompdecomp 1.0.11's own sources with the chain merged onto them, so the rows
# below are THIS tree's walk, retaken whole - several waves bank fewer than on 1.0.10 because
# 1.0.11 rewrote the file they marked (cli.py's boot, the plan reader, the console starts) and
# the newer code is upstream's own, not a patch's; the behaviour stays, the marker text doesn't.
# Wave 39 banks 0 for exactly that reason: its boot ledger's markers went with the file, and the
# ledger itself now lives in cli.py's _name_the_widths, marked J37/J39/J40/J43. A row of 0 is
# the honest answer ("this wave's markers are not in this tree"), never a silent pass.
EXPECTED: tuple[int, ...] = (
    186, 198, 1, 5, 4, 6, 5, 9, 1, 10,  # waves 19 through 28
    483, 198, 348, 194, 194, 350, 199, 15, 8, 3,  # waves 29 through 38
    1, 7, 10, 79, 11, 24, 28, 13, 12, 7,  # waves 39 through 48
    14, 14, 15, 14, 22, 9, 10, 18, 21, 12,  # waves 49 through 58
)


def census(root: Path | None = None) -> list[int]:
    """The live marker walk: each patch-series marker counted over the whole install, one number
    per wave (the suites' recount is this same walk, felt from the tests side)."""
    here = Path(root) if root else Path(__file__).resolve().parents[1]  # .../src/decompnet
    blobs = []
    for path in sorted(here.rglob("*.py")):
        if "__pycache__" not in path.parts:
            blobs.append(path.read_text(encoding="utf-8", errors="replace"))
    whole = "\n".join(blobs)
    return [whole.count(_marker(n)) for n in range(FIRST_MARKER, FIRST_MARKER + len(EXPECTED))]


def _wanted(settings=None) -> bool:
    """Whether the boot copy runs: env first (0 = deliberate skip), the settings key second,
    ON when neither speaks — a fresh install checks itself by default."""
    import os

    raw = os.environ.get("DECOMP_VIBE_PRECHECK")
    if raw is not None and raw.strip() not in ("", "0", "false", "False"):
        return True
    if raw is not None:
        return False
    if settings is not None:
        try:
            key = settings.data.get("precheck") if hasattr(settings, "data") else settings.get("precheck")
        except AttributeError:
            key = None
        if key is not None:
            return key not in (0, False, "0", "false", "False")
    return True


def door_audit(net=None) -> tuple[bool, list[str]]:
    """The MCP door's contract, audited the way a chat breaks it: every declared tool's fields and types, an
    undeclared field, a required field left out, a value of the wrong type — each must come back in words. A
    declaration that would leave a chat reading a Python exception is a finding here, at boot and in
    `decomp check`, instead of in a session that then spends its turn on the traceback."""
    from . import door, tools

    try:
        if net is None:  # (`decomp check` reads the real home; a boot passes the net it already opened)
            from .engine import RomNetwork
            net = RomNetwork(Path.home() / ".decomp" / "decomp.db", Path.home())
        mcp = tools.build_mcp(net, lambda ctx: (None, ""))
        problems = door.audit(mcp)
        count = len(door.Door(mcp).tools())
    except Exception as e:  # noqa: BLE001 - a door that can't even be built is the finding, not a crash
        return False, [f"  ! door: the tools' contract couldn't be read ({e!r})"]
    if not problems:
        return True, [f"  door: {count} tools answer a guessed call in words (field, type and tool names)"]
    shown = problems[:6]
    more = f" and {len(problems) - len(shown)} more" if len(problems) > len(shown) else ""
    return False, ([f"  ! door: {len(problems)} tool contract(s) would answer a chat with a Python error{more}"]
                   + [f"    {line}" for line in shown])


def verify(net, say=print) -> tuple[bool, list[str]]:
    """The whole verdict: every patch applied, the badge honest, the store sound, the lanes
    answering. Returns (ok, lines); the caller decides what a miss means (a boot warns, the
    check command exits)."""
    import decompnet

    from . import patchset

    ok = True
    lines: list[str] = []
    src_root = Path(decompnet.__file__).resolve().parent

    live = census(src_root)
    missing = [FIRST_MARKER + i for i, (have, want) in enumerate(zip(live, EXPECTED)) if have < want]
    extra = [FIRST_MARKER + i for i, (have, want) in enumerate(zip(live, EXPECTED)) if have > want]
    if len(EXPECTED):
        last = FIRST_MARKER + len(EXPECTED) - 1
        if missing or extra:
            ok = False
            lines.append(f"  ! patch check: {len(EXPECTED)} waves walked, "
                         + (f"marker{_plural(missing)} short: J{missing[0]}..J{missing[-1]}" if missing else "")
                         + ("; " if missing and extra else "")
                         + (f"stale extra marker{_plural(extra)}: J{extra[0]}..J{extra[-1]}" if extra else "")
                         + " — an update replaced patched files; re-run ./build-vibe.sh, then decomp stop && decomp")
        else:
            lines.append(f"  patch check: all {len(EXPECTED)} marker waves live "
                         f"(J{FIRST_MARKER}..J{last}), every count exact")
    elif len(EXPECTED) == 0:
        lines.append("  patch check: EXPECTED is empty — this build predates the check, nothing verified")

    level = getattr(patchset, "PATCH_LEVEL", -1)
    if level != FIRST_MARKER + len(EXPECTED) - 1 + MARKER_PATCH_OFFSET:
        ok = False
        lines.append(f"  ! badge: PATCH_LEVEL {level} but the census carries {len(EXPECTED)} waves — "
                     "the badge and the walk disagree")
    else:
        lines.append(f"  badge: PATCH_LEVEL {level}, the same count the markers walk")

    # -- the minor stress: seconds cheap, against the REAL store and lanes (never a fixture) -- -
    try:
        row = net.store.one("PRAGMA quick_check")
        integrity = row[0] if row else "?"
        if integrity != "ok":
            ok = False
            lines.append(f"  ! store: quick_check says {integrity!r} — back the database up before working")
        else:
            counts = net.store.one(
                "SELECT (SELECT COUNT(*) FROM projects) AS p, (SELECT COUNT(*) FROM functions) AS f, "
                "(SELECT COUNT(*) FROM events) AS e")
            lines.append(f"  store: quick_check ok, {counts['p']} project(s), "
                         f"{counts['f']:,} function(s), {counts['e']:,} event row(s)")
    except Exception as e:  # noqa: BLE001 — the check informs: a dead store is a finding, not a crash
        ok = False
        lines.append(f"  ! store: the read raised {e!r}")

    try:
        with net.store.tx() as db:
            plan = " ".join(r["detail"] for r in db.execute(
                "EXPLAIN QUERY PLAN SELECT COUNT(*) FROM events WHERE agent_id=0 AND kind='expired'"
            ).fetchall())
        if "idx_events_agent_kind_time" not in plan:
            ok = False
            lines.append(f"  ! events road: the agent's index is absent (plan: {plan.strip()}) — "
                         "the store migrated wrong, or this build predates it")
        else:
            lines.append("  events road: the agent-kind index answers (the diet's second cut landed)")
    except Exception as e:  # noqa: BLE001
        ok = False
        lines.append(f"  ! events road: the plan read raised {e!r}")

    try:
        from . import workers as workers_mod

        jobs = [lambda i=i: i for i in range(min(8, max(2, workers_mod.WORKERS)))]
        begun = time.monotonic()
        answers = net.judge_wide(jobs)
        wall = time.monotonic() - begun
        if answers != [j() for j in jobs] or wall > 5.0:
            ok = False
            lines.append(f"  ! lanes: {len(jobs)} echo jobs answered wrong or slow ({wall:.2f} s)")
        else:
            lines.append(f"  lanes: {len(jobs)} judge-lane echo jobs answered in order in {wall * 1000:.0f} ms")
    except Exception as e:  # noqa: BLE001
        ok = False
        lines.append(f"  ! lanes: the echo ride raised {e!r}")

    door_ok, door_lines = door_audit(net)
    ok = ok and door_ok
    lines += door_lines

    if ok:
        say("patch check: APPLIED and WORKING — the chain is whole and the machine answers")
    else:
        say("patch check: PROBLEMS FOUND (the app still boots; the lines above say which):")
    for line in lines:
        say(line)
    return ok, lines


def _plural(items: list) -> str:
    return "s" if len(items) != 1 else ""


def at_boot(net, settings=None, log=None) -> None:
    """The boot copy: run unless told off, print the verdict, NEVER raise (a boot cannot die over
    its own health check — the red line in the log is the whole point)."""
    try:
        if not _wanted(settings):
            (log or print)("patch check: skipped (DECOMP_VIBE_PRECHECK=0 or settings precheck off)")
            return
        verify(net, say=(lambda line: log.info("%s", line)) if log else print)
    except Exception:  # noqa: BLE001 — the check informs; a broken check is a boot finding, not a stopper
        import logging

        logging.getLogger("decompdecomp").exception("the boot's patch check raised; the boot continues")
