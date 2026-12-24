from flask import Flask, jsonify, request, send_from_directory, session, redirect
import json
import os
import subprocess
import time
import random
import string
import urllib.request
import urllib.parse
from datetime import datetime
from functools import wraps
from dotenv import load_dotenv
from backend.church_calendar import get_church_year_name, next_sunday, get_church_year_for_date
from backend.pdf_calendar import MAX_PDF_BYTES
from backend.service_calendar import CalendarError, CalendarStore, next_events
from backend.announcement_layout import paginate_lines
from backend import beta_publisher
from backend.export_history import generated_name
from backend.service_builder import BuilderError, catalog, compile_blocks, resolve_blocks, standard_sections, validate_generation

load_dotenv()

app = Flask(__name__, static_folder='../frontend', static_url_path='')
app.secret_key = os.environ.get('SECRET_KEY', 'bitte-aendern-dev-secret')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['MAX_CONTENT_LENGTH'] = MAX_PDF_BYTES + 512 * 1024

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BETA_MODE = os.environ.get('FREESHOW_BETA', '0') == '1'
DATA_DIR = os.environ.get('FREESHOW_DATA_DIR', os.path.join(REPO_DIR, 'data'))
SONGS_FILE = os.path.join(DATA_DIR, 'songs.json')
PROJECTS_FILE = os.path.join(DATA_DIR, 'projects.json')
SERVICES_DIR = os.path.join(REPO_DIR, 'services')
CALENDAR_DIR = os.environ.get('FREESHOW_CALENDAR_DIR', os.path.join(SERVICES_DIR, 'calendar'))
calendar_store = CalendarStore(CALENDAR_DIR)
LOGIN_STATE = os.path.join(REPO_DIR, '.login_state.json')
SECURITY_LOG = os.path.join(REPO_DIR, 'security.log')
GITHUB_PRIVATE_REPO = os.environ.get('GITHUB_PRIVATE_REPO', os.environ.get('GITHUB_REPO', 'DEIN-USER/dein-privates-repo'))
GITHUB_PUBLIC_REPO = os.environ.get('GITHUB_PUBLIC_REPO', 'Jonathan-materthewaiter/freeshow-automation-public')
NEUTRAL_LOGIN_ERROR = 'Anmeldung fehlgeschlagen. Bitte versuchen Sie es später erneut.'

MAX_FAILS = 5
LOCK1_SECONDS = 600
LOCK2_SECONDS = 3600
ISSUE_COOLDOWN = 86400

LOCATION_PREP = {
    "Martin-Luther Haus": "im",
    "Mathegottesdienst": "im",
    "Kloster-Kirche": "in der",
    "Neuhof": "in",
    "Netze": "in",
    "Graste": "in",
    "Graster Kirche": "in der",
    "Kapelle Netze": "in der",
    "Martin Luther Haus Lamspringe": "im",
    "Auferstehungskirche Neuhof": "in der",
    "Oberschule Lamspringe": "in der",
}

def gen_id(length=11):
    return ''.join(random.choices(string.hexdigits.lower(), k=length))

def gen_uuid():
    return f"{gen_id(8)}-{gen_id(4)}-{gen_id(4)}-{gen_id(4)}-{gen_id(12)}"

# ---------- Login-State & Brute-Force-Schutz ----------
def load_state():
    try:
        with open(LOGIN_STATE, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

def save_state(st):
    with open(LOGIN_STATE, 'w', encoding='utf-8') as f:
        json.dump(st, f, indent=2)

def github_post(path, payload, repo=None):
    """POST zur GitHub REST API - Token bleibt serverseitig!"""
    token = os.environ.get('GITHUB_TOKEN', '')
    if BETA_MODE or not token:
        return None
    repo = repo or GITHUB_PRIVATE_REPO
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}{path}",
        data=json.dumps(payload).encode('utf-8'), method='POST',
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json",
                 "User-Agent": "freeshow-planer",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status
    except Exception as ex:
        with open(SECURITY_LOG, 'a', encoding='utf-8') as f:
            f.write(f"{datetime.now():%d.%m.%Y %H:%M:%S} GitHub-API-Fehler: {ex}\n")
        return None

def ensure_label(name, color='d73a4a', repo=None):
    """Legt das Label im Repo an, falls es fehlt (best effort)."""
    token = os.environ.get('GITHUB_TOKEN', '')
    if BETA_MODE or not token:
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

def create_security_issue(ip, lock_level, username='', password='', ua=''):
    now = time.time()
    ts = datetime.now().strftime('%d.%m.%Y %H:%M:%S')
    st = load_state()
    e = st.setdefault(ip, {})
    if now - e.get('last_issue', 0) < ISSUE_COOLDOWN:
        return
    e['last_issue'] = now
    save_state(st)
    title = '[Sicherheitsrisiko] Verdächtiger Login-Versuch'
    body = (
        "## 🚨 Automatischer Sicherheits-Report\n\n"
        f"- **Ausgelöst am:** {ts}\n"
        f"- **Eingegebener Anmeldename:** {username}\n"
        f"- **Eingegebenes Passwort:** {password}\n"
        f"- **IP-Adresse:** {ip}\n"
        f"- **Browser / User-Agent:** {ua}\n"
        f"- **Ereignis:** Sperre Stufe {lock_level} nach wiederholten Fehlversuchen.\n\n"
        "**Hinweis:** Es könnte ein unbefugter Zugriffsversuch vorliegen. "
        "Bitte Server-Logs prüfen und ggf. das Passwort in der `.env` ändern.\n"
    )
    ensure_label('Sicherheitsrisiko', 'd73a4a', GITHUB_PRIVATE_REPO)
    status = github_post('/issues', {"title": title, "body": body, "labels": ["Sicherheitsrisiko"]}, GITHUB_PRIVATE_REPO)
    if status is None:
        with open(SECURITY_LOG, 'a', encoding='utf-8') as f:
            f.write(f"{ts} LOCK{lock_level} ip={ip} (Issue nicht erstellt: kein Token oder API-Fehler)\n")

def load_users():
    """Accounts aus APP_USERS (user:pass,user:pass) + optional APP_USER/APP_PASSWORD."""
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

def requires_auth(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            if request.path.startswith('/api/'):
                return jsonify({"status": "error", "message": "Nicht angemeldet"}), 401
            return redirect('/login')
        return f(*args, **kwargs)
    return decorated

# ---------- Login-Routen ----------
@app.route('/login', methods=['GET'])
def login_page():
    return send_from_directory(app.static_folder, 'login.html')

@app.route('/index.html')
@requires_auth
def index_html():
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect('/login')

@app.route('/login/status')
def login_status():
    st = load_state()
    e = st.get(request.remote_addr or 'unknown', {})
    now = time.time()
    if e.get('locked_until', 0) > now and e.get('lock_level', 1) < 2:
        return jsonify({"locked": True,
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": 1})
    return jsonify({"locked": False})

@app.route('/login', methods=['POST'])
def login_post():
    data = request.get_json(silent=True) or {}
    user = data.get('user', '')
    pw = data.get('pass', '')
    ip = request.remote_addr or 'unknown'
    now = time.time()
    st = load_state()
    e = st.setdefault(ip, {"fails": 0, "lock_level": 0, "locked_until": 0, "last_issue": 0})

    if e['locked_until'] > now:
        if e.get('lock_level', 1) >= 2:
            return jsonify({"status": "error", "message": NEUTRAL_LOGIN_ERROR}), 401
        return jsonify({"status": "locked",
                        "retry_after": int(e['locked_until'] - now),
                        "lock_level": e['lock_level'],
                        "message": "Zugriff vorübergehend gesperrt."}), 423

    ok = bool(pw) and load_users().get(user) == pw
    if ok:
        st[ip] = {"fails": 0, "lock_level": 0, "locked_until": 0, "last_issue": e.get('last_issue', 0)}
        save_state(st)
        session['logged_in'] = True
        session['user'] = user
        return jsonify({"status": "success"})

    e['fails'] += 1
    if e['lock_level'] >= 1:
        e['lock_level'] = 2
        e['locked_until'] = now + LOCK2_SECONDS
        e['fails'] = 0
        save_state(st)
        create_security_issue(ip, 2, username=user, password=pw,
                              ua=request.headers.get('User-Agent', ''))
        return jsonify({"status": "error", "message": NEUTRAL_LOGIN_ERROR}), 401

    if e['fails'] >= MAX_FAILS:
        e['lock_level'] = 1
        e['locked_until'] = now + LOCK1_SECONDS
        e['fails'] = 0
        save_state(st)
        return jsonify({"status": "locked", "lock_level": 1,
                        "retry_after": LOCK1_SECONDS,
                        "message": "Zu viele Fehlversuche. Temporäre Sperre aktiv."}), 423

    save_state(st)
    return jsonify({"status": "error",
                    "remaining": MAX_FAILS - e['fails'],
                    "message": "Benutzer oder Passwort falsch."}), 401

@app.route('/')
@requires_auth
def index():
    return send_from_directory(app.static_folder, 'index.html')


@app.route('/baukasten')
@app.route('/baukasten.html')
@requires_auth
def builder_page():
    return send_from_directory(app.static_folder, 'baukasten.html')

# ---------- Show-Generatoren ----------
def build_title_show(title: str, subtitle: str):
    show_id = gen_uuid()
    slide_id = gen_id()
    layout_id = gen_id()
    return show_id, {
        "name": generated_name("Titelfolie", "", show_id),
        "private": False,
        "category": "964a17bfb50",
        "settings": {"activeLayout": layout_id, "template": None},
        "timestamps": {"created": int(time.time()*1000), "modified": int(time.time()*1000), "used": None},
        "quickAccess": {}, "meta": {},
        "slides": {
            slide_id: {
                "group": "Vers", "color": "#5825f5", "settings": {}, "notes": "", "globalGroup": "verse",
                "items": [
                    {"style": "top:26.27px;left:50.00px;height:138.73px;width:1820.00px;", "type": "text", "align": "", "auto": False,
                     "lines": [{"align": "", "text": [{"style": "font-family:'Trebuchet MS';font-size:150px;", "value": title}]}]},
                    {"style": "top:957.91px;left:180.00px;height:82.00px;width:1561.50px;", "type": "text", "align": "", "auto": False,
                     "lines": [{"align": "", "text": [{"style": "font-size: 50px;", "value": subtitle}]}]}
                ]
            }
        },
        "layouts": {layout_id: {"name": "Standard", "notes": "", "slides": [{"id": slide_id}]}},
        "media": {}
    }

def build_announcements_show(terms: list, header: str, service_date: str, service_time: str):
    show_id = gen_uuid()
    layout_id = gen_id()
    lines = []
    for t in terms:
        prep = LOCATION_PREP.get(t.get("location", ""), "in")
        text_parts = [
            {"style": "font-family:'Trebuchet MS';font-size:105px;color:#FF4136;", "value": t["date"]},
            {"style": "font-family:'Trebuchet MS';font-size:105px;", "value": f" {t['title']} um"},
            {"style": "font-family:'Trebuchet MS';font-size:105px;color:#FF4136;", "value": f" {t['time']} "},
            {"style": "font-family:'Trebuchet MS';font-size:105px;", "value": f"{prep} "},
            {"style": "font-family:'Trebuchet MS';font-size:105px;color:#0074D9;", "value": t["location"]}
        ]
        lines.append({"align": "", "text": text_parts})
    slides = {}
    layout_slides = []
    for page in paginate_lines(lines):
        slide_id = gen_id()
        slides[slide_id] = {
            "group": "Vers", "color": "#5825f5", "settings": {}, "notes": "", "globalGroup": "verse",
            "items": [
                {"style": "top:313.79px;left:50.00px;height:733.21px;width:1820.00px;", "type": "text", "align": "", "auto": False, "lines": page},
                {"style": "top:178.08px;left:50.00px;height:120.00px;width:1820.00px;", "type": "text", "align": "", "auto": False,
                 "lines": [{"align": "", "text": [{"style": "font-family:'Trebuchet MS';font-size:105px;", "value": header}]}]},
                {"style": "top:26.27px;left:50.00px;height:138.73px;width:1820.00px;", "type": "text", "align": "", "auto": False,
                 "lines": [{"align": "", "text": [{"style": "font-family:'Trebuchet MS';font-size:150px;text-decoration:underline;color:#FFDC00;", "value": "Abkündigungen"}]}]}
            ]
        }
        layout_slides.append({"id": slide_id})
    return show_id, {
        "name": generated_name("Abkündigungen", f"{service_date} {service_time}", show_id),
        "private": False, "category": "964a17bfb50",
        "settings": {"activeLayout": layout_id, "template": None},
        "timestamps": {"created": int(time.time()*1000), "modified": int(time.time()*1000), "used": None},
        "quickAccess": {}, "meta": {},
        "slides": slides,
        "layouts": {layout_id: {"name": "Standard", "notes": "", "slides": layout_slides}},
        "media": {}
    }

# ---------- Daten-Routen ----------
@app.route('/api/me')
@requires_auth
def api_me():
    return jsonify({"user": session.get('user', ''), "beta": BETA_MODE, "sync_ready": beta_publisher.configured("beta" if BETA_MODE else "production")})

@app.route('/api/songs')
@requires_auth
def get_songs():
    with open(SONGS_FILE, 'r', encoding='utf-8') as f:
        return jsonify(json.load(f))

@app.route('/api/templates')
@requires_auth
def get_templates():
    with open(PROJECTS_FILE, 'r', encoding='utf-8') as f:
        templates = json.load(f).get('projectTemplates', {})
    sections = standard_sections(templates)

    def film_section(name, color, optional=False):
        blocks = sections.get(name) or [
            {"type": "section", "name": name, "color": color},
            {"type": "show_placeholder", "name": "—"},
        ]
        if optional:
            return [dict(item, optional_group=name) for item in blocks]
        return blocks

    film_shows = [
        {"type": "title", "name": "Titelfolie", "color": "#FF4136"},
        {"type": "show_placeholder", "name": "Lied 1", "color": "#0074D9"},
        *film_section("Epistel", "#FF851B", optional=True),
        {"type": "show_placeholder", "name": "Lied 2", "color": "#0074D9"},
        *film_section("Evangelium", "#FF851B", optional=True),
        {"type": "section", "name": "Predigt", "color": "#85144b"},
        {"type": "show_placeholder", "name": "Lied 3", "color": "#0074D9"},
        {"type": "announcements", "name": "Abkündigungen", "color": "#2ECC40"},
        {"type": "show_placeholder", "name": "Lied 4", "color": "#0074D9"},
        *film_section("Vaterunser", "#FFDC00"),
    ]
    film_id = next((tid for tid, tpl in templates.items()
                    if tpl.get('name') == 'Filmgottesdienst'), 'filmgottesdienst')
    templates[film_id] = {
        **templates.get(film_id, {}),
        "name": "Filmgottesdienst",
        "shows": [dict(item, index=i) for i, item in enumerate(film_shows)],
    }
    return jsonify(templates)


def builder_data():
    with open(PROJECTS_FILE, encoding='utf-8') as file:
        definitions = catalog(json.load(file).get('projectTemplates', {}))
    with open(SONGS_FILE, encoding='utf-8') as file:
        songs = json.load(file)
    return definitions, songs


@app.route('/api/baukasten/catalog')
@requires_auth
def builder_catalog():
    definitions, songs = builder_data()
    return jsonify({'blocks': list(definitions.values()), 'songs': songs})


@app.route('/api/baukasten/compile', methods=['POST'])
@requires_auth
def builder_compile():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'message': 'Ungültiger Ablauf.'}), 400
    try:
        definitions, songs = builder_data()
        return jsonify({'shows': compile_blocks(data.get('blocks'), definitions, songs)})
    except BuilderError as exc:
        return jsonify({'message': str(exc)}), 400

@app.route('/api/church-year')
@requires_auth
def api_church_year():
    d = request.args.get('date')
    if not d:
        return jsonify({"error": "date fehlt"}), 400
    try:
        dt = datetime.strptime(d, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({"error": "Ungültiges Datum"}), 400
    title_name, title_date, next_name, next_date = get_church_year_for_date(dt)
    return jsonify({"date": d, "title_name": title_name, "title_date": title_date,
                    "next_sunday_name": next_name, "next_sunday": next_date})


# ---------- Öffentlicher PDF-Gottesdienstkalender ----------
@app.errorhandler(413)
def upload_too_large(_error):
    return jsonify({"status": "error", "message": "Datei oder Anfrage ist zu groß. PDF-Limit: 8 MiB."}), 413


@app.route('/api/calendar', methods=['GET'])
@requires_auth
def api_calendar():
    try:
        return jsonify(calendar_store.read())
    except (CalendarError, OSError):
        return jsonify({"status": "error", "message": "Kalender konnte nicht geladen werden."}), 500


@app.route('/api/calendar/import', methods=['POST'])
@requires_auth
def api_calendar_import():
    file = request.files.get('pdf')
    if file is None:
        return jsonify({"status": "error", "message": "Bitte eine PDF-Datei auswählen."}), 400
    try:
        year = int(request.form.get('start_year', ''))
    except ValueError:
        return jsonify({"status": "error", "message": "Bitte das Jahr der ersten Datumszeile angeben."}), 400
    try:
        job = calendar_store.start_import(file.stream, file.filename or '', year)
        return jsonify(job), 202
    except CalendarError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except OSError:
        return jsonify({"status": "error", "message": "PDF konnte nicht lokal gespeichert werden."}), 500


@app.route('/api/calendar/approve', methods=['POST'])
@requires_auth
def api_calendar_approve():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Ungültige Terminliste."}), 400
    try:
        return jsonify(calendar_store.approve(data.get('revision'), data.get('events'), data.get('confirmed')))
    except CalendarError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except OSError:
        return jsonify({"status": "error", "message": "Kalender konnte nicht gespeichert werden."}), 500


@app.route('/api/calendar/next', methods=['GET'])
@requires_auth
def api_calendar_next():
    try:
        return jsonify(next_events(calendar_store.read()['confirmed'], request.args.get('event_id')))
    except (CalendarError, OSError):
        return jsonify({"status": "error", "message": "Kalender konnte nicht geladen werden."}), 500

# ---------- Hilfe-Ticket ----------
@app.route('/api/help', methods=['POST'])
@requires_auth
def api_help():
    data = request.get_json(silent=True) or {}
    desc = (data.get('description') or '').strip()
    ctx = data.get('context', {})
    if not desc:
        return jsonify({"status": "error", "message": "Beschreibung fehlt"}), 400
    repo = GITHUB_PUBLIC_REPO
    ts = datetime.now().strftime('%d.%m.%Y %H:%M:%S')
    title = f"🛟 Hilfe: {desc.splitlines()[0][:80]}"
    body = (
        "## Hilfe-Anfrage aus dem Gottesdienst-Planer\n\n"
        f"{desc}\n\n"
        "### Automatische Kontext-Info\n"
        f"- **Erstellt von (Benutzer):** {session.get('user', 'unbekannt')}\n"
        f"- **Zeitpunkt:** {ts}\n"
        f"- **Aktive Vorlage:** {ctx.get('template', '–')}\n"
        f"- **Gottesdienst-Datum:** {ctx.get('date', '–')}\n"
        f"- **Browser:** {ctx.get('ua', '–')}\n"
    )
    ensure_label('help', '0075ca', GITHUB_PUBLIC_REPO)
    status = github_post('/issues', {"title": title, "body": body, "labels": ["help"]}, GITHUB_PUBLIC_REPO)
    if status:
        return jsonify({"status": "created", "url": f"https://github.com/{repo}/issues"})
    url = f"https://github.com/{repo}/issues/new?" + urllib.parse.urlencode({"title": title, "body": body})
    return jsonify({"status": "fallback", "url": url})

# ---------- Speichern ----------
@app.route('/api/save', methods=['POST'])
@requires_auth
def save_service():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'status': 'error', 'message': 'Ungültige Gottesdienstdaten.'}), 400
    date_str = data.get('date', datetime.now().strftime('%Y-%m-%d'))
    if not isinstance(date_str, str):
        return jsonify({'status': 'error', 'message': 'Ungültiges Gottesdienstdatum.'}), 400
    safe_date = date_str.replace(' ', '_')
    service_data = data.get('service_data', {})
    if not isinstance(service_data, dict):
        return jsonify({'status': 'error', 'message': 'Ungültiger Gottesdienstablauf.'}), 400
    planned_shows = service_data.get('shows', [])
    user = session.get('user', os.environ.get('APP_USER', 'unbekannt'))
    template = data.get('template') or service_data.get('name', 'Gottesdienst')
    title_info = data.get('title', {})
    announcements = data.get('announcements', {})
    custom = 'builder' in data
    if custom:
        try:
            if not isinstance(data['builder'], dict) or not isinstance(title_info, dict) or not isinstance(announcements, dict):
                raise BuilderError('Ungültiger Baukasten-Entwurf.')
            if not isinstance(date_str, str) or datetime.strptime(date_str, '%Y-%m-%d').date().isoformat() != date_str:
                raise BuilderError('Ungültiges Gottesdienstdatum.')
            if title_info.get('mode') not in ('auto', 'manual', 'none') or announcements.get('mode') not in ('auto', 'manual', 'none'):
                raise BuilderError('Ungültiger Folienmodus.')
            definitions, songs = builder_data()
            compiled = compile_blocks(data['builder'].get('blocks'), definitions, songs)
            planned_shows = resolve_blocks(compiled, data['builder'].get('selections', {}), songs, title_info['mode'], announcements['mode'])
            validate_generation(planned_shows, title_info, announcements)
            template = 'Sondergottesdienst'
        except (BuilderError, ValueError) as exc:
            return jsonify({'status': 'error', 'message': str(exc)}), 400

    extra_shows = {}
    final_shows_array = []
    title_id = None
    abk_id = None

    # The first announced event belongs to a different service.
    context = date_str
    service_time = ''
    if data.get('service_event_id') and not data.get('publish_event_id'):
        try:
            calendar = calendar_store.read()['confirmed']
            events = calendar['events'] if calendar else []
            event = next((e for e in events if e['id'] == data['service_event_id'] and e['date'] == date_str), None)
            if event:
                service_time = event['time']
                context = f"{date_str} {service_time} {event['location']}"
        except (CalendarError, OSError):
            pass  # Manual exports still have a date and a unique generated ID.

    if (not custom or any(item.get('type') == 'title' for item in planned_shows)) and title_info.get('mode') != 'none' and title_info.get('title'):
        sid, sobj = build_title_show(title_info['title'], title_info.get('subtitle', ''))
        sobj['name'] = generated_name('Titelfolie', context, sid)
        extra_shows[sid] = sobj
        title_id = sid

    if (not custom or any(item.get('type') == 'announcements' for item in planned_shows)) and announcements.get('mode') != 'none' and announcements.get('terms'):
        terms = announcements['terms']
        header = "Nächster Gottesdienst" if len(terms) == 1 else "Nächste Gottesdienste"
        sid, sobj = build_announcements_show(terms, header, date_str, service_time)
        sobj['name'] = generated_name('Abkündigungen', context, sid)
        extra_shows[sid] = sobj
        abk_id = sid

    last_section_name = ""
    title_placed = False
    abk_placed = False
    explicit_title = any(item.get('type') == 'title' for item in planned_shows)
    explicit_abk = any(item.get('type') == 'announcements' for item in planned_shows)

    for item in planned_shows:
        if item.get('type') == 'title':
            if title_id and (custom or not title_placed):
                if custom:
                    final_shows_array.append({"type": "section", "name": "Titelfolie", "color": "#FF4136", "notes": ""})
                final_shows_array.append({"id": title_id, "type": "show"})
                title_placed = True
            elif custom or title_info.get('mode') == 'none':
                final_shows_array.append({"id": "show_placeholder", "name": "—", "type": "show_placeholder"})
            continue
        if item.get('type') == 'announcements':
            if abk_id and (custom or not abk_placed):
                if custom:
                    final_shows_array.append({"type": "section", "name": "Abkündigungen", "color": "#2ECC40", "notes": ""})
                final_shows_array.append({"id": abk_id, "type": "show"})
                abk_placed = True
            elif custom or announcements.get('mode') == 'none':
                final_shows_array.append({"id": "show_placeholder", "name": "—", "type": "show_placeholder"})
            continue
        if item.get('type') == 'section':
            last_section_name = (item.get('name') or '').lower()
            final_shows_array.append(dict(item))
            if not custom and title_id and not explicit_title and not title_placed and 'intro' in last_section_name:
                final_shows_array.append({"id": title_id, "type": "show"})
                title_placed = True
            if not custom and abk_id and not explicit_abk and not abk_placed and 'abkündigung' in last_section_name:
                final_shows_array.append({"id": abk_id, "type": "show"})
                abk_placed = True
            continue
        final_shows_array.append(dict(item))

    if not custom and title_id and not title_placed:
        final_shows_array.insert(0, {"id": title_id, "type": "show"})
    if not custom and abk_id and not abk_placed:
        final_shows_array.append({"id": abk_id, "type": "show"})

    for i, it in enumerate(final_shows_array):
        it['index'] = i

    project_data = {
        "project": {
            "name": f"Gottesdienst {date_str}",
            "parent": "/",
            "shows": final_shows_array,
            "created": int(time.time() * 1000),
            "modified": int(time.time() * 1000),
            "id": gen_id()
        },
        "parentFolder": "Gottesdienste",
        "shows": extra_shows,
        "files": []
    }

    if 'publish_event_id' in data:
        source = 'beta' if BETA_MODE else 'production'
        if data.get('publish_source', 'beta') != source or not beta_publisher.configured(source):
            return jsonify({'status': 'error', 'message': 'Sync ist nicht eingerichtet.'}), 403
        if data.get('approved') is not True:
            return jsonify({'status': 'error', 'message': 'Bitte den Gottesdienst ausdrücklich für Sync freigeben.'}), 400
        try:
            confirmed = calendar_store.read()['confirmed']
            selected = next((event for event in (confirmed['events'] if confirmed else [])
                             if event['id'] == data['publish_event_id']), None)
            if selected is None or selected['date'] != date_str:
                raise ValueError('Bitte den konkreten Gottesdienst aus dem freigegebenen Kalender auswählen.')
            if not final_shows_array:
                raise ValueError('Der Gottesdienstablauf ist leer.')
            revision = beta_publisher.publish_beta(selected, project_data, [GITHUB_PRIVATE_REPO, GITHUB_PUBLIC_REPO], REPO_DIR, source)
            return jsonify({'status': 'success', 'message': f"Für {source.capitalize()}-Sync freigegeben (Version {revision['revision']})."})
        except (ValueError, CalendarError) as error:
            return jsonify({'status': 'error', 'message': str(error)}), 400
        except (OSError, KeyError, subprocess.SubprocessError):
            return jsonify({'status': 'error', 'message': 'Sync-Veröffentlichung fehlgeschlagen. Repository und Schreibberechtigung prüfen; erneut freigeben.'}), 502

    # Opt-in research path, deliberately limited to local/Beta operation.
    if 'export_event' in data:
        if not BETA_MODE or os.environ.get('FREESHOW_VERSIONED_EXPORTS') != '1':
            return jsonify({'status': 'error', 'message': 'Versionierter Export ist nur im Forschungsmodus verfügbar.'}), 400
        from backend.export_history import publish
        try:
            if data['export_event'].get('date') != date_str:
                raise ValueError('Event-Datum passt nicht zum Gottesdienst')
            revision, _ = publish(SERVICES_DIR + '/versioned-beta', 'beta', data['export_event'], project_data, data.get('approved') is True)
            return jsonify({'status': 'success', 'message': 'Testversion gespeichert.', 'revision': revision})
        except (ValueError, AttributeError) as exc:
            return jsonify({'status': 'error', 'message': str(exc)}), 400

    # FreeShow accepts plain project JSON when no media files are embedded.
    os.makedirs(SERVICES_DIR, exist_ok=True)
    filename = f"{safe_date}.project"
    filepath = os.path.join(SERVICES_DIR, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(project_data, f, indent=2, ensure_ascii=False)

    if BETA_MODE:
        return jsonify({"status": "success", "message": "Beta-Testprojekt lokal gespeichert."})

    try:
        subprocess.run(['git', 'add', f'services/{filename}'], cwd=REPO_DIR, check=True, capture_output=True)
        commit_msg = f"Gottesdienst gespeichert von {user}: {template} / {date_str}"
        subprocess.run(['git', '-c', f'user.name={user}', '-c', f'user.email={user}@freeshow-planer.local',
                        'commit', '-m', commit_msg], cwd=REPO_DIR, check=True, capture_output=True)
        subprocess.run(['git', 'push'], cwd=REPO_DIR, check=True, capture_output=True)
        return jsonify({"status": "success", "message": "Gespeichert & gepusht!"})
    except subprocess.CalledProcessError as e:
        return jsonify({"status": "error", "message": f"Git: {e.stderr.decode()}"}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
