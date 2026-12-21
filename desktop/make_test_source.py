"""Build the bundled demo source entirely from fictional, self-contained services."""
import sys
from pathlib import Path

from backend.export_history import publish

LOCATIONS = ['Testkirche Nord', 'Testkirche Süd', 'Testkapelle West']


def show(title, subtitle):
    return {
        'name': title, 'private': False, 'category': None,
        'settings': {'activeLayout': 'demo-layout', 'template': None},
        'timestamps': {'created': 1, 'modified': 1, 'used': None}, 'quickAccess': {}, 'meta': {},
        'slides': {'demo-slide': {'group': 'Vers', 'color': '#5825f5', 'settings': {}, 'notes': '',
                                 'globalGroup': 'verse', 'items': [
            {'style': 'top:100px;left:100px;height:400px;width:1720px;', 'type': 'text', 'align': '', 'auto': False,
             'lines': [{'align': '', 'text': [{'style': 'font-size:100px;', 'value': title}]},
                       {'align': '', 'text': [{'style': 'font-size:60px;', 'value': subtitle}]}]}
        ]}},
        'layouts': {'demo-layout': {'name': 'Standard', 'notes': '', 'slides': [{'id': 'demo-slide'}]}},
        'media': {},
    }


def build(root):
    events = [('nord-1', '2027-01-03', '10:00', LOCATIONS[0]),
              ('sued-1', '2027-01-03', '10:00', LOCATIONS[1]),
              ('west-1', '2027-01-06', '18:00', LOCATIONS[2]),
              ('nord-2', '2027-01-10', '15:30', LOCATIONS[0])]
    for event_id, day, at, location in events:
        event = {'id': event_id, 'date': day, 'time': at, 'location': location}
        payload = {'project': {'id': event_id, 'name': 'Synthetischer Gottesdienst', 'parent': '/', 'created': 1, 'modified': 1,
                               'shows': [{'type': 'show', 'id': 'demo-title'},
                                         {'type': 'section', 'name': 'Lesung', 'color': '#0074d9'},
                                         {'type': 'show', 'id': 'demo-reading'}]},
                   'parentFolder': 'FreeShow Sync Test', 'files': [],
                   'shows': {'demo-title': show('TEST · Gottesdienst', f'{day} · {at} · {location}'),
                             'demo-reading': show('TEST · Lesung', 'Dies ist eine synthetische Testfolie.')}}
        publish(root, 'beta', event, payload, approved=True)


if __name__ == '__main__':
    build(Path(sys.argv[1]))
