"""Exercise v0.1.1 through the extracted application, without real FreeShow data."""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def synthetic_processes(executable):
    pids = []
    for entry in Path('/proc').iterdir():
        if entry.name.isdecimal():
            try:
                if (entry / 'exe').resolve(strict=True) == executable:
                    pids.append(int(entry.name))
            except OSError:
                pass
    return pids


def main(package, xvfb):
    if Path('/tmp/.X129-lock').exists():
        raise RuntimeError('Test display :129 is already occupied')
    with tempfile.TemporaryDirectory(prefix='freeshow-launcher-') as temporary:
        root = Path(temporary)
        executable = root / 'freeshow'
        shutil.copy2('/usr/bin/python3', executable)
        subprocess.run(['dpkg-deb', '-x', package, root / 'package'], check=True)
        data = root / 'data'
        menus = data / 'applications'
        menus.mkdir(parents=True)
        (menus / 'freeshow.desktop').write_text(f'[Desktop Entry]\nType=Application\nName=FreeShow Synthetic\nExec={executable} -c "import time; time.sleep(120)"\nTerminal=false\n')
        with socket.socket() as reserve:
            reserve.bind(('127.0.0.1', 0))
            port = reserve.getsockname()[1]
        settings = data / 'freeshow-sync-test/settings.json'
        settings.parent.mkdir()
        settings.write_text(json.dumps({'locations': ['Testkirche Süd'], 'api_port': port, 'remote_port': 5510}))
        cache = settings.parent / 'cache/beta'
        cache.mkdir(parents=True)
        # Check that existing local data is untouched during the update.
        marker = cache / 'existing-test-file'
        marker.write_text('synthetic cache from v0.1.0')
        env = {**os.environ, 'DISPLAY': ':129', 'GDK_BACKEND': 'x11', 'GSK_RENDERER': 'cairo',
               'XDG_DATA_HOME': str(data), 'XDG_DATA_DIRS': str(data), 'XDG_CONFIG_HOME': str(root / 'config'),
               'XDG_CACHE_HOME': str(root / 'cache')}
        os.environ.update({'DISPLAY': ':129', 'GDK_BACKEND': 'x11'})
        display = subprocess.Popen([xvfb, ':129', '-screen', '0', '1280x1000x24', '-nolisten', 'tcp'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        app = None
        try:
            time.sleep(.5)
            from test_ui import click, find, until
            from gi.repository import Atspi

            def open_app():
                process = subprocess.Popen([root / 'package/usr/bin/freeshow-sync-test'], env=env)
                find('frame', 'FreeShow Sync')
                return process

            def close_app(process):
                frame = find('frame', 'FreeShow Sync')
                actions = [frame.get_action_name(i) for i in range(frame.get_n_actions())]
                close = next((i for i, action in enumerate(actions) if 'close' in action.lower()), None)
                assert close is not None, actions
                assert frame.do_action(close)
                process.wait(timeout=10)
                time.sleep(.5)

            app = open_app()
            find('label', 'FreeShow nicht erreichbar')
            assert not synthetic_processes(executable)
            switch = find('check box', 'FreeShow beim Öffnen starten')
            assert not switch.get_state_set().contains(Atspi.StateType.CHECKED)
            click(find('button', 'FreeShow starten'))
            find('label', 'FreeShow läuft · API-Port nicht erreichbar')
            first = until(lambda: synthetic_processes(executable))
            assert len(first) == 1
            click(find('button', 'FreeShow starten'))
            assert synthetic_processes(executable) == first
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', port))
                listener.listen(4)
                find('label', 'FreeShow läuft · API-Port erreichbar')
            find('label', 'FreeShow läuft · API-Port nicht erreichbar')
            click(switch)
            assert json.loads(settings.read_text())['start_freeshow'] is True
            close_app(app)
            app = None
            assert synthetic_processes(executable) == first, 'Closing Sync stopped FreeShow'
            app = open_app()
            find('label', 'FreeShow läuft · API-Port nicht erreichbar')
            assert synthetic_processes(executable) == first, 'Auto-start duplicated an existing instance'
            close_app(app)
            app = None
            os.kill(first[0], signal.SIGTERM)
            until(lambda: not synthetic_processes(executable))
            app = open_app()
            find('label', 'FreeShow läuft · API-Port nicht erreichbar')
            assert len(synthetic_processes(executable)) == 1
            switch = find('check box', 'FreeShow beim Öffnen starten')
            assert switch.get_state_set().contains(Atspi.StateType.CHECKED)
            click(switch)
            close_app(app)
            app = None
            actual = json.loads(settings.read_text())
            assert all(actual[key] == value for key, value in {'locations': ['Testkirche Süd'], 'api_port': port, 'remote_port': 5510, 'start_freeshow': False}.items())
            assert marker.read_text() == 'synthetic cache from v0.1.0'
            print('Packaged launcher passed: default off, manual launch, no duplicate, API status, persisted auto-start, independent process, existing settings and cache.')
        finally:
            if app and app.poll() is None:
                app.terminate()
                app.wait(timeout=5)
            for pid in synthetic_processes(executable):
                os.kill(pid, signal.SIGTERM)
            display.terminate()
            display.wait(timeout=5)


if __name__ == '__main__':
    main(*sys.argv[1:])
