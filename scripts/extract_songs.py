#!/usr/bin/env python3
"""Liest FreeShow .show-Dateien und erzeugt data/songs.json und data/shows_database.json"""
import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SHOWS_DIR = Path(os.environ.get("FREESHOW_SHOWS", "/home/mater/Documents/FreeShow/Shows"))
SONGS_FILE = REPO_ROOT / "data" / "songs.json"
SHOWS_DB_FILE = REPO_ROOT / "data" / "shows_database.json"

def extract(file_path: Path):
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"✗ {file_path.name}: {e}")
        return None, None

    if not (isinstance(data, list) and len(data) >= 2):
        return None, None

    show_id, show = data[0], data[1]
    slides = show.get("slides", {}) or {}

    sections = [
        {"id": sid, "name": s.get("group", "Unbenannt")}
        for sid, s in slides.items()
    ]

    layouts = []
    for lid, layout in (show.get("layouts", {}) or {}).items():
        order = [s.get("id") for s in layout.get("slides", []) if s.get("id")]
        layouts.append({
            "id": lid,
            "name": layout.get("name", "Unbenannt"),
            "slideIds": order,
            "groups": [slides.get(sid, {}).get("group", "?") for sid in order],
        })

    # Metadaten für die Liederliste
    song_meta = {
        "id": show_id,
        "title": show.get("name", "Unbenannt"),
        "category": show.get("category"),
        "private": show.get("private", False),
        "sections": sections,
        "layouts": layouts,
        "file": file_path.name,
    }

    # Vollständiges Show-Objekt für die Datenbank
    show_full = {
        "id": show_id,
        "data": show
    }

    return song_meta, show_full

def main():
    if not SHOWS_DIR.is_dir():
        raise SystemExit(f"Ordner nicht gefunden: {SHOWS_DIR}")

    files = sorted(SHOWS_DIR.glob("*.show"))
    print(f"Gefunden: {len(files)} .show Dateien")

    songs = []
    shows_db = {}

    for f in files:
        song_meta, show_full = extract(f)
        if song_meta and show_full:
            songs.append(song_meta)
            shows_db[show_full["id"]] = show_full["data"]
            print(f"✓ {song_meta['title']} ({len(song_meta['sections'])} Strophen)")

    songs.sort(key=lambda s: s["title"].lower())

    # songs.json schreiben (für das Frontend-Dropdown)
    SONGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SONGS_FILE.write_text(
        json.dumps(songs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"✅ {len(songs)} Lieder → {SONGS_FILE}")

    # shows_database.json schreiben (vollständige Show-Objekte)
    SHOWS_DB_FILE.write_text(
        json.dumps(shows_db, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"✅ {len(shows_db)} Shows → {SHOWS_DB_FILE}")

if __name__ == "__main__":
    main()
