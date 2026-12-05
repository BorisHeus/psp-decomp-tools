"""Read-only, bounded hash lookup for games used by imported public projects."""

from __future__ import annotations

import hashlib
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

from .. import consoles
from . import workers

# -- the parse loops' patterns, compiled once where the module loads (one J19 site each) --
_RE19_FULLMATCH_1 = re.compile('[0-9a-f]{40}')  # J19: compiled at import (one shot), not once per row in the parse loops below
_RE19_FULLMATCH_2 = re.compile('[0-9a-fA-F]{40}')  # J19: compiled at import (one shot), not once per row in the parse loops below


MAX_FILES = 5000
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
MAX_SECONDS = 30
ARCHIVES = {'.zip', '.7z', '.rar', '.tar', '.gz', '.bz2', '.xz'}
# Windows ctime is creation time and may not change after a same-size overwrite.
CACHE_HASHES = os.name != 'nt'
HASH_CHUNK = 64  # files per hashed-at-once lap: wide enough to fill the lanes, small enough to stop soon


@lru_cache(maxsize=10000)
def _hash(path: str, size: int, mtime: int, ctime: int, platform: str) -> str:  # J29: the house line lands
    """A file's game identity, its platform asked, sha1 as the raw answer."""
    if not platform:
        from .forkroom import game_identity

        return game_identity(Path(path))
    if platform != 'raw':
        if identity := consoles.get(platform).identity(Path(path)):
            return identity
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha1').hexdigest()


def fingerprint(path: Path, platform: str) -> str | None:
    """Hash a stable regular file using its console's game identity when available."""
    try:
        stat = path.stat()
        if not path.is_file():
            return None
        hasher = _hash if CACHE_HASHES else _hash.__wrapped__
        value = hasher(str(path.resolve()), stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, platform)
        after = path.stat()
        if (stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            return None
        return value
    except (OSError, ValueError):
        return None


def _candidate(path: Path, platform: str) -> int:
    """Return a file's size when it is safe and plausible to hash, or zero to skip it."""
    if path.is_symlink() or path.suffix.lower() in ARCHIVES:
        return 0
    try:
        size = path.stat().st_size
        if not 0 < size <= MAX_FILE_BYTES:
            return 0
        if platform:
            if not consoles.get(platform).library_candidate(path, size):
                return 0
        else:
            # A repository pasted by URL can have no platform metadata. Ask consoles to identify the file
            # before applying their size and format checks, rather than guessing from its extension.
            with path.open('rb') as stream:
                head = stream.read(consoles.HEAD_BYTES)
            if any(console.sniff(head, path) and not console.library_candidate(path, size)
                   for console in consoles.startable()):
                return 0
        return size  # (the platform branch returned nothing once: a library never found a game for a project
        # that knows its console, which is every project - the search said "0 files" and skipped the ROM)
    except (OSError, ValueError):
        return 0


def find(project, needs: dict, folder: str, log=print) -> dict:
    """Find a supported game version within fixed file, byte and time budgets."""
    expected = {str(v['sha1']).lower(): str(v['version']) for v in needs.get('rom_versions', [])
                if isinstance(v, dict) and _RE19_FULLMATCH_2.fullmatch( str(v.get('sha1', '')))
                and isinstance(v.get('version'), str)}
    default = str(needs.get('sha1') or '').lower()
    if _RE19_FULLMATCH_1.fullmatch( default):
        expected.setdefault(default, None)
    if not expected:
        return {'path': None, 'reason': 'This project does not declare an expected game SHA-1.'}
    platform = str(getattr(project, 'platform', '') or '')
    local = project.root / needs['path'] if needs.get('path') else None
    # Retry setup without copying only when the file already has the exact bytes the project expects.
    if local and (digest := fingerprint(local, platform)) in expected:
        # Another edition or byte order still needs placement/conversion before setup.
        return {'path': str(local), 'in_project': fingerprint(local, 'raw') == default,
                'version': expected[digest]}
    if not folder:
        return {'path': None, 'reason': 'Set a ROM library folder in Settings to find your game.'}
    root = Path(folder).expanduser()
    if not root.is_dir():
        return {'path': None, 'reason': 'The ROM library folder is unavailable. Check its path in Settings.'}

    log('Searching the ROM library and its subfolders for the expected SHA-1…')
    count = skipped = hashed = 0
    started = time.monotonic()

    def inaccessible(error):  # J29: the house line lands
        """Count a folder the walk could not enter, and walk on."""
        nonlocal skipped
        skipped += 1

    # J54: the checks ride together (97th patch) - a library that hashed one file at a time
    # walked its folders at one lane's read speed; the candidates now hash in chunks on the
    # read lanes, the fold in walk order keeping the search's laws: walk order, the same
    # caps and counters, the same answers when they trip

    def weighed(chunk):  # a chunk's candidates hashed at once on the read lanes
        with ThreadPoolExecutor(min(len(chunk), workers.WORKERS)) as lanes:
            return list(lanes.map(lambda path: fingerprint(path, platform), chunk))

    def found(chunk):  # the chunk folded in walk order: the first match, or None
        for path, digest in zip(chunk, weighed(chunk)):
            if digest in expected:
                log(f'Found a matching game: {path}')
                return {'path': str(path), 'in_project': False, 'version': expected[digest],
                        'scanned': count, 'skipped': skipped}
        return None

    def stopped(reason):
        return {'path': None, 'scanned': count, 'skipped': skipped, 'reason': reason}

    for parent, dirs, files in os.walk(root, followlinks=False, onerror=inaccessible):
        dirs[:] = sorted(d for d in dirs if not (Path(parent, d).is_symlink() or os.path.isjunction(Path(parent, d))))
        chunk: list = []  # this folder's candidates, hashing together when the chunk is full
        for name in sorted(files):
            if count >= MAX_FILES or hashed >= MAX_TOTAL_BYTES or time.monotonic() - started >= MAX_SECONDS:
                return stopped(f'Search stopped after {count} files and {hashed} bytes. Choose the file manually '
                               'or use a smaller ROM library folder.')
            path = Path(parent, name)
            size = _candidate(path, platform)
            if not size:
                skipped += 1
                continue
            if hashed + size > MAX_TOTAL_BYTES:
                return stopped('Search reached its 2 GiB read limit. Choose the file manually or use a smaller folder.')
            count += 1
            hashed += size
            chunk.append(path)
            if count % 100 == 0:
                log(f'Checked {count} files…')
            if len(chunk) >= HASH_CHUNK:  # full: weigh it and start the next
                if hit := found(chunk):
                    return hit
                chunk = []
        if chunk and (hit := found(chunk)):  # the folder's tail rides too, never an empty one  # J55: the folder's tail never rides empty (98th patch)
            # a folder with nothing eligible (a root holding only subfolders - the common
            # library layout - or a folder of archives) once built ThreadPoolExecutor(min(0,
            # workers.WORKERS)) and killed the whole search before it scanned a single file
            return hit
    return {'path': None, 'scanned': count, 'skipped': skipped,
            'reason': f'No matching game found in {count} files. {skipped} files or folders were skipped. '
                      'Choose a file manually if it is archived or outside this folder.'}
