"""Tells whether a saved process id is still the same process, by the time that process started.

Start times are kept as strings, since JavaScript cannot hold the Windows values exactly.
Nothing here ends a process.
"""
from __future__ import annotations

import os
import platform
import subprocess
from typing import Callable


Probe = Callable[[int], dict]


def _valid_pid(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _posix_creation_token(pid: int) -> tuple[str | None, str | None]:
    """(start time, None) on macOS or Linux, or (None, why not)."""
    if platform.system() == "Linux":
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8") as handle:
                fields = handle.read().split()
            return f"linux-start-ticks:{fields[21]}", None
        except FileNotFoundError:
            return None, "process not found"
        except (OSError, IndexError) as exc:
            return None, f"could not read process start ticks: {exc}"

    if platform.system() == "Darwin":
        try:
            import ctypes

            class ProcBSDInfo(ctypes.Structure):
                _fields_ = [
                    ("pbi_flags", ctypes.c_uint32),
                    ("pbi_status", ctypes.c_uint32),
                    ("pbi_xstatus", ctypes.c_uint32),
                    ("pbi_pid", ctypes.c_uint32),
                    ("pbi_ppid", ctypes.c_uint32),
                    ("pbi_uid", ctypes.c_uint32),
                    ("pbi_gid", ctypes.c_uint32),
                    ("pbi_ruid", ctypes.c_uint32),
                    ("pbi_rgid", ctypes.c_uint32),
                    ("pbi_svuid", ctypes.c_uint32),
                    ("pbi_svgid", ctypes.c_uint32),
                    ("pbi_rfu_1", ctypes.c_uint32),
                    ("pbi_comm", ctypes.c_char * 16),
                    ("pbi_name", ctypes.c_char * 32),
                    ("pbi_nfiles", ctypes.c_uint32),
                    ("pbi_pgid", ctypes.c_uint32),
                    ("pbi_pjobc", ctypes.c_uint32),
                    ("pbi_e_tdev", ctypes.c_uint32),
                    ("pbi_e_tpgid", ctypes.c_uint32),
                    ("pbi_nice", ctypes.c_int32),
                    ("pbi_start_tvsec", ctypes.c_uint64),
                    ("pbi_start_tvusec", ctypes.c_uint64),
                ]

            libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
            libproc.proc_pidinfo.argtypes = [
                ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
                ctypes.c_void_p, ctypes.c_int,
            ]
            libproc.proc_pidinfo.restype = ctypes.c_int
            info = ProcBSDInfo()
            size = ctypes.sizeof(info)
            written = libproc.proc_pidinfo(pid, 3, 0, ctypes.byref(info), size)
            if written == size:
                return (
                    f"darwin-start:{info.pbi_start_tvsec}:{info.pbi_start_tvusec}",
                    None,
                )
            if written == 0 and ctypes.get_errno() == 3:
                return None, "process not found"
        except (AttributeError, OSError):
            pass

    try:
        result = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"could not inspect process start time: {exc}"
    value = result.stdout.strip()
    if result.returncode != 0 or not value:
        return None, "process not found"
    return f"posix-lstart:{' '.join(value.split())}", None


def probe_process(pid: int) -> dict:
    """{status, pid, creation_time_100ns, reason} of a process, its status ``alive``, ``missing`` or ``unknown``.
    ``unknown`` covers refused access and failed lookups: never read it as missing or alive."""
    if not _valid_pid(pid):
        return {"status": "unknown", "pid": pid, "creation_time_100ns": None,
                "reason": "invalid pid"}

    if platform.system() != "Windows":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return {"status": "missing", "pid": pid, "creation_time_100ns": None,
                    "reason": "process not found"}
        except PermissionError:
            return {"status": "unknown", "pid": pid, "creation_time_100ns": None,
                    "reason": "process exists but metadata is inaccessible"}
        token, reason = _posix_creation_token(pid)
        if token is None:
            status = "missing" if reason == "process not found" else "unknown"
            return {"status": status, "pid": pid, "creation_time_100ns": None,
                    "reason": reason}
        return {"status": "alive", "pid": pid,
                "creation_time_100ns": token, "reason": None}

    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD),
                    ("dwHighDateTime", wintypes.DWORD)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.GetProcessTimes.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
        ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
    ]
    kernel32.GetProcessTimes.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    ERROR_INVALID_PARAMETER = 87
    STILL_ACTIVE = 259
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        error = ctypes.get_last_error()
        status = "missing" if error == ERROR_INVALID_PARAMETER else "unknown"
        return {"status": status, "pid": pid, "creation_time_100ns": None,
                "reason": f"OpenProcess failed ({error})"}

    try:
        exit_code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
            error = ctypes.get_last_error()
            return {"status": "unknown", "pid": pid, "creation_time_100ns": None,
                    "reason": f"GetExitCodeProcess failed ({error})"}
        if exit_code.value != STILL_ACTIVE:
            return {"status": "missing", "pid": pid, "creation_time_100ns": None,
                    "reason": f"process exited ({exit_code.value})"}

        created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if not kernel32.GetProcessTimes(
                handle, ctypes.byref(created), ctypes.byref(exited),
                ctypes.byref(kernel), ctypes.byref(user)):
            error = ctypes.get_last_error()
            return {"status": "unknown", "pid": pid, "creation_time_100ns": None,
                    "reason": f"GetProcessTimes failed ({error})"}
        ticks = (int(created.dwHighDateTime) << 32) | int(created.dwLowDateTime)
        return {"status": "alive", "pid": pid,
                "creation_time_100ns": str(ticks), "reason": None}
    finally:
        kernel32.CloseHandle(handle)


def capture_process_identity(pid: int, probe: Probe = probe_process) -> dict:
    """What to save beside a process just started, for ``classify_entry`` later."""
    observed = probe(pid)
    return {
        "pid": pid,
        "platform": platform.system().lower(),
        "creation_time_100ns": observed.get("creation_time_100ns"),
        "captured_status": observed.get("status", "unknown"),
    }


def classify_entry(entry, probe: Probe = probe_process) -> dict:
    """A copy of a saved record with ``recovery_state``, ``identity_verified`` and ``reason`` added."""
    if not isinstance(entry, dict):
        return {"recovery_state": "invalid_record", "identity_verified": False,
                "reason": "record is not an object", "record": entry}

    result = dict(entry)
    pid = entry.get("pid")
    if not _valid_pid(pid):
        result.update(recovery_state="invalid_record", identity_verified=False,
                      reason="record has no valid pid")
        return result

    saved_identity = entry.get("process_identity")
    if not isinstance(saved_identity, dict):
        saved_identity = {}
    expected = (saved_identity.get("creation_time_100ns")
                or entry.get("process_creation_time_100ns")
                or entry.get("creation_time_100ns"))
    expected = str(expected) if expected is not None else None

    try:
        observed = probe(pid)
    except Exception as exc:
        observed = {"status": "unknown", "pid": pid,
                    "creation_time_100ns": None,
                    "reason": f"probe failed: {type(exc).__name__}: {exc}"}

    status = observed.get("status")
    current = observed.get("creation_time_100ns")
    current = str(current) if current is not None else None
    result["observed_process"] = observed

    if status == "missing":
        state, verified = "process_missing", False
        reason = observed.get("reason") or "process is no longer running"
    elif status != "alive":
        state, verified = "identity_unknown", False
        reason = observed.get("reason") or "process identity could not be inspected"
    elif expected is None or current is None:
        state, verified = "identity_unknown", False
        reason = "PID exists but creation time is unavailable; identity is not proven"
    elif expected == current:
        state, verified = "verified_alive", True
        reason = "PID and process creation time match"
    else:
        state, verified = "pid_reused", False
        reason = "PID exists but belongs to a different process creation time"

    result.update(recovery_state=state, identity_verified=verified, reason=reason)
    return result
