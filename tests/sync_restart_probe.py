"""Only called by the isolated 1.6.8 runner, with its own random API token."""
import os,sys,copy,json
from pathlib import Path
from scripts.freeshow_sync import FreeShow,project_items,sync_project,show_matches
api=FreeShow(15506,os.environ['SYNTH_TOKEN'])
api.wait_ready()
from scripts.freeshow_sync import require_clear_outputs
require_clear_outputs(api)
root=Path(sys.argv[1])
step=sys.argv[2]
payload=json.loads((root/'payload.json').read_text())
for show in payload['shows'].values():
    show['name']='Abkündigungen 2026-12-24 16:30' if show['name'].startswith('Abkündigungen') else 'Testtitel'
if step != 'legacy':
    api.wait('get_shows',lambda index: 'synthetic-song' in index)
    api.wait('get_projects',lambda index: len(index)>=2)
if step=='legacy':
    song = json.loads((root/'song.json').read_text())
    song['name']='Synthetic Song'
    api.call('set_show',id='synthetic-song',value=json.dumps(song))
    api.wait('get_shows',lambda x:'synthetic-song' in x)
for index in range(3):
    p=copy.deepcopy(payload)
    p['project']['id']='synthetic-'+str(index)
    p['project']['name']='2026-12-24 22:00 Ort '+('A' if index<2 else 'B')+' · v'+str(1+index%2)
    for show in p['shows'].values():
        next(iter(show['slides'].values()))['items'][0]['lines'][0]['text'][0]['value']='Synthetic '+str(index)
    pid,items,generated=project_items(p,'beta')
    if step=='legacy':
        if index==2:continue
        for key,show in zip(generated,p['shows'].values()):
            api.call('set_show',id=key,value=json.dumps(show))
            api.wait('get_show',lambda data:show_matches(data,show),id=key)
        api.call('create_project',id=pid,name=p['project']['name'])
        api.wait('get_project',lambda x:isinstance(x,dict),id=pid)
        for item in items:api.call('add_to_project',projectId=pid,id=item['id'],data={k:v for k,v in item.items() if k!='id'})
        api.wait('get_project',lambda x:len(x.get('shows',[]))==4,id=pid)
        continue
    if step=='repair':
        sync_project(api,p,'beta',select=True)
        assert sync_project(api,p,'beta',select=True)==(pid,True)
    assert [i['id'] for i in api.call('get_project',id=pid)['shows']]==[i['id'] for i in items]
    for sid,show in generated.items():
        data=api.call('get_show',id=sid)
        assert len(show['name']) <= 116 and '22-00' in show['name']
        assert show['name'].endswith(__import__('hashlib').sha256(sid.encode()).hexdigest()[:20])
        assert show_matches(data,show) and data['name']==show['name']
assert sum(s.startswith('syncshow_') for s in api.call('get_shows')) == (4 if step=='legacy' else 6)
assert len(api.call('get_projects'))==(2 if step=='legacy' else 3)
