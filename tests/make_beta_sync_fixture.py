"""Synthetic Beta /api/save -> an isolated Git data repository, with approval checks."""
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from backend import beta_publisher, server
from backend.service_calendar import CalendarStore
from scripts.freeshow_sync import refresh_cache, cached_project


def make_fixture(root, source_name='beta'):
    root.mkdir(parents=True, exist_ok=True)
    remote, seed = root / 'remote.git', root / 'seed'
    def git(directory, *args):
        return subprocess.check_output(['git', '-C', str(directory), *args], stderr=subprocess.DEVNULL, text=True).strip()
    subprocess.run(['git', 'init', '--bare', '--initial-branch=main', str(remote)], check=True, capture_output=True)
    seed.mkdir()
    git(seed, 'init', '-b', 'main')
    (seed / 'README.md').write_text('Synthetic dedicated Beta export repository')
    git(seed, 'add', 'README.md')
    git(seed, '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'Initialize')
    git(seed, 'push', str(remote), 'main')
    services = root / 'legacy'
    services.mkdir()
    old = services / '2027-01-03.project'
    old.write_text('existing synthetic export')
    calendar = CalendarStore(root / 'calendar')
    calendar.approve(None, [
        {'date':'2027-01-03','time':'10:00','title':'Synthetischer Gottesdienst Nord','location':'Testkirche Nord'},
        {'date':'2027-01-03','time':'10:00','title':'Synthetischer Gottesdienst Süd','location':'Testkirche Süd'},
    ], True)
    events = calendar.read()['confirmed']['events']
    client = server.app.test_client()
    with client.session_transaction() as session:
        session['logged_in'] = True
    def release(event, title, approved=True, date=None):
        payload = {'publish_source':source_name, 'date':date or event['date'], 'publish_event_id':event['id'], 'approved':approved,
                   'title':{'mode':'auto','title':title,'subtitle':'Synthetischer Test'},
                   'announcements':{'mode':'auto','terms':[{'date':'10.01','time':'10:00','title':'Synthetischer Folgetermin','location':'Testkirche Nord'}]},
                   'service_data':{'shows':[{'type':'title'}, {'type':'section','name':'Lesung','color':'#0074d9'}, {'type':'announcements'}]}}
        return client.post('/api/save', json=payload)
    def local_publish(event, project, *args):
        return beta_publisher.publish_to_git(remote.as_uri(), root/'publisher', event, project, source=source_name)
    with patch.multiple(server, BETA_MODE=source_name == 'beta', SERVICES_DIR=str(services), calendar_store=calendar), \
         patch.object(beta_publisher, 'configured', return_value=True), patch.object(beta_publisher, 'publish_beta', side_effect=local_publish):
        assert client.get('/api/me').json['sync_ready'] is True
        assert release(events[0], 'Unapproved', approved=False).status_code == 400
        assert release(events[0], 'Wrong date', date='2027-01-04').status_code == 400
        with patch.object(server, 'BETA_MODE', source_name != 'beta'):
            assert release(events[0], 'Production').status_code == 403
        for event in events:
            result = release(event, 'TEST · ' + event['location'])
            assert result.status_code == 200, result.json
        result = release(events[1], 'TEST · ' + events[1]['location'] + ' · neue Version')
        assert result.status_code == 200, result.json
    assert old.read_text() == 'existing synthetic export'
    manifest = json.loads(git(remote, 'show', 'refs/heads/main:manifest.json'))
    assert len(manifest['events']) == 2
    assert manifest['events'][events[1]['id']]['latest'] == 2
    assert len(manifest['events'][events[1]['id']]['versions']) == 2
    assert len([name for name in git(remote, 'ls-tree', '-r', '--name-only', 'main').splitlines() if name.endswith('.project')]) == 3
    before = git(remote, 'rev-parse', 'main')
    source = {'git_url': remote.as_uri(), 'identity_file': str(root/'never-used'), 'manifest_directory':'.'}
    catalog = refresh_cache(source, root/'cache', source_name, [])
    assert not catalog['events'] and len(catalog['available_locations']) == 2
    selected = refresh_cache(source, root/'cache', source_name, [events[1]['location']])
    assert set(selected['events']) == {events[1]['id']}
    project = cached_project(root/'cache', selected['events'][events[1]['id']])
    assert events[1]['location'] in project['project']['name'] and 'v2' in project['project']['name']
    assert [item['type'] for item in project['project']['shows']] == ['show','section','show']
    assert git(remote, 'rev-parse', 'main') == before
    (root/'expected.json').write_text(json.dumps({'location': events[1]['location'], 'event_id':events[1]['id'], 'name':project['project']['name'], 'head':before}))
    print('Planner approval, stable IDs, two concurrent same-date events, revisions, unchanged old export, read-only isolated Git sync passed.')


if __name__ == '__main__':
    make_fixture(Path(sys.argv[1]).resolve())
