import sys,json,pathlib,zipfile,base64
from backend import server
from backend.export_history import publish
root=pathlib.Path(sys.argv[1]);root.mkdir(exist_ok=True)
showid,show=server.build_title_show('Synthetischer Titel','Testuntertitel')
abkid,abk=server.build_announcements_show([{'date':'24.12','time':'16:30','title':'Testtermin','location':'Testort'}],'Nächster Gottesdienst','2026-12-24','16:30')
_,song=server.build_title_show('Synthetisches Lied','Strophe')
payload={'project':{'id':'synthetic-project','name':'Testprojekt','parent':'/','shows':[{'id':showid,'type':'show','index':0},{'id':'section-1','type':'section','name':'Testabschnitt','color':'#0074D9','index':1},{'id':'synthetic-song','type':'show','index':2},{'id':abkid,'type':'show','index':3}],'created':1,'modified':1},'parentFolder':'Test','shows':{showid:show,abkid:abk},'files':[]}
for ident,time in [('event1','15:00'),('event2','16:30')]:
 event={'id':ident,'date':'2026-12-24','time':time,'location':'Testort'}
 publish(root/'beta','beta',event,payload,True)
payload['project']['name']='bearbeitet';publish(root/'beta','beta',{'id':'event1','date':'2026-12-24','time':'15:00','location':'Testort'},payload,True)
(root/'song.json').write_text(json.dumps(song))
(root/'payload.json').write_text(json.dumps(payload))
# Export through the existing planner endpoint to verify the exact legacy format.
server.BETA_MODE=True
server.SERVICES_DIR=str(root)
client=server.app.test_client()
with client.session_transaction() as session: session['logged_in']=True
response=client.post('/api/save',json={'date':'2099-12-24','title':{'mode':'auto','title':'Legacy Testtitel','subtitle':'Test'},'announcements':{'mode':'none'},'service_data':{'shows':[{'id':'synthetic-song','type':'show'}]}})
assert response.status_code==200
legacy=root/'2099-12-24.project'
with zipfile.ZipFile(legacy) as archive:
    assert archive.namelist()==['project.json']
    (root/'legacy-id.txt').write_text(json.loads(archive.read('project.json'))['project']['id'])
# Native import fixtures deliberately use unique IDs, embed the synthetic song for native import.
for fmt,id in [('plain','native-plain'),('zip','native-zip'),('legacy','native-legacy')]:
 p=json.loads(json.dumps(payload));p['project']['id']=id;p['project']['name']=id;p['shows']['synthetic-song']=song
 if fmt=='plain':(root/f'{id}.project').write_text(json.dumps(p))
 else:
  media='/fictional/test-image.png';p['files']=[media];p['project']['shows'].append({'id':media,'type':'image','index':4});p['media']={media:{'name':'test-image.png'}}
  with zipfile.ZipFile(root/f'{id}.project','w') as archive:
   archive.writestr('data.json' if fmt=='zip' else 'project.json',json.dumps(p));archive.writestr('test-image.png',base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf2kAAAAASUVORK5CYII='))
