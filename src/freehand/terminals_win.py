"""User-operated terminals on Windows through ConPTY (Windows 10 1809+): the same interface as terminals.Terminal.

They do not send commands or output to the agent. Git's bash is the default shell (as it is for the agent's tool);
set FREEHAND_TERMINAL_SHELL to another shell executable to override it.
"""
from __future__ import annotations

import codecs
import ctypes
import msvcrt
import os
import shutil
import subprocess
import threading
import time
import uuid
from ctypes import wintypes
from pathlib import Path
from typing import Any

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)

_HPCON = ctypes.c_void_p
_PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
_CREATE_UNICODE_ENVIRONMENT = 0x00000400
_STARTF_USESTDHANDLES = 0x00000100
_STILL_ACTIVE = 259
_INFINITE = 0xFFFFFFFF
_WAIT_OBJECT_0 = 0
_OUTPUT_MAX = 1_000_000


class _COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(ctypes.c_byte)), ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]


class _STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", _STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]


class _PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]


AVAILABLE = hasattr(_k32, "CreatePseudoConsole")

if AVAILABLE:
    _k32.CreatePipe.argtypes = [ctypes.POINTER(wintypes.HANDLE), ctypes.POINTER(wintypes.HANDLE),
                                ctypes.c_void_p, wintypes.DWORD]
    _k32.CreatePipe.restype = wintypes.BOOL
    _k32.CreatePseudoConsole.argtypes = [_COORD, wintypes.HANDLE, wintypes.HANDLE, wintypes.DWORD,
                                         ctypes.POINTER(_HPCON)]
    _k32.CreatePseudoConsole.restype = ctypes.c_long
    _k32.ResizePseudoConsole.argtypes = [_HPCON, _COORD]
    _k32.ResizePseudoConsole.restype = ctypes.c_long
    _k32.ClosePseudoConsole.argtypes = [_HPCON]
    _k32.ClosePseudoConsole.restype = None

_k32.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                                   ctypes.POINTER(ctypes.c_size_t)]
_k32.InitializeProcThreadAttributeList.restype = wintypes.BOOL
_k32.UpdateProcThreadAttribute.argtypes = [ctypes.c_void_p, wintypes.DWORD, ctypes.c_size_t, ctypes.c_void_p,
                                           ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p]
_k32.UpdateProcThreadAttribute.restype = wintypes.BOOL
_k32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
_k32.DeleteProcThreadAttributeList.restype = None
_k32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p,
                                wintypes.BOOL, wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR,
                                ctypes.POINTER(_STARTUPINFOW), ctypes.POINTER(_PROCESS_INFORMATION)]
_k32.CreateProcessW.restype = wintypes.BOOL
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CloseHandle.restype = wintypes.BOOL
_k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
_k32.GetExitCodeProcess.restype = wintypes.BOOL
_k32.TerminateProcess.argtypes = [wintypes.HANDLE, ctypes.c_uint]
_k32.TerminateProcess.restype = wintypes.BOOL
_k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
_k32.WaitForSingleObject.restype = wintypes.DWORD


def _shell_spec(exe: str) -> tuple[str, list[str], dict[str, str]]:
    extra = {"TERM": "xterm-256color", "COLORTERM": "truecolor", "CHERE_INVOKING": "1"} \
        if "bash" in Path(exe).name.lower() else {}
    return exe, [], extra


def default_shell() -> tuple[str, list[str], dict[str, str]]:
    """The shell a new terminal opens: $FREEHAND_TERMINAL_SHELL, else bash (Git for Windows), then PowerShell or cmd.

    bash is the default because it is the shell Freehand's commands run in (and the one the desktop app bundles); it
    handles Ctrl+C, POSIX tools and the agent's own commands identically. Set FREEHAND_TERMINAL_SHELL to
    powershell.exe to get a PowerShell prompt.
    """
    chosen = os.environ.get("FREEHAND_TERMINAL_SHELL")
    if chosen and os.path.isfile(chosen):
        return _shell_spec(chosen)
    from freehand.runtime import shell as _shell
    bash = _shell.find_bash()
    if bash:
        return _shell_spec(bash)
    pwsh = shutil.which("pwsh")
    if pwsh:
        return pwsh, ["-NoLogo"], {}
    powershell = shutil.which("powershell")
    if not powershell:
        candidate = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / \
            "v1.0" / "powershell.exe"
        if candidate.is_file():
            powershell = str(candidate)
    if powershell:
        return powershell, ["-NoLogo"], {}
    return os.environ.get("ComSpec") or "cmd.exe", [], {}


def _environment_block(extra: dict[str, str]) -> ctypes.Array | None:
    if not extra:
        return None
    env = {**os.environ, **extra}
    block = "\0".join(f"{k}={v}" for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())) + "\0\0"
    return ctypes.create_unicode_buffer(block, len(block))


class _Process:
    """The created process, with the part of subprocess.Popen the workbench uses: poll() and pid."""

    def __init__(self, handle: int, pid: int) -> None:
        self._handle = handle
        self.pid = pid
        self._exit: int | None = None
        self._lock = threading.Lock()

    def poll(self) -> int | None:
        with self._lock:
            if self._exit is not None:
                return self._exit
            if not self._handle:
                return self._exit
            code = wintypes.DWORD(0)
            if not _k32.GetExitCodeProcess(wintypes.HANDLE(self._handle), ctypes.byref(code)):
                return None
            if code.value == _STILL_ACTIVE:
                return None
            self._exit = int(code.value)
            return self._exit

    def terminate(self) -> None:
        if self._handle and self.poll() is None:
            _k32.TerminateProcess(wintypes.HANDLE(self._handle), 1)

    def close(self) -> None:
        with self._lock:
            handle, self._handle = self._handle, 0
            if handle:
                if self._exit is None:
                    code = wintypes.DWORD(0)
                    if _k32.GetExitCodeProcess(wintypes.HANDLE(handle), ctypes.byref(code)) \
                            and code.value != _STILL_ACTIVE:
                        self._exit = int(code.value)
                _k32.CloseHandle(wintypes.HANDLE(handle))


class Terminal:
    def __init__(self, cwd: Path, owner: str) -> None:
        if not AVAILABLE:
            raise ValueError("Integrated terminals on Windows need Windows 10 version 1809 or later.")
        self.id, self.owner, self.cwd, self.name = uuid.uuid4().hex, owner, str(cwd), ""
        self.lock = threading.Lock()
        self.output, self.offset = "", 0
        self.started = time.time()
        self._closed = False
        self._hpc: Any = None
        self._in_fd = -1
        self._out_fd = -1
        self._reader: threading.Thread | None = None
        self._start(Path(cwd))

    def _start(self, cwd: Path) -> None:
        in_read, in_write = wintypes.HANDLE(), wintypes.HANDLE()
        out_read, out_write = wintypes.HANDLE(), wintypes.HANDLE()
        if not _k32.CreatePipe(ctypes.byref(in_read), ctypes.byref(in_write), None, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        if not _k32.CreatePipe(ctypes.byref(out_read), ctypes.byref(out_write), None, 0):
            _k32.CloseHandle(in_read)
            _k32.CloseHandle(in_write)
            raise ctypes.WinError(ctypes.get_last_error())
        hpc = _HPCON()
        hr = _k32.CreatePseudoConsole(_COORD(100, 30), in_read, out_write, 0, ctypes.byref(hpc))
        # The pseudo console holds duplicates of its two ends; the caller's are closed as soon as it is made.
        _k32.CloseHandle(in_read)
        _k32.CloseHandle(out_write)
        if hr != 0:
            _k32.CloseHandle(in_write)
            _k32.CloseHandle(out_read)
            raise OSError(f"CreatePseudoConsole failed (0x{hr & 0xFFFFFFFF:08X})")
        attr: Any = None
        try:
            size = ctypes.c_size_t(0)
            _k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
            attr = ctypes.create_string_buffer(max(1, size.value))
            if not _k32.InitializeProcThreadAttributeList(attr, 1, 0, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            if not _k32.UpdateProcThreadAttribute(attr, 0, _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE, hpc,
                                                  ctypes.sizeof(_HPCON), None, None):
                raise ctypes.WinError(ctypes.get_last_error())
            si = _STARTUPINFOEXW()
            si.StartupInfo.cb = ctypes.sizeof(_STARTUPINFOEXW)
            # No inherited std handles: the pseudo console supplies the child's console handles instead.
            si.StartupInfo.dwFlags = _STARTF_USESTDHANDLES
            si.StartupInfo.hStdInput = None
            si.StartupInfo.hStdOutput = None
            si.StartupInfo.hStdError = None
            si.lpAttributeList = ctypes.cast(attr, ctypes.c_void_p)
            shell, args, extra = default_shell()
            line = ctypes.create_unicode_buffer(subprocess.list2cmdline([shell, *args]))
            env = _environment_block(extra)
            flags = _EXTENDED_STARTUPINFO_PRESENT | (_CREATE_UNICODE_ENVIRONMENT if env is not None else 0)
            pi = _PROCESS_INFORMATION()
            ok = _k32.CreateProcessW(None, line, None, None, False, flags, env, str(cwd),
                                     ctypes.byref(si.StartupInfo), ctypes.byref(pi))
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())
            _k32.CloseHandle(pi.hThread)
            self._hpc = hpc
            self.process = _Process(int(pi.hProcess), int(pi.dwProcessId))
        except BaseException:
            if attr is not None:
                _k32.DeleteProcThreadAttributeList(attr)
            _k32.ClosePseudoConsole(hpc)
            _k32.CloseHandle(in_write)
            _k32.CloseHandle(out_read)
            raise
        _k32.DeleteProcThreadAttributeList(attr)
        flags = os.O_WRONLY | getattr(os, "O_BINARY", 0)
        self._in_fd = msvcrt.open_osfhandle(int(in_write.value), flags)
        self._out_fd = msvcrt.open_osfhandle(int(out_read.value), os.O_RDONLY | getattr(os, "O_BINARY", 0))
        self._reader = threading.Thread(target=self._read, daemon=True, name="freehand-terminal")
        self._reader.start()

    def _read(self) -> None:
        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        try:
            while True:
                try:
                    data = os.read(self._out_fd, 16384)
                except OSError:
                    break
                if not data:
                    break
                with self.lock:
                    self.output += decoder.decode(data)
                    cut = max(0, len(self.output) - _OUTPUT_MAX)
                    self.output = self.output[cut:]
                    self.offset += cut
        finally:
            try:
                os.close(self._out_fd)
            except OSError:
                pass
            self._out_fd = -1
            self.process.poll()

    def read(self, after: int = 0) -> dict[str, Any]:
        with self.lock:
            return {"id": self.id, "cwd": self.cwd, "owner": self.owner, "started": self.started, "name": self.name,
                    "output": self.output[max(0, after - self.offset):], "reset": after < self.offset,
                    "cursor": self.offset + len(self.output), "exit": self.process.poll()}

    def write(self, text: str) -> None:
        if self.process.poll() is not None:
            raise ValueError("This terminal has exited. Start a new terminal.")
        data = text.encode("utf-8")
        if len(data) > 65536:
            raise ValueError("Terminal input is limited to 64 KB.")
        view = memoryview(data)
        deadline = time.monotonic() + 2
        while view:
            if time.monotonic() >= deadline:
                raise ValueError("Terminal input is blocked; only part of the paste may have been accepted.")
            try:
                view = view[os.write(self._in_fd, view):]
            except OSError:
                raise ValueError("This terminal has closed.") from None

    def resize(self, rows: int, cols: int) -> None:
        if self.process.poll() is None and self._hpc:
            _k32.ResizePseudoConsole(self._hpc, _COORD(max(10, min(cols, 500)), max(2, min(rows, 200))))

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.process.terminate()
        except Exception:  # noqa: BLE001
            pass
        if self._hpc:
            _k32.ClosePseudoConsole(self._hpc)
            self._hpc = None
        if self._reader is not None:
            self._reader.join(3)
        if self._in_fd >= 0:
            try:
                os.close(self._in_fd)
            except OSError:
                pass
            self._in_fd = -1
        self.process.close()
