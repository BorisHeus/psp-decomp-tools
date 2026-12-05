"""Game Boy Advance: the ARM7TDMI (ARM and Thumb, little-endian), agbcc (pret's rebuild of the GCC 2.95-era compiler
most GBA games used), ROM mode.

- header.py: the cartridge's header: the ARM branch at 0, the fixed 0x96 at 0xB2 and the complement checksum at
  0xBD; its title, game code, region and version.
- guides/gba.md: what agents read about matching GBA code, `guides/agbcc.md` about the compiler's habits.

Its demo game is projects/demo-gba (the Demo Quest game built with agbcc, with a blank logo and a computed header
checksum; its built ROM isn't committed).

- split.py: luvdis (with luvdis_run.py and candidates.py) finds the functions, and names the code nothing calls
  directly; a function's assembly, bytes, Thumb/ARM mode and references come from it, and it cuts/adds functions at
  Thumb's 2-byte boundaries.
- export.py, export_build.py: luvdis assembly for the functions still in assembly, the matched C built with agbcc, and
  a tree whose build rebuilds the cartridge byte for byte.
- The ARM/Thumb judge is arch/arm.py's (`ArmTarget`, `link`): each candidate is linked at its ROM address and compared
  byte for byte.

Not yet (ROADMAP.md): old_agbcc/agbcc_arm as selectable compilers and compiler ranges, ARM look-alikes/twins, the
permuter's GBA weights, C++ classes and struct layouts, and GBA debug symbols.
"""

from __future__ import annotations

import json
from pathlib import Path

from ...rom import Picked, RomError
from .. import BETA, EXPORT, ROM, Compiler, Console

MAX_SIZE = 32 << 20  # the cartridge address space (0x08000000-0x0A000000)


class GameBoyAdvance(Console):  # J34: the lane line lands
    """The Game Boy Advance: an ARM game read whole from its headered ROM, Thumb and ARM modes both."""
    id = "gba"
    name = "Game Boy Advance"
    short = "GBA"
    status = BETA  # its demo builds; no real game has been split and rebuilt byte for byte yet
    arch = "arm"
    big_endian = False
    mode = ROM
    layout = "luvdis"
    compilers = (
        Compiler("agbcc", "agbcc", "most Game Boy Advance games (pret's rebuild of GCC 2.95)", guess="AGBCC"),
    )
    kits = ("own-gba",)  # another build of one of its compilers, the user's (kits/owncompiler.py)
    guides = ("arm", "gba")
    compiler_guide = "agbcc"
    m2c = "gba-gcc"  # m2c's GBA target, whose compiler defaults to gcc (seeds.m2c_target adds "-c")
    # ROM (0x08000000), EWRAM and IWRAM: words in this range are read as addresses
    ram = (0x02000000, 0x0A000000)
    demo = "demo-gba"
    demo_tools = ("agbcc", "arm-gnu", "luvdis")
    own_features = frozenset({EXPORT})
    as_flags = ("-mcpu=arm7tdmi",)
    image_ext = ".gba"
    asm_preamble = '.syntax unified\n.text\n'

    def sniff(self, head: bytes, file) -> bool:  # J34: the lane line lands
        """Whether bytes open as a GBA game (its header read whole)."""
        from . import header

        return header.is_gba(head)

    def read_game(self, file, name: str = "") -> Picked:
        """The cartridge to split; a GBA ROM is at most 32 MiB, so it's read whole."""
        data = Path(file).read_bytes() if isinstance(file, (str, Path)) else bytes(file)
        if len(data) > MAX_SIZE:
            raise RomError(f"this file is {len(data) // (1 << 20)} MiB, larger than any Game Boy Advance cartridge "
                           "(32 MiB): is it another console's ROM or a padded dump?")
        from . import header

        return Picked(self.id, data, "rom.gba", header.read_info(data), False)

    def split_game(self, workdir: Path, picked: Picked, *, symbols: list[str] | None = None, log=print):
        """luvdis finds the functions; the candidate pass adds the code nothing calls directly (split.py)."""
        from . import split

        return split.split_result(workdir / picked.filename, workdir, log=log)

    def function_insns(self, fn) -> int:  # J34: the lane line lands
        """The function's instruction count (its row's, one when unread)."""
        return fn.n_insns if hasattr(fn, "n_insns") else fn.get("n_insns") or 1

    def function_asm(self, fn) -> str:  # J34: the lane line lands
        """The function's assembly text, as its row keeps it."""
        return fn.asm if hasattr(fn, "asm") else fn["asm"]

    def function_meta(self, fn) -> dict:
        """The mode a function's row keeps: the judge and twins need Thumb or ARM per function, not per console."""
        from .split import _stored_mode

        return {"thumb": fn.thumb if hasattr(fn, "thumb") else _stored_mode(dict(fn))}

    def function_status(self, fn) -> str:  # J34: the lane line lands
        """The function's row status: 'asm' when only assembly is left, else 'open'."""
        return "asm" if (fn.asm_only if hasattr(fn, "asm_only") else False) else "open"

    def instruction_size(self, fn) -> int:  # J34: the lane line lands
        """The function's instruction width in bytes: two in Thumb, four in ARM."""
        return 2 if self.function_meta(fn)["thumb"] else 4

    def function_from_row(self, row):  # J34: the lane line lands
        """A live function from its row (the split module's)."""
        from .split import function_from_row

        return function_from_row(row)

    def parse_function(self, name: str, text: str, segment: str):  # J34: the lane line lands
        """A function parsed from its text and segment (the split module's)."""
        from .split import parse_function

        return parse_function(name, text, segment)

    def split_function(self, fn, at: int, new_name: str):  # J34: the lane line lands
        """A function split at an address, its name honoured (the split module's)."""
        from .split import split_function

        return split_function(fn, at, new_name)

    def function_at(self, rom: bytes, addr: int, limit: int, name: str):  # J34: the lane line lands
        """The function an address sits in (the split module's)."""
        from .split import function_at

        return function_at(rom, addr, limit, name)

    def join_saved_functions(self, rows: list[dict], start: int, end: int, read):  # J34: the lane line lands
        """Saved functions joined over a span of the ROM (the split module's)."""
        from .split import join_saved_functions

        return join_saved_functions(rows, start, end, read)

    def target_from_split(self, fn, resolve, big_endian: bool, gp: int):  # J34: the lane line lands
        """The arm target a split function builds against, its mode kept."""
        from ...arch.arm import ArmTarget

        return ArmTarget(fn.name, fn.vram, fn.code, fn.thumb, fn.refs or [])

    def target_from_row(self, fn: dict, cfg: dict):  # J34: the lane line lands
        """The arm target a row's function builds against (its mode the row's)."""
        from ...arch.arm import ArmTarget
        from .split import _stored_mode

        # Resolve the mode the same way target_arch does (_stored_mode: meta, else the asm func-start macro). A
        # meta-less ARM row must not fall back to Thumb here, or its ARM bytes get disassembled as Thumb downstream.
        return ArmTarget(fn["name"], fn["vram"], fn["target"], _stored_mode(dict(fn)),
                         ArmTarget.relocs_from_json(json.loads(fn["relocs"] or "[]")))

    def target_object(self, fn: dict, cfg: dict, symbols):  # J34: the lane line lands
        """The canonical arm target from config and symbols (its Thumb default kept)."""
        from ...arch.arm import canonical_target

        return canonical_target(self.target_from_row(fn, cfg))

    def target_arch(self, fn) -> str:  # J34: the lane line lands
        """The function's architecture, 'thumb' or 'arm', as its own field says."""
        if hasattr(fn, "thumb"):
            return "thumb" if fn.thumb else "arm"
        from .split import _stored_mode

        return "thumb" if _stored_mode(dict(fn)) else "arm"

    def link_function(self, obj: bytes, name: str, target, symbols, read):  # J34: the lane line lands
        """A function's object linked against the ROM's symbols (the arch linker's)."""
        from ...arch import arm

        return arm.link(obj, name, target, symbols, read)

    def export_project(self, net, slug: str, out: Path, log=print) -> dict:  # J34: the lane line lands
        """The project exported as a buildable GBA tree (the export module's)."""
        from .export import export_gba

        return export_gba(net, slug, out, log=log)


GBA = GameBoyAdvance()
