/* Run with Node.js and jsdom installed in NODE_PATH. No external HTTP requests. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { JSDOM } = require('jsdom');

const frontend = path.join(__dirname, '../frontend');
const html = fs.readFileSync(path.join(frontend, 'index.html'), 'utf8');
const dom = new JSDOM(html, { url: 'http://localhost:5001', runScripts: 'outside-only' });
const { window } = dom;
const { document } = window;
const element = id => document.getElementById(id);
const context = dom.getInternalVMContext();
const change = target => target.dispatchEvent(new window.Event('change', { bubbles: true }));
const input = target => target.dispatchEvent(new window.Event('input', { bubbles: true }));
const wait = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));
async function until(predicate) {
    for (let attempt = 0; attempt < 150; attempt++) {
        if (predicate()) return;
        await wait(20);
    }
    throw new Error('Timed out waiting for UI state');
}

const event = (id, date, time, location, title = 'Testgottesdienst') => ({
    id, date, time, location, title, source: 'Test.pdf', source_page: 1,
    source_row: 2, review_required: true, warnings: [],
});
const draftEvents = [
    event('first', '2026-12-24', '16:30', 'Testort A'),
    event('same-time', '2026-12-24', '16:30', 'Testort B', 'Gleichzeitiger Gottesdienst'),
    event('later', '2026-12-24', '17:30', 'Testort C'),
    event('holiday', '2026-12-25', '10:00', 'Testort A'),
    event('remove', '2026-12-26', '10:00', 'Testort A'),
    event('sunday', '2026-12-27', '10:00', 'Testort B'),
];
draftEvents[0].warnings = ['Ort prüfen'];
draftEvents[0].raw_ocr = '<img src=x onerror=alert(1)>';
const film = [
    { type: 'title', name: 'Titelfolie', color: '#FF4136' },
    { type: 'show_placeholder', name: 'Lied 1', color: '#0074D9' },
    { type: 'section', name: 'Epistel', optional_group: 'Epistel' },
    { id: 'epistel', optional_group: 'Epistel' },
    { type: 'show_placeholder', name: 'Lied 2', color: '#0074D9' },
    { type: 'section', name: 'Evangelium', optional_group: 'Evangelium' },
    { id: 'evangelium', optional_group: 'Evangelium' },
    { type: 'section', name: 'Predigt', color: '#85144b' },
    { type: 'show_placeholder', name: 'Lied 3', color: '#0074D9' },
    { type: 'announcements', name: 'Abkündigungen', color: '#2ECC40' },
    { type: 'show_placeholder', name: 'Lied 4', color: '#0074D9' },
    { type: 'section', name: 'Vaterunser' }, { id: 'vaterunser' },
].map((item, index) => ({ ...item, index }));
const standard = [
    { type: 'section', name: 'Intro' }, { type: 'show_placeholder', name: '—' },
    { type: 'section', name: 'Lied 1' }, { type: 'show_placeholder', name: '—' },
    { type: 'section', name: 'Evangelium' }, { id: 'evangelium' },
    { type: 'section', name: 'Glaubensbekenntnis' }, { id: 'creed' },
    { type: 'section', name: 'Abkündigungen' }, { type: 'show_placeholder', name: '—' },
    { type: 'section', name: 'Lied 5' }, { type: 'show_placeholder', name: '—' },
].map((item, index) => ({ ...item, index }));

let state = { confirmed: null, draft: null, import: null };
let submitted = null;
let exported = null;
let failUpload = false;
let jobWaiting = false;
const response = (data, ok = true) => ({ ok, json: async () => structuredClone(data) });
window.confirm = () => true;
window.alert = message => { throw new Error(message); };
window.TomSelect = class {
    constructor(select) { this.select = select; }
    destroy() {}
    setValue(value) { this.select.value = value; }
};
window.fetch = async (url, options = {}) => {
    const request = new URL(url, window.location.href);
    if (request.pathname === '/api/me') return response({ user: 'tester', beta: true });
    if (request.pathname === '/api/songs') return response([{ id: 'song', title: 'Testlied' }]);
    if (request.pathname === '/api/templates') return response({ standard: { name: 'Gottesdienst', shows: standard }, film: { name: 'Filmgottesdienst', shows: film } });
    if (request.pathname === '/api/church-year') {
        const date = request.searchParams.get('date');
        return response({ date, title_date: date, title_name: 'Testtitel', next_sunday: '2026-12-27', next_sunday_name: 'Sonntag' });
    }
    if (request.pathname === '/api/calendar/import') {
        if (failUpload) return response({ message: 'PDF konnte nicht gelesen werden.' }, false);
        state.import = { id: 'draft-1', status: 'processing' };
        jobWaiting = true;
        return response(state.import);
    }
    if (request.pathname === '/api/calendar') {
        if (jobWaiting) {
            state.import = { id: 'draft-1', status: 'complete', message: 'Bitte prüfen.' };
            state.draft = { id: 'draft-1', events: draftEvents, warnings: ['OCR prüfen'], ocr_language: 'deu' };
            jobWaiting = false;
        }
        return response(state);
    }
    if (request.pathname === '/api/calendar/approve') {
        submitted = JSON.parse(options.body);
        state.confirmed = { id: 'confirmed-1', confirmed_at: '2026-12-21T12:00:00Z', events: submitted.events.map((row, i) => ({ ...row, id: row.id || `new-${i}`, review_required: false })) };
        state.draft = null;
        return response(state);
    }
    if (request.pathname === '/api/calendar/next') {
        const selected = state.confirmed?.events.find(row => row.id === request.searchParams.get('event_id'));
        if (!selected) return response({ events: [], warning: 'Bitte Gottesdienst auswählen.' });
        const sunday = new Date(selected.date + 'T12:00:00Z');
        sunday.setUTCDate(sunday.getUTCDate() + ((7 - sunday.getUTCDay()) % 7 || 7));
        const cutoff = sunday.toISOString().slice(0, 10);
        const events = state.confirmed.events.filter(row => row.id !== selected.id && row.date + row.time >= selected.date + selected.time && row.date <= cutoff)
            .sort((a, b) => (a.date + a.time).localeCompare(b.date + b.time));
        return response({ events, warning: events.length ? '' : 'Keine bestätigten Folgetermine.' });
    }
    if (request.pathname === '/api/save') {
        exported = JSON.parse(options.body);
        return response({ status: 'success', message: 'Testprojekt gespeichert.' });
    }
    if (request.pathname === '/login/status') return response({});
    throw new Error(`Unexpected request: ${url}`);
};

vm.runInContext(fs.readFileSync(path.join(frontend, 'calendar.js'), 'utf8'), context);
vm.runInContext(fs.readFileSync(path.join(frontend, 'builder-session.js'), 'utf8'), context);
for (const script of document.querySelectorAll('script:not([src])')) vm.runInContext(script.textContent, context);

async function run() {
    await until(() => element('abkCalendarWarning').textContent.includes('Gottesdienst auswählen') && element('templateSelect').options.length === 3);
    assert.equal(element('abkTerms').children.length, 0);
    assert(!element('calendarDialog').hasAttribute('open'));
    element('calendarOpenBtn').click();
    assert(element('calendarDialog').hasAttribute('open'));
    assert(element('calendarPanel').hidden);
    element('calendarManageBtn').click();
    assert(!element('calendarPanel').hidden);
    const upload = element('calendarPdf');
    Object.defineProperty(upload, 'files', { configurable: true, value: [new window.File(['%PDF-test'], 'Test.pdf', { type: 'application/pdf' })] });
    element('calendarYear').value = '2026';
    element('calendarUpload').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }));
    await until(() => element('calendarRows').querySelectorAll('tr').length === 6);
    assert.equal(element('calendarRows').querySelectorAll('img').length, 0);
    assert(element('calendarRows').textContent.includes('Ort prüfen'));
    assert.equal(element('abkTerms').children.length, 0, 'Draft must not create announcements');

    const reviewRows = element('calendarRows').querySelectorAll('tr');
    reviewRows[0].querySelector('input[type=text]').value = 'Korrigierter Titel';
    input(reviewRows[0].querySelector('input[type=text]'));
    element('calendarCloseBtn').click();
    element('calendarOpenBtn').click();
    assert(element('calendarPanel').hidden);
    element('calendarManageBtn').click();
    assert.equal(element('calendarRows').querySelector('input[type=text]').value, 'Korrigierter Titel');
    reviewRows[4].querySelector('button').click();
    element('calendarAddBtn').click();
    const added = element('calendarRows').lastElementChild.querySelectorAll('input');
    ['2026-12-26', '11:00', 'Ergänzter Termin', 'Testort D'].forEach((value, index) => { added[index].value = value; input(added[index]); });
    element('calendarApproveBtn').click();
    await until(() => submitted && element('calendarSummary').textContent.includes('6 freigegebene Termine'));
    assert.equal(submitted.confirmed, true);
    assert.equal(submitted.events[0].title, 'Korrigierter Titel');
    assert(!submitted.events.some(row => row.id === 'remove'));
    assert(submitted.events.some(row => row.title === 'Ergänzter Termin'));

    element('serviceDate').value = '2026-12-24';
    change(element('serviceDate'));
    await until(() => element('plannedService').options.length === 4 && element('titleSub').value.includes('24.12.2026'));
    assert.equal(element('plannedService').value, '');
    element('calendarCloseBtn').click();
    element('calendarOpenBtn').click();
    assert.equal(element('calendarMonth').textContent, 'Dezember 2026');
    assert.equal(element('calendarDays').querySelector('[data-date="2026-12-24"]').querySelectorAll('button').length, 3);
    assert.notEqual(element('calendarDays').querySelector('[data-event-id="first"]').style.getPropertyValue('--event-color'), element('calendarDays').querySelector('[data-event-id="same-time"]').style.getPropertyValue('--event-color'));
    assert.equal(element('calendarDays').firstElementChild.dataset.date, '2026-11-30');
    assert(element('calendarLegend').textContent.includes('Testort A'));
    element('calendarNextBtn').click();
    assert.equal(element('calendarMonth').textContent, 'Januar 2027');
    assert.equal(element('calendarDays').firstElementChild.dataset.date, '2026-12-28');
    element('calendarPrevBtn').click();
    assert.equal(element('calendarMonth').textContent, 'Dezember 2026');
    element('calendarTodayBtn').click();
    assert.equal(element('calendarMonth').textContent, new Date().toLocaleDateString('de-DE', {month:'long',year:'numeric'}));
    element('calendarCloseBtn').click();
    element('calendarOpenBtn').click();
    assert.equal(element('calendarMonth').textContent, 'Dezember 2026');
    element('calendarDays').querySelector('[data-event-id="first"]').click();
    assert.equal(element('serviceDate').value, '2026-12-24');
    assert.equal(element('plannedService').value, 'first');
    assert(!element('calendarDialog').hasAttribute('open'));
    await until(() => element('abkTerms').children.length === 5);
    assert.deepEqual([...element('abkTerms').querySelectorAll('.abk-time')].map(field => field.value), ['16:30', '17:30', '10:00', '11:00', '10:00']);
    assert(element('titleSub').value.includes('Testort A'));
    const edited = element('abkTerms').querySelector('.abk-title');
    edited.value = 'Meine manuelle Korrektur';
    input(edited);
    element('calendarOpenBtn').click();
    element('calendarDays').querySelector('[data-event-id="later"]').click();
    assert.equal(element('abkTerms').querySelector('.abk-title').value, 'Meine manuelle Korrektur');
    assert(element('abkCalendarWarning').textContent.includes('bleiben erhalten'));
    element('abkRefreshBtn').click();
    await until(() => element('abkTerms').children.length === 3);

    // Both templates still render and send their existing show structures.
    element('templateSelect').value = 'film';
    change(element('templateSelect'));
    assert.equal(document.querySelectorAll('.song-select').length, 4);
    const epistle = document.querySelector('[data-optional-group="Epistel"]');
    epistle.checked = false;
    change(epistle);
    document.querySelectorAll('.song-select').forEach(select => { select.value = 'song'; });
    await vm.runInContext('saveService()', context);
    await until(() => exported?.template === 'Filmgottesdienst');
    assert.equal(exported.date, '2026-12-24');
    assert(exported.title.subtitle.includes('24.12.2026'));
    assert(!exported.service_data.shows.some(show => show.id === 'epistel'));
    assert(exported.service_data.shows.some(show => show.id === 'evangelium'));
    assert.equal(exported.service_data.shows.at(-1).id, 'vaterunser');
    assert(exported.announcements.terms.every(term => term.date && term.time && term.location));

    const none = document.querySelector('input[name="abkMode"][value="none"]');
    none.checked = true;
    change(none);
    assert.equal(document.querySelectorAll('.song-select').length, 5);
    await vm.runInContext('saveService()', context);
    await until(() => exported.announcements.mode === 'none');
    assert.deepEqual(exported.announcements.terms, []);
    assert(exported.service_data.shows.some(show => show.type === 'show_placeholder' && show.index === 9));
    const manual = document.querySelector('input[name="abkMode"][value="manual"]');
    manual.checked = true;
    change(manual);
    assert.equal(element('abkTerms').children.length, 3);
    element('templateSelect').value = 'standard';
    change(element('templateSelect'));
    await vm.runInContext('saveService()', context);
    await until(() => exported.template === 'Gottesdienst');
    assert(exported.service_data.shows.some(show => show.id === 'creed'));

    failUpload = true;
    element('calendarUpload').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }));
    await until(() => element('calendarStatus').textContent.includes('PDF konnte nicht gelesen werden'));
    assert(element('calendarSummary').textContent.includes('6 freigegebene Termine'));
    assert(element('plannedService').options.length === 4);
    console.log('Calendar DOM: draft/review/approval, selection, manual corrections, modes, both templates and failed PDF passed.');
}

run().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => window.close());
