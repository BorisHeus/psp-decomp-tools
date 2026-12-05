"""Actionable hints for build errors without changing a project's tools or files."""

from __future__ import annotations

import logging
import re
import subprocess
from pathlib import Path

from ..hostenv import NO_WINDOW

# -- the parse loops' second wave (J20), compiled once where the module loads (one site each) --
_RE20_SEARCH_1 = re.compile(r'^\s*[\w.-]+\s*!=', re.M)  # J20: compiled at import, not once per row in the parse loops below
_RE20_SEARCH_2 = re.compile(r'GNU Make (\d+)\.(\d+)')  # J20: compiled at import, not once per row in the parse loops below
_RE20_FINDALL_1 = re.compile(r'^\s*(?:CC|IDO)\s*[:?]?=\s*([^\s#$]+)\s*$', re.M)  # J20: compiled at import, not once per row in the parse loops below


_MISSING = re.compile(r"No such file or directory|command not found|not found|is not recognized as an internal or external command", re.I)
_CPP = re.compile(r"[\w./\\+-]+-cpp(?:\.exe)?", re.I)


def explain(root: Path, executable: str, output: str) -> str:
    """Explain missing cross tools seen in output; inspect Makefiles only for Make-specific clues."""
    hints = []
    for line in output.splitlines():
        if not _MISSING.search(line):
            continue
        hints.extend(f"Missing cross preprocessor: {Path(tool.replace('\\', '/')).name}. It is part of the project's cross-GCC toolchain, "
                     "not binutils. Install/configure the cross toolchain required by this project's build "
                     "instructions. decompdecomp has not substituted another preprocessor or compiler."
                     for tool in _CPP.findall(line))  # J32: one extend carries the rows

    if Path(executable).stem.lower() not in ('make', 'gmake', 'mingw32-make'):
        return '\n\n'.join(dict.fromkeys(hints))
    try:
        text = (root / 'Makefile').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return '\n\n'.join(dict.fromkeys(hints))

    # Old Make skips != side effects. Only suggest checking it when the build mentions a missing path or target.
    if _RE20_SEARCH_1.search(text) and re.search(
            r'No such file or directory|No rule to make target|cannot create', output, re.I):
        try:
            result = subprocess.run([executable, '--version'], capture_output=True, text=True,
                                    errors='replace', timeout=5, creationflags=NO_WINDOW)
            version = _RE20_SEARCH_2.search(result.stdout)
            if version and tuple(map(int, version.groups())) < (4, 0):
                hints.append(f"Check the GNU Make version: this Makefile uses shell assignments (!=), which "
                             f"require GNU Make 4.0 or newer; the selected tool reports {version[0]}. "
                             "An older Make may skip commands that prepare build directories or tools.")
        except (OSError, subprocess.TimeoutExpired) as e:
            logging.getLogger("decompdecomp").debug("make probe missed: %s", e)  # J20: the miss speaks once in a log line, not in silence
            pass

    # A declaration in an inactive Make branch is not evidence. Require the missing path in the failure output.
    hints.extend(f"The build could not find its declared compiler at {value}. Follow the project's "
                 "setup instructions for the exact compiler and version; this path alone does not "
                 "identify a matching compiler release."
                 for value in _RE20_FINDALL_1.findall(text)
                 if ('/' in value or '\\' in value) and not Path(value).is_absolute() and not (root / value).is_file()
                 and any(value in line and _MISSING.search(line) for line in output.splitlines()))  # J34: the shape sharpens
    return '\n\n'.join(dict.fromkeys(hints))
