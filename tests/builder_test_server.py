"""Temporary, synthetic Flask instance used by the browser regression test."""
import json
import os
import signal
import tempfile
from pathlib import Path

from werkzeug.serving import make_server
from backend import server
from backend.service_calendar import CalendarStore
from test_calendar import standard_template


with tempfile.TemporaryDirectory() as temporary:
    root = Path(temporary)
    os.environ.update(APP_USER='test-builder', APP_PASSWORD='synthetic-test-password', APP_USERS='')
    server.BETA_MODE = True
    server.SERVICES_DIR = str(root / 'exports')
    server.LOGIN_STATE = str(root / 'login.json')
    server.PROJECTS_FILE = str(root / 'projects.json')
    server.SONGS_FILE = str(root / 'songs.json')
    Path(server.PROJECTS_FILE).write_text(json.dumps({'projectTemplates': standard_template()}))
    Path(server.SONGS_FILE).write_text(json.dumps([{'id': show, 'title': show} for show in ('song-a','song-b','slide-a','slide-b','epistel-show')]))
    server.calendar_store = CalendarStore(root / 'calendar')
    server.calendar_store.approve(None, [
        {'date':'2026-12-24','time':'15:00','title':'Testgottesdienst A','location':'Testort A'},
        {'date':'2026-12-24','time':'15:00','title':'Testgottesdienst B','location':'Testort B'},
        {'date':'2026-12-25','time':'10:00','title':'Testtermin','location':'Testort C'},
    ], True)
    if os.environ.get('SYNTHETIC_ANNOUNCEMENT_TEST') == '1':
        from backend import beta_publisher
        from backend.export_history import publish
        beta_publisher.configured = lambda source: source == 'beta'
        def local_release(event, project, *_):
            revision, _ = publish(root / 'synthetic', 'beta', event, project, approved=True)
            return revision
        beta_publisher.publish_beta = local_release
    http = make_server('127.0.0.1', 0, server.app, threaded=True)
    def stop(_signum, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    print(f'READY {http.server_port} {root}', flush=True)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
