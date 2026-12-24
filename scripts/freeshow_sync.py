#!/usr/bin/env python3
"""Read-only Git/cache to authenticated local FreeShow, research prototype."""
import argparse
import re
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.request
import urllib.error
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.export_history import atomic_write, canonical, digest, event_metadata, generated_name, show_kind
from backend.github_beta import git_environment


def safe_path(root, relative):
    root = Path(root).resolve()
    path = (root / relative).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Unsicherer Manifestpfad')
    return path


def read_project(path):
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            name = 'data.json' if 'data.json' in archive.namelist() else 'project.json'
            if archive.getinfo(name).file_size > 32 * 1024 * 1024:
                raise ValueError('Projekt-JSON zu groß')
            return json.loads(archive.read(name))
    if Path(path).stat().st_size > 32 * 1024 * 1024:
        raise ValueError('Projekt-JSON zu groß')
    return json.loads(Path(path).read_bytes())


def refresh_cache(source, cache, environment, locations=None, progress=None):
    """Fetch only; never commit/push. Snapshot all current revisions before publishing manifest."""
    cache.mkdir(mode=0o700,parents=True,exist_ok=True)
    if 'local_fixture' in source:
        fixture = Path(source['local_fixture'])
        read = lambda name: safe_path(fixture, name).read_bytes()
    else:
        repository = cache / 'git-cache.git'
        ssh = ['ssh','-i',str(Path(source['identity_file']).expanduser()),'-o','IdentitiesOnly=yes','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes']
        env = (git_environment(source['identity_file'], source['known_hosts_file']) if source.get('known_hosts_file') else
               {**os.environ,'GIT_SSH_COMMAND':shlex.join(ssh),'GIT_TERMINAL_PROMPT':'0'})
        strict = bool(source.get('known_hosts_file'))
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        if not repository.exists():
            subprocess.run(['git','init','--bare', *(['--template='] if strict else []),str(repository)],check=True,capture_output=True,env=env,creationflags=flags)
        protocol = ['-c','protocol.allow=never','-c','protocol.ssh.allow=always'] if strict else []
        subprocess.run(['git',*protocol,'--git-dir',str(repository),'fetch','--depth=1','--no-tags',source['git_url'],source.get('ref','refs/heads/main')],check=True,capture_output=True,env=env,timeout=60,creationflags=flags)
        commit = subprocess.check_output(['git','--git-dir',str(repository),'rev-parse','FETCH_HEAD'],text=True,env=env,creationflags=flags).strip()
        prefix = source.get('manifest_directory','services/versioned')
        def read(name):
            safe_path(cache,name)
            relative = name if prefix == '.' else f'{prefix}/{name}'
            return subprocess.check_output(['git','--git-dir',str(repository),'show',f'{commit}:{relative}'],timeout=20,env=env,creationflags=flags)
    manifest = json.loads(read('manifest.json'))
    if manifest['environment'] != environment or manifest['schema']!=1:
        raise ValueError('Falsche Umgebung oder Manifestversion')
    for key, event in manifest['events'].items():
        if not isinstance(event, dict) or event.get('id') != key or event_metadata(event)['id'] != key:
            raise ValueError('Ungültiger Gottesdienst im Manifest')
    if locations is not None:
        manifest['available_locations'] = sorted({event['location'] for event in manifest['events'].values()})
        selected = {location.casefold() for location in locations}
        manifest['events'] = {key: event for key, event in manifest['events'].items()
                              if event['location'].casefold() in selected}
    total = len(manifest['events'])
    for number, event in enumerate(manifest['events'].values(), 1):
        if progress:
            progress(number, total)
        version = next(item for item in event['versions'] if item['revision']==event['latest'])
        if not version['file'].startswith('versions/') or not version['file'].endswith('.project'):
            raise ValueError('Ungültiger Versionspfad')
        target = safe_path(cache,version['file'])
        content = read(version['file'])
        if digest(content)!=version['sha256']:
            raise ValueError('Export-Prüfsumme stimmt nicht')
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and digest(target.read_bytes())==version['sha256']:
            continue
        atomic_write(target,content)
    if locations is not None and (cache/'manifest.json').exists():
        previous = json.loads((cache/'manifest.json').read_text())
        if previous.get('environment') != environment or previous.get('schema') != 1:
            raise ValueError('Falscher Cache')
        retained = {key: event for key, event in previous['events'].items()
                    if event['location'].casefold() not in selected}
        manifest['events'] = {**retained, **manifest['events']}
    atomic_write(cache/'manifest.json',canonical(manifest))
    return manifest


def cached_project(cache, event):
    version = next(item for item in event['versions'] if item['revision'] == event['latest'])
    path = safe_path(cache, version['file'])
    if digest(path.read_bytes()) != version['sha256']:
        raise ValueError('Export-Prüfsumme stimmt nicht')
    return read_project(path)


def choose_event(manifest, location=None, event_id=None, day=None, at=None, now=None):
    events = list(manifest['events'].values())
    if event_id:
        events = [event for event in events if event['id']==event_id]
    if location:
        events = [event for event in events if event['location'].casefold()==location.casefold()]
    if day:
        events = [event for event in events if event['date']==day]
    if at:
        events = [event for event in events if event['time']==at]
    if not event_id and not day:
        now = now or datetime.now()
        events = [event for event in events if datetime.fromisoformat(event['date']+'T'+event['time'])>=now]
    events.sort(key=lambda event:(event['date'],event['time'],event['id']))
    if not events:
        raise ValueError('Kein passender freigegebener Gottesdienst')
    if len(events)>1 and ((day and not at) or (events[0]['date'],events[0]['time'])==(events[1]['date'],events[1]['time'])):
        raise ValueError('Mehrere passende Gottesdienste; Event-ID auswählen')
    return events[0]


class FreeShow:
    def __init__(self, port, password, output_ids=()):
        if not password:
            raise ValueError('Ein lokales FreeShow-API-Passwort ist erforderlich')
        self.url = f'http://127.0.0.1:{int(port)}/'
        self.password = password
        self.output_ids = output_ids
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, action, **data):
        request = urllib.request.Request(self.url,data=canonical({'action':action,**data}),headers={'Content-Type':'application/json','Authorization':'Bearer '+self.password})
        with self.opener.open(request,timeout=15) as response:
            body=response.read()
        return json.loads(body).get('data') if body else None

    def wait(self, action, predicate, **data):
        for _ in range(20):
            result=self.call(action,**data)
            if predicate(result):return result
            time.sleep(.15)
        raise ValueError(f'FreeShow hat {action} nicht bestätigt')

    def wait_ready(self):
        deadline = time.monotonic() + 30
        while True:
            try:
                self.call('get_projects')
                return
            except urllib.error.HTTPError:
                raise
            except OSError:
                if time.monotonic() >= deadline:
                    raise ValueError('FreeShow-API ist nicht erreichbar') from None
                time.sleep(1)


def generated_id(project_id, original_id):
    return 'syncshow_' + digest(canonical([project_id, original_id]))[:20]


def project_items(payload, environment):
    project=payload['project']
    project_id=project['id']
    # Legacy files use a source-specific ID too, so no Beta/production collision is possible.
    project_id='sync_'+digest(canonical([environment,project_id]))[:24]
    generated={old:generated_id(project_id, old) for old in payload.get('shows',{})}
    items=[]
    for index,original in enumerate(project['shows']):
        item=dict(original)
        if item.get('type')=='section':
            item['id']='section_'+digest(canonical([project_id,index]))[:20]
        elif item.get('type')=='show_placeholder':
            item['id']='show_placeholder'
        else:
            item['id']=generated.get(item.get('id'),item.get('id'))
        items.append(item)
    shows = {}
    for original, show in payload.get('shows', {}).items():
        sid = generated[original]
        name = generated_name(show_kind(show), project['name'], sid)
        shows[sid] = {**show, 'name': name}
    return project_id, items, shows


def show_matches(actual, intended):
    if not isinstance(actual, dict):
        return False
    def normalized(show):
        copy = json.loads(canonical(show))
        for slide in copy.get('slides', {}).values():
            if slide.get('globalGroup'):
                # Built-in group display labels are localized by FreeShow.
                slide.pop('group', None)
        return {key: copy.get(key) for key in ('slides','layouts','settings','media','meta')}
    return normalized(actual) == normalized(intended)


def output_has_content(output):
    """FreeShow may keep an output object after the user has cleared its contents."""
    if output is None:
        return False
    if not isinstance(output, dict):
        return True
    for key, value in output.items():
        # Only the empty values returned by FreeShow's Clear operation are accepted.
        if value is None:
            continue
        if key in ('overlays', 'effects') and value == []:
            continue
        return True
    return False


def require_clear_outputs(api):
    state = api.call('get_cleared')
    keys = ('all', 'background', 'slide', 'overlays', 'audio', 'slideTimers')
    if not isinstance(state, dict) or not all(isinstance(state.get(key), bool) for key in keys):
        raise ValueError('FreeShow-Ausgabestatus ist nicht eindeutig prüfbar. Bitte Verbindung prüfen und erneut öffnen.')
    instruction = ' Bitte die Ausgabe in FreeShow manuell beenden/leeren bzw. stoppen und danach erneut öffnen. Gespeicherte Gottesdienste bleiben verfügbar.'
    if not state['slide']:
        raise ValueError('Eine Folie ist live.' + instruction)
    if not state['audio']:
        raise ValueError('FreeShow spielt Audio ab.' + instruction)
    if not state['slideTimers']:
        raise ValueError('Ein FreeShow-Timer ist aktiv.' + instruction)
    message = 'FreeShow-Ausgabe ist aktiv oder noch nicht geleert.' + instruction
    if not all(state[key] for key in keys):
        raise ValueError(message)
    if output_has_content(api.call('get_output')) or any(output_has_content(api.call('get_output', id=output)) for output in api.output_ids):
        raise ValueError(message)


def sync_project(api, payload, environment, select=False):
    if payload.get('files'):
        raise ValueError('Medien-ZIP benötigt den nativen Importpfad; API-Prototyp bricht sicher ab.')
    project_id,items,generated=project_items(payload,environment)
    projects=api.call('get_projects')
    show_index=api.call('get_shows')
    if not isinstance(show_index, dict) or not isinstance(projects, dict):
        raise ValueError('FreeShow-Index noch nicht bereit. Bitte erneut öffnen.')
    existing = projects.get(project_id)
    missing=sorted({item['id'] for item in items if item.get('type') not in ('section','show_placeholder') and item['id'] not in generated and item['id'] not in show_index})
    if missing:
        raise ValueError('Fehlende vorhandene Shows: '+', '.join(missing))
    def matches(project):
        actual=project.get('shows',[]) if project else []
        return len(actual)==len(items) and all(all(a.get(key)==value for key,value in b.items()) for a,b in zip(actual,items))
    if existing is not None and not matches(existing):
        raise ValueError('Vorhandenes Projekt hat abweichende oder unvollständige Reihenfolge. Es bleibt erhalten.')
    original_names = {generated_id(project_id, old): original['name']
                      for old, original in payload.get('shows', {}).items()}
    pending = {}
    # Preflight the complete import before writing anything. FreeShow uses names as filenames.
    def file_key(name):
        return re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name).strip(' .').casefold()

    owners = {}
    for sid, entry in show_index.items():
        if isinstance(entry, dict) and isinstance(entry.get('name'), str):
            owners.setdefault(file_key(entry['name']), set()).add(sid)
    for show_id, show in generated.items():
        owners_for_name = owners.setdefault(file_key(show['name']), set())
        if owners_for_name - {show_id}:
            raise ValueError('Der erzeugte Dateiname ist bereits belegt. Keine Überschreibung.')
        owners_for_name.add(show_id)
        if show_id in show_index:
            actual = api.call('get_show', id=show_id)
            if actual is not None and not show_matches(actual, show):
                raise ValueError('Vorhandene erzeugte Show weicht ab; keine Überschreibung')
            if actual is not None and actual.get('name') == show['name']:
                continue
            # Only migrate a referenced, unmodified legacy show from the verified
            # export. FreeShow's set_show updates the cache but leaves the old
            # index name in memory until restart. Never delete its old file.
            if (existing is None or not isinstance(show_index[show_id], dict)
                    or (actual is not None and actual.get('name') != original_names[show_id])
                    or show_index[show_id].get('name') != original_names[show_id]):
                raise ValueError('Fremde oder geänderte Show-ID. Keine Überschreibung.')
            if actual is not None:
                show = {**actual, 'name': show['name']}
        pending[show_id] = show
    if existing is None or select or pending:
        require_clear_outputs(api)
    for show_id, show in pending.items():
        require_clear_outputs(api)
        api.call('set_show', id=show_id, value=json.dumps(show, ensure_ascii=False))
        api.wait('get_show', lambda data: show_matches(data, show) and data.get('name') == show['name'], id=show_id)
    if existing is None:
        require_clear_outputs(api)
        api.call('create_project',id=project_id,name=payload['project']['name'])
        api.wait('get_project',lambda data:isinstance(data,dict) and isinstance(data.get('shows'),list),id=project_id)
        for item in items:
            require_clear_outputs(api)
            api.call('add_to_project',projectId=project_id,id=item['id'],data={key:value for key,value in item.items() if key!='id'})
        api.wait('get_project',matches,id=project_id)
    if select:
        require_clear_outputs(api)
        api.call('id_select_project',id=project_id)
    return project_id,existing is not None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--profile',required=True)
    parser.add_argument('--source',choices=['beta','production'])
    parser.add_argument('--location');parser.add_argument('--date');parser.add_argument('--time');parser.add_argument('--event-id')
    parser.add_argument('--offline',action='store_true');parser.add_argument('--list',action='store_true')
    parser.add_argument('--manual-file',type=Path);parser.add_argument('--cache-only',action='store_true')
    args=parser.parse_args()
    config=json.loads(args.config.read_text());profile=config['profiles'][args.profile]
    if profile['mode'] not in ('fixed','mobile'):
        raise ValueError('Unbekannter Profiltyp')
    if profile['mode']=='fixed' and not profile.get('location'):
        raise ValueError('Festes Profil benötigt einen Standort')
    if profile['mode']=='fixed' and any((args.location,args.date,args.time,args.event_id,args.manual_file)):
        raise ValueError('Manuelle Terminwahl nur im mobilen Profil')
    environment=args.source or profile.get('source')
    if profile['mode']=='mobile' and not args.source and not args.cache_only and not args.list and sys.stdin.isatty():
        choices=list(config['sources'])
        for index,choice in enumerate(choices,1):print(f'{index}. {choice}')
        selection=input('Quelle auswählen: ').strip()
        if selection.isdigit() and 1<=int(selection)<=len(choices):environment=choices[int(selection)-1]
        elif selection in choices:environment=selection
        else:raise ValueError('Ungültige Quellenauswahl')
    if environment not in ('beta','production') or (profile['mode']=='fixed' and args.source and args.source!=profile['source']):
        raise ValueError('Bitte eine erlaubte Quelle wählen')
    cache=Path(config['cache_directory']).expanduser()/environment
    if args.manual_file:
        if profile['mode']!='mobile':raise ValueError('Manuelle Datei nur im mobilen Profil')
        payload=read_project(safe_path(cache,args.manual_file))
    else:
        if not args.offline:
            try:manifest=refresh_cache(config['sources'][environment],cache,environment)
            except (OSError,ValueError,subprocess.SubprocessError) as error:
                print('Aktualisierung fehlgeschlagen; vorhandenen Cache nutzen.',file=sys.stderr)
                if not (cache/'manifest.json').exists():raise error
                manifest=json.loads((cache/'manifest.json').read_text())
        else:manifest=json.loads((cache/'manifest.json').read_text())
        if manifest['environment']!=environment:raise ValueError('Falscher Cache')
        if args.list:
            for entry in sorted(manifest['events'].values(),key=lambda e:(e['date'],e['time'])):
                if profile['mode']=='fixed' and entry['location'].casefold()!=profile['location'].casefold():continue
                print(entry['date'],entry['time'],entry['location'],entry['id'])
            return
        if args.cache_only:return
        if profile['mode']=='mobile' and not any((args.location,args.event_id,args.date,args.time)) and sys.stdin.isatty():
            choices=sorted(manifest['events'].values(),key=lambda entry:(entry['date'],entry['time'],entry['location']))
            for index,choice in enumerate(choices,1):print(f"{index}. {choice['date']} {choice['time']} {choice['location']}")
            selected=input('Gottesdienst auswählen: ').strip()
            if not selected.isdigit() or not 1<=int(selected)<=len(choices):raise ValueError('Ungültige Terminauswahl')
            args.event_id=choices[int(selected)-1]['id']
        event=choose_event(manifest,args.location or profile.get('location'),args.event_id,args.date,args.time)
        payload=cached_project(cache,event)
    api=FreeShow(config.get('api_port',5506),os.environ.get('FREESHOW_API_PASSWORD',''),profile.get('output_ids',[]))
    api.wait_ready()
    identifier,reused=sync_project(api,payload,environment,select=True)
    print('Projekt verfügbar:',identifier,'(bereits synchronisiert)' if reused else '(neu importiert)')


if __name__=='__main__':
    try:main()
    except subprocess.SubprocessError:
        print('Sync fehlgeschlagen: Git-Abruf konnte nicht abgeschlossen werden.',file=sys.stderr);sys.exit(1)
    except (OSError,ValueError,KeyError) as error:
        print('Sync fehlgeschlagen:',str(error),file=sys.stderr);sys.exit(1)
