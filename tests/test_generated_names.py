"""Only synthetic local API responses; no connection or output control."""
import copy
import unittest
from unittest.mock import Mock
from backend.export_history import generated_name
from scripts.freeshow_sync import project_items, sync_project


class GeneratedShows(unittest.TestCase):
    def setUp(self):
        self.payload = {
            'project': {'id': 'fs_synthetic', 'name': '2026-12-24 22:00 Ort · v1',
                        'shows': [{'id': 'a', 'type': 'show'}, {'id': 'b', 'type': 'show'}]},
            'shows': {'a': {'name':'Titel', 'slides':{'s':{'items':[]}}},
                      'b': {'name':'Abkündigungen 2026-12-25 16:30', 'slides':{'b':{'items':[]}}}},
        }
        self.pid, self.items, self.shows = project_items(self.payload,'beta')

    def test_names(self):
        original = copy.deepcopy(self.payload)
        self.assertEqual(project_items(self.payload,'beta'), (self.pid,self.items,self.shows))
        self.assertEqual(original, self.payload)
        names = {show['name'] for show in self.shows.values()}
        self.assertEqual(len(names), 2)
        for name in names:
            self.assertIn('22-00 Ort v1', name)
            self.assertNotIn('16:30', name)
        self.assertTrue(names.isdisjoint(show['name'] for show in project_items(self.payload,'production')[2].values()))
        context = '2026-12-24 22:00 ' + 'A/B:*?' * 50 + ' · v12'
        self.assertRegex(generated_name('Titelfolie',context,'a'), r'^Titelfolie [A-Za-z0-9 -]{1,65} v12 - [a-f0-9]{20}$')

    def test_no_writes_when_foreign_changed_or_live(self):
        sid = next(iter(self.shows))
        for case in ('foreign', 'changed', 'live', 'renamed', 'order'):
            with self.subTest(case=case):
                api = Mock(output_ids=[])
                state = {'get_projects': {self.pid: {'shows': self.items}},
                         'get_shows': {}, 'get_cleared': {'all':False}}
                if case == 'foreign':
                    state['get_shows']['other'] = {'name':self.shows[sid]['name'].upper()}
                if case in ('changed', 'renamed'):
                    state['get_shows'][sid] = {'name':'Titel'}
                    state['get_show'] = dict(self.shows[sid],name='Titel',slides={}) if case=='changed' else dict(self.shows[sid],name='Edited')
                if case == 'order':
                    state['get_projects'][self.pid]['shows'] = self.items[::-1]
                api.call.side_effect=lambda action, **kwargs: state[action]
                with self.assertRaises(ValueError):
                    sync_project(api,self.payload,'beta',select=True)
                self.assertTrue(all(call.args[0].startswith('get_') for call in api.call.call_args_list))
