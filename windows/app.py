"""Portable Windows · 0.2.4 Sync UI. No synthetic source is bundled or offered."""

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
from backend.github_beta import repo_name
from desktop.sources import Profiles
from desktop.event_list import visible_events
from scripts.freeshow_sync import FreeShow, cached_project, refresh_cache, sync_project
from windows import platform_support as platform

DATA = (
    Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    / "FreeShow-Sync-Beta"
)


def load_settings():
    try:
        settings = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
        return settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        return {}


class SyncWindow:
    def __init__(self, root):
        self.root = root
        root.title("FreeShow Sync · Windows · 0.2.4")
        width = min(1100, max(620, root.winfo_screenwidth() - 70))
        height = min(800, max(480, root.winfo_screenheight() - 90))
        root.geometry(f"{width}x{height}")
        root.minsize(520, 400)
        DATA.mkdir(parents=True, exist_ok=True)
        self.settings = load_settings()
        self.profiles = Profiles(self.settings)
        self.repository = self.profiles.repos[self.profiles.active]
        self.selected = self.profiles.locations[self.profiles.active]
        self.events = []
        self.addresses = []
        self.busy = False
        self.network_busy = False
        self.jobs = queue.Queue()
        self.launch_deadline = 0
        self.launch_error = ""
        self.saved_exe = self.settings.get("freeshow_exe", "")
        if not isinstance(self.saved_exe, str):
            self.saved_exe = ""
        self.cache = self.cache_directory()
        self.list_day = date.today()
        self.status = tk.StringVar(
            value="Bereit. Bitte Quelle einrichten und synchronisieren."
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
        self.network_status = tk.StringVar(value="Netzwerk wird geprüft …")
        self.build_ui()
        self.update_source()
        self.load_cache()
        if self.repository and self.status.get().startswith("Bereit."):
            self.set_status(
                "Bereit. Gespeicherte Gottesdienste sind verfügbar."
                if self.events
                else "Bereit. Standorte laden und synchronisieren."
            )
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll_jobs)
        root.after(100, self.refresh_addresses)
        root.after(100, self.update_launcher)
        if self.auto.get():
            root.after(400, self.start_freeshow)

    def build_ui(self):
        root = self.root
        background, card, border = "#F4F6F9", "#FFFFFF", "#DCE3EB"
        text, muted, accent = "#1F2937", "#58687A", "#2563C7"
        root.configure(background=background)
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), foreground=text)
        style.configure("TFrame", background=card)
        style.configure("App.TFrame", background=background)
        style.configure(
            "Card.TFrame",
            background=card,
            borderwidth=1,
            relief="solid",
            bordercolor=border,
        )
        style.configure("TLabel", background=card, foreground=text)
        style.configure("Muted.TLabel", background=card, foreground=muted)
        style.configure("Error.TLabel", background=card, foreground="#B42318")
        style.configure(
            "Heading.TLabel", font=("Segoe UI", 13, "bold"), background=card
        )
        style.configure(
            "Title.TLabel", font=("Segoe UI", 22, "bold"), background=background
        )
        style.configure(
            "Beta.TLabel",
            foreground="#7C4507",
            background="#FFF0CF",
            padding=(10, 5),
            font=("Segoe UI", 10, "bold"),
        )
        style.configure(
            "TButton",
            padding=(11, 6),
            background="#F8FAFC",
            bordercolor=border,
            foreground=text,
        )
        style.map(
            "TButton", background=[("active", "#E9EFF7"), ("disabled", "#EEF1F5")]
        )
        style.configure(
            "Primary.TButton",
            padding=(14, 8),
            background=accent,
            bordercolor=accent,
            foreground="white",
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Primary.TButton",
            background=[
                ("disabled", "#CDD9EA"),
                ("pressed", "#184FAD"),
                ("active", "#1D56B5"),
            ],
            foreground=[("disabled", "#66778F"), ("!disabled", "white")],
        )
        style.configure("TCheckbutton", background=card, foreground=text)
        style.configure("TRadiobutton", background=card, foreground=text)
        style.configure(
            "Treeview",
            rowheight=max(26, int(root.winfo_fpixels("0.29i"))),
            background=card,
            fieldbackground=card,
            foreground=text,
            bordercolor=border,
        )
        style.configure(
            "Treeview.Heading",
            background="#EEF2F7",
            foreground=text,
            font=("Segoe UI", 10, "bold"),
            padding=(6, 5),
        )
        style.map(
            "Treeview",
            background=[("selected", "#DCEBFF")],
            foreground=[("selected", "#173D72")],
        )
        style.configure("TEntry", padding=4)
        style.configure("TCombobox", padding=3)

        # Keep the explicit Open action visible even when the form must scroll.
        footer = ttk.Frame(root, style="Card.TFrame", padding=(16, 9))
        footer.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
        footer.columnconfigure(0, weight=1)
        ttk.Label(footer, text="FreeShow-API-Passwort").grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(footer, text="REST-Port").grid(
            row=0, column=1, sticky="w", padx=(8, 0)
        )
        self.password_entry = ttk.Entry(
            footer, show="•", textvariable=self.password, width=20
        )
        self.password_entry.grid(row=1, column=0, sticky="ew")
        self.api_entry = ttk.Spinbox(
            footer, from_=1, to=65535, textvariable=self.api_port, width=7
        )
        self.api_entry.grid(row=1, column=1, padx=(8, 0), sticky="w")
        self.open_button = ttk.Button(
            footer,
            text="In FreeShow öffnen",
            command=self.open_project,
            style="Primary.TButton",
        )
        self.open_button.grid(row=0, column=2, rowspan=2, sticky="nsew", padx=(12, 0))
        footer_help = ttk.Label(
            footer,
            text="Basisport 5505 → REST-Port 5506 · Ausgabe vor dem Öffnen beenden.",
            style="Muted.TLabel",
            wraplength=650,
        )
        footer_help.grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))
        footer_compact = None

        def reflow_footer(event):
            nonlocal footer_compact
            compact = event.width < int(root.winfo_fpixels("6.1i"))
            footer_help.configure(wraplength=max(200, event.width - 32))
            if compact == footer_compact:
                return
            footer_compact = compact
            if compact:
                self.open_button.grid_configure(
                    row=2, column=0, rowspan=1, columnspan=2, padx=0, pady=(6, 0)
                )
                footer_help.grid_configure(row=3, columnspan=2)
            else:
                self.open_button.grid_configure(
                    row=0, column=2, rowspan=2, columnspan=1, padx=(12, 0), pady=0
                )
                footer_help.grid_configure(row=2, columnspan=3)

        footer.bind("<Configure>", reflow_footer)

        self.scroll_canvas = tk.Canvas(
            root, background=background, highlightthickness=0, borderwidth=0
        )
        scrollbar = ttk.Scrollbar(
            root, orient="vertical", command=self.scroll_canvas.yview
        )
        self.scroll_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.scroll_canvas.pack(side="left", fill="both", expand=True)
        frame = ttk.Frame(self.scroll_canvas, style="App.TFrame", padding=16)
        window = self.scroll_canvas.create_window((0, 0), window=frame, anchor="nw")
        frame.bind(
            "<Configure>",
            lambda _: self.scroll_canvas.configure(
                scrollregion=self.scroll_canvas.bbox("all")
            ),
        )
        self.scroll_canvas.bind(
            "<Configure>",
            lambda event: self.scroll_canvas.itemconfigure(window, width=event.width),
        )

        def wheel(event):
            if isinstance(
                event.widget, (tk.Listbox, ttk.Treeview, ttk.Combobox, ttk.Spinbox)
            ):
                return
            if event.delta:
                self.scroll_canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
                return "break"

        root.bind_all("<MouseWheel>", wheel, add="+")

        header = ttk.Frame(frame, style="App.TFrame")
        header.pack(fill="x", pady=(0, 9))
        ttk.Label(header, text="FreeShow Sync", style="Title.TLabel").pack(side="left")
        self.setup_button = ttk.Button(
            header, text="Quelle einrichten", command=self.setup_beta
        )
        self.setup_button.pack(side="right")
        self.choice = ttk.Combobox(header, values=["Produktion", "Beta"], state="readonly", width=13)
        self.choice.current(int(self.profiles.active == "beta"))
        self.choice.pack(side="right", padx=6)
        self.choice.bind("<<ComboboxSelected>>", self.switch_source)
        source = ttk.Label(
            frame, textvariable=self.source_text, style="Beta.TLabel", wraplength=660
        )
        source.pack(fill="x", anchor="w", pady=(0, 10))
        frame.bind(
            "<Configure>",
            lambda event: (
                source.configure(wraplength=max(200, event.width - 32)),
                self.scroll_canvas.configure(
                    scrollregion=self.scroll_canvas.bbox("all")
                ),
            ),
        )

        connection = ttk.Frame(frame, style="Card.TFrame", padding=10)
        connection.pack(fill="x", pady=(0, 12))
        connection_row = ttk.Frame(connection)
        connection_row.pack(fill="x")
        self.start_button = ttk.Button(
            connection_row, text="FreeShow starten", command=self.start_freeshow
        )
        self.start_button.pack(side="left")
        self.launch_label = ttk.Label(
            connection_row,
            textvariable=self.launch_status,
            style="Muted.TLabel",
            wraplength=550,
        )
        self.launch_label.pack(side="left", padx=10, fill="x", expand=True)
        connection_row.bind(
            "<Configure>",
            lambda event: self.launch_label.configure(
                wraplength=max(180, event.width - 160)
            ),
        )
        ttk.Checkbutton(
            connection,
            text="FreeShow beim Öffnen starten",
            variable=self.auto,
            command=self.save_settings,
        ).pack(anchor="w", pady=(4, 0))

        body = ttk.Frame(frame, style="App.TFrame")
        body.pack(fill="both", expand=True)
        main = ttk.Frame(body, style="Card.TFrame", padding=14)
        side = ttk.Frame(body, style="Card.TFrame", padding=14)
        self.compact_layout = None
        main.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        side.grid(row=0, column=1, sticky="nsew")
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0)

        def reflow(event):
            compact = event.width < int(root.winfo_fpixels("9.3i"))
            if compact == self.compact_layout:
                return
            self.compact_layout = compact
            if compact:
                main.grid_configure(row=0, column=0, padx=0, pady=(0, 12))
                side.grid_configure(row=1, column=0, padx=0)
                body.columnconfigure(0, weight=1)
                body.columnconfigure(1, weight=0)
            else:
                main.grid_configure(row=0, column=0, padx=(0, 12), pady=0)
                side.grid_configure(row=0, column=1, padx=0)
                body.columnconfigure(0, weight=1)
                body.columnconfigure(1, weight=0)

        body.bind("<Configure>", reflow)
        ttk.Label(main, text="1. Standorte auswählen", style="Heading.TLabel").pack(
            anchor="w"
        )
        ttk.Label(main, text="Mehrfachauswahl per Klick", style="Muted.TLabel").pack(
            anchor="w", pady=(1, 3)
        )
        location_frame = ttk.Frame(main)
        location_frame.pack(fill="x", pady=(0, 7))
        self.locations = tk.Listbox(
            location_frame,
            selectmode=tk.MULTIPLE,
            exportselection=False,
            height=3,
            font=("Segoe UI", 10),
            background=card,
            foreground=text,
            selectbackground="#DCEBFF",
            selectforeground="#173D72",
            highlightthickness=1,
            highlightbackground=border,
            highlightcolor=accent,
            borderwidth=0,
            activestyle="none",
        )
        loc_scroll = ttk.Scrollbar(
            location_frame, orient="vertical", command=self.locations.yview
        )
        self.locations.configure(yscrollcommand=loc_scroll.set)
        loc_scroll.pack(side="right", fill="y")
        self.locations.pack(side="left", fill="x", expand=True)
        self.locations.bind("<<ListboxSelect>>", self.location_changed)
        sync_row = ttk.Frame(main)
        sync_row.pack(fill="x", pady=5)
        self.offline_button = ttk.Checkbutton(
            sync_row,
            text="Offline-Modus",
            variable=self.offline,
            command=self.offline_changed,
        )
        self.offline_button.pack(side="right")
        self.sync_button = ttk.Button(
            sync_row,
            text="Standorte laden",
            command=self.synchronize,
            style="Primary.TButton",
        )
        self.sync_button.pack(side="left", fill="x", expand=True, padx=(0, 10))
        ttk.Label(main, textvariable=self.last_sync, style="Muted.TLabel").pack(
            anchor="w", pady=(2, 3)
        )
        self.progress = ttk.Progressbar(main, mode="indeterminate", length=100)
        self.status_label = ttk.Label(
            main, textvariable=self.status, style="Muted.TLabel", wraplength=550
        )
        self.status_label.pack(anchor="w", fill="x", pady=(0, 9))
        ttk.Separator(main).pack(fill="x", pady=(0, 8))
        ttk.Label(main, text="2. Gottesdienst auswählen", style="Heading.TLabel").pack(
            anchor="w"
        )
        filter_row = ttk.Frame(main)
        filter_row.pack(fill="x", pady=6)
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
        self.archive.pack(side="left", padx=(12, 0))
        list_frame = ttk.Frame(main)
        list_frame.pack(fill="x", pady=(0, 6))
        self.list = ttk.Treeview(
            list_frame,
            columns=("date", "time", "location", "version"),
            show="headings",
            selectmode="browse",
            height=5,
        )
        scale = max(1, root.winfo_fpixels("1i") / 96)
        for column, label, width, minimum in [
            ("date", "Datum", 100, 86),
            ("time", "Uhrzeit", 72, 62),
            ("location", "Standort", 215, 105),
            ("version", "Version", 64, 58),
        ]:
            self.list.heading(column, text=label)
            self.list.column(
                column,
                width=int(width * scale),
                minwidth=int(minimum * scale),
                stretch=column == "location",
            )
        list_scroll = ttk.Scrollbar(
            list_frame, orient="vertical", command=self.list.yview
        )
        self.list.configure(yscrollcommand=list_scroll.set)
        list_scroll.pack(side="right", fill="y")
        self.list.pack(side="left", fill="both", expand=True)
        self.list.bind("<<TreeviewSelect>>", lambda _: self.update_controls())
        self.empty = ttk.Label(main, text="", style="Muted.TLabel", wraplength=550)
        self.empty.pack(anchor="w")
        main.bind(
            "<Configure>",
            lambda event: [
                widget.configure(wraplength=max(180, event.width - 28))
                for widget in (self.status_label, self.empty)
            ],
        )

        ttk.Label(side, text="Fernbedienung", style="Heading.TLabel").pack(anchor="w")
        remote_help = ttk.Label(
            side,
            text="Remote in FreeShow mit Passwort aktivieren. Handy im selben LAN.",
            style="Muted.TLabel",
            wraplength=260,
        )
        remote_help.pack(anchor="w", pady=7)
        ttk.Checkbutton(
            side,
            text="Remote mit Passwort aktiviert",
            variable=self.remote_ready,
            command=self.update_qr,
        ).pack(anchor="w")
        ttk.Label(side, text="Netzwerkschnittstelle").pack(anchor="w", pady=(10, 3))
        network_row = ttk.Frame(side)
        network_row.pack(fill="x", pady=(0, 4))
        self.network_button = ttk.Button(
            network_row, text="Neu suchen", command=self.refresh_addresses
        )
        self.network_button.pack(side="right", padx=(4, 0))
        self.network_choice = ttk.Combobox(
            network_row, textvariable=self.interface, state="readonly", width=17
        )
        self.network_choice.pack(side="left", fill="x", expand=True)
        self.network_choice.bind("<<ComboboxSelected>>", lambda _: self.update_qr())
        self.net_label = ttk.Label(
            side, textvariable=self.network_status, style="Muted.TLabel", wraplength=260
        )
        self.net_label.pack(anchor="w")
        self.remote_row = ttk.Frame(side)
        self.remote_row.pack(fill="x", pady=(5, 0))
        remote_row = self.remote_row
        ttk.Label(remote_row, text="Remote-Port").pack(side="left")
        ttk.Spinbox(
            remote_row, from_=1, to=65535, textvariable=self.remote_port, width=7
        ).pack(side="left", padx=8)
        self.qr_size = max(190, int(root.winfo_fpixels("1.95i")))
        self.canvas = tk.Canvas(
            side,
            width=self.qr_size,
            height=self.qr_size,
            bg=card,
            highlightthickness=1,
            highlightbackground=border,
        )
        self.canvas.pack(pady=10)
        qr_label = ttk.Label(side, textvariable=self.qr_link, wraplength=260)
        qr_label.pack(anchor="w")
        qr_help = ttk.Label(
            side,
            text="Der QR-Code enthält nur die LAN-Adresse. Das Remote-Passwort gibst du am Handy ein.",
            style="Muted.TLabel",
            wraplength=260,
        )
        qr_help.pack(anchor="w", pady=(6, 0))
        side.bind(
            "<Configure>",
            lambda event: [
                widget.configure(wraplength=max(180, min(285, event.width - 28)))
                for widget in (remote_help, self.net_label, qr_label, qr_help)
            ],
        )
        self.remote_port.trace_add("write", lambda *_: self.update_qr())

    def set_status(self, message, error=False):
        self.status.set(message)
        self.status_label.configure(style="Error.TLabel" if error else "Muted.TLabel")

    def switch_source(self, *_):
        self.save_settings()
        self.profiles.active = "beta" if self.choice.current() == 1 else "production"
        self.repository = self.profiles.repos[self.profiles.active]
        self.selected = self.profiles.locations[self.profiles.active]
        self.cache = self.cache_directory()
        self.filter.set("upcoming")
        self.update_source()
        self.load_cache()
        self.save_settings()
        self.set_status("Quelle gewechselt. " + self.profiles.active.capitalize())

    def cache_directory(self):
        try:
            return self.profiles.cache_path(DATA)
        except ValueError:
            return None

    def update_source(self):
        self.source_text.set(
            self.profiles.active.upper() + " · Freigegebene Gottesdienste (GitHub)"
            + (
                " · " + self.repository
                if self.repository
                else " · Einrichtung erforderlich"
            )
        )

    def save_settings(self):
        if self.locations.size():
            self.selected = self.selected_locations()
        self.profiles.repos[self.profiles.active] = self.repository
        self.profiles.locations[self.profiles.active] = self.selected
        atomic_write(
            DATA / "settings.json",
            canonical(
                {
                    **self.profiles.settings(),
                    "api_port": self.api_port.get(),
                    "remote_port": self.remote_port.get(),
                    "start_freeshow": self.auto.get(),
                    "freeshow_exe": self.saved_exe,
                }
            ),
        )

    def setup_beta(self):
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Private {self.profiles.active.capitalize()}-Quelle einrichten")
        dialog.transient(self.root)
        dialog.grab_set()
        box = ttk.Frame(dialog, padding=16)
        box.pack(fill="both", expand=True)
        ttk.Label(
            box,
            text=f"Eigenes privates Repository für freigegebene {self.profiles.active.capitalize()}-Exporte",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        repository = tk.StringVar(value=self.repository)
        ttk.Entry(box, textvariable=repository, width=58).pack(fill="x", pady=7)
        confirm = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            box,
            text=f"Dieses Repository ist privat und enthält ausschließlich freigegebene {self.profiles.active.capitalize()}-Exporte.",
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
                _, key = self.profiles.key(DATA, name)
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
                self.profiles.repos[self.profiles.active] = name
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
        self.set_status(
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
            if manifest.get("schema") != 1 or manifest.get("environment") != self.profiles.active:
                raise ValueError(f"Falscher {self.profiles.active.capitalize()}-Cache")
            cached = list(manifest["events"].values())
            for event in cached:
                date.fromisoformat(event["date"])
                if not all(
                    isinstance(event[key], str)
                    for key in ("id", "date", "time", "location")
                ) or not isinstance(event["latest"], int):
                    raise ValueError("Ungültiger Kalendereintrag")
            locations = manifest.get(
                "available_locations",
                sorted({event["location"] for event in cached}),
            )
            if not isinstance(locations, list) or not all(
                isinstance(location, str) for location in locations
            ):
                raise ValueError("Ungültige Standortliste")
            self.events = cached
            self.last_sync.set(
                "Letzte Synchronisation: "
                + datetime.fromtimestamp(path.stat().st_mtime).strftime(
                    "%d.%m.%Y · %H:%M"
                )
            )
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.events, locations = [], []
            self.set_status(
                f"Der gespeicherte {self.profiles.active.capitalize()}-Cache konnte nicht geladen werden.", error=True
            )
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
            empty = f"Zuerst die freigegebenen Standorte aus {self.profiles.active.capitalize()} laden."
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
        self.choice.configure(state="disabled" if self.busy else "readonly")
        for widget in (
            self.locations,
            self.setup_button,
            self.offline_button,
            self.upcoming,
            self.archive,
            self.password_entry,
            self.api_entry,
        ):
            widget.configure(state="disabled" if self.busy else "normal")

    def run_job(self, message, work, done):
        if self.busy:
            return
        self.busy = True
        self.progress.pack(fill="x", pady=(0, 4), before=self.status_label)
        self.progress.start()
        self.set_status(message)
        self.update_controls()

        def worker():
            try:
                result, error = work(), None
            except Exception as exc:
                result, error = None, exc
            self.jobs.put(("done", done, result, error))

        threading.Thread(target=worker, daemon=True).start()

    def poll_jobs(self):
        while not self.jobs.empty():
            item = self.jobs.get_nowait()
            if item[0] == "progress":
                self.set_status(item[1])
                continue
            if item[0] == "network":
                self.finish_network(item[1], item[2])
                continue
            _, done, result, error = item
            self.busy = False
            self.progress.stop()
            self.progress.pack_forget()
            try:
                done(result, error)
            except (ValueError, KeyError, TypeError, OSError):
                self.set_status(
                    "Der Vorgang konnte nicht abgeschlossen werden. Bitte erneut versuchen.",
                    error=True,
                )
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
            source, _ = self.profiles.key(DATA, repository)
            return refresh_cache(source, cache, self.profiles.active, locations, progress)

        def done(result, error):
            if error:
                self.offline.set(True)
                self.load_cache()
                self.set_status(
                    f"{self.profiles.active.capitalize()}-Abruf fehlgeschlagen. Offline-Cache bleibt erhalten. "
                    + (
                        str(error)
                        if isinstance(error, ValueError)
                        else "Verbindung und Leseberechtigung prüfen."
                    ),
                    error=True,
                )
            else:
                self.load_cache()
                self.set_status(
                    "Standorte geladen. Bitte auswählen und synchronisieren."
                    if discovery and self.locations.size()
                    else f"{sum(event['location'] in locations for event in self.events)} Gottesdienste geprüft und offline gespeichert."
                )

        self.run_job(f"{self.profiles.active.capitalize()}-Quelle wird geladen …", work, done)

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
            self.set_status("Bitte einen gültigen REST-Port eingeben.", error=True)
            return
        if not password:
            self.set_status(
                "Bitte zuerst das lokale FreeShow-API-Passwort eingeben.", error=True
            )
            return
        cache = self.cache
        self.save_settings()

        def work():
            payload = cached_project(cache, event)
            api = FreeShow(port, password)
            api.wait_ready()
            return sync_project(api, payload, self.profiles.active, select=True)

        def done(result, error):
            if isinstance(error, urllib.error.HTTPError) and error.code in (401, 403):
                self.set_status(
                    "FreeShow hat den API-Zugriff abgelehnt. Bitte Passwort prüfen.",
                    error=True,
                )
            elif error:
                self.set_status(
                    str(error)
                    if isinstance(error, ValueError)
                    else "FreeShow konnte den Gottesdienst nicht öffnen: " + str(error),
                    error=True,
                )
            else:
                self.set_status(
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
        if self.network_busy:
            return
        self.network_busy = True
        self.network_button.configure(state="disabled")
        self.network_status.set("Netzwerk wird gesucht …")
        self.net_label.pack(anchor="w", before=self.remote_row)

        def worker():
            try:
                result, error = platform.lan_addresses(), None
            except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
                result, error = None, exc
            self.jobs.put(("network", result, error))

        threading.Thread(target=worker, daemon=True).start()

    def finish_network(self, result, error):
        previous = self.interface.get()
        self.addresses = result or []
        names = ["Bitte Netzwerk auswählen"] + [
            f"{name} · {ip}" for name, ip in self.addresses
        ]
        self.network_choice.configure(values=names)
        self.interface.set(
            previous
            if previous in names[1:]
            else names[1]
            if len(self.addresses) == 1
            else names[0]
        )
        self.network_status.set(
            "LAN-Adressen konnten nicht ermittelt werden."
            if error
            else ""
            if self.addresses
            else "Keine verbundene LAN-Schnittstelle gefunden."
        )
        self.network_busy = False
        if not self.network_status.get():
            self.net_label.pack_forget()
        self.network_button.configure(state="normal")
        self.update_qr()

    def update_qr(self):
        self.canvas.delete("all")
        index = self.network_choice.current() - 1
        if self.network_busy:
            self.qr_link.set("Netzwerk wird geprüft …")
            return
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
        scale = max(1, self.qr_size // len(matrix))
        offset = (self.qr_size - scale * len(matrix)) // 2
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
    if os.name == "nt":
        platform.configure_dpi()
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
