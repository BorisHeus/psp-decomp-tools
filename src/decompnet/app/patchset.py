"""The patch set's description of itself, so the app can report honestly what it carries.

An app update silently replaces a patched build with upstream, and the fleet only found out when a
tool call vanished mid-session. Two surfaces now say it instead:

- tools.project_info appends patch_line() to every read: what the MCP surface registered RIGHT NOW,
  not what some version string claims.
- `decomp doctor` (cli.py) reports the same by PARSING the installed sources with this module: ast
  only, no app dependencies, so it works even on a build whose imports won't start.

Both share PATCH_GROUPS: the one place that says which tools each patch adds."""
import ast
from pathlib import Path
from typing import Iterable

PATCH_GROUPS: dict[str, tuple[str, ...]] = {
    "shared memory": ("history", "facts", "set_fact", "mark_wall"),
    "judge transparency": ("judge_info",),
    "the twin map": ("record_twin", "lookup_twin", "twin_candidates"),
    "the claims board": ("list_claims",),
    "the lift library": ("lift_grep", "lift_read"),
    "the wall ledger": ("walls",),
    "the decision digest": ("decisions",),
    "the event feed": ("events",),
    "your claims": ("my_claims",),
    "the project stack": ("compare_projects",),
    "the replay bridge": ("replay_from",),
    "the replay sweep": ("replay_sweep",),
    "the near-miss funnel": ("near_misses",),
    "the fleet meter": ("fleet_stats",),
    "the deep permuter": ("deep_permute",),
    "the export meter": ("export_status",),
}
ALL_TOOLS: tuple[str, ...] = tuple(tool for tools in PATCH_GROUPS.values() for tool in tools)

# J13 (Boris's badge): which decomp-vibe package level this source carries — the patch count of
# the zip build-vibe.sh applied. The window's corner (navVersion, /api/state -> base.js) and every
# project_info read report it, so "which build are you on" answers at a glance. Bumped by the
# patch that ships it; an upstream update replaces this file and the badge honestly vanishes.
PATCH_LEVEL = 101  # J58: the start checks the chain, the dive pays its lanes (101st patch)


def handlers_in_source(tools_py: Path | str) -> set[str]:
    """The MCP tool names a tools.py registers, parsed (never imported): HANDLERS' literal keys, so
    the report needs none of the app's dependencies and reads the installed file itself."""
    for stmt in ast.walk(ast.parse(Path(tools_py).read_text(encoding="utf-8"))):
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target] if isinstance(stmt, ast.AnnAssign) else []
        if getattr(stmt, "value", None) is not None and isinstance(stmt.value, ast.Dict) \
                and any(isinstance(t, ast.Name) and t.id == "HANDLERS" for t in targets):
            return {k.value for k in stmt.value.keys
                    if isinstance(k, ast.Constant) and isinstance(k.value, str)}
    return set()


def patch_line(have: Iterable[str]) -> str:
    """One line for project_info: the patch set's groups, present **from what's actually registered**
    (`have` = the handler names), missing tools named when an update ate part of the set."""
    have = set(have)
    missing = [tool for tool in ALL_TOOLS if tool not in have]
    if not missing:
        return ("Tool patches: " + ", ".join(f"{label} ({', '.join(tools)})" for label, tools in PATCH_GROUPS.items())
                + " present.")
    return ("Tool patches: MISSING from this build: " + ", ".join(missing)
            + ". The app was probably updated past the patch set: re-run ./build-vibe.sh, then the owner "
            "restarts the app (decomp stop && decomp).")
