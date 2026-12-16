import pathlib
p = pathlib.Path('frontend/index.html')
src = p.read_text(encoding='utf-8')
changed = False

header = '''<header class="max-w-3xl mx-auto mb-2 flex items-center justify-between">
    <span class="font-bold text-slate-600 text-sm">⛪ FreeShow Planer</span>
    <button id="helpBtn" class="bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-bold py-2 px-4 rounded-lg shadow">❓ Hilfe</button>
</header>
'''

modal = '''<div id="helpModal" class="fixed inset-0 bg-black/50 hidden items-center justify-center z-50">
  <div class="bg-white rounded-xl shadow-2xl p-6 w-full max-w-lg mx-4">
    <h2 class="text-lg font-bold text-slate-700 mb-2">❓ Hilfe & Feedback</h2>
    <p class="text-sm text-slate-500 mb-3">Beschreibe dein Problem kurz – es wird automatisch ein Ticket auf GitHub erstellt.</p>
    <textarea id="helpText" rows="5" class="w-full border rounded-lg p-2 text-sm" placeholder="z.B. Beim Speichern erscheint Fehler XY ..."></textarea>
    <div id="helpContext" class="mt-2 text-xs text-slate-400"></div>
    <div id="helpStatus" class="mt-3 text-sm font-medium hidden p-2 rounded-lg"></div>
    <div class="flex justify-end gap-2 mt-4">
      <button onclick="closeHelp()" class="text-sm text-slate-600 px-3 py-2 rounded-lg hover:bg-slate-100">Abbrechen</button>
      <button onclick="submitHelp()" class="text-sm bg-indigo-600 text-white font-bold px-4 py-2 rounded-lg hover:bg-indigo-700">Ticket erstellen</button>
    </div>
  </div>
</div>
<script>
  const helpModal = document.getElementById('helpModal');
  document.getElementById('helpBtn').addEventListener('click', () => {
    helpModal.classList.remove('hidden'); helpModal.classList.add('flex');
    const sel = document.getElementById('templateSelect');
    const tpl = (sel && sel.selectedIndex > 0) ? sel.options[sel.selectedIndex].text : 'keine';
    document.getElementById('helpContext').innerText =
      'Auto-Info: Vorlage: ' + tpl + ' | Datum: ' + document.getElementById('serviceDate').value + ' | ' + navigator.userAgent;
  });
  function closeHelp(){ helpModal.classList.add('hidden'); helpModal.classList.remove('flex'); }
  async function submitHelp(){
    const st = document.getElementById('helpStatus');
    const text = document.getElementById('helpText').value.trim();
    if(!text){ st.className='mt-3 text-sm font-medium p-2 rounded-lg bg-red-100 text-red-800'; st.innerText='Bitte beschreibe dein Problem.'; st.classList.remove('hidden'); return; }
    st.className='mt-3 text-sm font-medium p-2 rounded-lg bg-blue-100 text-blue-800'; st.innerText='Sende ...'; st.classList.remove('hidden');
    const sel = document.getElementById('templateSelect');
    const tpl = (sel && sel.selectedIndex > 0) ? sel.options[sel.selectedIndex].text : 'keine';
    try{
      const res = await fetch('/api/help', {method:'POST', headers:{'Content-Type':'application/json'},
        body: JSON.stringify({description:text, context:{template:tpl, date:document.getElementById('serviceDate').value, ua:navigator.userAgent}})});
      const r = await res.json();
      if(r.status==='created'){ st.className='mt-3 text-sm font-medium p-2 rounded-lg bg-green-100 text-green-800'; st.innerText='✅ Ticket erstellt!'; setTimeout(closeHelp, 1200); }
      else if(r.status==='fallback'){ window.open(r.url,'_blank'); st.innerText='↗ GitHub öffnet sich im neuen Tab.'; setTimeout(closeHelp, 1000); }
      else { throw new Error(r.message || 'Unbekannter Fehler'); }
    }catch(e){ st.className='mt-3 text-sm font-medium p-2 rounded-lg bg-red-100 text-red-800'; st.innerText='❌ ' + e.message; }
  }
</script>
'''

if 'id="helpBtn"' not in src:
    anchor = '<div class="max-w-3xl mx-auto space-y-6">'
    src = src.replace(anchor, header + anchor, 1)
    src = src.replace('</body>', modal + '</body>', 1)
    changed = True

old1 = "buildService(templates[currentTemplateId].shows);\n        document.getElementById('saveBtn').disabled = false;"
new1 = "buildService((templates[currentTemplateId] && templates[currentTemplateId].shows) || []);\n        document.getElementById('saveBtn').disabled = currentStructure.length === 0;"
if old1 in src:
    src = src.replace(old1, new1, 1); changed = True

old2 = "buildService(templates[currentTemplateId].shows);\n        restoreSelections(sel);"
new2 = "buildService((templates[currentTemplateId] && templates[currentTemplateId].shows) || []);\n        restoreSelections(sel);"
if old2 in src:
    src = src.replace(old2, new2, 1); changed = True

old3 = "        const titleMode = getRadio('titleMode');\n        const abkMode = getRadio('abkMode');"
new3 = ("        if (!shows || shows.length === 0) {\n"
        "            container.innerHTML = '<p class=\"text-red-500 text-center py-8\">⚠️ Diese Vorlage hat keinen Ablauf. Bitte auf dem Server scripts/fix_templates.py ausführen.</p>';\n"
        "            currentStructure = [];\n"
        "            return;\n"
        "        }\n"
        "        const titleMode = getRadio('titleMode');\n"
        "        const abkMode = getRadio('abkMode');")
if old3 in src:
    src = src.replace(old3, new3, 1); changed = True

if changed:
    p.write_text(src, encoding='utf-8')
    print('frontend/index.html gepatcht')
else:
    print('nichts zu tun')
