import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import server
from test_calendar import standard_template


def block(kind, id, **fields):
    return {'kind': kind, 'id': id, **fields}


class BuilderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        projects = self.root / 'projects.json'
        projects.write_text(json.dumps({'projectTemplates': standard_template()}))
        songs = self.root / 'songs.json'
        songs.write_text(json.dumps([{'id': name, 'title': name} for name in ('song-a', 'song-b', 'reading-a', 'reading-b', 'slide-a', 'slide-b', 'epistel-show')]))
        patcher = patch.multiple(server, BETA_MODE=True, PROJECTS_FILE=str(projects), SONGS_FILE=str(songs), SERVICES_DIR=str(self.root / 'exports'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = server.app.test_client()
        with self.client.session_transaction() as session:
            session['logged_in'] = True

    def compile(self, blocks):
        response = self.client.post('/api/baukasten/compile', json={'blocks': blocks})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['shows']

    def export(self, blocks, selections=None, title='auto', announcements='auto'):
        payload = {'date': '2026-12-24', 'builder': {'blocks': blocks, 'selections': selections or {}},
                   'title': {'mode': title, 'title': 'Testtitel', 'subtitle': 'Testdatum'},
                   'announcements': {'mode': announcements, 'terms': [{'date': '25.12', 'time': '10:00', 'title': 'Testtermin', 'location': 'Testort'}]},
                   'service_data': {'shows': [{'id': 'forged-show', 'type': 'show'}]}}
        with patch.object(server.subprocess, 'run', side_effect=AssertionError('Git must not run')):
            response = self.client.post('/api/save', json=payload)
        self.assertEqual(response.status_code, 200, response.json)
        project = json.loads((self.root / 'exports' / '2026-12-24.project').read_text(encoding='utf-8'))
        self.assertEqual([item['index'] for item in project['project']['shows']], list(range(len(project['project']['shows']))))
        self.assertFalse(any('builder_slot' in item or 'builder_id' in item for item in project['project']['shows']))
        self.assertFalse(any(item.get('id') == 'forged-show' for item in project['project']['shows']))
        referenced = {item.get('id') for item in project['project']['shows']}
        self.assertTrue(set(project['shows']) <= referenced)
        return project

    def labels(self, project):
        labels = []
        for item in project['project']['shows']:
            show = project['shows'].get(item.get('id'))
            if show:
                self.assertRegex(show['name'], r'^(Titelfolie|Abkündigungen) 2026-12-24 - [a-f0-9]{20}$')
                labels.append(show['name'].split(' ')[0] + ' (Show)')
            else:
                labels.append(item.get('name', item.get('id')))
        return labels

    def test_auth_and_default_structure(self):
        unauthenticated = server.app.test_client()
        self.assertEqual(unauthenticated.get('/baukasten').status_code, 302)
        self.assertEqual(unauthenticated.get('/baukasten.html').status_code, 302)
        self.assertEqual(unauthenticated.get('/api/baukasten/catalog').status_code, 401)
        self.assertEqual(unauthenticated.post('/api/baukasten/compile', json={'blocks': []}).status_code, 401)
        with self.client.get('/baukasten') as response:
            self.assertIn(b'id="builderApply"', response.data)
        kinds = {item['kind'] for item in self.client.get('/api/baukasten/catalog').json['blocks']}
        self.assertTrue({'title', 'intro', 'song', 'welcome', 'prayer', 'reading', 'gospel', 'creed', 'sermon', 'announcements', 'lord_prayer', 'blessing', 'custom', 'show'} <= kinds)
        shows = self.compile([block('title','title'),block('intro','intro')])
        self.assertEqual([item['type'] for item in shows], ['title','section','show_placeholder'])

    def test_reorder_and_exact_export(self):
        blocks = [block('title','t'), block('intro','i'), block('song','s1'), block('reading','r1'),
                  block('custom','c',label='Freier Abschnitt'), block('song','s2'), block('reading','r2'),
                  block('announcements','a'), block('show','fixed',show_id='slide-a')]
        first = self.compile(blocks)
        selections = {'i_1':'slide-b','s1_1':'song-a','s2_1':'song-b','r1_1':'reading-a','r2_1':'reading-b','c_1':'slide-a'}
        reordered = [blocks[5], blocks[6], blocks[0], blocks[1], blocks[2], blocks[3], blocks[4], blocks[8], blocks[7]]
        second = self.compile(reordered)
        self.assertEqual({row['builder_slot'] for row in first}, {row['builder_slot'] for row in second})
        project = self.export(reordered,selections)
        self.assertEqual(self.labels(project),['Lied','song-b','Epistel / Lesung','reading-b','Titelfolie','Titelfolie (Show)','Intro','slide-b','Lied','song-a','Epistel / Lesung','reading-a','Freier Abschnitt','slide-a','slide-a','Abkündigungen','Abkündigungen (Show)'])
        self.assertEqual(len(project['shows']),2)
        self.assertEqual(project['project']['shows'][4], {'type':'section','name':'Titelfolie','color':'#FF4136','notes':'','index':4})

    def test_explicit_title_and_announcements_only(self):
        song = block('song','s')
        title = block('title','t')
        abk = block('announcements','a')
        for blocks, expected in [([song],0),([title,song],1),([song,abk],1),([title,song,abk],2)]:
            with self.subTest(blocks=blocks):
                project=self.export(blocks,{'s_1':'song-a'})
                self.assertEqual(len(project['shows']),expected)
                self.assertIn('song-a',self.labels(project))
                self.assertEqual(self.labels(project).count('Titelfolie'), int(title in blocks))
                if title in blocks:
                    self.assertEqual(self.labels(project)[:2], ['Titelfolie','Titelfolie (Show)'])
        from scripts.freeshow_sync import project_items
        for mode in ('auto', 'manual'):
            exported = self.export([song,abk,block('lord_prayer','lp')], {'s_1':'song-a'}, announcements=mode)
            _, items, generated = project_items(exported, 'beta')
            self.assertEqual([item.get('name') for item in items if item.get('type')=='section'], ['Lied','Abkündigungen','Vaterunser'])
            self.assertEqual(items[1]['id'], 'song-a')
            self.assertEqual(items[2]['color'], '#2ECC40')
            self.assertIn(items[3]['id'], generated)
            self.assertEqual(items[4]['name'], 'Vaterunser')
        manual=self.export([abk,song,title],{'a_0':'slide-a','s_1':'song-a','t_0':'slide-b'},title='none',announcements='none')
        self.assertEqual(self.labels(manual),['slide-a','Lied','song-a','slide-b'])
        self.assertEqual(manual['shows'],{})
        repeated=self.export([title,song,block('title','t2'),abk,block('announcements','a2')],{'s_1':'song-a'})
        self.assertEqual(self.labels(repeated).count('Titelfolie (Show)'),2)
        self.assertEqual(self.labels(repeated).count('Titelfolie'),2)
        for index, value in enumerate(self.labels(repeated)):
            if value == 'Titelfolie (Show)':
                self.assertEqual(self.labels(repeated)[index-1], 'Titelfolie')
        self.assertEqual(self.labels(repeated).count('Abkündigungen (Show)'),2)

    def test_validation(self):
        for blocks in ([],[block('unknown','x')],[block('song','x'),block('song','x')], [block('song','../bad')],
                       [block('show','x',show_id='unknown')],[block('custom','x',label='')], [block('song',str(i)) for i in range(61)]):
            self.assertEqual(self.client.post('/api/baukasten/compile',json={'blocks':blocks}).status_code,400)
        payload={'date':'2026-12-24','builder':{'blocks':[block('song','s')],'selections':{'s_1':'unknown'}},'title':{'mode':'none'},'announcements':{'mode':'none'}}
        self.assertEqual(self.client.post('/api/save',json=payload).status_code,400)
        payload['builder']['selections']={'bad-slot':'song-a'}
        self.assertEqual(self.client.post('/api/save',json=payload).status_code,400)
        payload['builder']['selections']={'s_1':'song-a'};payload['date']='../../wrong'
        self.assertEqual(self.client.post('/api/save',json=payload).status_code,400)
        self.assertFalse((self.root/'exports').exists())
