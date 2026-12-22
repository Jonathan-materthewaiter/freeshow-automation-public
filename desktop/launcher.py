"""Start the installed FreeShow application and detect it without changing its state."""
import os
import shutil
import socket
import subprocess
from pathlib import Path

import gi
gi.require_version('GioUnix', '2.0')
from gi.repository import GioUnix


def running():
    for process in Path('/proc').iterdir():
        if not process.name.isdecimal():
            continue
        try:
            if process.stat().st_uid != os.getuid():
                continue
            # A zombie has already stopped. Electron child processes also use this executable.
            fields = (process / 'stat').read_text().rsplit(')', 1)[1].split()
            if fields[0] == 'Z':
                continue
            executable = Path(os.readlink(process / 'exe')).name.removesuffix(' (deleted)')
            if executable.casefold() == 'freeshow':
                return True
        except (OSError, IndexError):
            continue
    return False


def api_reachable(port):
    try:
        with socket.create_connection(('127.0.0.1', int(port)), timeout=0.15):
            return True
    except OSError:
        return False


def launch():
    for desktop_id in ('freeshow.desktop', 'FreeShow.desktop', 'org.freeshow.FreeShow.desktop'):
        entry = GioUnix.DesktopAppInfo.new(desktop_id)
        if entry:
            if not entry.launch([], None):
                raise OSError('FreeShow konnte über den Menüeintrag nicht gestartet werden.')
            return
    executable = shutil.which('freeshow')
    if executable is None:
        for candidate in ('/opt/FreeShow/freeshow', '/opt/freeshow/freeshow', '/usr/bin/freeshow'):
            if os.access(candidate, os.X_OK) and Path(candidate).is_file():
                executable = candidate
                break
    if executable is None:
        raise OSError('FreeShow wurde nicht gefunden. Bitte die FreeShow-.deb-Version installieren.')
    subprocess.Popen([executable], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
