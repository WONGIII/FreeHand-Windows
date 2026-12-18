"""Atomic saves survive a reader holding the destination open on Windows (os.replace raises PermissionError)."""
import json
import os
import threading
import time
from pathlib import Path

from freehand import session
from freehand.runtime import agent, atomicio


def while_held(path: Path, run):
    """Run *run* in a thread while *path* is held open for reading, releasing it shortly after."""
    path.write_text("old", encoding="utf-8")
    held = path.open("rb")
    errors = []

    def target():
        try:
            run()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=target)
    thread.start()
    time.sleep(0.2 if os.name == "nt" else 0.0)
    held.close()
    thread.join(5)
    assert not thread.is_alive()
    assert not errors, errors


def test_agent_json_save_waits_for_a_reader_on_windows(tmp_path):
    path = tmp_path / "state.json"
    while_held(path, lambda: agent.write_json(path, {"ok": True}))
    assert json.loads(path.read_text(encoding="utf-8")) == {"ok": True}
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_session_json_save_waits_for_a_reader_on_windows(tmp_path):
    path = tmp_path / "meta.json"
    while_held(path, lambda: session._atomic_write_json(path, {"turn": 2}))
    assert json.loads(path.read_text(encoding="utf-8")) == {"turn": 2}
    assert not [p for p in tmp_path.iterdir() if p.name.endswith(".tmp")]


def test_transcript_copy_waits_for_a_reader_on_windows(tmp_path):
    src = tmp_path / "transcript.json"
    src.write_text("new", encoding="utf-8")
    dst = tmp_path / "last_good.json"
    while_held(dst, lambda: atomicio.copyfile(src, dst))
    assert dst.read_text(encoding="utf-8") == "new"
