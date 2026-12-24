/* Real FreeShow 1.6.8 guard test. Only synthetic slides/audio/timers in an isolated display. */
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const { spawn, spawnSync, execFileSync } = require('node:child_process');
const { _electron } = require('playwright');
const repo = path.resolve(__dirname, '..');
const root = fs.mkdtempSync(path.join(os.tmpdir(), 'freeshow-output-guard-'));
const store = path.join(root, 'store'), data = path.join(root, 'data'), fixture = path.join(root, 'source');
const token = crypto.randomBytes(24).toString('hex');
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
if (!process.env.FREESHOW_TEST_BINARY || !process.env.FREESHOW_TEST_XVFB) throw Error('Set FREESHOW_TEST_BINARY and FREESHOW_TEST_XVFB');
if (fs.existsSync('/tmp/.X128-lock')) throw Error('Test display :128 already in use');
for (const directory of [store,data,path.join(root,'config'),path.join(root,'cache'),path.join(root,'local-data')]) fs.mkdirSync(directory,{recursive:true});
fs.writeFileSync(path.join(store,'config.json'),JSON.stringify({loaded:true,dataPath:data,disableHardwareAcceleration:true,maximized:false,bounds:{width:1100,height:750,x:0,y:0}}));
fs.writeFileSync(path.join(store,'settings.json'),JSON.stringify({initialized:true,language:'en',autoOutput:false,alertUpdates:false,autosave:'1min',ports:{companion:15505,remote:15510,stage:15511},disabledServers:{remote:true,stage:true,controller:true,output_stream:true},serverData:{companion:{enabled:true,password:token}},outputs:{default:{enabled:true,active:true,name:'Isolated test output',bounds:{x:0,y:0,width:1280,height:720},show:{}}},timers:{synthetic:{name:'Synthetic countdown',type:'counter',start:90,end:0}}}));
execFileSync('python3',[path.join(repo,'desktop/make_test_source.py'),fixture],{env:{...process.env,PYTHONPATH:repo}});
const manifest=JSON.parse(fs.readFileSync(path.join(fixture,'manifest.json'),'utf8'));
const event=manifest.events['nord-1'];const payload=JSON.parse(fs.readFileSync(path.join(fixture,event.versions[0].file),'utf8'));
const show=Object.values(payload.shows)[0];
const config=path.join(root,'sync.json');fs.writeFileSync(config,JSON.stringify({cache_directory:path.join(root,'sync-cache'),api_port:15506,sources:{beta:{local_fixture:fixture}},profiles:{mobile:{mode:'mobile',source:'beta'}}}));
const options={executablePath:process.env.FREESHOW_TEST_BINARY,args:['--no-sandbox','--disable-gpu','--user-data-dir='+path.join(root,'electron')],env:{...process.env,DISPLAY:':128',FS_MOCK_STORE_PATH:store,XDG_CONFIG_HOME:path.join(root,'config'),XDG_CACHE_HOME:path.join(root,'cache'),XDG_DATA_HOME:path.join(root,'local-data')}};
async function api(action,fields={}){const r=await fetch('http://127.0.0.1:15506/',{method:'POST',headers:{'Content-Type':'application/json','Authorization':'Bearer '+token},body:JSON.stringify({action,...fields})});assert(r.ok,r.status);return r.status===204?null:(await r.json()).data;}
async function until(predicate, attempts=60){for(let i=0;i<attempts;i++){try{const result=await predicate();if(result)return result;}catch{}await sleep(250);}throw Error('Timed out waiting for isolated FreeShow state');}
function cli(...args){return spawnSync('python3',[repo+'/scripts/freeshow_sync.py','--config',config,'--profile','mobile','--source','beta',...args],{env:{...process.env,FREESHOW_API_PASSWORD:token},encoding:'utf8'});}
function guard(){return spawnSync('python3',['-c','import os; from scripts.freeshow_sync import FreeShow,require_clear_outputs; require_clear_outputs(FreeShow(15506,os.environ["FREESHOW_API_PASSWORD"]))'],{cwd:repo,env:{...process.env,FREESHOW_API_PASSWORD:token},encoding:'utf8'});}
async function assertBlocked(label, id){const before=await api('get_projects');const result=cli('--offline','--event-id',id);assert.notEqual(result.status,0,label);assert.match(result.stderr,/Ausgabe|Audio|Timer|Folien/);assert.deepEqual(await api('get_projects'),before);console.log(label+' blocked before any project mutation.');}
function writeSilentWav(name){const rate=8000,bytes=rate*2*25,b=Buffer.alloc(44+bytes);b.write('RIFF',0);b.writeUInt32LE(36+bytes,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(rate,24);b.writeUInt32LE(rate*2,28);b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);b.write('data',36);b.writeUInt32LE(bytes,40);fs.writeFileSync(name,b);}
async function run(){
 const xvfb=spawn(process.env.FREESHOW_TEST_XVFB,[':128','-screen','0','1280x900x24','-nolisten','tcp'],{stdio:['ignore','ignore','inherit']});let electron;
 try {
  await sleep(600);electron=await _electron.launch(options);await until(async()=>await api('get_projects'));assert.equal(await electron.evaluate(({app})=>app.getVersion()),'1.6.8');assert((await electron.evaluate(({app})=>app.getPath('userData'))).startsWith(root));
  let result=cli('--cache-only');assert.equal(result.status,0,result.stderr);
  await api('set_show',{id:'synthetic-preview',value:JSON.stringify(show)});await until(async()=> (await api('get_shows'))['synthetic-preview']);
  assert.equal(guard().status,0,'fresh output should be clear');
  await api('id_select_show',{id:'synthetic-preview'});await sleep(400);
  console.log('Selected preview:',JSON.stringify(await api('get_cleared')),JSON.stringify(await api('get_output')),'guard',guard().status);
  await api('start_show',{id:'synthetic-preview'});await until(async()=> (await api('get_cleared')).slide===false);
  await assertBlocked('Active slide output','nord-1');
  await api('clear_all');await until(async()=>{const s=await api('get_cleared');return s.all&&s.slide&&s.overlays&&s.audio&&s.slideTimers;});
  await api('id_select_show',{id:'synthetic-preview'});await sleep(300);
  console.log('Preview after manual Clear:',JSON.stringify(await api('get_cleared')),JSON.stringify(await api('get_output')),'guard',guard().status);
  if(process.env.FREESHOW_TEST_PROBE_OLD==='1')return;
  result=cli('--offline','--event-id','nord-1');assert.equal(result.status,0,result.stderr);assert.equal(Object.keys(await api('get_projects')).length,1);console.log('Preview/cleared output: exact project imported.');
  const silent=path.join(root,'silent-test.wav');writeSilentWav(silent);await api('play_audio',{path:silent});await until(async()=> (await api('get_cleared')).audio===false);
  await assertBlocked('Active silent test audio','sued-1');await api('clear_audio');await until(async()=> (await api('get_cleared')).audio===true);
  const timers=await api('get_timers');assert(timers.length>0);await api('id_start_timer',{id:timers[0].id});await until(async()=> (await api('get_cleared')).slideTimers===false);
  await assertBlocked('Active timer','sued-1');await api('stop_timers');await until(async()=> (await api('get_cleared')).slideTimers===true);
  await api('id_select_show',{id:'synthetic-preview'});result=cli('--offline','--event-id','sued-1');assert.equal(result.status,0,result.stderr);assert.equal(Object.keys(await api('get_projects')).length,2);
  console.log('Second import after manual stop succeeds in same FreeShow session.');
 } finally {if(electron)await electron.close();xvfb.kill();console.log('Isolated test root:',root);}
}
run().catch(error=>{console.error(error);process.exitCode=1;});
