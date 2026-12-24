/* Requires the official 1.6.8 executable, Xvfb and Playwright. Isolated synthetic data only. */
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const { spawn, spawnSync, execFileSync } = require('node:child_process');
const { _electron } = require('playwright');

const repo = path.resolve(__dirname, '..');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'freeshow-poc-'));
const store = path.join(root, 'store');
const data = path.join(root, 'data');
const fixture = path.join(root, 'fixture');
const downloads = path.join(root, 'downloads');
const config = path.join(root, 'sync.json');
const token = crypto.randomBytes(24).toString('hex');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
if (!process.env.FREESHOW_TEST_BINARY || !process.env.FREESHOW_TEST_XVFB) throw Error('Set FREESHOW_TEST_BINARY and FREESHOW_TEST_XVFB');
if (fs.existsSync('/tmp/.X128-lock')) throw Error('Test display :128 already in use');
for (const directory of [store, data, downloads, path.join(root,'config'), path.join(root,'cache'), path.join(root,'local-data')]) fs.mkdirSync(directory, {recursive:true});
fs.writeFileSync(path.join(root,'config','user-dirs.dirs'), `XDG_DOWNLOAD_DIR="${downloads}"\nXDG_DOCUMENTS_DIR="${data}"\n`);
fs.writeFileSync(path.join(store,'config.json'), JSON.stringify({loaded:true,dataPath:data,disableHardwareAcceleration:true,maximized:false,bounds:{width:1100,height:750,x:0,y:0}}));
fs.writeFileSync(path.join(store,'settings.json'), JSON.stringify({initialized:true,language:'en',autoOutput:false,alertUpdates:false,autosave:'1min',ports:{companion:15505,remote:15510,stage:15511},disabledServers:{remote:true,stage:true,controller:true,output_stream:true},serverData:{companion:{enabled:true,password:token}},outputs:{default:{enabled:false,active:false,name:'Disabled',bounds:{x:0,y:0,width:1920,height:1080},show:{}}}}));
execFileSync('python3',[path.join(__dirname,'make_sync_fixture.py'),fixture],{env:{...process.env,PYTHONPATH:[repo,process.env.PYTHONPATH].filter(Boolean).join(':')}});
fs.writeFileSync(config,JSON.stringify({cache_directory:path.join(root,'cache-sync'),api_port:15506,sources:{beta:{local_fixture:fixture+'/beta'}},profiles:{mobile:{mode:'mobile',source:'beta'},fixed:{mode:'fixed',source:'beta',location:'Testort'}}}));
const options={executablePath:process.env.FREESHOW_TEST_BINARY,args:['--no-sandbox','--disable-gpu','--user-data-dir='+path.join(root,'electron')],env:{...process.env,HOME:root,DISPLAY:':128',FS_MOCK_STORE_PATH:store,XDG_CONFIG_HOME:path.join(root,'config'),XDG_CACHE_HOME:path.join(root,'cache'),XDG_DATA_HOME:path.join(root,'local-data')}};

async function api(action,fields={}) {
    const response=await fetch('http://127.0.0.1:15506/',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify({action,...fields})});
    assert(response.ok,response.status);
    return response.status===204?null:(await response.json()).data;
}
async function ready() {
    for(let i=0;i<35;i++) {
        try { return await api('get_projects'); }
        catch { await sleep(500); }
    }
    throw Error('API startup timeout');
}
async function until(predicate) {
    for(let i=0;i<40;i++) {
        const result=await predicate();
        if(result)return result;
        await sleep(250);
    }
    throw Error('Timeout');
}
function cli(...args) {
    return spawnSync('python3',[repo+'/scripts/freeshow_sync.py','--config',config,...args],{env:{...process.env,FREESHOW_API_PASSWORD:token},encoding:'utf8'});
}

async function run() {
    const xvfb=spawn(process.env.FREESHOW_TEST_XVFB,[':128','-screen','0','1280x900x24','-nolisten','tcp'],{stdio:['ignore','ignore','inherit']});
    let electron;
    try {
        await sleep(500);
        electron=await _electron.launch(options);
        await ready();
        assert.equal(await electron.evaluate(({app})=>app.getVersion()),'1.6.8');
        const isolated=await electron.evaluate(({app})=>({userData:app.getPath('userData'),downloads:app.getPath('downloads')}));
        assert(isolated.userData.startsWith(root));
        const unauthorized=await fetch('http://127.0.0.1:15506/',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'get_projects'})});
        assert.equal(unauthorized.status,401);
        console.log('FreeShow 1.6.8: unauthorized REST 401');
        if (process.env.FREESHOW_RESTART_ONLY === '1') {
            // No native IPC import: it would populate the show cache and hide lost files.
            for (const step of ['legacy', 'repair', 'verify']) {
                if (step !== 'legacy') {
                    electron = await _electron.launch(options);
                    await ready();
                    assert((await electron.evaluate(({app})=>app.getPath('userData'))).startsWith(root));
                }
                execFileSync('python3',[path.join(__dirname,'sync_restart_probe.py'),fixture,step],{
                    stdio:'inherit',env:{...process.env,PYTHONPATH:repo,SYNTH_TOKEN:token}
                });
                const closing = electron.waitForEvent('close');
                await api('close').catch(()=>{});
                await closing;
                electron = null;
                const files = fs.readdirSync(data, {recursive:true}).filter(file=>file.endsWith('.show'));
                const count = step === 'legacy' ? 3 : 9;
                assert.equal(files.length, count);
                console.log(step, count, 'saved .show files');
            }
            return;
        }
        let result=cli('--profile','mobile','--cache-only');assert.equal(result.status,0,result.stderr);
        result=cli('--profile','mobile','--offline','--event-id','event1');
        assert.notEqual(result.status,0);assert(result.stderr.includes('synthetic-song'),result.stderr);
        assert.deepEqual(await api('get_projects'),{});
        console.log('Missing song prevented mutation');
        await api('set_show',{id:'synthetic-song',value:fs.readFileSync(fixture+'/song.json','utf8')});
        await until(async()=> (await api('get_shows'))['synthetic-song']);
        result=cli('--profile','mobile','--offline','--event-id','event1');
        assert.equal(result.status,0,result.stderr);
        let projects=await api('get_projects');
        const id=Object.keys(projects)[0];
        assert.deepEqual(projects[id].shows.map(x=>x.type),['show','section','show','show']);
        console.log('API: formatted show, exact project order and offline cache verified');
        result=cli('--profile','mobile','--offline','--event-id','event1');
        assert.equal(result.status,0,result.stderr);assert(result.stdout.includes('bereits synchronisiert'));
        assert.equal(Object.keys(await api('get_projects')).length,1);
        console.log('Repeat sync: no duplicate');
        // Same native import IPC used by the app's file picker.
        const window=electron.windows().filter(w=>w.url().includes('index.html')).at(-1);
        for(const name of ['native-plain','native-zip','native-legacy']) {
            await window.evaluate(p=>window.api.send('MAIN',{channel:'IMPORT_FILES',data:{id:'freeshow_project',paths:[p]}}),fixture+'/'+name+'.project');
            await sleep(1200);
            const imported=await api('get_projects');
            assert.equal(!!imported[name],name!=='native-legacy');
            console.log('Native import',name,!!imported[name]);
        }
        const legacyId=fs.readFileSync(fixture+'/legacy-id.txt','utf8');
        await window.evaluate(p=>window.api.send('MAIN',{channel:'IMPORT_FILES',data:{id:'freeshow_project',paths:[p]}}),fixture+'/2099-12-24.project');
        await sleep(1200);
        assert((await api('get_projects'))[legacyId]);
        console.log('Actual corrected planner JSON: imported');
        assert(fs.readdirSync(path.join(data,'Imports','Projects')).length>=1);
        console.log('Native data.json ZIP extracted synthetic media');
        const closing=electron.waitForEvent('close');await api('close').catch(()=>{});await closing;electron=null;
        electron=await _electron.launch(options);await ready();
        const restored=await api('get_projects');assert.equal(restored[id].shows.length,4);
        const show=await api('get_show',{id:restored[id].shows[0].id});
        assert.equal(show.slides[Object.keys(show.slides)[0]].items[0].lines[0].text[0].value,'Synthetischer Titel');
        console.log('Restart: project and generated show persisted');
        if(isolated.downloads===downloads) {
            const drop=JSON.parse(fs.readFileSync(fixture+'/native-plain.project','utf8'));
            drop.project.id='native-download-trigger';drop.project.name='native-download-trigger';
            fs.writeFileSync(path.join(downloads,'native-download-trigger.project'),JSON.stringify(drop));
            await sleep(3500);
            assert(!(await api('get_projects'))['native-download-trigger']);
            const visible=await Promise.all(electron.windows().map(w=>w.locator('body').innerText().catch(()=>'')));
            assert(visible.some(text=>text.includes('native-download-trigger')));
            console.log('Downloads watcher: confirmation prompt, no automatic import');
        } else console.log('Downloads watcher not tested: Electron did not accept the isolated path.');
        const closing2=electron.waitForEvent('close');await api('close').catch(()=>{});await closing2;electron=null;
    } finally {
        if(electron)await electron.close();xvfb.kill();
        console.log('Isolated test data:',root);
    }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
