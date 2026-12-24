"""Validated custom service blocks and their shared FreeShow representation."""
import re
from datetime import datetime


MAX_BLOCKS = 60
INSTANCE_ID = re.compile(r'[A-Za-z0-9_-]{1,64}\Z')


class BuilderError(ValueError):
    pass


def standard_sections(templates):
    standard = next((tpl for tpl in templates.values() if tpl.get('name') == 'Gottesdienst'), {})
    sections = {}
    name = None
    for item in standard.get('shows', []):
        if item.get('type') == 'section':
            name = item.get('name')
            sections[name] = []
        if name:
            sections[name].append(item)
    return sections


def catalog(templates):
    sections = standard_sections(templates)
    definitions = [
        ('title', 'Titelfolie', '#FF4136', None),
        ('intro', 'Intro', '#FF4136', 'Intro'),
        ('song', 'Lied', '#0074D9', 'Lied 1'),
        ('welcome', 'Begrüßung', '#FFDC00', 'Begrüßung'),
        ('prayer', 'Gebet', '#FFDC00', 'Gebet'),
        ('reading', 'Epistel / Lesung', '#FF851B', 'Epistel'),
        ('gospel', 'Evangelium', '#FF851B', 'Evangelium'),
        ('creed', 'Glaubensbekenntnis', '#FFDC00', 'Glaubensbekenntnis'),
        ('sermon', 'Predigt', '#85144b', 'Predigt'),
        ('announcements', 'Abkündigungen', '#2ECC40', None),
        ('lord_prayer', 'Vaterunser', '#FFDC00', 'Vaterunser'),
        ('blessing', 'Segen', '#FFDC00', 'Segen'),
        ('custom', 'Freier Abschnitt', '#64748b', None),
        ('show', 'Vorhandene Show / Folie', '#64748b', None),
    ]
    result = {}
    for kind, label, color, section in definitions:
        if kind in ('title', 'announcements'):
            shows = [{'type': kind, 'name': label, 'color': color}]
        elif kind == 'show':
            shows = []
        else:
            original = sections.get(section)
            shows = [dict(item) for item in original] if original else [
                {'type': 'section', 'name': label, 'color': color},
                {'type': 'show_placeholder', 'name': '—'},
            ]
            shows[0] = {**shows[0], 'name': label, 'color': shows[0].get('color') or color}
            # Songs and repeated readings must remain independently selectable.
            if kind in ('song', 'reading') and not any(item.get('type') == 'show_placeholder' for item in shows[1:]):
                if kind == 'song':
                    shows = [shows[0], {'type': 'show_placeholder', 'name': '—'}]
                else:
                    # Preserve each existing reading reference as the initial selection.
                    shows = [shows[0], *[{'type': 'show_placeholder', 'name': '—', 'default_show': item.get('id', '')} for item in shows[1:]]]
                    if len(shows) == 1:
                        shows.append({'type': 'show_placeholder', 'name': '—'})
        result[kind] = {'kind': kind, 'label': label, 'color': color, 'shows': shows}
    return result


def compile_blocks(blocks, definitions, songs):
    if not isinstance(blocks, list) or not 1 <= len(blocks) <= MAX_BLOCKS:
        raise BuilderError(f'Bitte einen Ablauf mit 1 bis {MAX_BLOCKS} Bausteinen erstellen.')
    song_names = {song['id']: song.get('title', 'Show') for song in songs if isinstance(song.get('id'), str)}
    seen = set()
    shows = []
    for block in blocks:
        if not isinstance(block, dict):
            raise BuilderError('Ungültiger Baustein.')
        ident, kind = block.get('id'), block.get('kind')
        if not isinstance(ident, str) or not INSTANCE_ID.fullmatch(ident) or ident in seen:
            raise BuilderError('Baustein-IDs müssen eindeutig sein.')
        if not isinstance(kind, str) or kind not in definitions:
            raise BuilderError('Unbekannter Bausteintyp.')
        seen.add(ident)
        definition = definitions[kind]
        items = [dict(item) for item in definition['shows']]
        if kind == 'custom':
            label = block.get('label')
            if not isinstance(label, str) or not label.strip() or len(label.strip()) > 100:
                raise BuilderError('Freie Abschnitte benötigen einen Namen (maximal 100 Zeichen).')
            items[0]['name'] = label.strip()
        if kind == 'show':
            show_id = block.get('show_id')
            if not isinstance(show_id, str) or show_id not in song_names:
                raise BuilderError('Bitte eine vorhandene Show auswählen.')
            items = [{'type': 'show', 'id': show_id, 'name': song_names[show_id]}]
        for position, item in enumerate(items):
            item.pop('optional_group', None)
            item.update(index=len(shows), builder_id=ident, builder_slot=f'{ident}_{position}')
            shows.append(item)
    if len(shows) > 500:
        raise BuilderError('Der Ablauf enthält zu viele Show-Elemente.')
    return shows


def resolve_blocks(shows, selections, songs, title_mode, announcement_mode):
    if not isinstance(selections, dict) or len(selections) > 500:
        raise BuilderError('Ungültige Folienauswahl.')
    allowed = {song['id'] for song in songs if isinstance(song.get('id'), str)}
    slots = {item['builder_slot']: item.get('default_show', '') for item in shows if item.get('type') in ('show_placeholder', 'title', 'announcements')}
    if any(key not in slots or not isinstance(value, str) or (value and value not in allowed and value != slots[key]) for key, value in selections.items()):
        raise BuilderError('Ungültige Show oder nicht vorhandener Folienplatzhalter.')
    result = []
    for source in shows:
        item = {key: value for key, value in source.items() if key not in ('builder_id', 'builder_slot', 'default_show')}
        kind = item.get('type')
        if kind == 'show_placeholder' or (kind == 'title' and title_mode == 'none') or (kind == 'announcements' and announcement_mode == 'none'):
            chosen = selections.get(source['builder_slot'], source.get('default_show', ''))
            item = {'id': chosen, 'type': 'show'} if chosen and (chosen in allowed or chosen == source.get('default_show')) else {'id': 'show_placeholder', 'type': 'show_placeholder', 'name': '—'}
        elif kind == 'section':
            item = {'type': 'section', 'name': item['name'], 'color': item.get('color'), 'notes': item.get('notes', '')}
        item['index'] = len(result)
        result.append(item)
    return result


def validate_generation(shows, title, announcements):
    if any(item.get('type') == 'title' for item in shows):
        for field in ('title', 'subtitle'):
            value = title.get(field, '')
            if not isinstance(value, str) or len(value) > 500:
                raise BuilderError('Ungültiger Titelfolientext.')
    if any(item.get('type') == 'announcements' for item in shows):
        terms = announcements.get('terms', [])
        if not terms:
            raise BuilderError('Abkündigungen benötigen Termine. Bitte Termine ergänzen oder ausdrücklich Keine wählen.')
        if not isinstance(terms, list) or len(terms) > 100:
            raise BuilderError('Ungültige Abkündigungstermine.')
        for term in terms:
            if not isinstance(term, dict) or any(not isinstance(term.get(key), str) or not term[key].strip() or len(term[key]) > 500 for key in ('date', 'time', 'title', 'location')):
                raise BuilderError('Abkündigungstermine müssen vollständig sein.')
            try:
                datetime.strptime(term['date'] + '.2000', '%d.%m.%Y')
                datetime.strptime(term['time'], '%H:%M')
            except ValueError as exc:
                raise BuilderError('Ungültiges Datum oder ungültige Uhrzeit der Abkündigung.') from exc
