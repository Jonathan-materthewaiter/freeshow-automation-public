"""Research-only immutable project export and approved-event manifest."""
import hashlib
import json
import os
import re
import tempfile
import uuid
from datetime import date, datetime, timezone
from pathlib import Path


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def digest(value):
    return hashlib.sha256(value).hexdigest()


def generated_name(kind, context, identifier):
    """Keep the collision discriminator outside the user-controlled, truncated part."""
    # Keep the trailing revision even for long place names.
    body, separator, revision = context.rpartition(' · v')
    version = ' v' + revision[:8] if separator and revision.isdecimal() else ''
    safe = re.sub(r'[^A-Za-z0-9 _-]+', '-', (body if version else context).replace(':', '-'))
    safe = ' '.join(safe.split()).strip(' -')[:64].rstrip()
    return f"{kind} {safe}{version}".rstrip() + " - " + digest(identifier.encode())[:20]


def show_kind(show):
    return 'Abkündigungen' if show.get('name', '').startswith('Abkündigungen ') else 'Titelfolie'


def atomic_write(path, content):
    fd, temporary = tempfile.mkstemp(prefix='.export-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def event_metadata(event):
    if not isinstance(event, dict):
        raise ValueError('Event-Metadaten fehlen')
    identifier = event.get('id') or uuid.uuid4().hex
    if not isinstance(identifier, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', identifier):
        raise ValueError('Ungültige Event-ID')
    day, at, location = (event.get(key) for key in ('date', 'time', 'location'))
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError('Ungültiges Datum')
    if not isinstance(at, str) or not re.fullmatch(r'\d{2}:\d{2}', at):
        raise ValueError('Ungültige Uhrzeit')
    datetime.strptime(at, '%H:%M')
    if not isinstance(location, str) or not location.strip() or len(location) > 200:
        raise ValueError('Ungültiger Standort')
    return {'id': identifier, 'date': day, 'time': at, 'location': location.strip()}


def publish(root, environment, event, project, approved=False):
    """Publish an approved, immutable revision, leaving legacy exports untouched."""
    import fcntl  # Server-side lock; Windows clients only use the shared read/JSON helpers.
    if approved is not True or environment not in ('beta', 'production'):
        raise ValueError('Explizite Freigabe und Umgebung erforderlich')
    event = event_metadata(event)
    if project.get('files'):
        raise ValueError('Medienexport ist in diesem API-Prototyp noch nicht unterstützt')
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    manifest_path = root / 'manifest.json'
    with (root / '.manifest.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {'schema': 1, 'environment': environment, 'events': {}}
        if manifest['environment'] != environment or manifest['schema'] != 1:
            raise ValueError('Manifest gehört zu anderer Umgebung')
        entry = manifest['events'].get(event['id'], {'versions': []})
        content_hash = digest(canonical({'event': event, 'project': project}))
        if entry['versions'] and entry['versions'][-1]['content_sha256'] == content_hash:
            return entry['versions'][-1], manifest_path
        revision = len(entry['versions']) + 1
        payload = json.loads(canonical(project))
        # A revision is an independent FreeShow project. Never overwrite an earlier project.
        payload['project']['id'] = 'fs_' + digest(canonical([environment, event['id'], revision]))[:24]
        payload['project']['name'] = f"{event['date']} {event['time']} {event['location']} · v{revision}"
        for original, show in payload.get('shows', {}).items():
            show['name'] = generated_name(show_kind(show), payload['project']['name'], payload['project']['id'] + '/' + original)
        for index, item in enumerate(payload['project']['shows']):
            item['index'] = index
            if item.get('type') == 'section':
                item['id'] = 'section_' + digest(canonical([payload['project']['id'], index]))[:20]
        content = canonical(payload)
        folder = root / 'versions' / event['id']
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        file = folder / f'{revision:04d}-{digest(content)[:16]}.project'
        # Exclusive creation preserves any prior or partial publication.
        if file.exists():
            if file.read_bytes() != content:
                raise ValueError('Vorhandene Version enthält andere Daten')
        else:
            fd, temp = tempfile.mkstemp(prefix='.revision-', dir=folder)
            try:
                with os.fdopen(fd, 'wb') as stream:
                    stream.write(content)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.link(temp, file)
            finally:
                Path(temp).unlink(missing_ok=True)
        version = {'revision': revision, 'file': file.relative_to(root).as_posix(), 'sha256': digest(content),
                   'content_sha256': content_hash, 'project_id': payload['project']['id'], 'published_at': datetime.now(timezone.utc).isoformat(), 'event': event}
        entry.update(event)
        entry['versions'].append(version)
        entry['latest'] = revision
        manifest['events'][event['id']] = entry
        atomic_write(manifest_path, canonical(manifest))
        return version, manifest_path
