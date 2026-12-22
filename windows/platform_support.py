"""Windows integrations for the portable FreeShow Sync client."""

import ctypes
from ctypes import wintypes
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def configure_dpi():
    """Use system-DPI-aware rendering before Tk creates its first window."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        awareness = user32.SetProcessDpiAwarenessContext
        awareness.argtypes = [ctypes.c_void_p]
        awareness.restype = wintypes.BOOL
        awareness(ctypes.c_void_p(-2))
    except AttributeError:
        user32.SetProcessDPIAware()


def bundled_git_path(portable_root):
    root = Path(portable_root)
    paths = [root / "git" / "cmd", root / "git" / "usr" / "bin"]
    if all(
        (paths[0] / "git.exe").is_file() and (paths[1] / name).is_file()
        for name in ("ssh.exe", "ssh-keygen.exe")
    ):
        return (
            os.pathsep.join(map(str, paths)) + os.pathsep + os.environ.get("PATH", "")
        )
    raise OSError(
        "Die mitgelieferten Git- und SSH-Dateien fehlen. Bitte das vollständige ZIP entpacken."
    )


def is_freeshow_executable(name):
    return bool(
        re.fullmatch(
            r"freeshow(?:-\d+(?:\.\d+)+(?:-[a-z0-9.]+)?)?\.exe",
            str(name),
            re.IGNORECASE,
        )
    )


def running():
    class ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise OSError("Laufende Windows-Prozesse konnten nicht geprüft werden.")
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
    kernel.Process32FirstW.restype = wintypes.BOOL
    kernel.Process32NextW.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    try:
        entry = ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        has_entry = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        if not has_entry:
            raise OSError("Laufende Windows-Prozesse konnten nicht geprüft werden.")
        while has_entry:
            if is_freeshow_executable(entry.szExeFile):
                return True
            ctypes.set_last_error(0)
            has_entry = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        if ctypes.get_last_error() not in (0, 18):
            raise OSError(
                "Windows-Prozessliste konnte nicht vollständig geprüft werden."
            )
        return False
    finally:
        kernel.CloseHandle(snapshot)


def acquire_instance():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    ctypes.set_last_error(0)
    handle = kernel.CreateMutexW(None, False, r"Local\FreeShowSyncBetaClient")
    if not handle:
        raise OSError("Die Windows-Instanzsperre konnte nicht erstellt werden.")
    if ctypes.get_last_error() == 183:
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle(handle)
        return None
    # The operating system releases the mutex handle when this process exits.
    return handle


def api_reachable(port):
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.15):
            return True
    except (OSError, ValueError, OverflowError):
        return False


def find_executable(saved=""):
    candidates = [Path(saved)] if saved else []
    for key, suffix in (
        ("LOCALAPPDATA", ("Programs", "FreeShow", "FreeShow.exe")),
        ("ProgramFiles", ("FreeShow", "FreeShow.exe")),
    ):
        if os.environ.get(key):
            candidates.append(Path(os.environ[key]).joinpath(*suffix))
    command = shutil.which("FreeShow.exe")
    if command:
        candidates.append(Path(command))
    if os.name == "nt":
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(
                    hive,
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\FreeShow.exe",
                ) as key:
                    candidates.append(Path(winreg.QueryValue(key, None).strip('"')))
            except OSError:
                pass
    return next(
        (
            candidate
            for candidate in candidates
            if candidate.is_file() and is_freeshow_executable(candidate.name)
        ),
        None,
    )


def launch(executable):
    if not executable.is_file() or not is_freeshow_executable(executable.name):
        raise OSError("Bitte eine gültige FreeShow.exe auswählen.")
    subprocess.Popen(
        [str(executable)],
        cwd=executable.parent,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )


def valid_lan_addresses(records):
    if isinstance(records, dict):
        records = [records]
    result = []
    for record in records or []:
        try:
            address = ipaddress.IPv4Address(record["IPAddress"])
            name = record["Name"]
            if not isinstance(name, str) or not name.strip():
                continue
        except (ValueError, KeyError, TypeError):
            continue
        if not (
            address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_unspecified
            or address.is_reserved
        ):
            result.append((name, str(address)))
    return sorted(set(result))


def lan_addresses():
    shell = (
        Path(os.environ.get("SystemRoot", r"C:\Windows"))
        / "System32/WindowsPowerShell/v1.0/powershell.exe"
    )
    command = r"""[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; $result = @(Get-NetAdapter -Physical -ErrorAction Stop | Where-Object {$_.Status -eq 'Up'} | ForEach-Object {$a=$_; Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object {$_.AddressState -eq 'Preferred'} | ForEach-Object {[PSCustomObject]@{Name=$a.Name;IPAddress=$_.IPAddress}}}); ConvertTo-Json -InputObject $result -Compress"""
    output = subprocess.check_output(
        [str(shell), "-NoProfile", "-NonInteractive", "-Command", command],
        creationflags=NO_WINDOW,
        timeout=15,
        stderr=subprocess.DEVNULL,
    )
    return valid_lan_addresses(json.loads(output.decode("utf-8-sig")))
