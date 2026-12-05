#!/usr/bin/env python3
"""Write the whole settings contract into the app's settings.json — Boris's decisions, applied at install.

Why: the fleet days run 15+ manual workers at once, and the heavy lanes' default of 16 is the
saturation point this machine hits (12 cores). The Vibe worker sessions pile onto those lanes too,
so the installer sets heavy_lanes to 32 — twice the fleet's honest default, still under half of
gui_lanes' 50 so the app's own calls never starve. Under Boris's Nov 21 steering ("apply all
settings") the installer writes ALL THREE lane keys — heavy_lanes 32, gui_lanes 50 and
thread_lanes 40 — and under his next steering ("set up all settings automatically") the same
step writes the five knob keys J5 gave their settings home (resume_retry_ms, events_per_stream,
streams_kept, chunk, forensics), each pinned to the default the app has always run, and under his
Nov 22 steering ("the fast preset, set up all experimental settings necessary") the step also
writes J13's "fast" key (the chat seats' compact answers, pinned to 1 by design:
support.fastp reads it in build_mcp, DECOMP_VIBE_FAST=0 stays the documented deliberate off).
Under his Nov 23 steering ("big patch -> more performance 5 major points -> experimental unlock
and all settings") the step writes the WHOLE contract at last: the remaining knob keys each wave
gave a home (J18's eager, stuck, keepalive and the named-tunnel token, J25's wall_harvest, J28's
weigh_lanes — re-derived from the machine at every run, support.KNOBS' own RESERVED_CORES law)
and J36's "experimental" key, the unlock's gate, pinned to 1 because Boris asked for the
experimental surface by name (the persisted verdict memo and the store's fast commits run on his
install by default; DECOMP_VIBE_EXPERIMENTAL=0 stays the documented deliberate off, exactly like
fast). Sixteen keys, one table, nothing left for a future wave to carry.
The whole settings contract sits in one place: the fleet's numbers survive any future default change
upstream, the boot log's "the numbers that ran" line can always be checked against this file, and
the env vars keep their documented override exactly as the upstream wrap (H10) wrote it.

The full-burst rule the installer holds instead (J55, Boris's Nov 25 steering: «change everything
nessasary -> full burst, dont hold back, setup all expirmental features and make all setting for me
automaticaly for full worker 100% usage»): the WIDTH keys — heavy_lanes, gui_lanes, thread_lanes,
weigh_lanes — and the UNLOCK gates — fast, experimental, wall_harvest — MIGRATE. A stale value
banked on an older machine shape or an older default (his own settings.json carried weigh_lanes 6
from a pre-J52 install while the machine grew: the judge ran six lanes on twelve cores and told
nobody) moves to the contract this run derives, honestly named one line per key. The settings tune
themselves; a human who wants a narrow fleet pins it with --keep, which keeps every hand-set value
exactly as the old law kept it. The old hands-off law still owns everything else: a key outside the
migration tables is never touched, a mangled value is left untouched with an honest line (the app
falls back to its default, per key; nobody can break the
fleet by typoing settings.json, but the typo stays theirs to fix). settings.json unreadable or not
valid JSON — the file is left byte-for-byte alone, because a write here would destroy whatever a
garbled edit still holds; the line says so. Writes are atomic the way the app writes them (a .tmp
beside the file, then os.replace), so a crash midway cannot leave a half-written settings file.

Run: tools/set_fleet_settings.py [--heavy 32] [--gui 50] [--thread 40] [--home PATH] [--report] [--keep]
    --heavy   lanes to fill in when heavy_lanes is absent (default 32, Boris's number)
    --gui     lanes to fill in when gui_lanes is absent (default 50, the app's own default)
    --thread  lanes to fill in when thread_lanes is absent (default 40, the app's own default)
    --home    the app's home (default: $DECOMP_HOME, else ~/Decomp — edition.home_dir's rule)
    --report  print what a run would do, write nothing (build-vibe.sh --check uses this)
    --keep    keep every hand-set key exactly as it sits (the old fill-only law, for a human
              who wants a deliberately narrow fleet; the migration tables stay in their pocket)

The knob keys have no command-line switch on purpose: their pinned values are the defaults the app
has always run, an honest pin against upstream drift, and a hand-set key off the migration tables
is never overwritten by the table anyway. The tunnel token is the one string in the contract: an
empty token means "no
named tunnel" (the quick tunnel stays), so a hand-set token (any string) is kept and an empty one
is honestly written as ''.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# key -> (the value this install pins, the app's fallback default when a value is mangled)
LANES = {
    "heavy_lanes": (32, 16),
    "gui_lanes": (50, 50),
    "thread_lanes": (40, 40),
}

# J5 (the knobs' home): the five DECOMP_VIBE_* settings from the upstream wrap, pinned to the
# defaults the app has always run — the env var keeps its documented override; these keys are the
# durable home every boot reads (support.knob / support.forensics), so one installer run sets up
# every settings surface.
# J13 (the fast preset): the fleet's chat seats answer in their compact form when "fast" is set
# (patch set 56: trimmed claim briefs, the release that goes through on the first ask, the batch
# release, the folded meter, the polls without their teaching tails — support.fastp reads it in
# build_mcp; DECOMP_VIBE_FAST=0 stays the documented deliberate off). Pinned to 1, ON, because
# Boris asked for the fast preset by name; a hand-set key is still never overwritten below.
# J36 (the experimental unlock): "experimental" pinned to 1 — the persisted verdict memo and the
# store's fast commits run on this install by default, because Boris asked for the experimental
# surface by name; DECOMP_VIBE_EXPERIMENTAL=0 stays the documented deliberate off.
KNOBS = {
    "resume_retry_ms": 1000,
    "events_per_stream": 128,
    "streams_kept": 256,
    "chunk": 65536,
    "forensics": 1,
    "fast": 1,
    "eager": 2,
    "stuck": 900,
    "keepalive": 20,
    "cf_token": "",
    "wall_harvest": 1,
    "weigh_lanes": (os.cpu_count() or 2),  # J52: the whole machine — re-derived per run, a machine
    # that gained cores gets them on the next run, never a stale number silently pinned
    "experimental": 1,
}
STRINGS = {"cf_token"}  # the token's whole contract is 'a string or nothing' — an empty string is the honest "unset"

# J55 (the full-burst migration): the width keys and the unlock gates tune THEMSELVES under Boris's
# Nov 25 steering — a stale number banked on an older machine shape moves to the contract this run
# derives, one honest line per key. Everything else keeps the hands-off law; --keep puts the whole
# table back in its pocket for a human who wants a deliberately narrow fleet.
MIGRATE = {"heavy_lanes", "gui_lanes", "thread_lanes", "weigh_lanes",  # the widths follow the machine
           "fast", "experimental", "wall_harvest"}  # the unlock gates ride ON, the deliberate off is a 0


def home_path() -> Path:
    return Path(os.environ.get("DECOMP_HOME") or (Path.home() / "Decomp")).expanduser()


def usable(value) -> bool:
    try:
        return int(value) > 0
    except (TypeError, ValueError):
        return False


def usable_knob(value) -> bool:
    """A knob key's hand-set value: any whole number counts (forensics 0 is a deliberate off, and
    even a sizing value the app will fall back on stays the human's to fix, never ours to move)."""
    try:
        return isinstance(int(value), int)
    except (TypeError, ValueError):
        return False


def usable_string(value) -> bool:
    """The tunnel token's hand-set value: any string is the human's (an empty one is a deliberate
    'no named tunnel', kept as theirs — not mangled, not ours to fill over)."""
    return isinstance(value, str)


def main() -> int:
    ap = argparse.ArgumentParser(description="fill the settings contract into settings.json, migrating stale widths")
    ap.add_argument("--heavy", type=int, default=32, help="lanes to fill in when heavy_lanes is absent")
    ap.add_argument("--gui", type=int, default=50, help="lanes to fill in when gui_lanes is absent")
    ap.add_argument("--thread", type=int, default=40, help="lanes to fill in when thread_lanes is absent")
    ap.add_argument("--home", type=Path, default=None, help="the app's home (default $DECOMP_HOME or ~/Decomp)")
    ap.add_argument("--report", action="store_true", help="print what a run would do; write nothing")
    ap.add_argument("--keep", action="store_true",
                    help="keep every hand-set key (the old fill-only law; the migration tables stay in their pocket)")
    args = ap.parse_args()
    chosen = {"heavy_lanes": args.heavy, "gui_lanes": args.gui, "thread_lanes": args.thread}
    for key, value in chosen.items():
        if value <= 0:
            print(f"fleet settings: give {key.replace('_lanes', '')} a positive number of lanes.")
            return 1
    path = (args.home or home_path()) / "settings.json"
    verb = "would " if args.report else ""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        data = None  # no settings file yet — the app also boots from {} on a missing file
    else:
        try:
            data = json.loads(text)
        except ValueError:
            data = "garbled"  # the marker for "a file exists and we must not touch it"
    if data == "garbled" or (data is not None and not isinstance(data, dict)):
        print(f"fleet settings: {path} is not valid JSON — left byte-for-byte untouched, "
              "fix it by hand and run this again.")
        return 0
    if data is None:
        data = {}
    table = {**chosen, **KNOBS}  # lanes first (the numbers the boot log names), then the knobs and the gates
    applied: list[tuple[str, object]] = []
    kept: list[tuple[str, object]] = []
    migrated: list[tuple[str, object, object]] = []
    mangled: list[tuple[str, object, object]] = []
    for key, value in table.items():
        if key not in data:
            data[key] = value
            applied.append((key, value))
        elif usable_string(data[key]) if key in STRINGS else (usable_knob(data[key]) if key in KNOBS else usable(data[key])):
            if key in MIGRATE and not args.keep and data[key] != value:  # J55: the full-burst migration
                migrated.append((key, data[key], value))  # a stale width or a lost unlock moves to the contract
                data[key] = value
            else:
                kept.append((key, data[key]))
        else:
            fallback = LANES[key][1] if key in LANES else KNOBS[key]
            mangled.append((key, data[key], fallback))
    if (applied or migrated) and not args.report:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    if applied:
        listed = ", ".join(f"{k} {v!r}" if isinstance(v, str) else f"{k} {v}" for k, v in applied)
        others = len(data) - len(applied)
        print(f"fleet settings: {verb}{'applied' if not verb else 'apply'} {listed} in {path} "
              f"({others} other key{'' if others == 1 else 's'} untouched).")
    for key, old, value in migrated:
        print(f"fleet settings: {key} {verb}{'migrated' if not verb else 'migrate'} {old} -> {value} — "
              "the full-burst contract: widths and unlock gates tune themselves (your Nov 25 steering; "
              "--keep keeps a hand-set value).")
    for key, value in kept:
        shown = f"{value!r}" if isinstance(value, str) else str(value)
        print(f"fleet settings: {key} {verb}{'kept' if not verb else 'keep'} at {shown} — "
              "a key set by hand is never overwritten.")
    for key, value, fallback in mangled:
        kind = "not a usable string" if key in STRINGS else "not a usable whole number"
        shown = f"{fallback!r}" if isinstance(fallback, str) else str(fallback)
        print(f"fleet settings: {key} {verb}{'left' if not verb else 'leave'} as {value!r} — {kind}, "
              f"so the app runs its default ({shown}). Edit {path} by hand.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
