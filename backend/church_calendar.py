"""Berechnet den evangelischen Kirchenjahresnamen für ein beliebiges Datum."""
from datetime import date, timedelta


def compute_easter(year: int) -> date:
    """Anonymous Gregorian algorithm."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def next_sunday(d: date) -> date:
    """Gibt den nächsten Sonntag zurück (oder das Datum selbst, wenn es Sonntag ist)."""
    days_until_sunday = (6 - d.weekday()) % 7
    return d + timedelta(days=days_until_sunday)


def _sundays_after(d: date, n: int) -> date:
    """N-ter Sonntag nach Datum d."""
    first = next_sunday(d)
    return first + timedelta(days=7 * (n - 1))


def _first_advent(year: int) -> date:
    """4. Sonntag vor dem 1. Weihnachtstag."""
    christmas = date(year, 12, 25)
    day = christmas - timedelta(days=1)
    while day.weekday() != 6:
        day -= timedelta(days=1)
    return day - timedelta(days=21)


def get_church_year_name(d: date) -> str:
    """Gibt den Namen des Sonntags/Feiertags zurück (nur für Sonntage)."""
    if d.weekday() != 6:
        return None
    
    year = d.year
    easter = compute_easter(year)

    # --- Feste ---
    if d == date(year, 1, 1):
        return "Neujahr"
    if d == date(year, 1, 6):
        return "Epiphanias"
    if d == easter:
        return "Ostersonntag"
    if d == easter - timedelta(days=2):
        return "Karfreitag"
    if d == easter + timedelta(days=1):
        return "Ostermontag"
    if d == easter + timedelta(days=39):
        return "Himmelfahrt"
    if d == easter + timedelta(days=49):
        return "Pfingstsonntag"
    if d == easter + timedelta(days=50):
        return "Pfingstmontag"
    if d == easter + timedelta(days=60):
        return "Trinitatis"
    if d == date(year, 12, 25):
        return "1. Weihnachtstag"
    if d == date(year, 12, 26):
        return "2. Weihnachtstag"
    if d == date(year, 12, 31):
        return "Altjahresabend"

    # --- Advent ---
    adv1 = _first_advent(year)
    for i in range(4):
        if d == adv1 + timedelta(days=7 * i):
            return f"{i+1}. Advent"

    # --- Ewigkeitssonntag (letzter Sonntag vor 1. Advent) ---
    etw = adv1 - timedelta(days=7)
    if d == etw:
        return "Ewigkeitssonntag"
    if d == etw - timedelta(days=7):
        return "Vorletzter Sonntag im Kirchenjahr"
    if d == etw - timedelta(days=14):
        return "Drittletzter Sonntag im Kirchenjahr"

    # --- Sonntage nach Epiphanias ---
    epiph = date(year, 1, 6)
    for n in range(1, 7):
        if d == _sundays_after(epiph, n):
            return f"{n}. Sonntag nach Epiphanias"

    # --- Passions-/Vorpassionszeit (Sonntage vor Ostern) ---
    pre_names = ["Estomihi", "Invocavit", "Reminiszere", "Okuli",
                 "Lätare", "Judika", "Palmsonntag"]
    for i, name in enumerate(pre_names):
        if d == easter - timedelta(days=56 - 7 * i):
            return name

    # --- Sonntage nach Ostern ---
    post_names = ["Quasimodogeniti", "Miserikordias Domini", "Jubilate",
                  "Kantate", "Rogate", "Exaudi"]
    for i, name in enumerate(post_names):
        if d == easter + timedelta(days=7 * (i + 1)):
            return name

    # --- Sonntage nach Trinitatis ---
    trinitatis = easter + timedelta(days=60)
    for n in range(1, 28):
        if d == _sundays_after(trinitatis, n):
            return f"{n}. Sonntag nach Trinitatis"

    return None


def get_church_year_for_date(d: date) -> tuple:
    """
    Gibt (titel_name, titel_date, naechster_sonntag_name, naechster_sonntag_date) zurück.
    - titel_name: Kirchenjahresname für die Titelfolie (nächster Sonntag)
    - naechster_sonntag_name: Kirchenjahresname für Abkündigungen (Sonntag danach)
    """
    # Nächster Sonntag (für Titelfolie)
    title_sunday = next_sunday(d)
    title_name = get_church_year_name(title_sunday) or "Gottesdienst"
    
    # Sonntag danach (für Abkündigungen)
    next_sunday_date = title_sunday + timedelta(days=7)
    next_name = get_church_year_name(next_sunday_date) or "Gottesdienst"
    
    return title_name, title_sunday.isoformat(), next_name, next_sunday_date.isoformat()
