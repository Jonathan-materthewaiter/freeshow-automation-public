import io
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from backend import server
from backend.announcement_layout import ROWS_PER_SLIDE, TEXT_WIDTH, text_measure
from backend.church_calendar import compute_easter, get_church_year_for_date, get_church_year_name
from backend.pdf_calendar import MAX_PDF_BYTES, _events_from_cells
from backend.service_calendar import CalendarStore, next_events


def event(event_id, day, at, location='Testkirche', title='Testgottesdienst'):
    return {'id': event_id, 'date': day, 'time': at, 'title': title, 'location': location,
            'source': 'Test.pdf', 'review_required': True, 'warnings': []}


def standard_template():
    shows = []
    for name in ('Intro', 'Lied 1', 'Liturgie', 'Epistel', 'Lied 2', 'Evangelium',
                 'Glaubensbekenntnis', 'Lied 3', 'Predigt', 'Lied 4', 'Abkündigungen', 'Lied 5', 'Vaterunser'):
        shows.append({'type': 'section', 'name': name, 'index': len(shows)})
        if name.startswith('Lied') or name in ('Intro', 'Abkündigungen'):
            shows.append({'type': 'show_placeholder', 'name': '—', 'index': len(shows)})
        else:
            shows.append({'id': name.lower() + '-show', 'index': len(shows)})
    return {'standard': {'name': 'Gottesdienst', 'shows': shows}}


class CalendarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.events = [
            event('current', '2026-12-24', '16:30', 'Testort A'),
            event('simultaneous', '2026-12-24', '16:30', 'Testort B'),
            event('earlier', '2026-12-24', '15:00'),
            event('later', '2026-12-24', '17:30'),
            event('holiday', '2026-12-25', '10:00'),
            event('sunday', '2026-12-27', '17:00'),
            event('next-week', '2026-12-28', '10:00'),
        ]
        self.store = CalendarStore(self.root / 'calendar', importer=lambda *_: {
            'source': 'Test.pdf', 'status': 'draft', 'ocr_language': 'deu',
            'warnings': [], 'events': self.events, 'count': len(self.events),
        })
        projects = self.root / 'projects.json'
        projects.write_text(json.dumps({'projectTemplates': standard_template()}))
        songs = self.root / 'songs.json'
        songs.write_text(json.dumps([{'id': 'test-song', 'title': 'Testlied'}]))
        patcher = patch.multiple(server, BETA_MODE=True, calendar_store=self.store,
                                 PROJECTS_FILE=str(projects), SONGS_FILE=str(songs),
                                 SERVICES_DIR=str(self.root / 'exports'))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = server.app.test_client()
        with self.client.session_transaction() as session:
            session['logged_in'] = True

    def upload(self, content=b'%PDF-test', year='2026'):
        response = self.client.post('/api/calendar/import', data={
            'pdf': (io.BytesIO(content), 'Test.pdf'), 'start_year': year,
        })
        response.request.input_stream.close()
        return response

    def wait_for_import(self):
        for _ in range(500):
            state = self.client.get('/api/calendar').json
            if state['import']['status'] != 'processing':
                return state
            time.sleep(.05)
        self.fail('PDF import did not complete')

    def approve(self, revision, events, confirmed=True):
        return self.client.post('/api/calendar/approve', json={
            'revision': revision, 'events': events, 'confirmed': confirmed,
        })

    def test_calendar_requires_login(self):
        client = server.app.test_client()
        self.assertEqual(client.get('/api/calendar').status_code, 401)
        self.assertEqual(client.get('/api/calendar/next').status_code, 401)
        self.assertEqual(client.post('/api/calendar/import').status_code, 401)
        self.assertEqual(client.post('/api/calendar/approve', json={}).status_code, 401)

    def test_import_approval_and_calendar_suggestions(self):
        self.assertEqual(self.upload().status_code, 202)
        state = self.wait_for_import()
        self.assertEqual(state['import']['status'], 'complete')
        self.assertIsNone(state['confirmed'])
        self.assertTrue(self.client.get('/api/calendar/next?event_id=current').json['warning'])
        draft = state['draft']
        self.assertEqual(self.approve(draft['id'], draft['events'], False).status_code, 400)
        changed = [dict(item) for item in draft['events'] if item['id'] != 'earlier']
        changed[0]['title'] = 'Korrigierter Gottesdienst'
        changed.append({'date': '2026-12-26', 'time': '10:00', 'location': 'Testort C', 'title': 'Manueller Termin'})
        invalid = [dict(item) for item in changed]
        invalid[0]['time'] = ''
        self.assertEqual(self.approve(draft['id'], invalid).status_code, 400)
        response = self.approve(draft['id'], changed)
        self.assertEqual(response.status_code, 200)
        confirmed = response.json['confirmed']
        self.assertIsNone(response.json['draft'])
        self.assertEqual(len(confirmed['events']), 7)
        self.assertTrue(all(not item['review_required'] for item in confirmed['events']))
        self.assertEqual(self.approve(draft['id'], changed).status_code, 400)
        self.assertEqual(self.store.read()['confirmed'], confirmed)
        result = self.client.get('/api/calendar/next?event_id=current').json
        self.assertEqual(result['selected']['title'], 'Korrigierter Gottesdienst')
        self.assertEqual(result['until'], '2026-12-27')
        self.assertEqual([item['date'] for item in result['events']], [
            '2026-12-24', '2026-12-24', '2026-12-25', '2026-12-26', '2026-12-27',
        ])
        self.assertEqual(result['events'][0]['id'], 'simultaneous')
        self.assertNotIn('current', [item['id'] for item in result['events']])
        self.assertTrue(next_events(confirmed, 'next-week')['warning'])
        self.assertTrue(next_events(confirmed, 'unknown')['warning'])

    def test_failed_import_does_not_replace_confirmation(self):
        confirmed = self.approve(None, [dict(item, id=None) for item in self.events]).json['confirmed']
        self.assertEqual(self.upload(b'not a PDF').status_code, 400)
        self.assertEqual(self.upload(b'%PDF-' + b'x' * MAX_PDF_BYTES).status_code, 400)
        self.assertEqual(self.upload(b'%PDF-' + b'x' * (MAX_PDF_BYTES + 1024 * 1024)).status_code, 413)
        self.assertEqual(self.upload(year='').status_code, 400)
        # A corrupt file with PDF signature is rejected by the actual parser.
        self.store.importer = CalendarStore(self.root / 'unused').importer
        self.assertEqual(self.upload(b'%PDF-corrupt').status_code, 202)
        state = self.wait_for_import()
        self.assertEqual(state['import']['status'], 'error')
        self.assertEqual(state['confirmed'], confirmed)
        self.assertEqual(list(self.store.directory.glob('.upload-*')), [])

    def test_only_one_pdf_import_can_run(self):
        importer = self.store.importer
        release = threading.Event()

        def delayed(*args):
            if not release.wait(5):
                raise RuntimeError('Test did not release import')
            return importer(*args)

        self.store.importer = delayed
        try:
            self.assertEqual(self.upload().status_code, 202)
            self.assertEqual(self.upload().status_code, 400)
        finally:
            release.set()
        self.assertEqual(self.wait_for_import()['import']['status'], 'complete')

    def test_unreadable_cells_are_not_invented(self):
        cells = {(row, column): ('', None) for row in range(4) for column in range(5)}
        cells[1, 0] = ('Do. 24. Dezember', 95)
        cells[1, 1] = ('15.00 Uhr Gottesdienst 17.30 Uhr Andacht', 92)
        cells[2, 0] = ('unlesbar', 20)
        cells[2, 1] = ('Gottesdienst', 40)
        cells[3, 0] = ('', 0)
        cells[3, 1] = ('', 0)
        events, warnings, _, _ = _events_from_cells(cells, 2026, 'Test.pdf', 1, None, None)
        self.assertEqual([item['time'] for item in events], ['15:00', '17:30', None, None])
        self.assertIsNone(events[2]['date'])
        self.assertIsNone(events[3]['date'])
        self.assertTrue(events[2]['warnings'])
        self.assertTrue(warnings)

    def test_actual_date_and_fixed_holidays(self):
        for day, expected in [(date(2026, 12, 24), 'Gottesdienst'), (date(2026, 12, 25), '1. Weihnachtstag'),
                              (date(2026, 12, 26), '2. Weihnachtstag'), (date(2027, 1, 1), 'Neujahr')]:
            result = self.client.get(f'/api/church-year?date={day.isoformat()}').json
            self.assertEqual(result['title_date'], day.isoformat())
            self.assertEqual(result['title_name'], expected)
        easter = compute_easter(2027)
        from datetime import timedelta
        self.assertEqual(get_church_year_name(easter - timedelta(days=2)), 'Karfreitag')
        self.assertEqual(get_church_year_name(easter + timedelta(days=39)), 'Himmelfahrt')
        self.assertEqual(get_church_year_name(easter + timedelta(days=56)), 'Trinitatis')
        self.assertEqual(get_church_year_for_date(date(2026, 12, 27))[3], '2027-01-03')

    def export(self, shows, title_mode='auto', abk_mode='auto', terms=None):
        if terms is None:
            terms = [
                {'date': '24.12', 'title': 'Testtermin', 'time': '17:30', 'location': 'Testkirche'},
                {'date': '25.12', 'title': 'Feiertag', 'time': '10:00', 'location': 'Testort'},
            ]
        data = {'date': '2026-12-24', 'title': {'mode': title_mode, 'title': 'Testtitel', 'subtitle': '24.12.2026'},
                'announcements': {'mode': abk_mode, 'terms': terms}, 'service_data': {'shows': shows}}
        with patch.object(server.subprocess, 'run', side_effect=AssertionError('Git must not run in beta')):
            self.assertEqual(self.client.post('/api/save', json=data).status_code, 200)
        return json.loads((self.root / 'exports' / '2026-12-24.project').read_text(encoding='utf-8'))

    def test_standard_and_film_exports(self):
        templates = self.client.get('/api/templates').json
        self.assertEqual(templates['standard'], standard_template()['standard'])
        normal = []
        section = ''
        for item in templates['standard']['shows']:
            if item.get('type') == 'section':
                section = item['name']
            if item.get('type') == 'show_placeholder':
                if section in ('Intro', 'Abkündigungen'):
                    continue
                item = {'id': section.lower().replace(' ', '-'), 'type': 'show'}
            normal.append(item)
        project = self.export(normal)
        ordered = project['project']['shows']
        labels = [project['shows'].get(item.get('id'), {}).get('name', item.get('name', item.get('id'))) for item in ordered]
        self.assertEqual(sum(f'lied-{number}' in labels for number in range(1, 6)), 5)
        self.assertLess(labels.index('Evangelium'), labels.index('Glaubensbekenntnis'))
        self.assertLess(next(i for i, label in enumerate(labels) if label.startswith('Abkündigungen 2026-12-24 - ')), labels.index('lied-5'))
        self.assertEqual([item['index'] for item in ordered], list(range(len(ordered))))
        film = templates['filmgottesdienst']['shows']
        for excluded in ([], ['Epistel'], ['Evangelium'], ['Epistel', 'Evangelium']):
            shows = []
            for item in film:
                if item.get('optional_group') in excluded:
                    continue
                item = {key: value for key, value in item.items() if key != 'optional_group'}
                if item.get('type') == 'show_placeholder':
                    item = {'id': item['name'].lower().replace(' ', '-'), 'type': 'show'}
                shows.append(item)
            project = self.export(shows)
            ordered = project['project']['shows']
            labels = [project['shows'].get(item.get('id'), {}).get('name', item.get('name', item.get('id'))) for item in ordered]
            self.assertRegex(labels[0], r'^Titelfolie 2026-12-24 - [a-f0-9]{20}$')
            self.assertEqual(labels[-2:], ['Vaterunser', 'vaterunser-show'])
            self.assertRegex(labels[labels.index('lied-3') + 1], r'^Abkündigungen 2026-12-24 - [a-f0-9]{20}$')
            self.assertEqual(labels[labels.index('lied-3') + 2], 'lied-4')
            self.assertEqual('Epistel' in labels, 'Epistel' not in excluded)
            self.assertEqual('evangelium-show' in labels, 'Evangelium' not in excluded)
            self.assertNotIn('Glaubensbekenntnis', labels)
            announcement = next(sh for sh in project['shows'].values() if sh['name'].startswith('Abkündigungen'))
            slide_lines = [line for slide in announcement['slides'].values() for line in slide['items'][0]['lines']]
            self.assertIn('17:30', ''.join(part['value'] for line in slide_lines for part in line['text']))
        disabled = self.export(film, title_mode='none', abk_mode='none')
        self.assertEqual(disabled['project']['shows'][0]['type'], 'show_placeholder')
        self.assertEqual(disabled['shows'], {})

    def assert_announcement_layout(self, announcement, terms):
        layout = announcement['layouts'][announcement['settings']['activeLayout']]
        slide_ids = [item['id'] for item in layout['slides']]
        self.assertEqual(slide_ids, list(announcement['slides']))
        measure = text_measure()
        fragments = []
        for slide_id in slide_ids:
            body, header, title = announcement['slides'][slide_id]['items']
            self.assertEqual(body['style'], 'top:313.79px;left:50.00px;height:733.21px;width:1820.00px;')
            self.assertEqual(len(header['lines']), 1)
            self.assertIn('font-size:105px;', header['lines'][0]['text'][0]['style'])
            self.assertIn('font-size:150px;', title['lines'][0]['text'][0]['style'])
            self.assertLessEqual(len(body['lines']), ROWS_PER_SLIDE)
            for line in body['lines']:
                value = ''.join(part['value'] for part in line['text'])
                self.assertLessEqual(measure(value), TEXT_WIDTH + .01)
                self.assertTrue(all('font-size:105px;' in part['style'] for part in line['text']))
                fragments.append(value)
        expected = ''.join(f"{term['date']} {term['title']} um {term['time']} {server.LOCATION_PREP.get(term['location'], 'in')} {term['location']}" for term in terms)
        self.assertEqual(''.join(fragments), expected)

    def test_announcements_fit_without_reducing_font_size(self):
        short = {'date': '1.1', 'title': 'A', 'time': '9:00', 'location': 'B'}
        for count in (1, ROWS_PER_SLIDE, ROWS_PER_SLIDE + 1):
            terms = [dict(short) for _ in range(count)]
            _, show = server.build_announcements_show(terms, 'Nächste Gottesdienste', '2027-01-01', '09:00')
            self.assertEqual(len(show['slides']), (count + ROWS_PER_SLIDE - 1) // ROWS_PER_SLIDE)
            self.assert_announcement_layout(show, terms)
        terms = [dict(short, title='Ein Gottesdienst mit einem sehr langen Titel und vielen zusätzlichen Worten ' * 8),
                 dict(short, title='W' * 220)]
        _, show = server.build_announcements_show(terms, 'Nächste Gottesdienste', '2027-01-01', '09:00')
        self.assertGreater(len(show['slides']), 2)
        self.assert_announcement_layout(show, terms)

    @unittest.skipUnless(os.environ.get('FREESHOW_TEST_PDF'), 'Public example PDF path not provided')
    def test_public_example_pdf_real_ocr(self):
        self.store.importer = CalendarStore(self.root / 'unused').importer
        with open(os.environ['FREESHOW_TEST_PDF'], 'rb') as pdf:
            response = self.client.post('/api/calendar/import', data={'pdf': (pdf, 'Public-example.pdf'), 'start_year': '2026'})
        response.request.input_stream.close()
        self.assertEqual(response.status_code, 202)
        state = self.wait_for_import()
        self.assertEqual(state['import']['status'], 'complete', state['import'])
        self.assertIsNone(state['confirmed'])
        events = state['draft']['events']
        self.assertEqual(len(events), 32)
        christmas = {(item['time'], item['location']) for item in events if item['date'] == '2026-12-24'}
        self.assertEqual(christmas, {
            ('15:00', 'Oberschule Lamspringe'), ('16:30', 'Oberschule Lamspringe'),
            ('16:30', 'Graster Kirche'), ('17:30', 'Graster Kirche'),
            ('18:00', 'Auferstehungskirche Neuhof'), ('22:00', 'Auferstehungskirche Neuhof'),
        })
        self.assertTrue(any(item['date'] == '2026-12-25' for item in events))
        self.assertTrue(any(item['date'] == '2026-12-26' for item in events))
        self.assertTrue(all(item['date'][:4] == '2027' for item in events if item['date'][5:7] in ('01', '02')))
        self.assertTrue(all(item['date'] and item['time'] and item['review_required'] for item in events))
        self.assertTrue(all(item['warnings'] for item in events if item['location'] == 'Oberschule Lamspringe'))
        if reference_path := os.environ.get('FREESHOW_TEST_REFERENCE'):
            reference = json.loads(Path(reference_path).read_text())['events']
            self.assertEqual([(item['date'], item['time'], item['location']) for item in events],
                             [(item['date'], item['time'], item['location']) for item in reference])
        approved = self.approve(state['draft']['id'], events)
        self.assertEqual(approved.status_code, 200)
        selected = next(item for item in events if item['date'] == '2026-12-24' and item['time'] == '15:00')
        upcoming = self.client.get('/api/calendar/next?event_id=' + selected['id']).json
        self.assertEqual(upcoming['until'], '2026-12-27')
        self.assertEqual(len(upcoming['events']), 8)
        terms = [{'date': date.fromisoformat(item['date']).strftime('%d.%m'), 'title': item['title'],
                  'time': item['time'], 'location': item['location']} for item in upcoming['events']]
        film = self.client.get('/api/templates').json['filmgottesdienst']['shows']
        project = self.export(film, terms=terms)
        announcements = next(show for show in project['shows'].values() if show['name'].startswith('Abkündigungen'))
        self.assertGreater(len(announcements['slides']), 1)
        self.assert_announcement_layout(announcements, terms)


if __name__ == '__main__':
    unittest.main()
