"""File replacement that survives concurrent readers on Windows.

POSIX rename replaces a file another process has open without complaint. Windows MoveFileEx fails with
ERROR_ACCESS_DENIED when the destination is open by a handle that did not share delete, which Python's open() never
does. The web interface's sidebar polls the session list while a turn runs (reading transcript.json for an untitled
session), so an atomic save can collide with a reader and raise PermissionError. Retry briefly instead of failing
the turn.

Standard library only, Python 3.9 compatible: the runtime also runs inside task containers.
"""
from __future__ import annotations

import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Callable

ATTEMPTS = 40
DELAY_S = 0.05


def _retry(action: Callable[[], Any]) -> Any:
    for attempt in range(ATTEMPTS):
        try:
            return action()
        except PermissionError:
            if os.name != "nt" or attempt == ATTEMPTS - 1:
                raise
            time.sleep(DELAY_S)


def replace(src: Path | str, dst: Path | str) -> None:
    """os.replace, retried while another handle has *dst* open on Windows."""
    _retry(lambda: os.replace(src, dst))


def copyfile(src: Path | str, dst: Path | str) -> None:
    """shutil.copyfile, retried while another handle has *dst* open on Windows."""
    _retry(lambda: shutil.copyfile(src, dst))


def read_bytes(path: Path | str) -> bytes:
    """Path.read_bytes, retried while a Windows replace of *path* briefly blocks opening it."""
    path = Path(path)
    return _retry(path.read_bytes)


def read_text(path: Path | str, encoding: str = "utf-8", errors: str | None = None) -> str:
    """Path.read_text, retried while a Windows replace of *path* briefly blocks opening it."""
    path = Path(path)
    if errors is None:
        return _retry(lambda: path.read_text(encoding=encoding))
    return _retry(lambda: path.read_text(encoding=encoding, errors=errors))


def write_bytes(path: Path | str, raw: bytes) -> None:
    """Write *raw* to *path* through a temporary file and an atomic replace."""
    path = Path(path)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    try:
        tmp.write_bytes(raw)
        replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
