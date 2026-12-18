"""Advisory file locks shared by the runtime and the interfaces: flock on POSIX, msvcrt.locking on Windows.

Standard library only, Python 3.9 compatible: the runtime also runs inside task containers. Windows has no flock;
its byte-range locks are exclusive and tied to byte 0 of the lock file, which is all these callers need.
"""
from __future__ import annotations

import errno
import os
import time
from typing import Any

if os.name == "nt":
    import msvcrt
else:
    try:
        import fcntl
    except ImportError:  # pragma: no cover - a POSIX system without fcntl
        fcntl = None  # type: ignore[assignment]

_CONTENTION = {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK}
# Windows byte-range locks are mandatory for the locked bytes. Locking a byte far past EOF (allowed) keeps every
# Freehand process mutually excluded while ordinary readers of the lock file's empty contents never trip over it.
_WIN_OFFSET = 0x10000000


def _begin(stream: Any) -> None:
    stream.seek(_WIN_OFFSET)


def try_lock(stream: Any, shared: bool = False) -> bool:
    """Take an advisory lock without waiting: True when held, False when another handle holds a conflicting one."""
    if os.name == "nt":
        _begin(stream)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            return True
        except OSError as exc:
            if exc.errno in _CONTENTION or getattr(exc, "winerror", None) in (33, 36):
                return False
            raise
    if fcntl is None:
        return True
    try:
        fcntl.flock(stream.fileno(), (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        return True
    except OSError as exc:
        if exc.errno in _CONTENTION:
            return False
        raise


def lock(stream: Any, shared: bool = False, timeout: float | None = None) -> bool:
    """Wait for an advisory lock; timeout None waits as long as it takes. False only when *timeout* ran out."""
    deadline = None if timeout is None else time.monotonic() + max(0.0, timeout)
    while True:
        try:
            if try_lock(stream, shared):
                return True
        except OSError:
            return False
        if deadline is not None and time.monotonic() >= deadline:
            return False
        time.sleep(0.02)


def unlock(stream: Any) -> None:
    try:
        if os.name == "nt":
            stream.seek(_WIN_OFFSET)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        elif fcntl is not None:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
