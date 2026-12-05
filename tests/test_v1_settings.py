#!/usr/bin/env python3
"""V1 (the installer's fleet settings) tests: Boris's Nov 21 steering is \"apply all settings\"
and then \"set up all settings automatically\" — the installer writes the WHOLE settings contract
at install — build-vibe.sh calls tools/set_fleet_settings.py after the install's last step with
heavy_lanes 32, gui_lanes 50 and thread_lanes 40 (the last two are the app's own defaults, pinned
in writing so the numbers this install ran with survive an upstream default change), and the
helper's own table adds the five knob keys J5 gave their settings home (resume_retry_ms,
events_per_stream, streams_kept, chunk, forensics), each pinned to the default the app has always
run — so one ./build-vibe.sh run sets up every settings surface, while the env vars keep their
documented override exactly as the upstream wrap wrote it. Under --check it calls the same script
with --report (what would apply, nothing written). The full-burst rule the installer holds (J55,
Boris's Nov 25 steering «make all setting for me automaticaly for full worker 100% usage»): the
WIDTH keys (heavy_lanes, gui_lanes, thread_lanes, weigh_lanes) and the UNLOCK gates (fast,
experimental, wall_harvest) MIGRATE a stale hand-set value to the contract this run derives, each
named one honest line — the settings tune themselves, --keep puts the old hands-off law back in the
installer's pocket. Everything off those tables keeps the old rule: a key set by hand is never
overwritten — every key is filled only when absent, an already-set usable number is
kept and named per key, present but mangled is left as-is with the honest fallback line (the app
falls back to its default per key; the typo stays the human's to fix), a knob's whole number is
kept even when it is zero (forensics 0 is a deliberate off — the helper never classes a hand-set
whole number as mangled), and a settings.json that is not valid JSON is left byte-for-byte
untouched, because a write here would destroy whatever a garbled edit still holds. Writes are
atomic the way the app writes them (.tmp beside the file, then os.replace), readable back as JSON,
mode 0600 like Settings.save, and a re-run with every key already at the contract writes nothing
(a stale key is migrated, an at-contract key is kept). Roster
unchanged: this is the installer's step, not a patch — HANDLERS 57, PATCH_GROUPS 16.

Run: python3 tests/test_v1_settings.py
     DECOMP_SRC=path/to/patched/src python3 tests/test_v1_settings.py   # roster check"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PASS, FAIL = 0, 0

WANT = {"heavy_lanes": 32, "gui_lanes": 50, "thread_lanes": 40,
        "resume_retry_ms": 1000, "events_per_stream": 128, "streams_kept": 256,
        "chunk": 65536, "forensics": 1, "fast": 1,
        "eager": 2, "stuck": 900, "keepalive": 20, "cf_token": "",
        "wall_harvest": 1, "weigh_lanes": (__import__("os").cpu_count() or 2),
        "experimental": 1}


def find_src() -> Path:
    if v := __import__("os").environ.get("DECOMP_SRC"):
        return Path(v)
    for found in sorted((HERE.parent / "build").glob("decompdecomp-*/src")):
        return found
    return Path("/nonexistent")  # the roster check will say so honestly


def check(name, ok, detail=""):
    global PASS, FAIL
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f" -- {detail}" if not ok and detail else ""), flush=True)
    PASS, FAIL = PASS + ok, FAIL + (not ok)


HELPER = HERE.parent / "tools" / "set_fleet_settings.py"


def run(home, *args):
    r = subprocess.run([sys.executable, str(HELPER), "--home", str(home), *args],
                      capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout + r.stderr


def main() -> int:
    print("V1 (the installer's fleet settings: all three lanes + the five knobs)")
    # -- 1. absent settings.json: the whole contract is filled, and nothing else appears --
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        code, out = run(home)
        f = home / "settings.json"
        data = json.loads(f.read_text())
        check("absent settings.json gains all sixteen keys (three lanes, eleven knobs incl J13 fast, "
              "the J36 unlock) and nothing else",
              code == 0 and data == WANT, out)
        applied_list = ", ".join(f"{k} {v!r}" if isinstance(v, str) else f"{k} {v}"
                                 for k, v in WANT.items())
        check("the applied line names all sixteen keys, their numbers and the path",
              f"applied {applied_list} in {f} (0 other keys untouched)." in out, out)
        check("the file is readable JSON, 0600, the app's atomic write shape",
              data == WANT and (f.stat().st_mode & 0o777) == 0o600
              and not (home / "settings.json.tmp").exists())
        # -- 2. fill-once-then-keep: a second run writes nothing --
        before = f.read_bytes()
        code, out = run(home)
        check("re-run keeps every key and writes nothing",
              code == 0 and f.read_bytes() == before and "kept at 32" in out
              and "kept at 50" in out and "kept at 40" in out
              and "chunks 1000" not in out and "kept at 1000" in out
              and "kept at 65536" in out and "fast kept at 1" in out, out)
    # -- 3. the full-burst migration: a stale width key moves to the contract, named honestly --
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        hand = {"heavy_lanes": 40, "endpoints": [{"id": "e1", "base_url": "https://x"}]}
        (home / "settings.json").write_text(json.dumps(hand, indent=2), encoding="utf-8")
        code, out = run(home)
        data = json.loads((home / "settings.json").read_text())
        check("a stale heavy_lanes 40 migrates to the contract's 32 (J55's full burst: widths tune "
              "themselves), everything else fills around it, a non-width key never touched",
              code == 0 and data["heavy_lanes"] == 32 and data["gui_lanes"] == 50
              and data["chunk"] == 65536 and data["endpoints"] == hand["endpoints"]
              and "migrated 40 -> 32" in out and "--keep keeps a hand-set value" in out, out)
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "settings.json").write_text(json.dumps({"gui_lanes": 60, "k": 1}), encoding="utf-8")
        code, out = run(home)
        data = json.loads((home / "settings.json").read_text())
        check("a stale gui_lanes 60 migrates to 50 and is named too (thread, heavy and the knobs fill)",
              code == 0 and data["gui_lanes"] == 50 and data["k"] == 1 and data["heavy_lanes"] == 32
              and data["thread_lanes"] == 40 and data["forensics"] == 1 and "migrated 60 -> 50" in out, out)
    # -- 4. a hand-set knob is never overwritten either, zero included (a deliberate off) --
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "settings.json").write_text(json.dumps({"forensics": 0, "resume_retry_ms": 250}), encoding="utf-8")
        code, out = run(home)
        data = json.loads((home / "settings.json").read_text())
        check("hand-set forensics 0 (the documented off) and resume_retry_ms 250 are kept as whole numbers",
              code == 0 and data["forensics"] == 0 and data["resume_retry_ms"] == 250
              and data["chunk"] == 65536 and "kept at 0" in out and "kept at 250" in out, out)
    # -- 5. present but mangled: left as-is, the honest per-key fallback line --
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "settings.json").write_text('{"heavy_lanes": "banana"}', encoding="utf-8")
        code, out = run(home)
        data = json.loads((home / "settings.json").read_text())
        check("a mangled lane is not replaced, and the line says the app runs its default",
              code == 0 and data["heavy_lanes"] == "banana" and data["gui_lanes"] == 50
              and "left as 'banana'" in out
              and "the app runs its default (16)" in out, out)
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "settings.json").write_text('{"chunk": "banana", "k": 7}', encoding="utf-8")
        code, out = run(home)
        data = json.loads((home / "settings.json").read_text())
        check("a mangled knob is not replaced either, the app's default named",
              code == 0 and data["chunk"] == "banana" and data["k"] == 7
              and data["events_per_stream"] == 128
              and "left as 'banana'" in out
              and "the app runs its default (65536)" in out, out)
    # -- 6. settings.json not valid JSON: byte-for-byte untouched --
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        garbled = "not json{ an editor crash left"
        (home / "settings.json").write_text(garbled, encoding="utf-8")
        code, out = run(home)
        check("a garbled settings.json is left byte-for-byte alone, honestly named",
              code == 0 and (home / "settings.json").read_text() == garbled
              and "is not valid JSON" in out and "untouched" in out, out)
    # -- 7. --report writes nothing --
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        code, out = run(home, "--report")
        check("--report (the --check path) writes nothing and says all it would do",
              code == 0 and not (home / "settings.json").exists()
              and f'would apply {applied_list} in {home / "settings.json"} (0 other keys untouched).' in out, out)
    # -- 8. the helper pins exactly the lane table and the knob table, the app's own defaults --
    text = HELPER.read_text()
    check("the helper's lane table is heavy 32 / gui 50 / thread 40 and its knob table the whole contract "
          "(the five wrapped defaults, J13's fast, J18/J25/J28's knobs, J36's unlock)",
          '"heavy_lanes": (32, 16)' in text and '"gui_lanes": (50, 50)' in text
          and '"thread_lanes": (40, 40)' in text and "LANES = {" in text
          and '"resume_retry_ms": 1000' in text and '"events_per_stream": 128' in text
          and '"streams_kept": 256' in text and '"chunk": 65536' in text
          and '"forensics": 1' in text and "KNOBS = {" in text and '"fast": 1' in text
          and '"eager": 2' in text and '"stuck": 900' in text and '"keepalive": 20' in text
          and '"cf_token": ""' in text and "STRINGS = {\"cf_token\"}" in text
          and '"wall_harvest": 1' in text and "(os.cpu_count() or 2)" in text
          and '"experimental": 1' in text)
    # -- 9. build-vibe.sh wiring: both paths call the helper with all three numbers --
    bvs = (HERE.parent / "build-vibe.sh").read_text()
    check("the installer calls the helper with all three lanes, and --check calls it report-only",
          "SFS=tools/set_fleet_settings.py" in bvs
          and 'SFS=set_fleet_settings.py' in bvs
          and 'python3 "$SFS" --heavy 32 --gui 50 --thread 40 --report' in bvs
          and 'if python3 "$SFS" --heavy 32 --gui 50 --thread 40; then' in bvs
          and "the settings contract did not write" in bvs
          and bvs.index("--report") < bvs.index("-- verified (--check"))
    # -- 10. roster unchanged: an installer step, not a patch --
    src = find_src()
    if (src / "decompnet" / "app" / "tools.py").exists():
        roster = roster_counts(src)
        check("roster untouched by the settings step: HANDLERS 57, PATCH_GROUPS 16",
              roster == (57, 16), f"roster={roster}")
    else:
        check("roster untouched (skipped: run ./build-vibe.sh or set DECOMP_SRC first)", True)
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
