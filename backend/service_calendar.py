"""Private runtime state for OCR drafts, explicit approvals and suggestions."""

import fcntl
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.pdf_calendar import MAX_PDF_BYTES, PDFCalendarError, import_pdf


MAX_EVENTS = 500
IMPORT_TIMEOUT = 240


class CalendarError(ValueError):
    pass


def _now():
    return datetime.now(timezone.utc).isoformat()


def _event_order(event):
    return event['date'], event['time'], event['location'], event['id']


def next_events(confirmed, selected_id):
    if confirmed is None:
        return {'selected': None, 'events': [], 'warning': 'Es gibt noch keinen freigegebenen Gottesdienstkalender.'}
    selected = next((event for event in confirmed['events'] if event['id'] == selected_id), None)
    if selected is None:
        return {'selected': None, 'events': [], 'warning': 'Bitte den geplanten Gottesdienst aus dem freigegebenen Kalender auswählen.'}
    selected_date = date.fromisoformat(selected['date'])
    sunday = selected_date + timedelta(days=(6 - selected_date.weekday()) % 7 or 7)
    events = [event for event in confirmed['events']
              if event['id'] != selected_id
              and (event['date'], event['time']) >= (selected['date'], selected['time'])
              and event['date'] <= sunday.isoformat()]
    events.sort(key=_event_order)
    return {'selected': selected, 'events': events, 'until': sunday.isoformat(),
            'warning': '' if events else 'Keine bestätigten Folgetermine bis einschließlich des nächsten Sonntags vorhanden.'}


class CalendarStore:
    def __init__(self, directory, importer=import_pdf):
        self.directory = Path(directory)
        self.importer = importer

    @contextmanager
    def _locked(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (self.directory / '.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self):
        path = self.directory / 'calendar.json'
        if not path.exists():
            return {'confirmed': None, 'draft': None, 'import': None}
        try:
            state = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(state, dict) or not {'confirmed', 'draft', 'import'} <= state.keys():
                raise ValueError('calendar state')
            return state
        except (OSError, ValueError) as exc:
            raise CalendarError('Gespeicherter Kalender konnte nicht gelesen werden.') from exc

    def _write(self, state):
        fd, path = tempfile.mkstemp(prefix='.calendar-', dir=self.directory)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(state, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(path, self.directory / 'calendar.json')
        finally:
            Path(path).unlink(missing_ok=True)

    def _recover(self, state):
        job = state.get('import')
        if job and job['status'] == 'processing' and time.time() - job['started'] > IMPORT_TIMEOUT:
            job.update(status='error', message='PDF-Import unterbrochen oder Zeitlimit erreicht. Bitte erneut versuchen.')
            self._write(state)
            shutil.rmtree(self.directory / f".upload-{job['id']}", ignore_errors=True)
        for directory in self.directory.glob('.upload-*'):
            if job and job['status'] == 'processing' and directory.name == f".upload-{job['id']}":
                continue
            try:
                if time.time() - directory.stat().st_mtime > IMPORT_TIMEOUT:
                    shutil.rmtree(directory, ignore_errors=True)
            except FileNotFoundError:
                pass

    def read(self):
        with self._locked():
            state = self._read()
            self._recover(state)
            return state

    def start_import(self, stream, filename, start_year):
        if not isinstance(start_year, int) or not 1900 <= start_year <= 2200:
            raise CalendarError('Bitte das Jahr der ersten Datumszeile angeben.')
        # Keep the original display name, never use it as a filesystem path.
        source = filename.replace('\\', '/').rsplit('/', 1)[-1].strip()[:200]
        if not source or not source.lower().endswith('.pdf'):
            raise CalendarError('Bitte eine PDF-Datei auswählen.')
        with self._locked():
            state = self._read()
            self._recover(state)
            if state['import'] and state['import']['status'] == 'processing':
                raise CalendarError('Ein PDF-Import läuft bereits.')
            job_id = uuid.uuid4().hex
            directory = self.directory / f'.upload-{job_id}'
            directory.mkdir(mode=0o700)
            path = directory / 'document.pdf'
            try:
                size = 0
                with path.open('xb') as output:
                    while chunk := stream.read(64 * 1024):
                        size += len(chunk)
                        if size > MAX_PDF_BYTES:
                            raise CalendarError('PDF ist größer als 8 MiB.')
                        output.write(chunk)
                with path.open('rb') as uploaded:
                    if uploaded.read(5) != b'%PDF-':
                        raise CalendarError('Die hochgeladene Datei ist kein PDF.')
                state['import'] = {'id': job_id, 'status': 'processing', 'source': source, 'started': time.time()}
                self._write(state)
            except Exception:
                shutil.rmtree(directory, ignore_errors=True)
                raise
        worker = threading.Thread(target=self._finish_import, args=(job_id, path, start_year, source), daemon=True)
        try:
            worker.start()
        except RuntimeError as exc:
            self._complete(job_id, None, 'PDF-Import konnte nicht gestartet werden.')
            shutil.rmtree(directory, ignore_errors=True)
            raise CalendarError('PDF-Import konnte nicht gestartet werden.') from exc
        return state['import']

    def _finish_import(self, job_id, path, start_year, source):
        draft = None
        error = None
        try:
            draft = self.importer(path, start_year, source)
            if len(draft['events']) > MAX_EVENTS:
                raise PDFCalendarError('Zu viele Termine für einen Import.')
            draft.update(id=job_id, imported_at=_now())
        except PDFCalendarError as exc:
            error = str(exc)
        except Exception:
            error = 'PDF konnte nicht gelesen werden. Bitte Datei prüfen.'
        finally:
            shutil.rmtree(path.parent, ignore_errors=True)
        self._complete(job_id, draft, error)

    def _complete(self, job_id, draft, error):
        with self._locked():
            state = self._read()
            job = state.get('import')
            if not job or job['id'] != job_id or job['status'] != 'processing':
                return
            if error:
                job.update(status='error', message=error)
            else:
                state['draft'] = draft
                job.update(status='complete', message=f"{len(draft['events'])} Termine erkannt. Bitte prüfen und freigeben.")
            self._write(state)

    def approve(self, revision, submitted, confirmed_by_user):
        if confirmed_by_user is not True:
            raise CalendarError('Die Liste muss ausdrücklich freigegeben werden.')
        if not isinstance(submitted, list) or len(submitted) > MAX_EVENTS:
            raise CalendarError('Ungültige Terminliste.')
        with self._locked():
            state = self._read()
            self._recover(state)
            if state['import'] and state['import']['status'] == 'processing':
                raise CalendarError('Bitte den laufenden PDF-Import abwarten.')
            base = state['draft'] or state['confirmed']
            if revision != (base['id'] if base else None):
                raise CalendarError('Die Terminliste wurde inzwischen geändert. Bitte neu laden.')
            originals = {event['id']: event for event in base['events']} if base else {}
            events = []
            seen = set()
            for number, item in enumerate(submitted, 1):
                if not isinstance(item, dict):
                    raise CalendarError(f'Termin {number}: Ungültiger Eintrag.')
                event_id = item.get('id')
                if event_id is not None and (not isinstance(event_id, str) or event_id not in originals or event_id in seen):
                    raise CalendarError(f'Termin {number}: Ungültige oder doppelte Termin-ID.')
                fields = {key: item.get(key) for key in ('date', 'time', 'title', 'location')}
                if any(not isinstance(value, str) or not value.strip() for value in fields.values()):
                    raise CalendarError(f'Termin {number}: Datum, Uhrzeit, Gottesdienstart und Ort sind erforderlich.')
                fields = {key: value.strip() for key, value in fields.items()}
                try:
                    parsed_date = date.fromisoformat(fields['date'])
                    datetime.strptime(fields['time'], '%H:%M')
                    if parsed_date.isoformat() != fields['date'] or not re.fullmatch(r'\d{2}:\d{2}', fields['time']):
                        raise ValueError()
                except ValueError as exc:
                    raise CalendarError(f'Termin {number}: Datum oder Uhrzeit ungültig.') from exc
                if len(fields['title']) > 500 or len(fields['location']) > 200:
                    raise CalendarError(f'Termin {number}: Gottesdienstart oder Ort zu lang.')
                original = originals.get(event_id, {})
                event = {**original, **fields, 'id': event_id or uuid.uuid4().hex,
                         'source': original.get('source', 'Manuell'), 'review_required': False,
                         'review_status': 'confirmed'}
                seen.add(event['id'])
                events.append(event)
            events.sort(key=_event_order)
            confirmed = {'id': uuid.uuid4().hex, 'status': 'confirmed', 'confirmed_at': _now(),
                         'source': base.get('source', 'Manuell') if base else 'Manuell', 'events': events}
            state['confirmed'] = confirmed
            state['draft'] = None
            self._write(state)
            return state
