/* Playwright end-to-end test using the real Flask routes and synthetic, temporary data. */
const assert = require('node:assert/strict');
const path = require('node:path');
const { spawn, execFileSync } = require('node:child_process');
const { chromium } = require('playwright');
const project = path.resolve(__dirname, '..');

async function run() {
    const python = process.env.FREESHOW_TEST_PYTHON || 'python3';
    const server = spawn(python, [path.join(__dirname, 'builder_test_server.py')], {
        cwd: project, env: {...process.env, PYTHONPATH: [project,process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)},
        stdio: ['ignore','pipe','inherit'],
    });
    let browser;
    try {
        const [port, temporary] = await new Promise((resolve,reject) => {
            const timer = setTimeout(()=>reject(new Error('Flask startup timeout')),10000);
            server.once('exit',code=>{clearTimeout(timer);reject(new Error(`Flask exited ${code}`));});
            let output=''; server.stdout.on('data',data=>{output+=data; const match=output.match(/READY (\d+) (\S+)/);if(match){clearTimeout(timer);resolve(match.slice(1));}});
        });
        browser = await chromium.launch({headless:true});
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
        await page.locator('input[name=titleMode][value=manual]').check();
        await page.locator('#titleMain').fill('Eigener Titel');
        await page.locator('#titleSub').fill('Eigener Untertitel');
        await page.locator('input[name=abkMode][value=manual]').check();
        await page.locator('.abk-title').first().fill('Eigene Abkündigung');
        await page.locator('#templateSelect').selectOption('standard');
        await page.waitForFunction(()=>document.querySelectorAll('.song-select').length>=5);
        const standardFirst=await page.locator('.song-select').first().getAttribute('id');
        async function choose(id,value){await page.locator('#'+id).evaluate((select,value)=>{if(select.tomselect)select.tomselect.setValue(value);else{select.value=value;select.dispatchEvent(new Event('change',{bubbles:true}));}},value);}
        await choose(standardFirst,'song-a');
        await page.locator('#builderOpenBtn').click();
        await page.waitForURL('**/baukasten');
        await page.locator('.flow-card').first().waitFor();
        assert.equal(await page.locator('.flow-card').count(),2);
        assert.deepEqual(await page.locator('.block-name').allTextContents(),['Titelfolie','Intro']);
        const desktopColumns = await page.locator('.builder-layout').evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(' ').length);
        assert.equal(desktopColumns,2);
        await page.locator('#builderCancel').click();
        await page.waitForURL(base+'/');
        await page.waitForFunction(id=>document.getElementById(id)?.value==='song-a',standardFirst);
        assert.equal(await page.locator('#titleMain').inputValue(),'Eigener Titel');
        await page.locator('#builderOpenBtn').click();
        await page.waitForURL('**/baukasten');
        await page.locator('.flow-card').first().waitFor();
        await page.getByRole('button',{name:'Titelfolie entfernen'}).click();
        assert.equal(await page.locator('.flow-card').count(),1);
        await page.locator('#builderUndo').click();
        assert.equal(await page.locator('.flow-card').count(),2);
        await page.getByRole('button',{name:'Intro entfernen'}).click();
        await page.locator('[data-kind=intro]').click();
        for(const kind of ['song','song','reading','reading','announcements','custom','show'])await page.locator(`[data-kind=${kind}]`).click();
        await page.getByRole('textbox',{name:/Name Abschnitt/}).fill('<Eigener Abschnitt>');
        await page.getByRole('combobox',{name:/Show .* auswählen/}).selectOption('slide-a');
        const songCards=page.locator('.flow-card').filter({has:page.locator('.block-name',{hasText:/^Lied$/})});
        const song1=await songCards.nth(0).getAttribute('data-block-id');
        const song2=await songCards.nth(1).getAttribute('data-block-id');
        await songCards.nth(1).getByRole('button',{name:'Lied nach oben'}).click();
        const beforeDrag=await page.locator('.flow-card').evaluateAll(cards=>cards.map(c=>c.dataset.blockId));
        const handle=page.locator(`[data-block-id="${song1}"] .handle`);
        const target=page.locator(`[data-block-id="${song2}"]`);
        await handle.scrollIntoViewIfNeeded();
        await target.scrollIntoViewIfNeeded();
        const from=await handle.boundingBox(),to=await target.boundingBox();
        await page.mouse.move(from.x+from.width/2,from.y+from.height/2);await page.mouse.down();
        await page.mouse.move(to.x+to.width/2,to.y+to.height/2,{steps:10});await page.mouse.up();
        assert.notDeepEqual(await page.locator('.flow-card').evaluateAll(cards=>cards.map(c=>c.dataset.blockId)),beforeDrag);
        await page.locator('#builderApply').click();
        await page.waitForURL(base+'/');
        await page.waitForFunction(()=>document.querySelector('#templateSelect').value==='__custom_service__');
        assert.equal(await page.locator('#serviceDate').inputValue(),'2026-12-24');
        assert.equal(await page.locator('#plannedService').inputValue(),eventId);
        assert.equal(await page.locator('#titleMain').inputValue(),'Eigener Titel');
        assert.equal(await page.locator('.abk-title').first().inputValue(),'Eigene Abkündigung');
        assert(await page.locator('#serviceBuilder').textContent().then(s=>s.includes('<Eigener Abschnitt>')));
        await choose(`ph_${song1}_1`,'song-a');await choose(`ph_${song2}_1`,'song-b');
        await page.locator('#builderEditBtn').click();await page.waitForURL('**/baukasten');
        await page.locator(`[data-block-id="${song1}"]`).waitFor();
        await page.locator(`[data-block-id="${song1}"]`).getByRole('button',{name:'Lied nach oben'}).click();
        await page.locator('#builderCancel').click();await page.waitForURL(base+'/');
        await page.waitForFunction(id=>document.getElementById(id)?.value==='song-a',`ph_${song1}_1`);
        await page.locator('#builderEditBtn').click();await page.waitForURL('**/baukasten');
        await page.locator(`[data-block-id="${song1}"]`).waitFor();
        await page.locator(`[data-block-id="${song1}"]`).getByRole('button',{name:'Lied nach oben'}).click();
        await page.setViewportSize({width:390,height:844});
        assert.equal(await page.locator('.builder-layout').evaluate(e=>getComputedStyle(e).gridTemplateColumns.split(' ').length),1);
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
        // Touch drag two adjacent cards via Chromium's touch input protocol.
        const cdp=await page.context().newCDPSession(page);
        await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true,maxTouchPoints:1});
        const touchHandle=page.locator(`[data-block-id="${song1}"] .handle`);
        const touchTarget=page.locator(`[data-block-id="${song2}"]`);
        await touchHandle.scrollIntoViewIfNeeded();await touchTarget.scrollIntoViewIfNeeded();
        const touchFrom=await touchHandle.boundingBox(),touchTo=await touchTarget.boundingBox();
        const touchBefore=await page.locator('.flow-card').evaluateAll(cards=>cards.map(c=>c.dataset.blockId));
        await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:touchFrom.x+touchFrom.width/2,y:touchFrom.y+touchFrom.height/2}]});
        await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:touchTo.x+touchTo.width/2,y:touchTo.y+touchTo.height/2}]});
        await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
        assert.notDeepEqual(await page.locator('.flow-card').evaluateAll(cards=>cards.map(c=>c.dataset.blockId)),touchBefore);
        await page.locator('#builderApply').click();await page.waitForURL(base+'/');
        await page.waitForFunction(id=>document.getElementById(id)?.value==='song-a',`ph_${song1}_1`);
        assert.equal(await page.locator(`#ph_${song2}_1`).inputValue(),'song-b');
        async function exportProject() {
            const exported=page.waitForResponse(response=>response.url().endsWith('/api/save'));
            await page.locator('#saveBtn').click();assert.equal((await exported).status(),200);
            const output=execFileSync(python,['-c','import json,zipfile,sys; print(json.dumps(json.loads(zipfile.ZipFile(sys.argv[1]).read("project.json"))))',path.join(temporary,'exports','2026-12-24.project')],{encoding:'utf8'});
            return JSON.parse(output);
        }
        const projectData=await exportProject();const ids=projectData.project.shows.map(show=>show.id);
        assert(ids.includes('song-a')&&ids.includes('song-b'));
        assert(projectData.project.shows.every((show,index)=>show.index===index));
        assert.equal(Object.keys(projectData.shows).length,2);
        // Removing the title and announcements separately must never insert a generated show elsewhere.
        await page.locator('#builderEditBtn').click();await page.waitForURL('**/baukasten');
        await page.getByRole('button',{name:'Titelfolie entfernen'}).click();
        await page.locator('#builderApply').click();await page.waitForURL(base+'/');
        await page.waitForFunction(()=>document.querySelector('#templateSelect').value==='__custom_service__');
        assert(await page.locator('#titleCard').isHidden());
        assert.equal(Object.keys((await exportProject()).shows).length,1);
        await page.locator('#builderEditBtn').click();await page.waitForURL('**/baukasten');
        await page.getByRole('button',{name:'Abkündigungen entfernen'}).click();
        await page.locator('[data-kind=title]').click();
        await page.locator('#builderApply').click();await page.waitForURL(base+'/');
        await page.waitForFunction(()=>document.querySelector('#templateSelect').value==='__custom_service__');
        assert(await page.locator('#abkCard').isHidden());
        assert.equal(Object.keys((await exportProject()).shows).length,1);
        // The explicit manual show selector uses the same slot and can export an existing show.
        await page.locator('input[name=titleMode][value=none]').check();
        const titleSlot=await page.locator('select[aria-label="Titelfolie auswählen"]').getAttribute('id');
        await choose(titleSlot,'slide-b');
        const manuallySelected=await exportProject();
        assert.equal(Object.keys(manuallySelected.shows).length,0);
        assert.equal(manuallySelected.project.shows.at(-1).id,'slide-b');
        assert.equal(errors.length,0,errors.join('\n'));
        console.log('Browser E2E: Login, separate Seite, Default, Wiederhinzufügen, Desktop-/Touch-Drag, Pfeile, Abbrechen, Auswahl/Entwurf, mobiles Layout und echter Testexport erfolgreich.');
    } finally { if(browser) await browser.close(); server.kill('SIGTERM'); }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
