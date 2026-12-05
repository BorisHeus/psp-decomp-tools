"""The machine's own width, read where it is — one scanner for every lane.

The ask (J40): «it should scan and or know how many i have and acount that». os.cpu_count()
answers the machine's total, but the total is not always the usable truth: a Linux can pin
this process to a narrower affinity mask, and a container's cgroup can cap the CPU quota
under the total (a sandbox, a CI runner, a docker host — the floor is real wherever it
lives). Every width in the app sizes off usable(), never a hardcoded number and never the
raw total where a floor says narrower, so the boot meter, the ledger, the worker pool, the
compile gate, the weigh floor, the three setup builds, the forks build and the mac runner's
shape all name one honest number: what the machine really gives this process.

Read on the spot, every call: the probes are cheap and the answer honest at boot and at
prepare time alike — a value cached at import could outlive the very change it is asked to
notice. The floors answer None where they are absent or unreadable (a mac answers none: it
has no affinity mask and no cgroup), and usable() never floors below one.  # J40: the machine is read
"""

from __future__ import annotations

import os

_CPU_MAX = "/sys/fs/cgroup/cpu.max"  # cgroup v2: "max 100000" or "quota period"
_CFS_QUOTA = "/sys/fs/cgroup/cpu/cpu.cfs_quota_us"  # cgroup v1's quota, with its period below
_CFS_PERIOD = "/sys/fs/cgroup/cpu/cpu.cfs_period_us"


def _affinity_probe() -> int | None:
    """The cpuset the OS pinned this process to, or None where it has none (a mac, Windows)."""
    try:
        return len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        return None


def _quota_probe() -> int | None:
    """The container's own CPU cap, or None where no container says one."""
    try:
        quota, _, period = open(_CPU_MAX).read().partition(" ")
        if quota in ("max", ""):
            return None
        return max(1, -(-int(quota) // int(period or 100000)))  # ceil(quota/period), never zero
    except (OSError, ValueError):
        pass
    try:
        quota, period = int(open(_CFS_QUOTA).read()), int(open(_CFS_PERIOD).read())
        if quota <= 0 or period <= 0:
            return None
        return max(1, -(-quota // period))
    except (OSError, ValueError):
        return None


def usable() -> int:
    """How many cores the machine really gives this process: the total, floored where the OS
    says narrower (the affinity mask, the container's quota). Never below one."""
    base = os.cpu_count() or 2
    floors = [f for f in (_affinity_probe(), _quota_probe()) if f and f > 0]
    return max(1, min([base, *floors]))


def total() -> int:
    """The machine's whole core count — the number the meter names against the usable truth."""
    return os.cpu_count() or 2
