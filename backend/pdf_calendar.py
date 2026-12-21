"""Local OCR for the scanned, five-column public service calendar."""

import io
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from datetime import date, time as clock_time
from pathlib import Path

try:
    from PIL import Image, ImageChops, ImageOps
except ImportError:
    Image = ImageChops = ImageOps = None


MAX_PAGES = 4
MAX_ROWS = 80
MAX_PDF_BYTES = 8 * 1024 * 1024
MAX_PAGE_IMAGE_PIXELS = 32_000_000
MONTHS = dict(zip(
    ('januar', 'februar', 'märz', 'april', 'mai', 'juni', 'juli', 'august',
     'september', 'oktober', 'november', 'dezember'), range(1, 13)
))
MONTHS['maerz'] = 3
DAY = re.compile(
    r'\b(Mo|Di|Mi|Do|Fr|Sa|So)\.?\s*(\d{1,2})\s*[.,]?\s*('
    + '|'.join(MONTHS) + r')\b', re.I
)
TIME = re.compile(r'\b(\d{1,2})[.:,](\d{2})\s*Uhr\b', re.I)
DAYS = ('mo', 'di', 'mi', 'do', 'fr', 'sa', 'so')
VENUES = (
    'Graster Kirche', 'Kapelle Netze', 'Martin Luther Haus Lamspringe',
    'Auferstehungskirche Neuhof',
)
HEADER_TOKENS = ('graste', 'netze', 'lamspringe', 'neuhof')
CONTINUATION = re.compile(r'Christvesper|Christnacht', re.I)


class PDFCalendarError(ValueError):
    pass


def _run(command, deadline, *, input_data=None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise PDFCalendarError('Zeitlimit des PDF-Imports erreicht.')
    try:
        return subprocess.run(
            command, input=input_data, capture_output=True, check=True,
            timeout=min(remaining, 30), env={**os.environ, 'OMP_THREAD_LIMIT': '1'},
        ).stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise PDFCalendarError(
            f'{Path(command[0]).name}: PDF oder OCR konnte nicht verarbeitet werden.'
        ) from exc


def _line_centers(projection):
    groups = []
    for index, value in enumerate(projection.getdata()):
        if value > 204:
            if not groups or index > groups[-1][-1] + 1:
                groups.append([])
            groups[-1].append(index)
    return [sum(group) // len(group) for group in groups]


def _extreme_channel(image, operation):
    red, green, blue = image.split()
    return operation(operation(red, green), blue)


def _grid(image):
    width, height = image.size
    white = _extreme_channel(image, ImageChops.darker).point(lambda value: 255 if value > 245 else 0)
    xs = _line_centers(white.crop((0, int(height * .09), width, height)).resize((width, 1), Image.Resampling.BOX))
    ys = _line_centers(white.crop((int(width * .16), 0, width, height)).resize((1, height), Image.Resampling.BOX))
    if len(xs) != 6 or not 4 <= len(ys) <= MAX_ROWS + 2:
        raise PDFCalendarError('Tabellenlayout mit Datums- und vier Ortsspalten nicht erkannt.')
    if any(b - a <= 12 for positions in (xs, ys) for a, b in zip(positions, positions[1:])):
        raise PDFCalendarError('Tabellenlinien liegen zu dicht beieinander.')
    return xs, ys


def _ocr(crop, language, deadline):
    # The source has dark text on colored cells. Binarize as in the supplied
    # prototype, processing only one cell / one Tesseract process at a time.
    dark = _extreme_channel(crop, ImageChops.lighter).point(lambda value: 0 if value < 120 else 255)
    if dark.histogram()[0] < 30:
        return '', None
    prepared = ImageOps.expand(dark, border=12, fill='white')
    buffer = io.BytesIO()
    prepared.save(buffer, format='PNG')
    result = _run(
        ['tesseract', 'stdin', 'stdout', '-l', language, '--psm', '6', 'tsv'],
        deadline, input_data=buffer.getvalue(),
    ).decode('utf-8', errors='replace')
    words = []
    confidences = []
    for line in result.splitlines()[1:]:
        columns = line.split('\t', 11)
        if len(columns) != 12 or columns[0] != '5' or not columns[11].strip():
            continue
        words.append(columns[11].strip())
        try:
            confidences.append(float(columns[10]))
        except ValueError:
            pass
    # Ink was detected, even if OCR could not read a single word.
    if not words:
        return '', 0.0
    confidence = round(min(confidences), 1) if confidences else None
    return ' '.join(words), confidence


def _location(raw, column_location):
    if re.search(r'\bOBS\b|Oberschule', raw, re.I):
        return 'Oberschule Lamspringe', ['Ort weicht von Tabellenspalte ab; verifizieren.']
    if any(token in raw.lower() and token not in column_location.lower() for token in HEADER_TOKENS):
        return column_location, ['Mögliche Ortsabweichung im OCR-Text; verifizieren.']
    return column_location, []


def _events_from_cells(cells, start_year, source, page, last_date, continuation_date):
    events = []
    warnings = []
    row_count = max(row for row, _ in cells) + 1
    for row in range(1, row_count):
        first_event = len(events)
        label, date_confidence = cells[row, 0]
        match = DAY.search(label)
        day = None
        date_notes = []
        if match:
            weekday, number, month_name = match.groups()
            month = MONTHS[month_name.lower()]
            year = last_date.year if last_date else start_year
            if last_date and last_date.month == 12 and month == 1:
                year += 1
            try:
                candidate = date(year, month, int(number))
                if DAYS[candidate.weekday()] != weekday.lower() or (last_date and candidate < last_date):
                    raise ValueError('weekday or order')
                day = last_date = candidate
            except ValueError:
                date_notes.append('Datum oder Wochentag nicht sicher erkannt.')
            continuation_date = day
        elif continuation_date and (
            (not label and date_confidence is None)
            or (CONTINUATION.fullmatch(label) and (continuation_date.month, continuation_date.day) == (12, 24))
        ):
            day = continuation_date
            date_notes.append('Datum aus verbundener Tabellenzeile übernommen; prüfen.')
        else:
            continuation_date = None
            date_notes.append('Datum nicht sicher erkannt.')
        if date_confidence is not None and date_confidence < 65:
            date_notes.append('Niedrige OCR-Sicherheit der Datumszeile.')

        for column, column_location in enumerate(VENUES, 1):
            raw, confidence = cells[row, column]
            if not raw and confidence is None:
                continue
            matches = list(TIME.finditer(raw))
            if not matches:
                matches = [None]
            for index, match in enumerate(matches):
                notes = list(date_notes)
                event_time = None
                if match is not None:
                    try:
                        event_time = clock_time(int(match[1]), int(match[2])).strftime('%H:%M')
                    except ValueError:
                        pass
                    end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
                    title = raw[match.end():end].strip()
                    if index == 0 and raw[:match.start()].strip():
                        notes.append('Text vor der Uhrzeit; Zuordnung prüfen.')
                else:
                    title = raw
                if event_time is None:
                    notes.append('Uhrzeit nicht sicher erkannt.')
                if not title:
                    notes.append('Gottesdienstart nicht sicher erkannt.')
                if confidence is None or confidence < 65:
                    notes.append('Niedrige OCR-Sicherheit im Termintext.')
                location, location_notes = _location(title, column_location)
                notes.extend(location_notes)
                events.append({
                    'id': uuid.uuid4().hex, 'date': day.isoformat() if day else None,
                    'time': event_time, 'title': title, 'location': location,
                    'source': source, 'source_page': page, 'source_row': row,
                    'source_column': column, 'column_location': column_location,
                    'raw_ocr': raw, 'row_label_ocr': label, 'ocr_confidence': confidence,
                    'review_required': True, 'review_status': 'draft', 'warnings': notes,
                })
        if day is None and (label or any(cells[row, col][1] is not None for col in range(1, 5))):
            warnings.append(f'Seite {page}, Zeile {row}: Datum nicht sicher erkannt.')
        elif label and day is not None and len(events) == first_event:
            warnings.append(f'Seite {page}, Zeile {row}: Keine lesbaren Termine in dieser Datumszeile gefunden.')
    return events, warnings, last_date, continuation_date


def import_pdf(pdf_path, start_year, source):
    """Return an unapproved draft. Never read or modify the approved calendar."""
    pdf_path = Path(pdf_path).resolve()
    if not 1900 <= start_year <= 2200:
        raise PDFCalendarError('Bitte das Jahr der ersten Datumszeile angeben.')
    if pdf_path.stat().st_size > MAX_PDF_BYTES:
        raise PDFCalendarError('PDF ist größer als 8 MiB.')
    with pdf_path.open('rb') as stream:
        if stream.read(5) != b'%PDF-':
            raise PDFCalendarError('Die hochgeladene Datei ist kein PDF.')
    if any(not shutil.which(program) for program in ('pdfinfo', 'pdfimages', 'pdftoppm', 'tesseract')):
        raise PDFCalendarError('Poppler oder Tesseract fehlt auf dem Server.')
    if Image is None:
        raise PDFCalendarError('Pillow fehlt auf dem Server.')
    deadline = time.monotonic() + 180
    languages = _run(['tesseract', '--list-langs'], deadline).decode().splitlines()
    language = 'deu' if 'deu' in languages else 'eng' if 'eng' in languages else None
    if language is None:
        raise PDFCalendarError('Tesseract hat weder deutsche noch englische Spracherkennung.')
    info = _run(['pdfinfo', str(pdf_path)], deadline).decode(errors='replace')
    page_match = re.search(r'^Pages:\s+(\d+)', info, re.M)
    if not page_match or not 1 <= int(page_match[1]) <= MAX_PAGES:
        raise PDFCalendarError(f'Das PDF muss 1 bis {MAX_PAGES} Seiten haben.')
    if re.search(r'^Encrypted:\s+yes', info, re.M | re.I):
        raise PDFCalendarError('Verschlüsselte PDFs können nicht importiert werden.')
    # A small compressed PDF can still contain an enormous embedded scan.
    images = _run(['pdfimages', '-list', str(pdf_path)], deadline).decode(errors='replace')
    page_pixels = {}
    for line in images.splitlines():
        match = re.match(r'^\s*(\d+)\s+\d+\s+\S+\s+(\d+)\s+(\d+)\s+', line)
        if match:
            page_number, width, height = map(int, match.groups())
            page_pixels[page_number] = page_pixels.get(page_number, 0) + width * height
    if any(pixels > MAX_PAGE_IMAGE_PIXELS for pixels in page_pixels.values()):
        raise PDFCalendarError('Die eingebetteten Scanbilder sind zu groß für den Server.')

    events = []
    warnings = [] if language == 'deu' else ['Deutsche OCR fehlt; englische OCR verwendet. Besonders sorgfältig prüfen.']
    last_date = continuation_date = None
    for page in range(1, int(page_match[1]) + 1):
        page_info = _run(['pdfinfo', '-f', str(page), '-l', str(page), str(pdf_path)], deadline).decode(errors='replace')
        size = re.search(r'^Page(?:\s+\d+)?\s+size:\s+([\d.]+) x ([\d.]+) pts', page_info, re.M)
        if not size or any(not 100 <= float(dimension) <= 900 for dimension in size.groups()):
            raise PDFCalendarError('Ungeeignete Seitengröße für die OCR-Tabellenerkennung.')
        with tempfile.TemporaryDirectory(prefix='freeshow-ocr-', dir=pdf_path.parent) as temporary:
            prefix = Path(temporary) / 'page'
            _run(['pdftoppm', '-f', str(page), '-l', str(page), '-r', '300', '-png', '-singlefile', str(pdf_path), str(prefix)], deadline)
            with Image.open(prefix.with_suffix('.png')) as source_image, source_image.convert('RGB') as image:
                xs, ys = _grid(image)
                cells = {}
                for row, (top, bottom) in enumerate(zip(ys, ys[1:])):
                    for column, (left, right) in enumerate(zip(xs, xs[1:])):
                        cells[row, column] = _ocr(image.crop((left + 5, top + 5, right - 5, bottom - 5)), language, deadline)
        if not all(token in cells[0, column][0].lower() for column, token in enumerate(HEADER_TOKENS, 1)):
            raise PDFCalendarError(f'Seite {page}: Ortsspalten nicht sicher erkannt.')
        page_events, page_warnings, last_date, continuation_date = _events_from_cells(
            cells, start_year, source, page, last_date, continuation_date,
        )
        events.extend(page_events)
        warnings.extend(page_warnings)
    if not events:
        raise PDFCalendarError('Keine lesbaren Termine im PDF gefunden.')
    events.sort(key=lambda event: (event['date'] or '9999', event['time'] or '99:99', event['location']))
    return {'source': source, 'status': 'draft', 'ocr_language': language,
            'warnings': warnings, 'events': events, 'count': len(events)}
