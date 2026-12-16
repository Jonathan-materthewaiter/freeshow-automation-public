import pathlib

def run(path, items):
    p = pathlib.Path(path); src = p.read_text(encoding='utf-8'); changed = 0
    for it in items:
        if it['skip_if'] in src:
            print('  =', it['name'], '(schon vorhanden)'); continue
        hit = next((o for o in it['old'] if o in src), None)
        if hit is None:
            print('  !! NICHT GEFUNDEN:', it['name']); return False
        src = src.replace(hit, it['new'], 1); changed += 1; print('  +', it['name'])
    p.write_text(src, encoding='utf-8'); print(f'  -> {path}: {changed}'); return True

B = []
# Multi-User: zentrale Liste aus APP_USERS + optional Einzel-Account
B.append(dict(name='load_users()', skip_if='def load_users():',
    old=["def requires_auth(f):"],
    new="""def load_users():
    \"\"\"Accounts aus APP_USERS (user:pass,user:pass) + optional APP_USER/APP_PASSWORD.\"\"\"
    users = {}
    su = os.environ.get('APP_USER', '')
    sp = os.environ.get('APP_PASSWORD', os.environ.get('APP_PASS', ''))
    if su and sp:
        users[su] = sp
    for pair in os.environ.get('APP_USERS', '').split(','):
        pair = pair.strip()
        if not pair or ':' not in pair:
            continue
        u, p = pair.split(':', 1)
        u, p = u.strip(), p.strip()
        if u and p:
            users[u] = p
    return users

def requires_auth(f):"""))
B.append(dict(name='Login gegen Benutzerliste', skip_if='load_users().get(user)',
    old=["    ok = (user == os.environ.get('APP_USER', 'admin')) and (pw == os.environ.get('APP_PASSWORD', os.environ.get('APP_PASS', 'geheim')))"],
    new="    ok = bool(pw) and load_users().get(user) == pw"))
# APP_PASSWORD Fallback (falls Runde 7 nicht lief)
B.append(dict(name='APP_PASSWORD Fallback', skip_if="os.environ.get('APP_PASSWORD'",
    old=["os.environ.get('APP_PASS', 'geheim')"],
    new="os.environ.get('APP_PASSWORD', os.environ.get('APP_PASS', 'geheim'))"))
# /api/me (Header-Quelle)
B.append(dict(name='/api/me', skip_if='def api_me():',
    old=["@app.route('/api/songs')"],
    new="""@app.route('/api/me')
@requires_auth
def api_me():
    return jsonify({"user": session.get('user', '')})

@app.route('/api/songs')"""))
# Commit: Benutzer in Message + Autor
B.append(dict(name='save: user+template', skip_if="user = session.get('user', os.environ.get('APP_USER'",
    old=["    planned_shows = data.get('service_data', {}).get('shows', [])"],
    new="""    planned_shows = data.get('service_data', {}).get('shows', [])
    user = session.get('user', os.environ.get('APP_USER', 'unbekannt'))
    template = data.get('template') or data.get('service_data', {}).get('name', 'Gottesdienst')"""))
B.append(dict(name='Commit Message+Autor', skip_if='Gottesdienst gespeichert von',
    old=["        subprocess.run(['git', 'commit', '-m', f'Service {date_str}'], cwd=REPO_DIR, check=True, capture_output=True)"],
    new="""        commit_msg = f"Gottesdienst gespeichert von {user}: {template} / {date_str}"
        subprocess.run(['git', '-c', f'user.name={user}', '-c', f'user.email={user}@freeshow-planer.local',
                        'commit', '-m', commit_msg], cwd=REPO_DIR, check=True, capture_output=True)"""))

F = []
F.append(dict(name='Header Benutzername', skip_if='id="whoAmI"',
    old=["""<button id="logoutBtn" class="bg-slate-200 hover:bg-slate-300 text-slate-700 text-sm font-bold py-2 px-4 rounded-lg shadow">🚪 Abmelden</button>"""],
    new="""<button id="logoutBtn" class="bg-slate-200 hover:bg-slate-300 text-slate-700 text-sm font-bold py-2 px-4 rounded-lg shadow">🚪 Abmelden</button>
        <span id="whoAmI" class="text-sm text-slate-500 self-center font-medium"></span>"""))
F.append(dict(name='Header /api/me laden', skip_if="fetch('/api/me')",
    old=["    (async () => { await loadData(); await onDateChange(); })();"],
    new="""    (async () => { await loadData(); await onDateChange(); })();
    (async () => { try { const r = await fetch('/api/me'); const j = await r.json(); if (j.user) document.getElementById('whoAmI').innerText = 'Angemeldet als: ' + j.user; } catch (e) {} })();"""))
F.append(dict(name='Payload Vorlagenname', skip_if="template: (templates[currentTemplateId]",
    old=["            date: document.getElementById('serviceDate').value,"],
    new="""            date: document.getElementById('serviceDate').value,
            template: (templates[currentTemplateId] && templates[currentTemplateId].name) || 'Gottesdienst',"""))

ok1 = run('backend/server.py', B); ok2 = run('frontend/index.html', F)
print('FERTIG' if (ok1 and ok2) else 'FEHLER')
