"""Targeted package/UI test for the upcoming and archive views (no FreeShow data)."""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path


def main(package, xvfb):
    if Path('/tmp/.X129-lock').exists():
        raise RuntimeError('Test display :129 already in use')
    today = date.today()
    north, south, west = 'Testkirche Nord', 'Testkirche Süd', 'Testkapelle West'
    def event(ident, offset, at, location):
        return {'id': ident, 'date': (today + timedelta(days=offset)).isoformat(), 'time': at, 'location': location}
    events = [event('later', 45, '12:00', south), event('yesterday-early', -1, '08:00', north),
              event('today-evening', 0, '18:00', south), event('old', -500, '10:00', north),
              event('tomorrow', 1, '10:00', north), event('today-morning', 0, '07:00', north),
              event('yesterday-late', -1, '16:00', south), event('excluded', 1, '09:00', west)]
    def rows_for(identifiers):
        by_id = {event['id']: event for event in events}
        return [(date.fromisoformat(by_id[ident]['date']).strftime('%d.%m.%Y') + '   ·   ' + by_id[ident]['time'] + ' Uhr',
                 by_id[ident]['location']) for ident in identifiers]
    upcoming = ['today-morning','today-evening','tomorrow','later']
    archive = ['yesterday-late','yesterday-early','old']
    with tempfile.TemporaryDirectory(prefix='freeshow-archive-') as temporary:
        root = Path(temporary)
        subprocess.run(['dpkg-deb','-x',package,root/'package'],check=True)
        data = root/'data'; cache = data/'freeshow-sync-test/cache/beta'; cache.mkdir(parents=True)
        manifest = cache/'manifest.json'
        manifest.write_text(json.dumps({'environment':'beta','schema':1,'events':{event['id']:event for event in events}}))
        preserved = manifest.read_bytes()
        marker = cache/'previous-export.project'; marker.write_text('synthetic prior export kept for offline use')
        (data/'freeshow-sync-test/settings.json').write_text(json.dumps({'locations':[north,south],'source':'test','start_freeshow':False}))
        env = {**os.environ,'DISPLAY':':129','GDK_BACKEND':'x11','GSK_RENDERER':'cairo','XDG_DATA_HOME':str(data),
               'XDG_CONFIG_HOME':str(root/'config'),'XDG_CACHE_HOME':str(root/'cache')}
        os.environ['DISPLAY']=':129'
        display=subprocess.Popen([xvfb,':129','-screen','0','1280x1000x24','-nolisten','tcp'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        app=None
        try:
            time.sleep(.5)
            from test_ui import click, find, walk, until
            app=subprocess.Popen([root/'package/usr/bin/freeshow-sync-test'],env=env)
            find('frame','FreeShow Sync')
            def visible_rows():
                values=[node.get_name() for node in walk(find('list')) if node.get_role_name()=='label']
                return list(zip(values[::2],values[1::2]))
            until(lambda: visible_rows()==rows_for(upcoming))
            # Include every event from today even if its scheduled time has already passed.
            print('Upcoming (including today), ascending and location filter passed.',flush=True)
            click(find('toggle button','Archiv · vergangene'))
            until(lambda: visible_rows()==rows_for(archive))
            click(find('check box', south))
            until(lambda: visible_rows()==rows_for(['yesterday-early','old']))
            click(find('toggle button','Kommende (inkl. heute)'))
            until(lambda: visible_rows()==rows_for(['today-morning','tomorrow']))
            assert manifest.read_bytes()==preserved and marker.read_text()=='synthetic prior export kept for offline use'
            print('Archive latest first; switching filters and sites preserves the offline manifest and export file.',flush=True)
        finally:
            if app and app.poll() is None:app.terminate();app.wait(timeout=5)
            display.terminate();display.wait(timeout=5)


if __name__ == '__main__':
    main(*sys.argv[1:])
