"""Portable Windows Beta Sync UI. No synthetic source is bundled or offered."""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import urllib.error
import webbrowser
from datetime import date, datetime
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_ROOT = Path(__file__).resolve().parents[1]
PORTABLE_ROOT = APP_ROOT.parent
sys.path.insert(0, str(APP_ROOT))
from backend.export_history import atomic_write, canonical
from backend.github_beta import prepare_read_key, repo_name, scoped_directory
from desktop.event_list import visible_events
from scripts.freeshow_sync import FreeShow, cached_project, refresh_cache, sync_project
from windows import platform_support as platform

DATA = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    / "FreeShow-Sync-Beta"
)


def load_settings():
    try:
        return json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class SyncWindow:
    def __init__(self, root):
        self.root = root
        root.title("FreeShow Sync · Windows Beta")
        root.geometry("1050x760")
        root.minsize(890, 650)
        DATA.mkdir(parents=True, exist_ok=True)
        self.settings = load_settings()
        self.repository = self.settings.get("repository", "")
        self.selected = self.settings.get("locations", [])
        self.events = []
        self.addresses = []
        self.busy = False
        self.jobs = queue.Queue()
        self.launch_deadline = 0
        self.launch_error = ""
        self.saved_exe = self.settings.get("freeshow_exe", "")
        self.cache = self.cache_directory()
        self.list_day = date.today()
        self.status = tk.StringVar(
            value="Bereit. Bitte Beta-Quelle einrichten und synchronisieren."
        )
        self.last_sync = tk.StringVar(value="Letzte Synchronisation: noch keine")
        self.source_text = tk.StringVar()
        self.launch_status = tk.StringVar(value="FreeShow wird geprüft …")
        self.auto = tk.BooleanVar(value=self.settings.get("start_freeshow") is True)
        self.offline = tk.BooleanVar(value=False)
        self.filter = tk.StringVar(value="upcoming")
        self.api_port = tk.StringVar(value=str(self.settings.get("api_port", 5506)))
        self.remote_port = tk.StringVar(
            value=str(self.settings.get("remote_port", 5510))
        )
        self.password = tk.StringVar()
        self.remote_ready = tk.BooleanVar(value=False)
        self.interface = tk.StringVar(value="Bitte Netzwerk auswählen")
        self.qr_link = tk.StringVar(value="Remote mit Passwort aktivieren.")
        self.build_ui()
        self.update_source()
        self.load_cache()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll_jobs)
        root.after(100, self.refresh_addresses)
        root.after(100, self.update_launcher)
        if self.auto.get():
            root.after(400, self.start_freeshow)

    def build_ui(self):
        root = self.root
        style = ttk.Style(root)
        style.configure("Heading.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("Title.TLabel", font=("Segoe UI", 22, "bold"))
        style.configure(
            "Beta.TLabel", foreground="#8a4b08", font=("Segoe UI", 10, "bold")
        )
        frame = ttk.Frame(root, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="FreeShow Sync", style="Title.TLabel").pack(anchor="w")
        source_row = ttk.Frame(frame)
        source_row.pack(fill="x", pady=(3, 8))
        ttk.Label(source_row, textvariable=self.source_text, style="Beta.TLabel").pack(
            side="left", fill="x", expand=True
        )
        self.setup_button = ttk.Button(
            source_row, text="Beta einrichten", command=self.setup_beta
        )
        self.setup_button.pack(side="right")
        launch_row = ttk.Frame(frame)
        launch_row.pack(fill="x", pady=(0, 12))
        self.start_button = ttk.Button(
            launch_row, text="FreeShow starten", command=self.start_freeshow
        )
        self.start_button.pack(side="left")
        ttk.Label(launch_row, textvariable=self.launch_status).pack(
            side="left", padx=10, fill="x", expand=True
        )
        ttk.Checkbutton(
            launch_row,
            text="FreeShow beim Öffnen starten",
            variable=self.auto,
            command=self.save_settings,
        ).pack(side="right")
        body = ttk.Frame(frame)
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=3)
        body.columnconfigure(2, weight=1)
        body.rowconfigure(0, weight=1)
        main = ttk.Frame(body, padding=(0, 0, 14, 0))
        main.grid(row=0, column=0, sticky="nsew")
        ttk.Separator(body, orient="vertical").grid(row=0, column=1, sticky="ns")
        side = ttk.Frame(body, padding=(14, 0, 0, 0))
        side.grid(row=0, column=2, sticky="nsew")
        ttk.Label(main, text="1. Standorte auswählen", style="Heading.TLabel").pack(
            anchor="w"
        )
        location_frame = ttk.Frame(main)
        location_frame.pack(fill="x", pady=6)
        self.locations = tk.Listbox(
            location_frame,
            selectmode=tk.MULTIPLE,
            exportselection=False,
            height=4,
            font=("Segoe UI", 10),
        )
        loc_scroll = ttk.Scrollbar(
            location_frame, orient="vertical", command=self.locations.yview
        )
        self.locations.configure(yscrollcommand=loc_scroll.set)
        loc_scroll.pack(side="right", fill="y")
        self.locations.pack(side="left", fill="x", expand=True)
        self.locations.bind("<<ListboxSelect>>", self.location_changed)
        sync_row = ttk.Frame(main)
        sync_row.pack(fill="x", pady=4)
        self.sync_button = ttk.Button(
            sync_row, text="Standorte laden", command=self.synchronize
        )
        self.sync_button.pack(side="left")
        self.offline_button = ttk.Checkbutton(
            sync_row,
            text="Offline-Modus",
            variable=self.offline,
            command=self.offline_changed,
        )
        self.offline_button.pack(side="right")
        ttk.Label(main, textvariable=self.last_sync).pack(anchor="w", pady=(0, 4))
        self.progress = ttk.Progressbar(main, mode="indeterminate", length=100)
        self.progress.pack(fill="x", pady=(0, 4))
        ttk.Label(main, textvariable=self.status, wraplength=620).pack(
            anchor="w", fill="x", pady=(0, 8)
        )
        ttk.Label(main, text="2. Gottesdienst auswählen", style="Heading.TLabel").pack(
            anchor="w"
        )
        filter_row = ttk.Frame(main)
        filter_row.pack(fill="x", pady=5)
        self.upcoming = ttk.Radiobutton(
            filter_row,
            text="Kommende (inkl. heute)",
            value="upcoming",
            variable=self.filter,
            command=self.populate_events,
        )
        self.upcoming.pack(side="left")
        self.archive = ttk.Radiobutton(
            filter_row,
            text="Archiv · vergangene",
            value="archive",
            variable=self.filter,
            command=self.populate_events,
        )
        self.archive.pack(side="left", padx=15)
        list_frame = ttk.Frame(main)
        list_frame.pack(fill="both", expand=True, pady=(0, 6))
        self.list = ttk.Treeview(
            list_frame,
            columns=("date", "time", "location", "version"),
            show="headings",
            selectmode="browse",
            height=7,
        )
        for column, label, width in [
            ("date", "Datum", 105),
            ("time", "Uhrzeit", 80),
            ("location", "Standort", 230),
            ("version", "Version", 70),
        ]:
            self.list.heading(column, text=label)
            self.list.column(column, width=width, stretch=column == "location")
        list_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.list.yview
        )
        self.list.configure(yscrollcommand=list_scroll.set)
        list_scroll.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True)
        self.list.bind("<<TreeviewSelect>>", lambda _: self.update_controls())
        self.empty = ttk.Label(main, text="", wraplength=620)
        self.empty.pack(anchor="w")
        api_row = ttk.Frame(main)
        api_row.pack(fill="x", pady=5)
        ttk.Label(api_row, text="FreeShow-API-Passwort").pack(side="left")
        self.password_entry = ttk.Entry(
            api_row, show="•", textvariable=self.password, width=22
        )
        self.password_entry.pack(side="left", padx=6, fill="x", expand=True)
        ttk.Label(api_row, text="REST-Port").pack(side="left")
        self.api_entry = ttk.Spinbox(
            api_row, from_=1, to=65535, textvariable=self.api_port, width=7
        )
        self.api_entry.pack(side="left", padx=5)
        ttk.Label(main, text="FreeShow-Basisport 5505 → REST-Port 5506").pack(
            anchor="w"
        )
        self.open_button = ttk.Button(
            main, text="In FreeShow öffnen", command=self.open_project
        )
        self.open_button.pack(fill="x", pady=8)
        ttk.Label(
            main,
            text="Vor dem Gottesdienst öffnen. Laufende FreeShow-Ausgaben werden geprüft.",
            wraplength=620,
        ).pack(anchor="w")
        ttk.Label(side, text="Fernbedienung", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            side,
            text="In FreeShow unter Verbindungen die Remote aktivieren und ein eigenes Passwort setzen. Handy und Rechner müssen im selben LAN sein.",
            wraplength=275,
        ).pack(anchor="w", pady=8)
        ttk.Checkbutton(
            side,
            text="Remote mit Passwort aktiviert",
            variable=self.remote_ready,
            command=self.update_qr,
        ).pack(anchor="w")
        ttk.Label(side, text="Netzwerkschnittstelle").pack(anchor="w", pady=(12, 3))
        self.network_choice = ttk.Combobox(
            side, textvariable=self.interface, state="readonly", width=30
        )
        self.network_choice.pack(fill="x")
        self.network_choice.bind("<<ComboboxSelected>>", lambda _: self.update_qr())
        self.network_button = ttk.Button(
            side, text="Netzwerk neu suchen", command=self.refresh_addresses
        )
        self.network_button.pack(fill="x", pady=7)
        remote_row = ttk.Frame(side)
        remote_row.pack(fill="x")
        ttk.Label(remote_row, text="Remote-Port").pack(side="left")
        ttk.Spinbox(
            remote_row, from_=1, to=65535, textvariable=self.remote_port, width=7
        ).pack(side="left", padx=8)
        self.remote_port.trace_add("write", lambda *_: self.update_qr())
        self.canvas = tk.Canvas(
            side, width=235, height=235, bg="white", highlightthickness=0
        )
        self.canvas.pack(pady=12)
        ttk.Label(side, textvariable=self.qr_link, wraplength=275).pack(anchor="w")
        ttk.Label(
            side,
            text="Der QR-Code enthält nur die LAN-Adresse. Das Remote-Passwort gibst du am Handy ein.",
            wraplength=275,
        ).pack(anchor="w", pady=10)

    def cache_directory(self):
        try:
            return scoped_directory(DATA / "cache" / "github-beta", self.repository)
        except ValueError:
            return None

    def update_source(self):
        self.source_text.set(
            "BETA · Freigegebene Gottesdienste (GitHub)"
            + (
                " · " + self.repository
                if self.repository
                else " · Einrichtung erforderlich"
            )
        )

    def save_settings(self):
        self.selected = self.selected_locations()
        atomic_write(
            DATA / "settings.json",
            canonical(
                {
                    "repository": self.repository,
                    "locations": self.selected,
                    "api_port": self.api_port.get(),
                    "remote_port": self.remote_port.get(),
                    "start_freeshow": self.auto.get(),
                    "freeshow_exe": self.saved_exe,
                }
            ),
        )

    def setup_beta(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Private Beta-Quelle einrichten")
        dialog.transient(self.root)
        dialog.grab_set()
        box = ttk.Frame(dialog, padding=16)
        box.pack(fill="both", expand=True)
        ttk.Label(
            box,
            text="Eigenes privates Repository für freigegebene Beta-Exporte",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        repository = tk.StringVar(value=self.repository)
        ttk.Entry(box, textvariable=repository, width=58).pack(fill="x", pady=7)
        confirm = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            box,
            text="Dieses Repository ist privat und enthält ausschließlich freigegebene Beta-Exporte.",
            variable=confirm,
        ).pack(anchor="w")
        status = tk.StringVar(
            value="Der private Leseschlüssel bleibt auf diesem Windows-Rechner."
        )
        public_key = tk.StringVar()
        ttk.Label(box, textvariable=status, wraplength=500).pack(anchor="w", pady=8)
        public_entry = ttk.Entry(
            box, textvariable=public_key, state="readonly", width=58
        )
        public_entry.pack(fill="x")

        def prepare():
            if not confirm.get():
                status.set(
                    "Bitte die ausschließliche Verwendung des privaten Repositorys bestätigen."
                )
                return
            try:
                name = repo_name(repository.get().strip())
                _, key = prepare_read_key(DATA / "keys", name)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                status.set(
                    "Schlüssel konnte nicht eingerichtet werden. "
                    + (
                        str(error)
                        if isinstance(error, ValueError)
                        else "Git/SSH und lokale Dateirechte prüfen."
                    )
                )
                return
            if name.casefold() != self.repository.casefold():
                self.repository = name
                self.selected = []
                self.cache = self.cache_directory()
                self.filter.set("upcoming")
                self.load_cache()
                self.save_settings()
                self.update_source()
            public_key.set(key)
            copy.configure(state="normal")
            link.configure(state="normal")
            status.set(
                "Öffentlicher Schlüssel bereit. Auf GitHub als Deploy Key ohne Schreibzugriff hinzufügen."
            )

        def copy_key():
            dialog.clipboard_clear()
            dialog.clipboard_append(public_key.get())
            status.set("Öffentlicher Schlüssel kopiert.")

        ttk.Button(
            box, text="Lokalen Leseschlüssel erstellen / anzeigen", command=prepare
        ).pack(fill="x", pady=6)
        copy = ttk.Button(
            box,
            text="Öffentlichen Schlüssel kopieren",
            command=copy_key,
            state="disabled",
        )
        copy.pack(fill="x", pady=4)
        link = ttk.Button(
            box,
            text="GitHub: Deploy Keys öffnen",
            command=lambda: webbrowser.open(
                "https://github.com/" + self.repository + "/settings/keys"
            ),
            state="disabled",
        )
        link.pack(fill="x", pady=4)
        ttk.Label(
            box,
            text="Unter Settings → Deploy keys hinzufügen. „Allow write access“ ausgeschaltet lassen.",
            wraplength=500,
        ).pack(anchor="w", pady=8)
        ttk.Button(box, text="Schließen", command=dialog.destroy).pack(anchor="e")

    def selected_locations(self):
        return [self.locations.get(i) for i in self.locations.curselection()]

    def location_changed(self, _=None):
        if not self.busy:
            self.selected = self.selected_locations()
            self.populate_events()
            self.save_settings()

    def offline_changed(self):
        self.status.set(
            "Offline-Modus aktiv · gespeicherte Gottesdienste verwenden."
            if self.offline.get()
            else "Bereit für eine neue Synchronisation."
        )
        self.update_controls()

    def load_cache(self):
        self.last_sync.set("Letzte Synchronisation: noch keine")
        self.events = []
        locations = []
        try:
            if not self.cache:
                raise FileNotFoundError()
            path = self.cache / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            if manifest.get("schema") != 1 or manifest.get("environment") != "beta":
                raise ValueError("Falscher Beta-Cache")
            self.events = list(manifest["events"].values())
            locations = manifest.get(
                "available_locations",
                sorted({event["location"] for event in self.events}),
            )
            self.last_sync.set(
                "Letzte Synchronisation: "
                + datetime.fromtimestamp(path.stat().st_mtime).strftime(
                    "%d.%m.%Y · %H:%M"
                )
            )
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError):
            self.status.set("Der gespeicherte Beta-Cache konnte nicht geladen werden.")
        self.locations.config(state="normal")
        self.locations.delete(0, tk.END)
        for index, location in enumerate(locations):
            self.locations.insert(tk.END, location)
            if location in self.selected:
                self.locations.selection_set(index)
        self.populate_events()

    def populate_events(self):
        self.list.delete(*self.list.get_children())
        self.list_day = date.today()
        selected = self.selected_locations()
        archive = self.filter.get() == "archive"
        events = visible_events(self.events, selected, archive, self.list_day)
        for event in events:
            self.list.insert(
                "",
                tk.END,
                iid=event["id"],
                values=(
                    date.fromisoformat(event["date"]).strftime("%d.%m.%Y"),
                    event["time"],
                    event["location"],
                    event["latest"],
                ),
            )
        if not self.locations.size():
            empty = "Zuerst die freigegebenen Standorte aus Beta laden."
        elif not selected:
            empty = "Bitte mindestens einen Standort auswählen."
        elif not events:
            empty = (
                "Keine vergangenen Termine im Archiv."
                if archive
                else "Keine kommenden Gottesdienste. Ältere Termine findest du im Archiv."
            )
        else:
            empty = ""
        self.empty.configure(text=empty)
        self.update_controls()

    def update_controls(self):
        discovery = not self.locations.size()
        self.sync_button.configure(
            text="Standorte laden" if discovery else "Jetzt synchronisieren",
            state="normal"
            if not self.busy
            and not self.offline.get()
            and (discovery or self.selected_locations())
            else "disabled",
        )
        self.open_button.config(
            state="normal" if not self.busy and self.list.selection() else "disabled"
        )
        for widget in (
            self.locations,
            self.setup_button,
            self.offline_button,
            self.upcoming,
            self.archive,
            self.password_entry,
            self.api_entry,
            self.network_button,
        ):
            widget.configure(state="disabled" if self.busy else "normal")

    def run_job(self, message, work, done):
        if self.busy:
            return
        self.busy = True
        self.progress.start()
        self.status.set(message)
        self.update_controls()

        def worker():
            try:
                result, error = work(), None
            except (
                OSError,
                ValueError,
                KeyError,
                TypeError,
                StopIteration,
                subprocess.SubprocessError,
            ) as exc:
                result, error = None, exc
            self.jobs.put(("done", done, result, error))

        threading.Thread(target=worker, daemon=True).start()

    def poll_jobs(self):
        while not self.jobs.empty():
            item = self.jobs.get_nowait()
            if item[0] == "progress":
                self.status.set(item[1])
                continue
            _, done, result, error = item
            self.busy = False
            self.progress.stop()
            done(result, error)
            self.update_controls()
        self.root.after(100, self.poll_jobs)

    def synchronize(self):
        if not self.cache:
            self.setup_beta()
            return
        self.selected = self.selected_locations()
        locations = list(self.selected)
        cache = self.cache
        repository = self.repository
        discovery = not self.locations.size()

        def progress(number, total):
            self.jobs.put(
                ("progress", f"Gottesdienst {number} von {total} wird geprüft …")
            )

        def work():
            source, _ = prepare_read_key(DATA / "keys", repository)
            return refresh_cache(source, cache, "beta", locations, progress)

        def done(result, error):
            if error:
                self.offline.set(True)
                self.load_cache()
                self.status.set(
                    "Beta-Abruf fehlgeschlagen. Offline-Cache bleibt erhalten. "
                    + (
                        str(error)
                        if isinstance(error, ValueError)
                        else "Verbindung und Leseberechtigung prüfen."
                    )
                )
            else:
                self.load_cache()
                self.status.set(
                    "Standorte geladen. Bitte auswählen und synchronisieren."
                    if discovery and self.locations.size()
                    else f"{sum(event['location'] in locations for event in self.events)} Gottesdienste geprüft und offline gespeichert."
                )

        self.run_job("Beta-Quelle wird geladen …", work, done)

    def open_project(self):
        selection = self.list.selection()
        if not selection:
            return
        event = next(
            (event for event in self.events if event["id"] == selection[0]), None
        )
        if not event:
            return
        password = self.password.get()
        try:
            port = int(self.api_port.get())
            assert 1 <= port <= 65535
        except (ValueError, AssertionError):
            self.status.set("Bitte einen gültigen REST-Port eingeben.")
            return
        if not password:
            self.status.set("Bitte zuerst das lokale FreeShow-API-Passwort eingeben.")
            return
        cache = self.cache
        self.save_settings()

        def work():
            payload = cached_project(cache, event)
            api = FreeShow(port, password)
            api.wait_ready()
            return sync_project(api, payload, "beta", select=True)

        def done(result, error):
            if isinstance(error, urllib.error.HTTPError) and error.code in (401, 403):
                self.status.set(
                    "FreeShow hat den API-Zugriff abgelehnt. Bitte Passwort prüfen."
                )
            elif error:
                self.status.set(
                    "FreeShow konnte den Gottesdienst nicht öffnen: " + str(error)
                )
            else:
                self.status.set(
                    "Gottesdienst in FreeShow geöffnet."
                    + (" Bereits vorhanden." if result[1] else "")
                )

        self.run_job("FreeShow wird geprüft und vorbereitet …", work, done)

    def update_launcher(self, schedule=True):
        if self.list_day != date.today() and not self.busy:
            self.populate_events()
        try:
            running = platform.running()
        except OSError:
            self.start_button.config(state="disabled")
            self.launch_status.set("FreeShow-Prozess konnte nicht geprüft werden.")
            if schedule:
                self.root.after(2000, self.update_launcher)
            return
        api = platform.api_reachable(self.api_port.get())
        if running or api:
            self.launch_deadline = 0
            self.launch_error = ""
            status = (
                (
                    "FreeShow läuft · API-Port "
                    + ("erreichbar" if api else "nicht erreichbar")
                )
                if running
                else "API-Port erreichbar · Prozess nicht erkannt"
            )
        elif self.launch_deadline > time.monotonic():
            status = "FreeShow startet …"
        else:
            if self.launch_deadline:
                self.launch_deadline = 0
                self.launch_error = "FreeShow antwortet noch nicht."
            status = self.launch_error or "FreeShow nicht erreichbar"
        self.launch_status.set(status)
        self.start_button.config(
            state="disabled" if running or api or self.launch_deadline else "normal"
        )
        if schedule:
            self.root.after(2000, self.update_launcher)

    def start_freeshow(self):
        self.update_launcher(False)
        if self.start_button.instate(["disabled"]):
            return
        executable = platform.find_executable(self.saved_exe)
        if executable is None:
            chosen = filedialog.askopenfilename(
                parent=self.root,
                title="FreeShow.exe auswählen",
                filetypes=[("FreeShow-Programm", "*.exe")],
            )
            if not chosen:
                self.launch_status.set(
                    "FreeShow wurde nicht gefunden. Bitte FreeShow installieren."
                )
                return
            executable = Path(chosen)
        try:
            # Recheck after a file dialog, in case FreeShow was meanwhile started independently.
            if platform.running() or platform.api_reachable(self.api_port.get()):
                return
            platform.launch(executable)
            self.saved_exe = str(executable)
            self.save_settings()
            self.launch_deadline = time.monotonic() + 30
            self.launch_error = ""
        except OSError as error:
            self.launch_error = str(error)
        self.update_launcher(False)

    def refresh_addresses(self):
        def done(result, error):
            self.addresses = result or []
            names = ["Bitte Netzwerk auswählen"] + [
                f"{name} · {ip}" for name, ip in self.addresses
            ]
            self.network_choice.configure(values=names)
            self.interface.set(names[1] if len(self.addresses) == 1 else names[0])
            self.update_qr()
            if error:
                self.status.set(
                    "LAN-Netzwerkschnittstellen konnten nicht ermittelt werden."
                )
            elif self.status.get() == "Netzwerk wird gesucht …":
                self.status.set("Bereit. Bitte Beta-Quelle synchronisieren.")

        self.run_job("Netzwerk wird gesucht …", platform.lan_addresses, done)

    def update_qr(self):
        self.canvas.delete("all")
        index = self.network_choice.current() - 1
        if not self.addresses:
            self.qr_link.set("Keine LAN-Adresse gefunden.")
            return
        if not (0 <= index < len(self.addresses)):
            self.qr_link.set("Bitte die LAN-Schnittstelle des Handys auswählen.")
            return
        if not self.remote_ready.get():
            self.qr_link.set("Bitte zuerst die passwortgeschützte Remote aktivieren.")
            return
        try:
            port = int(self.remote_port.get())
            assert 1 <= port <= 65535
        except (ValueError, AssertionError):
            self.qr_link.set("Bitte einen gültigen Remote-Port eingeben.")
            return
        import qrcode

        url = f"http://{self.addresses[index][1]}:{port}"
        qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=4)
        qr.add_data(url)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        scale = max(1, 235 // len(matrix))
        offset = (235 - scale * len(matrix)) // 2
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    self.canvas.create_rectangle(
                        offset + x * scale,
                        offset + y * scale,
                        offset + (x + 1) * scale,
                        offset + (y + 1) * scale,
                        fill="black",
                        outline="",
                    )
        self.qr_link.set(url)

    def close(self):
        if self.busy:
            messagebox.showinfo(
                "FreeShow Sync",
                "Bitte laufende Synchronisation abwarten.",
                parent=self.root,
            )
            return
        self.save_settings()
        self.root.destroy()


def main():
    root = tk.Tk()
    root.withdraw()
    try:
        if os.name != "nt":
            raise OSError("Diese portable Ausgabe ist für Windows x64 vorgesehen.")
        handle = platform.acquire_instance()
        if handle is None:
            messagebox.showinfo(
                "FreeShow Sync", "FreeShow Sync ist bereits geöffnet.", parent=root
            )
            return
        os.environ["PATH"] = platform.bundled_git_path(PORTABLE_ROOT)
        SyncWindow(root)
        root.deiconify()
        root.mainloop()
    except (OSError, ValueError, tk.TclError) as error:
        messagebox.showerror("FreeShow Sync", str(error), parent=root)
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


if __name__ == "__main__":
    main()
