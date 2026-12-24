/* Playwright end-to-end test using the real Flask routes and synthetic, temporary data. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { readFileSync } = require('node:fs');
const { chromium } = require('playwright');
const project = path.resolve(__dirname, '..');

async function run() {
    const python = process.env.FREESHOW_TEST_PYTHON || 'python3';
    const server = spawn(python, [path.join(__dirname, 'builder_test_server.py')], {
        cwd: project, env: {...process.env,SYNTHETIC_ANNOUNCEMENT_TEST:"1", PYTHONPATH: [project,process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)},
        stdio: ['ignore','pipe','inherit'],
    });
    let browser;
    try {
        const [port, temporary] = await new Promise((resolve,reject) => {
            const timer = setTimeout(()=>reject(new Error('Flask startup timeout')),10000);
            server.once('exit',code=>{clearTimeout(timer);reject(new Error(`Flask exited ${code}`));});
            let output=''; server.stdout.on('data',data=>{output+=data; const match=output.match(/READY (\d+) (\S+)/);if(match){clearTimeout(timer);resolve(match.slice(1));}});
        });
        browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH});
        const page = await browser.newPage({viewport:{width:1250,height:850},ignoreHTTPSErrors:true});
        const base = `http://127.0.0.1:${port}`;
        const errors=[]; page.on('pageerror',error=>errors.push(error.message));
        await page.goto(base+'/login');
        await page.evaluate(async () => {
            const response=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({user:'test-builder',pass:'synthetic-test-password'})});
            if((await response.json()).status!=='success')throw new Error('Login failed');
        });
        await page.goto(base+'/');
        await page.locator('#templateSelect option', {hasText:'Gottesdienst'}).first().waitFor({state:'attached'});
        await page.locator('#serviceDate').fill('2026-12-24');
        await page.waitForFunction(()=>document.querySelector('#plannedService').options.length===3);
        const eventId=await page.locator('#plannedService option').nth(2).getAttribute('value');
        await page.locator('#plannedService').selectOption(eventId);
        await page.waitForFunction(()=>document.querySelector('#abkTerms').children.length===2);

        page.setDefaultTimeout(4500);
        const first=await page.locator('#plannedService option').nth(1).getAttribute('value');
        await page.locator('#abkTerms button').first().click();
        await page.locator('.abk-title').fill('Folgetermin individuell');
        await page.click('#abkRefreshBtn');
        await page.waitForFunction(()=>!abkPending);
        assert.equal(await page.locator('.abk-title').inputValue(),'Folgetermin individuell');
        await page.selectOption('#plannedService',first);
        await page.waitForFunction(()=>!abkPending && currentTerms().length===2);
        await page.selectOption('#plannedService',eventId);
        await page.waitForFunction(()=>!abkPending && currentTerms().length===1);
        await page.click('#builderOpenBtn');
        await page.click('[data-kind=song]');
        await page.click('[data-kind=announcements]');
        await page.click('[data-kind=lord_prayer]');
        await page.click('#builderApply');
        await page.waitForFunction(()=>plannerReady && !abkPending && currentTerms().length===1);
        assert.equal(await page.locator('.abk-title').inputValue(),'Folgetermin individuell');
        await page.locator('input[name=titleMode][value=manual]').check();
        await page.fill('#titleMain','Test');
        await page.fill('#titleSub','Test');
        const fs=require('node:fs');
        for(const id of ['saveBtn','publishBetaBtn']){
            const wait=page.waitForResponse(r=>r.url().endsWith('/api/save'));
            await page.click('#'+id);
            const r=await wait;
            assert.equal(r.status(),200,JSON.stringify(await r.json()));
            assert.equal(r.request().postDataJSON().announcements.terms.length,1);
            const file=id==='saveBtn'?'exports/2026-12-24.project':fs.readdirSync(temporary+'/synthetic/versions',{recursive:true}).map(f=>'synthetic/versions/'+f).find(f=>f.endsWith('.project'));
            const proj=JSON.parse(readFileSync(path.join(temporary,file),'utf8'));
            const pos=proj.project.shows.findIndex(x=>proj.shows[x.id]?.name.startsWith('Abkündigungen'));
            const items=proj.project.shows;
            assert.equal(items[pos-3].name,'Lied');
            assert.equal(items.filter(x=>x.type==='section' && x.name==='Abkündigungen').length,1);
            assert.equal(items[pos-1].type,'section');
            assert.equal(items[pos-1].color,'#2ECC40');
            assert.equal(items[pos+1].name,'Vaterunser');
            assert(JSON.stringify(proj).includes('Folgetermin individuell'));
            assert(!JSON.stringify(proj).includes('Testort A'));
            console.log(id,'position',pos,'OK');
        }
        await page.click('#abkTerms button');
        assert(await page.evaluate(()=>{try{collectAbkTerms();return false}catch(e){return true}}));
        await page.reload();
        await page.waitForFunction(()=>plannerReady && !abkPending);
        assert.equal(await page.locator('#abkTerms > div').count(),0);
        page.once('dialog',d=>d.accept());
        await page.click('#abkReset');
        await page.waitForFunction(()=>currentTerms().length===2);
        await page.route('**/api/calendar/next*',route=>route.abort());
        await page.click('#abkRefreshBtn');
        await page.waitForFunction(()=>abkError);
        assert(await page.evaluate(()=>{try{collectAbkTerms();return false}catch(e){return true}}));
        assert.deepEqual(errors,[]);
        console.log('Abwahl, Wechsel, Restore, Fehler, Reset OK');
    } finally { if(browser) await browser.close(); server.kill('SIGTERM'); }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
