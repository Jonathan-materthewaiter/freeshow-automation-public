"""Drive the packaged Beta source UI with a synthetic Git transport."""
import json
import os
from pathlib import Path

from test_ui import click, find, walk, until


def action(button):
    assert button.do_action(0)


if __name__ == '__main__':
    root = Path(os.environ['XDG_DATA_HOME']) / 'freeshow-sync-test'
    expected = json.loads(Path(os.environ['FREESHOW_TEST_EXPECTED']).read_text())
    find('frame', 'FreeShow Sync')
    find('label', 'BETA · Freigegebene Gottesdienste')
    action(find('button', 'Beta einrichten'))
    dialog = find('dialog', 'Beta (GitHub) einrichten')
    entry = next(node for node in walk(dialog) if node.get_role_name() == 'text' and node.is_editable_text())
    assert entry.set_text_contents('SyntheticOwner/SyntheticBeta')
    click(find('check box', 'Dieses Repository ist privat'))
    action(find('button', 'Lokalen Leseschlüssel erstellen'))
    find('label', 'Öffentlicher Leseschlüssel bereit')
    assert len(list((root/'keys').rglob('read_ed25519.pub'))) == 1
    assert len(list((root/'keys').rglob('read_ed25519'))) == 1
    action(find('button', 'Schließen'))
    action(find('button', 'Standorte laden'))
    find('label', 'Standorte geladen. Bitte auswählen')
    click(find('check box', expected['location']))
    action(find('button', 'Jetzt synchronisieren'))
    find('label', '1 Gottesdienste geprüft und offline gespeichert')
    manifest_path = next((root/'cache/github-beta').rglob('manifest.json'))
    manifest = json.loads(manifest_path.read_text())
    assert set(manifest['events']) == {expected['event_id']}
    assert manifest['events'][expected['event_id']]['latest'] == 2
    assert len(list(manifest_path.parent.rglob('*.project'))) == 1
    assert (root/'cache/beta/isolated-test-marker').read_text() == 'untouched test source'
    click(find('check box', 'Offline-Modus'))
    find('label', 'Offline-Modus aktiv')
    row = until(lambda: next((node for node in walk(find('list')) if node.get_role_name() == 'label' and node.get_name() == expected['location']), None))
    click(row)
    assert find('password text').set_text_contents(os.environ['FREESHOW_TEST_PASSWORD'])
    action(find('button', 'In FreeShow öffnen'))
    find('label', 'Gottesdienst in FreeShow geöffnet')
    print('Packaged Beta onboarding, site discovery, selected revision, isolated cache, offline opening passed.', flush=True)
