(() => {
    const el = id => document.getElementById(id);
    let definitions = new Map(), songs = [], blocks = [], history = [];
    let dragging = null;
    const maxBlocks = 60;
    const clone = value => JSON.parse(JSON.stringify(value));

    function newId() {
        return Array.from(crypto.getRandomValues(new Uint8Array(12)), byte => byte.toString(16).padStart(2, '0')).join('');
    }

    function status(message) { el('builderStatus').textContent = message || ''; }
    function remember() {
        history.push(clone(blocks));
        if (history.length > 30) history.shift();
        el('builderUndo').disabled = false;
    }
    function add(kind) {
        if (blocks.length >= maxBlocks) { status('Maximal 60 Bausteine möglich.'); return; }
        remember();
        const block = { id: newId(), kind };
        if (kind === 'custom') block.label = 'Freier Abschnitt';
        if (kind === 'show') block.show_id = '';
        blocks.push(block);
        render();
    }
    function move(from, to) {
        if (from === to || from < 0 || to < 0 || to >= blocks.length) return;
        remember();
        const [block] = blocks.splice(from, 1);
        blocks.splice(to, 0, block);
        render();
    }
    function makeButton(text, label, action, className = '') {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `icon-button ${className}`;
        button.textContent = text;
        button.setAttribute('aria-label', label);
        if (action) button.addEventListener('click', action);
        return button;
    }

    function clearDrag() {
        document.querySelectorAll('.flow-card').forEach(card => card.classList.remove('dragging', 'drop-target'));
        dragging = null;
    }
    function beginDrag(event, block, card) {
        if (event.button !== 0 && event.pointerType !== 'touch') return;
        event.preventDefault();
        dragging = { id: block.id, pointer: event.pointerId };
        card.classList.add('dragging');
        if (event.currentTarget.setPointerCapture) event.currentTarget.setPointerCapture(event.pointerId);
    }
    function dragTarget(event) {
        return document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-block-id]');
    }
    document.addEventListener('pointermove', event => {
        if (!dragging || event.pointerId !== dragging.pointer) return;
        document.querySelectorAll('.drop-target').forEach(card => card.classList.remove('drop-target'));
        dragTarget(event)?.classList.add('drop-target');
        if (event.clientY < 60) window.scrollBy(0, -25);
        else if (event.clientY > window.innerHeight - 60) window.scrollBy(0, 25);
    });
    document.addEventListener('pointerup', event => {
        if (!dragging || event.pointerId !== dragging.pointer) return;
        const target = dragTarget(event);
        const from = blocks.findIndex(block => block.id === dragging.id);
        const to = blocks.findIndex(block => block.id === target?.dataset.blockId);
        clearDrag();
        move(from, to);
    });
    document.addEventListener('pointercancel', clearDrag);

    function renderLibrary() {
        el('blockLibrary').replaceChildren();
        for (const definition of definitions.values()) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'library-block';
            button.dataset.kind = definition.kind;
            button.style.setProperty('--block-color', definition.color);
            button.textContent = `＋ ${definition.label}`;
            button.addEventListener('click', () => add(definition.kind));
            el('blockLibrary').append(button);
        }
    }
    function render() {
        const flow = el('builderFlow');
        flow.replaceChildren();
        blocks.forEach((block, index) => {
            const definition = definitions.get(block.kind);
            if (!definition) return;
            const card = document.createElement('li');
            card.className = 'flow-card';
            card.dataset.blockId = block.id;
            card.style.setProperty('--block-color', definition.color);
            const number = document.createElement('span');
            number.className = 'block-number'; number.textContent = `${index + 1}.`;
            const content = document.createElement('div');
            const title = document.createElement('div'); title.className = 'block-name'; title.textContent = definition.label;
            const preview = document.createElement('div'); preview.className = 'block-preview';
            preview.textContent = definition.shows.map(item => {
                if (item.type === 'show_placeholder') return item.default_show ? (songs.find(song => song.id === item.default_show)?.title || 'Vorlagenfolie') : 'Auswahl im Planer';
                if (item.type === 'section') return '';
                if (item.type === 'title' || item.type === 'announcements') return 'Automatisch oder manuell im Planer';
                return songs.find(song => song.id === item.id)?.title || 'Feste Show';
            }).filter(Boolean).join(' · ');
            content.append(title);
            if (preview.textContent) content.append(preview);
            if (block.kind === 'custom') {
                const input = document.createElement('input'); input.type = 'text'; input.maxLength = 100;
                input.value = block.label || ''; input.setAttribute('aria-label', `Name Abschnitt ${index + 1}`);
                let editing = false;
                input.addEventListener('blur', () => { editing = false; });
                input.addEventListener('input', () => {
                    if (block.label === input.value) return;
                    if (!editing) { remember(); editing = true; }
                    block.label = input.value;
                });
                content.append(input);
            }
            if (block.kind === 'show') {
                const select = document.createElement('select'); select.setAttribute('aria-label', `Show ${index + 1} auswählen`);
                select.add(new Option('– Show auswählen –', ''));
                for (const song of songs) select.add(new Option(song.title, song.id));
                select.value = block.show_id || '';
                select.addEventListener('change', () => {
                    if (block.show_id === select.value) return;
                    remember();
                    block.show_id = select.value;
                });
                content.append(select);
            }
            const controls = document.createElement('div'); controls.className = 'block-controls';
            const handle = makeButton('⠿', `${definition.label} ziehen`, null, 'handle');
            handle.addEventListener('pointerdown', event => beginDrag(event, block, card));
            const up = makeButton('↑', `${definition.label} nach oben`, () => move(index, index - 1)); up.disabled = index === 0;
            const down = makeButton('↓', `${definition.label} nach unten`, () => move(index, index + 1)); down.disabled = index === blocks.length - 1;
            const remove = makeButton('×', `${definition.label} entfernen`, () => { remember(); blocks.splice(index, 1); render(); }, 'remove');
            controls.append(handle, up, down, remove);
            card.append(number, content, controls);
            flow.append(card);
        });
        el('builderEmpty').hidden = !!blocks.length;
        el('builderUndo').disabled = !history.length;
        el('builderApply').disabled = !blocks.length;
        status('');
    }

    async function apply() {
        el('builderApply').disabled = true;
        el('builderUndo').disabled = true;
        const appliedBlocks = clone(blocks);
        const appliedHistory = clone(history);
        try {
            const response = await fetch('/api/baukasten/compile', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocks: appliedBlocks }) });
            const result = await response.json();
            if (!response.ok) throw new Error(result.message || 'Ablauf konnte nicht übernommen werden.');
            const previous = builderSession.read('builder');
            const retainedIds = new Set([...appliedBlocks, ...appliedHistory.flat()].map(block => block.id));
            // A removed block can be restored by Undo after returning to the builder.
            // Keep its selection while the corresponding block is still in the undo history.
            const selections = Object.fromEntries(Object.entries(previous?.selections || {}).filter(([key]) => retainedIds.has(key.slice(0, key.lastIndexOf('_')))));
            builderSession.write('builder', { blocks: appliedBlocks, selections, history: appliedHistory });
            builderSession.write('planner', { ...(builderSession.read('planner') || {}), templateId: builderSession.customId });
            window.location.assign('/');
        } catch (error) {
            status(error.message);
            el('builderApply').disabled = false;
            el('builderUndo').disabled = !history.length;
        }
    }

    el('builderCancel').addEventListener('click', () => window.location.assign('/'));
    el('builderApply').addEventListener('click', apply);
    el('builderUndo').addEventListener('click', () => {
        if (history.length) {
            blocks = history.pop();
            render();
            status('Letzte Änderung rückgängig gemacht.');
        }
    });

    (async () => {
        try {
            const response = await fetch('/api/baukasten/catalog');
            if (!response.ok) throw new Error('Bausteine konnten nicht geladen werden.');
            const data = await response.json();
            definitions = new Map(data.blocks.map(block => [block.kind, block]));
            songs = data.songs;
            const previous = builderSession.read('builder');
            blocks = Array.isArray(previous?.blocks) ? clone(previous.blocks) : [{ id: newId(), kind: 'title' }, { id: newId(), kind: 'intro' }];
            history = Array.isArray(previous?.history) ? clone(previous.history.filter(Array.isArray).slice(-30)) : [];
            renderLibrary(); render();
        } catch (error) { status(error.message); }
    })();
})();
