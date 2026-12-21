/* Review and approve public PDF calendar imports without adding OCR text as HTML. */
const serviceCalendar = (() => {
    let state = { confirmed: null, draft: null, import: null };
    let rows = [];
    let revision = null;
    let dirty = false;
    let submitting = false;
    let ownImportId = null;
    let pollTimer = null;
    let onChange = () => {};
    let month = new Date();
    const element = id => document.getElementById(id);

    const palette = [
        ['#1d4ed8', '#eff6ff', '#1e3a8a'], ['#047857', '#ecfdf5', '#064e3b'],
        ['#a21caf', '#fdf4ff', '#701a75'], ['#b45309', '#fffbeb', '#78350f'],
        ['#b91c1c', '#fef2f2', '#7f1d1d'], ['#0e7490', '#ecfeff', '#164e63'],
        ['#6d28d9', '#f5f3ff', '#4c1d95'], ['#475569', '#f1f5f9', '#1e293b'],
    ];
    const venueColors = new Map([
        ['graster kirche', 0], ['graste', 0],
        ['kapelle netze', 1], ['netze', 1],
        ['martin luther haus lamspringe', 2], ['martin-luther haus', 2],
        ['auferstehungskirche neuhof', 3], ['neuhof', 3],
        ['oberschule lamspringe', 4], ['kloster-kirche', 5],
        ['mathegottesdienst', 6],
    ]);

    function dateKey(date) {
        return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
    }

    function monthFromDate(value) {
        const [year, monthNumber] = value.split('-').map(Number);
        return year && monthNumber ? new Date(year, monthNumber - 1, 1) : new Date();
    }

    function colorFor(location, target) {
        let hash = 0;
        for (const char of location) hash = (Math.imul(hash, 31) + char.codePointAt(0)) >>> 0;
        const [color, background, text] = palette[venueColors.get(location.trim().toLowerCase()) ?? hash % palette.length];
        target.style.setProperty('--event-color', color);
        target.style.setProperty('--event-bg', background);
        target.style.setProperty('--event-text', text);
    }

    function selectEvent(event) {
        const dateInput = element('serviceDate');
        dateInput.value = event.date;
        refreshSelection(event.date);
        element('plannedService').value = event.id;
        dateInput.dispatchEvent(new Event('change', { bubbles: true }));
        closeCalendar();
    }

    function renderMonth() {
        const year = month.getFullYear(), monthIndex = month.getMonth();
        element('calendarMonth').textContent = month.toLocaleDateString('de-DE', { month: 'long', year: 'numeric' });
        const first = new Date(year, monthIndex, 1);
        const offset = (first.getDay() + 6) % 7;
        const days = new Date(year, monthIndex + 1, 0).getDate();
        const slotCount = Math.ceil((offset + days) / 7) * 7;
        const monthKey = dateKey(first).slice(0, 7);
        const events = (state.confirmed?.events || []).filter(event => event.date.startsWith(monthKey));
        const grid = element('calendarDays');
        grid.replaceChildren();
        const today = dateKey(new Date());
        for (let slot = 0; slot < slotCount; slot++) {
            const date = new Date(year, monthIndex, slot - offset + 1);
            const key = dateKey(date);
            const cell = document.createElement('div');
            cell.className = 'calendar-day';
            cell.dataset.date = key;
            if (date.getMonth() !== monthIndex) {
                cell.classList.add('outside');
                cell.setAttribute('aria-hidden', 'true');
                grid.append(cell);
                continue;
            }
            if (key === today) cell.classList.add('today');
            const daily = events.filter(event => event.date === key).sort((a, b) => a.time.localeCompare(b.time) || a.location.localeCompare(b.location, 'de') || a.id.localeCompare(b.id));
            if (!daily.length) cell.classList.add('empty');
            const heading = document.createElement('span');
            heading.className = 'calendar-day-heading';
            const desktop = document.createElement('span');
            desktop.className = 'calendar-desktop-date';
            desktop.textContent = date.getDate();
            const mobile = document.createElement('span');
            mobile.className = 'calendar-mobile-date';
            mobile.textContent = date.toLocaleDateString('de-DE', { weekday: 'long', day: 'numeric', month: 'long' });
            heading.append(desktop, mobile);
            cell.append(heading);
            for (const event of daily) {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'calendar-event';
                button.dataset.eventId = event.id;
                button.setAttribute('aria-label', `${mobile.textContent}, ${event.time}, ${event.location}, ${event.title}`);
                if (selected()?.id === event.id) button.classList.add('selected');
                colorFor(event.location, button);
                for (const [value, className] of [[event.time, 'font-bold'], [event.location, 'font-semibold'], [event.title, '']]) {
                    const text = document.createElement('span');
                    text.textContent = value;
                    text.className = className;
                    button.append(text);
                }
                button.addEventListener('click', () => selectEvent(event));
                cell.append(button);
            }
            grid.append(cell);
        }
        const empty = element('calendarMonthEmpty');
        empty.hidden = events.length > 0;
        empty.textContent = state.confirmed ? 'In diesem Monat sind keine freigegebenen Termine vorhanden.' : 'Noch kein freigegebener Kalender. Unter Verwalten kannst du einen Plan importieren.';
        const legend = element('calendarLegend');
        legend.replaceChildren();
        for (const location of [...new Set(events.map(event => event.location))].sort((a, b) => a.localeCompare(b, 'de'))) {
            const item = document.createElement('span');
            item.className = 'calendar-legend-item';
            const dot = document.createElement('span');
            dot.className = 'calendar-legend-dot';
            colorFor(location, dot);
            item.append(dot, document.createTextNode(location));
            legend.append(item);
        }
    }

    function showManagement(show) {
        element('calendarPanel').hidden = !show;
        element('calendarMonthView').hidden = show;
        element('calendarManageBtn').textContent = show ? 'Zur Monatsansicht' : 'Verwalten';
        element('calendarManageBtn').setAttribute('aria-expanded', String(show));
    }

    function openCalendar() {
        month = monthFromDate(element('serviceDate').value);
        showManagement(false);
        renderMonth();
        const dialog = element('calendarDialog');
        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');
    }

    function closeCalendar() {
        const dialog = element('calendarDialog');
        if (typeof dialog.close === 'function') dialog.close();
        else dialog.removeAttribute('open');
        element('calendarOpenBtn').focus();
    }

    async function requestJson(url, options) {
        const response = await fetch(url, options);
        const result = await response.json();
        if (!response.ok) throw new Error(result.message || 'Kalenderanfrage fehlgeschlagen.');
        return result;
    }

    function processing() {
        return state.import?.status === 'processing';
    }

    function status(message, warning = false) {
        const target = element('calendarStatus');
        target.textContent = message || '';
        target.className = `text-sm mt-3 ${warning ? 'text-amber-800' : 'text-slate-700'}`;
    }

    function displayDate(value) {
        if (!value) return '';
        const date = new Date(value);
        return Number.isNaN(date.getTime()) ? '' : date.toLocaleString('de-DE');
    }

    function renderSummary() {
        const confirmed = state.confirmed;
        const draft = state.draft;
        let text = confirmed
            ? `${confirmed.events.length} freigegebene Termine · bestätigt ${displayDate(confirmed.confirmed_at)}`
            : 'Noch kein freigegebener Gottesdienstkalender.';
        if (draft) text += ` · ${draft.events.length} Termine im ungeprüften Entwurf (OCR: ${draft.ocr_language})`;
        if (dirty) text += ' · Ungespeicherte Änderungen';
        element('calendarSummary').textContent = text;
        const busy = processing() || submitting;
        for (const id of ['calendarImportBtn', 'calendarApproveBtn', 'calendarAddBtn', 'calendarPdf', 'calendarYear']) {
            element(id).disabled = busy;
        }
        element('calendarRows').querySelectorAll('input, button').forEach(input => { input.disabled = busy; });
    }

    function markChanged(row) {
        dirty = true;
        row.review_required = true;
        renderSummary();
    }

    function renderRows() {
        const body = element('calendarRows');
        body.replaceChildren();
        if (!rows.length) {
            const tr = body.insertRow();
            const cell = tr.insertCell();
            cell.colSpan = 6;
            cell.className = 'p-4 text-slate-500 text-center';
            cell.textContent = 'Noch keine Termine in dieser Liste.';
        }
        rows.forEach((row, index) => {
            const tr = body.insertRow();
            tr.className = row.review_required || row.warnings?.length ? 'border-b border-slate-200 bg-amber-50/40 align-top' : 'border-b border-slate-200 align-top';
            const review = document.createElement('span');
            review.className = 'font-semibold block';
            review.textContent = row.review_required ? 'Zu prüfen' : 'Freigegeben';
            for (const [field, type, label] of [['date', 'date', 'Datum'], ['time', 'time', 'Uhrzeit'], ['title', 'text', 'Gottesdienstart'], ['location', 'text', 'Ort']]) {
                const cell = tr.insertCell();
                cell.className = 'p-2';
                const input = document.createElement('input');
                input.type = type;
                input.value = row[field] || '';
                input.required = true;
                input.setAttribute('aria-label', `${label}, Termin ${index + 1}`);
                input.className = `border rounded p-1.5 w-full bg-white ${type === 'text' ? 'min-w-[155px]' : 'min-w-[105px]'}`;
                if (field === 'title') input.maxLength = 500;
                if (field === 'location') input.maxLength = 200;
                input.addEventListener('input', () => {
                    row[field] = input.value;
                    review.textContent = 'Zu prüfen';
                    markChanged(row);
                });
                cell.append(input);
            }
            const source = tr.insertCell();
            source.className = 'p-2 min-w-[180px] text-xs text-slate-700';
            source.append(review);
            const origin = document.createElement('p');
            origin.textContent = row.source || 'Manuell';
            if (row.source_page && row.source_row) origin.textContent += ` · S. ${row.source_page}, Z. ${row.source_row}`;
            source.append(origin);
            if (row.warnings?.length) {
                const list = document.createElement('ul');
                list.className = 'mt-1 text-amber-800 list-disc pl-4';
                for (const warning of row.warnings) {
                    const item = document.createElement('li');
                    item.textContent = warning;
                    list.append(item);
                }
                source.append(list);
            }
            if (row.raw_ocr || row.row_label_ocr) {
                const details = document.createElement('details');
                const summary = document.createElement('summary');
                summary.textContent = 'OCR-Originaltext';
                details.append(summary);
                const raw = document.createElement('p');
                raw.textContent = [row.row_label_ocr, row.raw_ocr, row.column_location].filter(Boolean).join(' · ');
                details.append(raw);
                source.append(details);
            }
            const action = tr.insertCell();
            action.className = 'p-2';
            const remove = document.createElement('button');
            remove.type = 'button';
            remove.className = 'text-red-700 text-sm font-medium hover:underline';
            remove.textContent = 'Entfernen';
            remove.addEventListener('click', () => { rows.splice(index, 1); dirty = true; renderRows(); });
            action.append(remove);
        });
        renderSummary();
    }

    function update(newState, force = false) {
        const previousConfirmed = state.confirmed?.id;
        state = newState;
        const editable = state.draft || state.confirmed;
        const nextRevision = editable?.id || null;
        const ownNewDraft = state.draft?.id && state.draft.id === ownImportId;
        let conflict = false;
        if (force || nextRevision !== revision) {
            if (!dirty || force || ownNewDraft) {
                rows = (editable?.events || []).map(event => ({ ...event }));
                revision = nextRevision;
                dirty = false;
                renderRows();
            } else {
                conflict = true;
            }
        }
        const warnings = element('calendarWarnings');
        warnings.replaceChildren();
        for (const warning of state.draft?.warnings || []) {
            const item = document.createElement('li');
            item.textContent = warning;
            warnings.append(item);
        }
        const job = state.import;
        if (conflict) status('Die Liste wurde in einer anderen Sitzung geändert. Deine Bearbeitung bleibt erhalten; bitte vor der Freigabe die Seite neu laden.', true);
        else if (job?.status === 'processing') status('PDF wird auf dem Server gelesen. Du kannst währenddessen weiter planen.');
        else if (job?.status === 'error') status(job.message, true);
        else if (job?.status === 'complete' && state.draft) status(job.message);
        else status('');
        if (job?.status !== 'processing') ownImportId = null;
        renderSummary();
        renderMonth();
        if (previousConfirmed !== state.confirmed?.id) onChange();
        if (processing()) schedulePoll();
    }

    function schedulePoll() {
        clearTimeout(pollTimer);
        pollTimer = setTimeout(async () => {
            try {
                update(await requestJson('/api/calendar'));
            } catch (error) {
                status('Importstatus nicht abrufbar. Die zuletzt freigegebene Liste bleibt erhalten.', true);
                schedulePoll();
            }
        }, 1500);
    }

    async function upload(event) {
        event.preventDefault();
        if (dirty && !window.confirm('Der neue PDF-Entwurf ersetzt deine bisherigen ungespeicherten Kalenderänderungen, sobald der Import erfolgreich ist. Fortfahren?')) return;
        const pdf = element('calendarPdf').files[0];
        if (!pdf) return;
        if (pdf.size > 8 * 1024 * 1024) { status('PDF ist größer als 8 MiB.', true); return; }
        const data = new FormData();
        data.append('pdf', pdf);
        data.append('start_year', element('calendarYear').value);
        submitting = true;
        renderSummary();
        try {
            const job = await requestJson('/api/calendar/import', { method: 'POST', body: data });
            ownImportId = job.id;
            state.import = job;
            status('PDF wird verarbeitet.');
            schedulePoll();
        } catch (error) {
            status(error.message, true);
        } finally {
            submitting = false;
            renderSummary();
        }
    }

    async function approve() {
        const missing = rows.findIndex(row => ['date', 'time', 'title', 'location'].some(key => !row[key]?.trim()));
        if (missing !== -1) { status(`Termin ${missing + 1}: Bitte alle Felder prüfen und ausfüllen.`, true); return; }
        if (!window.confirm(`Ich habe alle ${rows.length} Termine geprüft und möchte diese Liste für die automatischen Abkündigungen freigeben.`)) return;
        submitting = true;
        renderSummary();
        try {
            const events = rows.map(({ id, date, time, title, location }) => ({ id, date, time, title, location }));
            const result = await requestJson('/api/calendar/approve', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ revision, events, confirmed: true }),
            });
            update(result, true);
            status(`${result.confirmed.events.length} geprüfte Termine freigegeben.`);
        } catch (error) {
            status(error.message, true);
        } finally {
            submitting = false;
            renderSummary();
        }
    }

    function refreshSelection(date) {
        const select = element('plannedService');
        const previous = select.value;
        const events = (state.confirmed?.events || []).filter(event => event.date === date);
        select.replaceChildren(new Option('-- Gottesdienst wählen --', ''));
        for (const event of events) select.add(new Option(`${event.time} · ${event.location} · ${event.title}`, event.id));
        if (events.some(event => event.id === previous)) select.value = previous;
        else if (events.length === 1) select.value = events[0].id;
        const hint = element('plannedServiceHint');
        if (!state.confirmed) hint.textContent = 'Noch kein freigegebener Kalender. Abkündigungen können manuell eingegeben werden.';
        else if (!events.length) hint.textContent = 'Kein bestätigter Gottesdienst für dieses Datum. Bitte Datum prüfen oder Abkündigungen manuell eingeben.';
        else if (events.length > 1 && !select.value) hint.textContent = 'Mehrere Gottesdienste an diesem Tag. Bitte den zu planenden Termin auswählen.';
        else hint.textContent = '';
    }

    function selected() {
        const id = element('plannedService').value;
        return state.confirmed?.events.find(event => event.id === id) || null;
    }

    function locations() {
        return (state.confirmed?.events || []).map(event => event.location);
    }

    async function suggestions() {
        return requestJson(`/api/calendar/next?event_id=${encodeURIComponent(selected()?.id || '')}`);
    }

    async function init(callback) {
        onChange = callback;
        element('calendarOpenBtn').addEventListener('click', openCalendar);
        element('calendarCloseBtn').addEventListener('click', closeCalendar);
        element('calendarManageBtn').addEventListener('click', () => showManagement(element('calendarPanel').hidden));
        element('calendarPrevBtn').addEventListener('click', () => { month = new Date(month.getFullYear(), month.getMonth() - 1, 1); renderMonth(); });
        element('calendarNextBtn').addEventListener('click', () => { month = new Date(month.getFullYear(), month.getMonth() + 1, 1); renderMonth(); });
        element('calendarTodayBtn').addEventListener('click', () => { month = new Date(); renderMonth(); });
        element('calendarUpload').addEventListener('submit', upload);
        element('calendarApproveBtn').addEventListener('click', approve);
        element('calendarAddBtn').addEventListener('click', () => {
            rows.push({ id: null, date: '', time: '', title: '', location: '', source: 'Manuell', review_required: true });
            dirty = true;
            renderRows();
        });
        element('plannedService').addEventListener('change', onChange);
        try {
            update(await requestJson('/api/calendar'), true);
        } catch (error) {
            renderRows();
            status('Kalender konnte nicht geladen werden: ' + error.message, true);
        }
    }

    return { init, refreshSelection, selected, suggestions, locations };
})();
