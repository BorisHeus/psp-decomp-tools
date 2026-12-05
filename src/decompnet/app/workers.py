"""The background workers machine drafts (drafts.py) and the permuter (permute.py) share, for every project.

One pool, so one width holds for the app as a whole: each part with a pool of its own made eight threads
on a big computer, beside the agents' compiles. Each worker lowers its own CPU priority as it starts (on Linux a
thread's own, inherited by what it runs; on macOS, the thread's QoS), so the app and
the agents come first.
"""

from __future__ import annotations

import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from .. import cores

# J52: the whole machine works (95th patch) — the reservation ends. What protects the app's
# own windows is the workers' lowered priority (the niceness), never a lane closed before any work ran.
RESERVED_CORES = 0  # the whole machine works: the niceness orders the machine, a closed lane never does
# The width follows the machine. It used to be a fixed 4 — with the bench above as its reason (12 cores: 1 worker
# judged 80 variants a second, 2 129, 4 172, 8 193; a GUI request 0.1 ms alone, 6 ms beside 4 workers, 31 ms beside
# 8) — and that cap also held a wide machine at about a third of itself while the compiler slots sat mostly unused
# (compiler.py's own gate is whole-width now). What keeps this from hurting the app's own windows is the
# workers' lowered priority below, not a narrow pool; and the judge's Python work (about 5 ms of a variant's 16,
# under the interpreter's one lock) bounds the gains gracefully — past it the extra threads simply stop
# returning more variants, they don't fight anyone.
WORKERS = max(1, cores.usable() - RESERVED_CORES)  # J40: the machine is read — the pool sizes off the scanner
NICE = 0  # J55: full burst (98th patch) - the workers' lowered CPU priority retires under Boris's
# Nov 25 steering («change everything nessasary -> full burst, dont hold back»): the lane pools
# take the whole machine and run at full priority with it; the call stays, so a future steering
# that wants the workers polite again says a number here, not a rewrite

_pool: ThreadPoolExecutor | None = None
_lock = threading.Lock()


def _lower_priority() -> None:
    """Honor NICE: lower only this worker when the steering asks for it (NICE > 0), without lowering
    the GUI or the agent threads beside it. # J56: every lane rides (99th patch) - at the full-burst
    NICE 0 the pools ride at FULL priority on EVERY platform (the J55 burst was Linux-only in
    effect: Windows' BELOW_NORMAL and Darwin's UTILITY threads lowered the workers even at NICE 0,
    the exact opposite of full 100% usage; a future steering that wants the workers polite again
    says NICE > 0, not a rewrite)."""
    if NICE <= 0:
        return  # full burst: no platform call lowers a thing
    if os.name == "nt":
        import ctypes

        kernel = ctypes.windll.kernel32
        kernel.GetCurrentThread.restype = ctypes.c_void_p
        kernel.SetThreadPriority.argtypes = (ctypes.c_void_p, ctypes.c_int)
        kernel.SetThreadPriority(kernel.GetCurrentThread(), -1)  # THREAD_PRIORITY_BELOW_NORMAL
    elif sys.platform == "darwin":
        import ctypes

        # Darwin's nice value belongs to the process, so os.nice would slow the GUI too.
        # Set this worker's QoS instead. Utility threads still let the interactive window run first.
        system = ctypes.CDLL(None)
        system.pthread_set_qos_class_self_np.argtypes = (ctypes.c_uint, ctypes.c_int)
        system.pthread_set_qos_class_self_np(0x11, 0)  # QOS_CLASS_UTILITY
    else:
        os.nice(NICE)


def pool() -> ThreadPoolExecutor:
    """The shared workers, started the first time something needs them."""
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(WORKERS, thread_name_prefix="background-worker", initializer=_lower_priority)
        return _pool
