import pathlib

def patch(path, pairs):
    p = pathlib.Path(path)
    src = p.read_text(encoding='utf-8')
    ok = True
    for old, new in pairs:
        if old not in src:
            print(f'  !! NICHT GEFUNDEN: {old[:70]!r}...')
            ok = False
            continue
        src = src.replace(old, new, 1)
    if ok:
        p.write_text(src, encoding='utf-8')
        print(f'  OK {path} gepatcht')
    else:
        print(f'  WARNUNG {path}: nichts geschrieben!')

pairs = []

# Zwei Repo-Ziele + neutrale Fehlermeldung
pairs.append((
"GITHUB_REPO_DEFAULT = 'Jonathan-materthewaiter/freeshow-automation'",
"""GITHUB_PRIVATE_REPO = os.environ.get('GITHUB_PRIVATE_REPO', os.environ.get('GITHUB_REPO', 'Jonathan-materthewaiter/freeshow-automation'))
GITHUB_PUBLIC_REPO = os.environ.get('GITHUB_PUBLIC_REPO', 'Jonathan-materthewaiter/freeshow-automation-public')
NEUTRAL_LOGIN_ERROR = 'Anmeldung fehlgeschlagen. Bitte versuchen Sie es später erneut.'"""
))

# github_post: Repo als Parameter
pairs.append((
"""def github_post(path, payload):
    \"\"\"POST zur GitHub REST API - Token bleibt serverseitig!\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return None
    repo = os.environ.get('GITHUB_REPO', GITHUB_REPO_DEFAULT)""",
"""def github_post(path, payload, repo=None):
    \"\"\"POST zur GitHub REST API - Token bleibt serverseitig!\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return None
    repo = repo or GITHUB_PRIVATE_REPO"""
))

# ensure_label: Repo als Parameter
pairs.append((
"""def ensure_label(name, color='d73a4a'):
    \"\"\"Legt das Label im Repo an, falls es fehlt (best effort).\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return
    repo = os.environ.get('GITHUB_REPO', GITHUB_REPO_DEFAULT)""",
"""def ensure_label(name, color='d73a4a', repo=None):
    \"\"\"Legt das Label im Repo an, falls es fehlt (best effort).\"\"\"
    token = os.environ.get('GITHUB_TOKEN', '')
    if not token:
        return
    repo = repo or GITHUB_PRIVATE_REPO"""
))

# Sicherheits-Issue -> PRIVATES Repo
pairs.append((
"""    ensure_label('Sicherheitsrisiko', 'd73a4a')
    status = github_post('/issues', {"title": title, "body": body, "labels": ["Sicherheitsrisiko"]})""",
"""    ensure_label('Sicherheitsrisiko', 'd73a4a', GITHUB_PRIVATE_REPO)
    status = github_post('/issues', {"title": title, "body": body, "labels": ["Sicherheitsrisiko"]}, GITHUB_PRIVATE_REPO)"""
))

# Laufende Sperre: Stufe 2 antwortet nur neutral (kein Countdown, kein Status)
pairs.append((
"""    if e['locked_until'] > now:
        return jsonify({"status": "locked",
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e['lock_level'],
                        "message": "Zugriff vorübergehend gesperrt."}), 423""",
"""    if e['locked_until'] > now:
        if e.get('lock_level', 1) >= 2:
            return jsonify({"status": "error", "message": NEUTRAL_LOGIN_ERROR}), 401
        return jsonify({"status": "locked",
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e['lock_level'],
                        "message": "Zugriff vorübergehend gesperrt."}), 423"""
))

# Ausloesen der 2. Sperre: still nach aussen, Issue im Hintergrund
pairs.append((
"""        save_state(st)
        create_security_issue(ip, 2, username=user, password=pw,
                              ua=request.headers.get('User-Agent', ''))
        return jsonify({"status": "locked", "lock_level": 2,
                        "retry_after": LOCK2_SECONDS,
                        "message": "Zu viele Fehlversuche. Temporäre Sperre aktiv."}), 423""",
"""        save_state(st)
        create_security_issue(ip, 2, username=user, password=pw,
                              ua=request.headers.get('User-Agent', ''))
        return jsonify({"status": "error", "message": NEUTRAL_LOGIN_ERROR}), 401"""
))

# /login/status: Stufe 2 verraet sich nicht
pairs.append((
"""    if e.get('locked_until', 0) > now:
        return jsonify({"locked": True,
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e.get('lock_level', 1)})
    return jsonify({"locked": False})""",
"""    if e.get('locked_until', 0) > now and e.get('lock_level', 1) < 2:
        return jsonify({"locked": True,
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": 1})
    return jsonify({"locked": False})"""
))

# Hilfe-Ticket -> OEFFENTLICHES Repo
pairs.append((
"    repo = os.environ.get('GITHUB_REPO', GITHUB_REPO_DEFAULT)",
"    repo = GITHUB_PUBLIC_REPO"
))
pairs.append((
"""    ensure_label('help', '0075ca')
    status = github_post('/issues', {"title": title, "body": body, "labels": ["help"]})""",
"""    ensure_label('help', '0075ca', GITHUB_PUBLIC_REPO)
    status = github_post('/issues', {"title": title, "body": body, "labels": ["help"]}, GITHUB_PUBLIC_REPO)"""
))

patch('backend/server.py', pairs)
