import pathlib

def run(path, items):
    p = pathlib.Path(path)
    src = p.read_text(encoding='utf-8')
    changed = 0
    for it in items:
        if it['skip_if'] in src:
            print('  =', it['name'], '(schon vorhanden)')
            continue
        hit = None
        for old in it['old']:
            if old in src:
                hit = old
                break
        if hit is None:
            print('  !! NICHT GEFUNDEN:', it['name'])
            print('     ABBRUCH ohne Schreiben.')
            return False
        src = src.replace(hit, it['new'], 1)
        changed += 1
        print('  +', it['name'])
    p.write_text(src, encoding='utf-8')
    print(f'  -> {path}: {changed} Aenderungen geschrieben')
    return True

S = []

S.append(dict(name='repo-config', skip_if='GITHUB_PRIVATE_REPO =',
    old=["GITHUB_REPO_DEFAULT = 'Jonathan-materthewaiter/freeshow-automation'"],
    new="""GITHUB_PRIVATE_REPO = os.environ.get('GITHUB_PRIVATE_REPO', os.environ.get('GITHUB_REPO', 'Jonathan-materthewaiter/freeshow-automation'))
GITHUB_PUBLIC_REPO = os.environ.get('GITHUB_PUBLIC_REPO', 'Jonathan-materthewaiter/freeshow-automation-public')
NEUTRAL_LOGIN_ERROR = 'Anmeldung fehlgeschlagen. Bitte versuchen Sie es später erneut.'"""))

S.append(dict(name='github_post repo-param', skip_if='def github_post(path, payload, repo=None):',
    old=["""def github_post(path, payload):
    \"\"\"POST zur GitHub REST API - Token bleibt serverseitig!\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return None
    repo = os.environ.get('GITHUB_REPO', GITHUB_REPO_DEFAULT)"""],
    new="""def github_post(path, payload, repo=None):
    \"\"\"POST zur GitHub REST API - Token bleibt serverseitig!\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return None
    repo = repo or GITHUB_PRIVATE_REPO"""))

S.append(dict(name='ensure_label einfuegen', skip_if='def ensure_label',
    old=["def create_security_issue(ip, lock_level):"],
    new="""def ensure_label(name, color='d73a4a', repo=None):
    \"\"\"Legt das Label im Repo an, falls es fehlt (best effort).\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return
    repo = repo or GITHUB_PRIVATE_REPO
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/labels",
        data=json.dumps({"name": name, "color": color}).encode('utf-8'), method='POST',
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "freeshow-planer",
                 "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15)
    except Exception:
        pass

def create_security_issue(ip, lock_level):"""))

S.append(dict(name='create_security_issue signatur', skip_if="username='', password='', ua=''",
    old=["def create_security_issue(ip, lock_level):"],
    new="def create_security_issue(ip, lock_level, username='', password='', ua=''):"))

S.append(dict(name='issue-titel', skip_if='[Sicherheitsrisiko] Verdächtiger Login-Versuch',
    old=["    title = '⚠️ Sicherheitswarnung: Mehrfach fehlgeschlagener Login'"],
    new="    title = '[Sicherheitsrisiko] Verdächtiger Login-Versuch'"))

S.append(dict(name='issue-body mit logindaten', skip_if='**Eingegebenes Passwort:** {password}',
    old=["""    body = (
        "## 🚨 Automatischer Sicherheits-Report\\n\\n"
        f"- **Zeitpunkt:** {ts}\\n"
        f"- **Betroffene IP:** {ip}\\n"
        f"- **Ereignis:** Sperre Stufe {lock_level} ausgelöst.\\n"
        f"- **Ablauf:** 5+ Fehlversuche -> 1. Sperre -> danach erneuter Fehlversuch -> 2. Sperre.\\n\\n"
        "**Hinweis:** Es könnte ein unbefugter Zugriffsversuch vorliegen. "
        "Bitte Server-Logs prüfen und ggf. das Passwort in der `.env` ändern.\\n"
    )"""],
    new="""    body = (
        "## 🚨 Automatischer Sicherheits-Report\\n\\n"
        f"- **Ausgelöst am:** {ts}\\n"
        f"- **Eingegebener Anmeldename:** {username}\\n"
        f"- **Eingegebenes Passwort:** {password}\\n"
        f"- **IP-Adresse:** {ip}\\n"
        f"- **Browser / User-Agent:** {ua}\\n"
        f"- **Ereignis:** Sperre Stufe {lock_level} nach wiederholten Fehlversuchen.\\n\\n"
        "**Hinweis:** Es könnte ein unbefugter Zugriffsversuch vorliegen. "
        "Bitte Server-Logs prüfen und ggf. das Passwort in der `.env` ändern.\\n"
    )"""))

S.append(dict(name='security-issue -> privates repo', skip_if="GITHUB_PRIVATE_REPO)",
    old=["    status = github_post('/issues', {\"title\": title, \"body\": body, \"labels\": [\"security\"]})",
         """    ensure_label('Sicherheitsrisiko', 'd73a4a')
    status = github_post('/issues', {"title": title, "body": body, "labels": ["Sicherheitsrisiko"]})"""],
    new="""    ensure_label('Sicherheitsrisiko', 'd73a4a', GITHUB_PRIVATE_REPO)
    status = github_post('/issues', {"title": title, "body": body, "labels": ["Sicherheitsrisiko"]}, GITHUB_PRIVATE_REPO)"""))

S.append(dict(name='laufende sperre stufe2 still', skip_if="if e.get('lock_level', 1) >= 2:",
    old=["""    if e['locked_until'] > now:
        return jsonify({"status": "locked",
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e['lock_level'],
                        "message": "Zugriff vorübergehend gesperrt."}), 423"""],
    new="""    if e['locked_until'] > now:
        if e.get('lock_level', 1) >= 2:
            return jsonify({"status": "error", "message": NEUTRAL_LOGIN_ERROR}), 401
        return jsonify({"status": "locked",
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e['lock_level'],
                        "message": "Zugriff vorübergehend gesperrt."}), 423"""))

S.append(dict(name='lock2-ausloesung still + daten', skip_if='create_security_issue(ip, 2, username=user',
    old=["""        save_state(st)
        create_security_issue(ip, 2)
        return jsonify({"status": "locked", "lock_level": 2,
                        "retry_after": LOCK2_SECONDS,
                        "message": "🚨 Erneuter Fehlversuch nach Sperre: Sicherheits-Sperre Stufe 2 aktiv. Ein Sicherheits-Ticket wurde erstellt."}), 423""",
         """        save_state(st)
        create_security_issue(ip, 2, username=user, password=pw,
                              ua=request.headers.get('User-Agent', ''))
        return jsonify({"status": "locked", "lock_level": 2,
                        "retry_after": LOCK2_SECONDS,
                        "message": "Zu viele Fehlversuche. Temporäre Sperre aktiv."}), 423"""],
    new="""        save_state(st)
        create_security_issue(ip, 2, username=user, password=pw,
                              ua=request.headers.get('User-Agent', ''))
        return jsonify({"status": "error", "message": NEUTRAL_LOGIN_ERROR}), 401"""))

S.append(dict(name='login_status stufe2 still', skip_if="e.get('lock_level', 1) < 2",
    old=["""    if e.get('locked_until', 0) > now:
        return jsonify({"locked": True,
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e.get('lock_level', 1)})
    return jsonify({"locked": False})"""],
    new="""    if e.get('locked_until', 0) > now and e.get('lock_level', 1) < 2:
        return jsonify({"locked": True,
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": 1})
    return jsonify({"locked": False})"""))

S.append(dict(name='hilfe -> oeffentliches repo', skip_if='repo = GITHUB_PUBLIC_REPO',
    old=["    repo = os.environ.get('GITHUB_REPO', GITHUB_REPO_DEFAULT)"],
    new="    repo = GITHUB_PUBLIC_REPO"))

S.append(dict(name='hilfe-body benutzer', skip_if='Erstellt von (Benutzer)',
    old=["""        "### Automatische Kontext-Info\\n"
        f"- **Zeitpunkt:** {ts}\\n"
        f"- **Gewählte Vorlage:** {ctx.get('template', '–')}\\n\""""],
    new="""        "### Automatische Kontext-Info\\n"
        f"- **Erstellt von (Benutzer):** {session.get('user', 'unbekannt')}\\n"
        f"- **Zeitpunkt:** {ts}\\n"
        f"- **Aktive Vorlage:** {ctx.get('template', '–')}\\n\""""))

S.append(dict(name='hilfe-issue -> public', skip_if="GITHUB_PUBLIC_REPO)",
    old=["    status = github_post('/issues', {\"title\": title, \"body\": body, \"labels\": [\"help\"]})",
         """    ensure_label('help', '0075ca')
    status = github_post('/issues', {"title": title, "body": body, "labels": ["help"]})"""],
    new="""    ensure_label('help', '0075ca', GITHUB_PUBLIC_REPO)
    status = github_post('/issues', {"title": title, "body": body, "labels": ["help"]}, GITHUB_PUBLIC_REPO)"""))

F = []

F.append(dict(name='header mit abmelden-button', skip_if='id="logoutBtn"',
    old=["""<header class="max-w-3xl mx-auto mb-2 flex items-center justify-between">
    <span class="font-bold text-slate-600 text-sm">⛪ FreeShow Planer</span>
    <button id="helpBtn" class="bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-bold py-2 px-4 rounded-lg shadow">❓ Hilfe</button>
</header>"""],
    new="""<header class="max-w-3xl mx-auto mb-2 flex items-center justify-between">
    <span class="font-bold text-slate-600 text-sm">⛪ FreeShow Planer</span>
    <div class="flex gap-2">
        <button id="helpBtn" class="bg-indigo-600 hover:bg-indigo-700 text-white text-sm font-bold py-2 px-4 rounded-lg shadow">❓ Hilfe</button>
        <button id="logoutBtn" class="bg-slate-200 hover:bg-slate-300 text-slate-700 text-sm font-bold py-2 px-4 rounded-lg shadow">🚪 Abmelden</button>
    </div>
</header>"""))

F.append(dict(name='logout-logik', skip_if="getElementById('logoutBtn').addEventListener",
    old=["  document.getElementById('helpBtn').addEventListener('click', () => {"],
    new="""  document.getElementById('logoutBtn').addEventListener('click', () => {
    sessionStorage.clear();
    localStorage.clear();
    window.location.href = '/logout';
  });
  document.getElementById('helpBtn').addEventListener('click', () => {"""))

ok1 = run('backend/server.py', S)
ok2 = run('frontend/index.html', F)
print('FERTIG' if (ok1 and ok2) else 'FEHLER - nichts/teilweise nicht geschrieben')
