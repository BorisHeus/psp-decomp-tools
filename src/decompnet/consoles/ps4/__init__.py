"""PS4 decrypted x86-64 ELF programs, imported as strict objdiff projects.

`scratch.py` reads loader segments, maps functions, relocations and data, and creates
projects from `project_template/`. `guides/ps4.md` describes the public compiler and
matching workflow. Encrypted SELF files and PS4 packages are not accepted.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ...forks.project import ForkError
from .. import BETA, PROJECT, Compiler, Console


def _loads20(text, fallback):
    """JSON off disk: a corrupt file falls back rather than a crash."""
    try:
        out = json.loads(text)
    except (ValueError, TypeError):
        return fallback
    return out if fallback is None or isinstance(out, type(fallback)) else fallback

# the EBoot's e_type: Sony's own ELF types, outside the standard ones
ET_SCE_EXEC, ET_SCE_DYNEXEC = 0xFE10, 0xFE04
EM_X86_64 = 62


class PS4(Console):  # J34: the lane line lands
    """The PlayStation 4: an x86-64 game read from its eboot.elf, its executables Sony's own kinds."""
    id = "ps4"
    name = "PlayStation 4"
    short = "PS4"
    aliases = ("orbis",)
    status = BETA
    arch = "x86_64"
    big_endian = False
    mode = PROJECT
    layout = "Ghidra + objdiff"
    compilers = (Compiler("clang-5.0.2", "Clang 5.0.2 (Orbis era)",
                          "PS4-era x86-64 programs; verify the compiler for each game"),)
    packs = (("clang-5.0.2", "public compiler for PS4-era ELF projects (Linux x86-64)"),
             ("ghidra", "finds functions and provides machine drafts (needs Java 21+)"))
    guides = ("ps4",)
    compiler_guide = "ps4"
    m2c = ""  # m2c reads MIPS only
    ram = (0x0, 0x40000000)  # the image is linked at 0 and loaded wherever; words this low read as addresses
    demo = "demo-ps4"
    demo_tools = ("clang-5.0.2", "objdiff-cli")
    compiler_family = ""  # decomp-permuter has no clang weights; use its supported base set

    import_note = "PS4 uses the free, pinned Clang 5.0.2 compiler. Install it in Compilers & tools before importing. No proprietary compiler is needed."

    @property
    def import_error(self) -> str:  # J34: the lane line lands
        """What to say when a game's program cannot be imported (the scratch module's wording)."""
        from .scratch import host_error

        return host_error()

    def sniff(self, head: bytes, file) -> bool:
        """An x86-64 ELF, of one of Sony's executable types (an eboot.elf, not a library)."""
        return (len(head) >= 64 and head[:4] == b"\x7fELF" and head[4] == 2 and head[5] == 1
                and int.from_bytes(head[16:18], "little") in (ET_SCE_EXEC, ET_SCE_DYNEXEC)
                and int.from_bytes(head[18:20], "little") == EM_X86_64)

    def upload_name(self, data: bytes) -> str:  # J34: the lane line lands
        """The name a fork's upload keeps for the game: its eboot.elf, staying put."""
        return "eboot.elf"

    def create_project(self, root: Path, game: Path, *, compiler: str | None = None, log=print) -> dict:  # J34: the lane line lands
        """The project's tree created from a game (the scratch module's)."""
        from . import scratch

        return scratch.create(root, game, compiler=compiler, log=log)

    def game_info(self, game: Path) -> dict:  # J34: the lane line lands
        """The game's identity: its id, name and revision (the scratch module's)."""
        from . import scratch

        return scratch.game_info(game)

    def tool_args(self) -> list[str]:  # J34: the lane line lands
        """The arguments the fork's tools want on this console (the scratch module's)."""
        from . import scratch

        clang = scratch.clang_path()
        if clang is None:
            raise ForkError("no clang 5.0.2 for PS4 matching: install the pinned "
                           "build, then try again")
        return ["--clang", str(clang)]

    def adapt_draft(self, text: str) -> str:
        """Ghidra's C in this project's type names. It writes `undefined8` and `undefined4` where common.h has `u64` and
        `u32`, and an agent handed those spends a turn translating instead of matching; its overlap warnings go too."""
        for theirs, ours in (("undefined8", "u64"), ("undefined4", "u32"), ("undefined2", "u16"),
                             ("undefined1", "u8"), ("undefined", "u8")):
            text = re.sub(rf"\b{theirs}\b", ours, text)
        return "\n".join(line for line in text.splitlines() if "WARNING: Globals starting with" not in line
                          and "WARNING: Removing unreachable" not in line)

    def rename_symbol(self, fp, version: str, old: str, new: str) -> dict:
        """A function's real name, in the config the delinker names the target object's symbols from."""
        from . import scratch

        return scratch.rename(fp, version, old, new)

    def function_addresses(self, fp) -> dict[tuple[str, str], int]:
        """Keep standard relocatable targets; original addresses live in the import config (#119)."""
        version = (fp.manifest or {}).get("version")
        if not version:
            return {}
        path = fp.root / "config" / version / "functions.json"
        cfg = _loads20(path.read_text(encoding="utf-8"), {"units": {}})  # J20: corrupt JSON falls back, not a crash
        return {(unit, fn["name"]): fn["addr"] for unit, functions in cfg["units"].items() for fn in functions}

    def read_data(self, fp, name: str, length: int) -> str | None:  # J34: the lane line lands
        """A named datum of the project as text (the scratch module's)."""
        from . import scratch

        return scratch.read_data(fp.root, fp.manifest or {}, name, length)

    def data_bytes(self, fp, addr: int, length: int) -> bytes | None:  # J34: the lane line lands
        """A datum's bytes by address (the scratch module's)."""
        from . import scratch

        return scratch.data_bytes(fp.root, fp.manifest or {}, addr, length)


PS4_CONSOLE = PS4()
