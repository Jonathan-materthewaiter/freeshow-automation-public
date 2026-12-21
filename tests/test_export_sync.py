import json
import tempfile
import subprocess
import unittest
import zipfile
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from backend import server
from backend.export_history import publish, event_metadata, digest
from scripts.freeshow_sync import refresh_cache, read_project, choose_event, safe_path, project_items


class ExportSyncTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.event = {'id':'event-a','date':'2026-12-24','time':'15:00','location':'Testort'}
        self.project = {'project':{'id':'test','name':'Test','shows':[{'id':'song','type':'show'},{'type':'section','name':'Abschnitt'}]},'shows':{},'files':[]}

    def test_immutable_versions_and_cache(self):
        legacy = self.root/'2026-12-24.project'
        legacy.write_text('legacy')
        source = self.root/'source'
        first, manifest = publish(source,'beta',self.event,self.project,True)
        same, _ = publish(source,'beta',self.event,self.project,True)
        self.assertEqual(first,same)
        second, _ = publish(source,'beta',dict(self.event,time='16:00'),self.project,True)
        other,_ = publish(source,'beta',dict(self.event,id='event-b',time='16:00'),self.project,True)
        self.assertEqual((first['revision'],second['revision'],other['revision']),(1,2,1))
        self.assertEqual(len({first['file'],second['file'],other['file']}),3)
        self.assertEqual(legacy.read_text(),'legacy')
        self.assertEqual(digest((source/first['file']).read_bytes()),first['sha256'])
        self.assertNotEqual(first['project_id'],second['project_id'])
        cache=self.root/'cache'
        latest=refresh_cache({'local_fixture':str(source)},cache,'beta')
        self.assertEqual(len(latest['events']),2)
        self.assertEqual(choose_event(latest,event_id='event-a')['latest'],2)
        with self.assertRaises(ValueError):choose_event(latest,location='Testort',now=datetime(2026,12,24,14))
        self.assertEqual(choose_event(latest,location='Testort',event_id='event-b')['id'],'event-b')
        self.assertEqual(read_project(cache/second['file'])['project']['id'],second['project_id'])
        with self.assertRaises(ValueError):refresh_cache({'local_fixture':str(source)},self.root/'prod-cache','production')
        (source/second['file']).write_text('corrupt')
        with self.assertRaises(ValueError):refresh_cache({'local_fixture':str(source)},cache,'beta')
        self.assertEqual(digest((cache/second['file']).read_bytes()),second['sha256'])
        self.assertEqual(json.loads((cache/'manifest.json').read_text()),latest)
        self.assertNotEqual(project_items(self.project,'beta')[0],project_items(self.project,'production')[0])

    def test_validation_and_legacy(self):
        with self.assertRaises(ValueError):publish(self.root/'source','beta',self.event,self.project,False)
        with self.assertRaises(ValueError):event_metadata(dict(self.event,id='../../bad'))
        self.assertNotEqual(event_metadata(dict(self.event,id=None))['id'],event_metadata(dict(self.event,id=None))['id'])
        with self.assertRaises(ValueError):safe_path(self.root,'../private')
        for name in ('project.json','data.json'):
            path=self.root/(name+'.project')
            with zipfile.ZipFile(path,'w') as archive:archive.writestr(name,json.dumps(self.project))
            self.assertEqual(read_project(path),self.project)

    def test_opt_in_beta_save_does_not_replace_legacy(self):
        legacy=self.root/'2026-12-24.project';legacy.write_text('legacy')
        client=server.app.test_client()
        with client.session_transaction() as session:session['logged_in']=True
        data={'date':self.event['date'],'title':{'mode':'none'},'announcements':{'mode':'none'},'service_data':{'shows':[{'id':'song','type':'show'}]},'export_event':self.event,'approved':True}
        with patch.multiple(server,BETA_MODE=True,SERVICES_DIR=str(self.root)),patch.dict('os.environ',{'FREESHOW_VERSIONED_EXPORTS':'1'}),patch.object(server.subprocess,'run',side_effect=AssertionError('Git mutation')):
            response=client.post('/api/save',json=data)
            self.assertEqual(response.status_code,200,response.json)
            data['export_event']=dict(self.event,id='event-b')
            self.assertEqual(client.post('/api/save',json=data).status_code,200)
        self.assertEqual(legacy.read_text(),'legacy')
        self.assertEqual(len(json.loads((self.root/'versioned-beta'/'manifest.json').read_text())['events']),2)

    def test_read_only_git_snapshot(self):
        repository=self.root/'synthetic-git'
        repository.mkdir()
        def git(*args):
            return subprocess.check_output(['git','-C',str(repository),*args],stderr=subprocess.DEVNULL,text=True).strip()
        git('init','-b','main')
        publish(repository/'services/versioned','beta',self.event,self.project,True)
        git('add','services/versioned')
        git('-c','user.name=Synthetic','-c','user.email=test@example.invalid','commit','-m','synthetic manifest')
        before=git('rev-parse','HEAD')
        cache=self.root/'git-client'
        manifest=refresh_cache({'git_url':str(repository),'identity_file':'/nonexistent-test-key'},cache,'beta')
        self.assertEqual(len(manifest['events']),1)
        self.assertEqual(git('rev-parse','HEAD'),before)
        self.assertFalse(git('status','--porcelain'))
