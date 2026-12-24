/* Requires the official 1.6.8 executable, Xvfb and Playwright. Isolated synthetic data only. */
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const { spawn, spawnSync, execFileSync } = require('node:child_process');
const { _electron } = require('playwright');

if (!process.env.FREESHOW_TEST_DEB) throw Error('Set FREESHOW_TEST_DEB');
const repo = path.resolve(__dirname, '..');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'freeshow-poc-'));
const store = path.join(root, 'store');
const data = path.join(root, 'data');
const downloads = path.join(root, 'downloads');
const token = crypto.randomBytes(24).toString('hex');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
if (!process.env.FREESHOW_TEST_BINARY || !process.env.FREESHOW_TEST_XVFB) throw Error('Set FREESHOW_TEST_BINARY and FREESHOW_TEST_XVFB');
if (fs.existsSync('/tmp/.X128-lock') || fs.existsSync('/tmp/.X129-lock')) throw Error('Test display :128 already in use');
for (const directory of [store, data, downloads, path.join(root,'config'), path.join(root,'cache'), path.join(root,'local-data')]) fs.mkdirSync(directory, {recursive:true});
fs.writeFileSync(path.join(root,'config','user-dirs.dirs'), `XDG_DOWNLOAD_DIR="${downloads}"\nXDG_DOCUMENTS_DIR="${data}"\n`);
fs.writeFileSync(path.join(store,'config.json'), JSON.stringify({loaded:true,dataPath:data,disableHardwareAcceleration:true,maximized:false,bounds:{width:1100,height:750,x:0,y:0}}));
fs.writeFileSync(path.join(store,'settings.json'), JSON.stringify({initialized:true,language:'en',autoOutput:false,alertUpdates:false,autosave:'1min',ports:{companion:15505,remote:15510,stage:15511},disabledServers:{remote:true,stage:true,controller:true,output_stream:true},serverData:{companion:{enabled:true,password:token}},outputs:{default:{enabled:false,active:false,name:'Disabled',bounds:{x:0,y:0,width:1920,height:1080},show:{}}}}));
const packageRoot=path.join(root,'package');
execFileSync('dpkg-deb',['-x', process.env.FREESHOW_TEST_DEB, packageRoot]);
const fixture=path.join(root,'git-fixture');
execFileSync('python3',[path.join(repo,'tests/make_beta_sync_fixture.py'),fixture],{env:{...process.env,PYTHONPATH:[repo,process.env.PYTHONPATH].filter(Boolean).join(':')},stdio:'inherit'});
const expected=JSON.parse(fs.readFileSync(path.join(fixture,'expected.json'),'utf8'));
const desktopData=path.join(root,'desktop-data');
fs.mkdirSync(path.join(desktopData,'freeshow-sync-test/cache/beta'),{recursive:true});
fs.writeFileSync(path.join(desktopData,'freeshow-sync-test/cache/beta/isolated-test-marker'),'untouched test source');
fs.writeFileSync(path.join(desktopData,'freeshow-sync-test','settings.json'),JSON.stringify({api_port:15506,remote_port:15510,source:'beta'}));
const bin=path.join(root,'bin');fs.mkdirSync(bin);
const fakeGit=path.join(bin,'git');
// Redirect only the fictional GitHub URL to the local repository; all Git object/manifest operations remain real.
fs.writeFileSync(fakeGit,`#!/usr/bin/python3\nimport os,sys\nargs=sys.argv[1:]\nif 'fetch' in args:\n    assert 'git@github.com:SyntheticOwner/SyntheticBeta.git' in args\n    args=[${JSON.stringify('file://'+fixture+'/remote.git')} if arg=='git@github.com:SyntheticOwner/SyntheticBeta.git' else arg for arg in args]\n    args=['-c','protocol.file.allow=always',*args]\nos.execv('/usr/bin/git',['git',*args])\n`,{mode:0o755});
const guiEnv={...process.env,PATH:bin+':'+process.env.PATH,DISPLAY:':129',GDK_BACKEND:'x11',GSK_RENDERER:'cairo',XDG_DATA_HOME:desktopData,XDG_CONFIG_HOME:path.join(root,'config'),XDG_CACHE_HOME:path.join(root,'cache'),FREESHOW_TEST_PASSWORD:token,FREESHOW_TEST_EXPECTED:path.join(fixture,'expected.json')};
const options={executablePath:process.env.FREESHOW_TEST_BINARY,args:['--no-sandbox','--disable-gpu','--user-data-dir='+path.join(root,'electron')],env:{...process.env,DISPLAY:':128',FS_MOCK_STORE_PATH:store,XDG_CONFIG_HOME:path.join(root,'config'),XDG_CACHE_HOME:path.join(root,'cache'),XDG_DATA_HOME:path.join(root,'local-data')}};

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
async function run() {
    const xvfb=spawn(process.env.FREESHOW_TEST_XVFB,[':128','-screen','0','1280x900x24','-nolisten','tcp'],{stdio:['ignore','ignore','inherit']});
    const uiDisplay=spawn(process.env.FREESHOW_TEST_XVFB,[':129','-screen','0','1280x1000x24','-nolisten','tcp'],{stdio:['ignore','ignore','inherit']});
    let electron, gui;
    try {
        await sleep(600);
        electron=await _electron.launch(options);
        await ready();
        assert.equal(await electron.evaluate(({app})=>app.getVersion()),'1.6.8');
        assert((await electron.evaluate(({app})=>app.getPath('userData'))).startsWith(root));
        await api('create_project',{id:'unrelated-test',name:'Existing synthetic project'});
        const existing=await until(async()=> (await api('get_projects'))['unrelated-test']);
        assert.equal((await api('get_cleared')).all,true);
        gui=spawn(path.join(packageRoot,'usr/bin/freeshow-sync-test'),[],{env:guiEnv,stdio:['ignore','ignore','inherit']});
        // Blocking UI automation runs in a separate process while FreeShow keeps responding over REST.
        const driver=spawn('python3',[path.join(__dirname,'test_beta_ui.py')],{env:guiEnv,stdio:'inherit'});
        const status=await new Promise(resolve=>driver.on('exit',resolve));
        assert.equal(status,0,'Packaged UI driver failed');
        const projects=await api('get_projects');
        assert.equal(Object.keys(projects).length,2);
        assert.deepEqual(projects['unrelated-test'],existing);
        const project=Object.entries(projects).find(([id])=>id!=='unrelated-test')[1];
        assert.equal(project.name,expected.name);
        assert.deepEqual(project.shows.map(item=>item.type),['show','section','show']);
        const generated=await api('get_show',{id:project.shows[0].id});
        assert(JSON.stringify(generated).includes(expected.location));
        assert(JSON.stringify(generated).includes('neue Version'));
        assert.equal(execFileSync('git',['-C',path.join(fixture,'remote.git'),'rev-parse','main'],{encoding:'utf8'}).trim(),expected.head);
        assert.equal((await api('get_cleared')).all,true);
        console.log('FreeShow 1.6.8: published v2 imported offline in exact order, unrelated project preserved, remote unchanged, output clear.');
        const closing=electron.waitForEvent('close');await api('close').catch(()=>{});await closing;electron=null;
    } finally {
        if(gui)gui.kill();
        if(electron)await electron.close();xvfb.kill();uiDisplay.kill();
        console.log('Isolated test data:',root);
    }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
