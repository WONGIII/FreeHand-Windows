"""The POSIX shell commands run in: finding bash (Git for Windows on Windows) and stopping a whole process tree.

Standard library only, Python 3.9 compatible: the runtime also runs inside task containers.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import weakref
from pathlib import Path
from typing import Any

_WINDOWS = os.name == "nt"
_found: dict[str, Any] = {}
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
_DETACHED = getattr(subprocess, "DETACHED_PROCESS", 0)
_NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
_hidden_windows = False

if _WINDOWS:
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, ctypes.c_uint]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    class _BasicLimit(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _IOCounters(ctypes.Structure):
        _fields_ = [("ReadOperationCount", ctypes.c_ulonglong), ("WriteOperationCount", ctypes.c_ulonglong),
                    ("OtherOperationCount", ctypes.c_ulonglong), ("ReadTransferCount", ctypes.c_ulonglong),
                    ("WriteTransferCount", ctypes.c_ulonglong), ("OtherTransferCount", ctypes.c_ulonglong)]

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", _BasicLimit), ("IoInfo", _IOCounters),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    _JOB_EXTENDED_LIMIT = 9
    _KILL_ON_JOB_CLOSE = 0x2000


def _runs_bash(candidate: str) -> bool:
    """Whether *candidate* is a working GNU bash (MSYS's, not a broken stub)."""
    if not candidate or not os.path.isfile(candidate):
        return False
    try:
        result = subprocess.run([candidate, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=8, creationflags=_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False
    text = result.stdout.decode("utf-8", "replace").lower()
    return result.returncode == 0 and "bash" in text and "version" in text


def _wsl_stub(path: str) -> bool:
    """The Microsoft Store / System32 `bash.exe` opens WSL rather than running a command on Windows."""
    parts = [part.lower() for part in Path(path).parts]
    if "windowsapps" in parts:
        return True
    return Path(path).name.lower() == "bash.exe" and Path(path).parent.name.lower() in ("system32", "syswow64")


def _git_roots(git_exe: str) -> list[Path]:
    roots = []
    for parent in Path(git_exe).resolve().parents[:4]:
        if parent.name.lower() == "git":
            roots.append(parent)
            break
    return roots


def _registry_roots() -> list[Path]:
    try:
        import winreg
    except ImportError:
        return []
    roots = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\GitForWindows", 0, winreg.KEY_READ | view) as key:
                    for value in ("InstallPath", ""):
                        try:
                            path, _ = winreg.QueryValueEx(key, value)
                        except OSError:
                            continue
                        if isinstance(path, str) and path:
                            roots.append(Path(path))
                            break
            except OSError:
                continue
    return roots


def find_bash() -> str | None:
    """The POSIX bash commands run in: $FREEHAND_BASH, the desktop bundle's Git, Git for Windows, or PATH.

    On macOS and Linux this is whatever `bash` (or `sh`) is on PATH, as before. On Windows the Store/System32 WSL
    launchers are never used: only a real GNU bash from Git for Windows (or the copy the desktop app bundles).
    """
    override = os.environ.get("FREEHAND_BASH")
    if override:
        resolved = shutil.which(override) or override
        if not _WINDOWS or _runs_bash(resolved):
            return resolved
        return None
    if not _WINDOWS:
        return shutil.which("bash") or shutil.which("sh")
    if "system" in _found:
        return _found["system"]
    candidates: list[str] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        # resources/freehand/git (copied with the CLI resource) or resources/git (a separate resource directory)
        candidates += [str(exe_dir / "git" / "bin" / "bash.exe"),
                       str(exe_dir.parent / "git" / "bin" / "bash.exe")]
    git = shutil.which("git")
    if git:
        for root in _git_roots(git):
            candidates += [str(root / "bin" / "bash.exe"), str(root / "usr" / "bin" / "bash.exe")]
    for root in _registry_roots():
        candidates += [str(root / "bin" / "bash.exe"), str(root / "usr" / "bin" / "bash.exe")]
    env = os.environ
    for base in filter(None, (env.get("ProgramFiles"), env.get("ProgramW6432"), env.get("ProgramFiles(x86)"),
                              env.get("LOCALAPPDATA") and str(Path(env["LOCALAPPDATA"]) / "Programs"))):
        candidates += [str(Path(base) / "Git" / "bin" / "bash.exe"),
                       str(Path(base) / "Git" / "usr" / "bin" / "bash.exe")]
    on_path = shutil.which("bash")
    if on_path:
        candidates.append(on_path)
    _found["system"] = None
    for candidate in candidates:
        if not _wsl_stub(candidate) and _runs_bash(candidate):
            _found["system"] = candidate
            break
    return _found["system"]


def hide_child_windows() -> None:
    """Make every console program this process starts run without a console window of its own (Windows).

    Electron starts the local service with no console. A child started without CREATE_NO_WINDOW then gets a fresh
    console window: each git read, snapshot, hook or MCP server flashed one on screen. Wrapping Popen's initializer
    once covers subprocess.run / call / check_output and Popen everywhere in this process. No-op on POSIX; callers
    that ask for DETACHED_PROCESS or CREATE_NEW_CONSOLE are left as they asked."""
    global _hidden_windows
    if not _WINDOWS or _hidden_windows:
        return
    _hidden_windows = True
    original = subprocess.Popen.__init__
    keep = _DETACHED | _NEW_CONSOLE

    def init(self: Any, args: Any, *pargs: Any, **kwargs: Any) -> None:
        # creationflags is the 14th positional parameter of Popen; anything that long is left as the caller wrote it
        if len(pargs) < 14:
            flags = kwargs.get("creationflags", 0)
            if not flags & keep:
                kwargs["creationflags"] = flags | _NO_WINDOW
        original(self, args, *pargs, **kwargs)

    subprocess.Popen.__init__ = init  # type: ignore[method-assign]


def command_argv(bash: str, cmd: str) -> tuple[list[str], dict[str, str]]:
    """argv and extra environment that run *cmd* in *bash* with its bytes intact.

    On Windows Python builds a command line for argv, and MSYS bash's parser then halves every doubled backslash:
    inline Python, JSON or Windows paths reached the shell altered. The environment block passes untouched, so there
    the command travels in an environment variable and bash evals it.
    """
    if _WINDOWS:
        name = "FREEHAND_BASH_COMMAND"
        return [bash, "-lc", f'eval "${name}"'], {name: cmd}
    return [bash, "-lc", cmd], {}


def reset_cache() -> None:
    """Forget the detected bash (tests change FREEHAND_BASH or PATH)."""
    _found.clear()


def spawn(argv: list[str], **kwargs: Any) -> subprocess.Popen:
    """Start *argv* in a process group of its own so kill_tree reaches everything it starts.

    On Windows the process also gets no console window (the desktop app is a GUI process) and joins a Job Object
    that kills its whole tree when closed.
    """
    if _WINDOWS:
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | _NEW_GROUP | _NO_WINDOW
        proc = subprocess.Popen(argv, **kwargs)
        _attach_job(proc)
        return proc
    kwargs["start_new_session"] = True
    return subprocess.Popen(argv, **kwargs)


def _attach_job(proc: Any) -> None:
    try:
        job = _k32.CreateJobObjectW(None, None)
        if not job:
            return
        info = _ExtendedLimit()
        info.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        ok = _k32.SetInformationJobObject(job, _JOB_EXTENDED_LIMIT, ctypes.byref(info), ctypes.sizeof(info))
        if ok:
            ok = _k32.AssignProcessToJobObject(job, wintypes.HANDLE(int(proc._handle)))
        if not ok:
            _k32.CloseHandle(job)
            return
        proc._freehand_job = int(job)  # type: ignore[attr-defined]
        weakref.finalize(proc, _k32.CloseHandle, job)
    except Exception:  # noqa: BLE001 -- a job is an improvement, the taskkill fallback still works
        pass


def kill_tree(proc: Any) -> None:
    """Stop a process started by spawn(), with everything it started. Safe on an already-exited process."""
    if proc is None:
        return
    if _WINDOWS:
        job = getattr(proc, "_freehand_job", None)
        if job:
            try:
                _k32.TerminateJobObject(wintypes.HANDLE(job), 1)   # idempotent; the finalizer closes the handle
            except Exception:  # noqa: BLE001
                pass
            return
        try:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, creationflags=_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            proc.kill()
        except OSError:
            pass
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
